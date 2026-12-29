"""
ORM models for job persistence.

SttJob   — tracks a single Google Cloud STT operation (one audio file).
PipelineJob — tracks the full call-quality pipeline run from input to report.

Both tables use UUID primary keys (stored as TEXT in SQLite) so IDs are safe
to expose in API responses and URLs without leaking sequential enumeration.
"""

import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.api.db import Base

_IST = timezone(timedelta(hours=5, minutes=30))


def _now() -> datetime:
    return datetime.now(_IST)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class SttJob(Base):
    """
    Represents one Google Cloud Speech-to-Text long-running operation.

    Lifecycle:
      PENDING       — job created, STT not yet submitted (rare transient state)
      SUBMITTED     — long_running_recognize called, operation_name stored
      PROCESSING    — Google is still transcribing
      DONE          — transcription complete, transcript_path populated
      FAILED        — Google returned an error or we hit a timeout
      EXPIRED       — operation_name no longer exists on Google's side (>14 days)
    """

    __tablename__ = "stt_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)

    # The full operation name returned by Google, e.g.
    # "projects/my-project/locations/global/operations/1234567890"
    # Null until submit_stt() has been called.
    operation_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # GCS URI where the converted FLAC was staged before submission, e.g.
    # "gs://my-bucket/stt-uploads/abc123.flac". Stored so it can be deleted
    # once transcription is complete and we no longer need the staged file.
    gcs_uri: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Path to the source audio file on disk.
    audio_path: Mapped[str] = mapped_column(Text, nullable=False)

    # Populated once transcription is done.
    transcript_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING"
    )

    # Error message when status == FAILED.
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now, onupdate=_now
    )

    # Back-reference to pipeline jobs that use this STT job.
    pipeline_jobs: Mapped[list["PipelineJob"]] = relationship(
        "PipelineJob", back_populates="stt_job"
    )

    def __repr__(self) -> str:
        return f"<SttJob id={self.id} status={self.status}>"


