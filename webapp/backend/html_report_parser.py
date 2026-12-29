"""
Deterministic parser for Accredian QA HTML reports.

Reads ONLY the required sections of each HTML report (skipping everything else):
  - Page header: rep, customer, course, Executive synthesis, scores, Talk Ratio
  - #rt-panel-0: compliance incidents with timestamps
  - #rt-panel-1: chapter scores, Behavioural Metrics, Missed opportunities,
                 Top strength, Highest-leverage fix
  - #rt-panel-2: customer profile and the "Why" answers
  - #ts-cleaned-data: cleaned transcript (WebVTT)

Uses only the Python standard library (zero extra dependencies).
"""

from __future__ import annotations

import html as html_mod
import re
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any, Optional

# Strip base64 audio data URIs anywhere in HTML
_BASE64_AUDIO_RE = re.compile(
    r"data:audio/[^;\"'\s)]+;base64,[A-Za-z0-9+/=\s]+",
    re.IGNORECASE,
)

# Phone number patterns (Indian + general international 10+ digit sequences)
_PHONE_RE = re.compile(
    r"(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}|\b\d{10,13}\b"
)

# YYMMDD in audio filename (e.g. 9885203982_260904_100157 -> 2026-09-04)
_FILENAME_YYMMDD_RE = re.compile(r"(?:^|[^0-9])(2\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?:[^0-9]|$)")


def strip_base64_audio(html_str: str) -> str:
    """Remove embedded base64 audio data URIs from HTML content."""
    if not html_str:
        return ""
    return _BASE64_AUDIO_RE.sub("", html_str)


def redact_pii(text: str, customer_name: Optional[str] = None) -> str:
    """Remove phone numbers and optionally redact customer name."""
    if not text:
        return ""
    out = _PHONE_RE.sub("[REDACTED_PHONE]", text)
    if customer_name and len(customer_name.strip()) >= 2:
        cname = customer_name.strip()
        out = re.sub(re.escape(cname), "[CUSTOMER]", out, flags=re.IGNORECASE)
        first_part = cname.split()[0]
        if len(first_part) >= 3:
            out = re.sub(rf"\b{re.escape(first_part)}\b", "[CUSTOMER]", out, flags=re.IGNORECASE)
    return out


def parse_call_date_from_filename(
    audio_filename: Optional[str],
    created_at: Optional[Any] = None,
) -> Optional[str]:
    """
    Extract call date as ISO 'YYYY-MM-DD' from YYMMDD in audio_filename.
    Falls back to created_at if absent or invalid.
    """
    if audio_filename:
        for m in _FILENAME_YYMMDD_RE.finditer(str(audio_filename)):
            yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
            year = 2000 + yy
            try:
                return date(year, mm, dd).isoformat()
            except ValueError:
                continue

    if created_at is not None:
        if isinstance(created_at, datetime):
            return created_at.date().isoformat()
        if isinstance(created_at, date):
            return created_at.isoformat()
        s = str(created_at).strip()
        if len(s) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", s):
            return s[:10]

    return None


def _clean_text(s: str) -> str:
    if not s:
        return ""
    text = html_mod.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", text).strip()


def _extract_element_by_id(html_str: str, element_id: str) -> str:
    """Extract inner HTML of a single element with id=<element_id> using tag depth tracking."""
    marker = re.search(
        rf"<([a-zA-Z0-9]+)\b[^>]*\bid=[\"']{re.escape(element_id)}[\"'][^>]*>",
        html_str,
        re.IGNORECASE,
    )
    if not marker:
        return ""
    tag = marker.group(1).lower()
    start = marker.end()
    depth = 1
    tag_re = re.compile(rf"<(/?){tag}\b[^>]*>", re.IGNORECASE)
    for m in tag_re.finditer(html_str, start):
        is_close = m.group(1) == "/"
        is_self = m.group(0).rstrip().endswith("/>")
        if is_self:
            continue
        depth += -1 if is_close else 1
        if depth == 0:
            return html_str[start:m.start()]
    return html_str[start:]


