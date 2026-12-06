"""Accepting a file that isn't a picture or a clip.

**The safety story here is different from the other two, and it is worth being
explicit about.** An image is re-encoded and an audio clip is parsed, so in both
cases the bytes are proven to be what they claim before we keep them. A save
file, a log, a PDF or a zip cannot be proven to be anything — there is no parser
we could run that would mean much, and running one for every format people share
would be a large attack surface bolted on for a small assurance.

So the bytes are treated as opaque and the safety comes from how they are
SERVED, never from what they are believed to be:

* stored under a `.bin` name we choose, so nothing about the uploader's filename
  reaches the filesystem or a static handler's mime guess;
* served only by the download route, which sets `Content-Disposition:
  attachment` and a content type of our choosing — never the uploader's, never
  sniffed. An HTML file or an SVG uploaded here is a download, not a page on our
  origin, which is the whole of the stored-XSS worry;
* never given to `send_from_directory`, which would guess a type from a path.

The extension allowlist is therefore NOT a safety control and shouldn't be
mistaken for one — a renamed file sails through it. It is a community-policy
control: what an operator wants people passing around in their space. The one
list that is about safety is the executable denylist, which holds regardless of
what an operator allows, because "download and run this" is the one outcome no
community wants to make convenient.
"""
import os
import uuid
from datetime import datetime, timezone

# What a file is served as. One type for everything: the browser is being told
# "save this", so a more specific claim buys nothing and invites inline
# rendering the moment some future header is added.
OUTPUT_MIME = "application/octet-stream"

# Never accepted, whatever the operator allows. Not because our server is at
# risk — it never executes any of this — but because a community should not be
# a convenient way to hand somebody a runnable file that arrived looking like a
# document.
BLOCKED_EXTENSIONS = frozenset(
    {
        "exe", "msi", "com", "scr", "bat", "cmd", "pif", "cpl", "dll",
        "app", "dmg", "pkg", "deb", "rpm", "apk", "jar",
        "sh", "bash", "zsh", "ps1", "psm1", "vbs", "vbe", "wsf", "wsh",
        "hta", "reg", "lnk", "so", "dylib",
    }
)

# The default allowlist: documents, archives, plain text and the odd save file.
# An operator widens or narrows it in Settings.
DEFAULT_EXTENSIONS = (
    "pdf,txt,md,log,csv,tsv,json,yaml,yml,rtf,"
    "doc,docx,odt,xls,xlsx,ods,ppt,pptx,odp,epub,"
    "zip,7z,rar,tar,gz,bz2,xz,"
    "sav,save,dat,cfg,ini,toml,patch,diff"
)

# A filename is metadata, not a path. Long ones are truncated rather than
# refused: nobody should lose an upload over a verbose name.
MAX_FILENAME = 200


class InvalidFileError(ValueError):
    """Refused: too big, or an extension this instance won't carry."""


def parse_extensions(configured: str | None) -> frozenset[str]:
    """The operator's allowlist, normalised. Blank falls back to the default —
    an empty setting means "unset", never "accept nothing", because the second
    reading turns a stray save into a feature that silently stopped working."""
    raw = (configured or "").strip() or DEFAULT_EXTENSIONS
    return frozenset(
        part.strip().lstrip(".").lower() for part in raw.split(",") if part.strip()
    )


def extension_of(filename: str) -> str:
    """The part after the last dot, or "" when there is no dot.

    The `dot` check is load-bearing: rpartition puts the WHOLE string in its
    third element when the separator is absent, so without it a file named
    `zip` — no extension at all — read as the extension "zip" and sailed
    through the allowlist.
    """
    _, dot, ext = (filename or "").rpartition(".")
    return ext.strip().lower() if dot else ""


def safe_filename(filename: str) -> str:
    """The name to show and to offer as a download.

    Path separators and control characters are stripped — this string ends up in
    a Content-Disposition header and in both clients' UI, and neither is a place
    for `../` or a newline.
    """
    base = os.path.basename(filename or "").replace("\\", "/").rpartition("/")[2]
    cleaned = "".join(ch for ch in base if ch.isprintable() and ch not in '"\\').strip()
    return (cleaned or "file")[:MAX_FILENAME]


def process_file(
    data: bytes,
    filename: str,
    media_root: str,
    *,
    allowed: frozenset[str],
    max_bytes: int,
) -> dict:
    """Store [data] verbatim under a name we choose.

    Returns what the MediaAsset row needs. Nothing is decoded, and nothing about
    the upload's own naming survives except as metadata — see the module note.
    """
    if len(data) > max_bytes:
        raise InvalidFileError("file too large")

    name = safe_filename(filename)
    ext = extension_of(name)
    if not ext:
        raise InvalidFileError("file needs an extension")
    if ext in BLOCKED_EXTENSIONS:
        raise InvalidFileError("that kind of file can't be shared here")
    if ext not in allowed:
        raise InvalidFileError("that kind of file isn't allowed on this instance")

    subdir = datetime.now(timezone.utc).strftime("%Y/%m")
    os.makedirs(os.path.join(media_root, subdir), exist_ok=True)
    # `.bin` regardless of what it is: the stored name must never be able to
    # tell a static handler, ours or a proxy's, to serve this as anything.
    relpath = f"{subdir}/{uuid.uuid4().hex}.bin"
    with open(os.path.join(media_root, relpath), "wb") as fh:
        fh.write(data)
    return {
        "relpath": relpath,
        "byte_size": len(data),
        "mime": OUTPUT_MIME,
        "filename": name,
    }
