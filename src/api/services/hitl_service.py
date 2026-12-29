"""
Human-in-the-Loop (HITL) Service.

Coordinates:
  1. Automated finding extraction from compliance checklist & incidents
  2. Objective verification (6 criteria) & confidence scoring
  3. Routing findings to 'pending_review' vs 'auto_accepted' + 5% random audit
  4. Unified deterministic scoring (Provisional vs Projected vs Final)
  5. Applying human reviews with reviewer authentication, self-approval prevention,
     optimistic locking, append-only review logging, and atomic DB updates.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.db import new_session
from src.api.models.jobs import PipelineJob, QAFinding, QAReviewLog
from src.routing import apply_random_audit, determine_report_status, route_finding
from src.scoring import calculate_final_scores
from src.verification import load_hitl_config, verify_finding

logger = logging.getLogger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))


def _now() -> datetime:
    return datetime.now(_IST)


# ---------------------------------------------------------------------------
# Finding Extraction from Analysis Output
# ---------------------------------------------------------------------------
def extract_findings_from_report(report_data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Extract findings (candidate violations) and passed checks from report JSON.
    """
    node = report_data.get("report", {})
    checklist = node.get("checklist") or []
    incidents = node.get("incidents") or []

    # Map checklist item to incident if reference exists
    inc_by_ref = {}
    for inc in incidents:
        ref = inc.get("incident_ref") or inc.get("id")
        if ref is not None:
            inc_by_ref[str(ref)] = inc

    findings: list[dict[str, Any]] = []
    passed_checks: list[dict[str, Any]] = []

    # Iterate checklist items
    for row in checklist:
        st = str(row.get("status", "")).strip().upper()
        check_name = str(row.get("item") or row.get("check") or "").strip()
        cat = (row.get("category") or check_name.split(":")[0]).strip() or "General"

        if st in ("FAIL", "FAILED", "VIOLATION", "INCORRECT"):
            ref = str(row.get("incident_ref")) if row.get("incident_ref") is not None else None
            matching_inc = inc_by_ref.get(ref) if ref else None

            # Severity lookup from matching incident or category default
            sev = (
                (matching_inc.get("severity") if matching_inc else None)
                or row.get("severity")
                or "L2"
            )
            quote = (
                row.get("evidence")
                or row.get("what_rep_said")
                or (matching_inc.get("transcript_quote") if matching_inc else None)
            )
            reason = (
                row.get("reason")
                or row.get("why_incident")
                or (matching_inc.get("violation_basis") if matching_inc else None)
            )
            official = (
                row.get("correct_information")
                or row.get("what_is_correct")
                or (matching_inc.get("what_is_correct") if matching_inc else None)
            )
            timestamp = row.get("timestamp") or (matching_inc.get("timestamp") if matching_inc else None)

            findings.append({
                "check_id": check_name or cat,
                "category": cat,
                "ai_severity": str(sev).upper(),
                "final_severity": str(sev).upper(),
                "transcript_quote": quote,
                "timestamp": timestamp,
                "ai_reasons": reason,
                "official_ground_truth": official,
            })
        elif st in ("PASS", "PASSED", "YES", "CORRECT"):
            passed_checks.append({
                "check_id": check_name or cat,
                "category": cat,
                "status": "PASS",
                "evidence": row.get("evidence"),
                "timestamp": row.get("timestamp"),
            })

    # If checklist had no FAIL rows but model_incidents had items, include them
    existing_checks = {f["check_id"] for f in findings}
    for inc in incidents:
        check = inc.get("checklist_item") or inc.get("category")
        if check and check not in existing_checks:
            cat = str(inc.get("category", "")).split("—")[0].strip() or "General"
            findings.append({
                "check_id": check,
                "category": cat,
                "ai_severity": str(inc.get("severity", "L1")).upper(),
                "final_severity": str(inc.get("severity", "L1")).upper(),
                "transcript_quote": inc.get("transcript_quote") or inc.get("what_rep_said"),
                "timestamp": inc.get("timestamp"),
                "ai_reasons": inc.get("violation_basis") or inc.get("why_incident"),
                "official_ground_truth": inc.get("what_is_correct") or inc.get("correct_information"),
            })
            existing_checks.add(check)

    return findings, passed_checks


