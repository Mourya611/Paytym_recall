export interface StaffSummary {
  id: string;
  name: string;
  email: string;
  role: string;
  active: boolean;
}

export interface DatasetInfo {
  size: "1000" | "10000";
  label: string;
  ready: boolean;
  question_count: number;
  record_count: number;
  default_question_id: string | null;
  default_task_id: string | null;
}

export interface HealthResponse {
  status: string;
  active_dataset: string;
  datasets_ready: Record<string, boolean>;
  total_records: number;
  total_questions: number;
  cache_hits: number;
  recomputed: number;
  duplicates_ignored: number;
  conflicts_rejected: number;
  last_eval_ms?: number | null;
  last_eval_status?: string;
  last_question_id?: string | null;
  last_access_granted?: boolean | null;
}

export interface QuestionSummary {
  id: string;
  org: string;
  viewer_id: string;
  viewer_name: string;
  viewer_role: string;
  task_id: string;
  task_title: string;
  at_ist: string;
  text: string;
  granted: boolean;
  lot: string | null;
  location: string | null;
  supplier: string | null;
  shift: string | null;
}

export interface ReservationStatusBanner {
  status_label: string;
  tone: "success" | "warning" | "critical" | "neutral";
  explanation: string;
  receipt_id: string | null;
  cutoff_ist: string | null;
}

export interface AgreementDecision {
  source: string;
  riders: string[];
  lot: string;
  desk: string;
  cutoff: string;
  original: number;
  current: number;
}

export interface PriceDecision {
  quote: string;
  letter: string;
  annual: number;
  increase: number;
  bps: number;
  year_one: number;
}

export interface ApprovalDecision {
  instruction: string | null;
  paused: boolean;
  policy: string | null;
  vp: string | null;
  finance: string | null;
  over_limit: boolean;
  cleared: boolean;
}

export interface FollowupDecision {
  owner: string;
  handoff: string | null;
  due: string;
  state: string;
  receipt: string | null;
}

export interface NextDecision {
  action: "closed" | "escalate" | "pause_contact" | "review_price" | "request_hold";
  reminder: "create" | "keep" | "replace" | "cancel" | "none";
  ring: string | null;
  ledger: string | null;
}

export interface DecisionOutputPayload {
  q: string;
  agreement: AgreementDecision | null;
  price: PriceDecision | null;
  approval: ApprovalDecision | null;
  followup: FollowupDecision | null;
  next: NextDecision | null;
}

export interface BookingInvestigationSummary {
  dataset: string;
  organization: string;
  location: string | null;
  supplier: string | null;
  shift: string | null;
  schedule: string | null;
  booking_desk: string | null;
  cutoff_ist: string | null;
  required_buses: number | null;
  confirmed_buses: number | null;
  pending_buses: number | null;
  booking_status: string;
  booking_status_label: string;
  last_confirmation_ist: string | null;
  quantity_basis: string;
  explanation: string;
}

export interface DashboardResponse {
  dataset_size: string;
  question: QuestionSummary;
  granted: boolean;
  deny_reason: string | null;
  title: string;
  subtitle: string;
  task_due_ist: string | null;
  reservation: ReservationStatusBanner;
  decisions: DecisionOutputPayload;
  booking_summary: BookingInvestigationSummary | null;
  contract_title: string | null;
  rider_titles: string[];
  quote_title: string | null;
  owner_staff: StaffSummary | null;
  vp_staff: StaffSummary | null;
  finance_staff: StaffSummary | null;
  handoff_target_staff: StaffSummary | null;
  increase_pct: number | null;
  quote_revision: number | null;
  price_chart: Array<{ name: string; recurring: number; oneTime: number; total: number }>;
  activity_timeline: Array<{ at_ist: string; kind: string; id: string; actor: string; summary: string }>;
  evidence_counts: Record<string, number>;
  leena_brief: string;
  supplier_draft: { to: string; subject: string; body: string } | null;
  reminder_entry: Record<string, unknown> | null;
}

export interface AmendmentView {
  id: string;
  title: string;
  series: string | null;
  status: string;
  recorded_at_ist: string;
  effective_at_ist: string;
  standby_annual: number;
  service_credit_annual: number;
  selected: boolean;
  reason_code: string;
  reason_detail: string;
  text: string;
}

