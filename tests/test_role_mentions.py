"""Rendering a `@role`.

There is no `@everyone` or `@here`, because announcements are already the
deliberate broadcast. Role mentions stay: they reach a bounded audience
somebody deliberately joined.

These cover the pure half: what a role mention turns into, and what it turns
into when it shouldn't resolve. Who it actually reaches only exists once there
are rows, and lives in the integration lane.
"""
from roundtable.posts.render import collect_role_mentions, render_html

EMPTY = {"mentions": {}, "media": {}, "cards": {}}
ROLES = {"r1": {"name": "Moderators", "color": "#B44"}}


def _doc(*nodes):
    return {"type": "doc", "content": [{"type": "paragraph", "content": list(nodes)}]}


def _role(rid="r1", label="Moderators"):
    return {"type": "roleMention", "attrs": {"id": rid, "label": label}}


def test_a_known_role_becomes_a_chip_in_its_own_colour():
    html = render_html(_doc(_role()), roles=ROLES, **EMPTY)

    assert 'class="mention mention--role"' in html
    assert "@Moderators" in html
    assert "--role-color:#B44" in html


def test_a_role_chip_is_not_a_link():
    """A role has no page to go to, and a chip that looks clickable and isn't is
    worse than one that doesn't."""
    html = render_html(_doc(_role()), roles=ROLES, **EMPTY)

    assert "<a" not in html


def test_the_name_comes_from_the_role_not_the_document():
    """Read from the stored row for the same reason an attachment's name is:
    otherwise a body could dress an arbitrary word up as staff."""
    html = render_html(_doc(_role(label="Definitely Admins")), roles=ROLES, **EMPTY)

    assert "@Moderators" in html
    assert "Definitely Admins" not in html


def test_an_unresolved_role_degrades_to_plain_text():
    """Deleted, or one an operator has made unmentionable. Both look the same on
    purpose: the sender learns their ping didn't land, not which roles are
    closed off."""
    html = render_html(_doc(_role(rid="gone")), roles=ROLES, **EMPTY)

    assert html == "<p>@Moderators</p>"


def test_a_role_name_carrying_markup_is_escaped():
    roles = {"r1": {"name": '<script>x</script>', "color": '" onload="x'}}
    html = render_html(_doc(_role()), roles=roles, **EMPTY)

    assert "<script>" not in html
    assert 'onload="x' not in html


def test_roles_default_to_none_so_older_callers_still_render():
    """`roles` is optional on render_html — a caller that never mentions one
    shouldn't have to say so."""
    html = render_html(_doc({"type": "text", "text": "hello"}), **EMPTY)

    assert html == "<p>hello</p>"


def test_role_ids_are_collected_separately_from_user_ids():
    """The whole reason roleMention is its own node type: the user collector
    feeds a `users` lookup, so a role id folded in there would resolve to
    nothing and vanish without an error."""
    doc = _doc(
        {"type": "mention", "attrs": {"id": "u1", "label": "Ana"}},
        _role(),
    )

    assert collect_role_mentions(doc) == {"r1"}


def test_no_role_mentions_is_an_empty_set_not_a_query():
    assert collect_role_mentions(_doc({"type": "text", "text": "hi"})) == set()
