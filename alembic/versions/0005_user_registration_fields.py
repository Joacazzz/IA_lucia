"""Add registration profile fields (sobrenome, telefone, cpf) to usuarios."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0005_user_registration"
down_revision = "0004_queue_mentions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    user_columns = {
        column["name"]
        for column in inspect(bind).get_columns("usuarios")
    }
    with op.batch_alter_table("usuarios") as batch:
        if "sobrenome" not in user_columns:
            batch.add_column(sa.Column("sobrenome", sa.String(120), nullable=True))
        if "telefone" not in user_columns:
            batch.add_column(sa.Column("telefone", sa.String(20), nullable=True))
        if "cpf" not in user_columns:
            batch.add_column(sa.Column("cpf", sa.String(11), nullable=True))

    indexes = {
        index["name"] for index in inspect(bind).get_indexes("usuarios")
    }
    if "ix_usuarios_cpf" not in indexes:
        op.create_index("ix_usuarios_cpf", "usuarios", ["cpf"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_usuarios_cpf", table_name="usuarios")
    with op.batch_alter_table("usuarios") as batch:
        batch.drop_column("cpf")
        batch.drop_column("telefone")
        batch.drop_column("sobrenome")