class PipelineJob(Base):
    """
    Represents one full call-quality pipeline run.

    Pipeline steps (reflected in current_step):
      STT_SUBMITTED  — audio submitted to Google STT (only when input is audio)
      STT_POLLING    — polling Google for STT completion
      CLEANING       — running clean.py on the transcript/SRT/VTT
      ANALYZING      — compliance + methodology LLM calls in parallel,
                       then deterministic scoring (src/scoring.py)
      REPORT_GEN     — generating HTML report
      DONE           — pipeline complete, all output files populated
      FAILED         — unrecoverable error, see error field

    Input modes:
      - audio: stt_job_id is set; pipeline waits for STT before cleaning.
      - srt/vtt/json/txt: stt_job_id is null; pipeline starts at CLEANING.
    """

    __tablename__ = "pipeline_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)

    # Foreign key to SttJob — null when input is already a transcript.
    stt_job_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("stt_jobs.id"), nullable=True
    )
    stt_job: Mapped[Optional[SttJob]] = relationship(
        "SttJob", back_populates="pipeline_jobs"
    )

    # Input file path — audio file OR transcript file (SRT/VTT/JSON/TXT).
    input_path: Mapped[str] = mapped_column(Text, nullable=False)

    # Path to the course CSV used for analysis.
    course_path: Mapped[str] = mapped_column(Text, nullable=False)

    # Optional path to the dynamic sales pitch markdown file.
    sales_pitch_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # OpenRouter model identifier, e.g. "anthropic/claude-3-5-sonnet".
    model: Mapped[str] = mapped_column(Text, nullable=False)

    # Optional metadata passed through to the report.
    rep_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    call_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sales_rep_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Current pipeline step (matches the lifecycle states above).
    current_step: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING"
    )

    # Overall status — mirrors current_step but stays FAILED/DONE at end.
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING"
    )

    # Populated progressively as each step completes.
    cleaned_vtt_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    report_json_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    report_html_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cleaned_vtt_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    initial_stt_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    report_html_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- Scoring (written by assessment_service during the ANALYZING step) ---
    # All nullable: a run that fails before analysis, or one where the
    # methodology pass fails, legitimately has no score.
    total_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compliance_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    methodology_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    grade: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    grade_color: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # discovery | full_pitch | follow_up | closing | transactional.
    # Scores are only comparable WITHIN a call type — a short discovery call is
    # judged on fewer rubric dimensions, so it has fewer places to lose points.
    call_type: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Furthest TRUST Journey stage reached.
    trust_stage: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    low_confidence: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    # ok | failed — the compliance report still writes when the methodology
    # pass fails, with a null score.
    methodology_status: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Stamped on every row so scores stay comparable as the Bible and the
    # weights are revised. Without these, a trend chart built six months from
    # now is silently wrong with no way to detect it after the fact.
    rubric_version: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scoring_version: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Basic Call Information & Metrics
    course_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    course_institute: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    call_duration: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    no_of_words: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rep_words: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    customer_words: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rep_talk_ratio_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    incident_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    highest_severity: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    call_flagged: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    tokens_utilized: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # ---- New analytics columns ----
    # Course domain / vertical, e.g. "AI & Generative AI", "Data Science".
    # Extracted from the report JSON so the dashboard can filter by domain.
    domain: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # True when the STT/clean step produced two distinct speaker labels.
    # False = single-speaker transcript (monologue or failed diarisation).
    speakers_separated: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    # Wall-clock date/time of the actual call (distinct from created_at which
    # is when the pipeline job was submitted). Populated from the report JSON
    # when the LLM or upstream metadata supplies it; null otherwise.
    call_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Full incidents array as returned by the LLM / incident reconciler.
    # Stored as JSON so the dashboard can render them without re-reading
    # the report file from disk.
    # Shape: [{"category":…, "severity":…, "rep_said":…, "official":…,
    #          "check_name":…, "timestamp_sec":…}, …]
    incidents: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # Per-pillar scores array from the rubric assessment.
    # Shape: [{"pillar":…, "score_pct":…}, …]
    pillars: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # Error message when status == FAILED.
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ---- Human-in-the-Loop (HITL) review fields ----
    # review_status: FINAL | PROVISIONAL
    # Default is FINAL so all existing/legacy reports remain FINAL and accessible.
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="FINAL"
    )
    provisional_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    projected_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now, onupdate=_now
    )

    # Relationships to findings and audit logs
    findings: Mapped[list["QAFinding"]] = relationship(
        "QAFinding", back_populates="pipeline_job", cascade="all, delete-orphan"
    )
    review_logs: Mapped[list["QAReviewLog"]] = relationship(
        "QAReviewLog", back_populates="pipeline_job", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<PipelineJob id={self.id} step={self.current_step} status={self.status} review_status={self.review_status}>"


class QAFinding(Base):
    """
    Represents an individual compliance/checklist finding or violation.

    Status lifecycle:
      - pending_review: requires human auditor confirmation (e.g. all L3, L2 with concerns)
      - auto_accepted: automatically accepted by system routing rules
      - confirmed: human auditor confirmed AI severity
      - overridden: human auditor adjusted severity (e.g. L3 -> L2 or L1)
      - dismissed: human auditor dismissed as false positive (No violation)
      - audit_pending: flagged for random sampling QA audit (non-blocking)
      - audit_completed: reviewed under audit
    """

    __tablename__ = "qa_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    pipeline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pipeline_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )

    check_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(100), nullable=False)

    ai_severity: Mapped[str] = mapped_column(String(10), nullable=False)      # L1, L2, L3, None
    final_severity: Mapped[str] = mapped_column(String(10), nullable=False)   # L1, L2, L3, None

    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending_review", index=True
    )
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="High"
    )  # High, Medium, Low (calculated objectively)
    concerns: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    transcript_quote: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    timestamp: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    ai_reasons: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    official_ground_truth: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    is_audit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now, onupdate=_now
    )

    pipeline_job: Mapped["PipelineJob"] = relationship("PipelineJob", back_populates="findings")
    review_logs: Mapped[list["QAReviewLog"]] = relationship(
        "QAReviewLog", back_populates="finding", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<QAFinding id={self.id} check={self.check_id} ai_sev={self.ai_severity} final_sev={self.final_severity} status={self.status}>"


class QAReviewLog(Base):
    """
    Append-only audit log capturing every human reviewer action and override.
    """

    __tablename__ = "qa_review_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("qa_findings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pipeline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pipeline_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )

    reviewer_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    previous_status: Mapped[str] = mapped_column(String(30), nullable=False)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    previous_severity: Mapped[str] = mapped_column(String(10), nullable=False)
    new_severity: Mapped[str] = mapped_column(String(10), nullable=False)
    override_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now, index=True
    )

    pipeline_job: Mapped["PipelineJob"] = relationship("PipelineJob", back_populates="review_logs")
    finding: Mapped["QAFinding"] = relationship("QAFinding", back_populates="review_logs")

    def __repr__(self) -> str:
        return f"<QAReviewLog id={self.id} finding={self.finding_id} reviewer={self.reviewer_id} {self.previous_severity}->{self.new_severity}>"
