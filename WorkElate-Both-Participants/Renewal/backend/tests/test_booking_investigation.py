"""Comprehensive tests for dynamic bus booking quantity investigation across 1000, 10000, snapshots, and edge cases."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["WORKELATE_DISABLE_LLM"] = "1"

from fastapi.testclient import TestClient
from backend.app.main import create_app
from renewal.action import evaluate_action
from renewal.agreement import evaluate_agreement
from renewal.approval import evaluate_approval
from renewal.booking import evaluate_booking_quantities
from renewal.followup import evaluate_followup
from renewal.models import Access, Document, Mail, Policy, Question, Staff, Task
from renewal.price import evaluate_price
from renewal.snapshot import build_snapshot
from renewal.store import RecordStore
from renewal.timeutil import parse_ts


def _ask(client: TestClient, message: str, qid: str, dataset: str, cid: str = "booking-test"):
    r = client.post(
        "/api/assistant/chat",
        json={"message": message, "conversation_id": cid, "question_id": qid, "dataset": dataset},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_booking_quantity_pilot_and_rollout_and_snapshots():
    client = TestClient(create_app("1000"))

    # 1. Pilot 1000 at 4:12 PM -> 0 confirmed, 12 pending
    r_pilot_412 = _ask(client, "How many buses are booked till now?", "x29e267e6f08b", "1000", cid="b1")
    bs = r_pilot_412["booking_summary"]
    assert bs["dataset"] == "1000"
    assert bs["required_buses"] == 12
    assert bs["confirmed_buses"] == 0
    assert bs["pending_buses"] == 12
    assert bs["booking_status"] == "not_confirmed"
    assert bs["last_confirmation_ist"] is None

    # 2. Pilot 1000 pending question
    r_pending = _ask(client, "How many buses are still pending?", "x29e267e6f08b", "1000", cid="b1")
    assert r_pending["booking_summary"]["pending_buses"] == 12

    # 3. Pilot 1000 at 4:48 PM -> 12 confirmed, 0 pending
    r_pilot_448 = _ask(client, "How many buses are booked till now?", "x708fb3f590a1", "1000", cid="b1")
    bs448 = r_pilot_448["booking_summary"]
    assert bs448["required_buses"] == 12
    assert bs448["confirmed_buses"] == 12
    assert bs448["pending_buses"] == 0
    assert bs448["booking_status"] == "confirmed"
    assert bs448["last_confirmation_ist"] == "2026-12-14T16:47+05:30"

    # 4. Pilot task with a DIFFERENT bus count (non-12) to ensure zero hardcoding
    qs = client.get("/api/questions?granted_only=true&limit=200").json()
    non_12 = None
    for q in qs:
        d = client.get(f"/api/dashboard/{q['id']}").json()
        if d["booking_summary"] and d["booking_summary"]["required_buses"] not in (None, 12):
            non_12 = (q["id"], d["booking_summary"]["required_buses"])
            break
    assert non_12 is not None
    r_non12 = _ask(client, "How many buses are booked till now?", non_12[0], "1000", cid="b_non12")
    assert r_non12["booking_summary"]["required_buses"] == non_12[1]

    # 5. Switch to Rollout 10000 and verify rollout records
    r_rollout_412 = _ask(client, "How many buses are booked till now?", "x3f117b2f2c07", "10000", cid="b2")
    bs_ro = r_rollout_412["booking_summary"]
    assert bs_ro["dataset"] == "10000"
    assert bs_ro["required_buses"] == 12
    assert bs_ro["confirmed_buses"] == 0
    assert bs_ro["pending_buses"] == 12

    # Check rollout 4:48 PM checkpoint dynamically
    tl_ro = client.get("/api/replay/xffe6c469b0f2").json()["checkpoints"]
    cp_448 = next(c for c in tl_ro if "16:48" in c["at_ist"])
    r_rollout_448 = _ask(client, "Are all 12 buses confirmed?", cp_448["question_id"], "10000", cid="b2")
    assert r_rollout_448["booking_summary"]["confirmed_buses"] == 12
    assert r_rollout_448["booking_summary"]["pending_buses"] == 0

    # Unauthorized viewer
    denied = _ask(client, "How many buses are booked till now?", "x29e267e6f08b" if False else "x3f117b2f2c07", "10000", cid="b_den")
    assert denied["granted"] is True
    client.post("/api/datasets/select", json={"size": "1000"})
    denied_pilot = _ask(client, "How many buses are booked till now?", "x1c2d4486a21a", "1000", cid="b_den2")
    assert denied_pilot["granted"] is False
    assert denied_pilot["booking_summary"] is None


def test_booking_edge_cases_synthetic():
    def _eval(store: RecordStore, q: Question):
        snap = build_snapshot(store, q)
        if not snap.granted:
            return evaluate_booking_quantities(q, snap, None, None, None)
        ag = evaluate_agreement(q, snap)
        pr = evaluate_price(q, snap, ag)
        ap = evaluate_approval(q, snap, ag, pr)
        fu = evaluate_followup(q, snap, ag)
        ac = evaluate_action(q, snap, ag, ap, fu)
        return evaluate_booking_quantities(q, snap, ag, fu, ac)

    def _base(contract_text: str) -> RecordStore:
        s = RecordStore()
        s.apply("staff", Staff("s_lead", "TW", "Leena", "leena@tw.example", "lead", True))
        s.apply("staff", Staff("s_buyer", "TW", "Arjun", "arjun@tw.example", "buyer", True))
        s.apply("staff", Staff("s_vp", "TW", "Vikram", "vp@tw.example", "vp", True))
        s.apply("staff", Staff("s_fin", "TW", "Neha", "fin@tw.example", "finance", True))
        s.apply("access", Access("a1", "TW", "r1", parse_ts("2026-12-14T08:00+05:30"), "s_lead", "grant"))
        s.apply("tasks", Task("t1", "TW", "r1", parse_ts("2026-12-14T10:00+05:30"), "d1", "m0", "s_buyer", parse_ts("2026-12-14T15:30+05:30"), "Hold", "Sum"))
        s.apply("policy", Policy("p1", "TW", "r1", parse_ts("2026-12-14T09:00+05:30"), "s_vp", "s_fin", 600, 6000000, "Note"))
        s.apply("documents", Document("d1", "TW", "r1", parse_ts("2026-12-14T08:30+05:30"), "agreement", "Pune / SupplierX / Night shift renewal SIGNED", "s_buyer", "dk", None, "signed", parse_ts("2026-12-14T08:30+05:30"), contract_text))
        return s

    # 1. Invalid emails + future confirmation excluded + expired cutoff
    s1 = _base(
        "Schedule L-1.\nFleet | INR 1,00,000 | month\nOnly offers from s@sup.example count.\n"
        "Write to desk@sup.example before 2026-12-14T17:00+05:30 to keep 15 buses available."
    )
    s1.apply("mail", Mail("m_bnc", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"), "t", "arjun@tw.example", "desk@sup.example", "H", "HOLD L-1 / a", "bounced", ()))
    s1.apply("mail", Mail("m_future", "TW", "r1", parse_ts("2026-12-14T16:50+05:30"), "t", "arjun@tw.example", "desk@sup.example", "H", "HOLD L-1 / ok", "delivered", ()))
    res_1600 = _eval(s1, Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T16:00+05:30"), "?"))
    assert res_1600.required_buses == 15
    assert res_1600.confirmed_buses == 0
    assert res_1600.pending_buses == 15
    assert res_1600.booking_status == "not_confirmed"

    # Future confirmation becomes visible at 16:55, and duplicate HOLD does not double-count!
    s1.apply("mail", Mail("m_dup_hold", "TW", "r1", parse_ts("2026-12-14T16:52+05:30"), "t2", "arjun@tw.example", "desk@sup.example", "H2", "HOLD L-1 / ok2", "delivered", ()))
    res_1655 = _eval(s1, Question("q2", "TW", "s_lead", "t1", parse_ts("2026-12-14T16:55+05:30"), "?"))
    assert res_1655.confirmed_buses == 15
    assert res_1655.pending_buses == 0
    assert res_1655.booking_status == "confirmed"

    # 2. Missing quantities (no 'keep N buses' in contract and no count in receipt -> unknown!)
    s2 = _base(
        "Schedule L-2.\nFleet | INR 1,00,000 | month\nOnly offers from s@sup.example count.\n"
        "Write to desk@sup.example before 2026-12-14T17:00+05:30 to keep capacity available."
    )
    s2.apply("mail", Mail("m_ok", "TW", "r1", parse_ts("2026-12-14T14:00+05:30"), "t", "arjun@tw.example", "desk@sup.example", "H", "HOLD L-2 / lot", "delivered", ()))
    res_unk = _eval(s2, Question("qu", "TW", "s_lead", "t1", parse_ts("2026-12-14T16:00+05:30"), "?"))
    assert res_unk.required_buses is None
    assert res_unk.confirmed_buses is None
    assert res_unk.pending_buses is None
    assert res_unk.booking_status == "confirmed_quantity_unknown"

    # 3. Expired cutoff with no receipt
    s3 = _base(
        "Schedule L-3.\nFleet | INR 1,00,000 | month\nOnly offers from s@sup.example count.\n"
        "Write to desk@sup.example before 2026-12-14T17:00+05:30 to keep 8 buses available."
    )
    res_exp = _eval(s3, Question("qe", "TW", "s_lead", "t1", parse_ts("2026-12-14T17:01+05:30"), "?"))
    assert res_exp.required_buses == 8
    assert res_exp.confirmed_buses == 0
    assert res_exp.pending_buses == 8
    assert res_exp.booking_status == "expired_unconfirmed"
    assert res_exp.recommended_action == "escalate"
