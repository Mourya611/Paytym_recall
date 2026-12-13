"""Backend service wrapping the verified `renewal/` core engine without duplicating decision logic."""
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

from backend.app.core.config import AVAILABLE_DATASETS, BENCHMARK_JSON_PATH, DEFAULT_DATASET_SIZE
from backend.app.models.schemas import (
    AgreementResponse,
    AmendmentView,
    ApprovalTimelineItem,
    ApprovalsResponse,
    BookingInvestigationSummary,
    CostComponentRow,
    DashboardResponse,
    DatasetInfo,
    DecisionOutputPayload,
    EmailActivityView,
    EvidenceRecordView,
    EvidenceResponse,
    FollowupResponse,
    HealthResponse,
    NextActionResponse,
    PricingResponse,
    PriorityRuleCheck,
    QuestionSummary,
    QuoteCandidateView,
    ReplayCheckpoint,
    ReplayDuplicateResponse,
    ReplayEvaluateResponse,
    ReplayNewEvidenceItem,
    ReplayTaskResponse,
    ReservationStatusBanner,
    StaffSummary,
)
from renewal.booking import _parse_contract_header, evaluate_booking_quantities
from renewal.drafts import build_leena_brief, build_supplier_draft
from renewal.engine import EvaluationBundle, RenewalEngine
from renewal.ledger import ReminderLedger
from renewal.loader import load_questions
from renewal.models import Question, Staff
from renewal.money import parse_money_line
from renewal.store import RecordStore
from renewal.timeutil import fmt_ist
from renewal.trace import build_trace


class QuestionNotFoundError(LookupError):
    """Raised when a requested question ID does not exist in the active dataset."""


class TaskNotFoundError(LookupError):
    """Raised when a requested task ID has no questions in the active dataset."""


class DatasetNotFoundError(LookupError):
    """Raised when a requested dataset size is unknown or missing."""


class EvidenceAccessDeniedError(PermissionError):
    """Raised when a specific evidence record is outside the viewer's authorised room/snapshot."""


def _staff_view(staff: Optional[Staff]) -> Optional[StaffSummary]:
    if staff is None:
        return None
    return StaffSummary(
        id=staff.id,
        name=staff.name,
        email=staff.email,
        role=staff.role,
        active=staff.active,
    )


def _derive_reservation_banner(bundle: EvaluationBundle) -> ReservationStatusBanner:
    if not bundle.snapshot.granted or bundle.agreement is None or bundle.followup is None:
        return ReservationStatusBanner(
            status_label="Insufficient evidence",
            tone="neutral",
            explanation="Viewer does not hold a current access grant for this task room at the selected timestamp.",
            receipt_id=None,
            cutoff_ist=None,
        )

    fu = bundle.followup
    ag = bundle.agreement
    cutoff_ist = fmt_ist(ag.cutoff)
    if fu.receipt_id is not None:
        return ReservationStatusBanner(
            status_label="Reservation confirmed",
            tone="success",
            explanation=(
                f"Valid capacity-hold email {fu.receipt_id} was delivered to {ag.desk} "
                f"with prefix 'HOLD {ag.lot} / ' ({fu.state}). Commercial price approval remains separate."
            ),
            receipt_id=fu.receipt_id,
            cutoff_ist=cutoff_ist,
        )
    if fu.state == "expired" or bundle.snapshot.now >= ag.cutoff:
        return ReservationStatusBanner(
            status_label="Reservation window expired",
            tone="critical",
            explanation=(
                f"Cut-off {cutoff_ist} passed without a valid delivered 'HOLD {ag.lot} / ' request to {ag.desk}."
            ),
            receipt_id=None,
            cutoff_ist=cutoff_ist,
        )
    if fu.state == "overdue":
        return ReservationStatusBanner(
            status_label="Reservation not confirmed",
            tone="critical",
            explanation=(
                f"Owner missed the {fmt_ist(fu.due)} promise and no valid 'HOLD {ag.lot} / ' email has reached {ag.desk}. "
                f"Buses are NOT reserved ahead of {cutoff_ist}."
            ),
            receipt_id=None,
            cutoff_ist=cutoff_ist,
        )
    return ReservationStatusBanner(
        status_label="Reservation pending",
        tone="warning",
        explanation=(
            f"Task promise due {fmt_ist(fu.due)} is still open ahead of cut-off {cutoff_ist}, "
            f"and no valid delivery to {ag.desk} has been recorded yet."
        ),
        receipt_id=None,
        cutoff_ist=cutoff_ist,
    )


