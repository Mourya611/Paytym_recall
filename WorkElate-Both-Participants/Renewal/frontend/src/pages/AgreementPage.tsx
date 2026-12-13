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

export function AgreementPage({ questionId }: { questionId: string }) {
  const query = useQuery({
    queryKey: ["agreement", questionId],
    queryFn: () => api.agreement(questionId),
    enabled: Boolean(questionId),
    retry: 2,
  });

  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!query.data) return null;

  const data = query.data;
  if (!data.granted || !data.agreement) {
    return <AccessDeniedState questionId={questionId} reason={data.deny_reason} />;
  }

  const ag = data.agreement;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-ink">Contract &amp; Amendment Intelligence</h1>
        <p className="text-sm text-muted">
          Authoritative contract terms and signed effective riders selected under effective-date rules.
        </p>
      </div>

      {/* Contract metadata grid */}
      <Panel
        title="Original Signed Contract"
        subtitle={data.source_title ?? ag.source}
        action={<StatusBadge tone="success">Signed Contract</StatusBadge>}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Authorised Supplier Sender</div>
            <div className="mt-1 font-mono text-xs font-semibold text-ink">{data.supplier_sender}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Booking Desk</div>
            <div className="mt-1 font-mono text-xs font-semibold text-ink">{ag.desk}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Exact Lot Code</div>
            <div className="mt-1 text-sm font-semibold text-ink">{ag.lot}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Booking Cutoff</div>
            <div className="mt-1 text-sm font-semibold text-ink tabular-nums">{ag.cutoff}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Original Annual Charge (Fleet)</div>
            <div className="mt-1 text-sm font-semibold text-ink tabular-nums">{formatINR(ag.original)}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Current Annual Charge (with Riders)</div>
            <div className="mt-1 text-sm font-semibold text-ink tabular-nums">{formatINR(ag.current)}</div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Recorded / Effective</div>
            <div className="mt-1 text-xs font-medium text-ink tabular-nums">
              {data.source_recorded_at_ist} / {data.source_effective_at_ist}
            </div>
          </div>
          <div className="rounded-md border border-border bg-canvas p-3">
            <div className="text-xs text-muted">Selected Riders</div>
            <div className="mt-1 font-mono text-xs font-semibold text-ink">
              {ag.riders.length ? ag.riders.join(", ") : "None"}
            </div>
          </div>
        </div>

        <div className="mt-4">
          <div className="mb-1.5 text-xs font-semibold text-muted">Contract Source Clauses</div>
          <pre className="whitespace-pre-wrap rounded-md border border-border bg-canvas p-3.5 font-mono text-xs leading-relaxed text-ink">
            {data.source_text}
          </pre>
        </div>
      </Panel>

      {/* Amendment timeline */}
      <Panel
        title="Amendment Timeline & Selection Audit"
        subtitle="Only signed amendments on this parent with at <= question time and effective <= question time are eligible; latest per series wins."
      >
        {data.amendments.length === 0 ? (
          <p className="text-sm text-muted">No amendments visible in this snapshot.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs tabular-nums">
              <thead>
                <tr className="border-b border-border text-muted">
                  <th className="py-2.5 pr-3 font-medium">Amendment ID</th>
                  <th className="py-2.5 pr-3 font-medium">Series</th>
                  <th className="py-2.5 pr-3 font-medium">Recorded</th>
                  <th className="py-2.5 pr-3 font-medium">Effective</th>
                  <th className="py-2.5 pr-3 font-medium">Signature</th>
                  <th className="py-2.5 pr-3 font-medium">Standby / Credit</th>
                  <th className="py-2.5 pr-3 font-medium">Selection</th>
                  <th className="py-2.5 font-medium">Reason</th>
                </tr>
              </thead>
              <tbody>
                {data.amendments.map((am) => (
                  <tr key={am.id} className="border-b border-border/70 align-top">
                    <td className="py-3 pr-3 font-semibold text-ink">{am.title}</td>
                    <td className="py-3 pr-3 font-medium text-ink">{am.series ?? "—"}</td>
                    <td className="py-3 pr-3 text-muted">{am.recorded_at_ist.replace("T", " ")}</td>
                    <td className="py-3 pr-3 text-muted">{am.effective_at_ist.replace("T", " ")}</td>
                    <td className="py-3 pr-3">
                      <StatusBadge tone={am.status === "signed" ? "success" : "warning"}>
                        {am.status}
                      </StatusBadge>
                    </td>
                    <td className="py-3 pr-3 text-ink">
                      +{formatINR(am.standby_annual)} / -{formatINR(am.service_credit_annual)}
                    </td>
                    <td className="py-3 pr-3">
                      <StatusBadge tone={am.selected ? "success" : "neutral"}>
                        {am.selected ? "SELECTED" : "REJECTED"}
                      </StatusBadge>
                    </td>
                    <td className="py-3 text-muted">{am.reason_detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
