import React, { useCallback, useEffect, useState } from "react";
import { Activity, Calendar, Loader2, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type {
  UserActivityDaily,
  UserActivityRun,
  UserActivitySummary,
} from "../types";

export const UserActivityPage: React.FC = () => {
  const [users, setUsers] = useState<UserActivitySummary[]>([]);
  const [dailyCounts, setDailyCounts] = useState<UserActivityDaily[]>([]);
  const [runs, setRuns] = useState<UserActivityRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [userFilter, setUserFilter] = useState("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const loadActivity = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAdminActivity({
        user_email: userFilter,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      setUsers(res.users || []);
      setDailyCounts(res.daily_counts || []);
      setRuns(res.recent_runs || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load user activity.");
    } finally {
      setLoading(false);
    }
  }, [userFilter, dateFrom, dateTo]);

  useEffect(() => {
    loadActivity();
  }, [loadActivity]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            User Pipeline Activity
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Track pipelines run by each user, date-wise volume, and detailed run history stored in Supabase.
          </p>
        </div>
        <button
          type="button"
          onClick={loadActivity}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-[#101622] dark:text-slate-200"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Per-User Summary Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {users.map((u) => (
          <div
            key={u.email}
            className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-sm font-bold text-slate-900 dark:text-white">
                {u.name}
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                  u.role === "admin"
                    ? "bg-blue-100 text-blue-700 dark:bg-blue-500/20 dark:text-blue-300"
                    : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
                }`}
              >
                {u.role}
              </span>
            </div>
            <div className="mt-0.5 truncate text-xs text-slate-500">{u.email}</div>
            <div className="mt-3 font-display text-3xl font-bold tabular-nums text-blue-600 dark:text-blue-400">
              {u.pipelines_run}{" "}
              <span className="text-xs font-medium text-slate-500">
                pipeline{u.pipelines_run === 1 ? "" : "s"}
              </span>
            </div>
            <div className="mt-1 text-[11px] text-slate-400">
              Last run:{" "}
              {u.last_run_at ? new Date(u.last_run_at).toLocaleString() : "No runs yet"}
            </div>
          </div>
        ))}
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 sm:grid-cols-12 dark:border-slate-800 dark:bg-[#101622]">
        <div className="sm:col-span-4">
          <label className="mb-1 block text-xs font-medium text-slate-500">User</label>
          <select
            value={userFilter}
            onChange={(e) => setUserFilter(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          >
            <option value="all">All Users</option>
            {users.map((u) => (
              <option key={u.email} value={u.email}>
                {u.name} ({u.email})
              </option>
            ))}
          </select>
        </div>
        <div className="sm:col-span-4">
          <label className="mb-1 block text-xs font-medium text-slate-500">From Date</label>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
        </div>
        <div className="sm:col-span-4">
          <label className="mb-1 block text-xs font-medium text-slate-500">To Date</label>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
        </div>
      </div>

      {loading ? (
        <div className="flex min-h-[160px] items-center justify-center rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#101622]">
          <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
        </div>
      ) : (
        <>
          {/* Date-Wise Pipeline Log */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <div className="mb-4 flex items-center gap-2">
              <Calendar className="h-4.5 w-4.5 text-blue-600 dark:text-blue-400" />
              <h2 className="font-display text-base font-bold text-slate-900 dark:text-white">
                Date-wise Pipeline Log
              </h2>
            </div>

            {dailyCounts.length === 0 ? (
              <p className="py-4 text-xs text-slate-500">
                No pipeline runs recorded for the selected filters yet.
              </p>
            ) : (
              <div className="space-y-2.5">
                {dailyCounts.map((day) => (
                  <div
                    key={day.date}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/60 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/40"
                  >
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-xs font-bold text-slate-900 dark:text-white">
                        {day.date}
                      </span>
                      <span className="rounded-full bg-blue-100 px-2.5 py-0.5 text-xs font-semibold text-blue-800 dark:bg-blue-500/20 dark:text-blue-300">
                        {day.total_runs} total run{day.total_runs === 1 ? "" : "s"}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(day.by_user).map(([uName, cnt]) => (
                        <span
                          key={uName}
                          className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                        >
                          {uName}: <strong>{cnt}</strong>
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Detailed Pipeline Runs Log */}
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <div className="flex items-center gap-2 border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
              <Activity className="h-4.5 w-4.5 text-blue-600 dark:text-blue-400" />
              <h2 className="font-display text-base font-bold text-slate-900 dark:text-white">
                Detailed Pipeline Runs ({runs.length})
              </h2>
            </div>

            {runs.length === 0 ? (
              <div className="px-5 py-8 text-center text-xs text-slate-500">
                No detailed runs match your filters yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-500 dark:bg-slate-900/60 dark:text-slate-400">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Date &amp; Time</th>
                      <th className="px-4 py-3 font-semibold">User</th>
                      <th className="px-4 py-3 font-semibold">Sales Rep</th>
                      <th className="px-4 py-3 font-semibold">Customer</th>
                      <th className="px-4 py-3 font-semibold">Course</th>
                      <th className="px-4 py-3 font-semibold">Domain</th>
                      <th className="px-4 py-3 font-semibold">Status</th>
                      <th className="px-4 py-3 font-semibold">Pipeline ID</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {runs.map((r, idx) => (
                      <tr key={(r.pipeline_id || "") + idx} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                        <td className="whitespace-nowrap px-4 py-2.5 text-slate-600 dark:text-slate-300">
                          {r.created_at ? new Date(r.created_at).toLocaleString() : "—"}
                        </td>
                        <td className="px-4 py-2.5 font-semibold text-slate-900 dark:text-white">
                          {r.user_name || r.user_email}
                        </td>
                        <td className="px-4 py-2.5 text-slate-700 dark:text-slate-300">
                          {r.sales_rep_name || "—"}
                        </td>
                        <td className="px-4 py-2.5 text-slate-700 dark:text-slate-300">
                          {r.customer_name || "—"}
                        </td>
                        <td className="px-4 py-2.5 text-slate-700 dark:text-slate-300">
                          {r.course_name || "—"}
                        </td>
                        <td className="px-4 py-2.5 text-slate-500">{r.domain || "—"}</td>
                        <td className="px-4 py-2.5">
                          <span
                            className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                              r.status === "DONE"
                                ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300"
                                : r.status === "FAILED"
                                ? "bg-red-100 text-red-800 dark:bg-red-500/20 dark:text-red-300"
                                : "bg-blue-100 text-blue-800 dark:bg-blue-500/20 dark:text-blue-300"
                            }`}
                          >
                            {r.status || "—"}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                          {r.pipeline_id?.slice(0, 8)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
};