class RenewalWorkspaceService:
    """Manages active dataset store, engine, simulated reminder ledger, and view projection."""

    def __init__(self, initial_size: str = DEFAULT_DATASET_SIZE) -> None:
        self._dataset_meta: Dict[str, DatasetInfo] = {}
        self.active_size: str = initial_size
        self.store: RecordStore = RecordStore()
        self.engine: RenewalEngine = RenewalEngine(self.store)
        self.ledger: ReminderLedger = ReminderLedger()
        self.questions: List[Question] = []
        self.questions_by_id: Dict[str, Question] = {}
        self.last_eval_ms: Optional[float] = None
        self.last_eval_status: str = "ready"
        self.last_question_id: Optional[str] = None
        self.last_access_granted: Optional[bool] = None
        self._load_dataset(initial_size)

    def _resolve_default_question(
        self,
        store: RecordStore,
        questions: List[Question],
    ) -> Tuple[Optional[str], Optional[str]]:
        """Resolve opening case from data without hardcoding question IDs."""
        lead_task_counts: Counter = Counter()
        for q in questions:
            st = store.get_staff(q.org, q.viewer)
            if st is not None and st.role == "lead":
                lead_task_counts[q.task] += 1

        if lead_task_counts:
            # Prefer the lead task with the multi-checkpoint timeline (e.g., 6 checkpoints 16:12..17:01)
            top_task, _ = max(lead_task_counts.items(), key=lambda kv: kv[1])
            task_lead_qs = [
                q for q in questions
                if q.task == top_task and (store.get_staff(q.org, q.viewer) or Staff("", "", "", "", "", True)).role == "lead"
            ]
            task_lead_qs.sort(key=lambda q: (q.at, q.id))
            if task_lead_qs:
                return task_lead_qs[0].id, top_task

        for q in questions:
            st = store.get_staff(q.org, q.viewer)
            if st is not None and st.role == "lead":
                return q.id, q.task
        if questions:
            return questions[0].id, questions[0].task
        return None, None

    def _load_dataset(self, size: str) -> DatasetInfo:
        folder = AVAILABLE_DATASETS.get(size)
        if folder is None or not folder.exists():
            raise DatasetNotFoundError(f"Dataset size {size!r} is not available")
        store = RecordStore.from_folder(folder)
        questions = load_questions(folder)
        engine = RenewalEngine(store)
        ledger = ReminderLedger()
        default_qid, default_tid = self._resolve_default_question(store, questions)

        self.active_size = size
        self.store = store
        self.engine = engine
        self.ledger = ledger
        self.questions = questions
        self.questions_by_id = {q.id: q for q in questions}
        self.last_eval_ms = None
        self.last_eval_status = "ready"
        self.last_question_id = default_qid
        self.last_access_granted = None

        info = DatasetInfo(
            size=size,
            label="Pilot (1,000 employees)" if size == "1000" else "Rollout (10,000 employees)",
            ready=True,
            question_count=len(questions),
            record_count=store.accepted_count,
            default_question_id=default_qid,
            default_task_id=default_tid,
        )
        self._dataset_meta[size] = info
        return info

    def select_dataset(self, size: str) -> DatasetInfo:
        return self._load_dataset(size)

    def reset_simulation(self) -> DatasetInfo:
        return self._load_dataset(self.active_size)

    def list_datasets(self) -> List[DatasetInfo]:
        items: List[DatasetInfo] = []
        for size, folder in AVAILABLE_DATASETS.items():
            if size in self._dataset_meta:
                items.append(self._dataset_meta[size])
            else:
                ready = folder.exists() and (folder / "questions.jsonl").exists()
                q_count = 0
                if ready:
                    with (folder / "questions.jsonl").open("r", encoding="utf-8") as fh:
                        q_count = sum(1 for ln in fh if ln.strip())
                items.append(
                    DatasetInfo(
                        size=size,
                        label="Pilot (1,000 employees)" if size == "1000" else "Rollout (10,000 employees)",
                        ready=ready,
                        question_count=q_count,
                        record_count=0,
                        default_question_id=None,
                        default_task_id=None,
                    )
                )
        return items

    def get_health(self) -> HealthResponse:
        return HealthResponse(
            status="ok",
            active_dataset=self.active_size,
            datasets_ready={sz: p.exists() for sz, p in AVAILABLE_DATASETS.items()},
            total_records=self.store.accepted_count,
            total_questions=len(self.questions),
            cache_hits=self.engine.cache_hits,
            recomputed=self.engine.recomputed,
            duplicates_ignored=self.store.duplicate_count,
            conflicts_rejected=self.store.conflict_count,
            last_eval_ms=self.last_eval_ms,
            last_eval_status=self.last_eval_status,
            last_question_id=self.last_question_id,
            last_access_granted=self.last_access_granted,
        )

    def _eval_tracked(self, q: Question) -> EvaluationBundle:
        t0 = time.perf_counter()
        bundle = self.engine.evaluate(q)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.last_eval_ms = elapsed_ms
        self.last_question_id = q.id
        self.last_access_granted = bundle.snapshot.granted
        self.last_eval_status = "granted" if bundle.snapshot.granted else f"denied:{bundle.snapshot.deny_reason or 'blocked'}"
        return bundle

    def _get_question(self, question_id: str) -> Question:
        q = self.questions_by_id.get(question_id)
        if q is None:
            raise QuestionNotFoundError(f"Unknown question_id {question_id!r}")
        return q

    def _summarize_question(self, q: Question, bundle: Optional[EvaluationBundle] = None) -> QuestionSummary:
        if bundle is None:
            bundle = self.engine.evaluate(q)
        viewer = self.store.get_staff(q.org, q.viewer)
        task_title = "Restricted task"
        lot = None
        location = None
        supplier = None
        shift = None
        if bundle.snapshot.granted and bundle.snapshot.task is not None:
            task_title = bundle.snapshot.task.title
            if bundle.agreement is not None:
                lot = bundle.agreement.lot
                src_doc = next((d for d in bundle.snapshot.documents if d.id == bundle.agreement.source), None)
                if src_doc is not None:
                    location, supplier, shift = _parse_contract_header(src_doc.title, src_doc.text)
        return QuestionSummary(
            id=q.id,
            org=q.org,
            viewer_id=q.viewer,
            viewer_name=viewer.name if viewer else q.viewer,
            viewer_role=viewer.role if viewer else "unknown",
            task_id=q.task,
            task_title=task_title,
            at_ist=fmt_ist(q.at),
            text=q.text,
            granted=bundle.snapshot.granted,
            lot=lot,
            location=location,
            supplier=supplier,
            shift=shift,
        )

    def list_questions(
        self,
        *,
        task_id: Optional[str] = None,
        granted_only: bool = False,
        limit: int = 200,
    ) -> List[QuestionSummary]:
        results: List[QuestionSummary] = []
        for q in self.questions:
            if task_id and q.task != task_id:
                continue
            b = self.engine.evaluate(q)
            if granted_only and not b.snapshot.granted:
                continue
            results.append(self._summarize_question(q, b))
            if len(results) >= limit:
                break
        return results

    def get_dashboard(self, question_id: str) -> DashboardResponse:
        q = self._get_question(question_id)
        b = self._eval_tracked(q)
        trace = build_trace(b)
        q_sum = self._summarize_question(q, b)
        banner = _derive_reservation_banner(b)
        decisions = DecisionOutputPayload(**b.output)

        if not b.snapshot.granted or b.snapshot.task is None or b.agreement is None or b.approval is None or b.followup is None or b.next_action is None:
            return DashboardResponse(
                dataset_size=self.active_size,
                question=q_sum,
                granted=False,
                deny_reason=b.snapshot.deny_reason,
                title="Access Restricted",
                subtitle=f"Org {q.org} · Viewer {q_sum.viewer_name}",
                reservation=banner,
                decisions=decisions,
                leena_brief=build_leena_brief(b, trace),
            )

        ag = b.agreement
        pr = b.price
        ap = b.approval
        fu = b.followup
        snap = b.snapshot

        src_doc = next((d for d in snap.documents if d.id == ag.source), None)
        rider_titles = [d.title for d in snap.documents if d.id in set(ag.riders)]
        quote_doc = next((d for d in snap.documents if pr and d.id == pr.quote_id), None)
        title = snap.task.title
        subtitle = f"{src_doc.title if src_doc else ag.source} · Lot {ag.lot}"

        booking_res = evaluate_booking_quantities(q, snap, ag, fu, b.next_action)
        booking_summary = BookingInvestigationSummary(
            dataset=self.active_size,
            organization=booking_res.org,
            location=booking_res.location,
            supplier=booking_res.supplier,
            shift=booking_res.shift,
            schedule=booking_res.schedule,
            booking_desk=booking_res.booking_desk,
            cutoff_ist=booking_res.cutoff_ist,
            required_buses=booking_res.required_buses,
            confirmed_buses=booking_res.confirmed_buses,
            pending_buses=booking_res.pending_buses,
            booking_status=booking_res.booking_status,
            booking_status_label=booking_res.booking_status_label,
            last_confirmation_ist=booking_res.last_confirmation_ist,
            quantity_basis=booking_res.quantity_basis,
            explanation=booking_res.explanation,
        )

        owner_staff = _staff_view(snap.staff(fu.owner))
        handoff_target_staff = owner_staff if fu.handoff_id else None

        pol_rec = next((p for p in snap.policy if p.id == ap.policy_id), None)
        vp_staff = _staff_view(snap.staff(pol_rec.vp)) if pol_rec else None
        fin_staff = _staff_view(snap.staff(pol_rec.finance)) if pol_rec else None

        increase_pct = None
        quote_rev = None
        price_chart: List[Dict[str, Any]] = [
            {"name": "Original", "recurring": ag.original, "oneTime": 0, "total": ag.original},
            {"name": "Current (with riders)", "recurring": ag.current, "oneTime": 0, "total": ag.current},
        ]
        if pr is not None and pr.value is not None and pr.annual is not None and pr.year_one is not None:
            increase_pct = round((pr.increase or 0) * 100.0 / ag.current, 2)
            q_doc = next((d for d in snap.documents if d.id == pr.quote_id), None)
            quote_rev = q_doc.revision if q_doc else None
            mob = pr.year_one - pr.annual
            price_chart.append(
                {
                    "name": f"Proposed r{quote_rev or '?'}",
                    "recurring": pr.annual,
                    "oneTime": mob,
                    "total": pr.year_one,
                }
            )

        # Chronological activity timeline from visible granted snapshot
        events: List[Tuple[Any, str, Dict[str, Any]]] = []
        for m in snap.mail:
            events.append((m.at, m.id, {"at_ist": fmt_ist(m.at), "kind": "mail", "id": m.id, "actor": m.sender, "summary": f"[{m.delivery}] {m.subject} -> {m.to}"}))
        for c in snap.chat:
            if c.link == snap.task.id:
                st = snap.staff(c.writer)
                events.append((c.at, c.id, {"at_ist": fmt_ist(c.at), "kind": "chat", "id": c.id, "actor": st.name if st else c.writer, "summary": c.text}))
        for s in snap.signoffs:
            st = snap.staff(s.by)
            events.append((s.at, s.id, {"at_ist": fmt_ist(s.at), "kind": "signoff", "id": s.id, "actor": st.name if st else s.by, "summary": f"Decision '{s.decision}' on quote {s.quote}"}))
        for h in snap.handoffs:
            if h.task == snap.task.id:
                st = snap.staff(h.to)
                events.append((h.at, h.id, {"at_ist": fmt_ist(h.at), "kind": "handoff", "id": h.id, "actor": st.name if st else h.to, "summary": f"Handoff {h.status} -> {st.name if st else h.to}"}))
        events.sort(key=lambda x: (x[0], x[1]))
        timeline = [e[2] for e in events[-15:]]

        draft = build_supplier_draft(b)
        draft_dict = {"to": draft.to, "subject": draft.subject, "body": draft.body} if draft else None

        ledger_entry = self.ledger.get(q.org, snap.task.id)
        if ledger_entry is None:
            ledger_entry = self.ledger.apply(b)

        ev_counts = {
            "documents": len(snap.documents),
            "mail": len(snap.mail),
            "signoffs": len(snap.signoffs),
            "chat": len(snap.chat),
            "handoffs": len(snap.handoffs),
            "reminders": len(snap.reminders),
        }

        return DashboardResponse(
            dataset_size=self.active_size,
            question=q_sum,
            granted=True,
            title=title,
            subtitle=subtitle,
            task_due_ist=fmt_ist(snap.task.due),
            reservation=banner,
            decisions=decisions,
            booking_summary=booking_summary,
            contract_title=src_doc.title if src_doc else None,
            rider_titles=rider_titles,
            quote_title=quote_doc.title if quote_doc else None,
            owner_staff=owner_staff,
            vp_staff=vp_staff,
            finance_staff=fin_staff,
            handoff_target_staff=handoff_target_staff,
            increase_pct=increase_pct,
            quote_revision=quote_rev,
            price_chart=price_chart,
            activity_timeline=timeline,
            evidence_counts=ev_counts,
            leena_brief=build_leena_brief(b, trace),
            supplier_draft=draft_dict,
            reminder_entry=asdict(ledger_entry) if ledger_entry else None,
        )

    def get_booking_investigation(self, question_id: str) -> BookingInvestigationSummary:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        res = evaluate_booking_quantities(q, b.snapshot, b.agreement, b.followup, b.next_action)
        return BookingInvestigationSummary(
            dataset=self.active_size,
            organization=res.org,
            location=res.location,
            supplier=res.supplier,
            shift=res.shift,
            schedule=res.schedule,
            booking_desk=res.booking_desk,
            cutoff_ist=res.cutoff_ist,
            required_buses=res.required_buses,
            confirmed_buses=res.confirmed_buses,
            pending_buses=res.pending_buses,
            booking_status=res.booking_status,
            booking_status_label=res.booking_status_label,
            last_confirmation_ist=res.last_confirmation_ist,
            quantity_basis=res.quantity_basis,
            explanation=res.explanation,
        )

    def get_agreement(self, question_id: str) -> AgreementResponse:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        if not b.snapshot.granted or b.agreement is None:
            return AgreementResponse(question_id=q.id, granted=False, deny_reason=b.snapshot.deny_reason)

        ag = b.agreement
        snap = b.snapshot
        src = next((d for d in snap.documents if d.id == ag.source), None)
        rej_map = {r.record_id: r for r in ag.rejections}
        selected_set = set(ag.riders)

        amendments: List[AmendmentView] = []
        for d in snap.documents:
            if d.kind != "amendment":
                continue
            selected = d.id in selected_set
            rej = rej_map.get(d.id)
            if selected:
                r_code = "SELECTED_LATEST_EFFECTIVE"
                r_detail = f"Latest signed effective amendment in series {d.series}"
            elif rej is not None:
                r_code = rej.reason
                r_detail = rej.detail
            else:
                r_code = "NOT_SELECTED"
                r_detail = "Not selected"
            amendments.append(
                AmendmentView(
                    id=d.id,
                    title=d.title,
                    series=d.series,
                    status=d.status,
                    recorded_at_ist=fmt_ist(d.at),
                    effective_at_ist=fmt_ist(d.effective),
                    standby_annual=parse_money_line(d.text, "Standby vehicles", annual=True, required=False),
                    service_credit_annual=parse_money_line(d.text, "Service credit", annual=True, required=False),
                    selected=selected,
                    reason_code=r_code,
                    reason_detail=r_detail,
                    text=d.text,
                )
            )

        return AgreementResponse(
            question_id=q.id,
            granted=True,
            agreement=ag.value,
            supplier_sender=ag.sender,
            source_title=src.title if src else None,
            source_recorded_at_ist=fmt_ist(src.at) if src else None,
            source_effective_at_ist=fmt_ist(src.effective) if src else None,
            source_text=src.text if src else None,
            amendments=amendments,
            evidence_ids=list(ag.evidence_ids),
        )

    def get_pricing(self, question_id: str) -> PricingResponse:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        if not b.snapshot.granted or b.agreement is None or b.price is None:
            return PricingResponse(question_id=q.id, granted=False, deny_reason=b.snapshot.deny_reason)

        ag = b.agreement
        pr = b.price
        snap = b.snapshot
        src = next(d for d in snap.documents if d.id == ag.source)
        riders = [d for d in snap.documents if d.id in set(ag.riders)]
        q_doc = next((d for d in snap.documents if d.id == pr.quote_id), None)

        standby_total = sum(parse_money_line(r.text, "Standby vehicles", annual=True) for r in riders)
        credit_total = sum(parse_money_line(r.text, "Service credit", annual=True) for r in riders)

        prop_fleet = parse_money_line(q_doc.text, "Fleet", annual=True, required=True) if q_doc else 0
        prop_dispatch = parse_money_line(q_doc.text, "Dispatch", annual=True) if q_doc else 0
        prop_mob = parse_money_line(q_doc.text, "Mobilisation", annual=False) if q_doc else 0
        prop_gps = parse_money_line(q_doc.text, "Optional GPS", annual=True) if q_doc else 0
        prop_deposit = parse_money_line(q_doc.text, "Refundable deposit", annual=False) if q_doc else 0

        breakdown = [
            CostComponentRow(
                component="Fleet",
                contractual_amount=f"INR {ag.original:,}/yr",
                proposed_amount=f"INR {prop_fleet:,}/yr" if q_doc else None,
                billing_frequency="recurring (year)",
                annualized_amount=prop_fleet if q_doc else ag.original,
                included=True,
                reason="Core scheduled vehicle charge included in both baseline and proposed annual cost.",
            ),
            CostComponentRow(
                component="Standby vehicles",
                contractual_amount=f"INR {standby_total:,}/yr",
                proposed_amount="Included in quotation Fleet",
                billing_frequency="recurring (month × 12)",
                annualized_amount=standby_total,
                included=True,
                reason="Added from latest signed effective standby riders to establish current baseline.",
            ),
            CostComponentRow(
                component="Service credit",
                contractual_amount=f"-INR {credit_total:,}/yr",
                proposed_amount="—",
                billing_frequency="recurring credit",
                annualized_amount=-credit_total,
                included=credit_total > 0,
                reason="Subtracted from baseline when a signed effective service-credit rider applies.",
            ),
            CostComponentRow(
                component="Mandatory Dispatch",
                contractual_amount="INR 0/yr",
                proposed_amount=f"INR {prop_dispatch:,}/yr" if q_doc else None,
                billing_frequency="recurring (month × 12)",
                annualized_amount=prop_dispatch,
                included=True,
                reason="Mandatory recurring operational charge included in proposed annual cost.",
            ),
            CostComponentRow(
                component="Mobilisation",
                contractual_amount="INR 0",
                proposed_amount=f"INR {prop_mob:,}" if q_doc else None,
                billing_frequency="one-time (once)",
                annualized_amount=0,
                included=True,
                reason="Excluded from recurring annual cost; added once to Year-one total.",
            ),
            CostComponentRow(
                component="Optional GPS",
                contractual_amount="Excluded",
                proposed_amount=f"INR {prop_gps:,}/yr" if prop_gps else "Excluded",
                billing_frequency="optional recurring",
                annualized_amount=0,
                included=False,
                reason="Excluded per GUIDE.md rules (optional add-on).",
            ),
            CostComponentRow(
                component="Taxes",
                contractual_amount="Excluded",
                proposed_amount="Excluded",
                billing_frequency="tax",
                annualized_amount=0,
                included=False,
                reason="Excluded per GUIDE.md rules (quotes state prices exclude taxes).",
            ),
            CostComponentRow(
                component="Refundable deposit",
                contractual_amount=f"INR {parse_money_line(src.text, 'Refundable deposit', annual=False):,}",
                proposed_amount=f"INR {prop_deposit:,}" if prop_deposit else "Excluded",
                billing_frequency="one-time refundable",
                annualized_amount=0,
                included=False,
                reason="Excluded per GUIDE.md rules (refundable security deposit).",
            ),
        ]

        docs_by_id = {d.id: d for d in snap.documents}
        mails_by_id = {m.id: m for m in snap.mail}

        def _clean_ref_text(text: str) -> str:
            import re
            def _rep(m):
                rid = m.group(0)
                if rid in docs_by_id:
                    return docs_by_id[rid].title
                if rid in mails_by_id:
                    ml = mails_by_id[rid]
                    return f"'{ml.subject}' ({fmt_ist(ml.at)})"
                return rid
            return re.sub(r"\bx[a-f0-9]{8,}\b", _rep, text)

        rej_by_doc: Dict[str, Tuple[str, str]] = {}
        for r in pr.rejections:
            if r.table == "documents" and r.record_id not in rej_by_doc:
                rej_by_doc[r.record_id] = (r.reason, _clean_ref_text(r.detail))

        candidates: List[QuoteCandidateView] = []
        for d in snap.documents:
            if d.kind != "quotation":
                continue
            selected = d.id == pr.quote_id
            access_ended = d.access_ends is not None and snap.now >= d.access_ends
            if selected:
                letter_ml = mails_by_id.get(pr.letter_id or "")
                via_txt = f"'{letter_ml.subject}' ({fmt_ist(letter_ml.at)})" if letter_ml else "received email"
                rc, rd = "SELECTED_HIGHEST_REVISION", f"Highest eligible revision r{d.revision} from {ag.sender} via {via_txt}"
            elif d.id in rej_by_doc:
                rc, rd = rej_by_doc[d.id]
            else:
                rc, rd = "NOT_SELECTED", "Not eligible"
            candidates.append(
                QuoteCandidateView(
                    id=d.id,
                    title="[REDACTED — access ended]" if access_ended else d.title,
                    revision=None if access_ended else d.revision,
                    lot=None if access_ended else d.lot,
                    status=d.status,
                    recorded_at_ist=fmt_ist(d.at),
                    effective_at_ist=fmt_ist(d.effective),
                    access_ends_ist=fmt_ist(d.access_ends) if d.access_ends else None,
                    selected=selected,
                    reason_code=rc,
                    reason_detail=rd,
                )
            )

        increase_pct = round((pr.increase or 0) * 100.0 / ag.current, 2) if pr.increase is not None else None
        chart_series = [
            {"label": "Current Annual", "recurring": ag.current, "oneTime": 0, "total": ag.current},
            {"label": "Proposed Recurring", "recurring": pr.annual or 0, "oneTime": 0, "total": pr.annual or 0},
            {"label": "Year-One Total", "recurring": pr.annual or 0, "oneTime": prop_mob, "total": pr.year_one or 0},
        ]
        explanation = (
            f"Current annual baseline is INR {ag.current:,} ({src.title} INR {ag.original:,} + signed riders). "
            + (
                f"{q_doc.title if q_doc else 'Selected quote'} sets recurring Fleet + Dispatch to INR {pr.annual:,}/yr "
                f"(+INR {pr.increase:,}, {pr.bps} bps = {increase_pct}%), plus one-time Mobilisation INR {prop_mob:,} "
                f"for Year-one total INR {pr.year_one:,}."
                if pr.value is not None
                else "No eligible quote is currently accessible."
            )
        )

        return PricingResponse(
            question_id=q.id,
            granted=True,
            original_annual=ag.original,
            current_annual=ag.current,
            proposed_annual=pr.annual,
            annual_increase=pr.increase,
            increase_pct=increase_pct,
            bps=pr.bps,
            mobilisation_once=prop_mob if q_doc else None,
            year_one_total=pr.year_one,
            selected_quote_id=pr.quote_id,
            selected_letter_id=pr.letter_id,
            breakdown=breakdown,
            chart_series=chart_series,
            candidates=candidates,
            explanation=explanation,
        )

    def get_approvals(self, question_id: str) -> ApprovalsResponse:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        if not b.snapshot.granted or b.approval is None or b.price is None:
            return ApprovalsResponse(question_id=q.id, granted=False, deny_reason=b.snapshot.deny_reason)

        ap = b.approval
        pr = b.price
        snap = b.snapshot
        pol = next((p for p in snap.policy if p.id == ap.policy_id), None)
        vp_staff = _staff_view(snap.staff(pol.vp)) if pol else None
        fin_staff = _staff_view(snap.staff(pol.finance)) if pol else None
        q_doc = next((d for d in snap.documents if d.id == pr.quote_id), None)
        vp_vote = next((s for s in snap.signoffs if s.id == ap.vp_signoff_id), None)
        fin_vote = next((s for s in snap.signoffs if s.id == ap.finance_signoff_id), None)
        ins_chat = next((c for c in snap.chat if c.id == ap.instruction_id), None)

        rej_map = {(r.table, r.record_id): r for r in ap.rejections}
        timeline: List[ApprovalTimelineItem] = []

        for p in snap.policy:
            is_active = pol is not None and p.id == pol.id
            rej = rej_map.get(("policy", p.id))
            p_vp = snap.staff(p.vp)
            timeline.append(
                ApprovalTimelineItem(
                    id=p.id,
                    kind="policy",
                    category="policy",
                    actor_id=p.vp,
                    actor_name=p_vp.name if p_vp else p.vp,
                    actor_role="policy",
                    summary=f"Policy max {p.max_bps} bps, year-one limit INR {p.year_one_limit:,} ({p.note})",
                    at_ist=fmt_ist(p.at),
                    valid_for_decision=is_active,
                    status_code="ACTIVE_POLICY" if is_active else (rej.reason if rej else "SUPERSEDED"),
                    reason="Active room policy" if is_active else (rej.detail if rej else "Superseded"),
                )
            )

        for s in snap.signoffs:
            is_valid = s.id in (ap.vp_signoff_id, ap.finance_signoff_id)
            rej = rej_map.get(("signoffs", s.id))
            st = snap.staff(s.by)
            timeline.append(
                ApprovalTimelineItem(
                    id=s.id,
                    kind="signoff",
                    category="price_approval",
                    actor_id=s.by,
                    actor_name=st.name if st else s.by,
                    actor_role=st.role if st else "unknown",
                    summary=f"Sign-off '{s.decision}' on quote {s.quote}",
                    quote_id=s.quote,
                    at_ist=fmt_ist(s.at),
                    valid_for_decision=is_valid,
                    status_code="ACTIVE_SIGNOFF" if is_valid else (rej.reason if rej else "IGNORED"),
                    reason="Latest officer vote on selected quote" if is_valid else (rej.detail if rej else "Not active"),
                )
            )

        for c in snap.chat:
            is_ins = ins_chat is not None and c.id == ins_chat.id
            rej = rej_map.get(("chat", c.id))
            if not is_ins and rej is None and c.link != snap.task.id:
                continue
            st = snap.staff(c.writer)
            cat = "supplier_pause" if c.text.startswith("Pause supplier contact") else "operational_instruction"
            timeline.append(
                ApprovalTimelineItem(
                    id=c.id,
                    kind="chat",
                    category=cat,
                    actor_id=c.writer,
                    actor_name=st.name if st else c.writer,
                    actor_role=st.role if st else "unknown",
                    summary=c.text,
                    task_link=c.link,
                    at_ist=fmt_ist(c.at),
                    valid_for_decision=is_ins,
                    status_code="ACTIVE_INSTRUCTION" if is_ins else (rej.reason if rej else "CONTEXT_ONLY"),
                    reason=(
                        "Latest policy VP instruction on this task (chat never approves a price)"
                        if is_ins
                        else (rej.detail if rej else "Chat message cannot approve prices")
                    ),
                )
            )

        timeline.sort(key=lambda it: (it.at_ist, it.id))
        pol_dict = (
            {
                "id": pol.id,
                "max_bps": pol.max_bps,
                "year_one_limit": pol.year_one_limit,
                "note": pol.note,
                "at_ist": fmt_ist(pol.at),
            }
            if pol
            else None
        )
        return ApprovalsResponse(
            question_id=q.id,
            granted=True,
            approval=ap.value,
            policy=pol_dict,
            quote_revision=q_doc.revision if q_doc else None,
            finance_staff=fin_staff,
            vp_staff=vp_staff,
            finance_decision=fin_vote.decision if fin_vote else None,
            finance_at_ist=fmt_ist(fin_vote.at) if fin_vote else None,
            vp_decision=vp_vote.decision if vp_vote else None,
            vp_at_ist=fmt_ist(vp_vote.at) if vp_vote else None,
            latest_vp_instruction_text=ins_chat.text if ins_chat else None,
            latest_vp_instruction_at_ist=fmt_ist(ins_chat.at) if ins_chat else None,
            timeline=timeline,
        )

    def get_followups(self, question_id: str) -> FollowupResponse:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        if not b.snapshot.granted or b.snapshot.task is None or b.agreement is None or b.followup is None:
            return FollowupResponse(question_id=q.id, granted=False, deny_reason=b.snapshot.deny_reason)

        snap = b.snapshot
        ag = b.agreement
        fu = b.followup

        orig_owner = _staff_view(snap.staff(snap.task.owner))
        curr_owner = _staff_view(snap.staff(fu.owner))
        acc_h = next((h for h in snap.handoffs if h.id == fu.handoff_id), None)
        acc_view = (
            {
                "id": acc_h.id,
                "to": acc_h.to,
                "to_name": (snap.staff(acc_h.to).name if snap.staff(acc_h.to) else acc_h.to),
                "at_ist": fmt_ist(acc_h.at),
                "status": acc_h.status,
            }
            if acc_h
            else None
        )
        proposed_handoffs = [
            {
                "id": h.id,
                "to": h.to,
                "to_name": (snap.staff(h.to).name if snap.staff(h.to) else h.to),
                "at_ist": fmt_ist(h.at),
                "status": h.status,
            }
            for h in snap.handoffs
            if h.task == snap.task.id and h.status != "accepted"
        ]

        rej_mail = {r.record_id: r for r in fu.rejections if r.table == "mail"}
        emails: List[EmailActivityView] = []
        receipt_view: Optional[EmailActivityView] = None

        for ml in snap.mail:
            qualifies = ml.id == fu.receipt_id
            rej = rej_mail.get(ml.id)
            # Only surface task-relevant supplier/hold/quote mail, never unrelated noise
            relevant = (
                qualifies
                or rej is not None
                or ml.to == ag.desk
                or ml.sender == ag.sender
                or ml.body.startswith("HOLD ")
                or ml.body.startswith("STATUS ")
                or bool(ml.files)
            )
            if not relevant:
                continue
            if qualifies:
                rc = "VALID_HOLD_RECEIPT"
                rd = f"Delivered from then-owner/lead to {ag.desk} before cut-off with exact prefix 'HOLD {ag.lot} / '"
            elif rej is not None:
                rc = rej.reason
                rd = rej.detail
            elif ml.delivery == "received":
                rc = "INBOUND_SUPPLIER_MAIL"
                rd = "Inbound supplier communication (not a reservation receipt)"
            else:
                rc = "NOT_ELIGIBLE"
                rd = "Does not meet delivery/desk/prefix/sender rules"

            ev = EmailActivityView(
                id=ml.id,
                sender=ml.sender,
                to=ml.to,
                subject=ml.subject,
                at_ist=fmt_ist(ml.at),
                delivery=ml.delivery,
                thread=ml.thread,
                files=list(ml.files),
                body_excerpt=ml.body.splitlines()[0] if ml.body else "",
                qualifies_as_reservation=qualifies,
                reason_code=rc,
                reason_detail=rd,
            )
            emails.append(ev)
            if qualifies:
                receipt_view = ev

        return FollowupResponse(
            question_id=q.id,
            granted=True,
            followup=fu.value,
            original_owner=orig_owner,
            current_owner=curr_owner,
            accepted_handoff=acc_view,
            proposed_handoffs=proposed_handoffs,
            booking_desk=ag.desk,
            expected_prefix=f"HOLD {ag.lot} / ",
            receipt_mail=receipt_view,
            email_timeline=emails,
        )

    def get_next_action(self, question_id: str) -> NextActionResponse:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        if not b.snapshot.granted or b.snapshot.task is None or b.agreement is None or b.approval is None or b.followup is None or b.next_action is None:
            return NextActionResponse(question_id=q.id, granted=False, deny_reason=b.snapshot.deny_reason)

        ag = b.agreement
        ap = b.approval
        fu = b.followup
        ac = b.next_action
        snap = b.snapshot

        priority_reasons = {
            "closed": f"Priority 1 matched: valid reservation receipt {fu.receipt_id} is delivered.",
            "escalate": f"Priority 2 matched: cut-off {fmt_ist(ag.cutoff)} reached without a valid delivery receipt.",
            "pause_contact": f"Priority 3 matched: VP chat instruction {ap.instruction_id} paused supplier contact.",
            "review_price": "Priority 4 matched: no receipt yet, contact is unpaused, and both Finance and VP cleared the quote.",
            "request_hold": "Priority 5 matched: no receipt yet, before cut-off, contact unpaused, and price not yet cleared.",
        }

        has_receipt = fu.receipt_id is not None
        past_cutoff = snap.now >= ag.cutoff
        priority_checks = [
            PriorityRuleCheck(
                priority=1,
                action="closed",
                label="Valid Reservation Receipt Delivered",
                matched=(ac.action == "closed"),
                reason=(
                    f"Matched: qualifying HOLD email delivered before cut-off ({fu.state})."
                    if has_receipt
                    else f"Did not apply: no valid HOLD {ag.lot} / receipt has reached {ag.desk}."
                ),
            ),
            PriorityRuleCheck(
                priority=2,
                action="escalate",
                label="Supplier Cut-Off Passed Without Receipt",
                matched=(ac.action == "escalate"),
                reason=(
                    "Skipped: valid reservation receipt already closes the hold workflow."
                    if has_receipt
                    else (
                        f"Matched: snapshot {fmt_ist(snap.now)} reached or passed cut-off {fmt_ist(ag.cutoff)}."
                        if past_cutoff
                        else f"Did not apply: snapshot {fmt_ist(snap.now)} is still before cut-off {fmt_ist(ag.cutoff)}."
                    )
                ),
            ),
            PriorityRuleCheck(
                priority=3,
                action="pause_contact",
                label="Active VP Pause Instruction",
                matched=(ac.action == "pause_contact"),
                reason=(
                    "Superseded by higher-priority condition above."
                    if has_receipt or past_cutoff
                    else (
                        "Matched: latest VP chat instruction on this task pauses supplier contact."
                        if ap.paused
                        else "Did not apply: supplier contact is not currently paused by the policy VP."
                    )
                ),
            ),
            PriorityRuleCheck(
                priority=4,
                action="review_price",
                label="Both Finance & VP Cleared Selected Quote",
                matched=(ac.action == "review_price"),
                reason=(
                    "Superseded by higher-priority condition above."
                    if has_receipt or past_cutoff or ap.paused
                    else (
                        "Matched: Finance and VP have both cleared the active quotation; review figures for human sign-off."
                        if ap.cleared
                        else (
                            "Did not apply: over policy limits and missing Finance/VP clearance."
                            if ap.over_limit
                            else "Did not apply: Finance and VP have not both cleared the active quotation."
                        )
                    )
                ),
            ),
            PriorityRuleCheck(
                priority=5,
                action="request_hold",
                label="Request Capacity-Only Bus Hold",
                matched=(ac.action == "request_hold"),
                reason=(
                    "Matched fallback: capacity must be reserved before cut-off without agreeing to unapproved pricing."
                    if ac.action == "request_hold"
                    else "Not needed: a higher-priority condition resolved the decision first."
                ),
            ),
        ]

        ledger_entry = self.ledger.get(q.org, snap.task.id) or self.ledger.apply(b)
        reminder_preview = {
            "proposal": ac.reminder,
            "ring_ist": ac.ring,
            "ledger_id": ac.ledger_id,
            "owner_id": fu.owner,
            "owner_name": (snap.staff(fu.owner).name if snap.staff(fu.owner) else fu.owner),
            "content": f"Reminder: send capacity-only HOLD {ag.lot} / email to {ag.desk} before {fmt_ist(ag.cutoff)}.",
            "simulated_status": ledger_entry.status if ledger_entry else "none",
            "duplicate_prevented": True,
        }

        draft = build_supplier_draft(b)
        draft_dict = {"to": draft.to, "subject": draft.subject, "body": draft.body} if draft else None
        suppressed_reason = None
        if draft is None:
            if fu.receipt_id is not None:
                suppressed_reason = "Reservation receipt already delivered; no new supplier hold draft needed."
            elif ap.paused:
                suppressed_reason = "Supplier contact is paused by VP instruction; resolve pause internally first."
            else:
                suppressed_reason = "Supplier hold window has expired; internal escalation required."

        evidence = list(ag.evidence_ids + (b.price.evidence_ids if b.price else ()) + ap.evidence_ids + fu.evidence_ids + ac.evidence_ids)
        docs_by_id = {d.id: d for d in snap.documents}
        evidence_labels: List[str] = []
        for eid in evidence:
            if eid in docs_by_id:
                evidence_labels.append(f"Document: {docs_by_id[eid].title}")
            elif eid == snap.task.id:
                evidence_labels.append(f"Task: {snap.task.title}")
            elif any(p.id == eid for p in snap.policy):
                evidence_labels.append("Active Room Policy")
            elif any(s.id == eid for s in snap.signoffs):
                so = next(s for s in snap.signoffs if s.id == eid)
                st = snap.staff(so.by)
                evidence_labels.append(f"Sign-off: {st.name if st else so.by} ({so.decision})")
            elif any(c.id == eid for c in snap.chat):
                ch = next(c for c in snap.chat if c.id == eid)
                st = snap.staff(ch.writer)
                evidence_labels.append(f"VP Chat: {st.name if st else ch.writer}")
            elif any(m.id == eid for m in snap.mail):
                ml = next(m for m in snap.mail if m.id == eid)
                evidence_labels.append(f"Email: {ml.subject} ({fmt_ist(ml.at)})")
            elif any(h.id == eid for h in snap.handoffs):
                ho = next(h for h in snap.handoffs if h.id == eid)
                st = snap.staff(ho.to)
                evidence_labels.append(f"Accepted Handoff: {st.name if st else ho.to}")
            elif any(r.id == eid for r in snap.reminders):
                evidence_labels.append("Active Task Reminder")

        return NextActionResponse(
            question_id=q.id,
            granted=True,
            next=ac.value,
            priority_reason=priority_reasons[ac.action],
            priority_checks=priority_checks,
            responsible_person=_staff_view(snap.staff(fu.owner)),
            deadline_ist=fmt_ist(ag.cutoff),
            supporting_evidence=evidence,
            supporting_evidence_labels=evidence_labels,
            reminder_preview=reminder_preview,
            supplier_draft=draft_dict,
            draft_suppressed_reason=suppressed_reason,
        )

    def get_evidence(
        self,
        question_id: str,
        *,
        record_type: Optional[str] = None,
        status: Optional[str] = None,
        search: Optional[str] = None,
    ) -> EvidenceResponse:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        if not b.snapshot.granted or b.snapshot.task is None:
            return EvidenceResponse(question_id=q.id, granted=False, deny_reason=b.snapshot.deny_reason, items=[])

        snap = b.snapshot
        trace = build_trace(b)
        used_ids = {rid for sec in trace.sections for rid in sec.evidence_ids}
        used_ids.add(snap.task.id)
        group_by_used: Dict[str, str] = {snap.task.id: "followup"}
        for sec in trace.sections:
            for rid in sec.evidence_ids:
                group_by_used.setdefault(rid, sec.name)
        rej_by_key = {(r.table, r.record_id): r for sec in trace.sections for r in sec.rejections}
        group_by_rej = {(r.table, r.record_id): sec.name for sec in trace.sections for r in sec.rejections}

        items: List[EvidenceRecordView] = []

        def _add(
            rec_id: str,
            rtype: str,
            table_name: str,
            at_ist: Optional[str],
            eff_ist: Optional[str],
            task_link: Optional[str],
            summary: str,
            fields: Dict[str, Any],
        ) -> None:
            rej = rej_by_key.get((table_name, rec_id))
            if rec_id in used_ids:
                st = "used"
                rc = "SUPPORTING_EVIDENCE"
                rd = "Selected as supporting evidence in decision evaluation."
                dgrp = group_by_used.get(rec_id, "context")
            elif rej is not None:
                st = "rejected"
                rc = rej.reason
                rd = rej.detail
                dgrp = group_by_rej.get((table_name, rec_id), "context")
            else:
                st = "context"
                rc = "VISIBLE_ROOM_RECORD"
                rd = "Visible in room snapshot at question time."
                dgrp = "context"
            items.append(
                EvidenceRecordView(
                    record_id=rec_id,
                    record_type=rtype,
                    org=snap.org,
                    room=snap.task.room,
                    task_id=task_link,
                    at_ist=at_ist,
                    effective_ist=eff_ist,
                    status=st,
                    decision_group=dgrp,
                    reason_code=rc,
                    reason_detail=rd,
                    summary=summary,
                    fields=fields,
                )
            )

        for d in snap.documents:
            access_ended = d.kind == "quotation" and d.access_ends is not None and snap.now >= d.access_ends
            rtype = {"agreement": "Contract", "amendment": "Amendment", "quotation": "Quotation"}[d.kind]
            _add(
                d.id,
                rtype,
                "documents",
                fmt_ist(d.at),
                fmt_ist(d.effective),
                snap.task.id if d.parent == snap.task.source or d.id == snap.task.source else None,
                "[REDACTED — access ended]" if access_ended else d.title,
                {
                    "kind": d.kind,
                    "status": d.status,
                    "parent": d.parent,
                    "lot": None if access_ended else d.lot,
                    "revision": None if access_ended else d.revision,
                    "series": d.series,
                    "access_ends": fmt_ist(d.access_ends) if d.access_ends else None,
                    "text": "[REDACTED — access ended]" if access_ended else d.text,
                },
            )

        for m in snap.mail:
            _add(
                m.id,
                "Email",
                "mail",
                fmt_ist(m.at),
                None,
                snap.task.id,
                f"[{m.delivery}] {m.subject} ({m.sender} -> {m.to})",
                {"sender": m.sender, "to": m.to, "delivery": m.delivery, "thread": m.thread, "files": list(m.files), "body": m.body},
            )

        for c in snap.chat:
            st_w = snap.staff(c.writer)
            _add(
                c.id,
                "Chat",
                "chat",
                fmt_ist(c.at),
                None,
                c.link,
                f"{st_w.name if st_w else c.writer}: {c.text}",
                {"writer": c.writer, "link": c.link, "text": c.text},
            )

        for s in snap.signoffs:
            st_by = snap.staff(s.by)
            _add(
                s.id,
                "Sign-off",
                "signoffs",
                fmt_ist(s.at),
                None,
                snap.task.id,
                f"{st_by.name if st_by else s.by}: {s.decision} on {s.quote}",
                {"by": s.by, "quote": s.quote, "decision": s.decision},
            )

        for p in snap.policy:
            _add(
                p.id,
                "Policy",
                "policy",
                fmt_ist(p.at),
                None,
                snap.task.id,
                f"Max {p.max_bps} bps / Year-one INR {p.year_one_limit:,}",
                {"vp": p.vp, "finance": p.finance, "max_bps": p.max_bps, "year_one_limit": p.year_one_limit, "note": p.note},
            )

        for h in snap.handoffs:
            st_to = snap.staff(h.to)
            _add(
                h.id,
                "Handoff",
                "handoffs",
                fmt_ist(h.at),
                None,
                h.task,
                f"{h.status} -> {st_to.name if st_to else h.to}",
                {"task": h.task, "to": h.to, "status": h.status},
            )

        for r in snap.reminders:
            _add(
                r.id,
                "Reminder",
                "reminders",
                fmt_ist(r.at),
                None,
                r.task,
                f"{r.status} reminder for {r.owner} due {fmt_ist(r.due)}",
                {"task": r.task, "owner": r.owner, "due": fmt_ist(r.due), "status": r.status},
            )

        if snap._staff_by_id:
            for st in snap._staff_by_id.values():
                _add(
                    st.id,
                    "Staff",
                    "staff",
                    None,
                    None,
                    None,
                    f"{st.name} ({st.role}) · {st.email}",
                    {"name": st.name, "email": st.email, "role": st.role, "active": st.active},
                )

        filtered = items
        if record_type and record_type != "All":
            filtered = [it for it in filtered if it.record_type == record_type]
        if status and status != "all":
            filtered = [it for it in filtered if it.status == status]
        if search:
            needle = search.lower()
            filtered = [
                it
                for it in filtered
                if needle in it.record_id.lower()
                or needle in it.summary.lower()
                or needle in it.reason_code.lower()
                or needle in it.reason_detail.lower()
            ]
        return EvidenceResponse(question_id=q.id, granted=True, items=filtered)

    def get_evidence_record(self, question_id: str, record_id: str) -> EvidenceRecordView:
        """Fetch a single evidence record strictly inside the authorised org/room/time snapshot."""
        ev_resp = self.get_evidence(question_id)
        if not ev_resp.granted:
            raise EvidenceAccessDeniedError(
                f"Access denied for question {question_id!r}: viewer does not hold an active room grant."
            )
        match = next((it for it in ev_resp.items if it.record_id == record_id), None)
        if match is None:
            raise EvidenceAccessDeniedError(
                f"Record {record_id!r} is outside the authorised org/room or unavailable at this snapshot timestamp."
            )
        return match

    def get_replay_task(self, task_id: str) -> ReplayTaskResponse:
        task_qs = [q for q in self.questions if q.task == task_id]
        if not task_qs:
            raise TaskNotFoundError(f"Unknown task_id {task_id!r}")
        task_qs.sort(key=lambda q: (q.at, q.id))

        # Prefer granted lead checkpoints if task has multiple viewers
        lead_qs = [
            q for q in task_qs
            if (self.store.get_staff(q.org, q.viewer) or Staff("", "", "", "", "", True)).role == "lead"
        ]
        ordered = lead_qs if lead_qs else task_qs

        task_title = task_id
        checkpoints: List[ReplayCheckpoint] = []
        for q in ordered:
            b = self.engine.evaluate(q)
            st = self.store.get_staff(q.org, q.viewer)
            banner = _derive_reservation_banner(b)
            if b.snapshot.granted and b.snapshot.task is not None:
                task_title = b.snapshot.task.title
            owner_name = None
            if b.snapshot.granted and b.followup is not None:
                ost = b.snapshot.staff(b.followup.owner)
                owner_name = ost.name if ost else b.followup.owner
            checkpoints.append(
                ReplayCheckpoint(
                    question_id=q.id,
                    at_ist=fmt_ist(q.at),
                    viewer_id=q.viewer,
                    viewer_name=st.name if st else q.viewer,
                    viewer_role=st.role if st else "unknown",
                    granted=b.snapshot.granted,
                    reservation_status=banner.status_label,
                    action=b.next_action.action if b.next_action else None,
                    followup_state=b.followup.state if b.followup else None,
                    owner_name=owner_name,
                    quote_id=b.price.quote_id if b.price else None,
                    cleared=b.approval.cleared if b.approval else None,
                )
            )
        return ReplayTaskResponse(task_id=task_id, task_title=task_title, checkpoints=checkpoints)

    def evaluate_replay(self, question_id: str, previous_question_id: Optional[str]) -> ReplayEvaluateResponse:
        dash = self.get_dashboard(question_id)
        curr_q = self._get_question(question_id)
        curr_b = self.engine.evaluate(curr_q)
        changes: List[str] = []
        change_reasons: List[str] = []
        new_evidence: List[ReplayNewEvidenceItem] = []
        previous_summary: Optional[Dict[str, Any]] = None

        def _snap_summary(b: EvaluationBundle, d: DashboardResponse) -> Dict[str, Any]:
            if not b.snapshot.granted:
                return {"granted": False, "reservation": "Access Restricted"}
            return {
                "granted": True,
                "at_ist": d.question.at_ist,
                "reservation": d.reservation.status_label,
                "proposed_annual": b.price.annual if b.price else None,
                "quote_revision": d.quote_revision,
                "cleared": b.approval.cleared if b.approval else None,
                "paused": b.approval.paused if b.approval else None,
                "owner": d.owner_staff.name if d.owner_staff else (b.followup.owner if b.followup else None),
                "followup_state": b.followup.state if b.followup else None,
                "action": b.next_action.action if b.next_action else None,
                "reminder": b.next_action.reminder if b.next_action else None,
                "ring_ist": b.next_action.ring if b.next_action else None,
            }

        current_summary = _snap_summary(curr_b, dash)
        curr_ev = self.get_evidence(question_id)

        if previous_question_id:
            prev_q = self._get_question(previous_question_id)
            prev_b = self.engine.evaluate(prev_q)
            prev_dash = self.get_dashboard(previous_question_id)
            previous_summary = _snap_summary(prev_b, prev_dash)
            prev_out = prev_b.output
            curr_out = curr_b.output

            for grp in ("agreement", "price", "approval", "followup", "next"):
                pv = prev_out.get(grp)
                cv = curr_out.get(grp)
                if pv == cv:
                    continue
                if isinstance(pv, dict) and isinstance(cv, dict):
                    for k in cv:
                        if pv.get(k) != cv.get(k):
                            changes.append(f"{grp}.{k}: {pv.get(k)!r} -> {cv.get(k)!r}")
                else:
                    changes.append(f"{grp}: {pv!r} -> {cv!r}")

            prev_ev = self.get_evidence(previous_question_id)
            prev_ids = {it.record_id for it in prev_ev.items}
            if curr_ev.granted and prev_ev.granted:
                for it in curr_ev.items:
                    if it.record_id not in prev_ids:
                        new_evidence.append(
                            ReplayNewEvidenceItem(
                                record_id=it.record_id,
                                record_type=it.record_type,
                                at_ist=it.at_ist,
                                summary=it.summary,
                                status=it.status,
                                reason_code=it.reason_code,
                            )
                        )

            if prev_b.snapshot.granted and curr_b.snapshot.granted:
                if (prev_b.price and prev_b.price.quote_id) != (curr_b.price and curr_b.price.quote_id):
                    change_reasons.append(
                        f"Quotation revision updated to r{dash.quote_revision or '?'} from authorised supplier mail."
                    )
                if (prev_b.approval and prev_b.approval.paused) != (curr_b.approval and curr_b.approval.paused):
                    change_reasons.append(
                        "VP paused supplier contact on this task."
                        if curr_b.approval and curr_b.approval.paused
                        else "VP lifted/replaced the supplier contact pause instruction."
                    )
                if (prev_b.approval and prev_b.approval.cleared) != (curr_b.approval and curr_b.approval.cleared):
                    change_reasons.append(
                        "Finance and VP sign-offs cleared the active quotation."
                        if curr_b.approval and curr_b.approval.cleared
                        else "Price clearance changed or was invalidated for the new quotation revision."
                    )
                if (prev_b.followup and prev_b.followup.owner) != (curr_b.followup and curr_b.followup.owner):
                    change_reasons.append(
                        f"Accepted handoff transferred task ownership to {dash.owner_staff.name if dash.owner_staff else 'new owner'}."
                    )
                if (prev_b.followup and prev_b.followup.receipt_id) != (curr_b.followup and curr_b.followup.receipt_id):
                    change_reasons.append(
                        f"Valid HOLD delivery receipt recorded at {dash.booking_summary.last_confirmation_ist if dash.booking_summary else 'this snapshot'}."
                    )
                if (prev_b.followup and prev_b.followup.state) != (curr_b.followup and curr_b.followup.state) and curr_b.followup and curr_b.followup.state == "expired":
                    change_reasons.append("Supplier booking cut-off passed without a qualifying HOLD receipt.")
                if not change_reasons and changes:
                    change_reasons.append("New snapshot records updated the decision state.")

        reminder_lifecycle = None
        if curr_b.snapshot.granted and curr_b.next_action is not None:
            reminder_lifecycle = {
                "proposal": curr_b.next_action.reminder,
                "ring_ist": curr_b.next_action.ring,
                "ledger_id": curr_b.next_action.ledger_id,
                "ledger_status": dash.reminder_entry.get("status") if dash.reminder_entry else "none",
                "explanation": (
                    "Live reminder cancelled because reservation is confirmed or window expired (history preserved)."
                    if curr_b.next_action.reminder == "cancel"
                    else f"Reminder proposal '{curr_b.next_action.reminder}' (at most 1 active entry per org/task)."
                ),
            }

        return ReplayEvaluateResponse(
            question_id=question_id,
            previous_question_id=previous_question_id,
            changes=changes,
            change_reasons=change_reasons,
            previous_summary=previous_summary,
            current_summary=current_summary,
            new_evidence=new_evidence,
            reminder_lifecycle=reminder_lifecycle,
            dashboard=dash,
        )

    def replay_duplicate(self, question_id: str) -> ReplayDuplicateResponse:
        q = self._get_question(question_id)
        b = self.engine.evaluate(q)
        if not b.snapshot.granted or b.snapshot.task is None or not b.snapshot.mail:
            raise QuestionNotFoundError(f"Question {question_id!r} is not granted or has no visible mail to replay")

        # Warm cache across all questions in active dataset
        for item in self.questions:
            self.engine.evaluate(item)

        sample_mail = b.snapshot.mail[0]
        self.engine.reset_stats()
        first_out = self.store.apply("mail", sample_mail)
        second_out = self.store.apply("mail", sample_mail)

        b_after = self.engine.evaluate(q)
        self.ledger.apply(b_after)
        ledger_entry = self.ledger.get(q.org, b.snapshot.task.id)

        return ReplayDuplicateResponse(
            question_id=q.id,
            replayed_record_id=sample_mail.id,
            first_apply_status=first_out.status,
            second_apply_status=second_out.status,
            duplicates_ignored_total=self.store.duplicate_count,
            recomputed=self.engine.recomputed,
            cache_hits=self.engine.cache_hits,
            ledger_entries_for_task=1 if ledger_entry is not None else 0,
            ledger_entry=asdict(ledger_entry) if ledger_entry else None,
            message=(
                f"Replayed mail {sample_mail.id} twice: status={second_out.status}, "
                f"recomputed={self.engine.recomputed}, cache_hits={self.engine.cache_hits}, "
                f"active reminder entries for task={1 if ledger_entry else 0}."
            ),
        )

    def get_performance(self) -> Dict[str, Any]:
        measured = None
        if BENCHMARK_JSON_PATH.exists():
            measured = json.loads(BENCHMARK_JSON_PATH.read_text(encoding="utf-8"))
        return {
            "benchmark_available": measured is not None,
            "benchmark": measured,
            "live_engine": {
                "active_dataset": self.active_size,
                "accepted_records": self.store.accepted_count,
                "questions": len(self.questions),
                "cache_hits": self.engine.cache_hits,
                "recomputed": self.engine.recomputed,
                "duplicates_ignored": self.store.duplicate_count,
                "conflicts_rejected": self.store.conflict_count,
            },
        }
