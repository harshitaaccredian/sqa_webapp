"""
Standalone SQLAlchemy model for persisted QA Report Logs & Artifacts.

Keeps report HTML, Cleaned VTT, Initial STT, and audio recordings isolated
from pipeline_jobs / stt_jobs / catalog tables so historical downloads and
cloud audio playback work reliably without bloating operational job tables.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

from sqlalchemy import DateTime, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.api.db import Base

_IST = timezone(timedelta(hours=5, minutes=30))


def _now() -> datetime:
    return datetime.now(_IST)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class ReportLog(Base):
    """
    Standalone archive table for generated QA reports and their source files.

    Stores:
      - Call & QA summary metadata for fast filtering and listing
      - Final HTML report (report_html_content)
      - Cleaned diarized VTT transcript (cleaned_vtt_content)
      - Initial raw STT transcript (initial_stt_content)
      - Optional audio recording bytes (<= 20 MB) for cloud audio & clip playback
    """

    __tablename__ = "report_logs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=_new_uuid
    )
    # Optional reference to the originating pipeline run (no FK constraint so
    # report_logs remains completely standalone and never blocks job cleanup).
    pipeline_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True, index=True, unique=True
    )

    # Searchable / filterable metadata
    call_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sales_rep_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rep_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    course_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    course_institute: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    domain: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    total_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    grade: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    highest_severity: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    incident_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    call_duration: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="FINAL"
    )
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Stored downloadable artifacts
    html_filename: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    report_html_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    cleaned_vtt_filename: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cleaned_vtt_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    initial_stt_filename: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    initial_stt_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Optional persisted audio for cloud playback (recordings <= 60 MB)
    audio_filename: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    audio_mime_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    audio_bytes: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now, onupdate=_now
    )
