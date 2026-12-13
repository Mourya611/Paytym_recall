import React from "react";
import {
  ArrowRight,
  Bell,
  CheckCircle2,
  Clock,
  FileCheck2,
  IndianRupee,
  MailWarning,
  ShieldCheck,
  UserCheck,
  XCircle,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DashboardResponse, EmailActivityView } from "../api/types";
import { formatINR } from "./UiPrimitives";

export const PLAIN_ACTION_LABELS: Record<string, string> = {
  closed: "Reservation Complete",
  escalate: "Escalate Missed Window",
  pause_contact: "Resolve VP Pause First",
  review_price: "Review Approved Price & Hold",
  request_hold: "Send Capacity Hold Request",
};

export const PLAIN_REASON_LABELS: Record<string, string> = {
  VALID_HOLD_RECEIPT: "Valid Hold Confirmed",
  BOUNCED: "Email Bounced",
  DRAFT: "Saved as Draft (Not Sent)",
  BAD_PREFIX: "Missing 'HOLD' Subject Code",
  WRONG_DESK: "Sent to Wrong Email Address",
  NOT_OWNER: "Sent by Ineligible Person",
  WRONG_SENDER: "Unauthorised Supplier Domain",
  PROPOSAL_ONLY: "Handoff Proposed (Not Accepted)",
  INBOUND_SUPPLIER_MAIL: "Supplier Message",
  CHAT_NOT_PROOF_OF_DELIVERY: "Internal Chat (Not Email)",
  ACCEPTED_HANDOFF: "Accepted Ownership Transfer",
};

export function formatLakhs(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "—";
  const lakhs = amount / 100000;
  return `₹${lakhs.toFixed(2)}L`;
}

