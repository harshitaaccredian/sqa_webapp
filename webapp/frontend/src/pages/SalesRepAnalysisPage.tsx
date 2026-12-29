// import React, { useEffect, useMemo, useState } from "react";
// import {
//   AlertCircle,
//   AlertTriangle,
//   Download,
//   FileUp,
//   Loader2,
//   Play,
//   Upload,
// } from "lucide-react";
// import {
//   Bar,
//   BarChart,
//   CartesianGrid,
//   Line,
//   LineChart,
//   ResponsiveContainer,
//   Tooltip,
//   XAxis,
//   YAxis,
// } from "recharts";
// import { api } from "../api/client";
// import type { SalesRep } from "../types";

// interface SalesRepAnalysisPageProps {
//   initialRepName?: string | null;
//   onOpenReport?: (pipelineId: string) => void;
// }

// interface NumberRow {
//   label: string;
//   current: number | string | null;
//   previous: number | string | null;
//   trend: string;
//   benchmark_1: number | string | null;
//   team: number | string | null;
//   current_sub?: string;
//   previous_sub?: string;
//   unit?: string;
// }

// /** A point in a call the manager can go and listen to. */
// type Moment<T> = T & { customer?: string; call_date?: string; time?: string };

// interface RepReportData {
//   mode: string;
//   rep_name: string;
//   rep_id: string;
//   period_label: string;
//   previous_period_label: string;
//   calls_analysed: number;
//   previous_calls_analysed: number;
//   early_signal: boolean;
//   is_strong_rep: boolean;
//   current_stats: Record<string, any>;
//   previous_stats: Record<string, any>;
//   team_stats: Record<string, any>;
//   benchmark_summary?: {
//     label: string;
//     course_name: string;
//     methodology_pct: number | null;
//     compliance_avg: number | null;
//     rep_talk_ratio_pct: number | null;
//   } | null;
//   numbers_table: {
//     results: NumberRow[];
//     habits: NumberRow[];
//   };
//   weekly_series: {
//     week_start: string;
//     label: string;
//     period: string;
//     total_calls: number;
//     fee_calls: number;
//     reached_fee_pct: number;
//     committed_count: number;
//     committed_after_fee_pct: number;
//     need_confirmed_count: number;
//     need_confirmed_pct: number;
//     discovery_talk_ratio_pct: number;
//     methodology_pct: number;
//   }[];
//   /** One row per call, for the graphs. */
//   call_series?: {
//     customer: string;
//     call_date: string;
//     outcome: string;
//     methodology_pct: number | null;
//     rep_talk_ratio_pct: number | null;
//   }[];
//   compliance_issues: {
//     severity: string;
//     category: string;
//     count: number;
//     examples: {
//       customer: string;
//       call_date: string;
//       timestamp: string;
//       quote: string;
//     }[];
//   }[];
//   narrative: {
//     /** Set by the backend only when the AI wrote this text. */
//     ai_generated?: boolean;
//     ai_error?: string;
//     headline: string;
//     summary: string;
//     strengths?: Moment<{ title: string; explanation: string; listen_for?: string }>[];
//     trend?: string;
//     holding_back?: {
//       title: string;
//       explanation: string;
//       evidence?: Moment<{ quote?: string }>[];
//       why_it_costs_sales?: string;
//     }[];
//     call_by_call?: Moment<{
//       outcome: string;
//       what_happened: string;
//       turning_point?: string;
//       what_to_do_differently?: string;
//     }>[];
//     benchmark_comparison?: {
//       step: string;
//       benchmark_did: string;
//       rep_did: string;
//       lesson: string;
//     }[];
//     recordings?: Moment<{ what_to_listen_for: string }>[];
//     actions?: { focus: string; now: string; say_instead: string; target: string }[];
//     one_to_one?: string[];
//   };
// }

// /** Return the ISO date (YYYY-MM-DD) of the Monday for the given date. */
// function getMondayIso(d: Date): string {
//   const copy = new Date(d);
//   const day = copy.getDay(); // 0=Sun..6=Sat
//   const diff = copy.getDate() - day + (day === 0 ? -6 : 1);
//   copy.setDate(diff);
//   // Build from local parts: toISOString() is UTC and turns an IST Monday into Sunday.
//   const pad = (n: number) => String(n).padStart(2, "0");
//   return `${copy.getFullYear()}-${pad(copy.getMonth() + 1)}-${pad(copy.getDate())}`;
// }

// /** Strip embedded base64 audio data URIs from HTML files in the browser before upload. */
// function stripAudioFromHtml(html: string): string {
//   return html.replace(/data:audio\/[^;"'\s)]+;base64,[A-Za-z0-9+/=\s]+/gi, "");
// }

// function fmtCell(val: number | string | null | undefined, unit = "%"): string {
//   if (val === null || val === undefined || val === "") return "—";
//   if (typeof val === "string") return val;
//   return unit === "/40" ? `${val}/40` : unit === "%" ? `${val}%` : String(val);
// }

// /** 2026-12-03 -> 3 Dec */
// function fmtDate(iso?: string): string {
//   if (!iso) return "";
//   const d = new Date(iso.slice(0, 10) + "T00:00:00");
//   return isNaN(d.getTime())
//     ? iso
//     : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
// }

// /** 00:08:48 -> 08:48 */
// function fmtTime(t?: string): string {
//   return (t || "").replace(/^00:(?=\d\d:\d\d$)/, "");
// }

// function where(m: { customer?: string; call_date?: string; time?: string }): string {
//   const who = [m.customer, fmtDate(m.call_date)].filter(Boolean).join(", ");
//   return m.time ? `${who} at ${fmtTime(m.time)}` : who;
// }

// function TrendBadge({ row }: { row: NumberRow }) {
//   if (row.previous === null || row.current === null || !row.trend)
//     return <span className="text-slate-400">—</span>;
//   if (row.trend === "Better")
//     return <span className="whitespace-nowrap font-semibold text-emerald-700">▲ Better</span>;
//   if (row.trend === "Worse")
//     return <span className="whitespace-nowrap font-semibold text-red-700">▼ Worse</span>;
//   return <span className="text-slate-500">Level</span>;
// }

// function Section({ title, children }: { title: string; children: React.ReactNode }) {
//   return (
//     <section className="space-y-3">
//       <h3 className="font-display text-xl font-bold tracking-tight text-slate-950">{title}</h3>
//       {children}
//     </section>
//   );
// }

// function NumbersTable({ report }: { report: RepReportData }) {
//   const hasPrevious = report.previous_calls_analysed > 0;
//   const groups: [string, NumberRow[]][] = [
//     ["Results", report.numbers_table.results],
//     ["Script, intent checks and rebuttals", report.numbers_table.habits],
//   ];
//   const rows = groups.flatMap(([, r]) => r);
//   const filled = (v: number | string | null) => v !== null && v !== undefined && v !== "";
//   const hasBenchmark = rows.some((r) => filled(r.benchmark_1));
//   const hasTeam = rows.some((r) => filled(r.team));
//   const cols = 2 + (hasPrevious ? 2 : 0) + (hasBenchmark ? 1 : 0) + (hasTeam ? 1 : 0);
//   return (
//     <div className="overflow-x-auto">
//       <table className="w-full border-collapse text-left text-sm">
//         <thead>
//           <tr className="border-b border-slate-300 text-xs text-slate-600">
//             <th className="py-2 pr-3 font-semibold">Metric</th>
//             {hasPrevious && <th className="px-2 py-2 font-semibold">Previous</th>}
//             <th className="px-2 py-2 font-semibold">This period</th>
//             {hasPrevious && <th className="px-2 py-2 font-semibold">Trend</th>}
//             {hasBenchmark && <th className="px-2 py-2 font-semibold">Benchmark</th>}
//             {hasTeam && <th className="py-2 pl-2 font-semibold">Team</th>}
//           </tr>
//         </thead>
//         <tbody className="divide-y divide-slate-200">
//           {groups.map(([name, rows]) => (
//             <React.Fragment key={name}>
//               <tr>
//                 <td colSpan={cols} className="pb-1 pt-4 text-xs font-bold text-blue-700">
//                   {name}
//                 </td>
//               </tr>
//               {rows.map((row) => (
//                 <tr key={row.label} className="align-top">
//                   <td className="py-2 pr-3 font-medium text-slate-900">{row.label}</td>
//                   {hasPrevious && (
//                     <td className="px-2 py-2 tabular-nums">
//                       {fmtCell(row.previous, row.unit)}
//                       {row.previous !== null && row.previous_sub && (
//                         <div className="text-xs text-slate-500">{row.previous_sub}</div>
//                       )}
//                     </td>
//                   )}
//                   <td className="px-2 py-2 font-semibold tabular-nums">
//                     {fmtCell(row.current, row.unit)}
//                     {row.current !== null && row.current_sub && (
//                       <div className="text-xs font-normal text-slate-500">{row.current_sub}</div>
//                     )}
//                   </td>
//                   {hasPrevious && (
//                     <td className="px-2 py-2">
//                       <TrendBadge row={row} />
//                     </td>
//                   )}
//                   {hasBenchmark && (
//                     <td className="px-2 py-2 tabular-nums">{fmtCell(row.benchmark_1, row.unit)}</td>
//                   )}
//                   {hasTeam && (
//                     <td className="py-2 pl-2 tabular-nums text-slate-600">
//                       {fmtCell(row.team, row.unit)}
//                     </td>
//                   )}
//                 </tr>
//               ))}
//             </React.Fragment>
//           ))}
//         </tbody>
//       </table>
//     </div>
//   );
// }

// interface BarRow {
//   label: string;
//   value: number | null | undefined;
//   text: string;
//   muted?: boolean;
// }

