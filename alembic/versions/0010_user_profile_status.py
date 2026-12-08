"""Add foto_perfil and status_presenca columns to usuarios."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0010_user_profile_status"
down_revision = "0009_rbac_global_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {c["name"] for c in inspect(bind).get_columns("usuarios")}
    with op.batch_alter_table("usuarios") as batch:
        if "foto_perfil" not in columns:
            batch.add_column(sa.Column("foto_perfil", sa.Text(), nullable=True))
        if "status_presenca" not in columns:
            batch.add_column(
                sa.Column(
                    "status_presenca",
                    sa.String(40),
                    nullable=False,
                    server_default="disponivel",
                )
            )


def downgrade() -> None:
    with op.batch_alter_table("usuarios") as batch:
        batch.drop_column("status_presenca")
        batch.drop_column("foto_perfil")
