"""Dynamic, snapshot-aware bus booking quantity investigation (no hardcoded values)."""
from dataclasses import dataclass
import re
from typing import Optional, Tuple

from renewal.action import ActionResult
from renewal.agreement import AgreementResult
from renewal.followup import FollowupResult
from renewal.models import Mail, Question
from renewal.snapshot import Snapshot
from renewal.timeutil import fmt_ist

_KEEP_BUSES_RE = re.compile(r"\bkeep\s+(\d+)\s+(?:buses|vehicles|shuttles)\b", re.I)
_EXPLICIT_QTY_RE = re.compile(r"\b(\d+)\s+(?:buses|vehicles|shuttles)\b", re.I)


@dataclass(frozen=True)
class BookingInvestigationResult:
    granted: bool
    org: str
    location: Optional[str]
    supplier: Optional[str]
    shift: Optional[str]
    schedule: Optional[str]
    booking_desk: Optional[str]
    cutoff_ist: Optional[str]
    required_buses: Optional[int]
    confirmed_buses: Optional[int]
    pending_buses: Optional[int]
    booking_status: str  # "confirmed" | "partially_confirmed" | "confirmed_quantity_unknown" | "not_confirmed" | "expired_unconfirmed" | "access_denied"
    booking_status_label: str
    last_confirmation_ist: Optional[str]
    receipt_id: Optional[str]
    quantity_basis: str
    explanation: str
    recommended_action: Optional[str]


