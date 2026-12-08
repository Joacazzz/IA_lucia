"""Add tenant isolation key, long-term contextual memory, and session snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0007_contextual_memory"
down_revision = "0006_workflow_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()

    user_columns = {c["name"] for c in inspect(bind).get_columns("usuarios")}
    if "tenant_key" not in user_columns:
        with op.batch_alter_table("usuarios") as batch:
            batch.add_column(
                sa.Column(
                    "tenant_key",
                    sa.String(60),
                    nullable=False,
                    server_default="default",
                )
            )
    user_indexes = {idx["name"] for idx in inspect(bind).get_indexes("usuarios")}
    if "ix_usuarios_tenant_key" not in user_indexes:
        op.create_index("ix_usuarios_tenant_key", "usuarios", ["tenant_key"])

    proto_columns = {c["name"] for c in inspect(bind).get_columns("protocolos")}
    if "tenant_key" not in proto_columns:
        with op.batch_alter_table("protocolos") as batch:
            batch.add_column(
                sa.Column(
                    "tenant_key",
                    sa.String(60),
                    nullable=False,
                    server_default="default",
                )
            )
    proto_indexes = {idx["name"] for idx in inspect(bind).get_indexes("protocolos")}
    if "ix_protocolos_tenant_key" not in proto_indexes:
        op.create_index("ix_protocolos_tenant_key", "protocolos", ["tenant_key"])

    tables = set(inspect(bind).get_table_names())
    if "memorias_longo_prazo" not in tables:
        op.create_table(
            "memorias_longo_prazo",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_key", sa.String(60), nullable=False, server_default="default"),
            sa.Column(
                "owner_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("departamento_chave", sa.String(40), nullable=True),
            sa.Column("scope_type", sa.String(30), nullable=False),
            sa.Column("scope_id", sa.String(80), nullable=False),
            sa.Column(
                "protocol_id",
                sa.Integer(),
                sa.ForeignKey("protocolos.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("categoria", sa.String(40), nullable=False, server_default="fato"),
            sa.Column("titulo", sa.String(200), nullable=False),
            sa.Column("conteudo", sa.Text(), nullable=False),
            sa.Column("metadata", sa.JSON(), nullable=False),
            sa.Column("embedding", sa.JSON(), nullable=False),
            sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("criado_em", sa.DateTime(), nullable=False),
            sa.Column("atualizado_em", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_memorias_longo_prazo_tenant_key", "memorias_longo_prazo", ["tenant_key"])
        op.create_index("ix_memorias_longo_prazo_owner_user_id", "memorias_longo_prazo", ["owner_user_id"])
        op.create_index("ix_memorias_longo_prazo_departamento_chave", "memorias_longo_prazo", ["departamento_chave"])
        op.create_index("ix_memorias_longo_prazo_scope_type", "memorias_longo_prazo", ["scope_type"])
        op.create_index("ix_memorias_longo_prazo_scope_id", "memorias_longo_prazo", ["scope_id"])
        op.create_index("ix_memorias_longo_prazo_protocol_id", "memorias_longo_prazo", ["protocol_id"])
        op.create_index("ix_memorias_longo_prazo_categoria", "memorias_longo_prazo", ["categoria"])
        op.create_index("ix_memorias_longo_prazo_ativo", "memorias_longo_prazo", ["ativo"])
        op.create_index("ix_memorias_longo_prazo_criado_em", "memorias_longo_prazo", ["criado_em"])
        op.create_index(
            "ix_memorias_tenant_scope",
            "memorias_longo_prazo",
            ["tenant_key", "scope_type", "scope_id"],
        )
        op.create_index(
            "ix_memorias_tenant_depto",
            "memorias_longo_prazo",
            ["tenant_key", "departamento_chave"],
        )
        op.create_index(
            "ix_memorias_tenant_owner",
            "memorias_longo_prazo",
            ["tenant_key", "owner_user_id"],
        )

    if "sessoes_snapshots" not in tables:
        op.create_table(
            "sessoes_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_key", sa.String(60), nullable=False, server_default="default"),
            sa.Column(
                "owner_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("departamento_chave", sa.String(40), nullable=True),
            sa.Column("scope_type", sa.String(30), nullable=False),
            sa.Column("scope_id", sa.String(80), nullable=False),
            sa.Column(
                "protocol_id",
                sa.Integer(),
                sa.ForeignKey("protocolos.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("protocolo_numero", sa.String(40), nullable=True),
            sa.Column("gatilho", sa.String(40), nullable=False, server_default="manual"),
            sa.Column("estado_workflow", sa.String(40), nullable=True),
            sa.Column("resumo", sa.Text(), nullable=False),
            sa.Column("decisoes", sa.JSON(), nullable=False),
            sa.Column("pendencias", sa.JSON(), nullable=False),
            sa.Column("proximos_passos", sa.JSON(), nullable=False),
            sa.Column("total_eventos", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("criado_em", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_sessoes_snapshots_tenant_key", "sessoes_snapshots", ["tenant_key"])
        op.create_index("ix_sessoes_snapshots_owner_user_id", "sessoes_snapshots", ["owner_user_id"])
        op.create_index("ix_sessoes_snapshots_departamento_chave", "sessoes_snapshots", ["departamento_chave"])
        op.create_index("ix_sessoes_snapshots_scope_type", "sessoes_snapshots", ["scope_type"])
        op.create_index("ix_sessoes_snapshots_scope_id", "sessoes_snapshots", ["scope_id"])
        op.create_index("ix_sessoes_snapshots_protocol_id", "sessoes_snapshots", ["protocol_id"])
        op.create_index("ix_sessoes_snapshots_protocolo_numero", "sessoes_snapshots", ["protocolo_numero"])
        op.create_index("ix_sessoes_snapshots_gatilho", "sessoes_snapshots", ["gatilho"])
        op.create_index("ix_sessoes_snapshots_criado_em", "sessoes_snapshots", ["criado_em"])
        op.create_index(
            "ix_snapshots_tenant_scope",
            "sessoes_snapshots",
            ["tenant_key", "scope_type", "scope_id"],
        )
        op.create_index(
            "ix_snapshots_tenant_criado",
            "sessoes_snapshots",
            ["tenant_key", "criado_em"],
        )


def downgrade() -> None:
    op.drop_table("sessoes_snapshots")
    op.drop_table("memorias_longo_prazo")
    op.drop_index("ix_protocolos_tenant_key", table_name="protocolos")
    with op.batch_alter_table("protocolos") as batch:
        batch.drop_column("tenant_key")
    op.drop_index("ix_usuarios_tenant_key", table_name="usuarios")
    with op.batch_alter_table("usuarios") as batch:
        batch.drop_column("tenant_key")
