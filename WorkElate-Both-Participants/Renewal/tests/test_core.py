"""Unit tests for timeutil, money, models, and loader."""
import json
import tempfile
import unittest
from datetime import timezone
from pathlib import Path

from renewal.loader import LoadError, iter_jsonl, load_questions, load_tables, parse_record
from renewal.money import parse_money_line, rdiv
from renewal.timeutil import fmt_ist, parse_ts


class TimeUtilTests(unittest.TestCase):
    def test_z_and_offsets_compare_accurately(self):
        t_utc = parse_ts("2026-12-14T10:32Z")
        t_ist = parse_ts("2026-12-14T16:02+05:30")
        t_plus0 = parse_ts("2026-12-14T10:32+00:00")
        self.assertEqual(t_utc, t_ist)
        self.assertEqual(t_utc, t_plus0)
        self.assertEqual(t_utc.tzinfo, timezone.utc)
        self.assertEqual(fmt_ist(t_utc), "2026-12-14T16:02+05:30")

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            parse_ts("2026-12-14T10:32:00")


class MoneyTests(unittest.TestCase):
    def test_indian_grouping_and_terms(self):
        text = (
            "Fleet | INR 4,75,200 | month\n"
            "Dispatch | INR 1,20,000 | year\n"
            "Mobilisation | INR 1,80,000 | once\n"
        )
        self.assertEqual(parse_money_line(text, "Fleet", required=True), 475200 * 12)
        self.assertEqual(parse_money_line(text, "Dispatch"), 120000)
        self.assertEqual(parse_money_line(text, "Mobilisation", annual=False), 180000)
        self.assertEqual(parse_money_line(text, "Service credit"), 0)

    def test_missing_required_and_unknown_term(self):
        with self.assertRaises(ValueError):
            parse_money_line("Other | INR 100 | month", "Fleet", required=True)
        with self.assertRaises(ValueError):
            parse_money_line("Fleet | INR 100 | week", "Fleet", required=True)
        with self.assertRaises(ValueError):
            parse_money_line("Fleet | INR 100 | once", "Fleet", annual=True, required=True)

    def test_rdiv_half_away_from_zero(self):
        self.assertEqual(rdiv(5, 2), 3)
        self.assertEqual(rdiv(-5, 2), -3)
        self.assertEqual(rdiv(1, 2), 1)
        self.assertEqual(rdiv(-1, 2), -1)
        self.assertEqual(rdiv(4, 2), 2)
        self.assertEqual(rdiv(-4, 2), -2)
        self.assertEqual(rdiv(3, 4), 1)
        self.assertEqual(rdiv(-3, 4), -1)


class LoaderTests(unittest.TestCase):
    def test_invalid_json_reports_file_and_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "staff.jsonl"
            p.write_text('{"id":"s1","org":"TW","name":"A","email":"a@e","role":"staff","active":true}\n{bad\n', encoding="utf-8")
            with self.assertRaises(LoadError) as ctx:
                list(iter_jsonl(p, "staff"))
            msg = str(ctx.exception)
            self.assertIn("staff.jsonl:2", msg)

    def test_missing_field_and_bad_enum_report_file_and_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "access.jsonl"
            p.write_text('{"id":"a1","org":"TW","room":"r1","at":"2026-12-14T10:00+05:30","viewer":"v1"}\n', encoding="utf-8")
            with self.assertRaises(LoadError) as ctx:
                list(iter_jsonl(p, "access"))
            self.assertIn("access.jsonl:1", str(ctx.exception))

            p.write_text('{"id":"a1","org":"TW","room":"r1","at":"2026-12-14T10:00+05:30","viewer":"v1","state":"allow"}\n', encoding="utf-8")
            with self.assertRaises(LoadError) as ctx:
                list(iter_jsonl(p, "access"))
            self.assertIn("access.jsonl:1", str(ctx.exception))

    def test_unknown_table_rejected(self):
        with self.assertRaises(LoadError):
            parse_record("unknown_tbl", {"id": "1"})

    def test_load_pilot_dataset(self):
        pilot = Path(__file__).resolve().parent.parent / "data" / "1000" / "renewal"
        tables = load_tables(pilot)
        qs = load_questions(pilot)
        self.assertEqual(len(qs), 121)
        self.assertEqual(len(tables["staff"]), 1000)
        self.assertEqual(len(tables["documents"]), 305)


if __name__ == "__main__":
    unittest.main()