def _parse_contract_header(title: str, text: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Extract (location, supplier, shift) from agreement title or first line."""
    line = ""
    for raw in (title, text.splitlines()[0] if text else ""):
        if "/" in raw:
            line = raw
            break
    if not line:
        return None, None, None
    parts = [p.strip() for p in line.split("/")]
    location = parts[0] if len(parts) >= 1 and parts[0] else None
    supplier = parts[1] if len(parts) >= 2 and parts[1] else None
    shift = None
    if len(parts) >= 3:
        shift = re.sub(r"\s+(?:renewal|SIGNED|DRAFT).*$", "", parts[2], flags=re.I).strip() or None
    return location, supplier, shift


def evaluate_booking_quantities(
    question: Question,
    snapshot: Snapshot,
    agreement: Optional[AgreementResult],
    followup: Optional[FollowupResult],
    action: Optional[ActionResult],
) -> BookingInvestigationResult:
    """Calculate required, confirmed, and pending bus quantities strictly from eligible snapshot records."""
    if not snapshot.granted or agreement is None or followup is None or action is None:
        return BookingInvestigationResult(
            granted=False,
            org=question.org,
            location=None,
            supplier=None,
            shift=None,
            schedule=None,
            booking_desk=None,
            cutoff_ist=None,
            required_buses=None,
            confirmed_buses=None,
            pending_buses=None,
            booking_status="access_denied",
            booking_status_label="Access Restricted",
            last_confirmation_ist=None,
            receipt_id=None,
            quantity_basis="none",
            explanation="Viewer does not hold a room access grant at this snapshot; quantities cannot be retrieved.",
            recommended_action=None,
        )

    src_doc = next((d for d in snapshot.documents if d.id == agreement.source), None)
    src_title = src_doc.title if src_doc else ""
    src_text = src_doc.text if src_doc else ""
    location, supplier, shift = _parse_contract_header(src_title, src_text)

    m_req = _KEEP_BUSES_RE.search(src_text)
    required_buses: Optional[int] = int(m_req.group(1)) if m_req else None

    receipt_mail: Optional[Mail] = (
        next((m for m in snapshot.mail if m.id == followup.receipt_id), None)
        if followup.receipt_id
        else None
    )

    cutoff_ist = fmt_ist(agreement.cutoff)

    if receipt_mail is None:
        confirmed_buses: Optional[int] = 0
        pending_buses: Optional[int] = required_buses if required_buses is not None else None
        is_expired = followup.state == "expired" or snapshot.now >= agreement.cutoff
        booking_status = "expired_unconfirmed" if is_expired else "not_confirmed"
        status_label = "Window Expired (0 Confirmed)" if is_expired else "Not Confirmed (0 Booked)"
        basis = (
            f"Contract specifies {required_buses} buses for schedule {agreement.lot}; "
            "no valid delivered HOLD email reached the booking desk before this snapshot."
            if required_buses is not None
            else "No valid delivered HOLD email reached the booking desk; contract bus count is not specified."
        )
        explanation = (
            f"As of {fmt_ist(snapshot.now)}, no qualifying email starting with 'HOLD {agreement.lot} / ' "
            f"from the task owner or granted lead was delivered to {agreement.desk}. "
            + (
                f"Required buses: {required_buses}; confirmed: 0; pending: {pending_buses}."
                if required_buses is not None
                else "Required bus quantity is not specified in the agreement."
            )
        )
        return BookingInvestigationResult(
            granted=True,
            org=question.org,
            location=location,
            supplier=supplier,
            shift=shift,
            schedule=agreement.lot,
            booking_desk=agreement.desk,
            cutoff_ist=cutoff_ist,
            required_buses=required_buses,
            confirmed_buses=confirmed_buses,
            pending_buses=pending_buses,
            booking_status=booking_status,
            booking_status_label=status_label,
            last_confirmation_ist=None,
            receipt_id=None,
            quantity_basis=basis,
            explanation=explanation,
            recommended_action=action.action,
        )

    # Valid receipt exists: derive confirmed quantity strictly from explicit evidence without double-counting duplicates
    m_mail_qty = _EXPLICIT_QTY_RE.search(receipt_mail.body)
    explicit_mail_qty = int(m_mail_qty.group(1)) if m_mail_qty else None
    last_conf_ist = fmt_ist(receipt_mail.at)

    if explicit_mail_qty is not None:
        confirmed_buses = explicit_mail_qty
        basis = f"Explicit quantity ({explicit_mail_qty} buses) stated in qualifying delivery to {agreement.desk}."
    elif required_buses is not None:
        confirmed_buses = required_buses
        basis = (
            f"Lot-level reservation ('HOLD {agreement.lot} / ') delivered to {agreement.desk} "
            f"exercising the signed contract's {required_buses}-bus capacity option."
        )
    else:
        confirmed_buses = None
        basis = (
            f"Lot-level reservation ('HOLD {agreement.lot} / ') delivered to {agreement.desk}, "
            "but neither the receipt nor the contract specifies an explicit bus count."
        )

    if required_buses is not None and confirmed_buses is not None:
        pending_buses = max(0, required_buses - confirmed_buses)
        if confirmed_buses >= required_buses:
            booking_status = "confirmed"
            status_label = f"Confirmed ({confirmed_buses}/{required_buses} Booked)"
        else:
            booking_status = "partially_confirmed"
            status_label = f"Partially Confirmed ({confirmed_buses}/{required_buses} Booked)"
    elif confirmed_buses is None:
        pending_buses = None
        booking_status = "confirmed_quantity_unknown"
        status_label = "Lot Reserved (Quantity Unknown)"
    else:
        pending_buses = None
        booking_status = "confirmed"
        status_label = f"Confirmed ({confirmed_buses} Booked)"

    explanation = (
        f"Qualifying delivery from {receipt_mail.sender} to {agreement.desk} at {last_conf_ist} "
        f"satisfied the 'HOLD {agreement.lot} / ' requirement ({followup.state}). {basis}"
    )

    return BookingInvestigationResult(
        granted=True,
        org=question.org,
        location=location,
        supplier=supplier,
        shift=shift,
        schedule=agreement.lot,
        booking_desk=agreement.desk,
        cutoff_ist=cutoff_ist,
        required_buses=required_buses,
        confirmed_buses=confirmed_buses,
        pending_buses=pending_buses,
        booking_status=booking_status,
        booking_status_label=status_label,
        last_confirmation_ist=last_conf_ist,
        receipt_id=receipt_mail.id,
        quantity_basis=basis,
        explanation=explanation,
        recommended_action=action.action,
    )
