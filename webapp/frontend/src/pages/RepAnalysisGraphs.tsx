/**
 * The graphs of the Sales Rep Analysis report. The PDF draws the same ones (rep_analysis_pdf.py).
 * All numbers and notes come from the backend; nothing is calculated here.
 */
import React from "react";

type Pct = number | null;

export interface RepGraphs {
    commitment_trend?: Graph<{
        points: { label: string; previous: boolean; pct: number; done: number; total: number }[];
        team_pct: Pct;
    }>;
    funnel?: Graph<{ steps: { label: string; count: number; pct: number }[] }>;
    skills?: Graph<{
        cards: {
            name: string;
            measure: string;
            detail: string;
            pct: number;
            previous_pct: Pct;
            benchmark_pct: Pct;
            points: { label: string; previous: boolean; pct: Pct }[];
        }[];
    }>;
    time?: Graph<{
        mode: "share" | "typical";
        rows: {
            stage: string;
            target: string;
            calls: number;
            typical: number;
            short: number;
            on: number;
            long: number;
            gap: number;
        }[];
    }>;
    talk?: Graph<{ target: number; rows: { stage: string; short: string; pct: number }[] }>;
    script?: Graph<{
        single: boolean;
        rows: {
            stage: string;
            calls: number;
            pct: number;
            items: { label: string; done: number; total: number; pct: number }[];
        }[];
    }>;
    rules?: Graph<{
        single: boolean;
        rows: { label: string; done: number; total: number; pct: number; previous_pct: Pct }[];
    }>;
    habits?: Graph<{
        rows: {
            label: string;
            with_pct: number;
            with_calls: number;
            without_pct: number;
            without_calls: number;
        }[];
    }>;
    objections?: Graph<{ rows: { label: string; settled: number; total: number }[] }>;
}

/** Every graph has one or two sentences on what it shows. */
type Graph<T> = T & { note?: string };

const BLUE = "#1d4ed8";
const INK = "#0f172a";
const MUTED = "#475569";
const RULE = "#cbd5e1";

const Figure: React.FC<{ title?: string; note?: string; children: React.ReactNode }> = ({
    title,
    note,
    children,
}) => (
    <figure className="min-w-0">
        {title && <h4 className="mb-2 text-sm font-bold text-slate-950">{title}</h4>}
        {children}
        {note && <figcaption className="mt-3 text-sm leading-relaxed text-slate-700">{note}</figcaption>}
    </figure>
);

type KeyShape = "box" | "dot" | "ring" | "dash";

const Key: React.FC<{ items: [KeyShape, string, string][] }> = ({ items }) => (
    <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
        {items.map(([shape, color, text]) => (
            <span key={text} className="inline-flex items-center gap-1.5">
                <span
                    className={
                        shape === "dash" ? "w-4 border-t border-dashed" : shape === "box" ? "h-2.5 w-2.5" : "h-2.5 w-2.5 rounded-full"
                    }
                    style={
                        shape === "dash"
                            ? { borderColor: color }
                            : shape === "ring"
                                ? { border: `2px solid ${color}` }
                                : { background: color }
                    }
                />
                {text}
            </span>
        ))}
    </div>
);

const minutes = (seconds: number) =>
    seconds >= 60 ? `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, "0")}s` : `${seconds}s`;

const share = (part: number, whole: number) => Math.round((100 * part) / Math.max(1, whole));

