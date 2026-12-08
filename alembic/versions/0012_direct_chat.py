"""Add internal direct chat tables (chat_conversations, chat_participants, direct_messages)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0012_direct_chat"
down_revision = "0011_comment_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    if "chat_conversations" not in tables:
        op.create_table(
            "chat_conversations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_key", sa.String(60), nullable=False, server_default="default"),
            sa.Column("type", sa.String(20), nullable=False, server_default="DIRECT"),
            sa.Column("dm_key", sa.String(120), nullable=True),
            sa.Column("name", sa.String(120), nullable=True),
            sa.Column(
                "created_by_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("last_message_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_chat_conversations_tenant_key", "chat_conversations", ["tenant_key"])
        op.create_index("ix_chat_conversations_type", "chat_conversations", ["type"])
        op.create_index("ix_chat_conversations_dm_key", "chat_conversations", ["dm_key"], unique=True)
        op.create_index("ix_chat_conversations_last_message_at", "chat_conversations", ["last_message_at"])
        op.create_index(
            "ix_chat_conv_tenant_last_msg",
            "chat_conversations",
            ["tenant_key", "last_message_at"],
        )

    if "chat_participants" not in tables:
        op.create_table(
            "chat_participants",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("joined_at", sa.DateTime(), nullable=False),
            sa.Column("last_read_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "conversation_id",
                "user_id",
                name="uq_chat_participant_conv_user",
            ),
        )
        op.create_index("ix_chat_participants_conversation_id", "chat_participants", ["conversation_id"])
        op.create_index("ix_chat_participants_user_id", "chat_participants", ["user_id"])
        op.create_index(
            "ix_chat_participants_user_conv",
            "chat_participants",
            ["user_id", "conversation_id"],
        )

    if "direct_messages" not in tables:
        op.create_table(
            "direct_messages",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "sender_user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("sender_nome", sa.String(200), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("converted_protocol_numero", sa.String(40), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_direct_messages_conversation_id", "direct_messages", ["conversation_id"])
        op.create_index("ix_direct_messages_sender_user_id", "direct_messages", ["sender_user_id"])
        op.create_index("ix_direct_messages_created_at", "direct_messages", ["created_at"])
        op.create_index(
            "ix_direct_messages_conv_created_id",
            "direct_messages",
            ["conversation_id", "created_at", "id"],
        )


def downgrade() -> None:
    op.drop_table("direct_messages")
    op.drop_table("chat_participants")
    op.drop_table("chat_conversations")
