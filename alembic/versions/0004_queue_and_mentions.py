"""Add optional second department and per-user mention notifications."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0004_queue_mentions"
down_revision = "0003_user_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    protocol_columns = {
        column["name"]
        for column in inspect(bind).get_columns("protocolos")
    }
    with op.batch_alter_table("protocolos") as batch:
        if "departamento_proximo_chave" not in protocol_columns:
            batch.add_column(
                sa.Column("departamento_proximo_chave", sa.String(40), nullable=True)
            )
        if "departamento_anterior_chave" not in protocol_columns:
            batch.add_column(
                sa.Column("departamento_anterior_chave", sa.String(40), nullable=True)
            )

    indexes = {
        index["name"] for index in inspect(bind).get_indexes("protocolos")
    }
    if "ix_protocolos_departamento_proximo" not in indexes:
        op.create_index(
            "ix_protocolos_departamento_proximo",
            "protocolos",
            ["departamento_proximo_chave"],
        )
    if "ix_protocolos_departamento_anterior" not in indexes:
        op.create_index(
            "ix_protocolos_departamento_anterior",
            "protocolos",
            ["departamento_anterior_chave"],
        )

    if "notificacoes_mencoes" not in inspect(bind).get_table_names():
        op.create_table(
            "notificacoes_mencoes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "recipient_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "history_id",
                sa.Integer(),
                sa.ForeignKey("protocolo_historico.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("read_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "history_id",
                "recipient_user_id",
                name="uq_mencoes_historico_usuario",
            ),
        )
        op.create_index(
            "ix_notificacoes_mencoes_recipient_user_id",
            "notificacoes_mencoes",
            ["recipient_user_id"],
        )
        op.create_index(
            "ix_mencoes_usuario_lida_criada",
            "notificacoes_mencoes",
            ["recipient_user_id", "read_at", "created_at"],
        )


def downgrade() -> None:
    op.drop_index(
        "ix_mencoes_usuario_lida_criada",
        table_name="notificacoes_mencoes",
    )
    op.drop_index(
        "ix_notificacoes_mencoes_recipient_user_id",
        table_name="notificacoes_mencoes",
    )
    op.drop_table("notificacoes_mencoes")
    op.drop_index(
        "ix_protocolos_departamento_anterior",
        table_name="protocolos",
    )
    op.drop_index(
        "ix_protocolos_departamento_proximo",
        table_name="protocolos",
    )
    with op.batch_alter_table("protocolos") as batch:
        batch.drop_column("departamento_anterior_chave")
        batch.drop_column("departamento_proximo_chave")
