import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  Bot,
  CheckSquare,
  Clock,
  Database,
  FileText,
  History,
  IndianRupee,
  LayoutDashboard,
  MailCheck,
  Search,
  Send,
  Settings,
  X,
} from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { DatasetInfo, QuestionSummary } from "../api/types";
import { StatusBadge } from "./UiPrimitives";

const NAV_ITEMS = [
  { to: "/", label: "AI Assistant", icon: Bot },
  { to: "/overview", label: "Overview", icon: LayoutDashboard },
  { to: "/agreement", label: "Agreement", icon: FileText },
  { to: "/price", label: "Price Analysis", icon: IndianRupee },
  { to: "/approvals", label: "Approvals", icon: CheckSquare },
  { to: "/followup", label: "Follow-up", icon: MailCheck },
  { to: "/next-action", label: "Next Action", icon: Send },
  { to: "/evidence", label: "Evidence Explorer", icon: Search },
  { to: "/replay", label: "Replay Lab", icon: History },
];

export function AppShell({
  questionId,
  onSelectQuestion,
  children,
}: {
  questionId: string;
  onSelectQuestion: (qid: string) => void;
  children: React.ReactNode;
}) {
  const qc = useQueryClient();
  const [settingsOpen, setSettingsOpen] = useState(false);

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 15000,
    retry: 2,
  });

  const datasetsQuery = useQuery({
    queryKey: ["datasets"],
    queryFn: api.datasets,
    retry: 2,
  });

  const questionsQuery = useQuery({
    queryKey: ["questions", healthQuery.data?.active_dataset ?? "1000"],
    queryFn: () => api.questions({ limit: 500 }),
    enabled: Boolean(healthQuery.data),
    retry: 2,
  });

  const perfQuery = useQuery({
    queryKey: ["performance"],
    queryFn: api.performance,
    enabled: settingsOpen,
  });

  const selectDatasetMutation = useMutation({
    mutationFn: (size: "1000" | "10000") => api.selectDataset(size),
    onSuccess: async (info: DatasetInfo) => {
      await qc.invalidateQueries();
      if (info.default_question_id) {
        onSelectQuestion(info.default_question_id);
      }
    },
  });

  const allQuestions: QuestionSummary[] = questionsQuery.data ?? [];
  const activeQuestion = allQuestions.find((q) => q.id === questionId) ?? allQuestions[0];
  const activeDataset = healthQuery.data?.active_dataset ?? "1000";

  // Show chronological checkpoints for the active task first, then other questions
  const sameTaskQuestions = activeQuestion
    ? allQuestions
        .filter((q) => q.task_id === activeQuestion.task_id)
        .sort((a, b) => a.at_ist.localeCompare(b.at_ist))
    : [];
  const otherQuestions = activeQuestion
    ? allQuestions.filter((q) => q.task_id !== activeQuestion.task_id).slice(0, 40)
    : allQuestions.slice(0, 40);

  const formatSnapshotOption = (q: QuestionSummary) => {
    const dt = new Date(q.at_ist);
    const dayStr = isNaN(dt.getTime())
      ? q.at_ist.replace("T", " ")
      : `${dt.getDate()} ${dt.toLocaleString("en-US", { month: "short" })}, ${dt.toLocaleString("en-US", {
          hour: "numeric",
          minute: "2-digit",
          hour12: true,
        })} IST`;
    if (!q.granted) {
      return `${q.viewer_name} · ${dayStr} · Access Restricted`;
    }
    const route = [q.location, q.supplier].filter(Boolean).join(" · ");
    const shiftPart = q.shift ? ` (${q.shift})` : "";
    return `${q.viewer_name} · ${dayStr}${route ? ` · ${route}${shiftPart}` : ` · ${q.task_title}`}`;
  };

  return (
    <div className="flex h-screen overflow-hidden bg-canvas text-ink">
      {/* Persistent Dark Sidebar */}
      <aside className="flex w-64 shrink-0 flex-col overflow-y-auto bg-sidebar text-gray-200">
        <div className="border-b border-gray-800 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-accent text-sm font-bold text-white">
              W
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight text-white">WorkElate</div>
              <div className="text-[11px] text-gray-400">Evidence before decisions.</div>
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 px-3 py-4">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-accent text-white"
                    : "text-gray-300 hover:bg-gray-800 hover:text-white"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        {/* Sidebar bottom: Dataset selector, System status, Settings */}
        <div className="space-y-3 border-t border-gray-800 p-4 text-xs">
          <div>
            <label className="mb-1.5 flex items-center gap-1.5 font-medium text-gray-400">
              <Database className="h-3.5 w-3.5" />
              Dataset Size
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              {(["1000", "10000"] as const).map((sz) => {
                const isSelected = activeDataset === sz;
                return (
                  <button
                    key={sz}
                    type="button"
                    disabled={selectDatasetMutation.isPending}
                    onClick={() => selectDatasetMutation.mutate(sz)}
                    className={`rounded-md border px-2 py-1.5 text-center font-medium transition ${
                      isSelected
                        ? "border-accent bg-accent/20 text-white"
                        : "border-gray-700 bg-gray-800/60 text-gray-300 hover:bg-gray-800"
                    }`}
                  >
                    {sz === "1000" ? "Pilot (1k)" : "Rollout (10k)"}
                  </button>
                );
              })}
            </div>
            {selectDatasetMutation.isPending && (
              <div className="mt-1 text-[11px] text-blue-300">Loading dataset...</div>
            )}
          </div>

          <div className="rounded-md border border-gray-800 bg-gray-900/60 p-2.5">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-gray-400">
                <Activity className="h-3.5 w-3.5" />
                System Status
              </span>
              <span
                className={`h-2 w-2 rounded-full ${
                  healthQuery.isSuccess ? "bg-success" : "bg-critical"
                }`}
              />
            </div>
            {healthQuery.data && (
              <div className="mt-1.5 space-y-0.5 text-[11px] text-gray-400 tabular-nums">
                <div>Records: {healthQuery.data.total_records.toLocaleString()}</div>
                <div>Questions: {healthQuery.data.total_questions.toLocaleString()}</div>
                <div>
                  Cache hits: {healthQuery.data.cache_hits} · Dupes: {healthQuery.data.duplicates_ignored}
                </div>
                {healthQuery.data.last_eval_ms !== undefined && healthQuery.data.last_eval_ms !== null && (
                  <div>
                    Eval: {healthQuery.data.last_eval_ms} ms ·{" "}
                    {healthQuery.data.last_access_granted === false ? "Denied" : "Granted"}
                  </div>
                )}
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            className="flex w-full items-center gap-2 rounded-md border border-gray-700 px-3 py-1.5 text-gray-300 hover:bg-gray-800 hover:text-white"
          >
            <Settings className="h-3.5 w-3.5" />
            <span>Performance & Settings</span>
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Navigation */}
        <header className="shrink-0 border-b border-border bg-white px-6 py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs">
              <div>
                <span className="text-muted">Org: </span>
                <span className="font-semibold text-ink">
                  {activeQuestion?.org === "TW" ? "Tamarind Works (TW)" : activeQuestion?.org ?? "TW"}
                </span>
              </div>
              <div>
                <span className="text-muted">User: </span>
                <span className="font-semibold text-ink">
                  {activeQuestion ? `${activeQuestion.viewer_name} (${activeQuestion.viewer_role})` : "—"}
                </span>
              </div>
              <div>
                <span className="text-muted">Active Task: </span>
                <span className="font-medium text-ink">
                  {activeQuestion?.location && activeQuestion?.supplier
                    ? `${activeQuestion.location} · ${activeQuestion.supplier}${
                        activeQuestion.shift ? ` (${activeQuestion.shift})` : ""
                      }`
                    : activeQuestion?.task_title ?? "—"}
                </span>
              </div>
              <div>
                <span className="text-muted">Dataset: </span>
                <span className="font-medium text-ink tabular-nums">
                  {activeDataset === "1000" ? "1,000 (Pilot)" : "10,000 (Rollout)"}
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {/* Prominent Timestamp / Question Selector */}
              <div className="flex items-center gap-2 rounded-md border border-border bg-canvas px-2.5 py-1">
                <Clock className="h-3.5 w-3.5 text-accent" />
                <label htmlFor="timestamp-select" className="text-xs font-medium text-muted">
                  Snapshot:
                </label>
                <select
                  id="timestamp-select"
                  value={questionId}
                  onChange={(e) => onSelectQuestion(e.target.value)}
                  className="bg-transparent text-xs font-semibold text-ink tabular-nums focus:outline-none"
                >
                  {sameTaskQuestions.length > 0 && (
                    <optgroup
                      label={
                        activeQuestion?.location && activeQuestion?.supplier
                          ? `${activeQuestion.location} · ${activeQuestion.supplier}`
                          : activeQuestion?.task_title ?? "Active Task"
                      }
                    >
                      {sameTaskQuestions.map((q) => (
                        <option key={q.id} value={q.id}>
                          {formatSnapshotOption(q)}
                        </option>
                      ))}
                    </optgroup>
                  )}
                  {otherQuestions.length > 0 && (
                    <optgroup label="Other Tasks in Dataset">
                      {otherQuestions.map((q) => (
                        <option key={q.id} value={q.id}>
                          {formatSnapshotOption(q)}
                        </option>
                      ))}
                    </optgroup>
                  )}
                </select>
              </div>

              <StatusBadge tone={healthQuery.isSuccess ? "success" : "critical"}>
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    healthQuery.isSuccess ? "bg-success" : "bg-critical"
                  }`}
                />
                {healthQuery.isSuccess ? "Backend Connected" : "Backend Offline"}
              </StatusBadge>
            </div>
          </div>
        </header>

        {/* Page Content */}
        <main className="mx-auto min-h-0 w-full max-w-[1440px] flex-1 overflow-y-auto scroll-smooth p-4 lg:p-5">
          {children}
        </main>
      </div>

      {/* Performance & Settings Modal */}
      {settingsOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-2xl rounded-lg border border-border bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
              <div>
                <h3 className="text-sm font-semibold text-ink">System Status & Measured Performance</h3>
                <p className="text-xs text-muted">
                  Actual benchmark measurements from bench.py and live backend metrics (never fabricated).
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                className="rounded-md p-1 text-muted hover:bg-gray-100 hover:text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-4 p-5 text-xs">
              {perfQuery.data?.benchmark ? (
                <>
                  <div className="rounded-md border border-border bg-canvas p-3 text-muted">
                    <div>
                      <strong className="text-ink">Machine:</strong> {perfQuery.data.benchmark.machine} · Python{" "}
                      {perfQuery.data.benchmark.python} ({perfQuery.data.benchmark.cpu_count} CPUs)
                    </div>
                    <div className="mt-0.5">
                      <strong className="text-ink">Memory method:</strong> {perfQuery.data.benchmark.memory_method}
                    </div>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-left tabular-nums">
                      <thead>
                        <tr className="border-b border-border text-muted">
                          <th className="py-2 pr-3 font-medium">Size</th>
                          <th className="py-2 pr-3 font-medium">Approach</th>
                          <th className="py-2 pr-3 font-medium">Total (s)</th>
                          <th className="py-2 pr-3 font-medium">Peak MiB</th>
                          <th className="py-2 pr-3 font-medium">1-Record Update</th>
                          <th className="py-2 font-medium">Checker</th>
                        </tr>
                      </thead>
                      <tbody>
                        {perfQuery.data.benchmark.runs.map((r) => (
                          <tr key={`${r.size}-${r.approach}`} className="border-b border-border/60">
                            <td className="py-2 pr-3">{r.size}</td>
                            <td className="py-2 pr-3 font-medium">{r.approach}</td>
                            <td className="py-2 pr-3">{r.seconds.toFixed(4)}</td>
                            <td className="py-2 pr-3">{r.peak_mib.toFixed(2)}</td>
                            <td className="py-2 pr-3">{r.upd_str}</td>
                            <td className="py-2 font-semibold text-success">{r.points}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              ) : (
                <div className="rounded-md border border-border bg-canvas p-4 text-muted">
                  Run <code className="font-mono">python bench.py</code> to record benchmark measurements.
                </div>
              )}

              {datasetsQuery.data && (
                <div className="rounded-md border border-border p-3">
                  <div className="mb-1.5 font-semibold text-ink">Dataset Readiness</div>
                  <div className="grid grid-cols-2 gap-2">
                    {datasetsQuery.data.map((d) => (
                      <div key={d.size} className="rounded border border-border/70 bg-canvas p-2">
                        <div className="font-medium text-ink">{d.label}</div>
                        <div className="text-muted tabular-nums">
                          Ready: {d.ready ? "Yes" : "No"} · Questions: {d.question_count}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
