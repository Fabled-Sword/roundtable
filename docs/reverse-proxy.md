# Reverse proxy in front of Roundtable

Roundtable serves **plain HTTP** on port 5000 and does not terminate TLS
itself — by design. A TLS-terminating reverse proxy in front of it is a
**required** part of every deployment, not an optional hardening step:

- **HTTPS is functionally mandatory.** Browsers only allow microphone access
  (`getUserMedia`) and other powerful APIs in a *secure context*, so voice
  calls simply do not work over plain HTTP (except on `localhost`). Session
  cookies are marked `Secure` by default (`ROUNDTABLE_SECURE_COOKIES`), so
  logins break without TLS — deliberately. A deployment that quietly served
  session cookies without that flag would look like it was working.
- **One WebSocket rides the same port.** All realtime traffic (chat, presence,
  voice *signaling*) uses a single WebSocket at `/api/chat/ws`. The proxy must
  pass the `Upgrade` handshake and not idle-timeout the connection under the
  app's 30-second heartbeat.
- **Voice media never reaches the proxy.** Calls are a browser-to-browser
  WebRTC mesh: audio flows directly between participants (or via an optional
  external TURN relay — see [turn-server-setup.md](turn-server-setup.md)),
  never through this app or its proxy. Peers discover their own public
  addresses via STUN during ICE, so the proxy setup here has no effect on call
  quality or connectivity — it only carries the lightweight signaling frames.

`docker-compose.prod.yml` publishes the app on `127.0.0.1:5000` for exactly
this topology: only a proxy on the same host can reach it, and nothing can hit
the plain-HTTP port from outside.

## What the proxy must do

1. **Terminate TLS** for your domain (Let's Encrypt etc.).
2. **Proxy everything** to `http://127.0.0.1:5000`, including WebSocket
   upgrades on `/api/chat/ws`.
3. **Append the client address to `X-Forwarded-For`** (nginx's
   `proxy_add_x_forwarded_for`, Caddy and Traefik do it by default). Roundtable
   uses this to see each visitor's real IP — see *Trusted proxy hops* below.
4. **Allow request bodies up to the upload limit** (25 MB by default —
   `ROUNDTABLE_MAX_UPLOAD_BYTES`).

And in the app's environment: `ROUNDTABLE_SECURE_COOKIES=true` and
`ROUNDTABLE_PUBLIC_BASE_URL=https://your.domain` (used for links in emails and
absolute URLs).

### What the proxy should NOT do

**Do not add security headers here.** Roundtable sets its own
(`Referrer-Policy`, `X-Content-Type-Options`, and a `Content-Security-Policy`
carrying `frame-ancestors`) on every response, because it serves its own web app
and those headers should not depend on each operator remembering to configure
them.

A proxy that adds its own does not replace them — it appends a *second* header
with the same name, and what a browser does with two conflicting values varies
by header and is not something to leave to chance. If you need a different
policy than the app ships, change it in the app rather than layering one on top.

`Strict-Transport-Security` is the exception in the other direction: the app
does not send it at all, because it is the one header that can lock a domain out
of plain HTTP for months with no way to reach back and undo it. Setting it is a
decision about *your whole domain*, not about Roundtable, so if you want it,
your proxy is a reasonable place for it — with `max-age` and `includeSubDomains`
chosen deliberately.

## Example: Caddy

Caddy terminates TLS with automatic certificates, forwards WebSockets, and
sets `X-Forwarded-For` out of the box:

```caddyfile
roundtable.example.com {
    reverse_proxy 127.0.0.1:5000
    request_body {
        max_size 25MB
    }
}
```

## Example: nginx

```nginx
server {
    listen 443 ssl http2;
    server_name roundtable.example.com;

    ssl_certificate     /etc/letsencrypt/live/roundtable.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/roundtable.example.com/privkey.pem;

    client_max_body_size 25m;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        # WebSocket upgrade for /api/chat/ws (harmless for plain requests).
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # Outlive the 30s heartbeat so idle realtime connections stay up.
        proxy_read_timeout 90s;
    }
}

server {
    listen 80;
    server_name roundtable.example.com;
    return 301 https://$host$request_uri;
}
```

## Trusted proxy hops (real client IPs)

Roundtable needs each visitor's real address for abuse control: the sign-up
rate limit (3 registrations per IP per hour), the failed-login limit (20
failed attempts per IP per 15 minutes — successful logins don't count, so a
shared household/CGNAT address is never throttled by its own members), and
the password-reset request cap (10 per IP per hour). Anything IP-keyed in the
future uses the same resolution. Behind a proxy, the connection's peer
address is the *proxy*, so the real client has to be read out of
`X-Forwarded-For` — and that header is only trustworthy as far back as proxies
*you* control appended to it. Anything earlier is written by the client and
can be faked.

**Admin → Settings → "Trusted reverse-proxy hops"** tells the app how many
proxies you run (DB-backed, applies immediately, no restart):

| Your setup | Hops |
|---|---|
| App port exposed directly (dev only) | 0 |
| One reverse proxy (the setups above) | **1** (default) |
| A proxying CDN in front of your proxy — e.g. Cloudflare with the orange-cloud DNS proxy on | 2 |

Rules of thumb:

- Count every hop that terminates connections in front of the app: your own
  proxy is 1; each proxying layer in front of it adds 1. Cloudflare's DNS-only
  (grey-cloud) mode adds **nothing** — traffic comes straight to your proxy.
- Setting it **too high** means the app reads into the client-controlled part
  of the header, letting visitors fake their address past rate limits. Too
  **low** means all visitors resolve to the outer proxy's address and share
  one rate-limit bucket. Match the real topology exactly.
- The loopback-only port publish in `docker-compose.prod.yml` is part of the
  security story: with 1+ hops configured, a client must not be able to reach
  the app port directly, or it could hand the app a fabricated
  `X-Forwarded-For` of its own. Keep the port loopback-bound (or otherwise
  firewalled to the proxy).

If you use Cloudflare, also note that its proxy does not carry non-HTTP
traffic: voice media (WebRTC/UDP and TURN) never traverses it, which is fine —
see the media note at the top.
