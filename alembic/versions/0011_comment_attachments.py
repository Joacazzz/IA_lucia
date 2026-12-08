"""Add protocolo_anexos table for PDF and image attachments on protocol comments."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0011_comment_attachments"
down_revision = "0010_user_profile_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "protocolo_anexos" not in inspect(bind).get_table_names():
        op.create_table(
            "protocolo_anexos",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "protocol_id",
                sa.Integer(),
                sa.ForeignKey("protocolos.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "history_id",
                sa.Integer(),
                sa.ForeignKey("protocolo_historico.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("nome_arquivo", sa.String(255), nullable=False),
            sa.Column("content_type", sa.String(100), nullable=False),
            sa.Column("tamanho_bytes", sa.Integer(), nullable=False),
            sa.Column("conteudo", sa.LargeBinary(), nullable=False),
            sa.Column(
                "criado_por_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("criado_em", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_protocolo_anexos_protocol_id", "protocolo_anexos", ["protocol_id"])
        op.create_index("ix_protocolo_anexos_history_id", "protocolo_anexos", ["history_id"])
        op.create_index("ix_protocolo_anexos_criado_em", "protocolo_anexos", ["criado_em"])
        op.create_index(
            "ix_anexos_protocolo_historico",
            "protocolo_anexos",
            ["protocol_id", "history_id"],
        )


def downgrade() -> None:
    op.drop_index("ix_anexos_protocolo_historico", table_name="protocolo_anexos")
    op.drop_index("ix_protocolo_anexos_criado_em", table_name="protocolo_anexos")
    op.drop_index("ix_protocolo_anexos_history_id", table_name="protocolo_anexos")
    op.drop_index("ix_protocolo_anexos_protocol_id", table_name="protocolo_anexos")
    op.drop_table("protocolo_anexos")