export function CommitmentTrend({ g }: { g: NonNullable<RepGraphs["commitment_trend"]> }) {
    const { points, team_pct: team } = g;
    const n = points.length;
    const values = [...points.map((p) => p.pct), ...(team === null ? [] : [team])];
    const low = Math.min(...values);
    const span = Math.max(Math.max(...values) - low, 10);
    const x = (i: number) => 24 + (i * 392) / (n - 1);
    const y = (v: number) => 138 - ((v - low) / span) * 90;
    const split = points.filter((p) => p.previous).length;
    const mid = (x(split - 1) + x(split)) / 2;
    const pcts = points.map((p) => p.pct);
    const keep = new Set([0, n - 1, pcts.indexOf(Math.max(...pcts)), pcts.indexOf(Math.min(...pcts))]);
    return (
        <Figure title="Commitment rate after the fee, by week" note={g.note}>
            <Key items={team === null ? [] : [["dash", MUTED, `Team ${team}%`]]} />
            <svg viewBox="0 0 440 186" className="w-full" role="img" aria-label="Commitment rate after the fee, by week">
                {split > 0 && split < n && (
                    <g fontSize="12" fill={MUTED}>
                        <line x1={mid} x2={mid} y1="14" y2="162" stroke={RULE} />
                        <text x={mid - 6} y="20" textAnchor="end">
                            Previous
                        </text>
                        <text x={mid + 6} y="20">
                            This period
                        </text>
                    </g>
                )}
                {team !== null && (
                    <line x1="0" x2="440" y1={y(team)} y2={y(team)} stroke={MUTED} strokeDasharray="5 4" />
                )}
                <polyline
                    points={points.map((p, i) => `${x(i)},${y(p.pct)}`).join(" ")}
                    fill="none"
                    stroke={BLUE}
                    strokeWidth="2.5"
                />
                {points.map((p, i) => {
                    const near = [points[i - 1], points[i + 1]].filter(Boolean).map((q) => q.pct);
                    const above = p.pct >= near.reduce((a, b) => a + b, 0) / near.length;
                    return (
                        <g key={p.label} textAnchor="middle">
                            <title>{`Week of ${p.label}: ${p.done} of ${p.total} committed (${p.pct}%)`}</title>
                            <circle cx={x(i)} cy={y(p.pct)} r="14" fill="transparent" />
                            <circle cx={x(i)} cy={y(p.pct)} r="4.5" fill={BLUE} stroke="#fff" strokeWidth="1.5" />
                            {(n <= 9 || keep.has(i)) && (
                                <text x={x(i)} y={y(p.pct) + (above ? -11 : 21)} fontSize="13" fontWeight="700" fill={INK}>
                                    {p.pct}%
                                </text>
                            )}
                            {(n <= 9 || i % Math.floor(n / 6) === 0) && (
                                <text x={x(i)} y="181" fontSize="11.5" fill={MUTED}>
                                    {p.label}
                                </text>
                            )}
                        </g>
                    );
                })}
            </svg>
        </Figure>
    );
}

export function Funnel({ g }: { g: NonNullable<RepGraphs["funnel"]> }) {
    return (
        <Figure title="How far the calls got" note={g.note}>
            <div className="space-y-2">
                {g.steps.map((s, i) => {
                    const label = i ? `${s.count} (${s.pct}%)` : String(s.count);
                    const inside = s.pct >= 40;
                    return (
                        <div key={s.label} className="flex items-center gap-3 text-sm">
                            <span className="w-28 shrink-0 leading-tight text-slate-900 sm:w-36">{s.label}</span>
                            <span className="flex h-7 min-w-0 flex-1 items-center justify-center">
                                <span
                                    className="flex h-full items-center justify-center text-xs font-bold text-white"
                                    style={{ width: `${s.pct}%`, background: BLUE }}
                                >
                                    {inside && label}
                                </span>
                                {!inside && <span className="ml-2 whitespace-nowrap text-xs font-bold text-slate-900">{label}</span>}
                            </span>
                        </div>
                    );
                })}
            </div>
        </Figure>
    );
}

