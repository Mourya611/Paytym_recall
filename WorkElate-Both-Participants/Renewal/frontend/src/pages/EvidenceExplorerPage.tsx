import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, Search, X } from "lucide-react";
import { api } from "../api/client";
import type { EvidenceRecordView } from "../api/types";
import {
  AccessDeniedState,
  ErrorState,
  LoadingState,
  Panel,
  StatusBadge,
} from "../components/UiPrimitives";

const RECORD_TYPES = [
  "All",
  "Contract",
  "Amendment",
  "Quotation",
  "Email",
  "Chat",
  "Sign-off",
  "Policy",
  "Handoff",
  "Reminder",
  "Staff",
];

export function EvidenceExplorerPage({ questionId }: { questionId: string }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const deepLinkRecordId = searchParams.get("record_id");
  const [recordType, setRecordType] = useState("All");
  const [status, setStatus] = useState("all");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<EvidenceRecordView | null>(null);

  const query = useQuery({
    queryKey: ["evidence", questionId, recordType, status, search],
    queryFn: () => api.evidence(questionId, { record_type: recordType, status, search }),
    enabled: Boolean(questionId),
    retry: 2,
  });

  const deepRecordQuery = useQuery({
    queryKey: ["evidence-record", questionId, deepLinkRecordId],
    queryFn: () => api.evidenceRecord(questionId, deepLinkRecordId!),
    enabled: Boolean(questionId && deepLinkRecordId),
    retry: false,
  });

  useEffect(() => {
    if (deepRecordQuery.data) {
      setSelected(deepRecordQuery.data);
    }
  }, [deepRecordQuery.data]);

  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!query.data) return null;

  const data = query.data;
  if (!data.granted) {
    return <AccessDeniedState questionId={questionId} reason={data.deny_reason} />;
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-ink">Evidence Explorer</h1>
        <p className="text-sm text-muted">
          Every claim is traceable to an authorised, time-filtered record in this organisation and room.
        </p>
      </div>

      {/* Filters */}
      <Panel>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search record ID, summary, or reason..."
              className="w-full rounded-md border border-border bg-canvas py-1.5 pl-8 pr-3 text-xs text-ink focus:border-accent focus:outline-none"
            />
          </div>

          <select
            value={recordType}
            onChange={(e) => setRecordType(e.target.value)}
            className="rounded-md border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-ink focus:border-accent focus:outline-none"
          >
            {RECORD_TYPES.map((rt) => (
              <option key={rt} value={rt}>
                Type: {rt}
              </option>
            ))}
          </select>

          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded-md border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-ink focus:border-accent focus:outline-none"
          >
            <option value="all">Status: All</option>
            <option value="used">Status: Accepted (Supporting)</option>
            <option value="rejected">Status: Rejected</option>
            <option value="context">Status: Contextual Only</option>
          </select>

          <span className="text-muted tabular-nums">{data.items.length} record(s)</span>
        </div>
      </Panel>

      {deepLinkRecordId && deepRecordQuery.isError && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>
              <strong>Access / Scope Denied for record {deepLinkRecordId}:</strong>{" "}
              {deepRecordQuery.error.message}
            </span>
          </div>
          <button
            type="button"
            onClick={() => {
              searchParams.delete("record_id");
              setSearchParams(searchParams, { replace: true });
            }}
            className="rounded border border-red-300 bg-white px-2.5 py-1 font-medium hover:bg-red-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Evidence Table */}
      <Panel title="Authorised Snapshot Records" subtitle="Click any row to inspect fields and selection/rejection audit">
        {data.items.length === 0 ? (
          <p className="text-sm text-muted">No matching records in this snapshot.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs tabular-nums">
              <thead>
                <tr className="border-b border-border text-muted">
                  <th className="py-2 pr-3 font-medium">Record ID</th>
                  <th className="py-2 pr-3 font-medium">Type</th>
                  <th className="py-2 pr-3 font-medium">Group</th>
                  <th className="py-2 pr-3 font-medium">Org / Room</th>
                  <th className="py-2 pr-3 font-medium">Timestamp</th>
                  <th className="py-2 pr-3 font-medium">Classification</th>
                  <th className="py-2 pr-3 font-medium">Summary</th>
                  <th className="py-2 font-medium">Reason</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr
                    key={`${item.record_type}-${item.record_id}`}
                    onClick={() => setSelected(item)}
                    className="cursor-pointer border-b border-border/70 transition hover:bg-blue-50/40"
                  >
                    <td className="py-2.5 pr-3 font-mono font-semibold text-accent">{item.record_id}</td>
                    <td className="py-2.5 pr-3 font-medium text-ink">{item.record_type}</td>
                    <td className="py-2.5 pr-3 font-mono text-[11px] uppercase text-muted">
                      {item.decision_group ?? "context"}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[11px] text-muted">
                      {item.org} / {item.room ?? "org"}
                    </td>
                    <td className="py-2.5 pr-3 text-muted">{item.at_ist ?? "—"}</td>
                    <td className="py-2.5 pr-3">
                      <StatusBadge
                        tone={
                          item.status === "used"
                            ? "success"
                            : item.status === "rejected"
                            ? "critical"
                            : "warning"
                        }
                      >
                        {item.status === "used"
                          ? "accepted"
                          : item.status === "rejected"
                          ? "rejected"
                          : "contextual"}
                      </StatusBadge>
                    </td>
                    <td className="max-w-xs truncate py-2.5 pr-3 text-ink">{item.summary}</td>
                    <td className="py-2.5 font-mono text-[11px] text-muted">{item.reason_code}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* Detail Drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/30">
          <div className="flex h-full w-full max-w-lg flex-col border-l border-border bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-border px-5 py-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-sm font-semibold text-ink">{selected.record_id}</span>
                  <StatusBadge
                    tone={
                      selected.status === "used"
                        ? "success"
                        : selected.status === "rejected"
                        ? "critical"
                        : "neutral"
                    }
                  >
                    {selected.status}
                  </StatusBadge>
                </div>
                <p className="mt-0.5 text-xs text-muted">
                  {selected.record_type} · Org {selected.org} · Room {selected.room ?? "—"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setSelected(null);
                  if (deepLinkRecordId) {
                    searchParams.delete("record_id");
                    setSearchParams(searchParams, { replace: true });
                  }
                }}
                className="rounded-md p-1 text-muted hover:bg-gray-100 hover:text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
              <div className="rounded-md border border-border bg-canvas p-3 space-y-1.5 tabular-nums">
                <div>
                  <strong className="text-ink">Original Timestamp:</strong> {selected.at_ist ?? "—"}
                </div>
                {selected.effective_ist && (
                  <div>
                    <strong className="text-ink">Effective Timestamp:</strong> {selected.effective_ist}
                  </div>
                )}
                <div>
                  <strong className="text-ink">Related Task:</strong>{" "}
                  <code className="font-mono">{selected.task_id ?? "—"}</code>
                </div>
                <div>
                  <strong className="text-ink">
                    {selected.status === "rejected" ? "Why Rejected:" : "Why Used / Included:"}
                  </strong>{" "}
                  <span className="font-mono font-semibold">{selected.reason_code}</span> — {selected.reason_detail}
                </div>
              </div>

              <div>
                <div className="mb-1.5 font-semibold text-ink">Authorised Source Fields</div>
                <pre className="whitespace-pre-wrap rounded-md border border-border bg-canvas p-3 font-mono text-[11px] leading-relaxed text-ink">
                  {JSON.stringify(selected.fields, null, 2)}
                </pre>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
