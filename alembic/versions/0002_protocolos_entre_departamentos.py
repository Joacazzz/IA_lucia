"""Add source department and opener to internal requests."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0002_cross_department"
down_revision = "0001_schema_baseline"
branch_labels = None
depends_on = None


def _column_names():
    return {column["name"] for column in inspect(op.get_bind()).get_columns("protocolos")}


def _index_names():
    return {index["name"] for index in inspect(op.get_bind()).get_indexes("protocolos")}


def upgrade() -> None:
    bind = op.get_bind()
    columns = _column_names()
    foreign_keys = inspect(bind).get_foreign_keys("protocolos")
    creator_foreign_key_exists = any(
        constraint.get("constrained_columns") == ["criado_por_user_id"]
        and constraint.get("referred_table") == "usuarios"
        for constraint in foreign_keys
    )

    with op.batch_alter_table("protocolos") as batch:
        if "departamento_origem_chave" not in columns:
            batch.add_column(
                sa.Column("departamento_origem_chave", sa.String(40), nullable=True)
            )
        if "criado_por_user_id" not in columns:
            batch.add_column(
                sa.Column("criado_por_user_id", sa.Integer(), nullable=True)
            )
        if "criado_por_nome" not in columns:
            batch.add_column(
                sa.Column("criado_por_nome", sa.String(200), nullable=True)
            )
        if (
            not creator_foreign_key_exists
        ):
            batch.create_foreign_key(
                "fk_protocolos_criado_por_user_id_usuarios",
                "usuarios",
                ["criado_por_user_id"],
                ["id"],
                ondelete="SET NULL",
            )
        for legacy_column in ("nome_solicitante", "contato"):
            if legacy_column in columns:
                batch.alter_column(
                    legacy_column,
                    existing_type=sa.String(),
                    nullable=True,
                )

    bind.execute(text(
        "UPDATE protocolos "
        "SET departamento_origem_chave = departamento_chave "
        "WHERE departamento_origem_chave IS NULL"
    ))
    bind.execute(text("""
        UPDATE protocolos
        SET criado_por_user_id = (
                SELECT historico.actor_id
                FROM protocolo_historico AS historico
                JOIN usuarios ON usuarios.id = historico.actor_id
                WHERE historico.protocol_id = protocolos.id
                  AND historico.event = 'created'
                ORDER BY historico.created_at, historico.id
                LIMIT 1
            ),
            criado_por_nome = (
                SELECT historico.actor_nome
                FROM protocolo_historico AS historico
                WHERE historico.protocol_id = protocolos.id
                  AND historico.event = 'created'
                ORDER BY historico.created_at, historico.id
                LIMIT 1
            )
        WHERE criado_por_user_id IS NULL AND criado_por_nome IS NULL
    """))

    if "departamento_origem_chave" in _column_names():
        with op.batch_alter_table("protocolos") as batch:
            batch.alter_column(
                "departamento_origem_chave",
                existing_type=sa.String(length=40),
                nullable=False,
            )

    if bind.dialect.name == "postgresql":
        bind.execute(text("DROP INDEX IF EXISTS ix_protocolos_nome_trgm"))

    indexes = _index_names()
    if "ix_protocolos_departamento_origem" not in indexes:
        op.create_index(
            "ix_protocolos_departamento_origem",
            "protocolos",
            ["departamento_origem_chave"],
        )
    if "ix_protocolos_criado_por_user_id" not in indexes:
        op.create_index(
            "ix_protocolos_criado_por_user_id",
            "protocolos",
            ["criado_por_user_id"],
        )
    if "ix_protocolos_descricao_trgm" not in indexes:
        op.create_index(
            "ix_protocolos_descricao_trgm",
            "protocolos",
            ["descricao"],
            postgresql_using="gin",
            postgresql_ops={"descricao": "gin_trgm_ops"},
        )
    if "ix_protocolos_numero_trgm" not in indexes:
        op.create_index(
            "ix_protocolos_numero_trgm",
            "protocolos",
            ["numero"],
            postgresql_using="gin",
            postgresql_ops={"numero": "gin_trgm_ops"},
        )


def downgrade() -> None:
    raise RuntimeError(
        "Migração de protocolos entre departamentos não é reversível sem perder dados."
    )
