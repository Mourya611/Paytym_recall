"""Agreement decision module: extracts base terms and signed effective riders."""
from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any, Dict, List, Tuple

from renewal.models import Document, Question
from renewal.money import parse_money_line
from renewal.snapshot import Snapshot
from renewal.timeutil import fmt_ist, parse_ts

_LOT_RE = re.compile(r"Schedule (\S+?)\.(?:\s|$)")
_SENDER_RE = re.compile(r"Only offers from (\S+) count")
_DESK_CUTOFF_RE = re.compile(r"Write to (\S+) before (\S+) to keep")


@dataclass(frozen=True)
class Rejection:
    record_id: str
    table: str
    reason: str
    detail: str


@dataclass(frozen=True)
class AgreementResult:
    value: Dict[str, Any]
    source: str
    riders: Tuple[str, ...]
    lot: str
    sender: str
    desk: str
    cutoff: datetime
    original: int
    current: int
    evidence_ids: Tuple[str, ...]
    rejections: Tuple[Rejection, ...]


def evaluate_agreement(question: Question, snapshot: Snapshot) -> AgreementResult:
    """Evaluate the `agreement` decision from an access-checked, time-filtered snapshot."""
    if not snapshot.granted or snapshot.task is None:
        raise ValueError("evaluate_agreement requires a granted snapshot")

    docs_by_id = {d.id: d for d in snapshot.documents}
    src = docs_by_id.get(snapshot.task.source)
    if src is None:
        raise ValueError(f"Task source document {snapshot.task.source!r} is not visible in snapshot")
    if src.kind != "agreement" or src.status != "signed":
        raise ValueError(f"Task source document {src.id!r} is not a signed agreement")

    m_lot = _LOT_RE.search(src.text)
    m_sender = _SENDER_RE.search(src.text)
    m_desk = _DESK_CUTOFF_RE.search(src.text)
    if not m_lot or not m_sender or not m_desk:
        raise ValueError(f"Agreement {src.id!r} missing required clause(s)")

    lot = m_lot.group(1)
    sender = m_sender.group(1)
    desk = m_desk.group(1)
    cutoff = parse_ts(m_desk.group(2))

    series_latest: Dict[str, Document] = {}
    rejections: List[Rejection] = []

    for doc in snapshot.documents:
        if doc.kind != "amendment":
            continue
        if doc.parent != src.id:
            rejections.append(
                Rejection(doc.id, "documents", "OTHER_PARENT", f"Amendment parent {doc.parent} != {src.id}")
            )
            continue
        if doc.status != "signed":
            code = "DRAFT" if doc.status == "draft" else "NOT_SIGNED"
            rejections.append(
                Rejection(doc.id, "documents", code, f"Amendment status is {doc.status}")
            )
            continue
        if doc.effective > snapshot.now:
            rejections.append(
                Rejection(
                    doc.id,
                    "documents",
                    "NOT_EFFECTIVE",
                    f"Effective {fmt_ist(doc.effective)} is after {fmt_ist(snapshot.now)}",
                )
            )
            continue
        series_key = doc.series or doc.id
        prev = series_latest.get(series_key)
        if prev is not None:
            rejections.append(
                Rejection(
                    prev.id,
                    "documents",
                    "SUPERSEDED_RIDER",
                    f"Replaced by newer signed rider {doc.id} in series {series_key}",
                )
            )
        series_latest[series_key] = doc

    riders = list(series_latest.values())
    original = parse_money_line(src.text, "Fleet", annual=True, required=True)
    rider_delta = sum(
        parse_money_line(r.text, "Standby vehicles", annual=True, required=False)
        - parse_money_line(r.text, "Service credit", annual=True, required=False)
        for r in riders
    )
    current = original + rider_delta
    rider_ids = tuple(sorted(r.id for r in riders))

    value: Dict[str, Any] = {
        "source": src.id,
        "riders": list(rider_ids),
        "lot": lot,
        "desk": desk,
        "cutoff": fmt_ist(cutoff),
        "original": original,
        "current": current,
    }
    return AgreementResult(
        value=value,
        source=src.id,
        riders=rider_ids,
        lot=lot,
        sender=sender,
        desk=desk,
        cutoff=cutoff,
        original=original,
        current=current,
        evidence_ids=(src.id, *rider_ids),
        rejections=tuple(rejections),
    )
