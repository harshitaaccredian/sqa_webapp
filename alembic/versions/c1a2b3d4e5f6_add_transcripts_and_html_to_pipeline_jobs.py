"""add transcript contents and report html to pipeline_jobs

Revision ID: c1a2b3d4e5f6
Revises: b7e41c5d8f92
Create Date: 2026-11-30

Adds columns to pipeline_jobs for persisting transcripts and HTML report
so that reports are fully self-contained and accessible even in ephemeral
environments like Streamlit Cloud:
  - cleaned_vtt_content: text of the final cleaned VTT file
  - initial_stt_content: text of the raw initial STT / input transcript
  - report_html_content: full generated HTML report
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c1a2b3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "b7e41c5d8f92"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("pipeline_jobs", sa.Column("cleaned_vtt_content", sa.Text(), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("initial_stt_content", sa.Text(), nullable=True))
    op.add_column("pipeline_jobs", sa.Column("report_html_content", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("pipeline_jobs", "report_html_content")
    op.drop_column("pipeline_jobs", "initial_stt_content")
    op.drop_column("pipeline_jobs", "cleaned_vtt_content")
