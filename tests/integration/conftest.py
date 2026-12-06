"""Fixtures for the real-Postgres lane.

The rest of `tests/` runs without a database, which is fast and honest about what
it covers — and structurally blind to everything that only exists once rows do.
That blind spot has a name: a promotion once failed with a 500 because the one
code path that creates a post had never been executed by a test. These tests
drive the actual HTTP routes against actual Postgres.

Two deliberate choices:

- **The schema comes from migrations**, run as `alembic upgrade head` in the CI
  step, never from `Base.metadata.create_all`. A schema built
  from ORM metadata would go green while the migration that ships it is broken —
  which is precisely the failure this lane exists to catch.
- **Only data is reset between tests**, by TRUNCATE. The schema is expensive and
  unchanging; the rows are what a test owns.
"""
import time
import uuid

import bcrypt
import pytest
from sqlalchemy.exc import InterfaceError, OperationalError


import roundtable.models.all  # noqa: F401 — registers every table on Base.metadata
from roundtable.app import create_app
from roundtable.config import Config
from roundtable.chat.ordering import next_position
from roundtable.models import Base, async_session, engine
from roundtable.models.chat import Room, RoomMember
from roundtable.models.group import Group, GroupMember
from roundtable.models.role import Role, RoleCapability, UserRole
from roundtable.models.user import User

