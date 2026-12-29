"""
Google Sheet & Google Drive Recording Picker Service.

Fetches timestamped form responses (matching the Sales Order Punch-In Form schema),
filters submissions by Year and Date, extracts Google Drive recording links from
Column K, and downloads the chosen recording for pipeline processing.

Authentication strategy:
  1. Google Service Account JSON (from Streamlit secrets or env var / file path)
     for private Google Sheets & Drive files (`spreadsheets.readonly`, `drive.readonly`).
  2. Automatic fallback to public Google Sheets CSV export & public Google Drive
     download (including Drive's large-file confirmation flow).
  3. Optional fallback to a local `.xlsx` test workbook when no Google Sheet URL/ID
     is configured.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import urllib.parse
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LOCAL_TEST_XLSX = _PROJECT_ROOT / "[Test Sheet] Sales Order Punch-In Form  (Responses).xlsx"
DEFAULT_SHEET_TAB = "Form Responses 1"

_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]

_MIME_EXT_MAP = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/m4a": ".m4a",
    "video/mp4": ".mp4",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/flac": ".flac",
    "audio/x-flac": ".flac",
    "audio/webm": ".webm",
    "video/webm": ".webm",
    "text/vtt": ".vtt",
    "application/x-subrip": ".srt",
    "text/plain": ".txt",
    "application/json": ".json",
}


# ---------------------------------------------------------------------------
# Configuration & Credential Helpers
# ---------------------------------------------------------------------------

_ENV_LOADED = False


def _ensure_env_loaded() -> None:
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(_PROJECT_ROOT / ".env")
    except Exception:
        pass
    _ENV_LOADED = True


def _get_secret_or_env(key: str) -> Any:
    """Read a config key from os.environ first, then st.secrets if running in Streamlit."""
    _ensure_env_loaded()
    val = os.environ.get(key)
    if val is not None and str(val).strip() != "":
        return val
    try:
        import streamlit as st
        if key in st.secrets:
            return st.secrets[key]
    except Exception:
        pass
    return None


def get_configured_sheet_source() -> tuple[Optional[str], str]:
    """
    Return (sheet_url_or_id, tab_name) from environment or Streamlit secrets.
    """
    sheet_ref = (
        _get_secret_or_env("PUNCHIN_SHEET_URL")
        or _get_secret_or_env("PUNCHIN_SHEET_ID")
        or _get_secret_or_env("GOOGLE_SHEET_URL")
        or _get_secret_or_env("GOOGLE_SHEET_ID")
    )
    tab_name = _get_secret_or_env("PUNCHIN_SHEET_TAB") or DEFAULT_SHEET_TAB
    return (str(sheet_ref).strip() if sheet_ref else None), str(tab_name).strip()


def extract_sheet_id(url_or_id: str) -> tuple[Optional[str], Optional[str]]:
    """
    Extract (spreadsheet_id, optional_gid) from a Google Sheets URL or raw ID.
    """
    raw = (url_or_id or "").strip()
    if not raw:
        return None, None

    gid_match = re.search(r"[?#&]gid=(\d+)", raw)
    gid = gid_match.group(1) if gid_match else None

    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]{15,})", raw)
    if m:
        return m.group(1), gid

    if re.fullmatch(r"[a-zA-Z0-9_-]{15,}", raw):
        return raw, gid

    return None, gid


def _normalize_sa_dict(info: dict[str, Any]) -> dict[str, Any]:
    out = dict(info)
    pk = out.get("private_key")
    if isinstance(pk, str) and "\\n" in pk:
        out["private_key"] = pk.replace("\\n", "\n")
    if not out.get("token_uri"):
        out["token_uri"] = "https://oauth2.googleapis.com/token"
    return out


def _load_service_account_info() -> Optional[dict[str, Any]]:
    """Locate Google Service Account JSON dict from Streamlit secrets, env, or file."""
    try:
        from dotenv import load_dotenv
        load_dotenv(_PROJECT_ROOT / ".env")
    except Exception:
        pass

    # 1. Explicit structured secrets / JSON strings
    for key in ("gcp_service_account", "GOOGLE_SERVICE_ACCOUNT_JSON"):
        val = _get_secret_or_env(key)
        if not val:
            continue
        if isinstance(val, dict) or hasattr(val, "to_dict"):
            return _normalize_sa_dict(dict(val))
        if isinstance(val, str):
            s = val.strip()
            if s.startswith("{"):
                try:
                    return _normalize_sa_dict(json.loads(s))
                except Exception as exc:
                    logger.warning(f"Invalid JSON in {key}: {exc}")
            elif os.path.isfile(s):
                try:
                    return _normalize_sa_dict(json.loads(Path(s).read_text(encoding="utf-8")))
                except Exception as exc:
                    logger.warning(f"Failed reading service account file '{s}': {exc}")

    # 2. GOOGLE_APPLICATION_CREDENTIALS (path or inline JSON)
    gac = _get_secret_or_env("GOOGLE_APPLICATION_CREDENTIALS")
    if gac:
        if isinstance(gac, dict) or hasattr(gac, "to_dict"):
            return _normalize_sa_dict(dict(gac))
        s = str(gac).strip()
        if s.startswith("{"):
            try:
                return _normalize_sa_dict(json.loads(s))
            except Exception:
                pass
        else:
            p = Path(s)
            if not p.is_absolute():
                p = _PROJECT_ROOT / s
            if p.is_file():
                try:
                    return _normalize_sa_dict(json.loads(p.read_text(encoding="utf-8")))
                except Exception as exc:
                    logger.warning(f"Failed reading GOOGLE_APPLICATION_CREDENTIALS '{p}': {exc}")

    # 3. Individual service account fields in .env or top-level secrets.toml
    sa_email = _get_secret_or_env("client_email")
    sa_key = _get_secret_or_env("private_key")
    if sa_email and sa_key:
        return _normalize_sa_dict({
            "type": _get_secret_or_env("type") or "service_account",
            "project_id": _get_secret_or_env("project_id") or "",
            "private_key_id": _get_secret_or_env("private_key_id") or "",
            "private_key": str(sa_key),
            "client_email": str(sa_email).strip(),
            "client_id": _get_secret_or_env("client_id") or "",
            "auth_uri": _get_secret_or_env("auth_uri") or "https://accounts.google.com/o/oauth2/auth",
            "token_uri": _get_secret_or_env("token_uri") or "https://oauth2.googleapis.com/token",
        })

    return None


def _get_google_access_token() -> Optional[str]:
    """Return a fresh OAuth2 Bearer token from Service Account credentials, or None."""
    info = _load_service_account_info()
    if not info:
        return None
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_info(info, scopes=_SCOPES)
        creds.refresh(Request())
        return creds.token
    except Exception as exc:
        logger.warning(f"Could not obtain Google Service Account access token: {exc}")
        return None


# ---------------------------------------------------------------------------
# Link & Timestamp Parsing
# ---------------------------------------------------------------------------

def extract_drive_file_id(url: str) -> Optional[str]:
    """
    Extract Google Drive file ID from common Drive link variants, including minor
    form-submission typos like '://drivehttps.google.com/open?id=...'.
    """
    s = (url or "").strip()
    if not s:
        return None

    # Normalize typos such as '://drivehttps.google.com/...'
    s = s.replace("://drivehttps.google.com", "https://drive.google.com")
    if "drive" not in s.lower() and "docs.google.com" not in s.lower():
        return None

    # ?id=FILE_ID or &id=FILE_ID
    m = re.search(r"[?&]id=([a-zA-Z0-9_-]{15,})", s)
    if m:
        return m.group(1)

    # /file/d/FILE_ID or /d/FILE_ID
    m = re.search(r"/(?:file/)?d/([a-zA-Z0-9_-]{15,})", s)
    if m:
        return m.group(1)

    return None


def extract_drive_links(raw_cell: Any) -> list[dict[str, Any]]:
    """
    Parse Column K (which may hold multiple comma/newline-separated Drive links)
    into a list of recording dicts with unique file_id, canonical URL, and ordinal index.
    """
    if not raw_cell:
        return []
    text = str(raw_cell).strip()
    if not text:
        return []

    raw_parts = [p.strip() for p in re.split(r"[\n,]+", text) if p.strip()]
    valid_links: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for part in raw_parts:
        # Also handle whitespace-separated URLs inside one comma segment
        subparts = re.split(r"\s+", part)
        for sp in subparts:
            fid = extract_drive_file_id(sp)
            if fid and fid not in seen_ids:
                seen_ids.add(fid)
                valid_links.append({
                    "file_id": fid,
                    "url": f"https://drive.google.com/open?id={fid}",
                    "raw_url": sp,
                })

    total = len(valid_links)
    for idx, item in enumerate(valid_links, 1):
        item["index"] = idx
        item["total"] = total

    return valid_links


def _detect_slash_day_first(raw_values: list[Any]) -> bool:
    """
    Inspect string timestamps containing slashes to infer DD/MM/YYYY vs MM/DD/YYYY.
    Defaults to False (US MM/DD/YYYY, which is Google Forms' standard export format).
    """
    for val in raw_values:
        if isinstance(val, str):
            m = re.match(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\b", val)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                if a > 12 and b <= 12:
                    return True
                if b > 12 and a <= 12:
                    return False
    return False


def parse_sheet_timestamp(val: Any, *, day_first: bool = False) -> Optional[datetime]:
    """Parse a datetime object, Excel/Sheets serial number, or timestamp string."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, date):
        return datetime(val.year, val.month, val.day)
    if isinstance(val, (int, float)):
        # Google Sheets / Excel serial date (epoch 1899-12-30)
        try:
            if 20000 < float(val) < 100000:
                return datetime(1899, 12, 30) + timedelta(days=float(val))
        except Exception:
            pass
        return None

    s = str(val).strip()
    if not s:
        return None

    # ISO format fast path
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        pass

    slash_fmts_us = ["%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y"]
    slash_fmts_eu = ["%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"]
    other_fmts = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
    ]
    ordered = (slash_fmts_eu + slash_fmts_us + other_fmts) if day_first else (slash_fmts_us + slash_fmts_eu + other_fmts)
    for fmt in ordered:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _map_header_indices(headers: list[Any]) -> dict[str, int]:
    """Resolve column indices by header text, with Google Form Responses 1 fallbacks."""
    norm = [str(h or "").strip().lower() for h in headers]

    def _find(pred) -> Optional[int]:
        for idx, h in enumerate(norm):
            if pred(h):
                return idx
        return None

    ts_idx = _find(lambda h: h == "timestamp")
    cust_idx = _find(lambda h: h.startswith("customer name"))
    prog_idx = _find(lambda h: h.startswith("program name"))
    rec_idx = _find(lambda h: "call recordings" in h or "recording" in h)
    rep_idx = _find(lambda h: h == "your name" or "sales rep" in h)
    tl_idx = _find(lambda h: h.startswith("team lead"))

    return {
        "timestamp": ts_idx if ts_idx is not None else 0,
        "customer_name": cust_idx if cust_idx is not None else 1,
        "program_name": prog_idx if prog_idx is not None else 6,
        "recordings": rec_idx if rec_idx is not None else 10,
        "sales_rep_name": rep_idx if rep_idx is not None else 24,
        "team_lead": tl_idx if tl_idx is not None else 25,
    }


