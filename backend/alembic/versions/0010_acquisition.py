"""Record acquisition runs and share a provider cooldown across local sessions."""

import sqlalchemy as sa

from alembic import op

revision = "0010_acquisition"
down_revision = "0009_restore_validations"


def upgrade():
    op.create_table(
        "acquisition_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "case_id", sa.String(36), sa.ForeignKey("research_cases.id"), nullable=False
        ),
        sa.Column("issue_id", sa.String(36), nullable=True),
        sa.Column("started", sa.String(40), nullable=False),
        sa.Column("result", sa.Text, nullable=False),
    )
    op.create_index("ix_runs_case_started", "acquisition_runs", ["case_id", "started"])
    op.create_table(
        "provider_cache",
        sa.Column("key", sa.String(160), primary_key=True),
        sa.Column("stamp", sa.Float, nullable=False),
        sa.Column("body", sa.Text),
    )


def downgrade():
    op.drop_table("provider_cache")
    op.drop_table("acquisition_runs")