# One password, hashed once for the whole module. bcrypt is deliberately slow, and
# a lane that pays that cost per test account spends most of its time proving
# bcrypt works rather than testing routes.
#
# Hashing once fixed half of that and left the expensive half in place: `sign_in`
# drives the real login route, and `verify_password` pays a full checkpw against
# whatever cost the STORED hash carries. Measured on the CI lane, sign-ins were
# 215s of an 11-minute run.
#
# So the fixture hash is minted at bcrypt's floor instead of the production
# rounds=12. checkpw reads its cost from the hash, so login gets ~16x cheaper
# while still running the real route and the real verify_password — the cost
# factor is a bcrypt tuning knob, not application behaviour, and no test asserts
# on it. Accounts made through the app's own routes still hash at rounds=12.
PASSWORD = "integration-password"
_PASSWORD_HASH = bcrypt.hashpw(PASSWORD.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")


# What the per-test reset actually costs, reported at the end of the run.
#
# This lane spends 94% of itself in fixture SETUP — the tests themselves are 5.7%
# and teardown is 0.0% — and 63% of it in this one fixture. A wall-clock number
# for the whole lane cannot say whether that is the round trip or the wipe, and
# those have different fixes, so the fixture reports its own split.
_RESET_COST = {"connect": 0.0, "wipe": 0.0, "n": 0}

def _delete_order():
    """Every mapped table, children before parents.

    NOT `metadata.sorted_tables`, which treats every foreign key as an ordering
    edge. Most of them are not: of the 84 in this schema, 54 are ON DELETE
    CASCADE and 26 are SET NULL, and the database resolves both itself — a
    parent deleted first takes its children with it or blanks the reference.
    Only the 4 RESTRICT keys can actually refuse a DELETE, and only those decide
    the order.

    The distinction is not cosmetic. `reports` and `users` reference each other,
    so sorted_tables reports an unresolvable cycle, drops BOTH keys from
    consideration and warns — leaving an order that happened to work. Both of
    those keys are CASCADE and SET NULL, so there was never a cycle to resolve;
    counting only blocking keys, the two tables simply do not constrain each
    other and any order between them is correct.

    Raises rather than warns if the blocking keys ever do form a cycle, because
    then the order really would be undecidable and a suite that only sometimes
    passes is worse than one that stops.
    """
    tables = sorted(Base.metadata.tables.values(), key=lambda t: t.name)
    blocks = {
        t: sorted(
            {
                fk.column.table
                for fk in t.foreign_keys
                # A self-reference never constrains: DELETE takes the whole table
                # in one statement, so there is no order within it to get wrong.
                if fk.column.table is not t and (fk.ondelete or "").upper() not in ("CASCADE", "SET NULL")
            },
            key=lambda t: t.name,
        )
        for t in tables
    }
    parents_first, done = [], set()

    def visit(table, path):
        if table in done:
            return
        if table in path:
            cycle = " -> ".join(t.name for t in (*path, table))
            raise RuntimeError(f"blocking foreign keys form a cycle, so no delete order exists: {cycle}")
        for parent in blocks[table]:
            visit(parent, (*path, table))
        done.add(table)
        parents_first.append(table)

    for table in tables:
        visit(table, ())
    return list(reversed(parents_first))


# Computed once — the schema does not change while the suite runs.
_DELETE_ORDER = _delete_order()


def pytest_terminal_summary(terminalreporter):
    if not _RESET_COST["n"]:
        return
    n = _RESET_COST["n"]
    terminalreporter.write_line(
        f"database reset: {n} resets — "
        f"connect {_RESET_COST['connect']:.1f}s ({_RESET_COST['connect'] / n * 1000:.0f}ms each), "
        f"wipe {_RESET_COST['wipe']:.1f}s ({_RESET_COST['wipe'] / n * 1000:.0f}ms each)"
    )


@pytest.fixture(autouse=True)
async def _clean_database():
    """Empty every mapped table before each test.

    DELETE, not TRUNCATE. TRUNCATE reads as the right tool — it is the bulk one,
    and one statement with CASCADE made foreign keys and declaration order
    somebody else's problem. It cost 1327ms per test, 92% of an 11-minute lane,
    and none of it was the WAL flush (disabling synchronous_commit changed
    nothing measurable). TRUNCATE gives every table, index and sequence a fresh
    file on disk; across 57 tables that is several hundred file operations, on
    overlayfs, 382 times. DELETE against an empty table touches no files at all,
    and these tables are empty or nearly so — that is what a per-test reset
    means.

    The price is that order now matters: `sorted_tables` is topological by
    foreign key, so reversed it deletes children before parents.
    `alembic_version` is not a mapped table and so is untouched — the migration
    state survives the reset, which is the point of resetting data rather than
    rebuilding the schema.

    Sequences are no longer restarted, which nothing depends on: the schema has
    exactly one integer primary key (the singleton settings row, defaulted in
    Python) and every other key is a UUID.
    """
    try:
        started = time.perf_counter()
        async with engine.begin() as conn:
            connected = time.perf_counter()
            for table in _DELETE_ORDER:
                await conn.execute(table.delete())
        _RESET_COST["connect"] += connected - started
        _RESET_COST["wipe"] += time.perf_counter() - connected
        _RESET_COST["n"] += 1
    except (OperationalError, InterfaceError) as exc:
        # A connection error here is not a test failure worth a stack trace per
        # test — it means the lane was run without its database.
        pytest.fail(
            "the integration lane needs a real Postgres reachable at "
            f"ROUNDTABLE_DATABASE_URL, and migrations already applied: {exc}"
        )
    # Anything else propagates. This used to catch bare Exception, which was
    # survivable while the reset was one TRUNCATE ... CASCADE that could really
    # only fail by not reaching the server. Deleting table by table can fail on
    # its own merits — a foreign key the delete order gets wrong — and that must
    # not surface as "the lane needs a real Postgres", which would send whoever
    # reads it to check the database while the bug sits in this file.
    yield
    # An asyncpg connection belongs to the event loop that opened it, and every
    # test gets a fresh loop. The application engine is a module-level singleton
    # with a pool, so without this its connections survive the test and are
    # checked out on the NEXT test's loop — which fails as "attached to a
    # different loop", and did: every second test errored in setup.
    await engine.dispose()


@pytest.fixture
def app():
    """The real application, minus its serving lifecycle.

    Deliberately NOT `test_app()`: `create_app` registers before_serving hooks
    that start the digest, engagement and unfurl schedulers, which would run
    background loops against this database for the length of the suite. The
    request path is what's under test.
    """
    return create_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def other_client(app):
    """A second client on the same app — its own cookie jar, so two people can be
    signed in at once. Redaction is a per-viewer decision; testing it needs two
    viewers."""
    return app.test_client()


async def _new_user(display_name: str = "Member", *, is_admin: bool = False) -> User:
    async with async_session() as db:
        user = User(
            email=f"{uuid.uuid4().hex}@example.test",
            # No SMTP is configured in CI, so login would heal this flag anyway —
            # set it here so the test's intent is "a normal account", not a
            # dependency on that healing behaviour.
            email_verified=True,
            password_hash=_PASSWORD_HASH,
            display_name=display_name,
            handle=f"u{uuid.uuid4().hex[:12]}",
            is_admin=is_admin,
        )
        db.add(user)
        await db.commit()
        # created_at is a server default: without this the attribute is unloaded
        # and every serializer that reads it would fetch on a closed session.
        await db.refresh(user)
        return user


async def _new_room(name: str = "general", group: Group | None = None) -> Room:
    """A channel. With no group it belongs to the MAIN space (community-wide);
    with one it belongs to that space, which is what decides who its promotions
    can reach."""
    async with async_session() as db:
        group_id = group.id if group else None
        room = Room(
            kind="standing",
            name=name,
            group_id=group_id,
            # Through the same helper the routes use, so a fixture-built channel
            # lands where a real one would. Leaving them all at 0 would make
            # every ordering assertion in the suite depend on a tiebreak.
            position=await next_position(db, group_id),
        )
        db.add(room)
        await db.commit()
        await db.refresh(room)
        return room


async def _new_group(name: str = "The Homies", visibility: str = "private") -> Group:
    async with async_session() as db:
        group = Group(name=name, visibility=visibility, status="active")
        db.add(group)
        await db.commit()
        await db.refresh(group)
        return group


async def _add_group_member(group: Group, user: User, role: str = "member") -> None:
    async with async_session() as db:
        db.add(GroupMember(group_id=group.id, user_id=user.id, role=role))
        await db.commit()


async def _add_member(room: Room, user: User, role: str = "member") -> None:
    async with async_session() as db:
        db.add(RoomMember(room_id=room.id, user_id=user.id, role=role))
        await db.commit()


async def _new_role(name: str = "Moderator", *, mentionable: bool = True) -> Role:
    """A grantable title. Hoisted at the third copy, the same drift `say` and
    `pair` were hoisted to stop — and now that a role decides who is in a ROOM,
    two modules disagreeing about what a role is would be a real divergence
    rather than a cosmetic one."""
    async with async_session() as db:
        role = Role(name=name, color="#B44", mentionable=mentionable)
        db.add(role)
        await db.commit()
        await db.refresh(role)
        return role


async def _grant_role(role: Role, user: User) -> None:
    """Put a title on somebody, without going through the route.

    Direct, so a test can arrange a starting state without the enrolment the
    route performs. A test that is ABOUT enrolment should drive
    `POST /api/roles/<id>/members` instead — that call is the thing under test.
    """
    async with async_session() as db:
        db.add(UserRole(user_id=user.id, role_id=role.id))
        await db.commit()


async def _grant_capabilities(user: User, *capabilities: str) -> None:
    """Give somebody a role carrying these capabilities, without a route.

    A delegated moderator is two joins away from a user — a Role, its
    RoleCapability rows, and a UserRole — which is enough assembly that two
    modules had already written it out identically. Hoisted at the second copy
    rather than the third: unlike `say`, getting this subtly wrong does not
    fail, it QUIETLY GRANTS SOMETHING ELSE, and a capability test that passes
    against the wrong grant is worse than no test.

    The role is named per-user so several graduates can coexist in one test
    without colliding on the unique name.
    """
    async with async_session() as db:
        role = Role(name=f"Mods {user.id}", color="#B44")
        db.add(role)
        await db.flush()
        for capability in capabilities:
            db.add(RoleCapability(role_id=role.id, capability=capability))
        db.add(UserRole(user_id=user.id, role_id=role.id))
        await db.commit()


@pytest.fixture
def grant_capabilities():
    return _grant_capabilities


@pytest.fixture
def mod_client(app, sign_in, new_user):
    """A signed-in moderator holding the two moderation capabilities.

    Returns a FACTORY rather than a client, because several of these tests need
    a moderator and a suspended member in the same test and the roles must not
    share an account.

    Hoisted with `_grant_capabilities`, which it is the only caller of: the two
    files that had this had it identically, down to the display name, and a
    moderator assembled two subtly different ways in two files testing the same
    security boundary is the drift worth spending a fixture to prevent.
    """

    async def _make():
        mod = await new_user("Mod")
        await _grant_capabilities(mod, "moderate_users", "moderate_content")
        client = app.test_client()
        await sign_in(client, mod)
        return client

    return _make


@pytest.fixture
async def admin_client(new_user, sign_in, client):
    """An admin, signed in on `client`, handed back so a test can name them.

    Most admin-surface tests want the same two lines and then to forget about
    them. Returning the USER rather than the client is deliberate: the client is
    already a fixture the test has, and what it usually needs is the id — "is the
    person who made this room in it".
    """
    admin = await new_user("Ada", is_admin=True)
    await sign_in(client, admin)
    return admin


@pytest.fixture
def new_role():
    return _new_role


@pytest.fixture
def grant_role():
    return _grant_role


async def _sign_in(client, user: User) -> None:
    """Through the real login route, so the session cookie these tests carry is
    the one the app actually issues."""
    res = await client.post(
        "/api/auth/login", json={"email": user.email, "password": PASSWORD}
    )
    assert res.status_code == 200, await res.get_json()


@pytest.fixture
def new_user():
    """Factory: `user = await new_user("Ana")`."""
    return _new_user


@pytest.fixture
def password() -> str:
    """What every fixture user's password actually is.

    Sign-in goes through `sign_in`, so tests rarely need it — the ones that do
    are driving the login route directly to assert something about the sign-in
    itself, and should not hard-code a second copy of this string.
    """
    return PASSWORD


@pytest.fixture
async def pair(new_user, new_room, add_member, sign_in, client, other_client):
    """Ana and Boris in one room, each signed in on their own client.

    Five modules had grown a private copy of exactly this — the same drift `say`
    was hoisted here to stop. Ana is `client`, Boris is `other_client`; which one
    is the reader and which the talker is the test's business, not the fixture's.
    """
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    room = await new_room("general")
    await add_member(room, ana)
    await add_member(room, boris)
    await sign_in(client, ana)
    await sign_in(other_client, boris)
    return ana, boris, room


@pytest.fixture
def new_room():
    return _new_room


@pytest.fixture
def add_member():
    return _add_member


@pytest.fixture
def new_group():
    return _new_group


@pytest.fixture
def add_group_member():
    return _add_group_member


@pytest.fixture
def sign_in():
    return _sign_in


def _doc(text_content: str) -> dict:
    """The TipTap document a composer sends for one line of plain text."""
    return {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": text_content}]}
        ],
    }


