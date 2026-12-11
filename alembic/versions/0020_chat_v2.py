"""Add replies, edits, soft-deletes, and emoji reactions to internal direct chat."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0020_chat_v2"
down_revision = "0019_auto_assign_and_csat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    dm_cols = {col["name"] for col in insp.get_columns("direct_messages")}
    if "reply_to_message_id" not in dm_cols:
        op.add_column(
            "direct_messages",
            sa.Column("reply_to_message_id", sa.Integer(), nullable=True),
        )
        op.create_index(
            "ix_direct_messages_reply_to_message_id",
            "direct_messages",
            ["reply_to_message_id"],
        )
    if "edited_at" not in dm_cols:
        op.add_column("direct_messages", sa.Column("edited_at", sa.DateTime(), nullable=True))
    if "deleted_at" not in dm_cols:
        op.add_column("direct_messages", sa.Column("deleted_at", sa.DateTime(), nullable=True))
        op.create_index("ix_direct_messages_deleted_at", "direct_messages", ["deleted_at"])

    tables = set(insp.get_table_names())
    if "direct_message_reactions" not in tables:
        op.create_table(
            "direct_message_reactions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "message_id",
                sa.Integer(),
                sa.ForeignKey("direct_messages.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("emoji", sa.String(16), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "message_id",
                "user_id",
                "emoji",
                name="uq_dm_reaction_msg_user_emoji",
            ),
        )
        op.create_index(
            "ix_direct_message_reactions_message_id",
            "direct_message_reactions",
            ["message_id"],
        )
        op.create_index(
            "ix_direct_message_reactions_user_id",
            "direct_message_reactions",
            ["user_id"],
        )
        op.create_index(
            "ix_dm_reactions_message_emoji",
            "direct_message_reactions",
            ["message_id", "emoji"],
        )


def downgrade() -> None:
    op.drop_table("direct_message_reactions")
    with op.batch_alter_table("direct_messages") as batch_op:
        batch_op.drop_index("ix_direct_messages_deleted_at")
        batch_op.drop_index("ix_direct_messages_reply_to_message_id")
        batch_op.drop_column("deleted_at")
        batch_op.drop_column("edited_at")
        batch_op.drop_column("reply_to_message_id")
