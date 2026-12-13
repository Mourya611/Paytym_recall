"""Price decision module: selects highest eligible quotation and computes exact INR/bps."""
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from renewal.agreement import AgreementResult, Rejection
from renewal.models import Document, Mail, Question
from renewal.money import parse_money_line, rdiv
from renewal.snapshot import Snapshot
from renewal.timeutil import fmt_ist


@dataclass(frozen=True)
class PriceResult:
    value: Optional[Dict[str, Any]]
    quote_id: Optional[str]
    letter_id: Optional[str]
    annual: Optional[int]
    increase: Optional[int]
    bps: Optional[int]
    year_one: Optional[int]
    evidence_ids: Tuple[str, ...]
    rejections: Tuple[Rejection, ...]


def evaluate_price(
    question: Question,
    snapshot: Snapshot,
    agreement: AgreementResult,
) -> PriceResult:
    """Evaluate the `price` decision from an access-checked, time-filtered snapshot."""
    if not snapshot.granted:
        raise ValueError("evaluate_price requires a granted snapshot")

    docs_by_id: Dict[str, Document] = {d.id: d for d in snapshot.documents}
    candidates: List[Tuple[int, datetime, str, Document, Mail]] = []
    rejections: List[Rejection] = []
    attached_doc_ids = set()

    for ml in snapshot.mail:
        if ml.delivery != "received":
            if any(docs_by_id.get(fid) and docs_by_id[fid].kind == "quotation" for fid in ml.files):
                rejections.append(
                    Rejection(ml.id, "mail", "NOT_RECEIVED", f"Mail delivery is {ml.delivery}, not received")
                )
            continue
        if ml.sender != agreement.sender:
            if ml.files or "increase" in ml.body.lower() or "fee schedule" in ml.body.lower():
                rejections.append(
                    Rejection(
                        ml.id,
                        "mail",
                        "WRONG_SENDER",
                        f"Sender {ml.sender} does not match authorised supplier {agreement.sender}",
                    )
                )
            for fid in ml.files:
                d = docs_by_id.get(fid)
                if d and d.kind == "quotation":
                    rejections.append(
                        Rejection(
                            d.id,
                            "documents",
                            "WRONG_SENDER",
                            f"Quotation attached only to mail {ml.id} from {ml.sender}",
                        )
                    )
            continue

        for fid in ml.files:
            attached_doc_ids.add(fid)
            d = docs_by_id.get(fid)
            if d is None:
                rejections.append(
                    Rejection(fid, "documents", "NOT_VISIBLE", f"Attached document {fid} is not visible")
                )
                continue
            if d.kind != "quotation":
                continue
            if d.status != "issued":
                code = "DRAFT" if d.status == "draft" else "NOT_ISSUED"
                rejections.append(
                    Rejection(d.id, "documents", code, f"Quotation status is {d.status}")
                )
                continue
            if d.parent != agreement.source:
                rejections.append(
                    Rejection(
                        d.id,
                        "documents",
                        "OTHER_PARENT",
                        f"Quotation parent {d.parent} != {agreement.source}",
                    )
                )
                continue
            if d.lot != agreement.lot:
                rejections.append(
                    Rejection(
                        d.id,
                        "documents",
                        "WRONG_LOT",
                        f"Quotation lot {d.lot} != {agreement.lot}",
                    )
                )
                continue
            if d.effective > snapshot.now:
                rejections.append(
                    Rejection(
                        d.id,
                        "documents",
                        "NOT_EFFECTIVE",
                        f"Quotation effective {fmt_ist(d.effective)} is after {fmt_ist(snapshot.now)}",
                    )
                )
                continue
            if d.access_ends is not None and snapshot.now >= d.access_ends:
                # Never expose contents of an access-ended quote
                rejections.append(
                    Rejection(
                        d.id,
                        "documents",
                        "ACCESS_ENDED",
                        f"Quotation access ended at {fmt_ist(d.access_ends)}",
                    )
                )
                continue
            if d.revision is None:
                raise ValueError(f"Eligible quotation {d.id!r} missing integer revision")
            candidates.append((int(d.revision), ml.at, ml.id, d, ml))

    # Also note unattached quotations in the room on the same parent for trace clarity
    for d in snapshot.documents:
        if d.kind == "quotation" and d.parent == agreement.source and d.id not in attached_doc_ids:
            if d.access_ends is not None and snapshot.now >= d.access_ends:
                rejections.append(
                    Rejection(d.id, "documents", "ACCESS_ENDED", f"Quotation access ended at {fmt_ist(d.access_ends)}")
                )
            elif d.status == "draft":
                rejections.append(
                    Rejection(d.id, "documents", "DRAFT", "Quotation is a draft and not attached to supplier mail")
                )
            else:
                rejections.append(
                    Rejection(d.id, "documents", "NOT_RECEIVED", "Quotation not attached to any received email from supplier")
                )

    if not candidates:
        return PriceResult(
            value=None,
            quote_id=None,
            letter_id=None,
            annual=None,
            increase=None,
            bps=None,
            year_one=None,
            evidence_ids=(),
            rejections=tuple(rejections),
        )

    best_rev, _, _, best_doc, best_mail = max(candidates, key=lambda c: (c[0], c[1], c[2]))

    for rev, _, ml_id, doc, _ in candidates:
        if doc.id != best_doc.id:
            rejections.append(
                Rejection(
                    doc.id,
                    "documents",
                    "LOWER_REVISION",
                    f"Revision r{rev} superseded by r{best_rev} ({best_doc.id})",
                )
            )
        elif ml_id != best_mail.id:
            rejections.append(
                Rejection(
                    ml_id,
                    "mail",
                    "EARLIER_LETTER",
                    f"Earlier delivery of {best_doc.id}; latest is {best_mail.id}",
                )
            )

    fleet = parse_money_line(best_doc.text, "Fleet", annual=True, required=True)
    dispatch = parse_money_line(best_doc.text, "Dispatch", annual=True, required=False)
    mobilisation = parse_money_line(best_doc.text, "Mobilisation", annual=False, required=False)

    annual = fleet + dispatch
    increase = annual - agreement.current
    bps = rdiv(10000 * increase, agreement.current)
    year_one = annual + mobilisation

    value: Dict[str, Any] = {
        "quote": best_doc.id,
        "letter": best_mail.id,
        "annual": annual,
        "increase": increase,
        "bps": bps,
        "year_one": year_one,
    }
    return PriceResult(
        value=value,
        quote_id=best_doc.id,
        letter_id=best_mail.id,
        annual=annual,
        increase=increase,
        bps=bps,
        year_one=year_one,
        evidence_ids=(best_doc.id, best_mail.id),
        rejections=tuple(rejections),
    )
