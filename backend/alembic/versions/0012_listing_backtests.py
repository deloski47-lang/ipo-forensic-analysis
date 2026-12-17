"""Persist cited listing outcomes and immutable backtest reports."""

import sqlalchemy as sa

from alembic import op

revision = "0012_listing_backtests"
down_revision = "0011_pugh_comparisons"


def upgrade():
    op.create_table(
        "listing_outcomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "case_id", sa.String(36), sa.ForeignKey("research_cases.id"), nullable=False
        ),
        sa.Column("recorded_at", sa.String(40), nullable=False),
        sa.Column("snapshot", sa.Text, nullable=False),
    )
    op.create_index("ix_listing_outcomes_case_id", "listing_outcomes", ["case_id"])
    op.create_table(
        "listing_backtests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("recorded_at", sa.String(40), nullable=False),
        sa.Column("snapshot", sa.Text, nullable=False),
    )


def downgrade():
    op.drop_table("listing_backtests")
    op.drop_table("listing_outcomes")