function StepNode({
  stepNum,
  title,
  subtitle,
  status,
  badge,
  icon: Icon,
}: {
  stepNum: number;
  title: string;
  subtitle: string;
  status: "done" | "pending" | "blocked";
  badge: string;
  icon: React.ComponentType<{ className?: string }>;
}) {
  const styles =
    status === "done"
      ? "border-green-200 bg-green-50/70 text-green-900"
      : status === "pending"
      ? "border-amber-200 bg-amber-50/70 text-amber-900"
      : "border-red-200 bg-red-50/70 text-red-900";
  const badgeStyle =
    status === "done"
      ? "bg-green-100 text-green-800"
      : status === "pending"
      ? "bg-amber-100 text-amber-800"
      : "bg-red-100 text-red-800";
  const StatusIcon =
    status === "done" ? CheckCircle2 : status === "pending" ? Clock : XCircle;
  const iconColor =
    status === "done"
      ? "text-success"
      : status === "pending"
      ? "text-warning"
      : "text-critical";

  return (
    <div className={`flex flex-1 flex-col justify-between rounded-xl border p-3.5 ${styles}`}>
      <div>
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted">
            <Icon className="h-3.5 w-3.5" />
            Step {stepNum}
          </span>
          <StatusIcon className={`h-4 w-4 shrink-0 ${iconColor}`} />
        </div>
        <div className="mt-1.5 text-sm font-semibold text-ink">{title}</div>
        <div className="mt-0.5 text-xs text-muted">{subtitle}</div>
      </div>
      <div className="mt-3">
        <span className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${badgeStyle}`}>
          {badge}
        </span>
      </div>
    </div>
  );
}

/**
 * 4-stage visual decision pipeline designed for non-technical business users.
 */
export function ProcurementFlowDiagram({
  dash,
  compact = false,
}: {
  dash: DashboardResponse;
  compact?: boolean;
}) {
  if (!dash.granted || !dash.decisions.agreement || !dash.decisions.followup || !dash.decisions.next) {
    return null;
  }
  const ag = dash.decisions.agreement;
  const pr = dash.decisions.price;
  const ap = dash.decisions.approval;
  const fu = dash.decisions.followup;
  const nx = dash.decisions.next;

  const hasReceipt = Boolean(fu.receipt);
  const priceCleared = Boolean(ap?.cleared);
  const isExpired = fu.state === "expired";

  return (
    <div className="rounded-xl border border-border bg-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
            How the Decision Works (Visual Process Map)
          </h3>
          {!compact && (
            <p className="text-xs text-muted">
              Green = verified complete · Amber = waiting for action · Red = missing or blocked
            </p>
          )}
        </div>
        <span className="rounded-full bg-gray-100 px-2.5 py-0.5 text-[11px] font-medium text-ink">
          Deadline: 5:00 PM IST
        </span>
      </div>

      <div
        className={
          compact
            ? "grid grid-cols-1 gap-2.5 sm:grid-cols-2"
            : "flex flex-col items-stretch gap-2 lg:flex-row lg:items-center"
        }
      >
        <StepNode
          stepNum={1}
          icon={FileCheck2}
          title="Signed Contract"
          subtitle={`Lot ${ag.lot} · Baseline ${formatLakhs(ag.current)}/yr`}
          status="done"
          badge="Verified Baseline"
        />
        {!compact && <ArrowRight className="hidden h-4 w-4 shrink-0 text-gray-400 lg:block" />}

        <StepNode
          stepNum={2}
          icon={IndianRupee}
          title="Price & Approvals"
          subtitle={
            pr
              ? `Quote ${formatLakhs(pr.annual)}/yr (+${dash.increase_pct ?? 0}%)`
              : "No active quote"
          }
          status={priceCleared ? "done" : "pending"}
          badge={priceCleared ? "Price Approved" : "Awaiting VP Clearance"}
        />
        {!compact && <ArrowRight className="hidden h-4 w-4 shrink-0 text-gray-400 lg:block" />}

        <StepNode
          stepNum={3}
          icon={MailWarning}
          title="Bus Hold Email"
          subtitle={
            hasReceipt
              ? `Delivered to ${ag.desk}`
              : `No valid HOLD email at ${ag.desk}`
          }
          status={hasReceipt ? "done" : isExpired ? "blocked" : "blocked"}
          badge={hasReceipt ? "Buses Reserved" : isExpired ? "Window Expired" : "Not Reserved"}
        />
        {!compact && <ArrowRight className="hidden h-4 w-4 shrink-0 text-gray-400 lg:block" />}

        <StepNode
          stepNum={4}
          icon={Bell}
          title="Next Step"
          subtitle={`Owner: ${dash.owner_staff?.name ?? "Assigned Buyer"}`}
          status={nx.action === "closed" ? "done" : nx.action === "escalate" ? "blocked" : "pending"}
          badge={PLAIN_ACTION_LABELS[nx.action] ?? nx.action}
        />
      </div>
    </div>
  );
}

/**
 * Side-by-side visual separation of Track A (Bus Reservation) vs Track B (Commercial Price Approval).
 */
export function TwoTrackProgressDiagram({ dash }: { dash: DashboardResponse }) {
  if (!dash.granted || !dash.decisions.followup || !dash.decisions.approval) return null;
  const fu = dash.decisions.followup;
  const ap = dash.decisions.approval;
  const hasReceipt = Boolean(fu.receipt);

  const reqBuses = dash.booking_summary?.required_buses;
  const track1Steps = [
    { label: "Task Assigned", ok: true },
    { label: `Owner: ${dash.owner_staff?.name ?? "Buyer"}`, ok: true },
    { label: "Hold Email Delivered", ok: hasReceipt },
    { label: reqBuses ? `${reqBuses} Buses Reserved` : "Capacity Reserved", ok: hasReceipt },
  ];

  const track2Steps = [
    { label: "Quote Received", ok: Boolean(dash.decisions.price) },
    { label: `Finance (${dash.finance_staff?.name ?? "Finance"})`, ok: Boolean(ap.finance) },
    { label: `VP (${dash.vp_staff?.name ?? "VP"})`, ok: Boolean(ap.cleared) },
    { label: "Price Cleared", ok: Boolean(ap.cleared) },
  ];

  const renderTrack = (
    title: string,
    subtitle: string,
    steps: Array<{ label: string; ok: boolean }>,
    finalOk: boolean
  ) => (
    <div className="rounded-xl border border-border bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold text-ink">{title}</h4>
          <p className="text-xs text-muted">{subtitle}</p>
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            finalOk ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-800"
          }`}
        >
          {finalOk ? "Complete" : "Incomplete"}
        </span>
      </div>
      <div className="flex items-center justify-between gap-1">
        {steps.map((s, idx) => (
          <React.Fragment key={s.label}>
            <div className="flex flex-1 flex-col items-center text-center">
              <div
                className={`flex h-7 w-7 items-center justify-center rounded-full border text-xs font-semibold ${
                  s.ok
                    ? "border-green-300 bg-green-100 text-green-800"
                    : "border-gray-300 bg-gray-100 text-gray-500"
                }`}
              >
                {s.ok ? "✓" : idx + 1}
              </div>
              <span className="mt-1.5 text-[11px] font-medium leading-tight text-ink">
                {s.label}
              </span>
            </div>
            {idx < steps.length - 1 && (
              <div
                className={`mb-5 h-0.5 w-6 shrink-0 ${
                  s.ok && steps[idx + 1].ok ? "bg-green-400" : "bg-gray-200"
                }`}
              />
            )}
          </React.Fragment>
        ))}
      </div>
    </div>
  );

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {renderTrack(
        "Track A · Bus Reservation (Capacity)",
        "Separate from price approval — requires a valid delivered HOLD email",
        track1Steps,
        hasReceipt
      )}
      {renderTrack(
        "Track B · Commercial Price Approval",
        "Finance clearance or VP approval does NOT reserve the buses",
        track2Steps,
        Boolean(ap.cleared)
      )}
    </div>
  );
}