@pytest.fixture
def doc():
    """Handed out as a fixture rather than imported: `tests/` is not a package,
    so a test module cannot import from this file by name."""
    return _doc


async def _say(
    client, room, text: str = "Kickoff at six", reply_to: str | None = None,
    on_post: str | None = None,
) -> dict:
    """Put one message in a room and hand back what the server made of it.
    `on_post` makes it a reply on that promoted post instead of a message in
    the channel.

    Every conversation-shaped test starts this way, and the modules had begun
    growing a private copy each — which is where they drift apart on what a send
    even looks like.
    """
    payload = {"body_json": _doc(text)}
    if reply_to:
        payload["reply_to_id"] = reply_to
    if on_post:
        payload["thread_post_id"] = on_post
    res = await client.post(f"/api/chat/rooms/{room.id}/messages", json=payload)
    assert res.status_code == 201, await res.get_json()
    return await res.get_json()


async def _set_notify_level(client, room, level: str) -> None:
    """Set the CALLING member's level for a room, through the real route.

    Through the route rather than an UPDATE, because the route is what a client
    actually calls and the level is the thing under test in more than one
    module — a direct write would pass even if the route stopped applying it.
    """
    res = await client.post(f"/api/chat/rooms/{room.id}/notify-level", json={"level": level})
    assert res.status_code == 200, await res.get_json()


