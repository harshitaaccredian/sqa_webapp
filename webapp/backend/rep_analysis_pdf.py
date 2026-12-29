# """
# Builds the Sales Rep Analysis PDF with the same sections, in the same order, as the page.

#     pdf_bytes = build_rep_analysis_pdf_bytes(report)   # report = the dict sent to the page

# Needs: reportlab (add it to requirements.txt)
# """
# from __future__ import annotations

# import datetime as dt
# import io
# import re
# from html import escape

# from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
# from reportlab.lib import colors
# from reportlab.lib.pagesizes import A4
# from reportlab.lib.styles import ParagraphStyle
# from reportlab.lib.units import mm
# from reportlab.pdfbase.pdfmetrics import stringWidth
# from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# INK, MUTED, RULE = colors.HexColor("#0f172a"), colors.HexColor("#475569"), colors.HexColor("#cbd5e1")
# BLUE, GREEN, RED = colors.HexColor("#1d4ed8"), colors.HexColor("#065f46"), colors.HexColor("#9f1239")
# GREEN_BG, RED_BG, GREY_BG = colors.HexColor("#ecfdf5"), colors.HexColor("#fff1f2"), colors.HexColor("#f1f5f9")
# W = A4[0] - 32 * mm
# MAX_PAGES = 5
# MAX_CALLS_IN_CHART = 12  # with more calls the weekly graphs take over


# def _style(name, size, lead, bold=False, color=INK, **kw):
#     return ParagraphStyle(name, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size, leading=lead,
#                           textColor=color, **kw)


# BODY = _style("body", 10.5, 15)
# SMALL = _style("small", 9, 12.5, color=MUTED)
# CELL = _style("cell", 9.5, 13)
# HEAD = _style("head", 8.5, 11, True, MUTED)
# H1 = _style("h1", 21, 25, True)
# H2 = _style("h2", 14, 18, True, spaceBefore=15, spaceAfter=6)
# H3 = _style("h3", 11, 15, True)
# LEAD = _style("lead", 11.5, 16.5)


# def _plain(v) -> str:
#     """Text limited to what the standard PDF fonts can show."""
#     if v is None:
#         return ""
#     if isinstance(v, (list, tuple)):
#         return " ".join(_plain(x) for x in v)
#     text = str(v).replace("₹", "Rs ").replace("→", "to").replace("\u2011", "-").replace("\u00a0", " ")
#     text = "".join(ch for ch in text if ch >= " " or ch in "\n\t")
#     return text.encode("cp1252", "ignore").decode("cp1252")


# def _whole(v) -> int:
#     """Round halves up, as the page does."""
#     return int(float(v) + 0.5)


# def _s(v) -> str:
#     return escape(_plain(v), quote=False)


# _LISTS = {
#     "strengths": ("title", "explanation"),
#     "holding_back": ("title", "explanation"),
#     "call_by_call": ("what_happened",),
#     "benchmark_comparison": ("step", "benchmark_did", "rep_did", "lesson"),
#     "recordings": ("what_to_listen_for",),
#     "actions": ("focus", "now", "say_instead", "target"),
# }


# def _tidy(narrative: dict) -> dict:
#     """The AI sometimes leaves a field out or sends null. Fill the gaps so the export never fails on one."""
#     out = dict(narrative)
#     for key, fields in _LISTS.items():
#         rows = out.get(key) if isinstance(out.get(key), list) else []
#         out[key] = [{**{f: "" for f in fields}, **{k: v for k, v in r.items() if v is not None}} for r in rows if isinstance(r, dict)]
#         out[key] = [r for r in out[key] if any(r[f] for f in fields)]
#     for h in out["holding_back"]:
#         h["evidence"] = [e for e in h.get("evidence") or [] if isinstance(e, dict)] if isinstance(h.get("evidence"), list) else []
#     steps = out.get("one_to_one")
#     out["one_to_one"] = [x for x in steps if x] if isinstance(steps, list) else [steps] if steps else []
#     out["headline"], out["summary"], out["trend"] = (out.get(k) or "" for k in ("headline", "summary", "trend"))
#     return out


# def P(text, style=BODY):
#     return Paragraph(text, style)


# def _date(iso) -> str:
#     try:
#         d = dt.date.fromisoformat(str(iso)[:10])
#         return f"{d.day} {d:%b}"
#     except ValueError:
#         return str(iso or "")


# def _time(t) -> str:
#     return re.sub(r"^00:(?=\d\d:\d\d$)", "", str(t or ""))


# def _who(m) -> str:
#     return ", ".join(x for x in (_s(m.get("customer")), _s(_date(m.get("call_date")))) if x)


# def _where(m) -> str:
#     return _who(m) + (f" at {_s(_time(m['time']))}" if m.get("time") else "")


# def _box(rows, bg):
#     t = Table([[rows]], colWidths=[W])
#     t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LEFTPADDING", (0, 0), (-1, -1), 11),
#                            ("RIGHTPADDING", (0, 0), (-1, -1), 11), ("TOPPADDING", (0, 0), (-1, -1), 8),
#                            ("BOTTOMPADDING", (0, 0), (-1, -1), 9), ("ROUNDEDCORNERS", [5, 5, 5, 5])]))
#     return t


# def _grid(rows, widths, bold_first=True):
#     body = [[P(_s(h), HEAD) for h in rows[0]]]
#     for r in rows[1:]:
#         body.append([P(f"<b>{_s(c)}</b>" if i == 0 and bold_first else _s(c), CELL) for i, c in enumerate(r)])
#     t = Table(body, colWidths=[W * w for w in widths], repeatRows=1)
#     t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
#                            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
#                            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
#     return t


# def _cell(v, unit) -> str:
#     if v is None or v == "":
#         return "–"
#     if isinstance(v, str):
#         return v
#     return f"{v}/40" if unit == "/40" else f"{v}%" if unit in ("%", None) else str(v)


# def _numbers(report):
#     prev = (report.get("previous_calls_analysed") or 0) > 0
#     every = [r for k in ("results", "habits") for r in report["numbers_table"].get(k) or []]
#     extra = [(h, k) for h, k in (("Benchmark", "benchmark_1"), ("Team", "team")) if any(r.get(k) not in (None, "") for r in every)]
#     head = ["Metric"] + (["Previous"] if prev else []) + ["This period"] + (["Trend"] if prev else []) + [h for h, _ in extra]
#     widths = [.36] + [.64 / (len(head) - 1)] * (len(head) - 1)
#     rows, groups = [[P(h, HEAD) for h in head]], []

#     def num(v, sub, unit, bold=False):
#         txt = _s(_cell(v, unit))
#         txt = f"<b>{txt}</b>" if bold else txt
#         return P(txt + (f'<br/><font size="8" color="#475569">{_s(sub)}</font>' if sub and v is not None else ""), CELL)

