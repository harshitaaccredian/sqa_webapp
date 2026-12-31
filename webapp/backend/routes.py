"""
Webapp API routes — /api/* endpoints powering the React frontend.

Bridges all functionality previously inside Streamlit (`app.py`, `src/ui_hitl.py`,
`src/ui_report_logs.py`) cleanly over HTTP:
  - Sales rep & domain configuration
  - Course catalog (Supabase) & Google Sheets / test workbook recordings
  - Full multipart pipeline submission + non-blocking status polling
  - Report HTML, transcripts, and audio streaming (with DB archive fallback)
  - HITL review queue, finding details, self-approval guard, & submission
  - Report logs search, filters, artifact downloads, & archive restore
  - Executive dashboard & sales rep analytics aggregations
"""

from __future__ import annotations

import base64
import csv
import json
import logging
import os
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, select, text
from sqlalchemy.orm import Session

from webapp.backend.auth import (
    create_access_token,
    get_all_accounts,
    get_current_admin,
    get_current_user,
    get_optional_user,
    verify_credentials,
)
from webapp.backend.label_mapper import (
    map_incident_item_name,
    map_incident_labels_in_html,
)

from src.api.db import new_session
from src.api.models.jobs import PipelineJob, QAFinding, SttJob
from src.api.models.report_logs import ReportLog
from src.api.routes.pipeline import (
    _AUDIO_EXTENSIONS,
    _extract_call_date,
    cleanup_old_job_folders,
    submit_to_pool,
)
from src.api.services import hitl_service, stt_service
from src.api.services.catalog_service import (
    facts_to_csv,
    get_batch_data,
    get_course_catalog,
)
from src.api.services.report_log_service import (
    fetch_report_log_artifact,
    get_audio_for_pipeline,
    get_report_log_by_pipeline_id,
    list_report_logs,
)
from src.api.services.sheet_recordings_service import (
    download_drive_recording,
    fetch_punchin_entries,
)
from src.report_transcripts import resolve_transcripts

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Webapp"])

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DATA_ROOT = Path("/tmp/data") if os.environ.get("VERCEL") else (_PROJECT_ROOT / "data")
_REPS_CONFIG_PATH = _PROJECT_ROOT / "config" / "sales_reps.csv"

_DOMAINS = [
    "AI & Generative AI",
    "Business Analytics",
    "CXO Leadership",
    "Data Science",
    "Design Thinking & Innovation",
    "Finance & FinTech",
    "General & Business Management",
    "HR Leadership",
    "Product Management",
    "Project Management",
    "Senior Management",
    "Strategy & Leadership",
]

