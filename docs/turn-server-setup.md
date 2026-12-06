# Setting up a TURN server (coturn) for voice

Voice calls are **peer-to-peer**: audio flows browser-to-browser and never
touches the application server. To make that connection, two browsers need help
finding a network path to each other:

- **STUN** lets each browser discover its own public address. It's free, runs no
  traffic through any relay, and is enough for the large majority of home and
  office networks. Public STUN servers are configured by default, so voice works
  out of the box with no TURN server at all.
- **TURN** is a fallback **relay** for the minority of networks where a direct
  path can't be established (strict or "symmetric" NATs, some corporate
  firewalls, carrier-grade NAT). When direct connection fails, the two browsers
  route their (still end-to-end encrypted) audio through the TURN server.

You only need a TURN server if some of your users can't connect to each other on
STUN alone. It's optional — set it up when you actually see failed connections,
not preemptively.

This guide stands up [coturn](https://github.com/coturn/coturn), a widely-used
open-source TURN server, on a server with a public IP, and points the app at it.

> Throughout, replace `turn.example.com` with your own hostname and treat every
> secret as a placeholder. Commands assume Debian/Ubuntu (`apt`); other distros
> ship coturn too (`dnf install coturn`, `apk add coturn`, etc.) — only the
> install step differs.

---

## How it fits together

This app never holds an open relay. coturn is run in **`use-auth-secret`** mode
(also called the "TURN REST API" or time-limited-credential mode): the server and
the app share one secret, and the app mints **short-lived credentials** for each
user when they join a call. coturn validates each credential by recomputing an
HMAC with the shared secret and checking the embedded expiry — so a credential
can't be reused after it lapses, and nobody can use the relay without one.

You configure exactly one thing that the app also knows: the **shared secret**.
You never put the secret in a browser, and the app never exposes it — it only
hands out the derived, expiring credentials. Credential lifetime is handled by
the app automatically; coturn needs no TTL configuration.

---

## Prerequisites

- A server (VPS or similar) with a **public IPv4 address**. TURN relay traffic
  for voice is small — audio is only tens of kbit/s per participant — so a modest
  box is fine, and it can coexist with other services.
- A **DNS record** (e.g. `turn.example.com`) pointing at that IP. Recommended:
  it's required for TLS, and TLS lets TURN traverse firewalls that only allow
  443/tcp.
- Root/sudo access and the ability to open firewall ports.

---

## 1. Install coturn

```sh
sudo apt update
sudo apt install coturn
```

Enable the service to start at boot (on Debian/Ubuntu, edit `/etc/default/coturn`):

```sh
# /etc/default/coturn
TURNSERVER_ENABLED=1
```

## 2. Generate a shared secret

Any long random string works. For example:

```sh
openssl rand -hex 32
```

Save the output — you'll paste the **same value** into both the coturn config
(below) and the app's Settings. Treat it like a password.

## 3. Configure coturn

Replace `/etc/turnserver.conf` with a minimal, secure `use-auth-secret` setup:

```ini
# --- Listening ---
listening-port=3478
# TLS (recommended; see TLS section below). Omit if you skip TLS for now.
tls-listening-port=5349

# If the server is behind a 1:1 NAT (its public IP differs from its local
# NIC address), declare the public IP so relayed candidates are reachable:
# external-ip=203.0.113.10

# --- Authentication: time-limited credentials, NOT static users ---
use-auth-secret
static-auth-secret=PASTE_YOUR_SHARED_SECRET_HERE
realm=turn.example.com

# --- Relay port range (open these in the firewall too) ---
min-port=49152
max-port=65535

# --- Hardening: prevent the relay from reaching internal/abusable networks ---
no-multicast-peers
denied-peer-ip=0.0.0.0-0.255.255.255
denied-peer-ip=10.0.0.0-10.255.255.255
denied-peer-ip=100.64.0.0-100.127.255.255
denied-peer-ip=127.0.0.0-127.255.255.255
denied-peer-ip=169.254.0.0-169.254.255.255
denied-peer-ip=172.16.0.0-172.31.255.255
denied-peer-ip=192.168.0.0-192.168.255.255
denied-peer-ip=::1
denied-peer-ip=fc00::-fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff
denied-peer-ip=fe80::-febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff

# --- Misc ---
fingerprint
no-cli
# Reduce log noise once you've confirmed it works; raise again to debug.
# verbose
```

The `denied-peer-ip` block is important: without it, an authenticated user could
ask the relay to connect to private/internal addresses (an SSRF-style abuse).
The ranges above block loopback, link-local, and the private IPv4/IPv6 spaces.

## 4. Open firewall ports

TURN needs its signaling ports **and** the relay range:

| Port            | Protocol | Purpose                          |
| --------------- | -------- | -------------------------------- |
| `3478`          | UDP+TCP  | TURN/STUN                        |
| `5349`          | TCP      | TURN over TLS (if using TLS)     |
| `49152`–`65535` | UDP      | Relay range (`min`/`max-port`)   |

Example with `ufw`:

```sh
sudo ufw allow 3478/tcp
sudo ufw allow 3478/udp
sudo ufw allow 5349/tcp
sudo ufw allow 49152:65535/udp
```

If your provider has a separate cloud firewall/security group, open the same
ports there as well.

## 5. (Recommended) Enable TLS

TLS on port 5349 lets TURN work from networks that only permit "HTTPS-looking"
traffic, and is required to use `turns:` URLs. Obtain a certificate for your
TURN hostname (e.g. with Certbot), then add to `/etc/turnserver.conf`:

```ini
cert=/etc/letsencrypt/live/turn.example.com/fullchain.pem
pkey=/etc/letsencrypt/live/turn.example.com/privkey.pem
```

coturn must be able to read those files (mind permissions / renewal hooks), and
should be restarted after each certificate renewal.

## 6. Start coturn

```sh
sudo systemctl enable coturn
sudo systemctl restart coturn
sudo systemctl status coturn
```

---

## 7. Point the app at it

In **Admin → Settings → voice**, fill in the connection-server fields:

- **STUN servers** — optional. coturn answers STUN for free, so you can list your
  own server here, one URL per line:
  ```
  stun:turn.example.com:3478
  ```
  Leaving this blank keeps the public STUN defaults, which is also fine.
- **TURN URL** — one or more, e.g.:
  ```
  turn:turn.example.com:3478
  turns:turn.example.com:5349
  ```
  (`turns:` is the TLS variant; include it if you set up TLS.)
- **TURN realm** — the same value as `realm` in the coturn config
  (`turn.example.com`).
- **TURN shared secret** — the exact value from step 2 (the same string as
  `static-auth-secret`). The app stores it server-side only and uses it to mint
  per-user credentials; it is never sent to a browser.

Save. New calls will now fetch a short-lived TURN credential and fall back to the
relay when a direct path can't be found.

---

## 8. Verify

1. **Check the service is healthy:** `sudo systemctl status coturn` and watch
   `journalctl -u coturn -f` while someone joins a call.
2. **Use a public ICE test tool** (search "Trickle ICE test"). Enter your TURN
   URL plus a credential. With `use-auth-secret` you can generate a test
   credential on the server:
   ```sh
   turnutils_uclient -v -u test -w PASTE_SHARED_SECRET turn.example.com
   ```
   (coturn ships `turnutils_*` helpers for exactly this.) A working relay shows
   candidates of type **`relay`**.
3. **In a real call**, the relay is only used when a direct path fails, so you
   may not see relay traffic on a healthy network — that's expected. The point of
   TURN is the fallback, not the default.

---

## Security notes

- **Never run an open relay.** `use-auth-secret` is what prevents that — don't
  add `lt-cred-mech` static users or remove the auth requirement.
- **Keep the secret secret.** It lives only in the coturn config and the app's
  server-side settings. Rotate it if you suspect exposure (update both places).
- **Keep the `denied-peer-ip` block.** It stops the relay from being pointed at
  internal services.
- **Sync the clock.** Credentials embed an expiry timestamp, so the app server
  and the TURN server should both run NTP — a large clock skew makes valid
  credentials look expired (or not-yet-valid).
- **Prefer TLS** (`turns:`) for the widest firewall traversal.

---

## Troubleshooting

| Symptom                                   | Likely cause                                                                 |
| ----------------------------------------- | ---------------------------------------------------------------------------- |
| No `relay` candidates appear              | Relay port range (`49152`–`65535/udp`) not open in the firewall              |
| Auth failures in coturn logs              | Secret mismatch between coturn and the app, or clock skew (check NTP)        |
| Works on LAN, fails across the internet   | `external-ip` not set on a NAT'd server, or only `3478` open (try TLS/5349)  |
| TLS connection refused                    | Cert path/permissions wrong, or `5349/tcp` closed                            |
| Relay works but calls still fail          | The issue is elsewhere (STUN/signaling) — check the browser's WebRTC logs    |
