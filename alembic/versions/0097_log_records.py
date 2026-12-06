"""log_records — the logs an operator can read without shelling into a container

A self-hosted instance's logs live in `docker logs`. Which means "why did this
member get a 403 last night" is answered by shelling in and scrolling, if the
container has not been restarted since — a bad enough experience that the
question mostly goes unanswered. "digging through docker logs is already
difficult... we want troubleshooting to be relatively easy and not hurt to use".

**Not a replacement for stdout.** Everything still goes there. This table is
unreachable exactly when Postgres is what is broken, which is precisely when a
log matters — so both are kept and this is the convenient copy.

Two shapes share one table because an operator's question spans both.
Application lines carry no request context and leave those columns null; request
lines carry method/path/status/duration/member/ip and are written only when a
request FAILED or was SLOW, unless the operator turns on capturing everything.
"What was this member doing when it broke" is one question.

`ip` is the first column in this system that stores an address ON PURPOSE, with
a policy over it. Until now they survived indefinitely as a side effect:
`rate_limit_events.bucket` holds `login:ip:<addr>`, and its only cleanup runs
for the bucket being checked at the moment it is checked — so an address seen
once was kept forever. That is what prompted this.

Both indexes exist for queries the viewer actually makes. The table is expected
to be the largest in the schema and is bounded twice — by `log_retention_days`
and by a hard row cap, because a window in days does not bound a burst.
"""
from alembic import op
import sqlalchemy as sa

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None

LEVELS = "('debug', 'info', 'warning', 'error', 'critical')"


def upgrade() -> None:
    op.create_table(
        "log_records",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("logger", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("exc_text", sa.Text(), nullable=True),
        sa.Column("method", sa.Text(), nullable=True),
        sa.Column("path", sa.Text(), nullable=True),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        # SET NULL, not CASCADE: deleting a member must not delete the evidence
        # of what went wrong, but it must take their identity out of it.
        sa.Column(
            "user_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("ip", sa.Text(), nullable=True),
        sa.CheckConstraint(f"level IN {LEVELS}", name="ck_log_level"),
    )
    op.create_index("ix_log_records_at", "log_records", [sa.text("at DESC")])
    op.create_index("ix_log_records_level_at", "log_records", ["level", sa.text("at DESC")])

    # How long a line is kept, and the ceiling that bounds a burst the window
    # cannot. 14 days is long enough to answer "what happened last week" and
    # short enough that the table is not a permanent record of who connected.
    op.add_column(
        "site_settings",
        sa.Column("log_retention_days", sa.Integer(), nullable=False, server_default="14"),
    )
    op.add_column(
        "site_settings",
        sa.Column("log_max_rows", sa.Integer(), nullable=False, server_default="200000"),
    )
    # Off by default. On, every request is recorded rather than only the ones
    # that failed or were slow — the switch an operator flips while actively
    # chasing something, and turns off after.
    op.add_column(
        "site_settings",
        sa.Column(
            "log_capture_all_requests",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "log_capture_all_requests")
    op.drop_column("site_settings", "log_max_rows")
    op.drop_column("site_settings", "log_retention_days")
    op.drop_index("ix_log_records_level_at", table_name="log_records")
    op.drop_index("ix_log_records_at", table_name="log_records")
    op.drop_table("log_records")