_SUPPORTED_UPLOAD_EXTS = _AUDIO_EXTENSIONS | {".srt", ".vtt", ".json", ".txt"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_sales_reps() -> list[dict[str, str]]:
    reps: list[dict[str, str]] = []
    if _REPS_CONFIG_PATH.exists():
        with open(_REPS_CONFIG_PATH, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                name = (row.get("Sales Rep Name") or "").strip()
                rid = (row.get("Rep ID") or "").strip()
                if name:
                    reps.append({"name": name, "rep_id": rid})
        reps.sort(key=lambda r: r["name"].casefold())
    return reps


def _parse_timestamp_to_seconds(ts_str: Optional[str]) -> Optional[int]:
    if not ts_str:
        return None
    try:
        parts = str(ts_str).strip().split(":")
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    except Exception:
        pass
    return None


def _resolve_report_html_path(pipeline_id: str, job: Optional[PipelineJob] = None) -> Optional[str]:
    if job and job.report_html_path and os.path.exists(job.report_html_path):
        return job.report_html_path
    out_dir = _DATA_ROOT / "output" / pipeline_id / "report"
    if out_dir.exists():
        found = list(out_dir.glob("*.report.html"))
        if found:
            return str(found[0])
    return None


def _serialize_dt(dt: Any) -> Optional[str]:
    if dt is None:
        return None
    if hasattr(dt, "isoformat"):
        return dt.isoformat()
    return str(dt)


def _serialize_job_summary(job: PipelineJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "status": job.status,
        "current_step": job.current_step,
        "error": job.error,
        "call_id": job.call_id,
        "sales_rep_name": job.sales_rep_name,
        "rep_id": job.rep_id,
        "customer_name": job.customer_name,
        "course_name": job.course_name,
        "domain": job.domain,
        "total_score": job.total_score,
        "provisional_score": job.provisional_score,
        "projected_score": job.projected_score,
        "grade": job.grade,
        "highest_severity": job.highest_severity,
        "review_status": job.review_status or "FINAL",
        "reviewed_by": job.reviewed_by,
        "reviewed_at": _serialize_dt(job.reviewed_at),
        "call_date": _serialize_dt(job.call_date),
        "created_at": _serialize_dt(job.created_at),
        "updated_at": _serialize_dt(job.updated_at),
        "html_ready": bool(_resolve_report_html_path(job.id, job)),
    }


def _restore_artifacts_for_job(pipeline_id: str, report_log_id: Optional[str] = None) -> dict[str, Any]:
    """Reconstitute HTML, transcripts, and audio onto disk from report_logs if missing."""
    archived_log = None
    try:
        if report_log_id:
            db = new_session()
            try:
                archived_log = db.get(ReportLog, report_log_id)
            finally:
                db.close()
        if not archived_log and pipeline_id:
            archived_log = get_report_log_by_pipeline_id(pipeline_id)
    except Exception:
        archived_log = None

    job_key = (archived_log.pipeline_id if archived_log else None) or pipeline_id or report_log_id
    if not job_key:
        return {"html_path": None, "report_log_id": None}

    out_root = _DATA_ROOT / "output" / job_key
    html_path = _resolve_report_html_path(job_key)

    if not html_path and archived_log and archived_log.report_html_content:
        report_dir = out_root / "report"
        report_dir.mkdir(parents=True, exist_ok=True)
        fname = archived_log.html_filename or f"report_{job_key[:8]}.report.html"
        html_file = report_dir / fname
        html_file.write_text(str(archived_log.report_html_content), encoding="utf-8")
        html_path = str(html_file)

    if archived_log:
        if archived_log.cleaned_vtt_content:
            vtt_dir = out_root / "transcript"
            if not vtt_dir.exists() or not list(vtt_dir.glob("*.cleaned.vtt")):
                vtt_dir.mkdir(parents=True, exist_ok=True)
                vtt_fname = archived_log.cleaned_vtt_filename or f"call_{job_key[:8]}.cleaned.vtt"
                (vtt_dir / vtt_fname).write_text(str(archived_log.cleaned_vtt_content), encoding="utf-8")

        if archived_log.initial_stt_content:
            stt_dir = out_root / "stt_result"
            if not stt_dir.exists() or not list(stt_dir.glob("*.transcript.*")):
                stt_dir.mkdir(parents=True, exist_ok=True)
                stt_fname = archived_log.initial_stt_filename or f"call_{job_key[:8]}.transcript.vtt"
                (stt_dir / stt_fname).write_text(str(archived_log.initial_stt_content), encoding="utf-8")

        if archived_log.audio_bytes:
            in_dir = _DATA_ROOT / "input" / job_key
            in_dir.mkdir(parents=True, exist_ok=True)
            aud_fname = archived_log.audio_filename or f"recording_{job_key[:8]}.mp3"
            aud_file = in_dir / aud_fname
            if not aud_file.exists():
                aud_file.write_bytes(bytes(archived_log.audio_bytes))

    return {
        "pipeline_id": job_key,
        "report_log_id": archived_log.id if archived_log else report_log_id,
        "html_path": html_path,
    }


# ---------------------------------------------------------------------------
# Admin Authentication Endpoints
# ---------------------------------------------------------------------------

class LoginPayload(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def auth_login(payload: LoginPayload):
    """Authenticate an admin or standard user and return a signed bearer token."""
    user = verify_credentials(payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password. Please check your credentials and try again.",
        )
    token = create_access_token(user)
    return {"token": token, "user": user}


@router.get("/auth/me")
def auth_me(user: dict[str, Any] = Depends(get_current_user)):
    """Return the currently signed-in user."""
    return {"user": user}


@router.post("/auth/logout")
def auth_logout():
    """Stateless logout acknowledgement (client clears stored token)."""
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# User Activity Tracking (Admin Insights)
# ---------------------------------------------------------------------------

def _ensure_activity_table(db: Session) -> None:
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS webapp_user_activity (
            id TEXT PRIMARY KEY,
            user_email TEXT NOT NULL,
            user_name TEXT,
            pipeline_id TEXT,
            course_name TEXT,
            sales_rep_name TEXT,
            customer_name TEXT,
            domain TEXT,
            created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
        )
    """))
    for col in ("sales_rep_name", "customer_name"):
        try:
            db.execute(text(f"ALTER TABLE webapp_user_activity ADD COLUMN {col} TEXT"))
            db.commit()
        except Exception:
            db.rollback()


def _record_user_activity(
    *,
    user: Optional[dict[str, Any]],
    pipeline_id: str,
    domain: str,
    course_name: Optional[str] = None,
    sales_rep_name: Optional[str] = None,
    customer_name: Optional[str] = None,
) -> None:
    if not user or not user.get("email"):
        return
    db = new_session()
    try:
        _ensure_activity_table(db)
        db.execute(
            text("""
                INSERT INTO webapp_user_activity
                    (id, user_email, user_name, pipeline_id, course_name, sales_rep_name, customer_name, domain)
                VALUES
                    (:id, :email, :name, :pid, :crs, :rep, :cust, :dom)
            """),
            {
                "id": str(uuid.uuid4()),
                "email": str(user["email"]).lower(),
                "name": str(user.get("name") or ""),
                "pid": pipeline_id,
                "crs": course_name,
                "rep": sales_rep_name,
                "cust": customer_name,
                "dom": domain,
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning(f"Failed to record user activity: {exc}")
    finally:
        db.close()


@router.get("/admin/activity")
def get_admin_user_activity(
    user_email: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    _admin: dict[str, Any] = Depends(get_current_admin),
):
    """Return per-user counts, date-wise summary, and detailed pipeline runs (Admin only)."""
    accounts = get_all_accounts()
    db = new_session()
    counts_by_email: dict[str, int] = {}
    last_run_by_email: dict[str, Optional[str]] = {}
    daily_map: dict[str, dict[str, Any]] = {}
    recent_runs: list[dict[str, Any]] = []
    try:
        _ensure_activity_table(db)
        db.commit()

        rows = db.execute(text("""
            SELECT
                a.user_email,
                a.user_name,
                a.pipeline_id,
                a.course_name,
                COALESCE(a.sales_rep_name, pj.sales_rep_name) AS sales_rep_name,
                COALESCE(a.customer_name, pj.customer_name) AS customer_name,
                a.domain,
                COALESCE(pj.status, 'UNKNOWN') AS status,
                a.created_at
            FROM webapp_user_activity a
            LEFT JOIN pipeline_jobs pj ON pj.id = a.pipeline_id
            ORDER BY a.created_at DESC
            LIMIT 500
        """)).mappings().all()

        filter_email = (user_email or "").strip().lower()

        for r in rows:
            em = str(r["user_email"] or "").lower()
            dt_iso = _serialize_dt(r["created_at"])
            day_str = (dt_iso or "")[:10]

            # Global per-user totals
            counts_by_email[em] = counts_by_email.get(em, 0) + 1
            if em not in last_run_by_email:
                last_run_by_email[em] = dt_iso

            # Apply optional filters to date-wise & detail views
            if filter_email and filter_email != "all" and em != filter_email:
                continue
            if date_from and day_str and day_str < date_from:
                continue
            if date_to and day_str and day_str > date_to:
                continue

            if day_str:
                bucket = daily_map.setdefault(day_str, {
                    "date": day_str,
                    "total_runs": 0,
                    "by_user": {},
                })
                bucket["total_runs"] += 1
                u_key = r["user_name"] or em
                bucket["by_user"][u_key] = bucket["by_user"].get(u_key, 0) + 1

            recent_runs.append({
                "user_email": em,
                "user_name": r["user_name"],
                "pipeline_id": r["pipeline_id"],
                "course_name": r["course_name"],
                "sales_rep_name": r["sales_rep_name"],
                "customer_name": r["customer_name"],
                "domain": r["domain"],
                "status": r["status"],
                "created_at": dt_iso,
            })
    except Exception as exc:
        logger.warning(f"Could not query user activity: {exc}")
    finally:
        db.close()

    users_summary = [
        {
            "email": acc["email"],
            "name": acc["name"],
            "role": acc["role"],
            "pipelines_run": counts_by_email.get(acc["email"].lower(), 0),
            "last_run_at": last_run_by_email.get(acc["email"].lower()),
        }
        for acc in accounts
    ]
    daily_counts = [daily_map[d] for d in sorted(daily_map.keys(), reverse=True)]
    return {
        "users": users_summary,
        "daily_counts": daily_counts,
        "recent_runs": recent_runs,
    }


# ---------------------------------------------------------------------------
# Config & Catalog Endpoints
# ---------------------------------------------------------------------------

def _save_sales_reps(reps: list[dict[str, str]]) -> list[dict[str, str]]:
    clean = sorted(
        [
            {"name": r["name"].strip(), "rep_id": r["rep_id"].strip()}
            for r in reps
            if r.get("name", "").strip()
        ],
        key=lambda x: x["name"].casefold(),
    )
    _REPS_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(_REPS_CONFIG_PATH, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Sales Rep Name", "Rep ID"])
        for r in clean:
            writer.writerow([r["name"], r["rep_id"]])
    return clean


class SalesRepPayload(BaseModel):
    name: str
    rep_id: str
    original_rep_id: Optional[str] = None
    original_name: Optional[str] = None


@router.get("/config/reps")
def get_sales_reps():
    """Return sales reps loaded dynamically from config/sales_reps.csv."""
    return {"reps": _load_sales_reps()}


@router.post("/config/reps")
def upsert_sales_rep(
    payload: SalesRepPayload,
    _admin: dict[str, Any] = Depends(get_current_admin),
):
    """Add or update a sales rep in config/sales_reps.csv (Admin only)."""
    name = payload.name.strip()
    rep_id = payload.rep_id.strip()
    if not name or not rep_id:
        raise HTTPException(status_code=422, detail="Both Sales Rep Name and Rep ID are required.")

    reps = _load_sales_reps()
    orig_id = (payload.original_rep_id or "").strip().lower()
    orig_name = (payload.original_name or "").strip().lower()

    updated: list[dict[str, str]] = []
    replaced = False
    for r in reps:
        r_id_l = r["rep_id"].strip().lower()
        r_nm_l = r["name"].strip().lower()
        if (orig_id and r_id_l == orig_id) or (orig_name and r_nm_l == orig_name) or (not orig_id and not orig_name and r_id_l == rep_id.lower()):
            if not replaced:
                updated.append({"name": name, "rep_id": rep_id})
                replaced = True
        else:
            updated.append(r)

    if not replaced:
        updated.append({"name": name, "rep_id": rep_id})

    saved = _save_sales_reps(updated)
    return {"reps": saved}


@router.delete("/config/reps")
def delete_sales_rep(
    rep_id: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    _admin: dict[str, Any] = Depends(get_current_admin),
):
    """Delete a sales rep from config/sales_reps.csv (Admin only)."""
    rid_l = (rep_id or "").strip().lower()
    nm_l = (name or "").strip().lower()
    if not rid_l and not nm_l:
        raise HTTPException(status_code=422, detail="Provide rep_id or name to delete.")

    reps = _load_sales_reps()
    kept = [
        r for r in reps
        if not ((rid_l and r["rep_id"].strip().lower() == rid_l) or (nm_l and r["name"].strip().lower() == nm_l))
    ]
    saved = _save_sales_reps(kept)
    return {"reps": saved}


@router.get("/config/domains")
def get_domains():
    """Return supported QA domains."""
    return {"domains": _DOMAINS}


@router.get("/catalog")
def get_catalog():
    """Fetch hierarchical institute -> course -> batch catalog from Supabase."""
    catalog = get_course_catalog()
    return {"catalog": catalog}


@router.get("/sheet/recordings")
def get_sheet_recordings(sheet_url: Optional[str] = Query(default=None)):
    """Fetch Sales Order Punch-In Form rows from Google Sheets or local test workbook."""
    try:
        res = fetch_punchin_entries(sheet_url_or_id=(sheet_url or "").strip() or None)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not load Punch-In Sheet: {exc}") from exc

    entries_out = []
    for e in res.get("entries") or []:
        d = e.get("date")
        ts = e.get("timestamp")
        entries_out.append({
            "row_number": e.get("row_number"),
            "year": e.get("year"),
            "date": d.isoformat() if hasattr(d, "isoformat") else str(d or ""),
            "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else (str(ts) if ts else None),
            "time_str": e.get("time_str") or "",
            "customer_name": e.get("customer_name") or "",
            "sales_rep_name": e.get("sales_rep_name") or "",
            "program_name": e.get("program_name") or "",
            "recordings": e.get("recordings") or [],
        })

    return {
        "source": res.get("source") or "unknown",
        "source_label": res.get("source_label") or "",
        "warnings": res.get("warnings") or [],
        "entries": entries_out,
    }


# ---------------------------------------------------------------------------
# Pipeline Run & Polling Endpoints
# ---------------------------------------------------------------------------

@router.post("/pipeline/run")
async def run_pipeline_webapp(
    recording_input_mode: str = Form("upload"),
    course_input_mode: str = Form("catalog"),
    domain: str = Form(...),
    customer_name: Optional[str] = Form(None),
    sales_rep_name: Optional[str] = Form(None),
    rep_id: Optional[str] = Form(None),
    call_id: Optional[str] = Form(None),
    batch_id: Optional[str] = Form(None),
    sheet_recording_url: Optional[str] = Form(None),
    sheet_customer_name: Optional[str] = Form(None),
    sheet_sales_rep_name: Optional[str] = Form(None),
    sheet_date: Optional[str] = Form(None),
    sheet_timestamp: Optional[str] = Form(None),
    recording_file: Optional[UploadFile] = File(None),
    course_file: Optional[UploadFile] = File(None),
    current_user: Optional[dict[str, Any]] = Depends(get_optional_user),
):
    """
    Start a QA pipeline job from the React frontend.
    Accepts either uploaded files or catalog batch_id / Google Drive sheet URL.
    """
    if not domain or not domain.strip():
        raise HTTPException(status_code=422, detail="Please select a Domain before running the pipeline.")
    if not customer_name or not customer_name.strip():
        raise HTTPException(status_code=422, detail="Please enter the Customer Name before running the pipeline.")
    if not sales_rep_name or not sales_rep_name.strip():
        raise HTTPException(status_code=422, detail="Please select a Sales Rep Name before running the pipeline.")
    if not rep_id or not rep_id.strip():
        raise HTTPException(status_code=422, detail="Please enter the Rep ID before running the pipeline.")

    pipeline_job_id = str(uuid.uuid4())
    input_dir = _DATA_ROOT / "input" / pipeline_job_id
    input_dir.mkdir(parents=True, exist_ok=True)

    # 1. Resolve Course CSV
    if course_input_mode == "catalog":
        if not batch_id:
            raise HTTPException(status_code=422, detail="Please select an Institution, Course, and Batch Number.")
        facts, inst_name, crs_name, b_num = get_batch_data(batch_id)
        if not facts:
            raise HTTPException(
                status_code=422,
                detail="Failed to load facts for the selected batch. Please try uploading the CSV directly.",
            )
        csv_text = facts_to_csv(facts, institute_name=inst_name, course_name=crs_name, batch_number=b_num)
        safe_name = re.sub(r"[^\w\-_\.]", "_", f"{crs_name}_Batch_{b_num}")
        course_path = input_dir / f"{safe_name}.csv"
        course_path.write_text(csv_text, encoding="utf-8")
    else:
        if not course_file or not course_file.filename:
            raise HTTPException(status_code=422, detail="Please upload Course Data (CSV) to proceed.")
        course_path = input_dir / Path(course_file.filename).name
        content = await course_file.read()
        course_path.write_bytes(content)

    # 2. Resolve Recording / Transcript
    sheet_call_dt = None
    if recording_input_mode == "sheet":
        if not sheet_recording_url:
            raise HTTPException(status_code=422, detail="Please select a recording from the Punch-In Sheet.")
        if sheet_timestamp:
            try:
                sheet_call_dt = datetime.fromisoformat(sheet_timestamp.replace("Z", "+00:00"))
            except Exception:
                sheet_call_dt = None
        date_compact = (sheet_date or "").replace("-", "")
        pref_base = "_".join(
            part for part in (
                sheet_customer_name or customer_name or "call",
                sheet_sales_rep_name or sales_rep_name or "",
                date_compact,
            ) if part
        )
        try:
            recording_path = download_drive_recording(
                sheet_recording_url,
                input_dir,
                preferred_name=pref_base,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to download Google Drive recording: {exc}") from exc

        if recording_path.suffix.lower() not in _SUPPORTED_UPLOAD_EXTS:
            raise HTTPException(
                status_code=422,
                detail=f"Downloaded file '{recording_path.name}' is not a supported audio or transcript format.",
            )
        recording_display_name = recording_path.name
    else:
        if not recording_file or not recording_file.filename:
            raise HTTPException(status_code=422, detail="Please upload a Recording or Transcript to proceed.")
        fname = Path(recording_file.filename).name
        ext = Path(fname).suffix.lower()
        if ext not in _SUPPORTED_UPLOAD_EXTS:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported file format '{ext}'. Allowed: {', '.join(sorted(_SUPPORTED_UPLOAD_EXTS))}",
            )
        recording_path = input_dir / fname
        content = await recording_file.read()
        recording_path.write_bytes(content)
        recording_display_name = fname

    course_path_str = str(course_path.absolute())
    recording_path_str = str(recording_path.absolute())
    is_audio = recording_path.suffix.lower() in _AUDIO_EXTENSIONS
    model = os.environ.get("OPENROUTER_DEFAULT_MODEL", "").strip() or "google/gemma-3-27b-it"

    # 3. Create DB job rows
    stt_job_id = None
    db_warning = None
    db = new_session()
    try:
        if is_audio:
            stt_job = SttJob(audio_path=recording_path_str, status="PENDING")
            db.add(stt_job)
            db.commit()
            db.refresh(stt_job)

            try:
                operation_name, gcs_uri = stt_service.submit_stt(recording_path_str)
            except Exception as exc:
                stt_job.status = "FAILED"
                stt_job.error = str(exc)
                db.commit()
                raise HTTPException(status_code=500, detail=f"Failed to submit audio to STT: {exc}") from exc

            stt_job.operation_name = operation_name
            stt_job.gcs_uri = gcs_uri
            stt_job.status = "SUBMITTED"
            db.commit()
            stt_job_id = stt_job.id

        auto_call_date = _extract_call_date(
            initial_date=sheet_call_dt,
            report_data={"call_recording_file": recording_display_name},
            input_path=recording_path_str,
            transcript_path=None,
        )

        pipeline_job = PipelineJob(
            id=pipeline_job_id,
            stt_job_id=stt_job_id,
            input_path=recording_path_str,
            course_path=course_path_str,
            sales_pitch_path=None,
            model=model,
            rep_id=(rep_id or "").strip() or None,
            call_id=(call_id or "").strip() or None,
            sales_rep_name=(sales_rep_name or "").strip() or None,
            customer_name=(customer_name or "").strip() or None,
            domain=domain.strip(),
            call_date=auto_call_date,
            current_step="STT_SUBMITTED" if stt_job_id else "PENDING",
            status="STT_SUBMITTED" if stt_job_id else "PENDING",
        )
        db.add(pipeline_job)
        db.commit()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Failed to initialize job in database: {exc}", exc_info=True)
        db_warning = "Database write failed; proceeding with file-based processing."
    finally:
        db.close()

    cleanup_old_job_folders()
    job_out_dir = _DATA_ROOT / "output" / pipeline_job_id
    (job_out_dir / "report").mkdir(parents=True, exist_ok=True)
    (job_out_dir / "transcript").mkdir(parents=True, exist_ok=True)
    (job_out_dir / "stt_result").mkdir(parents=True, exist_ok=True)

    submit_to_pool(pipeline_job_id)
    _record_user_activity(
        user=current_user,
        pipeline_id=pipeline_job_id,
        domain=domain.strip(),
        course_name=course_path.stem.replace("_", " "),
        sales_rep_name=(sales_rep_name or "").strip() or None,
        customer_name=(customer_name or "").strip() or None,
    )

    return {
        "pipeline_id": pipeline_job_id,
        "status": "STT_SUBMITTED" if stt_job_id else "PENDING",
        "current_step": "STT_SUBMITTED" if stt_job_id else "PENDING",
        "warning": db_warning,
    }


@router.post("/pipeline/job/{pipeline_id}/stop")
def stop_pipeline_job(
    pipeline_id: str,
    _admin: dict[str, Any] = Depends(get_current_admin),
):
    """Stop an in-progress pipeline job (Admin only)."""
    db = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Pipeline job '{pipeline_id}' not found.")
        if job.status in ("DONE", "FAILED"):
            return {"status": job.status, "message": "Pipeline already finished."}
        job.status = "FAILED"
        job.current_step = "STOPPED"
        job.error = "Stopped by administrator."
        db.commit()
    finally:
        db.close()

    return {"status": "FAILED", "current_step": "STOPPED", "message": "Pipeline stopped."}


@router.delete("/pipeline/job/{pipeline_id}")
def delete_pipeline_job(
    pipeline_id: str,
    _admin: dict[str, Any] = Depends(get_current_admin),
):
    """Delete a pipeline job, its review findings, report logs, disk artifacts, and Drive folder (Admin only)."""
    db = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
        if job:
            db.delete(job)
        log_row = db.execute(
            select(ReportLog).where(ReportLog.pipeline_id == pipeline_id)
        ).scalar_one_or_none()
        if log_row:
            db.delete(log_row)
        db.commit()
    finally:
        db.close()

    for sub in ("input", "output"):
        d = _DATA_ROOT / sub / pipeline_id
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)

    from webapp.backend.report_storage import delete_drive_report, get_storage_backend
    if get_storage_backend() in ("gdrive", "both"):
        try:
            delete_drive_report(pipeline_id)
        except Exception as exc:
            logger.warning(f"Drive cleanup failed for '{pipeline_id}': {exc}")

    return {"status": "deleted", "pipeline_id": pipeline_id}


@router.get("/pipeline/job/{pipeline_id}")
def get_pipeline_job(pipeline_id: str):
    """Non-blocking job status check for React polling."""
    db = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
    finally:
        db.close()

    html_path = _resolve_report_html_path(pipeline_id, job)

    if not job:
        if html_path:
            return {
                "id": pipeline_id,
                "status": "DONE",
                "current_step": "DONE",
                "error": None,
                "review_status": "FINAL",
                "html_ready": True,
            }
        raise HTTPException(status_code=404, detail=f"Pipeline job '{pipeline_id}' not found.")

    data = _serialize_job_summary(job)
    if html_path:
        data["html_ready"] = True
        if data["status"] not in ("DONE", "FAILED"):
            data["status"] = "DONE"
    return data


@router.get("/pipeline/job/{pipeline_id}/report-html")
def get_pipeline_report_html(pipeline_id: str, download: bool = Query(default=False)):
    """Return the generated HTML report (from disk or reconstituted from report_logs)."""
    db = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
    finally:
        db.close()

    html_path = _resolve_report_html_path(pipeline_id, job)
    html_content = None

    if html_path and os.path.exists(html_path):
        html_content = Path(html_path).read_text(encoding="utf-8")
    else:
        archived_log = get_report_log_by_pipeline_id(pipeline_id)
        if archived_log and archived_log.report_html_content:
            html_content = str(archived_log.report_html_content)
        else:
            from webapp.backend.report_storage import fetch_drive_artifact, get_storage_backend
            if get_storage_backend() in ("gdrive", "both"):
                try:
                    drv_html, _, _ = fetch_drive_artifact(pipeline_id, "html")
                    if drv_html:
                        html_content = drv_html.decode("utf-8", errors="replace") if isinstance(drv_html, (bytes, bytearray)) else str(drv_html)
                except Exception as exc:
                    logger.warning(f"Failed to fetch Drive HTML for '{pipeline_id}': {exc}")

    if not html_content and job and job.report_json_path and os.path.exists(job.report_json_path):
        try:
            from src.api.services.report_service import run_report_html
            regen_path = run_report_html(pipeline_id, job.report_json_path)
            if regen_path and os.path.exists(regen_path):
                html_content = Path(regen_path).read_text(encoding="utf-8")
        except Exception as exc:
            logger.warning(f"Failed to regenerate HTML from '{job.report_json_path}': {exc}")

    if not html_content:
        raise HTTPException(status_code=404, detail="HTML report not found for this pipeline job.")

    html_content = map_incident_labels_in_html(html_content)

    if download:
        is_prov = job and str(job.review_status or "").upper() == "PROVISIONAL"
        if is_prov:
            raise HTTPException(
                status_code=403,
                detail="Download is disabled while report is provisional pending human review.",
            )
        stamp = f"\n<!-- Status: FINAL | Exported: {time.strftime('%Y-%m-%dT%H:%M:%S')} -->"
        return Response(
            content=(html_content + stamp).encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="report_{pipeline_id}_FINAL.html"'
            },
        )

    return HTMLResponse(content=html_content)


@router.get("/pipeline/job/{pipeline_id}/transcripts")
def get_pipeline_transcripts(pipeline_id: str):
    """Return Cleaned VTT and Initial STT transcripts for inspection or download."""
    db = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
    finally:
        db.close()

    html_path = _resolve_report_html_path(pipeline_id, job)
    cleaned_vtt = None
    cleaned_name = f"call_{pipeline_id[:8]}.cleaned.vtt"
    initial_stt = None
    initial_name = f"call_{pipeline_id[:8]}.transcript.vtt"

    if html_path and os.path.exists(html_path):
        report_json_path = html_path.replace(".html", ".json")
        report_data = {}
        if os.path.exists(report_json_path):
            try:
                report_data = json.loads(Path(report_json_path).read_text(encoding="utf-8"))
            except Exception:
                pass
        ts_resolved = resolve_transcripts(report_data, report_json_path)
        cleaned_vtt = ts_resolved.get("cleaned_vtt")
        cleaned_name = ts_resolved.get("cleaned_name") or cleaned_name
        initial_stt = ts_resolved.get("initial_stt")
        initial_name = ts_resolved.get("initial_name") or initial_name

    if not cleaned_vtt or not initial_stt:
        log_row = get_report_log_by_pipeline_id(pipeline_id)
        if log_row:
            if not cleaned_vtt and log_row.cleaned_vtt_content:
                cleaned_vtt = str(log_row.cleaned_vtt_content)
                cleaned_name = log_row.cleaned_vtt_filename or cleaned_name
            if not initial_stt and log_row.initial_stt_content:
                initial_stt = str(log_row.initial_stt_content)
                initial_name = log_row.initial_stt_filename or initial_name

    from webapp.backend.report_storage import fetch_drive_artifact, find_drive_entry, get_storage_backend
    if (not cleaned_vtt or not initial_stt) and get_storage_backend() in ("gdrive", "both"):
        try:
            if not cleaned_vtt:
                c_txt, c_fn, _ = fetch_drive_artifact(pipeline_id, "cleaned_vtt")
                if c_txt:
                    cleaned_vtt = str(c_txt)
                    cleaned_name = c_fn or cleaned_name
            if not initial_stt:
                s_txt, s_fn, _ = fetch_drive_artifact(pipeline_id, "initial_stt")
                if s_txt:
                    initial_stt = str(s_txt)
                    initial_name = s_fn or initial_name
        except Exception:
            pass

    has_audio = False
    if job and job.input_path and os.path.exists(job.input_path) and job.input_path.lower().endswith(tuple(_AUDIO_EXTENSIONS)):
        has_audio = True
    else:
        aud_bytes, _, _ = get_audio_for_pipeline(pipeline_id)
        if aud_bytes:
            has_audio = True
        elif get_storage_backend() in ("gdrive", "both"):
            try:
                drv_entry = find_drive_entry(pipeline_id)
                if drv_entry and drv_entry.get("has_audio"):
                    has_audio = True
            except Exception:
                pass

    return {
        "cleaned_vtt": cleaned_vtt,
        "cleaned_name": cleaned_name,
        "initial_stt": initial_stt,
        "initial_name": initial_name,
        "has_audio": has_audio,
    }


def _build_range_audio_response(
    audio_bytes: bytes,
    media_type: str,
    range_header: Optional[str],
) -> Response:
    """Return 206 Partial Content when Range header is present so HTML5 <audio> can seek."""
    total_len = len(audio_bytes)
    if range_header and range_header.startswith("bytes="):
        try:
            spec = range_header.replace("bytes=", "", 1).split(",")[0].strip()
            start_s, end_s = spec.split("-", 1)
            start = int(start_s) if start_s else 0
            end = int(end_s) if end_s else total_len - 1
            start = max(0, min(start, total_len - 1))
            end = max(start, min(end, total_len - 1))
            chunk = audio_bytes[start : end + 1]
            return Response(
                content=chunk,
                status_code=206,
                media_type=media_type,
                headers={
                    "Content-Range": f"bytes {start}-{end}/{total_len}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(len(chunk)),
                },
            )
        except Exception:
            pass

    return Response(
        content=audio_bytes,
        media_type=media_type,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(total_len),
        },
    )


def _extract_embedded_audio_from_html(pipeline_id: str, job: Optional[PipelineJob] = None) -> tuple[Optional[bytes], Optional[str]]:
    """Fallback: extract embedded data:audio/...;base64,... from report HTML on disk, DB, or Drive."""
    html_text: Optional[str] = None
    html_path = _resolve_report_html_path(pipeline_id, job)
    if html_path and os.path.exists(html_path):
        html_text = Path(html_path).read_text(encoding="utf-8", errors="ignore")
    if not html_text:
        log_row = get_report_log_by_pipeline_id(pipeline_id)
        if log_row and log_row.report_html_content:
            html_text = str(log_row.report_html_content)
    if not html_text:
        from webapp.backend.report_storage import fetch_drive_artifact, get_storage_backend
        if get_storage_backend() in ("gdrive", "both"):
            try:
                drv_html, _, _ = fetch_drive_artifact(pipeline_id, "html")
                if drv_html:
                    html_text = str(drv_html)
            except Exception:
                pass
    if not html_text:
        return None, None
    m = re.search(r"data:(audio/[^;\"'\s)]+);base64,([A-Za-z0-9+/=\s]{500,})", html_text, re.IGNORECASE)
    if not m:
        return None, None
    try:
        raw_b64 = re.sub(r"\s+", "", m.group(2))
        return base64.b64decode(raw_b64), m.group(1)
    except Exception:
        return None, None


@router.get("/pipeline/job/{pipeline_id}/audio")
def get_pipeline_audio(pipeline_id: str, request: Request):
    """Stream call audio (with Range support) from disk, DB, Google Drive, or embedded HTML."""
    range_hdr = request.headers.get("range")
    db = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
    finally:
        db.close()

    if job and job.input_path and os.path.exists(job.input_path) and job.input_path.lower().endswith(tuple(_AUDIO_EXTENSIONS)):
        p = Path(job.input_path)
        ext = p.suffix.lower()
        mime_map = {
            ".mp3": "audio/mpeg",
            ".m4a": "audio/mp4",
            ".mp4": "audio/mp4",
            ".wav": "audio/wav",
            ".ogg": "audio/ogg",
            ".opus": "audio/opus",
            ".flac": "audio/flac",
            ".webm": "audio/webm",
        }
        return _build_range_audio_response(p.read_bytes(), mime_map.get(ext, "audio/mpeg"), range_hdr)

    aud_bytes, _, aud_mime = get_audio_for_pipeline(pipeline_id)
    if aud_bytes:
        return _build_range_audio_response(bytes(aud_bytes), aud_mime or "audio/mpeg", range_hdr)

    from webapp.backend.report_storage import fetch_drive_artifact, get_storage_backend
    if get_storage_backend() in ("gdrive", "both"):
        try:
            drv_bytes, _, drv_mime = fetch_drive_artifact(pipeline_id, "audio")
            if isinstance(drv_bytes, (bytes, bytearray)) and len(drv_bytes) > 0:
                return _build_range_audio_response(bytes(drv_bytes), drv_mime or "audio/mpeg", range_hdr)
        except Exception as exc:
            logger.warning(f"Failed to stream audio from Google Drive for '{pipeline_id}': {exc}")

    emb_bytes, emb_mime = _extract_embedded_audio_from_html(pipeline_id, job)
    if emb_bytes:
        return _build_range_audio_response(emb_bytes, emb_mime or "audio/mpeg", range_hdr)

    raise HTTPException(status_code=404, detail="Audio recording not available for this call.")


# ---------------------------------------------------------------------------
# HITL Review Queue & Findings Endpoints
# ---------------------------------------------------------------------------

@router.get("/review/queue")
def get_review_queue(include_legacy: bool = Query(default=False)):
    """Return Pending Reviews, Finalized Reports, and internal 5% Audit Sampling queue."""
    db: Session = new_session()
    try:
        # Pending provisional jobs
        pending_jobs = db.execute(
            select(PipelineJob)
            .where(PipelineJob.review_status == "PROVISIONAL")
            .order_by(PipelineJob.created_at.desc())
        ).scalars().all()

        # HITL job IDs
        hitl_job_ids = set(
            db.execute(select(QAFinding.pipeline_id).distinct()).scalars().all()
        )

        # Finalized jobs
        if include_legacy:
            final_stmt = (
                select(PipelineJob)
                .where(PipelineJob.review_status == "FINAL")
                .order_by(PipelineJob.created_at.desc())
                .limit(50)
            )
        else:
            final_stmt = (
                select(PipelineJob)
                .where(
                    PipelineJob.review_status == "FINAL",
                    (PipelineJob.reviewed_by.isnot(None)) | (PipelineJob.id.in_(hitl_job_ids)),
                )
                .order_by(PipelineJob.created_at.desc())
                .limit(50)
            )
        final_jobs = db.execute(final_stmt).scalars().all()

        # 5% random QA audit findings
        audit_findings = db.execute(
            select(QAFinding)
            .where(QAFinding.is_audit == True)  # noqa: E712
            .order_by(QAFinding.created_at.desc())
            .limit(100)
        ).scalars().all()

        return {
            "pending": [_serialize_job_summary(j) for j in pending_jobs],
            "finalized": [
                {
                    **_serialize_job_summary(j),
                    "finalization_source": (
                        f"Finalized by {j.reviewed_by}"
                        if j.reviewed_by
                        else ("Auto-Accepted (0 concerns)" if j.id in hitl_job_ids else "Historical Run (Pre-HITL)")
                    ),
                }
                for j in final_jobs
            ],
            "audit": [
                {
                    "id": f.id,
                    "pipeline_id": f.pipeline_id,
                    "check_id": map_incident_item_name(f.check_id),
                    "category": f.category,
                    "status": f.status,
                    "final_severity": f.final_severity,
                    "confidence": f.confidence,
                    "transcript_quote": f.transcript_quote,
                    "timestamp": f.timestamp,
                    "created_at": _serialize_dt(f.created_at),
                }
                for f in audit_findings
            ],
        }
    finally:
        db.close()


@router.get("/review/{pipeline_id}/findings")
def get_review_findings(pipeline_id: str):
    """Return job details, HITL findings, and audio availability for a report."""
    db: Session = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Pipeline job '{pipeline_id}' not found.")

        findings = db.execute(
            select(QAFinding)
            .where(QAFinding.pipeline_id == pipeline_id)
            .order_by(QAFinding.ai_severity.desc())
        ).scalars().all()

        is_provisional = job.review_status == "PROVISIONAL" or any(
            f.status == "pending_review" for f in findings
        )

        # Ensure audio availability check (disk, DB, Google Drive, or embedded HTML)
        has_audio = False
        if job.input_path and os.path.exists(job.input_path) and job.input_path.lower().endswith(tuple(_AUDIO_EXTENSIONS)):
            has_audio = True
        else:
            aud_bytes, _, _ = get_audio_for_pipeline(pipeline_id)
            if aud_bytes:
                has_audio = True
            else:
                from webapp.backend.report_storage import find_drive_entry, get_storage_backend
                if get_storage_backend() in ("gdrive", "both"):
                    try:
                        drv_entry = find_drive_entry(pipeline_id)
                        if drv_entry and drv_entry.get("has_audio"):
                            has_audio = True
                    except Exception:
                        pass
                if not has_audio:
                    emb_bytes, _ = _extract_embedded_audio_from_html(pipeline_id, job)
                    if emb_bytes:
                        has_audio = True

        serialized_findings = []
        for f in findings:
            ts_sec = _parse_timestamp_to_seconds(f.timestamp)
            serialized_findings.append({
                "id": f.id,
                "check_id": map_incident_item_name(f.check_id),
                "category": f.category,
                "ai_severity": f.ai_severity,
                "final_severity": f.final_severity,
                "confidence": f.confidence,
                "concerns": f.concerns or [],
                "transcript_quote": f.transcript_quote,
                "timestamp": f.timestamp,
                "timestamp_seconds": ts_sec,
                "ai_reasons": f.ai_reasons,
                "official_ground_truth": f.official_ground_truth,
                "status": f.status,
                "is_audit": bool(f.is_audit),
            })

        return {
            "job": _serialize_job_summary(job),
            "is_provisional": is_provisional,
            "pending_count": sum(1 for f in findings if f.status in ("pending_review", "audit_pending")),
            "has_audio": has_audio,
            "findings": serialized_findings,
        }
    finally:
        db.close()


class ReviewDecisionItem(BaseModel):
    finding_id: str
    action: str = Field(..., pattern="^(confirm|change|dismiss)$")
    new_severity: Optional[str] = None
    override_reason: Optional[str] = None


class ReviewSubmissionPayload(BaseModel):
    reviewer_id: str
    reviews: list[ReviewDecisionItem]


@router.post("/review/{pipeline_id}/submit")
def submit_review_decisions(pipeline_id: str, payload: ReviewSubmissionPayload):
    """Submit auditor review decisions for one or more findings and recalculate scores."""
    reviewer_id = (payload.reviewer_id or "").strip()
    if not reviewer_id:
        raise HTTPException(status_code=422, detail="Reviewer Name / ID is required to submit a review.")

    db: Session = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Pipeline job '{pipeline_id}' not found.")

        # Self-approval guard
        if job.rep_id and str(job.rep_id).strip().lower() == reviewer_id.lower():
            raise HTTPException(status_code=403, detail="Self-approval blocked: You cannot review your own call.")
        if job.sales_rep_name and str(job.sales_rep_name).strip().lower() == reviewer_id.lower():
            raise HTTPException(status_code=403, detail="Self-approval blocked: You cannot review your own call.")
    finally:
        db.close()

    review_dicts = []
    for item in payload.reviews:
        if item.action in ("change", "dismiss") and not (item.override_reason or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Please provide an Override / Dismissal Reason when changing severity or dismissing a finding.",
            )
        review_dicts.append({
            "finding_id": item.finding_id,
            "action": item.action,
            "new_severity": item.new_severity,
            "override_reason": (item.override_reason or "").strip() or "Confirmed by auditor",
        })

    try:
        res = hitl_service.submit_human_reviews(
            pipeline_id=pipeline_id,
            reviewer_id=reviewer_id,
            reviews=review_dicts,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to record review: {exc}") from exc

    return {"result": res, "status": "ok"}


# ---------------------------------------------------------------------------
# Report Logs Archive Endpoints
# ---------------------------------------------------------------------------

@router.get("/report-logs")
def get_report_logs(
    search: str = Query(default=""),
    review_status: str = Query(default="ALL"),
    domain: str = Query(default="ALL"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Return lightweight metadata rows from `report_logs` or Google Drive."""
    from webapp.backend.report_storage import get_storage_backend, list_drive_report_logs

    backend = get_storage_backend()
    try:
        if backend == "gdrive":
            rows = list_drive_report_logs(
                search=search,
                review_status=review_status,
                domain=domain,
                limit=limit,
                offset=offset,
            )
        else:
            rows = list_report_logs(
                search=search,
                review_status=review_status,
                domain=domain,
                limit=limit,
                offset=offset,
            )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not load report logs: {exc}") from exc

    serialized = []
    for r in rows:
        item = dict(r)
        item["created_at"] = _serialize_dt(item.get("created_at"))
        item["updated_at"] = _serialize_dt(item.get("updated_at"))
        serialized.append(item)

    return {"logs": serialized}


@router.get("/report-logs/{log_id}/download/{artifact_type}")
def download_report_log_artifact(log_id: str, artifact_type: str):
    """Download HTML report, cleaned VTT, initial STT, or audio from DB or Google Drive."""
    from webapp.backend.report_storage import (
        fetch_drive_artifact,
        find_drive_entry,
        get_storage_backend,
    )

    if artifact_type not in ("html", "cleaned_vtt", "initial_stt", "audio"):
        raise HTTPException(status_code=400, detail=f"Unsupported artifact type: {artifact_type}")

    backend = get_storage_backend()

    if backend == "gdrive":
        entry = find_drive_entry(log_id)
        if artifact_type == "html" and entry and str(entry.get("review_status") or "").upper() == "PROVISIONAL":
            raise HTTPException(
                status_code=403,
                detail="HTML export is locked while report is PROVISIONAL. Finalize in Review Report first.",
            )
        content, fname, mime = fetch_drive_artifact(log_id, artifact_type)
    else:
        if artifact_type == "html":
            db = new_session()
            try:
                row = db.execute(
                    select(ReportLog.review_status).where(ReportLog.id == log_id)
                ).first()
                if row and str(row[0] or "").upper() == "PROVISIONAL":
                    raise HTTPException(
                        status_code=403,
                        detail="HTML export is locked while report is PROVISIONAL. Finalize in Review Report first.",
                    )
            finally:
                db.close()

        content, fname, mime = fetch_report_log_artifact(log_id, artifact_type)

    if not content:
        raise HTTPException(status_code=404, detail=f"Artifact '{artifact_type}' not found for log '{log_id}'.")

    if artifact_type == "html":
        stamp = f"\n<!-- Status: FINAL | Exported: {time.strftime('%Y-%m-%dT%H:%M:%S')} -->"
        data = (map_incident_labels_in_html(str(content)) + stamp).encode("utf-8")
    elif isinstance(content, (bytes, bytearray)):
        data = bytes(content)
    else:
        data = str(content).encode("utf-8")

    return Response(
        content=data,
        media_type=mime or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/report-logs/{log_id}/open")
def open_report_log(log_id: str):
    """Restore artifacts onto disk (if missing) so the UI can view the full report."""
    from webapp.backend.report_storage import (
        fetch_drive_artifact,
        find_drive_entry,
        get_storage_backend,
    )

    if get_storage_backend() == "gdrive":
        entry = find_drive_entry(log_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Report not found in Google Drive.")
        job_key = entry.get("pipeline_id") or entry["id"]
        out_root = _DATA_ROOT / "output" / job_key
        html_content, html_fname, _ = fetch_drive_artifact(log_id, "html")
        if not html_content:
            raise HTTPException(status_code=404, detail="HTML report content was not found in Google Drive.")
        report_dir = out_root / "report"
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / (html_fname or f"report_{job_key[:8]}.report.html")).write_text(
            str(html_content), encoding="utf-8"
        )
        vtt_content, vtt_fname, _ = fetch_drive_artifact(log_id, "cleaned_vtt")
        if vtt_content:
            vtt_dir = out_root / "transcript"
            vtt_dir.mkdir(parents=True, exist_ok=True)
            (vtt_dir / (vtt_fname or f"call_{job_key[:8]}.cleaned.vtt")).write_text(
                str(vtt_content), encoding="utf-8"
            )
        return {"pipeline_id": job_key, "report_log_id": entry["id"], "html_ready": True}

    restored = _restore_artifacts_for_job(pipeline_id="", report_log_id=log_id)
    if not restored.get("html_path"):
        raise HTTPException(status_code=404, detail="HTML report content was not found in archive.")
    return {
        "pipeline_id": restored["pipeline_id"],
        "report_log_id": restored["report_log_id"],
        "html_ready": True,
    }


@router.delete("/report-logs/{log_id}")
def delete_report_log(
    log_id: str,
    _admin: dict[str, Any] = Depends(get_current_admin),
):
    """Delete an archived report log from DB and/or Google Drive (Admin only)."""
    from webapp.backend.report_storage import delete_drive_report, get_storage_backend

    pid_to_clean: Optional[str] = None
    db = new_session()
    try:
        log_row = db.get(ReportLog, log_id)
        if not log_row:
            log_row = db.execute(
                select(ReportLog).where(ReportLog.pipeline_id == log_id)
            ).scalar_one_or_none()
        if log_row:
            pid_to_clean = log_row.pipeline_id
            db.delete(log_row)
        if pid_to_clean:
            pj = db.get(PipelineJob, pid_to_clean)
            if pj:
                db.delete(pj)
        db.commit()
    finally:
        db.close()

    if get_storage_backend() in ("gdrive", "both"):
        try:
            delete_drive_report(log_id)
            if pid_to_clean and pid_to_clean != log_id:
                delete_drive_report(pid_to_clean)
        except Exception as exc:
            logger.warning(f"Failed deleting Drive report '{log_id}': {exc}")

    return {"status": "deleted", "id": log_id}


# ---------------------------------------------------------------------------
# Storage Backend & Google Drive OAuth Endpoints (Developer Config)
# ---------------------------------------------------------------------------

@router.get("/storage/status")
def get_storage_status():
    """Return active report storage backend ('db', 'gdrive', or 'both') and Drive auth state."""
    from webapp.backend.report_storage import (
        get_gdrive_folder_id,
        get_storage_backend,
        is_gdrive_authorized,
    )
    return {
        "backend": get_storage_backend(),
        "gdrive_folder_id": get_gdrive_folder_id(),
        "gdrive_authorized": is_gdrive_authorized(),
        "oauth_email": os.environ.get("GDRIVE_OAUTH_EMAIL", "harshita.sharma01@accredian.com"),
    }


@router.get("/storage/gdrive/auth-url")
def get_gdrive_auth_url(redirect_uri: str = Query(default="http://localhost:8000/api/storage/gdrive/callback")):
    """Generate the Google OAuth consent URL for one-time Drive authorization."""
    from google_auth_oauthlib.flow import Flow
    from webapp.backend.report_storage import _DRIVE_SCOPES, load_oauth_client_config

    client_cfg = load_oauth_client_config()
    flow = Flow.from_client_config(client_cfg, scopes=_DRIVE_SCOPES, redirect_uri=redirect_uri)
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        login_hint=os.environ.get("GDRIVE_OAUTH_EMAIL", "harshita.sharma01@accredian.com"),
    )
    return {"auth_url": auth_url, "state": state, "redirect_uri": redirect_uri}


@router.get("/storage/gdrive/callback")
def gdrive_oauth_callback(
    code: str = Query(...),
    redirect_uri: str = Query(default="http://localhost:8000/api/storage/gdrive/callback"),
):
    """Exchange OAuth authorization code and persist refresh token to config/gdrive_oauth_token.json."""
    from google_auth_oauthlib.flow import Flow
    from webapp.backend.report_storage import (
        _DRIVE_SCOPES,
        _oauth_token_path,
        load_oauth_client_config,
    )

    client_cfg = load_oauth_client_config()
    flow = Flow.from_client_config(client_cfg, scopes=_DRIVE_SCOPES, redirect_uri=redirect_uri)
    flow.fetch_token(code=code)
    creds = flow.credentials
    token_path = _oauth_token_path()
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    return HTMLResponse(
        "<h2>Google Drive connected successfully.</h2>"
        "<p>Refresh token saved to <code>config/gdrive_oauth_token.json</code>. "
        "You can close this tab now.</p>"
    )


# ---------------------------------------------------------------------------
# Analytics Endpoints (Executive Dashboard & Sales Rep Analysis)
# ---------------------------------------------------------------------------

@router.get("/analytics/summary")
def get_analytics_summary(domain: str = Query(default="ALL")):
    """Aggregate real QA metrics from report_logs or Google Drive."""
    from webapp.backend.report_storage import get_storage_backend, list_drive_report_logs

    try:
        if get_storage_backend() == "gdrive":
            rows = list_drive_report_logs(domain=domain, limit=500)
        else:
            rows = list_report_logs(domain=domain, limit=500)
    except Exception as exc:
        logger.warning(f"Analytics summary fallback due to storage error: {exc}")
        rows = []

    total_calls = len(rows)
    scores = [int(r["total_score"]) for r in rows if r.get("total_score") is not None]
    avg_score = round(sum(scores) / len(scores), 1) if scores else 0
    final_count = sum(1 for r in rows if str(r.get("review_status") or "").upper() == "FINAL")
    provisional_count = sum(1 for r in rows if str(r.get("review_status") or "").upper() == "PROVISIONAL")
    high_sev_count = sum(1 for r in rows if str(r.get("highest_severity") or "").upper() in ("L2", "L3"))
    l3_count = sum(1 for r in rows if str(r.get("highest_severity") or "").upper() == "L3")

    # By Sales Rep
    rep_map: dict[str, dict[str, Any]] = {}
    domain_map: dict[str, dict[str, Any]] = {}
    trend_map: dict[str, list[int]] = {}

    for r in rows:
        rep_name = (r.get("sales_rep_name") or "Unassigned").strip()
        dom_name = (r.get("domain") or "Unspecified").strip()
        score = r.get("total_score")
        status = str(r.get("review_status") or "FINAL").upper()
        sev = str(r.get("highest_severity") or "None").upper()

        dt = r.get("created_at")
        day_key = dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else (str(dt)[:10] if dt else "Unknown")

        rep_bucket = rep_map.setdefault(rep_name, {
            "rep_name": rep_name,
            "rep_id": r.get("rep_id") or "",
            "calls": 0,
            "scores": [],
            "final_count": 0,
            "provisional_count": 0,
            "l3_count": 0,
            "l2_count": 0,
            "l1_count": 0,
            "recent_calls": [],
        })
        rep_bucket["calls"] += 1
        if score is not None:
            rep_bucket["scores"].append(int(score))
            trend_map.setdefault(day_key, []).append(int(score))
        if status == "FINAL":
            rep_bucket["final_count"] += 1
        else:
            rep_bucket["provisional_count"] += 1
        if sev == "L3":
            rep_bucket["l3_count"] += 1
        elif sev == "L2":
            rep_bucket["l2_count"] += 1
        elif sev == "L1":
            rep_bucket["l1_count"] += 1

        if len(rep_bucket["recent_calls"]) < 25:
            rep_bucket["recent_calls"].append({
                "log_id": r["id"],
                "pipeline_id": r.get("pipeline_id"),
                "course_name": r.get("course_name"),
                "customer_name": r.get("customer_name"),
                "domain": dom_name,
                "total_score": score,
                "grade": r.get("grade"),
                "highest_severity": r.get("highest_severity"),
                "review_status": status,
                "created_at": _serialize_dt(dt),
            })

        dom_bucket = domain_map.setdefault(dom_name, {"domain": dom_name, "calls": 0, "scores": []})
        dom_bucket["calls"] += 1
        if score is not None:
            dom_bucket["scores"].append(int(score))

    reps_out = []
    for bucket in rep_map.values():
        sc = bucket.pop("scores")
        bucket["avg_score"] = round(sum(sc) / len(sc), 1) if sc else 0
        reps_out.append(bucket)
    reps_out.sort(key=lambda x: (-x["calls"], -x["avg_score"]))

    domains_out = [
        {
            "domain": d["domain"],
            "calls": d["calls"],
            "avg_score": round(sum(d["scores"]) / len(d["scores"]), 1) if d["scores"] else 0,
        }
        for d in domain_map.values()
    ]
    domains_out.sort(key=lambda x: -x["calls"])

    trend_out = [
        {
            "date": day,
            "avg_score": round(sum(vals) / len(vals), 1),
            "calls": len(vals),
        }
        for day, vals in sorted(trend_map.items())
        if day != "Unknown"
    ]

    return {
        "kpis": {
            "total_calls": total_calls,
            "avg_score": avg_score,
            "final_count": final_count,
            "provisional_count": provisional_count,
            "high_sev_count": high_sev_count,
            "l3_count": l3_count,
        },
        "reps": reps_out,
        "domains": domains_out,
        "trend": trend_out,
    }


# ---------------------------------------------------------------------------
# Sales Rep Analysis Endpoints (Option A: DB by rep/week, Option B: Uploads)
# ---------------------------------------------------------------------------

class RepAnalysisRequest(BaseModel):
    rep_id: str
    rep_name: str = ""
    start_date: str  # YYYY-MM-DD (Monday of first selected week)
    num_weeks: int = Field(default=4, ge=1, le=12)


@router.get("/rep-analysis/benchmark")
def get_rep_analysis_benchmark():
    """Return active benchmark call metadata (no PII, no audio)."""
    from webapp.backend.rep_analysis_service import load_benchmark_data
    calls, _ = load_benchmark_data()
    return {
        "benchmarks": [
            {
                "label": c.get("label") or "Benchmark 1",
                "id": c.get("id"),
                "course_name": c.get("course_name"),
                "methodology_pct": c.get("methodology_pct"),
                "compliance_score": c.get("compliance_score"),
            }
            for c in calls
        ]
    }


@router.get("/rep-analysis/count")
def get_rep_analysis_count(
    rep_id: str = Query(...),
    start_date: str = Query(...),
    num_weeks: int = Query(default=4, ge=1, le=12),
):
    """Lightweight count of DB reports matching the selected rep and week window."""
    from webapp.backend.rep_analysis_service import count_rep_reports_for_period
    try:
        return count_rep_reports_for_period(
            rep_id=rep_id,
            start_date_str=start_date,
            num_weeks=num_weeks,
        )
    except Exception as exc:
        logger.warning(f"Failed to count rep reports: {exc}")
        return {"selected_count": 0, "previous_count": 0}


@router.post("/rep-analysis/by-rep")
def run_rep_analysis_by_rep(payload: RepAnalysisRequest):
    """Option A: Analyse a rep across selected Mon-Sun weeks + preceding equal window."""
    from webapp.backend.rep_analysis_service import analyse_rep_by_period
    try:
        return analyse_rep_by_period(
            rep_id=payload.rep_id,
            rep_name=payload.rep_name,
            start_date_str=payload.start_date,
            num_weeks=payload.num_weeks,
        )
    except Exception as exc:
        logger.error(f"Rep analysis (Option A) failed: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to generate rep analysis: {exc}") from exc


@router.post("/rep-analysis/by-rep-with-uploads")
async def run_rep_analysis_by_rep_with_uploads(
    rep_id: str = Form(...),
    rep_name: str = Form(""),
    start_date: str = Form(...),
    num_weeks: int = Form(4),
    files: list[UploadFile] = File(default=[]),
):
    """Option A + optional extra uploaded HTML reports merged into the analysis."""
    from webapp.backend.rep_analysis_service import analyse_rep_by_period
    extra_html_files: list[tuple[str, str]] = []
    for f in files:
        fname = f.filename or "report.html"
        if not fname.lower().endswith((".html", ".htm")):
            raise HTTPException(status_code=422, detail=f"Unsupported file '{fname}'. Upload HTML reports only.")
        raw = await f.read()
        extra_html_files.append((fname, raw.decode("utf-8", errors="ignore")))
    try:
        return analyse_rep_by_period(
            rep_id=rep_id,
            rep_name=rep_name,
            start_date_str=start_date,
            num_weeks=num_weeks,
            extra_html_files=extra_html_files,
        )
    except Exception as exc:
        logger.error(f"Rep analysis (Option A + uploads) failed: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to generate rep analysis: {exc}") from exc


@router.post("/rep-analysis/from-uploads")
async def run_rep_analysis_from_uploads(files: list[UploadFile] = File(...)):
    """Option B: Analyse one or more uploaded HTML reports (one report per rep)."""
    from webapp.backend.rep_analysis_service import analyse_uploaded_reports
    if not files:
        raise HTTPException(status_code=422, detail="Please upload at least one HTML report.")
    html_files: list[tuple[str, str]] = []
    for f in files:
        fname = f.filename or "report.html"
        if not fname.lower().endswith((".html", ".htm")):
            raise HTTPException(status_code=422, detail=f"Unsupported file '{fname}'. Upload HTML reports only.")
        raw = await f.read()
        html_files.append((fname, raw.decode("utf-8", errors="ignore")))
    try:
        return analyse_uploaded_reports(html_files)
    except Exception as exc:
        logger.error(f"Rep analysis (Option B) failed: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to analyse uploaded reports: {exc}") from exc


@router.post("/rep-analysis/pdf")
def export_rep_analysis_pdf(report: dict[str, Any], request: Request):
    """Generate and return a direct-download PDF (max 5 pages) for a Sales Rep Analysis report."""
    from webapp.backend.rep_analysis_pdf import build_rep_analysis_pdf_bytes

    base_url = (request.headers.get("origin") or str(request.base_url)).rstrip("/")
    try:
        pdf_bytes = build_rep_analysis_pdf_bytes(report, base_url=base_url)
    except Exception as exc:
        logger.error(f"Failed to render rep analysis PDF: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to generate PDF: {exc}") from exc

    rep_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", str(report.get("rep_name") or "Sales_Rep")).strip("_") or "Sales_Rep"
    filename = f"{rep_slug}_Sales_Rep_Analysis.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/rep-analysis/clip")
def get_rep_analysis_clip(
    id: str = Query(...),
    start: int = Query(0, ge=0),
    end: int = Query(60, ge=1),
):
    """Return a short audio clip (or full audio with X-Clip-Offset header) for Sales Rep Analysis."""
    from webapp.backend.rep_analysis_service import get_recording_clip

    try:
        audio_bytes, mime, offset = get_recording_clip(id, start, end)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.error(f"Failed to cut/load clip for '{id}': {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Could not load recording clip: {exc}") from exc

    return Response(
        content=audio_bytes,
        media_type=mime or "audio/mp4",
        headers={
            "X-Clip-Offset": str(offset),
            "Access-Control-Expose-Headers": "X-Clip-Offset",
        },
    )
