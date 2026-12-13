"""Typed Pydantic response and request models for WorkElate API."""
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class DatasetSelectRequest(BaseModel):
    size: Literal["1000", "10000"]


class ReplayEvaluateRequest(BaseModel):
    question_id: str = Field(..., min_length=1)
    previous_question_id: Optional[str] = None


class ReplayDuplicateRequest(BaseModel):
    question_id: str = Field(..., min_length=1)


class StaffSummary(BaseModel):
    id: str
    name: str
    email: str
    role: str
    active: bool


class DatasetInfo(BaseModel):
    size: str
    label: str
    ready: bool
    question_count: int
    record_count: int
    default_question_id: Optional[str] = None
    default_task_id: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    active_dataset: str
    datasets_ready: Dict[str, bool]
    total_records: int
    total_questions: int
    cache_hits: int
    recomputed: int
    duplicates_ignored: int
    conflicts_rejected: int
    last_eval_ms: Optional[float] = None
    last_eval_status: str = "ready"
    last_question_id: Optional[str] = None
    last_access_granted: Optional[bool] = None


class QuestionSummary(BaseModel):
    id: str
    org: str
    viewer_id: str
    viewer_name: str
    viewer_role: str
    task_id: str
    task_title: str
    at_ist: str
    text: str
    granted: bool
    lot: Optional[str] = None
    location: Optional[str] = None
    supplier: Optional[str] = None
    shift: Optional[str] = None


class ReservationStatusBanner(BaseModel):
    status_label: str
    tone: Literal["success", "warning", "critical", "neutral"]
    explanation: str
    receipt_id: Optional[str] = None
    cutoff_ist: Optional[str] = None


class DecisionOutputPayload(BaseModel):
    q: str
    agreement: Optional[Dict[str, Any]] = None
    price: Optional[Dict[str, Any]] = None
    approval: Optional[Dict[str, Any]] = None
    followup: Optional[Dict[str, Any]] = None
    next: Optional[Dict[str, Any]] = None


class BookingInvestigationSummary(BaseModel):
    dataset: str
    organization: str
    location: Optional[str] = None
    supplier: Optional[str] = None
    shift: Optional[str] = None
    schedule: Optional[str] = None
    booking_desk: Optional[str] = None
    cutoff_ist: Optional[str] = None
    required_buses: Optional[int] = None
    confirmed_buses: Optional[int] = None
    pending_buses: Optional[int] = None
    booking_status: str
    booking_status_label: str
    last_confirmation_ist: Optional[str] = None
    quantity_basis: str
    explanation: str


class DashboardResponse(BaseModel):
    dataset_size: str
    question: QuestionSummary
    granted: bool
    deny_reason: Optional[str] = None
    title: str
    subtitle: str
    task_due_ist: Optional[str] = None
    reservation: ReservationStatusBanner
    decisions: DecisionOutputPayload
    booking_summary: Optional[BookingInvestigationSummary] = None
    contract_title: Optional[str] = None
    rider_titles: List[str] = []
    quote_title: Optional[str] = None
    owner_staff: Optional[StaffSummary] = None
    vp_staff: Optional[StaffSummary] = None
    finance_staff: Optional[StaffSummary] = None
    handoff_target_staff: Optional[StaffSummary] = None
    increase_pct: Optional[float] = None
    quote_revision: Optional[int] = None
    price_chart: List[Dict[str, Any]] = []
    activity_timeline: List[Dict[str, Any]] = []
    evidence_counts: Dict[str, int] = {}
    leena_brief: str
    supplier_draft: Optional[Dict[str, str]] = None
    reminder_entry: Optional[Dict[str, Any]] = None


class AmendmentView(BaseModel):
    id: str
    title: str
    series: Optional[str] = None
    status: str
    recorded_at_ist: str
    effective_at_ist: str
    standby_annual: int
    service_credit_annual: int
    selected: bool
    reason_code: str
    reason_detail: str
    text: str