export interface AgreementResponse {
  question_id: string;
  granted: boolean;
  deny_reason: string | null;
  agreement: AgreementDecision | null;
  supplier_sender: string | null;
  source_title: string | null;
  source_recorded_at_ist: string | null;
  source_effective_at_ist: string | null;
  source_text: string | null;
  amendments: AmendmentView[];
  evidence_ids: string[];
}

export interface CostComponentRow {
  component: string;
  contractual_amount: string | null;
  proposed_amount: string | null;
  billing_frequency: string;
  annualized_amount: number;
  included: boolean;
  reason: string;
}

export interface QuoteCandidateView {
  id: string;
  title: string;
  revision: number | null;
  lot: string | null;
  status: string;
  recorded_at_ist: string;
  effective_at_ist: string;
  access_ends_ist: string | null;
  selected: boolean;
  reason_code: string;
  reason_detail: string;
}

export interface PricingResponse {
  question_id: string;
  granted: boolean;
  deny_reason: string | null;
  original_annual: number | null;
  current_annual: number | null;
  proposed_annual: number | null;
  annual_increase: number | null;
  increase_pct: number | null;
  bps: number | null;
  mobilisation_once: number | null;
  year_one_total: number | null;
  selected_quote_id: string | null;
  selected_letter_id: string | null;
  breakdown: CostComponentRow[];
  chart_series: Array<{ label: string; recurring: number; oneTime: number; total: number }>;
  candidates: QuoteCandidateView[];
  explanation: string;
}

export interface ApprovalTimelineItem {
  id: string;
  kind: "signoff" | "chat" | "policy";
  category: "price_approval" | "operational_instruction" | "supplier_pause" | "policy";
  actor_id: string;
  actor_name: string;
  actor_role: string;
  summary: string;
  quote_id: string | null;
  task_link: string | null;
  at_ist: string;
  valid_for_decision: boolean;
  status_code: string;
  reason: string;
}

export interface ApprovalsResponse {
  question_id: string;
  granted: boolean;
  deny_reason: string | null;
  approval: ApprovalDecision | null;
  policy: { id: string; max_bps: number; year_one_limit: number; note: string; at_ist: string } | null;
  quote_revision: number | null;
  finance_staff: StaffSummary | null;
  vp_staff: StaffSummary | null;
  finance_decision: string | null;
  finance_at_ist: string | null;
  vp_decision: string | null;
  vp_at_ist: string | null;
  latest_vp_instruction_text: string | null;
  latest_vp_instruction_at_ist: string | null;
  timeline: ApprovalTimelineItem[];
}

export interface EmailActivityView {
  id: string;
  sender: string;
  to: string;
  subject: string;
  at_ist: string;
  delivery: string;
  thread: string;
  files: string[];
  body_excerpt: string;
  qualifies_as_reservation: boolean;
  reason_code: string;
  reason_detail: string;
}

export interface FollowupResponse {
  question_id: string;
  granted: boolean;
  deny_reason: string | null;
  followup: FollowupDecision | null;
  original_owner: StaffSummary | null;
  current_owner: StaffSummary | null;
  accepted_handoff: { id: string; to: string; to_name: string; at_ist: string; status: string } | null;
  proposed_handoffs: Array<{ id: string; to: string; to_name: string; at_ist: string; status: string }>;
  booking_desk: string | null;
  expected_prefix: string | null;
  receipt_mail: EmailActivityView | null;
  email_timeline: EmailActivityView[];
}

export interface PriorityRuleCheck {
  priority: number;
  action: string;
  label: string;
  matched: boolean;
  reason: string;
}

export interface NextActionResponse {
  question_id: string;
  granted: boolean;
  deny_reason: string | null;
  next: NextDecision | null;
  priority_reason: string;
  priority_checks?: PriorityRuleCheck[];
  responsible_person: StaffSummary | null;
  deadline_ist: string | null;
  supporting_evidence: string[];
  supporting_evidence_labels: string[];
  reminder_preview: {
    proposal: string;
    ring_ist: string | null;
    ledger_id: string | null;
    owner_id: string;
    owner_name: string;
    content: string;
    simulated_status: string;
    duplicate_prevented: boolean;
  } | null;
  supplier_draft: { to: string; subject: string; body: string } | null;
  draft_suppressed_reason: string | null;
  simulated_notice: string;
}

