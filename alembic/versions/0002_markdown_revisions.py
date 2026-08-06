"""Store canonical Markdown and derived section metadata.

Revision ID: 0002_markdown_revisions
Revises: 0001_initial
Create Date: 2026-08-06
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_markdown_revisions"
down_revision: str | None = "0001_initial"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column(
        "section_types",
        sa.Column(
            "heading_aliases_json",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column("document_revisions", sa.Column("raw_markdown", sa.Text(), nullable=True))
    op.add_column(
        "document_revisions",
        sa.Column("parsed_content_json", JSONB, nullable=True),
    )
    op.add_column(
        "rule_results",
        sa.Column("section_heading", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "rule_results",
        sa.Column(
            "section_path_json",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "rule_results",
        sa.Column("section_start_line", sa.Integer(), nullable=True),
    )
    op.add_column(
        "rule_results",
        sa.Column("section_end_line", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("rule_results", "section_end_line")
    op.drop_column("rule_results", "section_start_line")
    op.drop_column("rule_results", "section_path_json")
    op.drop_column("rule_results", "section_heading")
    op.drop_column("document_revisions", "parsed_content_json")
    op.drop_column("document_revisions", "raw_markdown")
    op.drop_column("section_types", "heading_aliases_json")
