"""usage totals and the shortest free time worth an alert

Revision ID: 0005
Revises: 0004

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "push_subscriptions",
        sa.Column("min_minutes", sa.SmallInteger(), server_default="45", nullable=False),
    )
    op.create_table(
        "usage_counts",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("measure", sa.String(length=24), nullable=False),
        sa.Column("label", sa.String(length=40), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("day", "measure", "label", name=op.f("pk_usage_counts")),
    )
    op.execute(
        """
        CREATE VIEW usage_report AS
        SELECT measure, label,
            coalesce(sum(count) FILTER (
                WHERE day > (now() AT TIME ZONE 'America/New_York')::date - 7
            ), 0) AS last_7_days,
            sum(count) AS all_time
        FROM usage_counts
        GROUP BY measure, label
        ORDER BY measure,
            CASE WHEN measure = 'search hour' THEN label END,
            sum(count) DESC, label
        """
    )
    # The optional login from scripts/api-role.sql may already exist.
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'terpspace_api') THEN
                GRANT SELECT, INSERT, UPDATE ON usage_counts TO terpspace_api;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW usage_report")
    op.drop_table("usage_counts")
    op.drop_column("push_subscriptions", "min_minutes")
