"""Orchestration engine with access-checked evaluation and room/timestamp-aware result cache."""
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Optional, Tuple

from renewal.action import ActionResult, evaluate_action
from renewal.agreement import AgreementResult, evaluate_agreement
from renewal.approval import ApprovalResult, evaluate_approval
from renewal.followup import FollowupResult, evaluate_followup
from renewal.models import Question
from renewal.price import PriceResult, evaluate_price
from renewal.serialize import format_output, null_answer
from renewal.snapshot import Snapshot, build_snapshot
from renewal.store import RecordStore


@dataclass(frozen=True)
class EvaluationBundle:
    question: Question
    snapshot: Snapshot
    agreement: Optional[AgreementResult]
    price: Optional[PriceResult]
    approval: Optional[ApprovalResult]
    followup: Optional[FollowupResult]
    next_action: Optional[ActionResult]
    output: Dict[str, object]


@dataclass
class _CacheEntry:
    bundle: EvaluationBundle
    room: Optional[str]
    seq: int
    staff_version: int
    room_version: int
    task_version: int


class RenewalEngine:
    """Stateful orchestrator over RecordStore with exact invalidation and replay stats."""

    def __init__(self, store: RecordStore) -> None:
        self.store = store
        self._cache: Dict[Tuple[str, str, str, datetime], _CacheEntry] = {}
        self.cache_hits: int = 0
        self.recomputed: int = 0

    def reset_stats(self) -> None:
        self.cache_hits = 0
        self.recomputed = 0

    def _is_entry_valid(self, entry: _CacheEntry, q: Question) -> bool:
        if self.store.org_staff_versions.get(q.org, 0) != entry.staff_version:
            return False
        if entry.room is None:
            # Previously task was absent or in the future; check if that task changed <= q.at
            if self.store.org_task_versions.get(q.org, 0) != entry.task_version:
                if self.store.task_has_change_up_to(q.org, q.task, entry.seq, q.at):
                    return False
            return True
        if self.store.room_versions.get((q.org, entry.room), 0) != entry.room_version:
            if self.store.room_has_change_up_to(q.org, entry.room, entry.seq, q.at):
                return False
        return True

    def evaluate(self, question: Question) -> EvaluationBundle:
        """Evaluate `question` using cache when valid, always enforcing access gate."""
        cache_key = (question.org, question.viewer, question.task, question.at)
        cached = self._cache.get(cache_key)
        if cached is not None and self._is_entry_valid(cached, question):
            self.cache_hits += 1
            bundle = cached.bundle
            if bundle.question.id == question.id:
                return bundle
            # Same (org, viewer, task, at) under a different question id
            updated_out = dict(bundle.output, q=question.id)
            return EvaluationBundle(
                question=question,
                snapshot=bundle.snapshot,
                agreement=bundle.agreement,
                price=bundle.price,
                approval=bundle.approval,
                followup=bundle.followup,
                next_action=bundle.next_action,
                output=updated_out,
            )

        self.recomputed += 1
        seq = self.store.sequence
        staff_ver = self.store.org_staff_versions.get(question.org, 0)
        task_ver = self.store.org_task_versions.get(question.org, 0)

        snapshot = build_snapshot(self.store, question)
        if not snapshot.granted or snapshot.task is None:
            # Still resolve task room if task exists (for future invalidation when access arrives)
            existing_task = self.store.get_task(question.org, question.task)
            room = existing_task.room if existing_task is not None else None
            room_ver = self.store.room_versions.get((question.org, room), 0) if room is not None else 0
            out = null_answer(question.id)
            bundle = EvaluationBundle(
                question=question,
                snapshot=snapshot,
                agreement=None,
                price=None,
                approval=None,
                followup=None,
                next_action=None,
                output=out,
            )
            self._cache[cache_key] = _CacheEntry(
                bundle=bundle,
                room=room,
                seq=seq,
                staff_version=staff_ver,
                room_version=room_ver,
                task_version=task_ver,
            )
            return bundle

        room = snapshot.task.room
        room_ver = self.store.room_versions.get((question.org, room), 0)

        ag = evaluate_agreement(question, snapshot)
        pr = evaluate_price(question, snapshot, ag)
        ap = evaluate_approval(question, snapshot, ag, pr)
        fu = evaluate_followup(question, snapshot, ag)
        ac = evaluate_action(question, snapshot, ag, ap, fu)

        out = format_output(
            question.id,
            ag.value,
            pr.value,
            ap.value,
            fu.value,
            ac.value,
        )
        bundle = EvaluationBundle(
            question=question,
            snapshot=snapshot,
            agreement=ag,
            price=pr,
            approval=ap,
            followup=fu,
            next_action=ac,
            output=out,
        )
        self._cache[cache_key] = _CacheEntry(
            bundle=bundle,
            room=room,
            seq=seq,
            staff_version=staff_ver,
            room_version=room_ver,
            task_version=task_ver,
        )
        return bundle

    def answer(self, question: Question) -> Dict[str, object]:
        return self.evaluate(question).output