export function SkillCards({ g }: { g: NonNullable<RepGraphs["skills"]> }) {
    return (
        <Figure note={g.note}>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {g.cards.map((c) => {
                    const bench = c.benchmark_pct;
                    const known = c.points
                        .map((p, i) => ({ i, ...p }))
                        .filter((p): p is typeof p & { pct: number } => p.pct !== null);
                    const values = [...known.map((p) => p.pct), ...(bench === null ? [] : [bench])];
                    const low = Math.min(...values);
                    const span = Math.max(Math.max(...values) - low, 10);
                    const x = (i: number) => 6 + (i * 168) / Math.max(1, c.points.length - 1);
                    const y = (v: number) => 50 - ((v - low) / span) * 42;
                    const split = c.points.filter((p) => p.previous).length;
                    const change = c.previous_pct === null ? 0 : c.pct - c.previous_pct;
                    return (
                        <div key={c.name} className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                            <h4 className="text-sm font-bold text-slate-950">{c.name}</h4>
                            <p className="text-xs text-slate-600">{c.measure}</p>
                            <p className="mt-2 flex flex-wrap items-baseline gap-x-2">
                                <span className="text-3xl font-bold tabular-nums text-slate-950">{c.pct}%</span>
                                {c.previous_pct !== null && (
                                    <span
                                        className={`text-xs font-semibold ${change > 0 ? "text-emerald-700" : change < 0 ? "text-amber-700" : "text-slate-600"
                                            }`}
                                    >
                                        {change > 0 ? "up from" : change < 0 ? "down from" : "same as"} {c.previous_pct}%
                                    </span>
                                )}
                            </p>
                            {known.length >= 3 ? (
                                <svg viewBox="0 0 180 58" className="mt-2 w-full" role="img" aria-label={`${c.name}, week by week`}>
                                    {split > 0 && split < c.points.length && (
                                        <line
                                            x1={(x(split - 1) + x(split)) / 2}
                                            x2={(x(split - 1) + x(split)) / 2}
                                            y1="2"
                                            y2="56"
                                            stroke={RULE}
                                        />
                                    )}
                                    {bench !== null && (
                                        <line x1="0" x2="180" y1={y(bench)} y2={y(bench)} stroke={MUTED} strokeDasharray="4 3" />
                                    )}
                                    <polyline
                                        points={known.map((p) => `${x(p.i)},${y(p.pct)}`).join(" ")}
                                        fill="none"
                                        stroke={BLUE}
                                        strokeWidth="2"
                                    />
                                    {known.map((p) => (
                                        <g key={p.label}>
                                            <title>{`Week of ${p.label}: ${p.pct}%`}</title>
                                            <circle cx={x(p.i)} cy={y(p.pct)} r="8" fill="transparent" />
                                            <circle cx={x(p.i)} cy={y(p.pct)} r="3" fill={BLUE} stroke="#fff" />
                                        </g>
                                    ))}
                                </svg>
                            ) : (
                                <div className="relative my-4 h-2.5" style={{ background: "#d5dde8" }}>
                                    <div className="h-full" style={{ width: `${Math.min(100, c.pct)}%`, background: BLUE }} />
                                    {bench !== null && (
                                        <span className="absolute -inset-y-1 w-0.5 bg-slate-900" style={{ left: `${Math.min(100, bench)}%` }} />
                                    )}
                                </div>
                            )}
                            <p className="mt-1 text-xs text-slate-600">
                                {c.detail}
                                {bench !== null && <span className="block">Line: benchmark {bench}%</span>}
                            </p>
                        </div>
                    );
                })}
            </div>
        </Figure>
    );
}

