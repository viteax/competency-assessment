"""teacher logins without dots

Логины преподавателей – без точек и пробелов, как в 1С ТУСУР: «Иванов И.И.2» → «ИвановИИ2».
Вход и так не различает точки и пробелы, поэтому прежний логин продолжает работать. Если такой
логин уже занят, учётка остаётся как есть. Пароли не меняются.

Откат ничего не делает: прежнее написание нигде не сохраняется.

Revision ID: c5d2a8f1e4b7
Revises: b7e4f19c3a52
Create Date: 2026-12-04 23:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c5d2a8f1e4b7"
down_revision: str | Sequence[str] | None = "b7e4f19c3a52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, username, role FROM app_user ORDER BY id")).all()
    taken = {row.username for row in rows}
    for row in rows:
        compact = row.username.replace(".", "").replace(" ", "")
        if row.role != "teacher" or compact == row.username or not compact or compact in taken:
            continue
        taken.add(compact)
        bind.execute(
            sa.text("UPDATE app_user SET username = :username WHERE id = :id"),
            {"username": compact, "id": row.id},
        )


def downgrade() -> None:
    pass
