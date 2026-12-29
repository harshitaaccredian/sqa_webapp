# """
# Sales Rep Analysis service powering both Option A (database rep/week analysis)
# and Option B (uploaded HTML reports analysis).

# Key guarantees:
#   - Never fetches `audio_bytes`; strips base64 audio from `report_html_content` in SQL.
#   - Never uses `total_score`.
#   - Excludes benchmark calls from all rep and team averages, and the rep from the team average.
#   - Computes every number in Python (never with AI).
#   - Uses AI for two things, and checks both against the transcript:
#       1) Per-call signals (need, fit, budget, commitment, objections), each with a quote.
#       2) The written analysis.
#   - Never replaces a failed AI step with template text. A signal that could not be read is
#     None ("not known"), and a failed analysis comes back as `ai_generated: False` + `ai_error`.
# """

# from __future__ import annotations

# import hashlib
# import json
# import logging
# import os
# import re
# from collections import defaultdict
# from concurrent.futures import ThreadPoolExecutor
# from datetime import date, datetime, timedelta
# from pathlib import Path
# from typing import Any, Callable, Optional

# from sqlalchemy import bindparam, text

# from src.api.db import new_session
# from webapp.backend.html_report_parser import (
#     parse_call_date_from_filename,
#     parse_html_report,
#     parse_vtt_utterances,
#     compute_transcript_metrics,
# )
# from webapp.backend.label_mapper import map_incident_item_name

# logger = logging.getLogger(__name__)

# _BENCHMARK_PATH = Path(__file__).resolve().parent / "benchmark_calls.json"

# MIN_CALLS_FOR_TREND = 5       # fewer calls than this in either period: no Better/Worse label
# MIN_TEAM_CALLS = 10           # fewer team calls than this: no team column
# FULL_TRANSCRIPTS = 8          # calls sent to the writer with their whole transcript
# UNRELIABLE_TALK_RATIO = 95.0  # at or above this, the speakers were not separated


# # ---------------------------------------------------------------------------
# # Benchmark Loader (easy to replace via benchmark_calls.json)
# # ---------------------------------------------------------------------------

# def load_benchmark_data() -> tuple[list[dict[str, Any]], set[str]]:
#     """Return (benchmark_calls_list, benchmark_ids_set)."""
#     if not _BENCHMARK_PATH.exists():
#         return [], set()
#     try:
#         data = json.loads(_BENCHMARK_PATH.read_text(encoding="utf-8"))
#         calls = data.get("calls") or []
#         ids = {str(x).strip() for x in (data.get("benchmark_ids") or []) if x}
#         for c in calls:
#             if c.get("id"):
#                 ids.add(str(c["id"]).strip())
#             if c.get("pipeline_id"):
#                 ids.add(str(c["pipeline_id"]).strip())
#         return calls, ids
#     except Exception as exc:
#         logger.warning(f"Failed to load benchmark_calls.json: {exc}")
#         return [], set()


# def _monday_of(d: date) -> date:
#     return d - timedelta(days=d.weekday())


# def _safe_pct(num: int, den: int) -> Optional[float]:
#     if den <= 0:
#         return None
#     return round((num / den) * 100.0, 1)


# def _avg(values: list[float]) -> Optional[float]:
#     clean = [v for v in values if v is not None]
#     if not clean:
#         return None
#     return round(sum(clean) / len(clean), 1)


# def _trend_label(curr: Optional[float], prev: Optional[float], lower_is_better: bool = False) -> str:
#     if curr is None or prev is None:
#         return ""
#     diff = curr - prev
#     if abs(diff) < 3.0:
#         return "Level"
#     improved = diff < 0 if lower_is_better else diff > 0
#     return "Better" if improved else "Worse"


# # ---------------------------------------------------------------------------
# # Talking to the model
# # ---------------------------------------------------------------------------

# class AIStepError(RuntimeError):
#     """An AI step failed. The message says why and is shown on the page."""


# def _model_name() -> str:
#     for key in ("REP_ANALYSIS_MODEL", "OPENROUTER_DEFAULT_MODEL"):
#         if os.environ.get(key, "").strip():
#             return os.environ[key].strip()
#     return "google/gemini-3.1-pro-preview"


# def _llm_json(system_prompt: str, user_prompt: str, *, max_tokens: int, temperature: float) -> dict[str, Any]:
#     """One model call that returns a JSON object, or raises AIStepError with the real reason."""
#     if not os.environ.get("OPENROUTER_API_KEY"):
#         raise AIStepError("OPENROUTER_API_KEY is not set on the server")
#     from src.api.llm_client import get_openrouter_client

#     model = _model_name()
#     request = {
#         "model": model,
#         "messages": [
#             {"role": "system", "content": system_prompt},
#             {"role": "user", "content": user_prompt},
#         ],
#         "temperature": temperature,
#         "max_tokens": max_tokens,
#     }
#     client = get_openrouter_client()
#     try:
#         resp = client.chat.completions.create(**request, response_format={"type": "json_object"})
#     except Exception as exc:
#         if "response_format" not in str(exc):
#             raise AIStepError(f"{model}: {type(exc).__name__}: {exc}") from exc
#         try:  # this model has no JSON mode
#             resp = client.chat.completions.create(**request)
#         except Exception as exc2:
#             raise AIStepError(f"{model}: {type(exc2).__name__}: {exc2}") from exc2

#     choices = getattr(resp, "choices", None)
#     if not choices:
#         raise AIStepError(f"{model} returned no answer: {getattr(resp, 'error', None) or 'no reason given'}")
#     raw = (choices[0].message.content or "").strip()
#     data = _extract_json_object(raw)
#     if data is None:
#         if getattr(choices[0], "finish_reason", None) == "length":
#             raise AIStepError(f"{model} ran out of space: the answer was cut off at max_tokens={max_tokens}")
#         raise AIStepError(f"{model} did not return JSON. It started with: {raw[:160]!r}")
#     return data


# def _extract_json_object(raw: str) -> Optional[dict[str, Any]]:
#     text_s = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE).strip()
#     for candidate in (text_s,):
#         try:
#             obj = json.loads(candidate, strict=False)
#             if isinstance(obj, dict):
#                 return obj
#         except Exception:
#             pass
#     m = re.search(r"\{.*\}", text_s, flags=re.DOTALL)
#     if m:
#         try:
#             obj = json.loads(m.group(0), strict=False)
#             return obj if isinstance(obj, dict) else None
#         except Exception:
#             return None
#     return None


# # ---------------------------------------------------------------------------
# # Reading transcripts and checking quotes against them
# # ---------------------------------------------------------------------------

# def _seconds(ts: str | None) -> int | None:
#     parts = re.findall(r"\d+", ts or "")
#     if not 2 <= len(parts) <= 3:
#         return None
#     total = 0
#     for p in parts:
#         total = total * 60 + int(p)
#     return total


# def clock(ts: str | None) -> str:
#     """'00:08:48' and '08:48' both become '08:48'."""
#     s = _seconds(ts)
#     if s is None:
#         return ""
#     return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


# def compact_transcript(vtt: str) -> list[dict]:
#     cues = re.findall(
#         r"(\d\d:\d\d:\d\d)\.\d+\s*-->[^\n]*\n((?:(?!\n\s*\n)[\s\S])+)", vtt.replace("\r", "")
#     )
#     lines: list[dict] = []
#     for start, body in cues:
#         body = re.sub(r"\s+", " ", body).strip()
#         body = re.sub(r"(?<=[a-z][.?!])(?=[A-Z])", " ", body)  # "Yeah.Of course" -> "Yeah. Of course"
#         m = re.match(r"\[([^\]]+)\]:\s*(.*)", body)
#         who, said = (m.group(1), m.group(2)) if m else ("UNKNOWN", body)
#         who = {"SALES_REP": "Rep", "CUSTOMER": "Customer"}.get(who.upper().replace(" ", "_"), who)
#         if said:
#             lines.append({"time": clock(start), "who": who, "said": said})
#     return lines


# def _norm(s: str) -> str:
#     return re.sub(r"[^\w]+", " ", s.lower(), flags=re.UNICODE).strip()


# def _find_quote(transcript: list[dict], quote: str, near: Optional[str] = None) -> Optional[str]:
#     """Time at which the quote is really said, or None. Quotes may run over several lines."""
#     wanted = _norm(quote or "")
#     if len(wanted) < 3:
#         return None
#     hits = []
#     for i, line in enumerate(transcript):
#         first = _norm(line["said"])
#         block = _norm(" ".join(x["said"] for x in transcript[i:i + 5]))
#         pos = block.find(wanted)
#         if 0 <= pos <= len(first):  # it starts in this line
#             hits.append(line["time"])
#     if not hits:
#         return None
#     target = _seconds(near)
#     return hits[0] if target is None else min(hits, key=lambda t: abs(_seconds(t) - target))


# # ---------------------------------------------------------------------------
# # AI Stage 1: per-call signals, each proved by a quote
# # ---------------------------------------------------------------------------

# _SIGNALS_PROMPT = """You read one sales call transcript and record what happened. Lines look like "mm:ss Speaker: words".

# Mark something true only if the transcript proves it. Be strict: a rep saying "Right?" or "Correct?" as a habit is not a check.
# - reached_fee: the rep says the programme fee. The customer's salary or CTC is not a fee.
# - need_confirmed: the rep sums up what the customer wants AND the customer agrees with that summary.
# - fit_checked: after presenting the programme and before the fee, the rep asks whether it suits the customer AND the customer answers.
# - budget_asked: after the fee, the rep asks whether it is within budget or affordable.
# - customer_committed: the customer clearly agrees to a specific next step, such as an interview slot or an application. "Okay" or "send me details" is not a commitment.
# - objections: every real doubt or stall, in the customer's own words: price, time, relevance to the job, approval at home, "I'll think about it". Ordinary answers are not objections. resolved is true only if the customer accepts the reply.

# If the speaker labels look wrong, work out who is speaking from the words.
# Copy quotes word for word, 3 to 25 words. Never invent one.

# Return only JSON:
# {"reached_fee": {"value": true, "time": "mm:ss", "quote": "rep's words"},
#  "need_confirmed": {"value": true, "time": "mm:ss", "quote": "rep's summary", "customer_reply": "their words"},
#  "fit_checked": {"value": true, "time": "mm:ss", "quote": "rep's question", "customer_reply": "their words"},
#  "budget_asked": {"value": true, "time": "mm:ss", "quote": "rep's question"},
#  "customer_committed": {"value": true, "time": "mm:ss", "quote": "customer's words"},
#  "objections": [{"type": "price|time|relevance|approval|stall|other", "time": "mm:ss", "quote": "customer's words", "rep_reply": "short summary", "resolved": false}]}"""

# _SIGNAL_CACHE: dict[str, dict[str, Any]] = {}  # same transcript + model = same answer, until the server restarts


# def _unknown_signals(call: dict[str, Any]) -> dict[str, Any]:
#     """What we can say without AI. None means "not known", so it is left out of every percentage."""
#     tx = call.get("transcript_metrics") or {}
#     return {
#         "reached_fee": tx.get("fee_timestamp") is not None if tx else None,
#         "need_confirmed": None,
#         "fit_checked_before_fee": None,
#         "budget_asked": None,
#         "customer_committed": None,
#         "objections": None,
#     }


# def _check_signals(raw: dict[str, Any], transcript: list[dict]) -> dict[str, Any]:
#     """Keep a "yes" only if its quote, and the customer's reply where one is needed, is in the transcript."""
#     out: dict[str, Any] = {}

#     def flag(source: str, name: str, needs_reply: bool = False) -> None:
#         item = raw.get(source) if isinstance(raw.get(source), dict) else {}
#         at = _find_quote(transcript, item.get("quote", ""), item.get("time")) if item.get("value") else None
#         if at and needs_reply and not _find_quote(transcript, item.get("customer_reply", ""), at):
#             at = None
#         out[name] = at is not None
#         out[f"{name}_timestamp"] = at
#         out[f"{name}_quote"] = item.get("quote", "") if at else ""

#     flag("reached_fee", "reached_fee")
#     flag("need_confirmed", "need_confirmed", needs_reply=True)
#     flag("fit_checked", "fit_checked_before_fee", needs_reply=True)
#     flag("budget_asked", "budget_asked")
#     flag("customer_committed", "customer_committed")

#     fee, fit = _seconds(out["reached_fee_timestamp"]), _seconds(out["fit_checked_before_fee_timestamp"])
#     if fee is not None and fit is not None and fit >= fee:
#         out["fit_checked_before_fee"] = False

#     out["objections"] = []
#     for o in raw.get("objections") or []:
#         at = _find_quote(transcript, o.get("quote", ""), o.get("time")) if isinstance(o, dict) else None
#         if at:
#             out["objections"].append({
#                 "type": o.get("type") or "other",
#                 "timestamp": at,
#                 "quote": o["quote"],
#                 "rep_reply": o.get("rep_reply") or "",
#                 "resolved": bool(o.get("resolved")),
#             })
#     return out


# def extract_call_signals_with_ai(call: dict[str, Any]) -> dict[str, Any]:
#     transcript = call.get("transcript") or []
#     if not transcript:
#         return _unknown_signals(call)
#     body = "\n".join(f"{x['time']} {x['who']}: {x['said']}" for x in transcript)
#     key = hashlib.sha256(f"{_model_name()}\n{_SIGNALS_PROMPT}\n{body}".encode()).hexdigest()
#     if key not in _SIGNAL_CACHE:
#         try:
#             raw = _llm_json(_SIGNALS_PROMPT, body, max_tokens=8000, temperature=0.0)
#             _SIGNAL_CACHE[key] = _check_signals(raw, transcript)
#         except Exception as exc:
#             logger.error("Signals could not be read for %s: %s", call.get("customer_name"), exc)
#             return _unknown_signals(call)
#     return dict(_SIGNAL_CACHE[key])


# def _prepare(call: dict[str, Any]) -> dict[str, Any]:
#     """Add the readable transcript and say whether its speaker labels can be trusted."""
#     if "transcript" not in call:
#         call["transcript"] = compact_transcript(call.get("transcript_vtt") or "")
#     words = {"Rep": 0, "Customer": 0}
#     for x in call["transcript"]:
#         if x["who"] in words:
#             words[x["who"]] += len(x["said"].split())
#     total = sum(words.values())
#     shares = [call.get("rep_talk_ratio_pct"), 100 * words["Rep"] / total if total else None]
#     call["speakers_reliable"] = call.get("speakers_separated") is not False and not any(
#         s is not None and float(s) >= UNRELIABLE_TALK_RATIO for s in shares
#     )
#     return call


# def _add_signals(calls: list[dict[str, Any]]) -> None:
#     waiting = [c for c in calls if "signals" not in c]
#     if waiting:
#         with ThreadPoolExecutor(max_workers=6) as pool:
#             for call, sig in zip(waiting, pool.map(extract_call_signals_with_ai, waiting)):
#                 call["signals"] = sig


# def _committed(call: dict[str, Any]) -> Optional[bool]:
#     """The audit's final trust stage ("I'll decide") decides. The same rule is used for rep, team and benchmark."""
#     stage = re.sub(r"[^a-z0-9]", "", str(call.get("trust_stage") or "").lower())
#     if stage:
#         return "decide" in stage or stage in ("5", "55")
#     return (call.get("signals") or {}).get("customer_committed")


# def _outcome(call: dict[str, Any]) -> str:
#     if _committed(call):
#         return "Committed"
#     reached = (call.get("signals") or {}).get("reached_fee")
#     return "Ended before the fee" if reached is False else "Did not commit"


# # ---------------------------------------------------------------------------
# # Deterministic metrics (never total_score, never AI arithmetic)
# # ---------------------------------------------------------------------------

# def _summarize_call_group(calls: list[dict[str, Any]]) -> dict[str, Any]:
#     def count(values: list[Optional[bool]]) -> tuple[int, int]:
#         known = [v for v in values if v is not None]
#         return sum(1 for v in known if v), len(known)

#     def tx_values(key: str) -> list[float]:
#         # Talk figures mean nothing when both voices carry one label, so those calls are left out.
#         return [float(c["transcript_metrics"][key]) for c in calls
#                 if c.get("speakers_reliable", True) and (c.get("transcript_metrics") or {}).get(key) is not None]

#     def sig(call: dict[str, Any], key: str) -> Optional[bool]:
#         return (call.get("signals") or {}).get(key)

#     fee, fee_n = count([sig(c, "reached_fee") for c in calls])
#     fee_calls = [c for c in calls if sig(c, "reached_fee")]
#     committed, committed_n = count([_committed(c) for c in fee_calls])
#     need, need_n = count([sig(c, "need_confirmed") for c in calls])
#     fit, fit_n = count([sig(c, "fit_checked_before_fee") for c in fee_calls])
#     budget, budget_n = count([sig(c, "budget_asked") for c in fee_calls])
#     objections = [o for c in calls for o in (sig(c, "objections") or [])]
#     resolved = sum(1 for o in objections if o.get("resolved"))

#     methodology = []
#     for c in calls:
#         if c.get("methodology_pct") is not None:
#             methodology.append(float(c["methodology_pct"]))
#         elif c.get("methodology_score") is not None:
#             methodology.append(float(c["methodology_score"]) / 60.0 * 100.0)