/**
 * Visual ownership & handoff flow diagram.
 */
export function OwnershipHandoffDiagram({
  originalOwnerName,
  currentOwnerName,
  acceptedHandoffTo,
  proposedCount,
  desk,
  hasReceipt,
}: {
  originalOwnerName: string;
  currentOwnerName: string;
  acceptedHandoffTo?: string | null;
  proposedCount: number;
  desk: string;
  hasReceipt: boolean;
}) {
  return (
    <div className="rounded-xl border border-border bg-white p-4 shadow-sm">
      <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">
        Responsibility &amp; Delivery Flow
      </h3>
      <div className="flex flex-col items-stretch gap-2 md:flex-row md:items-center">
        <div className="flex-1 rounded-lg border border-border bg-canvas p-3">
          <div className="text-[11px] text-muted">Started With</div>
          <div className="mt-0.5 flex items-center gap-1.5 text-sm font-semibold text-ink">
            <UserCheck className="h-4 w-4 text-accent" />
            {originalOwnerName}
          </div>
        </div>

        <div className="flex flex-col items-center px-1 text-center text-[11px] text-muted">
          <ArrowRight className="h-4 w-4 text-gray-400" />
          <span>
            {acceptedHandoffTo
              ? "Accepted Handoff"
              : proposedCount > 0
              ? `${proposedCount} Proposed (Not Accepted)`
              : "No Handoff"}
          </span>
        </div>

        <div className="flex-1 rounded-lg border border-blue-200 bg-blue-50/50 p-3">
          <div className="text-[11px] text-blue-700">Currently Responsible</div>
          <div className="mt-0.5 flex items-center gap-1.5 text-sm font-semibold text-ink">
            <ShieldCheck className="h-4 w-4 text-accent" />
            {currentOwnerName}
          </div>
        </div>

        <div className="flex flex-col items-center px-1 text-center text-[11px] text-muted">
          <ArrowRight className="h-4 w-4 text-gray-400" />
          <span>{hasReceipt ? "Valid Email Delivered" : "Missing Valid HOLD Email"}</span>
        </div>

        <div
          className={`flex-1 rounded-lg border p-3 ${
            hasReceipt ? "border-green-200 bg-green-50/60" : "border-red-200 bg-red-50/60"
          }`}
        >
          <div className="text-[11px] text-muted">Supplier Booking Desk</div>
          <div className="mt-0.5 truncate font-mono text-xs font-semibold text-ink">{desk}</div>
          <div className={`mt-1 text-[11px] font-semibold ${hasReceipt ? "text-success" : "text-critical"}`}>
            {hasReceipt ? "Confirmed" : "Waiting for valid HOLD"}
          </div>
        </div>
      </div>
    </div>
  );
}

