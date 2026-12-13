"""Template wording for Leena's internal summary and privacy-safe supplier hold drafts."""
from dataclasses import dataclass
from typing import Optional

from renewal.engine import EvaluationBundle
from renewal.timeutil import fmt_ist
from renewal.trace import TraceReport, build_trace


@dataclass(frozen=True)
class SupplierDraft:
    to: str
    subject: str
    body: str


_ACTION_GUIDANCE = {
    "closed": "Evidence shows the temporary capacity reservation request reached the supplier desk. Price clearance remains separate.",
    "escalate": "Cut-off has passed without a valid receipt. Flag the missed window internally; do not claim the buses are secured.",
    "pause_contact": "VP has paused supplier contact on this task. Ask the task owner to resolve the pause internally before contacting the supplier.",
    "review_price": "Price has both valid policy approvals; present the approved figures for human review. Capacity reservation is still open.",
    "request_hold": "Prepare a capacity-only hold request to preserve time before cut-off without agreeing to any price change.",
}


def build_supplier_draft(bundle: EvaluationBundle) -> Optional[SupplierDraft]:
    """Build a capacity-only supplier draft when action is request_hold or review_price and unpaused."""
    snap = bundle.snapshot
    if not snap.granted or bundle.agreement is None or bundle.approval is None or bundle.followup is None or bundle.next_action is None:
        return None
    if bundle.approval.paused:
        return None
    if bundle.followup.receipt_id is not None:
        return None
    if bundle.next_action.action not in ("request_hold", "review_price"):
        return None

    ag = bundle.agreement
    subject = f"HOLD {ag.lot} / Capacity hold request"
    body = (
        f"HOLD {ag.lot} / Capacity reservation request\n"
        f"Please keep the scheduled capacity under {ag.lot} reserved until {fmt_ist(ag.cutoff)}.\n"
        f"This message requests a temporary capacity hold only and does not agree to any commercial terms."
    )
    return SupplierDraft(to=ag.desk, subject=subject, body=body)


def build_leena_brief(bundle: EvaluationBundle, trace: Optional[TraceReport] = None) -> str:
    """Render a template-based plain-English brief for the viewer."""
    if trace is None:
        trace = build_trace(bundle)
    if not trace.granted or bundle.agreement is None or bundle.approval is None or bundle.followup is None or bundle.next_action is None:
        return (
            f"Access check failed for question {bundle.question.id} at {fmt_ist(bundle.question.at)} "
            f"({trace.deny_reason}). No task details can be shown."
        )

    ag = bundle.agreement
    pr = bundle.price
    ap = bundle.approval
    fu = bundle.followup
    ac = bundle.next_action
    owner_staff = bundle.snapshot.staff(fu.owner)
    owner_name = f"{owner_staff.name} ({fu.owner})" if owner_staff else fu.owner

    lines = [
        f"Question {bundle.question.id} @ {fmt_ist(bundle.question.at)} | Lot {ag.lot}",
        f"- [verified fact] Owner: {owner_name}; follow-up state: {fu.state} (due {fmt_ist(fu.due)}, cut-off {fmt_ist(ag.cutoff)}).",
    ]
    if fu.receipt_id:
        lines.append(f"- [verified fact] Valid receipt {fu.receipt_id} delivered to {ag.desk}.")
    else:
        lines.append(f"- [missing evidence] No valid HOLD {ag.lot} / receipt delivered to {ag.desk}.")

    if pr is not None and pr.value is not None:
        lines.append(
            f"- [calculated value] Quote {pr.quote_id} (mail {pr.letter_id}): "
            f"annual INR {pr.annual:,} vs baseline INR {ag.current:,} "
            f"(+INR {pr.increase:,}, {pr.bps} bps; year-one INR {pr.year_one:,})."
        )
    else:
        lines.append("- [missing evidence] No eligible supplier quote available.")

    lines.append(
        f"- [{'conflict' if ap.paused or (ap.over_limit and not ap.cleared) else 'verified fact'}] "
        f"Approval: over_limit={str(ap.over_limit).lower()}, cleared={str(ap.cleared).lower()}, paused={str(ap.paused).lower()} "
        f"(policy={ap.policy_id}, vp={ap.vp_signoff_id}, finance={ap.finance_signoff_id}, instruction={ap.instruction_id})."
    )
    lines.append(f"- [recommendation] Next action '{ac.action}': {_ACTION_GUIDANCE[ac.action]}")
    lines.append(
        f"- [awaiting human review] Reminder proposal: {ac.reminder}"
        + (f" (ring {ac.ring}, ledger {ac.ledger_id or 'new'})." if ac.ring else f" (ledger {ac.ledger_id or 'none'}).")
    )
    return "\n".join(lines)