export function StageTime({ g }: { g: NonNullable<RepGraphs["time"]> }) {
    const widest = Math.max(60, ...g.rows.map((r) => Math.abs(r.gap)));
    return (
        <Figure title={g.mode === "share" ? "Time against target, share of calls" : "Time against target"} note={g.note}>
            {g.mode === "share" ? (
                <Key items={[["box", "#b45309", "Too short"], ["box", BLUE, "On target"], ["box", "#94a3b8", "Too long"]]} />
            ) : (
                <Key items={[["box", "#b45309", "Left: too short. Right: too long"], ["dot", BLUE, "On target"]]} />
            )}
            <div className="space-y-1.5">
                {g.rows.map((r) => (
                    <div key={r.stage} className="flex items-center gap-3">
                        <span className="w-28 shrink-0 leading-tight sm:w-36">
                            <span className="block text-xs font-bold text-slate-950">{r.stage}</span>
                            <span className="block text-[11px] text-slate-600">Target {r.target}</span>
                        </span>
                        {g.mode === "share" ? (
                            <span className="flex h-5 min-w-0 flex-1 gap-0.5 text-[11px] font-bold text-white">
                                {(
                                    [
                                        [r.short, "#b45309", "too short"],
                                        [r.on, BLUE, "on target"],
                                        [r.long, "#94a3b8", "too long"],
                                    ] as [number, string, string][]
                                ).map(
                                    ([count, color, name]) =>
                                        count > 0 && (
                                            <span
                                                key={name}
                                                title={`${r.stage}: ${count} of ${r.calls} calls ${name}`}
                                                className="flex min-w-0 items-center justify-center overflow-hidden"
                                                style={{ width: `${(100 * count) / r.calls}%`, background: color }}
                                            >
                                                {share(count, r.calls) >= 18 && (
                                                    <span className={share(count, r.calls) < 35 ? "hidden sm:inline" : ""}>{share(count, r.calls)}%</span>
                                                )}
                                            </span>
                                        )
                                )}
                            </span>
                        ) : (
                            <span className="relative h-5 min-w-0 flex-1">
                                <span className="absolute inset-y-0 left-1/2 w-px bg-slate-900" />
                                {r.gap === 0 ? (
                                    <span
                                        className="absolute left-1/2 top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full"
                                        style={{ background: BLUE }}
                                    />
                                ) : (
                                    <span
                                        className="absolute inset-y-1"
                                        style={{
                                            background: "#b45309",
                                            width: `${Math.max(1.5, (48 * Math.abs(r.gap)) / widest)}%`,
                                            ...(r.gap < 0 ? { right: "50%" } : { left: "50%" }),
                                        }}
                                    />
                                )}
                            </span>
                        )}
                        <span className="w-14 shrink-0 text-right text-xs font-bold tabular-nums text-slate-950">
                            {minutes(r.typical)}
                        </span>
                    </div>
                ))}
            </div>
        </Figure>
    );
}

export function TalkShare({ g }: { g: NonNullable<RepGraphs["talk"]> }) {
    return (
        <Figure title="Who does the talking, start to finish" note={g.note}>
            <Key
                items={[["box", BLUE, "Customer"], ["box", "#d5dde8", "Rep"], ["dash", INK, `${g.target}% customer target`]]}
            />
            <div className="relative flex h-56 gap-1.5">
                {g.rows.map((r) => {
                    const inside = r.pct > 88 || (r.pct < g.target && r.pct > g.target - 11);
                    return (
                        <div
                            key={r.stage}
                            title={`${r.stage}: customer ${r.pct}%, rep ${100 - r.pct}%`}
                            className="relative flex-1"
                            style={{ background: "#d5dde8" }}
                        >
                            <div className="absolute inset-x-0 bottom-0" style={{ height: `${r.pct}%`, background: BLUE }} />
                            <span
                                className={`absolute inset-x-0 text-center text-xs font-bold ${inside ? "text-white" : "text-slate-950"}`}
                                style={{ bottom: inside ? `calc(${r.pct}% - 18px)` : `calc(${r.pct}% + 2px)` }}
                            >
                                {r.pct}%
                            </span>
                        </div>
                    );
                })}
                <div
                    className="pointer-events-none absolute inset-x-0 border-t border-dashed border-slate-900"
                    style={{ bottom: `${g.target}%` }}
                />
            </div>
            <div className="mt-1 flex gap-1.5">
                {g.rows.map((r) => (
                    <span key={r.stage} className="flex min-w-0 flex-1 justify-center text-center text-[10px] leading-tight text-slate-600">
                        {/* Upright on a phone, where the columns are narrow */}
                        <span className="[writing-mode:vertical-rl] sm:[writing-mode:horizontal-tb]">{r.short.replace("|", " ")}</span>
                    </span>
                ))}
            </div>
        </Figure>
    );
}

