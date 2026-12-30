import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import type { ReviewQueueResponse } from "../types";
import { ReportViewer } from "../components/ReportViewer";

interface ReviewReportPageProps {
  isAdmin?: boolean;
  reviewerId: string;
  onReviewerIdChange: (value: string) => void;
  selectedPipelineId: string | null;
  onSelectPipelineId: (id: string | null) => void;
  onQueueCountChange?: (pendingCount: number) => void;
}

const SEV_COLOR: Record<string, string> = {
  L3: "text-red-600 dark:text-red-400",
  L2: "text-orange-600 dark:text-orange-400",
  L1: "text-amber-600 dark:text-amber-400",
};

export const ReviewReportPage: React.FC<ReviewReportPageProps> = ({
  isAdmin = false,
  reviewerId,
  onReviewerIdChange,
  selectedPipelineId,
  onSelectPipelineId,
  onQueueCountChange,
}) => {
  const [tab, setTab] = useState<"pending" | "finalized">("pending");
  const [includeLegacy, setIncludeLegacy] = useState(false);
  const [showAudit, setShowAudit] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [queue, setQueue] = useState<ReviewQueueResponse>({
    pending: [],
    finalized: [],
    audit: [],
  });

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getReviewQueue(includeLegacy);
      setQueue(res);
      onQueueCountChange?.(res.pending.length);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load review queue.");
    } finally {
      setLoading(false);
    }
  }, [includeLegacy, onQueueCountChange]);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  if (selectedPipelineId) {
    return (
      <ReportViewer
        pipelineId={selectedPipelineId}
        reviewerId={reviewerId}
        onReviewerIdChange={onReviewerIdChange}
        onBack={() => {
          onSelectPipelineId(null);
          loadQueue();
        }}
        backLabel="Back to Review Queue"
        onReviewStatusChange={loadQueue}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Review Report
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Monitor and review flagged calls, provisional findings, and finalized quality reports.
          </p>
        </div>
        <button
          type="button"
          onClick={loadQueue}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-[#101622] dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh Queue
        </button>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800">
        <div className="flex gap-1">
          <button
            type="button"
            onClick={() => setTab("pending")}
            className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors ${
              tab === "pending"
                ? "border-blue-600 text-blue-600 dark:border-blue-400 dark:text-blue-400"
                : "border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400"
            }`}
          >
            <AlertTriangle className="h-4 w-4 text-amber-500" />
            Pending Reviews ({queue.pending.length})
          </button>
          <button
            type="button"
            onClick={() => setTab("finalized")}
            className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors ${
              tab === "finalized"
                ? "border-blue-600 text-blue-600 dark:border-blue-400 dark:text-blue-400"
                : "border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400"
            }`}
          >
            <CheckCircle2 className="h-4 w-4 text-emerald-500" />
            Finalized Reports ({queue.finalized.length})
          </button>
        </div>

        {tab === "finalized" && (
          <label className="mb-2 flex cursor-pointer items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
            <input
              type="checkbox"
              checked={includeLegacy}
              onChange={(e) => setIncludeLegacy(e.target.checked)}
              className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
            />
            Include historical pre-HITL calls
          </label>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex min-h-[200px] items-center justify-center rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#101622]">
          <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
        </div>
      ) : tab === "pending" ? (
        queue.pending.length === 0 ? (
          <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-6 py-10 text-center text-sm font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/30 dark:text-emerald-300">
            All caught up! There are no calls currently pending human review.
          </div>
        ) : (
          <div className="space-y-3">
            {queue.pending.map((job) => {
              const sev = job.highest_severity || "L3";
              return (
                <div
                  key={job.id}
                  className="grid grid-cols-1 items-center gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-12 dark:border-slate-800 dark:bg-[#101622]"
                >
                  <div className="space-y-1 md:col-span-5">
                    <div className="font-display text-sm font-bold text-slate-900 dark:text-white">
                      {job.course_name || "Accredian Program"}
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                      Call ID: <span className="font-mono">{job.id.slice(0, 8)}</span> · Date:{" "}
                      {job.created_at ? new Date(job.created_at).toLocaleString() : "—"}
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-300">
                      Rep: <strong>{job.sales_rep_name || "Unknown"}</strong> · Customer:{" "}
                      <strong>{job.customer_name || "Prospect"}</strong>
                    </div>
                  </div>

                  <div className="space-y-1 md:col-span-5">
                    <div className="text-xs font-semibold">
                      Status:{" "}
                      <span className={`font-bold ${SEV_COLOR[sev] || "text-amber-600"}`}>
                        PROVISIONAL ({sev})
                      </span>
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-300">
                      Provisional Score:{" "}
                      <strong className="tabular-nums">
                        {job.provisional_score ?? job.total_score ?? "—"}/100
                      </strong>
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                      Projected Score:{" "}
                      <strong className="tabular-nums text-blue-600 dark:text-blue-400">
                        {job.projected_score ?? "—"}/100
                      </strong>{" "}
                      (if confirmed)
                    </div>
                  </div>

                  <div className="flex items-center justify-end gap-2 md:col-span-2">
                    <button
                      type="button"
                      onClick={() => onSelectPipelineId(job.id)}
                      className="w-full rounded-lg bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 md:w-auto whitespace-nowrap"
                    >
                      Open for Review
                    </button>
                    {isAdmin && (
                      <button
                        type="button"
                        onClick={async () => {
                          if (!window.confirm(`Delete call "${job.course_name || job.id.slice(0, 8)}" permanently?`)) return;
                          try {
                            await api.deletePipelineJob(job.id);
                            await loadQueue();
                          } catch (err) {
                            setError(err instanceof Error ? err.message : "Failed to delete call.");
                          }
                        }}
                        title="Delete call"
                        className="rounded-lg border border-red-200 p-2 text-red-600 hover:bg-red-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )
      ) : queue.finalized.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white px-6 py-10 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-[#101622] dark:text-slate-400">
          No finalized reports found in the HITL review queue.
        </div>
      ) : (
        <div className="space-y-3">
          {queue.finalized.map((job) => (
            <div
              key={job.id}
              className="grid grid-cols-1 items-center gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-12 dark:border-slate-800 dark:bg-[#101622]"
            >
              <div className="space-y-1 md:col-span-5">
                <div className="font-display text-sm font-bold text-slate-900 dark:text-white">
                  {job.course_name || "Program"}{" "}
                  <span className="font-mono text-xs font-normal text-slate-400">
                    {job.id.slice(0, 8)}
                  </span>
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  Rep: {job.sales_rep_name || "—"} · Customer: {job.customer_name || "—"} ·{" "}
                  {job.created_at ? new Date(job.created_at).toLocaleString() : "—"}
                </div>
              </div>

              <div className="space-y-1 md:col-span-5">
                <div className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                  Score:{" "}
                  <span className="tabular-nums">{job.total_score ?? "—"}/100</span> (
                  {job.grade || "—"}) ·{" "}
                  <span className="font-mono text-[11px] text-slate-500">
                    {job.highest_severity || "None"}
                  </span>
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  {job.finalization_source || "Finalized"}
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 md:col-span-2">
                <button
                  type="button"
                  onClick={() => onSelectPipelineId(job.id)}
                  className="w-full rounded-lg border border-blue-200 bg-blue-50 px-4 py-2 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-100 md:w-auto dark:border-blue-800 dark:bg-blue-500/15 dark:text-blue-300 dark:hover:bg-blue-500/25"
                >
                  View Report
                </button>
                {isAdmin && (
                  <button
                    type="button"
                    onClick={async () => {
                      if (!window.confirm(`Delete report "${job.course_name || job.id.slice(0, 8)}" permanently?`)) return;
                      try {
                        await api.deletePipelineJob(job.id);
                        await loadQueue();
                      } catch (err) {
                        setError(err instanceof Error ? err.message : "Failed to delete report.");
                      }
                    }}
                    title="Delete report"
                    className="rounded-lg border border-red-200 p-2 text-red-600 hover:bg-red-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Discreet 5% Random Audit Sampling Log */}
      <div className="mt-8 border-t border-slate-200 pt-5 dark:border-slate-800">
        <button
          type="button"
          onClick={() => setShowAudit((v) => !v)}
          className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3 text-left text-xs font-semibold text-slate-500 hover:bg-slate-50 dark:border-slate-800 dark:bg-[#101622] dark:text-slate-400"
        >
          <span>Quality Sampling Log (Internal · {queue.audit.length} items)</span>
          {showAudit ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>

        {showAudit && (
          <div className="mt-3 space-y-2">
            <p className="px-1 text-xs text-slate-500">
              Automated 5% random sampling queue for internal quality audit verification.
            </p>
            {queue.audit.length === 0 ? (
              <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-500 dark:border-slate-800 dark:bg-[#101622]">
                No items in the random QA audit queue.
              </div>
            ) : (
              queue.audit.map((f) => (
                <div
                  key={f.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-[#101622]"
                >
                  <div className="space-y-1 text-xs">
                    <div className="font-semibold text-slate-900 dark:text-white">
                      {f.check_id} · {f.category}
                    </div>
                    <div className="text-slate-500">
                      Status: <code className="font-mono">{f.status}</code> · Severity:{" "}
                      <code className="font-mono">{f.final_severity}</code> · Confidence:{" "}
                      <code className="font-mono">{f.confidence}</code>
                    </div>
                    {f.transcript_quote && (
                      <div className="italic text-slate-500">Quote: "{f.transcript_quote}"</div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => onSelectPipelineId(f.pipeline_id)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                  >
                    Review Call
                  </button>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
};
