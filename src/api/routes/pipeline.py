"""
Pipeline routes — /api/pipeline/*

POST /api/pipeline/submit
    Submit a full call-quality pipeline run. Accepts an audio file OR a
    pre-existing transcript (SRT/VTT/JSON/TXT) plus the course CSV.
    Returns a pipeline_id for polling.

GET /api/pipeline/status/{pipeline_id}
    Poll the current step and status of a pipeline run.

GET /api/pipeline/result/{pipeline_id}
    Fetch the output file paths once status == DONE.

--- Background task lifecycle ---

When input is audio:
  1. submit_stt() → SttJob created, STT submitted to the configured provider.
  2. Background task processes STT.
  3. Once STT is DONE, pipeline proceeds: clean → analyze → report.

When input is SRT/VTT/JSON/TXT:
  1. No STT step.
  2. Background task runs: clean → analyze → report immediately.

Each step updates PipelineJob.current_step and .status in the DB so the
status endpoint always reflects the live position in the pipeline.

--- Server restart resilience ---

The app startup handler (in main.py) calls resume_stuck_pipelines() to
restart background tasks for any jobs stuck in a non-terminal state. This
handles the case where the server restarted mid-pipeline.
"""

import json
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException
from sqlalchemy.orm import Session

from src.api.db import get_db, new_session
from src.api.models.jobs import PipelineJob, SttJob
from src.api.models.schemas import (
    PipelineJobStatus,
    PipelineResultResponse,
    PipelineSubmitResponse,
)
from src.api.services import analysis_service, clean_service, report_service, stt_service
from src.api.services.assessment_service import run_assessment


router = APIRouter(prefix="/api/pipeline", tags=["Pipeline"])

# How long to wait between STT polls inside the background task.
# STT_POLL_INTERVAL_SEC = 15
STT_POLL_INTERVAL_SEC = 5

# Maximum time to wait for STT before marking the pipeline FAILED.
STT_MAX_WAIT_SEC = 60 * 60  # 1 hour