class AgreementResponse(BaseModel):
    question_id: str
    granted: bool
    deny_reason: Optional[str] = None
    agreement: Optional[Dict[str, Any]] = None
    supplier_sender: Optional[str] = None
    source_title: Optional[str] = None
    source_recorded_at_ist: Optional[str] = None
    source_effective_at_ist: Optional[str] = None
    source_text: Optional[str] = None
    amendments: List[AmendmentView] = []
    evidence_ids: List[str] = []


class CostComponentRow(BaseModel):
    component: str
    contractual_amount: Optional[str] = None
    proposed_amount: Optional[str] = None
    billing_frequency: str
    annualized_amount: int
    included: bool
    reason: str


class QuoteCandidateView(BaseModel):
    id: str
    title: str
    revision: Optional[int] = None
    lot: Optional[str] = None
    status: str
    recorded_at_ist: str
    effective_at_ist: str
    access_ends_ist: Optional[str] = None
    selected: bool
    reason_code: str
    reason_detail: str


class PricingResponse(BaseModel):
    question_id: str
    granted: bool
    deny_reason: Optional[str] = None
    original_annual: Optional[int] = None
    current_annual: Optional[int] = None
    proposed_annual: Optional[int] = None
    annual_increase: Optional[int] = None
    increase_pct: Optional[float] = None
    bps: Optional[int] = None
    mobilisation_once: Optional[int] = None
    year_one_total: Optional[int] = None
    selected_quote_id: Optional[str] = None
    selected_letter_id: Optional[str] = None
    breakdown: List[CostComponentRow] = []
    chart_series: List[Dict[str, Any]] = []
    candidates: List[QuoteCandidateView] = []
    explanation: str = ""


class ApprovalTimelineItem(BaseModel):
    id: str
    kind: Literal["signoff", "chat", "policy"]
    category: Literal["price_approval", "operational_instruction", "supplier_pause", "policy"]
    actor_id: str
    actor_name: str
    actor_role: str
    summary: str
    quote_id: Optional[str] = None
    task_link: Optional[str] = None
    at_ist: str
    valid_for_decision: bool
    status_code: str
    reason: str


class ApprovalsResponse(BaseModel):
    question_id: str
    granted: bool
    deny_reason: Optional[str] = None
    approval: Optional[Dict[str, Any]] = None
    policy: Optional[Dict[str, Any]] = None
    quote_revision: Optional[int] = None
    finance_staff: Optional[StaffSummary] = None
    vp_staff: Optional[StaffSummary] = None
    finance_decision: Optional[str] = None
    finance_at_ist: Optional[str] = None
    vp_decision: Optional[str] = None
    vp_at_ist: Optional[str] = None
    latest_vp_instruction_text: Optional[str] = None
    latest_vp_instruction_at_ist: Optional[str] = None
    timeline: List[ApprovalTimelineItem] = []


class EmailActivityView(BaseModel):
    id: str
    sender: str
    to: str
    subject: str
    at_ist: str
    delivery: str
    thread: str
    files: List[str]
    body_excerpt: str
    qualifies_as_reservation: bool
    reason_code: str
    reason_detail: str


class FollowupResponse(BaseModel):
    question_id: str
    granted: bool
    deny_reason: Optional[str] = None
    followup: Optional[Dict[str, Any]] = None
    original_owner: Optional[StaffSummary] = None
    current_owner: Optional[StaffSummary] = None
    accepted_handoff: Optional[Dict[str, Any]] = None
    proposed_handoffs: List[Dict[str, Any]] = []
    booking_desk: Optional[str] = None
    expected_prefix: Optional[str] = None
    receipt_mail: Optional[EmailActivityView] = None
    email_timeline: List[EmailActivityView] = []


class PriorityRuleCheck(BaseModel):
    priority: int
    action: str
    label: str
    matched: bool
    reason: str


class NextActionResponse(BaseModel):
    question_id: str
    granted: bool
    deny_reason: Optional[str] = None
    next: Optional[Dict[str, Any]] = None
    priority_reason: str = ""
    priority_checks: List[PriorityRuleCheck] = []
    responsible_person: Optional[StaffSummary] = None
    deadline_ist: Optional[str] = None
    supporting_evidence: List[str] = []
    supporting_evidence_labels: List[str] = []
    reminder_preview: Optional[Dict[str, Any]] = None
    supplier_draft: Optional[Dict[str, str]] = None
    draft_suppressed_reason: Optional[str] = None
    simulated_notice: str = "Simulated only: no email, booking, signature, or external reminder is executed."