// function BarList({
//   title,
//   rows,
//   mark,
//   note,
// }: {
//   title: string;
//   rows: BarRow[];
//   mark?: number | null;
//   note?: string;
// }) {
//   return (
//     <figure className="rounded-xl border border-slate-200 p-4">
//       <figcaption className="mb-3 text-sm font-bold text-slate-900">{title}</figcaption>
//       <div className="space-y-2.5">
//         {rows.map((r, i) => (
//           <div key={i} className="flex items-center gap-3 text-sm">
//             <span className="w-32 shrink-0 leading-tight text-slate-700">{r.label}</span>
//             <span className="relative h-4 flex-1 rounded-sm bg-slate-100">
//               <span
//                 className={`absolute inset-y-0 left-0 rounded-sm ${r.muted ? "bg-slate-400" : "bg-blue-600"}`}
//                 style={{ width: `${Math.max(0, Math.min(100, r.value ?? 0))}%` }}
//               />
//               {mark != null && (
//                 <span className="absolute -inset-y-1 w-0.5 bg-slate-900" style={{ left: `${mark}%` }} />
//               )}
//             </span>
//             <span className="w-16 shrink-0 text-xs font-semibold tabular-nums text-slate-900">
//               {r.text}
//             </span>
//           </div>
//         ))}
//       </div>
//       {note && <p className="mt-3 text-xs text-slate-500">{note}</p>}
//     </figure>
//   );
// }

// /** Graphs that still say something with a handful of calls. */
// function Graphs({ report }: { report: RepReportData }) {
//   const st = report.current_stats;
//   const calls = report.call_series || [];
//   const perCall = calls.length > 0 && calls.length <= 12; // beyond that, the weekly graphs take over
//   const benchmark = report.benchmark_summary?.methodology_pct;
//   const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v)}%`);
//   const label = (c: { customer: string; call_date: string }) =>
//     [c.customer, fmtDate(c.call_date)].filter(Boolean).join(", ");
//   const total: number = st.total_calls || 0;
//   const checks: [string, string, string][] = [
//     ["Need confirmed", "need_confirmed_count", "need_confirmed_known"],
//     ["Fit checked before the fee", "fit_before_fee_count", "fit_before_fee_known"],
//     ["Budget asked", "budget_asked_count", "budget_asked_known"],
//     ["Objections resolved", "objections_resolved", "objections_total"],
//   ];
//   const known = checks.filter(([, , of]) => st[of] > 0);
//   if (!perCall && !total) return null;

//   return (
//     <Section title="The calls at a glance">
//       <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
//         {perCall && (
//           <BarList
//             title="Methodology score on each call"
//             rows={calls.map((c) => ({
//               label: label(c),
//               value: c.methodology_pct,
//               text: pct(c.methodology_pct),
//               muted: c.outcome !== "Committed",
//             }))}
//             mark={benchmark}
//             note={`Blue: committed. Grey: did not.${benchmark != null ? ` Line: benchmark call, ${pct(benchmark)}.` : ""
//               }`}
//           />
//         )}
//         {perCall && (
//           <BarList
//             title="Rep’s share of the talking on each call"
//             rows={calls.map((c) => ({
//               label: label(c),
//               value: c.rep_talk_ratio_pct,
//               text: c.rep_talk_ratio_pct == null ? "Not measured" : pct(c.rep_talk_ratio_pct),
//             }))}
//             mark={60}
//             note="Line: 60% limit."
//           />
//         )}
//         {total > 0 && (
//           <BarList
//             title="How far the calls got"
//             rows={(
//               [
//                 ["Calls analysed", total],
//                 ["Reached the fee", st.fee_calls || 0],
//                 ["Committed", st.committed_count || 0],
//               ] as [string, number][]
//             ).map(([name, v]) => ({ label: name, value: (100 * v) / total, text: String(v) }))}
//           />
//         )}
//         {known.length > 0 && (
//           <BarList
//             title="How often each check was done"
//             rows={known.map(([name, done, of]) => ({
//               label: name,
//               value: (100 * (st[done] || 0)) / st[of],
//               text: `${st[done] || 0} of ${st[of]}`,
//             }))}
//           />
//         )}
//       </div>
//     </Section>
//   );
// }

// function WeeklyChart({ title, children }: { title: string; children: React.ReactElement }) {
//   return (
//     <div className="rounded-xl border border-slate-200 p-4">
//       <div className="mb-2 text-sm font-bold text-slate-900">{title}</div>
//       <div className="h-44 w-full">
//         <ResponsiveContainer width="100%" height="100%">
//           {children}
//         </ResponsiveContainer>
//       </div>
//     </div>
//   );
// }

// function RepReport({ report }: { report: RepReportData }) {
//   const n = report.narrative;
//   const first = report.rep_name.split(" ")[0];
//   const strengths = n.strengths || [];
//   const gaps = n.holding_back || [];
//   const calls = n.call_by_call || [];
//   const comparison = n.benchmark_comparison || [];
//   const actions = n.actions || [];
//   const recordings = n.recordings || [];
//   const oneToOne = n.one_to_one || [];
//   const serious = report.compliance_issues.filter((c) => /L[23]/.test(c.severity));
//   const minor = report.compliance_issues.length - serious.length;
//   // Two points are not a trend. "The calls at a glance" covers shorter periods.
//   const showWeekly = report.weekly_series.length >= 3;

//   return (
//     <article className="rep-report-sheet mx-auto max-w-[960px] overflow-hidden rounded-2xl border border-slate-200 bg-white text-slate-900 shadow-sm">
//       <div className="bg-slate-950 px-5 py-3.5 text-white sm:px-8">
//         <span className="font-display text-sm font-bold tracking-tight">Sales Rep Analysis</span>
//       </div>

//       <div className="space-y-9 p-5 text-[15px] leading-relaxed sm:p-8">
//         <header className="space-y-3">
//           <p className="text-sm text-slate-500">
//             {report.rep_name}. {report.period_label}
//             {report.previous_calls_analysed > 0
//               ? `, compared with ${report.previous_period_label}`
//               : ""}
//             . {report.calls_analysed} call{report.calls_analysed === 1 ? "" : "s"} analysed.
//           </p>
//           <h2 className="font-display text-3xl font-extrabold leading-tight tracking-tight text-slate-950">
//             {n.headline}
//           </h2>
//           <p className="text-base text-slate-700">{n.summary}</p>
//         </header>

//         {strengths.length > 0 && (
//           <Section title={`What ${first} is doing well`}>
//             {strengths.map((s, i) => (
//               <div key={i} className="rounded-xl bg-emerald-50 px-5 py-4">
//                 <h4 className="font-bold text-emerald-900">{s.title}</h4>
//                 <p className="mt-1 text-slate-700">{s.explanation}</p>
//                 <p className="mt-2 text-sm text-slate-600">
//                   <strong className="text-slate-900">Hear it:</strong> {where(s)}
//                   {s.listen_for ? `. ${s.listen_for}` : ""}
//                 </p>
//               </div>
//             ))}
//           </Section>
//         )}

//         {n.trend && (
//           <Section title={`Is ${first} improving?`}>
//             <p className="text-slate-700">{n.trend}</p>
//           </Section>
//         )}

//         <Graphs report={report} />

//         {gaps.length > 0 && (
//           <Section title={`What is holding ${first} back`}>
//             <div className="space-y-6">
//               {gaps.map((g, i) => (
//                 <div key={i} className="space-y-2">
//                   <h4 className="font-bold text-slate-950">
//                     {i + 1}. {g.title}
//                   </h4>
//                   <p className="text-slate-700">{g.explanation}</p>
//                   {(g.evidence || []).map((ev, k) => (
//                     <div key={k} className="rounded-lg bg-slate-100 px-4 py-2.5 text-sm">
//                       {ev.quote && <p className="text-slate-900">“{ev.quote}”</p>}
//                       <p className="text-slate-600">{where(ev)}</p>
//                     </div>
//                   ))}
//                   {g.why_it_costs_sales && (
//                     <p className="text-slate-700">
//                       <strong className="text-slate-950">Why it costs sales:</strong>{" "}
//                       {g.why_it_costs_sales}
//                     </p>
//                   )}
//                 </div>
//               ))}
//             </div>
//           </Section>
//         )}

//         {calls.length > 0 && (
//           <Section title="What happened on each call">
//             <div className="divide-y divide-slate-200 border-y border-slate-200">
//               {calls.map((c, i) => (
//                 <div key={i} className="space-y-2 py-5">
//                   <div className="flex flex-wrap items-baseline justify-between gap-2">
//                     <h4 className="font-bold text-slate-950">
//                       {[c.customer, fmtDate(c.call_date)].filter(Boolean).join(", ")}
//                     </h4>
//                     <span className="text-sm font-semibold text-slate-600">{c.outcome}</span>
//                   </div>
//                   <p className="text-slate-700">{c.what_happened}</p>
//                   {c.turning_point && (
//                     <p className="text-slate-700">
//                       <strong className="text-slate-950">
//                         Turning point{c.time ? ` (${fmtTime(c.time)})` : ""}:
//                       </strong>{" "}
//                       {c.turning_point}
//                     </p>
//                   )}
//                   {c.what_to_do_differently && (
//                     <p className="text-slate-700">
//                       <strong className="text-slate-950">Next time:</strong>{" "}
//                       {c.what_to_do_differently}
//                     </p>
//                   )}
//                 </div>
//               ))}
//             </div>
//           </Section>
//         )}

//         {serious.length > 0 && (
//           <section className="rounded-xl bg-red-50 p-5">
//             <h3 className="flex items-center gap-2 font-bold text-red-800">
//               <AlertTriangle className="h-4 w-4" />
//               Compliance issues to fix now
//             </h3>
//             <ul className="mt-3 space-y-3 text-sm">
//               {serious.slice(0, 4).map((ci, i) => (
//                 <li key={i}>
//                   <strong>{ci.category}</strong> ({ci.severity === "L3" ? "critical" : "major"},{" "}
//                   {ci.count} time{ci.count === 1 ? "" : "s"})
//                   {ci.examples.slice(0, 2).map((ex, k) => (
//                     <div key={k} className="mt-1 text-slate-700">
//                       {ex.quote ? `“${ex.quote}” ` : ""}
//                       {where({ customer: ex.customer, call_date: ex.call_date, time: ex.timestamp })}
//                     </div>
//                   ))}
//                 </li>
//               ))}
//             </ul>
//           </section>
//         )}

