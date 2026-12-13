import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import {
  AccessDeniedState,
  ErrorState,
  LoadingState,
  Panel,
  StatusBadge,
} from "../components/UiPrimitives";
import {
  EmailOutcomeChart,
  OwnershipHandoffDiagram,
  PLAIN_REASON_LABELS,
} from "../components/VisualDiagrams";

export function FollowupPage({ questionId }: { questionId: string }) {
  const query = useQuery({
    queryKey: ["followups", questionId],
    queryFn: () => api.followups(questionId),
    enabled: Boolean(questionId),
    retry: 2,
  });

  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!query.data) return null;

  const data = query.data;
  if (!data.granted || !data.followup) {
    return <AccessDeniedState questionId={questionId} reason={data.deny_reason} />;
  }

  const fu = data.followup;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-ink">Follow-up Ownership &amp; Email Delivery Evidence</h1>
        <p className="text-sm text-muted">
          Chat messages like &ldquo;Done&rdquo; or proposed handoffs never reserve capacity. Only a verified delivered email counts.
        </p>
      </div>

      {/* Visual Ownership Flow & Email Outcome Chart */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <OwnershipHandoffDiagram
            originalOwnerName={data.original_owner?.name ?? "Original Buyer"}
            currentOwnerName={data.current_owner?.name ?? fu.owner}
            acceptedHandoffTo={data.accepted_handoff?.to_name ?? null}
            proposedCount={data.proposed_handoffs.length}
            desk={data.booking_desk ?? ""}
            hasReceipt={Boolean(fu.receipt)}
          />
        </div>
        <Panel title="Email Delivery Breakdown" className="lg:col-span-5">
          <EmailOutcomeChart emails={data.email_timeline} />
        </Panel>
      </div>

      {/* Ownership & Receipt Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
        <Panel title="Task Ownership">
          <dl className="space-y-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-muted">Original Owner</dt>
              <dd className="font-medium text-ink">{data.original_owner?.name ?? "—"}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Current Owner</dt>
              <dd className="font-semibold text-ink">{data.current_owner?.name ?? fu.owner}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Promised Due</dt>
              <dd className="font-medium text-ink tabular-nums">{fu.due}</dd>
            </div>
          </dl>
        </Panel>

        <Panel title="Handoff Register">
          <dl className="space-y-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-muted">Accepted Handoff</dt>
              <dd className="font-medium text-ink">
                {data.accepted_handoff ? `${data.accepted_handoff.to_name} (${data.accepted_handoff.at_ist.replace("T", " ")})` : "None"}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Proposed (Ignored)</dt>
              <dd className="text-muted">{data.proposed_handoffs.length} proposal(s)</dd>
            </div>
          </dl>
        </Panel>

        <Panel title="Required Delivery Format">
          <dl className="space-y-2 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Booking Desk</dt>
              <dd className="truncate font-mono font-medium text-ink">{data.booking_desk}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Required Prefix</dt>
              <dd className="font-mono font-semibold text-ink">{data.expected_prefix}</dd>
            </div>
          </dl>
        </Panel>

        <Panel title="Delivery Verdict">
          <dl className="space-y-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-muted">Follow-up State</dt>
              <dd>
                <StatusBadge
                  tone={fu.receipt ? "success" : fu.state === "open" ? "warning" : "critical"}
                >
                  {fu.state}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Confirmed Email</dt>
              <dd className="font-medium text-ink">
                {data.receipt_mail ? `${data.receipt_mail.subject} (${data.receipt_mail.at_ist.replace("T", " ")})` : "None"}
              </dd>
            </div>
          </dl>
        </Panel>
      </div>

      {/* Email Activity Timeline */}
      <Panel
        title="Task-Relevant Email Activity Timeline"
        subtitle="Evaluated across all threads against delivery status, desk address, sender authority at send time, exact prefix, and cut-off"
      >
        <div className="space-y-3">
          {data.email_timeline.map((ml) => (
            <div
              key={ml.id}
              className={`rounded-md border p-4 text-xs ${
                ml.qualifies_as_reservation
                  ? "border-green-300 bg-green-50/50"
                  : ml.delivery === "bounced" || ml.delivery === "draft"
                  ? "border-red-200 bg-red-50/30"
                  : "border-border bg-canvas"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    tone={
                      ml.qualifies_as_reservation
                        ? "success"
                        : ml.delivery === "delivered"
                        ? "warning"
                        : ml.delivery === "received"
                        ? "info"
                        : "critical"
                    }
                  >
                    {ml.delivery.toUpperCase()}
                  </StatusBadge>
                  <span className="font-semibold text-ink">{ml.subject}</span>
                </div>
                <div className="flex items-center gap-2 tabular-nums">
                  <StatusBadge tone={ml.qualifies_as_reservation ? "success" : "neutral"}>
                    {ml.qualifies_as_reservation
                      ? "Valid Reservation Confirmed"
                      : PLAIN_REASON_LABELS[ml.reason_code] ?? ml.reason_code}
                  </StatusBadge>
                  <span className="font-mono text-[11px] text-muted">{ml.at_ist}</span>
                </div>
              </div>

              <div className="mt-2 grid grid-cols-1 gap-1 sm:grid-cols-2">
                <div>
                  <span className="text-muted">From: </span>
                  <span className="font-mono text-ink">{ml.sender}</span>
                </div>
                <div>
                  <span className="text-muted">To: </span>
                  <span className="font-mono text-ink">{ml.to}</span>
                </div>
              </div>

              <div className="mt-1.5 rounded border border-border/80 bg-white p-2.5 font-mono text-[11px] text-ink">
                {ml.body_excerpt || "(empty body)"}
              </div>

              <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-muted">
                <span>{ml.reason_detail}</span>
                {ml.files.length > 0 && (
                  <span className="font-mono text-[11px]">Files: {ml.files.join(", ")}</span>
                )}
              </div>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
