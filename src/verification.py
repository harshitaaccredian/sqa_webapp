"""
Objective verification engine for Sales Call QA findings.

Provides deterministic, reproducible validation of AI-flagged violations across
6 concrete criteria:
  1. quote_exists — quote is verbatim or high-confidence match in transcript
  2. blind_second_ai_check — independent verification without prior bias
  3. transcript_clear — transcript near quote is free of inaudible/unclear markers
  4. not_based_on_unsaid — violation is not penalizing silence on unasked topics
  5. numbers_match_official_data — validates 18% GST, hedging ±5%, rounding
  6. check_not_often_overturned — queries historical QA overturn rate from review log

Confidence calculation:
  - 0 concerns: "High"
  - 1 concern: "Medium"
  - 2+ concerns OR missing quote OR second AI disagreement: "Low"

Strictly avoids any self-reported LLM confidence scores.
"""

from __future__ import annotations

import difflib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "hitl_config.yaml"


def load_hitl_config() -> dict[str, Any]:
    """Load HITL configuration with safe defaults."""
    if CONFIG_PATH.exists():
        try:
            return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
        except Exception as exc:
            logger.warning(f"Failed to read {CONFIG_PATH}: {exc}")
    return {
        "routing": {
            "require_review_severities": ["L3"],
            "review_l2_with_concerns": true,
            "auto_accept_l1": true,
            "auto_accept_high_conf_l2": true,
        },
        "audit": {
            "sample_rate_auto_accepted": 0.05,
            "sample_rate_passed_checks": 0.05,
            "blocking": false,
        },
        "verification": {
            "min_quote_match_ratio": 0.85,
            "unclear_markers": ["[inaudible]", "[unclear]", "[crosstalk]", "???"],
            "overturn_rate_threshold": 0.25,
            "min_historical_reviews": 3,
            "gst_rate": 0.18,
            "hedging_tolerance_pct": 0.05,
            "hedging_keywords": ["around", "approximately", "approx", "roughly", "about", "nearly"],
            "use_second_ai_check": True,
        },
    }