def _extract_divs_by_class(html_str: str, required_classes: list[str]) -> list[str]:
    """Return inner HTML of top-level <div> elements matching all required CSS classes."""
    class_pat = re.compile(r'class=["\']([^"\']+)["\']', re.IGNORECASE)
    div_re = re.compile(r"<(/?)div\b([^>]*)>", re.IGNORECASE)
    results: list[str] = []
    depth = 0
    capture_depth: Optional[int] = None
    capture_start = 0

    for m in div_re.finditer(html_str):
        is_close = m.group(1) == "/"
        attrs = m.group(2)
        if not is_close:
            depth += 1
            if capture_depth is None:
                cm = class_pat.search(attrs)
                if cm:
                    cls_set = set(cm.group(1).split())
                    if all(rc in cls_set for rc in required_classes):
                        capture_depth = depth
                        capture_start = m.end()
        else:
            if capture_depth is not None and depth == capture_depth:
                results.append(html_str[capture_start:m.start()])
                capture_depth = None
            depth = max(0, depth - 1)
    return results


def _parse_header_section(html_str: str) -> dict[str, Any]:
    """Extract header fields: rep, customer, course, Executive synthesis, scores, Talk Ratio."""
    idx_p0 = html_str.find('id="rt-panel-0"')
    if idx_p0 == -1:
        idx_p0 = html_str.find("id='rt-panel-0'")
    hdr_html = html_str[:idx_p0] if idx_p0 > 0 else html_str[:60000]
    hdr_no_assets = re.sub(r"<style\b[^>]*>.*?</style>", " ", hdr_html, flags=re.DOTALL | re.IGNORECASE)
    hdr_no_assets = re.sub(r"<script\b[^>]*>.*?</script>", " ", hdr_no_assets, flags=re.DOTALL | re.IGNORECASE)
    hdr_text = _clean_text(hdr_no_assets)

    # Exact DOM selectors from Accredian QA HTML reports
    h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", hdr_no_assets, re.DOTALL | re.IGNORECASE)
    course = _clean_text(h1_m.group(1)) if h1_m else None

    rep = None
    customer = None
    for pm in re.finditer(
        r'<span[^>]*class=["\']party-name["\'][^>]*>(.*?)</span>\s*<span[^>]*class=["\']party-role\s+(rep|cust)["\']',
        hdr_no_assets,
        re.DOTALL | re.IGNORECASE,
    ):
        name = _clean_text(pm.group(1))
        role = pm.group(2).lower()
        if role == "rep" and name:
            rep = name
        elif role == "cust" and name:
            customer = name

    verdict_m = re.search(r'<div[^>]*class=["\']verdict["\'][^>]*>(.*?)</div>', hdr_no_assets, re.DOTALL | re.IGNORECASE)
    executive_synthesis = ""
    if verdict_m:
        executive_synthesis = re.sub(r"^Executive\s+synthesis\s*:\s*", "", _clean_text(verdict_m.group(1)), flags=re.IGNORECASE).strip()

    # Audio filename from topbar (for YYMMDD call date extraction)
    filename_m = re.search(r"([A-Za-z0-9_\- .()]+\.(?:m4a|mp3|wav|mp4|flac|ogg|opus|webm))", hdr_text, re.IGNORECASE)
    audio_filename = filename_m.group(1).strip() if filename_m else None

    if not rep and audio_filename:
        rm = re.search(r"\s-\s([A-Za-z][A-Za-z .'-]{1,40})\.[a-z0-9]+$", audio_filename, re.IGNORECASE)
        if rm:
            rep = rm.group(1).strip()

    # Gauge splits: Compliance (x/40) and Methodology (x/60)
    compliance_score = None
    compliance_pct = None
    methodology_score = None
    methodology_pct = None

    for gm in re.finditer(
        r'<div[^>]*class=["\']gsp["\'][^>]*>.*?<span[^>]*class=["\']gsp-k["\'][^>]*>(.*?)</span>.*?'
        r'<span[^>]*class=["\']gsp-v["\'][^>]*>(.*?)</span>.*?'
        r'<span[^>]*class=["\']gsp-r["\'][^>]*>(.*?)</span>',
        hdr_no_assets,
        re.DOTALL | re.IGNORECASE,
    ):
        k = _clean_text(gm.group(1)).lower()
        v_str = _clean_text(gm.group(2))
        r_str = _clean_text(gm.group(3))
        pct_m = re.search(r"(\d+(?:\.\d+)?)\s*%", v_str)
        raw_m = re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)", r_str)
        if "compliance" in k:
            compliance_pct = float(pct_m.group(1)) if pct_m else None
            compliance_score = float(raw_m.group(1)) if raw_m else None
        elif "methodology" in k:
            methodology_pct = float(pct_m.group(1)) if pct_m else None
            methodology_score = float(raw_m.group(1)) if raw_m else None

    # Talk ratio %
    talk_m = re.search(
        r'<span[^>]*class=["\']vital-k["\'][^>]*>\s*Talk\s+Ratio\s*</span>.*?<span[^>]*class=["\']vital-v["\'][^>]*>(\d+(?:\.\d+)?)\s*%',
        hdr_no_assets,
        re.DOTALL | re.IGNORECASE,
    )
    if not talk_m:
        talk_m = re.search(r"Talk\s+Ratio\s*[:\-]?\s*(\d{1,3}(?:\.\d+)?)\s*%", hdr_text, re.IGNORECASE)
    rep_talk_ratio_pct = float(talk_m.group(1)) if talk_m else None

    # Trust Journey stage
    trust_m = re.search(
        r'<span[^>]*class=["\']vital-k["\'][^>]*>\s*Trust\s+Journey\s*</span>.*?<span[^>]*class=["\']vital-s["\'][^>]*>(.*?)</span>',
        hdr_no_assets,
        re.DOTALL | re.IGNORECASE,
    )
    trust_stage = _clean_text(trust_m.group(1)).replace("reached ", "").strip() if trust_m else None

    # Highest severity from panel 0 tally (checked across full HTML)
    p0_head = html_str[idx_p0:idx_p0 + 1500] if idx_p0 > 0 else hdr_text
    p0_head_text = _clean_text(p0_head)
    sev = "None"
    l3_m = re.search(r"(\d+)\s+L3\b", p0_head_text, re.IGNORECASE)
    l2_m = re.search(r"(\d+)\s+L2\b", p0_head_text, re.IGNORECASE)
    l1_m = re.search(r"(\d+)\s+L1\b", p0_head_text, re.IGNORECASE)
    if l3_m and int(l3_m.group(1)) > 0:
        sev = "L3"
    elif l2_m and int(l2_m.group(1)) > 0:
        sev = "L2"
    elif l1_m and int(l1_m.group(1)) > 0:
        sev = "L1"

    return {
        "rep_name": rep or "",
        "customer_name": customer or "",
        "course_name": course or "",
        "audio_filename": audio_filename,
        "executive_synthesis": executive_synthesis,
        "rep_talk_ratio_pct": rep_talk_ratio_pct,
        "methodology_score": methodology_score,
        "methodology_pct": methodology_pct,
        "compliance_score": compliance_score,
        "compliance_pct": compliance_pct,
        "trust_stage": trust_stage,
        "highest_severity": sev,
    }


