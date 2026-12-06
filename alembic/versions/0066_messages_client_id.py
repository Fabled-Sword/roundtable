"""A message can be identified before the server has seen it

Revision ID: 0066
Revises: 0065
Create Date: 2026-08-07

Adds `messages.client_id` — the sender's own id for a message, minted before
the request goes out.

**Why a client needs one.** The Android app is getting an on-device store so it
works without a connection. An unsent message has no server id,
so when it finally lands there is nothing to match it against: the real message
arrives twice over — once as the response, once over the realtime socket — and
the pending copy has no way to know it has been superseded. The transcript shows
it twice. Matching on (author, body, timestamp) instead was considered and
rejected: two identical "ok"s a second apart break it, and a duplicate message
is exactly what makes people stop trusting a chat app.

**It also fixes something already broken.** Sending is not idempotent today. A
request that times out *after* the server committed leaves the member to press
the button again and post the same thing twice. With the key, the retry returns
the message the first attempt created.

**Unique per AUTHOR, not globally.** A client id is only unique because the
client made it that way. A global constraint would let one member's collision —
accidental or deliberate — block another member's message.

**Partial index.** The web client sends no key and needs none: a browser tab
that is gone has no outbox to reconcile. NULLs would otherwise dominate the
index.

No backfill. Existing messages have no client id because no client had one when
they were sent, and nothing reconciles against history.
"""
from alembic import op
import sqlalchemy as sa

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("client_id", sa.Text(), nullable=True))
    op.create_index(
        "uq_messages_client_id",
        "messages",
        ["author_id", "client_id"],
        unique=True,
        postgresql_where=sa.text("client_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_messages_client_id", table_name="messages")
    op.drop_column("messages", "client_id")
