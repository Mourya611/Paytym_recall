"""Tests for baseline equivalence and static HTML trace report rendering."""
from pathlib import Path
import tempfile
import unittest

from baseline import BaselineStore
from renewal.drafts import build_supplier_draft
from renewal.engine import RenewalEngine
from renewal.loader import load_questions
from renewal.models import Access, Document, Mail, Question
from renewal.serialize import dumps_jsonl_line
from renewal.store import RecordStore
from renewal.timeutil import parse_ts
from renewal.trace import build_trace, render_trace_html
from tests.test_decisions import _setup_fixture_store


class BaselineAndHtmlTests(unittest.TestCase):
    def test_baseline_matches_entry_on_pilot(self):
        pilot = Path(__file__).resolve().parent.parent / "data" / "1000" / "renewal"
        questions = load_questions(pilot)

        base_store = BaselineStore.from_folder(pilot)
        entry_engine = RenewalEngine(RecordStore.from_folder(pilot))

        base_lines = [dumps_jsonl_line(base_store.answer(q)) for q in questions]
        entry_lines = [dumps_jsonl_line(entry_engine.answer(q)) for q in questions]
        self.assertEqual(base_lines, entry_lines)

    def test_html_trace_report_self_contained_and_redacted(self):
        store = _setup_fixture_store()
        store.apply(
            "documents",
            Document(
                id="q_secret",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:00+05:30"),
                kind="quotation",
                title="Secret",
                author=None,
                docket="dk",
                parent="d_src",
                status="issued",
                effective=parse_ts("2026-12-14T11:00+05:30"),
                text="Fleet | INR 4,50,000 | month\nDO_NOT_LEAK_HTML",
                revision=1,
                lot="PN-N12",
                access_ends=parse_ts("2026-12-14T13:00+05:30"),
            ),
        )
        store.apply(
            "mail",
            Mail("mq", "TW", "r1", parse_ts("2026-12-14T11:05+05:30"), "t", "kavya@copperleaf.example", "leena@tw.example", "Q", "b", "received", ("q_secret",)),
        )
        engine = RenewalEngine(store)
        b_ok = engine.evaluate(Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T13:00+05:30"), "?"))
        b_denied = engine.evaluate(Question("q2", "TW", "s_no_grant", "t1", parse_ts("2026-12-14T13:00+05:30"), "?"))

        tr_ok = build_trace(b_ok)
        tr_denied = build_trace(b_denied)
        dr = build_supplier_draft(b_ok)
        html_doc = render_trace_html(
            [tr_ok, tr_denied],
            drafts_by_q={"q1": {"to": dr.to, "subject": dr.subject, "body": dr.body} if dr else None},
        )
        self.assertTrue(html_doc.startswith("<!DOCTYPE html>"))
        self.assertIn("ACCESS_ENDED", html_doc)
        self.assertIn("ACCESS DENIED", html_doc)
        self.assertNotIn("DO_NOT_LEAK_HTML", html_doc)
        self.assertIn("HOLD PN-N12 / ", html_doc)
        self.assertNotIn("http://", html_doc)
        self.assertNotIn("https://", html_doc)


if __name__ == "__main__":
    unittest.main()
