"""Add direct_message_attachments table for file attachments in internal chat."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0013_chat_attachments"
down_revision = "0012_direct_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "direct_message_attachments" not in inspect(bind).get_table_names():
        op.create_table(
            "direct_message_attachments",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "message_id",
                sa.Integer(),
                sa.ForeignKey("direct_messages.id", ondelete="CASCADE"),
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
        op.create_index(
            "ix_direct_message_attachments_conversation_id",
            "direct_message_attachments",
            ["conversation_id"],
        )
        op.create_index(
            "ix_direct_message_attachments_message_id",
            "direct_message_attachments",
            ["message_id"],
        )
        op.create_index(
            "ix_direct_message_attachments_criado_em",
            "direct_message_attachments",
            ["criado_em"],
        )
        op.create_index(
            "ix_dm_anexos_conv_msg",
            "direct_message_attachments",
            ["conversation_id", "message_id"],
        )


def downgrade() -> None:
    op.drop_index("ix_dm_anexos_conv_msg", table_name="direct_message_attachments")
    op.drop_index("ix_direct_message_attachments_criado_em", table_name="direct_message_attachments")
    op.drop_index("ix_direct_message_attachments_message_id", table_name="direct_message_attachments")
    op.drop_index("ix_direct_message_attachments_conversation_id", table_name="direct_message_attachments")
    op.drop_table("direct_message_attachments")
