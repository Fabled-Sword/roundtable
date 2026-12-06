"""unfurl jobs: messages are the only unfurlable body

Revision ID: 0070
Revises: 0069
Create Date: 2026-08-10

The 2026-08-03 pivot removed authored posts and comments; messages are the only
body kind anything enqueues. Narrow ck_unfurl_jobs_target_type to match the code
(the CHECK whitelist and the MODELS map move in the same change), and
clear any legacy rows first so the tightened constraint can attach.
"""
from alembic import op

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM unfurl_jobs WHERE target_type != 'message'")
    op.drop_constraint("ck_unfurl_jobs_target_type", "unfurl_jobs", type_="check")
    op.create_check_constraint(
        "ck_unfurl_jobs_target_type", "unfurl_jobs", "target_type IN ('message')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_unfurl_jobs_target_type", "unfurl_jobs", type_="check")
    op.create_check_constraint(
        "ck_unfurl_jobs_target_type",
        "unfurl_jobs",
        "target_type IN ('post', 'message', 'comment')",
    )
