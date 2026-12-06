"""Trusted-proxy-hop client-IP resolution — the anti-spoof pick.

Security-sensitive pure logic, so it's pinned (light, per the testing-light
rule): the register rate limit keys on this value, and picking the wrong
X-Forwarded-For entry would let a client dodge the limit by sending its own
header.
"""
from roundtable.clientip import resolve_client_ip


def test_direct_hit_no_proxy():
    # hops=0: X-Forwarded-For is entirely client-supplied — ignore it.
    assert resolve_client_ip("6.6.6.6", "203.0.113.9", 0) == "203.0.113.9"
    assert resolve_client_ip(None, "203.0.113.9", 0) == "203.0.113.9"


def test_one_trusted_proxy():
    # The proxy appended the real client; anything left of that is spoofable.
    assert resolve_client_ip("203.0.113.9", "10.0.0.2", 1) == "203.0.113.9"
    assert resolve_client_ip("6.6.6.6, 203.0.113.9", "10.0.0.2", 1) == "203.0.113.9"


def test_two_trusted_hops_cloudflare():
    # client -> Cloudflare -> own proxy: CF appended the client, the proxy
    # appended CF's edge. Two hops in from the right lands on the client.
    assert (
        resolve_client_ip("6.6.6.6, 203.0.113.9, 172.68.1.1", "10.0.0.2", 2)
        == "203.0.113.9"
    )


def test_chain_shorter_than_hops_falls_back_to_farthest_peer():
    # A trusted proxy that strips/never-sets XFF, or a dev direct hit with
    # hops=1: take the farthest peer actually visible, never invent one.
    assert resolve_client_ip(None, "10.0.0.2", 1) == "10.0.0.2"
    assert resolve_client_ip("", "10.0.0.2", 2) == "10.0.0.2"
    assert resolve_client_ip("172.68.1.1", "10.0.0.2", 2) == "172.68.1.1"


def test_missing_remote_addr():
    assert resolve_client_ip(None, None, 1) == "unknown"
