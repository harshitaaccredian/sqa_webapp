"""
Report generation service — wraps src/report_html.py for use inside the
FastAPI pipeline and HITL finalization.

run_report_html() accepts a report JSON path, generates the HTML file in the
same output/ directory, persists all report artifacts (HTML, Cleaned VTT,
Initial STT, and audio bytes <= 20 MB) to the standalone `report_logs` table,
and returns the HTML file path.
"""

import json
import logging
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.api.services.report_log_service import (  # noqa: E402
    get_audio_for_pipeline,
    read_audio_file_if_within_limit,
    save_report_log,
)
from src.report_html import generate_html  # noqa: E402
from src.report_transcripts import resolve_transcripts  # noqa: E402

logger = logging.getLogger(__name__)


def run_report_html(pipeline_id: str, report_json_path: str) -> str:
    """
    Generate an HTML report from a report JSON file and archive artifacts in `report_logs`.

    Args:
        pipeline_id: Pipeline run UUID (optional for standalone CLI invocations).
        report_json_path: Absolute path to the .report.json file.

    Returns:
        Absolute path to the written .report.html file.
    """
    json_path = Path(report_json_path)
    if not json_path.exists():
        raise FileNotFoundError(f"Report JSON not found: {report_json_path}")

    with json_path.open(encoding="utf-8") as fh:
        data = json.load(fh)

    # Read-only lookup of job metadata (domain, rep_id, input_path) if available
    job_domain = data.get("domain")
    job_rep_id = data.get("sales_rep_id")
    job_input_path = None
    if pipeline_id:
        try:
            from src.api.db import new_session
            from src.api.models.jobs import PipelineJob

            with new_session() as db:
                job = db.get(PipelineJob, pipeline_id)
                if job:
                    job_domain = job_domain or job.domain
                    job_rep_id = job_rep_id or job.rep_id
                    job_input_path = job.input_path
        except Exception as exc:
            logger.debug(f"Could not inspect PipelineJob metadata for '{pipeline_id}': {exc}")

    # Resolve audio bytes from disk or previously archived ReportLog (for cloud finalization)
    audio_bytes, audio_filename, audio_mime_type = (None, None, None)
    for cand in (data.get("call_recording_file"), data.get("input_path"), job_input_path):
        audio_bytes, audio_filename, audio_mime_type = read_audio_file_if_within_limit(cand)
        if audio_bytes:
            break

    if not audio_bytes and pipeline_id:
        audio_bytes, audio_filename, audio_mime_type = get_audio_for_pipeline(pipeline_id)

    html = generate_html(
        data,
        report_json_path=report_json_path,
        audio_bytes=audio_bytes,
        audio_filename=audio_filename,
        audio_mime_type=audio_mime_type,
    )

    # Place the HTML alongside the JSON.
    stem = json_path.stem  # e.g. "0.report"
    if not stem.endswith(".report"):
        stem = stem + ".report"
    html_path = json_path.parent / f"{stem}.html"
    html_path.write_text(html, encoding="utf-8")

    # Resolve transcripts so both files are always persisted in report_logs
    ts_data = resolve_transcripts(data, report_json_path=report_json_path)

    # Archive into standalone `report_logs` table (without altering `pipeline_jobs`)
    try:
        save_report_log(
            pipeline_id=pipeline_id or None,
            report_data=data,
            report_html_content=html,
            html_filename=html_path.name,
            cleaned_vtt_content=ts_data.get("cleaned_vtt") or None,
            cleaned_vtt_filename=ts_data.get("cleaned_name") or None,
            initial_stt_content=ts_data.get("initial_stt") or None,
            initial_stt_filename=ts_data.get("initial_name") or None,
            audio_bytes=audio_bytes,
            audio_filename=audio_filename,
            audio_mime_type=audio_mime_type,
            domain=job_domain,
            rep_id=job_rep_id,
        )
    except Exception as exc:
        logger.warning(f"Failed to archive report log for '{pipeline_id}': {exc}")

    return str(html_path)
