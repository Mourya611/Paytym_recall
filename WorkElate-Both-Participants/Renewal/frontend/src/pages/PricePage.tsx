import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";
import {
  AccessDeniedState,
  ErrorState,
  LoadingState,
  Panel,
  StatusBadge,
  formatINR,
} from "../components/UiPrimitives";

export function PricePage({ questionId }: { questionId: string }) {
  const query = useQuery({
    queryKey: ["pricing", questionId],
    queryFn: () => api.pricing(questionId),
    enabled: Boolean(questionId),
    retry: 2,
  });

  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!query.data) return null;

  const p = query.data;
  if (!p.granted) {
    return <AccessDeniedState questionId={questionId} reason={p.deny_reason} />;
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-ink">Price Analysis &amp; Financial Breakdown</h1>
        <p className="text-sm text-muted">
          Deterministic INR calculations separating annual recurring costs from one-time Mobilisation and excluded items.
        </p>
      </div>

      {/* Summary metrics */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
        {[
          { label: "Original Annual", value: formatINR(p.original_annual) },
          { label: "Current Annual", value: formatINR(p.current_annual) },
          { label: "Proposed Annual", value: formatINR(p.proposed_annual) },
          { label: "Annual Increase", value: formatINR(p.annual_increase) },
          { label: "Increase %", value: p.increase_pct !== null ? `${p.increase_pct}%` : "—" },
          { label: "Basis Points", value: p.bps !== null ? `${p.bps} bps` : "—" },
          { label: "Year-One Total", value: formatINR(p.year_one_total) },
        ].map((m) => (
          <div key={m.label} className="rounded-lg border border-border bg-white p-3.5 shadow-sm tabular-nums">
            <div className="text-[11px] font-medium text-muted">{m.label}</div>
            <div className="mt-1 text-sm font-semibold text-ink">{m.value}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Cost Comparison Chart */}
        <Panel
          title="Recurring vs One-Time Comparison"
          subtitle="Mobilisation is paid once and added only to Year-One Total"
          className="lg:col-span-6"
        >
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={p.chart_series} margin={{ top: 10, right: 16, left: 10, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" vertical={false} />
                <XAxis dataKey="label" interval={0} tick={{ fontSize: 12, fill: "#6B7280" }} axisLine={false} tickLine={false} />
                <YAxis
                  tick={{ fontSize: 11, fill: "#6B7280" }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v) => `₹${(Number(v) / 100000).toFixed(0)}L`}
                />
                <Tooltip
                  formatter={(value: number) => formatINR(value)}
                  contentStyle={{ fontSize: "12px", borderRadius: "6px", borderColor: "#E5E7EB" }}
                />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                <Bar dataKey="recurring" stackId="a" name="Annual Recurring" fill="#2563EB" isAnimationActive={false} />
                <Bar dataKey="oneTime" stackId="a" name="One-Time Mobilisation" fill="#D97706" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        {/* Explanation Panel */}
        <Panel
          title="Deterministic Calculation Explanation"
          subtitle={
            p.candidates.find((c) => c.selected)?.title ?? "No eligible quotation selected"
          }
          className="lg:col-span-6"
        >
          <p className="text-sm leading-relaxed text-ink">{p.explanation}</p>
          <div className="mt-4 space-y-2 rounded-md border border-border bg-canvas p-3.5 text-xs text-muted">
            <div>
              <strong className="text-ink">Rounding Rule:</strong> Basis points computed as{" "}
              <code className="font-mono">10,000 × increase / current</code> rounded half away from zero using exact integer arithmetic.
            </div>
            <div>
              <strong className="text-ink">Confidentiality Guard:</strong> Internal policy limits and spending thresholds are excluded from all supplier-facing drafts.
            </div>
          </div>
        </Panel>
      </div>

      {/* Cost Breakdown Table */}
      <Panel title="Line-by-Line Cost Breakdown" subtitle="Included and excluded components per GUIDE.md">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs tabular-nums">
            <thead>
              <tr className="border-b border-border text-muted">
                <th className="py-2.5 pr-3 font-medium">Cost Component</th>
                <th className="py-2.5 pr-3 font-medium">Contractual Amount</th>
                <th className="py-2.5 pr-3 font-medium">Proposed Amount</th>
                <th className="py-2.5 pr-3 font-medium">Billing Frequency</th>
                <th className="py-2.5 pr-3 font-medium">Annualized Recurring</th>
                <th className="py-2.5 pr-3 font-medium">Status</th>
                <th className="py-2.5 font-medium">Reason</th>
              </tr>
            </thead>
            <tbody>
              {p.breakdown.map((row) => (
                <tr key={row.component} className="border-b border-border/70">
                  <td className="py-2.5 pr-3 font-semibold text-ink">{row.component}</td>
                  <td className="py-2.5 pr-3 text-ink">{row.contractual_amount ?? "—"}</td>
                  <td className="py-2.5 pr-3 text-ink">{row.proposed_amount ?? "—"}</td>
                  <td className="py-2.5 pr-3 text-muted">{row.billing_frequency}</td>
                  <td className="py-2.5 pr-3 font-medium text-ink">{formatINR(row.annualized_amount)}</td>
                  <td className="py-2.5 pr-3">
                    <StatusBadge tone={row.included ? "success" : "neutral"}>
                      {row.included ? "Included" : "Excluded"}
                    </StatusBadge>
                  </td>
                  <td className="py-2.5 text-muted">{row.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* Quote Candidates Audit (Human-readable titles & plain reasons) */}
      <Panel
        title="Quotation Candidates & Selection Audit"
        subtitle="Access-ended quotes are redacted and never influence price selection"
      >
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs tabular-nums">
            <thead>
              <tr className="border-b border-border text-muted">
                <th className="py-2 pr-3 font-medium">Quotation</th>
                <th className="py-2 pr-3 font-medium">Rev</th>
                <th className="py-2 pr-3 font-medium">Lot</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 pr-3 font-medium">Recorded</th>
                <th className="py-2 pr-3 font-medium">Decision</th>
                <th className="py-2 font-medium">Reason</th>
              </tr>
            </thead>
            <tbody>
              {p.candidates.map((c) => (
                <tr key={c.id} className="border-b border-border/70">
                  <td className="py-2.5 pr-3 font-semibold text-ink">{c.title}</td>
                  <td className="py-2.5 pr-3">{c.revision !== null ? `r${c.revision}` : "—"}</td>
                  <td className="py-2.5 pr-3">{c.lot ?? "—"}</td>
                  <td className="py-2.5 pr-3">{c.status}</td>
                  <td className="py-2.5 pr-3 text-muted">{c.recorded_at_ist.replace("T", " ")}</td>
                  <td className="py-2.5 pr-3">
                    <StatusBadge tone={c.selected ? "success" : "neutral"}>
                      {c.selected ? "SELECTED" : "REJECTED"}
                    </StatusBadge>
                  </td>
                  <td className="py-2.5 text-muted">{c.reason_detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