_AUDIO_EXTENSIONS = {".mp3", ".mp4", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".webm"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_pipeline_or_404(pipeline_id: str, db: Session) -> PipelineJob:
    job = db.get(PipelineJob, pipeline_id)
    if not job:
        raise HTTPException(
            status_code=404,
            detail=f"Pipeline job '{pipeline_id}' not found.",
        )
    return job


logger = logging.getLogger(__name__)


def _update_pipeline(pipeline_id: str, **kwargs) -> bool:
    """Update pipeline job fields in a new DB session. Safe for background tasks.
    If database update fails, logs the error and does not raise, ensuring the
    pipeline continues so the user still receives their report.
    """
    try:
        db = new_session()
        try:
            job = db.get(PipelineJob, pipeline_id)
            if not job:
                logger.warning(f"Pipeline job '{pipeline_id}' not found in database during update.")
                return False
            for key, value in kwargs.items():
                if hasattr(job, key):
                    setattr(job, key, value)
            db.commit()
            return True
        except Exception as exc:
            db.rollback()
            logger.error(
                f"Failed to update pipeline job '{pipeline_id}' in DB (fields: {list(kwargs.keys())}): {exc}",
                exc_info=True,
            )
            return False
        finally:
            db.close()
    except Exception as exc:
        logger.error(
            f"Failed to establish DB session for pipeline job '{pipeline_id}': {exc}",
            exc_info=True,
        )
        return False


def _fail_pipeline(pipeline_id: str, error: str) -> None:
    logger.error(f"Failing pipeline '{pipeline_id}': {error}")
    _update_pipeline(pipeline_id, status="FAILED", current_step="FAILED", error=error)


from concurrent.futures import ThreadPoolExecutor

# Bounded thread pool for background pipeline execution.
# Prevents CPU and memory starvation when 10+ users submit simultaneously.
_MAX_CONCURRENT_PIPELINES = int(os.environ.get("MAX_CONCURRENT_PIPELINES", "4"))
_PIPELINE_EXECUTOR = ThreadPoolExecutor(
    max_workers=_MAX_CONCURRENT_PIPELINES,
    thread_name_prefix="pipeline_worker"
)


def submit_to_pool(pipeline_id: str) -> None:
    """Submit pipeline execution to the bounded thread pool."""
    logger.info(f"Submitting pipeline '{pipeline_id}' to bounded thread pool.")
    _PIPELINE_EXECUTOR.submit(_run_pipeline_safe, pipeline_id)


def cleanup_empty_job_folders() -> None:
    """Scan data/output for job folders that contain no files and delete them."""
    out_dir = Path(__file__).resolve().parents[3] / "data" / "output"
    if not out_dir.exists():
        return
    for job_dir in out_dir.iterdir():
        if job_dir.is_dir():
            has_files = False
            for root, dirs, files in os.walk(job_dir):
                if files:
                    has_files = True
                    break
            if not has_files:
                try:
                    shutil.rmtree(job_dir)
                except Exception:
                    pass


def cleanup_old_job_folders(max_age_hours: int = 24) -> None:
    """Scan data/input and data/output for job folders older than max_age_hours and remove them."""
    base_dir = Path(__file__).resolve().parents[3] / "data"
    cutoff = time.time() - (max_age_hours * 3600)
    for folder_name in ("input", "output"):
        target_dir = base_dir / folder_name
        if not target_dir.exists():
            continue
        for item in target_dir.iterdir():
            if item.is_dir():
                try:
                    if item.stat().st_mtime < cutoff:
                        shutil.rmtree(item, ignore_errors=True)
                except Exception:
                    pass
    cleanup_empty_job_folders()


def _cleanup_job_inputs(pipeline_id: str) -> None:
    """Remove raw input files for a job once the pipeline finishes to save disk space."""
    job_in_dir = Path(__file__).resolve().parents[3] / "data" / "input" / pipeline_id
    if job_in_dir.exists():
        try:
            shutil.rmtree(job_in_dir, ignore_errors=True)
            logger.info(f"Cleaned up input files for pipeline '{pipeline_id}'.")
        except Exception as exc:
            logger.warning(f"Could not clean input dir for '{pipeline_id}': {exc}")


def _run_pipeline_safe(pipeline_id: str) -> None:
    """Wrapper around _run_pipeline ensuring unhandled exceptions fail the job cleanly and clean up disk."""
    try:
        _run_pipeline(pipeline_id)
    except Exception as exc:
        logger.error(f"Unhandled exception in pipeline '{pipeline_id}': {exc}", exc_info=True)
        _fail_pipeline(pipeline_id, f"Unexpected pipeline failure: {exc}")
    finally:
        _cleanup_job_inputs(pipeline_id)



def _extract_call_date(
    initial_date: Any,
    report_data: dict,
    input_path: str | None,
    transcript_path: str | None,
) -> Any:
    """Extract call date from job record, report JSON, filename patterns, or file mtime."""
    import re
    from datetime import datetime, timezone, timedelta
    _IST = timezone(timedelta(hours=5, minutes=30))

    # 1. Already set on the PipelineJob
    if initial_date:
        if isinstance(initial_date, datetime):
            return initial_date
        try:
            return datetime.fromisoformat(str(initial_date).replace("Z", "+00:00"))
        except Exception:
            pass

    # 2. In report_data or report_node
    report_node = report_data.get("report") or {}
    raw = report_data.get("call_date") or report_node.get("call_date")
    if raw:
        try:
            if isinstance(raw, datetime):
                return raw
            if isinstance(raw, str):
                return datetime.fromisoformat(raw.replace("Z", "+00:00"))
            elif isinstance(raw, (int, float)):
                return datetime.fromtimestamp(raw, tz=timezone.utc)
        except Exception:
            pass

    # 3. Filename pattern matching
    candidates = [
        input_path,
        transcript_path,
        report_data.get("call_recording_file"),
        report_data.get("call_stt_file"),
    ]
    for cand in candidates:
        if not cand:
            continue
        cand_str = str(cand)

        # YYYY-MM-DD or YYYY_MM_DD followed by HHMMSS or HH:MM:SS
        m = re.search(r'(20\d{2})[-_](0[1-9]|1[0-2])[-_](0[1-9]|[12]\d|3[01])[\sT_]([01]\d|2[0-3])[:_]?([0-5]\d)[:_]?([0-5]\d)', cand_str)
        if m:
            y, mo, d, h, mi, sec = map(int, m.groups())
            return datetime(y, mo, d, h, mi, sec, tzinfo=_IST)

        # YYMMDD_HHMMSS e.g. 260904_100157 -> 2026-09-04 10:01:57
        m = re.search(r'(?:^|[^0-9])([2-3]\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])_([01]\d|2[0-3])([0-5]\d)([0-5]\d)(?:$|[^0-9])', cand_str)
        if m:
            yy, mo, d, h, mi, sec = map(int, m.groups())
            return datetime(2000 + yy, mo, d, h, mi, sec, tzinfo=_IST)

        # YYYYMMDD_HHMMSS e.g. 20260904_100157
        m = re.search(r'(?:^|[^0-9])(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])_([01]\d|2[0-3])([0-5]\d)([0-5]\d)(?:$|[^0-9])', cand_str)
        if m:
            y, mo, d, h, mi, sec = map(int, m.groups())
            return datetime(y, mo, d, h, mi, sec, tzinfo=_IST)

        # YYYY-MM-DD or YYYY_MM_DD
        m = re.search(r'(20\d{2})[-_](0[1-9]|1[0-2])[-_](0[1-9]|[12]\d|3[01])', cand_str)
        if m:
            y, mo, d = map(int, m.groups())
            return datetime(y, mo, d, 0, 0, 0, tzinfo=_IST)

        # DD-MM-YYYY e.g. 04-09-2026
        m = re.search(r'(0[1-9]|[12]\d|3[01])[-_](0[1-9]|1[0-2])[-_](20\d{2})', cand_str)
        if m:
            d, mo, y = map(int, m.groups())
            return datetime(y, mo, d, 0, 0, 0, tzinfo=_IST)

    # 4. File system modification time of input_path
    if input_path and Path(input_path).exists():
        try:
            mtime = Path(input_path).stat().st_mtime
            return datetime.fromtimestamp(mtime, tz=_IST)
        except Exception:
            pass

    # 5. Analysis date from report
    ad = report_node.get("analysis_date")
    if ad:
        try:
            return datetime.fromisoformat(ad).replace(tzinfo=_IST)
        except Exception:
            pass

    # 6. Fallback to now in IST
    return datetime.now(_IST)


def _extract_pillars(rubric: dict, report_node: dict) -> list[dict]:
    """Extract standard 6-pillar breakdown from rubric assessment / methodology."""
    meth = rubric.get("_methodology") or {}
    dims = meth.get("dimensions") or report_node.get("methodology", {}).get("dimensions") or []

    if not dims:
        return []

    dim_by_id = {d.get("id"): d for d in dims if isinstance(d, dict)}

    def _pct(d):
        if not d:
            return 0.0
        pts = d.get("points")
        pts_max = d.get("points_max")
        if pts is not None and pts_max and pts_max > 0:
            return round(float(pts) / float(pts_max) * 100, 1)
        if "pct" in d and d["pct"] is not None:
            return round(float(d["pct"]), 1)
        return 0.0

    pillars = []

    # 1. Customer Profiling & Rapport
    cp = dim_by_id.get("customer_profiling")
    if cp:
        pillars.append({"pillar": "Customer Profiling & Rapport", "score_pct": _pct(cp)})

    # 2. Need Identification
    ni = dim_by_id.get("need_identification")
    if ni:
        pillars.append({"pillar": "Need Identification", "score_pct": _pct(ni)})

    # 3. Value Articulation (combines vision_setting + program_mapping)
    vs = dim_by_id.get("vision_setting")
    pm = dim_by_id.get("program_mapping")
    if vs or pm:
        vs_pts = float(vs.get("points", 0)) if vs else 0.0
        vs_max = float(vs.get("points_max", 0)) if vs else 0.0
        pm_pts = float(pm.get("points", 0)) if pm else 0.0
        pm_max = float(pm.get("points_max", 0)) if pm else 0.0
        tot_pts = vs_pts + pm_pts
        tot_max = vs_max + pm_max
        val_pct = round(tot_pts / tot_max * 100, 1) if tot_max > 0 else 0.0
        pillars.append({"pillar": "Value Articulation", "score_pct": val_pct})

    # 4. Objection Handling
    oh = dim_by_id.get("objection_handling")
    if oh:
        pillars.append({"pillar": "Objection Handling", "score_pct": _pct(oh)})

    # 5. Closing & Next Steps (fee_and_urgency)
    fu = dim_by_id.get("fee_and_urgency")
    if fu:
        pillars.append({"pillar": "Closing & Next Steps", "score_pct": _pct(fu)})

    # 6. Trust Building (trust_journey)
    tj = dim_by_id.get("trust_journey")
    if tj:
        pillars.append({"pillar": "Trust Building", "score_pct": _pct(tj)})

    # Fallback if standard IDs did not match
    if not pillars and dims:
        for d in dims:
            name = d.get("name") or d.get("id") or ""
            if name:
                pillars.append({"pillar": name, "score_pct": _pct(d)})

    return pillars


# ---------------------------------------------------------------------------
# Core background task
# ---------------------------------------------------------------------------

def _run_pipeline(pipeline_id: str) -> None:
    """
    Full pipeline execution — runs entirely in a background thread.

    Steps:
      1. If audio input: poll STT until DONE (or timeout/error).
      2. Determine the transcript path for cleaning.
      3. Run clean_service.
      4. Run analysis_service.
      5. Run report_service.
    """
    db = new_session()
    try:
        job = db.get(PipelineJob, pipeline_id)
        if not job:
            return
        stt_job_id = job.stt_job_id
        input_path = job.input_path
        course_path = job.course_path
        sales_pitch_path = job.sales_pitch_path
        model = job.model
        rep_id = job.rep_id
        call_id = job.call_id
        sales_rep_name = job.sales_rep_name
        customer_name = job.customer_name
        initial_call_date = job.call_date
    finally:
        db.close()

    transcript_path: str | None = None
    # Bound on only two of the three paths below — initialise so the
    # already-DONE resume path cannot raise NameError at the clean step.
    rep_speaker_name: str | int | None = None

    # ------------------------------------------------------------------
    # Step 1: STT polling (audio input only)
    # ------------------------------------------------------------------
    if stt_job_id:
        _update_pipeline(pipeline_id, current_step="STT_POLLING", status="STT_POLLING")
        elapsed = 0
        while elapsed < STT_MAX_WAIT_SEC:
            time.sleep(STT_POLL_INTERVAL_SEC)
            elapsed += STT_POLL_INTERVAL_SEC

            db = new_session()
            try:
                stt_job = db.get(SttJob, stt_job_id)
                if not stt_job:
                    _fail_pipeline(pipeline_id, "STT job record disappeared from DB.")
                    return
                op_name = stt_job.operation_name
                gcs_uri = stt_job.gcs_uri
                current_stt_status = stt_job.status
            finally:
                db.close()

            # Already done from a previous poll (e.g. status endpoint ran first).
            if current_stt_status == "DONE":
                db = new_session()
                try:
                    stt_job = db.get(SttJob, stt_job_id)
                    transcript_path = stt_job.transcript_path if stt_job else None
                finally:
                    db.close()
                # Resumed after the transcript was already saved, so
                # save_transcript() never ran in this process. Fall back to
                # rep_id so clean_service can still pick a speaker.
                rep_speaker_name = rep_speaker_name or rep_id
                break

            if current_stt_status in ("FAILED", "EXPIRED"):
                db = new_session()
                try:
                    stt_job = db.get(SttJob, stt_job_id)
                    err = stt_job.error if stt_job else "STT failed"
                finally:
                    db.close()
                _fail_pipeline(pipeline_id, f"STT failed: {err}")
                return

            # Poll STT provider — passes context path so it can find the audio if needed.
            try:
                done, utterances = stt_service.poll_stt(op_name, gcs_uri)
            except RuntimeError as exc:
                err = str(exc)
                status = "EXPIRED" if "no longer exists" in err else "FAILED"
                db = new_session()
                try:
                    stt_job = db.get(SttJob, stt_job_id)
                    if stt_job:
                        stt_job.status = status
                        stt_job.error = err
                        db.commit()
                finally:
                    db.close()
                _fail_pipeline(pipeline_id, f"STT error: {err}")
                return

            if done:
                saved_path, rep_speaker_name = stt_service.save_transcript(pipeline_id, input_path, utterances)
                db = new_session()
                try:
                    stt_job = db.get(SttJob, stt_job_id)
                    if stt_job:
                        stt_job.status = "DONE"
                        stt_job.transcript_path = saved_path
                        db.commit()
                finally:
                    db.close()
                transcript_path = saved_path
                break
            else:
                db = new_session()
                try:
                    stt_job = db.get(SttJob, stt_job_id)
                    if stt_job and stt_job.status != "PROCESSING":
                        stt_job.status = "PROCESSING"
                        db.commit()
                finally:
                    db.close()
        else:
            _fail_pipeline(
                pipeline_id,
                f"STT timed out after {STT_MAX_WAIT_SEC // 60} minutes.",
            )
            return

        if not transcript_path:
            _fail_pipeline(pipeline_id, "STT completed but transcript path is missing.")
            return
    else:
        # Direct transcript input — use the original input path.
        transcript_path = input_path
        rep_speaker_name = rep_id  # local; `job` is detached after db.close()

    # ------------------------------------------------------------------
    # Step 2: Clean
    # ------------------------------------------------------------------
    _update_pipeline(pipeline_id, current_step="CLEANING", status="CLEANING")
    try:
        clean_result = clean_service.run_clean(
            pipeline_id=pipeline_id,
            transcript_path=transcript_path,
            rep_speaker=rep_speaker_name,
            customer_name=customer_name,
            sales_rep_name=sales_rep_name,
        )
    except Exception as exc:
        _fail_pipeline(pipeline_id, f"Cleaning failed: {exc}")
        return

    cleaned_vtt_path = clean_result["cleaned_vtt_path"]
    stats = clean_result["stats"]
    metrics = clean_result["metrics"] 
    _update_pipeline(pipeline_id, cleaned_vtt_path=cleaned_vtt_path)

    # ------------------------------------------------------------------
    # Step 3: Analyze (OpenRouter LLM)
    # ------------------------------------------------------------------
    # _update_pipeline(pipeline_id, current_step="ANALYZING", status="ANALYZING")
    # try:
    #     analysis_result = analysis_service.run_analysis(
    #         pipeline_id=pipeline_id,
    #         cleaned_vtt_path=cleaned_vtt_path,
    #         course_path=course_path,
    #         sales_pitch_path=sales_pitch_path,
    #         model=model,
    #         call_id=call_id,
    #         call_recording_file=input_path if stt_job_id else None,
    #         call_stt_file=transcript_path,
    #         sales_rep_name=stats.get("sales_rep_name"),
    #         sales_rep_id=rep_id,
    #         customer_name=stats.get("customer_name"),
    #         call_duration=stats.get("duration_str"),
    #         no_of_words=stats.get("total_words"),
    #         stats=stats,
    #     )
    # except Exception as exc:
    #     _fail_pipeline(pipeline_id, f"Analysis failed: {exc}")
    #     return

    # report_json_path = analysis_result["report_json_path"]
    # _update_pipeline(pipeline_id, report_json_path=report_json_path)
    # ------------------------------------------------------------------
    # Step 3: Analyze — compliance + methodology in parallel, then score
    # ------------------------------------------------------------------
    _update_pipeline(pipeline_id, current_step="ANALYZING", status="ANALYZING")
    try:
        analysis_result = run_assessment(
            pipeline_id=pipeline_id,
            cleaned_vtt_path=cleaned_vtt_path,
            course_path=course_path,
            sales_pitch_path=sales_pitch_path,
            model=model,
            metrics=metrics,                          # NEW
            call_id=call_id,
            call_recording_file=input_path if stt_job_id else None,
            call_stt_file=transcript_path,
            sales_rep_name=stats.get("sales_rep_name"),
            sales_rep_id=rep_id,
            customer_name=stats.get("customer_name"),
            call_duration=stats.get("duration_str"),
            no_of_words=stats.get("total_words"),
            stats=stats,
        )
    except Exception as exc:
        _fail_pipeline(pipeline_id, f"Analysis failed: {exc}")
        return

    report_json_path = analysis_result["report_json_path"]

    # ------------------------------------------------------------------
    # Step 3b: Human-in-the-Loop verification, routing & deterministic scoring
    # ------------------------------------------------------------------
    try:
        from src.api.services.hitl_service import process_pipeline_hitl
        transcript_text = ""
        if transcript_path and Path(transcript_path).exists():
            transcript_text = Path(transcript_path).read_text(encoding="utf-8")
        elif cleaned_vtt_path and Path(cleaned_vtt_path).exists():
            transcript_text = Path(cleaned_vtt_path).read_text(encoding="utf-8")

        process_pipeline_hitl(
            pipeline_id=pipeline_id,
            report_json_path=report_json_path,
            transcript_text=transcript_text,
            model=model,
        )
    except Exception as hitl_exc:
        logger.error(f"HITL processing failed for pipeline '{pipeline_id}': {hitl_exc}", exc_info=True)

    scores_and_metrics = {
        "report_json_path": report_json_path,
        "total_score": analysis_result.get("total_score"),
        "call_type": analysis_result.get("call_type"),
        "trust_stage": analysis_result.get("trust_stage"),
        "low_confidence": analysis_result.get("low_confidence"),
        "methodology_status": analysis_result.get("methodology_status"),
        "rubric_version": analysis_result.get("rubric_version"),
        "scoring_version": analysis_result.get("scoring_version"),
    }

    # Extract score details and basic call information from generated report.json
    try:
        report_path_obj = Path(report_json_path)
        if report_path_obj.exists():
            with open(report_path_obj, "r", encoding="utf-8") as f:
                report_data = json.load(f)

            rubric = report_data.get("report", {}).get("rubric_assessment") or {}
            call_stats = report_data.get("report", {}).get("call_statistics") or {}
            report_node = report_data.get("report", {})

            # ── speakers_separated: True when clean produced 2+ distinct labels ──
            # The stats dict carries rep_utterances + customer_utterances from
            # clean_service. If both are >0 the transcript was diarised.
            speakers_separated = (
                (stats.get("rep_utterances") or 0) > 0
                and (stats.get("customer_utterances") or 0) > 0
            )

            # ── call_date: auto-extracted from job record, filename, mtime, or report
            call_date = _extract_call_date(
                initial_date=initial_call_date,
                report_data=report_data,
                input_path=input_path,
                transcript_path=transcript_path,
            )

            # ── incidents: full array from reconciled incident list ───────────────
            incidents = report_node.get("incidents") or []

            # ── pillars: standard 6-pillar breakdown from rubric assessment ───────
            pillars = _extract_pillars(rubric=rubric, report_node=report_node)

            # ── domain: set by the user at submission time; do not overwrite ──────
            # domain is stored on the PipelineJob at creation. We intentionally
            # omit it from scores_and_metrics so _update_pipeline() never
            # clobbers the user-supplied value with a null from the report JSON.
            scores_and_metrics.update({
                "review_status": report_data.get("review_status", "FINAL"),
                "provisional_score": report_data.get("provisional_score"),
                "projected_score": report_data.get("projected_score"),
                "total_score": report_data.get("total_score"),
                "grade": rubric.get("grade") or report_data.get("grade"),
                "grade_color": rubric.get("grade_color"),
                "compliance_score": rubric.get("compliance_score"),
                "methodology_score": rubric.get("methodology_score"),
                "course_name": report_data.get("course_name"),
                "course_institute": report_data.get("course_institute"),
                "call_duration": report_data.get("call_duration"),
                "duration_seconds": call_stats.get("duration_seconds"),
                "no_of_words": report_data.get("no_of_words"),
                "rep_words": call_stats.get("rep_words"),
                "customer_words": call_stats.get("customer_words"),
                "rep_talk_ratio_pct": call_stats.get("rep_talk_ratio_pct"),
                "incident_count": report_data.get("incident_count"),
                "highest_severity": report_data.get("highest_severity"),
                "call_flagged": report_data.get("call_flagged"),
                "tokens_utilized": report_data.get("tokens_utilized"),
                # ── new fields ──
                "speakers_separated": speakers_separated,
                "call_date": call_date,
                "incidents": incidents if incidents else None,
                "pillars": pillars if pillars else None,
            })
    except Exception as exc:
        logger.error(
            f"Failed to read report JSON for pipeline '{pipeline_id}' to extract DB metrics: {exc}",
            exc_info=True,
        )

    _update_pipeline(pipeline_id, **scores_and_metrics)

    # ------------------------------------------------------------------
    # Step 4: Generate HTML report
    # ------------------------------------------------------------------
    _update_pipeline(pipeline_id, current_step="REPORT_GEN", status="REPORT_GEN")
    try:
        html_path = report_service.run_report_html(pipeline_id, report_json_path)
    except Exception as exc:
        _fail_pipeline(pipeline_id, f"HTML report generation failed: {exc}")
        return

    _update_pipeline(
        pipeline_id,
        current_step="DONE",
        status="DONE",
        report_html_path=html_path,
    )


# ---------------------------------------------------------------------------
# POST /api/pipeline/submit
# ---------------------------------------------------------------------------

@router.post("/submit", response_model=PipelineSubmitResponse, status_code=202)
def submit_pipeline(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    audio_path: str | None = Form(
        None,
        description="Server-local path to audio file. Triggers STT → clean → analyze → report.",
    ),
    transcript_path: str | None = Form(
        None,
        description="Server-local path to transcript (.srt/.vtt/.json/.txt). Skips STT.",
    ),
    course_path: str = Form(..., description="Server-local path to the course-offering CSV."),
    sales_pitch_path: str | None = Form(
        None,
        description="Server-local path to the sales pitch .md file.",
    ),
    model: str | None = Form(
        None,
        description="OpenRouter model identifier. Defaults to OPENROUTER_DEFAULT_MODEL env var.",
    ),
    rep_id: str | None = Form(None, description="Sales rep email or employee ID."),
    call_id: str | None = Form(None, description="CRM call ID."),
    sales_rep_name: str | None = Form(None, description="Expected sales rep name."),
    customer_name: str | None = Form(None, description="Expected customer name."),
    domain: str | None = Form(None, description="Course domain vertical."),
) -> PipelineSubmitResponse:
    """
    Submit a full call-quality pipeline run.

    Send as **form data** (`Content-Type: application/x-www-form-urlencoded`).
    This avoids JSON backslash-escaping issues with Windows paths.

    Provide exactly one of:
    - `audio_path`      → STT + clean + analyze + report
    - `transcript_path` → clean + analyze + report (STT skipped)

    `course_path` is required in both modes.
    """
    from src.api.services.stt_service import GCS_HTTPS_PREFIX

    # Strip whitespace that form clients may append, then normalise separators.
    if audio_path:
        audio_path = audio_path.strip()
    if transcript_path:
        transcript_path = transcript_path.strip()
    course_path = course_path.strip()
    if sales_pitch_path:
        sales_pitch_path = sales_pitch_path.strip()

    # Normalise path separators so Windows backslashes work for local paths.
    if audio_path and not audio_path.startswith(GCS_HTTPS_PREFIX):
        audio_path = audio_path.replace("\\", "/")
    if transcript_path:
        transcript_path = transcript_path.replace("\\", "/")
    course_path = course_path.replace("\\", "/")
    if sales_pitch_path:
        sales_pitch_path = sales_pitch_path.replace("\\", "/")

    # --- Validate inputs ---
    if not audio_path and not transcript_path:
        raise HTTPException(
            status_code=422,
            detail="Provide either audio_path or transcript_path.",
        )
    if audio_path and transcript_path:
        raise HTTPException(
            status_code=422,
            detail="Provide either audio_path or transcript_path, not both.",
        )

    input_path = audio_path or transcript_path

    # GCS HTTPS URLs don't need a local existence check.
    is_gcs_url = audio_path and audio_path.startswith(GCS_HTTPS_PREFIX)

    if not is_gcs_url and not Path(input_path).exists():
        raise HTTPException(
            status_code=422,
            detail=f"File not found (input_path): {input_path}",
        )
    if not Path(course_path).exists():
        raise HTTPException(
            status_code=422,
            detail=f"File not found (course_path): {course_path}",
        )
    if sales_pitch_path and not Path(sales_pitch_path).exists():
        raise HTTPException(
            status_code=422,
            detail=f"File not found (sales_pitch_path): {sales_pitch_path}",
        )

    # Resolve model: form field → env var → hard fallback
    resolved_model = (
        model
        or os.environ.get("OPENROUTER_DEFAULT_MODEL", "").strip()
        or "google/gemma-3-27b-it"
    )

    # --- Create pipeline job ---
    stt_job_id: str | None = None

    if audio_path:
        # Strip query params before extracting extension (GCS signed URLs have them).
        suffix = Path(audio_path.split("?")[0]).suffix.lower()
        if suffix not in _AUDIO_EXTENSIONS:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported audio format: {suffix}",
            )

        stt_job = SttJob(audio_path=audio_path, status="PENDING")
        db.add(stt_job)
        db.commit()
        db.refresh(stt_job)

        try:
            operation_name, gcs_uri = stt_service.submit_stt(audio_path)
        except (ValueError, RuntimeError) as exc:
            stt_job.status = "FAILED"
            stt_job.error = str(exc)
            db.commit()
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        stt_job.operation_name = operation_name
        stt_job.gcs_uri = gcs_uri
        stt_job.status = "SUBMITTED"
        db.commit()
        stt_job_id = stt_job.id

    # Auto-extract call date from the input path or metadata
    auto_call_date = _extract_call_date(None, {}, input_path, None)

    pipeline_job = PipelineJob(
        stt_job_id=stt_job_id,
        input_path=input_path,
        course_path=course_path,
        sales_pitch_path=sales_pitch_path,
        model=resolved_model,
        rep_id=rep_id,
        call_id=call_id,
        sales_rep_name=sales_rep_name,
        customer_name=customer_name,
        domain=domain,
        call_date=auto_call_date,
        current_step="STT_SUBMITTED" if stt_job_id else "PENDING",
        status="STT_SUBMITTED" if stt_job_id else "PENDING",
    )
    db.add(pipeline_job)
    db.commit()
    db.refresh(pipeline_job)

    # --- Directory creation & cleanup ---
    cleanup_empty_job_folders()
    job_out_dir = Path(__file__).resolve().parents[3] / "data" / "output" / pipeline_job.id
    (job_out_dir / "report").mkdir(parents=True, exist_ok=True)
    (job_out_dir / "transcript").mkdir(parents=True, exist_ok=True)
    (job_out_dir / "stt_result").mkdir(parents=True, exist_ok=True)

    # Launch the background task using the safe executor wrapper.
    background_tasks.add_task(_run_pipeline_safe, pipeline_job.id)

    return PipelineSubmitResponse(
        pipeline_id=pipeline_job.id,
        status=pipeline_job.status,
        message=(
            "Pipeline started. STT submitted to the configured provider. "
            "Poll /api/pipeline/status/{pipeline_id} for progress."
            if stt_job_id else
            "Pipeline started. Transcript input — skipping STT. "
            "Poll /api/pipeline/status/{pipeline_id} for progress."
        ),
    )


