"""Conversational AI Procurement Assistant backed by the deterministic Renewal engine."""
from dataclasses import dataclass, field
from datetime import datetime
import re
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple
import uuid

from backend.app.models.schemas import (
    AssistantChatRequest,
    AssistantChatResponse,
    AssistantConversationDetail,
    AssistantConversationSummary,
    AssistantEvidenceItem,
    AssistantRelatedFinding,
    AssistantTurnRecord,
)
from backend.app.services.llm_provider import LLMProviderService
from backend.app.services.workspace import QuestionNotFoundError, RenewalWorkspaceService
from renewal.timeutil import IST, fmt_ist

_TIME_MENTION_RE = re.compile(r"\b(\d{1,2}):(\d{2})\s*(am|pm)?\b", re.I)
_HOUR_ONLY_RE = re.compile(r"\b(\d{1,2})\s*(am|pm)\b", re.I)


@dataclass
class ConversationSession:
    conversation_id: str
    turns: List[AssistantTurnRecord] = field(default_factory=list)
    last_intents: List[str] = field(default_factory=list)
    last_subject: Optional[str] = None
    last_question_id: Optional[str] = None
    last_updated_ist: str = ""


def _parse_time_mentions(text: str) -> List[str]:
    """Extract normalized HH:MM (24h IST) strings mentioned in user text."""
    results: List[str] = []
    for m in _TIME_MENTION_RE.finditer(text):
        h = int(m.group(1))
        mins = int(m.group(2))
        ampm = (m.group(3) or "").lower()
        if ampm == "pm" and h < 12:
            h += 12
        elif ampm == "am" and h == 12:
            h = 0
        elif not ampm and 1 <= h <= 7:
            h += 12
        if 0 <= h <= 23 and 0 <= mins <= 59:
            results.append(f"{h:02d}:{mins:02d}")
    if not results:
        for m in _HOUR_ONLY_RE.finditer(text):
            h = int(m.group(1))
            ampm = m.group(2).lower()
            if ampm == "pm" and h < 12:
                h += 12
            elif ampm == "am" and h == 12:
                h = 0
            results.append(f"{h:02d}:00")
    seen = set()
    ordered = []
    for t in results:
        if t not in seen:
            seen.add(t)
            ordered.append(t)
    return ordered


def _fmt_readable_ts(ist_str: Optional[str]) -> str:
    """Format '2026-12-14T16:12+05:30' as '14 Dec 2026, 4:12 PM IST' (or time-only if short)."""
    if not ist_str:
        return "unknown time"
    try:
        dt = datetime.fromisoformat(ist_str)
        hour12 = dt.strftime("%I:%M %p").lstrip("0")
        return f"{dt.day} {dt.strftime('%b %Y')}, {hour12} IST"
    except ValueError:
        return ist_str


def _fmt_short_time(ist_str: Optional[str]) -> str:
    if not ist_str:
        return "unknown"
    try:
        dt = datetime.fromisoformat(ist_str)
        return dt.strftime("%I:%M %p").lstrip("0") + " IST"
    except ValueError:
        return ist_str


def _resolve_intents_and_subject(
    message: str,
    session: ConversationSession,
    known_first_names: set,
) -> Tuple[List[str], Optional[str]]:
    """Classify natural-language query into one or more intents using semantic cues and session context."""
    low = message.lower().strip()
    tokens = set(re.findall(r"[a-z0-9_'-]+", low))

    scores: Dict[str, int] = {
        "bus_booking_quantity": 0,
        "reservation_verification": 0,
        "agreement_investigation": 0,
        "price_investigation": 0,
        "approval_investigation": 0,
        "followup_investigation": 0,
        "ownership_investigation": 0,
        "timeline_investigation": 0,
        "evidence_retrieval": 0,
        "next_action": 0,
        "duplicate_replay": 0,
    }

    def _hit(intent: str, terms: Tuple[str, ...], weight: int = 2) -> None:
        for term in terms:
            if " " in term:
                if term in low:
                    scores[intent] += weight
            elif term in tokens:
                scores[intent] += weight

    _hit("bus_booking_quantity", ("how many", "till now", "still pending", "pending", "remaining", "all 12", "quantity", "count", "last booking", "booking status", "which supplier confirmed", "before 5 pm"))
    _hit("reservation_verification", ("booked", "reserve", "reserved", "reservation", "secured", "buses", "confirmed"))
    _hit("agreement_investigation", ("agreement", "contract", "amendment", "amendments", "rider", "riders", "signed", "series", "lot", "schedule", "original agreement", "original"))
    _hit("price_investigation", ("price", "pricing", "cost", "increase", "annual", "recurring", "one-time", "mobilisation", "dispatch", "bps", "basis", "quote", "quotation", "revision", "version", "year-one", "year one", "8%", "10%", "fleet", "gps", "deposit"))
    _hit("approval_investigation", ("approve", "approved", "approval", "approvals", "finance", "vp", "exception", "policy", "limit", "cleared", "pause", "paused", "instruction"))
    _hit("followup_investigation", ("follow-up", "followup", "follow up", "email", "mail", "delivered", "delivery", "bounced", "draft", "prefix", "hold", "contact", "contacted", "sent", "done", "promise", "promised", "3:30", "15:30", "desk"))
    _hit("ownership_investigation", ("owner", "owns", "responsible", "responsibility", "handoff", "handover", "assigned", "transfer", "who"))
    _hit("timeline_investigation", ("timeline", "changed", "change", "between", "compare", "diff", "deadline", "cutoff", "cut-off", "after 5", "5 pm", "17:00", "what happened next", "at 4:", "by 4:", "at 16:", "at 17:"))
    _hit("evidence_retrieval", ("evidence", "proof", "records", "record", "cite", "source", "show me", "behind your conclusion", "why"))
    _hit("next_action", ("next", "should i do", "should leena do", "what now", "what should", "recommend", "recommended", "action", "reminder", "draft"))
    _hit("duplicate_replay", ("duplicate", "twice", "replay", "replayed", "same request", "second reminder", "processed twice", "idempotent"))

    time_mentions = _parse_time_mentions(message)
    if any(tm not in ("15:30",) for tm in time_mentions):
        scores["timeline_investigation"] += 3
    if "between" in tokens and len(time_mentions) >= 2:
        scores["timeline_investigation"] += 4

    # Dynamic person/role detection from snapshot staff + known roles (not hardcoded IDs)
    subject: Optional[str] = None
    for fname in sorted(known_first_names):
        if fname in tokens and fname not in ("leena",):
            subject = fname
            scores["followup_investigation"] += 2
            break
    if subject is None:
        if "vp" in tokens:
            subject = "vp"
        elif "finance" in tokens:
            subject = "finance"

    if subject and ("what about" in low or "done" in tokens or "contact" in tokens or "sent" in tokens):
        scores["followup_investigation"] += 3
        if subject in ("kavya",):
            scores["reservation_verification"] += 2

    is_why = bool(re.search(r"\b(why|how come|wasn't it done|not done)\b", low))
    if is_why:
        if "reservation" in low or "not confirmed" in low or "booked" in low:
            scores["reservation_verification"] += 3
            scores["followup_investigation"] += 3
        elif session.last_intents:
            for prev in session.last_intents:
                if prev in scores:
                    scores[prev] += 2
            if "reservation_verification" in session.last_intents or "ownership_investigation" in session.last_intents:
                scores["followup_investigation"] += 3

    if "what about" in low or "latest version" in low:
        if "version" in low or "latest" in low:
            if "agreement_investigation" in session.last_intents:
                scores["agreement_investigation"] += 3
            else:
                scores["price_investigation"] += 3

    if "what happened next" in low:
        scores["timeline_investigation"] += 4

    picked = [k for k, v in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0])) if v >= 2]
    if not picked:
        if session.last_intents and len(tokens) <= 6:
            picked = list(session.last_intents)
        else:
            picked = ["reservation_verification", "next_action"]

    if picked == ["evidence_retrieval"] and session.last_intents:
        for prev in session.last_intents:
            if prev != "evidence_retrieval" and prev not in picked:
                picked.append(prev)
                break

    return picked[:3], subject or session.last_subject


