"""add qa_findings, qa_review_log and pipeline_jobs review columns

Revision ID: b7e41c5d8f92
Revises: a3f81c2d9e47
Create Date: 2026-11-26

Adds human-in-the-loop (HITL) review tables and status tracking:
  - qa_findings: stores individual checklist findings, AI/final severity, verification confidence, concerns
  - qa_review_log: append-only review log for auditor actions
  - pipeline_jobs: adds review_status, provisional_score, projected_score, reviewed_by, reviewed_at
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7e41c5d8f92"
down_revision: Union[str, Sequence[str], None] = "a3f81c2d9e47"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add review tracking columns to pipeline_jobs
    op.add_column("pipeline_jobs", sa.Column("review_status", sa.String(20), nullable=False, server_default="FINAL"))
    op.add_column("pipeline_jobs", sa.Column("provisional_score", sa.Integer(), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("projected_score", sa.Integer(), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("reviewed_by", sa.String(100), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))

    # 2. Create qa_findings table
    op.create_table(
        "qa_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pipeline_id", sa.String(36), sa.ForeignKey("pipeline_jobs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("check_id", sa.String(255), nullable=False, index=True),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("ai_severity", sa.String(10), nullable=False),
        sa.Column("final_severity", sa.String(10), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending_review", index=True),
        sa.Column("confidence", sa.String(10), nullable=False, server_default="High"),
        sa.Column("concerns", sa.JSON(), nullable=True),
        sa.Column("transcript_quote", sa.Text(), nullable=True),
        sa.Column("timestamp", sa.String(50), nullable=True),
        sa.Column("ai_reasons", sa.Text(), nullable=True),
        sa.Column("official_ground_truth", sa.Text(), nullable=True),
        sa.Column("is_audit", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
    )

    # 3. Create qa_review_log table (append-only)
    op.create_table(
        "qa_review_log",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("finding_id", sa.String(36), sa.ForeignKey("qa_findings.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("pipeline_id", sa.String(36), sa.ForeignKey("pipeline_jobs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("reviewer_id", sa.String(100), nullable=False, index=True),
        sa.Column("previous_status", sa.String(30), nullable=False),
        sa.Column("new_status", sa.String(30), nullable=False),
        sa.Column("previous_severity", sa.String(10), nullable=False),
        sa.Column("new_severity", sa.String(10), nullable=False),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), index=True),
    )


def downgrade() -> None:
    op.drop_table("qa_review_log")
    op.drop_table("qa_findings")
    op.drop_column("pipeline_jobs", "reviewed_at")
    op.drop_column("pipeline_jobs", "reviewed_by")
    op.drop_column("pipeline_jobs", "projected_score")
    op.drop_column("pipeline_jobs", "provisional_score")
    op.drop_column("pipeline_jobs", "review_status")
