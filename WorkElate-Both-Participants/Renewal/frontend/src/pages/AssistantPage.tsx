import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  ExternalLink,
  FileSearch,
  MessageSquarePlus,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  Square,
  Trash2,
  User,
} from "lucide-react";
import { api } from "../api/client";
import type {
  AssistantChatResponse,
  AssistantEvidenceItem,
  AssistantTurnRecord,
  DashboardResponse,
} from "../api/types";
import { StatusBadge } from "../components/UiPrimitives";
import {
  EmailOutcomeChart,
  OwnershipHandoffDiagram,
  PLAIN_ACTION_LABELS,
  PLAIN_REASON_LABELS,
  PlainCostChart,
  ProcurementFlowDiagram,
  TwoTrackProgressDiagram,
  formatLakhs,
} from "../components/VisualDiagrams";

const getInitialSuggestions = (reqBuses: number | null | undefined, viewerFirst: string) => [
  "How many buses are booked till now?",
  "How many buses are still pending?",
  reqBuses ? `Are the ${reqBuses} buses booked?` : "Are the required buses booked?",
  "Who was responsible for the supplier follow-up?",
  "What is the actual annual price increase?",
  `So what should ${viewerFirst} do now?`,
];

const INTENT_LABELS: Record<string, string> = {
  bus_booking_quantity: "Bus Booking Quantities",
  reservation_verification: "Bus Reservation Check",
  agreement_investigation: "Contract & Riders",
  price_investigation: "Cost & Quotes",
  approval_investigation: "Approvals & Policy",
  followup_investigation: "Email Follow-up",
  ownership_investigation: "Ownership & Handoff",
  timeline_investigation: "Timeline Comparison",
  evidence_retrieval: "Supporting Evidence",
  next_action: "Recommended Next Step",
  duplicate_replay: "Duplicate Protection",
  access_denied: "Access Restricted",
};

function renderFormattedText(text: string): React.ReactNode {
  const lines = text.split("\n");
  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-ink">
      {lines.map((line, idx) => {
        if (!line.trim()) return <div key={idx} className="h-1" />;
        const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
        return (
          <p key={idx} className="tabular-nums">
            {parts.map((part, pIdx) => {
              if (part.startsWith("**") && part.endsWith("**")) {
                return (
                  <strong key={pIdx} className="font-semibold text-ink">
                    {part.slice(2, -2)}
                  </strong>
                );
              }
              if (part.startsWith("`") && part.endsWith("`")) {
                return (
                  <code
                    key={pIdx}
                    className="rounded bg-gray-100 px-1.5 py-0.5 font-mono text-xs text-ink"
                  >
                    {part.slice(1, -1)}
                  </code>
                );
              }
              return <React.Fragment key={pIdx}>{part}</React.Fragment>;
            })}
          </p>
        );
      })}
    </div>
  );
}

