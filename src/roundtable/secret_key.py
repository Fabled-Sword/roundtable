"""Self-managed application secret.

The signing secret (Quart sessions + HMAC email tokens) is generated on first
boot and persisted in the data volume — no operator-supplied env/secret. It
survives restarts via the volume; regenerating it only invalidates live sessions
and any in-flight verify/reset tokens.

load_or_create_secret_key() runs at boot (create_app), so any inability to read
or write the secret raises SecretKeyError immediately — the app refuses to start
rather than failing later mid-request when a session or token needs the key.
"""
import os
import secrets

_FILENAME = "secret_key"


class SecretKeyError(RuntimeError):
    """The app secret could not be read from / written to the data volume."""


def load_or_create_secret_key(data_dir: str) -> str:
    path = os.path.join(data_dir, _FILENAME)
    try:
        os.makedirs(data_dir, exist_ok=True)
    except OSError as exc:
        raise SecretKeyError(
            f"Cannot create data dir {data_dir!r} for the app secret: {exc}. "
            "Check the volume mount and its permissions."
        ) from exc

    # Two passes so a concurrent boot that wins the O_EXCL create is read back
    # rather than overwritten (workers would otherwise get mismatched secrets).
    last_exc: OSError | None = None
    for _ in range(2):
        try:
            with open(path, encoding="ascii") as f:
                existing = f.read().strip()
            if existing:
                return existing
        except FileNotFoundError:
            pass
        except OSError as exc:
            last_exc = exc
            break
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue  # another worker created it; loop back to read it
        except OSError as exc:
            last_exc = exc
            break
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(48))

    try:
        with open(path, encoding="ascii") as f:
            key = f.read().strip()
        if key:
            return key
        raise SecretKeyError(f"App secret at {path!r} is empty.")
    except OSError as exc:
        raise SecretKeyError(
            f"Cannot read the app secret at {path!r}: {last_exc or exc}. "
            "Check the volume mount and its permissions."
        ) from exc
