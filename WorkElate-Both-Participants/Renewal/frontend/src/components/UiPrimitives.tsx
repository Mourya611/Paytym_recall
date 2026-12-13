import React from "react";
import { AlertTriangle, RefreshCw, ShieldAlert } from "lucide-react";

export type Tone = "success" | "warning" | "critical" | "neutral" | "info";

const TONE_CLASSES: Record<Tone, string> = {
  success: "bg-green-50 text-green-700 border-green-200",
  warning: "bg-amber-50 text-amber-700 border-amber-200",
  critical: "bg-red-50 text-red-700 border-red-200",
  neutral: "bg-gray-100 text-gray-700 border-gray-200",
  info: "bg-blue-50 text-blue-700 border-blue-200",
};

export function StatusBadge({
  tone = "neutral",
  children,
}: {
  tone?: Tone;
  children: React.ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}

export function Panel({
  title,
  subtitle,
  action,
  children,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-lg border border-border bg-white shadow-sm ${className}`}>
      {(title || action) && (
        <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-3.5">
          <div>
            {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </div>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function formatINR(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "—";
  return `INR ${amount.toLocaleString("en-IN")}`;
}

export function LoadingState({ label = "Loading verified records..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center rounded-lg border border-border bg-white p-10 text-sm text-muted">
      <RefreshCw className="mr-2 h-4 w-4 animate-spin text-accent" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 p-6 text-sm text-red-800">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-critical" />
        <div className="flex-1">
          <p className="font-semibold">Failed to load backend data</p>
          <p className="mt-1 text-xs text-red-700">{message}</p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-800 hover:bg-red-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function AccessDeniedState({
  questionId,
  reason,
}: {
  questionId: string;
  reason?: string | null;
}) {
  return (
    <div className="rounded-lg border border-red-200 bg-white p-8 shadow-sm">
      <div className="flex items-start gap-4">
        <div className="rounded-lg bg-red-50 p-2.5 text-critical">
          <ShieldAlert className="h-6 w-6" />
        </div>
        <div>
          <StatusBadge tone="critical">ACCESS DENIED · {reason ?? "NO_ACCESS_GRANT"}</StatusBadge>
          <h2 className="mt-2 text-base font-semibold text-ink">
            Insufficient room access for question <span className="font-mono">{questionId}</span>
          </h2>
          <p className="mt-1 text-sm text-muted">
            The backend access gate withheld all agreement, quotation, approval, follow-up, and next-action details
            because the viewer does not hold an active grant in this task room at the selected timestamp.
          </p>
        </div>
      </div>
    </div>
  );
}
