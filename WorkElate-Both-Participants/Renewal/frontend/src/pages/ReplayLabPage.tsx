import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, CopyCheck, ExternalLink, RotateCcw } from "lucide-react";
import { api } from "../api/client";
import type { ReplayDuplicateResponse, ReplayEvaluateResponse } from "../api/types";
import {
  ErrorState,
  LoadingState,
  Panel,
  StatusBadge,
  formatINR,
} from "../components/UiPrimitives";

export function ReplayLabPage({
  questionId,
  taskId,
  onSelectQuestion,
}: {
  questionId: string;
  taskId: string;
  onSelectQuestion: (qid: string) => void;
}) {
  const qc = useQueryClient();
  const [previousQuestionId, setPreviousQuestionId] = useState<string | null>(null);
  const [evalResult, setEvalResult] = useState<ReplayEvaluateResponse | null>(null);
  const [dupResult, setDupResult] = useState<ReplayDuplicateResponse | null>(null);

  const taskQuery = useQuery({
    queryKey: ["replay-task", taskId],
    queryFn: () => api.replayTask(taskId),
    enabled: Boolean(taskId),
    retry: 2,
  });

  const evalMutation = useMutation({
    mutationFn: ({ qid, prevQid }: { qid: string; prevQid: string | null }) =>
      api.replayEvaluate(qid, prevQid),
    onSuccess: (res) => {
      setEvalResult(res);
      onSelectQuestion(res.question_id);
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const dupMutation = useMutation({
    mutationFn: (qid: string) => api.replayDuplicate(qid),
    onSuccess: (res) => {
      setDupResult(res);
      qc.invalidateQueries({ queryKey: ["health"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const resetMutation = useMutation({
    mutationFn: api.replayReset,
    onSuccess: async (info) => {
      setEvalResult(null);
      setDupResult(null);
      setPreviousQuestionId(null);
      await qc.invalidateQueries();
      if (info.default_question_id) {
        onSelectQuestion(info.default_question_id);
      }
    },
  });

  if (taskQuery.isLoading) return <LoadingState label="Loading chronological replay checkpoints..." />;
  if (taskQuery.isError) return <ErrorState message={taskQuery.error.message} onRetry={() => taskQuery.refetch()} />;
  if (!taskQuery.data) return null;

  const checkpoints = taskQuery.data.checkpoints;
  const currentIdx = Math.max(
    0,
    checkpoints.findIndex((c) => c.question_id === questionId)
  );
  const activeCp = checkpoints[currentIdx];

  const jumpTo = (targetQid: string) => {
    const prev = activeCp?.question_id ?? questionId;
    setPreviousQuestionId(prev !== targetQid ? prev : previousQuestionId);
    evalMutation.mutate({ qid: targetQid, prevQid: prev !== targetQid ? prev : null });
  };

  const dash = evalResult?.dashboard;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-ink">Interactive Replay Lab</h1>
          <p className="text-sm text-muted">
            Step through actual <code className="font-mono">questions.jsonl</code> timestamps for task{" "}
            <code className="font-mono">{taskId}</code> without mutating source data.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={currentIdx <= 0 || evalMutation.isPending}
            onClick={() => jumpTo(checkpoints[currentIdx - 1].question_id)}
            className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink hover:bg-gray-50 disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            Previous
          </button>
          <button
            type="button"
            disabled={currentIdx >= checkpoints.length - 1 || evalMutation.isPending}
            onClick={() => jumpTo(checkpoints[currentIdx + 1].question_id)}
            className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-40"
          >
            Next Checkpoint
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={dupMutation.isPending || !activeCp}
            onClick={() => activeCp && dupMutation.mutate(activeCp.question_id)}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink hover:bg-gray-50"
          >
            <CopyCheck className="h-3.5 w-3.5 text-accent" />
            Replay Same Event Twice
          </button>
          <button
            type="button"
            disabled={resetMutation.isPending}
            onClick={() => resetMutation.mutate()}
            className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-3 py-1.5 text-xs font-medium text-muted hover:bg-gray-50 hover:text-ink"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
        </div>
      </div>

      {/* Checkpoint Timeline Strip */}
      <Panel title="Task Timestamp Checkpoints" subtitle={taskQuery.data.task_title}>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          {checkpoints.map((cp) => {
            const isActive = cp.question_id === (activeCp?.question_id ?? questionId);
            return (
              <button
                key={cp.question_id}
                type="button"
                onClick={() => jumpTo(cp.question_id)}
                className={`rounded-md border p-3 text-left text-xs transition tabular-nums ${
                  isActive
                    ? "border-accent bg-blue-50/70 ring-1 ring-accent"
                    : "border-border bg-canvas hover:bg-white"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono font-semibold text-ink">{cp.at_ist.slice(11, 16)} IST</span>
                  <StatusBadge
                    tone={
                      cp.action === "closed"
                        ? "success"
                        : cp.action === "escalate" || cp.action === "pause_contact"
                        ? "critical"
                        : "warning"
                    }
                  >
                    {cp.action ?? "denied"}
                  </StatusBadge>
                </div>
                <div className="mt-1.5 font-medium text-ink">{cp.reservation_status}</div>
                <div className="mt-0.5 text-muted">
                  Owner: <span className="font-medium text-ink">{cp.owner_name ?? "—"}</span>
                </div>
                <div className="text-muted">State: {cp.followup_state ?? "—"}</div>
              </button>
            );
          })}
        </div>
      </Panel>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* What changed since previous snapshot */}
        <Panel
          title="What changed since the previous snapshot?"
          subtitle={
            evalResult?.previous_question_id
              ? `Comparing ${evalResult.previous_question_id} → ${evalResult.question_id}`
              : "Select another checkpoint to compute deterministic field diffs"
          }
        >
          {evalResult ? (
            <div className="space-y-3">
              {evalResult.change_reasons && evalResult.change_reasons.length > 0 && (
                <div className="rounded-md border border-blue-200 bg-blue-50/50 p-3 text-xs text-ink">
                  <div className="mb-1 font-semibold">Why the decision state changed:</div>
                  <ul className="space-y-1">
                    {evalResult.change_reasons.map((r, i) => (
                      <li key={i}>• {r}</li>
                    ))}
                  </ul>
                </div>
              )}

              {evalResult.previous_summary && evalResult.current_summary && (
                <div className="grid grid-cols-2 gap-2 text-xs tabular-nums">
                  <div className="rounded border border-border bg-canvas p-2.5">
                    <div className="font-semibold text-muted">Previous Snapshot</div>
                    <div className="mt-1 text-ink">
                      {String(evalResult.previous_summary.reservation ?? "—")} · Action:{" "}
                      <code className="font-mono">{String(evalResult.previous_summary.action ?? "—")}</code>
                    </div>
                    <div className="text-muted">
                      Owner: {String(evalResult.previous_summary.owner ?? "—")} · Reminder:{" "}
                      {String(evalResult.previous_summary.reminder ?? "—")}
                    </div>
                  </div>
                  <div className="rounded border border-blue-200 bg-blue-50/30 p-2.5">
                    <div className="font-semibold text-accent">Updated Snapshot</div>
                    <div className="mt-1 text-ink">
                      {String(evalResult.current_summary.reservation ?? "—")} · Action:{" "}
                      <code className="font-mono">{String(evalResult.current_summary.action ?? "—")}</code>
                    </div>
                    <div className="text-muted">
                      Owner: {String(evalResult.current_summary.owner ?? "—")} · Reminder:{" "}
                      {String(evalResult.current_summary.reminder ?? "—")}
                    </div>
                  </div>
                </div>
              )}

              {evalResult.changes.length === 0 ? (
                <p className="text-xs text-muted">No decision fields changed between these two timestamps.</p>
              ) : (
                <ul className="space-y-1.5 text-xs tabular-nums">
                  {evalResult.changes.map((ch) => (
                    <li key={ch} className="rounded border border-blue-200 bg-blue-50/40 px-3 py-2 font-mono text-ink">
                      {ch}
                    </li>
                  ))}
                </ul>
              )}

              {evalResult.new_evidence && evalResult.new_evidence.length > 0 && (
                <div className="rounded-md border border-border bg-canvas p-3 text-xs">
                  <div className="mb-1.5 font-semibold text-ink">
                    Newly Visible Evidence ({evalResult.new_evidence.length})
                  </div>
                  <ul className="space-y-1">
                    {evalResult.new_evidence.slice(0, 6).map((ev) => (
                      <li key={`${ev.record_type}-${ev.record_id}`} className="flex items-center justify-between gap-2">
                        <span className="truncate text-ink">
                          <span className="font-semibold">{ev.record_type}:</span> {ev.summary}
                        </span>
                        <Link
                          to={`/evidence?record_id=${encodeURIComponent(ev.record_id)}`}
                          className="inline-flex shrink-0 items-center gap-1 font-medium text-accent hover:underline"
                        >
                          Inspect
                          <ExternalLink className="h-3 w-3" />
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {evalResult.reminder_lifecycle && (
                <div className="rounded-md border border-border bg-canvas p-3 text-xs text-ink">
                  <span className="font-semibold">Reminder Lifecycle:</span>{" "}
                  <code className="font-mono">{evalResult.reminder_lifecycle.proposal}</code> ·{" "}
                  {evalResult.reminder_lifecycle.explanation}
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-muted">
              Click <strong>Next Checkpoint</strong> or any timestamp card above to inspect decision diffs.
            </p>
          )}

          {dash && dash.granted && (
            <div className="mt-4 grid grid-cols-2 gap-2 text-xs tabular-nums">
              <div className="rounded border border-border bg-canvas p-2.5">
                <div className="text-muted">Reservation</div>
                <div className="mt-0.5 font-semibold text-ink">{dash.reservation.status_label}</div>
              </div>
              <div className="rounded border border-border bg-canvas p-2.5">
                <div className="text-muted">Proposed Annual</div>
                <div className="mt-0.5 font-semibold text-ink">{formatINR(dash.decisions.price?.annual)}</div>
              </div>
              <div className="rounded border border-border bg-canvas p-2.5">
                <div className="text-muted">Owner / State</div>
                <div className="mt-0.5 font-semibold text-ink">
                  {dash.owner_staff?.name} ({dash.decisions.followup?.state})
                </div>
              </div>
              <div className="rounded border border-border bg-canvas p-2.5">
                <div className="text-muted">Next Action / Reminder</div>
                <div className="mt-0.5 font-semibold text-ink">
                  {dash.decisions.next?.action} / {dash.decisions.next?.reminder}
                </div>
              </div>
            </div>
          )}
        </Panel>

        {/* Duplicate Replay Demonstration */}
        <Panel
          title="Duplicate Event Replay Verification"
          subtitle="Proves idempotent ingestion and zero duplicate reminder creation"
        >
          {dupResult ? (
            <div className="space-y-3 text-xs tabular-nums">
              <div className="rounded-md border border-green-300 bg-green-50/60 p-3 text-green-900">
                {dupResult.message}
              </div>
              <dl className="grid grid-cols-2 gap-2">
                <div className="rounded border border-border bg-canvas p-2.5">
                  <dt className="text-muted">Replayed Record ID</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-ink">{dupResult.replayed_record_id}</dd>
                </div>
                <div className="rounded border border-border bg-canvas p-2.5">
                  <dt className="text-muted">Apply Status (1st / 2nd)</dt>
                  <dd className="mt-0.5 font-semibold text-ink">
                    {dupResult.first_apply_status} / {dupResult.second_apply_status}
                  </dd>
                </div>
                <div className="rounded border border-border bg-canvas p-2.5">
                  <dt className="text-muted">Recomputed / Cache Hits</dt>
                  <dd className="mt-0.5 font-semibold text-ink">
                    {dupResult.recomputed} recomputed · {dupResult.cache_hits} cached
                  </dd>
                </div>
                <div className="rounded border border-border bg-canvas p-2.5">
                  <dt className="text-muted">Reminder Entries for Task</dt>
                  <dd className="mt-0.5 font-semibold text-success">
                    {dupResult.ledger_entries_for_task} (no duplicate created)
                  </dd>
                </div>
              </dl>
            </div>
          ) : (
            <p className="text-xs text-muted">
              Click <strong>Replay Same Event Twice</strong> above to test duplicate ingestion and reminder ledger idempotency against the live backend.
            </p>
          )}
        </Panel>
      </div>
    </div>
  );
}
