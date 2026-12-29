"""
Routing and Audit Engine for Human-in-the-Loop (HITL) Call QA.

Decision rules:
  1. All L3 findings -> pending_review
  2. Any L2 finding with concerns (Medium or Low confidence) -> pending_review
  3. High-confidence L2 findings (0 concerns) -> auto_accepted
  4. L1 findings -> auto_accepted
  5. Random 5% audit of auto-accepted findings and passed checks (non-blocking)
"""

from __future__ import annotations

import logging
import random
from typing import Any, Optional

from src.verification import load_hitl_config

logger = logging.getLogger(__name__)


def route_finding(
    ai_severity: str,
    confidence: str,
    config: Optional[dict[str, Any]] = None,
) -> str:
    """
    Determine whether a finding requires human review or is auto-accepted.

    Returns:
        status: "pending_review" | "auto_accepted"
    """
    cfg = (config or load_hitl_config()).get("routing", {})
    require_severities = set(cfg.get("require_review_severities", ["L3"]))
    review_l2_concerns = bool(cfg.get("review_l2_with_concerns", True))
    auto_l1 = bool(cfg.get("auto_accept_l1", True))
    auto_high_l2 = bool(cfg.get("auto_accept_high_conf_l2", True))

    sev = str(ai_severity).upper()
    conf = str(confidence).capitalize()

    # Rule 1: Mandatory review for critical severities (L3)
    if sev in require_severities:
        return "pending_review"

    # Rule 2: L2 with concerns requires review
    if sev == "L2":
        if review_l2_concerns and conf in ("Medium", "Low"):
            return "pending_review"
        if auto_high_l2 and conf == "High":
            return "auto_accepted"
        return "pending_review"

    # Rule 3: L1 auto-accepted
    if sev == "L1" and auto_l1:
        return "auto_accepted"

    # Fallback safe: If None/Pass, auto_accepted; otherwise pending_review
    return "auto_accepted" if sev in ("NONE", "PASS", "L1") else "pending_review"


def apply_random_audit(
    findings: list[dict[str, Any]],
    passed_checks: Optional[list[dict[str, Any]]] = None,
    config: Optional[dict[str, Any]] = None,
    seed: Optional[int] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Randomly select 5% of auto-accepted findings and passed checklist rows
    for QA audit without blocking the report.
    """
    cfg = (config or load_hitl_config()).get("audit", {})
    rate_findings = float(cfg.get("sample_rate_auto_accepted", 0.05))
    rate_passed = float(cfg.get("sample_rate_passed_checks", 0.05))

    rng = random.Random(seed)

    # Sample auto-accepted findings
    for f in findings:
        if f.get("status") == "auto_accepted":
            if rng.random() < rate_findings:
                f["is_audit"] = True
                f["status"] = "audit_pending"

    # Sample passed checks
    audited_passed: list[dict[str, Any]] = []
    if passed_checks:
        for c in passed_checks:
            if rng.random() < rate_passed:
                c_copy = dict(c)
                c_copy["is_audit"] = True
                c_copy["status"] = "audit_pending"
                audited_passed.append(c_copy)

    return findings, audited_passed


def determine_report_status(findings: list[dict[str, Any]]) -> str:
    """
    Determine whether the overall report is PROVISIONAL or FINAL.

    PROVISIONAL: at least one finding has status == 'pending_review'
    FINAL: all findings are auto_accepted, confirmed, overridden, dismissed, or audit_pending
    """
    for f in findings:
        if f.get("status") == "pending_review":
            return "PROVISIONAL"
    return "FINAL"
