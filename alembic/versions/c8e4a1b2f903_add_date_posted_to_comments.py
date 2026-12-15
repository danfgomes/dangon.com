"""add date_posted to comments

Revision ID: c8e4a1b2f903
Revises: 757c4d7e1b53
Create Date: 2026-12-14 21:12:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8e4a1b2f903"
down_revision: Union[str, Sequence[str], None] = "757c4d7e1b53"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "comments",
        sa.Column(
            "date_posted",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("comments", "date_posted")