#     return {
#         "total_calls": len(calls),
#         "fee_calls": fee,
#         "fee_known": fee_n,
#         "reached_fee_pct": _safe_pct(fee, fee_n),
#         "committed_count": committed,
#         "committed_known": committed_n,
#         "committed_after_fee_pct": _safe_pct(committed, committed_n),
#         "methodology_pct": _avg(methodology),
#         "compliance_avg": _avg([float(c["compliance_score"]) for c in calls if c.get("compliance_score") is not None]),
#         "need_confirmed_count": need,
#         "need_confirmed_known": need_n,
#         "need_confirmed_pct": _safe_pct(need, need_n),
#         "fit_before_fee_count": fit,
#         "fit_before_fee_known": fit_n,
#         "fit_before_fee_pct": _safe_pct(fit, fit_n),
#         "budget_asked_count": budget,
#         "budget_asked_known": budget_n,
#         "budget_asked_pct": _safe_pct(budget, budget_n),
#         "objections_total": len(objections),
#         "objections_resolved": resolved,
#         "objections_resolved_pct": _safe_pct(resolved, len(objections)),
#         "words_in_15s_after_fee": _avg(tx_values("words_in_15s_after_fee")),
#         "rep_talk_ratio_pct": _avg([float(c["rep_talk_ratio_pct"]) for c in calls
#                                     if c.get("speakers_reliable", True) and c.get("rep_talk_ratio_pct") is not None]),
#         "discovery_talk_ratio_pct": _avg(tx_values("discovery_talk_ratio_pct")),
#         "longest_rep_stretch_sec": _avg(tx_values("longest_rep_stretch_sec")),
#     }


# def _build_weekly_series(calls: list[dict[str, Any]], period_label: str) -> list[dict[str, Any]]:
#     by_week: dict[str, list[dict[str, Any]]] = defaultdict(list)
#     for c in calls:
#         cd = c.get("call_date")
#         if not cd:
#             continue
#         try:
#             d = date.fromisoformat(str(cd)[:10])
#             wk = _monday_of(d).isoformat()
#             by_week[wk].append(c)
#         except Exception:
#             continue

#     out = []
#     for wk_iso in sorted(by_week.keys()):
#         wk_date = date.fromisoformat(wk_iso)
#         wk_calls = by_week[wk_iso]
#         s = _summarize_call_group(wk_calls)
#         out.append({
#             "week_start": wk_iso,
#             "label": wk_date.strftime("%-d %b"),
#             "period": period_label,
#             "total_calls": s["total_calls"],
#             "fee_calls": s["fee_calls"],
#             "reached_fee_pct": s["reached_fee_pct"],
#             "committed_count": s["committed_count"],
#             "committed_after_fee_pct": s["committed_after_fee_pct"],
#             "need_confirmed_count": s["need_confirmed_count"],
#             "need_confirmed_pct": s["need_confirmed_pct"],
#             "discovery_talk_ratio_pct": s["discovery_talk_ratio_pct"],
#             "methodology_pct": s["methodology_pct"],
#         })
#     return out


# def _collect_compliance_issues(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
#     grouped: dict[str, dict[str, Any]] = {}
#     for c in calls:
#         cust = c.get("customer_name") or "Prospect"
#         cd = c.get("call_date") or ""
#         for inc in (c.get("incidents") or []):
#             sev = str(inc.get("severity") or "L1").upper()
#             raw_cat = str(inc.get("category") or "Compliance Issue")
#             # Map display name ("stated correctly" -> "stated incorrectly")
#             if "—" in raw_cat:
#                 left, right = raw_cat.split("—", 1)
#                 cat_display = f"{left.strip()} — {map_incident_item_name(right.strip())}"
#             else:
#                 cat_display = map_incident_item_name(raw_cat)
#             key = f"{sev}::{cat_display}"
#             entry = grouped.setdefault(key, {
#                 "severity": sev,
#                 "category": cat_display,
#                 "count": 0,
#                 "examples": [],
#             })
#             entry["count"] += 1
#             if len(entry["examples"]) < 4:
#                 entry["examples"].append({
#                     "customer": cust,
#                     "call_date": cd,
#                     "timestamp": inc.get("timestamp") or "—",
#                     "quote": (inc.get("transcript_quote") or "")[:160],
#                 })
#     sev_order = {"L3": 0, "L2": 1, "L1": 2}
#     res = list(grouped.values())
#     res.sort(key=lambda x: (sev_order.get(x["severity"], 9), -x["count"]))
#     return res


# # ---------------------------------------------------------------------------
# # AI Stage 2: the written analysis
# # ---------------------------------------------------------------------------

# SYSTEM_PROMPT = """You are an experienced sales coach. You have listened to a rep's calls and are writing to their manager, who has not. The manager wants to know: what is this rep good at, why do customers say no, and what exactly should change?

# HOW TO THINK
# 1. Read each transcript in full. Work out what the customer wanted, what worried them, and the moment they moved towards or away from a yes.
# 2. Compare the calls. Which behaviour appears in the lost calls and not in the won ones? Which strength repeats?
# 3. Only then write. Lead with the cause, not the score.

# WHAT COUNTS AS AN INSIGHT
# Each point says what the rep did, how the customer reacted, and why that affected the sale. A metric alone is never a point.
#   Weak: "Discovery talk ratio is 89.6%, leaving little room for the customer to share context."
#   Strong: "The customer said the course would not help in her current role. The rep restated the syllabus, and she asked about dates. Her worry was never settled, and it came back as a request for time to think."
# The strong example shows the style. Never reuse its facts.

# RULES
# - Use only the input. Never invent a name, number, quote or time.
# - Refer to calls by "ref" (C1, C2). Copy "time" from the transcript, as mm:ss.
# - Copy quotes word for word from the transcript: 4 to 25 words, from the line at that time. Leave out filler-only lines such as "Yeah. Yeah."
# - Before writing that the rep never did something, search the whole transcript. If they did it partly, say so and say what was missing.
# - "signals" and "metrics" were worked out by software. If the transcript shows something different, trust the transcript.
# - "previous_calls" are short notes from the earlier period. Use them only for "trend".
# - If "speakers_reliable" is false, don't comment on talk ratio or listening for that call. Work out who is speaking from the words.
# - A strength is something done well at a specific moment. Every rep has at least one. Never call a low score a strength.
# - "say_instead" is one or two sentences the rep could have said at that exact moment, using that customer's own situation.
# - If something happened on one call only, say so.
# - Don't mention how many calls there are as a limitation, and don't write "early signal".
# - Plain English, short sentences, no jargon, fair in tone. Call the rep by first name. Don't use he or she for the rep.

# Return only JSON in this shape:
# {
#  "headline": "One sentence of at most 18 words: the main strength, then the next step",
#  "summary": "60-90 words: the results, the main reason behind them, and the one priority",
#  "strengths": [{"title": "", "explanation": "45-80 words", "ref": "C1", "time": "mm:ss", "listen_for": ""}],
#  "trend": "60-100 words on what changed since the previous period and why, or an empty string if there is no previous period",
#  "holding_back": [{"title": "", "explanation": "70-120 words", "evidence": [{"ref": "C1", "time": "mm:ss", "quote": ""}], "why_it_costs_sales": "one or two sentences"}],
#  "call_by_call": [{"ref": "C1", "what_happened": "60-100 words", "turning_point": "what changed and why", "time": "mm:ss", "what_to_do_differently": "one or two sentences"}],
#  "benchmark_comparison": [{"step": "", "benchmark_did": "", "rep_did": "", "lesson": ""}],
#  "actions": [{"focus": "", "now": "", "say_instead": "", "target": "something the manager can check next month"}],
#  "recordings": [{"ref": "C1", "time": "mm:ss", "what_to_listen_for": ""}],
#  "one_to_one": ["three steps, each naming the customer and time to play"]
# }
# Give 2-3 strengths, 2-3 holding_back points (1 for a very strong rep), 2-3 actions in priority order and 3-4 recordings, lost calls first. Write call_by_call for at most 6 calls. Include a benchmark step only when the rep did something different."""


# def _build_writer_input(report: dict[str, Any], calls: list[dict], previous: list[dict], benchmarks: list[dict]) -> str:
#     def notes(c: dict) -> dict:
#         item = {
#             "customer": c.get("customer_name"),
#             "call_date": c.get("call_date"),
#             "course": c.get("course_name"),
#             "outcome": _outcome(c),
#             "audit_summary": c.get("executive_synthesis"),
#             "audit_top_strength": c.get("top_strength"),
#             "audit_main_fix": c.get("highest_leverage_fix"),
#             "audit_missed_opportunities": c.get("missed_opportunities"),
#             "signals": c.get("signals"),
#             "speakers_reliable": c.get("speakers_reliable"),
#         }
#         if c.get("speakers_reliable"):
#             item["rep_talk_ratio_pct"] = c.get("rep_talk_ratio_pct")
#         return {k: v for k, v in item.items() if v not in ("", None, [], {})}

#     # Lost calls explain the most, so they keep their transcripts when there are many calls.
#     packed = []
#     for i, c in enumerate(sorted(calls, key=lambda c: _outcome(c) == "Committed")):
#         item = {"ref": c["ref"], **notes(c)}
#         if i < FULL_TRANSCRIPTS:
#             item["transcript"] = "\n".join(f"{x['time']} {x['who']}: {x['said']}" for x in c["transcript"])
#         packed.append(item)

#     bench = []
#     for i, b in enumerate(benchmarks, 1):
#         item = {"label": f"Benchmark {i}", **notes(b)}
#         item.pop("customer", None)
#         if b.get("transcript"):
#             item["transcript"] = "\n".join(f"{x['time']} {x['who']}: {x['said']}" for x in b["transcript"])
#         bench.append(item)

#     return json.dumps({
#         "rep": report["rep_name"],
#         "period": report["period_label"],
#         "previous_period": report["previous_period_label"] if previous else "",
#         "performing_strongly": report["is_strong_rep"],
#         "metrics": {
#             "this_period": report["current_stats"],
#             "previous_period": report["previous_stats"] if previous else None,
#             "team": report["team_stats"] if report["team_stats"]["total_calls"] else None,
#         },
#         "calls": packed,
#         "previous_calls": [notes(c) for c in previous[:10]],
#         "benchmarks": bench,
#     }, ensure_ascii=False, default=str)


# def _near(call: dict, time: str, window: int = 20) -> str:
#     t = _seconds(time)
#     return " ".join(x["said"] for x in call["transcript"] if t is not None and abs(_seconds(x["time"]) - t) <= window)


# def _check(data: dict, calls: dict[str, dict]) -> list[str]:
#     bad: list[str] = []

#     def words(path: str, value: Any, low: int) -> None:
#         if len(str(value or "").split()) < low:
#             bad.append(f"{path} is too thin: explain what the rep did, how the customer reacted and why it matters")

#     def moment(path: str, item: dict, quote: str | None = None) -> None:
#         call = calls.get(item.get("ref", ""))
#         if not call:
#             bad.append(f"{path}: unknown call ref {item.get('ref')!r}")
#         elif not _near(call, item.get("time", "")):
#             bad.append(f"{path}: nothing is said at {item.get('time')!r} in {item['ref']}")
#         elif quote is not None and _norm(quote) not in _norm(_near(call, item["time"])):
#             bad.append(f"{path}: the quote is not in {item['ref']} at {item['time']}. Copy it word for word")

#     words("headline", data.get("headline"), 5)
#     words("summary", data.get("summary"), 35)
#     for key in ("strengths", "holding_back", "actions"):
#         if not data.get(key):
#             bad.append(f"{key} is empty")
#     for i, s in enumerate(data.get("strengths") or []):
#         words(f"strengths[{i}].explanation", s.get("explanation"), 25)
#         moment(f"strengths[{i}]", s)
#     for i, h in enumerate(data.get("holding_back") or []):
#         words(f"holding_back[{i}].explanation", h.get("explanation"), 40)
#         if not h.get("evidence"):
#             bad.append(f"holding_back[{i}] has no evidence")
#         for j, e in enumerate(h.get("evidence") or []):
#             moment(f"holding_back[{i}].evidence[{j}]", e, e.get("quote", ""))
#     for i, c in enumerate(data.get("call_by_call") or []):
#         words(f"call_by_call[{i}].what_happened", c.get("what_happened"), 35)
#         moment(f"call_by_call[{i}]", c)
#     for i, r in enumerate(data.get("recordings") or []):
#         moment(f"recordings[{i}]", r)
#     return bad


# def _drop_unproven(data: dict, calls: dict[str, dict]) -> dict:
#     """After the retry, remove anything that still cannot be found in a transcript."""
#     def ok(item: dict, quote: str | None = None) -> bool:
#         call = calls.get(item.get("ref", ""))
#         near = _near(call, item.get("time", "")) if call else ""
#         return bool(near) and (quote is None or (bool(_norm(quote)) and _norm(quote) in _norm(near)))

#     data["strengths"] = [s for s in data.get("strengths") or [] if ok(s)]
#     for h in data.get("holding_back") or []:
#         h["evidence"] = [e for e in h.get("evidence") or [] if ok(e, e.get("quote", ""))]
#     data["holding_back"] = [h for h in data.get("holding_back") or [] if h["evidence"]]
#     data["call_by_call"] = [c for c in data.get("call_by_call") or [] if ok(c)]
#     data["recordings"] = [r for r in data.get("recordings") or [] if ok(r)]
#     return data


# def _finish(data: dict, calls: dict[str, dict]) -> dict:
#     """Swap call refs for the customer names and dates the page and PDF show."""
#     def fill(item: dict) -> None:
#         call = calls[item["ref"]]
#         item.update(customer=call.get("customer_name") or "Customer", call_date=call.get("call_date") or "", time=clock(item.get("time")))

#     for key in ("strengths", "call_by_call", "recordings"):
#         for item in data.get(key) or []:
#             fill(item)
#             if key == "call_by_call":
#                 item["outcome"] = _outcome(calls[item["ref"]])
#     for h in data.get("holding_back") or []:
#         for e in h["evidence"]:
#             fill(e)

#     def names(v: Any) -> Any:
#         if isinstance(v, str):
#             return re.sub(r"\bC\d+\b", lambda m: (calls[m.group()].get("customer_name") or "the customer") if m.group() in calls else m.group(), v)
#         if isinstance(v, list):
#             return [names(x) for x in v]
#         if isinstance(v, dict):
#             return {k: x if k in ("ref", "quote") else names(x) for k, x in v.items()}
#         return v

#     data = names(data)
#     data["ai_generated"] = True
#     return data


# def _write_narrative(report: dict[str, Any], calls: list[dict], previous: list[dict], benchmarks: list[dict]) -> dict[str, Any]:
#     usable = [c for c in calls if c["transcript"]]
#     if not usable:
#         raise AIStepError("None of these calls has a transcript, so there is nothing to analyse")
#     by_ref = {}
#     for i, c in enumerate(usable, 1):
#         c["ref"] = f"C{i}"
#         by_ref[c["ref"]] = c
#     user = _build_writer_input(report, usable, previous, benchmarks)

#     data: Optional[dict] = None
#     problems: list[str] = []
#     for attempt in range(2):
#         message = user
#         if data is not None:
#             message += ("\n\nYour last answer had these problems. Fix them and return the whole JSON again:\n- "
#                         + "\n- ".join(problems[:20]) + "\n\nYour last answer:\n" + json.dumps(data, ensure_ascii=False))
#         try:
#             data = _llm_json(SYSTEM_PROMPT, message, max_tokens=16000, temperature=0.3)
#             problems = _check(data, by_ref)
#         except Exception as exc:
#             problems = [str(exc) or type(exc).__name__]
#             logger.error("Rep analysis attempt %s failed for %s: %s", attempt + 1, report["rep_name"], problems[0])
#             continue
#         if not problems:
#             break
#         logger.warning("Rep analysis attempt %s for %s: %s", attempt + 1, report["rep_name"], problems[:8])
#     if data is None:
#         raise AIStepError(problems[0])
#     if problems:
#         data = _drop_unproven(data, by_ref)
#         if not (data.get("headline") and data.get("summary") and data["strengths"] and data["holding_back"] and data.get("actions")):
#             raise AIStepError("The AI answer could not be matched to the calls: " + "; ".join(problems[:5]))
#     return _finish(data, by_ref)


# # ---------------------------------------------------------------------------
# # Assemble Final Report Payload (shared by Option A & Option B)
# # ---------------------------------------------------------------------------

# def _assemble_rep_report(
#     *,
#     mode: str,
#     rep_name: str,
#     rep_id: str,
#     period_label: str,
#     previous_period_label: str,
#     current_calls: list[dict[str, Any]],
#     previous_calls: list[dict[str, Any]],
#     team_calls: list[dict[str, Any]],
#     calls_to_explain: Optional[list[dict[str, Any]]] = None,
# ) -> dict[str, Any]:
#     """`calls_to_explain`: the calls the text and compliance cover, if more than `current_calls` (Option B)."""
#     explain = calls_to_explain or current_calls
#     benchmarks = [_prepare(dict(b)) for b in load_benchmark_data()[0]]
#     for b in benchmarks:
#         if b["transcript"]:
#             b.pop("signals", None)  # read again with the strict rules
#         else:
#             b.setdefault("signals", _unknown_signals(b))
#     for c in [*current_calls, *previous_calls, *team_calls]:
#         _prepare(c)
#     _add_signals([*current_calls, *previous_calls, *benchmarks])
#     for c in team_calls:
#         c.setdefault("signals", _unknown_signals(c))
#     if len(team_calls) < MIN_TEAM_CALLS:
#         team_calls = []

#     curr = _summarize_call_group(current_calls)
#     prev = _summarize_call_group(previous_calls)
#     team = _summarize_call_group(team_calls)
#     bench = _summarize_call_group(benchmarks[:1])
#     has_benchmark = bool(benchmarks)

#     compliance_issues = _collect_compliance_issues(explain)
#     is_strong_rep = bool(
#         (curr["methodology_pct"] or 0) >= 65
#         and (curr["committed_after_fee_pct"] is None or curr["committed_after_fee_pct"] >= 55)
#         and not any(ci["severity"] in ("L2", "L3") for ci in compliance_issues)
#     )
#     comparable = min(curr["total_calls"], prev["total_calls"]) >= MIN_CALLS_FOR_TREND

#     def row(label: str, key: str, *, count: str = "", known: str = "", yes_no: bool = False,
#             lower_is_better: bool = False, unit: str = "%") -> dict[str, Any]:
#         def sub(s: dict[str, Any]) -> str:
#             return f"{s[count]} of {s[known]}" if count and s[known] else ""

