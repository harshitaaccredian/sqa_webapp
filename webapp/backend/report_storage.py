"""
Google Drive storage adapter for QA reports and artifacts.

Controlled by developer environment variables in `.env`:
  REPORT_STORAGE_BACKEND=db | gdrive | both   (default: db)
  GDRIVE_REPORTS_FOLDER_ID=1aTkLgWWiFE419cVEvil3XXnxaPjkuZnc
  GDRIVE_OAUTH_CLIENT_PATH=active_report_drive_saving.json
  GDRIVE_OAUTH_TOKEN_PATH=config/gdrive_oauth_token.json
  GDRIVE_OAUTH_TOKEN_JSON=<optional raw JSON string for cloud deployments>
  GDRIVE_OAUTH_EMAIL=harshita.sharma01@accredian.com

Folder layout inside GDRIVE_REPORTS_FOLDER_ID:
  index.json                    -> lightweight metadata index of all reports
  <pipeline_id>/
    metadata.json               -> full call metadata + pipeline_jobs fields + Drive file IDs
    report.html                 -> HTML report (base64 audio stripped)
    cleaned.vtt                 -> cleaned diarized transcript
    initial_stt.vtt             -> raw STT transcript
    audio.<ext>                 -> optional audio recording (<= 60 MB)
"""

from __future__ import annotations

import gc
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Optional

import httpx
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_IST = timezone(timedelta(hours=5, minutes=30))

_DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]
_DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
_DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"

_INDEX_LOCK = threading.Lock()
_BASE64_AUDIO_RE = re.compile(
    r"data:audio/[^;\"'\s)]+;base64,[A-Za-z0-9+/=\s]+",
    re.IGNORECASE,
)


def get_storage_backend() -> str:
    """Return configured backend: 'db' (default), 'gdrive', or 'both'."""
    val = (os.environ.get("REPORT_STORAGE_BACKEND") or "db").strip().lower()
    if val in ("db", "gdrive", "both"):
        return val
    return "db"


def get_gdrive_folder_id() -> str:
    return (os.environ.get("GDRIVE_REPORTS_FOLDER_ID") or "1aTkLgWWiFE419cVEvil3XXnxaPjkuZnc").strip()


def _oauth_client_path() -> Path:
    raw = (os.environ.get("GDRIVE_OAUTH_CLIENT_PATH") or "active_report_drive_saving.json").strip()
    p = Path(raw)
    return p if p.is_absolute() else (_PROJECT_ROOT / p)


def _oauth_token_path() -> Path:
    raw = (os.environ.get("GDRIVE_OAUTH_TOKEN_PATH") or "config/gdrive_oauth_token.json").strip()
    p = Path(raw)
    return p if p.is_absolute() else (_PROJECT_ROOT / p)


