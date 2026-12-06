from io import BytesIO

import pytest
from PIL import Image
from werkzeug.datastructures import FileStorage

from roundtable.config import Config


@pytest.fixture
def png_bytes():
    """Make a real PNG of a given size — the one place tests synthesize an image.

    A factory rather than a value: the pipeline tests care about dimensions
    (what gets clamped, what doesn't), so each call picks its own.
    """

    def make(width: int = 64, height: int = 64) -> bytes:
        buf = BytesIO()
        Image.new("RGB", (width, height), (52, 168, 119)).save(buf, format="PNG")
        return buf.getvalue()

    return make


@pytest.fixture
def media_root(tmp_path, monkeypatch):
    """Point MEDIA_ROOT at a temp dir the test can write into and count.

    Its own subdirectory, never `tmp_path` itself: the autouse data-dir fixture
    puts the generated secret key alongside, and tests that count what an upload
    leaves on disk would count that too.

    Opt-in rather than autouse, because it is only right for tests that care
    where files land — everything else is served by `_isolated_data_dir`.
    """
    root = tmp_path / "media"
    root.mkdir()
    monkeypatch.setattr(Config, "MEDIA_ROOT", str(root))
    return root


@pytest.fixture
def fake_asset():
    """A MediaAsset-shaped double — the two attributes media accounting reads.

    `attribute`, `rendition_paths` and `claimed_relpaths` are pure
    functions over `(kind, renditions)`, and a real ORM row would drag a database
    in for two values.

    Shared by the usage suite and the reap suite deliberately. They ask opposite
    questions of the same shape — one counts what is claimed, the other deletes
    what is not — and if their idea of an asset ever drifted apart, the pair
    would agree with each other about a file while disagreeing about reality.
    """

    def make(renditions: dict, kind: str = "image"):
        return type("FakeAsset", (), {"renditions": renditions, "kind": kind})()

    return make


@pytest.fixture
def gif_bytes():
    """Make a real animated GIF — the animated counterpart of [png_bytes].

    Frames differ in colour so nothing collapses them: a single-colour animation
    would compress to almost nothing and would not exercise frame handling at
    all, which is the only thing these tests are about.

    Here rather than in one suite because two now need it — the pipeline tests
    that check what a decode writes, and the integration test that checks the
    worker obeys the operator's ceiling.
    """

    def make(width: int = 64, height: int = 64, frames: int = 6, ms: int = 100) -> bytes:
        buf = BytesIO()
        images = [
            Image.new("RGB", (width, height), (i * 7 % 256, 90, 200)) for i in range(frames)
        ]
        images[0].save(
            buf, format="GIF", save_all=True, append_images=images[1:], duration=ms, loop=0
        )
        return buf.getvalue()

    return make


@pytest.fixture
def png_upload(png_bytes):
    """The same PNG wrapped for a multipart POST, for tests that drive a route."""

    def make(width: int = 64, height: int = 64, filename: str = "picture.png") -> FileStorage:
        return FileStorage(
            stream=BytesIO(png_bytes(width, height)),
            filename=filename,
            content_type="image/png",
        )

    return make


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    """Point the data dir (where create_app generates the secret key + media) at a
    writable temp dir, so the unit tests don't need /var/roundtable to exist."""
    data_dir = tmp_path / "data"
    monkeypatch.setattr(Config, "DATA_DIR", str(data_dir))
    monkeypatch.setattr(Config, "MEDIA_ROOT", str(data_dir / "media"))
    # The test client speaks plain http, and a Secure cookie would never be sent
    # back on the next request — every test that signs in would 401 on the call
    # after it. SECURE_COOKIES defaults ON now (config.py explains why), so
    # serving over http has to say so, the same way local development does.
    monkeypatch.setattr(Config, "SECURE_COOKIES", False)
    yield
