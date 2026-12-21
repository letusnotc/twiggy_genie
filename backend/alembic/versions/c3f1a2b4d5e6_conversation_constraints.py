"""conversation constraints: allergens and order-total limit stated in chat

Revision ID: c3f1a2b4d5e6
Revises: ba485fcacbe7
Create Date: 2026-12-21 18:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c3f1a2b4d5e6"
down_revision: str | Sequence[str] | None = "ba485fcacbe7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "constraints",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("conversations", "constraints")