def _parse_panel_0_incidents(panel_html: str) -> list[dict[str, Any]]:
    """Extract compliance incidents with timestamps from #rt-panel-0."""
    if not panel_html:
        return []
    incidents: list[dict[str, Any]] = []
    blocks = _extract_divs_by_class(panel_html, ["inc"])
    for blk in blocks:
        sev_m = re.search(r"\b(L[123])\b", _clean_text(blk))
        sev = sev_m.group(1) if sev_m else "L1"

        title_m = re.search(r'class=["\'][^"\']*panel-title[^"\']*["\'][^>]*>(.*?)</span>', blk, re.DOTALL | re.IGNORECASE)
        category = _clean_text(title_m.group(1)) if title_m else ""

        ts_m = re.search(r"\b(\d{1,2}:\d{2}(?::\d{2})?)\b", _clean_text(blk))
        timestamp = ts_m.group(1) if ts_m else None

        grounds_m = re.search(r"Violation grounds:\s*(.*?)(?=REP STATED|Official course data|Category|$)", _clean_text(blk), re.IGNORECASE)
        grounds = grounds_m.group(1).strip() if grounds_m else ""

        quote_m = re.search(r"Rep stated verbatim\s*(.*?)(?=Official course data|Category|$)", _clean_text(blk), re.IGNORECASE)
        quote = quote_m.group(1).strip() if quote_m else ""

        incidents.append({
            "severity": sev,
            "category": category,
            "timestamp": timestamp,
            "violation_basis": grounds,
            "transcript_quote": quote,
        })
    return incidents