//         {comparison.length > 0 && (
//           <Section title={`The benchmark call next to ${first}’s calls`}>
//             <div className="overflow-x-auto">
//               <table className="w-full min-w-[640px] border-collapse text-left text-sm">
//                 <thead>
//                   <tr className="border-b border-slate-300 text-xs text-slate-600">
//                     <th className="w-[16%] py-2 pr-3 font-semibold">Step</th>
//                     <th className="w-[28%] px-3 py-2 font-semibold">Benchmark</th>
//                     <th className="w-[28%] px-3 py-2 font-semibold">{first}</th>
//                     <th className="w-[28%] py-2 pl-3 font-semibold">Lesson</th>
//                   </tr>
//                 </thead>
//                 <tbody className="divide-y divide-slate-200">
//                   {comparison.map((r, i) => (
//                     <tr key={i} className="align-top">
//                       <td className="py-3 pr-3 font-semibold text-slate-900">{r.step}</td>
//                       <td className="px-3 py-3">{r.benchmark_did}</td>
//                       <td className="px-3 py-3">{r.rep_did}</td>
//                       <td className="py-3 pl-3 text-slate-600">{r.lesson}</td>
//                     </tr>
//                   ))}
//                 </tbody>
//               </table>
//             </div>
//           </Section>
//         )}

//         {actions.length > 0 && (
//           <Section title="What to work on next">
//             <div className="overflow-x-auto">
//               <table className="w-full min-w-[640px] border-collapse text-left text-sm">
//                 <thead>
//                   <tr className="border-b border-slate-300 text-xs text-slate-600">
//                     <th className="w-[20%] py-2 pr-3 font-semibold">Focus</th>
//                     <th className="w-[26%] px-3 py-2 font-semibold">What happens now</th>
//                     <th className="w-[32%] px-3 py-2 font-semibold">What to say instead</th>
//                     <th className="w-[22%] py-2 pl-3 font-semibold">Target</th>
//                   </tr>
//                 </thead>
//                 <tbody className="divide-y divide-slate-200">
//                   {actions.map((a, i) => (
//                     <tr key={i} className="align-top">
//                       <td className="py-3 pr-3 font-semibold text-slate-900">
//                         {i + 1}. {a.focus}
//                       </td>
//                       <td className="px-3 py-3">{a.now}</td>
//                       <td className="px-3 py-3">{a.say_instead}</td>
//                       <td className="py-3 pl-3">{a.target}</td>
//                     </tr>
//                   ))}
//                 </tbody>
//               </table>
//             </div>
//           </Section>
//         )}

//         {recordings.length > 0 && (
//           <Section title="Recordings to listen to">
//             <ul className="space-y-3">
//               {recordings.map((rec, i) => (
//                 <li key={i} className="flex gap-4">
//                   <span className="w-14 shrink-0 text-lg font-bold tabular-nums text-blue-700">
//                     {fmtTime(rec.time)}
//                   </span>
//                   <span className="text-slate-700">
//                     <strong className="text-slate-950">
//                       {[rec.customer, fmtDate(rec.call_date)].filter(Boolean).join(", ")}.
//                     </strong>{" "}
//                     {rec.what_to_listen_for}
//                   </span>
//                 </li>
//               ))}
//             </ul>
//           </Section>
//         )}

//         {oneToOne.length > 0 && (
//           <Section title="How to run the next one-to-one">
//             <ol className="list-decimal space-y-1.5 pl-5 text-slate-700">
//               {oneToOne.map((step, i) => (
//                 <li key={i}>{step}</li>
//               ))}
//             </ol>
//           </Section>
//         )}

//         <Section title="The numbers behind this">
//           <NumbersTable report={report} />
//         </Section>

//         {showWeekly && (
//           <Section title="Week by week">
//             <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
//               <WeeklyChart title="Commitments after the fee">
//                 <BarChart data={report.weekly_series}>
//                   <CartesianGrid vertical={false} stroke="#e2e8f0" />
//                   <XAxis dataKey="label" tick={{ fontSize: 12 }} />
//                   <YAxis tick={{ fontSize: 12 }} allowDecimals={false} width={28} />
//                   <Tooltip />
//                   <Bar name="Committed" dataKey="committed_count" fill="#2563eb" radius={[4, 4, 0, 0]} />
//                 </BarChart>
//               </WeeklyChart>
//               <WeeklyChart title="Rep’s share of the talking in discovery (%)">
//                 <LineChart data={report.weekly_series}>
//                   <CartesianGrid vertical={false} stroke="#e2e8f0" />
//                   <XAxis dataKey="label" tick={{ fontSize: 12 }} />
//                   <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} width={32} />
//                   <Tooltip />
//                   <Line name="Talk ratio" dataKey="discovery_talk_ratio_pct" stroke="#2563eb" strokeWidth={2} dot={{ r: 4 }} />
//                 </LineChart>
//               </WeeklyChart>
//             </div>
//           </Section>
//         )}

//         <p className="border-t border-slate-200 pt-4 text-sm text-slate-500">
//           “Committed” means the customer agreed to the next step on the call. It doesn’t mean they
//           enrolled.
//           {minor > 0
//             ? ` ${minor} minor compliance note${minor === 1 ? " is" : "s are"} in the individual call reports.`
//             : ""}
//         </p>
//       </div>
//     </article>
//   );
// }

// export const SalesRepAnalysisPage: React.FC<SalesRepAnalysisPageProps> = ({
//   initialRepName,
// }) => {
//   const [option, setOption] = useState<"rep" | "upload">("rep");

//   // Option A controls
//   const [reps, setReps] = useState<SalesRep[]>([]);
//   const [repQuery, setRepQuery] = useState(initialRepName || "");
//   const [startMonday, setStartMonday] = useState(() => {
//     const d = new Date();
//     d.setDate(d.getDate() - 21); // default 4 full weeks ending this week
//     return getMondayIso(d);
//   });
//   const [numWeeks, setNumWeeks] = useState(4);
//   const [optionAFiles, setOptionAFiles] = useState<File[]>([]);
//   const [countLoading, setCountLoading] = useState(false);
//   const [reportCounts, setReportCounts] = useState<{
//     selected_count: number;
//     previous_count: number;
//   } | null>(null);

//   // Option B controls
//   const [uploadedFiles, setUploadedFiles] = useState<File[]>([]);
//   const [isDragging, setIsDragging] = useState(false);

//   // Results state
//   const [loading, setLoading] = useState(false);
//   const [downloadingPdf, setDownloadingPdf] = useState(false);
//   const [error, setError] = useState<string | null>(null);
//   const [noDataMsg, setNoDataMsg] = useState<string | null>(null);
//   const [reports, setReports] = useState<RepReportData[]>([]);
//   const [activeReportIdx, setActiveReportIdx] = useState(0);

//   useEffect(() => {
//     api
//       .getSalesReps()
//       .then((res) => setReps(res.reps || []))
//       .catch(() => { });
//   }, []);

//   const matchedRep = useMemo(() => {
//     const q = repQuery.trim().toLowerCase();
//     return reps.find(
//       (r) => r.name.toLowerCase() === q || r.rep_id.toLowerCase() === q
//     );
//   }, [reps, repQuery]);

//   // Live preview of how many DB reports match the selected rep & week window
//   useEffect(() => {
//     const repId = matchedRep?.rep_id || repQuery.trim();
//     if (option !== "rep" || !repId || !startMonday) {
//       setReportCounts(null);
//       return;
//     }
//     let cancelled = false;
//     const t = window.setTimeout(() => {
//       setCountLoading(true);
//       api
//         .getRepAnalysisCount({
//           rep_id: repId,
//           start_date: startMonday,
//           num_weeks: numWeeks,
//         })
//         .then((res) => {
//           if (!cancelled) setReportCounts(res);
//         })
//         .catch(() => {
//           if (!cancelled) setReportCounts(null);
//         })
//         .finally(() => {
//           if (!cancelled) setCountLoading(false);
//         });
//     }, 250);
//     return () => {
//       cancelled = true;
//       window.clearTimeout(t);
//     };
//   }, [option, matchedRep, repQuery, startMonday, numWeeks]);

//   const weekEndLabel = useMemo(() => {
//     if (!startMonday) return "";
//     const s = new Date(startMonday + "T00:00:00");
//     const e = new Date(s);
//     e.setDate(s.getDate() + numWeeks * 7 - 1);
//     return `${s.toLocaleDateString(undefined, { day: "numeric", month: "short" })} – ${e.toLocaleDateString(
//       undefined,
//       { day: "numeric", month: "short", year: "numeric" }
//     )}`;
//   }, [startMonday, numWeeks]);

//   const handleRunOptionA = async (e: React.FormEvent) => {
//     e.preventDefault();
//     setError(null);
//     setNoDataMsg(null);
//     setReports([]);
//     const repId = matchedRep?.rep_id || repQuery.trim();
//     const repName = matchedRep?.name || repQuery.trim();
//     if (!repId) {
//       setError("Please select or type a sales rep.");
//       return;
//     }
//     setLoading(true);
//     try {
//       let res: any;
//       if (optionAFiles.length > 0) {
//         const cleanedFiles: File[] = [];
//         for (const f of optionAFiles) {
//           const text = await f.text();
//           cleanedFiles.push(
//             new File([stripAudioFromHtml(text)], f.name, { type: "text/html" })
//           );
//         }
//         res = await api.runRepAnalysisByRepWithUploads({
//           rep_id: repId,
//           rep_name: repName,
//           start_date: startMonday,
//           num_weeks: numWeeks,
//           files: cleanedFiles,
//         });
//       } else {
//         res = await api.runRepAnalysisByRep({
//           rep_id: repId,
//           rep_name: repName,
//           start_date: startMonday,
//           num_weeks: numWeeks,
//         });
//       }
//       if (res.no_data) {
//         setNoDataMsg(
//           res.message ||
//           "No data available for this rep in this period. Upload the HTML reports to analyse them."
//         );
//       } else {
//         setReports(res.reports || []);
//         setActiveReportIdx(0);
//       }
//     } catch (err) {
//       setError(err instanceof Error ? err.message : "Failed to generate report.");
//     } finally {
//       setLoading(false);
//     }
//   };

