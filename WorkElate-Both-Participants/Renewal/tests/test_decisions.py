"""Boundary, acceptance, trace, and draft tests for WorkElate Renewal."""
from pathlib import Path
import unittest

from renewal.drafts import build_leena_brief, build_supplier_draft
from renewal.engine import RenewalEngine
from renewal.loader import load_questions
from renewal.models import (
    Access,
    Chat,
    Document,
    Handoff,
    Mail,
    Policy,
    Question,
    Reminder,
    Signoff,
    Staff,
    Task,
)
from renewal.store import RecordStore
from renewal.timeutil import parse_ts
from renewal.trace import ITEM_LABELS, build_trace, format_trace_text


def _setup_fixture_store() -> RecordStore:
    store = RecordStore()
    store.apply("staff", Staff("s_lead", "TW", "Leena", "leena@tw.example", "lead", True))
    store.apply("staff", Staff("s_buyer", "TW", "Arjun", "arjun@tw.example", "buyer", True))
    store.apply("staff", Staff("s_backup", "TW", "Nisha", "nisha@tw.example", "backup", True))
    store.apply("staff", Staff("s_vp", "TW", "Vikram", "vikram@tw.example", "vp", True))
    store.apply("staff", Staff("s_vp_old", "TW", "OldVP", "oldvp@tw.example", "vp", True))
    store.apply("staff", Staff("s_fin", "TW", "Neha", "neha@tw.example", "finance", True))

    store.apply("access", Access("a_lead", "TW", "r1", parse_ts("2026-12-14T08:00+05:30"), "s_lead", "grant"))
    store.apply(
        "tasks",
        Task(
            id="t1",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T10:00+05:30"),
            source="d_src",
            origin="m0",
            owner="s_buyer",
            due=parse_ts("2026-12-14T15:30+05:30"),
            title="Hold buses",
            summary="Summary",
        ),
    )
    store.apply(
        "documents",
        Document(
            id="d_src",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T08:30+05:30"),
            kind="agreement",
            title="Agreement",
            author="s_buyer",
            docket="dk0",
            parent=None,
            status="signed",
            effective=parse_ts("2026-12-14T08:30+05:30"),
            text=(
                "Schedule PN-N12.\n"
                "Fleet | INR 4,00,000 | month\n"
                "Only offers from kavya@copperleaf.example count.\n"
                "Write to desk@copperleaf.example before 2026-12-14T17:00+05:30 to keep 12 buses."
            ),
        ),
    )
    store.apply(
        "policy",
        Policy(
            id="p1",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T09:00+05:30"),
            vp="s_vp",
            finance="s_fin",
            max_bps=600,
            year_one_limit=5800000,
            note="Keep spending limit private",
        ),
    )
    return store


