"""In-app update endpoints for the native Android client.

The server bakes a COMPATIBLE signed APK + a JSON version sidecar into its image
at build time — CI fetches them from the roundtable-android release (the version
contract) — so the app self-updates without an app store.

Both endpoints require login: the APK is large, so anonymous access is a
bandwidth-abuse vector, and the app's update check runs post-login anyway.
`/api/client/apk` is additionally per-user throttled. Both return a graceful 404
when no APK is bundled (dev / pre-release), which the app treats as "no update
channel available." Mirrors Minstrel's internal/api/client_assets.go.

`/api/client/crash` is the exception, and takes reports signed out too.
"""
import json
import logging
import os

from quart import Blueprint, jsonify, request, send_file

from roundtable.auth.ratelimit import RateLimitExceeded, check_and_record
from roundtable.auth.sessions import current_user_id
from roundtable.clientip import client_ip
from roundtable.models import async_session

client_bp = Blueprint("client", __name__, url_prefix="/api/client")

logger = logging.getLogger("roundtable.client")

APK_FILENAME = "roundtable.apk"
VERSION_FILENAME = "roundtable.apk.version"


def _client_dir() -> str:
    # ROUNDTABLE_CLIENT_APK_DIR overrides for dev; the default matches the
    # Dockerfile COPY destination where CI bakes the fetched signed APK + sidecar.
    return os.environ.get("ROUNDTABLE_CLIENT_APK_DIR") or "/app/client"


def _read_sidecar() -> dict | None:
    """The version contract, as the roundtable-android release lane wrote it.

    JSON, because it carries three separate values (name, code, channel) and a
    positional line has no safe place for a new one: a reader splitting on the
    first space would hand `int()` "3505892 dev", report no version code, and
    send the app back to comparing names, silently and on a green build.

    Returns None for everything unreadable, which both callers turn into the
    "no update channel" state the app already shrugs at. That deliberately
    includes a sidecar in the OLD format: this file is written by a different
    repo and fetched at image-build time, so during the changeover a new server
    can meet an old file. Reporting no channel for one build is recoverable;
    500-ing every update check is not.
    """
    try:
        with open(os.path.join(_client_dir(), VERSION_FILENAME), encoding="utf-8") as fh:
            sidecar = json.load(fh)
    except (OSError, ValueError):
        return None
    # A sidecar with no readable version is not a sidecar. Everything else in it
    # is optional, but this is the one field both callers need.
    if not isinstance(sidecar, dict) or not isinstance(sidecar.get("version"), str):
        return None
    return sidecar if sidecar["version"].strip() else None


@client_bp.route("/version", methods=["GET"])
async def client_version():
    if current_user_id() is None:
        return jsonify({"error": "not_authenticated"}), 401
    directory = _client_dir()
    apk_path = os.path.join(directory, APK_FILENAME)
    if not os.path.isfile(apk_path):
        return jsonify({"error": "no_client_apk"}), 404
    sidecar = _read_sidecar()
    if sidecar is None:
        return jsonify({"error": "no_client_version"}), 404

    code = sidecar.get("version_code")
    # `bool` is an `int` in Python, so a sidecar carrying `true` here would sail
    # through a bare isinstance check and be compared as 1 — older than every
    # real build.
    if isinstance(code, bool) or not isinstance(code, int):
        code = None

    # `version` is what a person reads. `version_code` is what the DECISION runs
    # on: it is minutes-since-2020 stamped at build time, so it increases across
    # every branch and lane, and comparing two integers cannot be defeated by a
    # version string somebody formats differently. Parsing names instead would
    # let a suffix like `-dev` silently stop a channel's own updates.
    body = {
        "version": sidecar["version"].strip(),
        "version_code": code,
        "apk_url": "/api/client/apk",
        "size_bytes": os.path.getsize(apk_path),
    }

    # Channel is a THIRD value, beside the version rather than inside it, so
    # neither has to be parsed out of the other.
    #
    # OMITTED, not blank, when the build cannot say: an APK built before this
    # field existed says "I don't know" by not having the key, and a blank one
    # should reuse that path rather than inventing a second spelling of unknown
    # for every reader to special-case. Reported verbatim rather than checked
    # against a list of known channels — a build claiming something unexpected
    # is more useful shown than dropped.
    channel = sidecar.get("channel")
    if isinstance(channel, str) and channel.strip():
        body["channel"] = channel.strip()

    # The APK's SHA-256, as the release lane computed it beside the build. The
    # app checks its download against this before handing it to the installer,
    # so a truncated or corrupted file is caught as a failed download rather
    # than surfacing as an installer refusal that reads like a broken release.
    # Omitted when the sidecar predates it or carries something that is not one.
    if _is_sha256(sidecar.get("sha256")):
        body["sha256"] = sidecar["sha256"].lower()

    return jsonify(body), 200


def _is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdefABCDEF" for c in value)


