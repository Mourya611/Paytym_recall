import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileText,
  IndianRupee,
  MailCheck,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api } from "../api/client";
import {
  AccessDeniedState,
  ErrorState,
  LoadingState,
  Panel,
  StatusBadge,
  formatINR,
} from "../components/UiPrimitives";
import {
  PLAIN_ACTION_LABELS,
  PlainCostChart,
  ProcurementFlowDiagram,
  TwoTrackProgressDiagram,
} from "../components/VisualDiagrams";

export function OverviewPage({ questionId }: { questionId: string }) {
  const query = useQuery({
    queryKey: ["dashboard", questionId],
    queryFn: () => api.dashboard(questionId),
    enabled: Boolean(questionId),
    retry: 2,
  });

  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!query.data) return null;

  const d = query.data;
  if (!d.granted) {
    return <AccessDeniedState questionId={questionId} reason={d.deny_reason} />;
  }

  const ag = d.decisions.agreement;
  const pr = d.decisions.price;
  const ap = d.decisions.approval;
  const fu = d.decisions.followup;
  const nx = d.decisions.next;
  const bk = d.booking_summary;

  const BannerIcon =
    d.reservation.tone === "success"
      ? CheckCircle2
      : d.reservation.tone === "warning"
      ? Clock
      : d.reservation.tone === "critical"
      ? XCircle
      : AlertCircle;

  const bannerBorder =
    d.reservation.tone === "success"
      ? "border-green-300 bg-green-50/70"
      : d.reservation.tone === "warning"
      ? "border-amber-300 bg-amber-50/70"
      : "border-red-300 bg-red-50/70";

  return (
    <div className="space-y-5">
      {/* Clean Header (dynamically populated, zero raw IDs) */}
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-border bg-white p-5 shadow-sm">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg font-semibold text-ink">
              {bk?.location ? `${bk.location} ${bk.shift ?? ""} — Transport Renewal` : d.title}
            </h1>
            {bk?.required_buses !== null && bk?.required_buses !== undefined && (
              <StatusBadge tone="info">{bk.required_buses} buses</StatusBadge>
            )}
            {bk?.location && <StatusBadge tone="neutral">{bk.location}</StatusBadge>}
            {bk?.shift && <StatusBadge tone="neutral">{bk.shift}</StatusBadge>}
          </div>
          <p className="mt-1 text-sm text-muted">
            {d.question.org === "TW" ? "Tamarind Works" : d.question.org} ·{" "}
            {bk?.supplier ?? "Supplier"} · Schedule {ag?.lot ?? "—"}
          </p>
          <p className="mt-2 text-xs text-ink">
            <span className="font-semibold text-muted">Question: </span>
            &ldquo;{d.question.text}&rdquo;
          </p>
        </div>
        <div className="flex flex-col items-end gap-1.5 text-xs tabular-nums">
          <div className="rounded-md border border-border bg-canvas px-3 py-1.5">
            <span className="text-muted">Booking deadline: </span>
            <span className="font-semibold text-ink">{ag?.cutoff.replace("T", " ") ?? "—"}</span>
          </div>
          <div className="text-muted">
            Viewer: <span className="font-semibold text-ink">{d.question.viewer_name}</span> @{" "}
            <span className="font-semibold text-ink">{d.question.at_ist.replace("T", " ")}</span>
          </div>
        </div>
      </div>

      {/* Main Reservation Verdict Banner */}
      <div className={`rounded-xl border p-5 shadow-sm ${bannerBorder}`}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <BannerIcon
              className={`mt-0.5 h-6 w-6 shrink-0 ${
                d.reservation.tone === "success"
                  ? "text-success"
                  : d.reservation.tone === "warning"
                  ? "text-warning"
                  : "text-critical"
              }`}
            />
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                  Reservation Verdict
                </span>
                <StatusBadge tone={d.reservation.tone}>{d.reservation.status_label}</StatusBadge>
                {bk && (
                  <StatusBadge tone="neutral">
                    {bk.confirmed_buses ?? "?"} / {bk.required_buses ?? "?"} Buses Confirmed
                  </StatusBadge>
                )}
              </div>
              <p className="mt-1.5 text-sm font-medium text-ink">
                {bk?.explanation ?? d.reservation.explanation}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Link
              to="/followup"
              className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink hover:bg-gray-50"
            >
              Email Evidence
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link
              to="/next-action"
              className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
            >
              {PLAIN_ACTION_LABELS[nx?.action ?? ""] ?? nx?.action}
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </div>

      {/* Visual Process Map + Two-Track Separation */}
      <ProcurementFlowDiagram dash={d} />
      <TwoTrackProgressDiagram dash={d} />

      {/* 4 Clean Human-Readable KPI Cards (no raw hex IDs) */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Panel title="1. Agreement Status" className="h-full">
          <dl className="space-y-2 text-xs tabular-nums">
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Contract</dt>
              <dd className="truncate font-medium text-ink">{d.contract_title ?? "Signed Contract"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Booking Desk</dt>
              <dd className="truncate font-mono text-ink">{ag?.desk ?? "—"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Schedule Lot</dt>
              <dd className="font-semibold text-ink">{ag?.lot ?? "—"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Effective Rider(s)</dt>
              <dd className="truncate font-medium text-ink">
                {d.rider_titles.length ? d.rider_titles.join(", ") : "None"}
              </dd>
            </div>
          </dl>
        </Panel>

        <Panel title="2. Financial Impact" className="h-full">
          <dl className="space-y-2 text-xs tabular-nums">
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Current Annual</dt>
              <dd className="font-semibold text-ink">{formatINR(ag?.current)}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Proposed Annual</dt>
              <dd className="font-semibold text-ink">{formatINR(pr?.annual)}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Annual Increase</dt>
              <dd className="font-semibold text-ink">
                {pr ? `${formatINR(pr.increase)} (${d.increase_pct ?? 0}%)` : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Year-One Total</dt>
              <dd className="font-semibold text-ink">{formatINR(pr?.year_one)}</dd>
            </div>
          </dl>
        </Panel>

        <Panel title="3. Approval Status" className="h-full">
          <dl className="space-y-2 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Finance ({d.finance_staff?.name ?? "Officer"})</dt>
              <dd>
                <StatusBadge tone={ap?.finance ? "success" : "warning"}>
                  {ap?.finance ? "Cleared" : "Pending"}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">VP ({d.vp_staff?.name ?? "VP"})</dt>
              <dd>
                <StatusBadge tone={ap?.cleared ? "success" : ap?.over_limit ? "critical" : "warning"}>
                  {ap?.vp ? (ap.cleared ? "Cleared" : "Hold / Not Cleared") : "Missing"}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Active Quotation</dt>
              <dd className="truncate font-medium text-ink">
                {d.quote_title ? `${d.quote_title}` : pr ? `Revision r${d.quote_revision ?? "?"}` : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Contact Status</dt>
              <dd>
                <StatusBadge tone={ap?.paused ? "critical" : "neutral"}>
                  {ap?.paused ? "Paused by VP" : "Active (Unpaused)"}
                </StatusBadge>
              </dd>
            </div>
          </dl>
        </Panel>

        <Panel title="4. Follow-up Status" className="h-full">
          <dl className="space-y-2 text-xs tabular-nums">
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Current Owner</dt>
              <dd className="font-medium text-ink">
                {d.owner_staff ? `${d.owner_staff.name} (${d.owner_staff.role})` : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Promised Due</dt>
              <dd className="font-medium text-ink">{fu?.due.replace("T", " ") ?? "—"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Handoff</dt>
              <dd className="font-medium text-ink">
                {d.handoff_target_staff ? `Accepted → ${d.handoff_target_staff.name}` : "None"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted">Delivery Status</dt>
              <dd>
                <StatusBadge
                  tone={fu?.receipt ? "success" : fu?.state === "open" ? "warning" : "critical"}
                >
                  {fu?.state ?? "unknown"}
                </StatusBadge>
              </dd>
            </div>
          </dl>
        </Panel>
      </div>

      {/* Divided cleanly: Price Chart + Focused Drill-Down Links (details live in dedicated screens) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Panel
          title="Price Comparison (Recurring vs One-Time)"
          subtitle="Blue = Annual Recurring Cost · Amber = One-Time Mobilisation"
          className="lg:col-span-7"
          action={
            <Link to="/price" className="text-xs font-medium text-accent hover:underline">
              Full Cost Breakdown →
            </Link>
          }
        >
          <PlainCostChart data={d.price_chart} height={225} />
        </Panel>

        <Panel
          title="Investigate by Section"
          subtitle="Detailed records and timelines are organized into dedicated views"
          className="lg:col-span-5"
        >
          <div className="grid grid-cols-1 gap-2.5 text-xs">
            {[
              {
                to: "/agreement",
                icon: FileText,
                title: "Agreement & Riders",
                desc: `Signed contract & ${d.rider_titles.length} active amendment(s)`,
              },
              {
                to: "/price",
                icon: IndianRupee,
                title: "Price Analysis",
                desc: `Line-by-line Fleet, Dispatch, and Mobilisation breakdown`,
              },
              {
                to: "/approvals",
                icon: ShieldCheck,
                title: "Approvals & Policy",
                desc: `Finance (${d.finance_staff?.name ?? "—"}) & VP (${d.vp_staff?.name ?? "—"}) sign-offs`,
              },
              {
                to: "/followup",
                icon: MailCheck,
                title: "Follow-up & Email Delivery",
                desc: `Inspect sent, bounced, and draft messages to ${ag?.desk}`,
              },
            ].map(({ to, icon: Icon, title, desc }) => (
              <Link
                key={to}
                to={to}
                className="flex items-center justify-between rounded-lg border border-border bg-canvas px-3.5 py-2.5 transition hover:border-accent hover:bg-white"
              >
                <div className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 text-accent" />
                  <div>
                    <div className="font-semibold text-ink">{title}</div>
                    <div className="text-[11px] text-muted">{desc}</div>
                  </div>
                </div>
                <ArrowRight className="h-4 w-4 text-muted" />
              </Link>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
