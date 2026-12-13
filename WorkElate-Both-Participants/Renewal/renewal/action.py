"""Action decision module: next action and reminder proposal."""
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

from renewal.agreement import AgreementResult, Rejection
from renewal.approval import ApprovalResult
from renewal.followup import FollowupResult
from renewal.models import Question, Reminder
from renewal.snapshot import Snapshot
from renewal.timeutil import fmt_ist


@dataclass(frozen=True)
class ActionResult:
    value: Dict[str, Any]
    action: str
    reminder: str
    ring: Optional[str]
    ledger_id: Optional[str]
    evidence_ids: Tuple[str, ...]
    rejections: Tuple[Rejection, ...]


def evaluate_action(
    question: Question,
    snapshot: Snapshot,
    agreement: AgreementResult,
    approval: ApprovalResult,
    followup: FollowupResult,
) -> ActionResult:
    """Evaluate the `next` decision from earlier decisions and snapshot."""
    if not snapshot.granted or snapshot.task is None:
        raise ValueError("evaluate_action requires a granted snapshot")

    task = snapshot.task
    if followup.receipt_id is not None:
        action = "closed"
    elif snapshot.now >= agreement.cutoff:
        action = "escalate"
    elif approval.paused:
        action = "pause_contact"
    elif approval.cleared:
        action = "review_price"
    else:
        action = "request_hold"

    rejections: List[Rejection] = []
    task_reminders: List[Reminder] = []
    for r in snapshot.reminders:
        if r.task != task.id:
            rejections.append(
                Rejection(r.id, "reminders", "OTHER_TASK", f"Reminder is for task {r.task}, not {task.id}")
            )
        else:
            task_reminders.append(r)

    latest_rem: Optional[Reminder] = task_reminders[-1] if task_reminders else None
    live = bool(latest_rem is not None and latest_rem.status == "open")

    if followup.receipt_id is not None or snapshot.now >= agreement.cutoff:
        ring: Optional[str] = None
        reminder = "cancel" if live else "none"
    else:
        ring_dt = task.due - timedelta(minutes=15)
        if not live:
            reminder = "create"
        elif latest_rem is not None and latest_rem.owner == followup.owner and latest_rem.due == ring_dt:
            reminder = "keep"
        else:
            reminder = "replace"
        ring = fmt_ist(ring_dt)

    evidence = (latest_rem.id,) if latest_rem is not None else ()
    value: Dict[str, Any] = {
        "action": action,
        "reminder": reminder,
        "ring": ring,
        "ledger": latest_rem.id if latest_rem else None,
    }
    return ActionResult(
        value=value,
        action=action,
        reminder=reminder,
        ring=ring,
        ledger_id=latest_rem.id if latest_rem else None,
        evidence_ids=evidence,
        rejections=tuple(rejections),
    )
