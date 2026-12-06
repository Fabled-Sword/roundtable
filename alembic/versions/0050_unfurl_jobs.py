"""unfurl_jobs — durable queue for server-side link unfurling

Revision ID: 0050
Revises: 0049
Create Date: 2026-08-01

Unfurl was previously an in-process `asyncio.create_task`, which meant a worker
restart between "post committed" and "links resolved" silently dropped the
unfurl forever. This table makes the work survive that: the job row is written
in the SAME transaction as the post/message/comment, so if the content exists,
the intent to unfurl it exists too.

A queue rather than a periodic re-scan of bodies, deliberately. A sweep would
have to infer what still needs unfurling from the content, and it cannot tell
"nobody has resolved this yet" apart from "the author deleted the card they
didn't want" — so it would resurrect deleted previews forever. A job exists
because a write happened, and once it succeeds or gives up it is gone.

target_type lands behind a CHECK whitelist in this same change.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "unfurl_jobs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        # Polymorphic like reactions/content_scores — no FK, because the three
        # body tables have nothing else in common and a dead target is handled
        # by the worker (it just drops the job).
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", UUID(as_uuid=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        # When this job becomes eligible. Backoff pushes it forward on failure.
        sa.Column(
            "run_after", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        # Claim marker. A worker that dies mid-job leaves this set; the claim
        # query reclaims anything held longer than the stale timeout.
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "target_type IN ('post', 'message', 'comment')", name="ck_unfurl_jobs_target_type"
        ),
    )
    # One pending job per body: editing something that's already queued resets
    # the existing job rather than stacking a second pass over the same content.
    op.create_unique_constraint(
        "uq_unfurl_jobs_target", "unfurl_jobs", ["target_type", "target_id"]
    )
    # The claim query's access path: due jobs, oldest first.
    op.create_index("ix_unfurl_jobs_due", "unfurl_jobs", ["run_after"])


def downgrade() -> None:
    op.drop_index("ix_unfurl_jobs_due", table_name="unfurl_jobs")
    op.drop_constraint("uq_unfurl_jobs_target", "unfurl_jobs", type_="unique")
    op.drop_table("unfurl_jobs")
