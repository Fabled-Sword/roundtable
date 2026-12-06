from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base

# Every recurring background sweep in the system. Names are constants rather
# than free strings at the call sites so a typo is a NameError instead of a
# second row nobody notices — the failure this table exists to prevent is a
# silent one, and "retenton" sitting quietly beside "retention" would be
# exactly that shape again.
#
# DIGEST and RETENTION share the nightly wake in notifications/digest.py.
# ENGAGEMENT is its own loop in engagement/jobs.py on an admin-tunable
# interval, which is why the cadence lives on the row rather than here.
DIGEST = "digest"
RETENTION = "retention"
ENGAGEMENT = "engagement"
SWEEPS = (DIGEST, RETENTION, ENGAGEMENT)

# Human labels for the admin card. The row's name is an identifier; this is
# what an operator reads, and it should say what stops happening rather than
# which module it lives in.
LABELS = {
    DIGEST: "Daily digest email",
    RETENTION: "Nightly cleanup",
    ENGAGEMENT: "Engagement recompute",
}


class ScheduledRun(Base):
    """How the last run of one nightly sweep went.

    The counterpart to `Job`'s dead-letter, for work that is not queued. A job
    that fails leaves a row; so does a sweep, here, so a month of missed
    retention passes is read on the admin page rather than noticed as a symptom.

    ONE ROW PER SWEEP, upserted. The question is "is the nightly work
    happening", and the latest outcome answers it — a row per run would grow
    forever and need the very retention pass it is reporting on.

    **`last_ok_at` is the column that carries the severity.** "Failed last
    night" and "has not succeeded since July" are the same `ok = False` and want
    very different reactions from the person reading them; the gap between
    `last_run_at` and `last_ok_at` is the only thing that separates them.

    **And `last_run_at` moving on success is what makes a dead scheduler
    visible.** The loop swallows per-sweep exceptions on purpose, so the one
    failure it structurally cannot report is the loop itself dying: no
    exception, no record, nothing running again, ever. There is no error to
    show for that — only a timestamp that stopped advancing, which is why this
    is written on the good nights too and not just the bad ones.
    """

    __tablename__ = "scheduled_runs"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    last_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Capped at the same 500 chars as `jobs.last_error`: enough to name the
    # fault, not so much that the row becomes somewhere logs are kept.
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Written by the sweep, because it is the only thing that reliably knows its
    # own cadence. Two of these are nightly and one runs on an interval an admin
    # can change without a restart, so a single staleness threshold would either
    # cry wolf on the daily pair or stay quiet for weeks on the frequent one.
    expected_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
