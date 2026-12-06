import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base

# Mirrors `logging`'s own names, lower-cased. Gated by a CHECK so a typo in a
# handler cannot quietly create a level the viewer's filter will never offer.
DEBUG = "debug"
INFO = "info"
WARNING = "warning"
ERROR = "error"
CRITICAL = "critical"
LEVELS = (DEBUG, INFO, WARNING, ERROR, CRITICAL)
# Ordered worst-last, which is what a "this level and above" filter needs.
LEVEL_ORDER = {name: i for i, name in enumerate(LEVELS)}

# Long enough for a real message with context; short enough that one runaway
# line cannot be a page of the table. Tracebacks have their own column and their
# own, larger allowance — they are the thing an operator actually needs whole.
MESSAGE_CHARS = 2000
EXC_CHARS = 20000


class LogRecord(Base):
    """One line an operator might need, kept where they can read it.

    A self-hosted instance's logs live in `docker logs`, which means "why did
    this member get a 403 last night" is answered by shelling into a container
    and scrolling — if the container has not been restarted since. That is a bad
    enough experience that the question mostly goes unanswered, which is the
    real cost.

    **Not a replacement for stdout.** Everything still goes there too. This
    table is unreachable exactly when Postgres is the thing that is broken, and
    that is precisely when somebody needs a log — so the two are kept, and this
    one is the convenient copy rather than the only one.

    Two shapes share the table because an operator's question spans both:
    application lines (a job that died, a sweep that failed, a traceback) carry
    no request context and leave those columns null; request lines carry
    method/path/status/duration and a member, and are written only for requests
    that FAILED or were SLOW unless an operator turns on capturing everything.
    Joining them in one stream is the point — "what was this member doing when
    it broke" is one question, not two.
    """

    __tablename__ = "log_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    # The logger's dotted name — `roundtable.jobs`, `roundtable.media.transcode`.
    # Worth keeping as its own column rather than folded into the message: it is
    # how an operator narrows to a subsystem without guessing at wording.
    logger: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # The formatted traceback, when there was one. Separate from `message`
    # because the viewer collapses it: a list where every row is twenty lines
    # tall is not a list anybody scans.
    exc_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Request context. All nullable — an application line has none of it, and
    # that absence is meaningful rather than missing data.
    method: Mapped[str | None] = mapped_column(Text, nullable=True)
    path: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # SET NULL rather than CASCADE: deleting a member must not delete the
    # evidence of what went wrong, but it must take their identity out of it.
    # The line survives; it stops being about a person.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # The address the request came from, resolved through the trusted-proxy hop
    # count (clientip.py). This is the first place in the system an IP is stored
    # ON PURPOSE, with a retention policy over it — before this they survived
    # indefinitely as a side effect of `rate_limit_events.bucket` holding
    # `login:ip:<addr>` with nothing sweeping it.
    ip: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        # Newest first, which is every query this table serves.
        Index("ix_log_records_at", at.desc()),
        # "Errors, newest first" is the other one, and the whole table is too
        # big to filter after ordering.
        Index("ix_log_records_level_at", "level", at.desc()),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "at": self.at.isoformat() if self.at else None,
            "level": self.level,
            "logger": self.logger,
            "message": self.message,
            "exc_text": self.exc_text,
            "method": self.method,
            "path": self.path,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "user_id": str(self.user_id) if self.user_id else None,
            "ip": self.ip,
        }