#         bm = bench[key] if has_benchmark else None
#         if yes_no and bm is not None:
#             bm = "Yes" if bm >= 50 else "No"
#         return {
#             "label": label,
#             "current": curr[key],
#             "previous": prev[key],
#             "trend": _trend_label(curr[key], prev[key], lower_is_better) if comparable else "",
#             "benchmark_1": bm,
#             "team": team[key],
#             "current_sub": sub(curr),
#             "previous_sub": sub(prev),
#             "unit": unit,
#         }

#     numbers_table = {
#         "results": [
#             row("Committed after the fee", "committed_after_fee_pct", count="committed_count", known="committed_known", yes_no=True),
#             row("Calls that reached the fee", "reached_fee_pct", count="fee_calls", known="fee_known", yes_no=True),
#             row("Methodology score", "methodology_pct"),
#             row("Compliance score (out of 40)", "compliance_avg", unit="/40"),
#         ],
#         "habits": [
#             row("Need confirmed", "need_confirmed_pct", count="need_confirmed_count", known="need_confirmed_known", yes_no=True),
#             row("Fit checked before the fee", "fit_before_fee_pct", count="fit_before_fee_count", known="fit_before_fee_known", yes_no=True),
#             row("Budget question asked", "budget_asked_pct", count="budget_asked_count", known="budget_asked_known", yes_no=True),
#             row("Objections resolved", "objections_resolved_pct", count="objections_resolved", known="objections_total"),
#             row("Words in 15 sec after fee", "words_in_15s_after_fee", lower_is_better=True, unit=""),
#             row("Rep talk ratio (limit 60%)", "rep_talk_ratio_pct", lower_is_better=True),
#             row("Talk ratio in discovery", "discovery_talk_ratio_pct", lower_is_better=True),
#         ],
#     }

#     report = {
#         "mode": mode,
#         "rep_name": rep_name,
#         "rep_id": rep_id,
#         "period_label": period_label,
#         "previous_period_label": previous_period_label,
#         "calls_analysed": len(explain),
#         "previous_calls_analysed": prev["total_calls"],
#         "early_signal": False,  # kept for older pages; no longer shown
#         "is_strong_rep": is_strong_rep,
#         "current_stats": curr,
#         "previous_stats": prev,
#         "team_stats": team,
#         "benchmark_summary": {
#             "label": "Benchmark 1",
#             "course_name": benchmarks[0].get("course_name") or "",
#             "methodology_pct": bench["methodology_pct"],
#             "compliance_avg": bench["compliance_avg"],
#             "rep_talk_ratio_pct": bench["rep_talk_ratio_pct"],
#         } if has_benchmark else None,
#         "numbers_table": numbers_table,
#         "weekly_series": _build_weekly_series(previous_calls, "Previous") + _build_weekly_series(current_calls, "Selected"),
#         "call_series": _build_call_series(explain),
#         "compliance_issues": compliance_issues,
#         "side_by_side": None,        # replaced by narrative.benchmark_comparison
#         "recordings_to_check": [],   # replaced by narrative.recordings
#     }
#     try:
#         report["narrative"] = _write_narrative(report, explain, previous_calls, benchmarks)
#     except Exception as exc:
#         logger.error("Rep analysis could not be written for %s: %s", rep_name, exc, exc_info=True)
#         report["narrative"] = {"ai_generated": False, "ai_error": str(exc), "headline": "", "summary": ""}
#     return report


# def _build_call_series(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
#     """One row per call, oldest first. Talk ratio is None when the speakers were not separated."""
#     return [
#         {
#             "customer": c.get("customer_name") or "Customer",
#             "call_date": c.get("call_date") or "",
#             "outcome": _outcome(c),
#             "methodology_pct": c.get("methodology_pct"),
#             "rep_talk_ratio_pct": c.get("rep_talk_ratio_pct") if c.get("speakers_reliable") else None,
#         }
#         for c in sorted(calls, key=lambda c: str(c.get("call_date") or ""))
#     ]


# def _without_repeats(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
#     """The same call can be logged twice, or be in the database and uploaded. Keep the first."""
#     seen: set[str] = set()
#     out = []
#     for c in calls:
#         body = re.sub(r"\s+", " ", c.get("transcript_vtt") or "").strip()
#         key = hashlib.sha256(body.encode()).hexdigest() if body else f"id:{c.get('pipeline_id')}"
#         if key not in seen:
#             seen.add(key)
#             out.append(c)
#     return out


# # ---------------------------------------------------------------------------
# # Option A: Analyse a Rep from Database
# # ---------------------------------------------------------------------------

# def _row_to_call(row: dict[str, Any]) -> dict[str, Any]:
#     parsed = parse_html_report(row.get("report_html_content") or "")
#     vtt = row.get("cleaned_vtt_content") or parsed.get("transcript_vtt") or ""
#     utts = parse_vtt_utterances(vtt)
#     tx = compute_transcript_metrics(utts) if utts else (parsed.get("transcript_metrics") or {})

#     meth_score = float(row["methodology_score"]) if row.get("methodology_score") is not None else parsed.get("methodology_score")
#     meth_pct = round(meth_score / 60.0 * 100.0, 1) if meth_score is not None else parsed.get("methodology_pct")
#     comp_score = float(row["compliance_score"]) if row.get("compliance_score") is not None else parsed.get("compliance_score")
#     talk_ratio = float(row["rep_talk_ratio_pct"]) if row.get("rep_talk_ratio_pct") is not None else parsed.get("rep_talk_ratio_pct")

#     call_date = parse_call_date_from_filename(row.get("audio_filename"), row.get("created_at"))
#     incidents = row.get("incidents") if isinstance(row.get("incidents"), list) else (parsed.get("incidents") or [])

#     return {
#         "pipeline_id": row.get("pipeline_id"),
#         "rep_id": row.get("rep_id") or "",
#         "rep_name": row.get("sales_rep_name") or parsed.get("rep_name") or "",
#         "customer_name": row.get("customer_name") or parsed.get("customer_name") or "",
#         "course_name": row.get("course_name") or parsed.get("course_name") or "",
#         "call_date": call_date,
#         "call_type": row.get("call_type"),
#         "trust_stage": row.get("trust_stage") or parsed.get("trust_stage"),
#         "methodology_score": meth_score,
#         "methodology_pct": meth_pct,
#         "compliance_score": comp_score,
#         "pillars": row.get("pillars") or parsed.get("chapter_scores") or [],
#         "rep_talk_ratio_pct": talk_ratio,
#         "speakers_separated": row.get("speakers_separated"),
#         "duration_seconds": row.get("duration_seconds") or tx.get("duration_sec"),
#         "incidents": incidents,
#         "highest_severity": row.get("highest_severity") or parsed.get("highest_severity") or "None",
#         "transcript_vtt": vtt,
#         "transcript_metrics": tx,
#         # The audit's own written analysis. Without these the AI has only scores to go on.
#         "executive_synthesis": parsed.get("executive_synthesis") or "",
#         "top_strength": parsed.get("top_strength") or "",
#         "highest_leverage_fix": parsed.get("highest_leverage_fix") or "",
#         "missed_opportunities": parsed.get("missed_opportunities") or [],
#     }


# def count_rep_reports_for_period(
#     *,
#     rep_id: str,
#     start_date_str: str,
#     num_weeks: int,
# ) -> dict[str, int]:
#     """
#     Lightweight count of reports in the selected Mon-Sun weeks and the equal
#     preceding comparison window. Never fetches HTML or audio blobs.
#     """
#     _, benchmark_ids = load_benchmark_data()
#     start_d = _monday_of(date.fromisoformat(start_date_str))
#     num_weeks = max(1, min(12, int(num_weeks)))
#     end_d = start_d + timedelta(days=num_weeks * 7 - 1)
#     prev_start_d = start_d - timedelta(days=num_weeks * 7)
#     prev_end_d = start_d - timedelta(days=1)

#     sql_min = prev_start_d - timedelta(days=45)
#     sql_max = end_d + timedelta(days=45)
#     rep_id_clean = (rep_id or "").strip().lower()

#     from webapp.backend.report_storage import get_storage_backend, list_drive_report_logs

#     if get_storage_backend() == "gdrive":
#         rows = [
#             r for r in list_drive_report_logs(limit=5000)
#             if str(r.get("rep_id") or "").strip().lower() == rep_id_clean
#         ]
#     else:
#         sql = text("""
#             SELECT rl.pipeline_id, rl.rep_id, rl.audio_filename, rl.created_at
#             FROM report_logs rl
#             WHERE rl.created_at >= :sql_min
#               AND rl.created_at <= :sql_max
#               AND lower(COALESCE(rl.rep_id, '')) = :rep_id
#         """)

#         db = new_session()
#         try:
#             rows = db.execute(
#                 sql,
#                 {
#                     "sql_min": datetime.combine(sql_min, datetime.min.time()),
#                     "sql_max": datetime.combine(sql_max, datetime.max.time()),
#                     "rep_id": rep_id_clean,
#                 },
#             ).mappings().all()
#         finally:
#             db.close()

#     selected_count = 0
#     previous_count = 0
#     for r in rows:
#         if str(r.get("pipeline_id") or "") in benchmark_ids:
#             continue
#         cd_str = parse_call_date_from_filename(r.get("audio_filename"), r.get("created_at"))
#         if not cd_str:
#             continue
#         cd = date.fromisoformat(cd_str)
#         if start_d <= cd <= end_d:
#             selected_count += 1
#         elif prev_start_d <= cd <= prev_end_d:
#             previous_count += 1

#     return {
#         "selected_count": selected_count,
#         "previous_count": previous_count,
#     }


# def _fetch_call_rows(db: Any, ids: list[str], *, with_html: bool) -> list[dict[str, Any]]:
#     if not ids:
#         return []
#     html_column = """regexp_replace(
#                 COALESCE(rl.report_html_content, ''),
#                 'data:audio/[^;"''\\s)]+;base64,[A-Za-z0-9+/=\\s]+',
#                 '',
#                 'gi'
#             )""" if with_html else "''"
#     sql = text(f"""
#         SELECT
#             rl.id AS log_id,
#             rl.pipeline_id,
#             rl.rep_id,
#             rl.sales_rep_name,
#             rl.customer_name,
#             rl.course_name,
#             rl.review_status,
#             rl.audio_filename,
#             rl.cleaned_vtt_content,
#             {html_column} AS report_html_content,
#             rl.created_at,
#             pj.call_type,
#             pj.trust_stage,
#             pj.methodology_score,
#             pj.compliance_score,
#             pj.pillars,
#             pj.rep_talk_ratio_pct,
#             pj.speakers_separated,
#             pj.duration_seconds,
#             pj.incidents,
#             pj.highest_severity
#         FROM report_logs rl
#         LEFT JOIN pipeline_jobs pj ON pj.id = rl.pipeline_id
#         WHERE CAST(rl.id AS text) IN :ids
#         ORDER BY rl.created_at DESC
#     """).bindparams(bindparam("ids", expanding=True))
#     return [dict(r) for r in db.execute(sql, {"ids": ids}).mappings().all()]


# def analyse_rep_by_period(
#     *,
#     rep_id: str,
#     rep_name: str,
#     start_date_str: str,
#     num_weeks: int,
#     extra_html_files: Optional[list[tuple[str, str]]] = None,
# ) -> dict[str, Any]:
#     """
#     Option A: Fetch selected full Mon-Sun weeks + equal preceding weeks for
#     comparison + team calls in the selected window.
#     NEVER fetches audio_bytes and strips base64 audio in SQL.
#     """
#     _, benchmark_ids = load_benchmark_data()

#     start_d = _monday_of(date.fromisoformat(start_date_str))
#     num_weeks = max(1, min(12, int(num_weeks)))
#     end_d = start_d + timedelta(days=num_weeks * 7 - 1)
#     prev_start_d = start_d - timedelta(days=num_weeks * 7)
#     prev_end_d = start_d - timedelta(days=1)

#     # Broad SQL window on created_at so we don't miss calls whose audio_filename YYMMDD differs
#     sql_min = prev_start_d - timedelta(days=45)
#     sql_max = end_d + timedelta(days=45)

#     from webapp.backend.report_storage import (
#         download_drive_file_text,
#         get_storage_backend,
#         list_drive_report_logs,
#     )

#     groups: dict[str, list[dict[str, Any]]] = {"current": [], "previous": [], "team": []}
#     rep_id_clean = (rep_id or "").strip().lower()

#     if get_storage_backend() == "gdrive":
#         drive_rows = list_drive_report_logs(limit=5000)
#         wanted_entries: list[tuple[str, dict[str, Any]]] = []
#         for r in drive_rows:
#             pid = str(r.get("pipeline_id") or r.get("id") or "")
#             if pid in benchmark_ids:
#                 continue
#             cd_str = parse_call_date_from_filename(r.get("audio_filename"), r.get("created_at"))
#             if not cd_str:
#                 continue
#             cd = date.fromisoformat(cd_str)
#             is_rep = str(r.get("rep_id") or "").strip().lower() == rep_id_clean
#             if start_d <= cd <= end_d:
#                 wanted_entries.append(("current" if is_rep else "team", r))
#             elif prev_start_d <= cd <= prev_end_d and is_rep:
#                 wanted_entries.append(("previous", r))

#         def _hydrate_drive_row(item: tuple[str, dict[str, Any]]) -> tuple[str, dict[str, Any]]:
#             grp, entry = item
#             dfiles = entry.get("drive_files") or {}
#             vtt_txt = ""
#             html_txt = ""
#             if dfiles.get("cleaned_vtt"):
#                 try:
#                     vtt_txt = download_drive_file_text(dfiles["cleaned_vtt"])
#                 except Exception:
#                     vtt_txt = ""
#             if grp != "team" and dfiles.get("html"):
#                 try:
#                     html_txt = download_drive_file_text(dfiles["html"])
#                 except Exception:
#                     html_txt = ""
#             row_dict = {
#                 **entry,
#                 "cleaned_vtt_content": vtt_txt,
#                 "report_html_content": html_txt,
#             }
#             return grp, _row_to_call(row_dict)

#         if wanted_entries:
#             with ThreadPoolExecutor(max_workers=6) as pool:
#                 for grp, call_obj in pool.map(_hydrate_drive_row, wanted_entries):
#                     groups[grp].append(call_obj)
#     else:
#         db = new_session()
#         try:
#             # 1. Light query to find the calls: no HTML, no transcripts.
#             found = db.execute(
#                 text("""
#                     SELECT rl.id, rl.pipeline_id, rl.rep_id, rl.audio_filename, rl.created_at
#                     FROM report_logs rl
#                     WHERE rl.created_at >= :sql_min AND rl.created_at <= :sql_max
#                     ORDER BY rl.created_at DESC
#                 """),
#                 {
#                     "sql_min": datetime.combine(sql_min, datetime.min.time()),
#                     "sql_max": datetime.combine(sql_max, datetime.max.time()),
#                 },
#             ).mappings().all()

#             wanted: dict[str, str] = {}  # report_logs.id -> current | previous | team
#             for r in found:
#                 if str(r.get("pipeline_id") or "") in benchmark_ids:
#                     continue
#                 cd_str = parse_call_date_from_filename(r.get("audio_filename"), r.get("created_at"))
#                 if not cd_str:
#                     continue
#                 cd = date.fromisoformat(cd_str)
#                 is_rep = str(r.get("rep_id") or "").strip().lower() == rep_id_clean
#                 if start_d <= cd <= end_d:
#                     wanted[str(r["id"])] = "current" if is_rep else "team"
#                 elif prev_start_d <= cd <= prev_end_d and is_rep:
#                     wanted[str(r["id"])] = "previous"

#             # 2. Full reports for this rep only. The team average needs just scores and transcripts.
#             for with_html in (True, False):
#                 ids = [k for k, group in wanted.items() if (group != "team") == with_html]
#                 for r in _fetch_call_rows(db, ids, with_html=with_html):
#                     groups[wanted[str(r["log_id"])]].append(_row_to_call(r))
#         finally:
#             db.close()

#     current_calls, previous_calls, team_calls = groups["current"], groups["previous"], groups["team"]

#     # Merge any optional HTML reports uploaded alongside Option A
#     if extra_html_files:
#         for fname, content in extra_html_files:
#             parsed = parse_html_report(content)
#             parsed["pipeline_id"] = fname
#             parsed["rep_id"] = rep_id
#             parsed["rep_name"] = parsed.get("rep_name") or rep_name
#             parsed["call_date"] = (
#                 parsed.get("call_date")
#                 or parse_call_date_from_filename(fname)
#                 or start_d.isoformat()
#             )
#             current_calls.append(parsed)

#     current_calls = _without_repeats(current_calls)
#     previous_calls = _without_repeats(previous_calls)
#     team_calls = _without_repeats(team_calls)

#     if not current_calls:
#         return {
#             "no_data": True,
#             "message": "No data available for this rep in this period. Upload the HTML reports to analyse them.",
#             "rep_name": rep_name,
#             "rep_id": rep_id,
#         }

#     period_label = f"{start_d.strftime('%-d %b')} to {end_d.strftime('%-d %b %Y')}"
#     prev_label = f"{prev_start_d.strftime('%-d %b')} to {prev_end_d.strftime('%-d %b %Y')}"

#     report = _assemble_rep_report(
#         mode="database",
#         rep_name=rep_name or current_calls[0].get("rep_name") or rep_id,
#         rep_id=rep_id,
#         period_label=period_label,
#         previous_period_label=prev_label,
#         current_calls=current_calls,
#         previous_calls=previous_calls,
#         team_calls=team_calls,
#     )
#     return {"no_data": False, "reports": [report]}


# # ---------------------------------------------------------------------------
# # Option B: Analyse Uploaded HTML Reports
# # ---------------------------------------------------------------------------

# def analyse_uploaded_reports(html_files: list[tuple[str, str]]) -> dict[str, Any]:
#     """
#     Option B: Parse uploaded HTML reports (audio already stripped in browser).
#     Groups by rep and produces one report per rep.
#     """
#     by_rep: dict[str, list[dict[str, Any]]] = defaultdict(list)

