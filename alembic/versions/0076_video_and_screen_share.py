"""Video and screen share on the mesh, with their caps

Revision ID: 0076
Revises: 0075
Create Date: 2026-08-18

Calls have been audio-only. Video and screen share ride the same peer-to-peer
mesh — media still never touches the server — but the arithmetic changes, and
these columns are how an operator keeps it honest.

**Why caps exist at all.** In a mesh each sender uploads once PER VIEWER, so a
presenter's uplink cost grows with the audience. Speech is ~32 kbps and nobody
notices; 720p30 gameplay is 1.5-3 Mbps per viewer, and five viewers is most home
upstream links gone. The cap is stated in the UI rather than discovered as a
stutter — the failure it prevents is a member concluding the app is broken when
what actually happened is that their connection ran out.

The defaults are the numbers the arithmetic supports on a domestic connection,
not aspirations: six in a face-video call, three watching a share.

An SFU would make a presenter's cost constant and move the fan-out to the
operator. That stays a later, optional thing (a community that outgrows the mesh
brings its own relay), so nothing here assumes one exists.
"""
from alembic import op
import sqlalchemy as sa

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Both default OFF, unlike voice's own toggle: turning a community's calls
    # from audio to video changes what everyone's connection is asked to carry,
    # and that should be a decision somebody made rather than one that arrived
    # in an update.
    op.add_column(
        "site_settings",
        sa.Column("video_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "site_settings",
        sa.Column("screenshare_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "site_settings",
        sa.Column(
            "video_max_participants", sa.Integer(), nullable=False, server_default="6"
        ),
    )
    op.add_column(
        "site_settings",
        sa.Column(
            "screenshare_max_viewers", sa.Integer(), nullable=False, server_default="3"
        ),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "screenshare_max_viewers")
    op.drop_column("site_settings", "video_max_participants")
    op.drop_column("site_settings", "screenshare_enabled")
    op.drop_column("site_settings", "video_enabled")
