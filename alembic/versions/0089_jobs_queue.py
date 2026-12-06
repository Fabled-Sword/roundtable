"""jobs — one durable queue, and a dead letter that survives

`unfurl_jobs` becomes `jobs`: same machinery, more than one kind of work, and
one change that matters on its own.

**A failed job used to delete itself.** The worker wrote `last_error` when it
was going to retry, then DELETED the row once it gave up — so the error was
kept for failures that would fix themselves and destroyed for the ones that
needed a person. The only trace of permanently broken background work was a log
line, which on a self-hosted instance nobody reads. `state` is what fixes that:
a job that exhausts its attempts goes to `dead` and stays, with its error, for
the admin surface to show and retention to sweep.

Renamed rather than rebuilt, so anything queued when the deploy lands still
runs. Existing rows are unfurl jobs by definition, which is what the `kind`
backfill says.

Revision ID: 0089
Revises: 0088
"""
import sqlalchemy as sa
from alembic import op

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.rename_table("unfurl_jobs", "jobs")

    # Every row that exists is an unfurl job — the table had no other kind.
    # server_default stays afterwards: it makes the column safe for any writer
    # that predates the code deploy, and costs nothing once they all pass kind.
    op.add_column(
        "jobs",
        sa.Column("kind", sa.Text(), nullable=False, server_default="unfurl"),
    )
    op.add_column(
        "jobs",
        sa.Column("state", sa.Text(), nullable=False, server_default="pending"),
    )
    op.add_column("jobs", sa.Column("died_at", sa.DateTime(timezone=True), nullable=True))

    # The old constraints carry the old table's name and the old whitelists.
    # Adding a value to a CHECK-gated column means dropping and re-adding it in
    # the same change — here that is 'transcode' on kind and
    # 'media_asset' on target_type.
    op.drop_constraint("ck_unfurl_jobs_target_type", "jobs", type_="check")
    op.create_check_constraint(
        "ck_jobs_target_type", "jobs", "target_type IN ('post', 'message', 'media_asset')"
    )
    op.create_check_constraint("ck_jobs_kind", "jobs", "kind IN ('unfurl', 'transcode')")
    op.create_check_constraint("ck_jobs_state", "jobs", "state IN ('pending', 'dead')")

    # One job per KIND per target now: a message's unfurl pass and a transcode
    # of an image in that same message are different work and must not collide.
    op.drop_constraint("uq_unfurl_jobs_target", "jobs", type_="unique")
    op.create_unique_constraint("uq_jobs_target", "jobs", ["kind", "target_type", "target_id"])

    op.drop_index("ix_unfurl_jobs_due", table_name="jobs")
    op.create_index("ix_jobs_due", "jobs", ["state", "kind", "run_after"])
    op.create_index("ix_jobs_dead", "jobs", ["died_at"])


def downgrade() -> None:
    # Anything that isn't an unfurl job has no home in the old table, and a dead
    # row has no way to be expressed there at all — the old schema's only way to
    # say "gave up" was to not exist. Both are dropped rather than silently
    # becoming pending unfurl work.
    op.execute("DELETE FROM jobs WHERE kind <> 'unfurl' OR state = 'dead'")

    op.drop_index("ix_jobs_dead", table_name="jobs")
    op.drop_index("ix_jobs_due", table_name="jobs")
    op.create_index("ix_unfurl_jobs_due", "jobs", ["run_after"])

    op.drop_constraint("uq_jobs_target", "jobs", type_="unique")
    op.create_unique_constraint("uq_unfurl_jobs_target", "jobs", ["target_type", "target_id"])

    op.drop_constraint("ck_jobs_state", "jobs", type_="check")
    op.drop_constraint("ck_jobs_kind", "jobs", type_="check")
    op.drop_constraint("ck_jobs_target_type", "jobs", type_="check")
    op.create_check_constraint(
        "ck_unfurl_jobs_target_type", "jobs", "target_type IN ('post', 'message')"
    )

    op.drop_column("jobs", "died_at")
    op.drop_column("jobs", "state")
    op.drop_column("jobs", "kind")

    op.rename_table("jobs", "unfurl_jobs")