def _parse_panel_1_rubric(panel_html: str) -> dict[str, Any]:
    """Extract chapter scores, Behavioural Metrics, Missed opportunities, Top strength, Highest-leverage fix."""
    if not panel_html:
        return {
            "chapter_scores": [],
            "behavioural_metrics": [],
            "missed_opportunities": [],
            "top_strength": "",
            "highest_leverage_fix": "",
            "methodology_subtotal": None,
        }

    text = _clean_text(panel_html)

    # Methodology subtotal
    sub_m = re.search(r"Methodology\s+subtotal.*?(\d{1,2}(?:\.\d+)?)\s*pts", text, re.IGNORECASE)
    meth_sub = float(sub_m.group(1)) if sub_m else None

    # Chapter scores: patterns like "1. Opening ... 70%"
    chapters: list[dict[str, Any]] = []
    for m in re.finditer(r"(\d+\.\s*[A-Za-z][^|·]{2,60}?)\s+(?:good|weak|strong|average|poor|needs work|excellent)\s*·\s*(\d{1,3})%", text, re.IGNORECASE):
        chapters.append({"chapter": m.group(1).strip(), "score_pct": int(m.group(2))})

    # Behavioural Metrics / penalties
    behaviours: list[dict[str, Any]] = []
    beh_m = re.search(r"Behavioural\s+(?:penalties|metrics).*?(?=Top strength|Highest-leverage|$)", text, re.IGNORECASE)
    if beh_m:
        beh_txt = beh_m.group(0)
        for pm in re.finditer(r"([A-Za-z][A-Za-z '&/\-]{2,40}?)\s+(?:−|-)\s*(\d+(?:\.\d+)?)\s*pts?\s+([^·]{4,100})", beh_txt):
            behaviours.append({
                "metric": pm.group(1).strip(),
                "deduction": float(pm.group(2)),
                "note": pm.group(3).strip(),
            })

    # Missed opportunities
    missed: list[dict[str, Any]] = []
    for mm in re.finditer(r"Missed opportunity\s*·\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*(.{10,300}?)(?=The Bible says:|Try instead:|Missed opportunity|\d+\.\s+[A-Z]|$)", text, re.IGNORECASE):
        missed.append({
            "timestamp": mm.group(1),
            "note": mm.group(2).strip(),
        })

    # Top strength
    str_m = re.search(r"Top strength\s+(.{5,350}?)(?=Highest-leverage fix|Behavioural|$)", text, re.IGNORECASE)
    top_strength = str_m.group(1).strip() if str_m else ""

    # Highest-leverage fix
    fix_m = re.search(r"Highest-leverage fix\s+(.{5,350}?)(?=Top strength|Behavioural|$)", text, re.IGNORECASE)
    highest_fix = fix_m.group(1).strip() if fix_m else ""

    return {
        "chapter_scores": chapters,
        "behavioural_metrics": behaviours,
        "missed_opportunities": missed,
        "top_strength": top_strength,
        "highest_leverage_fix": highest_fix,
        "methodology_subtotal": meth_sub,
    }


def _parse_panel_2_intel(panel_html: str) -> dict[str, Any]:
    """Extract customer profile and 'Why' answers from #rt-panel-2."""
    if not panel_html:
        return {"customer_profile": {}, "why_answers": []}

    text = _clean_text(panel_html)
    profile: dict[str, str] = {}

    for label in ["Professional context", "Financial baseline", "Core motivation", "Objection handling", "Drop reason"]:
        m = re.search(
            rf"{re.escape(label)}\s+(.{{5,260}}?)(?=(?:Professional context|Financial baseline|Core motivation|Objection handling|Drop reason|Why |Sales psychology|Lost opportunity|$))",
            text,
            re.IGNORECASE,
        )
        if m:
            profile[label.lower().replace(" ", "_")] = m.group(1).strip()

    why_answers: list[str] = []
    for wm in re.finditer(r"\bWhy\s+[^:?]{3,80}[?:]\s*(.{5,220}?)(?=\bWhy\s+|$)", text, re.IGNORECASE):
        why_answers.append(wm.group(0).strip())

    return {
        "customer_profile": profile,
        "why_answers": why_answers[:6],
    }


