"""Save immutable Pugh comparisons."""

import sqlalchemy as sa
from alembic import op

revision = "0011_pugh_comparisons"
down_revision = "0010_acquisition"


def upgrade():
    op.create_table(
        "pugh_comparisons",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "candidate_case_id",
            sa.String(36),
            sa.ForeignKey("research_cases.id"),
            nullable=False,
        ),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("snapshot", sa.Text, nullable=False),
    )


def downgrade():
    op.drop_table("pugh_comparisons")
