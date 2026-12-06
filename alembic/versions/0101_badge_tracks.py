"""Badges that level up: a track and a tier on each built-in badge

Revision ID: 0101
Revises: 0100
Create Date: 2026-10-16

A TRACK is one thing measured over a member's whole time here — their longest
streak, their level, their eye for what the community goes on to love — with a
ladder of tiers. Each tier stays its own `badges` row, so holding one, pinning
it and an admin seeing who has it all work unchanged; `track` + `tier` are what
let a client show a member's highest tier in a track once, instead of every
rung they climbed past.

The five built-ins that predate tracks become the first rungs of three of them.
Their keys stay as they are (the award rules and every `user_badges` row point
at them), and nobody loses a badge they hold. The higher tiers are not seeded
here: the engagement job inserts any tier row that is missing from the code
catalog (`engagement/badges.py`), so adding a rung is a code change, not a
migration.

The three tracks take one colour each — a track is one thing, and the tier is
shown by its marker, not by a different colour per rung.
"""
import sqlalchemy as sa
from alembic import op

revision = "0101"
down_revision = "0100"
branch_labels = None
depends_on = None

# key -> (track, tier, colour)
_EXISTING = {
    "streak-7": ("streak", 1, "#C04A1F"),
    "streak-30": ("streak", 2, "#C04A1F"),
    "level-5": ("level", 1, "#4A5D7E"),
    "level-10": ("level", 2, "#4A5D7E"),
    "taste-maker": ("taste", 1, "#6B5B95"),
}


def upgrade() -> None:
    op.add_column("badges", sa.Column("track", sa.Text(), nullable=True))
    op.add_column("badges", sa.Column("tier", sa.Integer(), nullable=True))
    op.create_index("ix_badges_track", "badges", ["track"])
    for key, (track, tier, color) in _EXISTING.items():
        op.execute(
            sa.text("UPDATE badges SET track = :t, tier = :n, color = :c WHERE key = :k").bindparams(
                t=track, n=tier, c=color, k=key
            )
        )


def downgrade() -> None:
    # Tier rows the job seeded have no place in the old schema: they and the
    # holdings of them go (user_badges cascades). The five originals stay.
    op.execute(
        sa.text("DELETE FROM badges WHERE track IS NOT NULL AND key NOT IN :keys").bindparams(
            sa.bindparam("keys", value=tuple(_EXISTING), expanding=True)
        )
    )
    op.drop_index("ix_badges_track", table_name="badges")
    op.drop_column("badges", "tier")
    op.drop_column("badges", "track")
