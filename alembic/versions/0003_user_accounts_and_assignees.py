"""Use user accounts for protocol responsibility and invalidate sessions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0003_user_accounts"
down_revision = "0002_cross_department"
branch_labels = None
depends_on = None


def _columns(table_name: str):
    return {
        column["name"]: column
        for column in inspect(op.get_bind()).get_columns(table_name)
    }


def upgrade() -> None:
    bind = op.get_bind()
    user_columns = _columns("usuarios")
    if "auth_version" not in user_columns:
        with op.batch_alter_table("usuarios") as batch:
            batch.add_column(
                sa.Column(
                    "auth_version",
                    sa.Integer(),
                    nullable=False,
                    server_default="0",
                )
            )
    else:
        bind.execute(text(
            "UPDATE usuarios SET auth_version = 0 WHERE auth_version IS NULL"
        ))
        if user_columns["auth_version"]["nullable"]:
            with op.batch_alter_table("usuarios") as batch:
                batch.alter_column(
                    "auth_version",
                    existing_type=sa.Integer(),
                    nullable=False,
                    server_default="0",
                )

    protocol_columns = _columns("protocolos")
    foreign_keys = inspect(bind).get_foreign_keys("protocolos")
    responsible_foreign_key_exists = any(
        constraint.get("constrained_columns") == ["responsavel_user_id"]
        and constraint.get("referred_table") == "usuarios"
        for constraint in foreign_keys
    )
    with op.batch_alter_table("protocolos") as batch:
        if "responsavel_user_id" not in protocol_columns:
            batch.add_column(
                sa.Column("responsavel_user_id", sa.Integer(), nullable=True)
            )
        if "responsavel_nome" not in protocol_columns:
            batch.add_column(
                sa.Column("responsavel_nome", sa.String(200), nullable=True)
            )
        if not responsible_foreign_key_exists:
            batch.create_foreign_key(
                "fk_protocolos_responsavel_user_id_usuarios",
                "usuarios",
                ["responsavel_user_id"],
                ["id"],
                ondelete="SET NULL",
            )

    tables = set(inspect(bind).get_table_names())
    if (
        "atendentes" in tables
        and "assigned_atendente_id" in protocol_columns
        and "email" in _columns("atendentes")
    ):
        bind.execute(text("""
            UPDATE protocolos
            SET responsavel_user_id = (
                    SELECT usuarios.id
                    FROM atendentes
                    JOIN usuarios ON lower(usuarios.email) = lower(atendentes.email)
                    WHERE atendentes.id = protocolos.assigned_atendente_id
                    LIMIT 1
                ),
                responsavel_nome = (
                    SELECT usuarios.nome
                    FROM atendentes
                    JOIN usuarios ON lower(usuarios.email) = lower(atendentes.email)
                    WHERE atendentes.id = protocolos.assigned_atendente_id
                    LIMIT 1
                )
            WHERE protocolos.assigned_atendente_id IS NOT NULL
              AND protocolos.responsavel_user_id IS NULL
        """))

    indexes = {
        index["name"] for index in inspect(bind).get_indexes("protocolos")
    }
    if "ix_protocolos_responsavel_user_id" not in indexes:
        op.create_index(
            "ix_protocolos_responsavel_user_id",
            "protocolos",
            ["responsavel_user_id"],
        )


def downgrade() -> None:
    raise RuntimeError(
        "A migração de responsáveis para usuários não é reversível sem perder dados."
    )
