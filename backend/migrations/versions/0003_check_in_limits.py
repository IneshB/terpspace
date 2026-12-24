"""check-in limits

Revision ID: 0003
Revises: 0002

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "check_in_limits",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_check_in_limits")),
    )
    op.create_index("ix_check_in_limits_expires_at", "check_in_limits", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_check_in_limits_expires_at", table_name="check_in_limits")
    op.drop_table("check_in_limits")
