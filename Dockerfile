# syntax=docker/dockerfile:1
# Stage 1: Build Vue frontend
FROM node:22-alpine AS build-frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --quiet
COPY frontend/ .
RUN npm run build

# Stage 2: Python runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

COPY pyproject.toml .
COPY src/ src/
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install .

COPY --from=build-frontend /build/dist/ src/roundtable/static/
COPY alembic.ini .
COPY alembic/ alembic/

# Bundled native Android client, fetched from the roundtable-android release by
# ci/bundle_apk.py before the build (served via /api/client/apk + /version). The
# dir may hold only .gitkeep when no release exists yet → the endpoints 404.
COPY client/ /app/client/

ENV PYTHONPATH=/app/src

# What this build calls itself, and which lane published it — two values, never
# folded into one. CI derives the version from the newest
# commit touching the shipped file set, so a dev image and the main image built
# from that same commit report the SAME string and only the channel differs.
#
# The defaults are what a hand-run `docker build` gets, and they are deliberately
# NOT "dev": a local build is not on the dev channel, it is a build that cannot
# say. Empty means "cannot say" and the server omits the field entirely rather
# than publishing a guess.
ARG BUILD_VERSION=
ARG BUILD_CHANNEL=
ENV APP_VERSION=$BUILD_VERSION
ENV APP_CHANNEL=$BUILD_CHANNEL

EXPOSE 5000

# The image knows how to test itself, so every deployment inherits one probe
# instead of pasting its own into a compose file. Compose can still override any
# of these timings; it no longer has to supply the command.
#
# It checks LIVENESS only: /health is a static 200 that never touches the
# database (docker/healthcheck.py). A slow or stalled database therefore never
# gets the app killed; only a server that has stopped answering does.
#
# start-period covers `alembic upgrade head`, which runs before the server binds
# — failures during it do not count against --retries, so a long migration on a
# big database delays "healthy" rather than declaring "unhealthy".
COPY docker/healthcheck.py /app/healthcheck.py
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
    CMD ["python", "/app/healthcheck.py"]

# Waits for the database first (docker/wait_for_db.py), so the compose file
# needs no healthcheck or start-order condition to bring the app up after it.
COPY docker/wait_for_db.py /app/wait_for_db.py
CMD ["sh", "-c", "python /app/wait_for_db.py && alembic upgrade head && hypercorn 'roundtable.app:create_app()' --bind 0.0.0.0:5000 --keep-alive 600"]