/**
 * Clean business-friendly cost comparison chart (in Lakhs INR).
 */
export function PlainCostChart({
  data,
  height = 220,
}: {
  data: Array<{ name: string; recurring: number; oneTime: number; total: number }>;
  height?: number;
}) {
  const shortData = data.map((d) => ({
    ...d,
    shortName: d.name.replace(" (with riders)", ""),
  }));
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={shortData} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" vertical={false} />
          <XAxis
            dataKey="shortName"
            interval={0}
            tick={{ fontSize: 11, fill: "#6B7280" }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            tick={{ fontSize: 11, fill: "#6B7280" }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(v) => `₹${(Number(v) / 100000).toFixed(0)}L`}
          />
          <Tooltip
            formatter={(value: number, name: string) => [formatINR(value), name]}
            contentStyle={{ fontSize: "12px", borderRadius: "8px", borderColor: "#E5E7EB" }}
          />
          <Bar
            dataKey="recurring"
            stackId="a"
            name="Annual Recurring Cost"
            fill="#2563EB"
            radius={[0, 0, 0, 0]}
            isAnimationActive={false}
          />
          <Bar
            dataKey="oneTime"
            stackId="a"
            name="One-Time Setup (Mobilisation)"
            fill="#D97706"
            radius={[6, 6, 0, 0]}
            isAnimationActive={false}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/**
 * Visual summary chart of email delivery outcomes in plain English.
 */
export function EmailOutcomeChart({ emails }: { emails: EmailActivityView[] }) {
  const counts: Record<string, { label: string; count: number; color: string }> = {
    valid: { label: "Valid Reservation", count: 0, color: "#16A34A" },
    bounced_draft: { label: "Bounced / Unsent Draft", count: 0, color: "#DC2626" },
    wrong_format: { label: "Wrong Format / Desk / Sender", count: 0, color: "#D97706" },
    inbound: { label: "Inbound Supplier Info", count: 0, color: "#2563EB" },
  };

  for (const ml of emails) {
    if (ml.qualifies_as_reservation) {
      counts.valid.count += 1;
    } else if (ml.delivery === "bounced" || ml.delivery === "draft") {
      counts.bounced_draft.count += 1;
    } else if (ml.delivery === "received") {
      counts.inbound.count += 1;
    } else {
      counts.wrong_format.count += 1;
    }
  }

  const rows = Object.values(counts).filter((r) => r.count > 0);
  if (rows.length === 0) return null;

  return (
    <div className="h-44 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 20, left: 10, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" horizontal={false} />
          <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: "#6B7280" }} />
          <YAxis
            type="category"
            dataKey="label"
            width={175}
            tick={{ fontSize: 11, fill: "#111827" }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip contentStyle={{ fontSize: "12px", borderRadius: "8px", borderColor: "#E5E7EB" }} />
          <Bar dataKey="count" name="Emails" radius={[0, 6, 6, 0]} barSize={20} isAnimationActive={false}>
            {rows.map((r) => (
              <Cell key={r.label} fill={r.color} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
