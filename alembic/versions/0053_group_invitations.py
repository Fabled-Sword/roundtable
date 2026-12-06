"""Getting into a group becomes consensual in both directions

Revision ID: 0053
Revises: 0052
Create Date: 2026-08-01

Three changes to one idea: how a person and a group agree to be joined.

**1. Invitations.** `POST /groups/<id>/members` was documented as
"the invite path" but wrote a `group_members` row outright: the target was in
the group, in its chat room, had its posts in their main feed, and got a push —
with no consent anywhere. Since anyone may create a group and become its owner,
that was a way for a stranger to reach into someone's feed.

*Why a separate table rather than a `status` column on group_members.* The
obvious fix is `group_members.status IN ('invited','active')`. It is the wrong
one. Thirteen queries across seven modules read a `group_members` row as "this
person is a member" — feed audience, post authoring, polls, events, search,
highlights, the group routes themselves. A status column silently changes what
all thirteen mean, and every one has to remember a filter it never needed
before; miss one and a pending invitee gets real reach, which is the exact bug
being fixed. A separate table has no such failure mode — a pending invitee has
no `group_members` row, so all thirteen stay correct untouched. The cost is two
checks on the invite path instead of one. One place, versus thirteen.

**2. `groups.join_policy`, split out of `visibility`.** `visibility` was doing
two orthogonal jobs: whether a group is DISCOVERABLE, and whether it is
SELF-JOINABLE. Public meant listed-and-open; private meant hidden-and-invited,
with no way to express "listed, but ask first". They separate cleanly:
`visibility` keeps discoverability, `join_policy` takes joinability.

Backfilled to preserve today's behaviour exactly — public → open, private →
invite — so no existing group changes how it behaves.

**3. Join requests.** The mirror of an invitation: the person asks, the owner
answers. Needed for `join_policy = 'request'`, which is the combination that
had no way to exist before.

Widens the notification-kind whitelist (dropped and re-added in this same
change). `group_added` stays in the list even though no code path emits it any
more — rows written before this change recorded something that really happened
and must stay valid.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

_KINDS_OLD = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added')"
)
_KINDS_NEW = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved')"
)


def _offer_table(name: str, actor_column: str, actor_comment_fk: str) -> None:
    """Invitations and join requests are the same row with the arrow reversed:
    (group, user) plus who acted. Built from one helper so they cannot drift."""
    op.create_table(
        name,
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "group_id",
            UUID(as_uuid=True),
            sa.ForeignKey("groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # The person who would become a member. CASCADE — a deleted account's
        # open offers are noise.
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # Who acted, kept rather than derived: ownership can change between the
        # offer and the answer. SET NULL so the offer survives them leaving.
        sa.Column(
            actor_column,
            UUID(as_uuid=True),
            sa.ForeignKey(actor_comment_fk, ondelete="SET NULL"),
            nullable=True,
        ),
        # Optional note: "come join us" / "I'd like in because…".
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # One open offer per person per group — re-sending is not a way to
        # deliver repeated notifications.
        sa.UniqueConstraint("group_id", "user_id", name=f"uq_{name}_group_user"),
    )
    op.create_index(f"ix_{name}_user", name, ["user_id"])
    op.create_index(f"ix_{name}_group", name, ["group_id"])


def upgrade() -> None:
    _offer_table("group_invitations", "invited_by", "users.id")
    _offer_table("group_join_requests", "requested_by", "users.id")

    # How someone gets in, independent of whether they can find it.
    #   open    — anyone who can see it may join outright
    #   request — visible, but the owner answers each request
    #   invite  — only the owner can start the conversation
    op.add_column(
        "groups",
        sa.Column("join_policy", sa.Text(), nullable=False, server_default="open"),
    )
    op.create_check_constraint(
        "ck_groups_join_policy",
        "groups",
        "join_policy IN ('open', 'request', 'invite')",
    )
    # Preserve every existing group's current behaviour exactly.
    op.execute(
        "UPDATE groups SET join_policy = "
        "CASE WHEN visibility = 'public' THEN 'open' ELSE 'invite' END"
    )

    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_NEW)


def downgrade() -> None:
    # Drop rows the narrower whitelist would reject, or the ADD fails.
    op.execute(
        "DELETE FROM notifications WHERE kind IN "
        "('group_invite', 'group_join_request', 'group_join_approved')"
    )
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_OLD)

    op.drop_constraint("ck_groups_join_policy", "groups", type_="check")
    op.drop_column("groups", "join_policy")

    for name in ("group_join_requests", "group_invitations"):
        op.drop_index(f"ix_{name}_group", table_name=name)
        op.drop_index(f"ix_{name}_user", table_name=name)
        op.drop_table(name)