class EvidenceRecordView(BaseModel):
    record_id: str
    record_type: str
    org: str
    room: Optional[str] = None
    task_id: Optional[str] = None
    at_ist: Optional[str] = None
    effective_ist: Optional[str] = None
    status: Literal["used", "rejected", "context"]
    decision_group: Optional[str] = None
    reason_code: str
    reason_detail: str
    summary: str
    fields: Dict[str, Any] = {}


class EvidenceResponse(BaseModel):
    question_id: str
    granted: bool
    deny_reason: Optional[str] = None
    items: List[EvidenceRecordView] = []


class ReplayCheckpoint(BaseModel):
    question_id: str
    at_ist: str
    viewer_id: str
    viewer_name: str
    viewer_role: str
    granted: bool
    reservation_status: str
    action: Optional[str] = None
    followup_state: Optional[str] = None
    owner_name: Optional[str] = None
    quote_id: Optional[str] = None
    cleared: Optional[bool] = None


class ReplayTaskResponse(BaseModel):
    task_id: str
    task_title: str
    checkpoints: List[ReplayCheckpoint]


class ReplayNewEvidenceItem(BaseModel):
    record_id: str
    record_type: str
    at_ist: Optional[str] = None
    summary: str
    status: Literal["used", "rejected", "context"]
    reason_code: str


class ReplayEvaluateResponse(BaseModel):
    question_id: str
    previous_question_id: Optional[str] = None
    changes: List[str]
    change_reasons: List[str] = []
    previous_summary: Optional[Dict[str, Any]] = None
    current_summary: Optional[Dict[str, Any]] = None
    new_evidence: List[ReplayNewEvidenceItem] = []
    reminder_lifecycle: Optional[Dict[str, Any]] = None
    dashboard: DashboardResponse


class ReplayDuplicateResponse(BaseModel):
    question_id: str
    replayed_record_id: str
    first_apply_status: str
    second_apply_status: str
    duplicates_ignored_total: int
    recomputed: int
    cache_hits: int
    ledger_entries_for_task: int
    ledger_entry: Optional[Dict[str, Any]] = None
    message: str


class AssistantEvidenceItem(BaseModel):
    evidence_type: str
    record_id: str
    sender: Optional[str] = None
    recipient: Optional[str] = None
    timestamp: Optional[str] = None
    excerpt: str
    supports_conclusion: bool
    classification: Literal["accepted", "rejected", "contextual"] = "accepted"
    decision_group: Optional[str] = None
    reason_code: str
    explanation: str


class AssistantRelatedFinding(BaseModel):
    category: str
    label: str
    status: Literal["verified", "warning", "critical", "neutral"]
    detail: str
    record_ids: List[str] = []


class AssistantChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    conversation_id: str = Field(default="session-001", min_length=1)
    question_id: Optional[str] = None
    dataset: Optional[Literal["1000", "10000"]] = None


class AssistantChatResponse(BaseModel):
    conversation_id: str
    question_id: str
    dataset: str
    snapshot_at_ist: str
    viewer_name: str
    granted: bool
    answer: str
    intent: str
    intents: List[str]
    status: str
    booking_summary: Optional[BookingInvestigationSummary] = None
    evidence: List[AssistantEvidenceItem] = []
    related_findings: List[AssistantRelatedFinding] = []
    recommended_action: Optional[str] = None
    supplier_draft: Optional[Dict[str, str]] = None
    follow_up_suggestions: List[str] = []
    provider_mode: str = "deterministic-offline"
    clarification_needed: bool = False
    clarification_options: List[Dict[str, str]] = []


class AssistantTurnRecord(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    message: str
    created_at_ist: str
    question_id: str
    dataset: str
    response: Optional[AssistantChatResponse] = None


class AssistantConversationSummary(BaseModel):
    conversation_id: str
    title: str
    turn_count: int
    last_question_id: str
    last_updated_ist: str


class AssistantConversationDetail(BaseModel):
    conversation_id: str
    turns: List[AssistantTurnRecord]