def parse_vtt_utterances(vtt_text: str) -> list[dict[str, Any]]:
    """Parse WebVTT text into structured utterances with speaker, timestamp seconds, and word count."""
    if not vtt_text:
        return []
    text = html_mod.unescape(vtt_text)
    lines = text.splitlines()
    utterances: list[dict[str, Any]] = []
    ts_re = re.compile(r"(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?\s*-->\s*(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?")
    spk_re = re.compile(r"^\[?([A-Z_a-z ]+?)\]?\s*:\s*(.*)$")

    cur_start: Optional[int] = None
    cur_end: Optional[int] = None
    cur_ts_str = "00:00"
    cur_buf: list[str] = []

    def _flush():
        nonlocal cur_start, cur_end, cur_buf
        if cur_start is None or not cur_buf:
            cur_buf = []
            return
        joined = " ".join(cur_buf).strip()
        speaker = "UNKNOWN"
        body = joined
        sm = spk_re.match(joined)
        if sm:
            raw_s = sm.group(1).strip().upper()
            if "REP" in raw_s or "AGENT" in raw_s or "COUNSEL" in raw_s or "SALES" in raw_s:
                speaker = "SALES_REP"
            elif "CUST" in raw_s or "USER" in raw_s or "PROSPECT" in raw_s or "CALLER" in raw_s:
                speaker = "CUSTOMER"
            else:
                speaker = raw_s
            body = sm.group(2).strip()
        words = len(body.split())
        utterances.append({
            "start_sec": cur_start,
            "end_sec": cur_end if cur_end is not None else cur_start,
            "timestamp": cur_ts_str,
            "speaker": speaker,
            "text": body,
            "words": words,
        })
        cur_buf = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.upper().startswith("WEBVTT"):
            continue
        tm = ts_re.match(line)
        if tm:
            _flush()
            sh, smi, ss = int(tm.group(1)), int(tm.group(2)), int(tm.group(3))
            eh, emi, es = int(tm.group(4)), int(tm.group(5)), int(tm.group(6))
            cur_start = sh * 3600 + smi * 60 + ss
            cur_end = eh * 3600 + emi * 60 + es
            if sh > 0:
                cur_ts_str = f"{sh:02d}:{smi:02d}:{ss:02d}"
            else:
                cur_ts_str = f"{smi:02d}:{ss:02d}"
        else:
            cur_buf.append(line)
    _flush()
    return utterances


