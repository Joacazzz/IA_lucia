"""Add password_reset_tokens table for self-service password recovery."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0017_password_reset_tokens"
down_revision = "0016_notifications_and_templates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "password_reset_tokens" not in tables:
        op.create_table(
            "password_reset_tokens",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("usuarios.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("used_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])
        op.create_index(
            "ix_password_reset_tokens_token_hash",
            "password_reset_tokens",
            ["token_hash"],
            unique=True,
        )
        op.create_index("ix_password_reset_tokens_expires_at", "password_reset_tokens", ["expires_at"])
        op.create_index("ix_password_reset_tokens_used_at", "password_reset_tokens", ["used_at"])
        op.create_index(
            "ix_password_reset_tokens_user_used_expires",
            "password_reset_tokens",
            ["user_id", "used_at", "expires_at"],
        )


def downgrade() -> None:
    op.drop_index("ix_password_reset_tokens_user_used_expires", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_used_at", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_expires_at", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_token_hash", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_user_id", table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")
