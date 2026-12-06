<p align="center">
  <img src="frontend/public/icon.svg" alt="Roundtable" width="96">
</p>

<h1 align="center">Roundtable</h1>

<p align="center">A small, private home for one community: chat first, with the good finds kept.</p>

Roundtable is a self-hosted community server for a creator or group that wants to own its space rather than rent it
from Discord. It is chat first: channels, direct messages and spaces. When something worth keeping turns up, anyone can
promote it into a durable stream, so it isn't buried by the next day's chat. Members sign in with a password, Patreon or
any OpenID Connect provider. Patreon tiers can grant spaces and roles. There is a web app and an Android app, and the
server hosts the Android app for its own members.

## Quick start

```sh
curl -O https://raw.githubusercontent.com/Fabled-Sword/roundtable/main/docker-compose.prod.yml
# Edit the three values marked CHANGE ME: the public URL and the database password (twice).
docker compose -f docker-compose.prod.yml up -d
```

The app listens on `127.0.0.1:5000`. Put a TLS reverse proxy in front of it
([docs/reverse-proxy.md](docs/reverse-proxy.md)), then open your public URL. **The first account to register becomes
the admin.**

## Configuration

Only bootstrap settings are environment variables. Everything else (email, sign-in providers, registration, branding,
Patreon) is set in the app under **Admin → Settings**.

| Variable | Required | What it is |
|---|---|---|
| `ROUNDTABLE_PUBLIC_BASE_URL` | yes | The address members use, e.g. `https://community.example.com`. Links, sign-in callbacks and the phone app use it. |
| `ROUNDTABLE_DATABASE_URL` | yes | `postgresql+asyncpg://user:password@db:5432/roundtable` |
| `ROUNDTABLE_SECURE_COOKIES` | no | `true` (default). Set `false` only for a local test over plain HTTP. |
| `ROUNDTABLE_DATA_DIR` | no | Where uploads and the generated secret key live. Default `/var/roundtable/data`; keep it on a volume. |
| `ROUNDTABLE_MAX_UPLOAD_BYTES` | no | The largest upload accepted. |
| `ROUNDTABLE_DIGEST_HOUR` | no | Hour of the day (server time) the email digest goes out. |
| `ROUNDTABLE_LOG_LEVEL` | no | `INFO` by default. |

The app's secret key is generated on first start and kept in the data directory. There is nothing to set for it.

## Setup pitfalls

- **HTTPS is required.** Sign-in cookies are marked secure, and browsers only allow the microphone for voice calls over
  HTTPS. Without a TLS proxy, signing in fails. See [docs/reverse-proxy.md](docs/reverse-proxy.md).
- **The proxy must pass WebSockets** at `/api/chat/ws` and must not time them out under 30 seconds.
- **Voice calls across strict networks** may need a TURN relay: [docs/turn-server-setup.md](docs/turn-server-setup.md).

## Updating and backups

```sh
docker compose -f docker-compose.prod.yml pull && docker compose -f docker-compose.prod.yml up -d
```

Database migrations run by themselves when the new version starts. Back up two volumes:

- `db-data`: the Postgres database (or use `pg_dump`);
- `data`: uploaded pictures and files, and the secret key. Losing the key signs everyone out.

## Features

**Talking**
- Channels for the whole community, and spaces (private or listed) with their own channels.
- Direct messages and small group conversations.
- Replies, reactions, custom emoji, mentions of people and roles, edits with history.
- Polls, and events on a shared calendar with repeats.
- Voice calls in any channel, browser to browser, with a soundboard.

**Keeping what matters**
- Promote messages from a conversation into a post in the stream, where it stays findable for months. You pick
  the messages; the channel marks them, and the post keeps its own replies, so a late answer never lands back in
  the channel.
- Busy moments are suggested for keeping. A person always decides.
- The stream puts what you missed first. Search covers messages, the stream, people, spaces and events.
- Photo galleries per room, and the people in a picture can be named.

**Joining and belonging**
- Sign-up open, by invite, or closed.
- Sign in with a password, Patreon, Google or any OpenID Connect provider.
- Patreon tiers grant spaces and roles, and take them back when a pledge ends.
- Roles with colours and badges, plus achievements, levels and gold stars.

**Staying in touch**
- Notifications in the app, by web push, and on the phone with Reply and Mark read.
- A daily email digest of what you missed.
- An Android app, served by your own server and updated from it.

**Running it**
- Reports, appeals, suspensions and community rules.
- An insights tab, the server's own logs, and records of background jobs.
- Your community's name and colours.
- Privacy by default: link previews fetched by the server, embeds load only when clicked, tracking parameters stripped,
  and pictures re-encoded. See [docs/privacy-posture.md](docs/privacy-posture.md).

## Troubleshooting

| What you see | Why | Fix |
|---|---|---|
| Signing in returns you to the sign-in page | The session cookie needs HTTPS | Serve through a TLS proxy, or set `ROUNDTABLE_SECURE_COOKIES=false` for a local test only |
| Chat doesn't update until you refresh | The proxy isn't passing the WebSocket | Allow `Upgrade` on `/api/chat/ws` ([docs/reverse-proxy.md](docs/reverse-proxy.md)) |
| "Continue with …" fails with a redirect error | The provider's callback URL doesn't match | Register the callback URL shown on the provider's card in Admin → Settings |
| The log repeats `waiting for the database` | Postgres isn't reachable yet | Check the database service and `ROUNDTABLE_DATABASE_URL`. The app keeps trying for 10 minutes |

## Development

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
```

The server is Python (Quart, SQLAlchemy, Postgres) in `src/roundtable`, with migrations in `alembic/`. The web app is
Vue 3 in `frontend/`. Tests are in `tests/`; `tests/integration` needs a database. The Android app lives in its own
repository, [roundtable-android](https://github.com/Fabled-Sword/roundtable-android). The look and its rules are in
[docs/design-system.md](docs/design-system.md).

## Licence

Roundtable is free software under the [GNU Affero General Public License v3.0 only](LICENSE) (`AGPL-3.0-only`).
If you run a modified version for other people over a network, the licence requires you to offer them its source.

The bundled fonts (Inter, Space Grotesk, JetBrains Mono) are under the SIL Open Font License 1.1; their licence texts are
in [frontend/src/assets/fonts](frontend/src/assets/fonts).
