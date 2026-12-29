import React, { useEffect, useState } from "react";
import { LineChart as LineChartIcon, Loader2 } from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";
import type { AnalyticsSummaryResponse } from "../types";

interface ExecutiveDashboardPageProps {
  onAnalyzeRep: (repName: string) => void;
}

export const ExecutiveDashboardPage: React.FC<ExecutiveDashboardPageProps> = ({
  onAnalyzeRep,
}) => {
  const [domains, setDomains] = useState<string[]>([]);
  const [domainFilter, setDomainFilter] = useState("ALL");
  const [data, setData] = useState<AnalyticsSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.getDomains().then((r) => setDomains(r.domains)).catch(() => {});
  }, []);

  useEffect(() => {
    setLoading(true);
    api
      .getAnalyticsSummary(domainFilter)
      .then((res) => setData(res))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [domainFilter]);

  if (loading) {
    return (
      <div className="flex min-h-[260px] items-center justify-center rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#101622]">
        <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
      </div>
    );
  }

  const kpis = data?.kpis || {
    total_calls: 0,
    avg_score: 0,
    final_count: 0,
    provisional_count: 0,
    high_sev_count: 0,
    l3_count: 0,
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Executive Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Team-wide QA performance overview powered directly by your archived report logs.
          </p>
        </div>

        <select
          value={domainFilter}
          onChange={(e) => setDomainFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-[#101622] dark:text-slate-100"
        >
          <option value="ALL">All Domains</option>
          {domains.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
          <div className="text-xs font-medium text-slate-500">Total Audited Calls</div>
          <div className="mt-1 font-display text-3xl font-bold tabular-nums text-slate-900 dark:text-white">
            {kpis.total_calls}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
          <div className="text-xs font-medium text-slate-500">Average QA Score</div>
          <div className="mt-1 font-display text-3xl font-bold tabular-nums text-blue-600 dark:text-blue-400">
            {kpis.avg_score}
            <span className="text-base font-medium text-slate-400">/100</span>
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
          <div className="text-xs font-medium text-slate-500">Finalized / Provisional</div>
          <div className="mt-1 font-display text-3xl font-bold tabular-nums text-emerald-600 dark:text-emerald-400">
            {kpis.final_count}
            <span className="text-lg font-medium text-amber-600"> / {kpis.provisional_count}</span>
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
          <div className="text-xs font-medium text-slate-500">High Severity (L2/L3)</div>
          <div className="mt-1 font-display text-3xl font-bold tabular-nums text-red-600 dark:text-red-400">
            {kpis.high_sev_count}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">{kpis.l3_count} L3 critical</div>
        </div>
      </div>

      {kpis.total_calls === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-[#101622]">
          <LineChartIcon className="mx-auto mb-2 h-8 w-8 text-blue-500/60" />
          No archived reports match this filter yet.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <h2 className="mb-4 font-display text-sm font-bold text-slate-900 dark:text-white">
              Average Score Trend
            </h2>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data?.trend || []}>
                  <defs>
                    <linearGradient id="blueScoreFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#2563eb" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#2563eb" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Area
                    type="monotone"
                    dataKey="avg_score"
                    stroke="#2563eb"
                    strokeWidth={2.5}
                    fill="url(#blueScoreFill)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <h2 className="mb-4 font-display text-sm font-bold text-slate-900 dark:text-white">
              Score by Domain
            </h2>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={(data?.domains || []).slice(0, 8)} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <YAxis type="category" dataKey="domain" width={140} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="avg_score" fill="#0284c7" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {data && data.reps.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-[#101622]">
          <div className="border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
            <h2 className="font-display text-sm font-bold text-slate-900 dark:text-white">
              Sales Rep Leaderboard
            </h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500 dark:bg-slate-900/50 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-3 font-semibold">Sales Rep</th>
                  <th className="px-5 py-3 font-semibold">Calls</th>
                  <th className="px-5 py-3 font-semibold">Avg Score</th>
                  <th className="px-5 py-3 font-semibold">Provisional</th>
                  <th className="px-5 py-3 font-semibold">L3</th>
                  <th className="px-5 py-3 text-right font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.reps.map((r) => (
                  <tr key={r.rep_name} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="px-5 py-3 font-semibold text-slate-900 dark:text-white">
                      {r.rep_name}
                    </td>
                    <td className="px-5 py-3 tabular-nums">{r.calls}</td>
                    <td className="px-5 py-3 font-semibold tabular-nums text-blue-600 dark:text-blue-400">
                      {r.avg_score}/100
                    </td>
                    <td className="px-5 py-3 tabular-nums">{r.provisional_count}</td>
                    <td className="px-5 py-3 tabular-nums text-red-600 dark:text-red-400">
                      {r.l3_count}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => onAnalyzeRep(r.rep_name)}
                        className="font-semibold text-blue-600 hover:text-blue-700 dark:text-blue-400"
                      >
                        Analyze Rep
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