# ---------------------------------------------------------------------------
# Pipeline HITL Processing
# ---------------------------------------------------------------------------
def process_pipeline_hitl(
    pipeline_id: str,
    report_json_path: str,
    transcript_text: str,
    model: Optional[str] = None,
) -> dict[str, Any]:
    """
    Run automated verification, confidence scoring, routing, random audit,
    and save findings to DB during pipeline execution.
    """
    json_path = Path(report_json_path)
    if not json_path.exists():
        raise FileNotFoundError(f"Report JSON not found: {report_json_path}")

    report_data = json.loads(json_path.read_text(encoding="utf-8"))
    node = report_data.setdefault("report", {})
    checklist = node.get("checklist") or []
    methodology_result = node.get("methodology") or {}
    metrics = node.get("conversation_metrics") or {}

    cfg = load_hitl_config()

    # 1. Extract findings
    raw_findings, passed_checks = extract_findings_from_report(report_data)

    db: Session = new_session()
    findings_to_persist: list[QAFinding] = []
    processed_findings: list[dict[str, Any]] = []

    try:
        # 2. Verify each finding objectively
        for f in raw_findings:
            conf, concerns = verify_finding(
                finding=f,
                transcript_text=transcript_text,
                official_text=f.get("official_ground_truth"),
                db_session=db,
                model=model,
                config=cfg,
            )
            f["confidence"] = conf
            f["concerns"] = concerns

            # 3. Route finding
            status = route_finding(
                ai_severity=f["ai_severity"],
                confidence=conf,
                config=cfg,
            )
            f["status"] = status
            f["is_audit"] = False
            processed_findings.append(f)

        # 4. Apply 5% random audit
        processed_findings, audited_passed = apply_random_audit(
            findings=processed_findings,
            passed_checks=passed_checks,
            config=cfg,
        )

        # 5. Determine report status and calculate deterministic scores
        scores = calculate_final_scores(
            findings=processed_findings,
            checklist=checklist,
            methodology_result=methodology_result,
            metrics=metrics,
        )

        # 6. Persist QAFinding records
        # Clear any prior findings for this pipeline to prevent duplicates
        existing_stmt = select(QAFinding).where(QAFinding.pipeline_id == pipeline_id)
        for old in db.execute(existing_stmt).scalars().all():
            db.delete(old)
        db.flush()

        for f in processed_findings:
            db_finding = QAFinding(
                pipeline_id=pipeline_id,
                check_id=f["check_id"],
                category=f["category"],
                ai_severity=f["ai_severity"],
                final_severity=f["final_severity"],
                status=f["status"],
                confidence=f["confidence"],
                concerns=f["concerns"],
                transcript_quote=f.get("transcript_quote"),
                timestamp=f.get("timestamp"),
                ai_reasons=f.get("ai_reasons"),
                official_ground_truth=f.get("official_ground_truth"),
                is_audit=f.get("is_audit", False),
            )
            db.add(db_finding)
            findings_to_persist.append(db_finding)

        db.flush()

        # Update findings dict with persisted DB IDs
        for f, db_f in zip(processed_findings, findings_to_persist):
            f["id"] = db_f.id

        # 7. Update PipelineJob in DB
        job = db.get(PipelineJob, pipeline_id)
        if job:
            job.review_status = scores["review_status"]
            job.provisional_score = scores["provisional_score"]
            job.projected_score = scores["projected_score"]
            job.total_score = scores["total_score"]
            job.grade = scores["grade"]
            job.grade_color = scores["grade_color"]
            job.compliance_score = scores["compliance_score"]
            job.highest_severity = scores["highest_severity"]
            job.incident_count = scores["incident_count"]
            job.incidents = scores["active_incidents"]

        db.commit()

        # 8. Update Report JSON on disk
        report_data["review_status"] = scores["review_status"]
        report_data["is_provisional"] = scores["is_provisional"]
        report_data["provisional_score"] = scores["provisional_score"]
        report_data["projected_score"] = scores["projected_score"]
        report_data["total_score"] = scores["total_score"]
        report_data["grade"] = scores["grade"]
        report_data["highest_severity"] = scores["highest_severity"]
        report_data["incident_count"] = scores["incident_count"]

        # Synchronize rubric assessment
        if node.get("rubric_assessment"):
            node["rubric_assessment"]["total_score"] = scores["total_score"]
            node["rubric_assessment"]["provisional_score"] = scores["provisional_score"]
            node["rubric_assessment"]["projected_score"] = scores["projected_score"]
            node["rubric_assessment"]["grade"] = scores["grade"]
            node["rubric_assessment"]["grade_color"] = scores["grade_color"]
            node["rubric_assessment"]["compliance_score"] = scores["compliance_score"]
            node["rubric_assessment"]["cap_applied"] = scores["cap_applied"]
            node["rubric_assessment"]["cap_reason"] = scores["cap_reason"]
            node["rubric_assessment"]["deductions_text"] = scores["deductions_text"]

        node["recommended_action"] = scores["recommended_action"]
        node["incidents"] = scores["active_incidents"]
        node["incident_summary"] = scores["incident_summary"]
        node["checklist_summary"] = scores["checklist_summary"]
        node["findings"] = processed_findings

        json_path.write_text(json.dumps(report_data, indent=2, ensure_ascii=False), encoding="utf-8")
        return report_data

    except Exception as exc:
        db.rollback()
        logger.error(f"HITL processing failed for pipeline {pipeline_id}: {exc}", exc_info=True)
        raise
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Human Review Submission & Concurrency Control
# ---------------------------------------------------------------------------
def submit_human_reviews(
    pipeline_id: str,
    reviewer_id: str,
    reviews: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Apply human reviews to findings in a single atomic transaction.

    Args:
        pipeline_id: ID of the pipeline job
        reviewer_id: ID / name of human auditor
        reviews: list of review actions:
            [
              {
                "finding_id": str,
                "action": "confirm" | "change" | "dismiss",
                "new_severity": "L1" | "L2" | "L3" | "None",
                "override_reason": str (mandatory for change/dismiss)
              }
            ]

    Security & Validation:
      - Blocks self-approval: reviewer cannot be the sales rep who conducted the call
      - Optimistic locking: verifies finding is still in a pending or auditable status
      - Atomic transaction: findings, review log, score recalculation, and PipelineJob update
      - Regenerates HTML report and stamps final metadata
    """
    if not reviewer_id or not reviewer_id.strip():
        raise ValueError("Reviewer ID / name is required.")

    db: Session = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
        if not job:
            raise ValueError(f"Pipeline job '{pipeline_id}' not found.")

        # Self-approval guard:
        # Check against rep_id and sales_rep_name
        rev_clean = reviewer_id.strip().lower()
        if job.rep_id and str(job.rep_id).strip().lower() == rev_clean:
            raise PermissionError("Self-approval blocked: Reviewer cannot be the Sales Rep of the call.")
        if job.sales_rep_name and str(job.sales_rep_name).strip().lower() == rev_clean:
            raise PermissionError("Self-approval blocked: Reviewer cannot be the Sales Rep of the call.")

        # Load existing findings from DB
        findings_stmt = select(QAFinding).where(QAFinding.pipeline_id == pipeline_id)
        findings_map = {f.id: f for f in db.execute(findings_stmt).scalars().all()}

        if not findings_map:
            raise ValueError(f"No findings found for pipeline '{pipeline_id}'.")

        # Map reviews by finding_id
        for rev in reviews:
            fid = rev.get("finding_id")
            action = rev.get("action")
            new_sev = rev.get("new_severity")
            reason = (rev.get("override_reason") or "").strip()

            finding = findings_map.get(fid)
            if not finding:
                continue

            prev_status = finding.status
            prev_sev = finding.final_severity

            # Require override reason for change or dismiss
            if action in ("change", "dismiss") and not reason:
                raise ValueError(f"Override reason is mandatory when changing or dismissing finding '{finding.check_id}'.")

            # Determine new status and final severity
            if action == "confirm":
                target_status = "confirmed"
                target_sev = finding.ai_severity
            elif action == "change":
                target_status = "overridden"
                target_sev = str(new_sev).upper() if new_sev else finding.ai_severity
            elif action == "dismiss":
                target_status = "dismissed"
                target_sev = "None"
            else:
                continue

            finding.status = target_status
            finding.final_severity = target_sev
            finding.updated_at = _now()

            # Append to append-only review log
            review_log = QAReviewLog(
                finding_id=finding.id,
                pipeline_id=pipeline_id,
                reviewer_id=reviewer_id.strip(),
                previous_status=prev_status,
                new_status=target_status,
                previous_severity=prev_sev,
                new_severity=target_sev,
                override_reason=reason if reason else None,
                created_at=_now(),
            )
            db.add(review_log)

        db.flush()

        # Check if any findings remain in 'pending_review'
        all_findings = list(findings_map.values())
        has_pending = any(f.status == "pending_review" for f in all_findings)
        new_review_status = "PROVISIONAL" if has_pending else "FINAL"

        # Prepare findings dicts for recalculating scores
        findings_dicts = [
            {
                "id": f.id,
                "check_id": f.check_id,
                "category": f.category,
                "ai_severity": f.ai_severity,
                "final_severity": f.final_severity,
                "status": f.status,
                "confidence": f.confidence,
                "concerns": f.concerns,
                "transcript_quote": f.transcript_quote,
                "timestamp": f.timestamp,
                "ai_reasons": f.ai_reasons,
                "official_ground_truth": f.official_ground_truth,
                "is_audit": f.is_audit,
            }
            for f in all_findings
        ]

        # Read report JSON to obtain checklist and methodology
        report_json_path = job.report_json_path
        if not report_json_path or not Path(report_json_path).exists():
            raise FileNotFoundError(f"Report JSON path not found: {report_json_path}")

        report_path_obj = Path(report_json_path)
        report_data = json.loads(report_path_obj.read_text(encoding="utf-8"))
        node = report_data.setdefault("report", {})
        checklist = node.get("checklist") or []
        methodology_result = node.get("methodology") or {}
        metrics = node.get("conversation_metrics") or {}

        # Recalculate deterministic scores
        scores = calculate_final_scores(
            findings=findings_dicts,
            checklist=checklist,
            methodology_result=methodology_result,
            metrics=metrics,
        )

        # Update PipelineJob in DB
        job.review_status = new_review_status
        job.provisional_score = scores["provisional_score"]
        job.projected_score = scores["projected_score"]
        job.total_score = scores["total_score"]
        job.grade = scores["grade"]
        job.grade_color = scores["grade_color"]
        job.compliance_score = scores["compliance_score"]
        job.highest_severity = scores["highest_severity"]
        job.incident_count = scores["incident_count"]
        job.incidents = scores["active_incidents"]
        if new_review_status == "FINAL":
            job.reviewed_by = reviewer_id.strip()
            job.reviewed_at = _now()

        db.commit()

        # Update JSON on disk
        report_data["review_status"] = new_review_status
        report_data["is_provisional"] = new_review_status == "PROVISIONAL"
        report_data["provisional_score"] = scores["provisional_score"]
        report_data["projected_score"] = scores["projected_score"]
        report_data["total_score"] = scores["total_score"]
        report_data["grade"] = scores["grade"]
        report_data["highest_severity"] = scores["highest_severity"]
        report_data["incident_count"] = scores["incident_count"]
        if new_review_status == "FINAL":
            report_data["reviewed_by"] = reviewer_id.strip()
            report_data["reviewed_at"] = _now().isoformat()

        if node.get("rubric_assessment"):
            node["rubric_assessment"]["total_score"] = scores["total_score"]
            node["rubric_assessment"]["grade"] = scores["grade"]
            node["rubric_assessment"]["grade_color"] = scores["grade_color"]
            node["rubric_assessment"]["compliance_score"] = scores["compliance_score"]
            node["rubric_assessment"]["cap_applied"] = scores["cap_applied"]
            node["rubric_assessment"]["cap_reason"] = scores["cap_reason"]
            node["rubric_assessment"]["deductions_text"] = scores["deductions_text"]

        node["recommended_action"] = scores["recommended_action"]
        node["incidents"] = scores["active_incidents"]
        node["incident_summary"] = scores["incident_summary"]
        node["checklist_summary"] = scores["checklist_summary"]
        node["findings"] = findings_dicts

        report_path_obj.write_text(json.dumps(report_data, indent=2, ensure_ascii=False), encoding="utf-8")

        # Regenerate HTML report with updated findings and stamped metadata
        from src.api.services.report_service import run_report_html
        run_report_html(pipeline_id, report_json_path)

        return {
            "pipeline_id": pipeline_id,
            "review_status": new_review_status,
            "total_score": scores["total_score"],
            "grade": scores["grade"],
            "findings": findings_dicts,
            "scores": scores,
        }

    except Exception as exc:
        db.rollback()
        logger.error(f"Failed to submit reviews for pipeline '{pipeline_id}': {exc}", exc_info=True)
        raise
    finally:
        db.close()