class BoundaryDecisionTests(unittest.TestCase):
    def test_access_ends_equal_to_question_time_blocked_and_redacted(self):
        store = _setup_fixture_store()
        store.apply(
            "documents",
            Document(
                id="q_secret",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:00+05:30"),
                kind="quotation",
                title="Quote",
                author=None,
                docket="dkq",
                parent="d_src",
                status="issued",
                effective=parse_ts("2026-12-14T11:00+05:30"),
                text="Fleet | INR 4,50,000 | month\nSECRET_QUOTE_MARKER",
                revision=1,
                lot="PN-N12",
                access_ends=parse_ts("2026-12-14T13:00+05:30"),
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_q",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:05+05:30"),
                thread="th1",
                sender="kavya@copperleaf.example",
                to="leena@tw.example",
                subject="Quote",
                body="Attached",
                delivery="received",
                files=("q_secret",),
            ),
        )
        engine = RenewalEngine(store)
        # Before access_ends: visible
        b_ok = engine.evaluate(Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:59+05:30"), "?"))
        self.assertEqual(b_ok.output["price"]["quote"], "q_secret")

        # Exactly at access_ends: blocked & contents never exposed in trace
        b_blk = engine.evaluate(Question("q2", "TW", "s_lead", "t1", parse_ts("2026-12-14T13:00+05:30"), "?"))
        self.assertIsNone(b_blk.output["price"])
        trace = build_trace(b_blk)
        txt = format_trace_text(trace)
        self.assertIn("ACCESS_ENDED", txt)
        self.assertNotIn("SECRET_QUOTE_MARKER", txt)
        self.assertNotIn("4,50,000", txt)

    def test_mail_cutoff_and_before_task_and_exact_due(self):
        store = _setup_fixture_store()
        # Before task creation -> not a receipt
        store.apply(
            "mail",
            Mail(
                id="m_before",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T09:59+05:30"),
                thread="th1",
                sender="arjun@tw.example",
                to="desk@copperleaf.example",
                subject="Hold",
                body="HOLD PN-N12 / early",
                delivery="delivered",
                files=(),
            ),
        )
        # At exact cutoff -> not a receipt
        store.apply(
            "mail",
            Mail(
                id="m_cut",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T17:00+05:30"),
                thread="th2",
                sender="arjun@tw.example",
                to="desk@copperleaf.example",
                subject="Hold",
                body="HOLD PN-N12 / at cutoff",
                delivery="delivered",
                files=(),
            ),
        )
        engine = RenewalEngine(store)
        res = engine.answer(Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T17:00+05:30"), "?"))
        self.assertIsNone(res["followup"]["receipt"])
        self.assertEqual(res["followup"]["state"], "expired")
        self.assertEqual(res["next"]["action"], "escalate")

        # Delivery exactly at due time -> kept
        store.apply(
            "mail",
            Mail(
                id="m_due",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T15:30+05:30"),
                thread="th3",
                sender="arjun@tw.example",
                to="desk@copperleaf.example",
                subject="Hold",
                body="HOLD PN-N12 / on due",
                delivery="delivered",
                files=(),
            ),
        )
        res2 = engine.answer(Question("q2", "TW", "s_lead", "t1", parse_ts("2026-12-14T16:00+05:30"), "?"))
        self.assertEqual(res2["followup"]["receipt"], "m_due")
        self.assertEqual(res2["followup"]["state"], "kept")
        self.assertEqual(res2["next"]["action"], "closed")

    def test_exact_limit_vs_slightly_over_rounding_down(self):
        # current = 4,800,000; max_bps = 600 -> 6% = 288,000; year_one_limit = 5,800,000
        store = _setup_fixture_store()
        # Quote 1: exactly at max_bps (5,088,000 => increase 288,000 => 600 bps exact) and year_one = 5,800,000 exact
        store.apply(
            "documents",
            Document(
                id="q_exact",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:00+05:30"),
                kind="quotation",
                title="Q1",
                author=None,
                docket="dkq1",
                parent="d_src",
                status="issued",
                effective=parse_ts("2026-12-14T11:00+05:30"),
                text="Fleet | INR 50,88,000 | year\nMobilisation | INR 7,12,000 | once",
                revision=1,
                lot="PN-N12",
            ),
        )
        store.apply(
            "mail",
            Mail("mq1", "TW", "r1", parse_ts("2026-12-14T11:01+05:30"), "t1", "kavya@copperleaf.example", "leena@tw.example", "Q1", "b", "received", ("q_exact",)),
        )
        engine = RenewalEngine(store)
        r1 = engine.answer(Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T11:30+05:30"), "?"))
        self.assertEqual(r1["price"]["bps"], 600)
        self.assertEqual(r1["price"]["year_one"], 5800000)
        self.assertFalse(r1["approval"]["over_limit"])

        # Quote 2: increase = 288,100 -> 10000 * 288100 / 4800000 = 600.2083... -> rounds down to 600 bps,
        # YET exact ratio > max_bps * current, so over_limit MUST be True!
        store.apply(
            "documents",
            Document(
                id="q_over",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T12:00+05:30"),
                kind="quotation",
                title="Q2",
                author=None,
                docket="dkq2",
                parent="d_src",
                status="issued",
                effective=parse_ts("2026-12-14T12:00+05:30"),
                text="Fleet | INR 50,88,100 | year\nMobilisation | INR 0 | once",
                revision=2,
                lot="PN-N12",
            ),
        )
        store.apply(
            "mail",
            Mail("mq2", "TW", "r1", parse_ts("2026-12-14T12:01+05:30"), "t2", "kavya@copperleaf.example", "leena@tw.example", "Q2", "b", "received", ("q_over",)),
        )
        r2 = engine.answer(Question("q2", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:30+05:30"), "?"))
        self.assertEqual(r2["price"]["bps"], 600)
        self.assertTrue(r2["approval"]["over_limit"])

    def test_negative_and_positive_half_rounding_in_price(self):
        # Set current = 2,000,000? Wait: use Fleet | INR 2,000 | year => 10000 * 1 / 2000 = 5;
        # For half rounding: current = 20,000 -> 10000 * inc / 20000 = inc / 2.
        # inc = +1 -> +0.5 -> +1; inc = -1 -> -0.5 -> -1!
        store = _setup_fixture_store()
        store.apply(
            "documents",
            Document(
                id="d_small",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T09:00+05:30"),
                kind="agreement",
                title="Small",
                author="s_buyer",
                docket="dks",
                parent=None,
                status="signed",
                effective=parse_ts("2026-12-14T09:00+05:30"),
                text=(
                    "Schedule SM-1.\n"
                    "Fleet | INR 20,000 | year\n"
                    "Only offers from kavya@copperleaf.example count.\n"
                    "Write to desk@copperleaf.example before 2026-12-14T17:00+05:30 to keep."
                ),
            ),
        )
        store.apply(
            "tasks",
            Task("t_sm", "TW", "r1", parse_ts("2026-12-14T10:00+05:30"), "d_small", "m0", "s_buyer", parse_ts("2026-12-14T15:30+05:30"), "Small", "s"),
        )
        store.apply(
            "documents",
            Document("q_pos", "TW", "r1", parse_ts("2026-12-14T11:00+05:30"), "quotation", "QP", None, "dk1", "d_small", "issued", parse_ts("2026-12-14T11:00+05:30"), "Fleet | INR 20,001 | year", 1, "SM-1"),
        )
        store.apply(
            "documents",
            Document("q_neg", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"), "quotation", "QN", None, "dk2", "d_small", "issued", parse_ts("2026-12-14T12:00+05:30"), "Fleet | INR 19,999 | year", 2, "SM-1"),
        )
        store.apply("mail", Mail("mp", "TW", "r1", parse_ts("2026-12-14T11:01+05:30"), "th", "kavya@copperleaf.example", "leena@tw.example", "P", "b", "received", ("q_pos",)))
        store.apply("mail", Mail("mn", "TW", "r1", parse_ts("2026-12-14T12:01+05:30"), "th", "kavya@copperleaf.example", "leena@tw.example", "N", "b", "received", ("q_neg",)))
        engine = RenewalEngine(store)
        rp = engine.answer(Question("qp", "TW", "s_lead", "t_sm", parse_ts("2026-12-14T11:30+05:30"), "?"))
        rn = engine.answer(Question("qn", "TW", "s_lead", "t_sm", parse_ts("2026-12-14T12:30+05:30"), "?"))
        self.assertEqual(rp["price"]["bps"], 1)
        self.assertEqual(rn["price"]["bps"], -1)

    def test_riders_mail_handoffs_lead_pause_and_signoffs(self):
        store = _setup_fixture_store()
        # Draft and not-yet-effective riders ignored
        store.apply("documents", Document("r_draft", "TW", "r1", parse_ts("2026-12-14T10:00+05:30"), "amendment", "R", None, "d1", "d_src", "draft", parse_ts("2026-12-14T10:00+05:30"), "Standby vehicles | INR 10,000 | month", series="B"))
        store.apply("documents", Document("r_future_eff", "TW", "r1", parse_ts("2026-12-14T10:00+05:30"), "amendment", "R", None, "d2", "d_src", "signed", parse_ts("2026-12-15T00:00+05:30"), "Standby vehicles | INR 20,000 | month", series="F"))
        # Lookalike sender domain, wrong lot suffix, draft quote, wrong desk, bounced, draft mail
        store.apply("documents", Document("q_ok", "TW", "r1", parse_ts("2026-12-14T11:00+05:30"), "quotation", "Q", None, "d3", "d_src", "issued", parse_ts("2026-12-14T11:00+05:30"), "Fleet | INR 4,20,000 | month", 1, "PN-N12"))
        store.apply("documents", Document("q_badlot", "TW", "r1", parse_ts("2026-12-14T11:05+05:30"), "quotation", "Q", None, "d4", "d_src", "issued", parse_ts("2026-12-14T11:05+05:30"), "Fleet | INR 4,10,000 | month", 2, "PN-N12-B"))
        store.apply("documents", Document("q_lookalike", "TW", "r1", parse_ts("2026-12-14T11:10+05:30"), "quotation", "Q", None, "d5", "d_src", "issued", parse_ts("2026-12-14T11:10+05:30"), "Fleet | INR 4,00,000 | month", 3, "PN-N12"))
        store.apply("mail", Mail("m_ok", "TW", "r1", parse_ts("2026-12-14T11:15+05:30"), "t", "kavya@copperleaf.example", "leena@tw.example", "Q", "b", "received", ("q_ok",)))
        store.apply("mail", Mail("m_badlot", "TW", "r1", parse_ts("2026-12-14T11:16+05:30"), "t", "kavya@copperleaf.example", "leena@tw.example", "Q", "b", "received", ("q_badlot",)))
        store.apply("mail", Mail("m_look", "TW", "r1", parse_ts("2026-12-14T11:17+05:30"), "t", "kavya@copperleaf-freight.example", "leena@tw.example", "Q", "b", "received", ("q_lookalike",)))
        # Signoff on another quote and by old VP
        store.apply("signoffs", Signoff("so_other", "TW", "r1", parse_ts("2026-12-14T11:20+05:30"), "q_badlot", "s_fin", "cleared"))
        store.apply("signoffs", Signoff("so_oldvp", "TW", "r1", parse_ts("2026-12-14T11:21+05:30"), "q_ok", "s_vp_old", "approved"))
        # Proposed handoff (ignored), paused then lifted by VP chat
        store.apply("handoffs", Handoff("h_prop", "TW", "r1", parse_ts("2026-12-14T11:25+05:30"), "t1", "s_backup", "proposed"))
        store.apply("chat", Chat("c_pause", "TW", "r1", parse_ts("2026-12-14T11:30+05:30"), "s_vp", "Pause supplier contact until review", "t1"))
        store.apply("chat", Chat("c_lift", "TW", "r1", parse_ts("2026-12-14T11:40+05:30"), "s_vp", "Resume contact", "t1"))
        # Bounced, draft, wrong desk outgoing mails
        store.apply("mail", Mail("m_bnc", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"), "t2", "arjun@tw.example", "desk@copperleaf.example", "H", "HOLD PN-N12 / 1", "bounced", ()))
        store.apply("mail", Mail("m_dft", "TW", "r1", parse_ts("2026-12-14T12:01+05:30"), "t2", "arjun@tw.example", "desk@copperleaf.example", "H", "HOLD PN-N12 / 1", "draft", ()))
        store.apply("mail", Mail("m_wd", "TW", "r1", parse_ts("2026-12-14T12:02+05:30"), "t2", "arjun@tw.example", "other@copperleaf.example", "H", "HOLD PN-N12 / 1", "delivered", ()))

        engine = RenewalEngine(store)
        # While paused at 11:35 -> no supplier draft!
        b_paused = engine.evaluate(Question("qp", "TW", "s_lead", "t1", parse_ts("2026-12-14T11:35+05:30"), "?"))
        self.assertTrue(b_paused.output["approval"]["paused"])
        self.assertEqual(b_paused.output["next"]["action"], "pause_contact")
        self.assertIsNone(build_supplier_draft(b_paused))

        # After pause lifted at 12:10 -> request_hold + supplier draft with NO private terms!
        b_resumed = engine.evaluate(Question("qr", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:10+05:30"), "?"))
        self.assertFalse(b_resumed.output["approval"]["paused"])
        self.assertEqual(b_resumed.output["agreement"]["riders"], [])
        self.assertEqual(b_resumed.output["price"]["quote"], "q_ok")
        self.assertEqual(b_resumed.output["followup"]["owner"], "s_buyer")
        self.assertIsNone(b_resumed.output["followup"]["receipt"])
        draft = build_supplier_draft(b_resumed)
        self.assertIsNotNone(draft)
        self.assertEqual(draft.to, "desk@copperleaf.example")
        self.assertTrue(draft.body.startswith("HOLD PN-N12 / "))
        for forbidden in ("4,20,000", "4,00,000", "50,40,000", "600", "5800000", "Keep spending limit private", "approved", "cleared"):
            self.assertNotIn(forbidden, draft.body)

        # Trace checks
        trace = build_trace(b_resumed)
        for sec in trace.sections:
            for item in sec.items:
                self.assertIn(item.label, ITEM_LABELS)
        reasons = {r.reason for sec in trace.sections for r in sec.rejections}
        self.assertTrue({"DRAFT", "NOT_EFFECTIVE", "WRONG_LOT", "WRONG_SENDER", "SIGNOFF_OTHER_QUOTE", "OLD_VP", "PROPOSAL_ONLY", "BOUNCED", "WRONG_DESK"} <= reasons)

        # Brief checks
        brief = build_leena_brief(b_resumed, trace)
        self.assertIn("q_ok", brief)

        # Now Arjun sends valid hold at 12:20, AND THEN ownership changes to Nisha at 12:30 -> still counts!
        store.apply("mail", Mail("m_arjun_sent", "TW", "r1", parse_ts("2026-12-14T12:20+05:30"), "t3", "arjun@tw.example", "desk@copperleaf.example", "H", "HOLD PN-N12 / buses", "delivered", ()))
        store.apply("handoffs", Handoff("h_acc", "TW", "r1", parse_ts("2026-12-14T12:30+05:30"), "t1", "s_backup", "accepted"))
        r_after = engine.answer(Question("qa", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:35+05:30"), "?"))
        self.assertEqual(r_after["followup"]["owner"], "s_backup")
        self.assertEqual(r_after["followup"]["handoff"], "h_acc")
        self.assertEqual(r_after["followup"]["receipt"], "m_arjun_sent")
        self.assertEqual(r_after["followup"]["state"], "kept")

    def test_lead_send_counts_when_granted(self):
        store = _setup_fixture_store()
        store.apply("mail", Mail("m_lead", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"), "t1", "leena@tw.example", "desk@copperleaf.example", "H", "HOLD PN-N12 / by lead", "delivered", ()))
        engine = RenewalEngine(store)
        res = engine.answer(Question("ql", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:05+05:30"), "?"))
        self.assertEqual(res["followup"]["receipt"], "m_lead")
        self.assertEqual(res["followup"]["state"], "kept")

    def test_pilot_acceptance_fixture_x29e267e6f08b(self):
        pilot = Path(__file__).resolve().parent.parent / "data" / "1000" / "renewal"
        store = RecordStore.from_folder(pilot)
        qs = {q.id: q for q in load_questions(pilot)}
        q = qs["x29e267e6f08b"]
        engine = RenewalEngine(store)
        ans = engine.answer(q)

        self.assertEqual(ans["agreement"]["source"], "xe0bab9171b00")
        self.assertEqual(ans["agreement"]["riders"], ["xf193cf1f065f"])
        self.assertEqual(ans["agreement"]["original"], 4800000)
        self.assertEqual(ans["agreement"]["current"], 5280000)
        self.assertEqual(ans["price"]["quote"], "xd45d4a1e193d")
        self.assertEqual(ans["price"]["letter"], "x644f190f879f")
        self.assertEqual(ans["price"]["annual"], 5808000)
        self.assertEqual(ans["price"]["increase"], 528000)
        self.assertEqual(ans["price"]["bps"], 1000)
        self.assertEqual(ans["price"]["year_one"], 5928000)
        self.assertTrue(ans["approval"]["over_limit"])
        self.assertFalse(ans["approval"]["cleared"])
        self.assertEqual(ans["followup"]["state"], "overdue")
        self.assertEqual(ans["next"]["action"], "request_hold")
        self.assertEqual(ans["next"]["reminder"], "keep")
        self.assertEqual(ans["next"]["ledger"], "x414554e45b39")


if __name__ == "__main__":
    unittest.main()