#     for title, key in (("Results", "results"), ("Script, intent checks and rebuttals", "habits")):
#         groups.append(len(rows))
#         rows.append([P(f'<font color="#1d4ed8"><b>{title}</b></font>', SMALL)] + [""] * (len(head) - 1))
#         for r in report["numbers_table"].get(key) or []:
#             u = r.get("unit")
#             line = [P(f"<b>{_s(r['label'])}</b>", CELL)]
#             if prev:
#                 line.append(num(r.get("previous"), r.get("previous_sub"), u))
#             line.append(num(r.get("current"), r.get("current_sub"), u, True))
#             if prev:
#                 known = r.get("previous") is not None and r.get("current") is not None
#                 word = r.get("trend") if known else None
#                 color = {"Better": "#047857", "Worse": "#be123c"}.get(word, "#475569")
#                 line.append(P(f'<font color="{color}"><b>{_s(word or "–")}</b></font>', CELL))
#             line += [num(r.get(k), None, u) for _, k in extra]
#             rows.append(line)
#     t = Table(rows, colWidths=[W * w for w in widths], repeatRows=1)
#     t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
#                            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 4),
#                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4)] + [("SPAN", (0, g), (-1, g)) for g in groups]))
#     return t


# def _rows_for_charts(report) -> list[dict]:
#     """The four graphs shown on the page: same data, same order."""
#     st = report.get("current_stats") or {}
#     calls = report.get("call_series") or []
#     bench = (report.get("benchmark_summary") or {}).get("methodology_pct")
#     charts = []

#     def label(c):
#         name = c.get("customer") or "Customer"
#         twice = sum((x.get("customer") or "Customer") == name for x in calls) > 1
#         return f"{name}, {_date(c.get('call_date'))}" if twice else name

#     if 0 < len(calls) <= MAX_CALLS_IN_CHART:
#         charts.append({
#             "title": "Methodology score on each call",
#             "rows": [{"label": label(c), "value": c.get("methodology_pct"), "strong": c.get("outcome") == "Committed",
#                       "text": None if c.get("methodology_pct") is None else f"{_whole(c['methodology_pct'])}%"} for c in calls],
#             "mark": bench, "mark_text": f"Line: benchmark call, {_whole(bench)}%" if bench is not None else "",
#             "key": True,
#         })
#         charts.append({
#             "title": "Rep’s share of the talking on each call",
#             "rows": [{"label": label(c), "value": c.get("rep_talk_ratio_pct"), "strong": True,
#                       "text": "Not measured" if c.get("rep_talk_ratio_pct") is None else f"{_whole(c['rep_talk_ratio_pct'])}%"} for c in calls],
#             "mark": 60, "mark_text": "Line: 60% limit",
#         })
#     total = st.get("total_calls") or 0
#     if total:
#         steps = [("Calls analysed", total), ("Reached the fee", st.get("fee_calls") or 0), ("Committed", st.get("committed_count") or 0)]
#         charts.append({"title": "How far the calls got",
#                        "rows": [{"label": n, "value": 100 * v / total, "strong": True, "text": f"{v}"} for n, v in steps]})
#     checks = [("Need confirmed", "need_confirmed_count", "need_confirmed_known"),
#               ("Fit checked before fee", "fit_before_fee_count", "fit_before_fee_known"),
#               ("Budget asked", "budget_asked_count", "budget_asked_known"),
#               ("Objections resolved", "objections_resolved", "objections_total")]
#     rows = [{"label": n, "value": 100 * (st.get(a) or 0) / st[b], "strong": True, "text": f"{st.get(a) or 0} of {st[b]}"}
#             for n, a, b in checks if st.get(b)]
#     if rows:
#         charts.append({"title": "How often each check was done", "rows": rows})
#     return charts


# def _hbars(chart) -> Drawing:
#     w, row_h, name_w, text_w = W / 2 - 10, 19, 112, 56
#     notes = [chart["mark_text"]] if chart.get("mark") is not None else []
#     if chart.get("key"):
#         notes.insert(0, "Blue: committed. Grey: did not.")
#     foot = 12 * len(notes) + (6 if notes else 0)
#     rows = chart["rows"]
#     h = 20 + row_h * len(rows) + foot
#     d = Drawing(w, h)
#     d.add(String(0, h - 10, chart["title"], fontName="Helvetica-Bold", fontSize=9.5, fillColor=INK))
#     x0, full = name_w, w - name_w - text_w
#     for i, r in enumerate(rows):
#         y = h - 20 - row_h * (i + 1)
#         name = _plain(r["label"])
#         while stringWidth(name, "Helvetica", 8) > name_w - 6 and len(name) > 4:
#             name = name[:-2].rstrip(" .") + "."
#         d.add(String(0, y + 6, name, fontName="Helvetica", fontSize=8, fillColor=INK))
#         d.add(Rect(x0, y + 3, full, 11, fillColor=GREY_BG, strokeColor=None))
#         size = max(0, min(100, float(r["value"] or 0))) / 100 * full
#         if size:
#             d.add(Rect(x0, y + 3, size, 11, fillColor=BLUE if r["strong"] else colors.HexColor("#94a3b8"), strokeColor=None))
#         d.add(String(x0 + full + 5, y + 6, r["text"] or "–", fontName="Helvetica-Bold", fontSize=8, fillColor=INK))
#     if chart.get("mark") is not None:
#         x = x0 + float(chart["mark"]) / 100 * full
#         d.add(Line(x, foot + 1, x, h - 21, strokeColor=INK, strokeWidth=1.2))
#     for i, note in enumerate(notes):
#         d.add(String(0, foot - 12 * (i + 1), note, fontName="Helvetica", fontSize=8, fillColor=MUTED))
#     return d


# def _two_up(drawings):
#     pairs = [drawings[i:i + 2] + [""] * (2 - len(drawings[i:i + 2])) for i in range(0, len(drawings), 2)]
#     t = Table(pairs, colWidths=[W / 2, W / 2])
#     t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 12)]))
#     return t


# def _chart(series, title, key, line=False, total=None):
#     w, h, base, top = W / 2 - 8, 122, 18, 88
#     d = Drawing(w, h)
#     d.add(String(0, h - 11, title, fontName="Helvetica-Bold", fontSize=9.5, fillColor=INK))
#     vals = [s.get(key) for s in series]
#     tops = [s.get(total) or 0 for s in series] if total else [v or 0 for v in vals]
#     peak = 100 if line else max(tops + [1])
#     step = w / len(series)
#     d.add(Line(0, base, w, base, strokeColor=RULE))
#     pts = []
#     for i, s in enumerate(series):
#         x, y = step * (i + .5), base + (vals[i] or 0) / peak * (top - base)
#         d.add(String(x, 5, _plain(s.get("label")), fontName="Helvetica", fontSize=7.5, fillColor=MUTED, textAnchor="middle"))
#         if line:
#             if vals[i] is None:
#                 continue
#             pts += [x, y]
#             tag, ty = f"{_whole(vals[i])}%", y + 6
#         else:
#             bw = min(26, step * .55)
#             ty = base + tops[i] / peak * (top - base) + 4
#             d.add(Rect(x - bw / 2, base, bw, ty - 4 - base, fillColor=RULE, strokeColor=None))
#             d.add(Rect(x - bw / 2, base, bw, y - base, fillColor=BLUE, strokeColor=None))
#             tag = f"{vals[i] or 0} of {tops[i]}" if total else str(vals[i] or 0)
#         d.add(String(x, ty, tag, fontName="Helvetica-Bold", fontSize=8, fillColor=INK, textAnchor="middle"))
#     if len(pts) > 2:
#         d.add(PolyLine(pts, strokeColor=BLUE, strokeWidth=1.6))
#     for i in range(0, len(pts), 2):
#         d.add(Circle(pts[i], pts[i + 1], 2.6, fillColor=BLUE, strokeColor=None))
#     return d