function EvidenceCard({ item }: { item: AssistantEvidenceItem }) {
  const [expanded, setExpanded] = useState(false);
  const labelTitle = item.sender || item.evidence_type;
  const plainReason = PLAIN_REASON_LABELS[item.reason_code] ?? item.reason_code;
  const cls = item.classification ?? (item.supports_conclusion ? "accepted" : "rejected");
  const clsLabel = cls === "accepted" ? "Accepted" : cls === "rejected" ? "Rejected" : "Contextual";
  const clsTone = cls === "accepted" ? "success" : cls === "rejected" ? "critical" : "warning";

  return (
    <div className="rounded-lg border border-border bg-canvas text-xs">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition hover:bg-gray-100/70"
      >
        <div className="flex min-w-0 flex-1 items-center gap-2">
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-muted" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted" />
          )}
          <StatusBadge tone={clsTone}>{clsLabel}</StatusBadge>
          <StatusBadge tone="neutral">{item.evidence_type}</StatusBadge>
          {item.decision_group && (
            <span className="hidden rounded bg-gray-200/70 px-1.5 py-0.5 text-[10px] font-medium uppercase text-muted sm:inline">
              {item.decision_group}
            </span>
          )}
          <span className="max-w-[180px] shrink-0 truncate font-semibold text-ink">{labelTitle}</span>
          <span className="min-w-0 flex-1 truncate text-muted">{item.excerpt}</span>
        </div>
        <div className="flex shrink-0 items-center gap-2 tabular-nums">
          <StatusBadge tone={cls === "accepted" ? "success" : "neutral"}>
            {plainReason}
          </StatusBadge>
          {item.timestamp && (
            <span className="hidden font-mono text-[11px] text-muted sm:inline">
              {item.timestamp.replace("T", " ")}
            </span>
          )}
        </div>
      </button>

      {expanded && (
        <div className="space-y-1.5 border-t border-border bg-white px-3 py-2.5 text-xs">
          <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
            {item.sender && (
              <div>
                <span className="text-muted">From / Actor: </span>
                <span className="font-medium text-ink">{item.sender}</span>
              </div>
            )}
            {item.recipient && (
              <div>
                <span className="text-muted">To / Target: </span>
                <span className="font-medium text-ink">{item.recipient}</span>
              </div>
            )}
          </div>
          <div>
            <span className="text-muted">Message / Summary: </span>
            <span className="text-ink">{item.excerpt}</span>
          </div>
          <div>
            <span className="text-muted">
              {cls === "accepted"
                ? "Why accepted: "
                : cls === "contextual"
                ? "Context note: "
                : "Why rejected: "}
            </span>
            <span className="text-ink">{item.explanation}</span>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-muted">
            <span>
              Audit ref: <code className="font-mono">{item.record_id}</code> ({item.reason_code})
            </span>
            <Link
              to={`/evidence?record_id=${encodeURIComponent(item.record_id)}`}
              className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
            >
              Open in Evidence Explorer
              <ExternalLink className="h-3 w-3" />
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}

function InlineAssistantVisual({
  intent,
  dash,
  questionId,
}: {
  intent: string;
  dash: DashboardResponse | undefined;
  questionId: string;
}) {
  const followupQuery = useQuery({
    queryKey: ["followups", questionId],
    queryFn: () => api.followups(questionId),
    enabled: Boolean(questionId) && (intent === "ownership_investigation" || intent === "followup_investigation"),
  });

  if (!dash || !dash.granted) return null;

  if (intent === "price_investigation") {
    return (
      <div className="rounded-lg border border-border bg-canvas p-3.5">
        <div className="mb-1 text-xs font-semibold text-ink">
          Visual Cost Comparison (Original vs Current vs Proposed)
        </div>
        <PlainCostChart data={dash.price_chart} height={180} />
      </div>
    );
  }

  if (intent === "approval_investigation") {
    return <TwoTrackProgressDiagram dash={dash} />;
  }

  if (intent === "ownership_investigation" || intent === "followup_investigation") {
    const fu = followupQuery.data;
    if (!fu || !fu.granted) return null;
    return (
      <div className="space-y-3">
        <OwnershipHandoffDiagram
          originalOwnerName={fu.original_owner?.name ?? "Original Buyer"}
          currentOwnerName={fu.current_owner?.name ?? "Current Owner"}
          acceptedHandoffTo={fu.accepted_handoff?.to_name ?? null}
          proposedCount={fu.proposed_handoffs.length}
          desk={fu.booking_desk ?? dash.decisions.agreement?.desk ?? ""}
          hasReceipt={Boolean(fu.followup?.receipt)}
        />
        {fu.email_timeline.length > 0 && (
          <div className="rounded-xl border border-border bg-white p-3.5 shadow-sm">
            <div className="mb-1 text-xs font-semibold text-ink">
              Email Delivery Outcome Breakdown
            </div>
            <EmailOutcomeChart emails={fu.email_timeline} />
          </div>
        )}
      </div>
    );
  }

  if (intent === "reservation_verification" || intent === "next_action" || intent === "bus_booking_quantity") {
    return <ProcurementFlowDiagram dash={dash} compact />;
  }

  return null;
}

export function AssistantPage({
  questionId,
  datasetSize,
  onSelectQuestion,
}: {
  questionId: string;
  datasetSize: "1000" | "10000";
  onSelectQuestion?: (qid: string) => void;
}) {
  const qc = useQueryClient();
  const [conversationId, setConversationId] = useState<string>("session-001");
  const [input, setInput] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [expandedEvidenceTurns, setExpandedEvidenceTurns] = useState<Record<string, boolean>>({});
  const [confirmClear, setConfirmClear] = useState(false);
  const [lastFailedMessage, setLastFailedMessage] = useState<string | null>(null);

  const [streamingTurnId, setStreamingTurnId] = useState<string | null>(null);
  const [revealedChars, setRevealedChars] = useState<number>(0);
  const streamTimerRef = useRef<number | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const summarySectionRef = useRef<HTMLElement | null>(null);

  const historyQuery = useQuery({
    queryKey: ["assistant-history", conversationId],
    queryFn: () => api.assistantConversation(conversationId),
    retry: 1,
  });

  const conversationsQuery = useQuery({
    queryKey: ["assistant-conversations"],
    queryFn: api.assistantConversations,
    retry: 1,
  });

  const dashContextQuery = useQuery({
    queryKey: ["dashboard", questionId],
    queryFn: () => api.dashboard(questionId),
    enabled: Boolean(questionId),
    retry: 1,
  });

  const chatMutation = useMutation({
    mutationFn: (msg: string) =>
      api.assistantChat({
        message: msg,
        conversation_id: conversationId,
        question_id: questionId,
        dataset: datasetSize,
      }),
    onSuccess: async () => {
      setLastFailedMessage(null);
      await qc.invalidateQueries({ queryKey: ["assistant-history", conversationId] });
      await qc.invalidateQueries({ queryKey: ["assistant-conversations"] });
      const detail = await api.assistantConversation(conversationId);
      const lastTurn = detail.turns[detail.turns.length - 1];
      if (lastTurn && lastTurn.role === "assistant") {
        setStreamingTurnId(lastTurn.id);
        setRevealedChars(60);
      }
    },
    onError: (_err, msg) => {
      setLastFailedMessage(msg);
    },
  });

  const clearMutation = useMutation({
    mutationFn: () => api.assistantClearConversation(conversationId),
    onSuccess: async () => {
      setConfirmClear(false);
      setStreamingTurnId(null);
      await qc.invalidateQueries({ queryKey: ["assistant-history", conversationId] });
      await qc.invalidateQueries({ queryKey: ["assistant-conversations"] });
    },
  });

  const turns: AssistantTurnRecord[] = historyQuery.data?.turns ?? [];

  useEffect(() => {
    if (!streamingTurnId) return;
    const targetTurn = turns.find((t) => t.id === streamingTurnId);
    if (!targetTurn) return;
    const totalLen = targetTurn.message.length;
    if (revealedChars >= totalLen) {
      setStreamingTurnId(null);
      return;
    }
    streamTimerRef.current = window.setTimeout(() => {
      setRevealedChars((c) => Math.min(totalLen, c + 48));
    }, 16);
    return () => {
      if (streamTimerRef.current !== null) window.clearTimeout(streamTimerRef.current);
    };
  }, [streamingTurnId, revealedChars, turns]);

  useEffect(() => {
    if (turns.length === 0 && !chatMutation.isPending) return;
    chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [turns.length, chatMutation.isPending]);

  const stopStreaming = () => {
    if (streamTimerRef.current !== null) window.clearTimeout(streamTimerRef.current);
    setStreamingTurnId(null);
  };

  const handleSend = (text?: string) => {
    const trimmed = (text ?? input).trim();
    if (!trimmed || chatMutation.isPending || !questionId) return;
    if (!text) setInput("");
    chatMutation.mutate(trimmed);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleNewConversation = () => {
    stopStreaming();
    const nextId = `session-${Date.now().toString(36)}`;
    setConversationId(nextId);
    setConfirmClear(false);
    setLastFailedMessage(null);
  };

  const handleCopy = async (id: string, text: string) => {
    await navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1800);
  };

  const scrollToSummary = () => {
    summarySectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const latestAssistantResp =
    [...turns].reverse().find((t) => t.role === "assistant" && t.response)?.response ?? null;

  const snapshotTimeLabel = dashContextQuery.data?.question.at_ist
    ? dashContextQuery.data.question.at_ist.replace("T", " ")
    : "—";
  const viewerDisplay = dashContextQuery.data?.question.viewer_name ?? "Viewer";
  const viewerFirst = viewerDisplay.split(" ")[0] || "there";
  const taskDisplay = dashContextQuery.data?.title ?? "Transport Renewal";
  const dash = dashContextQuery.data;
  const dynamicSuggestions = getInitialSuggestions(dash?.booking_summary?.required_buses, viewerFirst);
  const activeFollowups = latestAssistantResp?.follow_up_suggestions ?? dynamicSuggestions;
  const dynamicGreeting = `Good afternoon, ${viewerFirst}. I'm your WorkElate Procurement Assistant.

I've reviewed the available procurement records for this transport renewal. Ask me anything about bus quantities, signed contracts, pricing, approvals, email deliveries, or what to do next.`;

  return (
    <div className="space-y-6 pb-6">
      {/* FULL-SCREEN / FULL-WIDTH AI ASSISTANT WORKSPACE */}
      <section className="flex h-[calc(100vh-8rem)] min-h-[520px] w-full flex-col rounded-xl border border-border bg-white shadow-sm">
        {/* Clean Single-Row Assistant Header */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-50 text-accent">
              <Bot className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-sm font-semibold text-ink">WorkElate AI Assistant</h1>
                <StatusBadge tone="info">Evidence-Backed</StatusBadge>
              </div>
              <p className="text-xs text-muted tabular-nums">
                {taskDisplay} · {snapshotTimeLabel} ({viewerDisplay})
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {(conversationsQuery.data?.length ?? 0) > 0 && (
              <select
                aria-label="Conversation History"
                value={conversationId}
                onChange={(e) => {
                  stopStreaming();
                  setConversationId(e.target.value);
                }}
                className="max-w-[200px] rounded-md border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink focus:outline-none"
              >
                {!conversationsQuery.data?.some((c) => c.conversation_id === conversationId) && (
                  <option value={conversationId}>Current Chat</option>
                )}
                {conversationsQuery.data?.map((c) => (
                  <option key={c.conversation_id} value={c.conversation_id}>
                    {c.title} ({c.turn_count})
                  </option>
                ))}
              </select>
            )}

            <button
              type="button"
              onClick={handleNewConversation}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-2.5 py-1.5 font-medium text-ink transition hover:bg-gray-50"
            >
              <MessageSquarePlus className="h-3.5 w-3.5 text-accent" />
              New Chat
            </button>

            {turns.length > 0 &&
              (confirmClear ? (
                <div className="flex items-center gap-1.5 rounded-md border border-red-200 bg-red-50 px-2.5 py-1">
                  <span className="text-red-800">Clear?</span>
                  <button
                    type="button"
                    onClick={() => clearMutation.mutate()}
                    className="font-semibold text-critical hover:underline"
                  >
                    Yes
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmClear(false)}
                    className="text-muted hover:underline"
                  >
                    No
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setConfirmClear(true)}
                  className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-2.5 py-1.5 text-muted transition hover:bg-gray-50 hover:text-critical"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear
                </button>
              ))}

            <button
              type="button"
              onClick={scrollToSummary}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2.5 py-1.5 font-medium text-ink transition hover:border-accent hover:text-accent"
            >
              <ArrowDown className="h-3.5 w-3.5 text-accent" />
              At-a-Glance Summary
            </button>
          </div>
        </div>

        {/* Full-Width Spacious Chat Thread */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {/* Initial Greeting */}
          <div className="mx-auto flex max-w-5xl items-start gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-sidebar text-white">
              <Bot className="h-4 w-4" />
            </div>
            <div className="flex-1 space-y-3 rounded-xl border border-border bg-canvas p-4">
              {renderFormattedText(dynamicGreeting)}
              {turns.length === 0 && (
                <div className="pt-1">
                  <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-muted">
                    <Sparkles className="h-3.5 w-3.5 text-accent" />
                    Suggested questions
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {dynamicSuggestions.map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => handleSend(s)}
                        className="rounded-lg border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink shadow-sm transition hover:border-accent hover:text-accent"
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Conversation Turns */}
          {turns.map((turn) => {
            if (turn.role === "user") {
              return (
                <div key={turn.id} className="mx-auto flex max-w-5xl justify-end gap-3">
                  <div className="max-w-3xl rounded-xl bg-accent px-4 py-2.5 text-sm text-white shadow-sm">
                    <div className="whitespace-pre-wrap">{turn.message}</div>
                    <div className="mt-1 text-right text-[10px] text-blue-100 tabular-nums">
                      {turn.created_at_ist.replace("T", " ")} · {viewerDisplay}
                    </div>
                  </div>
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gray-200 text-ink">
                    <User className="h-4 w-4" />
                  </div>
                </div>
              );
            }

            const resp = turn.response;
            const isStreamingThis = turn.id === streamingTurnId;
            const displayText = isStreamingThis
              ? turn.message.slice(0, revealedChars)
              : turn.message;
            const showEvidence = Boolean(expandedEvidenceTurns[turn.id]);

            return (
              <div key={turn.id} className="mx-auto flex max-w-5xl items-start gap-3">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-sidebar text-white">
                  <Bot className="h-4 w-4" />
                </div>
                <div className="min-w-0 flex-1 space-y-3 rounded-xl border border-border bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 pb-2">
                    <div className="flex flex-wrap items-center gap-2">
                      {resp && (
                        <>
                          <StatusBadge
                            tone={
                              resp.status === "confirmed"
                                ? "success"
                                : resp.status === "pending"
                                ? "warning"
                                : "critical"
                            }
                          >
                            {resp.status === "confirmed"
                              ? "Buses Reserved"
                              : resp.status === "pending"
                              ? "Reservation Pending"
                              : resp.status === "access_denied"
                              ? "Access Restricted"
                              : "Buses Not Reserved"}
                          </StatusBadge>
                          <StatusBadge tone="neutral">
                            {INTENT_LABELS[resp.intent] ?? resp.intent}
                          </StatusBadge>
                          {resp.recommended_action && (
                            <StatusBadge tone="info">
                              Next: {PLAIN_ACTION_LABELS[resp.recommended_action] ?? resp.recommended_action}
                            </StatusBadge>
                          )}
                        </>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      {isStreamingThis && (
                        <button
                          type="button"
                          onClick={stopStreaming}
                          className="inline-flex items-center gap-1 rounded border border-border px-2 py-0.5 text-[11px] font-medium text-critical hover:bg-red-50"
                        >
                          <Square className="h-2.5 w-2.5 fill-current" />
                          Stop
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleCopy(turn.id, turn.message)}
                        className="inline-flex items-center gap-1 rounded border border-border px-2 py-0.5 text-[11px] text-muted hover:text-ink"
                      >
                        {copiedId === turn.id ? (
                          <Check className="h-3 w-3 text-success" />
                        ) : (
                          <Copy className="h-3 w-3" />
                        )}
                        {copiedId === turn.id ? "Copied" : "Copy"}
                      </button>
                    </div>
                  </div>

                  {/* Plain-English Response */}
                  {renderFormattedText(displayText)}

                  {/* Structured Bus Booking Quantity KPI strip */}
                  {resp?.granted && resp.booking_summary && resp.intent === "bus_booking_quantity" && (
                    <div className="grid grid-cols-2 gap-3 rounded-lg border border-border bg-canvas p-3.5 text-xs sm:grid-cols-4 tabular-nums">
                      <div>
                        <div className="text-[11px] text-muted">Required Buses</div>
                        <div className="mt-0.5 text-base font-semibold text-ink">
                          {resp.booking_summary.required_buses ?? "Unknown"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-muted">Confirmed Buses</div>
                        <div className="mt-0.5 text-base font-semibold text-success">
                          {resp.booking_summary.confirmed_buses ?? "Unknown"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-muted">Pending Buses</div>
                        <div className="mt-0.5 text-base font-semibold text-critical">
                          {resp.booking_summary.pending_buses ?? "Unknown"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-muted">Booking Status</div>
                        <div className="mt-0.5 text-xs font-semibold text-ink">
                          {resp.booking_summary.booking_status_label}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Inline Visual Diagram / Chart */}
                  {resp && resp.granted && (
                    <InlineAssistantVisual
                      intent={resp.intent}
                      dash={dash}
                      questionId={resp.question_id}
                    />
                  )}

                  {/* Inline Supplier Draft */}
                  {resp?.supplier_draft && (
                    <div className="rounded-lg border border-blue-200 bg-blue-50/40 p-3 text-xs">
                      <div className="flex items-center justify-between font-semibold text-blue-900">
                        <span>Ready-to-Review Email Draft (To: {resp.supplier_draft.to})</span>
                        <span className="font-normal text-blue-700">Capacity only · Not sent</span>
                      </div>
                      <pre className="mt-1.5 whitespace-pre-wrap font-mono text-[11px] text-ink">
                        {resp.supplier_draft.body}
                      </pre>
                    </div>
                  )}

                  {/* Clarification Selector (when user references multiple or alternate tasks) */}
                  {resp?.clarification_needed && resp.clarification_options && resp.clarification_options.length > 0 && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-3 text-xs">
                      <div className="mb-2 font-semibold text-amber-900">
                        Select a task snapshot to investigate:
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {resp.clarification_options.map((opt) => (
                          <button
                            key={opt.question_id}
                            type="button"
                            onClick={() => onSelectQuestion?.(opt.question_id)}
                            className="rounded-md border border-amber-300 bg-white px-2.5 py-1.5 text-left font-medium text-ink transition hover:border-accent hover:text-accent"
                          >
                            {opt.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Collapsible Supporting Evidence */}
                  {resp && resp.evidence.length > 0 && (
                    <div className="pt-1">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedEvidenceTurns((prev) => ({
                            ...prev,
                            [turn.id]: !prev[turn.id],
                          }))
                        }
                        className="inline-flex items-center gap-1.5 rounded-md border border-border bg-canvas px-3 py-1.5 text-xs font-medium text-ink transition hover:bg-gray-100"
                      >
                        <FileSearch className="h-3.5 w-3.5 text-accent" />
                        {showEvidence ? "Hide" : "Inspect"} Source Evidence ({resp.evidence.length} records)
                        {showEvidence ? (
                          <ChevronDown className="h-3.5 w-3.5 text-muted" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 text-muted" />
                        )}
                      </button>
                      {showEvidence && (
                        <div className="mt-2 space-y-1.5">
                          {resp.evidence.map((ev) => (
                            <EvidenceCard
                              key={`${turn.id}-${ev.evidence_type}-${ev.record_id}`}
                              item={ev}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {resp && !resp.granted && (
                    <div className="flex items-center gap-2 rounded border border-red-200 bg-red-50 p-2.5 text-xs text-red-800">
                      <ShieldAlert className="h-4 w-4 shrink-0" />
                      <span>Access gate enforced: no room records disclosed.</span>
                    </div>
                  )}
                </div>
              </div>
            );
          })}

          {chatMutation.isPending && (
            <div className="mx-auto flex max-w-5xl items-start gap-3">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-sidebar text-white">
                <Bot className="h-4 w-4" />
              </div>
              <div className="flex items-center gap-2 rounded-xl border border-border bg-canvas px-4 py-3 text-xs text-muted">
                <RefreshCw className="h-3.5 w-3.5 animate-spin text-accent" />
                <span>Checking verified contract, email, and approval records...</span>
              </div>
            </div>
          )}

          {chatMutation.isError && (
            <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
              <span>Failed to reach assistant: {chatMutation.error.message}</span>
              {lastFailedMessage && (
                <button
                  type="button"
                  onClick={() => handleSend(lastFailedMessage)}
                  className="inline-flex items-center gap-1 rounded border border-red-300 bg-white px-2.5 py-1 font-medium hover:bg-red-100"
                >
                  <RefreshCw className="h-3 w-3" />
                  Retry
                </button>
              )}
            </div>
          )}

          <div ref={chatEndRef} />
        </div>

        {/* Clean Bottom Composer */}
        <div className="shrink-0 border-t border-border bg-canvas px-6 py-3.5">
          <div className="mx-auto max-w-5xl">
            {turns.length > 0 && (
              <div className="mb-2.5 flex flex-wrap gap-1.5">
                {activeFollowups.map((sug) => (
                  <button
                    key={sug}
                    type="button"
                    disabled={chatMutation.isPending}
                    onClick={() => handleSend(sug)}
                    className="rounded-full border border-border bg-white px-3 py-1 text-xs text-ink transition hover:border-accent hover:text-accent disabled:opacity-50"
                  >
                    {sug}
                  </button>
                ))}
              </div>
            )}

            <div className="flex items-end gap-2.5">
              <textarea
                id="assistant-question-input"
                rows={2}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Ask a procurement question about bus quantities, contracts, pricing, approvals, or next steps..."
                className="flex-1 resize-none rounded-lg border-2 border-gray-300 bg-white px-3.5 py-2 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none"
              />
              <button
                type="button"
                disabled={!input.trim() || chatMutation.isPending || !questionId}
                onClick={() => handleSend()}
                className="inline-flex h-11 shrink-0 items-center gap-1.5 rounded-lg bg-accent px-5 text-sm font-medium text-white shadow-sm transition hover:bg-blue-700 disabled:opacity-50"
              >
                <Send className="h-4 w-4" />
                Send
              </button>
            </div>
            <div className="mt-1 text-[11px] text-muted">
              Press <kbd className="rounded border border-border bg-white px-1">Enter</kbd> to send ·{" "}
              <kbd className="rounded border border-border bg-white px-1">Shift + Enter</kbd> for a new line ·
              Grounded in {snapshotTimeLabel} snapshot for {viewerDisplay}.
            </div>
          </div>
        </div>
      </section>

      {/* AT-A-GLANCE VISUAL SUMMARY (Displayed cleanly AFTER the full-screen Assistant) */}
      <section ref={summarySectionRef} className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wider text-muted">
              At-a-Glance Visual Summary
            </h2>
            <p className="text-xs text-muted">
              Live visual snapshot for {taskDisplay} ({snapshotTimeLabel})
            </p>
          </div>
          {dash?.granted && dash.booking_summary && (
            <StatusBadge tone={dash.reservation.tone}>
              {dash.booking_summary.confirmed_buses ?? "?"} / {dash.booking_summary.required_buses ?? "?"} Buses Confirmed
            </StatusBadge>
          )}
        </div>

        {dash && dash.granted ? (
          <>
            <ProcurementFlowDiagram dash={dash} />

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              {/* Key Status Card */}
              <div className="rounded-xl border border-border bg-white p-4 shadow-sm lg:col-span-4">
                <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">
                  Decision Snapshot
                </h3>
                <dl className="space-y-2.5 text-xs tabular-nums">
                  <div className="flex items-center justify-between">
                    <dt className="text-muted">Buses Booked?</dt>
                    <dd>
                      <StatusBadge tone={dash.reservation.tone}>
                        {dash.reservation.tone === "success" ? "Yes · Confirmed" : "No · Not Reserved"}
                      </StatusBadge>
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-muted">Required / Confirmed / Pending</dt>
                    <dd className="font-semibold text-ink">
                      {dash.booking_summary?.required_buses ?? "?"} /{" "}
                      {dash.booking_summary?.confirmed_buses ?? "?"} /{" "}
                      {dash.booking_summary?.pending_buses ?? "?"}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-muted">Responsible Owner</dt>
                    <dd className="font-semibold text-ink">{dash.owner_staff?.name ?? "—"}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-muted">Price Cleared?</dt>
                    <dd className="font-semibold text-ink">
                      {dash.decisions.approval?.cleared ? "Yes" : "No (VP Hold)"}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-muted">Next Step</dt>
                    <dd className="font-semibold text-accent">
                      {PLAIN_ACTION_LABELS[dash.decisions.next?.action ?? ""] ??
                        dash.decisions.next?.action ??
                        "—"}
                    </dd>
                  </div>
                </dl>
              </div>

              {/* Cost Comparison Chart */}
              <div className="rounded-xl border border-border bg-white p-4 shadow-sm lg:col-span-5">
                <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">
                  Cost Comparison ({formatLakhs(dash.decisions.agreement?.current)} →{" "}
                  {formatLakhs(dash.decisions.price?.annual)})
                </div>
                <p className="mb-2 text-[11px] text-muted">
                  Blue = annual recurring · Amber = one-time setup
                </p>
                <PlainCostChart data={dash.price_chart} height={175} />
              </div>

              {/* Verified Records Scope */}
              <div className="rounded-xl border border-border bg-white p-4 shadow-sm lg:col-span-3">
                <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">
                  Verified Records Reviewed
                </h3>
                <div className="space-y-2.5">
                  {Object.entries(dash.evidence_counts).map(([k, v]) => {
                    const pct = Math.min(100, Math.max(8, Math.round((v / 25) * 100)));
                    return (
                      <div key={k} className="space-y-0.5 tabular-nums">
                        <div className="flex justify-between text-xs">
                          <span className="capitalize text-muted">{k}</span>
                          <span className="font-semibold text-ink">{v}</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-gray-100">
                          <div className="h-full rounded-full bg-accent/80" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="rounded-xl border border-border bg-white p-4 text-xs text-muted shadow-sm">
            No room evidence available for this snapshot or viewer.
          </div>
        )}
      </section>
    </div>
  );
}