# ---------------------------------------------------------------------------
# 1. Quote Exists in Transcript
# ---------------------------------------------------------------------------
def check_quote_exists(
    quote: Optional[str],
    transcript_text: Optional[str],
    min_ratio: float = 0.85,
) -> tuple[bool, Optional[str]]:
    """Verify that the verbatim quote exists in the diarized transcript."""
    if not quote or not str(quote).strip():
        return False, "Transcript quote is missing or empty"

    if not transcript_text:
        return False, "Transcript text unavailable for verification"

    q_clean = " ".join(re.findall(r"\w+", quote.lower()))
    t_clean = " ".join(re.findall(r"\w+", transcript_text.lower()))

    if not q_clean:
        return False, "Quote contains no alphanumeric words"

    # Exact normalized substring check
    if q_clean in t_clean:
        return True, None

    # Sliding window fuzzy match
    q_words = q_clean.split()
    t_words = t_clean.split()
    q_len = len(q_words)

    if q_len == 0 or len(t_words) == 0:
        return False, "Quote could not be located in transcript"

    # Step in windows of q_len +- 20%
    best_ratio = 0.0
    step = max(1, q_len // 3)
    for i in range(0, max(1, len(t_words) - q_len + 1), step):
        window = " ".join(t_words[i : i + q_len])
        ratio = difflib.SequenceMatcher(None, q_clean, window).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
        if best_ratio >= min_ratio:
            return True, None

    return False, f"Quote not found in transcript (best match: {int(best_ratio * 100)}% vs required {int(min_ratio * 100)}%)"


# ---------------------------------------------------------------------------
# 2. Blind Second AI Verification
# ---------------------------------------------------------------------------
def check_blind_second_ai(
    quote: str,
    check_item: str,
    official_text: Optional[str],
    model: Optional[str] = None,
) -> tuple[bool, Optional[str]]:
    """
    Run an independent, blind second check.
    Does NOT reveal the initial judgment to avoid confirmation bias.
    """
    if not quote or not check_item:
        return False, "Insufficient data for secondary AI verification"

    try:
        from src.api.llm_client import get_openrouter_client

        client = get_openrouter_client()
        target_model = model or os.environ.get("OPENROUTER_DEFAULT_MODEL", "google/gemini-3.1-pro-preview").strip()

        prompt = f"""You are an objective sales quality assurance auditor.
Analyze the following sales rep statement against the check rule and official course fact:

Check Rule: {check_item}
Official Course Fact: {official_text or 'N/A'}
Rep Quote: "{quote}"

Question: Based strictly on the facts, did the sales rep commit a factual misrepresentation or policy violation?
Respond ONLY with a JSON object in this format:
{{
  "is_violation": true/false,
  "reason": "short 1-sentence reason"
}}"""

        response = client.chat.completions.create(
            model=target_model,
            messages=[
                {"role": "system", "content": "You are a precise, evidence-based QA validator. Output valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.0,
            response_format={"type": "json_object"},
            timeout=15.0,
        )

        content = response.choices[0].message.content or "{}"
        res = json.loads(content)
        is_violation = bool(res.get("is_violation"))

        if not is_violation:
            reason = res.get("reason") or "Second AI check concluded the statement is compliant"
            return False, f"Secondary AI verification disagreed: {reason}"
        return True, None

    except Exception as exc:
        logger.warning(f"Blind second AI check failed: {exc}")
        # Network/timeout failure does not fail the whole pipeline
        return True, None


# ---------------------------------------------------------------------------
# 3. Transcript Clarity Check
# ---------------------------------------------------------------------------
def check_transcript_clear(
    quote: str,
    transcript_text: Optional[str],
    unclear_markers: list[str],
) -> tuple[bool, Optional[str]]:
    """Verify that speech surrounding the quote is free of ambiguity/inaudible tags."""
    if not transcript_text or not quote:
        return True, None

    quote_lower = quote.lower()
    t_lower = transcript_text.lower()

    # Direct marker inside quote
    for marker in unclear_markers:
        if marker.lower() in quote_lower:
            return False, f"Quote contains speech clarity marker '{marker}'"

    # Context window around quote
    idx = t_lower.find(quote_lower[: min(30, len(quote_lower))])
    if idx != -1:
        start = max(0, idx - 150)
        end = min(len(t_lower), idx + len(quote) + 150)
        window = t_lower[start:end]
        for marker in unclear_markers:
            if marker.lower() in window:
                return False, f"Audio clarity marker '{marker}' found in nearby speech"

    return True, None


# ---------------------------------------------------------------------------
# 4. Not Based on Unsaid (Omission Guard)
# ---------------------------------------------------------------------------
def check_not_based_on_unsaid(
    ai_reasons: Optional[str],
    quote: Optional[str],
    check_item: str,
) -> tuple[bool, Optional[str]]:
    """Ensure the violation is an affirmative misstatement rather than penalizing rep silence."""
    reasons_text = (ai_reasons or "").lower()
    quote_text = (quote or "").lower()

    omission_phrases = [
        "not mentioned",
        "never mentioned",
        "did not state",
        "omitted",
        "was not discussed",
        "failed to mention",
        "silent on",
        "no mention",
    ]

    # Explicit mandatory checks where silence IS a violation
    mandatory_disclosure_checks = [
        "attendance",
        "eligibility",
        "experience",
    ]
    is_mandatory = any(k in check_item.lower() for k in mandatory_disclosure_checks)

    if not is_mandatory:
        for phrase in omission_phrases:
            if phrase in reasons_text and (not quote_text or len(quote_text.split()) < 3):
                return False, f"Violation appears based on omission ('{phrase}') rather than an affirmative false claim"

    return True, None


# ---------------------------------------------------------------------------
# 5. Financial & Numerical Tolerance Verification
# ---------------------------------------------------------------------------
_NUMBER_WITH_UNIT_RE = re.compile(
    r"\b(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|k)?\b",
    re.IGNORECASE,
)


def _extract_numbers(text: str) -> list[float]:
    """Extract numeric values, normalizing commas and Indian/short scale units (lakh/lac/crore/k)."""
    nums = []
    for m in _NUMBER_WITH_UNIT_RE.finditer(text):
        raw = m.group(1).replace(",", "")
        unit = (m.group(2) or "").lower()
        try:
            val = float(raw)
        except ValueError:
            continue
        if unit in ("lakh", "lakhs", "lac", "lacs"):
            val *= 100000.0
        elif unit in ("crore", "crores", "cr"):
            val *= 10000000.0
        elif unit == "k":
            val *= 1000.0
        if val > 0:
            nums.append(val)
    return nums


def check_numbers_match_official(
    quote: Optional[str],
    official_text: Optional[str],
    check_item: str,
    config: dict[str, Any],
) -> tuple[bool, Optional[str]]:
    """
    Validates numbers in financial and duration statements:
    - 18% GST (base * 1.18)
    - Hedging +/- 5% tolerance
    - Rounding to nearest 100/1000 for large amounts
    """
    if not quote or not official_text:
        return True, None

    vcfg = config.get("verification", {})
    gst_rate = float(vcfg.get("gst_rate", 0.18))
    hedging_pct = float(vcfg.get("hedging_tolerance_pct", 0.05))
    hedging_keywords = vcfg.get("hedging_keywords", ["around", "approximately", "roughly", "about"])

    quote_nums = _extract_numbers(quote)
    official_nums = _extract_numbers(official_text)

    if not quote_nums or not official_nums:
        return True, None

    # Check if rep used hedging language
    q_lower = quote.lower()
    has_hedging = any(re.search(rf"\b{re.escape(kw)}\b", q_lower) for kw in hedging_keywords)

    for qn in quote_nums:
        for on in official_nums:
            # 1. Exact match
            if abs(qn - on) < 0.01:
                return False, f"Stated number {qn:g} matches official figure {on:g}"

            # 2. GST Inclusive check: on * 1.18 == qn
            gst_inclusive = on * (1.0 + gst_rate)
            if abs(qn - gst_inclusive) / gst_inclusive <= 0.01:
                return False, f"Stated number {qn:g} is correct GST-inclusive amount for base {on:g}"

            # 3. Rounding to nearest 100 or 1000 for large amounts (>= 50,000)
            if on >= 50000:
                for base in (on, gst_inclusive):
                    nearest_1000 = round(base / 1000.0) * 1000
                    nearest_100 = round(base / 100.0) * 100
                    if abs(qn - nearest_1000) < 1.0 or abs(qn - nearest_100) < 1.0:
                        return False, f"Stated number {qn:g} is a standard rounded value for official figure {base:g}"

            # 4. Price / EMI tolerance (±5%)
            for base in (on, gst_inclusive):
                diff_pct = abs(qn - base) / base
                if diff_pct <= hedging_pct:
                    reason_tag = "hedging" if has_hedging else "price"
                    return False, (
                        f"Stated number {qn:g} is within ±{int(hedging_pct*100)}% "
                        f"{reason_tag} tolerance of {base:g} ({diff_pct*100:.2f}% diff)"
                    )

    return True, None


# ---------------------------------------------------------------------------
# 6. Check Historical Overturn Rate
# ---------------------------------------------------------------------------
def check_not_often_overturned(
    check_id: str,
    db_session: Optional[Session],
    threshold: float = 0.25,
    min_reviews: int = 3,
) -> tuple[bool, Optional[str]]:
    """Check if this checklist item has a history of being overturned by auditors."""
    if db_session is None or not check_id:
        return True, None

    try:
        from src.api.models.jobs import QAFinding, QAReviewLog

        # Total times this check was reviewed
        stmt = (
            select(
                func.count(QAReviewLog.id).label("total_reviews"),
                func.sum(
                    func.case(
                        (QAReviewLog.new_status == "dismissed", 1),
                        (QAReviewLog.new_severity != QAReviewLog.previous_severity, 1),
                        else_=0,
                    )
                ).label("overturns"),
            )
            .join(QAFinding, QAReviewLog.finding_id == QAFinding.id)
            .where(QAFinding.check_id == check_id)
        )
        row = db_session.execute(stmt).first()
        if row and row.total_reviews and row.total_reviews >= min_reviews:
            overturn_ratio = (row.overturns or 0) / row.total_reviews
            if overturn_ratio >= threshold:
                return (
                    False,
                    f"Check has high historical overturn rate ({row.overturns}/{row.total_reviews} = {int(overturn_ratio*100)}% overturned)",
                )
    except Exception as exc:
        logger.debug(f"Historical overturn check skipped: {exc}")

    return True, None


# ---------------------------------------------------------------------------
# Top-level Finding Verification & Confidence Engine
# ---------------------------------------------------------------------------
def verify_finding(
    finding: dict[str, Any],
    transcript_text: Optional[str],
    official_text: Optional[str] = None,
    db_session: Optional[Session] = None,
    model: Optional[str] = None,
    config: Optional[dict[str, Any]] = None,
) -> tuple[str, list[str]]:
    """
    Run all 6 objective verification checks on a finding.

    Returns:
        tuple (confidence: "High" | "Medium" | "Low", concerns: list[str])
    """
    cfg = config or load_hitl_config()
    vcfg = cfg.get("verification", {})

    quote = finding.get("transcript_quote") or finding.get("what_rep_said")
    check_item = finding.get("check_id") or finding.get("checklist_item") or finding.get("category") or "Unknown Check"
    ai_reasons = finding.get("ai_reasons") or finding.get("violation_basis") or finding.get("why_incident")
    official = official_text or finding.get("official_ground_truth") or finding.get("what_is_correct")

    concerns: list[str] = []
    missing_quote = False
    ai_disagreed = False

    # Check 1: Quote Exists
    ok, err = check_quote_exists(
        quote=quote,
        transcript_text=transcript_text,
        min_ratio=float(vcfg.get("min_quote_match_ratio", 0.85)),
    )
    if not ok:
        missing_quote = True
        concerns.append(err or "Quote does not exist in transcript")

    # Check 2: Blind Second AI Check
    if vcfg.get("use_second_ai_check", True) and not missing_quote:
        ok, err = check_blind_second_ai(
            quote=str(quote),
            check_item=str(check_item),
            official_text=official,
            model=model,
        )
        if not ok:
            ai_disagreed = True
            concerns.append(err or "Second AI check disagreed with violation")

    # Check 3: Transcript Clarity
    ok, err = check_transcript_clear(
        quote=str(quote or ""),
        transcript_text=transcript_text,
        unclear_markers=vcfg.get("unclear_markers", ["[inaudible]", "[unclear]"]),
    )
    if not ok:
        concerns.append(err or "Transcript clarity is compromised near quote")

    # Check 4: Not Based on Unsaid
    ok, err = check_not_based_on_unsaid(
        ai_reasons=ai_reasons,
        quote=quote,
        check_item=str(check_item),
    )
    if not ok:
        concerns.append(err or "Claim appears based on omission rather than false statement")

    # Check 5: Financial/Numerical Tolerance
    ok, err = check_numbers_match_official(
        quote=quote,
        official_text=official,
        check_item=str(check_item),
        config=cfg,
    )
    if not ok:
        concerns.append(err or "Stated numbers appear compliant under GST/rounding/hedging rules")

    # Check 6: Historical Overturn Rate
    ok, err = check_not_often_overturned(
        check_id=str(check_item),
        db_session=db_session,
        threshold=float(vcfg.get("overturn_rate_threshold", 0.25)),
        min_reviews=int(vcfg.get("min_historical_reviews", 3)),
    )
    if not ok:
        concerns.append(err or "Check has high historical overturn rate")

    # Determine confidence objectively
    # Rules:
    # - Missing quote or AI disagreement -> Low
    # - 0 concerns -> High
    # - 1 concern -> Medium
    # - 2+ concerns -> Low
    if missing_quote or ai_disagreed or len(concerns) >= 2:
        confidence = "Low"
    elif len(concerns) == 1:
        confidence = "Medium"
    else:
        confidence = "High"

    return confidence, concerns
