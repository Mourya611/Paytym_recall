"""Comprehensive automated test suite verifying Edge Cases E01-E72.

All tests execute directly against the real `RecordStore`, `Snapshot`,
`RenewalEngine`, `ReminderLedger`, `RenewalWorkspaceService`, and
`ConversationalAssistantService` implementations.

Where a boundary scenario does not appear in a single isolated combination in
the static Pilot/Rollout files, this file constructs an isolated
`SYNTHETIC TEST FIXTURE` (never treated as real challenge data), while also
asserting real Pilot/Rollout evidence where applicable.
"""
from datetime import datetime
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.models.schemas import AssistantChatRequest
from backend.app.services.assistant_service import ConversationalAssistantService
from backend.app.services.workspace import EvidenceAccessDeniedError, RenewalWorkspaceService
from renewal.booking import evaluate_booking_quantities
from renewal.engine import RenewalEngine
from renewal.ledger import ReminderLedger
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
from renewal.trace import build_trace

PILOT_DIR = ROOT / "data" / "1000" / "renewal"


def _synthetic_base_store() -> RecordStore:
    """SYNTHETIC TEST FIXTURE: clean single-room org TW baseline at 10:00."""
    st = RecordStore()
    st.apply("staff", Staff("s_lead", "TW", "Leena", "leena@tw.example", "lead", True))
    st.apply("staff", Staff("s_buyer", "TW", "Arjun", "arjun@tw.example", "buyer", True))
    st.apply("staff", Staff("s_backup", "TW", "Nisha", "nisha@tw.example", "backup", True))
    st.apply("staff", Staff("s_analyst", "TW", "Kavya", "kavya@tw.example", "analyst", True))
    st.apply("staff", Staff("s_vp", "TW", "Vikram", "vikram@tw.example", "vp", True))
    st.apply("staff", Staff("s_vp_old", "TW", "OldVP", "oldvp@tw.example", "vp", True))
    st.apply("staff", Staff("s_fin", "TW", "Neha", "neha@tw.example", "finance", True))

    st.apply("access", Access("a1", "TW", "r1", parse_ts("2026-12-14T08:00+05:30"), "s_lead", "grant"))
    st.apply(
        "tasks",
        Task(
            id="t1",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T10:00+05:30"),
            source="d_ag",
            origin="m0",
            owner="s_buyer",
            due=parse_ts("2026-12-14T15:30+05:30"),
            title="Pune / Copperleaf / Hold buses",
            summary="Hold 12 buses before cutoff",
        ),
    )
    st.apply(
        "documents",
        Document(
            id="d_ag",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T08:30+05:30"),
            kind="agreement",
            title="Pune / Copperleaf / Night shift renewal",
            author="s_buyer",
            docket="dk0",
            parent=None,
            status="signed",
            effective=parse_ts("2026-12-14T08:30+05:30"),
            text=(
                "Schedule PN-N12.\n"
                "Fleet | INR 4,00,000 | month\n"
                "Historical fit-out | INR 90,000 | once\n"
                "Refundable deposit | INR 1,25,000 | once\n"
                "Only offers from kavya@supplier.example count.\n"
                "Write to desk@supplier.example before 2026-12-14T17:00+05:30 to keep 12 buses available."
            ),
        ),
    )
    st.apply(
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
            note="Keep internal limit private",
        ),
    )
    return st


def _q(at_str: str, qid: str = "q_test", viewer: str = "s_lead", org: str = "TW", task: str = "t1") -> Question:
    return Question(id=qid, org=org, viewer=viewer, task=task, at=parse_ts(at_str), text="Check status")


