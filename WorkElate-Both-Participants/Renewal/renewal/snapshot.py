"""Access gate and time-filtered room snapshot."""
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from renewal.models import (
    Access,
    Chat,
    Document,
    Handoff,
    Mail,
    Policy,
    Question,
    Reminder,
    Signoff,
    Staff,
    Task,
)
from renewal.store import RecordStore


@dataclass(frozen=True)
class Snapshot:
    """Access-checked, time-filtered view of one room at `question.at`."""

    granted: bool
    org: str
    viewer: str
    now: datetime
    deny_reason: Optional[str] = None
    task: Optional[Task] = None
    access: Tuple[Access, ...] = ()
    documents: Tuple[Document, ...] = ()
    mail: Tuple[Mail, ...] = ()
    chat: Tuple[Chat, ...] = ()
    signoffs: Tuple[Signoff, ...] = ()
    policy: Tuple[Policy, ...] = ()
    handoffs: Tuple[Handoff, ...] = ()
    reminders: Tuple[Reminder, ...] = ()
    _staff_by_id: Optional[Dict[str, Staff]] = None
    _staff_by_email: Optional[Dict[str, Tuple[Staff, ...]]] = None

    def staff(self, staff_id: str) -> Optional[Staff]:
        if not self.granted or self._staff_by_id is None:
            return None
        return self._staff_by_id.get(staff_id)

    def staff_for_email(self, email: str) -> Tuple[Staff, ...]:
        if not self.granted or self._staff_by_email is None:
            return ()
        return self._staff_by_email.get(email, ())


def build_snapshot(store: RecordStore, question: Question) -> Snapshot:
    """Enforce access gate and build a time-filtered room snapshot for `question`."""
    org = question.org
    now = question.at
    task = store.get_task(org, question.task)
    if task is None or task.at > now:
        return Snapshot(
            granted=False,
            org=org,
            viewer=question.viewer,
            now=now,
            deny_reason="TASK_NOT_FOUND" if task is None else "TASK_IN_FUTURE",
        )

    access_rows = store.query_room_until("access", org, task.room, now)
    viewer_state: Optional[str] = None
    for row in reversed(access_rows):
        if row.viewer == question.viewer:
            viewer_state = row.state
            break

    if viewer_state != "grant":
        return Snapshot(
            granted=False,
            org=org,
            viewer=question.viewer,
            now=now,
            deny_reason="ACCESS_REVOKED" if viewer_state == "revoke" else "NO_ACCESS_GRANT",
        )

    room = task.room
    docs = tuple(store.query_room_until("documents", org, room, now))
    mail = tuple(store.query_room_until("mail", org, room, now))
    chat = tuple(store.query_room_until("chat", org, room, now))
    signoffs = tuple(store.query_room_until("signoffs", org, room, now))
    policy = tuple(store.query_room_until("policy", org, room, now))
    handoffs = tuple(store.query_room_until("handoffs", org, room, now))
    reminders = tuple(store.query_room_until("reminders", org, room, now))

    # Build a small local staff lookup only for staff referenced in this org snapshot
    staff_by_id: Dict[str, Staff] = {}
    staff_by_email: Dict[str, Tuple[Staff, ...]] = {}

    def _add_staff(sid: Optional[str]) -> None:
        if not sid or sid in staff_by_id:
            return
        st = store.get_staff(org, sid)
        if st is not None:
            staff_by_id[sid] = st

    _add_staff(task.owner)
    _add_staff(question.viewer)
    for a in access_rows:
        _add_staff(a.viewer)
    for h in handoffs:
        _add_staff(h.to)
    for p in policy:
        _add_staff(p.vp)
        _add_staff(p.finance)
    for s in signoffs:
        _add_staff(s.by)
    for c in chat:
        _add_staff(c.writer)
    for r in reminders:
        _add_staff(r.owner)
    for m in mail:
        if m.sender not in staff_by_email:
            matches = tuple(store.get_staff_by_email(org, m.sender))
            staff_by_email[m.sender] = matches
            for st in matches:
                staff_by_id[st.id] = st

    return Snapshot(
        granted=True,
        org=org,
        viewer=question.viewer,
        now=now,
        task=task,
        access=tuple(access_rows),
        documents=docs,
        mail=mail,
        chat=chat,
        signoffs=signoffs,
        policy=policy,
        handoffs=handoffs,
        reminders=reminders,
        _staff_by_id=staff_by_id,
        _staff_by_email=staff_by_email,
    )
