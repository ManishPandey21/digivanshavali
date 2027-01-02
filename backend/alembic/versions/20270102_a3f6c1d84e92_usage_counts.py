"""system administration: daily platform-wide usage counts

Revision ID: a3f6c1d84e92
Revises: d5b8e2f61a47
Create Date: 2027-01-02

ADR-0057, Reach. ``platform_usage_count`` keeps a few sums over all families for each day (people,
members, members who came back). Only ``platform_count_usage()`` writes it, running as the schema
owner because row-level security hides every family's rows from the application role. It takes no
argument and returns only how many numbers it wrote. The downgrade drops the function and the numbers.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.models.platform import COUNT_USAGE_PRIVATE_SQL, COUNT_USAGE_SQL
from app.models.rls import GRANT_APP_ROLE_SQL

revision: str = "a3f6c1d84e92"
down_revision: str | None = "d5b8e2f61a47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "vanshavali_app"


def upgrade() -> None:
    op.create_table(
        "platform_usage_count",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("measure", sa.String(length=40), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("day", "measure", name=op.f("pk_platform_usage_count")),
    )
    op.execute(COUNT_USAGE_SQL)
    op.execute(COUNT_USAGE_PRIVATE_SQL)
    op.execute(GRANT_APP_ROLE_SQL.format(role=APP_ROLE))


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS public.platform_count_usage()")
    op.drop_table("platform_usage_count")
