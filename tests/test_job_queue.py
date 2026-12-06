"""Job retry backoff and claim timing. Pure values only, no database.

The backoff belongs to the queue, so every kind of deferred work shares it.
"""
from roundtable.jobs.queue import MAX_ATTEMPTS, RETRY_BASE, RETRY_MAX, STALE_LOCK, retry_delay
from roundtable.media.transcode import ANIMATED_TIMEOUT_MAX


def test_a_claim_outlasts_the_longest_transcode():
    # A claim older than STALE_LOCK is taken as abandoned. If a transcode may
    # run longer, a second worker starts the same job while the first is on it.
    assert STALE_LOCK.total_seconds() > ANIMATED_TIMEOUT_MAX


def test_first_retry_waits_one_base_interval():
    # `attempts` counts the try that just failed, so 1 means "one failure so far".
    assert retry_delay(1) == RETRY_BASE


def test_backoff_doubles():
    assert retry_delay(2) == RETRY_BASE * 2
    assert retry_delay(3) == RETRY_BASE * 4
    assert retry_delay(4) == RETRY_BASE * 8


def test_backoff_is_capped():
    # Without a cap, a job that keeps failing would drift into never running.
    assert retry_delay(50) == RETRY_MAX
    assert retry_delay(MAX_ATTEMPTS) <= RETRY_MAX


def test_never_returns_a_zero_or_negative_delay():
    # A zero delay would spin the worker against a failing job.
    for attempts in range(0, MAX_ATTEMPTS + 2):
        assert retry_delay(attempts) >= RETRY_BASE


def test_gives_up_before_the_cap_would_matter_forever():
    # The point of MAX_ATTEMPTS: a poisoned job stops retrying rather than
    # running at RETRY_MAX forever. It is dead-lettered, not deleted — the row
    # and its error survive so admin can show them.
    assert MAX_ATTEMPTS > 1
    assert retry_delay(MAX_ATTEMPTS - 1) <= RETRY_MAX