async def _promote(client, room, from_message_id: str, title: str = "What we decided", **extra) -> str:
    """Lift the conversation around a message into the stream, and hand back
    the post id.

    Hoisted at the third copy, the same drift `say` and `pair` were hoisted to
    stop. It promotes exactly what the server suggests for `from_message_id`,
    the way both apps' promote dialogs start, so a test promotes what a person
    would get by accepting the suggestion.
    """
    suggested = await client.get(
        f"/api/promotions/suggest?room={room.id}&message={from_message_id}"
    )
    assert suggested.status_code == 200, await suggested.get_json()
    res = await client.post(
        "/api/promotions",
        json={
            "title": title,
            "room_id": str(room.id),
            "message_ids": (await suggested.get_json())["message_ids"],
            **extra,
        },
    )
    assert res.status_code == 201, await res.get_json()
    return (await res.get_json())["id"]


@pytest.fixture
def promote():
    return _promote


@pytest.fixture
def set_notify_level():
    return _set_notify_level


@pytest.fixture
def say():
    return _say


async def _notifications(client) -> list:
    """Everything in this client's notification inbox, newest first."""
    res = await client.get("/api/notifications")
    assert res.status_code == 200, await res.get_json()
    return (await res.get_json())["items"]


@pytest.fixture
def notifications():
    """`items = await notifications(client)`.

    Hoisted at the third copy, the same drift `say` and `pair` were hoisted to
    stop: two of the three had already diverged over whether to put the body in
    the assertion message.
    """
    return _notifications


