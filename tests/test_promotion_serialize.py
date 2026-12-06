"""Promoting a message 500'd in production: the serializer called serialize_post
with `reactions` as a third POSITIONAL argument, which has been keyword-only for
some time. Nothing caught it — ruff/pyflakes don't check call arity across
modules, and this repo's CI has no database lane, so the one code path that
creates a post was never executed by a test.

It doesn't need a database. serialize_post is pure, and the two DB touches in
serialize_promotion_post are a `get` and `load_promotions` — both stubbed here.
The point of this test is the CALL ITSELF: any future signature drift between
these two functions fails right here instead of on someone's screen.
"""
import uuid
from datetime import datetime, timezone

import pytest

from roundtable.models.post import Post
from roundtable.promotions import routes as promotion_routes


class _StubDb:
    """Just enough session for the serializer: it only looks up the author."""

    async def get(self, _model, _id):
        return None


def _post() -> Post:
    now = datetime.now(timezone.utc)
    return Post(
        id=uuid.uuid4(),
        author_id=uuid.uuid4(),
        group_id=None,
        is_announcement=False,
        body_json={"type": "doc", "content": []},
        body_html="<p>promoted</p>",
        created_at=now,
        last_activity_at=now,
        edited_at=None,
        deleted_at=None,
    )


@pytest.fixture
def _no_promotion_blocks(monkeypatch):
    async def _load(_db, _ids, _viewer):
        return {}

    monkeypatch.setattr(promotion_routes, "load_promotions", _load)


async def test_serializing_a_fresh_promotion_does_not_raise(_no_promotion_blocks):
    post = _post()
    result = await promotion_routes.serialize_promotion_post(
        _StubDb(), post, uuid.uuid4(), tags=["gaming"]
    )
    assert result["id"] == str(post.id)
    assert result["tags"] == ["gaming"]
    # No block for this id in the stub, so both promotion-derived fields are null.
    assert result["promotion"] is None
    assert result["origin"] is None
    # A brand-new promotion carries no reactions — the field the bad positional
    # argument was trying to fill.
    assert result["reactions"] == []
