"""Add persisted user notifications (notificacoes) and sector protocol templates (protocolo_modelos)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0016_notifications_and_templates"
down_revision = "0015_business_sla_holidays"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    tables = set(insp.get_table_names())

    if "protocolo_modelos" not in tables:
        op.create_table(
            "protocolo_modelos",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_key", sa.String(60), nullable=False, server_default="default"),
            sa.Column(
                "departamento_chave",
                sa.String(40),
                sa.ForeignKey("departamentos.chave", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("nome", sa.String(160), nullable=False),
            sa.Column("descricao", sa.Text(), nullable=True),
            sa.Column("prioridade", sa.String(20), nullable=False, server_default="normal"),
            sa.Column("sla_horas", sa.Integer(), nullable=True),
            sa.Column("campos", sa.JSON(), nullable=False),
            sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("criado_em", sa.DateTime(), nullable=False),
            sa.Column("atualizado_em", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "tenant_key",
                "departamento_chave",
                "nome",
                name="uq_modelo_tenant_depto_nome",
            ),
        )
        op.create_index("ix_protocolo_modelos_tenant_key", "protocolo_modelos", ["tenant_key"])
        op.create_index("ix_protocolo_modelos_departamento_chave", "protocolo_modelos", ["departamento_chave"])
        op.create_index("ix_protocolo_modelos_ativo", "protocolo_modelos", ["ativo"])
        op.create_index(
            "ix_modelo_tenant_depto_ativo",
            "protocolo_modelos",
            ["tenant_key", "departamento_chave", "ativo"],
        )

    if "notificacoes" not in tables:
        op.create_table(
            "notificacoes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_key", sa.String(60), nullable=False, server_default="default"),
            sa.Column(
                "recipient_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("tipo", sa.String(40), nullable=False),
            sa.Column("severidade", sa.String(20), nullable=False, server_default="info"),
            sa.Column("titulo", sa.String(160), nullable=False),
            sa.Column("mensagem", sa.Text(), nullable=False),
            sa.Column("protocolo_numero", sa.String(40), nullable=True),
            sa.Column("departamento_chave", sa.String(40), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("read_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_notificacoes_tenant_key", "notificacoes", ["tenant_key"])
        op.create_index("ix_notificacoes_recipient_user_id", "notificacoes", ["recipient_user_id"])
        op.create_index("ix_notificacoes_tipo", "notificacoes", ["tipo"])
        op.create_index("ix_notificacoes_protocolo_numero", "notificacoes", ["protocolo_numero"])
        op.create_index("ix_notificacoes_created_at", "notificacoes", ["created_at"])
        op.create_index("ix_notificacoes_read_at", "notificacoes", ["read_at"])
        op.create_index(
            "ix_notificacoes_user_read_created",
            "notificacoes",
            ["recipient_user_id", "read_at", "created_at"],
        )
        op.create_index(
            "ix_notificacoes_tenant_user_tipo",
            "notificacoes",
            ["tenant_key", "recipient_user_id", "tipo"],
        )

    proto_cols = {col["name"] for col in insp.get_columns("protocolos")}
    if "prioridade" not in proto_cols:
        op.add_column(
            "protocolos",
            sa.Column("prioridade", sa.String(20), nullable=False, server_default="normal"),
        )
    if "modelo_id" not in proto_cols:
        op.add_column("protocolos", sa.Column("modelo_id", sa.Integer(), nullable=True))
        op.create_index("ix_protocolos_modelo_id", "protocolos", ["modelo_id"])
    if "modelo_nome" not in proto_cols:
        op.add_column("protocolos", sa.Column("modelo_nome", sa.String(160), nullable=True))
    if "dados_formulario" not in proto_cols:
        op.add_column("protocolos", sa.Column("dados_formulario", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("protocolos", "dados_formulario")
    op.drop_column("protocolos", "modelo_nome")
    op.drop_index("ix_protocolos_modelo_id", table_name="protocolos")
    op.drop_column("protocolos", "modelo_id")
    op.drop_column("protocolos", "prioridade")
    op.drop_table("notificacoes")
    op.drop_table("protocolo_modelos")