# def build_rep_analysis_pdf_bytes(report: dict) -> bytes:
#     """Never longer than MAX_PAGES: the least important detail goes first, the main findings stay."""
#     n = _tidy(report["narrative"])
#     calls = sorted(n.get("call_by_call") or [], key=lambda c: str(c.get("outcome")) == "Committed")
#     trims = [{}] + [{"call_by_call": calls[:k]} for k in range(len(calls) - 1, 1, -1)]
#     trims += [{"call_by_call": calls[:2], "benchmark_comparison": []},
#               {"call_by_call": [], "benchmark_comparison": []}]
#     for trim in trims:
#         pdf, pages = _build({**report, "narrative": {**n, **trim}})
#         if pages <= MAX_PAGES:
#             break
#     return pdf


# def _build(report: dict) -> tuple[bytes, int]:
#     n = report["narrative"]
#     if not n.get("ai_generated"):
#         raise ValueError("The written analysis is missing, so there is no report to export")
#     first = _s((report["rep_name"].split() or ["the rep"])[0])
#     calls = report["calls_analysed"]
#     out: list = []

#     def section(title, blocks):
#         """Heading stays with its first block, so it is never left alone at the foot of a page."""
#         if blocks:
#             out.append(KeepTogether([P(title, H2), *blocks[0]]))
#             out.extend(KeepTogether(b) for b in blocks[1:])

#     banner = Table([[P('<font color="white"><b>Sales Rep Analysis</b></font>', BODY)]], colWidths=[W])
#     banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), INK), ("LEFTPADDING", (0, 0), (-1, -1), 11),
#                                 ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
#                                 ("ROUNDEDCORNERS", [5, 5, 5, 5])]))
#     compared = f", compared with {_s(report.get('previous_period_label'))}" if report.get("previous_calls_analysed") else ""
#     out += [banner, Spacer(1, 10),
#             P(f"{_s(report['rep_name'])}. {_s(report['period_label'])}{compared}. {calls} call{'' if calls == 1 else 's'} analysed.", SMALL),
#             Spacer(1, 4), P(_s(n["headline"]), H1), Spacer(1, 7), P(_s(n["summary"]), LEAD)]

#     blocks = []
#     for s in n.get("strengths") or []:
#         hear = f"<b>Hear it:</b> {_where(s)}" + (f". {_s(s['listen_for'])}" if s.get("listen_for") else "")
#         blocks += [[_box([P(f'<font color="#065f46">{_s(s["title"])}</font>', H3), P(_s(s["explanation"])),
#                                        Spacer(1, 3), P(hear, SMALL)], GREEN_BG), Spacer(1, 7)]]
#     section(f"What {first} is doing well", blocks)
#     if n.get("trend"):
#         section(f"Is {first} improving?", [[P(_s(n["trend"]))]])
#     charts = _rows_for_charts(report)
#     if charts:
#         section("The calls at a glance", [[_two_up([_hbars(c) for c in charts])]])

#     blocks = []
#     for i, g in enumerate(n.get("holding_back") or [], 1):
#         rows = [P(f"{i}. {_s(g['title'])}", H3), P(_s(g["explanation"])), Spacer(1, 5)]
#         for e in g.get("evidence") or []:
#             quote = f'“{_s(e["quote"])}”<br/>' if e.get("quote") else ""
#             rows += [_box([P(f'{quote}<font size="9" color="#475569">{_where(e)}</font>', CELL)], GREY_BG), Spacer(1, 4)]
#         if g.get("why_it_costs_sales"):
#             rows.append(P(f"<b>Why it costs sales:</b> {_s(g['why_it_costs_sales'])}"))
#         blocks.append(rows + [Spacer(1, 10)])
#     section(f"What is holding {first} back", blocks)

#     blocks = []
#     for c in n.get("call_by_call") or []:
#         rows = [P(f'{_who(c)} <font name="Helvetica" size="9.5" color="#475569">&nbsp;&nbsp;{_s(c.get("outcome"))}</font>', H3),
#                 P(_s(c["what_happened"]))]
#         if c.get("turning_point"):
#             at = f" ({_s(_time(c['time']))})" if c.get("time") else ""
#             rows += [Spacer(1, 3), P(f"<b>Turning point{at}:</b> {_s(c['turning_point'])}")]
#         if c.get("what_to_do_differently"):
#             rows += [Spacer(1, 3), P(f"<b>Next time:</b> {_s(c['what_to_do_differently'])}")]
#         blocks.append(rows + [Spacer(1, 10)])
#     section("What happened on each call", blocks)

#     serious = [c for c in report.get("compliance_issues") or [] if re.search("L[23]", str(c.get("severity")))]
#     if serious:
#         rows = [P('<font color="#9f1239">Compliance issues to fix now</font>', H3)]
#         for c in serious[:4]:
#             level = "critical" if "L3" in c["severity"] else "major"
#             rows += [Spacer(1, 4), P(f"<b>{_s(c.get('category'))}</b> ({level}, {c.get('count') or 1} time{'' if (c.get('count') or 1) == 1 else 's'})", CELL)]
#             for e in (c.get("examples") or [])[:2]:
#                 quote = f'“{_s(e["quote"])}” ' if e.get("quote") else ""
#                 rows.append(P(quote + _where({**e, "time": e.get("timestamp")}), SMALL))
#         out += [Spacer(1, 8), KeepTogether([_box(rows, RED_BG)])]

#     if n.get("benchmark_comparison"):
#         section(f"The benchmark call next to {first}’s calls", [[_grid(
#             [["Step", "Benchmark", report["rep_name"].split()[0], "Lesson"]]
#             + [[r["step"], r["benchmark_did"], r["rep_did"], r["lesson"]] for r in n["benchmark_comparison"]], [.16, .28, .28, .28])]])
#     if n.get("actions"):
#         section("What to work on next", [[_grid(
#             [["Focus", "What happens now", "What to say instead", "Target"]]
#             + [[f"{i}. {a['focus']}", a["now"], a["say_instead"], a["target"]] for i, a in enumerate(n["actions"], 1)], [.2, .25, .33, .22])]])
#     if n.get("recordings"):
#         t = Table([[P(f'<font color="#1d4ed8" size="12"><b>{_s(_time(r.get("time")))}</b></font>', CELL),
#                     P(f"<b>{_who(r)}.</b> {_s(r['what_to_listen_for'])}", CELL)] for r in n["recordings"]], colWidths=[W * .1, W * .9])
#         t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
#         section("Recordings to listen to", [[t]])
#     if n.get("one_to_one"):
#         section("How to run the next one-to-one",
#                 [[P(f"{i}. {_s(x)}") for i, x in enumerate(n["one_to_one"], 1)]])