export function ScriptItems({ g }: { g: NonNullable<RepGraphs["script"]> }) {
    const tone = (p: number) =>
        p >= 80 ? "bg-blue-700 text-white" : p >= 50 ? "bg-blue-200 text-slate-950" : "bg-orange-100 text-slate-950";
    return (
        <Figure
            title={g.single ? "Was each script item covered?" : "Script items covered, of the calls that got that far"}
            note={g.note}
        >
            <Key
                items={
                    g.single
                        ? [["box", BLUE, "Covered"], ["box", "#ffedd5", "Missed"]]
                        : [["box", BLUE, "80% of calls or more"], ["box", "#bfdbfe", "50 to 79%"], ["box", "#ffedd5", "Under 50%"]]
                }
            />
            <div className="space-y-1.5">
                {g.rows.map((r) => (
                    <div key={r.stage} className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-3">
                        <span className="shrink-0 leading-tight sm:w-36">
                            <span className="block text-xs font-bold text-slate-950">{r.stage}</span>
                            <span className="block text-[11px] text-slate-600">
                                {r.pct}% covered{g.single ? "" : `, ${r.calls} call${r.calls === 1 ? "" : "s"}`}
                            </span>
                        </span>
                        <span className="grid min-w-0 flex-1 grid-cols-2 gap-1 sm:grid-cols-5">
                            {r.items.map((i) => (
                                <span
                                    key={i.label}
                                    title={`${i.label}: ${i.done} of ${i.total} calls`}
                                    className={`flex items-center justify-between gap-1 rounded px-2 py-1.5 text-xs ${tone(i.pct)}`}
                                >
                                    <span className="truncate">{i.label}</span>
                                    <strong className="tabular-nums">{g.single ? (i.pct ? "Yes" : "No") : `${i.pct}%`}</strong>
                                </span>
                            ))}
                        </span>
                    </div>
                ))}
            </div>
        </Figure>
    );
}

const Ring: React.FC<{ at: number }> = ({ at }) => (
    <span
        className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-slate-600 bg-white"
        style={{ left: `${at}%` }}
    />
);

const Dot: React.FC<{ at: number; color?: string }> = ({ at, color = BLUE }) => (
    <span
        className="absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full"
        style={{ left: `${at}%`, background: color }}
    />
);

export function ScriptRules({ g }: { g: NonNullable<RepGraphs["rules"]> }) {
    const compared = !g.single && g.rows.some((r) => r.previous_pct !== null);
    return (
        <Figure title="Script rules kept" note={g.note}>
            {compared && <Key items={[["ring", MUTED, "Previous period"], ["dot", BLUE, "This period"]]} />}
            <div className="space-y-1">
                {g.rows.map((r) => {
                    const color = r.previous_pct !== null && r.pct < r.previous_pct ? "#b45309" : BLUE;
                    return (
                        <div key={r.label} className="flex items-center gap-4 text-sm" title={`${r.label}: ${r.done} of ${r.total} calls`}>
                            <span className="w-36 shrink-0 leading-tight text-slate-900 sm:w-52">{r.label}</span>
                            {g.single ? (
                                <strong className={r.pct ? "text-slate-950" : "text-amber-700"}>{r.pct ? "Kept" : "Missed"}</strong>
                            ) : (
                                <>
                                    <span className="relative h-6 min-w-0 flex-1">
                                        <span className="absolute inset-x-0 top-1/2 h-px bg-slate-300" />
                                        {r.previous_pct !== null && (
                                            <>
                                                <span
                                                    className="absolute top-1/2 h-1 -translate-y-1/2"
                                                    style={{
                                                        left: `${Math.min(r.pct, r.previous_pct)}%`,
                                                        width: `${Math.abs(r.pct - r.previous_pct)}%`,
                                                        background: color,
                                                    }}
                                                />
                                                <Ring at={r.previous_pct} />
                                            </>
                                        )}
                                        <Dot at={r.pct} color={color} />
                                    </span>
                                    <strong className="w-12 shrink-0 text-right tabular-nums text-slate-950">{r.pct}%</strong>
                                </>
                            )}
                        </div>
                    );
                })}
            </div>
        </Figure>
    );
}

