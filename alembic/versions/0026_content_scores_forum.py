"""widen content_scores.target_type to include forum_thread

Revision ID: 0026
Revises: 0025
Create Date: 2026-06-22

Fold the forum into the resonance engine: forum threads get a content_scores
row so topics can be surfaced/promoted by the same hot_score machinery as posts.
Widens the CHECK whitelist (the CHECK is dropped and re-added in this same change).
"""
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_content_scores_target_type", "content_scores", type_="check")
    op.create_check_constraint(
        "ck_content_scores_target_type",
        "content_scores",
        "target_type IN ('post', 'forum_thread')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_content_scores_target_type", "content_scores", type_="check")
    op.create_check_constraint(
        "ck_content_scores_target_type",
        "content_scores",
        "target_type IN ('post')",
    )
