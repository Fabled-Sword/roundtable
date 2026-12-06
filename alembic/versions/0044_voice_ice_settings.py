"""voice STUN/TURN ICE settings

Revision ID: 0044
Revises: 0043
Create Date: 2026-06-30

Repurpose the SFU-era placeholder column into the P2P-mesh ICE config: rename
voice_turn_domain -> voice_turn_url (data preserved, not dropped) and add the
STUN list, TURN realm, and the server-only TURN shared secret. All nullable;
empty STUN falls back to public defaults, empty TURN url = STUN-only.
"""
from alembic import op
import sqlalchemy as sa

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("site_settings", "voice_turn_domain", new_column_name="voice_turn_url")
    op.add_column("site_settings", sa.Column("voice_stun_urls", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("voice_turn_realm", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("voice_turn_secret", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("site_settings", "voice_turn_secret")
    op.drop_column("site_settings", "voice_turn_realm")
    op.drop_column("site_settings", "voice_stun_urls")
    op.alter_column("site_settings", "voice_turn_url", new_column_name="voice_turn_domain")