# ---------------------------------------------------------------------------
# GET /api/pipeline/status/{pipeline_id}
# ---------------------------------------------------------------------------

@router.get("/status/{pipeline_id}", response_model=PipelineJobStatus)
def get_pipeline_status(
    pipeline_id: str,
    db: Session = Depends(get_db),
) -> PipelineJobStatus:
    """Return the current step and status of a pipeline run."""
    job = _get_pipeline_or_404(pipeline_id, db)

    return PipelineJobStatus(
        pipeline_id=job.id,
        status=job.status,
        current_step=job.current_step,
        stt_job_id=job.stt_job_id,
        input_path=job.input_path,
        course_path=job.course_path,
        sales_pitch_path=job.sales_pitch_path,
        model=job.model,
        error=job.error,
        created_at=job.created_at,
        updated_at=job.updated_at,
        sales_rep_name=job.sales_rep_name,
        customer_name=job.customer_name,
    )


# ---------------------------------------------------------------------------
# GET /api/pipeline/result/{pipeline_id}
# ---------------------------------------------------------------------------

@router.get("/result/{pipeline_id}", response_model=PipelineResultResponse)
def get_pipeline_result(
    pipeline_id: str,
    db: Session = Depends(get_db),
) -> PipelineResultResponse:
    """
    Fetch output file paths for a completed pipeline run.

    Returns 409 Conflict if the pipeline has not yet reached DONE status.
    """
    job = _get_pipeline_or_404(pipeline_id, db)

    if job.status == "FAILED":
        return PipelineResultResponse(
            pipeline_id=job.id,
            status=job.status,
            error=job.error,
        )

    if job.status != "DONE":
        raise HTTPException(
            status_code=409,
            detail=f"Pipeline is not complete yet. Current step: {job.current_step}",
        )

    return PipelineResultResponse(
        pipeline_id=job.id,
        status=job.status,
        report_json_path=job.report_json_path,
        report_html_path=job.report_html_path,
        cleaned_vtt_path=job.cleaned_vtt_path,
        total_score=job.total_score,
        compliance_score=job.compliance_score,
        methodology_score=job.methodology_score,
        call_type=job.call_type,
        trust_stage=job.trust_stage,
        low_confidence=job.low_confidence,
        methodology_status=job.methodology_status,
        rubric_version=job.rubric_version,
        scoring_version=job.scoring_version,
    )


# ---------------------------------------------------------------------------
# Resume function — called at app startup
# ---------------------------------------------------------------------------

def resume_stuck_pipelines() -> None:
    """
    On startup, find any pipeline jobs stuck in a non-terminal state and
    restart their background tasks. This handles server restarts mid-pipeline.

    Called from main.py lifespan handler. Does NOT use FastAPI BackgroundTasks
    (which requires a live request). Instead it uses threading.Thread directly.
    """
    import threading

    try:
        db = new_session()
        try:
            stuck_statuses = ("PENDING", "STT_SUBMITTED", "STT_POLLING", "CLEANING", "ANALYZING", "REPORT_GEN")
            stuck_jobs = (
                db.query(PipelineJob)
                .filter(PipelineJob.status.in_(stuck_statuses))
                .all()
            )
            job_ids = [job.id for job in stuck_jobs]
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"Failed to query stuck pipelines on startup: {exc}", exc_info=True)
    for job_id in job_ids:
        submit_to_pool(job_id)

    if job_ids:
        print(f"[startup] Resumed {len(job_ids)} stuck pipeline job(s) into worker pool: {job_ids}")
