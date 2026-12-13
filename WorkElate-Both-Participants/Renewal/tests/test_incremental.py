"""Tests for incremental updates, out-of-order replay, cache invalidation, and ReminderLedger."""
from pathlib import Path
import random
import unittest

from renewal.engine import RenewalEngine
from renewal.ledger import ReminderLedger
from renewal.loader import TABLES, load_questions, load_tables
from renewal.models import Access, Mail, Question, Staff
from renewal.serialize import dumps_jsonl_line
from renewal.store import RecordStore
from renewal.timeutil import parse_ts
from tests.test_decisions import _setup_fixture_store


class IncrementalAndLedgerTests(unittest.TestCase):
    def test_incremental_out_of_order_byte_identical_to_fresh_load(self):
        pilot = Path(__file__).resolve().parent.parent / "data" / "1000" / "renewal"
        questions = load_questions(pilot)

        # Fresh load
        fresh_store = RecordStore.from_folder(pilot)
        fresh_engine = RenewalEngine(fresh_store)
        fresh_lines = [dumps_jsonl_line(fresh_engine.answer(q)) for q in questions]

        # 1. Full out-of-order apply of all records -> byte-identical
        raw_tables = load_tables(pilot)
        all_items = []
        for tbl in TABLES:
            for rec, dig in raw_tables[tbl]:
                all_items.append((tbl, rec, dig))

        rng = random.Random(42)
        rng.shuffle(all_items)

        ooo_store = RecordStore()
        for tbl, rec, dig in all_items:
            self.assertEqual(ooo_store.apply(tbl, rec, dig).status, "accepted")
        ooo_engine = RenewalEngine(ooo_store)
        ooo_lines = [dumps_jsonl_line(ooo_engine.answer(q)) for q in questions]
        self.assertEqual(ooo_lines, fresh_lines)

        # 2. Partial load (base staff/tasks/agreements/access + 60% events), evaluate to populate cache,
        #    then apply remaining 40% out-of-order -> byte-identical
        base_items = []
        event_items = []
        for tbl, rec, dig in all_items:
            if tbl in ("staff", "tasks", "access") or (tbl == "documents" and rec.kind == "agreement"):
                base_items.append((tbl, rec, dig))
            else:
                event_items.append((tbl, rec, dig))

        split = int(len(event_items) * 0.6)
        inc_store = RecordStore()
        for tbl, rec, dig in base_items + event_items[:split]:
            inc_store.apply(tbl, rec, dig)

        inc_engine = RenewalEngine(inc_store)
        for q in questions:
            inc_engine.answer(q)

        for tbl, rec, dig in event_items[split:]:
            self.assertEqual(inc_store.apply(tbl, rec, dig).status, "accepted")

        inc_lines = [dumps_jsonl_line(inc_engine.answer(q)) for q in questions]
        self.assertEqual(inc_lines, fresh_lines)

    def test_selective_cache_invalidation_and_duplicate_no_recompute(self):
        store = _setup_fixture_store()
        engine = RenewalEngine(store)
        ledger = ReminderLedger()

        q_early = Question("q_e", "TW", "s_lead", "t1", parse_ts("2026-12-14T11:00+05:30"), "?")
        q_late = Question("q_l", "TW", "s_lead", "t1", parse_ts("2026-12-14T14:00+05:30"), "?")

        b_e = engine.evaluate(q_early)
        b_l = engine.evaluate(q_late)
        ledger.apply(b_e)
        ledger.apply(b_l)
        self.assertEqual(len(ledger.all_entries()), 1)
        orig_entry = ledger.get("TW", "t1")
        self.assertEqual(orig_entry.created_at, "2026-12-14T11:00+05:30")

        # Re-evaluating hits cache and preserves ledger timestamps
        engine.reset_stats()
        b_e2 = engine.evaluate(q_early)
        ledger.apply(b_e2)
        self.assertEqual(engine.cache_hits, 1)
        self.assertEqual(engine.recomputed, 0)
        self.assertEqual(ledger.get("TW", "t1"), orig_entry)

        # Duplicate record apply causes zero recomputations
        dup = Mail("m_dup", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"), "t", "arjun@tw.example", "desk@copperleaf.example", "H", "HOLD PN-N12 / 1", "delivered", ())
        self.assertEqual(store.apply("mail", dup).status, "accepted")
        engine.evaluate(q_early)
        engine.evaluate(q_late)

        engine.reset_stats()
        self.assertEqual(store.apply("mail", dup).status, "duplicate")
        engine.evaluate(q_early)
        engine.evaluate(q_late)
        self.assertEqual(engine.cache_hits, 2)
        self.assertEqual(engine.recomputed, 0)

        # New record at 12:30 invalidates q_late (14:00), NOT q_early (11:00)!
        new_mail = Mail("m_1230", "TW", "r1", parse_ts("2026-12-14T12:30+05:30"), "t", "arjun@tw.example", "other@copperleaf.example", "H", "HOLD PN-N12 / 1", "delivered", ())
        store.apply("mail", new_mail)
        engine.reset_stats()
        engine.evaluate(q_early)
        self.assertEqual(engine.cache_hits, 1)
        self.assertEqual(engine.recomputed, 0)
        engine.evaluate(q_late)
        self.assertEqual(engine.recomputed, 1)

        # Staff change invalidates the org
        store.apply("staff", Staff("s_new", "TW", "New", "new@tw.example", "staff", True))
        engine.reset_stats()
        engine.evaluate(q_early)
        self.assertEqual(engine.recomputed, 1)

    def test_cached_access_revoke_still_denies(self):
        store = _setup_fixture_store()
        engine = RenewalEngine(store)
        q = Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:00+05:30"), "?")
        self.assertIsNotNone(engine.answer(q)["agreement"])

        # Revoke at 11:30 <= 12:00 invalidates cached answer
        store.apply("access", Access("a_rev", "TW", "r1", parse_ts("2026-12-14T11:30+05:30"), "s_lead", "revoke"))
        denied = engine.answer(q)
        self.assertEqual(
            denied,
            {"q": "q1", "agreement": None, "price": None, "approval": None, "followup": None, "next": None},
        )


if __name__ == "__main__":
    unittest.main()