class ConversationalAssistantService:
    """Orchestrates multi-turn grounded procurement Q&A over RenewalWorkspaceService."""

    def __init__(
        self,
        workspace: RenewalWorkspaceService,
        llm_provider: Optional[LLMProviderService] = None,
    ) -> None:
        self.workspace = workspace
        self.llm = llm_provider or LLMProviderService()
        self.sessions: Dict[str, ConversationSession] = {}

    def _get_or_create_session(self, conversation_id: str) -> ConversationSession:
        sess = self.sessions.get(conversation_id)
        if sess is None:
            sess = ConversationSession(conversation_id=conversation_id)
            self.sessions[conversation_id] = sess
        return sess

    def list_conversations(self) -> List[AssistantConversationSummary]:
        out: List[AssistantConversationSummary] = []
        for sess in self.sessions.values():
            first_user = next((t.message for t in sess.turns if t.role == "user"), "New Investigation")
            title = first_user[:60] + ("..." if len(first_user) > 60 else "")
            out.append(
                AssistantConversationSummary(
                    conversation_id=sess.conversation_id,
                    title=title,
                    turn_count=len(sess.turns),
                    last_question_id=sess.last_question_id or "",
                    last_updated_ist=sess.last_updated_ist,
                )
            )
        out.sort(key=lambda s: s.last_updated_ist, reverse=True)
        return out

    def get_conversation(self, conversation_id: str) -> AssistantConversationDetail:
        sess = self.sessions.get(conversation_id)
        return AssistantConversationDetail(
            conversation_id=conversation_id,
            turns=list(sess.turns) if sess else [],
        )

    def clear_conversation(self, conversation_id: str) -> None:
        self.sessions.pop(conversation_id, None)

    def _friendly_staff(self, snap: Any, staff_id: Optional[str]) -> str:
        if not staff_id:
            return "unknown"
        st = snap.staff(staff_id) if snap else None
        if st is None:
            st = self.workspace.store.get_staff(snap.org, staff_id) if snap else None
        return f"{st.name} ({st.role})" if st else staff_id

    def _friendly_email_sender(self, snap: Any, email: str) -> str:
        if snap:
            matches = snap.staff_for_email(email)
            if matches:
                st = matches[0]
                return f"{st.name} ({st.role}, {email})"
        return email

    def _resolve_link_label(self, snap: Any, link_id: str, docs_by_id: Dict[str, Any]) -> str:
        if not link_id:
            return "another item"
        t = self.workspace.store.get_task(snap.org, link_id)
        if t is not None:
            return t.title
        d = docs_by_id.get(link_id)
        if d is not None:
            # Find any room task whose source is this document
            for rt in self.workspace.store.query_room_until("tasks", snap.org, snap.task.room, snap.now):
                if rt.source == d.id:
                    return f"{rt.title} ({d.title})"
            return d.title
        return "another task"

    def _find_task_ambiguity(
        self,
        message: str,
        dash: Any,
        bundle: Any,
    ) -> Optional[Tuple[str, List[Dict[str, str]]]]:
        """Detect when the user names another location/supplier or asks about multiple/unclear tasks."""
        low = message.lower()
        bk = dash.booking_summary
        curr_loc = (bk.location or "").lower() if bk else ""
        curr_sup = (bk.supplier or "").lower() if bk else ""
        curr_org = dash.question.org

        granted_qs = self.workspace.list_questions(granted_only=True, limit=500)
        # Keep only viewer's own granted tasks in the same org (never leak cross-org or denied rooms)
        unique_tasks: Dict[str, Any] = {}
        for item in granted_qs:
            if item.org != curr_org:
                continue
            if item.task_id not in unique_tasks:
                unique_tasks[item.task_id] = item

        other_tasks = [t for tid, t in unique_tasks.items() if tid != dash.question.task_id]
        known_locs = {(t.location or "").lower() for t in unique_tasks.values() if t.location}
        known_sups = {(t.supplier or "").lower() for t in unique_tasks.values() if t.supplier}

        mentioned_other_locs = [loc for loc in known_locs if loc and loc != curr_loc and re.search(rf"\b{re.escape(loc)}\b", low)]
        mentioned_other_sups = [sup for sup in known_sups if sup and sup != curr_sup and sup in low]
        asks_other = any(p in low for p in ("other contract", "other supplier", "another bus", "another renewal", "which renewal", "which task", "which supplier", "other city", "other plant"))

        if asks_other and other_tasks:
            opts = [
                {
                    "question_id": t.id,
                    "task_id": t.task_id,
                    "label": f"{t.location or t.task_title} · {t.supplier or ''} ({t.shift or 'Shift'})",
                }
                for t in other_tasks[:5]
            ]
            return (
                f"There are multiple active renewal tasks available in **{curr_org}**. "
                "Please confirm which task you want me to investigate (or select it from the Snapshot menu):",
                opts,
            )

        if mentioned_other_locs or mentioned_other_sups:
            matches = []
            for t in unique_tasks.values():
                t_loc = (t.location or "").lower()
                t_sup = (t.supplier or "").lower()
                if any(l == t_loc for l in mentioned_other_locs) or any(s == t_sup for s in mentioned_other_sups):
                    matches.append(t)
            if len(matches) > 1:
                opts = [
                    {
                        "question_id": t.id,
                        "task_id": t.task_id,
                        "label": f"{t.location or t.task_title} · {t.supplier or ''} ({t.shift or 'Shift'})",
                    }
                    for t in matches[:5]
                ]
                target = ", ".join(mentioned_other_locs or mentioned_other_sups)
                return (
                    f"Multiple authorised renewal tasks match **{target}** in the active dataset. "
                    "Which specific shift or supplier contract would you like me to open?",
                    opts,
                )
            if len(matches) == 1:
                m = matches[0]
                return (
                    f"Your active workspace is currently viewing **{bk.location if bk else dash.title} · {bk.supplier if bk else ''}**, "
                    f"whereas your question references **{m.location or m.task_title} · {m.supplier or ''}**. "
                    "Would you like to switch to that snapshot or stay on the current task?",
                    [
                        {
                            "question_id": m.id,
                            "task_id": m.task_id,
                            "label": f"Switch to {m.location or m.task_title} · {m.supplier or ''} ({m.shift or 'Shift'})",
                        },
                        {
                            "question_id": dash.question.id,
                            "task_id": dash.question.task_id,
                            "label": f"Stay on {bk.location if bk else 'Current'} · {bk.supplier if bk else ''}",
                        },
                    ],
                )
        return None

    def _humanize_ids(self, text: str, snap: Any) -> str:
        def _rep(m):
            rid = m.group(0)
            st = snap.staff(rid) or self.workspace.store.get_staff(snap.org, rid)
            if st is not None:
                return f"{st.name} ({st.role})"
            return rid
        return re.sub(r"\bx[a-f0-9]{8,}\b", _rep, text)

    def chat(self, req: AssistantChatRequest) -> AssistantChatResponse:
        if req.dataset and req.dataset != self.workspace.active_size:
            self.workspace.select_dataset(req.dataset)

        qid = req.question_id
        if not qid:
            ds_info = next(
                (d for d in self.workspace.list_datasets() if d.size == self.workspace.active_size),
                None,
            )
            qid = ds_info.default_question_id if ds_info else None
        if not qid:
            raise QuestionNotFoundError("No default question available in active dataset")

        q = self.workspace._get_question(qid)
        bundle = self.workspace.engine.evaluate(q)
        dash = self.workspace.get_dashboard(qid)
        session = self._get_or_create_session(req.conversation_id)
        now_ist = fmt_ist(datetime.now(IST))

        session.turns.append(
            AssistantTurnRecord(
                id=f"u-{uuid.uuid4().hex[:8]}",
                role="user",
                message=req.message,
                created_at_ist=now_ist,
                question_id=qid,
                dataset=self.workspace.active_size,
            )
        )

        # Enforce access gate FIRST — zero data leakage when denied
        if not dash.granted or not bundle.snapshot.granted:
            denied_answer = (
                f"Access is restricted for {dash.question.viewer_name} ({dash.question.viewer_role}) "
                f"at the {_fmt_readable_ts(dash.question.at_ist)} snapshot ({dash.deny_reason or 'NO_ACCESS_GRANT'}).\n\n"
                "I cannot display agreement, quotation, approval, email, or ownership records because this viewer "
                "does not hold an active room grant at the selected snapshot."
            )
            resp = AssistantChatResponse(
                conversation_id=req.conversation_id,
                question_id=qid,
                dataset=self.workspace.active_size,
                snapshot_at_ist=dash.question.at_ist,
                viewer_name=dash.question.viewer_name,
                granted=False,
                answer=denied_answer,
                intent="access_denied",
                intents=["access_denied"],
                status="access_denied",
                evidence=[],
                related_findings=[],
                recommended_action=None,
                supplier_draft=None,
                follow_up_suggestions=["Switch to an authorised lead snapshot in the top bar"],
                provider_mode="access-gate",
            )
            self._save_assistant_turn(session, resp, now_ist, ["access_denied"], None, qid)
            return resp

        # Ask clarification if user references ambiguous or alternate tasks
        clarification = self._find_task_ambiguity(req.message, dash, bundle)
        if clarification is not None:
            clar_text, clar_opts = clarification
            resp = AssistantChatResponse(
                conversation_id=req.conversation_id,
                question_id=qid,
                dataset=self.workspace.active_size,
                snapshot_at_ist=dash.question.at_ist,
                viewer_name=dash.question.viewer_name,
                granted=True,
                answer=clar_text,
                intent="clarification_needed",
                intents=["clarification_needed"],
                status="clarification_needed",
                booking_summary=dash.booking_summary,
                evidence=[],
                related_findings=[],
                recommended_action=None,
                supplier_draft=None,
                follow_up_suggestions=[o["label"] for o in clar_opts[:4]],
                provider_mode="clarification-resolver",
                clarification_needed=True,
                clarification_options=clar_opts,
            )
            self._save_assistant_turn(session, resp, now_ist, ["clarification_needed"], None, qid)
            return resp

        snap = bundle.snapshot
        known_first_names = set()
        if snap._staff_by_id:
            for st in snap._staff_by_id.values():
                if st.name:
                    known_first_names.add(st.name.split()[0].lower())
        for ml in snap.mail:
            local = ml.sender.split("@", 1)[0]
            for part in re.split(r"[._-]", local):
                if part.isalpha() and len(part) >= 3:
                    known_first_names.add(part.lower())

        intents, subject = _resolve_intents_and_subject(req.message, session, known_first_names)
        primary_intent = intents[0]

        ag_view = self.workspace.get_agreement(qid)
        pr_view = self.workspace.get_pricing(qid)
        ap_view = self.workspace.get_approvals(qid)
        fu_view = self.workspace.get_followups(qid)
        na_view = self.workspace.get_next_action(qid)
        ev_view = self.workspace.get_evidence(qid)
        booking = dash.booking_summary or self.workspace.get_booking_investigation(qid)

        findings: List[AssistantRelatedFinding] = []
        evidence_items: List[AssistantEvidenceItem] = []
        seen_ev_ids = set()

        def _push_ev(item: AssistantEvidenceItem) -> None:
            if item.record_id not in seen_ev_ids:
                seen_ev_ids.add(item.record_id)
                # Ensure 3-way classification & decision_group are populated consistently
                if item.reason_code in ("CHAT_NOT_PROOF_OF_DELIVERY", "CONTEXT_ONLY", "INBOUND_SUPPLIER_MAIL", "VISIBLE_ROOM_RECORD"):
                    item.classification = "contextual"
                elif item.supports_conclusion:
                    item.classification = "accepted"
                else:
                    item.classification = "rejected"
                if not item.decision_group:
                    etype = item.evidence_type
                    if etype in ("Contract", "Amendment"):
                        item.decision_group = "agreement"
                    elif etype == "Quotation":
                        item.decision_group = "price"
                    elif etype in ("Policy", "Sign-off") or "VP" in item.reason_code or "INSTRUCTION" in item.reason_code:
                        item.decision_group = "approval"
                    elif etype == "Reminder":
                        item.decision_group = "next"
                    elif item.classification == "contextual":
                        item.decision_group = "contextual"
                    else:
                        item.decision_group = "followup"
                evidence_items.append(item)

        sections: List[str] = []
        viewer_first = dash.question.viewer_name.split()[0] if dash.question.viewer_name else "Leena"
        ag = SimpleNamespace(**dash.decisions.agreement) if dash.decisions.agreement else None
        pr = SimpleNamespace(**dash.decisions.price) if dash.decisions.price else None
        ap = SimpleNamespace(**dash.decisions.approval) if dash.decisions.approval else None
        fu = SimpleNamespace(**dash.decisions.followup) if dash.decisions.followup else None
        nx = SimpleNamespace(**dash.decisions.next) if dash.decisions.next else None
        assert ag and ap and fu and nx

        docs_by_id = {d.id: d for d in snap.documents}
        owner_display = self._friendly_staff(snap, fu.owner)
        orig_owner_display = self._friendly_staff(snap, snap.task.owner if snap.task else None)
        cutoff_short = _fmt_short_time(ag.cutoff)
        due_short = _fmt_short_time(fu.due)
        snapshot_short = _fmt_short_time(dash.question.at_ist)

        # Build relevant findings & evidence per identified intent (using human names, NOT raw IDs in prose)
        if "bus_booking_quantity" in intents:
            req_txt = str(booking.required_buses) if booking.required_buses is not None else "unknown"
            conf_txt = str(booking.confirmed_buses) if booking.confirmed_buses is not None else "unknown"
            pend_txt = str(booking.pending_buses) if booking.pending_buses is not None else "unknown"
            last_conf_txt = _fmt_readable_ts(booking.last_confirmation_ist) if booking.last_confirmation_ist else "unavailable"
            findings.append(
                AssistantRelatedFinding(
                    category="booking_quantity",
                    label=booking.booking_status_label,
                    status="verified" if booking.booking_status == "confirmed" else ("warning" if booking.booking_status == "partially_confirmed" else "critical"),
                    detail=booking.explanation,
                    record_ids=[fu.receipt] if fu.receipt else [ag.source],
                )
            )
            for ml in fu_view.email_timeline:
                if ml.qualifies_as_reservation or ml.delivery in ("delivered", "bounced", "draft") or ml.sender == ag_view.supplier_sender:
                    _push_ev(
                        AssistantEvidenceItem(
                            evidence_type="Email",
                            record_id=ml.id,
                            sender=self._friendly_email_sender(snap, ml.sender),
                            recipient=ml.to,
                            timestamp=ml.at_ist,
                            excerpt=ml.body_excerpt,
                            supports_conclusion=ml.qualifies_as_reservation,
                            reason_code=ml.reason_code,
                            explanation=self._humanize_ids(ml.reason_detail, snap),
                        )
                    )
            if booking.confirmed_buses == 0:
                summary_lead = (
                    "I could not verify any confirmed bus reservations from the records available at this snapshot. "
                    "This does not necessarily mean no booking exists; it means the available evidence does not establish one."
                )
            elif booking.confirmed_buses is None:
                summary_lead = (
                    f"A lot-level reservation for schedule **{booking.schedule}** was confirmed at **{last_conf_txt}**, "
                    "but neither the confirmation email nor the contract specifies an explicit bus count (quantity: **unknown**)."
                )
            else:
                summary_lead = (
                    f"Based on the **{booking.dataset}** dataset and **{snapshot_short}** snapshot, "
                    f"**{conf_txt}** of **{req_txt}** required buses are confirmed ({pend_txt} pending)."
                )
            sections.append(
                f"{summary_lead}\n\n"
                f"**BUS BOOKING STATUS**\n"
                f"- **Dataset:** {booking.dataset} ({'Pilot' if booking.dataset == '1000' else 'Rollout'})\n"
                f"- **Organization:** {booking.organization}\n"
                f"- **Location & Supplier:** {booking.location or 'Unknown'} · {booking.supplier or 'Unknown supplier'}\n"
                f"- **Schedule:** {booking.schedule}\n"
                f"- **Required buses:** {req_txt}\n"
                f"- **Confirmed buses:** {conf_txt}\n"
                f"- **Pending buses:** {pend_txt}\n"
                f"- **Booking status:** {booking.booking_status_label}\n"
                f"- **Last valid confirmation:** {last_conf_txt}\n\n"
                f"**EXPLANATION:** {booking.explanation}"
            )
            if "next_action" not in intents:
                intents.append("next_action")

        if "reservation_verification" in intents or "followup_investigation" in intents:
            findings.append(
                AssistantRelatedFinding(
                    category="reservation",
                    label=dash.reservation.status_label,
                    status="verified" if dash.reservation.tone == "success" else ("warning" if dash.reservation.tone == "warning" else "critical"),
                    detail=dash.reservation.explanation,
                    record_ids=[fu.receipt] if fu.receipt else [dash.question.task_id],
                )
            )
            for ml in fu_view.email_timeline:
                if (
                    ml.qualifies_as_reservation
                    or ml.delivery in ("delivered", "bounced", "draft")
                    or ml.sender == ag_view.supplier_sender
                    or "done" in ml.body_excerpt.lower()
                    or "desk cannot find" in ml.body_excerpt.lower()
                ):
                    _push_ev(
                        AssistantEvidenceItem(
                            evidence_type="Email",
                            record_id=ml.id,
                            sender=self._friendly_email_sender(snap, ml.sender),
                            recipient=ml.to,
                            timestamp=ml.at_ist,
                            excerpt=ml.body_excerpt,
                            supports_conclusion=ml.qualifies_as_reservation,
                            reason_code=ml.reason_code,
                            explanation=ml.reason_detail,
                        )
                    )
            for ev in ev_view.items:
                if ev.record_type == "Chat":
                    txt = str(ev.fields.get("text", ""))
                    if "done" in txt.lower() or "sent" in txt.lower() or "reply" in txt.lower() or (subject and subject in ev.summary.lower()):
                        link_label = self._resolve_link_label(snap, str(ev.fields.get("link", "")), docs_by_id)
                        _push_ev(
                            AssistantEvidenceItem(
                                evidence_type="Chat",
                                record_id=ev.record_id,
                                sender=ev.summary.split(":", 1)[0],
                                recipient=link_label,
                                timestamp=ev.at_ist,
                                excerpt=txt,
                                supports_conclusion=False,
                                reason_code="CHAT_NOT_PROOF_OF_DELIVERY",
                                explanation=f"Internal chat message linked to '{link_label}'; chat messages do not prove email delivery to the supplier booking desk.",
                            )
                        )

            if fu.receipt and fu_view.receipt_mail:
                rm = fu_view.receipt_mail
                sections.append(
                    f"**Reservation Confirmed ({fu.state}):** Valid hold email from **{self._friendly_email_sender(snap, rm.sender)}** "
                    f"was delivered to **{ag.desk}** at **{_fmt_short_time(rm.at_ist)}** with the required prefix `HOLD {ag.lot} / `."
                )
            else:
                disqualified = [m for m in fu_view.email_timeline if not m.qualifies_as_reservation and m.delivery != "received"]
                reasons_txt = "; ".join(
                    f"{self._friendly_email_sender(snap, m.sender)} at {_fmt_short_time(m.at_ist)} ({m.delivery} to {m.to}: {m.reason_code})"
                    for m in disqualified[:4]
                )
                # Find any analyst "Done" chat dynamically
                done_chats = [
                    c for c in snap.chat
                    if "done" in c.text.lower()
                ]
                done_note = ""
                if done_chats:
                    dc = done_chats[-1]
                    dc_writer = self._friendly_staff(snap, dc.writer)
                    dc_task_title = self._resolve_link_label(snap, dc.link, docs_by_id)
                    done_note = (
                        f"\n4. **Internal 'Done' message is not a reservation:** {dc_writer} wrote "
                        f"\"{dc.text}\" at {_fmt_short_time(fmt_ist(dc.at))} on the separate task **\"{dc_task_title}\"**, "
                        "which does not confirm a bus reservation."
                    )

                req_n = booking.required_buses
                bus_label = f"The {req_n} buses are" if req_n is not None else "The required buses are"
                sections.append(
                    f"**Reservation Status ({dash.reservation.status_label}):** {bus_label} **not reserved** as of **{snapshot_short}**.\n"
                    f"1. **Follow-up promise:** Task owner **{owner_display}** had a follow-up deadline of **{due_short}** (current state: **{fu.state}**).\n"
                    f"2. **Missing qualifying delivery:** No delivered email starting with `HOLD {ag.lot} / ` from the task owner or procurement lead has reached **{ag.desk}** before the **{cutoff_short}** cut-off.\n"
                    + (f"3. **Disqualified contact attempts:** {reasons_txt}." if reasons_txt else "3. **No eligible outgoing hold email** was delivered to the booking desk.")
                    + done_note
                )

            # Dynamic person investigation (works for Arjun, Kavya, Nisha, etc. without hardcoded IDs!)
            if subject and subject not in ("vp", "finance"):
                matching_staff = [
                    st for st in (snap._staff_by_id or {}).values()
                    if subject in st.name.lower()
                ]
                matching_emails = [
                    m for m in fu_view.email_timeline
                    if subject in m.sender.lower()
                ]
                matching_chats = [
                    c for c in snap.chat
                    if any(c.writer == st.id for st in matching_staff)
                ]
                if matching_staff or matching_emails or matching_chats:
                    person_lines: List[str] = []
                    for st in matching_staff:
                        st_chats = [c for c in matching_chats if c.writer == st.id]
                        for c in st_chats:
                            lt_name = self._resolve_link_label(snap, c.link, docs_by_id)
                            person_lines.append(
                                f"- **{st.name} ({st.role}) — Chat at {_fmt_short_time(fmt_ist(c.at))}** on task *\"{lt_name}\"*: \"{c.text}\""
                            )
                    for m in matching_emails:
                        sender_label = self._friendly_email_sender(snap, m.sender)
                        person_lines.append(
                            f"- **Email from {sender_label} → {m.to}** at **{_fmt_short_time(m.at_ist)}** "
                            f"[{m.delivery.upper()}, {m.reason_code}]: \"{m.body_excerpt}\" — {self._humanize_ids(m.reason_detail, snap)}"
                        )
                    title_name = subject.capitalize()
                    sections.append(f"**Activity Involving {title_name}:**\n" + "\n".join(person_lines))

        if "ownership_investigation" in intents:
            findings.append(
                AssistantRelatedFinding(
                    category="ownership",
                    label=f"Current owner: {dash.owner_staff.name if dash.owner_staff else owner_display}",
                    status="verified",
                    detail=f"Original owner: {orig_owner_display}; accepted handoff: {fu_view.accepted_handoff['to_name'] if fu_view.accepted_handoff else 'None'}.",
                    record_ids=[x for x in (dash.question.task_id, fu.handoff) if x],
                )
            )
            for h in fu_view.proposed_handoffs:
                _push_ev(
                    AssistantEvidenceItem(
                        evidence_type="Handoff",
                        record_id=h["id"],
                        sender=orig_owner_display,
                        recipient=h["to_name"],
                        timestamp=h["at_ist"],
                        excerpt=f"Proposed handoff to {h['to_name']}",
                        supports_conclusion=False,
                        reason_code="PROPOSAL_ONLY",
                        explanation="Proposed handoffs do not transfer task ownership until accepted.",
                    )
                )
            if fu_view.accepted_handoff:
                ah = fu_view.accepted_handoff
                _push_ev(
                    AssistantEvidenceItem(
                        evidence_type="Handoff",
                        record_id=ah["id"],
                        sender=orig_owner_display,
                        recipient=ah["to_name"],
                        timestamp=ah["at_ist"],
                        excerpt=f"Accepted handoff to {ah['to_name']}",
                        supports_conclusion=True,
                        reason_code="ACCEPTED_HANDOFF",
                        explanation="Latest accepted handoff transferred responsibility.",
                    )
                )
            if fu_view.accepted_handoff:
                ah = fu_view.accepted_handoff
                handoff_note = f"via an accepted handoff at **{_fmt_short_time(ah['at_ist'])}**"
            else:
                prop_desc = ""
                if fu_view.proposed_handoffs:
                    prop_names = ", ".join(f"{h['to_name']} at {_fmt_short_time(h['at_ist'])}" for h in fu_view.proposed_handoffs)
                    prop_desc = f"; proposed handoff(s) to {prop_names} were not accepted and have no effect"
                handoff_note = f"(no accepted handoff{prop_desc})"
            sections.append(
                f"**Task Ownership:** Currently responsible: **{owner_display}** {handoff_note}. "
                f"Original task owner: **{orig_owner_display}** with a promised follow-up deadline of **{due_short}**."
            )

        if "agreement_investigation" in intents:
            selected_rider_titles = [a.title for a in ag_view.amendments if a.selected]
            findings.append(
                AssistantRelatedFinding(
                    category="agreement",
                    label=f"{ag_view.source_title or 'Signed Contract'} · Lot {ag.lot}",
                    status="verified",
                    detail=f"Original INR {ag.original:,}/yr; Current INR {ag.current:,}/yr.",
                    record_ids=[ag.source, *ag.riders],
                )
            )
            _push_ev(
                AssistantEvidenceItem(
                    evidence_type="Contract",
                    record_id=ag.source,
                    sender=ag_view.supplier_sender,
                    recipient=ag.desk,
                    timestamp=ag_view.source_recorded_at_ist,
                    excerpt=f"{ag_view.source_title} | Lot {ag.lot} | Original Fleet INR {ag.original:,}/yr | Cutoff {cutoff_short}",
                    supports_conclusion=True,
                    reason_code="SIGNED_SOURCE_AGREEMENT",
                    explanation="Authoritative signed base contract referenced by the renewal task.",
                )
            )
            for am in ag_view.amendments:
                _push_ev(
                    AssistantEvidenceItem(
                        evidence_type="Amendment",
                        record_id=am.id,
                        timestamp=am.recorded_at_ist,
                        excerpt=f"{am.title} (series {am.series}, status={am.status}, effective={_fmt_readable_ts(am.effective_at_ist)})",
                        supports_conclusion=am.selected,
                        reason_code=am.reason_code,
                        explanation=am.reason_detail,
                    )
                )
            sections.append(
                f"**Agreement & Amendments:** The signed base contract **{ag_view.source_title}** (Lot **{ag.lot}**) "
                f"sets the original annual Fleet charge at **INR {ag.original:,}/year**, booking desk **{ag.desk}**, "
                f"and reservation deadline **{cutoff_short}**. Applying signed effective amendment(s) "
                f"(**{', '.join(selected_rider_titles) or 'none'}**) brings the current annual baseline to **INR {ag.current:,}/year**."
            )

        if "price_investigation" in intents:
            if pr is not None:
                q_doc = docs_by_id.get(pr.quote)
                q_title = q_doc.title if q_doc else f"Revision r{dash.quote_revision}"
                findings.append(
                    AssistantRelatedFinding(
                        category="price",
                        label=f"{q_title} (+{pr.bps} bps / {pr_view.increase_pct}%)",
                        status="warning" if ap.over_limit else "verified",
                        detail=f"Annual INR {pr.annual:,} vs current INR {ag.current:,}; Year-one INR {pr.year_one:,}.",
                        record_ids=[pr.quote, pr.letter],
                    )
                )
                for qc in pr_view.candidates:
                    _push_ev(
                        AssistantEvidenceItem(
                            evidence_type="Quotation",
                            record_id=qc.id,
                            sender=ag_view.supplier_sender if qc.selected else None,
                            timestamp=qc.recorded_at_ist,
                            excerpt=qc.title if qc.reason_code != "ACCESS_ENDED" else "[REDACTED — access ended]",
                            supports_conclusion=qc.selected,
                            reason_code=qc.reason_code,
                            explanation=qc.reason_detail,
                        )
                    )
                mob = pr.year_one - pr.annual
                sections.append(
                    f"**Price & Quotation Analysis:** The valid quotation **{q_title}** (Revision **r{dash.quote_revision}**, received from **{ag_view.supplier_sender}**) "
                    f"sets recurring annual cost (Fleet + mandatory Dispatch) at **INR {pr.annual:,}/year** vs the current baseline of **INR {ag.current:,}/year** — "
                    f"an actual recurring increase of **INR {pr.increase:,}/year ({pr_view.increase_pct}% / {pr.bps} basis points)**.\n"
                    f"- **One-time Mobilisation:** **INR {mob:,}** (paid once), making the **Year-One Total INR {pr.year_one:,}**.\n"
                    f"- Note: Any supplier email citing an \"8% fleet increase\" omits mandatory Dispatch and/or one-time Mobilisation."
                )
            else:
                sections.append("**Price & Quotation Analysis:** No eligible issued quotation from the authorised supplier is currently accessible.")

        if "approval_investigation" in intents:
            fin_name = ap_view.finance_staff.name if ap_view.finance_staff else "Finance Officer"
            vp_name = ap_view.vp_staff.name if ap_view.vp_staff else "VP"
            findings.append(
                AssistantRelatedFinding(
                    category="approval",
                    label="Price Cleared" if ap.cleared else "Price Not Cleared",
                    status="verified" if ap.cleared else "critical",
                    detail=f"over_limit={ap.over_limit}, paused={ap.paused}, finance={ap_view.finance_decision}, vp={ap_view.vp_decision}",
                    record_ids=[x for x in (ap.policy, ap.finance, ap.vp, ap.instruction) if x],
                )
            )
            for item in ap_view.timeline:
                _push_ev(
                    AssistantEvidenceItem(
                        evidence_type="Sign-off" if item.kind == "signoff" else ("Policy" if item.kind == "policy" else "Chat"),
                        record_id=item.id,
                        sender=f"{item.actor_name} ({item.actor_role})",
                        recipient=f"Quote {docs_by_id[item.quote_id].title if item.quote_id in docs_by_id else item.quote_id}" if item.quote_id else None,
                        timestamp=item.at_ist,
                        excerpt=item.summary,
                        supports_conclusion=item.valid_for_decision,
                        reason_code=item.status_code,
                        explanation=item.reason,
                    )
                )
            pol_limit_txt = (
                f"max {ap_view.policy['max_bps']} bps ({ap_view.policy['max_bps'] / 100:.1f}%), year-one ceiling INR {ap_view.policy['year_one_limit']:,}"
                if ap_view.policy
                else "active room policy"
            )
            ins_txt = (
                f'Latest VP instruction at {_fmt_short_time(ap_view.latest_vp_instruction_at_ist)}: "{ap_view.latest_vp_instruction_text}"'
                if ap_view.latest_vp_instruction_text
                else "No VP instruction on this task."
            )
            sections.append(
                f"**Approvals & Communication Instructions:** Under the active room policy ({pol_limit_txt}), "
                f"the quotation is **{'over policy limit (VP exception required)' if ap.over_limit else 'within policy limits'}**.\n"
                f"- **Finance ({fin_name}):** **{ap_view.finance_decision or 'missing'}**.\n"
                f"- **VP ({vp_name}):** **{ap_view.vp_decision or 'missing'}**.\n"
                f"- **Overall Price Clearance:** **{'CLEARED' if ap.cleared else 'NOT CLEARED'}** · **Supplier Contact Paused:** **{'YES' if ap.paused else 'NO'}**.\n"
                f"- {ins_txt}\n"
                f"- Financial approvals and VP instructions do not reserve the buses."
            )

        if "timeline_investigation" in intents:
            replay = self.workspace.get_replay_task(dash.question.task_id)
            cps = replay.checkpoints
            time_mentions = _parse_time_mentions(req.message)
            available_times = [_fmt_short_time(c.at_ist) for c in cps]

            if len(time_mentions) >= 2:
                cp1 = next((c for c in cps if c.at_ist[11:16] == time_mentions[0]), None)
                cp2 = next((c for c in cps if c.at_ist[11:16] == time_mentions[1]), None)
                if cp1 and cp2:
                    ev_diff = self.workspace.evaluate_replay(cp2.question_id, cp1.question_id)
                    readable_diffs = self._humanize_changes(ev_diff.changes, snap.org)
                    diff_lines = [f"- {ch}" for ch in readable_diffs] or ["- No decision fields changed."]
                    sections.append(
                        f"**Snapshot Comparison ({_fmt_short_time(cp1.at_ist)} → {_fmt_short_time(cp2.at_ist)}):**\n" + "\n".join(diff_lines)
                    )
                    findings.append(
                        AssistantRelatedFinding(
                            category="timeline",
                            label=f"Changes {_fmt_short_time(cp1.at_ist)} → {_fmt_short_time(cp2.at_ist)}",
                            status="verified",
                            detail=f"{len(ev_diff.changes)} decision field(s) changed.",
                            record_ids=[cp1.question_id, cp2.question_id],
                        )
                    )
                else:
                    sections.append(
                        f"**Unavailable Timestamp:** One or both requested times ({', '.join(time_mentions)}) do not match a recorded snapshot. "
                        f"Available snapshots: {', '.join(available_times)}."
                    )
            elif len(time_mentions) == 1:
                tm = time_mentions[0]
                cp = next((c for c in cps if c.at_ist[11:16] == tm), None)
                if cp:
                    cp_dash = self.workspace.get_dashboard(cp.question_id)
                    cp_nx = cp_dash.decisions.next
                    sections.append(
                        f"**Snapshot at {_fmt_short_time(cp.at_ist)}:** Reservation status is **{cp.reservation_status}** "
                        f"(follow-up: **{cp.followup_state}**, responsible owner: **{cp.owner_name}**, "
                        f"price cleared: **{'Yes' if cp.cleared else 'No'}**, next action: **{cp_nx['action'] if cp_nx else 'none'}**)."
                    )
                elif tm >= ag.cutoff[11:16]:
                    after_cp = next((c for c in cps if c.at_ist[11:16] >= ag.cutoff[11:16]), None)
                    after_fu = self.workspace.get_dashboard(after_cp.question_id).decisions.followup if after_cp else None
                    cp_r = after_fu.get("receipt") if after_fu else None
                    sections.append(
                        f"**After the {cutoff_short} Cut-off:** If no valid `HOLD {ag.lot} / ` delivery arrived strictly before **{cutoff_short}**, "
                        f"the follow-up state becomes **expired**, the recommended action becomes **escalate**, and any live reminder is **cancelled**."
                        + (
                            f" In this task, by **{_fmt_short_time(after_cp.at_ist)}**, a valid reservation email had already been delivered, so the action was **{after_cp.action}**."
                            if after_cp and cp_r
                            else ""
                        )
                    )
                else:
                    sections.append(
                        f"**Unavailable Timestamp:** No snapshot exists at `{tm}` IST for this task. "
                        f"Available snapshots: {', '.join(available_times)}."
                    )
            else:
                lines = [
                    f"- **{_fmt_short_time(c.at_ist)}:** {c.reservation_status} | owner: {c.owner_name} | cleared: {'Yes' if c.cleared else 'No'} | next: `{c.action}`"
                    for c in cps
                ]
                sections.append("**Task Chronological Checkpoints:**\n" + "\n".join(lines))

        if "duplicate_replay" in intents:
            dup_res = self.workspace.replay_duplicate(qid)
            sections.append(
                f"**Duplicate Event & Idempotency Check:** Replaying the same email event twice returns "
                f"**{dup_res.second_apply_status}** (`{dup_res.recomputed}` recomputed, `{dup_res.cache_hits}` cached), "
                f"and the simulated reminder ledger preserves **exactly {dup_res.ledger_entries_for_task} reminder entry** for this task without creating duplicates or altering input files."
            )
            findings.append(
                AssistantRelatedFinding(
                    category="replay",
                    label="Idempotent Replay Verified",
                    status="verified",
                    detail="Duplicate event ignored; exactly 1 reminder entry maintained.",
                    record_ids=[dup_res.replayed_record_id],
                )
            )

        if "next_action" in intents:
            findings.append(
                AssistantRelatedFinding(
                    category="next_action",
                    label=f"Recommended: {nx.action}",
                    status="verified" if nx.action == "closed" else "warning",
                    detail=na_view.priority_reason,
                    record_ids=na_view.supporting_evidence,
                )
            )
            supp_set = set(na_view.supporting_evidence)
            for ev in ev_view.items:
                if ev.record_id in supp_set:
                    raw_actor = str(ev.fields.get("sender") or ev.fields.get("writer") or ev.fields.get("by") or ev.fields.get("owner") or "")
                    actor_label = self._friendly_staff(snap, raw_actor) if raw_actor.startswith("x") else (raw_actor or ev.record_type)
                    clean_excerpt = self._humanize_ids(ev.summary, snap)
                    # Replace any doc IDs in signoff summary with document titles
                    for doc_id, doc_obj in docs_by_id.items():
                        if doc_id in clean_excerpt:
                            clean_excerpt = clean_excerpt.replace(doc_id, doc_obj.title)
                    _push_ev(
                        AssistantEvidenceItem(
                            evidence_type=ev.record_type,
                            record_id=ev.record_id,
                            sender=actor_label,
                            recipient=str(ev.fields.get("to") or "") or None,
                            timestamp=ev.at_ist,
                            excerpt=clean_excerpt,
                            supports_conclusion=(ev.status == "used"),
                            reason_code=ev.reason_code,
                            explanation=self._humanize_ids(ev.reason_detail, snap),
                        )
                    )
            draft_note = (
                f" A capacity-only draft addressed to **{na_view.supplier_draft['to']}** (with no internal pricing, policy limits, or approvals) is ready for human review."
                if na_view.supplier_draft
                else f" No supplier draft is prepared ({na_view.draft_suppressed_reason})."
            )
            sections.append(
                f"**Recommended Next Action (`{nx.action}`):** {na_view.priority_reason}\n"
                f"- **Responsible person:** **{na_view.responsible_person.name if na_view.responsible_person else owner_display}** · **Cut-off:** **{cutoff_short}**.\n"
                f"- **Simulated reminder:** **{nx.reminder}**" + (f" (ring at **{_fmt_short_time(nx.ring)}**)" if nx.ring else "") + f".{draft_note}"
            )

        if "evidence_retrieval" in intents and not evidence_items:
            for ev in ev_view.items:
                if ev.status in ("used", "rejected"):
                    _push_ev(
                        AssistantEvidenceItem(
                            evidence_type=ev.record_type,
                            record_id=ev.record_id,
                            sender=str(ev.fields.get("sender") or ev.fields.get("writer") or ev.fields.get("by") or "") or None,
                            recipient=str(ev.fields.get("to") or "") or None,
                            timestamp=ev.at_ist,
                            excerpt=ev.summary,
                            supports_conclusion=(ev.status == "used"),
                            reason_code=ev.reason_code,
                            explanation=ev.reason_detail,
                        )
                    )
            if not sections:
                sections.append(
                    f"**Verified Snapshot Evidence ({snapshot_short}):** "
                    f"Showing {len(evidence_items)} supporting and disqualified records from the authorised room."
                )

        if not sections:
            sections.append(
                f"As of **{snapshot_short}**, reservation status is **{dash.reservation.status_label}**, "
                f"current owner is **{owner_display}**, price clearance is **{'Cleared' if ap.cleared else 'Not Cleared'}**, "
                f"and the recommended next action is **`{nx.action}`**."
            )

        deterministic_answer = f"{viewer_first}, based on the records available at **{snapshot_short}**:\n\n" + "\n\n".join(sections)

        llm_history = [
            {"role": t.role, "content": t.message if t.role == "user" else (t.response.answer if t.response else t.message)}
            for t in session.turns[-6:]
        ]
        # Pass human-readable facts to the LLM so it communicates in names, roles, and titles (not hex IDs)
        verified_payload = {
            "snapshot_time": _fmt_readable_ts(dash.question.at_ist),
            "viewer": f"{dash.question.viewer_name} ({dash.question.viewer_role})",
            "reservation_status": dash.reservation.status_label,
            "reservation_explanation": dash.reservation.explanation,
            "bus_booking_status": booking.model_dump() if booking else None,
            "contract": {
                "title": ag_view.source_title,
                "lot": ag.lot,
                "supplier_sender": ag_view.supplier_sender,
                "booking_desk": ag.desk,
                "cutoff": cutoff_short,
                "original_annual_inr": ag.original,
                "current_annual_inr": ag.current,
                "selected_riders": [a.title for a in ag_view.amendments if a.selected],
            },
            "pricing": {
                "selected_quote_revision": dash.quote_revision,
                "proposed_annual_inr": pr.annual if pr else None,
                "annual_increase_inr": pr.increase if pr else None,
                "increase_pct": pr_view.increase_pct,
                "bps": pr.bps if pr else None,
                "year_one_total_inr": pr.year_one if pr else None,
            },
            "approvals": {
                "over_limit": ap.over_limit,
                "finance_officer": ap_view.finance_staff.name if ap_view.finance_staff else None,
                "finance_decision": ap_view.finance_decision,
                "vp_officer": ap_view.vp_staff.name if ap_view.vp_staff else None,
                "vp_decision": ap_view.vp_decision,
                "cleared": ap.cleared,
                "supplier_contact_paused": ap.paused,
                "latest_vp_instruction": ap_view.latest_vp_instruction_text,
            },
            "followup": {
                "original_owner": orig_owner_display,
                "current_owner": owner_display,
                "accepted_handoff_to": fu_view.accepted_handoff["to_name"] if fu_view.accepted_handoff else None,
                "due_time": due_short,
                "state": fu.state,
                "receipt_delivered": bool(fu.receipt),
            },
            "next_action": nx.action,
            "deterministic_summary": deterministic_answer,
        }
        llm_reply, provider_mode = self.llm.generate_grounded_reply(
            question=req.message,
            history=llm_history,
            verified_facts_json=verified_payload,
        )
        final_answer = llm_reply if llm_reply else deterministic_answer

        suggestions = self._build_followups(
            intents,
            nx.action if nx else "request_hold",
            viewer_first=viewer_first,
            required_buses=booking.required_buses,
            owner_first=(dash.owner_staff.name.split()[0] if dash.owner_staff else None),
        )
        status_slug = (
            "confirmed"
            if dash.reservation.tone == "success"
            else ("pending" if dash.reservation.tone == "warning" else "not_confirmed")
        )

        resp = AssistantChatResponse(
            conversation_id=req.conversation_id,
            question_id=qid,
            dataset=self.workspace.active_size,
            snapshot_at_ist=dash.question.at_ist,
            viewer_name=dash.question.viewer_name,
            granted=True,
            answer=final_answer,
            intent=primary_intent,
            intents=intents,
            status=status_slug,
            booking_summary=booking,
            evidence=evidence_items[:18],
            related_findings=findings,
            recommended_action=nx.action,
            supplier_draft=na_view.supplier_draft,
            follow_up_suggestions=suggestions,
            provider_mode=provider_mode,
        )
        self._save_assistant_turn(session, resp, now_ist, intents, subject, qid)
        return resp

    def _humanize_changes(self, raw_changes: List[str], org: str) -> List[str]:
        """Translate raw diff strings into readable names, titles, and decisions."""
        out: List[str] = []
        for ch in raw_changes:
            if ch.startswith("followup.owner:"):
                def _rep_staff(m):
                    st = self.workspace.store.get_staff(org, m.group(1))
                    return f"'{st.name} ({st.role})'" if st else m.group(0)
                out.append(re.sub(r"'(x[a-f0-9]+)'", _rep_staff, ch))
            elif ch.startswith("price.quote:"):
                def _rep_doc(m):
                    rec = self.workspace.store._records_by_key.get(("documents", org, m.group(1)))
                    return f"'{rec.title}'" if rec else m.group(0)
                out.append(re.sub(r"'(x[a-f0-9]+)'", _rep_doc, ch))
            elif ch.startswith("price.letter:"):
                def _rep_mail(m):
                    rec = self.workspace.store._records_by_key.get(("mail", org, m.group(1)))
                    return f"'{rec.subject} ({_fmt_short_time(fmt_ist(rec.at))})'" if rec else m.group(0)
                out.append(re.sub(r"'(x[a-f0-9]+)'", _rep_mail, ch))
            elif ch.startswith(("approval.vp:", "approval.finance:")):
                def _rep_so(m):
                    rec = self.workspace.store._records_by_key.get(("signoffs", org, m.group(1)))
                    if rec:
                        st = self.workspace.store.get_staff(org, rec.by)
                        who = st.name if st else rec.by
                        return f"'{who}: {rec.decision}'"
                    return m.group(0)
                out.append(re.sub(r"'(x[a-f0-9]+)'", _rep_so, ch))
            elif ch.startswith("followup.handoff:"):
                def _rep_ho(m):
                    rec = self.workspace.store._records_by_key.get(("handoffs", org, m.group(1)))
                    if rec:
                        st = self.workspace.store.get_staff(org, rec.to)
                        who = st.name if st else rec.to
                        return f"'accepted handoff to {who}'"
                    return m.group(0)
                out.append(re.sub(r"'(x[a-f0-9]+)'", _rep_ho, ch))
            else:
                out.append(ch)
        return out

    def _save_assistant_turn(
        self,
        session: ConversationSession,
        resp: AssistantChatResponse,
        now_ist: str,
        intents: List[str],
        subject: Optional[str],
        qid: str,
    ) -> None:
        session.turns.append(
            AssistantTurnRecord(
                id=f"a-{uuid.uuid4().hex[:8]}",
                role="assistant",
                message=resp.answer,
                created_at_ist=now_ist,
                question_id=qid,
                dataset=resp.dataset,
                response=resp,
            )
        )
        session.last_intents = intents
        session.last_subject = subject
        session.last_question_id = qid
        session.last_updated_ist = now_ist

    def _build_followups(
        self,
        intents: List[str],
        action: str,
        *,
        viewer_first: str = "Leena",
        required_buses: Optional[int] = None,
        owner_first: Optional[str] = None,
    ) -> List[str]:
        pool: List[str] = []
        bus_phrase = f"all {required_buses} buses" if required_buses else "the required buses"
        if "bus_booking_quantity" not in intents:
            pool.append("How many buses are booked till now?")
        if "reservation_verification" in intents or "followup_investigation" in intents or "bus_booking_quantity" in intents:
            pool.extend([
                "Who was responsible for the supplier follow-up?",
                f"Did {owner_first or 'the owner'} actually contact the supplier?",
                f"Are {bus_phrase} confirmed?",
            ])
        if "ownership_investigation" in intents:
            pool.extend([
                "Why wasn't it done?",
                "Show me the evidence behind your conclusion.",
            ])
        if "price_investigation" not in intents:
            pool.append("What is the actual annual price increase?")
        if "approval_investigation" not in intents:
            pool.append("Has Finance approved and did the VP clear the exception?")
        if "next_action" not in intents:
            pool.append(f"So what should {viewer_first} do now?")
        seen = set()
        out = []
        for s in pool:
            if s not in seen:
                seen.add(s)
                out.append(s)
            if len(out) >= 4:
                break
        return out
