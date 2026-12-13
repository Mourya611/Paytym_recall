"""Indexed in-memory store with deduplication, conflict rejection, and room versioning."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from renewal.loader import TABLES, load_tables, parse_record, record_digest
from renewal.models import Access, Document, Staff, Task


@dataclass(frozen=True)
class ApplyOutcome:
    status: str  # "accepted" | "duplicate" | "conflict"
    table: str
    org: str
    record_id: str
    room: Optional[str]
    at: Optional[datetime]
    detail: str = ""


@dataclass(frozen=True)
class ChangeEvent:
    seq: int
    table: str
    org: str
    room: Optional[str]
    at: Optional[datetime]
    record_id: str


class RecordStore:
    """Indexed, org-isolated store supporting bulk load and incremental updates."""

    def __init__(self) -> None:
        self._room_records: Dict[Tuple[str, str, str], List[Any]] = defaultdict(list)
        self._room_keys: Dict[Tuple[str, str, str], List[Tuple[datetime, str]]] = defaultdict(list)
        self._staff: Dict[Tuple[str, str], Staff] = {}
        self._staff_by_email: Dict[Tuple[str, str], List[Staff]] = defaultdict(list)
        self._tasks: Dict[Tuple[str, str], Task] = {}

        # Dedupe/conflict tracking keyed by (table, org, id)
        self._digests: Dict[Tuple[str, str, str], bytes] = {}
        self._records_by_key: Dict[Tuple[str, str, str], Any] = {}

        self.accepted_count: int = 0
        self.duplicate_count: int = 0
        self.conflict_count: int = 0
        self.conflicts: List[ApplyOutcome] = []

        # Versioning & change log for incremental invalidation
        self._seq: int = 0
        self.room_versions: Dict[Tuple[str, str], int] = defaultdict(int)
        self.org_staff_versions: Dict[str, int] = defaultdict(int)
        self.org_task_versions: Dict[str, int] = defaultdict(int)
        self._room_changes: Dict[Tuple[str, str], List[Tuple[int, datetime]]] = defaultdict(list)
        self._task_changes: Dict[Tuple[str, str], List[Tuple[int, datetime]]] = defaultdict(list)

    @classmethod
    def from_folder(cls, folder: Path) -> "RecordStore":
        """Load all 10 tables from `folder` into an indexed store."""
        store = cls()
        loaded = load_tables(folder)
        store.bulk_load(loaded)
        return store

    def bulk_load(self, tables_data: Dict[str, List[Tuple[Any, bytes]]]) -> None:
        """Load pre-parsed tables efficiently, verifying duplicates/conflicts."""
        for table in TABLES:
            entries = tables_data.get(table, [])
            if table == "staff":
                for rec, digest in entries:
                    self._apply_parsed(table, rec, digest)
                continue

            # Deduplicate and validate conflicts first, then batch-sort per (table, org, room)
            grouped: Dict[Tuple[str, str], List[Any]] = defaultdict(list)
            for rec, digest in entries:
                key = (table, rec.org, rec.id)
                existing_digest = self._digests.get(key)
                if existing_digest is not None:
                    if existing_digest == digest:
                        self.duplicate_count += 1
                    else:
                        self.conflict_count += 1
                        self.conflicts.append(
                            ApplyOutcome(
                                status="conflict",
                                table=table,
                                org=rec.org,
                                record_id=rec.id,
                                room=rec.room,
                                at=rec.at,
                                detail="Same id with different content rejected",
                            )
                        )
                    continue

                self._digests[key] = digest
                self._records_by_key[key] = rec
                self.accepted_count += 1
                self._seq += 1
                grouped[(rec.org, rec.room)].append(rec)
                if table == "tasks":
                    self._tasks[(rec.org, rec.id)] = rec
                    self.org_task_versions[rec.org] += 1
                    self._task_changes[(rec.org, rec.id)].append((self._seq, rec.at))
                self.room_versions[(rec.org, rec.room)] += 1
                self._room_changes[(rec.org, rec.room)].append((self._seq, rec.at))

            for (org, room), recs in grouped.items():
                rkey = (table, org, room)
                existing = self._room_records[rkey]
                if not existing:
                    recs.sort(key=lambda r: (r.at, r.id))
                    self._room_records[rkey] = recs
                    self._room_keys[rkey] = [(r.at, r.id) for r in recs]
                else:
                    for rec in recs:
                        self._insert_sorted(rkey, rec)

    def _insert_sorted(self, rkey: Tuple[str, str, str], rec: Any) -> None:
        sort_key = (rec.at, rec.id)
        keys = self._room_keys[rkey]
        idx = bisect_left(keys, sort_key)
        keys.insert(idx, sort_key)
        self._room_records[rkey].insert(idx, rec)

    def apply(self, table: str, record_or_dict: Any, digest: Optional[bytes] = None) -> ApplyOutcome:
        """Apply a single record (raw dict or typed model) incrementally."""
        if table not in TABLES:
            raise ValueError(f"Unknown table {table!r}")
        if isinstance(record_or_dict, dict):
            rec = parse_record(table, record_or_dict, source="<apply>", line_no=1)
        else:
            rec = record_or_dict
        computed_digest = record_digest(rec) if digest is None else digest
        return self._apply_parsed(table, rec, computed_digest)

    def _apply_parsed(self, table: str, rec: Any, digest: bytes) -> ApplyOutcome:
        key = (table, rec.org, rec.id)
        room = getattr(rec, "room", None)
        at = getattr(rec, "at", None)
        existing_digest = self._digests.get(key)
        if existing_digest is not None:
            if existing_digest == digest:
                self.duplicate_count += 1
                return ApplyOutcome("duplicate", table, rec.org, rec.id, room, at, "Identical duplicate ignored")
            self.conflict_count += 1
            outcome = ApplyOutcome(
                "conflict",
                table,
                rec.org,
                rec.id,
                room,
                at,
                "Conflicting record for existing id rejected",
            )
            self.conflicts.append(outcome)
            return outcome

        self._digests[key] = digest
        self._records_by_key[key] = rec
        self.accepted_count += 1
        self._seq += 1

        if table == "staff":
            self._staff[(rec.org, rec.id)] = rec
            self._staff_by_email[(rec.org, rec.email)].append(rec)
            self.org_staff_versions[rec.org] += 1
        else:
            self._insert_sorted((table, rec.org, rec.room), rec)
            if table == "tasks":
                self._tasks[(rec.org, rec.id)] = rec
                self.org_task_versions[rec.org] += 1
                self._task_changes[(rec.org, rec.id)].append((self._seq, rec.at))
            self.room_versions[(rec.org, rec.room)] += 1
            self._room_changes[(rec.org, rec.room)].append((self._seq, rec.at))

        return ApplyOutcome("accepted", table, rec.org, rec.id, room, at)

    @property
    def sequence(self) -> int:
        return self._seq

    def get_task(self, org: str, task_id: str) -> Optional[Task]:
        return self._tasks.get((org, task_id))

    def get_staff(self, org: str, staff_id: str) -> Optional[Staff]:
        return self._staff.get((org, staff_id))

    def get_staff_by_email(self, org: str, email: str) -> List[Staff]:
        return list(self._staff_by_email.get((org, email), ()))

    def query_room_until(self, table: str, org: str, room: str, now: datetime) -> List[Any]:
        """Return records in `(table, org, room)` with `at <= now` sorted by `(at, id)`."""
        rkey = (table, org, room)
        keys = self._room_keys.get(rkey)
        if not keys:
            return []
        # Any tuple (now, max_str) isn't needed if we compare timestamps; use bisect on keys with sentinel or custom
        # Since all ids are strings, compare `(at, '')` vs `at <= now`:
        # Actually bisect_right with (now, '\uffff' * 64) could fail if id > that; safest: bisect_right on dates or loop.
        # Even simpler and exact: compare key[0] <= now via bisect_right using a tiny wrapper or high unicode char '\U0010ffff'.
        idx = bisect_right(keys, (now, "\U0010ffff"))
        return self._room_records[rkey][:idx]

    def room_has_change_up_to(
        self,
        org: str,
        room: str,
        since_seq: int,
        question_at: datetime,
    ) -> bool:
        """True if any record arrived in `(org, room)` after `since_seq` with `at <= question_at`."""
        for seq, rec_at in reversed(self._room_changes.get((org, room), ())):
            if seq <= since_seq:
                break
            if rec_at <= question_at:
                return True
        return False

    def task_has_change_up_to(
        self,
        org: str,
        task_id: str,
        since_seq: int,
        question_at: datetime,
    ) -> bool:
        """True if a task record for `(org, task_id)` arrived after `since_seq` with `at <= question_at`."""
        for seq, rec_at in reversed(self._task_changes.get((org, task_id), ())):
            if seq <= since_seq:
                break
            if rec_at <= question_at:
                return True
        return False