class EdgeCaseSuiteE01ToE72(unittest.TestCase):
    """Automated verification mapping E01-E72 across all eight categories."""

    # ------------------------------------------------------------------
    # A. Temporal and snapshot edge cases (E01-E09)
    # ------------------------------------------------------------------
    def test_E01_E09_temporal_and_snapshot(self):
        store = _synthetic_base_store()
        # Future quote at 16:30 + quote arriving exactly at 16:00
        store.apply(
            "documents",
            Document(
                id="q_exact",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T16:00+05:30"),
                kind="quotation",
                title="Quote r1",
                author=None,
                docket="dk1",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T16:00+05:30"),
                text="Fleet | INR 50,00,000 | year",
                revision=1,
                lot="PN-N12",
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_q_exact",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T16:00+05:30"),
                thread="th1",
                sender="kavya@supplier.example",
                to="leena@tw.example",
                subject="Offer r1",
                body="Attached r1",
                delivery="received",
                files=("q_exact",),
            ),
        )
        # Future quote at 16:30 (out-of-order insertion relative to earlier timestamps handled by store)
        store.apply(
            "documents",
            Document(
                id="q_future",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T16:30+05:30"),
                kind="quotation",
                title="Quote r2",
                author=None,
                docket="dk1",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T16:30+05:30"),
                text="Fleet | INR 52,00,000 | year",
                revision=2,
                lot="PN-N12",
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_q_future",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T16:30+05:30"),
                thread="th1",
                sender="kavya@supplier.example",
                to="leena@tw.example",
                subject="Offer r2",
                body="Attached r2",
                delivery="received",
                files=("q_future",),
            ),
        )
        # E03 / E04: Signed amendment effective at 18:00 (future effective), plus earlier signed effective at 12:00
        store.apply(
            "documents",
            Document(
                id="amd_eff",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:00+05:30"),
                kind="amendment",
                title="Rider B active",
                author="s_buyer",
                docket="dk0",
                parent="d_ag",
                status="signed",
                effective=parse_ts("2026-12-14T12:00+05:30"),
                text="Standby vehicles | INR 20,000 | month",
                series="B",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="amd_future_eff",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T13:00+05:30"),
                kind="amendment",
                title="Rider B future effective",
                author="s_buyer",
                docket="dk0",
                parent="d_ag",
                status="signed",
                effective=parse_ts("2026-12-14T18:00+05:30"),
                text="Standby vehicles | INR 50,000 | month",
                series="B",
            ),
        )

        # E05: Out-of-order mail at 12:30 applied after 16:30 mail
        store.apply(
            "mail",
            Mail(
                id="m_q_out_of_order",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T12:30+05:30"),
                thread="th0",
                sender="kavya@supplier.example",
                to="leena@tw.example",
                subject="Early confirmation",
                body="Inbound note",
                delivery="received",
                files=(),
            ),
        )

        eng = RenewalEngine(store)
        b_1600 = eng.evaluate(_q("2026-12-14T16:00+05:30"))
        with self.subTest("E01 future record excluded"):
            self.assertNotIn("q_future", [d.id for d in b_1600.snapshot.documents])
            self.assertEqual(b_1600.price.quote_id, "q_exact")
        with self.subTest("E02 record at exact question timestamp included"):
            self.assertIn("q_exact", [d.id for d in b_1600.snapshot.documents])
            self.assertIn("m_q_exact", [m.id for m in b_1600.snapshot.mail])
        with self.subTest("E03 & E04 signed future-effective amendment ignored; previous active rider kept"):
            self.assertEqual(b_1600.agreement.riders, ("amd_eff",))
            self.assertEqual(b_1600.agreement.current, 4800000 + 240000)
        with self.subTest("E05 event timestamp order beats insertion order"):
            mail_ids = [m.id for m in b_1600.snapshot.mail]
            self.assertEqual(mail_ids, ["m_q_out_of_order", "m_q_exact"])

        # E06 & E07: Booking email exactly at cutoff (17:00) and after cutoff (17:05)
        store.apply(
            "mail",
            Mail(
                id="m_at_cutoff",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T17:00+05:30"),
                thread="th2",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Hold at 17:00",
                body="HOLD PN-N12 / Keep buses",
                delivery="delivered",
                files=(),
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_after_cutoff",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T17:05+05:30"),
                thread="th2",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Hold after 17:00",
                body="HOLD PN-N12 / Keep buses",
                delivery="delivered",
                files=(),
            ),
        )
        b_1710 = eng.evaluate(_q("2026-12-14T17:10+05:30"))
        with self.subTest("E06 email exactly at cutoff does not qualify"):
            self.assertIsNone(b_1710.followup.receipt_id)
        with self.subTest("E07 email after cutoff does not qualify"):
            self.assertEqual(b_1710.followup.state, "expired")
            self.assertEqual(b_1710.next_action.action, "escalate")

        # E08: Quotation access_ends exclusive end rule at exact timestamp
        store.apply(
            "documents",
            Document(
                id="q_expiring",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T16:10+05:30"),
                kind="quotation",
                title="Quote expiring",
                author=None,
                docket="dk2",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T16:10+05:30"),
                text="Fleet | INR 51,00,000 | year",
                revision=3,
                lot="PN-N12",
                access_ends=parse_ts("2026-12-14T16:40+05:30"),
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_exp",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T16:12+05:30"),
                thread="th1",
                sender="kavya@supplier.example",
                to="leena@tw.example",
                subject="Offer r3",
                body="Attached r3",
                delivery="received",
                files=("q_expiring",),
            ),
        )
        with self.subTest("E08 access_ends equal to question time is blocked"):
            self.assertEqual(eng.evaluate(_q("2026-12-14T16:39+05:30")).price.quote_id, "q_expiring")
            self.assertEqual(eng.evaluate(_q("2026-12-14T16:40+05:30")).price.quote_id, "q_future")

        # E09: Access revoked at exact question timestamp
        store.apply("access", Access("a_rev", "TW", "r1", parse_ts("2026-12-14T16:45+05:30"), "s_lead", "revoke"))
        with self.subTest("E09 revoked grant at exact timestamp denies access"):
            b_rev = eng.evaluate(_q("2026-12-14T16:45+05:30"))
            self.assertFalse(b_rev.snapshot.granted)
            self.assertEqual(b_rev.snapshot.deny_reason, "ACCESS_REVOKED")

    # ------------------------------------------------------------------
    # B. Agreement edge cases (E10-E15)
    # ------------------------------------------------------------------
    def test_E10_E15_agreement_versioning(self):
        store = _synthetic_base_store()
        # Multiple signed versions in series S1 + earlier unsigned draft + another parent contract
        store.apply(
            "documents",
            Document(
                id="amd_s1_old",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:30+05:30"),
                kind="amendment",
                title="Rider S1 v1",
                author="s_buyer",
                docket="dk",
                parent="d_ag",
                status="signed",
                effective=parse_ts("2026-12-14T10:30+05:30"),
                text="Standby vehicles | INR 50,000 | month",
                series="S1",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="amd_s1_new",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:30+05:30"),
                kind="amendment",
                title="Rider S1 v2",
                author="s_buyer",
                docket="dk",
                parent="d_ag",
                status="signed",
                effective=parse_ts("2026-12-14T11:30+05:30"),
                text="Standby vehicles | INR 30,000 | month",
                series="S1",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="amd_other_parent",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T12:00+05:30"),
                kind="amendment",
                title="Other contract rider (looks like Rider S1)",
                author="s_buyer",
                docket="dk",
                parent="d_other_contract",
                status="signed",
                effective=parse_ts("2026-12-14T12:00+05:30"),
                text="Standby vehicles | INR 90,000 | month",
                series="S1",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="amd_draft",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T12:15+05:30"),
                kind="amendment",
                title="Draft Rider S1 v3",
                author="s_buyer",
                docket="dk",
                parent="d_ag",
                status="draft",
                effective=parse_ts("2026-12-14T12:15+05:30"),
                text="Standby vehicles | INR 99,000 | month",
                series="S1",
            ),
        )
        # Wrong-lot hold email (E15)
        store.apply(
            "mail",
            Mail(
                id="m_wrong_lot",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T14:00+05:30"),
                thread="th_h",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Hold wrong lot",
                body="HOLD PN-N99 / Reserve buses",
                delivery="delivered",
                files=(),
            ),
        )

        eng = RenewalEngine(store)
        b = eng.evaluate(_q("2026-12-14T14:30+05:30"))
        with self.subTest("E10 latest signed effective version per series selected"):
            self.assertEqual(b.agreement.riders, ("amd_s1_new",))
        with self.subTest("E11 different parent amendment excluded"):
            self.assertTrue(any(r.record_id == "amd_other_parent" and r.reason == "OTHER_PARENT" for r in b.agreement.rejections))
        with self.subTest("E12 unsigned/draft amendment excluded"):
            self.assertTrue(any(r.record_id == "amd_draft" and r.reason == "DRAFT" for r in b.agreement.rejections))
        with self.subTest("E13 parent/series relationships govern over title"):
            self.assertNotIn("amd_other_parent", b.agreement.riders)
        with self.subTest("E14 historical fit-out and refundable deposit excluded from current annual"):
            # Base Fleet 48L + Rider S1 v2 Standby 3.6L = 51.6L (excludes fit-out 90k & deposit 125k)
            self.assertEqual(b.agreement.original, 4800000)
            self.assertEqual(b.agreement.current, 5160000)
        with self.subTest("E15 mismatched agreement lot rejects hold email"):
            self.assertIsNone(b.followup.receipt_id)
            self.assertTrue(any(r.record_id == "m_wrong_lot" and r.reason == "BAD_PREFIX" for r in b.followup.rejections))

    # ------------------------------------------------------------------
    # C. Pricing edge cases (E16-E27)
    # ------------------------------------------------------------------
    def test_E16_E27_pricing_calculations(self):
        store = _synthetic_base_store()
        # Service credit rider reducing baseline by INR 1,20,000/yr + standby +2,40,000/yr -> net current 49,20,000 (E25)
        store.apply(
            "documents",
            Document(
                id="amd_credit",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T09:00+05:30"),
                kind="amendment",
                title="Rider C",
                author="s_buyer",
                docket="dk",
                parent="d_ag",
                status="signed",
                effective=parse_ts("2026-12-14T09:00+05:30"),
                text="Standby vehicles | INR 20,000 | month\nService credit | INR 10,000 | month",
                series="C",
            ),
        )
        # r1 lower rev, r2 repeated twice from valid sender, r3 wrong sender, r4 wrong lot, r5 future effective
        store.apply(
            "documents",
            Document(
                id="q1",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:00+05:30"),
                kind="quotation",
                title="Quote r1",
                author=None,
                docket="dkq",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T10:00+05:30"),
                text="Fleet | INR 50,00,000 | year",
                revision=1,
                lot="PN-N12",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="q2",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:30+05:30"),
                kind="quotation",
                title="Quote r2",
                author=None,
                docket="dkq",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T10:30+05:30"),
                text=(
                    "Prices exclude taxes.\n"
                    "Optional GPS | INR 9,500 | month\n"
                    "Refundable deposit | INR 2,00,000 | once\n"
                    "Mobilisation | INR 1,20,000 | once\n"
                    "Fleet | INR 4,00,000 | month\n"
                    "Dispatch | INR 25,000 | month"
                ),  # Monthly mixed: (4,00,000 + 25,000)*12 = 51,00,000; Mob = 1,20,000 -> Year1 = 52,20,000
                revision=2,
                lot="PN-N12",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="q_wrong_lot",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:00+05:30"),
                kind="quotation",
                title="Quote wrong lot r9",
                author=None,
                docket="dkq",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T11:00+05:30"),
                text="Fleet | INR 99,00,000 | year",
                revision=9,
                lot="OTHER-LOT",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="q_future_eff",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T11:10+05:30"),
                kind="quotation",
                title="Quote future eff r10",
                author=None,
                docket="dkq",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T18:00+05:30"),
                text="Fleet | INR 99,00,000 | year",
                revision=10,
                lot="PN-N12",
            ),
        )

        # Deliveries
        for mid, ts, snd, files in (
            ("m_r1", "2026-12-14T10:15+05:30", "kavya@supplier.example", ("q1",)),
            ("m_r2_a", "2026-12-14T10:40+05:30", "kavya@supplier.example", ("q2",)),
            ("m_r2_b", "2026-12-14T10:50+05:30", "kavya@supplier.example", ("q2",)),
            ("m_wrong_sender", "2026-12-14T11:05+05:30", "lookalike@supplier-freight.example", ("q1",)),
            ("m_wrong_lot_fut", "2026-12-14T11:15+05:30", "kavya@supplier.example", ("q_wrong_lot", "q_future_eff")),
        ):
            store.apply(
                "mail",
                Mail(
                    id=mid,
                    org="TW",
                    room="r1",
                    at=parse_ts(ts),
                    thread="th_p",
                    sender=snd,
                    to="leena@tw.example",
                    subject=mid,
                    body="Offer",
                    delivery="received",
                    files=files,
                ),
            )

        eng = RenewalEngine(store)
        b = eng.evaluate(_q("2026-12-14T12:00+05:30"))
        with self.subTest("E16 highest eligible revision selected"):
            self.assertEqual(b.price.quote_id, "q2")
        with self.subTest("E17 most recent qualifying email cited as letter"):
            self.assertEqual(b.price.letter_id, "m_r2_b")
        with self.subTest("E18 wrong sender rejected"):
            self.assertTrue(any(r.record_id == "m_wrong_sender" and r.reason == "WRONG_SENDER" for r in b.price.rejections))
        with self.subTest("E19 wrong lot excluded"):
            self.assertTrue(any(r.record_id == "q_wrong_lot" and r.reason == "WRONG_LOT" for r in b.price.rejections))
        with self.subTest("E20 future-effective quotation excluded"):
            self.assertTrue(any(r.record_id == "q_future_eff" and r.reason == "NOT_EFFECTIVE" for r in b.price.rejections))
        with self.subTest("E21-E25 GPS/deposits excluded, Mobilisation only year_one, monthly normalized, credits/standby applied"):
            self.assertEqual(b.agreement.current, 4920000)
            self.assertEqual(b.price.annual, 5100000)
            self.assertEqual(b.price.year_one, 5220000)
            self.assertEqual(b.price.increase, 180000)
            # 10000 * 180000 / 4920000 = 365.85 -> 366 bps
            self.assertEqual(b.price.bps, 366)

        # E26 & E27: Negative increase + half-away-from-zero rounding on odd fraction
        store.apply(
            "documents",
            Document(
                id="q_neg",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T13:00+05:30"),
                kind="quotation",
                title="Quote r12 discount",
                author=None,
                docket="dkq",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T13:00+05:30"),
                text="Fleet | INR 49,19,754 | year",  # increase = -246; 10000*-246/4920000 = -0.5 -> -1 bps!
                revision=12,
                lot="PN-N12",
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_neg",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T13:05+05:30"),
                thread="th_p",
                sender="kavya@supplier.example",
                to="leena@tw.example",
                subject="Discount",
                body="Attached r12",
                delivery="received",
                files=("q_neg",),
            ),
        )
        b_neg = eng.evaluate(_q("2026-12-14T13:10+05:30"))
        with self.subTest("E26 & E27 negative increase and half-away-from-zero rounding"):
            self.assertLess(b_neg.price.increase, 0)
            self.assertEqual(b_neg.price.bps, -1)

    # ------------------------------------------------------------------
    # D. Approval edge cases (E28-E37)
    # ------------------------------------------------------------------
    def test_E28_E37_approvals_and_pauses(self):
        store = _synthetic_base_store()
        store.apply(
            "documents",
            Document(
                id="q_old",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:05+05:30"),
                kind="quotation",
                title="r1",
                author=None,
                docket="dk",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T10:05+05:30"),
                text="Fleet | INR 50,00,000 | year",
                revision=1,
                lot="PN-N12",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="q_cur",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:20+05:30"),
                kind="quotation",
                title="r2",
                author=None,
                docket="dk",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T10:20+05:30"),
                text="Fleet | INR 55,00,000 | year\nMobilisation | INR 4,00,000 | once",  # +14.58% > 600bps AND year1 59L > 58L
                revision=2,
                lot="PN-N12",
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_q2",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:25+05:30"),
                thread="th",
                sender="kavya@supplier.example",
                to="leena@tw.example",
                subject="r2",
                body="Offer",
                delivery="received",
                files=("q_old", "q_cur"),
            ),
        )
        # E28/E29: Signoffs on older quote ignored for q_cur
        store.apply("signoffs", Signoff("so_fin_old", "TW", "r1", parse_ts("2026-12-14T10:30+05:30"), "q_old", "s_fin", "cleared"))
        store.apply("signoffs", Signoff("so_vp_old", "TW", "r1", parse_ts("2026-12-14T10:31+05:30"), "q_old", "s_vp", "exception"))
        # E37: Ordinary chat claiming approved never clears price
        store.apply("chat", Chat("c_fake", "TW", "r1", parse_ts("2026-12-14T10:35+05:30"), "s_analyst", "Price is approved!", "t1"))

        eng = RenewalEngine(store)
        b_early = eng.evaluate(_q("2026-12-14T10:40+05:30"))
        with self.subTest("E28 E29 E32 E33 E37 old-quote signoffs & chat ignored; over_limit enforced"):
            self.assertFalse(b_early.approval.cleared)
            self.assertTrue(b_early.approval.over_limit)
            self.assertIsNone(b_early.approval.finance_signoff_id)
            self.assertIsNone(b_early.approval.vp_signoff_id)

        # E30: Finance clears q_cur, VP still missing -> not cleared
        store.apply("signoffs", Signoff("so_fin_cur", "TW", "r1", parse_ts("2026-12-14T11:00+05:30"), "q_cur", "s_fin", "cleared"))
        with self.subTest("E30 Finance cleared without VP is not complete"):
            b_fin_only = eng.evaluate(_q("2026-12-14T11:05+05:30"))
            self.assertFalse(b_fin_only.approval.cleared)
            self.assertEqual(b_fin_only.approval.finance_signoff_id, "so_fin_cur")

        # E35 & E36: VP pauses contact, then later instruction lifts pause; policy updates
        store.apply("chat", Chat("c_pause", "TW", "r1", parse_ts("2026-12-14T11:10+05:30"), "s_vp", "Pause supplier contact until check", "t1"))
        with self.subTest("E35 VP pause sets paused=True separately from price approval"):
            b_p = eng.evaluate(_q("2026-12-14T11:15+05:30"))
            self.assertTrue(b_p.approval.paused)
            self.assertEqual(b_p.next_action.action, "pause_contact")

        store.apply("chat", Chat("c_unpause", "TW", "r1", parse_ts("2026-12-14T11:20+05:30"), "s_vp", "Resume capacity hold outreach", "t1"))
        # E31: VP approves q_cur with "exception", check E34 newer policy too
        store.apply("signoffs", Signoff("so_vp_cur", "TW", "r1", parse_ts("2026-12-14T11:25+05:30"), "q_cur", "s_vp", "exception"))
        with self.subTest("E36 later VP chat replaces pause"):
            b_u = eng.evaluate(_q("2026-12-14T11:26+05:30"))
            self.assertFalse(b_u.approval.paused)
            self.assertTrue(b_u.approval.cleared)

        # E31 & E34: Newer policy names another finance officer who hasn't voted -> cleared becomes False
        store.apply(
            "policy",
            Policy("p2", "TW", "r1", parse_ts("2026-12-14T11:30+05:30"), "s_vp", "s_backup", 600, 5800000, "New policy"),
        )
        with self.subTest("E31 E34 latest policy governs and VP without policy Finance vote is not cleared"):
            b_p2 = eng.evaluate(_q("2026-12-14T11:35+05:30"))
            self.assertEqual(b_p2.approval.policy_id, "p2")
            self.assertFalse(b_p2.approval.cleared)

    # ------------------------------------------------------------------
    # E. Ownership & handoff edge cases (E38-E43)
    # ------------------------------------------------------------------
    def test_E38_E43_ownership_and_handoffs(self):
        store = _synthetic_base_store()
        # Proposed handoff to Nisha (must NOT change owner)
        store.apply("handoffs", Handoff("h_prop", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"), "t1", "s_backup", "proposed"))
        eng = RenewalEngine(store)
        with self.subTest("E38 & E43 proposed handoff ignored; retains original owner"):
            b0 = eng.evaluate(_q("2026-12-14T12:10+05:30"))
            self.assertEqual(b0.followup.owner, "s_buyer")
            self.assertIsNone(b0.followup.handoff_id)

        # Accepted handoffs h1 (-> s_backup at 13:00), then h2 (-> s_lead at 14:00)
        store.apply("handoffs", Handoff("h_acc1", "TW", "r1", parse_ts("2026-12-14T13:00+05:30"), "t1", "s_backup", "accepted"))
        store.apply("handoffs", Handoff("h_acc2", "TW", "r1", parse_ts("2026-12-14T14:00+05:30"), "t1", "s_lead", "accepted"))
        # E41: Previous owner Arjun sends HOLD at 13:30 (when Nisha was owner!) -> NOT_OWNER
        store.apply(
            "mail",
            Mail(
                id="m_old_owner",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T13:30+05:30"),
                thread="th",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Late from Arjun",
                body="HOLD PN-N12 / Reserve",
                delivery="delivered",
                files=(),
            ),
        )
        # E42: Nisha sends qualifying HOLD at 13:45 (when Nisha was owner), then h_acc2 transfers ownership to Leena at 14:00!
        store.apply(
            "mail",
            Mail(
                id="m_nisha_valid",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T13:45+05:30"),
                thread="th",
                sender="nisha@tw.example",
                to="desk@supplier.example",
                subject="Hold from Nisha",
                body="HOLD PN-N12 / Keep 12 buses",
                delivery="delivered",
                files=(),
            ),
        )

        b1 = eng.evaluate(_q("2026-12-14T13:50+05:30"))
        b2 = eng.evaluate(_q("2026-12-14T14:10+05:30"))
        with self.subTest("E39 accepted handoff transfers ownership"):
            self.assertEqual(b1.followup.owner, "s_backup")
            self.assertEqual(b1.followup.handoff_id, "h_acc1")
        with self.subTest("E41 previous owner send after handoff rejected as NOT_OWNER"):
            self.assertTrue(any(r.record_id == "m_old_owner" and r.reason == "NOT_OWNER" for r in b1.followup.rejections))
        with self.subTest("E40 & E42 latest accepted handoff reported separately from earlier qualifying sender"):
            self.assertEqual(b2.followup.owner, "s_lead")
            self.assertEqual(b2.followup.handoff_id, "h_acc2")
            self.assertEqual(b2.followup.receipt_id, "m_nisha_valid")

    # ------------------------------------------------------------------
    # F. Reservation & email edge cases (E44-E56)
    # ------------------------------------------------------------------
    def test_E44_E56_reservation_and_email_rules(self):
        store = _synthetic_base_store()
        # Chat "Done" & comparison upload chat (E44, E45)
        store.apply("chat", Chat("c_done", "TW", "r1", parse_ts("2026-12-14T11:00+05:30"), "s_analyst", "Done. Cost comparison uploaded.", "t_cost"))
        # Invalid email variants (E46 draft, E47 bounced, E48/E49 wrong recipient/person, E50 bad prefix, E51 wrong lot)
        invalid_mails = [
            ("m_draft", "arjun@tw.example", "desk@supplier.example", "HOLD PN-N12 / Draft", "draft"),
            ("m_bounced", "arjun@tw.example", "desk@supplier.example", "HOLD PN-N12 / Bounce", "bounced"),
            ("m_person", "arjun@tw.example", "kavya@supplier.example", "HOLD PN-N12 / To person", "delivered"),
            ("m_bad_pfx", "arjun@tw.example", "desk@supplier.example", "Please hold PN-N12", "delivered"),
            ("m_bad_lot", "arjun@tw.example", "desk@supplier.example", "HOLD PN-N99 / Wrong lot", "delivered"),
        ]
        for idx, (mid, snd, rcpt, body, deliv) in enumerate(invalid_mails):
            store.apply(
                "mail",
                Mail(
                    id=mid,
                    org="TW",
                    room="r1",
                    at=parse_ts(f"2026-12-14T12:{10 + idx:02d}+05:30"),
                    thread="th",
                    sender=snd,
                    to=rcpt,
                    subject=mid,
                    body=body,
                    delivery=deliv,
                    files=(),
                ),
            )

        eng = RenewalEngine(store)
        with self.subTest("E44-E51 and E54 open before promise (15:20 <= 15:30)"):
            b_open = eng.evaluate(_q("2026-12-14T15:20+05:30"))
            self.assertIsNone(b_open.followup.receipt_id)
            self.assertEqual(b_open.followup.state, "open")
        with self.subTest("E55 overdue after promise (15:35 > 15:30) and before cutoff"):
            b_overdue = eng.evaluate(_q("2026-12-14T15:35+05:30"))
            self.assertEqual(b_overdue.followup.state, "overdue")
        with self.subTest("E56 expired at/after cutoff (17:00)"):
            b_exp = eng.evaluate(_q("2026-12-14T17:00+05:30"))
            self.assertEqual(b_exp.followup.state, "expired")

        # E53: Qualifying delivery after due (15:30) but before cutoff (17:00) -> late
        store.apply(
            "mail",
            Mail(
                id="m_late_ok",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T16:10+05:30"),
                thread="th",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Late Hold",
                body="HOLD PN-N12 / Reserve",
                delivery="delivered",
                files=(),
            ),
        )
        with self.subTest("E53 valid hold after due and before cutoff -> late"):
            b_late = eng.evaluate(_q("2026-12-14T16:20+05:30"))
            self.assertEqual(b_late.followup.receipt_id, "m_late_ok")
            self.assertEqual(b_late.followup.state, "late")

        # E52: Delivery before due (14:00 <= 15:30) -> kept (wins as first chronological qualifying email)
        store.apply(
            "mail",
            Mail(
                id="m_kept_ok",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T14:00+05:30"),
                thread="th",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Timely Hold",
                body="HOLD PN-N12 / Reserve on time",
                delivery="delivered",
                files=(),
            ),
        )
        with self.subTest("E52 valid hold before due -> kept"):
            b_kept = eng.evaluate(_q("2026-12-14T16:20+05:30"))
            self.assertEqual(b_kept.followup.receipt_id, "m_kept_ok")
            self.assertEqual(b_kept.followup.state, "kept")

        # Lot-level confirmation with unspecified quantity returns unknown rather than inventing a count
        store_unknown = _synthetic_base_store()
        store_unknown.apply(
            "documents",
            Document(
                id="d_ag_no_qty",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T08:30+05:30"),
                kind="agreement",
                title="Route / Supplier / Night shift renewal",
                author="s_buyer",
                docket="dk",
                parent=None,
                status="signed",
                effective=parse_ts("2026-12-14T08:30+05:30"),
                text=(
                    "Schedule AB-7.\n"
                    "Fleet | INR 4,00,000 | month\n"
                    "Only offers from kavya@supplier.example count.\n"
                    "Write to desk@supplier.example before 2026-12-14T17:00+05:30 to keep lot active."
                ),
            ),
        )
        store_unknown.apply(
            "tasks",
            Task(
                id="t_no_qty",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:00+05:30"),
                source="d_ag_no_qty",
                origin="m0",
                owner="s_buyer",
                due=parse_ts("2026-12-14T15:30+05:30"),
                title="Confirm lot",
                summary="Lot hold",
            ),
        )
        store_unknown.apply(
            "mail",
            Mail(
                id="m_lot_only",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T14:00+05:30"),
                thread="th",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Hold AB-7",
                body="HOLD AB-7 / Confirm schedule",
                delivery="delivered",
                files=(),
            ),
        )
        eng_uq = RenewalEngine(store_unknown)
        q_uq = _q("2026-12-14T14:30+05:30", task="t_no_qty")
        b_uq = eng_uq.evaluate(q_uq)
        bk_uq = evaluate_booking_quantities(q_uq, b_uq.snapshot, b_uq.agreement, b_uq.followup, b_uq.next_action)
        self.assertIsNone(bk_uq.confirmed_buses)
        self.assertEqual(bk_uq.booking_status, "confirmed_quantity_unknown")

    # ------------------------------------------------------------------
    # G. Access-control & isolation edge cases (E57-E62)
    # ------------------------------------------------------------------
    def test_E57_E62_access_control_and_isolation(self):
        store = _synthetic_base_store()
        # Separate org OTHER with same IDs + second room r2 without access
        store.apply("staff", Staff("s_other_org", "OTHER", "Outsider", "out@other.example", "lead", True))
        store.apply("access", Access("a_other", "OTHER", "r1", parse_ts("2026-12-14T08:00+05:30"), "s_other_org", "grant"))
        store.apply(
            "tasks",
            Task("t_r2", "TW", "r2", parse_ts("2026-12-14T10:00+05:30"), "d_ag", "m0", "s_buyer", parse_ts("2026-12-14T15:30+05:30"), "Room 2", "Secret"),
        )
        store.apply("documents", Document("d_secret_r2", "TW", "r2", parse_ts("2026-12-14T09:00+05:30"), "agreement", "R2 Secret", None, "dk", None, "signed", parse_ts("2026-12-14T09:00+05:30"), "Schedule R2-1.\nFleet | INR 1 | year\nOnly offers from a@b.c count\nWrite to d@e.f before 2026-12-14T17:00+05:30 to keep 1 buses"))

        eng = RenewalEngine(store)
        with self.subTest("E57 user without org/room grant receives null"):
            b_no = eng.evaluate(_q("2026-12-14T16:00+05:30", viewer="s_analyst"))
            self.assertFalse(b_no.snapshot.granted)
            self.assertIsNone(b_no.output["agreement"])
        with self.subTest("E58 org user requesting ungranted room r2 denied"):
            b_r2 = eng.evaluate(_q("2026-12-14T16:00+05:30", task="t_r2"))
            self.assertFalse(b_r2.snapshot.granted)
        with self.subTest("E59 cross-org query cannot access TW task"):
            b_xo = eng.evaluate(_q("2026-12-14T16:00+05:30", viewer="s_other_org", org="OTHER", task="t1"))
            self.assertFalse(b_xo.snapshot.granted)

        with self.subTest("E60 & E61 cached result invalidated when access is revoked"):
            b_grant = eng.evaluate(_q("2026-12-14T16:00+05:30"))
            self.assertTrue(b_grant.snapshot.granted)
            store.apply("access", Access("a_rev2", "TW", "r1", parse_ts("2026-12-14T15:50+05:30"), "s_lead", "revoke"))
            b_after_rev = eng.evaluate(_q("2026-12-14T16:00+05:30"))
            self.assertFalse(b_after_rev.snapshot.granted)
            self.assertIsNone(b_after_rev.agreement)

        # E62: Evidence Explorer denies record outside authorised room using WorkspaceService
        svc = RenewalWorkspaceService("1000")
        pilot_qs = load_questions(PILOT_DIR)
        granted_q = next(q for q in pilot_qs if svc.engine.evaluate(q).snapshot.granted)
        other_room_q = next(
            q for q in pilot_qs
            if q.org == granted_q.org and q.task != granted_q.task and svc.engine.evaluate(q).snapshot.granted
        )
        other_room_doc = svc.engine.evaluate(other_room_q).agreement.source
        with self.subTest("E62 Evidence Explorer denies record outside authorised room"):
            with self.assertRaises(EvidenceAccessDeniedError):
                svc.get_evidence_record(granted_q.id, other_room_doc)

    # ------------------------------------------------------------------
    # H. Next action & idempotency edge cases (E63-E72)
    # ------------------------------------------------------------------
    def test_E63_E72_next_action_and_idempotency(self):
        store = _synthetic_base_store()
        store.apply(
            "documents",
            Document(
                id="q1",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:15+05:30"),
                kind="quotation",
                title="r1",
                author=None,
                docket="dk",
                parent="d_ag",
                status="issued",
                effective=parse_ts("2026-12-14T10:15+05:30"),
                text="Fleet | INR 50,00,000 | year",  # within 600bps (4.17%) & < 58L
                revision=1,
                lot="PN-N12",
            ),
        )
        store.apply(
            "mail",
            Mail(
                id="m_q1",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T10:20+05:30"),
                thread="th",
                sender="kavya@supplier.example",
                to="leena@tw.example",
                subject="r1",
                body="Offer",
                delivery="received",
                files=("q1",),
            ),
        )
        store.apply("reminders", Reminder("rem1", "TW", "r1", parse_ts("2026-12-14T10:05+05:30"), "t1", "s_buyer", parse_ts("2026-12-14T15:15+05:30"), "open"))

        eng = RenewalEngine(store)
        ledger = ReminderLedger()

        with self.subTest("E67 & E68 & E69 request_hold fallback and idempotent duplicate ledger"):
            b1 = eng.evaluate(_q("2026-12-14T12:00+05:30"))
            self.assertEqual(b1.next_action.action, "request_hold")
            self.assertEqual(b1.next_action.reminder, "keep")
            e1 = ledger.apply(b1)
            e2 = ledger.apply(b1)  # Duplicate replay
            self.assertIs(e1, e2)
            self.assertEqual(len(ledger.all_entries()), 1)
            self.assertEqual(e2.ring, "2026-12-14T15:15+05:30")

        # E66: Both Finance + VP clear -> review_price
        store.apply("signoffs", Signoff("so_f", "TW", "r1", parse_ts("2026-12-14T12:10+05:30"), "q1", "s_fin", "cleared"))
        store.apply("signoffs", Signoff("so_v", "TW", "r1", parse_ts("2026-12-14T12:15+05:30"), "q1", "s_vp", "approved"))
        with self.subTest("E66 cleared approvals -> review_price"):
            self.assertEqual(eng.evaluate(_q("2026-12-14T12:20+05:30")).next_action.action, "review_price")

        # E65: Active VP pause overrides review_price -> pause_contact
        store.apply("chat", Chat("c_p", "TW", "r1", parse_ts("2026-12-14T12:30+05:30"), "s_vp", "Pause supplier contact", "t1"))
        with self.subTest("E65 VP pause beats review_price -> pause_contact"):
            self.assertEqual(eng.evaluate(_q("2026-12-14T12:35+05:30")).next_action.action, "pause_contact")

        # E64 & E71: After cutoff without receipt overrides pause -> escalate & cancel live reminder
        with self.subTest("E64 & E71 cutoff expired -> escalate and cancel reminder"):
            b_cut = eng.evaluate(_q("2026-12-14T17:00+05:30"))
            self.assertEqual(b_cut.next_action.action, "escalate")
            self.assertEqual(b_cut.next_action.reminder, "cancel")
            closed_entry = ledger.apply(b_cut)
            self.assertEqual(closed_entry.status, "cancelled")

        # E63 & E70: Valid receipt delivered at 14:00 -> closed, beats cutoff/pause/price, cancels open reminder & preserves history
        store.apply(
            "mail",
            Mail(
                id="m_valid_hold",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T14:00+05:30"),
                thread="th",
                sender="arjun@tw.example",
                to="desk@supplier.example",
                subject="Hold",
                body="HOLD PN-N12 / Confirm 12 buses",
                delivery="delivered",
                files=(),
            ),
        )
        ledger2 = ReminderLedger()
        ledger2.apply(eng.evaluate(_q("2026-12-14T12:00+05:30")))
        b_closed = eng.evaluate(_q("2026-12-14T14:05+05:30"))
        with self.subTest("E63 & E70 valid receipt -> closed and cancels live reminder while preserving ledger"):
            self.assertEqual(b_closed.next_action.action, "closed")
            self.assertEqual(b_closed.next_action.reminder, "cancel")
            ent = ledger2.apply(b_closed)
            self.assertEqual(ent.status, "cancelled")
            self.assertEqual(len(ledger2.all_entries()), 1)

        # E72: Switching Pilot <-> Rollout resets store cleanly with zero leaked state
        with self.subTest("E72 dataset switching isolates cache and records between Pilot and Rollout"):
            svc = RenewalWorkspaceService("1000")
            self.assertEqual(svc.active_size, "1000")
            self.assertEqual(len(svc.questions), 121)
            pilot_default = svc.list_datasets()[0].default_question_id
            svc.select_dataset("10000")
            self.assertEqual(svc.active_size, "10000")
            self.assertEqual(len(svc.questions), 1201)
            self.assertIsNone(svc.questions_by_id.get(pilot_default))
            svc.select_dataset("1000")
            self.assertEqual(len(svc.questions), 121)


if __name__ == "__main__":
    unittest.main()