@client_bp.route("/apk", methods=["GET"])
async def client_apk():
    uid = current_user_id()
    if uid is None:
        return jsonify({"error": "not_authenticated"}), 401
    apk_path = os.path.join(_client_dir(), APK_FILENAME)
    if not os.path.isfile(apk_path):
        return jsonify({"error": "no_client_apk"}), 404
    # The ETag is the APK's content hash when the sidecar carries one: the same
    # bytes keep the same tag across image rebuilds, where the file-time tag
    # send_file would make changes with every image even when the app did not.
    sidecar = _read_sidecar() or {}
    etag = f'"{sidecar["sha256"].lower()}"' if _is_sha256(sidecar.get("sha256")) else None
    # Answered before the throttle, so re-checking a copy you already have, or
    # resuming a download of the same file, never uses up the allowance; only
    # fetching a whole copy counts.
    if etag and etag in request.headers.get("If-None-Match", ""):
        return "", 304, {"ETag": etag}
    resuming = bool(etag and request.headers.get("Range") and request.headers.get("If-Range") == etag)
    if not resuming:
        # Three a minute: a person whose download stalls taps the link again at
        # once, and refusing that hands them a JSON error saved as a file. Three
        # still keeps the endpoint useless for pulling the image apart.
        async with async_session() as db:
            try:
                await check_and_record(db, f"client_apk:{uid}", limit=3, window_seconds=60)
                await db.commit()
            except RateLimitExceeded as exc:
                resp = jsonify({"error": "rate_limited", "retry_after": exc.retry_after_seconds})
                resp.headers["Retry-After"] = str(exc.retry_after_seconds)
                return resp, 429
    # conditional=True enables Range requests so an install can resume on a flaky
    # network; the Android package mimetype is what PackageInstaller expects.
    #
    # `download_name` is not cosmetic. Without it a browser names the file after
    # the URL's last segment and the mime's extension — so `/api/client/apk`
    # saved as `apk.apk`, which tells nobody what it is or which build it was.
    response = await send_file(
        apk_path,
        mimetype="application/vnd.android.package-archive",
        conditional=True,
    )
    # Set on the response rather than passed to send_file: the media download
    # route does it this way (media/routes.py) and that one is known to work,
    # where send_file's own attachment kwarg was renamed between Flask versions
    # and Quart tracks Flask.
    response.headers["Content-Disposition"] = f'attachment; filename="{_download_name()}"'
    if etag:
        response.headers["ETag"] = etag
    return response


def _download_name() -> str:
    """What the APK should be called once it is on somebody's device.

    Carries the version, because a phone's download folder collects these and
    `roundtable.apk (3)` is not an answer to "which one is newest". Falls back to
    the bare name when the sidecar is unreadable — the file is still the file.

    Only the version name goes in, never the whole sidecar: the ordering key
    and a space have no place in a filename.

    The character filter is not paranoia about our own CI. This value crosses a
    repo boundary and lands inside a quoted `Content-Disposition` header, where
    a stray quote truncates the filename and a CR/LF would end the header
    early — so it is narrowed to what a version can legitimately contain.
    """
    sidecar = _read_sidecar()
    version = "".join(c for c in sidecar["version"].strip() if c.isalnum() or c in "._-") if sidecar else ""
    return f"roundtable-{version}.apk" if version else APK_FILENAME


# What the app's CrashRecorder can say about how it ended, plus
# "background": a failure the app caught and carried on from.
CRASH_KINDS = frozenset({"exception", "native", "anr", "system", "background"})
_SUMMARY_CHARS = 500
_LABEL_CHARS = 100
# The app clips its own trace to 64k; the log's trace column holds 20k
# (EXC_CHARS), and capture cuts it there.
_DETAIL_CHARS = 64_000
# A phone sends its one crash file and deletes it. More than a few an hour from
# one device is a loop worth hearing about once, not a stream to store.
_CRASH_LIMIT = 5
_CRASH_WINDOW_SECONDS = 3600


def crash_fields(payload) -> dict | None:
    """The report's fields, trimmed to size, or None when it is not a report."""
    if not isinstance(payload, dict):
        return None
    summary = payload.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        return None

    def text(name: str, limit: int) -> str:
        value = payload.get(name)
        return value.strip()[:limit] if isinstance(value, str) and value.strip() else "?"

    kind = payload.get("kind")
    return {
        "kind": kind if kind in CRASH_KINDS else "?",
        # One line, so the admin Logs list stays one row per crash.
        "summary": " ".join(summary.split())[:_SUMMARY_CHARS],
        "detail": payload["detail"][:_DETAIL_CHARS] if isinstance(payload.get("detail"), str) else "",
        "version": text("version", _LABEL_CHARS),
        "device": text("device", _LABEL_CHARS),
    }


@client_bp.route("/crash", methods=["POST"])
async def client_crash():
    """A crash report from the Android app, into the admin Logs.

    The app sends it from safe mode, or on the next launch that gets going,
    so a crash can be read without ADB. Signed out is allowed, because the
    crash may be what stood between the person and signing in; a signed-in
    report names its user. It goes to this server only, never a third party,
   as one ERROR on `roundtable.client` with the trace as its detail.
    """
    fields = crash_fields(await request.get_json(silent=True))
    if fields is None:
        return jsonify({"error": "not_a_crash_report"}), 400
    uid = current_user_id()
    survived = fields["kind"] == "background"
    async with async_session() as db:
        # A caught background error counts against its own bucket, so a phone
        # that keeps hitting one cannot spend the limit a real crash needs.
        prefix = "client_bg" if survived else "client_crash"
        bucket = f"{prefix}:{uid}" if uid else f"{prefix}_ip:{await client_ip(db)}"
        try:
            await check_and_record(db, bucket, limit=_CRASH_LIMIT, window_seconds=_CRASH_WINDOW_SECONDS)
            await db.commit()
        except RateLimitExceeded as exc:
            resp = jsonify({"error": "rate_limited", "retry_after": exc.retry_after_seconds})
            resp.headers["Retry-After"] = str(exc.retry_after_seconds)
            return resp, 429
    logger.log(
        logging.WARNING if survived else logging.ERROR,
        "android app %s in %s on %s%s: %s",
        "caught a background error" if survived else f"crashed ({fields['kind']})",
        fields["version"],
        fields["device"],
        f" for user {uid}" if uid else ", signed out",
        fields["summary"],
        extra={"detail": fields["detail"] or None},
    )
    return "", 204
