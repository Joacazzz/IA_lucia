"""Add deterministic workflow state machine, SLA escalation tracking, and approvals."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0006_workflow_approvals"
down_revision = "0005_user_registration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    protocol_columns = {
        column["name"]
        for column in inspect(bind).get_columns("protocolos")
    }
    with op.batch_alter_table("protocolos") as batch:
        if "workflow_state" not in protocol_columns:
            batch.add_column(
                sa.Column(
                    "workflow_state",
                    sa.String(40),
                    nullable=False,
                    server_default="ABERTO",
                )
            )
        if "critico" not in protocol_columns:
            batch.add_column(
                sa.Column(
                    "critico",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "bloqueio_motivo" not in protocol_columns:
            batch.add_column(sa.Column("bloqueio_motivo", sa.Text(), nullable=True))
        if "sla_warning_sent_at" not in protocol_columns:
            batch.add_column(sa.Column("sla_warning_sent_at", sa.DateTime(), nullable=True))
        if "sla_breached_sent_at" not in protocol_columns:
            batch.add_column(sa.Column("sla_breached_sent_at", sa.DateTime(), nullable=True))
        if "escalonado_em" not in protocol_columns:
            batch.add_column(sa.Column("escalonado_em", sa.DateTime(), nullable=True))
        if "stalled_alert_sent_at" not in protocol_columns:
            batch.add_column(sa.Column("stalled_alert_sent_at", sa.DateTime(), nullable=True))

    bind.execute(text("""
        UPDATE protocolos
        SET workflow_state = CASE
            WHEN status IN ('Resolvido', 'Cancelado') THEN 'CONCLUIDO'
            WHEN status = 'Em andamento' THEN 'EM_EXECUCAO'
            ELSE 'ABERTO'
        END
        WHERE workflow_state IS NULL OR workflow_state = 'ABERTO'
    """))

    protocol_indexes = {
        index["name"] for index in inspect(bind).get_indexes("protocolos")
    }
    if "ix_protocolos_workflow_state" not in protocol_indexes:
        op.create_index("ix_protocolos_workflow_state", "protocolos", ["workflow_state"])
    if "ix_protocolos_critico" not in protocol_indexes:
        op.create_index("ix_protocolos_critico", "protocolos", ["critico"])

    history_columns = {
        column["name"]
        for column in inspect(bind).get_columns("protocolo_historico")
    }
    with op.batch_alter_table("protocolo_historico") as batch:
        if "trigger_type" not in history_columns:
            batch.add_column(
                sa.Column(
                    "trigger_type",
                    sa.String(40),
                    nullable=False,
                    server_default="user",
                )
            )
        if "trigger_source" not in history_columns:
            batch.add_column(sa.Column("trigger_source", sa.String(120), nullable=True))
        if "from_state" not in history_columns:
            batch.add_column(sa.Column("from_state", sa.String(40), nullable=True))
        if "to_state" not in history_columns:
            batch.add_column(sa.Column("to_state", sa.String(40), nullable=True))

    if "aprovacoes" not in inspect(bind).get_table_names():
        op.create_table(
            "aprovacoes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("acao", sa.String(60), nullable=False),
            sa.Column("status", sa.String(30), nullable=False, server_default="PENDENTE"),
            sa.Column(
                "protocol_id",
                sa.Integer(),
                sa.ForeignKey("protocolos.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("protocolo_numero", sa.String(40), nullable=True),
            sa.Column("departamento_chave", sa.String(40), nullable=True),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("motivo", sa.Text(), nullable=True),
            sa.Column("solicitante_tipo", sa.String(40), nullable=False, server_default="user"),
            sa.Column(
                "solicitante_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("solicitante_nome", sa.String(200), nullable=False),
            sa.Column(
                "aprovador_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("aprovador_nome", sa.String(200), nullable=True),
            sa.Column("decisao_comentario", sa.Text(), nullable=True),
            sa.Column("criado_em", sa.DateTime(), nullable=False),
            sa.Column("decidido_em", sa.DateTime(), nullable=True),
            sa.Column("executado_em", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_aprovacoes_acao", "aprovacoes", ["acao"])
        op.create_index("ix_aprovacoes_status", "aprovacoes", ["status"])
        op.create_index("ix_aprovacoes_protocol_id", "aprovacoes", ["protocol_id"])
        op.create_index("ix_aprovacoes_protocolo_numero", "aprovacoes", ["protocolo_numero"])
        op.create_index("ix_aprovacoes_departamento_chave", "aprovacoes", ["departamento_chave"])
        op.create_index("ix_aprovacoes_criado_em", "aprovacoes", ["criado_em"])
        op.create_index("ix_aprovacoes_status_criado", "aprovacoes", ["status", "criado_em"])


def downgrade() -> None:
    op.drop_index("ix_aprovacoes_status_criado", table_name="aprovacoes")
    op.drop_index("ix_aprovacoes_criado_em", table_name="aprovacoes")
    op.drop_index("ix_aprovacoes_departamento_chave", table_name="aprovacoes")
    op.drop_index("ix_aprovacoes_protocolo_numero", table_name="aprovacoes")
    op.drop_index("ix_aprovacoes_protocol_id", table_name="aprovacoes")
    op.drop_index("ix_aprovacoes_status", table_name="aprovacoes")
    op.drop_index("ix_aprovacoes_acao", table_name="aprovacoes")
    op.drop_table("aprovacoes")

    with op.batch_alter_table("protocolo_historico") as batch:
        batch.drop_column("to_state")
        batch.drop_column("from_state")
        batch.drop_column("trigger_source")
        batch.drop_column("trigger_type")

    op.drop_index("ix_protocolos_critico", table_name="protocolos")
    op.drop_index("ix_protocolos_workflow_state", table_name="protocolos")
    with op.batch_alter_table("protocolos") as batch:
        batch.drop_column("stalled_alert_sent_at")
        batch.drop_column("escalonado_em")
        batch.drop_column("sla_breached_sent_at")
        batch.drop_column("sla_warning_sent_at")
        batch.drop_column("bloqueio_motivo")
        batch.drop_column("critico")
        batch.drop_column("workflow_state")
