"""A poll is asked in a channel, not written into the stream

Revision ID: 0058
Revises: 0057
Create Date: 2026-08-03

A poll is posted as a message. It pins itself so it stays visible in the chat
until you answer, then it can be collapsed. A poll expires, then shows its
answer for a while before unpinning.

`polls.post_id` → `polls.message_id`. A poll used to hang off an authored post;
there is no such thing any more (0057), so a poll had nowhere to be asked from.
It moves to where the asking actually happens.

**No data is carried across.** 0057 emptied `posts`, and `polls.post_id`
cascaded, so the table is already empty — the column is dropped and recreated
rather than backfilled. That is not data loss hiding in a rename; the loss
already happened, deliberately, one revision ago.

The pin lifecycle needs no schema at all. `messages.pin_expires_at` has existed
since pins were built, and "collapsed for you" is derived from whether the
viewer has a `poll_votes` row — storing that per-user would create a second
truth that disagrees the moment someone retracts a vote.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Belt and braces: 0057 emptied this via cascade, but a poll left pointing
    # at a post that no longer exists would fail the new FK in a way that reads
    # as a mystery rather than as the intended clean slate.
    op.execute("DELETE FROM polls")

    op.drop_constraint("uq_polls_post", "polls", type_="unique")
    op.drop_column("polls", "post_id")

    op.add_column(
        "polls",
        sa.Column(
            "message_id",
            UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    op.create_unique_constraint("uq_polls_message", "polls", ["message_id"])


def downgrade() -> None:
    raise NotImplementedError(
        "Irreversible: posts are gone, so there is nothing for a poll to point "
        "back at."
    )
