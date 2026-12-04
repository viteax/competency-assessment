"""single choice and scenario

Возвращается тип задания «выбор одного правильного ответа»: кафедра убедилась, что такие
задания допускаются (как в СДО). У задания появляется «сценарий выполнения» – как записать
ответ, его видит студент.

Откат возможен, пока заданий с выбором одного ответа нет.

Revision ID: d8e3b6a9f2c1
Revises: c5d2a8f1e4b7
Create Date: 2026-12-04 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d8e3b6a9f2c1"
down_revision: str | Sequence[str] | None = "c5d2a8f1e4b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE questionkind ADD VALUE IF NOT EXISTS 'single'")
    with op.batch_alter_table("question") as batch:
        batch.add_column(sa.Column("scenario", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(sa.text("SELECT COUNT(*) FROM question WHERE kind = 'single'")).scalar()
    if used:
        raise RuntimeError(
            f"заданий с выбором одного ответа – {used}: удалите их или смените тип перед откатом"
        )
    with op.batch_alter_table("question") as batch:
        batch.drop_column("scenario")
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE questionkind RENAME TO questionkind_old")
        sa.Enum("matching", "sequence", "open", name="questionkind").create(bind)
        op.execute(
            "ALTER TABLE question ALTER COLUMN kind TYPE questionkind "
            "USING kind::text::questionkind"
        )
        op.execute("DROP TYPE questionkind_old")
