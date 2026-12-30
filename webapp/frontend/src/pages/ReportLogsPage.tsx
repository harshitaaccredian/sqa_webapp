import React, { useCallback, useEffect, useState } from "react";
import {
  Download,
  ExternalLink,
  Headphones,
  Loader2,
  Lock,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import type { ReportLogRow } from "../types";

interface ReportLogsPageProps {
  isAdmin?: boolean;
  onOpenReport: (pipelineId: string) => void;
}

export const ReportLogsPage: React.FC<ReportLogsPageProps> = ({
  isAdmin = false,
  onOpenReport,
}) => {
  const [domains, setDomains] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [domainFilter, setDomainFilter] = useState("ALL");
  const [logs, setLogs] = useState<ReportLogRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getDomains().then((r) => setDomains(r.domains)).catch(() => {});
  }, []);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getReportLogs({
        search,
        review_status: statusFilter,
        domain: domainFilter,
        limit: 100,
      });
      setLogs(res.logs || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load report logs.");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, domainFilter]);

  useEffect(() => {
    const t = window.setTimeout(loadLogs, 200);
    return () => window.clearTimeout(t);
  }, [loadLogs]);

  const handleOpen = async (row: ReportLogRow) => {
    setOpeningId(row.id);
    try {
      const res = await api.openReportLog(row.id);
      onOpenReport(res.pipeline_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open archived report.");
    } finally {
      setOpeningId(null);
    }
  };

  const totalCount = logs.length;
  const finalCount = logs.filter((r) => r.review_status?.toUpperCase() === "FINAL").length;
  const provCount = logs.filter((r) => r.review_status?.toUpperCase() === "PROVISIONAL").length;
  const audioCount = logs.filter((r) => r.has_audio).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Report Logs
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Browse all generated QA reports and download the HTML Report, Cleaned VTT, Initial STT, and audio directly from the archive.
          </p>
        </div>
        <button
          type="button"
          onClick={loadLogs}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-[#101622] dark:text-slate-200"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 sm:grid-cols-12 dark:border-slate-800 dark:bg-[#101622]">
        <div className="relative sm:col-span-6">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by Rep, Customer, Course, Call ID, or Pipeline ID…"
            className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm text-slate-900 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
        </div>
        <div className="sm:col-span-3">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          >
            <option value="ALL">All Statuses</option>
            <option value="FINAL">FINAL</option>
            <option value="PROVISIONAL">PROVISIONAL</option>
          </select>
        </div>
        <div className="sm:col-span-3">
          <select
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          >
            <option value="ALL">All Domains</option>
            {domains.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[
          { label: "Matching Reports", value: totalCount, color: "text-blue-600 dark:text-blue-400" },
          { label: "Finalized", value: finalCount, color: "text-emerald-600 dark:text-emerald-400" },
          { label: "Provisional", value: provCount, color: "text-amber-600 dark:text-amber-400" },
          { label: "With Playable Audio", value: audioCount, color: "text-sky-600 dark:text-sky-400" },
        ].map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-[#101622]"
          >
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
              {kpi.label}
            </div>
            <div className={`mt-1 font-display text-2xl font-bold tabular-nums ${kpi.color}`}>
              {kpi.value}
            </div>
          </div>
        ))}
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
      ) : logs.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white px-6 py-10 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-[#101622]">
          No archived report logs match your filters yet. Run a pipeline to log reports here.
        </div>
      ) : (
        <div className="space-y-3">
          {logs.map((r) => {
            const pidShort = (r.pipeline_id || r.id).slice(0, 8);
            const isProv = String(r.review_status || "FINAL").toUpperCase() === "PROVISIONAL";
            return (
              <div
                key={r.id}
                className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]"
              >
                <div className="grid grid-cols-1 items-center gap-4 md:grid-cols-12">
                  <div className="space-y-1 md:col-span-5">
                    <div className="font-display text-sm font-bold text-slate-900 dark:text-white">
                      {r.course_name || "Call Quality Report"}{" "}
                      <span className="font-mono text-xs font-normal text-slate-400">
                        {pidShort}
                      </span>
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                      Rep: <strong className="text-slate-700 dark:text-slate-300">{r.sales_rep_name || "—"}</strong>{" "}
                      · Customer: <strong className="text-slate-700 dark:text-slate-300">{r.customer_name || "—"}</strong>{" "}
                      · {r.created_at ? new Date(r.created_at).toLocaleString() : "—"}
                      {r.call_duration ? ` · ${r.call_duration}` : ""}
                    </div>
                  </div>

                  <div className="space-y-1 md:col-span-5">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span
                        className={`rounded-full px-2 py-0.5 font-bold ${
                          isProv
                            ? "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300"
                            : "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300"
                        }`}
                      >
                        {isProv ? "PROVISIONAL" : "FINAL"}
                      </span>
                      <span className="font-semibold text-slate-800 dark:text-slate-200 tabular-nums">
                        Score: {r.total_score ?? "—"}/100 ({r.grade || "—"})
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                        {r.highest_severity || "None"}
                      </span>
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                      {r.reviewed_by
                        ? `Reviewed by ${r.reviewed_by}`
                        : isProv
                        ? "Pending human verification"
                        : "Automated / Finalized"}
                    </div>
                  </div>

                  <div className="flex items-center justify-end gap-2 md:col-span-2">
                    <button
                      type="button"
                      disabled={!r.has_html || openingId === r.id}
                      onClick={() => handleOpen(r)}
                      className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40 md:w-auto whitespace-nowrap"
                    >
                      {openingId === r.id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <ExternalLink className="h-3.5 w-3.5" />
                      )}
                      Open Report
                    </button>
                    {isAdmin && (
                      <button
                        type="button"
                        onClick={async () => {
                          if (!window.confirm(`Delete archived report "${r.course_name || pidShort}" permanently?`)) return;
                          try {
                            await api.deleteReportLog(r.id);
                            await loadLogs();
                          } catch (err) {
                            setError(err instanceof Error ? err.message : "Failed to delete report log.");
                          }
                        }}
                        title="Delete archived report"
                        className="rounded-lg border border-red-200 p-2 text-red-600 hover:bg-red-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                </div>

                {/* Artifact Downloads Strip */}
                <div className="grid grid-cols-2 gap-2 border-t border-slate-100 pt-3 sm:grid-cols-4 dark:border-slate-800">
                  {!r.has_html ? (
                    <span className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-center text-xs text-slate-400 dark:border-slate-800 dark:bg-slate-900/40">
                      HTML (N/A)
                    </span>
                  ) : isProv ? (
                    <span
                      title="HTML export is locked while PROVISIONAL"
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-400 dark:border-slate-800 dark:bg-slate-900"
                    >
                      <Lock className="h-3 w-3" />
                      HTML (Provisional)
                    </span>
                  ) : (
                    <a
                      href={api.getLogDownloadUrl(r.id, "html")}
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100 dark:border-blue-800 dark:bg-blue-500/15 dark:text-blue-300"
                    >
                      <Download className="h-3.5 w-3.5" />
                      HTML Report
                    </a>
                  )}

                  {r.has_cleaned_vtt ? (
                    <a
                      href={api.getLogDownloadUrl(r.id, "cleaned_vtt")}
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Cleaned VTT
                    </a>
                  ) : (
                    <span className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-center text-xs text-slate-400 dark:border-slate-800 dark:bg-slate-900/40">
                      Cleaned VTT (N/A)
                    </span>
                  )}

                  {r.has_initial_stt ? (
                    <a
                      href={api.getLogDownloadUrl(r.id, "initial_stt")}
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Initial STT
                    </a>
                  ) : (
                    <span className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-center text-xs text-slate-400 dark:border-slate-800 dark:bg-slate-900/40">
                      Initial STT (N/A)
                    </span>
                  )}

                  {r.has_audio ? (
                    <a
                      href={api.getLogDownloadUrl(r.id, "audio")}
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-700 hover:bg-sky-100 dark:border-sky-800 dark:bg-sky-500/15 dark:text-sky-300"
                    >
                      <Headphones className="h-3.5 w-3.5" />
                      Call Audio
                    </a>
                  ) : (
                    <span className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-center text-xs text-slate-400 dark:border-slate-800 dark:bg-slate-900/40">
                      No Audio
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