def compute_transcript_metrics(utterances: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically compute discovery talk ratio, longest rep stretch, and words in 15s after fee."""
    if not utterances:
        return {
            "total_words": 0,
            "rep_words": 0,
            "rep_talk_ratio_pct": None,
            "discovery_talk_ratio_pct": None,
            "longest_rep_stretch_sec": None,
            "words_in_15s_after_fee": None,
            "fee_timestamp": None,
            "fee_timestamp_sec": None,
            "duration_sec": 0,
        }

    total_words = sum(u["words"] for u in utterances)
    rep_words = sum(u["words"] for u in utterances if u["speaker"] == "SALES_REP")
    duration_sec = max((u["end_sec"] for u in utterances), default=0)

    # First mention of fee/price/lakh/thousand/installment/EMI
    fee_re = re.compile(r"\b(fee|fees|price|pricing|cost|lakh|lac|rupees|inr|emi|installment|instalment|investment|scholarship)\b", re.IGNORECASE)
    fee_u = next((u for u in utterances if u["speaker"] == "SALES_REP" and fee_re.search(u["text"])), None)
    fee_sec = fee_u["start_sec"] if fee_u else None
    fee_ts = fee_u["timestamp"] if fee_u else None

    # Discovery window: everything before fee mention (or first 40% of call if no fee)
    disc_cutoff = fee_sec if (fee_sec is not None and fee_sec >= 60) else int(duration_sec * 0.4)
    disc_utts = [u for u in utterances if u["start_sec"] <= disc_cutoff]
    disc_total = sum(u["words"] for u in disc_utts)
    disc_rep = sum(u["words"] for u in disc_utts if u["speaker"] == "SALES_REP")
    disc_ratio = round((disc_rep / disc_total) * 100, 1) if disc_total > 0 else None

    # Longest unbroken rep speaking stretch (in seconds)
    max_stretch = 0
    cur_stretch_start: Optional[int] = None
    cur_stretch_end = 0
    for u in utterances:
        if u["speaker"] == "SALES_REP":
            if cur_stretch_start is None:
                cur_stretch_start = u["start_sec"]
            cur_stretch_end = max(cur_stretch_end, u["end_sec"])
            max_stretch = max(max_stretch, cur_stretch_end - cur_stretch_start)
        else:
            cur_stretch_start = None

    # Words spoken by rep within 15 seconds after the fee line
    words_after_fee = None
    if fee_sec is not None:
        after_utts = [
            u for u in utterances
            if u["speaker"] == "SALES_REP" and fee_sec < u["start_sec"] <= fee_sec + 15
        ]
        words_after_fee = sum(u["words"] for u in after_utts)

    return {
        "total_words": total_words,
        "rep_words": rep_words,
        "rep_talk_ratio_pct": round((rep_words / total_words) * 100, 1) if total_words > 0 else None,
        "discovery_talk_ratio_pct": disc_ratio,
        "longest_rep_stretch_sec": max_stretch if max_stretch > 0 else None,
        "words_in_15s_after_fee": words_after_fee,
        "fee_timestamp": fee_ts,
        "fee_timestamp_sec": fee_sec,
        "duration_sec": duration_sec,
    }


def parse_html_report(html_content: str, *, redact_for_benchmark: bool = False) -> dict[str, Any]:
    """
    Parse only the required sections of a single Accredian QA HTML report.
    Never retains embedded audio bytes or base64 audio URIs.
    """
    cleaned_html = strip_base64_audio(html_content or "")
    header = _parse_header_section(cleaned_html)

    panel_0 = _extract_element_by_id(cleaned_html, "rt-panel-0")
    panel_1 = _extract_element_by_id(cleaned_html, "rt-panel-1")
    panel_2 = _extract_element_by_id(cleaned_html, "rt-panel-2")
    raw_vtt = _extract_element_by_id(cleaned_html, "ts-cleaned-data")
    transcript_vtt = html_mod.unescape(raw_vtt).strip() if raw_vtt else ""

    incidents = _parse_panel_0_incidents(panel_0)
    rubric = _parse_panel_1_rubric(panel_1)
    intel = _parse_panel_2_intel(panel_2)
    utterances = parse_vtt_utterances(transcript_vtt)
    tx_metrics = compute_transcript_metrics(utterances)

    # Prefer header score / talk ratio, fall back to panel 1 / transcript calculation
    methodology_score = header.get("methodology_score")
    if methodology_score is None:
        methodology_score = rubric.get("methodology_subtotal")
    talk_ratio = header.get("rep_talk_ratio_pct")
    if talk_ratio is None:
        talk_ratio = tx_metrics.get("rep_talk_ratio_pct")

    cust_name = header.get("customer_name") or ""
    if redact_for_benchmark:
        header["customer_name"] = ""
        header["executive_synthesis"] = redact_pii(header.get("executive_synthesis", ""), cust_name)
        transcript_vtt = redact_pii(transcript_vtt, cust_name)
        for inc in incidents:
            inc["violation_basis"] = redact_pii(inc.get("violation_basis", ""), cust_name)
            inc["transcript_quote"] = redact_pii(inc.get("transcript_quote", ""), cust_name)
        rubric["top_strength"] = redact_pii(rubric.get("top_strength", ""), cust_name)
        rubric["highest_leverage_fix"] = redact_pii(rubric.get("highest_leverage_fix", ""), cust_name)
        for mo in rubric.get("missed_opportunities", []):
            mo["note"] = redact_pii(mo.get("note", ""), cust_name)
        for u in utterances:
            u["text"] = redact_pii(u.get("text", ""), cust_name)

    return {
        "rep_name": header.get("rep_name") or "",
        "customer_name": "" if redact_for_benchmark else cust_name,
        "course_name": header.get("course_name") or "",
        "audio_filename": None if redact_for_benchmark else header.get("audio_filename"),
        "call_date": parse_call_date_from_filename(header.get("audio_filename")),
        "executive_synthesis": header.get("executive_synthesis") or "",
        "methodology_score": methodology_score,
        "methodology_pct": header.get("methodology_pct"),
        "compliance_score": header.get("compliance_score"),
        "compliance_pct": header.get("compliance_pct"),
        "trust_stage": header.get("trust_stage"),
        "rep_talk_ratio_pct": talk_ratio,
        "highest_severity": header.get("highest_severity") or "None",
        "incidents": incidents,
        "chapter_scores": rubric.get("chapter_scores") or [],
        "behavioural_metrics": rubric.get("behavioural_metrics") or [],
        "missed_opportunities": rubric.get("missed_opportunities") or [],
        "top_strength": rubric.get("top_strength") or "",
        "highest_leverage_fix": rubric.get("highest_leverage_fix") or "",
        "customer_profile": intel.get("customer_profile") or {},
        "why_answers": intel.get("why_answers") or [],
        "transcript_vtt": transcript_vtt,
        "transcript_metrics": tx_metrics,
    }