def _normalize_rows(raw_rows: list[list[Any]]) -> list[dict[str, Any]]:
    """Convert raw 2D sheet rows (header + data) into normalized recording entry dicts."""
    if not raw_rows or len(raw_rows) < 2:
        return []

    headers = list(raw_rows[0])
    col_map = _map_header_indices(headers)
    ts_col = col_map["timestamp"]

    raw_ts_values = [r[ts_col] if len(r) > ts_col else None for r in raw_rows[1:]]
    day_first = _detect_slash_day_first(raw_ts_values)

    def _cell(row: list[Any], idx: int) -> Any:
        return row[idx] if 0 <= idx < len(row) else None

    entries: list[dict[str, Any]] = []
    for row_num, row in enumerate(raw_rows[1:], start=2):
        ts_dt = parse_sheet_timestamp(_cell(row, ts_col), day_first=day_first)
        if ts_dt is None:
            continue

        recordings = extract_drive_links(_cell(row, col_map["recordings"]))
        if not recordings:
            continue

        cust = str(_cell(row, col_map["customer_name"]) or "").strip()
        prog = str(_cell(row, col_map["program_name"]) or "").strip()
        rep = str(_cell(row, col_map["sales_rep_name"]) or "").strip()
        tl = str(_cell(row, col_map["team_lead"]) or "").strip()

        entries.append({
            "row_number": row_num,
            "timestamp": ts_dt,
            "year": ts_dt.year,
            "date": ts_dt.date(),
            "time_str": ts_dt.strftime("%H:%M"),
            "customer_name": cust,
            "program_name": prog,
            "sales_rep_name": rep,
            "team_lead": tl,
            "recordings": recordings,
        })

    # Sort newest first
    entries.sort(key=lambda e: e["timestamp"], reverse=True)
    return entries


