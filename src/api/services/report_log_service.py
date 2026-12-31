"""
Service layer for the standalone `report_logs` archive table.

Provides:
  - Upserting report log metadata + HTML Report, Cleaned VTT, Initial STT, and audio bytes
  - Fast metadata-only listing with deferred blob columns + boolean availability flags
  - On-demand single-column artifact retrieval for 1-click downloads and cloud replay
"""

from __future__ import annotations

import logging
import mimetypes
import os
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import case, desc, or_, select

from src.api.db import new_session
from src.api.models.report_logs import ReportLog

logger = logging.getLogger(__name__)

# Maximum audio size persisted in DB / embedded directly in HTML reports (60 MB)
MAX_AUDIO_ARCHIVE_BYTES = 60 * 1024 * 1024

_AUDIO_MIME_MAP = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
}


def guess_audio_mime(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in _AUDIO_MIME_MAP:
        return _AUDIO_MIME_MAP[ext]
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "audio/mpeg"


def read_audio_file_if_within_limit(
    audio_path: Optional[str],
    max_bytes: int = MAX_AUDIO_ARCHIVE_BYTES,
) -> tuple[Optional[bytes], Optional[str], Optional[str]]:
    """
    Read audio bytes from disk if the file exists and is <= max_bytes.

    Returns:
        (audio_bytes, filename, mime_type) or (None, None, None)
    """
    if not audio_path:
        return None, None, None
    p = Path(audio_path)
    if not p.exists() or not p.is_file():
        return None, None, None
    if p.suffix.lower() not in _AUDIO_MIME_MAP:
        return None, None, None
    try:
        size = p.stat().st_size
        if size <= 0 or size > max_bytes:
            logger.info(
                f"Skipping audio persistence for '{p.name}' (size={size} bytes, limit={max_bytes})."
            )
            return None, None, None
        return p.read_bytes(), p.name, guess_audio_mime(p.name)
    except Exception as exc:
        logger.warning(f"Failed reading audio file '{audio_path}': {exc}")
        return None, None, None


def save_report_log(
    *,
    pipeline_id: Optional[str],
    report_data: dict[str, Any],
    report_html_content: str,
    html_filename: Optional[str] = None,
    cleaned_vtt_content: Optional[str] = None,
    cleaned_vtt_filename: Optional[str] = None,
    initial_stt_content: Optional[str] = None,
    initial_stt_filename: Optional[str] = None,
    audio_bytes: Optional[bytes] = None,
    audio_filename: Optional[str] = None,
    audio_mime_type: Optional[str] = None,
    domain: Optional[str] = None,
    rep_id: Optional[str] = None,
) -> Optional[str]:
    """
    Create or update a standalone ReportLog entry for a generated QA report.

    Never touches pipeline_jobs / stt_jobs / catalog tables.
    Returns the ReportLog.id on success, or None if DB save fails.
    """
    report_node = report_data.get("report") or {}
    rubric = report_node.get("rubric_assessment") or {}
    incidents = report_node.get("incidents") or []

    total_score = report_data.get("total_score")
    if total_score is None and isinstance(rubric, dict):
        total_score = rubric.get("total_score")

    grade = report_data.get("grade") or (rubric.get("grade") if isinstance(rubric, dict) else None)
    review_status = str(report_data.get("review_status") or "FINAL").upper()

    backend = (os.environ.get("REPORT_STORAGE_BACKEND") or "db").strip().lower()
    drive_id: Optional[str] = None

    if backend in ("gdrive", "both"):
        try:
            from src.api.models.jobs import PipelineJob
            from webapp.backend.report_storage import save_report_to_drive

            pj_meta: dict[str, Any] = {}
            if pipeline_id:
                db_meta = new_session()
                try:
                    pj = db_meta.get(PipelineJob, pipeline_id)
                    if pj:
                        pj_meta = {
                            "call_type": pj.call_type,
                            "trust_stage": pj.trust_stage,
                            "methodology_score": pj.methodology_score,
                            "compliance_score": pj.compliance_score,
                            "pillars": pj.pillars,
                            "rep_talk_ratio_pct": pj.rep_talk_ratio_pct,
                            "speakers_separated": pj.speakers_separated,
                            "duration_seconds": pj.duration_seconds,
                            "incidents": pj.incidents,
                            "highest_severity": pj.highest_severity,
                            "created_at": pj.created_at.isoformat() if pj.created_at else None,
                        }
                finally:
                    db_meta.close()

            drive_id = save_report_to_drive(
                pipeline_id=pipeline_id,
                report_data=report_data,
                report_html_content=report_html_content,
                html_filename=html_filename,
                cleaned_vtt_content=cleaned_vtt_content,
                cleaned_vtt_filename=cleaned_vtt_filename,
                initial_stt_content=initial_stt_content,
                initial_stt_filename=initial_stt_filename,
                audio_bytes=audio_bytes if (audio_bytes is not None and len(audio_bytes) <= MAX_AUDIO_ARCHIVE_BYTES) else None,
                audio_filename=audio_filename,
                audio_mime_type=audio_mime_type,
                domain=domain,
                rep_id=rep_id,
                pipeline_job_meta=pj_meta,
            )
        except Exception as exc:
            logger.error(f"Failed to save report to Google Drive for pipeline '{pipeline_id}': {exc}", exc_info=True)
            drive_id = None

        if backend == "gdrive" and drive_id:
            return drive_id
        if backend == "gdrive" and not drive_id:
            logger.warning(
                f"Google Drive save returned no ID for pipeline '{pipeline_id}'; "
                "falling back to Postgres report_logs."
            )

    db = new_session()
    try:
        existing = None
        if pipeline_id:
            existing = db.execute(
                select(ReportLog).where(ReportLog.pipeline_id == pipeline_id)
            ).scalar_one_or_none()

        target = existing or ReportLog(pipeline_id=pipeline_id)

        target.call_id = report_data.get("call_id") or target.call_id
        target.sales_rep_name = report_data.get("sales_rep_name") or target.sales_rep_name
        target.rep_id = rep_id or report_data.get("sales_rep_id") or target.rep_id
        target.customer_name = report_data.get("customer_name") or target.customer_name
        target.course_name = report_data.get("course_name") or target.course_name
        target.course_institute = report_data.get("course_institute") or target.course_institute
        target.domain = domain or report_data.get("domain") or target.domain

        target.total_score = int(total_score) if total_score is not None else target.total_score
        target.grade = grade or target.grade
        target.highest_severity = report_data.get("highest_severity") or target.highest_severity
        target.incident_count = (
            report_data.get("incident_count")
            if report_data.get("incident_count") is not None
            else len(incidents)
        )
        target.call_duration = report_data.get("call_duration") or target.call_duration
        target.review_status = review_status
        target.reviewed_by = report_data.get("reviewed_by") or target.reviewed_by

        if html_filename:
            target.html_filename = html_filename
        if report_html_content:
            target.report_html_content = report_html_content

        if cleaned_vtt_filename:
            target.cleaned_vtt_filename = cleaned_vtt_filename
        if cleaned_vtt_content is not None and cleaned_vtt_content != "":
            target.cleaned_vtt_content = cleaned_vtt_content

        if initial_stt_filename:
            target.initial_stt_filename = initial_stt_filename
        if initial_stt_content is not None and initial_stt_content != "":
            target.initial_stt_content = initial_stt_content

        if audio_bytes is not None and len(audio_bytes) <= MAX_AUDIO_ARCHIVE_BYTES:
            target.audio_bytes = audio_bytes
            target.audio_filename = audio_filename or target.audio_filename
            target.audio_mime_type = audio_mime_type or (
                guess_audio_mime(audio_filename) if audio_filename else target.audio_mime_type
            )

        if existing is None:
            db.add(target)

        db.commit()
        db.refresh(target)
        return target.id
    except Exception as exc:
        db.rollback()
        logger.error(f"Failed to save ReportLog for pipeline '{pipeline_id}': {exc}", exc_info=True)
        return None
    finally:
        db.close()


def list_report_logs(
    *,
    search: str = "",
    review_status: str = "ALL",
    domain: str = "ALL",
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """
    Return lightweight metadata rows from `report_logs` WITHOUT fetching large
    HTML, transcript, or audio blobs.
    """
    db = new_session()
    try:
        stmt = select(
            ReportLog.id,
            ReportLog.pipeline_id,
            ReportLog.call_id,
            ReportLog.sales_rep_name,
            ReportLog.rep_id,
            ReportLog.customer_name,
            ReportLog.course_name,
            ReportLog.course_institute,
            ReportLog.domain,
            ReportLog.total_score,
            ReportLog.grade,
            ReportLog.highest_severity,
            ReportLog.incident_count,
            ReportLog.call_duration,
            ReportLog.review_status,
            ReportLog.reviewed_by,
            ReportLog.html_filename,
            ReportLog.cleaned_vtt_filename,
            ReportLog.initial_stt_filename,
            ReportLog.audio_filename,
            ReportLog.audio_mime_type,
            ReportLog.created_at,
            ReportLog.updated_at,
            case((ReportLog.report_html_content.isnot(None), True), else_=False).label("has_html"),
            case((ReportLog.cleaned_vtt_content.isnot(None), True), else_=False).label("has_cleaned_vtt"),
            case((ReportLog.initial_stt_content.isnot(None), True), else_=False).label("has_initial_stt"),
            case((ReportLog.audio_bytes.isnot(None), True), else_=False).label("has_audio"),
        )

        if review_status and review_status != "ALL":
            stmt = stmt.where(ReportLog.review_status == review_status)

        if domain and domain != "ALL":
            stmt = stmt.where(ReportLog.domain == domain)

        q = (search or "").strip()
        if q:
            like_q = f"%{q}%"
            stmt = stmt.where(
                or_(
                    ReportLog.sales_rep_name.ilike(like_q),
                    ReportLog.customer_name.ilike(like_q),
                    ReportLog.course_name.ilike(like_q),
                    ReportLog.call_id.ilike(like_q),
                    ReportLog.pipeline_id.ilike(like_q),
                    ReportLog.rep_id.ilike(like_q),
                )
            )

        stmt = stmt.order_by(desc(ReportLog.created_at)).offset(offset).limit(limit)
        rows = db.execute(stmt).mappings().all()
        return [dict(r) for r in rows]
    finally:
        db.close()


def fetch_report_log_artifact(log_id: str, artifact_type: str) -> tuple[Optional[str | bytes], Optional[str], Optional[str]]:
    """
    Fetch a single stored file from `report_logs` by ID.

    Args:
        log_id: ReportLog primary key UUID
        artifact_type: one of 'html', 'cleaned_vtt', 'initial_stt', 'audio'

    Returns:
        (content_or_bytes, filename, mime_type)
    """
    db = new_session()
    try:
        if artifact_type == "html":
            row = db.execute(
                select(ReportLog.report_html_content, ReportLog.html_filename, ReportLog.pipeline_id)
                .where(ReportLog.id == log_id)
            ).first()
            if not row or not row[0]:
                return None, None, None
            fname = row[1] or f"report_{(row[2] or log_id)[:8]}.report.html"
            return row[0], fname, "text/html"

        if artifact_type == "cleaned_vtt":
            row = db.execute(
                select(ReportLog.cleaned_vtt_content, ReportLog.cleaned_vtt_filename, ReportLog.pipeline_id)
                .where(ReportLog.id == log_id)
            ).first()
            if not row or not row[0]:
                return None, None, None
            fname = row[1] or f"call_{(row[2] or log_id)[:8]}.cleaned.vtt"
            return row[0], fname, "text/vtt"

        if artifact_type == "initial_stt":
            row = db.execute(
                select(ReportLog.initial_stt_content, ReportLog.initial_stt_filename, ReportLog.pipeline_id)
                .where(ReportLog.id == log_id)
            ).first()
            if not row or not row[0]:
                return None, None, None
            fname = row[1] or f"call_{(row[2] or log_id)[:8]}.transcript.vtt"
            mime = "text/vtt" if fname.endswith(".vtt") else "text/plain"
            return row[0], fname, mime

        if artifact_type == "audio":
            row = db.execute(
                select(ReportLog.audio_bytes, ReportLog.audio_filename, ReportLog.audio_mime_type, ReportLog.pipeline_id)
                .where(ReportLog.id == log_id)
            ).first()
            if not row or not row[0]:
                return None, None, None
            fname = row[1] or f"recording_{(row[3] or log_id)[:8]}.mp3"
            mime = row[2] or guess_audio_mime(fname)
            return row[0], fname, mime

        raise ValueError(f"Unsupported artifact_type: {artifact_type}")
    finally:
        db.close()


def get_report_log_by_pipeline_id(pipeline_id: str) -> Optional[ReportLog]:
    """Fetch full ReportLog object for a given pipeline_id (used when opening/regenerating a report)."""
    if not pipeline_id:
        return None
    db = new_session()
    try:
        return db.execute(
            select(ReportLog).where(ReportLog.pipeline_id == pipeline_id)
        ).scalar_one_or_none()
    finally:
        db.close()


def get_audio_for_pipeline(pipeline_id: str) -> tuple[Optional[bytes], Optional[str], Optional[str]]:
    """Fetch persisted audio bytes + filename + mime type for a pipeline_id."""
    if not pipeline_id:
        return None, None, None
    db = new_session()
    try:
        row = db.execute(
            select(ReportLog.audio_bytes, ReportLog.audio_filename, ReportLog.audio_mime_type)
            .where(ReportLog.pipeline_id == pipeline_id)
        ).first()
        if not row or not row[0]:
            return None, None, None
        fname = row[1] or "recording.mp3"
        mime = row[2] or guess_audio_mime(fname)
        return row[0], fname, mime
    finally:
        db.close()