export interface EvidenceRecordView {
  record_id: string;
  record_type: string;
  org: string;
  room: string | null;
  task_id: string | null;
  at_ist: string | null;
  effective_ist: string | null;
  status: "used" | "rejected" | "context";
  decision_group?: string | null;
  reason_code: string;
  reason_detail: string;
  summary: string;
  fields: Record<string, unknown>;
}

export interface EvidenceResponse {
  question_id: string;
  granted: boolean;
  deny_reason: string | null;
  items: EvidenceRecordView[];
}

export interface ReplayCheckpoint {
  question_id: string;
  at_ist: string;
  viewer_id: string;
  viewer_name: string;
  viewer_role: string;
  granted: boolean;
  reservation_status: string;
  action: string | null;
  followup_state: string | null;
  owner_name: string | null;
  quote_id: string | null;
  cleared: boolean | null;
}

export interface ReplayTaskResponse {
  task_id: string;
  task_title: string;
  checkpoints: ReplayCheckpoint[];
}

export interface ReplayNewEvidenceItem {
  record_id: string;
  record_type: string;
  at_ist: string | null;
  summary: string;
  status: "used" | "rejected" | "context";
  reason_code: string;
}

export interface ReplayEvaluateResponse {
  question_id: string;
  previous_question_id: string | null;
  changes: string[];
  change_reasons?: string[];
  previous_summary?: Record<string, unknown> | null;
  current_summary?: Record<string, unknown> | null;
  new_evidence?: ReplayNewEvidenceItem[];
  reminder_lifecycle?: {
    proposal: string;
    ring_ist: string | null;
    ledger_id: string | null;
    ledger_status: string;
    explanation: string;
  } | null;
  dashboard: DashboardResponse;
}

export interface ReplayDuplicateResponse {
  question_id: string;
  replayed_record_id: string;
  first_apply_status: string;
  second_apply_status: string;
  duplicates_ignored_total: number;
  recomputed: number;
  cache_hits: number;
  ledger_entries_for_task: number;
  ledger_entry: Record<string, unknown> | null;
  message: string;
}

export interface PerformanceResponse {
  benchmark_available: boolean;
  benchmark: {
    machine: string;
    python: string;
    cpu_count: number;
    memory_method: string;
    runs: Array<{
      size: string;
      approach: string;
      seconds: number;
      peak_mib: number;
      update_s: number | null;
      full_reload_s: number;
      total_records: number;
      recomputed: number;
      cache_hits: number;
      points: string;
      upd_str: string;
    }>;
  } | null;
  live_engine: {
    active_dataset: string;
    accepted_records: number;
    questions: number;
    cache_hits: number;
    recomputed: number;
    duplicates_ignored: number;
    conflicts_rejected: number;
  };
}

export interface AssistantEvidenceItem {
  evidence_type: string;
  record_id: string;
  sender: string | null;
  recipient: string | null;
  timestamp: string | null;
  excerpt: string;
  supports_conclusion: boolean;
  classification?: "accepted" | "rejected" | "contextual";
  decision_group?: string | null;
  reason_code: string;
  explanation: string;
}

export interface AssistantRelatedFinding {
  category: string;
  label: string;
  status: "verified" | "warning" | "critical" | "neutral";
  detail: string;
  record_ids: string[];
}

export interface AssistantChatResponse {
  conversation_id: string;
  question_id: string;
  dataset: string;
  snapshot_at_ist: string;
  viewer_name: string;
  granted: boolean;
  answer: string;
  intent: string;
  intents: string[];
  status: string;
  booking_summary: BookingInvestigationSummary | null;
  evidence: AssistantEvidenceItem[];
  related_findings: AssistantRelatedFinding[];
  recommended_action: string | null;
  supplier_draft: { to: string; subject: string; body: string } | null;
  follow_up_suggestions: string[];
  provider_mode: string;
  clarification_needed?: boolean;
  clarification_options?: Array<{ question_id: string; task_id: string; label: string }>;
}

export interface AssistantTurnRecord {
  id: string;
  role: "user" | "assistant";
  message: string;
  created_at_ist: string;
  question_id: string;
  dataset: string;
  response: AssistantChatResponse | null;
}

export interface AssistantConversationSummary {
  conversation_id: string;
  title: string;
  turn_count: number;
  last_question_id: string;
  last_updated_ist: string;
}

export interface AssistantConversationDetail {
  conversation_id: string;
  turns: AssistantTurnRecord[];
}
