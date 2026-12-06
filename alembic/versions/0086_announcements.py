"""The operator gets a voice of their own

Revision ID: 0086
Revises: 0085
Create Date: 2026-08-23

Community announcements and service announcements need different surfaces. A
service announcement (maintenance, changes to the instance) is a ribbon across
the top, not a promoted message.

Until now the only way to reach everybody was Promote, which is a MEMBER lifting
a member's words into the stream. A maintenance notice is not content: it is
true for a window rather than at a moment, and it must stop being true on its
own. Sending it through the stream would leave the operator's voice sitting
there after it was wrong.

Two tables:

`announcements` — heading, body, importance, and a REQUIRED window. Both ends
required is the decision worth stating: an announcement with no end is a banner
somebody forgets to take down, and a permanently lit ribbon teaches a community
to stop seeing ribbons, which costs the next one its whole value. A CHECK
enforces `ends_at > starts_at` so an inverted window cannot be stored at all —
it would be invisible rather than wrong, which is the harder bug to notice.

`announcement_dismissals` — a row per (announcement, person). Deliberately not
the watermark `community_rules` uses (`users.rules_ack_version` against
`site_settings.rules_version`); that works only because there is exactly one
rules document, and several announcements can be live at once.

`created_by` is SET NULL: losing the admin account must not take the notice with
it, the same call `suspension_report_id` made in 0082.

Nothing to backfill — there are no announcements yet, and the window model means
there is no per-user state to seed either. Somebody who registers tomorrow gets
today's notice for free, because the query asks the clock rather than a list of
recipients.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0086"
down_revision = "0085"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "announcements",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("heading", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("importance", sa.Text(), nullable=False, server_default="info"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "importance IN ('info', 'warning', 'critical')", name="ck_announcements_importance"
        ),
        sa.CheckConstraint("ends_at > starts_at", name="ck_announcements_window"),
    )
    # Every page load asks "which are live right now", so the window is the index.
    op.create_index("ix_announcements_window", "announcements", ["starts_at", "ends_at"])

    op.create_table(
        "announcement_dismissals",
        sa.Column(
            "announcement_id",
            UUID(as_uuid=True),
            sa.ForeignKey("announcements.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("announcement_id", "user_id", name="pk_announcement_dismissals"),
    )
    # The read is "what has THIS person put away", so it needs the user side; the
    # announcement side is the primary key's leading column already.
    op.create_index("ix_announcement_dismissals_user", "announcement_dismissals", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_announcement_dismissals_user", table_name="announcement_dismissals")
    op.drop_table("announcement_dismissals")
    op.drop_index("ix_announcements_window", table_name="announcements")
    op.drop_table("announcements")
