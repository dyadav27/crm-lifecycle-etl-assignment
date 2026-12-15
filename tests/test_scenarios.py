"""Synthetic cases run through the real CSV, SQL, routing and export path."""
import csv
import sqlite3
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path

from src.pipeline import SCHEMA, run
from src.scoring_analysis import multiplier

DAY = date(2026, 11, 16)


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def fixture(folder):
    statuses = dict(urgent="Converted", returning="Lost", active="Converted",
                    blocked="Disqualified", overlap="Converted")
    rows = {
        "leads": [[key, "Test", key, key + "@example.com", "", "Example", 20,
                   "Software", "US", "Website", status, "2025-01-01", ""]
                  for key, status in statuses.items()],
        "orders": [
            ["O1", "urgent", "2025-11-17", "$120,000", "2026-11-17"],
            ["O2", "active", "2026-03-01", 12000, "2027-03-01"],
            ["O3", "overlap", "2026-01-01", 5000, "2027-01-01"],
            ["O4", "overlap", "2026-02-01", 9000, "2026-11-21"],
            ["O5", "overlap", "2025-02-01", 1000, "2026-02-01"]],
        "activities": [
            ["A1", "returning", "demo_request", "2026-11-16"],
            ["A2", "active", "demo_request", "2026-11-15"],
            ["A3", "active", "meeting", "2026-11-14"],
            ["A4", "blocked", "demo_request", "2026-11-16"],
            ["A5", "blocked", "meeting", "2026-11-16"]],
        "opportunities": [["P1", "returning", "Closed Lost", 5000, "2026-08-01"]],
        "tickets": [["T1", "urgent", "2026-11-12", "Escalated", "Medium"]],
    }
    for name, data in rows.items():
        with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(SCHEMA[name].split())
            writer.writerows(data)


class Scenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        fixture(folder)
        cls.out = folder / "reports"
        cls.out = run(DAY, folder, cls.out)
        with closing(sqlite3.connect(cls.out / "crm.db")) as db:
            db.row_factory = sqlite3.Row
            cls.people = {r["lead_id"]: dict(r) for r in db.execute("SELECT * FROM routes")}
        cls.comparison = {r["lead_id"]: r for r in read_rows(cls.out / "scoring_comparison.csv")}

    def check_case(self, key, stage, owner, priority, hold):
        r = self.people[key]
        self.assertEqual(r["commercial_hold"], hold)
        for model in ("baseline", "weighted"):
            c = self.comparison[key]
            self.assertEqual((c[model + "_stage"], c[model + "_team"], int(c[model + "_priority"])),
                             (stage, owner, priority))
        return r

    def test_escalation_beats_renewal_tomorrow(self):
        r = self.check_case("urgent", "Support escalation", "Service", 1, 1)
        self.assertEqual((r["ltv"], r["renewal_due"], r["renewal_days"]), (120000, 1, 1))
        self.assertIn("Renewals", r["next_action"])

    def test_fresh_demo_reopens_lost_prospect(self):
        r = self.check_case("returning", "SQL", "Inside Sales", 2, 0)
        self.assertEqual((r["lost"], r["score"]), (1, 60))

    def test_current_customer_keeps_account_owner(self):
        r = self.check_case("active", "Active customer", "Account Management", 3, 0)
        self.assertEqual(r["score"], 95)

    def test_disqualified_cannot_score_into_sales(self):
        r = self.check_case("blocked", "Suppressed", "Marketing Nurture", 4, 1)
        self.assertEqual((r["score"], r["sql_plus"]), (95, 0))
        contact, = read_rows(self.out / "marketing_nurture.csv")
        self.assertEqual((contact["email"], contact["phone"]), ("", ""))

    def test_overlap_uses_first_active_expiry_once(self):
        r = self.check_case("overlap", "Renewal due", "Renewals", 1, 0)
        self.assertEqual((r["renewal_days"], r["ltv"]), (5, 15000))
        self.assertEqual(len(read_rows(self.out / "renewals.csv")), 1)


class Recency(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual([multiplier(d) for d in (-1, 0, 7, 8, 30, 31, 60, 61, 89, 90)],
                         [0, 1, 1, .75, .75, .5, .5, .25, .25, 0])

    def test_actual_changes_and_fractional_scores(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            out = run(DAY, out=out)
            rows = read_rows(out / "scoring_comparison.csv")
            changes = read_rows(out / "team_changes.csv")
            self.assertEqual(len(rows), 240)
            self.assertEqual([r for r in rows if r["team_changed"] == "1"], changes)
            self.assertEqual(Counter(r["baseline_team"] for r in changes),
                             {"Inside Sales": 16, "Enterprise Sales": 7})
            self.assertTrue(all(r["weighted_stage"] == "MQL" and
                                r["weighted_team"] == "Marketing Nurture" for r in changes))
            self.assertEqual([r["lead_id"] for r in changes if float(r["weighted_score"]) == 59.5],
                             ["L0060", "L0220"])
            self.assertEqual(sum(r["baseline_stage"] == "SQL" for r in rows), 56)
            self.assertEqual(sum(r["weighted_stage"] == "SQL" for r in rows), 33)
