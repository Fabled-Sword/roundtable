"""Reading Patreon's JSON:API answers for the tier sync (patreon/api.py)."""
import pytest

from roundtable.patreon import api
from roundtable.patreon.api import parse_campaign, parse_members


def test_members_map_to_their_entitled_tiers():
    page = {"data": [
        {"type": "member", "relationships": {
            "user": {"data": {"id": "11", "type": "user"}},
            "currently_entitled_tiers": {"data": [{"id": "t-1", "type": "tier"}]},
        }},
        # A former patron is listed with no entitled tiers.
        {"type": "member", "relationships": {
            "user": {"data": {"id": "12", "type": "user"}},
            "currently_entitled_tiers": {"data": []},
        }},
        # A member with no user cannot be matched to anyone and is skipped.
        {"type": "member", "relationships": {}},
    ]}
    assert parse_members(page) == {"11": {"t-1"}, "12": set()}


def test_the_campaign_lists_its_tiers_cheapest_first():
    body = {
        "data": [{"id": "c-1", "type": "campaign", "attributes": {"creation_name": "Stories"},
                  "relationships": {"tiers": {"data": [{"id": "t-2"}, {"id": "t-1"}]}}}],
        "included": [
            {"id": "t-2", "type": "tier", "attributes": {"title": "Patron", "amount_cents": 1000}},
            {"id": "t-1", "type": "tier", "attributes": {"title": "Supporter", "amount_cents": 300}},
        ],
    }
    campaign = parse_campaign(body)
    assert campaign.campaign_id == "c-1" and campaign.name == "Stories"
    assert [t.title for t in campaign.tiers] == ["Supporter", "Patron"]


async def test_a_member_list_that_never_ends_is_a_failed_read(monkeypatch):
    # The sync holds its lock for the whole read, so a next link that keeps
    # coming back must end the read as a failure, which changes nothing.
    async def endless(http, url, token, params=None):
        return {"data": [], "included": [], "links": {"next": url}}

    monkeypatch.setattr(api, "_get", endless)
    with pytest.raises(api.PatreonError):
        await api.fetch_entitlements("token", "campaign")