def load_oauth_client_config() -> dict[str, Any]:
    env_json = (os.environ.get("GDRIVE_OAUTH_CLIENT_JSON") or "").strip()
    if env_json:
        return json.loads(env_json)
    p = _oauth_client_path()
    if not p.exists():
        raise RuntimeError(f"Google Drive OAuth client file not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def get_drive_credentials() -> Credentials:
    """
    Load OAuth user credentials (from GDRIVE_OAUTH_TOKEN_JSON or token file)
    and refresh automatically if expired.
    """
    token_info: Optional[dict[str, Any]] = None
    env_json = (os.environ.get("GDRIVE_OAUTH_TOKEN_JSON") or "").strip()
    if env_json:
        token_info = json.loads(env_json)
    else:
        tp = _oauth_token_path()
        if tp.exists():
            token_info = json.loads(tp.read_text(encoding="utf-8"))

    if not token_info:
        raise RuntimeError(
            "Google Drive OAuth token not configured yet. "
            "Run `python3 scripts/authorize_gdrive.py` or visit `/api/storage/gdrive/auth-url` "
            "and sign in with harshita.sharma01@accredian.com."
        )

    creds = Credentials.from_authorized_user_info(token_info, scopes=_DRIVE_SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        if not env_json:
            tp = _oauth_token_path()
            tp.parent.mkdir(parents=True, exist_ok=True)
            tp.write_text(creds.to_json(), encoding="utf-8")
    return creds


def is_gdrive_authorized() -> bool:
    try:
        creds = get_drive_credentials()
        return bool(creds and creds.valid)
    except Exception:
        return False


def _auth_headers() -> dict[str, str]:
    creds = get_drive_credentials()
    return {"Authorization": f"Bearer {creds.token}"}


# ---------------------------------------------------------------------------
# Low-level Drive v3 REST helpers
# ---------------------------------------------------------------------------

def _find_child(parent_id: str, name: str, mime_type: Optional[str] = None) -> Optional[dict[str, Any]]:
    escaped_name = name.replace("'", "\\'")
    q_parts = [f"'{parent_id}' in parents", f"name = '{escaped_name}'", "trashed = false"]
    if mime_type:
        q_parts.append(f"mimeType = '{mime_type}'")
    params = {
        "q": " and ".join(q_parts),
        "fields": "files(id, name, mimeType, modifiedTime)",
        "pageSize": 10,
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(_DRIVE_FILES_URL, headers=_auth_headers(), params=params)
        resp.raise_for_status()
        files = resp.json().get("files") or []
        return files[0] if files else None


def _ensure_subfolder(parent_id: str, name: str) -> str:
    existing = _find_child(parent_id, name, mime_type="application/vnd.google-apps.folder")
    if existing:
        return existing["id"]
    payload = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [parent_id],
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            _DRIVE_FILES_URL,
            headers={**_auth_headers(), "Content-Type": "application/json"},
            params={"supportsAllDrives": "true", "fields": "id"},
            json=payload,
        )
        resp.raise_for_status()
        file_id = resp.json()["id"]
    del body
    gc.collect()
    return file_id


def _upload_or_update_file(
    parent_id: str,
    filename: str,
    data: bytes,
    mime_type: str,
) -> str:
    """Create or overwrite a file in `parent_id` using multipart upload. Returns file_id."""
    existing = _find_child(parent_id, filename)
    boundary = "----AccredianDriveBoundary9f8e7d"
    meta = {"name": filename, "mimeType": mime_type}
    if not existing:
        meta["parents"] = [parent_id]

    body = (
        f"--{boundary}\r\n"
        f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(meta)}\r\n"
        f"--{boundary}\r\n"
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")

    headers = {
        **_auth_headers(),
        "Content-Type": f"multipart/related; boundary={boundary}",
    }
    params = {"uploadType": "multipart", "supportsAllDrives": "true", "fields": "id"}

    with httpx.Client(timeout=httpx.Timeout(300.0, connect=30.0)) as client:
        if existing:
            resp = client.patch(
                f"{_DRIVE_UPLOAD_URL}/{existing['id']}",
                headers=headers,
                params=params,
                content=body,
            )
        else:
            resp = client.post(
                _DRIVE_UPLOAD_URL,
                headers=headers,
                params=params,
                content=body,
            )
        resp.raise_for_status()
        file_id = resp.json()["id"]
    del body
    gc.collect()
    return file_id


def download_drive_file_bytes(file_id: str) -> bytes:
    with httpx.Client(timeout=httpx.Timeout(300.0, connect=30.0)) as client:
        resp = client.get(
            f"{_DRIVE_FILES_URL}/{file_id}",
            headers=_auth_headers(),
            params={"alt": "media", "supportsAllDrives": "true"},
        )
        resp.raise_for_status()
        return resp.content


def download_drive_file_text(file_id: str) -> str:
    return download_drive_file_bytes(file_id).decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Index management (index.json at root of GDRIVE_REPORTS_FOLDER_ID)
# ---------------------------------------------------------------------------

def _load_index() -> list[dict[str, Any]]:
    folder_id = get_gdrive_folder_id()
    f = _find_child(folder_id, "index.json")
    if not f:
        return []
    try:
        raw = download_drive_file_text(f["id"])
        data = json.loads(raw)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("reports"), list):
            return data["reports"]
    except Exception as exc:
        logger.warning(f"Could not parse Drive index.json: {exc}")
    return []


def _upsert_index_entry(entry: dict[str, Any]) -> None:
    folder_id = get_gdrive_folder_id()
    with _INDEX_LOCK:
        rows = _load_index()
        key = entry.get("pipeline_id") or entry.get("id")
        replaced = False
        for i, r in enumerate(rows):
            if (r.get("pipeline_id") or r.get("id")) == key:
                rows[i] = entry
                replaced = True
                break
        if not replaced:
            rows.insert(0, entry)
        # Keep sorted newest first
        rows.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        _upload_or_update_file(
            folder_id,
            "index.json",
            json.dumps({"reports": rows}, indent=2, default=str).encode("utf-8"),
            "application/json",
        )


# ---------------------------------------------------------------------------
# Public Save / List / Artifact APIs
# ---------------------------------------------------------------------------

def save_report_to_drive(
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
    pipeline_job_meta: Optional[dict[str, Any]] = None,
) -> Optional[str]:
    """Save a QA report + artifacts into Google Drive and update index.json."""
    folder_id = get_gdrive_folder_id()
    report_node = report_data.get("report") or {}
    rubric = report_node.get("rubric_assessment") or {}
    incidents = report_node.get("incidents") or []

    key_id = pipeline_id or report_data.get("id") or datetime.now(_IST).strftime("%Y%m%d_%H%M%S")
    call_folder_id = _ensure_subfolder(folder_id, str(key_id))

    # Preserve full HTML (including embedded base64 audio) when possible; if the large HTML
    # upload fails (e.g. Render memory/network timeout), fall back to uploading HTML without
    # the inline base64 audio (audio is still uploaded separately below).
    full_html = report_html_content or ""
    safe_html_name = html_filename or f"report_{str(key_id)[:8]}.report.html"
    html_file_id = None
    if full_html:
        try:
            html_file_id = _upload_or_update_file(
                call_folder_id,
                safe_html_name,
                full_html.encode("utf-8"),
                "text/html",
            )
        except Exception as html_exc:
            stripped_html = re.sub(
                r"data:audio/[^;\"'\s)]+;base64,[A-Za-z0-9+/=\s]+",
                "",
                full_html,
            )
            if len(stripped_html) < len(full_html):
                logger.warning(
                    f"Full HTML upload failed for '{key_id}' ({html_exc}); retrying without inline base64 audio."
                )
                html_file_id = _upload_or_update_file(
                    call_folder_id,
                    safe_html_name,
                    stripped_html.encode("utf-8"),
                    "text/html",
                )
            else:
                raise

    vtt_file_id = None
    safe_vtt_name = cleaned_vtt_filename or f"call_{str(key_id)[:8]}.cleaned.vtt"
    if cleaned_vtt_content:
        vtt_file_id = _upload_or_update_file(
            call_folder_id,
            safe_vtt_name,
            cleaned_vtt_content.encode("utf-8"),
            "text/vtt",
        )

    stt_file_id = None
    safe_stt_name = initial_stt_filename or f"call_{str(key_id)[:8]}.transcript.vtt"
    if initial_stt_content:
        stt_file_id = _upload_or_update_file(
            call_folder_id,
            safe_stt_name,
            initial_stt_content.encode("utf-8"),
            "text/vtt" if safe_stt_name.endswith(".vtt") else "text/plain",
        )

    audio_file_id = None
    if audio_bytes:
        safe_aud_name = audio_filename or f"recording_{str(key_id)[:8]}.mp3"
        audio_file_id = _upload_or_update_file(
            call_folder_id,
            safe_aud_name,
            bytes(audio_bytes),
            audio_mime_type or "audio/mpeg",
        )

    now_iso = datetime.now(_IST).isoformat()
    total_score = report_data.get("total_score")
    if total_score is None and isinstance(rubric, dict):
        total_score = rubric.get("total_score")
    grade = report_data.get("grade") or (rubric.get("grade") if isinstance(rubric, dict) else None)
    review_status = str(report_data.get("review_status") or "FINAL").upper()

    existing_entry = find_drive_entry(str(key_id)) or {}
    existing_files = existing_entry.get("drive_files") or {}
    if not vtt_file_id and existing_files.get("cleaned_vtt"):
        vtt_file_id = existing_files.get("cleaned_vtt")
        safe_vtt_name = existing_entry.get("cleaned_vtt_filename") or safe_vtt_name
    if not stt_file_id and existing_files.get("initial_stt"):
        stt_file_id = existing_files.get("initial_stt")
        safe_stt_name = existing_entry.get("initial_stt_filename") or safe_stt_name
    if not audio_file_id and existing_files.get("audio"):
        audio_file_id = existing_files.get("audio")
        audio_filename = audio_filename or existing_entry.get("audio_filename")
        audio_mime_type = audio_mime_type or existing_entry.get("audio_mime_type")

    pj = pipeline_job_meta or {}
    meta_record = {
        "id": str(key_id),
        "pipeline_id": pipeline_id or str(key_id),
        "call_id": report_data.get("call_id"),
        "sales_rep_name": report_data.get("sales_rep_name"),
        "rep_id": rep_id or report_data.get("sales_rep_id"),
        "customer_name": report_data.get("customer_name"),
        "course_name": report_data.get("course_name"),
        "course_institute": report_data.get("course_institute"),
        "domain": domain or report_data.get("domain"),
        "total_score": int(total_score) if total_score is not None else None,
        "grade": grade,
        "highest_severity": pj.get("highest_severity") or report_data.get("highest_severity"),
        "incident_count": (
            report_data.get("incident_count")
            if report_data.get("incident_count") is not None
            else len(incidents)
        ),
        "call_duration": report_data.get("call_duration"),
        "review_status": review_status,
        "reviewed_by": report_data.get("reviewed_by"),
        "html_filename": safe_html_name,
        "cleaned_vtt_filename": safe_vtt_name,
        "initial_stt_filename": safe_stt_name,
        "audio_filename": audio_filename or report_data.get("call_recording_file"),
        "audio_mime_type": audio_mime_type,
        "has_html": bool(html_file_id),
        "has_cleaned_vtt": bool(vtt_file_id),
        "has_initial_stt": bool(stt_file_id),
        "has_audio": bool(audio_file_id),
        "drive_folder_id": call_folder_id,
        "drive_files": {
            "html": html_file_id,
            "cleaned_vtt": vtt_file_id,
            "initial_stt": stt_file_id,
            "audio": audio_file_id,
        },
        # PipelineJob analytics fields used by Sales Rep Analysis
        "call_type": pj.get("call_type") or report_data.get("call_type"),
        "trust_stage": pj.get("trust_stage") or report_data.get("trust_stage"),
        "methodology_score": pj.get("methodology_score"),
        "compliance_score": pj.get("compliance_score"),
        "pillars": pj.get("pillars"),
        "rep_talk_ratio_pct": pj.get("rep_talk_ratio_pct"),
        "speakers_separated": pj.get("speakers_separated"),
        "duration_seconds": pj.get("duration_seconds"),
        "incidents": pj.get("incidents") or incidents,
        "created_at": pj.get("created_at") or now_iso,
        "updated_at": now_iso,
    }

    _upload_or_update_file(
        call_folder_id,
        "metadata.json",
        json.dumps(meta_record, indent=2, default=str).encode("utf-8"),
        "application/json",
    )
    _upsert_index_entry(meta_record)
    return str(key_id)


def list_drive_report_logs(
    *,
    search: str = "",
    review_status: str = "ALL",
    domain: str = "ALL",
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    rows = _load_index()
    out = []
    q = (search or "").strip().lower()
    for r in rows:
        if review_status and review_status != "ALL":
            if str(r.get("review_status") or "").upper() != review_status.upper():
                continue
        if domain and domain != "ALL":
            if str(r.get("domain") or "") != domain:
                continue
        if q:
            hay = " ".join(
                str(r.get(k) or "")
                for k in ("sales_rep_name", "customer_name", "course_name", "call_id", "pipeline_id", "rep_id")
            ).lower()
            if q not in hay:
                continue
        out.append(r)
    return out[offset: offset + limit]


def find_drive_entry(log_or_pipeline_id: str) -> Optional[dict[str, Any]]:
    rows = _load_index()
    for r in rows:
        if r.get("id") == log_or_pipeline_id or r.get("pipeline_id") == log_or_pipeline_id:
            return r
    return None


def fetch_drive_artifact(
    log_or_pipeline_id: str,
    artifact_type: str,
) -> tuple[Optional[str | bytes], Optional[str], Optional[str]]:
    entry = find_drive_entry(log_or_pipeline_id)
    if not entry:
        return None, None, None
    files = entry.get("drive_files") or {}
    file_id = files.get(artifact_type)
    if not file_id:
        return None, None, None

    if artifact_type == "html":
        return (
            download_drive_file_text(file_id),
            entry.get("html_filename") or f"report_{log_or_pipeline_id[:8]}.report.html",
            "text/html",
        )
    if artifact_type == "cleaned_vtt":
        return (
            download_drive_file_text(file_id),
            entry.get("cleaned_vtt_filename") or f"call_{log_or_pipeline_id[:8]}.cleaned.vtt",
            "text/vtt",
        )
    if artifact_type == "initial_stt":
        fname = entry.get("initial_stt_filename") or f"call_{log_or_pipeline_id[:8]}.transcript.vtt"
        return (
            download_drive_file_text(file_id),
            fname,
            "text/vtt" if fname.endswith(".vtt") else "text/plain",
        )
    if artifact_type == "audio":
        fname = entry.get("audio_filename") or f"recording_{log_or_pipeline_id[:8]}.mp3"
        return (
            download_drive_file_bytes(file_id),
            fname,
            entry.get("audio_mime_type") or "audio/mpeg",
        )
    raise ValueError(f"Unsupported artifact_type: {artifact_type}")


def delete_drive_report(log_or_pipeline_id: str) -> bool:
    """Trash a call's Drive folder and remove it from index.json."""
    folder_id = get_gdrive_folder_id()
    removed = False
    with _INDEX_LOCK:
        rows = _load_index()
        kept: list[dict[str, Any]] = []
        target_folder: Optional[str] = None
        for r in rows:
            if r.get("id") == log_or_pipeline_id or r.get("pipeline_id") == log_or_pipeline_id:
                target_folder = r.get("drive_folder_id") or target_folder
                removed = True
            else:
                kept.append(r)

        if target_folder:
            try:
                with httpx.Client(timeout=30.0) as client:
                    client.patch(
                        f"{_DRIVE_FILES_URL}/{target_folder}",
                        headers={**_auth_headers(), "Content-Type": "application/json"},
                        params={"supportsAllDrives": "true"},
                        json={"trashed": True},
                    )
            except Exception as exc:
                logger.warning(f"Failed to trash Drive folder '{target_folder}': {exc}")

        if removed:
            _upload_or_update_file(
                folder_id,
                "index.json",
                json.dumps({"reports": kept}, indent=2, default=str).encode("utf-8"),
                "application/json",
            )
    return removed
