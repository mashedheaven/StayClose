"""remember the name someone had when they left a connection

Also releases people whose owner is no longer in the connection they point to. Deleting an account
and restoring it used to leave them that way: resting for good, and impossible to invite again.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23 14:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('connection_member', sa.Column('name_when_left', sa.Text(), nullable=True))
    op.execute(
        "UPDATE connection_member AS m SET name_when_left = u.display_name "
        "FROM app_user AS u WHERE u.id = m.user_id AND m.state = 'left'"
    )
    # The scheduler works out the real time as soon as it looks.
    op.execute(
        "UPDATE tracked_contact AS c SET connection_id = NULL, next_due_at = now() "
        "FROM connection_member AS m "
        "WHERE m.connection_id = c.connection_id AND m.user_id = c.owner_id AND m.state = 'left'"
    )


def downgrade() -> None:
    op.drop_column('connection_member', 'name_when_left')
