"""fix reaction/mention polymorphic whitelists — restore 'message'

Revision ID: 0038
Revises: 0037
Create Date: 2026-06-27

Regression repair: migration 0008 (chat) widened the reactions/mentions
polymorphic whitelists to include 'message', but 0018 (forum) later rebuilt
the same two CHECK constraints as ('post', 'comment', 'forum_post') —
silently dropping 'message'. Since 0018, any chat reaction or chat @mention
(written by chat/routes.py with target_type/source_type='message') violated
the constraint and failed.

Set both constraints to the full, correct set so all four content types are
valid: post, comment, forum_post, message. (the CHECK is dropped and re-added in this same change).
"""
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

_FULL_REACTION = "target_type IN ('post', 'comment', 'forum_post', 'message')"
_FULL_MENTION = "source_type IN ('post', 'comment', 'forum_post', 'message')"


def upgrade() -> None:
    op.drop_constraint("ck_reactions_target_type", "reactions", type_="check")
    op.create_check_constraint("ck_reactions_target_type", "reactions", _FULL_REACTION)
    op.drop_constraint("ck_mentions_source_type", "mentions", type_="check")
    op.create_check_constraint("ck_mentions_source_type", "mentions", _FULL_MENTION)


def downgrade() -> None:
    # Revert to the (buggy) post-0018 state: forum_post but not message.
    op.drop_constraint("ck_mentions_source_type", "mentions", type_="check")
    op.create_check_constraint(
        "ck_mentions_source_type", "mentions", "source_type IN ('post', 'comment', 'forum_post')"
    )
    op.drop_constraint("ck_reactions_target_type", "reactions", type_="check")
    op.create_check_constraint(
        "ck_reactions_target_type", "reactions", "target_type IN ('post', 'comment', 'forum_post')"
    )