export function Habits({ g }: { g: NonNullable<RepGraphs["habits"]> }) {
    const top = Math.max(10, ...g.rows.map((r) => Math.max(r.with_pct, r.without_pct)));
    const at = (p: number) => 8 + (82 * p) / top;
    return (
        <Figure title="What goes with a commitment" note={g.note}>
            <Key items={[["dot", BLUE, "Commitment rate when it happened"], ["ring", MUTED, "When it didn’t"]]} />
            <div className="space-y-1">
                {g.rows.map((r) => {
                    const up = r.with_pct >= r.without_pct;
                    const side = (left: boolean) => (left ? "-translate-x-full -ml-2.5" : "ml-2.5");
                    return (
                        <div key={r.label} className="flex flex-col text-sm sm:flex-row sm:items-center sm:gap-4">
                            <span className="shrink-0 font-semibold text-slate-950 sm:w-72">{r.label}</span>
                            <span className="relative h-8 w-full min-w-0 sm:w-auto sm:flex-1">
                                <span className="absolute inset-x-0 top-1/2 h-px bg-slate-300" />
                                <span
                                    className="absolute top-1/2 h-1.5 -translate-y-1/2"
                                    style={{
                                        left: `${at(Math.min(r.with_pct, r.without_pct))}%`,
                                        width: `${at(Math.max(r.with_pct, r.without_pct)) - at(Math.min(r.with_pct, r.without_pct))}%`,
                                        background: up ? "#bfdbfe" : "#fed7aa",
                                    }}
                                />
                                <Ring at={at(r.without_pct)} />
                                <Dot at={at(r.with_pct)} />
                                <span
                                    className={`absolute top-0 text-xs text-slate-600 ${side(up)}`}
                                    style={{ left: `${at(r.without_pct)}%` }}
                                >
                                    {r.without_pct}%
                                </span>
                                <span
                                    className={`absolute top-0 text-xs font-bold text-slate-950 ${side(!up)}`}
                                    style={{ left: `${at(r.with_pct)}%` }}
                                >
                                    {r.with_pct}%
                                </span>
                            </span>
                            <span className="shrink-0 text-xs text-slate-600 sm:w-28 sm:text-right">
                                {r.with_calls} and {r.without_calls} calls
                            </span>
                        </div>
                    );
                })}
            </div>
        </Figure>
    );
}

export function Objections({ g }: { g: NonNullable<RepGraphs["objections"]> }) {
    const most = Math.max(...g.rows.map((r) => r.total));
    return (
        <Figure title="Objections in this period" note={g.note}>
            <Key items={[["box", BLUE, "Settled"], ["box", "#d5dde8", "Left open"]]} />
            <div className="space-y-2">
                {g.rows.map((r) => (
                    <div key={r.label} className="flex items-center gap-3 text-sm sm:gap-4">
                        <span className="w-28 shrink-0 font-semibold leading-tight text-slate-950 sm:w-44">{r.label}</span>
                        <span className="min-w-0 flex-1">
                            <span className="block h-4" style={{ width: `${(100 * r.total) / most}%`, background: "#d5dde8" }}>
                                <span className="block h-full" style={{ width: `${(100 * r.settled) / r.total}%`, background: BLUE }} />
                            </span>
                        </span>
                        <span className="w-16 shrink-0 text-right text-xs font-bold tabular-nums text-slate-950 sm:w-28">
                            {r.settled} of {r.total} settled
                        </span>
                    </div>
                ))}
            </div>
        </Figure>
    );
}