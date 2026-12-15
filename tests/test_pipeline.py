import csv
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path

from src.pipeline import run, ROOT
from src.rules import clean, route, TEAMS

DAY = date(2026, 11, 16)


class Tests(unittest.TestCase):
    def test_clean(self):
        raw = dict(email=" A@B.COM ", phone="12345", company_size="", country="india",
                   first_name="abc", last_name="DEF", lead_status="NEW", created_date="15/11/2026")
        lead = clean("leads", raw, DAY)
        self.assertEqual((lead["email"], lead["phone"], lead["country"], lead["created_date"]),
                         ("a@b.com", None, "IN", "2026-11-15"))
        with self.assertRaises(ValueError):
            clean("leads", dict(raw, email="a@@b.com"), DAY)
        with self.assertRaises(ValueError):
            clean("activities", dict(activity_date="17-Nov-2026"), DAY)
        self.assertEqual(clean("opportunities", dict(amount="$12,000"), DAY)["amount"], 12000)

    def test_precedence(self):
        args = ["New", 500, 60, 0, True, 30, 20, True, 50000, False]
        self.assertEqual(route(*args)[1], "Service")
        for index, value, team in [(4, False, "Renewals"), (5, 31, "Onboarding"),
                                   (6, 31, "Account Management"), (6, None, "Win-back"),
                                   (7, False, "Enterprise Sales"), (8, -1, "Enterprise Sales"),
                                   (1, 499, "Inside Sales"), (2, 59, "Marketing Nurture"),
                                   (3, 90, "Reactivation")]:
            args[index] = value
            self.assertEqual(route(*args)[1], team)

    def test_sample_rerun(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def snapshot():
                out = run(DAY, out=root)
                with closing(sqlite3.connect(out / "crm.db")) as db:
                    self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                    self.assertEqual(db.execute("SELECT count(*) FROM routes").fetchone()[0], 240)
                    self.assertEqual(db.execute("SELECT count(*) FROM rejects").fetchone()[0], 33)
                    aliases = dict(db.execute("SELECT * FROM aliases"))
                    actual = dict(db.execute("SELECT activity_id,lead_id FROM activities"))
                    with (ROOT / "data/raw/activities.csv").open() as file:
                        for row in csv.DictReader(file):
                            if row["activity_id"] in actual:
                                self.assertEqual(actual[row["activity_id"]], aliases[row["lead_id"]])
                ids = []
                for team in TEAMS:
                    with (out / (team.lower().replace(" ", "_") + ".csv")).open() as file:
                        ids.extend(r["lead_id"] for r in csv.DictReader(file))
                self.assertEqual(len(ids), 240)
                self.assertEqual(len(set(ids)), 240)
                return {p.name: p.read_bytes() for p in out.iterdir() if p.suffix != ".db"}
            self.assertEqual(snapshot(), snapshot())
