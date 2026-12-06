"""Real-client-IP resolution behind a trusted reverse-proxy chain.

The app serves plain HTTP and is always deployed behind a TLS-terminating
reverse proxy (docs/reverse-proxy.md), so request.remote_addr is the proxy,
not the person. The proxy chain's length is deployment topology the app can't
detect: each trusted proxy appends the peer address it saw to X-Forwarded-For,
but the header BEFORE the first trusted proxy is whatever the client chose to
send — trusting the wrong entry lets anyone dodge an IP rate limit with a
made-up header. The operator states how many proxies they run
(site_settings.trusted_proxy_hops: 1 = just their own proxy, 2 = e.g.
Cloudflare in front of it) and we count that many entries in from the right.
"""
from quart import request
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.invites.service import get_settings


def resolve_client_ip(xff_header: str | None, remote_addr: str | None, hops: int) -> str:
    """Pick the real client out of an X-Forwarded-For chain.

    The full path is [client-supplied junk?, ..., client, proxy2, proxy1-peer]
    where remote_addr is the trusted hop nearest us and each trusted proxy
    appended the peer IT saw. Counting `hops` trusted entries from the right,
    the client is the next address left of them; anything further left arrived
    inside the client's own header and is spoofable, so it is never used.
    """
    chain = [p.strip() for p in (xff_header or "").split(",") if p.strip()]
    chain.append(remote_addr or "unknown")
    if len(chain) > hops:
        return chain[-(hops + 1)]
    # Fewer entries than trusted hops (direct hit in dev, or a proxy that
    # strips XFF): the leftmost address is the farthest-out peer we can see.
    return chain[0]


async def client_ip(db: AsyncSession) -> str:
    """The requesting client's real IP, per the operator's trusted-hop count."""
    settings = await get_settings(db)
    return resolve_client_ip(
        request.headers.get("X-Forwarded-For"),
        request.remote_addr,
        settings.trusted_proxy_hops,
    )


def forwarded_https(xfp_header: str | None, scheme: str, hops: int) -> bool:
    """Whether a request reached the proxy over HTTPS.

    The app itself only ever speaks plain HTTP, so this is the trusted proxy's
    word, not the app's. With `hops` 0 no proxy is trusted and X-Forwarded-Proto
    is just a header anyone can send, so only the request's own scheme counts.
    Otherwise the entry nearest us — the one our own proxy appended or set — is
    the statement that is believed.
    """
    if hops <= 0:
        return scheme == "https"
    entries = [p.strip().lower() for p in (xfp_header or "").split(",") if p.strip()]
    return bool(entries) and entries[-1] == "https"
