"""A community can say what it is called

Revision ID: 0077
Revises: 0076
Create Date: 2026-08-19

The community's name was a LITERAL in the sidebar's template, so every instance
anyone stood up was called Roundtable. Settings an operator tunes belong in
the admin UI. It goes beside the brand colours, in the Branding card that already
exists for exactly this kind of setting.

NOT NULL with a server default rather than nullable: a community with no name is
not a state worth representing, and the default means a vanilla install is
already correct with nobody touching anything. Existing rows take the
name they were already being shown.
"""
from alembic import op
import sqlalchemy as sa

revision = "0077"
down_revision = "0076"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column(
            "site_name",
            sa.Text(),
            nullable=False,
            server_default="Roundtable",
        ),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "site_name")