//   const addHtmlFiles = (fileList: FileList | null) => {
//     if (!fileList) return;
//     const valid = Array.from(fileList).filter((f) =>
//       /\.(html|htm)$/i.test(f.name)
//     );
//     if (valid.length === 0) {
//       setError("Please upload HTML report files (.html / .htm).");
//       return;
//     }
//     setError(null);
//     setUploadedFiles((prev) => {
//       const existing = new Set(prev.map((p) => p.name + p.size));
//       return [...prev, ...valid.filter((v) => !existing.has(v.name + v.size))];
//     });
//   };

//   const handleRunOptionB = async () => {
//     setError(null);
//     setNoDataMsg(null);
//     setReports([]);
//     if (uploadedFiles.length === 0) {
//       setError("Please upload one or more HTML reports.");
//       return;
//     }
//     setLoading(true);
//     try {
//       // Strip embedded base64 audio in the browser before uploading
//       const cleanedFiles: File[] = [];
//       for (const f of uploadedFiles) {
//         const text = await f.text();
//         const stripped = stripAudioFromHtml(text);
//         cleanedFiles.push(new File([stripped], f.name, { type: "text/html" }));
//       }
//       const res = await api.runRepAnalysisFromUploads(cleanedFiles);
//       setReports(res.reports || []);
//       setActiveReportIdx(0);
//     } catch (err) {
//       setError(err instanceof Error ? err.message : "Failed to analyse uploaded reports.");
//     } finally {
//       setLoading(false);
//     }
//   };

//   const activeReport = reports[activeReportIdx] || null;
//   const aiWritten = activeReport?.narrative.ai_generated === true;

//   return (
//     <div className="space-y-6">
//       {/* Controls header (hidden when printing PDF) */}
//       <div className="no-print space-y-5">
//         <div className="flex flex-wrap items-center justify-between gap-3">
//           <div>
//             <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
//               Sales Rep Analysis
//             </h1>
//             <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
//               Analyse a rep across full Monday–Sunday weeks or upload HTML reports directly.
//             </p>
//           </div>

//           <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm dark:border-slate-700 dark:bg-[#101622]">
//             <button
//               type="button"
//               onClick={() => {
//                 setOption("rep");
//                 setError(null);
//               }}
//               className={`rounded-lg px-4 py-2 text-xs font-semibold transition-colors ${option === "rep"
//                   ? "bg-blue-600 text-white shadow-sm"
//                   : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
//                 }`}
//             >
//               A. Analyse a rep
//             </button>
//             <button
//               type="button"
//               onClick={() => {
//                 setOption("upload");
//                 setError(null);
//               }}
//               className={`rounded-lg px-4 py-2 text-xs font-semibold transition-colors ${option === "upload"
//                   ? "bg-blue-600 text-white shadow-sm"
//                   : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
//                 }`}
//             >
//               B. Analyse uploaded reports
//             </button>
//           </div>
//         </div>

//         {/* Option A panel */}
//         {option === "rep" ? (
//           <form
//             onSubmit={handleRunOptionA}
//             className="grid grid-cols-1 gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-12 dark:border-slate-800 dark:bg-[#101622]"
//           >
//             <div className="md:col-span-4">
//               <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
//                 Sales Rep
//               </label>
//               <input
//                 type="text"
//                 list="rep-analysis-datalist"
//                 value={repQuery}
//                 onChange={(e) => setRepQuery(e.target.value)}
//                 placeholder="Type to search or pick a rep…"
//                 className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
//               />
//               <datalist id="rep-analysis-datalist">
//                 {reps.map((r) => (
//                   <option key={r.rep_id} value={r.name}>
//                     {r.rep_id}
//                   </option>
//                 ))}
//               </datalist>
//             </div>

//             <div className="md:col-span-3">
//               <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
//                 Start Week (Monday)
//               </label>
//               <input
//                 type="date"
//                 value={startMonday}
//                 max={getMondayIso(new Date())}
//                 onChange={(e) => {
//                   if (e.target.value) {
//                     setStartMonday(getMondayIso(new Date(e.target.value + "T00:00:00")));
//                   }
//                 }}
//                 className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
//               />
//             </div>

//             <div className="md:col-span-3">
//               <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
//                 Duration ({weekEndLabel})
//               </label>
//               <select
//                 value={numWeeks}
//                 onChange={(e) => setNumWeeks(Number(e.target.value))}
//                 className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
//               >
//                 <option value={1}>1 week (Mon–Sun)</option>
//                 <option value={2}>2 weeks</option>
//                 <option value={3}>3 weeks</option>
//                 <option value={4}>4 weeks</option>
//                 <option value={6}>6 weeks</option>
//                 <option value={8}>8 weeks</option>
//               </select>
//             </div>

//             <div className="flex items-end md:col-span-2">
//               <button
//                 type="submit"
//                 disabled={loading}
//                 className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:opacity-50"
//               >
//                 {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
//                 Generate report
//               </button>
//             </div>

//             {/* Live count bar + inline HTML upload inside Option A */}
//             <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3 md:col-span-12 dark:border-slate-800">
//               <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
//                 {countLoading ? (
//                   <span className="inline-flex items-center gap-1.5 text-slate-500">
//                     <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
//                     Counting matching reports…
//                   </span>
//                 ) : reportCounts ? (
//                   <>
//                     <span className="inline-flex items-center rounded-full bg-blue-50 px-2.5 py-1 font-semibold text-blue-700 dark:bg-blue-500/15 dark:text-blue-300">
//                       {reportCounts.selected_count + optionAFiles.length} report
//                       {reportCounts.selected_count + optionAFiles.length === 1 ? "" : "s"} will be
//                       analysed
//                     </span>
//                     <span className="text-slate-500 dark:text-slate-400">
//                       ({reportCounts.selected_count} from database
//                       {optionAFiles.length > 0 ? ` + ${optionAFiles.length} uploaded` : ""} ·{" "}
//                       {reportCounts.previous_count} in previous window)
//                     </span>
//                   </>
//                 ) : (
//                   <span className="text-slate-400">
//                     Select a sales rep to see how many reports match this window.
//                   </span>
//                 )}
//               </div>

//               <div className="flex flex-wrap items-center gap-2">
//                 {optionAFiles.map((f, idx) => (
//                   <span
//                     key={f.name + idx}
//                     className="inline-flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-800 dark:border-blue-800 dark:bg-blue-500/15 dark:text-blue-300"
//                   >
//                     <FileUp className="h-3 w-3" />
//                     {f.name}
//                     <button
//                       type="button"
//                       onClick={() =>
//                         setOptionAFiles((prev) => prev.filter((_, i) => i !== idx))
//                       }
//                       className="ml-0.5 font-bold text-blue-600 hover:text-red-600"
//                     >
//                       ×
//                     </button>
//                   </span>
//                 ))}
//                 <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-dashed border-blue-300 bg-blue-50/50 px-3 py-1.5 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-50 dark:border-blue-700 dark:bg-blue-500/10 dark:text-blue-300">
//                   <Upload className="h-3.5 w-3.5" />
//                   Upload HTML reports
//                   <input
//                     type="file"
//                     multiple
//                     accept=".html,.htm"
//                     className="hidden"
//                     onChange={(e) => {
//                       const files = e.target.files;
//                       if (!files) return;
//                       const valid = Array.from(files).filter((f) => /\.(html|htm)$/i.test(f.name));
//                       if (valid.length === 0) {
//                         setError("Please upload HTML report files (.html / .htm).");
//                         return;
//                       }
//                       setError(null);
//                       setOptionAFiles((prev) => {
//                         const existing = new Set(prev.map((p) => p.name + p.size));
//                         return [...prev, ...valid.filter((v) => !existing.has(v.name + v.size))];
//                       });
//                       e.target.value = "";
//                     }}
//                   />
//                 </label>
//               </div>
//             </div>
//           </form>
//         ) : (
//           /* Option B panel */
//           <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
//             <label
//               onDragEnter={(e) => {
//                 e.preventDefault();
//                 setIsDragging(true);
//               }}
//               onDragOver={(e) => {
//                 e.preventDefault();
//                 setIsDragging(true);
//               }}
//               onDragLeave={(e) => {
//                 e.preventDefault();
//                 setIsDragging(false);
//               }}
//               onDrop={(e) => {
//                 e.preventDefault();
//                 setIsDragging(false);
//                 addHtmlFiles(e.dataTransfer.files);
//               }}
//               className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-9 text-center transition-colors ${isDragging
//                   ? "border-blue-500 bg-blue-50 dark:bg-blue-500/15"
//                   : "border-slate-200 bg-slate-50/70 hover:border-blue-400 hover:bg-blue-50/40 dark:border-slate-700 dark:bg-slate-900/40"
//                 }`}
//             >
//               <Upload className="mb-2 h-7 w-7 text-blue-600 dark:text-blue-400" />
//               <span className="text-sm font-semibold text-slate-800 dark:text-slate-200">
//                 Drag &amp; drop or click to upload one or more HTML reports
//               </span>
//               <span className="mt-1 text-xs text-slate-500">
//                 Audio is stripped in your browser before uploading. Multiple reps create one report per rep.
//               </span>
//               <input
//                 type="file"
//                 multiple
//                 accept=".html,.htm"
//                 className="hidden"
//                 onChange={(e) => addHtmlFiles(e.target.files)}
//               />
//             </label>

//             {uploadedFiles.length > 0 && (
//               <div className="flex flex-wrap items-center justify-between gap-3">
//                 <div className="flex flex-wrap gap-2">
//                   {uploadedFiles.map((f, idx) => (
//                     <span
//                       key={f.name + idx}
//                       className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-medium text-blue-800 dark:border-blue-800 dark:bg-blue-500/15 dark:text-blue-300"
//                     >
//                       <FileUp className="h-3 w-3" />
//                       {f.name}
//                       <button
//                         type="button"
//                         onClick={() =>
//                           setUploadedFiles((prev) => prev.filter((_, i) => i !== idx))
//                         }
//                         className="ml-1 font-bold text-blue-600 hover:text-red-600"
//                       >
//                         ×
//                       </button>
//                     </span>
//                   ))}
//                 </div>

