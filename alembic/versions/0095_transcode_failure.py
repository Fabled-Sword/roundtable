"""a failed transcode is a failed upload — one failure state, and a clock on the work

Two changes, both consequences of the same decision: an animated upload that
does not transcode has FAILED, and is presented as a failure.

**`oversize` folds into `failed`.** It was a separate state so the UI could
decide whether offering "try again" was honest — a refusal on size would refuse
identically next time, so no retry was offered. That reasoning had a hole in it:
the ceiling is an admin setting (`animated_max_width`, `animated_budget_mp`), so
a refusal is not permanent at all, it is *pending an operator's decision*. "we
refuse files over a certain size the user can't tell the difference this just
happens to be an admin levered fail state". One failure
state, one retry button, and a reason that says which wall was hit.

Existing rows are rewritten rather than left to a compatibility branch: keeping
the value readable would mean every reader carries a fourth case forever for a
state nothing writes.

**`animated_timeout_seconds` is new**, and is the setting behind the thing that
had no bound at all: nothing capped how long a decode could run. `BATCH = 1`, so
one pathological upload did not merely take a long time — it held the transcode
lane against every other member, with no error, forever. 60s is far past any
honest animation at a 480px ceiling and short enough that a stuck one is a
minute of one core rather than a permanent outage.
"""
from alembic import op
import sqlalchemy as sa

revision = "0095"
down_revision = "0094"
branch_labels = None
depends_on = None

# The old whitelist minus the state being retired. The value and its
# constraint move in one change, never two.
OLD = "('pending', 'ready', 'failed', 'oversize')"
NEW = "('pending', 'ready', 'failed')"


def upgrade() -> None:
    # Rewrite before re-constraining, or the ADD would fail on the rows it is
    # about to forbid.
    op.execute("UPDATE media_assets SET transcode_state = 'failed' WHERE transcode_state = 'oversize'")
    op.drop_constraint("ck_media_transcode_state", "media_assets", type_="check")
    op.create_check_constraint(
        "ck_media_transcode_state",
        "media_assets",
        f"transcode_state IS NULL OR transcode_state IN {NEW}",
    )
    op.add_column(
        "site_settings",
        sa.Column(
            "animated_timeout_seconds",
            sa.Integer(),
            nullable=False,
            server_default="60",
        ),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "animated_timeout_seconds")
    op.drop_constraint("ck_media_transcode_state", "media_assets", type_="check")
    op.create_check_constraint(
        "ck_media_transcode_state",
        "media_assets",
        f"transcode_state IS NULL OR transcode_state IN {OLD}",
    )
