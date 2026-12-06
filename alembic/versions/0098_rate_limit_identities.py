"""Clear the rate-limit table of the addresses it had been keeping.

Every bucket key that identified somebody was a plaintext value: `login:ip:
203.0.113.7`, `login:email:someone@example.com`. Nothing ever deleted them —
`check()` prunes only the bucket it is asked about, so a bucket nobody touched
again kept its rows for good. A counter table had quietly become the record of
every address that ever reached the deployment.

The code now stores an HMAC of the value instead, so the rows this table gathers
from here on cannot be read back. That fixes what happens next; it does nothing
about what is already there, and what is already there is the actual problem on
an instance that has been running.

So the table is emptied. These rows are spent counters with an hour's usefulness
at most — the longest window in the app — and none of them is worth keeping past
this migration. The one visible effect is that every rate-limit budget starts
full at deploy, which is the same thing that happens on any restart of a
deployment that had none of these rows yet.

Irreversible on purpose: the down migration does not put anybody's address back.

Revision ID: 0098
Revises: 0097
"""
from alembic import op

revision = "0098"
down_revision = "0097"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM rate_limit_events")


def downgrade() -> None:
    # Nothing to undo. The old rows were plaintext addresses; restoring them is
    # not a thing a downgrade should be able to do, and the new ones are only
    # counters that rebuild themselves within the hour.
    pass
