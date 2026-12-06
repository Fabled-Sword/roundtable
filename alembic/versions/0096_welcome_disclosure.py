"""the welcome disclosure — what this place does with your things, and what it does not

A new member had nothing. They verified an email and arrived inside the app,
with no account anywhere of the several non-obvious things the software does on
their behalf: every picture decoded and re-encoded, metadata dropped, animations
converted in a sandbox, tracking parameters stripped off links, previews fetched
by the server so their browser never touches the site, embeds that refuse to
load until asked.

Silence about that is not neutral. Some of it is surprising enough to read as a
bug ("my GIF took a moment", "my link changed"), and — the sharper problem —
somebody who half-notices it can conclude they are protected in ways they are
not. Removing a click tracker from a YouTube link does nothing whatever about
going to YouTube.

Shaped on the community-rules acknowledgement rather than as a new mechanism:
a version on one side, the version a member has acknowledged on the other, and
the difference is what makes it appear. Two differences from rules, both
deliberate:

* **The version is code-owned**, not an admin's to bump. What the page describes
  is what the code does, so it changes when the code changes.
* **`welcome_intro` is the operator's**, and is the only editable part. An
  instance can say something of its own above the disclosure; it cannot edit the
  disclosure, because that text has to stay true and a copy of it in a settings
  row can drift into a promise the software does not keep.
"""
from alembic import op
import sqlalchemy as sa

revision = "0096"
down_revision = "0095"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0 = never seen it, which is what every existing member is. They are shown
    # it once on their next visit — they have been living with these behaviours
    # undisclosed, so they are exactly the people it was written for.
    op.add_column(
        "users",
        sa.Column(
            "welcome_ack_version", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.add_column("site_settings", sa.Column("welcome_intro", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("site_settings", "welcome_intro")
    op.drop_column("users", "welcome_ack_version")
