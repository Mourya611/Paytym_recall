"""Comprehensive pytest suite for the Conversational AI Procurement Assistant."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Force deterministic offline mode in unit/integration tests
os.environ["WORKELATE_DISABLE_LLM"] = "1"

from fastapi.testclient import TestClient
from backend.app.main import create_app


client = TestClient(create_app("1000"))
QID = "x29e267e6f08b"


def _ask(message: str, cid: str = "test-suite", qid: str = QID, dataset: str = "1000"):
    r = client.post(
        "/api/assistant/chat",
        json={"message": message, "conversation_id": cid, "question_id": qid, "dataset": dataset},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_15_required_questions_against_pilot_data():
    # 1. Are the 12 buses booked?
    r1 = _ask("Are the 12 buses booked?", cid="q15")
    assert r1["status"] == "not_confirmed"
    assert "not reserved" in r1["answer"].lower()
    assert r1["recommended_action"] == "request_hold"
    assert len(r1["evidence"]) > 0

    # 2. What happened to the 3:30 PM promise?
    r2 = _ask("What happened to the 3:30 PM promise?", cid="q15")
    assert "15:30" in r2["answer"] or "overdue" in r2["answer"].lower()
    assert any(e["reason_code"] in ("BOUNCED", "WRONG_DESK", "BAD_PREFIX") for e in r2["evidence"])

    # 3. Who currently owns the task?
    r3 = _ask("Who currently owns the task?", cid="q15")
    assert "Arjun Mehta" in r3["answer"]
    assert "x3a55a8c76652" not in r3["answer"]

    # 4. Did Kavya secure the buses?
    r4 = _ask("Did Kavya secure the buses?", cid="q15")
    assert "not reserved" in r4["answer"].lower()
    assert "Kavya Rao" in r4["answer"]

    # 5. What is the original agreement amount?
    r5 = _ask("What is the original agreement amount?", cid="q15")
    assert "4,800,000" in r5["answer"]
    assert "5,280,000" in r5["answer"]

    # 6. What is the actual annual price increase?
    r6 = _ask("What is the actual annual price increase?", cid="q15")
    assert "528,000" in r6["answer"]
    assert "1000 basis points" in r6["answer"]
    assert "5,928,000" in r6["answer"]

    # 7. Which quotation revision is valid?
    r7 = _ask("Which quotation revision is valid?", cid="q15")
    assert "r2" in r7["answer"]
    assert "Copperleaf Coaches" in r7["answer"]

    # 8. Has Finance approved the latest quotation?
    r8 = _ask("Has Finance approved the latest quotation?", cid="q15")
    assert "cleared" in r8["answer"].lower()
    assert "Neha Iyer" in r8["answer"]

    # 9. Did the VP approve the exception?
    r9 = _ask("Did the VP approve the exception?", cid="q15")
    assert "NOT CLEARED" in r9["answer"] or "hold" in r9["answer"].lower()
    assert "Vikram Shah" in r9["answer"]

    # 10. Why is the reservation not confirmed?
    r10 = _ask("Why is the reservation not confirmed?", cid="q15")
    assert "HOLD PN-N12 /" in r10["answer"]

    # 11. What should Leena do next?
    r11 = _ask("What should Leena do next?", cid="q15")
    assert r11["recommended_action"] == "request_hold"
    assert r11["supplier_draft"] is not None
    assert "5,808,000" not in r11["supplier_draft"]["body"]

    # 12. Show me the evidence supporting your answer.
    r12 = _ask("Show me the evidence supporting your answer.", cid="q15")
    assert len(r12["evidence"]) > 0

    # 13. What changed between 4:12 PM and 4:43 PM?
    r13 = _ask("What changed between 4:12 PM and 4:43 PM?", cid="q15")
    assert "4:12 PM IST" in r13["answer"] and "4:43 PM IST" in r13["answer"]
    assert "review_price" in r13["answer"]

    # 14. What happens if the same request is processed twice?
    r14 = _ask("What happens if the same request is processed twice?", cid="q15")
    assert "duplicate" in r14["answer"].lower()
    assert "1 reminder entry" in r14["answer"].lower()

    # 15. What is the correct action after the 5 PM deadline?
    r15 = _ask("What is the correct action after the 5 PM deadline?", cid="q15")
    assert "escalate" in r15["answer"].lower()


def test_multi_turn_follow_up_context():
    cid = "multi-turn-1"
    client.delete(f"/api/assistant/conversations/{cid}")

    t1 = _ask("Are the 12 buses booked?", cid=cid)
    assert t1["status"] == "not_confirmed"

    t2 = _ask("Who was responsible?", cid=cid)
    assert "Arjun Mehta" in t2["answer"]

    t3 = _ask("Why wasn't it done?", cid=cid)
    assert "BOUNCED" in t3["answer"] or "15:30" in t3["answer"]

    t4 = _ask("What about Kavya? She said Done.", cid=cid)
    assert "Kavya Rao" in t4["answer"]
    assert "Finish the comparison sheet" in t4["answer"]
    assert "NOT_OWNER" in t4["answer"] or "not reserved" in t4["answer"].lower()

    t5 = _ask("Show me the evidence.", cid=cid)
    assert len(t5["evidence"]) > 0

    t6 = _ask("What should I do now?", cid=cid)
    assert t6["recommended_action"] == "request_hold"

    hist = client.get(f"/api/assistant/conversations/{cid}").json()
    assert len(hist["turns"]) == 12


def test_unauthorized_access_and_unavailable_timestamp_and_rollout():
    # Unauthorized analyst question x1c2d4486a21a
    denied = _ask("Are the 12 buses booked?", cid="denied-1", qid="x1c2d4486a21a")
    assert denied["granted"] is False
    assert denied["status"] == "access_denied"
    assert denied["evidence"] == []
    assert "xe0bab9171b00" not in denied["answer"]

    # Unavailable timestamp
    unavail = _ask("What did we know at 4:59 PM?", cid="unavail-1")
    assert "Unavailable Timestamp" in unavail["answer"]

    # Rollout 10,000 dataset
    rollout = _ask("Are the 12 buses booked?", cid="rollout-1", qid="x3f117b2f2c07", dataset="10000")
    assert rollout["granted"] is True
    assert rollout["dataset"] == "10000"
    assert rollout["status"] == "not_confirmed"

    # Switch back to pilot 1,000
    client.post("/api/datasets/select", json={"size": "1000"})
