"""FastAPI TestClient integration tests verifying all endpoints, parity with CLI, access gates, and replay."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from backend.app.main import create_app


client = TestClient(create_app("1000"))


def test_health_and_datasets():
    r = client.get("/api/health")
    assert r.status_code == 200
    h = r.json()
    assert h["status"] == "ok"
    assert h["active_dataset"] == "1000"
    assert h["datasets_ready"]["1000"] is True
    assert h["datasets_ready"]["10000"] is True

    ds = client.get("/api/datasets").json()
    pilot = next(d for d in ds if d["size"] == "1000")
    assert pilot["default_question_id"] == "x29e267e6f08b"
    assert pilot["default_task_id"] == "x79d7179279ab"


def test_opening_case_endpoints_and_cli_parity():
    pilot_jsonl = ROOT / "pilot.jsonl"
    cli_rows = {
        json.loads(line)["q"]: json.loads(line)
        for line in pilot_jsonl.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }

    qid = "x29e267e6f08b"
    dash = client.get(f"/api/dashboard/{qid}")
    assert dash.status_code == 200
    d = dash.json()
    assert d["granted"] is True
    assert d["decisions"] == cli_rows[qid]
    assert d["reservation"]["status_label"] == "Reservation not confirmed"
    assert d["reservation"]["tone"] == "critical"
    assert d["supplier_draft"] is not None
    assert "5,808,000" not in d["supplier_draft"]["body"]
    assert "600" not in d["supplier_draft"]["body"]

    # Agreement, pricing, approvals, followups, next-action, evidence
    ag = client.get(f"/api/agreement/{qid}").json()
    assert ag["agreement"]["source"] == "xe0bab9171b00"
    assert any(a["id"] == "xf193cf1f065f" and a["selected"] for a in ag["amendments"])
    assert any(a["id"] == "x751fa1968344" and not a["selected"] and a["reason_code"] == "SUPERSEDED_RIDER" for a in ag["amendments"])

    pr = client.get(f"/api/pricing/{qid}").json()
    assert pr["current_annual"] == 5280000
    assert pr["proposed_annual"] == 5808000
    assert pr["year_one_total"] == 5928000
    assert pr["bps"] == 1000

    ap = client.get(f"/api/approvals/{qid}").json()
    assert ap["approval"]["over_limit"] is True
    assert ap["approval"]["cleared"] is False
    assert len(ap["timeline"]) > 0

    fu = client.get(f"/api/followups/{qid}").json()
    assert fu["followup"]["state"] == "overdue"
    assert any(e["reason_code"] == "BOUNCED" for e in fu["email_timeline"])
    assert any(e["reason_code"] == "WRONG_DESK" for e in fu["email_timeline"])

    na = client.get(f"/api/next-action/{qid}").json()
    assert na["next"]["action"] == "request_hold"
    assert na["supplier_draft"]["body"].startswith("HOLD PN-N12 / ")

    ev = client.get(f"/api/evidence/{qid}").json()
    assert ev["granted"] is True
    assert any(it["record_id"] == "xe0bab9171b00" and it["status"] == "used" for it in ev["items"])


def test_unauthorized_question_withholds_all_details():
    # x1c2d4486a21a is asked by analyst Kavya Rao without a room grant
    r = client.get("/api/dashboard/x1c2d4486a21a")
    assert r.status_code == 200
    d = r.json()
    assert d["granted"] is False
    assert d["decisions"] == {
        "q": "x1c2d4486a21a",
        "agreement": None,
        "price": None,
        "approval": None,
        "followup": None,
        "next": None,
    }
    ev = client.get("/api/evidence/x1c2d4486a21a").json()
    assert ev["granted"] is False
    assert ev["items"] == []


def test_replay_timeline_and_duplicate_prevention():
    tl = client.get("/api/replay/x79d7179279ab")
    assert tl.status_code == 200
    cps = tl.json()["checkpoints"]
    assert len(cps) == 6
    assert [c["question_id"] for c in cps] == [
        "x29e267e6f08b",
        "x954aca84c401",
        "x95059ed16e61",
        "x6f6af0e1c895",
        "x708fb3f590a1",
        "xf9f40e08dd4f",
    ]
    assert cps[-2]["action"] == "closed"
    assert cps[-2]["reservation_status"] == "Reservation confirmed"

    ev = client.post(
        "/api/replay/evaluate",
        json={"question_id": "x954aca84c401", "previous_question_id": "x29e267e6f08b"},
    ).json()
    assert any("followup.owner" in ch for ch in ev["changes"])

    dup = client.post("/api/replay/duplicate", json={"question_id": "x29e267e6f08b"}).json()
    assert dup["first_apply_status"] == "duplicate"
    assert dup["second_apply_status"] == "duplicate"
    assert dup["recomputed"] == 0
    assert dup["ledger_entries_for_task"] == 1


def test_dataset_switch_to_rollout_and_back():
    r = client.post("/api/datasets/select", json={"size": "10000"})
    assert r.status_code == 200
    info = r.json()
    assert info["size"] == "10000"
    assert info["default_question_id"] == "x3f117b2f2c07"
    assert info["question_count"] == 1201

    dash = client.get("/api/dashboard/x3f117b2f2c07").json()
    assert dash["granted"] is True
    assert dash["decisions"]["agreement"]["lot"] == "PN-N12"

    # Switch back to pilot
    r2 = client.post("/api/datasets/select", json={"size": "1000"})
    assert r2.status_code == 200
    assert r2.json()["default_question_id"] == "x29e267e6f08b"


def test_enhanced_priority_replay_evidence_access_and_clarification():
    qid = "x29e267e6f08b"

    # Next Action exposes all 5 deterministic priority rules
    na = client.get(f"/api/next-action/{qid}").json()
    assert len(na["priority_checks"]) == 5
    assert [c["action"] for c in na["priority_checks"]] == [
        "closed",
        "escalate",
        "pause_contact",
        "review_price",
        "request_hold",
    ]
    assert sum(1 for c in na["priority_checks"] if c["matched"]) == 1
    assert na["priority_checks"][-1]["matched"] is True

    # Evidence single-record lookup allows authorized record & blocks cross-room record (E62)
    ev_ok = client.get(f"/api/evidence/{qid}/record/xe0bab9171b00")
    assert ev_ok.status_code == 200
    assert ev_ok.json()["decision_group"] == "agreement"

    # Denied viewer or cross-room record must return 403
    ev_denied = client.get("/api/evidence/x1c2d4486a21a/record/xe0bab9171b00")
    assert ev_denied.status_code == 403

    qs = client.get("/api/questions?granted_only=true&limit=20").json()
    other_q = next(q for q in qs if q["task_id"] != "x79d7179279ab")
    other_ag = client.get(f"/api/agreement/{other_q['id']}").json()
    other_doc = other_ag["agreement"]["source"]
    ev_cross = client.get(f"/api/evidence/{qid}/record/{other_doc}")
    assert ev_cross.status_code == 403

    # Replay evaluate returns new evidence, previous/current state, change reasons, and reminder lifecycle
    rep = client.post(
        "/api/replay/evaluate",
        json={"question_id": "x708fb3f590a1", "previous_question_id": "x6f6af0e1c895"},
    ).json()
    assert len(rep["new_evidence"]) >= 1
    assert len(rep["change_reasons"]) >= 1
    assert rep["previous_summary"]["action"] != rep["current_summary"]["action"]
    assert rep["reminder_lifecycle"]["proposal"] == "cancel"

    # Health includes processing time & evaluation status
    h = client.get("/api/health").json()
    assert h["last_eval_ms"] is not None
    assert h["last_eval_status"] == "granted"

    # Assistant evidence classification & ambiguous task clarification
    chat_ev = client.post(
        "/api/assistant/chat",
        json={"message": "What about Kavya? She said Done.", "question_id": qid, "conversation_id": "enh-1"},
    ).json()
    assert any(it["classification"] in ("contextual", "rejected", "accepted") for it in chat_ev["evidence"])

    clar = client.post(
        "/api/assistant/chat",
        json={"message": "Check another supplier contract", "question_id": qid, "conversation_id": "enh-2"},
    ).json()
    assert clar["clarification_needed"] is True
    assert len(clar["clarification_options"]) >= 1

