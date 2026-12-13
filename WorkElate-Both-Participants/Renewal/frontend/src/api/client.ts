import type {
  AgreementResponse,
  ApprovalsResponse,
  AssistantChatResponse,
  AssistantConversationDetail,
  AssistantConversationSummary,
  DashboardResponse,
  DatasetInfo,
  EvidenceRecordView,
  EvidenceResponse,
  FollowupResponse,
  HealthResponse,
  NextActionResponse,
  PerformanceResponse,
  PricingResponse,
  QuestionSummary,
  ReplayDuplicateResponse,
  ReplayEvaluateResponse,
  ReplayTaskResponse,
} from "./types";

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => apiJson<HealthResponse>("/api/health"),
  datasets: () => apiJson<DatasetInfo[]>("/api/datasets"),
  selectDataset: (size: "1000" | "10000") =>
    apiJson<DatasetInfo>("/api/datasets/select", {
      method: "POST",
      body: JSON.stringify({ size }),
    }),
  questions: (params?: { task_id?: string; granted_only?: boolean; limit?: number }) => {
    const sp = new URLSearchParams();
    if (params?.task_id) sp.set("task_id", params.task_id);
    if (params?.granted_only) sp.set("granted_only", "true");
    if (params?.limit) sp.set("limit", String(params.limit));
    const q = sp.toString();
    return apiJson<QuestionSummary[]>(`/api/questions${q ? `?${q}` : ""}`);
  },
  dashboard: (qid: string) => apiJson<DashboardResponse>(`/api/dashboard/${encodeURIComponent(qid)}`),
  agreement: (qid: string) => apiJson<AgreementResponse>(`/api/agreement/${encodeURIComponent(qid)}`),
  pricing: (qid: string) => apiJson<PricingResponse>(`/api/pricing/${encodeURIComponent(qid)}`),
  approvals: (qid: string) => apiJson<ApprovalsResponse>(`/api/approvals/${encodeURIComponent(qid)}`),
  followups: (qid: string) => apiJson<FollowupResponse>(`/api/followups/${encodeURIComponent(qid)}`),
  nextAction: (qid: string) => apiJson<NextActionResponse>(`/api/next-action/${encodeURIComponent(qid)}`),
  evidence: (
    qid: string,
    filters?: { record_type?: string; status?: string; search?: string }
  ) => {
    const sp = new URLSearchParams();
    if (filters?.record_type && filters.record_type !== "All") sp.set("record_type", filters.record_type);
    if (filters?.status && filters.status !== "all") sp.set("status", filters.status);
    if (filters?.search) sp.set("search", filters.search);
    const q = sp.toString();
    return apiJson<EvidenceResponse>(`/api/evidence/${encodeURIComponent(qid)}${q ? `?${q}` : ""}`);
  },
  evidenceRecord: (qid: string, recordId: string) =>
    apiJson<EvidenceRecordView>(`/api/evidence/${encodeURIComponent(qid)}/record/${encodeURIComponent(recordId)}`),
  replayTask: (taskId: string) => apiJson<ReplayTaskResponse>(`/api/replay/${encodeURIComponent(taskId)}`),
  replayEvaluate: (question_id: string, previous_question_id?: string | null) =>
    apiJson<ReplayEvaluateResponse>("/api/replay/evaluate", {
      method: "POST",
      body: JSON.stringify({ question_id, previous_question_id: previous_question_id ?? null }),
    }),
  replayDuplicate: (question_id: string) =>
    apiJson<ReplayDuplicateResponse>("/api/replay/duplicate", {
      method: "POST",
      body: JSON.stringify({ question_id }),
    }),
  replayReset: () =>
    apiJson<DatasetInfo>("/api/replay/reset", {
      method: "POST",
    }),
  performance: () => apiJson<PerformanceResponse>("/api/performance"),
  assistantChat: (payload: {
    message: string;
    conversation_id: string;
    question_id: string;
    dataset: "1000" | "10000";
  }) =>
    apiJson<AssistantChatResponse>("/api/assistant/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  assistantConversations: () => apiJson<AssistantConversationSummary[]>("/api/assistant/conversations"),
  assistantConversation: (conversationId: string) =>
    apiJson<AssistantConversationDetail>(`/api/assistant/conversations/${encodeURIComponent(conversationId)}`),
  assistantClearConversation: (conversationId: string) =>
    apiJson<{ deleted: boolean }>(`/api/assistant/conversations/${encodeURIComponent(conversationId)}`, {
      method: "DELETE",
    }),
};
