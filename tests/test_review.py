import csv
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from datetime import date
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from src.pipeline import extract, run
from src.publication import current
from src.rules import RULES
from tests.test_scenarios import fixture, read_rows

DAY = date(2026, 11, 16)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = self.folder / "out"
        fixture(self.folder)
        self.rules = deepcopy(RULES)

    def publish(self):
        return run(DAY, self.folder, self.root, self.rules)

    def append(self, table, row):
        with (self.folder / (table + ".csv")).open("a", newline="") as file:
            csv.writer(file).writerow(row)

    def legacy_digest(self):
        digest = sha256()
        for name in ("leads", "activities", "opportunities", "orders", "tickets"):
            digest.update((self.folder / f"{name}.csv").read_bytes())
        return digest.hexdigest()

    def published_digest(self):
        manifest = json.loads((self.root / "CURRENT.json").read_text(encoding="utf-8"))
        with closing(sqlite3.connect(current(self.root) / "crm.db")) as db:
            stored, = db.execute("SELECT input_hash FROM runs").fetchone()
        self.assertEqual(stored, manifest["input_sha256"])
        return stored

    def test_original_bytes_and_repeat_hash(self):
        path = self.folder / "leads.csv"
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"\r\n", b"\n"))
        expected = self.legacy_digest()
        for _ in range(2):
            self.publish()
            self.assertEqual(self.published_digest(), expected)

    def test_every_source_contributes_to_hash(self):
        original = self.legacy_digest()
        for path in sorted(self.folder.glob("*.csv")):
            with self.subTest(source=path.name):
                data = path.read_bytes()
                path.write_bytes(data + b"\r\n")
                *_, actual = extract(self.folder, DAY, self.rules)
                self.assertNotEqual(actual, original)
                self.assertEqual(actual, self.legacy_digest())
                path.write_bytes(data)

    def test_change_after_extraction_does_not_change_snapshot_hash(self):
        expected = self.legacy_digest()

        def extract_then_change(*args):
            result = extract(*args)
            self.append("activities", ["A6", "returning", "meeting", DAY])
            return result

        with patch("src.pipeline.extract", side_effect=extract_then_change):
            out = self.publish()
        self.assertNotEqual(self.legacy_digest(), expected)
        self.assertEqual(self.published_digest(), expected)
        with closing(sqlite3.connect(out / "crm.db")) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM activities WHERE activity_id='A6'").fetchone())

    def test_invalid_bytes_and_broken_quoting_preserve_current(self):
        old = self.publish()
        path = self.folder / "activities.csv"
        data = path.read_bytes()
        for suffix, error in [(b"\xff", UnicodeDecodeError), (b'"unterminated', csv.Error)]:
            with self.subTest(error=error):
                path.write_bytes(data + suffix)
                with self.assertRaises(error):
                    self.publish()
                self.assertEqual(current(self.root), old)

    def test_changed_activity_types_and_weights(self):
        self.rules["weights"].pop("meeting")
        self.rules["weights"].update(demo_request=30, workshop=15)
        self.append("activities", ["A6", "active", "Workshop", DAY])
        out = self.publish()
        self.assertEqual(len(read_rows(out / "rejects.csv")), 2)
        with closing(sqlite3.connect(out / "crm.db")) as db:
            self.assertEqual(db.execute("SELECT score FROM routes WHERE lead_id='active'").fetchone()[0], 45)

    def test_invalid_settings_fail_before_extract(self):
        invalid = [dict(self.rules, **{k: v}) for k, v in [
            ("sql", 10), ("weights", {"call": -1}), ("version", " "), ("policy", {}),
            ("urgent_days", 31), ("window_days", False), ("unexpected", 5)]]
        del self.rules["enterprise_size"]
        with patch("src.pipeline.extract") as extract:
            for settings in invalid + [self.rules]:
                with self.assertRaises(ValueError):
                    run(DAY, self.folder, self.root, settings)
            extract.assert_not_called()

    def test_short_and_extra_fields(self):
        self.append("activities", ["A6", "active"])
        self.append("activities", ["A7", "active", "call", DAY, "extra"])
        rejected = read_rows(self.publish() / "rejects.csv")
        self.assertEqual([r["reason"] for r in rejected], ["incorrect field count"] * 2)

    def test_bad_encoding(self):
        old = self.publish()
        with (self.folder / "tickets.csv").open("ab") as file:
            file.write(bytes([255]))
        with self.assertRaises(UnicodeDecodeError):
            self.publish()
        self.assertEqual(current(self.root), old)

    def test_duplicate_disqualification_overrides_but_first_owner_stays(self):
        path = self.folder / "leads.csv"
        rows = read_rows(path)
        rows[1]["owner"] = "original"
        rows.append(dict(rows[1], lead_id="alias", email=" RETURNING@EXAMPLE.COM ",
                         created_date="2026-01-01", owner="second", lead_status="Disqualified"))
        with path.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        with closing(sqlite3.connect(self.publish() / "crm.db")) as db:
            self.assertEqual(db.execute("SELECT owner,stage FROM routes WHERE lead_id='returning'").fetchone(),
                             ("original", "Suppressed"))

    def test_multiple_urgent_tickets(self):
        self.append("tickets", ["T2", "urgent", "2026-11-01", "Pending", "High"])
        service, = read_rows(self.publish() / "service.csv")
        self.assertEqual((service["open_tickets"], service["ticket_age"], service["ltv"]),
                         ("2", "15", "120000"))

    def test_final_switch_failure(self):
        old = self.publish()
        before = (self.root / "CURRENT.json").read_bytes()
        self.rules["version"] = "trial"
        with patch.object(Path, "replace", side_effect=OSError("switch blocked")):
            with self.assertRaisesRegex(OSError, "switch blocked"):
                self.publish()
        self.assertEqual(current(self.root), old)
        self.assertEqual((self.root / "CURRENT.json").read_bytes(), before)
        failed, = (self.root / "runs").glob("*/failed.json")
        self.assertEqual(json.loads(failed.read_text())["status"], "failed")
        self.assertTrue((failed.parent / "analytics.txt").exists())

    def test_failure_report_records_original_error(self):
        old = self.publish()
        error = RuntimeError("report generation stopped")
        with patch("src.pipeline.write_analytics", side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                self.publish()
        self.assertIs(caught.exception, error)
        failed, = (self.root / "runs").glob("*/failed.json")
        self.assertEqual(json.loads(failed.read_text())["error"], str(error))
        self.assertEqual(current(self.root), old)

    def test_failure_report_write_does_not_mask_switch_error(self):
        old = self.publish()
        manifest = (self.root / "CURRENT.json").read_bytes()
        database = (old / "crm.db").read_bytes()
        original = OSError("switch failed")
        write_text = Path.write_text
        attempts = []

        def fail_only_diagnostics(path, *args, **kwargs):
            if path.name == "failed.json":
                attempts.append(path)
                raise PermissionError("diagnostic write blocked")
            return write_text(path, *args, **kwargs)

        with patch.object(Path, "replace", side_effect=original), patch.object(
                Path, "write_text", fail_only_diagnostics):
            with self.assertRaises(OSError) as caught:
                self.publish()
        self.assertIs(caught.exception, original)
        self.assertEqual(len(attempts), 1)
        self.assertEqual((self.root / "CURRENT.json").read_bytes(), manifest)
        self.assertEqual((current(self.root) / "crm.db").read_bytes(), database)
        with closing(sqlite3.connect(old / "crm.db")) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
        self.assertNotEqual(self.publish(), old)

    def test_corrected_input_and_audit(self):
        old = self.publish()
        self.append("activities", ["A6", "returning", "meeting", DAY])
        with self.assertRaisesRegex(ValueError, "new version"):
            self.publish()
        self.rules["version"] = "corrected"
        new = self.publish()
        manifest = json.loads((self.root / "CURRENT.json").read_text())
        self.assertEqual((manifest["previous"], manifest["run_id"]), (old.name, new.name))
        self.assertEqual(manifest["counts"]["activities"]["loaded"], 6)
        self.assertEqual(manifest["status"], "published")
        self.assertLessEqual(manifest["started_utc"], manifest["ended_utc"])
        self.assertEqual(len(manifest["code_sha256"]), 64)
        with closing(sqlite3.connect(new / "crm.db")) as db:
            self.assertEqual(db.execute("SELECT score FROM history WHERE lead_id='returning' ORDER BY score").fetchall(),
                             [(60,), (95,)])

    def test_policy_version_across_dates(self):
        self.publish()
        self.rules["policy"]["Active customer"].update(team="Onboarding", action="Review adoption")
        with self.assertRaisesRegex(ValueError, "new version"):
            run(date(2026, 11, 17), self.folder, self.root, self.rules)
        self.rules["version"] = "trial"
        row, = read_rows(self.publish() / "onboarding.csv")
        self.assertEqual(row["next_action"], "Review adoption")