@pytest.fixture(autouse=True)
def transcode_root(tmp_path, monkeypatch):
    """Staged transcode originals go to a temp dir, for every test in the lane.

    The data-dir fixture redirects MEDIA_ROOT, and TRANSCODE_ROOT is
    deliberately NOT under it — the staged bytes are the one thing in the system
    that has not been decoded and re-encoded, and `/media/<path>` serves that
    whole directory. So it has to be redirected separately, for exactly the
    reason production keeps it separate.

    Autouse rather than opt-in: a suite that forgets it writes a member's raw
    upload into the developer's real data directory, which is not a failure any
    assertion would catch.
    """
    root = tmp_path / "transcode"
    monkeypatch.setattr(Config, "TRANSCODE_ROOT", str(root))
    return root


async def _pending_animated(owner_id, data: bytes, **overrides) -> uuid.UUID:
    """An animated asset mid-flight: flag set, source staged, ready to be worked.

    The starting state every transcode test needs and none of them is about.
    `renditions` carries a still because that is what upload writes — and what
    the pipeline now deliberately withholds until the animation lands, which is
    a distinction a test cannot make against a row that never had one.
    """
    from roundtable.media.transcode import PENDING, stage
    from roundtable.models.media_asset import MediaAsset

    asset_id = uuid.uuid4()
    fields = {
        "kind": "image",
        "mime": "image/webp",
        "width": 400,
        "height": 300,
        "animated": True,
        "transcode_state": PENDING,
        "visibility": "members",
        "source": "direct",
        "renditions": {"800": "x/y_800.webp"},
        **overrides,
    }
    async with async_session() as db:
        db.add(MediaAsset(id=asset_id, owner_id=owner_id, byte_size=len(data), **fields))
        await db.commit()
    stage(asset_id, data)
    return asset_id


@pytest.fixture
def pending_animated():
    """`asset_id = await pending_animated(owner.id, gif_bytes())`."""
    return _pending_animated


async def _run_transcode(asset_id):
    """Drive the real worker once and hand back the row it left behind."""
    from roundtable.media.transcode import _transcode_one
    from roundtable.models.media_asset import MediaAsset

    async with async_session() as db:
        await _transcode_one(db, "media_asset", asset_id)
    async with async_session() as db:
        return await db.get(MediaAsset, asset_id)


@pytest.fixture
def run_transcode():
    """`asset = await run_transcode(asset_id)`."""
    return _run_transcode