#     for fname, content in html_files:
#         parsed = parse_html_report(content)
#         rep = (parsed.get("rep_name") or "Unknown Rep").strip()
#         parsed["pipeline_id"] = fname
#         parsed["rep_id"] = ""
#         parsed["call_date"] = parsed.get("call_date") or parse_call_date_from_filename(fname) or date.today().isoformat()
#         by_rep[rep].append(parsed)

#     reports = []
#     for rep_name, calls in sorted(by_rep.items()):
#         calls = _without_repeats(calls)
#         calls.sort(key=lambda x: str(x.get("call_date") or ""))
#         total = f"{len(calls)} uploaded call{'' if len(calls) == 1 else 's'}"
#         # With enough calls, compare older with newer. The text always covers every upload.
#         mid = len(calls) // 2 if len(calls) >= 2 * MIN_CALLS_FOR_TREND else 0
#         reports.append(
#             _assemble_rep_report(
#                 mode="uploaded",
#                 rep_name=rep_name,
#                 rep_id="",
#                 period_label=total,
#                 previous_period_label=f"the oldest {mid}" if mid else "",
#                 current_calls=calls[mid:],
#                 previous_calls=calls[:mid],
#                 team_calls=[],
#                 calls_to_explain=calls,
#             )
#         )

#     return {"no_data": False, "reports": reports}

"""
Sales Rep Analysis service: Option A (a rep and a period from the database)
and Option B (uploaded HTML reports).

How it works
  1. Each call is read once by the AI. The result ("call facts") is saved in rep_call_facts,
     so later reports need no AI for that call.
  2. Python counts everything: scores, trends, graphs, best examples.
  3. The AI writes the text from those counts. Quotes and times come from the transcript,
     and any percentage or count that is not in the data is removed.

Rules
  - Never uses `total_score`.
  - Benchmark calls are left out of rep and team figures, and the rep is left out of the team.
  - A failed AI step is reported, never replaced with made-up text.
  - `audio_bytes` is read only by get_recording_clip(), when someone presses Play.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import json
import logging
import os
import random
import re
import shutil
import statistics
import subprocess
import tempfile
import threading
import time
from collections import defaultdict
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, NamedTuple, Optional

from sqlalchemy import bindparam, text

from src.api.db import new_session
from webapp.backend.html_report_parser import parse_call_date_from_filename, parse_html_report
from webapp.backend.label_mapper import map_incident_item_name

logger = logging.getLogger(__name__)

_BENCHMARK_PATH = Path(__file__).resolve().parent / "benchmark_calls.json"

FACTS_VERSION = 1              # raise this when the script or the reading prompt changes: calls are then read again
MIN_CALLS_FOR_TREND = 5        # fewer calls than this in either period: no Better/Worse label
MIN_TEAM_CALLS = 10            # fewer team calls with facts than this: no team figures
MIN_CALLS_PER_SIDE = 5         # a habit is compared only with this many calls on both sides
UNRELIABLE_TALK_RATIO = 95.0   # at or above this, the speakers were not separated
CUSTOMER_TALK_TARGET = 40      # percent of the words
READ_WAIT_SECONDS = 20         # how long one request waits for calls to be read before reporting progress
RETRY_FAILED_AFTER = 600       # seconds before a call that could not be read is tried again
FULL_TRANSCRIPTS = 6           # up to this many calls, the writer also gets the whole transcripts
MAX_IN_MEMORY = 4000           # saved calls kept in memory


# ---------------------------------------------------------------------------
# The call script (from the Skill criteria sheet). Change it here, then raise FACTS_VERSION.
# ---------------------------------------------------------------------------

class Item(NamedTuple):
    key: str
    label: str   # short name for the graph
    check: str   # what the AI looks for


class Stage(NamedTuple):
    key: str
    name: str
    short: str   # name under a narrow column; "|" breaks the line
    low: int     # target time in seconds
    high: int
    items: tuple[Item, ...]


SCRIPT: tuple[Stage, ...] = (
    Stage("introduction", "Introduction", "Intro", 30, 60, (
        Item("greeting", "Greeting", "the rep greets the customer"),
        Item("rep_name", "Rep name", "the rep says their own name"),
        Item("company", "Company", "the rep names their company (Accredian, however it is spelled)"),
        Item("programme", "Programme", "the rep names the programme"),
        Item("institute", "Institute", "the rep names the institute"),
    )),
    Stage("profiling", "Profiling", "Profile", 180, 240, (
        Item("designation", "Designation", "the customer's current designation and company come out"),
        Item("kras", "KRAs", "at least 2 of the customer's key responsibilities come out"),
        Item("team_size", "Team size", "the customer's team size comes out"),
        Item("experience", "Experience", "the customer's years of work experience come out"),
        Item("qualification", "Qualification", "the customer's highest qualification comes out"),
    )),
    Stage("needs", "Need identification", "Needs", 180, 240, (
        Item("reason", "Reason", "why the customer is looking for this programme comes out"),
        Item("goal", "5-10 yr goal", "the rep asks for the role or designation the customer wants in the coming years"),
        Item("skills", "3 skills", "at least 3 skills the customer wants to build come out"),
        Item("current_ctc", "Current CTC", "the current CTC comes out"),
        Item("target_ctc", "Target CTC", "the rep asks for the expected CTC"),
    )),
    Stage("vision", "Vision setting", "Vision", 240, 240, (
        Item("roadmap", "Roadmap", "the rep gives a roadmap to the customer's goal"),
        Item("skills_needed", "Skills needed", "the rep names the skills that goal needs"),
        Item("credibility", "Credibility", "the rep explains why a strong institute or certificate matters for that goal"),
    )),
    Stage("mapping", "Programme mapping", "Mapping", 360, 480, (
        Item("name_length", "Name, length", "the rep gives the programme name and its duration"),
        Item("curriculum", "Curriculum", "the rep explains the pillars or curriculum"),
        Item("usps", "USPs", "the rep explains what is special about the programme"),
        Item("batch", "Batch", "the rep gives batch or start date details"),
        Item("pillar_choice", "Pillar choice", "the rep asks which pillar the customer likes or needs most"),
    )),
    Stage("intent_1", "Intent check 1", "Intent|1", 30, 30, (
        Item("asked_fit", "Asked if it fits", "after the curriculum and BEFORE the fee, the rep asks if the programme fits the customer's goals"),
    )),
    Stage("fee", "Fee structure", "Fee", 60, 60, (
        Item("fee_gst", "Fee with GST", "the rep states the programme fee and mentions GST"),
        Item("emi", "EMI option", "the rep mentions EMI or instalments"),
    )),
    Stage("intent_2_3", "Intent checks 2 and 3", "Intent|2, 3", 30, 30, (
        Item("scholarship", "Scholarship", "the rep mentions a scholarship"),
        Item("keen", "Asked if keen", "the rep asks if the customer is keen to join, or if the fee is within budget"),
        Item("screening", "Screening", "the rep explains the screening process"),
        Item("registration", "Registration", "the rep mentions the registration amount"),
    )),
    Stage("closure", "Closure and urgency", "Closure", 300, 300, (
        Item("slot", "Screening slot", "a screening or interview slot is agreed"),
        Item("urgency", "Urgency", "the rep gives a reason to act soon"),
        Item("follow_up", "Follow-up", "a fixed time for the next contact is agreed"),
        Item("institute_value", "Institute value", "the rep repeats why this institute is worth it"),
    )),
)
STAGE_KEYS = [s.key for s in SCRIPT]
STAGE_BY_KEY = {s.key: s for s in SCRIPT}

RULES = {
    "no_sir": "No “sir” or “ma’am”",
    "no_behalf": "No “calling on behalf of”",
    "need_yes": "Need summary got a yes",
    "vague": "Followed up vague answers",
    "fee_includes": "Said what the fee includes",
    "brochure": "Offered to send the brochure",
}
OBJECTIONS = {
    "think": "“I’ll think about it”",
    "fee": "Fee is too high",
    "time": "No time for classes",
    "approval": "Needs approval at home",
    "relevance": "Not relevant to my role",
    "other": "Other doubts",
}


# ---------------------------------------------------------------------------
# Benchmark Loader (easy to replace via benchmark_calls.json)
# ---------------------------------------------------------------------------

def load_benchmark_data() -> tuple[list[dict[str, Any]], set[str]]:
    """Return (benchmark_calls_list, benchmark_ids_set)."""
    if not _BENCHMARK_PATH.exists():
        return [], set()
    try:
        data = json.loads(_BENCHMARK_PATH.read_text(encoding="utf-8"))
        calls = data.get("calls") or []
        ids = {str(x).strip() for x in (data.get("benchmark_ids") or []) if x}
        for c in calls:
            if c.get("id"):
                ids.add(str(c["id"]).strip())
            if c.get("pipeline_id"):
                ids.add(str(c["pipeline_id"]).strip())
        return calls, ids
    except Exception as exc:
        logger.warning(f"Failed to load benchmark_calls.json: {exc}")
        return [], set()


def _monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _avg(values: list[float]) -> Optional[float]:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    return round(sum(clean) / len(clean), 1)


def _trend_label(curr: Optional[float], prev: Optional[float]) -> str:
    if curr is None or prev is None:
        return ""
    if abs(curr - prev) < 3.0:
        return "Level"
    return "Better" if curr > prev else "Worse"


def _whole(value: float) -> int:
    """Round halves up, the same way the page does."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


# ---------------------------------------------------------------------------
# Talking to the model
# ---------------------------------------------------------------------------

class AIStepError(RuntimeError):
    """An AI step failed. The message says why and is shown on the page."""


def _model_name(*preferred: str) -> str:
    for key in (*preferred, "REP_ANALYSIS_MODEL", "OPENROUTER_DEFAULT_MODEL"):
        if os.environ.get(key, "").strip():
            return os.environ[key].strip()
    return "google/gemini-3.1-pro-preview"


def _llm_json(system_prompt: str, user_prompt: str, *, max_tokens: int, temperature: float,
              model: Optional[str] = None) -> dict[str, Any]:
    """One model call that returns a JSON object, or raises AIStepError with the real reason."""
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise AIStepError("OPENROUTER_API_KEY is not set on the server")
    from src.api.llm_client import get_openrouter_client

    model = model or _model_name()
    request = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    client = get_openrouter_client()
    try:
        resp = client.chat.completions.create(**request, response_format={"type": "json_object"})
    except Exception as exc:
        if "response_format" not in str(exc):
            raise AIStepError(f"{model}: {type(exc).__name__}: {exc}") from exc
        try:  # this model has no JSON mode
            resp = client.chat.completions.create(**request)
        except Exception as exc2:
            raise AIStepError(f"{model}: {type(exc2).__name__}: {exc2}") from exc2

    choices = getattr(resp, "choices", None)
    if not choices:
        raise AIStepError(f"{model} returned no answer: {getattr(resp, 'error', None) or 'no reason given'}")
    raw = (choices[0].message.content or "").strip()
    data = _extract_json_object(raw)
    if data is None:
        if getattr(choices[0], "finish_reason", None) == "length":
            raise AIStepError(f"{model} ran out of space: the answer was cut off at max_tokens={max_tokens}")
        raise AIStepError(f"{model} did not return JSON. It started with: {raw[:160]!r}")
    return data


def _extract_json_object(raw: str) -> Optional[dict[str, Any]]:
    text_s = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE).strip()
    for candidate in (text_s,):
        try:
            obj = json.loads(candidate, strict=False)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    m = re.search(r"\{.*\}", text_s, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(0), strict=False)
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None
    return None


# ---------------------------------------------------------------------------
# Reading a transcript
# ---------------------------------------------------------------------------

def _seconds(ts: Any) -> Optional[int]:
    parts = re.findall(r"\d+", str(ts or "").split(".")[0])
    if not 2 <= len(parts) <= 3:
        return None
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def clock(seconds: Optional[int]) -> str:
    if seconds is None:
        return ""
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def _read_transcript(vtt: str) -> list[dict[str, Any]]:
    """[{t, end, who, said, plain}]. t and end are seconds; plain is what quotes are compared with."""
    cues = re.findall(
        r"(\d\d:\d\d:\d\d)\.\d+\s*-->\s*(\d\d:\d\d:\d\d)[^\n]*\n((?:(?!\n\s*\n)[\s\S])+)", (vtt or "").replace("\r", "")
    )
    lines = []
    for start, end, body in cues:
        body = re.sub(r"\s+", " ", body).strip()
        body = re.sub(r"(?<=[a-z][.?!])(?=[A-Z])", " ", body)  # "Yeah.Of course" -> "Yeah. Of course"
        m = re.match(r"\[([^\]]+)\]:\s*(.*)", body)
        who, said = (m.group(1), m.group(2)) if m else ("Unknown", body)
        who = {"SALES_REP": "Rep", "CUSTOMER": "Customer"}.get(who.upper().replace(" ", "_"), who)
        if said:
            lines.append({"t": _seconds(start), "end": _seconds(end), "who": who, "said": said, "plain": _norm(said)})
    return lines


def _norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", str(s).lower(), flags=re.UNICODE).strip()


def _find_quote(lines: list[dict], quote: Any, near: Any = None) -> Optional[int]:
    """Index of the line where the quote is really said, or None. A quote may run over several lines."""
    wanted = _norm(quote or "")
    if len(wanted) < 3:
        return None
    hits = []
    for i, line in enumerate(lines):
        block = " ".join(x["plain"] for x in lines[i:i + 5])
        if 0 <= block.find(wanted) <= len(line["plain"]):  # it starts in this line
            hits.append(i)
    target = near if isinstance(near, int) else _seconds(near)
    if hits:
        return hits[0] if target is None else min(hits, key=lambda i: abs(lines[i]["t"] - target))
    # The AI may tidy a word or two. Accept a near match close to the time it gave.
    # What the reader sees is always the transcript's own wording.
    words = wanted.split()
    if target is None or len(words) < 4:
        return None
    best, best_at = 0.0, None
    for i, line in enumerate(lines):
        if abs(line["t"] - target) > 20:
            continue
        block = " ".join(x["plain"] for x in lines[i:i + 5]).split()
        for first in range(len(line["plain"].split())):  # the quote may start anywhere in the line
            part = block[first:first + len(words) + 2]
            if 2 * len(set(words) & set(part)) < len(set(words)):
                continue
            same = sum(b.size for b in difflib.SequenceMatcher(None, words, part, autojunk=False).get_matching_blocks()) / len(words)
            if same > best:
                best, best_at = same, i
    return best_at if best >= 0.75 else None


_FILLER = re.compile(r"^(?:(?:yeah|yes|ok|okay|mhmm|hmm|right|correct|sure|no)\b[\s.,!?]*)+$", re.I)


def _exchange(lines: list[dict], i: int, replies: int = 4) -> tuple[list[dict], dict[str, int]]:
    """The conversation around line i (what led up to it, and what came next) and the clip to play."""
    # Small words like "okay" are left out, except the first reply: a one-word answer often says a lot.
    before = [x for x in lines[max(0, i - 6):i] if not _FILLER.match(x["said"])][-2:]
    answer = next((x for x in lines[i + 1:i + 5] if x["who"] != lines[i]["who"]), None)
    after = [x for x in lines[i + 1:i + 9] if x is answer or not _FILLER.match(x["said"])][:replies]
    shown = [*before, lines[i], *after]

    def cut(s: str) -> str:
        return s if len(s) <= 230 else s[:230].rsplit(" ", 1)[0] + "..."

    start = max(0, min(shown[0]["t"], lines[i]["t"] - 15))
    start = max(start, lines[i]["t"] - 45)
    end = min(lines[-1]["end"] or lines[-1]["t"] + 5, max(lines[i]["t"] + 45, min(shown[-1]["end"] or 0, lines[i]["t"] + 75)))
    return (
        [{"time": clock(x["t"]), "who": x["who"], "said": cut(x["said"]), "key": x is lines[i]} for x in shown],
        {"start": int(start), "end": int(max(end, start + 5))},
    )


# ---------------------------------------------------------------------------
# Step 1: read one call with AI, and keep only what the transcript proves
# ---------------------------------------------------------------------------

def _build_read_prompt() -> str:
    stages = "\n".join(f'- {s.key}: {s.name}' for s in SCRIPT)
    items = "\n".join(f"- {i.key}: {i.check}" for s in SCRIPT for i in s.items)
    return f"""You read one sales call for a training team. The rep sells an education programme to a working professional. Lines look like "mm:ss Speaker: words".

Record what happened. Be strict and fair: mark something only if the transcript shows it. Copy quotes word for word, 3 to 25 words, from one place. Never invent a quote or a time. If the speaker labels look wrong, work out who is speaking from the words.

STAGES: split the whole call into parts, in order. A stage can come back later in the call.
{stages}

SCRIPT ITEMS: for each one that happened give {{"time": "mm:ss", "quote": "the words that show it"}}, otherwise null.
{items}

OTHER CHECKS
- need_yes: the rep sums up what the customer wants AND the customer clearly agrees with that summary. "Right?" as a habit is not a summary, and an answer to something else is not agreement.
- vague: "none" if the customer gave no vague answer, "followed_up" if the rep asked again and got a clear one, "accepted" if the rep moved on.
- fee_includes: the rep says what the fee includes.
- brochure: the rep offers to send the brochure or programme details.
- fee: the moment the rep first states the programme fee. The customer's salary or CTC is not a fee.
- committed: the customer clearly agrees to a specific next step, such as an interview slot. "Okay" or "send me details" is not enough.
- cues: moments when the customer shares a feeling or a change in life ("feeling"), a personal detail ("detail") or a worry about themselves ("worry"). Doubts about the course, the fee or the time are objections, not cues. answered is true only if the rep names it or asks about it before moving on. "Okay", "I understand" or "makes sense" alone is false.
- objections: every real doubt or stall. type is think ("I'll think about it", "I'll get back to you"), fee, time, approval (needs to ask family or a manager), relevance (not useful for my role) or other. settled is true only if the customer accepts the answer or moves forward.

MOMENTS: the 2 to 5 moments a coach would play back, good and bad. Pick ones that make sense on their own. theme is one of: need, empathy, talking, fit, fee, objection, closure, other. example_score is 1 to 5: 5 means it shows the point perfectly in under a minute.

Return only JSON:
{{
 "customer_profile": "who the customer is, at most 15 words, no name",
 "follow_up_call": false,
 "stages": [{{"stage": "introduction", "start": "00:00"}}],
 "items": {{"greeting": {{"time": "mm:ss", "quote": ""}}, "team_size": null}},
 "need_yes": {{"time": "mm:ss", "quote": "the rep's summary", "customer_reply": "the customer's yes"}},
 "vague": "none",
 "fee_includes": {{"time": "mm:ss", "quote": ""}},
 "brochure": null,
 "fee": {{"time": "mm:ss", "quote": ""}},
 "committed": null,
 "cues": [{{"type": "feeling", "time": "mm:ss", "quote": "customer's words", "rep_reply": "rep's words", "answered": false}}],
 "objections": [{{"type": "think", "time": "mm:ss", "quote": "customer's words", "rep_reply": "rep's words", "settled": false}}],
 "moments": [{{"kind": "problem", "theme": "fit", "time": "mm:ss", "quote": "", "context": "1-2 sentences: what had happened before this moment", "what_happened": "1-2 sentences: what the rep did and how the customer reacted", "example_score": 4}}],
 "story": {{"what_happened": "60-90 words: what the customer wanted, what worried them, how it ended and why", "turning_point": "one sentence", "time": "mm:ss", "next_time": "one sentence of advice for the rep"}}
}}
List every script item key. Write about the rep as "the rep", without he or she."""


