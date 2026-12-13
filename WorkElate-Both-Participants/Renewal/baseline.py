"""Unindexed linear-scan baseline reusing the exact same decision modules."""
import argparse
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

from renewal.action import evaluate_action
from renewal.agreement import evaluate_agreement
from renewal.approval import evaluate_approval
from renewal.followup import evaluate_followup
from renewal.loader import LoadError, TABLES, load_questions, load_tables
from renewal.models import Question, Staff, Task
from renewal.price import evaluate_price
from renewal.serialize import dumps_jsonl_line, format_output, null_answer
from renewal.snapshot import Snapshot


class BaselineStore:
    """Flat, unindexed record lists that scan all rows on every lookup."""

    def __init__(self, tables: Dict[str, List[Any]]) -> None:
        self.tables = tables

    @classmethod
    def from_folder(cls, folder: Path) -> "BaselineStore":
        loaded = load_tables(folder)
        return cls({tbl: [rec for rec, _ in entries] for tbl, entries in loaded.items()})

    def _scan_room_until(self, table: str, org: str, room: str, now) -> Tuple[Any, ...]:
        rows = [
            r
            for r in self.tables[table]
            if r.org == org and r.room == room and r.at <= now
        ]
        rows.sort(key=lambda r: (r.at, r.id))
        return tuple(rows)

    def build_snapshot(self, question: Question) -> Snapshot:
        org = question.org
        now = question.at
        task: Optional[Task] = None
        for t in self.tables["tasks"]:
            if t.org == org and t.id == question.task:
                task = t
                break
        if task is None or task.at > now:
            return Snapshot(granted=False, org=org, viewer=question.viewer, now=now)

        access_rows = self._scan_room_until("access", org, task.room, now)
        viewer_state: Optional[str] = None
        for a in reversed(access_rows):
            if a.viewer == question.viewer:
                viewer_state = a.state
                break
        if viewer_state != "grant":
            return Snapshot(granted=False, org=org, viewer=question.viewer, now=now)

        room = task.room
        docs = self._scan_room_until("documents", org, room, now)
        mail = self._scan_room_until("mail", org, room, now)
        chat = self._scan_room_until("chat", org, room, now)
        signoffs = self._scan_room_until("signoffs", org, room, now)
        policy = self._scan_room_until("policy", org, room, now)
        handoffs = self._scan_room_until("handoffs", org, room, now)
        reminders = self._scan_room_until("reminders", org, room, now)

        # Linear scan of staff list per org
        staff_by_id: Dict[str, Staff] = {}
        staff_by_email: Dict[str, Tuple[Staff, ...]] = {}
        for st in self.tables["staff"]:
            if st.org == org:
                staff_by_id[st.id] = st
                staff_by_email[st.email] = staff_by_email.get(st.email, ()) + (st,)

        return Snapshot(
            granted=True,
            org=org,
            viewer=question.viewer,
            now=now,
            task=task,
            access=access_rows,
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

    def answer(self, question: Question) -> Dict[str, Any]:
        snap = self.build_snapshot(question)
        if not snap.granted:
            return null_answer(question.id)
        ag = evaluate_agreement(question, snap)
        pr = evaluate_price(question, snap, ag)
        ap = evaluate_approval(question, snap, ag, pr)
        fu = evaluate_followup(question, snap, ag)
        ac = evaluate_action(question, snap, ag, ap, fu)
        return format_output(question.id, ag.value, pr.value, ap.value, fu.value, ac.value)


def run_folder(folder: Path, out_path: Path) -> int:
    store = BaselineStore.from_folder(folder)
    questions = load_questions(folder)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        for q in questions:
            handle.write(dumps_jsonl_line(store.answer(q)) + "\n")
    return len(questions)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Unindexed linear-scan baseline for WorkElate Renewal.")
    parser.add_argument("folder", type=Path, help="Directory containing JSONL data tables and questions.jsonl")
    parser.add_argument("--out", type=Path, required=True, help="Output JSONL file path")
    args = parser.parse_args(argv)
    try:
        run_folder(args.folder, args.out)
    except (LoadError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
