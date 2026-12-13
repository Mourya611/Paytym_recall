"""Followup decision module: task ownership, accepted handoffs, and valid hold receipts."""
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from renewal.agreement import AgreementResult, Rejection
from renewal.models import Handoff, Mail, Question
from renewal.snapshot import Snapshot
from renewal.timeutil import fmt_ist


@dataclass(frozen=True)
class FollowupResult:
    value: Dict[str, Any]
    owner: str
    handoff_id: Optional[str]
    due: datetime
    state: str
    receipt_id: Optional[str]
    evidence_ids: Tuple[str, ...]
    rejections: Tuple[Rejection, ...]


def evaluate_followup(
    question: Question,
    snapshot: Snapshot,
    agreement: AgreementResult,
) -> FollowupResult:
    """Evaluate the `followup` decision from an access-checked, time-filtered snapshot."""
    if not snapshot.granted or snapshot.task is None:
        raise ValueError("evaluate_followup requires a granted snapshot")

    task = snapshot.task
    rejections: List[Rejection] = []
    accepted_handoffs: List[Handoff] = []

    for h in snapshot.handoffs:
        if h.task != task.id:
            rejections.append(
                Rejection(h.id, "handoffs", "OTHER_TASK", f"Handoff is for task {h.task}, not {task.id}")
            )
            continue
        if h.status != "accepted":
            rejections.append(
                Rejection(h.id, "handoffs", "PROPOSAL_ONLY", f"Handoff status is {h.status}, not accepted")
            )
            continue
        if accepted_handoffs:
            prev_h = accepted_handoffs[-1]
            rejections.append(
                Rejection(prev_h.id, "handoffs", "SUPERSEDED_HANDOFF", f"Replaced by later handoff {h.id}")
            )
        accepted_handoffs.append(h)

    latest_handoff = accepted_handoffs[-1] if accepted_handoffs else None
    owner = latest_handoff.to if latest_handoff else task.owner

    def owner_at(t: datetime) -> str:
        current = task.owner
        for h in accepted_handoffs:
            if h.at <= t:
                current = h.to
            else:
                break
        return current

    def is_room_lead(email: str, t: datetime) -> bool:
        state_by_viewer: Dict[str, str] = {}
        for a in snapshot.access:
            if a.at <= t:
                state_by_viewer[a.viewer] = a.state
            else:
                break
        for viewer_id, st_val in state_by_viewer.items():
            if st_val != "grant":
                continue
            staff_rec = snapshot.staff(viewer_id)
            if staff_rec is not None and staff_rec.role == "lead" and staff_rec.email == email:
                return True
        return False

    required_prefix = f"HOLD {agreement.lot} / "
    receipt: Optional[Mail] = None

    for ml in snapshot.mail:
        if ml.delivery != "delivered":
            if ml.to == agreement.desk or ml.body.startswith("HOLD "):
                code = "BOUNCED" if ml.delivery == "bounced" else ("DRAFT" if ml.delivery == "draft" else "NOT_DELIVERED")
                rejections.append(
                    Rejection(ml.id, "mail", code, f"Outgoing mail has delivery={ml.delivery}")
                )
            continue

        if ml.to != agreement.desk:
            if ml.body.startswith("HOLD ") or ml.body.startswith("STATUS "):
                rejections.append(
                    Rejection(ml.id, "mail", "WRONG_DESK", f"Delivered to {ml.to}, expected {agreement.desk}")
                )
            continue

        if ml.at < task.at:
            if ml.body.startswith("HOLD "):
                rejections.append(
                    Rejection(ml.id, "mail", "BEFORE_TASK", f"Sent at {fmt_ist(ml.at)} before task creation {fmt_ist(task.at)}")
                )
            continue

        if ml.at >= agreement.cutoff:
            if ml.body.startswith("HOLD "):
                rejections.append(
                    Rejection(ml.id, "mail", "AT_OR_AFTER_CUTOFF", f"Sent at {fmt_ist(ml.at)} at/after cutoff {fmt_ist(agreement.cutoff)}")
                )
            continue

        if not ml.body.startswith(required_prefix):
            rejections.append(
                Rejection(ml.id, "mail", "BAD_PREFIX", f"Body does not begin with {required_prefix!r}")
            )
            continue

        then_owner_id = owner_at(ml.at)
        then_owner = snapshot.staff(then_owner_id)
        owner_match = then_owner is not None and ml.sender == then_owner.email
        if owner_match or is_room_lead(ml.sender, ml.at):
            receipt = ml
            break
        else:
            rejections.append(
                Rejection(
                    ml.id,
                    "mail",
                    "NOT_OWNER",
                    f"Sender {ml.sender} was neither task owner at send time ({then_owner_id}) nor a granted room lead",
                )
            )

    due = task.due
    if receipt is not None:
        state = "kept" if receipt.at <= due else "late"
    elif snapshot.now <= due and snapshot.now < agreement.cutoff:
        state = "open"
    elif snapshot.now < agreement.cutoff:
        state = "overdue"
    else:
        state = "expired"

    evidence = [x for x in (task.id, latest_handoff.id if latest_handoff else None, receipt.id if receipt else None) if x]
    value: Dict[str, Any] = {
        "owner": owner,
        "handoff": latest_handoff.id if latest_handoff else None,
        "due": fmt_ist(due),
        "state": state,
        "receipt": receipt.id if receipt else None,
    }
    return FollowupResult(
        value=value,
        owner=owner,
        handoff_id=latest_handoff.id if latest_handoff else None,
        due=due,
        state=state,
        receipt_id=receipt.id if receipt else None,
        evidence_ids=tuple(evidence),
        rejections=tuple(rejections),
    )
