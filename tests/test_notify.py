"""Notifications are created in exactly one place.

A helper nobody is obliged to use is a convention, and a convention is what the
next module quietly breaks. This is the obligation.

It matters more than tidiness now that a notification also has to be
*delivered*: the Android client has no push transport of its own, so it learns
about a notification by being told over the realtime socket. A `db.add(
Notification(...))` that skips `notifications/emit.notify` writes a row that is
readable in the app and invisible on a phone — a failure with no error, no log
line, and nothing in the diff to notice.
"""
import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parent.parent / "src" / "roundtable"

# Where the class may legitimately be named: its own definition, and the helper
# that is allowed to construct it.
ALLOWED = {"models/notification.py", "notifications/emit.py"}

CONSTRUCTION = re.compile(r"\bNotification\s*\(")


def _sources():
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if rel not in ALLOWED:
            yield rel, path.read_text()


def test_notifications_are_only_constructed_by_the_helper():
    offenders = []
    for rel, text in _sources():
        for lineno, line in enumerate(text.split("\n"), 1):
            if CONSTRUCTION.search(line):
                offenders.append(f"{rel}:{lineno}: {line.strip()}")
    assert not offenders, (
        "Notification(...) constructed outside notifications/emit.py — the row "
        "would be written without the realtime announcement, so it would never "
        "reach a phone. Use notify() / notify_many() instead:\n  "
        + "\n  ".join(offenders)
    )


def test_the_helper_actually_announces():
    # Guards the other half: the test above is only worth having while the one
    # allowed construction site is also the one that publishes. If someone
    # removes the publish call, every notification silently stops reaching
    # Android and nothing else here would notice.
    emit = (SRC / "notifications" / "emit.py").read_text()
    assert "publish(" in emit
    assert CONSTRUCTION.search(emit)


def test_every_emitted_kind_is_a_declared_kind():
    # `kind=` is a bare string at each call site and the column is CHECK-gated,
    # so a typo is an INSERT that fails in production and nowhere earlier.
    from roundtable.models.notification import NOTIFICATION_KINDS

    used = set()
    for _rel, text in _sources():
        used |= set(re.findall(r'kind="([a-z_]+)"', text))
    # Only judge strings that look like notification kinds — `kind=` is also used
    # for media assets ("image") and rooms ("dm"/"standing").
    suspects = {k for k in used if "_" in k or k in NOTIFICATION_KINDS}
    unknown = suspects - set(NOTIFICATION_KINDS)
    assert not unknown, f"kind= values that are not notification kinds: {sorted(unknown)}"


def test_the_model_and_the_migration_agree_about_kinds():
    """The check 0065 was written to make unnecessary.

    0064 rebuilt `ck_notifications_kind` from `models/notification.py`, which was
    three kinds stale, and silently broke every group-review notification: the
    model looked authoritative and was not, and a DROP-then-ADD faithfully
    reproduced the wrong list. Nothing failed until an INSERT in production.

    So this compares the two sources directly. It reads the LAST migration that
    touches the constraint, because that is what the database actually has.
    """
    from roundtable.models.notification import NOTIFICATION_KINDS

    versions = pathlib.Path(__file__).resolve().parent.parent / "alembic" / "versions"
    touching = sorted(
        p for p in versions.glob("*.py") if "ck_notifications_kind" in p.read_text()
    )
    assert touching, "no migration defines ck_notifications_kind"
    latest = touching[-1].read_text()

    # The list `upgrade()` installs — the first `kind IN (...)` in the file, by
    # the convention every one of these migrations follows.
    block = re.search(r"kind IN \((.*?)\)", latest, re.DOTALL)
    assert block, f"could not find the whitelist in {touching[-1].name}"
    in_migration = set(re.findall(r"'([a-z_]+)'", block.group(1)))

    assert in_migration == set(NOTIFICATION_KINDS), (
        f"{touching[-1].name} and models/notification.py disagree. "
        f"only in the migration: {sorted(in_migration - set(NOTIFICATION_KINDS))}; "
        f"only in the model: {sorted(set(NOTIFICATION_KINDS) - in_migration)}"
    )