//                 <button
//                   type="button"
//                   onClick={handleRunOptionB}
//                   disabled={loading}
//                   className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
//                 >
//                   {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
//                   Analyse {uploadedFiles.length} report{uploadedFiles.length === 1 ? "" : "s"}
//                 </button>
//               </div>
//             )}
//           </div>
//         )}

//         {error && (
//           <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
//             <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
//             <span>{error}</span>
//           </div>
//         )}

//         {noDataMsg && (
//           <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-4 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
//             <span>{noDataMsg}</span>
//             <button
//               type="button"
//               onClick={() => {
//                 setNoDataMsg(null);
//                 setOption("upload");
//               }}
//               className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
//             >
//               Upload HTML reports
//             </button>
//           </div>
//         )}

//         {/* Multiple rep switcher (Option B) + Download PDF */}
//         {reports.length > 0 && (
//           <div className="flex flex-wrap items-center justify-between gap-3">
//             <div className="flex flex-wrap gap-2">
//               {reports.length > 1 &&
//                 reports.map((r, i) => (
//                   <button
//                     key={r.rep_name + i}
//                     type="button"
//                     onClick={() => setActiveReportIdx(i)}
//                     className={`rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors ${i === activeReportIdx
//                         ? "border-blue-600 bg-blue-600 text-white"
//                         : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
//                       }`}
//                   >
//                     {r.rep_name} ({r.calls_analysed})
//                   </button>
//                 ))}
//             </div>
//             <button
//               type="button"
//               disabled={downloadingPdf || !aiWritten}
//               onClick={async () => {
//                 if (!activeReport) return;
//                 setDownloadingPdf(true);
//                 setError(null);
//                 try {
//                   await api.downloadRepAnalysisPdf(activeReport, activeReport.rep_name);
//                 } catch (err) {
//                   setError(err instanceof Error ? err.message : "Failed to download PDF.");
//                 } finally {
//                   setDownloadingPdf(false);
//                 }
//               }}
//               className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-blue-600 dark:hover:bg-blue-700"
//             >
//               {downloadingPdf ? (
//                 <Loader2 className="h-3.5 w-3.5 animate-spin" />
//               ) : (
//                 <Download className="h-3.5 w-3.5" />
//               )}
//               {downloadingPdf ? "Generating PDF…" : "Download PDF"}
//             </button>
//           </div>
//         )}
//       </div>

//       {/* Never show a report the AI didn't write: scores alone don't help a manager. */}
//       {activeReport &&
//         (aiWritten ? (
//           <RepReport report={activeReport} />
//         ) : (
//           <div
//             role="alert"
//             className="rounded-2xl border border-amber-200 bg-amber-50 px-5 py-4 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
//           >
//             <p className="font-semibold">The written analysis for {activeReport.rep_name} didn’t complete.</p>
//             <p className="mt-1">
//               The calls were read, but the AI step returned no usable text. Generate the report again.
//               If it keeps failing, check the server log for the AI error.
//             </p>
//             {activeReport.narrative.ai_error && (
//               <p className="mt-2 break-words font-mono text-xs">{activeReport.narrative.ai_error}</p>
//             )}
//           </div>
//         ))}
//     </div>
//   );
// };

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  Download,
  FileUp,
  Loader2,
  Play,
  Upload,
} from "lucide-react";
import { api } from "../api/client";
import type { SalesRep } from "../types";
import { ReportViewer } from "../components/ReportViewer";
import {
  CommitmentTrend,
  Funnel,
  Habits,
  Objections,
  ScriptItems,
  ScriptRules,
  SkillCards,
  StageTime,
  TalkShare,
} from "./RepAnalysisGraphs";
import type { RepGraphs } from "./RepAnalysisGraphs";

interface SalesRepAnalysisPageProps {
  initialRepName?: string | null;
  reviewerId?: string;
  onReviewerIdChange?: (value: string) => void;
  onOpenReport?: (pipelineId: string) => void;
}

/** One moment in a call, with the words around it and the part of the recording to play. */
interface CallMoment {
  customer: string;
  call_date: string;
  time: string;
  outcome?: string;
  profile?: string;
  pipeline_id?: string;
  exchange?: { time: string; who: string; said: string; key: boolean }[];
  clip?: { source: "database" | "upload" | "benchmark"; id: string; start: number; end: number };
}

interface KeyNumber {
  label: string;
  previous: string;
  current: string;
  trend: string;
  benchmark_1: string;
  benchmark_2: string;
  team: string;
}

interface RepReportData {
  mode: "database" | "uploaded";
  rep_name: string;
  rep_id: string;
  period_label: string;
  previous_period_label: string;
  calls_analysed: number;
  previous_calls_analysed: number;
  calls_not_read: number;
  is_strong_rep: boolean;
  key_numbers: KeyNumber[];
  graphs: RepGraphs;
  call_by_call: {
    customer: string;
    call_date: string;
    outcome: string;
    what_happened: string;
    turning_point?: string;
    time?: string;
    next_time?: string;
  }[];
  compliance_issues: {
    severity: string;
    category: string;
    count: number;
    examples: { customer: string; call_date: string; timestamp: string; quote: string }[];
  }[];
  narrative: {
    /** Set by the backend only when the AI wrote this text. */
    ai_generated?: boolean;
    ai_error?: string;
    headline: string;
    summary: string;
    strengths?: ({ title: string; explanation: string; listen_for?: string } & Partial<CallMoment>)[];
    trend?: string;
    holding_back?: {
      title: string;
      explanation: string;
      why_it_costs_sales?: string;
      examples: ({ context: string; listen_for?: string; try_instead?: string } & CallMoment)[];
    }[];
    benchmark_comparison?: { step: string; benchmark_did: string; rep_did: string; lesson?: string }[];
    recordings?: ({ what_to_listen_for: string } & CallMoment)[];
    actions?: { focus: string; now?: string; say_instead: string; target?: string }[];
    one_to_one?: string[];
  };
}

/** The backend answers with preparing: true while it is still reading calls. */
interface AnalysisResponse {
  no_data?: boolean;
  message?: string;
  preparing?: boolean;
  ready?: number;
  total?: number;
  reports?: RepReportData[];
}

