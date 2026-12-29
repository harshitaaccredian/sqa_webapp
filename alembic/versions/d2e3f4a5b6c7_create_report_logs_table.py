"""create standalone report_logs table

Revision ID: d2e3f4a5b6c7
Revises: c1a2b3d4e5f6
Create Date: 2026-12-03

Adds standalone report_logs table for storing generated HTML reports,
Cleaned VTTs, Initial STT files, and optional audio recordings (<= 20 MB)
without altering pipeline_jobs, stt_jobs, or catalog tables.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2e3f4a5b6c7"
down_revision: Union[str, Sequence[str], None] = "c1a2b3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "report_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pipeline_id", sa.String(36), nullable=True),
        sa.Column("call_id", sa.Text(), nullable=True),
        sa.Column("sales_rep_name", sa.Text(), nullable=True),
        sa.Column("rep_id", sa.Text(), nullable=True),
        sa.Column("customer_name", sa.Text(), nullable=True),
        sa.Column("course_name", sa.Text(), nullable=True),
        sa.Column("course_institute", sa.Text(), nullable=True),
        sa.Column("domain", sa.Text(), nullable=True),
        sa.Column("total_score", sa.Integer(), nullable=True),
        sa.Column("grade", sa.String(50), nullable=True),
        sa.Column("highest_severity", sa.String(10), nullable=True),
        sa.Column("incident_count", sa.Integer(), nullable=True),
        sa.Column("call_duration", sa.String(50), nullable=True),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="FINAL"),
        sa.Column("reviewed_by", sa.String(100), nullable=True),
        sa.Column("html_filename", sa.Text(), nullable=True),
        sa.Column("report_html_content", sa.Text(), nullable=True),
        sa.Column("cleaned_vtt_filename", sa.Text(), nullable=True),
        sa.Column("cleaned_vtt_content", sa.Text(), nullable=True),
        sa.Column("initial_stt_filename", sa.Text(), nullable=True),
        sa.Column("initial_stt_content", sa.Text(), nullable=True),
        sa.Column("audio_filename", sa.Text(), nullable=True),
        sa.Column("audio_mime_type", sa.String(100), nullable=True),
        sa.Column("audio_bytes", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_report_logs_pipeline_id", "report_logs", ["pipeline_id"], unique=True)
    op.create_index("ix_report_logs_created_at", "report_logs", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_report_logs_created_at", table_name="report_logs")
    op.drop_index("ix_report_logs_pipeline_id", table_name="report_logs")
    op.drop_table("report_logs")
