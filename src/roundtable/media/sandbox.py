"""Decoding a member's upload at arm's length, with a clock on it.

`process_animated` is the one place this server runs a full decoder over bytes
somebody else chose — every frame, at whatever dimensions the file claims. Two
things about that were unbounded, and both were reachable by anyone with an
account:

* **Time.** Nothing capped a decode. `BATCH = 1`, so a pathological file did not
  merely take a long time; it held the transcode lane against every other member
  for as long as it liked, with no error and nothing to notice.
* **Memory.** A decompression bomb is a small file whose frames are enormous.
  You cannot refuse one before decoding starts — that is the point of it.

`asyncio.wait_for` around `run_in_executor` fixes neither. A Python thread
cannot be cancelled: the coroutine is abandoned, the work carries on holding the
same core and the same memory, and now nothing is even watching it. The timeout
would be a lie told to the queue.

So the decode happens in a CHILD PROCESS. Two properties follow, and both are
the security-relevant ones rather than tidiness:

* it can be **killed**, so the timeout is real;
* its address space is **its own**, so a bomb exhausts a process whose entire
  job was this one file, and the kernel's OOM killer takes that instead of the
  server.

`spawn`, not `fork`: the child must not inherit the event loop, the database
pool, or any open socket. It gets bytes and a path and hands back a dict.

A child that dies without answering — killed by the OOM reaper, or a decoder
segfault — is reported as a failure with a reason, not retried into the same
wall six more times, which would end with the job dead-lettered and the asset
left `pending` behind a spinner.
"""
from __future__ import annotations

import multiprocessing
import queue as queue_mod
import time

from roundtable.media.images import (
    InvalidImageError,
    OversizeAnimationError,
    process_animated,
)

# How often the parent looks for an answer. Short enough that noticing a dead
# child is prompt, long enough that waiting costs nothing measurable next to a
# decode. Not the timeout — that is the operator's, and is passed in.
POLL_SECONDS = 0.25
# After a kill, how long to wait for the process table to catch up. A child that
# somehow outlives this is left to the daemon flag rather than blocking the
# worker on it: the queue must keep moving.
KILL_GRACE = 5.0


class TranscodeTimeout(Exception):
    """The decode ran past the operator's budget and was killed."""


class TranscodeCrashed(Exception):
    """The decode process died without producing an answer.

    Distinct from a decoder error, which the child catches and reports: this is
    the case where there was nobody left to report it — an OOM kill, a segfault
    in a native decoder, a process that could not start.
    """


def _child(out, data: bytes, media_root: str, max_width: int, pixel_budget: int) -> None:
    """Run the decode and post a verdict back. Never raises into the child's
    exit code — the parent reads the queue, and an exception that only showed up
    as a non-zero exit would arrive as "crashed" with no cause attached."""
    try:
        result = process_animated(
            data, media_root, max_width=max_width, pixel_budget=pixel_budget
        )
    except OversizeAnimationError as exc:
        out.put(("oversize", str(exc)))
    except InvalidImageError as exc:
        out.put(("invalid", str(exc)))
    except BaseException as exc:  # noqa: BLE001 - the parent decides what this means
        out.put(("error", f"{type(exc).__name__}: {exc}"))
    else:
        out.put(("ok", result))


def _verdict(proc, out, timeout: float):
    """Wait for the child's answer, its death, or the deadline — whichever first.

    Polling rather than one long `get(timeout=...)` because those three outcomes
    are not the same and a single blocking read cannot tell them apart: a child
    that is OOM-killed one second in would otherwise be reported as a timeout a
    full minute later, which is both slow and wrong about the cause.
    """
    deadline = time.monotonic() + timeout
    while True:
        # Never wait past the deadline, even on the first read. The budget is
        # the operator's number and the poll interval is an implementation
        # detail; a read that blocked for a fixed slice would quietly grant a
        # short budget more time than it was given.
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TranscodeTimeout(f"processing ran past {timeout:g}s and was stopped")
        try:
            return out.get(timeout=min(POLL_SECONDS, remaining))
        except queue_mod.Empty:
            pass
        if not proc.is_alive():
            # One last look. A child can post its result and exit in the gap
            # between the read above timing out and this check, and treating
            # that as a crash would fail a transcode that actually worked.
            try:
                return out.get_nowait()
            except queue_mod.Empty:
                raise TranscodeCrashed(
                    f"the processing step stopped unexpectedly (exit {proc.exitcode})"
                ) from None


def run_bounded(
    data: bytes,
    media_root: str,
    *,
    max_width: int,
    pixel_budget: int,
    timeout: float,
) -> dict:
    """`process_animated`, in a process that can be killed. Blocking — call via
    an executor; the wait is bounded, so the thread is never stranded.

    Raises the decoder's own `OversizeAnimationError` / `InvalidImageError`
    unchanged, so callers reason about the same two refusals whether the decode
    ran here or in-process, plus `TranscodeTimeout` / `TranscodeCrashed` for the
    two things only a supervisor can see.
    """
    ctx = multiprocessing.get_context("spawn")
    out = ctx.Queue(1)
    # daemon: if this server goes down mid-decode the child goes with it. An
    # orphaned decoder holding a core with nothing left to collect its answer is
    # exactly the leak this module exists to prevent.
    proc = ctx.Process(
        target=_child,
        args=(out, data, media_root, max_width, pixel_budget),
        daemon=True,
    )
    proc.start()
    try:
        kind, payload = _verdict(proc, out, timeout)
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(KILL_GRACE)
        out.close()

    if kind == "ok":
        return payload
    if kind == "oversize":
        raise OversizeAnimationError(payload)
    if kind == "invalid":
        raise InvalidImageError(payload)
    raise TranscodeCrashed(payload)
