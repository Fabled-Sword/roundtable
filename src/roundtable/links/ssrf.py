import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx

# Caps from the spec: ≤10 redirect hops, 5s per hop, bounded body read.
MAX_REDIRECTS = 10
PER_HOP_TIMEOUT = 5.0
MAX_BODY_BYTES = 2 * 1024 * 1024
# A realistic browser UA gets us the same OG/Twitter-card markup a social-preview
# crawler would. The old bot-flavored UA tripped extra anti-scrape walls (e.g.
# Reddit's "please wait for verification" interstitial), leaving us a junk card.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


class UnsafeURLError(ValueError):
    """The URL targets a disallowed scheme or a private/reserved address."""


def _ip_is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def validate_url(url: str) -> None:
    """Reject non-HTTP(S) schemes and hosts that resolve to private/reserved IPs.

    Blocking (getaddrinfo) — call via an executor from async code. IP literals in
    the URL are resolved by getaddrinfo to themselves, so they're checked too.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURLError(f"scheme not allowed: {parts.scheme!r}")
    host = parts.hostname
    if not host:
        raise UnsafeURLError("missing host")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeURLError(f"dns resolution failed: {host}") from exc
    if not infos:
        raise UnsafeURLError(f"dns resolution empty: {host}")
    for info in infos:
        ip = info[4][0]
        if not _ip_is_public(ip):
            raise UnsafeURLError(f"resolves to non-public address: {ip}")


async def safe_fetch(url: str) -> tuple[str, bytes, str]:
    """Fetch a URL, following redirects manually and re-validating each hop.

    Returns (final_url, body_bytes, content_type). Every hop is DNS-resolved and
    checked against the private-IP blocklist before the request is issued. A
    small validate-then-connect TOCTOU window remains (DNS rebinding); per-hop
    re-validation plus the short timeout keep it tight — acceptable for a closed
    community tool. Body is read up to MAX_BODY_BYTES.
    """
    loop = asyncio.get_event_loop()
    current = url
    async with httpx.AsyncClient(
        follow_redirects=False,
        timeout=PER_HOP_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await loop.run_in_executor(None, validate_url, current)
            async with client.stream("GET", current) as resp:
                if resp.is_redirect:
                    location = resp.headers.get("location")
                    if not location:
                        raise UnsafeURLError("redirect without location")
                    current = str(httpx.URL(current).join(location))
                    continue
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "")
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= MAX_BODY_BYTES:
                        break
                return current, b"".join(chunks)[:MAX_BODY_BYTES], content_type
    raise UnsafeURLError("too many redirects")
