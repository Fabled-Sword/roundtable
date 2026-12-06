"""The few Patreon API calls the tier sync makes, and how their answers are read.

Patreon's v2 API speaks JSON:API: records under `data`, related records under
`included`, and fields only when asked for by name. The parsing is kept
separate from the HTTP so it can be checked against a recorded answer.

Gentle on Patreon: one request at a time, the largest page Patreon allows, and
the sync runs hourly (patreon/sync.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx

from roundtable.auth.oauth2 import PATREON

API = "https://www.patreon.com/api/oauth2/v2"
# What connecting a campaign asks the creator for: reading the campaign and
# who is entitled to which tier. Nothing that can post, message or charge.
CAMPAIGN_SCOPES = "identity campaigns campaigns.members"
# Patreon's maximum page size for members.
PAGE_SIZE = 1000
# A bound on one read of the member list: 500 pages is half a million members,
# far past any campaign, so reaching it means the next links are not ending.
MAX_PAGES = 500
# Long enough for a slow page, short enough that a stuck request does not hold
# the sync's lock for the whole hour.
TIMEOUT = httpx.Timeout(30.0)
HEADERS = {"User-Agent": "Roundtable (self-hosted community server)"}


class PatreonError(Exception):
    """Patreon could not be read. The sync changes nothing when this is raised."""


class ConnectionExpired(PatreonError):
    """The creator's tokens no longer work; an admin has to connect again."""


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: datetime


@dataclass(frozen=True)
class Tier:
    tier_id: str
    title: str
    amount_cents: int


@dataclass(frozen=True)
class Campaign:
    campaign_id: str
    name: str
    tiers: list[Tier]


def _tokens(body: dict) -> Tokens:
    try:
        return Tokens(
            access_token=body["access_token"],
            refresh_token=body["refresh_token"],
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=int(body.get("expires_in") or 0)),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PatreonError("Patreon's token answer was not understood") from exc


async def exchange_code(code: str, redirect_uri: str, client_id: str, client_secret: str | None) -> Tokens:
    """Turn the creator's authorization code into tokens."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
    }
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=HEADERS) as http:
        try:
            response = await http.post(PATREON.token_url, data=data)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise PatreonError("Patreon did not accept the connection") from exc
        return _tokens(response.json())


async def refresh(refresh_token: str, client_id: str, client_secret: str | None) -> Tokens:
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
    }
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=HEADERS) as http:
        try:
            response = await http.post(PATREON.token_url, data=data)
        except httpx.HTTPError as exc:
            raise PatreonError("Patreon could not be reached") from exc
    # A refused refresh means the creator revoked access or the client changed.
    # Retrying cannot fix either; only connecting again can.
    if response.status_code in (400, 401, 403):
        raise ConnectionExpired("The Patreon connection has expired. Connect the campaign again.")
    if response.is_error:
        raise PatreonError(f"Patreon answered {response.status_code}")
    return _tokens(response.json())


async def _get(http: httpx.AsyncClient, url: str, access_token: str, params: dict | None = None) -> dict:
    try:
        response = await http.get(url, params=params, headers={"Authorization": f"Bearer {access_token}"})
    except httpx.HTTPError as exc:
        raise PatreonError("Patreon could not be reached") from exc
    if response.status_code == 401:
        raise ConnectionExpired("The Patreon connection has expired. Connect the campaign again.")
    # Asked to slow down: this sync stops, and the next one is an hour away.
    if response.status_code == 429:
        raise PatreonError("Patreon asked for fewer requests; trying again at the next sync")
    if response.is_error:
        raise PatreonError(f"Patreon answered {response.status_code}")
    return response.json()


def parse_campaign(body: dict) -> Campaign:
    """The token owner's campaign and its tiers, from GET /campaigns?include=tiers.

    A creator has one campaign; if Patreon ever lists more, the first is used.
    """
    campaigns = body.get("data") or []
    if not campaigns:
        raise PatreonError("This Patreon account has no campaign")
    campaign = campaigns[0]
    attrs = campaign.get("attributes") or {}
    tier_ids = [
        t.get("id")
        for t in ((campaign.get("relationships") or {}).get("tiers") or {}).get("data") or []
    ]
    included = {
        item.get("id"): item.get("attributes") or {}
        for item in body.get("included") or []
        if item.get("type") == "tier"
    }
    tiers = [
        Tier(
            tier_id=str(tid),
            title=included.get(tid, {}).get("title") or "Untitled tier",
            amount_cents=int(included.get(tid, {}).get("amount_cents") or 0),
        )
        for tid in tier_ids
        if tid
    ]
    tiers.sort(key=lambda t: (t.amount_cents, t.title))
    return Campaign(
        campaign_id=str(campaign.get("id")),
        name=attrs.get("creation_name") or attrs.get("vanity") or "Your campaign",
        tiers=tiers,
    )


def parse_members(body: dict) -> dict[str, set[str]]:
    """One page of members: Patreon user id → the tiers they are entitled to now.

    "Entitled" is Patreon's own answer, and it is what decides access. It
    already covers a pledge that was cancelled but paid through the end of the
    period, so the sync never counts days itself.
    """
    out: dict[str, set[str]] = {}
    for member in body.get("data") or []:
        relationships = member.get("relationships") or {}
        user = (relationships.get("user") or {}).get("data") or {}
        user_id = user.get("id")
        if not user_id:
            continue
        tiers = (relationships.get("currently_entitled_tiers") or {}).get("data") or []
        out.setdefault(str(user_id), set()).update(str(t.get("id")) for t in tiers if t.get("id"))
    return out


async def fetch_campaign(access_token: str) -> Campaign:
    params = {
        "include": "tiers",
        "fields[campaign]": "creation_name,vanity",
        "fields[tier]": "title,amount_cents",
    }
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=HEADERS) as http:
        return parse_campaign(await _get(http, f"{API}/campaigns", access_token, params))


async def fetch_entitlements(access_token: str, campaign_id: str) -> dict[str, set[str]]:
    """Every member of the campaign and their entitled tiers, all pages.

    All or nothing: a page that fails raises, so the sync never acts on half a
    list and removes people who were simply on the page it missed.
    """
    url: str | None = f"{API}/campaigns/{campaign_id}/members"
    params: dict | None = {
        "include": "user,currently_entitled_tiers",
        "fields[member]": "patron_status",
        "page[count]": str(PAGE_SIZE),
    }
    out: dict[str, set[str]] = {}
    pages = 0
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=HEADERS) as http:
        while url:
            pages += 1
            if pages > MAX_PAGES:
                raise PatreonError("Patreon's member list did not end; nothing was changed")
            body = await _get(http, url, access_token, params)
            for user_id, tiers in parse_members(body).items():
                out.setdefault(user_id, set()).update(tiers)
            # The next link carries every parameter already.
            url = (body.get("links") or {}).get("next")
            params = None
    return out