# ---------------------------------------------------------------------------
# Sheet Loaders (Google Sheets API v4 -> Public CSV -> Local .xlsx fallback)
# ---------------------------------------------------------------------------

def _fetch_google_sheet_api(sheet_id: str, tab_name: str, token: str) -> list[list[Any]]:
    range_name = f"'{tab_name}'!A:AZ" if " " in tab_name else f"{tab_name}!A:AZ"
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{urllib.parse.quote(range_name)}"
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, headers=headers)
        if resp.status_code != 200:
            raise RuntimeError(f"Google Sheets API error [{resp.status_code}]: {resp.text[:300]}")
        payload = resp.json()
        return payload.get("values") or []


def _fetch_google_sheet_csv(
    sheet_id: str,
    tab_name: str,
    gid: Optional[str] = None,
    token: Optional[str] = None,
) -> list[list[Any]]:
    urls = [
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(tab_name)}"
    ]
    if gid:
        urls.append(f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}")
    else:
        urls.append(f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv")

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    last_err = None
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        for u in urls:
            try:
                resp = client.get(u, headers=headers)
                ct = (resp.headers.get("content-type") or "").lower()
                if resp.status_code == 200 and "text/html" not in ct and not resp.text.lstrip().startswith("<!DOCTYPE"):
                    reader = csv.reader(io.StringIO(resp.text))
                    rows = list(reader)
                    if rows:
                        return rows
                last_err = f"HTTP {resp.status_code} ({ct})"
            except Exception as exc:
                last_err = str(exc)

    raise RuntimeError(
        f"Could not read Google Sheet ({last_err}). "
        "If the sheet is private, share it with your Service Account email or configure credentials."
    )


def _fetch_local_xlsx(xlsx_path: Path, tab_name: str = DEFAULT_SHEET_TAB) -> list[list[Any]]:
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        sheet_name = tab_name if tab_name in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sheet_name]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        return rows
    finally:
        wb.close()


