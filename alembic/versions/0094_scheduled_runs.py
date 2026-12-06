"""scheduled_runs — the nightly sweeps leave a mark

The other half of what `0089` did for queued work. A job that fails now
dead-letters and is readable in admin; a SCHEDULED sweep that fails still
terminates in `logger.exception` and nothing else, which on a self-hosted box
nobody reads. The digest and the retention sweep could fail every night for a
month with no surface anywhere saying so.

ONE ROW PER SWEEP, upserted — not a history table. The question an operator
asks is "is the nightly work happening", which is answered by the latest
outcome; a row per run would grow forever and need its own retention, which is
the fault `retention.py` exists to prevent. Two rows, bounded by construction.

`last_ok_at` is separate from `last_run_at` and is the load-bearing column. With
only "last run, and it failed" a sweep that has been broken for a month looks
exactly like one that broke last night. The gap between the two is the severity.

And `last_run_at` advancing on SUCCESS is what makes a dead scheduler visible.
The loop catches per-sweep exceptions to stay alive, so the failure mode it
cannot report is itself dying — no exception, no record, just nothing ever
running again. Staleness is the only signal for that, and it needs a timestamp
that moves on the good nights to be measured against.

No CHECK on `name`: a sweep is defined by code that calls in here, and gating
the column would mean a migration every time one is added for a
whitelist nothing enforces a decision with.

Revision ID: 0094
Revises: 0093
"""
import sqlalchemy as sa
from alembic import op

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scheduled_runs",
        sa.Column("name", sa.Text(), primary_key=True),
        # When it last FINISHED, success or not. Moves every night the sweep
        # runs at all, which is what staleness is measured from.
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        # Bounded to the same 500 chars as jobs.last_error, for the same reason:
        # enough to identify the fault, not enough to make the row a log sink.
        sa.Column("last_error", sa.Text(), nullable=True),
        # When it last SUCCEEDED. Null means it has never had a good night since
        # this table existed — which is a different and worse answer than "it
        # failed last night".
        sa.Column("last_ok_at", sa.DateTime(timezone=True), nullable=True),
        # How often this sweep EXPECTS to run, written by the sweep itself.
        #
        # Staleness cannot be one constant here: digest and retention ride a
        # nightly wake, but the engagement recompute runs on an interval an
        # admin can change at runtime without a restart. A single threshold
        # would either cry wolf on the daily pair or stay silent for weeks on a
        # frequent one. The writer is the only thing that reliably knows its own
        # cadence, so it says, and the reader compares rather than consulting a
        # table of expectations that drifts from the code.
        sa.Column("expected_interval_seconds", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("scheduled_runs")
