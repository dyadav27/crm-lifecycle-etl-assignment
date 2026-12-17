import csv
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from src.evaluation import evaluate
from src.pipeline import run
from src.publication import current
from src.rules import RULES, clean, route

DAY = date(2026, 11, 16)


class DecisionTests(unittest.TestCase):
    def test_renewal_boundary(self):
        for days, expected in [(0, 1), (7, 1), (8, 2), (30, 2), (31, 3)]:
            with self.subTest(days=days):
                self.assertEqual(route("Converted", 10, 0, 0, False, days, 80, True, -1, False)[2], expected)

    def test_qualification_boundaries(self):
        for score, expected in [(24, "Subscriber"), (25, "MQL"), (59, "MQL"), (60, "SQL")]:
            self.assertEqual(route("New", None, score, 1, False, None, None, False, -1, False)[0], expected)

    def test_phone_country_ambiguity(self):
        raw = dict(first_name="A", last_name="B", email="a@b.co", phone="(885) 555-6147",
                   company_size="", country="UK")
        self.assertIsNone(clean("leads", raw, DAY)["phone"])
        self.assertEqual(clean("leads", dict(raw, country="US"), DAY)["phone"], "+18855556147")

    def test_bad_order(self):
        with self.assertRaisesRegex(ValueError, "before purchase"):
            clean("orders", dict(order_date="2026-01-02", contract_end_date="2026-01-01"), DAY)


class WarehouseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = run(DAY, out=self.root)
        self.db = sqlite3.connect(self.out / "crm.db")
        self.addCleanup(self.db.close)

    def check_queue_corruption(self, field, error):
        path = self.out / "renewals.csv"
        with path.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        first = rows[0]
        other = next(row for row in rows if row[field] != first[field])
        first[field], other[field] = other[field], first[field]
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(first))
            writer.writeheader()
            writer.writerows(rows)
        with self.assertRaisesRegex(ValueError, error):
            evaluate(self.db, self.out, DAY, RULES, {})

    def test_swapped_spend_preserves_total_but_fails_validation(self):
        self.check_queue_corruption("ltv", "Queue spend mismatch")

    def test_swapped_priorities_fail_validation(self):
        self.check_queue_corruption("priority", "Queue routing mismatch")

    def test_service_overlap(self):
        result = self.db.execute("""SELECT count(*), sum(ltv),sum(commercial_hold)
                                   FROM routes WHERE renewal_due AND team='Service'""")
        self.assertEqual(result.fetchone(), (2, 120000, 2))
        self.assertEqual(self.db.execute("SELECT ticket_age,renewal_days FROM routes WHERE lead_id='L0175'").fetchone(),
                         (10, 12))

    def test_revenue_and_passive_cap(self):
        self.assertEqual(self.db.execute("SELECT sum(ltv), max(passive_points), count(*) FROM customer_360").fetchone(),
                         (2760000, 20, 240))
        self.assertEqual(self.db.execute("SELECT sum(ltv) FROM routes WHERE renewal_due").fetchone()[0], 166000)

    def test_suppression(self):
        with (self.out / "marketing_nurture.csv").open() as file:
            held = [r for r in csv.DictReader(file) if r["commercial_hold"] == "1"]
        self.assertEqual(len(held), 11)
        self.assertTrue(all(not r["phone"] and not r["email"] for r in held))

    def test_history_and_threshold_change(self):
        with self.assertRaisesRegex(ValueError, "new version"):
            run(DAY, out=self.root, rules=dict(RULES, sql=70))
        # Three more leads cross the boundary when passive engagement is capped.
        rows = self.db.execute("""SELECT lead_id FROM routes WHERE stage='SQL' AND lead_status!='Qualified'
                                  AND score<70 AND intent_points+passive_raw>=70 ORDER BY lead_id""")
        self.assertEqual([r[0] for r in rows], ["L0096", "L0117", "L0150"])
        new = run(DAY, out=self.root, rules=dict(RULES, version="trial", sql=70))
        self.assertEqual(self.db.execute("SELECT count(*) FROM history").fetchone()[0], 240)
        self.db = sqlite3.connect(new / "crm.db")
        self.addCleanup(self.db.close)
        result = self.db.execute("""SELECT version,count(*),sum(stage='SQL') FROM history
                                    GROUP BY version ORDER BY version""")
        self.assertEqual(result.fetchall(), [("2.0", 240, 56), ("trial", 240, 47)])

    def test_failed_report_preserves_prior_run(self):
        before = (self.out / "renewals.csv").read_bytes()
        with patch("src.pipeline.write_analytics", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                run(DAY, out=self.root, rules=dict(RULES, version="trial", urgent_days=0))
        self.assertEqual(current(self.root), self.out)
        self.assertEqual(before, (self.out / "renewals.csv").read_bytes())
        self.assertEqual(self.db.execute("SELECT count(*) FROM runs").fetchone()[0], 1)

    def test_exception_coverage(self):
        with (self.out / "exceptions.csv").open() as file:
            review = list(csv.DictReader(file))
        self.assertEqual([r["source_id"] for r in review], ["T00082", "O00067", "O00068"])
        self.assertEqual(review[0]["priority"], "1")
        self.assertEqual(sum(int(r["raw_amount"].replace("$", "").replace(",", ""))
                             for r in review[1:]), 18000)

    def test_broken_hold_blocks_publication(self):
        from src.pipeline import write_queues

        def damage_export(db, out):
            write_queues(db, out)
            path = out / "service.csv"
            with path.open() as file:
                rows = list(csv.DictReader(file))
            rows[0]["commercial_hold"] = "0"
            with path.open("w", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)

        prior = (self.out / "service.csv").read_bytes()
        with patch("src.pipeline.write_queues", side_effect=damage_export):
            with self.assertRaisesRegex(ValueError, "commercial hold"):
                run(DAY, out=self.root)
        self.assertEqual(current(self.root), self.out)
        self.assertEqual(prior, (self.out / "service.csv").read_bytes())