def fetch_punchin_entries(
    *,
    sheet_url_or_id: Optional[str] = None,
    tab_name: Optional[str] = None,
    local_xlsx_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """
    Fetch and normalize Sales Order Punch-In Form rows with Drive recording links.

    Returns:
      {
        "source": "google_sheet_api" | "google_sheet_csv" | "local_xlsx" | "none",
        "source_label": str,
        "entries": list[dict],
        "warnings": list[str],
      }
    """
    cfg_url, cfg_tab = get_configured_sheet_source()
    effective_ref = (sheet_url_or_id or "").strip() or cfg_url
    effective_tab = (tab_name or "").strip() or cfg_tab or DEFAULT_SHEET_TAB
    warnings: list[str] = []

    if effective_ref:
        sheet_id, gid = extract_sheet_id(effective_ref)
        if not sheet_id:
            raise ValueError(f"Invalid Google Sheet URL or ID: {effective_ref}")

        token = _get_google_access_token()
        api_err_msg = None
        if token:
            try:
                raw_rows = _fetch_google_sheet_api(sheet_id, effective_tab, token)
                entries = _normalize_rows(raw_rows)
                return {
                    "source": "google_sheet_api",
                    "source_label": f"Live Google Sheet (Service Account · {effective_tab})",
                    "entries": entries,
                    "warnings": warnings,
                }
            except Exception as api_exc:
                api_err_msg = str(api_exc)
                logger.info(f"Sheets API v4 unavailable for '{sheet_id}'; trying authenticated CSV export.")

            # Authenticated CSV export via OAuth2 Bearer token (works even if Sheets API v4 isn't enabled on GCP)
            try:
                raw_rows = _fetch_google_sheet_csv(sheet_id, effective_tab, gid=gid, token=token)
                entries = _normalize_rows(raw_rows)
                return {
                    "source": "google_sheet_csv_auth",
                    "source_label": f"Live Google Sheet (Service Account CSV · {effective_tab})",
                    "entries": entries,
                    "warnings": warnings,
                }
            except Exception as auth_csv_exc:
                api_err_msg = f"{api_err_msg} | Authenticated CSV failed: {auth_csv_exc}"

        try:
            raw_rows = _fetch_google_sheet_csv(sheet_id, effective_tab, gid=gid)
        except Exception as csv_exc:
            if api_err_msg:
                raise RuntimeError(
                    f"Service Account access failed: {api_err_msg} | Public CSV fallback failed: {csv_exc}"
                ) from csv_exc
            raise

        entries = _normalize_rows(raw_rows)
        return {
            "source": "google_sheet_csv",
            "source_label": f"Live Google Sheet (Public Link · {effective_tab})",
            "entries": entries,
            "warnings": warnings,
        }

    # Local Excel test fallback if no live Google Sheet URL/ID is configured
    xlsx_candidate = Path(local_xlsx_path) if local_xlsx_path else DEFAULT_LOCAL_TEST_XLSX
    if xlsx_candidate.exists():
        raw_rows = _fetch_local_xlsx(xlsx_candidate, tab_name=effective_tab)
        entries = _normalize_rows(raw_rows)
        return {
            "source": "local_xlsx",
            "source_label": f"Local Sheet ({xlsx_candidate.name})",
            "entries": entries,
            "warnings": warnings,
        }

    return {
        "source": "none",
        "source_label": "Not configured",
        "entries": [],
        "warnings": ["No Google Sheet URL/ID configured (set PUNCHIN_SHEET_URL in .env or Streamlit Secrets)."],
    }


# ---------------------------------------------------------------------------
# Google Drive Recording Downloader
# ---------------------------------------------------------------------------

def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", (name or "").strip())
    return cleaned or "drive_recording"


def _filename_from_content_disposition(header_val: Optional[str]) -> Optional[str]:
    if not header_val:
        return None
    m_star = re.search(r"filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;]+)", header_val)
    if m_star:
        return _sanitize_filename(urllib.parse.unquote(m_star.group(1).strip(' "\'')))
    m_std = re.search(r'filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;]+)', header_val)
    if m_std:
        raw = m_std.group(1) or m_std.group(2)
        return _sanitize_filename(raw.strip(' "\''))
    return None


def _infer_ext_from_bytes_or_mime(head_bytes: bytes, mime_type: Optional[str]) -> str:
    if mime_type:
        base_mime = mime_type.split(";")[0].strip().lower()
        if base_mime in _MIME_EXT_MAP:
            return _MIME_EXT_MAP[base_mime]

    if head_bytes.startswith(b"ID3") or (len(head_bytes) >= 2 and head_bytes[0] == 0xFF and (head_bytes[1] & 0xE0) == 0xE0):
        return ".mp3"
    if len(head_bytes) >= 12 and head_bytes[4:8] == b"ftyp":
        return ".m4a"
    if head_bytes.startswith(b"RIFF") and b"WAVE" in head_bytes[:16]:
        return ".wav"
    if head_bytes.startswith(b"OggS"):
        return ".ogg"
    if head_bytes.startswith(b"fLaC"):
        return ".flac"
    if head_bytes.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm"
    if head_bytes.lstrip().startswith(b"WEBVTT"):
        return ".vtt"
    return ".m4a"


def _extract_drive_confirm_url(html_text: str, file_id: str) -> Optional[str]:
    """Parse Google Drive virus-scan warning HTML to find the actual download URL."""
    # Newer Drive usercontent form: <form id="download-form" action="https://drive.usercontent.google.com/download" ...>
    form_match = re.search(r'<form[^>]+action="([^"]+)"[^>]*>(.*?)</form>', html_text, re.DOTALL | re.IGNORECASE)
    if form_match:
        action = form_match.group(1).replace("&amp;", "&")
        if "/signin" not in action and "ServiceLogin" not in action and action.startswith("http"):
            body = form_match.group(2)
            inputs = dict(re.findall(r'<input[^>]+name="([^"]+)"[^>]+value="([^"]*)"', body, re.IGNORECASE))
            if inputs:
                qs = urllib.parse.urlencode(inputs)
                sep = "&" if "?" in action else "?"
                return f"{action}{sep}{qs}"

    # Legacy confirm token in href/js
    m = re.search(r'confirm=([0-9A-Za-z_-]+)', html_text)
    if m:
        return f"https://drive.google.com/uc?export=download&confirm={m.group(1)}&id={file_id}"

    return None


def download_drive_recording(
    url_or_id: str,
    dest_dir: Path | str,
    *,
    preferred_name: Optional[str] = None,
) -> Path:
    """
    Download a recording from Google Drive into `dest_dir` and return its local Path.

    Tries Service Account Drive API v3 first when credentials exist, with automatic
    fallback to public Drive download (handling Drive's large-file confirm interstitial).
    """
    file_id = extract_drive_file_id(url_or_id)
    if not file_id and re.fullmatch(r"[a-zA-Z0-9_-]{15,}", (url_or_id or "").strip()):
        file_id = url_or_id.strip()
    if not file_id:
        raise ValueError(f"Could not extract a Google Drive file ID from: {url_or_id}")

    out_dir = Path(dest_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Service Account Drive API v3
    token = _get_google_access_token()
    drive_api_err = None
    if token:
        try:
            headers = {"Authorization": f"Bearer {token}"}
            meta_url = (
                f"https://www.googleapis.com/drive/v3/files/{file_id}"
                "?fields=name,mimeType,size&supportsAllDrives=true"
            )
            with httpx.Client(timeout=180.0, follow_redirects=True) as client:
                meta_resp = client.get(meta_url, headers=headers)
                if meta_resp.status_code == 200:
                    meta = meta_resp.json()
                    fname = _sanitize_filename(meta.get("name") or preferred_name or f"recording_{file_id[:10]}")
                    mime_type = meta.get("mimeType")
                    media_url = (
                        f"https://www.googleapis.com/drive/v3/files/{file_id}"
                        "?alt=media&supportsAllDrives=true"
                    )
                    with client.stream("GET", media_url, headers=headers) as stream_resp:
                        if stream_resp.status_code == 200:
                            chunks = bytearray()
                            for chunk in stream_resp.iter_bytes():
                                chunks.extend(chunk)
                            raw_bytes = bytes(chunks)
                            if not raw_bytes:
                                raise RuntimeError("Downloaded file from Google Drive API is empty.")
                            if not Path(fname).suffix:
                                fname += _infer_ext_from_bytes_or_mime(raw_bytes[:64], mime_type)
                            target = out_dir / fname
                            target.write_bytes(raw_bytes)
                            return target
                        drive_api_err = f"Drive media HTTP {stream_resp.status_code}"
                else:
                    drive_api_err = f"Drive API HTTP {meta_resp.status_code}: {meta_resp.text[:300]}"
                logger.warning(
                    f"Drive API download failed for '{file_id}' ({drive_api_err}); "
                    "trying public Drive download fallback."
                )
        except Exception as api_exc:
            drive_api_err = str(api_exc)
            logger.warning(f"Drive API download failed for '{file_id}': {api_exc}. Trying public fallback.")

    # 2. Public Google Drive fallback
    init_url = f"https://drive.google.com/uc?export=download&id={file_id}"
    with httpx.Client(timeout=180.0, follow_redirects=True) as client:
        resp = client.get(init_url)
        ct = (resp.headers.get("content-type") or "").lower()

        if "text/html" in ct or resp.content[:15].lstrip().lower().startswith((b"<!doctype", b"<html")):
            confirm_url = _extract_drive_confirm_url(resp.text, file_id)
            if confirm_url:
                resp = client.get(confirm_url)
                ct = (resp.headers.get("content-type") or "").lower()

        if resp.status_code != 200 or "text/html" in ct or resp.content[:15].lstrip().lower().startswith((b"<!doctype", b"<html")):
            detail = f" (Service Account: {drive_api_err})" if drive_api_err else ""
            raise PermissionError(
                f"Could not download Google Drive file '{file_id}' (HTTP {resp.status_code}){detail}. "
                "Ensure Google Drive API is enabled on your GCP project and the Drive files/folder "
                "are shared with your Service Account email (or set to Anyone with link)."
            )

        raw_bytes = resp.content
        if not raw_bytes:
            raise RuntimeError(f"Downloaded file '{file_id}' is empty.")

        fname = (
            _filename_from_content_disposition(resp.headers.get("content-disposition"))
            or _sanitize_filename(preferred_name or f"recording_{file_id[:10]}")
        )
        if not Path(fname).suffix:
            fname += _infer_ext_from_bytes_or_mime(raw_bytes[:64], ct)

        target = out_dir / fname
        target.write_bytes(raw_bytes)
        return target
