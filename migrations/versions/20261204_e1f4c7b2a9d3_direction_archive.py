"""direction archive

Учебный план можно перенести в архив вместо удаления: когда план актуализируют, старый
перестаёт предлагаться в шапке, а его группы, вопросы и результаты остаются.

Revision ID: e1f4c7b2a9d3
Revises: d8e3b6a9f2c1
Create Date: 2026-12-05 00:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e1f4c7b2a9d3"
down_revision: str | Sequence[str] | None = "d8e3b6a9f2c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Без batch_alter_table: в SQLite он пересоздаёт таблицу и теряет индекс uq_direction_plan
# по выражению; ADD/DROP COLUMN SQLite умеет и сам.
def upgrade() -> None:
    op.add_column(
        "direction",
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("direction", "archived")
