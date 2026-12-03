"""Phones and browsers that get reminders, each with its own settings.

Also a notification kind for a phone whose reminders keep failing.

Revision ID: 7d2e9b4a1c60
Revises: 3f8a2c71d4e9
Create Date: 2026-12-02 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7d2e9b4a1c60"
down_revision: str | None = "3f8a2c71d4e9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Copied, not imported: the notification kinds before and after this revision.
KINDS_BEFORE = ("goal_deadline", "goal_done", "goal_stale", "tasks_due_soon")
KINDS_AFTER = (*KINDS_BEFORE, "reminders_stopped")
KIND_CHECK = "ck_notification_notificationkind"


def _kind_check(kinds: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(KIND_CHECK), "notification", type_="check")
    allowed = ", ".join(f"'{kind}'" for kind in kinds)
    op.create_check_constraint(op.f(KIND_CHECK), "notification", f"kind IN ({allowed})")


def upgrade() -> None:
    op.create_table(
        "push_subscription",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint", sa.String(length=1000), nullable=False),
        sa.Column("p256dh", sa.String(length=200), nullable=False),
        sa.Column("auth", sa.String(length=100), nullable=False),
        sa.Column("morning_enabled", sa.Boolean(), nullable=False),
        sa.Column("morning_hour", sa.Integer(), nullable=False),
        sa.Column("evening_enabled", sa.Boolean(), nullable=False),
        sa.Column("evening_hour", sa.Integer(), nullable=False),
        sa.Column("alerts_enabled", sa.Boolean(), nullable=False),
        sa.Column("morning_sent_on", sa.Date(), nullable=True),
        sa.Column("evening_sent_on", sa.Date(), nullable=True),
        sa.Column("alerts_sent_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failing_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "morning_hour BETWEEN 0 AND 23",
            name=op.f("ck_push_subscription_morning_hour_valid"),
        ),
        sa.CheckConstraint(
            "evening_hour BETWEEN 0 AND 23",
            name=op.f("ck_push_subscription_evening_hour_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["user.id"],
            name=op.f("fk_push_subscription_user_id_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_push_subscription")),
        sa.UniqueConstraint("endpoint", name=op.f("uq_push_subscription_endpoint")),
    )
    op.create_index(
        op.f("ix_push_subscription_user_id"),
        "push_subscription",
        ["user_id"],
        unique=False,
    )
    _kind_check(KINDS_AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM notification WHERE kind = 'reminders_stopped'")
    _kind_check(KINDS_BEFORE)
    op.drop_index(op.f("ix_push_subscription_user_id"), table_name="push_subscription")
    op.drop_table("push_subscription")