#     section("The numbers behind this", [[_numbers(report)]])
#     weeks = report.get("weekly_series") or []
#     if len(weeks) >= 3:
#         row = Table([[_chart(weeks, "Commitments, out of calls that reached the fee", "committed_count", total="fee_calls"),
#                       _chart(weeks, "Rep’s share of the talking in discovery", "discovery_talk_ratio_pct", line=True)]],
#                     colWidths=[W / 2, W / 2])
#         row.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0)]))
#         section("Week by week", [[row]])
#     out += [Spacer(1, 10), P("“Committed” means the customer agreed to the next step on the call. It doesn’t mean they enrolled.", SMALL)]

#     foot = _plain(f"{report['rep_name']}, {report['period_label']}")

#     def footer(canvas, doc):
#         canvas.setFont("Helvetica", 8)
#         canvas.setFillColor(MUTED)
#         canvas.drawString(16 * mm, 9 * mm, foot)
#         canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc.page}")

#     buf = io.BytesIO()
#     doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm - 6, rightMargin=16 * mm - 6, topMargin=13 * mm, bottomMargin=17 * mm,
#                       title=f"Sales Rep Analysis: {report['rep_name']}")
#     doc.build(out, onFirstPage=footer, onLaterPages=footer)
#     return buf.getvalue(), doc.page

"""
Builds the Sales Rep Analysis PDF with the same sections and graphs, in the same order, as the page.

    pdf_bytes = build_rep_analysis_pdf_bytes(report)   # report = the dict sent to the page

Needs: reportlab (in requirements.txt)
"""
from __future__ import annotations

import datetime as dt
import io
import re
from html import escape
from typing import Any
from urllib.parse import quote

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_hex = colors.HexColor
INK, MUTED, RULE = _hex("#0f172a"), _hex("#475569"), _hex("#cbd5e1")
BLUE, LIGHT, AMBER, PEACH = _hex("#1d4ed8"), _hex("#bfd3fb"), _hex("#b45309"), _hex("#fde3c8")
BAND, SLATE, SOFT, WHITE = _hex("#d5dde8"), _hex("#94a3b8"), _hex("#f8fafc"), colors.white
GREEN_BG, RED_BG, GREY_BG = _hex("#ecfdf5"), _hex("#fff1f2"), _hex("#f1f5f9")
W = A4[0] - 32 * mm
HALF = W / 2 - 11
MAX_PAGES = 5


def _style(name, size, lead, bold=False, color=INK, **kw):
    return ParagraphStyle(name, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size, leading=lead,
                          textColor=color, **kw)


BODY = _style("body", 10.5, 15)
LEAD = _style("lead", 11.5, 16.5)
NOTE = _style("note", 9.5, 13)
SMALL = _style("small", 9, 12.5, color=MUTED)
CELL = _style("cell", 9.5, 13)
TALK = _style("talk", 9, 12.4, leftIndent=10, firstLineIndent=-10)
HEAD = _style("head", 8.5, 11, True, MUTED)
H1 = _style("h1", 20, 24, True)
H2 = _style("h2", 14, 18, True, spaceBefore=14, spaceAfter=6)
H3 = _style("h3", 11, 15, True)


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

