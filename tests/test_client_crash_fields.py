"""Shaping a crash report before it is logged."""
from roundtable.client.routes import crash_fields


def test_fields_are_trimmed_and_the_summary_kept_to_one_line():
    fields = crash_fields(
        {"kind": "anr", "summary": "Input dispatching timed out\n  waiting", "version": " v1 ", "detail": "trace"}
    )

    assert fields == {
        "kind": "anr",
        "summary": "Input dispatching timed out waiting",
        "detail": "trace",
        "version": "v1",
        "device": "?",
    }


def test_an_unknown_kind_is_kept_as_unknown_rather_than_trusted():
    assert crash_fields({"kind": "<script>", "summary": "x"})["kind"] == "?"


def test_a_report_needs_a_summary():
    assert crash_fields({"detail": "trace"}) is None
    assert crash_fields("not a dict") is None


def test_a_huge_trace_is_cut():
    fields = crash_fields({"summary": "x", "detail": "y" * 1_000_000})

    assert len(fields["detail"]) == 64_000
