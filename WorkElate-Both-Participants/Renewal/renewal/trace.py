"""Template-based evidence trace with rejection reasons and strict snapshot isolation."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from renewal.agreement import Rejection
from renewal.engine import EvaluationBundle
from renewal.timeutil import fmt_ist

ITEM_LABELS = frozenset(
    {
        "verified fact",
        "calculated value",
        "missing evidence",
        "conflict",
        "recommendation",
        "awaiting human review",
    }
)


@dataclass(frozen=True)
class TraceItem:
    label: str
    text: str
    record_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class TraceSection:
    name: str
    summary: str
    evidence_ids: Tuple[str, ...]
    items: Tuple[TraceItem, ...]
    rejections: Tuple[Rejection, ...]


@dataclass(frozen=True)
class TraceReport:
    question_id: str
    org: str
    viewer: str
    at_ist: str
    granted: bool
    deny_reason: Optional[str]
    sections: Tuple[TraceSection, ...]


def build_trace(bundle: EvaluationBundle) -> TraceReport:
    """Build a trace strictly from an access-checked, time-filtered EvaluationBundle."""
    q = bundle.question
    snap = bundle.snapshot
    at_ist = fmt_ist(q.at)

    if not snap.granted or bundle.agreement is None:
        return TraceReport(
            question_id=q.id,
            org=q.org,
            viewer=q.viewer,
            at_ist=at_ist,
            granted=False,
            deny_reason=snap.deny_reason or "ACCESS_DENIED",
            sections=(),
        )

    ag = bundle.agreement
    pr = bundle.price
    ap = bundle.approval
    fu = bundle.followup
    ac = bundle.next_action
    assert pr is not None and ap is not None and fu is not None and ac is not None

    # 1. Agreement section
    ag_items: List[TraceItem] = [
        TraceItem(
            "verified fact",
            f"Signed source agreement {ag.source} sets lot {ag.lot}, authorised sender {ag.sender}, "
            f"booking desk {ag.desk}, and cut-off {fmt_ist(ag.cutoff)}.",
            (ag.source,),
        ),
        TraceItem(
            "verified fact",
            f"Effective signed riders: {', '.join(ag.riders) if ag.riders else 'none'}.",
            ag.riders,
        ),
        TraceItem(
            "calculated value",
            f"Original annual Fleet charge is INR {ag.original:,}; current annual baseline with riders is INR {ag.current:,}.",
            ag.evidence_ids,
        ),
    ]
    ag_sec = TraceSection(
        name="agreement",
        summary=f"Lot {ag.lot} · current INR {ag.current:,}/yr · cutoff {fmt_ist(ag.cutoff)}",
        evidence_ids=ag.evidence_ids,
        items=tuple(ag_items),
        rejections=ag.rejections,
    )

    # 2. Price section (never expose contents of ACCESS_ENDED quotes)
    pr_items: List[TraceItem] = []
    if pr.value is not None and pr.quote_id and pr.letter_id:
        pr_items.append(
            TraceItem(
                "verified fact",
                f"Selected highest eligible issued quotation {pr.quote_id} attached to received supplier mail {pr.letter_id}.",
                pr.evidence_ids,
            )
        )
        pr_items.append(
            TraceItem(
                "calculated value",
                f"Annualised Fleet + Dispatch is INR {pr.annual:,} (increase INR {pr.increase:,}, {pr.bps} bps vs current; "
                f"year-one total with Mobilisation is INR {pr.year_one:,}).",
                (pr.quote_id,),
            )
        )
        pr_summary = f"Quote {pr.quote_id} · INR {pr.annual:,}/yr ({pr.bps} bps)"
    else:
        pr_items.append(
            TraceItem(
                "missing evidence",
                "No eligible issued quotation from the authorised supplier is currently accessible.",
                (),
            )
        )
        pr_summary = "No eligible quotation"

    pr_sec = TraceSection(
        name="price",
        summary=pr_summary,
        evidence_ids=pr.evidence_ids,
        items=tuple(pr_items),
        rejections=pr.rejections,
    )

    # 3. Approval section
    ap_items: List[TraceItem] = []
    if ap.policy_id:
        pol_rec = next((p for p in snap.policy if p.id == ap.policy_id), None)
        if pol_rec is not None:
            ap_items.append(
                TraceItem(
                    "verified fact",
                    f"Room policy {ap.policy_id} assigns VP {pol_rec.vp} and Finance {pol_rec.finance} "
                    f"(limit {pol_rec.max_bps} bps, year-one INR {pol_rec.year_one_limit:,}).",
                    (ap.policy_id,),
                )
            )
    else:
        ap_items.append(TraceItem("missing evidence", "No room policy is visible.", ()))

    if pr.value is not None:
        ap_items.append(
            TraceItem(
                "calculated value",
                f"Over-limit flag is {str(ap.over_limit).lower()} and price clearance is {str(ap.cleared).lower()}.",
                tuple(x for x in (ap.policy_id, ap.vp_signoff_id, ap.finance_signoff_id) if x),
            )
        )
    if ap.finance_signoff_id is None:
        ap_items.append(TraceItem("missing evidence", "Finance sign-off on the chosen quote is missing.", ()))
    else:
        fin_rec = next((s for s in snap.signoffs if s.id == ap.finance_signoff_id), None)
        if fin_rec is not None:
            ap_items.append(
                TraceItem(
                    "verified fact",
                    f"Finance sign-off {fin_rec.id} records decision '{fin_rec.decision}'.",
                    (fin_rec.id,),
                )
            )
    if ap.vp_signoff_id is None:
        ap_items.append(TraceItem("missing evidence", "Policy VP sign-off on the chosen quote is missing.", ()))
    else:
        vp_rec = next((s for s in snap.signoffs if s.id == ap.vp_signoff_id), None)
        if vp_rec is not None:
            label = "conflict" if (ap.over_limit and vp_rec.decision != "exception") or vp_rec.decision == "hold" else "verified fact"
            ap_items.append(
                TraceItem(
                    label,
                    f"Policy VP sign-off {vp_rec.id} records decision '{vp_rec.decision}'.",
                    (vp_rec.id,),
                )
            )
    if ap.instruction_id:
        ins_rec = next((c for c in snap.chat if c.id == ap.instruction_id), None)
        if ins_rec is not None:
            lbl = "conflict" if ap.paused else "verified fact"
            ap_items.append(
                TraceItem(
                    lbl,
                    f"Latest policy VP chat instruction {ins_rec.id} on task {snap.task.id}: paused={str(ap.paused).lower()}.",
                    (ins_rec.id,),
                )
            )

    ap_sec = TraceSection(
        name="approval",
        summary=f"cleared={str(ap.cleared).lower()} · over_limit={str(ap.over_limit).lower()} · paused={str(ap.paused).lower()}",
        evidence_ids=ap.evidence_ids,
        items=tuple(ap_items),
        rejections=ap.rejections,
    )

    # 4. Followup section
    fu_items: List[TraceItem] = [
        TraceItem(
            "verified fact",
            f"Current task owner is {fu.owner}"
            + (f" via accepted handoff {fu.handoff_id}." if fu.handoff_id else f" (initial task {snap.task.id} owner)."),
            tuple(x for x in (snap.task.id, fu.handoff_id) if x),
        ),
        TraceItem(
            "verified fact",
            f"Promised due time is {fmt_ist(fu.due)}; follow-up state is '{fu.state}'.",
            (snap.task.id,),
        ),
    ]
    if fu.receipt_id:
        fu_items.append(
            TraceItem(
                "verified fact",
                f"Valid capacity-hold receipt {fu.receipt_id} was delivered to {ag.desk}.",
                (fu.receipt_id,),
            )
        )
    else:
        fu_items.append(
            TraceItem(
                "missing evidence",
                f"No valid delivered 'HOLD {ag.lot} / ' message to {ag.desk} from the then-owner or room lead.",
                (),
            )
        )
    fu_sec = TraceSection(
        name="followup",
        summary=f"owner={fu.owner} · state={fu.state} · receipt={fu.receipt_id or 'none'}",
        evidence_ids=fu.evidence_ids,
        items=tuple(fu_items),
        rejections=fu.rejections,
    )

    # 5. Next section
    ac_items: List[TraceItem] = [
        TraceItem(
            "recommendation",
            f"Next action is '{ac.action}' with reminder proposal '{ac.reminder}'"
            + (f" at {ac.ring}." if ac.ring else "."),
            ac.evidence_ids,
        )
    ]
    if ac.action in ("review_price", "request_hold", "pause_contact", "escalate"):
        ac_items.append(
            TraceItem(
                "awaiting human review",
                "Human review is required before sending any message, signing, or committing spend.",
                (),
            )
        )
    ac_sec = TraceSection(
        name="next",
        summary=f"action={ac.action} · reminder={ac.reminder} · ring={ac.ring or 'none'}",
        evidence_ids=ac.evidence_ids,
        items=tuple(ac_items),
        rejections=ac.rejections,
    )

    return TraceReport(
        question_id=q.id,
        org=q.org,
        viewer=q.viewer,
        at_ist=at_ist,
        granted=True,
        deny_reason=None,
        sections=(ag_sec, pr_sec, ap_sec, fu_sec, ac_sec),
    )


def format_trace_text(trace: TraceReport) -> str:
    """Render a TraceReport as readable plain text."""
    if not trace.granted:
        return (
            f"Question {trace.question_id} @ {trace.at_ist} (viewer {trace.viewer}, org {trace.org}): "
            f"ACCESS DENIED ({trace.deny_reason}). All task details withheld."
        )
    lines = [f"Trace for {trace.question_id} @ {trace.at_ist} (viewer {trace.viewer}, org {trace.org})"]
    for sec in trace.sections:
        lines.append(f"[{sec.name}] {sec.summary}")
        for item in sec.items:
            refs = f" [{', '.join(item.record_ids)}]" if item.record_ids else ""
            lines.append(f"  - ({item.label}) {item.text}{refs}")
        for rej in sec.rejections:
            lines.append(f"  x REJECTED {rej.table}:{rej.record_id} [{rej.reason}] {rej.detail}")
    return "\n".join(lines)


def trace_to_dict(trace: TraceReport) -> Dict[str, Any]:
    """Convert TraceReport into a JSON-serializable dictionary."""
    return {
        "question_id": trace.question_id,
        "org": trace.org,
        "viewer": trace.viewer,
        "at_ist": trace.at_ist,
        "granted": trace.granted,
        "deny_reason": trace.deny_reason,
        "sections": [
            {
                "name": sec.name,
                "summary": sec.summary,
                "evidence_ids": list(sec.evidence_ids),
                "items": [
                    {"label": it.label, "text": it.text, "record_ids": list(it.record_ids)}
                    for it in sec.items
                ],
                "rejections": [
                    {
                        "record_id": r.record_id,
                        "table": r.table,
                        "reason": r.reason,
                        "detail": r.detail,
                    }
                    for r in sec.rejections
                ],
            }
            for sec in trace.sections
        ],
    }


def render_trace_html(
    traces: List[TraceReport],
    *,
    title: str = "WorkElate Renewal · Evidence Trace Report",
    drafts_by_q: Optional[Dict[str, Optional[Dict[str, str]]]] = None,
) -> str:
    """Render a static, self-contained HTML report from TraceReport objects (no server, no framework)."""
    import html

    cards: List[str] = []
    for tr in traces:
        q_id = html.escape(tr.question_id)
        at_ist = html.escape(tr.at_ist)
        viewer = html.escape(tr.viewer)
        org = html.escape(tr.org)
        if not tr.granted:
            reason = html.escape(tr.deny_reason or "ACCESS_DENIED")
            cards.append(
                f'<section class="card denied"><h2>{q_id} · {at_ist}</h2>'
                f'<p class="meta">org={org} · viewer={viewer}</p>'
                f'<p class="badge conflict">ACCESS DENIED ({reason}) — all task details withheld</p></section>'
            )
            continue

        sec_blocks: List[str] = []
        for sec in tr.sections:
            items_html = "".join(
                f'<li><span class="lbl {html.escape(it.label.replace(" ", "-"))}">{html.escape(it.label)}</span> '
                f'{html.escape(it.text)}'
                + (
                    f' <code>{html.escape(", ".join(it.record_ids))}</code>'
                    if it.record_ids
                    else ""
                )
                + "</li>"
                for it in sec.items
            )
            rej_html = "".join(
                f'<li><code>{html.escape(r.table)}:{html.escape(r.record_id)}</code> '
                f'<span class="rej-code">{html.escape(r.reason)}</span> {html.escape(r.detail)}</li>'
                for r in sec.rejections
            )
            rej_block = (
                f'<details><summary>Rejected candidates ({len(sec.rejections)})</summary>'
                f'<ul class="rej-list">{rej_html}</ul></details>'
                if sec.rejections
                else '<p class="muted">No rejected candidates in this section.</p>'
            )
            sec_blocks.append(
                f'<div class="sec"><h3>{html.escape(sec.name)} <span class="sum">{html.escape(sec.summary)}</span></h3>'
                f'<ul class="items">{items_html}</ul>{rej_block}</div>'
            )

        draft_block = ""
        if drafts_by_q and tr.question_id in drafts_by_q:
            d = drafts_by_q[tr.question_id]
            if d is None:
                draft_block = '<div class="draft muted">No supplier draft emitted (paused, receipt present, or expired).</div>'
            else:
                draft_block = (
                    f'<div class="draft"><h4>Capacity-Only Supplier Draft</h4>'
                    f'<p><strong>To:</strong> <code>{html.escape(d["to"])}</code> · '
                    f'<strong>Subject:</strong> {html.escape(d["subject"])}</p>'
                    f'<pre>{html.escape(d["body"])}</pre></div>'
                )

        cards.append(
            f'<section class="card"><h2>{q_id} · {at_ist}</h2>'
            f'<p class="meta">org={org} · viewer={viewer}</p>'
            + "".join(sec_blocks)
            + draft_block
            + "</section>"
        )

    esc_title = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{esc_title}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; margin: 24px; background: #f6f7f9; color: #1b222c; }}
  h1 {{ font-size: 1.4rem; margin-bottom: 16px; }}
  .card {{ background: #fff; border: 1px solid #d9dfe6; border-radius: 8px; padding: 16px 20px; margin-bottom: 18px; }}
  .card.denied {{ border-left: 4px solid #b42318; }}
  .meta {{ color: #526071; font-size: 0.85rem; margin-top: 0; }}
  .sec {{ border-top: 1px solid #edf0f4; padding-top: 10px; margin-top: 10px; }}
  .sec h3 {{ font-size: 1rem; margin: 0 0 8px 0; text-transform: uppercase; letter-spacing: .03em; }}
  .sum {{ font-weight: 400; text-transform: none; color: #475467; font-size: 0.9rem; margin-left: 8px; }}
  ul {{ margin: 6px 0; padding-left: 20px; }}
  li {{ margin: 4px 0; font-size: 0.92rem; }}
  .lbl {{ display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 0.78rem; font-weight: 600; margin-right: 4px; }}
  .verified-fact {{ background: #e8f5e9; color: #1b5e20; }}
  .calculated-value {{ background: #e3f2fd; color: #0d47a1; }}
  .missing-evidence {{ background: #fff3e0; color: #e65100; }}
  .conflict {{ background: #ffebee; color: #b71c1c; }}
  .recommendation {{ background: #ede7f6; color: #4527a0; }}
  .awaiting-human-review {{ background: #f3e5f5; color: #6a1b9a; }}
  .rej-code {{ font-weight: 600; color: #b42318; font-size: 0.82rem; }}
  .muted {{ color: #667085; font-size: 0.85rem; }}
  .draft {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 10px 12px; margin-top: 12px; }}
  .draft h4 {{ margin: 0 0 6px 0; font-size: 0.9rem; }}
  pre {{ margin: 6px 0 0 0; white-space: pre-wrap; font-family: ui-monospace, Consolas, monospace; font-size: 0.85rem; }}
  code {{ background: #f1f5f9; padding: 1px 4px; border-radius: 3px; font-size: 0.85em; }}
</style>
</head>
<body>
<h1>{esc_title}</h1>
{"".join(cards)}
</body>
</html>
"""
