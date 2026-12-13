"""Terminal demo and static HTML trace generator for WorkElate Renewal."""
import argparse
from pathlib import Path
import time
from typing import Any, Dict, List

from renewal.drafts import build_leena_brief, build_supplier_draft
from renewal.engine import RenewalEngine
from renewal.ledger import ReminderLedger
from renewal.loader import load_questions
from renewal.models import Mail, Question
from renewal.store import RecordStore
from renewal.timeutil import fmt_ist, parse_ts
from renewal.trace import build_trace, format_trace_text, render_trace_html


def _diff_answers(prev: Dict[str, Any], curr: Dict[str, Any]) -> List[str]:
    changes: List[str] = []
    for group in ("agreement", "price", "approval", "followup", "next"):
        p_val = prev.get(group)
        c_val = curr.get(group)
        if p_val == c_val:
            continue
        if isinstance(p_val, dict) and isinstance(c_val, dict):
            for k in c_val:
                if p_val.get(k) != c_val.get(k):
                    changes.append(f"{group}.{k}: {p_val.get(k)!r} -> {c_val.get(k)!r}")
        else:
            changes.append(f"{group}: {p_val!r} -> {c_val!r}")
    return changes


def run_demo(folder: Path, html_out: Path = None) -> int:
    store = RecordStore.from_folder(folder)
    questions = load_questions(folder)
    engine = RenewalEngine(store)
    ledger = ReminderLedger()

    by_id = {q.id: q for q in questions}
    pilot_qids = [
        "x29e267e6f08b",  # 16:12
        "x954aca84c401",  # 16:24
        "x95059ed16e61",  # 16:36
        "x6f6af0e1c895",  # 16:43
        "x708fb3f590a1",  # 16:48
        "xf9f40e08dd4f",  # 17:01
    ]

    print("=== 1. Pilot task x79d7179279ab at 16:12 (x29e267e6f08b) ===")
    q0 = by_id[pilot_qids[0]]
    b0 = engine.evaluate(q0)
    t0 = build_trace(b0)
    ledger.apply(b0)
    print(build_leena_brief(b0, t0))
    print("\nSupporting evidence & sample rejected record:")
    for sec in t0.sections:
        if sec.evidence_ids:
            print(f"  {sec.name}: evidence={list(sec.evidence_ids)}")
    all_rejs = [r for sec in t0.sections for r in sec.rejections]
    if all_rejs:
        r0 = all_rejs[0]
        print(f"  Rejected sample: {r0.table}:{r0.record_id} [{r0.reason}] {r0.detail}")
    draft0 = build_supplier_draft(b0)
    if draft0:
        print(f"\nSupplier Draft (to={draft0.to}):\n{draft0.body}")

    traces = [t0]
    drafts_by_q: Dict[str, Any] = {
        q0.id: {"to": draft0.to, "subject": draft0.subject, "body": draft0.body} if draft0 else None
    }

    print("\n=== 2. Advancing clock through 16:24, 16:36, 16:43, 16:48, 17:01 (changes only) ===")
    prev_out = b0.output
    for qid in pilot_qids[1:]:
        q = by_id[qid]
        b = engine.evaluate(q)
        tr = build_trace(b)
        ledger.apply(b)
        traces.append(tr)
        dr = build_supplier_draft(b)
        drafts_by_q[q.id] = {"to": dr.to, "subject": dr.subject, "body": dr.body} if dr else None
        diffs = _diff_answers(prev_out, b.output)
        print(f"\n[{fmt_ist(q.at)} · {q.id}]")
        if diffs:
            for d in diffs:
                print(f"  * {d}")
        else:
            print("  (no decision field changed)")
        prev_out = b.output

    print("\n=== 3. Duplicate record replay ===")
    # Warm cache on all questions
    for q in questions:
        engine.evaluate(q)
    sample_mail = next(m for m in store.query_room_until("mail", q0.org, b0.snapshot.task.room, q0.at))
    engine.reset_stats()
    dup_outcome = store.apply("mail", sample_mail)
    for q in questions:
        engine.evaluate(q)
    ledger.apply(b0)
    print(
        f"Duplicate apply status={dup_outcome.status} | duplicates={store.duplicate_count} | "
        f"recomputed={engine.recomputed} | cache_hits={engine.cache_hits} | "
        f"ledger entries for (TW, x79d7179279ab)={1 if ledger.get('TW', 'x79d7179279ab') else 0}"
    )

    print("\n=== 4. Apply one new record and measure invalidations ===")
    new_mail = Mail(
        id="xdemo_new_mail_01",
        org=q0.org,
        room=b0.snapshot.task.room,
        at=parse_ts("2026-12-14T16:45+05:30"),
        thread="mdemo01",
        sender="arjun.mehta.cceb75b3@tamarind.example",
        to="other@copperleaf.example",
        subject="Demo status",
        body="STATUS check",
        delivery="delivered",
        files=(),
    )
    engine.reset_stats()
    t_start = time.perf_counter()
    new_outcome = store.apply("mail", new_mail)
    for q in questions:
        engine.evaluate(q)
    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    print(
        f"Apply status={new_outcome.status} | invalidated/recomputed={engine.recomputed} | "
        f"cache_hits={engine.cache_hits} | elapsed={elapsed_ms:.2f} ms"
    )

    print("\n=== 5. Viewer without a grant ===")
    denied_q = Question(
        id="xdemo_denied",
        org=q0.org,
        viewer="x_unauthorized_viewer",
        task=q0.task,
        at=q0.at,
        text="Can I see the buses?",
    )
    b_denied = engine.evaluate(denied_q)
    t_denied = build_trace(b_denied)
    traces.append(t_denied)
    print("Output:", b_denied.output)
    print("Trace:", format_trace_text(t_denied))

    if html_out is not None:
        html_out.parent.mkdir(parents=True, exist_ok=True)
        html_out.write_text(
            render_trace_html(traces, drafts_by_q=drafts_by_q),
            encoding="utf-8",
        )
        print(f"\nWrote static self-contained HTML trace report to {html_out}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Interactive terminal replay & HTML trace demo.")
    parser.add_argument(
        "--folder",
        type=Path,
        default=Path(__file__).resolve().parent / "data" / "1000" / "renewal",
        help="Pilot folder path",
    )
    parser.add_argument(
        "--html",
        type=Path,
        default=Path(__file__).resolve().parent / "demo_trace.html",
        help="Optional output path for static self-contained HTML trace report",
    )
    args = parser.parse_args()
    return run_demo(args.folder, args.html)


if __name__ == "__main__":
    raise SystemExit(main())
