"""The log writer's promises, all of which are about what it must NOT do.

An operator turns on a log to find out why the app is misbehaving. A log that
can slow the app, break a request, or grow without limit has made the problem
worse — so these are the load-bearing tests, not the ones about a record
arriving.
"""
import logging

import pytest

from roundtable.logs import capture


@pytest.fixture(autouse=True)
def _drain():
    capture._queue.clear()
    capture._dropped = 0
    yield
    capture._queue.clear()
    capture._dropped = 0


def _handler() -> capture.DatabaseLogHandler:
    # No formatter, matching `install()`: the handler reads the message and the
    # traceback off the record itself rather than letting a formatter join them.
    return capture.DatabaseLogHandler()


def _record(msg: str = "hello", level: int = logging.WARNING, name: str = "roundtable.test"):
    return logging.LogRecord(name, level, __file__, 1, msg, None, None)


def test_a_record_is_queued_rather_than_written():
    """The whole design in one assertion: `emit` does no I/O. If this ever
    starts touching the database, it is doing it inside whatever request
    happened to log."""
    _handler().emit(_record())

    assert capture.queued() == 1
    assert capture._queue[0]["message"] == "hello"
    assert capture._queue[0]["level"] == "warning"


def test_the_queue_is_bounded_and_says_what_it_dropped():
    """A burst must cost records, never memory — and the count is the point.

    A log that quietly stops recording is worse than no log: the operator reads
    a calm screen and concludes nothing happened. `dropped()` is what the admin
    surface shows so that cannot happen.
    """
    handler = _handler()
    for i in range(capture.MAX_QUEUED + 25):
        handler.emit(_record(f"line {i}"))

    assert capture.queued() == capture.MAX_QUEUED
    assert capture.dropped() == 25


def test_the_writer_does_not_log_about_itself():
    """Without this, one failed flush logs an error, which enqueues a record,
    which fails to flush, which logs an error."""
    _handler().emit(_record("flush failed", name="roundtable.logs.capture"))

    assert capture.queued() == 0


def test_a_broken_record_cannot_raise_into_the_caller():
    """`logging` catches handler exceptions, and that is not enough: a handler
    that throws on every record turns one fault into a storm about logging. So
    it does not throw.

    A `%d` with a string argument makes `getMessage()` itself raise, which is
    the real failure this guards — a caller logging something malformed must get
    a missing log line, never an exception out of its own logging call.
    """
    broken = logging.LogRecord("roundtable.test", logging.ERROR, __file__, 1, "%d", ("nope",), None)

    _handler().emit(broken)  # must not raise

    assert capture.queued() == 0


def test_a_nonstandard_level_lands_on_the_nearest_real_one():
    """`level` is CHECK-gated, and a custom level would fail the INSERT for the
    whole batch it happened to share. Nearest standard level below is a better
    answer than losing two hundred unrelated records."""
    logging.addLevelName(25, "NOTICE")
    _handler().emit(_record("odd", level=25))

    assert capture._queue[0]["level"] == "info"


def test_a_traceback_is_kept_apart_from_the_message():
    """The viewer collapses it. A list where every row is twenty lines tall is
    not a list anybody scans."""
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = logging.LogRecord(
            "roundtable.test", logging.ERROR, __file__, 1, "it broke", None, sys.exc_info()
        )
    _handler().emit(record)

    row = capture._queue[0]
    # The defect this caught on its first CI run: `Formatter.format` APPENDS the
    # traceback to the message, so it was stored twice — and the message cap
    # would have truncated it mid-frame.
    assert row["message"] == "it broke"
    assert "Traceback" not in row["message"]
    assert "ValueError: boom" in row["exc_text"]


def test_a_detail_passed_as_extra_is_kept_as_the_trace():
    """A phone's crash report has a trace that never happened in this process;
   it rides in as `extra={"detail": ...}` and lands where a traceback would."""
    _handler().emit(_record_with_detail("the app crashed", "Thread: main\n\tat a.b.C.d"))

    row = capture._queue[0]
    assert row["message"] == "the app crashed"
    assert row["exc_text"] == "Thread: main\n\tat a.b.C.d"


def _record_with_detail(msg: str, detail: str) -> logging.LogRecord:
    record = _record(msg, logging.ERROR)
    record.detail = detail
    return record
