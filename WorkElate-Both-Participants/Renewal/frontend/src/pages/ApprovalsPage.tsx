import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import {
  AccessDeniedState,
  ErrorState,
  LoadingState,
  Panel,
  StatusBadge,
  formatINR,
} from "../components/UiPrimitives";
import { TwoTrackProgressDiagram } from "../components/VisualDiagrams";

const CATEGORY_META = {
  price_approval: { label: "Price Approval", tone: "info" as const },
  operational_instruction: { label: "Operational Instruction", tone: "neutral" as const },
  supplier_pause: { label: "Supplier Contact Pause", tone: "critical" as const },
  policy: { label: "Policy Rule", tone: "warning" as const },
};

export function ApprovalsPage({ questionId }: { questionId: string }) {
  const query = useQuery({
    queryKey: ["approvals", questionId],
    queryFn: () => api.approvals(questionId),
    enabled: Boolean(questionId),
    retry: 2,
  });

  const dashQuery = useQuery({
    queryKey: ["dashboard", questionId],
    queryFn: () => api.dashboard(questionId),
    enabled: Boolean(questionId),
    retry: 2,
  });

  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!query.data) return null;

  const data = query.data;
  if (!data.granted || !data.approval) {
    return <AccessDeniedState questionId={questionId} reason={data.deny_reason} />;
  }

  const ap = data.approval;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-ink">Approvals &amp; Governance Workflow</h1>
          <p className="text-sm text-muted">
            Commercial price sign-offs are evaluated separately from operational instructions and capacity reservation.
          </p>
        </div>
        <StatusBadge tone="neutral">Chat messages never approve a price · Final reservation is separate</StatusBadge>
      </div>

      {dashQuery.data && dashQuery.data.granted && (
        <TwoTrackProgressDiagram dash={dashQuery.data} />
      )}

      {/* Summary cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
        <Panel title="Active Policy">
          {data.policy ? (
            <dl className="space-y-1.5 text-xs tabular-nums">
              <div className="flex justify-between">
                <dt className="text-muted">Effective Date</dt>
                <dd className="font-medium text-ink">{data.policy.at_ist.replace("T", " ")}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">Max Increase</dt>
                <dd className="font-semibold text-ink">{(data.policy.max_bps / 100).toFixed(1)}% ({data.policy.max_bps} bps)</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">Year-One Limit</dt>
                <dd className="font-semibold text-ink">{formatINR(data.policy.year_one_limit)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">Over Limit?</dt>
                <dd>
                  <StatusBadge tone={ap.over_limit ? "critical" : "success"}>
                    {ap.over_limit ? "Yes (Exception required)" : "No"}
                  </StatusBadge>
                </dd>
              </div>
            </dl>
          ) : (
            <p className="text-xs text-muted">No policy record found.</p>
          )}
        </Panel>

        <Panel title="Finance Officer">
          <dl className="space-y-1.5 text-xs tabular-nums">
            <div className="flex justify-between">
              <dt className="text-muted">Officer</dt>
              <dd className="font-medium text-ink">{data.finance_staff?.name ?? "—"}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Role</dt>
              <dd className="capitalize text-ink">{data.finance_staff?.role ?? "finance"}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Decision</dt>
              <dd>
                <StatusBadge tone={data.finance_decision === "cleared" ? "success" : "warning"}>
                  {data.finance_decision ?? "Pending"}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Timestamp</dt>
              <dd className="text-muted">{data.finance_at_ist ?? "—"}</dd>
            </div>
          </dl>
        </Panel>

        <Panel title="Vice President (VP)">
          <dl className="space-y-1.5 text-xs tabular-nums">
            <div className="flex justify-between">
              <dt className="text-muted">VP</dt>
              <dd className="font-medium text-ink">{data.vp_staff?.name ?? "—"}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Role</dt>
              <dd className="uppercase text-ink">{data.vp_staff?.role ?? "vp"}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Decision (r{data.quote_revision ?? "?"})</dt>
              <dd>
                <StatusBadge tone={ap.cleared ? "success" : ap.over_limit ? "critical" : "warning"}>
                  {data.vp_decision ?? "Pending"}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Timestamp</dt>
              <dd className="text-muted">{data.vp_at_ist ?? "—"}</dd>
            </div>
          </dl>
        </Panel>

        <Panel title="Operational Instruction &amp; Pause">
          <dl className="space-y-1.5 text-xs tabular-nums">
            <div className="flex justify-between">
              <dt className="text-muted">Contact Paused</dt>
              <dd>
                <StatusBadge tone={ap.paused ? "critical" : "success"}>
                  {ap.paused ? "PAUSED" : "Not Paused"}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Instruction Time</dt>
              <dd className="text-muted">{data.latest_vp_instruction_at_ist?.replace("T", " ") ?? "None"}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Price Cleared</dt>
              <dd>
                <StatusBadge tone={ap.cleared ? "success" : "warning"}>
                  {ap.cleared ? "CLEARED" : "NOT CLEARED"}
                </StatusBadge>
              </dd>
            </div>
            {data.latest_vp_instruction_text && (
              <div className="mt-1 rounded border border-border bg-canvas p-2 text-[11px] text-ink">
                &ldquo;{data.latest_vp_instruction_text}&rdquo;
              </div>
            )}
          </dl>
        </Panel>
      </div>

      {/* Chronological Timeline */}
      <Panel
        title="Chronological Approval &amp; Instruction Timeline"
        subtitle="Distinguishes Price Approval sign-offs, Operational Instructions, Supplier Pauses, and Policy rules"
      >
        <div className="space-y-2.5">
          {data.timeline.map((item) => {
            const cat = CATEGORY_META[item.category];
            return (
              <div
                key={`${item.kind}-${item.id}`}
                className={`rounded-md border p-3.5 text-xs ${
                  item.valid_for_decision ? "border-blue-200 bg-blue-50/30" : "border-border bg-canvas"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge tone={cat.tone}>{cat.label}</StatusBadge>
                    <span className="font-semibold text-ink">
                      {item.actor_name} ({item.actor_role})
                    </span>
                  </div>
                  <div className="flex items-center gap-2 tabular-nums">
                    <StatusBadge tone={item.valid_for_decision ? "success" : "neutral"}>
                      {item.valid_for_decision ? "Active at snapshot" : item.status_code}
                    </StatusBadge>
                    <span className="font-mono text-[11px] text-muted">{item.at_ist}</span>
                  </div>
                </div>
                <p className="mt-1.5 font-medium text-ink">{item.summary}</p>
                <p className="mt-0.5 text-muted">{item.reason}</p>
              </div>
            );
          })}
        </div>
      </Panel>
    </div>
  );
}
