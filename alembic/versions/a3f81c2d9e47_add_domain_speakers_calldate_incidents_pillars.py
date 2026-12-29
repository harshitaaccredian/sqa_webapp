"""add domain, speakers_separated, call_date, incidents, pillars to pipeline_jobs

Revision ID: a3f81c2d9e47
Revises: 93cd9f1c248f
Create Date: 2026-11-02

These five columns extend pipeline_jobs with analytics fields required by the
dashboard. All are nullable so existing rows are unaffected.

  domain            TEXT     — course vertical, e.g. "AI & Generative AI"
  speakers_separated BOOLEAN — True when diarisation produced 2+ speaker labels
  call_date         TIMESTAMPTZ — wall-clock time of the actual call
  incidents         JSONB    — full incident array from the report
  pillars           JSONB    — per-pillar score array from the rubric assessment
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a3f81c2d9e47"
down_revision: Union[str, Sequence[str], None] = "93cd9f1c248f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("pipeline_jobs", sa.Column("domain", sa.Text(), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("speakers_separated", sa.Boolean(), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("call_date", sa.DateTime(timezone=True), nullable=True))
    # Use JSONB on PostgreSQL for indexing / GIN support; falls back to JSON on SQLite.
    op.add_column("pipeline_jobs", sa.Column("incidents", sa.JSON(), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("pillars", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("pipeline_jobs", "pillars")
    op.drop_column("pipeline_jobs", "incidents")
    op.drop_column("pipeline_jobs", "call_date")
    op.drop_column("pipeline_jobs", "speakers_separated")
    op.drop_column("pipeline_jobs", "domain")

