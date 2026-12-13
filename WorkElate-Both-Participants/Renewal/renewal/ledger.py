"""In-memory simulated reminder ledger keyed by (org, task). Never touches input data or decisions."""
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from renewal.engine import EvaluationBundle
from renewal.timeutil import fmt_ist


@dataclass(frozen=True)
class LedgerEntry:
    org: str
    task: str
    owner: str
    ring: Optional[str]
    status: str  # "open" | "cancelled"
    source_ledger_id: Optional[str]
    created_at: str
    updated_at: str
    last_proposal: str


class ReminderLedger:
    """Simulated reminder store with at most one visible reminder per (org, task)."""

    def __init__(self) -> None:
        self._entries: Dict[Tuple[str, str], LedgerEntry] = {}

    def get(self, org: str, task_id: str) -> Optional[LedgerEntry]:
        return self._entries.get((org, task_id))

    def all_entries(self) -> List[LedgerEntry]:
        return list(self._entries.values())

    def apply(self, bundle: EvaluationBundle) -> Optional[LedgerEntry]:
        """Apply a question's reminder proposal idempotently, preserving timestamps on replay."""
        if (
            not bundle.snapshot.granted
            or bundle.snapshot.task is None
            or bundle.followup is None
            or bundle.next_action is None
        ):
            return None

        org = bundle.question.org
        task_id = bundle.snapshot.task.id
        key = (org, task_id)
        proposal = bundle.next_action.reminder
        owner = bundle.followup.owner
        ring = bundle.next_action.ring
        now_str = fmt_ist(bundle.question.at)
        source_id = bundle.next_action.ledger_id
        existing = self._entries.get(key)

        if proposal == "none":
            return existing

        if proposal in ("create", "keep"):
            if existing is not None and existing.status == "open" and existing.owner == owner and existing.ring == ring:
                return existing
            created_at = existing.created_at if existing is not None else now_str
            entry = LedgerEntry(
                org=org,
                task=task_id,
                owner=owner,
                ring=ring,
                status="open",
                source_ledger_id=source_id,
                created_at=created_at,
                updated_at=now_str,
                last_proposal=proposal,
            )
            self._entries[key] = entry
            return entry

        if proposal == "replace":
            if (
                existing is not None
                and existing.status == "open"
                and existing.owner == owner
                and existing.ring == ring
                and existing.source_ledger_id == source_id
            ):
                return existing
            created_at = existing.created_at if existing is not None else now_str
            entry = LedgerEntry(
                org=org,
                task=task_id,
                owner=owner,
                ring=ring,
                status="open",
                source_ledger_id=source_id,
                created_at=created_at,
                updated_at=now_str,
                last_proposal="replace",
            )
            self._entries[key] = entry
            return entry

        if proposal == "cancel":
            if existing is not None and existing.status == "cancelled":
                return existing
            created_at = existing.created_at if existing is not None else now_str
            entry = LedgerEntry(
                org=org,
                task=task_id,
                owner=owner,
                ring=None,
                status="cancelled",
                source_ledger_id=source_id,
                created_at=created_at,
                updated_at=now_str,
                last_proposal="cancel",
            )
            self._entries[key] = entry
            return entry

        raise ValueError(f"Unknown reminder proposal: {proposal!r}")

    def write_jsonl(self, path: Path) -> None:
        """Persist simulated reminder ledger to a separate JSONL file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for e in self._entries.values():
                handle.write(
                    json.dumps(
                        {
                            "org": e.org,
                            "task": e.task,
                            "owner": e.owner,
                            "ring": e.ring,
                            "status": e.status,
                            "source_ledger_id": e.source_ledger_id,
                            "created_at": e.created_at,
                            "updated_at": e.updated_at,
                            "last_proposal": e.last_proposal,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
