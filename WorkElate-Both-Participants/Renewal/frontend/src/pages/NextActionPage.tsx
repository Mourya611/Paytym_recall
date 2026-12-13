import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bell, Check, Copy, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import {
  AccessDeniedState,
  ErrorState,
  LoadingState,
  Panel,
  StatusBadge,
} from "../components/UiPrimitives";

export function NextActionPage({ questionId }: { questionId: string }) {
  const [copied, setCopied] = useState(false);

  const query = useQuery({
    queryKey: ["next-action", questionId],
    queryFn: () => api.nextAction(questionId),
    enabled: Boolean(questionId),
    retry: 2,
  });

  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!query.data) return null;

  const data = query.data;
  if (!data.granted || !data.next) {
    return <AccessDeniedState questionId={questionId} reason={data.deny_reason} />;
  }

  const nx = data.next;

  const handleCopy = async () => {
    if (!data.supplier_draft) return;
    await navigator.clipboard.writeText(
      `To: ${data.supplier_draft.to}\nSubject: ${data.supplier_draft.subject}\n\n${data.supplier_draft.body}`
    );
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-ink">Next Action &amp; Simulated Execution Drafts</h1>
          <p className="text-sm text-muted">
            Priority-ordered action with internal reminder simulation and privacy-safe supplier draft.
          </p>
        </div>
        <StatusBadge tone="info">
          <ShieldCheck className="h-3.5 w-3.5" />
          {data.simulated_notice}
        </StatusBadge>
      </div>

      {/* Recommended Action Summary */}
      <Panel
        title="Recommended Action"
        subtitle={data.priority_reason}
        action={
          <StatusBadge
            tone={
              nx.action === "closed"
                ? "success"
                : nx.action === "escalate" || nx.action === "pause_contact"
                ? "critical"
                : "warning"
            }
          >
            {nx.action}
          </StatusBadge>
        }
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3 text-xs">
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-muted">Responsible Person</div>
            <div className="mt-1 font-semibold text-ink">
              {data.responsible_person
                ? `${data.responsible_person.name} (${data.responsible_person.role})`
                : "—"}
            </div>
            <div className="font-mono text-[11px] text-muted">{data.responsible_person?.email}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3 tabular-nums">
            <div className="text-muted">Cut-off Deadline</div>
            <div className="mt-1 font-semibold text-ink">{data.deadline_ist ?? "—"}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-muted">Supporting Evidence</div>
            <ul className="mt-1 space-y-0.5 text-[11px] text-ink">
              {(data.supporting_evidence_labels.length > 0
                ? data.supporting_evidence_labels
                : data.supporting_evidence
              ).map((lbl, idx) => (
                <li key={idx}>• {lbl}</li>
              ))}
            </ul>
          </div>
        </div>

        {data.priority_checks && data.priority_checks.length > 0 && (
          <div className="mt-4 border-t border-border/70 pt-4">
            <div className="mb-2 text-xs font-semibold text-ink">
              Priority Order Evaluation (All 5 Rules Considered)
            </div>
            <div className="space-y-1.5 text-xs">
              {data.priority_checks.map((rule) => (
                <div
                  key={rule.priority}
                  className={`flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 ${
                    rule.matched
                      ? "border-blue-300 bg-blue-50/60"
                      : "border-border bg-canvas text-muted"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] font-semibold">P{rule.priority}</span>
                    <StatusBadge tone={rule.matched ? "info" : "neutral"}>{rule.action}</StatusBadge>
                    <span className={rule.matched ? "font-semibold text-ink" : "text-ink"}>
                      {rule.label}
                    </span>
                  </div>
                  <span className="text-[11px]">{rule.reason}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </Panel>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Internal Reminder Preview */}
        <Panel
          title="Internal Reminder Simulation"
          subtitle="One visible reminder per (org, task) — replaying never duplicates"
          action={
            <StatusBadge tone="neutral">
              <Bell className="h-3 w-3" /> Proposal: {nx.reminder}
            </StatusBadge>
          }
        >
          {data.reminder_preview ? (
            <dl className="space-y-2.5 text-xs tabular-nums">
              <div className="flex justify-between border-b border-border/60 pb-2">
                <dt className="text-muted">Reminder Owner</dt>
                <dd className="font-medium text-ink">
                  {data.reminder_preview.owner_name}
                </dd>
              </div>
              <div className="flex justify-between border-b border-border/60 pb-2">
                <dt className="text-muted">Ring Timestamp</dt>
                <dd className="font-mono font-semibold text-ink">
                  {data.reminder_preview.ring_ist ?? "None (cancelled / closed)"}
                </dd>
              </div>
              <div className="flex justify-between border-b border-border/60 pb-2">
                <dt className="text-muted">Source Ledger ID</dt>
                <dd className="font-mono text-ink">{data.reminder_preview.ledger_id ?? "None"}</dd>
              </div>
              <div className="flex justify-between border-b border-border/60 pb-2">
                <dt className="text-muted">Simulated Ledger Status</dt>
                <dd>
                  <StatusBadge tone={data.reminder_preview.simulated_status === "open" ? "warning" : "neutral"}>
                    {data.reminder_preview.simulated_status}
                  </StatusBadge>
                </dd>
              </div>
              <div className="flex justify-between border-b border-border/60 pb-2">
                <dt className="text-muted">Duplicate Detection</dt>
                <dd className="font-medium text-success">Protected (1 entry per org/task)</dd>
              </div>
              <div className="rounded-md border border-border bg-canvas p-3 text-ink">
                {data.reminder_preview.content}
              </div>
            </dl>
          ) : (
            <p className="text-xs text-muted">No reminder preview available.</p>
          )}
        </Panel>

        {/* Supplier Draft Preview */}
        <Panel
          title="Capacity-Only Supplier Draft (Human Review)"
          subtitle="Strictly excludes internal prices, policy limits, approvals, and private notes"
          action={
            data.supplier_draft ? (
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1.5 rounded-md border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-gray-50"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy Draft"}
              </button>
            ) : null
          }
        >
          {data.supplier_draft ? (
            <div className="space-y-3 text-xs">
              <div className="rounded-md border border-border bg-canvas p-3">
                <div>
                  <span className="text-muted">To: </span>
                  <code className="font-mono font-semibold text-ink">{data.supplier_draft.to}</code>
                </div>
                <div className="mt-1">
                  <span className="text-muted">Subject: </span>
                  <span className="font-medium text-ink">{data.supplier_draft.subject}</span>
                </div>
              </div>
              <pre className="whitespace-pre-wrap rounded-md border border-blue-200 bg-blue-50/40 p-3.5 font-mono text-xs leading-relaxed text-ink">
                {data.supplier_draft.body}
              </pre>
              <p className="text-[11px] text-muted">
                Simulated draft only. Sending emails, signing contracts, or committing spend requires explicit human execution outside WorkElate.
              </p>
            </div>
          ) : (
            <div className="rounded-md border border-border bg-canvas p-4 text-xs text-muted">
              <strong className="text-ink">No supplier draft generated:</strong> {data.draft_suppressed_reason}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
