"""bookings and push subscriptions

Revision ID: 0004
Revises: 0003

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bookings",
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("ends_at > starts_at", name=op.f("ck_bookings_booking_times")),
        sa.ForeignKeyConstraint(
            ["room_id"], ["rooms.id"], name=op.f("fk_bookings_room_id_rooms"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("room_id", "starts_at", name=op.f("pk_bookings")),
    )
    op.create_index("ix_bookings_starts_at", "bookings", ["starts_at"])
    op.create_table(
        "booking_feed",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("covers_from", sa.Date(), nullable=False),
        sa.Column("covers_to", sa.Date(), nullable=False),
        sa.Column("room_ids", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_booking_feed")),
    )
    op.create_table(
        "push_subscriptions",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.String(length=120), nullable=False),
        sa.Column("auth", sa.String(length=40), nullable=False),
        sa.Column("rooms", postgresql.JSONB(), nullable=False),
        sa.Column("sent_through", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_push_subscriptions")),
    )
    op.create_index("ix_push_subscriptions_expires_at", "push_subscriptions", ["expires_at"])
    # The optional login from scripts/api-role.sql may already exist.
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'terpspace_api') THEN
                GRANT SELECT ON bookings, booking_feed TO terpspace_api;
                GRANT SELECT, INSERT, UPDATE, DELETE ON push_subscriptions TO terpspace_api;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.drop_table("push_subscriptions")
    op.drop_table("booking_feed")
    op.drop_table("bookings")
