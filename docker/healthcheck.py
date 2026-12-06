#!/usr/bin/env python3
"""Is this container answering HTTP?

Baked into the image and wired up by the Dockerfile's HEALTHCHECK, so anything
that runs this image — compose, `docker run`, Swarm, a hoster's own stack — gets
a health status without copying a probe into its own config. The probe lives
with the code that defines `/health`, so if the route or the port moves, they
move together.

Python rather than curl or wget on purpose: `python:3.12-slim` ships neither, so
reaching for one would mean an apt layer whose only job is to test ourselves.
The interpreter is already here.

LIVENESS, not readiness. `/health` is deliberately a static 200 that never
touches the database — it answers "is the server up", not "is everything it
depends on up". That is the right question for a restart policy: if Postgres is
down, restarting this container does not help, and reporting unhealthy would
only make an orchestrator churn it. Database trouble belongs in monitoring, not
in a restart loop.
"""
import sys
import urllib.error
import urllib.request

URL = "http://localhost:5000/health"
# Shorter than the Dockerfile's --timeout, so a hung server exits on OUR clock
# with a readable reason rather than being killed mid-request by Docker's.
TIMEOUT_S = 3


def main() -> int:
    try:
        with urllib.request.urlopen(URL, timeout=TIMEOUT_S) as response:
            if response.status == 200:
                return 0
            print(f"unhealthy: {URL} returned {response.status}", file=sys.stderr)
            return 1
    # urlopen RAISES on 4xx/5xx rather than returning them, which is why the
    # one-liner this replaces could never reach its own failure branch — a 500
    # exited non-zero via an uncaught traceback instead. Same verdict, but said
    # rather than stumbled into.
    except urllib.error.HTTPError as exc:
        print(f"unhealthy: {URL} returned {exc.code}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError) as exc:
        print(f"unhealthy: {URL} unreachable ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