/** Return the ISO date (YYYY-MM-DD) of the Monday for the given date. */
function getMondayIso(d: Date): string {
  const copy = new Date(d);
  const day = copy.getDay(); // 0=Sun..6=Sat
  const diff = copy.getDate() - day + (day === 0 ? -6 : 1);
  copy.setDate(diff);
  // Build from local parts: toISOString() is UTC and turns an IST Monday into Sunday.
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${copy.getFullYear()}-${pad(copy.getMonth() + 1)}-${pad(copy.getDate())}`;
}

/** Strip embedded base64 audio data URIs from HTML files in the browser before upload. */
function stripAudioFromHtml(html: string): string {
  return html.replace(/data:audio\/[^;"'\s)]+;base64,[A-Za-z0-9+/=\s]+/gi, "");
}

/** 2026-12-03 -> 3 Dec */
function fmtDate(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso.slice(0, 10) + "T00:00:00");
  return isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function who(m: { customer?: string; call_date?: string }): string {
  return [m.customer, fmtDate(m.call_date)].filter(Boolean).join(", ");
}

/** The recording inside an uploaded HTML report. It never leaves the browser. */
async function recordingFromFile(file: File): Promise<Blob> {
  const html = await file.text();
  const start = html.indexOf("data:audio/");
  const comma = start < 0 ? -1 : html.indexOf(";base64,", start);
  if (comma < 0) throw new Error("This report has no recording in it.");
  const from = comma + ";base64,".length;
  const rest = html.slice(from);
  const end = rest.search(/["')<]/);
  const raw = atob((end < 0 ? rest : rest.slice(0, end)).replace(/\s+/g, ""));
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Blob([bytes], { type: html.slice(start + "data:".length, comma) });
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-4">
      <h3 className="font-display text-xl font-bold tracking-tight text-slate-950">{title}</h3>
      {children}
    </section>
  );
}

/** Loads the clip only when Play is pressed. */
function ClipPlayer({
  moment,
  files,
  onOpenReport,
}: {
  moment: Partial<CallMoment>;
  files: File[];
  onOpenReport?: (pipelineId: string) => void;
}) {
  const clip = moment.clip;
  const [state, setState] = useState<"idle" | "loading" | "ready">("idle");
  const [problem, setProblem] = useState<string | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  // Second at which the moment starts inside the loaded audio (0 for a clip cut by the server)
  const offset = useRef(0);
  const stopped = useRef(false);

  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url]
  );

  if (!clip || clip.source === "benchmark") return null;
  const length = Math.max(1, Math.round(clip.end - clip.start));

  const load = async () => {
    setState("loading");
    setProblem(null);
    try {
      let blob: Blob;
      if (clip.source === "upload") {
        const file = files.find((f) => f.name === clip.id);
        if (!file) throw new Error("Upload this report again to play its recording.");
        blob = await recordingFromFile(file);
        offset.current = clip.start;
      } else {
        const res: { blob: Blob; offset: number } = await api.getRepAnalysisClip({
          id: clip.id,
          start: clip.start,
          end: clip.end,
        });
        blob = res.blob;
        offset.current = res.offset;
      }
      stopped.current = false;
      setUrl(URL.createObjectURL(blob));
      setState("ready");
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "The recording could not be loaded.");
      setState("idle");
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-3">
      {state === "ready" && url ? (
        <audio
          src={url}
          controls
          autoPlay
          className="h-10 w-full max-w-md"
          aria-label={`Recording: ${who(moment)} at ${moment.time}`}
          onLoadedMetadata={(e) => {
            if (offset.current > 0) e.currentTarget.currentTime = offset.current;
          }}
          onPlay={(e) => {
            // One clip at a time
            document.querySelectorAll("audio").forEach((other) => {
              if (other !== e.currentTarget) other.pause();
            });
          }}
          onTimeUpdate={(e) => {
            // In a full recording, stop once when the moment is over. Play again to hear more.
            if (offset.current > 0 && !stopped.current && e.currentTarget.currentTime >= offset.current + length) {
              stopped.current = true;
              e.currentTarget.pause();
            }
          }}
        />
      ) : (
        <button
          type="button"
          onClick={load}
          disabled={state === "loading"}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-blue-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700 disabled:opacity-60"
        >
          {state === "loading" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
          {state === "loading" ? "Loading the recording…" : `Play this moment (${length} sec)`}
        </button>
      )}
      {onOpenReport && moment.pipeline_id && (
        <button
          type="button"
          onClick={() => onOpenReport(moment.pipeline_id as string)}
          className="text-sm font-semibold text-blue-700 underline-offset-2 hover:underline"
        >
          Open the full call
        </button>
      )}
      {problem && (
        <span role="alert" className="text-sm text-red-700">
          {problem}
        </span>
      )}
    </div>
  );
}

function KeyNumbers({ rows }: { rows: KeyNumber[] }) {
  const all: [string, keyof KeyNumber][] = [
    ["Previous", "previous"],
    ["This period", "current"],
    ["Trend", "trend"],
    ["Benchmark 1", "benchmark_1"],
    ["Benchmark 2", "benchmark_2"],
    ["Team", "team"],
  ];
  const columns = all.filter(([, key]) => rows.some((r) => r[key]));
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-slate-300 text-xs text-slate-600">
            <th className="py-2 pr-3 font-semibold">Result</th>
            {columns.map(([name]) => (
              <th key={name} className="px-3 py-2 font-semibold">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200">
          {rows.map((r) => (
            <tr key={r.label}>
              <td className="py-2.5 pr-3 font-semibold text-slate-900">{r.label}</td>
              {columns.map(([name, key]) => (
                <td
                  key={name}
                  className={`px-3 py-2.5 tabular-nums ${key === "current"
                      ? "font-bold text-slate-950"
                      : key !== "trend"
                        ? "text-slate-700"
                        : r.trend === "Better"
                          ? "font-semibold text-emerald-700"
                          : r.trend === "Worse"
                            ? "font-semibold text-red-700"
                            : "text-slate-600"
                    }`}
                >
                  {r[key] || "–"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RepReport({
  report,
  files,
  onOpenReport,
}: {
  report: RepReportData;
  files: File[];
  onOpenReport?: (pipelineId: string) => void;
}) {
  const n = report.narrative;
  const g = report.graphs;
  const first = report.rep_name.split(" ")[0];
  const strengths = n.strengths || [];
  const gaps = n.holding_back || [];
  const calls = report.call_by_call;
  const comparison = n.benchmark_comparison || [];
  const actions = n.actions || [];
  const recordings = n.recordings || [];
  const oneToOne = n.one_to_one || [];
  const serious = report.compliance_issues.filter((c) => /L[23]/.test(c.severity));
  const minor = report.compliance_issues.length - serious.length;
  const results = (g.commitment_trend || g.funnel) && (
    <div className="grid grid-cols-1 gap-8 md:grid-cols-2">
      {g.commitment_trend && <CommitmentTrend g={g.commitment_trend} />}
      {g.funnel && <Funnel g={g.funnel} />}
    </div>
  );
  const play = (m: Partial<CallMoment>) => <ClipPlayer moment={m} files={files} onOpenReport={onOpenReport} />;

  return (
    <article className="rep-report-sheet mx-auto max-w-[1040px] overflow-hidden rounded-2xl border border-slate-200 bg-white text-slate-900 shadow-sm">
      <div className="bg-slate-950 px-5 py-3.5 text-white sm:px-8">
        <span className="font-display text-sm font-bold tracking-tight">Sales Rep Analysis</span>
      </div>

      <div className="space-y-10 p-5 text-[15px] leading-relaxed sm:p-8">
        <header className="space-y-3">
          <p className="text-sm text-slate-600">
            {report.rep_name}. {report.period_label}
            {report.previous_calls_analysed > 0 ? `, compared with ${report.previous_period_label}` : ""}.
            {report.mode === "database" &&
              ` ${report.calls_analysed} call${report.calls_analysed === 1 ? "" : "s"} analysed.`}
          </p>
          <h2 className="font-display text-3xl font-extrabold leading-tight tracking-tight text-slate-950">
            {n.headline}
          </h2>
          <p className="text-base text-slate-700">{n.summary}</p>
        </header>

        {strengths.length > 0 && (
          <Section title={`What ${first} is doing well`}>
            {strengths.map((s, i) => (
              <div key={i} className="space-y-2 rounded-xl bg-emerald-50 px-5 py-4">
                <h4 className="font-bold text-emerald-900">{s.title}</h4>
                <p className="text-slate-700">{s.explanation}</p>
                {s.customer && (
                  <p className="text-sm text-slate-700">
                    <strong className="text-slate-950">Hear it:</strong> {who(s)} at {s.time}. {s.listen_for}
                  </p>
                )}
                {play(s)}
              </div>
            ))}
          </Section>
        )}

        {(n.trend || results) && (
          <Section title={n.trend ? `Is ${first} improving?` : "Results"}>
            {n.trend && <p className="text-slate-700">{n.trend}</p>}
            {results}
          </Section>
        )}

        <Section title="Skills and script">
          <div className="space-y-9">
            {g.skills && <SkillCards g={g.skills} />}
            {(g.time || g.talk) && (
              <div className="grid grid-cols-1 gap-8 md:grid-cols-2">
                {g.time && <StageTime g={g.time} />}
                {g.talk && <TalkShare g={g.talk} />}
              </div>
            )}
            {g.script && <ScriptItems g={g.script} />}
            {g.rules && <ScriptRules g={g.rules} />}
          </div>
        </Section>

        {(gaps.length > 0 || g.habits || g.objections) && (
          <Section title={`What is holding ${first} back`}>
            <div className="space-y-9">
              {g.habits && <Habits g={g.habits} />}
              {gaps.map((gap, i) => (
                <div key={i} className="space-y-3">
                  <h4 className="text-base font-bold text-slate-950">
                    {i + 1}. {gap.title}
                  </h4>
                  <p className="text-slate-700">{gap.explanation}</p>
                  {gap.why_it_costs_sales && (
                    <p className="text-slate-700">
                      <strong className="text-slate-950">Why it costs sales:</strong> {gap.why_it_costs_sales}
                    </p>
                  )}
                  {gap.examples.map((e, k) => (
                    <div key={k} className="space-y-3 rounded-xl bg-slate-100 px-5 py-4">
                      <p className="flex flex-wrap items-baseline gap-x-3">
                        <span className="text-lg font-bold tabular-nums text-blue-700">{e.time}</span>
                        <strong className="text-slate-950">{who(e)}</strong>
                        <span className="text-sm text-slate-600">{e.outcome}</span>
                      </p>
                      <p className="text-slate-700">{e.context}</p>
                      {play(e)}
                      {(e.exchange || []).length > 0 && (
                        <dl className="space-y-1 border-l-2 border-slate-300 pl-4 text-sm">
                          {(e.exchange || []).map((x, j) => (
                            <div key={j} className={x.key ? "font-semibold text-slate-950" : "text-slate-700"}>
                              <dt className="mr-1.5 inline font-semibold text-slate-600">{x.who}:</dt>
                              <dd className="inline">“{x.said}”</dd>
                            </div>
                          ))}
                        </dl>
                      )}
                      {e.listen_for && (
                        <p className="text-slate-700">
                          <strong className="text-slate-950">Listen for:</strong> {e.listen_for}
                        </p>
                      )}
                      {e.try_instead && (
                        <p className="text-slate-700">
                          <strong className="text-slate-950">Try instead:</strong> {e.try_instead}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              ))}
              {g.objections && <Objections g={g.objections} />}
            </div>
          </Section>
        )}

        {calls.length > 0 && (
          <Section title={calls.length === 1 ? "What happened on the call" : "What happened on each call"}>
            <div className="divide-y divide-slate-200 border-y border-slate-200">
              {calls.map((c, i) => (
                <div key={i} className="space-y-2 py-5">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h4 className="font-bold text-slate-950">{who(c)}</h4>
                    <span className="text-sm font-semibold text-slate-600">{c.outcome}</span>
                  </div>
                  <p className="text-slate-700">{c.what_happened}</p>
                  {c.turning_point && (
                    <p className="text-slate-700">
                      <strong className="text-slate-950">Turning point{c.time ? ` (${c.time})` : ""}:</strong>{" "}
                      {c.turning_point}
                    </p>
                  )}
                  {c.next_time && (
                    <p className="text-slate-700">
                      <strong className="text-slate-950">Next time:</strong> {c.next_time}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </Section>
        )}

        {serious.length > 0 && (
          <section className="rounded-xl bg-red-50 p-5">
            <h3 className="flex items-center gap-2 font-bold text-red-800">
              <AlertTriangle className="h-4 w-4" />
              Compliance issues to fix now
            </h3>
            <ul className="mt-3 space-y-3 text-sm">
              {serious.slice(0, 4).map((ci, i) => (
                <li key={i}>
                  <strong>{ci.category}</strong> ({ci.severity === "L3" ? "critical" : "major"},{" "}
                  {ci.count} time{ci.count === 1 ? "" : "s"})
                  {ci.examples.slice(0, 2).map((ex, k) => (
                    <div key={k} className="mt-1 text-slate-700">
                      {ex.quote ? `“${ex.quote}” ` : ""}
                      {who(ex)}
                      {/\d/.test(ex.timestamp) ? ` at ${ex.timestamp}` : ""}
                    </div>
                  ))}
                </li>
              ))}
            </ul>
          </section>
        )}

        {comparison.length > 0 && (
          <Section title={`The benchmark calls next to ${first}’s`}>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-300 text-xs text-slate-600">
                    <th className="w-[16%] py-2 pr-3 font-semibold">Step</th>
                    <th className="w-[28%] px-3 py-2 font-semibold">Benchmarks</th>
                    <th className="w-[28%] px-3 py-2 font-semibold">{first}</th>
                    <th className="w-[28%] py-2 pl-3 font-semibold">Lesson</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {comparison.map((r, i) => (
                    <tr key={i} className="align-top">
                      <td className="py-3 pr-3 font-semibold text-slate-900">{r.step}</td>
                      <td className="px-3 py-3">{r.benchmark_did}</td>
                      <td className="px-3 py-3">{r.rep_did}</td>
                      <td className="py-3 pl-3 text-slate-600">{r.lesson}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
        )}

        {actions.length > 0 && (
          <Section title="What to work on next">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-300 text-xs text-slate-600">
                    <th className="w-[20%] py-2 pr-3 font-semibold">Focus</th>
                    <th className="w-[26%] px-3 py-2 font-semibold">What happens now</th>
                    <th className="w-[32%] px-3 py-2 font-semibold">What to say instead</th>
                    <th className="w-[22%] py-2 pl-3 font-semibold">Target</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {actions.map((a, i) => (
                    <tr key={i} className="align-top">
                      <td className="py-3 pr-3 font-semibold text-slate-900">
                        {i + 1}. {a.focus}
                      </td>
                      <td className="px-3 py-3">{a.now}</td>
                      <td className="px-3 py-3">{a.say_instead}</td>
                      <td className="py-3 pl-3">{a.target}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
        )}

        {recordings.length > 0 && (
          <Section title="More recordings to listen to">
            <ul className="space-y-4">
              {recordings.map((rec, i) => (
                <li key={i} className="flex gap-4">
                  <span className="w-14 shrink-0 text-lg font-bold tabular-nums text-blue-700">{rec.time}</span>
                  <div className="space-y-2">
                    <p className="text-slate-700">
                      <strong className="text-slate-950">{who(rec)}.</strong> {rec.what_to_listen_for}
                    </p>
                    {play(rec)}
                  </div>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {oneToOne.length > 0 && (
          <Section title="How to run the next one-to-one">
            <ol className="list-decimal space-y-1.5 pl-5 text-slate-700">
              {oneToOne.map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
          </Section>
        )}

        {report.key_numbers.length > 0 && (
          <Section title="Key numbers">
            <KeyNumbers rows={report.key_numbers} />
          </Section>
        )}

        <p className="border-t border-slate-200 pt-4 text-sm text-slate-600">
          “Committed” means the customer agreed to the next step on the call. It doesn’t mean they enrolled. Habits
          that go with a commitment don’t prove they cause it.
          {minor > 0
            ? ` ${minor} minor compliance note${minor === 1 ? " is" : "s are"} in the individual call reports.`
            : ""}
          {report.calls_not_read > 0
            ? ` ${report.calls_not_read} call${report.calls_not_read === 1 ? " could not be read and is" : "s could not be read and are"} not included.`
            : ""}
        </p>
      </div>
    </article>
  );
}

export const SalesRepAnalysisPage: React.FC<SalesRepAnalysisPageProps> = ({
  initialRepName,
  reviewerId = "",
  onReviewerIdChange = () => {},
}) => {
  const [option, setOption] = useState<"rep" | "upload">("rep");

  // Option A controls
  const [reps, setReps] = useState<SalesRep[]>([]);
  const [repQuery, setRepQuery] = useState(initialRepName || "");
  const [startMonday, setStartMonday] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() - 21); // default 4 full weeks ending this week
    return getMondayIso(d);
  });
  const [numWeeks, setNumWeeks] = useState(4);
  const [optionAFiles, setOptionAFiles] = useState<File[]>([]);
  const [countLoading, setCountLoading] = useState(false);
  const [reportCounts, setReportCounts] = useState<{
    selected_count: number;
    previous_count: number;
  } | null>(null);

  // Option B controls
  const [uploadedFiles, setUploadedFiles] = useState<File[]>([]);
  const [isDragging, setIsDragging] = useState(false);

  // Results state
  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState<{ ready: number; total: number; minutesLeft: number | null } | null>(null);
  // Files behind the report on screen, to play recordings from uploaded reports
  const [playableFiles, setPlayableFiles] = useState<File[]>([]);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [noDataMsg, setNoDataMsg] = useState<string | null>(null);
  const [reports, setReports] = useState<RepReportData[]>([]);
  const [activeReportIdx, setActiveReportIdx] = useState(0);
  const [inspectingCallId, setInspectingCallId] = useState<string | null>(null);

  useEffect(() => {
    api
      .getSalesReps()
      .then((res) => setReps(res.reps || []))
      .catch(() => { });
  }, []);

  const onScreen = useRef(true);
  useEffect(() => {
    onScreen.current = true;
    return () => {
      onScreen.current = false;
    };
  }, []);

  /** Each new call is read by the AI once. With many new calls that takes a while, so ask again until it is done. */
  const askUntilReady = async (ask: () => Promise<AnalysisResponse>): Promise<AnalysisResponse> => {
    let since: { at: number; ready: number } | null = null;
    try {
      for (; ;) {
        const res = await ask();
        if (!res.preparing || !onScreen.current) return res;
        const ready = res.ready ?? 0;
        const total = res.total ?? 0;
        const now = Date.now();
        const speed: number = since && ready > since.ready ? (ready - since.ready) / (now - since.at) : 0;
        if (!since) since = { at: now, ready };
        setProgress({ ready, total, minutesLeft: speed ? Math.ceil((total - ready) / speed / 60000) : null });
        await new Promise((done) => window.setTimeout(done, 1500));
      }
    } finally {
      setProgress(null);
    }
  };

  const matchedRep = useMemo(() => {
    const q = repQuery.trim().toLowerCase();
    return reps.find(
      (r) => r.name.toLowerCase() === q || r.rep_id.toLowerCase() === q
    );
  }, [reps, repQuery]);

  // Live preview of how many DB reports match the selected rep & week window
  useEffect(() => {
    const repId = matchedRep?.rep_id || repQuery.trim();
    if (option !== "rep" || !repId || !startMonday) {
      setReportCounts(null);
      return;
    }
    let cancelled = false;
    const t = window.setTimeout(() => {
      setCountLoading(true);
      api
        .getRepAnalysisCount({
          rep_id: repId,
          start_date: startMonday,
          num_weeks: numWeeks,
        })
        .then((res) => {
          if (!cancelled) setReportCounts(res);
        })
        .catch(() => {
          if (!cancelled) setReportCounts(null);
        })
        .finally(() => {
          if (!cancelled) setCountLoading(false);
        });
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [option, matchedRep, repQuery, startMonday, numWeeks]);

  const weekEndLabel = useMemo(() => {
    if (!startMonday) return "";
    const s = new Date(startMonday + "T00:00:00");
    const e = new Date(s);
    e.setDate(s.getDate() + numWeeks * 7 - 1);
    return `${s.toLocaleDateString(undefined, { day: "numeric", month: "short" })} – ${e.toLocaleDateString(
      undefined,
      { day: "numeric", month: "short", year: "numeric" }
    )}`;
  }, [startMonday, numWeeks]);

  const handleRunOptionA = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNoDataMsg(null);
    setReports([]);
    const repId = matchedRep?.rep_id || repQuery.trim();
    const repName = matchedRep?.name || repQuery.trim();
    if (!repId) {
      setError("Please select or type a sales rep.");
      return;
    }
    setLoading(true);
    try {
      let res: AnalysisResponse;
      if (optionAFiles.length > 0) {
        const cleanedFiles: File[] = [];
        for (const f of optionAFiles) {
          const text = await f.text();
          cleanedFiles.push(
            new File([stripAudioFromHtml(text)], f.name, { type: "text/html" })
          );
        }
        res = await askUntilReady(() =>
          api.runRepAnalysisByRepWithUploads({
            rep_id: repId,
            rep_name: repName,
            start_date: startMonday,
            num_weeks: numWeeks,
            files: cleanedFiles,
          })
        );
      } else {
        res = await askUntilReady(() =>
          api.runRepAnalysisByRep({
            rep_id: repId,
            rep_name: repName,
            start_date: startMonday,
            num_weeks: numWeeks,
          })
        );
      }
      if (res.no_data) {
        setNoDataMsg(
          res.message ||
          "No data available for this rep in this period. Upload the HTML reports to analyse them."
        );
      } else {
        setPlayableFiles(optionAFiles);
        setReports(res.reports || []);
        setActiveReportIdx(0);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate report.");
    } finally {
      setLoading(false);
    }
  };

  const addHtmlFiles = (fileList: FileList | null) => {
    if (!fileList) return;
    const valid = Array.from(fileList).filter((f) =>
      /\.(html|htm)$/i.test(f.name)
    );
    if (valid.length === 0) {
      setError("Please upload HTML report files (.html / .htm).");
      return;
    }
    setError(null);
    setUploadedFiles((prev) => {
      const existing = new Set(prev.map((p) => p.name + p.size));
      return [...prev, ...valid.filter((v) => !existing.has(v.name + v.size))];
    });
  };

  const handleRunOptionB = async () => {
    setError(null);
    setNoDataMsg(null);
    setReports([]);
    if (uploadedFiles.length === 0) {
      setError("Please upload one or more HTML reports.");
      return;
    }
    setLoading(true);
    try {
      // Strip embedded base64 audio in the browser before uploading
      const cleanedFiles: File[] = [];
      for (const f of uploadedFiles) {
        const text = await f.text();
        const stripped = stripAudioFromHtml(text);
        cleanedFiles.push(new File([stripped], f.name, { type: "text/html" }));
      }
      const res = await askUntilReady(() => api.runRepAnalysisFromUploads(cleanedFiles));
      setPlayableFiles(uploadedFiles);
      setReports(res.reports || []);
      setActiveReportIdx(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyse uploaded reports.");
    } finally {
      setLoading(false);
    }
  };

  const activeReport = reports[activeReportIdx] || null;
  const aiWritten = activeReport?.narrative.ai_generated === true;

  if (inspectingCallId) {
    return (
      <ReportViewer
        pipelineId={inspectingCallId}
        reviewerId={reviewerId}
        onReviewerIdChange={onReviewerIdChange}
        onBack={() => setInspectingCallId(null)}
        backLabel="Back to Sales Rep Analysis"
      />
    );
  }

  return (
    <div className="space-y-6">
      {/* Controls header (hidden when printing PDF) */}
      <div className="no-print space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
              Sales Rep Analysis
            </h1>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              Analyse a rep across full Monday–Sunday weeks or upload HTML reports directly.
            </p>
          </div>

          <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm dark:border-slate-700 dark:bg-[#101622]">
            <button
              type="button"
              onClick={() => {
                setOption("rep");
                setError(null);
              }}
              className={`rounded-lg px-4 py-2 text-xs font-semibold transition-colors ${option === "rep"
                  ? "bg-blue-600 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
                }`}
            >
              A. Analyse a rep
            </button>
            <button
              type="button"
              onClick={() => {
                setOption("upload");
                setError(null);
              }}
              className={`rounded-lg px-4 py-2 text-xs font-semibold transition-colors ${option === "upload"
                  ? "bg-blue-600 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
                }`}
            >
              B. Analyse uploaded reports
            </button>
          </div>
        </div>

        {/* Option A panel */}
        {option === "rep" ? (
          <form
            onSubmit={handleRunOptionA}
            className="grid grid-cols-1 gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-12 dark:border-slate-800 dark:bg-[#101622]"
          >
            <div className="md:col-span-4">
              <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
                Sales Rep
              </label>
              <input
                type="text"
                list="rep-analysis-datalist"
                value={repQuery}
                onChange={(e) => setRepQuery(e.target.value)}
                placeholder="Type to search or pick a rep…"
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
              <datalist id="rep-analysis-datalist">
                {reps.map((r) => (
                  <option key={r.rep_id} value={r.name}>
                    {r.rep_id}
                  </option>
                ))}
              </datalist>
            </div>

            <div className="md:col-span-3">
              <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
                Start Week (Monday)
              </label>
              <input
                type="date"
                value={startMonday}
                max={getMondayIso(new Date())}
                onChange={(e) => {
                  if (e.target.value) {
                    setStartMonday(getMondayIso(new Date(e.target.value + "T00:00:00")));
                  }
                }}
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
            </div>

            <div className="md:col-span-3">
              <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
                Duration ({weekEndLabel})
              </label>
              <select
                value={numWeeks}
                onChange={(e) => setNumWeeks(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              >
                <option value={1}>1 week (Mon–Sun)</option>
                <option value={2}>2 weeks</option>
                <option value={3}>3 weeks</option>
                <option value={4}>4 weeks</option>
                <option value={6}>6 weeks</option>
                <option value={8}>8 weeks</option>
              </select>
            </div>

            <div className="flex items-end md:col-span-2">
              <button
                type="submit"
                disabled={loading}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:opacity-50"
              >
                {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
                Generate report
              </button>
            </div>

            {/* Live count bar + inline HTML upload inside Option A */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3 md:col-span-12 dark:border-slate-800">
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                {countLoading ? (
                  <span className="inline-flex items-center gap-1.5 text-slate-500">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
                    Counting matching reports…
                  </span>
                ) : reportCounts ? (
                  <>
                    <span className="inline-flex items-center rounded-full bg-blue-50 px-2.5 py-1 font-semibold text-blue-700 dark:bg-blue-500/15 dark:text-blue-300">
                      {reportCounts.selected_count + optionAFiles.length} report
                      {reportCounts.selected_count + optionAFiles.length === 1 ? "" : "s"} will be
                      analysed
                    </span>
                    <span className="text-slate-500 dark:text-slate-400">
                      ({reportCounts.selected_count} from database
                      {optionAFiles.length > 0 ? ` + ${optionAFiles.length} uploaded` : ""} ·{" "}
                      {reportCounts.previous_count} in previous window)
                    </span>
                  </>
                ) : (
                  <span className="text-slate-400">
                    Select a sales rep to see how many reports match this window.
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {optionAFiles.map((f, idx) => (
                  <span
                    key={f.name + idx}
                    className="inline-flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-800 dark:border-blue-800 dark:bg-blue-500/15 dark:text-blue-300"
                  >
                    <FileUp className="h-3 w-3" />
                    {f.name}
                    <button
                      type="button"
                      onClick={() =>
                        setOptionAFiles((prev) => prev.filter((_, i) => i !== idx))
                      }
                      className="ml-0.5 font-bold text-blue-600 hover:text-red-600"
                    >
                      ×
                    </button>
                  </span>
                ))}
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-dashed border-blue-300 bg-blue-50/50 px-3 py-1.5 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-50 dark:border-blue-700 dark:bg-blue-500/10 dark:text-blue-300">
                  <Upload className="h-3.5 w-3.5" />
                  Upload HTML reports
                  <input
                    type="file"
                    multiple
                    accept=".html,.htm"
                    className="hidden"
                    onChange={(e) => {
                      const files = e.target.files;
                      if (!files) return;
                      const valid = Array.from(files).filter((f) => /\.(html|htm)$/i.test(f.name));
                      if (valid.length === 0) {
                        setError("Please upload HTML report files (.html / .htm).");
                        return;
                      }
                      setError(null);
                      setOptionAFiles((prev) => {
                        const existing = new Set(prev.map((p) => p.name + p.size));
                        return [...prev, ...valid.filter((v) => !existing.has(v.name + v.size))];
                      });
                      e.target.value = "";
                    }}
                  />
                </label>
              </div>
            </div>
          </form>
        ) : (
          /* Option B panel */
          <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <label
              onDragEnter={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={(e) => {
                e.preventDefault();
                setIsDragging(false);
              }}
              onDrop={(e) => {
                e.preventDefault();
                setIsDragging(false);
                addHtmlFiles(e.dataTransfer.files);
              }}
              className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-9 text-center transition-colors ${isDragging
                  ? "border-blue-500 bg-blue-50 dark:bg-blue-500/15"
                  : "border-slate-200 bg-slate-50/70 hover:border-blue-400 hover:bg-blue-50/40 dark:border-slate-700 dark:bg-slate-900/40"
                }`}
            >
              <Upload className="mb-2 h-7 w-7 text-blue-600 dark:text-blue-400" />
              <span className="text-sm font-semibold text-slate-800 dark:text-slate-200">
                Drag &amp; drop or click to upload one or more HTML reports
              </span>
              <span className="mt-1 text-xs text-slate-500">
                Audio is stripped in your browser before uploading. Multiple reps create one report per rep.
              </span>
              <input
                type="file"
                multiple
                accept=".html,.htm"
                className="hidden"
                onChange={(e) => addHtmlFiles(e.target.files)}
              />
            </label>

            {uploadedFiles.length > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap gap-2">
                  {uploadedFiles.map((f, idx) => (
                    <span
                      key={f.name + idx}
                      className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-medium text-blue-800 dark:border-blue-800 dark:bg-blue-500/15 dark:text-blue-300"
                    >
                      <FileUp className="h-3 w-3" />
                      {f.name}
                      <button
                        type="button"
                        onClick={() =>
                          setUploadedFiles((prev) => prev.filter((_, i) => i !== idx))
                        }
                        className="ml-1 font-bold text-blue-600 hover:text-red-600"
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={handleRunOptionB}
                  disabled={loading}
                  className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
                  Analyse {uploadedFiles.length} report{uploadedFiles.length === 1 ? "" : "s"}
                </button>
              </div>
            )}
          </div>
        )}

        {error && (
          <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {progress && (
          <div
            role="status"
            className="space-y-2 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900 dark:border-blue-900/60 dark:bg-blue-950/40 dark:text-blue-200"
          >
            <p>
              <strong>
                Reading calls: {progress.ready} of {progress.total}.
              </strong>{" "}
              Each call is read only once, so the next report is much faster.
              {progress.minutesLeft
                ? ` About ${progress.minutesLeft} minute${progress.minutesLeft === 1 ? "" : "s"} left.`
                : ""}
            </p>
            <div className="h-1.5 overflow-hidden rounded-full bg-blue-200 dark:bg-blue-900">
              <div
                className="h-full rounded-full bg-blue-700 transition-[width] duration-500 dark:bg-blue-400"
                style={{ width: `${(100 * progress.ready) / Math.max(1, progress.total)}%` }}
              />
            </div>
          </div>
        )}

        {noDataMsg && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-4 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
            <span>{noDataMsg}</span>
            <button
              type="button"
              onClick={() => {
                setNoDataMsg(null);
                setOption("upload");
              }}
              className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
            >
              Upload HTML reports
            </button>
          </div>
        )}

        {/* Multiple rep switcher (Option B) + Download PDF */}
        {reports.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2">
              {reports.length > 1 &&
                reports.map((r, i) => (
                  <button
                    key={r.rep_name + i}
                    type="button"
                    onClick={() => setActiveReportIdx(i)}
                    className={`rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors ${i === activeReportIdx
                        ? "border-blue-600 bg-blue-600 text-white"
                        : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                      }`}
                  >
                    {r.rep_name} ({r.calls_analysed})
                  </button>
                ))}
            </div>
            <button
              type="button"
              disabled={downloadingPdf || !aiWritten}
              onClick={async () => {
                if (!activeReport) return;
                setDownloadingPdf(true);
                setError(null);
                try {
                  await api.downloadRepAnalysisPdf(activeReport, activeReport.rep_name);
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to download PDF.");
                } finally {
                  setDownloadingPdf(false);
                }
              }}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-blue-600 dark:hover:bg-blue-700"
            >
              {downloadingPdf ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Download className="h-3.5 w-3.5" />
              )}
              {downloadingPdf ? "Generating PDF…" : "Download PDF"}
            </button>
          </div>
        )}
      </div>

      {/* Never show a report the AI didn't write: scores alone don't help a manager. */}
      {activeReport &&
        (aiWritten ? (
          <RepReport
            key={activeReportIdx}
            report={activeReport}
            files={playableFiles}
            onOpenReport={(pid) => setInspectingCallId(pid)}
          />
        ) : (
          <div
            role="alert"
            className="rounded-2xl border border-amber-200 bg-amber-50 px-5 py-4 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
          >
            <p className="font-semibold">The written analysis for {activeReport.rep_name} didn’t complete.</p>
            <p className="mt-1">
              Generate the report again. Calls that were already read are saved, so it will be quicker. If it keeps
              failing, check the server log for this message:
            </p>
            {activeReport.narrative.ai_error && (
              <p className="mt-2 break-words font-mono text-xs">{activeReport.narrative.ai_error}</p>
            )}
          </div>
        ))}
    </div>
  );
};