_READ_PROMPT = _build_read_prompt()


def _dicts(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _check_facts(raw: dict[str, Any], lines: list[dict], speakers_separated: Any, talk_ratio: Any) -> dict[str, Any]:
    """Turn the AI answer into facts. Anything whose quote is not in the transcript is dropped."""
    def proof(item: Any, reply_key: Optional[str] = None) -> Optional[int]:
        if not isinstance(item, dict):
            return None
        at = _find_quote(lines, item.get("quote"), item.get("time"))
        if at is not None and reply_key and _find_quote(lines, item.get(reply_key), lines[at]["t"]) is None:
            return None
        return at

    def words(rows: Iterable[dict], who: str) -> int:
        return sum(len(x["said"].split()) for x in rows if x["who"] == who)

    rep_words, customer_words = words(lines, "Rep"), words(lines, "Customer")
    share = 100 * rep_words / (rep_words + customer_words) if rep_words + customer_words else 100
    reliable = speakers_separated is not False and share < UNRELIABLE_TALK_RATIO and not (
        talk_ratio is not None and float(talk_ratio) >= UNRELIABLE_TALK_RATIO
    )

    # Stages: each one runs until the next begins, so together they cover the whole call.
    blocks = []
    for b in _dicts(raw.get("stages")):
        start, key = _seconds(b.get("start")), str(b.get("stage"))
        if start is not None and key in STAGE_BY_KEY and start < (lines[-1]["end"] or lines[-1]["t"] + 1):
            blocks.append((start, key))
    blocks.sort()
    if blocks:
        blocks[0] = (0, blocks[0][1])
    call_end = lines[-1]["end"] or lines[-1]["t"]
    stages: dict[str, dict[str, int]] = {}
    for n, (start, key) in enumerate(blocks):
        end = blocks[n + 1][0] if n + 1 < len(blocks) else call_end + 1
        rows = [x for x in lines if start <= x["t"] < end]
        s = stages.setdefault(key, {"seconds": 0, "rep_words": 0, "customer_words": 0})
        s["seconds"] += max(0, min(end, call_end) - start)
        s["rep_words"] += words(rows, "Rep")
        s["customer_words"] += words(rows, "Customer")

    # Items, checked against their quotes. An item found proves its stage was reached.
    raw_items = raw.get("items") if isinstance(raw.get("items"), dict) else {}
    found = {i.key: proof(raw_items.get(i.key)) for s in SCRIPT for i in s.items}
    fee_at = proof(raw.get("fee"))
    if fee_at is None:
        fee_at = found["fee_gst"]
    if found["asked_fit"] is not None and fee_at is not None and found["asked_fit"] >= fee_at:
        found["asked_fit"] = None  # asked after the fee: too late to count
    reached = {STAGE_KEYS.index(k) for k in stages}
    if fee_at is not None:
        reached.add(STAGE_KEYS.index("fee"))
    follow_up = bool(raw.get("follow_up_call"))
    last = max(reached, default=0)
    first = min((n for n in reached if n), default=0) if follow_up else 0
    # Due: the stages this call should have covered. One skipped on the way counts as missed;
    # one the call never got to does not. A follow-up call starts where the last one stopped.
    due = [k for n, k in enumerate(STAGE_KEYS) if n == 0 or first <= n <= last]

    rep_text = " ".join(x["said"] for x in lines if x["who"] == "Rep").lower()
    need_due, fee_due = "needs" in due, fee_at is not None
    rules = {
        "no_sir": not re.search(r"\b(sir|ma'?am|madam|mam)\b", rep_text.replace("’", "'")) if reliable else None,
        "no_behalf": not re.search(r"on behalf of", rep_text) if reliable else None,
        "need_yes": proof(raw.get("need_yes"), "customer_reply") is not None if need_due else None,
        "vague": {"followed_up": True, "accepted": False}.get(str(raw.get("vague"))),
        "fee_includes": proof(raw.get("fee_includes")) is not None if fee_due else None,
        "brochure": proof(raw.get("brochure")) is not None if fee_due else None,
    }

    def event(at: int, **extra: Any) -> dict[str, Any]:
        said, clip = _exchange(lines, at)
        return {"time": clock(lines[at]["t"]), "exchange": said, "clip": clip, **extra}

    cues, objections, moments = [], [], []
    for c in _dicts(raw.get("cues")):
        at = proof(c)
        if at is not None:
            cues.append(event(at, type=str(c.get("type")),
                              quote=str(c["quote"]), answered=c.get("answered") is True))
    for o in _dicts(raw.get("objections")):
        at = proof(o)
        if at is not None:
            objections.append(event(at, type=str(o.get("type")) if str(o.get("type")) in OBJECTIONS else "other",
                                    quote=str(o["quote"]), settled=o.get("settled") is True, rep_reply=str(o.get("rep_reply") or "")))
    for m in _dicts(raw.get("moments")):
        at = proof(m)
        if at is not None and m.get("kind") in ("strength", "problem"):
            try:
                score = max(1.0, min(5.0, float(m.get("example_score") or 3)))
            except (TypeError, ValueError):
                score = 3.0
            moments.append(event(at, kind=m["kind"], theme=str(m.get("theme") or "other"), quote=str(m["quote"]), score=score,
                                 context=str(m.get("context") or ""), what_happened=str(m.get("what_happened") or "")))

    story = raw.get("story") if isinstance(raw.get("story"), dict) else {}
    return {
        "fingerprint": hashlib.sha256(" ".join(x["plain"] for x in lines).encode()).hexdigest(),
        "profile": str(raw.get("customer_profile") or ""),
        "follow_up": follow_up,
        "seconds": call_end,
        "speakers_reliable": reliable,
        "rep_words": rep_words,
        "customer_words": customer_words,
        "stages": stages,
        "due": due,
        "items": {i.key: found[i.key] is not None for k in due for i in STAGE_BY_KEY[k].items},
        "rules": rules,
        "fee": event(fee_at, quote=lines[fee_at]["said"]) if fee_at is not None else None,
        "committed": proof(raw.get("committed")) is not None,
        "cues": cues,
        "objections": objections,
        "moments": moments,
        "story": {k: str(story.get(k) or "") for k in ("what_happened", "turning_point", "time", "next_time")},
    }


# ---------------------------------------------------------------------------
# Saving and loading call facts
# ---------------------------------------------------------------------------

_FACTS: dict[str, dict[str, Any]] = {}            # call id -> facts
_FAILED: dict[str, tuple[float, str]] = {}        # call id -> (when, why)
_JOBS: dict[str, Future] = {}
_LOCK = threading.Lock()
_READERS = ThreadPoolExecutor(max_workers=int(os.environ.get("REP_ANALYSIS_WORKERS", "8")), thread_name_prefix="rep-read")
_table_missing = False


def _table_problem(exc: Exception) -> None:
    """Reports still work without the table, but every call is then read again after a restart."""
    global _table_missing
    if "does not exist" in str(exc) or "no such table" in str(exc):
        _table_missing = True
        logger.error("The table rep_call_facts is missing. Run rep_call_facts.sql once and restart the server.")
    else:
        logger.error("rep_call_facts could not be used: %s", exc)


def _load_saved_facts(ids: list[str]) -> None:
    ids = [i for i in dict.fromkeys(ids) if i not in _FACTS and not i.startswith("upload:")]
    if not ids or _table_missing:
        return
    db = None
    try:
        db = new_session()
        for n in range(0, len(ids), 200):
            rows = db.execute(
                text("SELECT call_id, facts FROM rep_call_facts WHERE facts_version = :v AND call_id IN :ids")
                .bindparams(bindparam("ids", expanding=True)),
                {"v": FACTS_VERSION, "ids": ids[n:n + 200]},
            ).mappings().all()
            for r in rows:
                _FACTS[str(r["call_id"])] = json.loads(r["facts"]) if isinstance(r["facts"], str) else r["facts"]
    except Exception as exc:
        _table_problem(exc)
    finally:
        if db:
            db.close()


def _save_facts(call_id: str, facts: dict[str, Any], model: str) -> None:
    if _table_missing:
        return
    db = None
    try:
        db = new_session()
        db.execute(
            text("""
                INSERT INTO rep_call_facts (call_id, facts_version, model, facts)
                VALUES (:id, :v, :model, CAST(:facts AS jsonb))
                ON CONFLICT (call_id) DO UPDATE
                SET facts_version = EXCLUDED.facts_version, model = EXCLUDED.model, facts = EXCLUDED.facts, created_at = now()
            """),
            {"id": call_id, "v": FACTS_VERSION, "model": model, "facts": json.dumps(facts, ensure_ascii=False)},
        )
        db.commit()
    except Exception as exc:
        _table_problem(exc)
        if db:
            db.rollback()
    finally:
        if db:
            db.close()


def _read_one(call: dict[str, Any]) -> None:
    call_id = call["id"]
    try:
        if call["source"] == "database":
            _load_saved_facts([call_id])  # another server process may have read it by now
            if call_id in _FACTS:
                return
        vtt, incidents = _transcript(call)
        lines = _read_transcript(vtt)
        if not lines:
            raise AIStepError("there is no transcript")
        body = "\n".join(f"{clock(x['t'])} {x['who']}: {x['said']}" for x in lines)
        model = _model_name("REP_ANALYSIS_READ_MODEL")
        for attempt in (1, 2):
            try:
                raw = _llm_json(_READ_PROMPT, body, max_tokens=20000, temperature=0.0, model=model)
                break
            except AIStepError as exc:
                if attempt == 2 or "OPENROUTER_API_KEY" in str(exc) or " 401" in str(exc):
                    raise
                time.sleep(6 if "429" in str(exc) else 1)
        facts = _check_facts(raw, lines, call.get("speakers_separated"), call.get("rep_talk_ratio_pct"))
        facts["incidents"] = incidents or []
        _FACTS[call_id] = facts
        if call["source"] != "upload":  # uploaded files are not stored
            _save_facts(call_id, facts, model)
    except Exception as exc:
        logger.error("Call %s could not be read: %s", call_id, exc)
        _FAILED[call_id] = (time.monotonic(), str(exc) or type(exc).__name__)


def _read_calls(calls: list[dict[str, Any]], wait_seconds: float = READ_WAIT_SECONDS) -> dict[str, int]:
    """Read what has not been read yet, in the background. Returns {ready, total} after at most wait_seconds."""
    if len(_FACTS) > MAX_IN_MEMORY and not _table_missing:
        for key in [k for k in _FACTS if not k.startswith("upload:")]:
            _FACTS.pop(key, None)
    _load_saved_facts([c["id"] for c in calls])
    with _LOCK:
        for c in random.sample(calls, len(calls)):  # random order: two server processes then rarely read the same call
            failed = _FAILED.get(c["id"])
            if failed and time.monotonic() - failed[0] > RETRY_FAILED_AFTER:
                _FAILED.pop(c["id"])
                failed = None
            if c["id"] not in _FACTS and not failed and c["id"] not in _JOBS:
                _JOBS[c["id"]] = _READERS.submit(_read_one, c)
        running = [_JOBS[c["id"]] for c in calls if c["id"] in _JOBS]
    wait(running, timeout=wait_seconds)
    with _LOCK:
        for key in [k for k, job in _JOBS.items() if job.done()]:
            _JOBS.pop(key)
    done = 0
    for c in calls:
        c["facts"] = _FACTS.get(c["id"])
        done += c["facts"] is not None or c["id"] in _FAILED
    return {"ready": done, "total": len(calls)}


def _forget_failures(calls: list[dict[str, Any]]) -> None:
    """Once a report is out, the next Generate tries the calls that failed again."""
    for c in calls:
        _FAILED.pop(c["id"], None)


def _transcript(call: dict[str, Any]) -> tuple[str, list]:
    if call.get("transcript_vtt") or call["source"] != "database":
        return call.get("transcript_vtt") or "", call.get("incidents") or []
    return _fetch_content(call)


def _incidents(call: dict[str, Any]) -> list:
    """The list on the job is the latest one (a reviewer may have changed it). Otherwise use what was in the report."""
    listed = call.get("incidents")
    if listed is None or (not listed and call.get("incident_count")):
        return call["facts"].get("incidents") or []
    return listed


def _committed(call: dict[str, Any]) -> bool:
    """The audit's final trust stage ("I'll decide") decides. The same rule is used for rep, team and benchmarks."""
    stage = re.sub(r"[^a-z0-9]", "", str(call.get("trust_stage") or "").lower())
    if stage:
        return "decide" in stage or stage in ("5", "55")
    return bool((call.get("facts") or {}).get("committed"))


def _outcome(call: dict[str, Any]) -> str:
    if _committed(call):
        return "Committed"
    return "Did not commit" if call["facts"]["fee"] else "Ended before the fee"


# ---------------------------------------------------------------------------
# Step 2: count
# ---------------------------------------------------------------------------

def _pct(done: float, total: float) -> Optional[int]:
    return _whole(100 * done / total) if total else None


def _stats(calls: list[dict[str, Any]]) -> dict[str, Any]:
    facts = [c["facts"] for c in calls]
    talk = [f for f in facts if f["speakers_reliable"]]
    customer = sum(f["customer_words"] for f in talk)
    share = 100 * customer / (customer + sum(f["rep_words"] for f in talk)) if customer else None
    items = [v for f in facts for v in f["items"].values()]
    cues = [c["answered"] for f in facts for c in f["cues"]]
    objections = [o["settled"] for f in facts for o in f["objections"]]
    fee = [c for c in calls if c["facts"]["fee"]]
    return {
        "calls": len(calls),
        "fee_calls": len(fee),
        "committed": sum(map(_committed, fee)),
        "commit_pct": _pct(sum(map(_committed, fee)), len(fee)),
        "fee_pct": _pct(len(fee), len(calls)),
        "items_done": sum(items), "items_due": len(items), "script_pct": _pct(sum(items), len(items)),
        "cues_answered": sum(cues), "cues_total": len(cues), "empathy_pct": _pct(sum(cues), len(cues)),
        "objections_settled": sum(objections), "objections_total": len(objections),
        "objections_pct": _pct(sum(objections), len(objections)),
        "customer_talk_pct": _whole(share) if share is not None else None,
        "conversation_pct": min(100, _whole(100 * share / CUSTOMER_TALK_TARGET)) if share is not None else None,
        "methodology_pct": _avg([float(c["methodology_pct"]) for c in calls if c.get("methodology_pct") is not None]),
    }


def _weeks(previous: list[dict], current: list[dict]) -> list[dict[str, Any]]:
    out = []
    for calls, is_previous in ((previous, True), (current, False)):
        by_week: dict[date, list[dict]] = defaultdict(list)
        for c in calls:
            try:
                by_week[_monday_of(date.fromisoformat(str(c.get("call_date"))[:10]))].append(c)
            except ValueError:
                continue
        out += [{"label": f"{d.day} {d:%b}", "previous": is_previous, "stats": _stats(by_week[d])} for d in sorted(by_week)]
    return out


def _target(low: int, high: int) -> str:
    def one(s: int) -> str:
        return f"{s // 60} min" if s >= 60 else f"{s}s"
    if low == high:
        return one(low)
    return f"{low // 60} to {high // 60} min" if low >= 60 else f"{one(low)} to {one(high)}"


def _build_graphs(current: list[dict], previous: list[dict], benchmarks: list[dict], team: Optional[dict]) -> dict[str, Any]:
    """Data for every graph on the page and in the PDF. A graph with nothing to show is left out."""
    now, before = _stats(current), _stats(previous) if previous else None
    bench = _stats(benchmarks) if benchmarks else None
    weeks = _weeks(previous, current)
    graphs: dict[str, Any] = {}

    points = [{"label": w["label"], "previous": w["previous"], "pct": w["stats"]["commit_pct"],
               "done": w["stats"]["committed"], "total": w["stats"]["fee_calls"]} for w in weeks if w["stats"]["fee_calls"]]
    if len(points) >= 3:
        graphs["commitment_trend"] = {"points": points, "team_pct": team["commit_pct"] if team else None}

    if now["calls"] > 1:
        def reached(key: str) -> int:
            return sum(key in c["facts"]["stages"] for c in current)
        steps = [("All calls", now["calls"]), ("Need identification", reached("needs")), ("Programme mapping", reached("mapping")),
                 ("Heard the fee", now["fee_calls"]), ("Committed", now["committed"])]
        graphs["funnel"] = {"steps": [{"label": n, "count": v, "pct": _pct(v, now["calls"])} for n, v in steps]}

    cards = []
    for key, name, measure, detail in (
        ("script_pct", "Adherence to script", "Script items covered", f"{now['items_done']} of {now['items_due']} items"),
        ("conversation_pct", "Conversational style", f"Customer talk vs {CUSTOMER_TALK_TARGET}% target", f"Customer: {now['customer_talk_pct']}% of words"),
        ("empathy_pct", "Empathy", "Personal cues answered", f"{now['cues_answered']} of {now['cues_total']} cues"),
        ("objections_pct", "Objection handling", "Objections settled", f"{now['objections_settled']} of {now['objections_total']} settled"),
    ):
        if now[key] is not None:
            cards.append({
                "name": name, "measure": measure, "detail": detail, "pct": now[key],
                "previous_pct": before[key] if before else None,
                "benchmark_pct": bench[key] if bench else None,
                "points": [{"label": w["label"], "previous": w["previous"], "pct": w["stats"][key]} for w in weeks],
            })
    if cards:
        graphs["skills"] = {"cards": cards}

    rows = []
    for s in SCRIPT:
        spent = [c["facts"]["stages"][s.key]["seconds"] for c in current if s.key in c["facts"]["stages"]]
        if not spent:
            continue
        low, high = (s.low * 0.85, s.high * 1.15) if s.low == s.high else (s.low, s.high)  # one figure: allow 15%
        short, long_ = sum(x < low for x in spent), sum(x > high for x in spent)
        typical = int(statistics.median(spent))
        rows.append({"stage": s.name, "target": _target(s.low, s.high), "calls": len(spent), "typical": typical,
                     "short": short, "on": len(spent) - short - long_, "long": long_,
                     "gap": typical - s.low if typical < low else typical - s.high if typical > high else 0})
    if rows:
        graphs["time"] = {"mode": "share" if now["calls"] >= 5 else "typical", "rows": rows}

    rows = []
    for s in SCRIPT:
        parts = [c["facts"]["stages"][s.key] for c in current if s.key in c["facts"]["stages"] and c["facts"]["speakers_reliable"]]
        cust, rep = sum(p["customer_words"] for p in parts), sum(p["rep_words"] for p in parts)
        if cust + rep:
            rows.append({"stage": s.name, "short": s.short, "pct": _pct(cust, cust + rep)})
    if len(rows) >= 3:
        graphs["talk"] = {"target": CUSTOMER_TALK_TARGET, "rows": rows}

    rows = []
    for s in SCRIPT:
        due = [c["facts"]["items"] for c in current if s.key in c["facts"]["due"]]
        if due:
            items = [{"label": i.label, "done": sum(d[i.key] for d in due), "total": len(due)} for i in s.items]
            for i in items:
                i["pct"] = _pct(i["done"], i["total"])
            rows.append({"stage": s.name, "calls": len(due), "items": items,
                         "pct": _pct(sum(i["done"] for i in items), sum(i["total"] for i in items))})
    graphs["script"] = {"single": now["calls"] == 1, "rows": rows}

    def rule(calls: list[dict], key: str) -> tuple[int, int]:
        known = [c["facts"]["rules"][key] for c in calls if c["facts"]["rules"][key] is not None]
        return sum(known), len(known)
    rows = []
    for key, label in RULES.items():
        done, total = rule(current, key)
        if total:
            rows.append({"label": label, "done": done, "total": total, "pct": _pct(done, total), "previous_pct": _pct(*rule(previous, key))})
    if rows:
        graphs["rules"] = {"single": now["calls"] == 1, "rows": rows}

    fee_calls = [c for c in current if c["facts"]["fee"]]
    shares = {}
    for c in fee_calls:
        p = c["facts"]["stages"].get("mapping")
        if p and c["facts"]["speakers_reliable"] and p["customer_words"] + p["rep_words"]:
            shares[c["id"]] = 100 * p["customer_words"] / (p["customer_words"] + p["rep_words"])
    middle = max(1, _whole(statistics.median(shares.values()))) if shares else 0
    habits = [
        ("Fit checked before the fee", lambda c: c["facts"]["items"].get("asked_fit")),
        ("Every objection settled", lambda c: all(o["settled"] for o in c["facts"]["objections"]) if c["facts"]["objections"] else None),
        (f"Customer talked more in mapping ({middle}%+)", lambda c: shares[c["id"]] >= middle if c["id"] in shares else None),
        ("Need summary got a yes", lambda c: c["facts"]["rules"]["need_yes"]),
        ("Asked which pillar fits best", lambda c: c["facts"]["items"].get("pillar_choice")),
        ("Every personal cue answered", lambda c: all(q["answered"] for q in c["facts"]["cues"]) if c["facts"]["cues"] else None),
    ]
    rows = []
    for label, test in habits:
        yes = [_committed(c) for c in fee_calls if test(c) is True]
        no = [_committed(c) for c in fee_calls if test(c) is False]
        if min(len(yes), len(no)) >= MIN_CALLS_PER_SIDE:
            rows.append({"label": label, "with_pct": _pct(sum(yes), len(yes)), "with_calls": len(yes),
                         "without_pct": _pct(sum(no), len(no)), "without_calls": len(no)})
    if rows:
        graphs["habits"] = {"rows": sorted(rows, key=lambda r: r["without_pct"] - r["with_pct"])[:5]}

    count: dict[str, list[bool]] = defaultdict(list)
    for c in current:
        for o in c["facts"]["objections"]:
            count[o["type"]].append(o["settled"])
    if count:
        graphs["objections"] = {"rows": sorted(
            ({"label": OBJECTIONS[k], "settled": sum(v), "total": len(v)} for k, v in count.items()), key=lambda r: -r["total"])}
    return graphs


def _plain_notes(graphs: dict[str, Any]) -> dict[str, str]:
    """One factual line per graph, counted in code. Used when the AI leaves a graph without a summary."""
    notes: dict[str, str] = {}
    if g := graphs.get("commitment_trend"):
        best, last = max(g["points"], key=lambda p: p["pct"]), g["points"][-1]
        notes["commitment_trend"] = f"The latest week ended at {last['pct']}% ({last['done']} of {last['total']})" + (
            ", the best of the period." if last["pct"] == best["pct"] else f". The best week began on {best['label']}, at {best['pct']}%.")
    if g := graphs.get("funnel"):
        s = g["steps"]
        a, b = max(zip(s, s[1:]), key=lambda p: p[0]["count"] - p[1]["count"])
        notes["funnel"] = f"{s[-1]['count']} of {s[0]['count']} calls ended in a commitment. The biggest drop is between “{a['label']}” and “{b['label']}”, where {a['count'] - b['count']} calls were lost."
    if g := graphs.get("skills"):
        low, high = min(g["cards"], key=lambda c: c["pct"]), max(g["cards"], key=lambda c: c["pct"])
        notes["skills"] = f"The strongest score is {high['name'].lower()} at {high['pct']}%. The one with most room to grow is {low['name'].lower()} at {low['pct']}%."
    if g := graphs.get("time"):
        if g["mode"] == "share":
            worst = min(g["rows"], key=lambda r: r["on"] / r["calls"])
            side = "short" if worst["short"] >= worst["long"] else "long"
            notes["time"] = f"{worst['stage']} is furthest from its target: too {side} on {max(worst['short'], worst['long'])} of {worst['calls']} calls. Treat time as a guide, not a score."
        else:
            worst = max(g["rows"], key=lambda r: abs(r["gap"]))
            notes["time"] = f"{worst['stage']} is furthest from its target of {worst['target']}." if worst["gap"] else "Every stage was close to its target time."
    if g := graphs.get("talk"):
        low, high = min(g["rows"], key=lambda r: r["pct"]), max(g["rows"], key=lambda r: r["pct"])
        notes["talk"] = f"Customers talk most in {high['stage'].lower()} ({high['pct']}%) and least in {low['stage'].lower()} ({low['pct']}%)."
    if g := graphs.get("script"):
        items = [(i["pct"], i["label"], r["stage"]) for r in g["rows"] for i in r["items"]]
        missed = [i for i in sorted(items) if i[0] < 60][:3]
        if g["single"]:
            missed = [i for i in items if i[0] == 0]
            notes["script"] = "Not covered: " + ", ".join(f"{m[1]} ({m[2].lower()})" for m in missed) + "." if missed else "Every script item was covered."
        else:
            notes["script"] = "Covered least: " + ", ".join(f"{m[1]} ({m[0]}%)" for m in missed) + "." if missed else "Every script item is covered on at least 60% of calls."
    if g := graphs.get("rules"):
        low = min(g["rows"], key=lambda r: r["pct"])
        notes["rules"] = ("Every script rule was kept." if low["pct"] == 100 else f"The rule kept least is “{low['label'].strip('“”')}”"
                          + ("." if g["single"] else f", on {low['done']} of {low['total']} calls."))
    if g := graphs.get("habits"):
        top = g["rows"][0]
        notes["habits"] = f"“{top['label']}” has the widest gap: {top['with_pct']}% committed when it happened, {top['without_pct']}% when it didn’t. This shows what goes together, not what causes it."
    if g := graphs.get("objections"):
        still_open = sorted((r for r in g["rows"] if r["total"] > r["settled"]), key=lambda r: r["settled"] - r["total"])
        notes["objections"] = ("Every objection was settled." if not still_open
                               else f"Left open most often: {still_open[0]['label']}, with {still_open[0]['settled']} of {still_open[0]['total']} settled." if still_open[0]["total"] > 2
                               else "Left open: " + ", ".join(r["label"] for r in still_open) + ".")
    return notes


def _collect_compliance_issues(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for c in calls:
        cust = c.get("customer_name") or "Prospect"
        cd = c.get("call_date") or ""
        for inc in _incidents(c):
            sev = str(inc.get("severity") or "L1").upper()
            raw_cat = str(inc.get("category") or "Compliance Issue")
            # Map display name ("stated correctly" -> "stated incorrectly")
            if "—" in raw_cat:
                left, right = raw_cat.split("—", 1)
                cat_display = f"{left.strip()} — {map_incident_item_name(right.strip())}"
            else:
                cat_display = map_incident_item_name(raw_cat)
            key = f"{sev}::{cat_display}"
            entry = grouped.setdefault(key, {
                "severity": sev,
                "category": cat_display,
                "count": 0,
                "examples": [],
            })
            entry["count"] += 1
            if len(entry["examples"]) < 4:
                entry["examples"].append({
                    "customer": cust,
                    "call_date": cd,
                    "timestamp": inc.get("timestamp") or "—",
                    "quote": (inc.get("transcript_quote") or "")[:160],
                })
    sev_order = {"L3": 0, "L2": 1, "L1": 2}
    res = list(grouped.values())
    res.sort(key=lambda x: (sev_order.get(x["severity"], 9), -x["count"]))
    return res


# ---------------------------------------------------------------------------
# Step 3: pick the best examples, then let the AI write
# ---------------------------------------------------------------------------

def _public(call: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    """What the page and PDF need to show one moment and play it."""
    return {
        "customer": call.get("customer_name") or "Customer",
        "pipeline_id": call.get("pipeline_id") or "",
        "profile": call["facts"]["profile"],
        "call_date": call.get("call_date") or "",
        "outcome": _outcome(call),
        "time": event["time"],
        "exchange": event["exchange"],
        "clip": {"source": call["source"], "id": call["clip_id"], **event["clip"]},
    }


def _best_moments(calls: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The clearest examples of each strength and problem, from different customers. {"M1": {...}}"""
    pool = []
    for c in calls:
        f, lost = c["facts"], not _committed(c)
        mine = []
        for m in f["moments"]:
            mine.append((m["score"] + (1 if (m["kind"] == "problem") == lost else 0), m["kind"], m["theme"], m, m["context"], m["what_happened"]))
        for o in f["objections"]:
            label = OBJECTIONS[o["type"]]
            mine.append((3.4 if lost else 2.6, "strength" if o["settled"] else "problem", "objection", o, "",
                         f"Objection: {label}. " + ("The customer accepted the answer." if o["settled"] else "It was left open.")))
        for q in f["cues"]:
            mine.append((2.8, "strength" if q["answered"] else "problem", "empathy", q, "",
                         "The rep responded to a personal remark." if q["answered"] else "A personal remark was passed over."))
        if f["fee"] and f["items"].get("asked_fit") is False:
            mine.append((3.0 if lost else 2.0, "problem", "fit", f["fee"], "", "The fee was given without first asking if the programme fits."))
        mine.sort(key=lambda x: -x[0])
        kept: list[tuple] = []
        for x in mine:  # one entry per moment of the call
            if all(abs(_seconds(x[3]["time"]) - _seconds(k[3]["time"])) > 20 or x[1] != k[1] for k in kept):
                kept.append(x)
        pool += [(x, c) for x in kept]

    pool.sort(key=lambda p: -p[0][0])
    taken: dict[tuple[str, str], list[str]] = defaultdict(list)
    out: dict[str, dict[str, Any]] = {}
    for (score, kind, theme, event, context, happened), c in pool:
        group = taken[(kind, theme)]
        if len(group) >= 4 or (c["id"] in group and len(calls) > 3) or len(out) >= 40:
            continue
        group.append(c["id"])
        out[f"M{len(out) + 1}"] = {"call": c, "event": event, "kind": kind, "theme": theme, "context": context, "happened": happened}
    return out


GRAPH_TOPICS = {
    "commitment_trend": "commitment rate week by week",
    "funnel": "how far the calls got",
    "skills": "the four skill scores",
    "time": "time spent in each stage against the target",
    "talk": "who does the talking in each stage",
    "script": "which script items are covered",
    "rules": "script rules kept",
    "habits": "commitment rate with and without each habit",
    "objections": "objections raised and settled",
}

SYSTEM_PROMPT = """You are an experienced sales coach writing to a rep's manager, who has not heard the calls. The manager wants to know: what is this rep good at, why do customers say no, and what exactly should change?

You get counted results, short stories of calls, and MOMENTS: real examples with their id, the conversation around them and the customer's profile. For a short period you also get the full transcripts.

HOW TO THINK
1. Start from the counts. Which habit goes with a commitment, and which is missing? What improved, what slipped?
2. Find the cause behind the numbers in the stories and moments.
3. For each problem choose the one or two moments that show it best: easy to follow without the rest of the call, and typical, not odd.

WHAT COUNTS AS AN INSIGHT
Say what the rep does, how customers react, and why that affects the sale. A number alone is never a point.
  Weak: "Objection handling is 33%, which needs improvement."
  Strong: "When customers say they will think about it, the reply is to agree and offer the brochure. The worry behind it is never named, so the next call starts from zero."
The strong example shows the style. Never reuse its facts.

RULES
- Use only the input. Never invent a name, number, quote or time.
- Copy percentages and counts exactly as they appear in the input ("41%", "52 of 128", "7 points"). Don't calculate new ones.
- Point to examples only by moment id, in the "moment" fields. Don't write ids or timestamps in the text.
- Use each moment once in holding_back. Problems need moments of kind "problem", strengths need kind "strength".
- "context" must let the manager understand the clip before pressing play: who the customer is, what had been said before, and what goes wrong. 35 to 60 words.
- "try_instead" is one or two sentences the rep could have said at that exact moment, for that customer.
- Habits that go with a commitment don't prove a cause. Word it that way.
- If you have the transcripts, search them before writing that the rep never did something.
- Never invent a discount, seat limit, deadline or other offer in "try_instead" or "say_instead".
- A strength is something done well. Never call a low score a strength. Start with real strengths.
- Don't comment on how few or many calls there are.
- Plain English, short sentences, fair in tone. Call the rep by first name. Don't use he or she for the rep.

Return only JSON:
{
 "headline": "One sentence of at most 20 words: the main strength, then the next step",
 "summary": "50-80 words: the results, the main reason behind them, and the one priority",
 "strengths": [{"title": "", "explanation": "35-60 words", "moment": "M1", "listen_for": "one short sentence"}],
 "trend": "50-90 words on what changed since the previous period, or an empty string if there is none",
 "holding_back": [{"title": "", "explanation": "50-90 words: the pattern across calls, with its counts", "why_it_costs_sales": "one sentence", "examples": [{"moment": "M7", "context": "35-60 words", "listen_for": "one short sentence", "try_instead": ""}]}],
 "benchmark_comparison": [{"step": "", "benchmark_did": "", "rep_did": "", "lesson": ""}],
 "actions": [{"focus": "", "now": "", "say_instead": "", "target": "something the manager can check next month"}],
 "recordings": [{"moment": "M3", "what_to_listen_for": ""}],
 "one_to_one": ["three steps, naming the customers whose clips to play"],
 "graph_notes": {"funnel": "1-2 sentences, at most 40 words: what the graph shows and what it means for coaching"}
}
Give 2-3 strengths, 2-3 holding_back points (1 for a very strong rep) with 1-2 examples each, and 2-3 actions in priority order. recordings: up to 4 moments not used above, including one good call to play to the rep. graph_notes: one for every graph in the input. Include a benchmark step only if benchmark calls are given and the rep does something different."""


def _points(gap: int) -> str:
    return f"{abs(gap)} point{'' if abs(gap) == 1 else 's'}"


def _describe(graphs: dict[str, Any]) -> dict[str, Any]:
    """The graphs as readable strings, so the writer can copy figures word for word."""
    def moved(now: Optional[int], before: Optional[int]) -> str:
        if now is None or before is None:
            return ""
        return f", {before}% in the previous period" + (f", {'up' if now > before else 'down'} {_points(now - before)}" if now != before else "")

    out: dict[str, Any] = {}
    for key, g in graphs.items():
        if key == "commitment_trend":
            v: Any = [f"week of {p['label']}: {p['pct']}% ({p['done']} of {p['total']})" for p in g["points"]] + (
                [f"team: {g['team_pct']}%"] if g["team_pct"] is not None else [])
        elif key == "funnel":
            v = [f"{s['label']}: {s['count']} calls ({s['pct']}%)" for s in g["steps"]]
        elif key == "skills":
            v = [f"{c['name']} ({c['measure'].lower()}): {c['pct']}%{moved(c['pct'], c['previous_pct'])}. {c['detail']}."
                 + (f" Benchmark calls: {c['benchmark_pct']}%." if c["benchmark_pct"] is not None else "") for c in g["cards"]]
        elif key == "time":
            v = [f"{r['stage']}: target {r['target']}, typical {clock(r['typical'])}; too short on {r['short']} of {r['calls']} ({_pct(r['short'], r['calls'])}%), "
                 f"on target on {r['on']} of {r['calls']} ({_pct(r['on'], r['calls'])}%), too long on {r['long']} of {r['calls']} ({_pct(r['long'], r['calls'])}%)" for r in g["rows"]]
        elif key == "talk":
            v = [f"{r['stage']}: customer {r['pct']}%" for r in g["rows"]] + [f"target: {g['target']}%"]
        elif key == "script":
            v = {f"{r['stage']} ({r['pct']}% covered)": [f"{i['label']}: {i['pct']}% ({i['done']} of {i['total']})" for i in r["items"]] for r in g["rows"]}
        elif key == "rules":
            v = [f"{r['label']}: {r['pct']}% ({r['done']} of {r['total']}){moved(r['pct'], r['previous_pct'])}" for r in g["rows"]]
        elif key == "habits":
            v = [f"{r['label']}: {r['with_pct']}% committed when it happened ({r['with_calls']} calls), {r['without_pct']}% when it didn't ({r['without_calls']} calls)" for r in g["rows"]]
        else:
            v = [f"{r['label']}: {r['settled']} of {r['total']} settled ({_pct(r['settled'], r['total'])}%)" for r in g["rows"]]
        out[key] = {"about": GRAPH_TOPICS[key], "data": v}
    return out


_FIGURE = re.compile(r"\d+(?:\.\d+)?\s?(?:%|per ?cent\b)|\b\d+ of (?:the )?\d+\b|\b\d+ points?\b")


def _figures(s: str) -> set[str]:
    return {re.sub(r"\s|the |s$", "", re.sub(r"\s?per ?cent", "%", m.group())).replace(".0%", "%") for m in _FIGURE.finditer(s)}


def _walk(value: Any, change) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [_walk(v, change) for v in value]
    if isinstance(value, dict):
        return {k: v if k in ("moment", "target") else _walk(v, change) for k, v in value.items()}  # a target is a new number by nature
    return value


def _one_id(value: Any) -> Any:
    """The AI sometimes gives ["M1"] or null where one moment id belongs."""
    if isinstance(value, list):
        return [_one_id(v) for v in value]
    if isinstance(value, dict):
        return {k: str(v[0] if isinstance(v, list) and v else v or "") if k == "moment" else _one_id(v) for k, v in value.items()}
    return value


def _check(data: dict, moments: dict[str, dict], allowed: set[str], graphs: Iterable[str], strong: bool) -> list[str]:
    bad: list[str] = []

    def rows(key: str) -> list[dict]:
        v = data.get(key)
        return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []

    def thin(path: str, value: Any, low: int) -> None:
        if len(str(value or "").split()) < low:
            bad.append(f"{path} is too short: say what the rep does, how customers react and why it matters")

    thin("headline", data.get("headline"), 5)
    thin("summary", data.get("summary"), 30)
    kinds = {m["kind"] for m in moments.values()}
    if not rows("strengths"):
        bad.append("strengths is empty")
    if not rows("holding_back") and not strong and "problem" in kinds:
        bad.append("holding_back is empty")
    if not rows("actions"):
        bad.append("actions is empty")
    for i, s in enumerate(rows("strengths")):
        thin(f"strengths[{i}].explanation", s.get("explanation"), 20)
        if "strength" in kinds and s.get("moment") not in moments:
            bad.append(f"strengths[{i}].moment {s.get('moment')!r} is not one of the moments")
    for i, h in enumerate(rows("holding_back")):
        thin(f"holding_back[{i}].explanation", h.get("explanation"), 30)
        examples = _dicts(h.get("examples"))
        if not examples:
            bad.append(f"holding_back[{i}] has no examples")
        for j, e in enumerate(examples):
            if e.get("moment") not in moments:
                bad.append(f"holding_back[{i}].examples[{j}].moment {e.get('moment')!r} is not one of the moments")
            thin(f"holding_back[{i}].examples[{j}].context", e.get("context"), 20)
    notes = data.get("graph_notes") if isinstance(data.get("graph_notes"), dict) else {}
    for key in graphs:
        if not notes.get(key):
            bad.append(f"graph_notes.{key} is missing")

    wrong: set[str] = set()
    _walk(data, lambda s: wrong.update(_figures(s) - allowed) or s)
    if wrong:
        bad.append("these figures are not in the input, copy the real ones or leave them out: " + ", ".join(sorted(wrong)[:12]))
    return bad


def _finish(data: dict, moments: dict[str, dict], allowed: set[str], strong: bool) -> dict:
    """Remove what can't be backed up, and swap moment ids for the real example."""
    def honest(s: str) -> str:
        parts = re.split(r"(?<=[.!?])\s+", s)
        return " ".join(p for p in parts if not _figures(p) - allowed).strip()

    data = _walk(data, honest)
    names = {k: m["call"].get("customer_name") or "the customer" for k, m in moments.items()}
    data = _walk(data, lambda s: re.sub(r"\bM\d+\b", lambda m: names.get(m.group(), m.group()), s))

    def show(item: dict) -> dict:
        m = moments[item["moment"]]
        return {**{k: v for k, v in item.items() if k != "moment"}, **_public(m["call"], m["event"])}

    def rows(key: str, *needed: str) -> list[dict]:
        v = data.get(key)
        return [r for r in v if isinstance(r, dict) and all(r.get(k) for k in needed)] if isinstance(v, list) else []

    out: dict[str, Any] = {k: str(data.get(k) or "") for k in ("headline", "summary", "trend")}
    out["strengths"] = [show(s) if s.get("moment") in moments else {k: v for k, v in s.items() if k != "moment"}
                        for s in rows("strengths", "title", "explanation")]
    out["holding_back"], used = [], set()
    for h in rows("holding_back", "title", "explanation"):
        examples = []
        for e in _dicts(h.get("examples")):
            if e.get("moment") in moments and e["moment"] not in used:
                used.add(e["moment"])
                examples.append(show(e))
        if examples:
            out["holding_back"].append({"title": h["title"], "explanation": h["explanation"],
                                        "why_it_costs_sales": h.get("why_it_costs_sales") or "", "examples": examples[:2]})
    out["benchmark_comparison"] = rows("benchmark_comparison", "step", "benchmark_did", "rep_did")
    out["actions"] = rows("actions", "focus", "say_instead")
    out["recordings"] = [show(r) for r in rows("recordings", "moment", "what_to_listen_for") if r["moment"] in moments][:4]
    out["one_to_one"] = [str(x) for x in data.get("one_to_one") or [] if x] if isinstance(data.get("one_to_one"), list) else []
    notes = data.get("graph_notes") if isinstance(data.get("graph_notes"), dict) else {}
    out["graph_notes"] = {k: str(v) for k, v in notes.items() if v and k in GRAPH_TOPICS}
    if not (out["headline"] and out["summary"] and out["strengths"] and out["actions"] and (out["holding_back"] or strong)):
        raise AIStepError("The AI answer could not be matched to the calls")
    out["ai_generated"] = True
    return out


def _write_narrative(report: dict[str, Any], calls: list[dict], benchmarks: list[dict], plain: dict[str, str]) -> dict[str, Any]:
    moments = _best_moments(calls)

    def compare(now: str, other: str, up: str, down: str) -> str:
        if not (now.endswith("%") and other.endswith("%")) or now == other:
            return ""
        gap = int(now[:-1]) - int(other[:-1])
        return f"{_points(gap)} {up if gap > 0 else down}"

    stories = sorted(calls, key=lambda c: (_committed(c), -len(c["facts"]["moments"])))[:16]
    payload = {
        "rep": report["rep_name"],
        "period": report["period_label"],
        "previous_period": report["previous_period_label"] if report["previous_calls_analysed"] else "",
        "performing_strongly": report["is_strong_rep"],
        "key_numbers": [{k: v for k, v in {
            **row, "change": compare(row["current"], row["previous"], "up", "down"),
            "against_team": compare(row["current"], row["team"], "ahead of the team", "behind the team"),
        }.items() if v not in ("", None)} for row in report["key_numbers"]],
        "graphs": _describe(report["graphs"]),
        "compliance_issues": [f"{c['category']} ({c['severity']}, {c['count']} times)" for c in report["compliance_issues"][:5]],
        "stories": [{"customer": c.get("customer_name"), "outcome": _outcome(c), "story": c["facts"]["story"]["what_happened"]} for c in stories],
        "moments": [{
            "id": key, "kind": m["kind"], "theme": m["theme"], "customer": m["call"].get("customer_name"),
            "customer_profile": m["call"]["facts"]["profile"], "outcome": _outcome(m["call"]),
            "before": m["context"], "what_happened": m["happened"],
            "conversation": [f"{x['who']}: {x['said']}" for x in m["event"]["exchange"]],
        } for key, m in moments.items()],
        "benchmark_calls": [{"profile": b["facts"]["profile"], "story": b["facts"]["story"]["what_happened"],
                             "good_moments": [m["what_happened"] for m in b["facts"]["moments"] if m["kind"] == "strength"]} for b in benchmarks],
    }
    if len(calls) <= FULL_TRANSCRIPTS:
        payload["transcripts"] = {
            f"{c.get('customer_name')} {c.get('call_date')}": "\n".join(f"{x['who']}: {x['said']}" for x in _read_transcript(_transcript(c)[0]))
            for c in calls
        }
    user = json.dumps(payload, ensure_ascii=False, default=str)
    allowed = _figures(user) | _figures(" ".join(plain.values()))

    data: Optional[dict] = None
    problems: list[str] = []
    for attempt in (1, 2):
        message = user
        if data is not None:
            message += ("\n\nYour last answer had these problems. Fix them and return the whole JSON again:\n- "
                        + "\n- ".join(problems[:20]) + "\n\nYour last answer:\n" + json.dumps(data, ensure_ascii=False))
        try:
            data = _one_id(_llm_json(SYSTEM_PROMPT, message, max_tokens=20000, temperature=0.3))
            problems = _check(data, moments, allowed, report["graphs"], report["is_strong_rep"])
        except Exception as exc:
            problems = [str(exc) or type(exc).__name__]
            logger.error("Rep analysis attempt %s failed for %s: %s", attempt, report["rep_name"], problems[0])
            continue
        if not problems:
            break
        logger.warning("Rep analysis attempt %s for %s: %s", attempt, report["rep_name"], problems[:8])
    if data is None:
        raise AIStepError(problems[0])
    return _finish(data, moments, allowed, report["is_strong_rep"])


# ---------------------------------------------------------------------------
# Put one report together (Option A and Option B)
# ---------------------------------------------------------------------------

def _unique(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same recording can be logged twice, or be in the database and uploaded. Keep the first."""
    seen: set[str] = set()
    out = []
    for c in calls:
        keys = {f"p:{c['pipeline_id']}"} if c.get("pipeline_id") else set()
        if c.get("audio_filename"):
            keys.add(f"a:{c['audio_filename']}")
        if c.get("facts"):
            keys.add(f"f:{c['facts']['fingerprint']}")
        if not keys & seen:
            out.append(c)
        seen |= keys
    return out


def _load_benchmarks() -> list[dict[str, Any]]:
    """The benchmark calls saved in benchmark_calls.json. If the file has only an id, the call is taken from the database."""
    saved, ids = load_benchmark_data()
    out, found = [], set()
    for b in saved:
        vtt = b.get("transcript_vtt") or b.get("cleaned_vtt_content") or ""
        if vtt:
            key = "benchmark:" + hashlib.sha256(vtt.encode()).hexdigest()
            out.append({**b, "id": key, "clip_id": key, "source": "benchmark", "transcript_vtt": vtt})
            found |= {str(b.get("id") or ""), str(b.get("pipeline_id") or "")}
    missing = [i for i in ids if i not in found]
    if len(out) < 2 and missing:
        db = None
        try:
            db = new_session()
            rows = db.execute(
                text("SELECT id FROM report_logs WHERE CAST(pipeline_id AS text) IN :ids OR CAST(id AS text) IN :ids")
                .bindparams(bindparam("ids", expanding=True)), {"ids": missing},
            ).mappings().all()
            out += _unique([_row_to_call(r) for r in _fetch_call_rows(db, [str(r["id"]) for r in rows])])
        except Exception as exc:
            logger.error("Benchmark calls could not be loaded from the database: %s", exc)
        finally:
            if db:
                db.close()
    if not out:
        logger.warning("No benchmark call was found, so reports have no benchmark figures")
    return out[:2]


def _assemble_rep_report(
    *,
    mode: str,
    rep_name: str,
    rep_id: str,
    period_label: str,
    previous_period_label: str,
    current_calls: list[dict[str, Any]],
    previous_calls: list[dict[str, Any]],
    team_calls: list[dict[str, Any]],
    benchmarks: list[dict[str, Any]],
    calls_to_explain: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Every call passed in has been through _read_calls. Those without facts could not be read."""
    explain = _unique([c for c in calls_to_explain or current_calls if c.get("facts")])
    not_read = [c for c in calls_to_explain or current_calls if not c.get("facts")]
    ids = {c["id"] for c in explain}
    current = _unique([c for c in current_calls if c.get("facts") and c["id"] in ids])
    previous = _unique([c for c in previous_calls if c.get("facts")])
    benchmarks = [b for b in benchmarks if b.get("facts")]
    team = _unique([c for c in team_calls if c.get("facts")])
    base = {"mode": mode, "rep_name": rep_name, "rep_id": rep_id, "period_label": period_label,
            "previous_period_label": previous_period_label, "calls_analysed": len(explain),
            "previous_calls_analysed": len(previous), "calls_not_read": len(not_read)}
    if not explain:
        why = _FAILED.get(not_read[0]["id"], (0, "unknown reason"))[1] if not_read else "no calls"
        return {**base, "is_strong_rep": False, "key_numbers": [], "graphs": {}, "compliance_issues": [], "call_by_call": [],
                "narrative": {"ai_generated": False, "ai_error": f"The calls could not be read: {why}", "headline": "", "summary": ""}}
    current = current or explain

    now, before = _stats(current), _stats(previous) if previous else None
    # Team figures need most of the team's calls to have been read (see read_past_calls), or they would mislead.
    crew = _stats(team) if len(team) >= max(MIN_TEAM_CALLS, len(team_calls) / 2) else None
    team_scores = [c["methodology_pct"] for c in team_calls if c.get("methodology_pct") is not None]
    singles = [_stats([b]) for b in benchmarks]
    comparable = before is not None and min(now["calls"], before["calls"]) >= MIN_CALLS_FOR_TREND

    def cell(s: Optional[dict], key: str) -> str:
        return "" if s is None or s[key] is None else f"{_whole(s[key])}%"

    def one_call(s: dict, key: str) -> str:
        if key == "commit_pct":
            return "" if s[key] is None else "Yes" if s["committed"] else "No"
        if key == "fee_pct":
            return "Yes" if s["fee_calls"] else "No"
        if key == "objections_pct":
            return f"{s['objections_settled']} of {s['objections_total']}" if s["objections_total"] else ""
        return cell(s, key)

    key_numbers = []
    for label, key in (("Committed after the fee", "commit_pct"), ("Calls that reached the fee", "fee_pct"),
                       ("Objections settled", "objections_pct"), ("Script items covered", "script_pct"),
                       ("Methodology score", "methodology_pct")):
        if now[key] is not None:
            key_numbers.append({
                "label": label, "previous": cell(before, key), "current": one_call(now, key) if now["calls"] == 1 else cell(now, key),
                "trend": _trend_label(now[key], before[key]) if comparable else "",
                "benchmark_1": one_call(singles[0], key) if singles else "",
                "benchmark_2": one_call(singles[1], key) if len(singles) > 1 else "",
                "team": cell(crew, key) if key != "methodology_pct" else f"{_whole(_avg(team_scores))}%" if len(team_scores) >= MIN_TEAM_CALLS else "",
            })

    compliance_issues = _collect_compliance_issues(explain)
    graphs = _build_graphs(current, previous, benchmarks, crew)
    plain = _plain_notes(graphs)
    report = {
        **base,
        "is_strong_rep": bool((now["methodology_pct"] or 0) >= 65 and (now["commit_pct"] is None or now["commit_pct"] >= 55)
                              and not any(ci["severity"] in ("L2", "L3") for ci in compliance_issues)),
        "key_numbers": key_numbers,
        "graphs": graphs,
        "compliance_issues": compliance_issues,
        # A short period can be told call by call. A long one is told through patterns.
        "call_by_call": [{
            "customer": c.get("customer_name") or "Customer", "call_date": c.get("call_date") or "", "outcome": _outcome(c), **c["facts"]["story"],
        } for c in sorted(explain, key=lambda c: str(c.get("call_date")))] if len(explain) <= 6 else [],
    }
    try:
        report["narrative"] = _write_narrative(report, explain, benchmarks, plain)
    except Exception as exc:
        logger.error("Rep analysis could not be written for %s: %s", rep_name, exc, exc_info=True)
        report["narrative"] = {"ai_generated": False, "ai_error": str(exc), "headline": "", "summary": ""}
    written = report["narrative"].pop("graph_notes", {})
    for key, g in graphs.items():
        g["note"] = written.get(key) or plain.get(key, "")
    return report


# ---------------------------------------------------------------------------
# Option A: a rep and a period from the database
# ---------------------------------------------------------------------------

def _as_list(value: Any) -> Optional[list]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, list) else None


def _row_to_call(row: dict[str, Any]) -> dict[str, Any]:
    score = row.get("methodology_score")
    return {
        "id": str(row["log_id"]),
        "clip_id": str(row["log_id"]),
        "source": "database",
        "pipeline_id": str(row.get("pipeline_id") or ""),
        "audio_filename": row.get("audio_filename") or "",
        "rep_name": row.get("sales_rep_name") or "",
        "customer_name": row.get("customer_name") or "",
        "course_name": row.get("course_name") or "",
        "call_date": parse_call_date_from_filename(row.get("audio_filename"), row.get("created_at")),
        "trust_stage": row.get("trust_stage"),
        "methodology_pct": round(float(score) / 60.0 * 100.0, 1) if score is not None else None,
        "rep_talk_ratio_pct": row.get("rep_talk_ratio_pct"),
        "speakers_separated": row.get("speakers_separated"),
        "incidents": _as_list(row.get("incidents")),
        "incident_count": int(row.get("incident_count") or 0),
    }


def count_rep_reports_for_period(
    *,
    rep_id: str,
    start_date_str: str,
    num_weeks: int,
) -> dict[str, int]:
    """
    Lightweight count of reports in the selected Mon-Sun weeks and the equal
    preceding comparison window. Never fetches HTML or audio blobs.
    """
    _, benchmark_ids = load_benchmark_data()
    start_d = _monday_of(date.fromisoformat(start_date_str))
    num_weeks = max(1, min(12, int(num_weeks)))
    end_d = start_d + timedelta(days=num_weeks * 7 - 1)
    prev_start_d = start_d - timedelta(days=num_weeks * 7)
    prev_end_d = start_d - timedelta(days=1)

    sql_min = prev_start_d - timedelta(days=45)
    sql_max = end_d + timedelta(days=45)
    rep_id_clean = (rep_id or "").strip().lower()

    sql = text("""
        SELECT rl.pipeline_id, rl.rep_id, rl.audio_filename, rl.created_at
        FROM report_logs rl
        WHERE rl.created_at >= :sql_min
          AND rl.created_at <= :sql_max
          AND lower(COALESCE(rl.rep_id, '')) = :rep_id
    """)

    db = new_session()
    try:
        rows = db.execute(
            sql,
            {
                "sql_min": datetime.combine(sql_min, datetime.min.time()),
                "sql_max": datetime.combine(sql_max, datetime.max.time()),
                "rep_id": rep_id_clean,
            },
        ).mappings().all()
    finally:
        db.close()

    selected_count = 0
    previous_count = 0
    for r in rows:
        if str(r.get("pipeline_id") or "") in benchmark_ids:
            continue
        cd_str = parse_call_date_from_filename(r.get("audio_filename"), r.get("created_at"))
        if not cd_str:
            continue
        cd = date.fromisoformat(cd_str)
        if start_d <= cd <= end_d:
            selected_count += 1
        elif prev_start_d <= cd <= prev_end_d:
            previous_count += 1

    return {
        "selected_count": selected_count,
        "previous_count": previous_count,
    }


def _fetch_call_rows(db: Any, ids: list[str]) -> list[dict[str, Any]]:
    """Scores and names only. No transcript, HTML or audio."""
    if not ids:
        return []
    sql = text("""
        SELECT
            rl.id AS log_id,
            rl.pipeline_id,
            rl.rep_id,
            rl.sales_rep_name,
            rl.customer_name,
            rl.course_name,
            rl.audio_filename,
            rl.incident_count,
            rl.created_at,
            pj.trust_stage,
            pj.methodology_score,
            pj.rep_talk_ratio_pct,
            pj.speakers_separated,
            pj.incidents
        FROM report_logs rl
        LEFT JOIN pipeline_jobs pj ON pj.id = rl.pipeline_id
        WHERE CAST(rl.id AS text) IN :ids
        ORDER BY rl.created_at DESC
    """).bindparams(bindparam("ids", expanding=True))
    rows = []
    for n in range(0, len(ids), 500):
        rows += [dict(r) for r in db.execute(sql, {"ids": ids[n:n + 500]}).mappings().all()]
    return rows


def _fetch_content(call: dict[str, Any]) -> tuple[str, list]:
    """The transcript of one call. The large HTML report is opened only if something is missing without it."""
    db = new_session()
    try:
        row = db.execute(text("SELECT cleaned_vtt_content FROM report_logs WHERE CAST(id AS text) = :id"), {"id": call["id"]}).mappings().first()
        vtt, incidents = (row["cleaned_vtt_content"] or "") if row else "", call["incidents"]
        if not vtt or (not incidents and call["incident_count"]):
            row = db.execute(text("""
                SELECT regexp_replace(
                    COALESCE(report_html_content, ''),
                    'data:audio/[^;"''\\s)]+;base64,[A-Za-z0-9+/=\\s]+', '', 'gi'
                ) AS html
                FROM report_logs WHERE CAST(id AS text) = :id
            """), {"id": call["id"]}).mappings().first()
            parsed = parse_html_report(row["html"]) if row and row["html"] else {}
            vtt, incidents = vtt or parsed.get("transcript_vtt") or "", incidents or parsed.get("incidents")
        return vtt, incidents or []
    finally:
        db.close()


def _uploaded_call(name: str, content: str) -> dict[str, Any]:
    parsed = parse_html_report(content)
    vtt = parsed.get("transcript_vtt") or ""
    score, pct = parsed.get("methodology_score"), parsed.get("methodology_pct")
    return {
        "id": "upload:" + hashlib.sha256((vtt or name).encode()).hexdigest(),
        "clip_id": name,  # the page plays the recording from the file itself
        "source": "upload",
        "pipeline_id": "",
        "audio_filename": "",
        "rep_name": (parsed.get("rep_name") or "").strip(),
        "customer_name": parsed.get("customer_name") or "",
        "course_name": parsed.get("course_name") or "",
        "call_date": parse_call_date_from_filename(name) or parsed.get("call_date") or "",
        "trust_stage": parsed.get("trust_stage"),
        "methodology_pct": round(float(score) / 60.0 * 100.0, 1) if score is not None else pct,
        "rep_talk_ratio_pct": parsed.get("rep_talk_ratio_pct"),
        "speakers_separated": parsed.get("speakers_separated"),
        "incidents": parsed.get("incidents") or [],
        "incident_count": 0,
        "transcript_vtt": vtt,
    }


def analyse_rep_by_period(
    *,
    rep_id: str,
    rep_name: str,
    start_date_str: str,
    num_weeks: int,
    extra_html_files: Optional[list[tuple[str, str]]] = None,
) -> dict[str, Any]:
    """
    Option A: Fetch selected full Mon-Sun weeks + equal preceding weeks for
    comparison + team calls in the selected window.
    Returns {"preparing": True, "ready", "total"} while calls are still being read: ask again until it is done.
    """
    _, benchmark_ids = load_benchmark_data()

    start_d = _monday_of(date.fromisoformat(start_date_str))
    num_weeks = max(1, min(12, int(num_weeks)))
    end_d = start_d + timedelta(days=num_weeks * 7 - 1)
    prev_start_d = start_d - timedelta(days=num_weeks * 7)
    prev_end_d = start_d - timedelta(days=1)

    # Broad SQL window on created_at so we don't miss calls whose audio_filename YYMMDD differs
    sql_min = prev_start_d - timedelta(days=45)
    sql_max = end_d + timedelta(days=45)

    db = new_session()
    try:
        # 1. Light query to find the calls: no HTML, no transcripts.
        found = db.execute(
            text("""
                SELECT rl.id, rl.pipeline_id, rl.rep_id, rl.audio_filename, rl.created_at
                FROM report_logs rl
                WHERE rl.created_at >= :sql_min AND rl.created_at <= :sql_max
                ORDER BY rl.created_at DESC
            """),
            {
                "sql_min": datetime.combine(sql_min, datetime.min.time()),
                "sql_max": datetime.combine(sql_max, datetime.max.time()),
            },
        ).mappings().all()

        rep_id_clean = (rep_id or "").strip().lower()
        wanted: dict[str, str] = {}  # report_logs.id -> current | previous | team
        for r in found:
            if str(r.get("pipeline_id") or "") in benchmark_ids:
                continue
            cd_str = parse_call_date_from_filename(r.get("audio_filename"), r.get("created_at"))
            if not cd_str:
                continue
            cd = date.fromisoformat(cd_str)
            is_rep = str(r.get("rep_id") or "").strip().lower() == rep_id_clean
            if start_d <= cd <= end_d:
                wanted[str(r["id"])] = "current" if is_rep else "team"
            elif prev_start_d <= cd <= prev_end_d and is_rep:
                wanted[str(r["id"])] = "previous"

        groups: dict[str, list[dict[str, Any]]] = {"current": [], "previous": [], "team": []}
        for r in _fetch_call_rows(db, list(wanted)):
            groups[wanted[str(r["log_id"])]].append(_row_to_call(r))
    finally:
        db.close()

    current_calls, previous_calls, team_calls = (_unique(groups[k]) for k in ("current", "previous", "team"))
    for name, content in extra_html_files or []:
        call = _uploaded_call(name, content)
        call["call_date"] = call["call_date"] or start_d.isoformat()
        current_calls.append(call)

    if not current_calls:
        return {
            "no_data": True,
            "message": "No data available for this rep in this period. Upload the HTML reports to analyse them.",
            "rep_name": rep_name,
            "rep_id": rep_id,
        }

    benchmarks = _load_benchmarks()
    progress = _read_calls([*current_calls, *previous_calls, *benchmarks])
    if progress["ready"] < progress["total"]:
        return {"no_data": False, "preparing": True, "reports": [], **progress}
    # The team average uses calls already read, so one report never sets off hundreds of AI calls for others.
    _load_saved_facts([c["id"] for c in team_calls])
    for c in team_calls:
        c["facts"] = _FACTS.get(c["id"])

    period_label = f"{start_d.strftime('%-d %b')} to {end_d.strftime('%-d %b %Y')}"
    prev_label = f"{prev_start_d.strftime('%-d %b')} to {prev_end_d.strftime('%-d %b %Y')}"

    report = _assemble_rep_report(
        mode="database",
        rep_name=rep_name or current_calls[0].get("rep_name") or rep_id,
        rep_id=rep_id,
        period_label=period_label,
        previous_period_label=prev_label,
        current_calls=current_calls,
        previous_calls=previous_calls,
        team_calls=team_calls,
        benchmarks=benchmarks,
    )
    _forget_failures([*current_calls, *previous_calls, *benchmarks])
    return {"no_data": False, "reports": [report]}


# ---------------------------------------------------------------------------
# Option B: uploaded HTML reports
# ---------------------------------------------------------------------------

def analyse_uploaded_reports(html_files: list[tuple[str, str]]) -> dict[str, Any]:
    """One report per rep, from the uploaded files only (audio already removed in the browser)."""
    calls = [_uploaded_call(name, content) for name, content in html_files]
    benchmarks = _load_benchmarks()
    progress = _read_calls([*calls, *benchmarks])
    if progress["ready"] < progress["total"]:
        return {"no_data": False, "preparing": True, "reports": [], **progress}

    by_rep: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in calls:
        by_rep[c["rep_name"] or "Unknown Rep"].append(c)
    reports = []
    for rep_name, mine in sorted(by_rep.items()):
        mine = _unique(sorted(mine, key=lambda c: str(c.get("call_date") or "")))
        # With enough calls, compare older with newer. The text always covers every upload.
        mid = len(mine) // 2 if len(mine) >= 2 * MIN_CALLS_FOR_TREND else 0
        reports.append(_assemble_rep_report(
            mode="uploaded",
            rep_name=rep_name,
            rep_id="",
            period_label=f"{len(mine)} uploaded call{'' if len(mine) == 1 else 's'}",
            previous_period_label=f"the oldest {mid}" if mid else "",
            current_calls=mine[mid:],
            previous_calls=mine[:mid],
            team_calls=[],
            benchmarks=benchmarks,
            calls_to_explain=mine,
        ))
    _forget_failures([*calls, *benchmarks])
    return {"no_data": False, "reports": reports}


# ---------------------------------------------------------------------------
# Playing a moment: cut a short clip out of the stored recording
# ---------------------------------------------------------------------------

_AUDIO_DIR = Path(tempfile.gettempdir()) / "rep_analysis_audio"
_AUDIO_LOCK = threading.Lock()


def _decode_audio(value: Any) -> bytes:
    """report_logs.audio_bytes can hold raw bytes, hex, or a Node Buffer written as JSON text."""
    if isinstance(value, dict):
        return bytes(value.get("data") or [])
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, str):
        value = value.encode("ascii", "ignore")
    if value.startswith(b"\\x"):
        return bytes.fromhex(value[2:].decode())
    if value[:40].lstrip().startswith(b'{"type"'):
        start, end = value.index(b"[") + 1, value.rindex(b"]")
        out, step = bytearray(), 4_000_000
        while start < end:  # in pieces: the text is several times larger than the recording
            stop = min(end, start + step)
            if stop < end:
                stop = value.rindex(b",", start, stop)
            out += bytes(map(int, value[start:stop].split(b",")))
            start = stop + 1
        return bytes(out)
    return bytes(value)


def _recording_path(log_id: str) -> tuple[Path, str]:
    """The full recording as a file, from the database the first time and from disk after that."""
    _AUDIO_DIR.mkdir(mode=0o700, exist_ok=True)
    for old in _AUDIO_DIR.iterdir():  # recordings are not kept on disk for more than a day
        if time.time() - old.stat().st_mtime > 86400:
            old.unlink(missing_ok=True)
    name = hashlib.sha256(log_id.encode()).hexdigest()
    for p in _AUDIO_DIR.glob(f"{name}.full.*"):
        return p, {"mp3": "audio/mpeg", "wav": "audio/wav", "webm": "audio/webm", "ogg": "audio/ogg"}.get(p.suffix[1:], "audio/mp4")
    data, mime = b"", "audio/mp4"
    from webapp.backend.report_storage import fetch_drive_artifact, get_storage_backend
    if get_storage_backend() in ("gdrive", "both"):
        try:
            drv_bytes, _, drv_mime = fetch_drive_artifact(log_id, "audio")
            if isinstance(drv_bytes, (bytes, bytearray)) and len(drv_bytes) > 0:
                data, mime = bytes(drv_bytes), drv_mime or "audio/mp4"
            else:
                drv_html, _, _ = fetch_drive_artifact(log_id, "html")
                if drv_html:
                    m = re.search(r"base64,([A-Za-z0-9+/=]{1000,})", str(drv_html))
                    if m:
                        data = base64.b64decode(m.group(1))
        except Exception:
            pass

    if not data:
        db = new_session()
        try:
            row = db.execute(text("SELECT audio_bytes, audio_mime_type FROM report_logs WHERE CAST(id AS text) = :id OR CAST(pipeline_id AS text) = :id"), {"id": log_id}).mappings().first()
            if row:
                data = _decode_audio(row["audio_bytes"]) if row["audio_bytes"] else b""
                mime = row["audio_mime_type"] or "audio/mp4"
                if not data:  # older logs: the recording may only be inside the HTML report
                    row = db.execute(text("SELECT substring(report_html_content from 'base64,([A-Za-z0-9+/=]{1000,})') AS b64 FROM report_logs WHERE CAST(id AS text) = :id OR CAST(pipeline_id AS text) = :id"),
                                     {"id": log_id}).mappings().first()
                    data = base64.b64decode(row["b64"]) if row and row["b64"] else b""
        finally:
            db.close()

    if not data:
        raise LookupError("No recording is stored for this call")
    kind = {"audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "webm", "audio/ogg": "ogg"}.get(mime, "m4a")
    path = _AUDIO_DIR / f"{name}.full.{kind}"
    part = path.with_suffix(".part")
    part.write_bytes(data)
    part.rename(path)
    return path, mime


def get_recording_clip(log_id: str, start: int, end: int) -> tuple[bytes, str, int]:
    """
    (audio, mime type, second at which the moment starts inside that audio).
    With ffmpeg this is a clip of a few hundred KB. Without it, the full recording is returned.
    """
    start = max(0, int(start))
    length = max(5, min(180, int(end) - start))
    with _AUDIO_LOCK:
        full, mime = _recording_path(str(log_id))
        clip = _AUDIO_DIR / f"{full.name.split('.')[0]}.{start}-{length}.m4a"
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg and not clip.exists():
            part = clip.with_suffix(".part.m4a")
            done = subprocess.run(
                [ffmpeg, "-v", "error", "-y", "-ss", str(start), "-t", str(length), "-i", str(full),
                 "-vn", "-ac", "1", "-c:a", "aac", "-b:a", "48k", "-movflags", "+faststart", str(part)],
                capture_output=True, timeout=60,
            )
            if done.returncode == 0 and part.exists() and part.stat().st_size > 1000:
                part.rename(clip)
            else:
                logger.error("ffmpeg could not cut a clip: %s", done.stderr.decode(errors="ignore")[:300])
                part.unlink(missing_ok=True)
        return (clip.read_bytes(), "audio/mp4", 0) if clip.exists() else (full.read_bytes(), mime, start)


# ---------------------------------------------------------------------------
# Optional: read past calls ahead of time, for every rep.
#   python -m webapp.backend.rep_analysis_service 60      (the last 60 days)
# ---------------------------------------------------------------------------

def read_past_calls(days: int) -> None:
    _, benchmark_ids = load_benchmark_data()
    db = new_session()
    try:
        found = db.execute(text("SELECT id, pipeline_id FROM report_logs WHERE created_at >= :since"),
                           {"since": datetime.now() - timedelta(days=days)}).mappings().all()
        rows = _fetch_call_rows(db, [str(r["id"]) for r in found if str(r.get("pipeline_id") or "") not in benchmark_ids])
    finally:
        db.close()
    calls = _unique([_row_to_call(r) for r in rows])
    while True:
        p = _read_calls(calls, wait_seconds=30)
        print(f"{p['ready']} of {p['total']} calls read", flush=True)
        if p["ready"] >= p["total"]:
            break
    failed = sum(1 for c in calls if not c.get("facts"))
    print(f"Done. {failed} could not be read." if failed else "Done.")


if __name__ == "__main__":
    import sys

    read_past_calls(int(sys.argv[1]) if len(sys.argv) > 1 else 60)