def _plain(v: Any) -> str:
    """Text limited to what the standard PDF fonts can show."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return " ".join(_plain(x) for x in v)
    text = str(v).replace("₹", "Rs ").replace("→", "to").replace("\u2011", "-").replace("\u00a0", " ")
    text = "".join(ch for ch in text if ch >= " " or ch in "\n\t")
    return text.encode("cp1252", "ignore").decode("cp1252")


def _s(v: Any) -> str:
    return escape(_plain(v), quote=False)


def P(text: str, style=BODY) -> Paragraph:
    return Paragraph(text, style)


def _date(iso: Any) -> str:
    try:
        d = dt.date.fromisoformat(str(iso)[:10])
        return f"{d.day} {d:%b}"
    except ValueError:
        return str(iso or "")


def _who(m: dict) -> str:
    return ", ".join(x for x in (_s(m.get("customer")), _s(_date(m.get("call_date")))) if x)


def _where(m: dict) -> str:
    return _who(m) + (f" at {_s(m['time'])}" if m.get("time") else "")


def _rows(value: Any, *fields: str) -> list[dict]:
    """A list from the AI, with missing fields filled in, so the export never fails on one."""
    rows = [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []
    rows = [{**{f: "" for f in fields}, **{k: v for k, v in r.items() if v is not None}} for r in rows]
    return [r for r in rows if any(r[f] for f in fields)]


def _tidy(n: dict) -> dict:
    out = {**n}
    out["strengths"] = _rows(n.get("strengths"), "title", "explanation")
    out["holding_back"] = _rows(n.get("holding_back"), "title", "explanation")
    for h in out["holding_back"]:
        h["examples"] = _rows(h.get("examples"), "context", "customer")
        for e in h["examples"]:
            e["exchange"] = _rows(e.get("exchange"), "said")
    out["benchmark_comparison"] = _rows(n.get("benchmark_comparison"), "step", "benchmark_did", "rep_did", "lesson")
    out["actions"] = _rows(n.get("actions"), "focus", "now", "say_instead", "target")
    out["recordings"] = _rows(n.get("recordings"), "what_to_listen_for")
    out["one_to_one"] = [x for x in n["one_to_one"] if x] if isinstance(n.get("one_to_one"), list) else []
    for k in ("headline", "summary", "trend"):
        out[k] = n.get(k) or ""
    return out


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

def T(d: Drawing, x: float, y: float, text: Any, size: float = 8, bold: bool = False, color=INK, anchor: str = "start",
      width: float = 0) -> None:
    font, text = "Helvetica-Bold" if bold else "Helvetica", _plain(text)
    if width and stringWidth(text, font, size) > width:
        while text and stringWidth(text + "...", font, size) > width:
            text = text[:-1].rstrip()
        text += "..."
    d.add(String(x, y, text, fontName=font, fontSize=size, fillColor=color, textAnchor=anchor))


def _box_at(d, x, y, w, h, color, **kw):
    d.add(Rect(x, y, w, h, fillColor=color, strokeColor=None, **kw))


def _dot(d, x, y, r, color, hollow=False):
    d.add(Circle(x, y, r, fillColor=WHITE if hollow else color, strokeColor=color if hollow else WHITE, strokeWidth=1.3 if hollow else .7))


def _dash(d, x0, x1, y, color=MUTED):
    d.add(Line(x0, y, x1, y, strokeColor=color, strokeWidth=1, strokeDashArray=[3, 2]))


def _key(d, x, y, entries):
    """entries: (kind, colour, text). kind: box, dot, ring or dash."""
    for kind, color, text in entries:
        if kind == "box":
            _box_at(d, x, y, 7, 7, color)
        elif kind == "dash":
            _dash(d, x, x + 11, y + 3, color)
            x += 4
        else:
            _dot(d, x + 3.5, y + 3, 3.4, color, kind == "ring")
        T(d, x + 10, y, text, 7.8, False, MUTED)
        x += 22 + stringWidth(_plain(text), "Helvetica", 7.8)


def _clock(seconds: int) -> str:
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def _commitment_trend(g: dict) -> Drawing:
    pts, team, n = g["points"], g.get("team_pct"), len(g["points"])
    d = Drawing(HALF, 146)
    T(d, 0, 135, "Commitment rate after the fee, by week", 10, True)
    if team is not None:
        _key(d, 0, 121, [("dash", MUTED, f"Team {team}%")])
    values = [p["pct"] for p in pts] + ([team] if team is not None else [])
    low, high = min(values), max(values)
    a, b = 32, 96
    X = lambda i: 14 + i * (HALF - 28) / (n - 1)
    Y = lambda v: a + (v - low) / max(high - low, 10) * (b - a)
    split = sum(p["previous"] for p in pts)
    if 0 < split < n:
        mid = (X(split - 1) + X(split)) / 2
        d.add(Line(mid, a - 8, mid, b + 18, strokeColor=RULE))
        T(d, mid - 4, b + 13, "Previous", 7.8, False, MUTED, "end")
        T(d, mid + 4, b + 13, "This period", 7.8, False, MUTED)
    if team is not None:
        _dash(d, 0, HALF, Y(team))
    d.add(PolyLine([v for i, p in enumerate(pts) for v in (X(i), Y(p["pct"]))], strokeColor=BLUE, strokeWidth=2))
    peaks = {0, n - 1, max(range(n), key=lambda i: pts[i]["pct"]), min(range(n), key=lambda i: pts[i]["pct"])}
    for i, p in enumerate(pts):
        _dot(d, X(i), Y(p["pct"]), 3, BLUE)
        near = [pts[k]["pct"] for k in (i - 1, i + 1) if 0 <= k < n]
        above = p["pct"] >= sum(near) / len(near)
        if n <= 9 or i in peaks:
            T(d, X(i), Y(p["pct"]) + (6 if above else -12), f"{p['pct']}%", 8, True, INK, "middle")
        if n <= 9 or i % (n // 6) == 0:
            T(d, X(i), 6, p["label"], 7.5, False, MUTED, "middle")
    return d


def _funnel(g: dict) -> Drawing:
    steps, x0 = g["steps"], 98
    d = Drawing(HALF, 146)
    T(d, 0, 135, "How far the calls got", 10, True)
    full, total = HALF - x0 - 4, max(1, steps[0]["count"])
    for i, s in enumerate(steps):
        y, w = 106 - i * 25, full * s["count"] / total
        T(d, 0, y + 5, s["label"], 8.5)
        if w:
            _box_at(d, x0 + (full - w) / 2, y, w, 18, BLUE)
        label, inside = f"{s['count']} ({s['pct']}%)" if i else str(s["count"]), w > 58
        T(d, x0 + full / 2 if inside else x0 + (full + w) / 2 + 5, y + 5.5, label, 8.5, True, WHITE if inside else INK, "middle" if inside else "start")
    return d


def _skills(g: dict) -> Drawing:
    cards, gap, height = g["cards"], 9, 112
    width = (W - gap * 3) / 4 if len(cards) == 4 else (W - gap * (len(cards) - 1)) / len(cards)
    d = Drawing(W, height)
    for i, c in enumerate(cards):
        x = i * (width + gap)
        d.add(Rect(x, 0, width, height, rx=5, ry=5, fillColor=SOFT, strokeColor=RULE, strokeWidth=.6))
        T(d, x + 8, height - 15, c["name"], 9.5, True, width=width - 14)
        T(d, x + 8, height - 25.5, c["measure"], 7.5, False, MUTED, width=width - 12)
        T(d, x + 8, height - 47, f"{c['pct']}%", 19, True)
        before, bench = c.get("previous_pct"), c.get("benchmark_pct")
        if before is not None:
            word, color = ("up from", _hex("#047857")) if c["pct"] > before else ("down from", AMBER) if c["pct"] < before else ("same as", MUTED)
            T(d, x + 53, height - 45, f"{word} {before}%", 7.8, True, color)
        pts = [p["pct"] for p in c["points"]]
        known = [(k, v) for k, v in enumerate(pts) if v is not None]
        left, right = x + 10, x + width - 10
        if len(known) >= 3:
            values = [v for _, v in known] + ([bench] if bench is not None else [])
            low, high = min(values), max(values)
            X = lambda k: left + k * (right - left) / (len(pts) - 1)
            Y = lambda v: 24 + (v - low) / max(high - low, 10) * 30
            split = sum(p["previous"] for p in c["points"])
            if 0 < split < len(pts):
                mid = (X(split - 1) + X(split)) / 2
                d.add(Line(mid, 20, mid, 57, strokeColor=RULE, strokeWidth=.8))
            if bench is not None:
                _dash(d, left, right, Y(bench))
            d.add(PolyLine([q for k, v in known for q in (X(k), Y(v))], strokeColor=BLUE, strokeWidth=1.8))
            for k, v in known:
                _dot(d, X(k), Y(v), 2.3, BLUE)
            foot = f"Dashed: benchmark {bench}%" if bench is not None else "Week by week"
        else:
            _box_at(d, left - 2, 33, right - left + 4, 9, BAND)
            _box_at(d, left - 2, 33, (right - left + 4) * min(100, c["pct"]) / 100, 9, BLUE)
            if bench is not None:
                at = left - 2 + (right - left + 4) * min(100, bench) / 100
                d.add(Line(at, 29, at, 46, strokeColor=INK, strokeWidth=1.2))
                T(d, x + 8, 19, f"Line: benchmark {bench}%", 7.5, False, MUTED)
            foot = c["detail"]
        T(d, x + 8, 8, foot, 7.5, False, MUTED, width=width - 12)
    return d


def _time(g: dict) -> Drawing:
    rows, rh, share = g["rows"], 18.5, g["mode"] == "share"
    d = Drawing(HALF, rh * len(rows) + 34)
    h, x0 = d.height, 100
    T(d, 0, h - 10, "Time against target, share of calls" if share else "Time against target", 10, True)
    if share:
        _key(d, 0, h - 25, [("box", AMBER, "Too short"), ("box", BLUE, "On target"), ("box", SLATE, "Too long")])
        T(d, HALF, h - 25, "Typical time", 7.8, False, MUTED, "end")
    else:
        T(d, 146, h - 24, "Too short", 7.8, False, MUTED, "end")
        T(d, 154, h - 24, "Too long", 7.8, False, MUTED)
        T(d, HALF, h - 24, "Time", 7.8, False, MUTED, "end")
        widest = max([abs(r["gap"]) for r in rows] + [60])
    for i, r in enumerate(rows):
        y = h - 28 - rh * (i + 1)
        T(d, 0, y + 8.5, r["stage"], 8.3, True, width=x0 - 3)
        T(d, 0, y + .5, f"Target {r['target']}", 7.5, False, MUTED)
        if share:
            x, full = x0, HALF - x0 - 40
            for count, color in ((r["short"], AMBER), (r["on"], BLUE), (r["long"], SLATE)):
                w = full * count / r["calls"]
                if w:
                    d.add(Rect(x, y + 2.5, w, 11.5, fillColor=color, strokeColor=WHITE, strokeWidth=.7))
                if w > 21:
                    T(d, x + w / 2, y + 5.4, f"{int(100 * count / r['calls'] + .5)}%", 7.6, True, WHITE, "middle")
                x += w
        elif r["gap"]:
            w = max(2, abs(r["gap"]) / widest * 46)
            _box_at(d, 150 - w if r["gap"] < 0 else 150, y + 3, w, 10, AMBER)
        else:
            _dot(d, 150, y + 8, 4, BLUE)
        T(d, HALF, y + 5, _clock(r["typical"]), 8.3, True, INK, "end")
    if not share:
        d.add(Line(150, h - 28 - rh * len(rows), 150, h - 27, strokeColor=INK, strokeWidth=.8))
    return d


def _talk(g: dict) -> Drawing:
    rows, target, h = g["rows"], g["target"], 18.5 * 9 + 34
    d = Drawing(HALF, h)
    T(d, 0, h - 10, "Who does the talking, start to finish", 10, True)
    _key(d, 0, h - 25, [("box", BLUE, "Customer"), ("box", BAND, "Rep"), ("dash", INK, f"{target}% customer target")])
    a, full, step = 30, h - 72, HALF / len(rows)
    for i, r in enumerate(rows):
        x, w = i * step + 2, step - 4
        _box_at(d, x, a, w, full, BAND)
        _box_at(d, x, a, w, full * r["pct"] / 100, BLUE)
        inside = r["pct"] > 90 or 0 < target - r["pct"] < 10  # a label above the bar would run into the line or the edge
        T(d, x + w / 2, a + full * r["pct"] / 100 + (-10 if inside else 3), f"{r['pct']}%", 8.3, True, WHITE if inside else INK, "middle")
        for k, part in enumerate(r["short"].split("|")):
            T(d, x + w / 2, a - 10 - 9 * k, part, 7.5, False, MUTED, "middle")
    _dash(d, 0, HALF, a + full * target / 100, INK)
    return d


def _script(g: dict) -> Drawing:
    rows, single, rh, left, gap = g["rows"], g["single"], 22, 106, 3
    cell = (W - left) / 5
    d = Drawing(W, rh * len(rows) + 16)
    for n, r in enumerate(rows):
        y = d.height - rh * (n + 1)
        T(d, 0, y + 10.5, r["stage"], 8.8, True, width=left - 4)
        T(d, 0, y + 1.8, f"{r['pct']}% covered" + ("" if single else f", {r['calls']} call{'' if r['calls'] == 1 else 's'}"), 7.6, False, MUTED)
        for c, item in enumerate(r["items"]):
            x, p = left + c * cell, item["pct"]
            fill, ink = (BLUE, WHITE) if p >= 80 else (LIGHT, INK) if p >= 50 else (PEACH, INK)
            _box_at(d, x, y + 1, cell - gap, rh - gap, fill, rx=2, ry=2)
            T(d, x + 4, y + 7, item["label"], 7.6, False, ink)
            T(d, x + cell - gap - 4, y + 7, ("Yes" if p else "No") if single else f"{p}%", 8.2, True, ink, "end")
    _key(d, left, 1, [("box", BLUE, "Covered"), ("box", PEACH, "Missed")] if single else
         [("box", BLUE, "80% of calls or more"), ("box", LIGHT, "50 to 79%"), ("box", PEACH, "Under 50%")])
    return d


def _rules(g: dict) -> Drawing:
    rows, single, rh = g["rows"], g["single"], 16.5
    compared = not single and any(r["previous_pct"] is not None for r in rows)
    d = Drawing(HALF, rh * len(rows) + (32 if compared else 18))
    h, x0, full = d.height, 132, HALF - 132 - 32
    T(d, 0, h - 10, "Script rules kept", 10, True)
    top = h - 18
    if compared:
        _key(d, 0, h - 24, [("ring", MUTED, "Previous period"), ("dot", BLUE, "This period")])
        top = h - 32
    for i, r in enumerate(rows):
        y, now, before = top - rh * (i + 1) + 9, r["pct"], r["previous_pct"]
        T(d, 0, y - 3, r["label"], 8.3)
        if single:
            _dot(d, x0 + 6, y, 4, BLUE if now else AMBER, hollow=not now)
            T(d, x0 + 16, y - 3, "Kept" if now else "Missed", 8.3, True, INK if now else AMBER)
            continue
        X = lambda v: x0 + full * v / 100
        d.add(Line(x0, y, x0 + full, y, strokeColor=RULE, strokeWidth=.8))
        color = BLUE if before is None or now >= before else AMBER
        if before is not None:
            d.add(Line(X(before), y, X(now), y, strokeColor=color, strokeWidth=2.6))
            _dot(d, X(before), y, 3, MUTED, hollow=True)
        _dot(d, X(now), y, 4, color)
        T(d, HALF, y - 3, f"{now}%", 8.3, True, INK, "end")
    return d


def _habits(g: dict) -> Drawing:
    rows, x0, full = g["rows"], 196, W - 196 - 92
    d = Drawing(W, 22 * len(rows) + 22)
    h, top = d.height, max(max(r["with_pct"], r["without_pct"]) for r in g["rows"])
    _key(d, x0, h - 11, [("dot", BLUE, "Commitment rate when it happened"), ("ring", MUTED, "When it didn’t")])
    X = lambda p: x0 + 18 + (full - 40) * p / max(top, 10)
    for i, r in enumerate(rows):
        y, yes, no = h - 28 - 22 * i, r["with_pct"], r["without_pct"]
        T(d, 0, y - 3, r["label"], 9, True, width=x0 - 6)
        d.add(Line(x0, y, x0 + full, y, strokeColor=RULE, strokeWidth=.7))
        d.add(Line(X(no), y, X(yes), y, strokeColor=LIGHT if yes >= no else PEACH, strokeWidth=4))
        _dot(d, X(no), y, 3.6, MUTED, hollow=True)
        _dot(d, X(yes), y, 4.8, BLUE)
        side = 1 if yes >= no else -1
        T(d, X(yes) + 8 * side, y + 2.5, f"{yes}%", 8.5, True, INK, "start" if side > 0 else "end")
        T(d, X(no) - 7 * side, y + 2.5, f"{no}%", 8.5, False, MUTED, "end" if side > 0 else "start")
        T(d, W, y - 3, f"{r['with_calls']} and {r['without_calls']} calls", 8, False, MUTED, "end")
    return d


def _objections(g: dict) -> Drawing:
    rows, x0, full = g["rows"], 150, W - 150 - 86
    d = Drawing(W, 18 * len(rows) + 16)
    h, most = d.height, max(r["total"] for r in g["rows"])
    _key(d, x0, h - 9, [("box", BLUE, "Settled"), ("box", BAND, "Left open")])
    for i, r in enumerate(rows):
        y = h - 18 * (i + 1) - 13
        T(d, 0, y + 3, r["label"], 9, True)
        _box_at(d, x0, y, full * r["total"] / most, 12, BAND)
        if r["settled"]:
            _box_at(d, x0, y, full * r["settled"] / most, 12, BLUE)
        T(d, W, y + 3, f"{r['settled']} of {r['total']} settled", 8.5, True, INK, "end")
    return d


# ---------------------------------------------------------------------------
# Page parts
# ---------------------------------------------------------------------------

def _box(rows: list, bg) -> Table:
    t = Table([[rows]], colWidths=[W])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LEFTPADDING", (0, 0), (-1, -1), 11),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 11), ("TOPPADDING", (0, 0), (-1, -1), 7),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("ROUNDEDCORNERS", [5, 5, 5, 5])]))
    return t


def _table(rows: list, widths: list[float], pad: float = 5, gap: float = 9) -> Table:
    t = Table(rows, colWidths=[W * w for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), gap),
                           ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad)]))
    return t


def _grid(rows: list, widths: list[float]) -> Table:
    return _table([[P(_s(h), HEAD) for h in rows[0]]]
                  + [[P(f"<b>{_s(c)}</b>" if i == 0 else _s(c), CELL) for i, c in enumerate(r)] for r in rows[1:]], widths)


def _with_note(drawing: Drawing, g: dict) -> list:
    return [drawing, Spacer(1, 4), P(_s(g.get("note")), NOTE)] if g.get("note") else [drawing]


def _side_by_side(parts: list[list]) -> list:
    """One or two graphs in a row, each with its note under it."""
    if not parts:
        return []
    t = Table([(parts + [""])[:2]], colWidths=[W / 2 + 1, W / 2 - 1])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (0, 0), 0), ("LEFTPADDING", (1, 0), (1, 0), 10), ("RIGHTPADDING", (0, 0), (0, 0), 10),
                           ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [t]


def _clip_links(item: dict, base_url: str) -> str:
    """Return clickable PDF links to play the audio clip and/or open the full call."""
    if not base_url:
        return ""
    links: list[str] = []
    clip = item.get("clip")
    if isinstance(clip, dict) and clip.get("source") == "database" and clip.get("id"):
        start = int(clip.get("start") or 0)
        end = int(clip.get("end") or (start + 30))
        length = max(1, round(end - start))
        clip_url = f"{base_url}/api/rep-analysis/clip?id={quote(str(clip['id']))}&start={start}&end={end}"
        links.append(f'<a href="{_s(clip_url)}" color="#1d4ed8"><u>Play clip ({length}s)</u></a>')
    pid = item.get("pipeline_id")
    if pid and isinstance(clip, dict) and clip.get("source") != "benchmark":
        rep_url = f"{base_url}/api/pipeline/job/{quote(str(pid))}/report-html"
        links.append(f'<a href="{_s(rep_url)}" color="#1d4ed8"><u>Open full call</u></a>')
    return " &middot; ".join(links)


def _example(e: dict, lines: int, base_url: str = "") -> Table:
    """One moment: who, when, what led up to it, the words, and what to say instead."""
    link_html = _clip_links(e, base_url)
    rows = [P(f'<font color="#1d4ed8"><b>{_s(e.get("time"))}</b></font>&nbsp;&nbsp;<b>{_who(e)}</b>'
              + (f'<font color="#475569">. {_s(e["outcome"])}.</font>' if e.get("outcome") else "")
              + (f'&nbsp;&nbsp;{link_html}' if link_html else ""), CELL),
            P(_s(e["context"]), CELL)]
    shown = e["exchange"]
    if lines and shown:
        key = next((i for i, x in enumerate(shown) if x.get("key")), 0)
        # If it has to be short: from the customer's last words before the key line, to at least one line after it
        lead = next((i for i in range(key - 1, -1, -1) if shown[i].get("who") == "Customer"), max(0, key - 1))
        first = max(0, min(max(lead, key + 2 - lines), len(shown) - lines))
        rows.append(Spacer(1, 3))
        for x in shown[first:first + lines]:
            who = _s(x.get("who"))
            said = f"“{_s(x['said'])}”"
            rows.append(P(f'<font color="#475569"><b>{who}:</b></font> ' + (f"<b>{said}</b>" if x.get("key") else said), TALK))
    if e.get("listen_for"):
        rows += [Spacer(1, 3), P(f"<b>Listen for:</b> {_s(e['listen_for'])}", CELL)]
    if e.get("try_instead"):
        rows += [Spacer(1, 2), P(f"<b>Try instead:</b> {_s(e['try_instead'])}", CELL)]
    return _box(rows, GREY_BG)


def _key_numbers(rows: list[dict]) -> Table:
    columns = [("Previous", "previous"), ("This period", "current"), ("Trend", "trend"), ("Benchmark 1", "benchmark_1"),
               ("Benchmark 2", "benchmark_2"), ("Team", "team")]
    columns = [c for c in columns if any(r.get(c[1]) for r in rows)]
    shade = {"Better": "#047857", "Worse": "#be123c"}

    def cell(r: dict, key: str) -> Paragraph:
        text = _s(r.get(key)) or "–"
        if key == "trend":
            text = f'<font color="{shade.get(r.get(key), "#475569")}"><b>{text}</b></font>'
        return P(f"<b>{text}</b>" if key == "current" else text, CELL)

    return _table([[P(x, HEAD) for x in ("Result", *(c[0] for c in columns))]]
                  + [[P(f"<b>{_s(r['label'])}</b>", CELL), *(cell(r, k) for _, k in columns)] for r in rows],
                  [.28] + [.72 / len(columns)] * len(columns), 4, 3)


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

def build_rep_analysis_pdf_bytes(report: dict, base_url: str = "") -> bytes:
    """Never longer than MAX_PAGES. If it would be, repeated detail goes first and the main findings stay."""
    n = _tidy(report["narrative"])
    calls = sorted(report.get("call_by_call") or [], key=lambda c: c.get("outcome") == "Committed")
    # (lines of conversation per example, examples per problem, calls told one by one, benchmark table, recordings)
    for lines, examples, stories, bench, recordings in (
        (6, 2, 6, True, 4), (5, 2, 6, True, 4), (4, 2, 4, True, 4), (4, 2, 3, True, 3), (4, 1, 3, True, 3),
        (3, 1, 2, True, 2), (3, 1, 1, False, 2), (3, 1, 0, False, 0), (0, 1, 0, False, 0),
    ):
        pdf, pages = _build(
            {**report, "call_by_call": calls[:stories]},
            {**n, "holding_back": [{**h, "examples": h["examples"][:examples]} for h in n["holding_back"]],
             "benchmark_comparison": n["benchmark_comparison"] if bench else [], "recordings": n["recordings"][:recordings]},
            lines,
            base_url=base_url,
        )
        if pages <= MAX_PAGES:
            break
    return pdf


def _build(report: dict, n: dict, lines: int, base_url: str = "") -> tuple[bytes, int]:
    if not n.get("ai_generated"):
        raise ValueError("The written analysis is missing, so there is no report to export")
    first = _s((report["rep_name"].split() or ["the rep"])[0])
    graphs, calls = report.get("graphs") or {}, report["calls_analysed"]
    out: list = []

    def section(title: str, blocks: list[list]) -> None:
        """The heading stays with its first block, so it is never left alone at the foot of a page."""
        if blocks:
            out.append(KeepTogether([P(title, H2), *blocks[0]]))
            out.extend(KeepTogether(b) for b in blocks[1:])

    def graph(key: str, draw) -> list:
        return _with_note(draw(graphs[key]), graphs[key]) if key in graphs else []

    banner = Table([[P('<font color="white"><b>Sales Rep Analysis</b></font>', BODY)]], colWidths=[W])
    banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), INK), ("LEFTPADDING", (0, 0), (-1, -1), 11),
                                ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                                ("ROUNDEDCORNERS", [5, 5, 5, 5])]))
    counted = "" if report.get("mode") == "uploaded" else f" {calls} call{'' if calls == 1 else 's'} analysed."
    compared = f", compared with {_s(report.get('previous_period_label'))}" if report.get("previous_calls_analysed") else ""
    out += [banner, Spacer(1, 9),
            P(f"{_s(report['rep_name'])}. {_s(report['period_label'])}{compared}.{counted}", SMALL),
            Spacer(1, 3), P(_s(n["headline"]), H1), Spacer(1, 6), P(_s(n["summary"]), LEAD)]

    blocks = []
    for s in n["strengths"]:
        rows = [P(f'<font color="#065f46">{_s(s["title"])}</font>', H3), P(_s(s["explanation"]))]
        if s.get("customer"):
            s_links = _clip_links(s, base_url)
            rows += [Spacer(1, 3), P(
                f"<b>Hear it:</b> {_where(s)}. {_s(s.get('listen_for'))}"
                + (f"&nbsp;&nbsp;{s_links}" if s_links else ""),
                SMALL,
            )]
        blocks.append([_box(rows, GREEN_BG), Spacer(1, 6)])
    section(f"What {first} is doing well", blocks)

    parts = [p for p in (graph("commitment_trend", _commitment_trend), graph("funnel", _funnel)) if p]
    if n["trend"]:
        section(f"Is {first} improving?", [[P(_s(n["trend"])), Spacer(1, 8), *_side_by_side(parts)]])
    elif parts:
        section("Results", [_side_by_side(parts)])

    parts = [p for p in (graph("time", _time), graph("talk", _talk)) if p]
    blocks = [b for b in (graph("skills", _skills), _side_by_side(parts)) if b]
    if "script" in graphs:
        single = graphs["script"]["single"]
        blocks.append([P("Was each script item covered?" if single else "Script items covered, of the calls that got that far", H3),
                       Spacer(1, 3), *graph("script", _script)])
    if "rules" in graphs:
        note = [P("What the rules show", H3), P(_s(graphs["rules"].get("note")), NOTE)]
        blocks.append(_side_by_side([[_rules(graphs["rules"])], note]))
    section("Skills and script", [[*b, Spacer(1, 10)] for b in blocks])

    out.append(CondPageBreak(200))
    blocks = []
    if "habits" in graphs:
        blocks.append([P("What goes with a commitment", H3), Spacer(1, 3), *graph("habits", _habits), Spacer(1, 9)])
    for i, h in enumerate(n["holding_back"], 1):
        top = [P(f"{i}. {_s(h['title'])}", H3), P(_s(h["explanation"]))]
        if h.get("why_it_costs_sales"):
            top += [Spacer(1, 2), P(f"<b>Why it costs sales:</b> {_s(h['why_it_costs_sales'])}")]
        top.append(Spacer(1, 5))
        boxes = [[_example(e, lines, base_url=base_url), Spacer(1, 6)] for e in h["examples"]]
        blocks.append(top + (boxes[0] if boxes else []))
        blocks += boxes[1:]
    if "objections" in graphs:
        blocks.append([Spacer(1, 3), P("Objections in this period", H3), Spacer(1, 2), *graph("objections", _objections), Spacer(1, 4)])
    section(f"What is holding {first} back", blocks)

    blocks = []
    for c in report["call_by_call"]:
        rows = [P(f'{_who(c)} <font name="Helvetica" size="9.5" color="#475569">&nbsp;&nbsp;{_s(c.get("outcome"))}</font>', H3),
                P(_s(c.get("what_happened")))]
        if c.get("turning_point"):
            at = f" ({_s(c['time'])})" if c.get("time") else ""
            rows += [Spacer(1, 2), P(f"<b>Turning point{at}:</b> {_s(c['turning_point'])}")]
        if c.get("next_time"):
            rows += [Spacer(1, 2), P(f"<b>Next time:</b> {_s(c['next_time'])}")]
        blocks.append(rows + [Spacer(1, 8)])
    section("What happened on the call" if calls == 1 else "What happened on each call", blocks)

    serious = [c for c in report.get("compliance_issues") or [] if re.search("L[23]", str(c.get("severity")))]
    if serious:
        rows = [P('<font color="#9f1239">Compliance issues to fix now</font>', H3)]
        for c in serious[:4]:
            level, times = "critical" if "L3" in c["severity"] else "major", c.get("count") or 1
            rows += [Spacer(1, 3), P(f"<b>{_s(c.get('category'))}</b> ({level}, {times} time{'' if times == 1 else 's'})", CELL)]
            for e in (c.get("examples") or [])[:2]:
                quote = f'“{_s(e["quote"])}” ' if e.get("quote") else ""
                rows.append(P(quote + _where({**e, "time": e.get("timestamp")}), SMALL))
        out += [Spacer(1, 8), KeepTogether([_box(rows, RED_BG)])]

    if n["benchmark_comparison"]:
        section(f"The benchmark calls next to {first}’s", [[_grid(
            [["Step", "Benchmarks", report["rep_name"].split()[0], "Lesson"]]
            + [[r["step"], r["benchmark_did"], r["rep_did"], r["lesson"]] for r in n["benchmark_comparison"]], [.16, .28, .28, .28])]])
    if n["actions"]:
        section("What to work on next", [[_grid(
            [["Focus", "What happens now", "What to say instead", "Target"]]
            + [[f"{i}. {a['focus']}", a["now"], a["say_instead"], a["target"]] for i, a in enumerate(n["actions"], 1)], [.2, .25, .33, .22])]])
    if n["recordings"]:
        t = Table([
            [
                P(f'<font color="#1d4ed8" size="12"><b>{_s(r.get("time"))}</b></font>', CELL),
                P(
                    f"<b>{_who(r)}.</b> {_s(r['what_to_listen_for'])}"
                    + (f"&nbsp;&nbsp;{_clip_links(r, base_url)}" if _clip_links(r, base_url) else ""),
                    CELL,
                ),
            ]
            for r in n["recordings"]
        ], colWidths=[W * .1, W * .9])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2)]))
        section("More recordings to listen to", [[t]])
    if n["one_to_one"]:
        section("How to run the next one-to-one", [[P(f"{i}. {_s(x)}") for i, x in enumerate(n["one_to_one"], 1)]])
    if report.get("key_numbers"):
        section("Key numbers", [[_key_numbers(report["key_numbers"])]])
    missed = report.get("calls_not_read") or 0
    out += [Spacer(1, 7), P("“Committed” means the customer agreed to the next step on the call. It doesn’t mean they enrolled. "
                            "Habits that go with a commitment don’t prove they cause it. Every example can be played in the app."
                            + (f" {missed} call{'' if missed == 1 else 's'} could not be read and {'is' if missed == 1 else 'are'} not included." if missed else ""), SMALL)]

    foot = _plain(f"{report['rep_name']}, {report['period_label']}")

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 9 * mm, foot)
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc.page}")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm - 6, rightMargin=16 * mm - 6, topMargin=11 * mm, bottomMargin=14 * mm,
                            title=f"Sales Rep Analysis: {_plain(report['rep_name'])}")
    doc.build(out, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue(), doc.page