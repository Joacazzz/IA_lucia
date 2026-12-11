"""Add sla_paused_at and sla_paused_seconds columns to protocolos for automatic SLA pause."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0018_sla_pause"
down_revision = "0017_password_reset_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {col["name"] for col in inspect(bind).get_columns("protocolos")}
    if "sla_paused_at" not in cols:
        op.add_column("protocolos", sa.Column("sla_paused_at", sa.DateTime(), nullable=True))
        op.create_index("ix_protocolos_sla_paused_at", "protocolos", ["sla_paused_at"])
    if "sla_paused_seconds" not in cols:
        op.add_column(
            "protocolos",
            sa.Column("sla_paused_seconds", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    op.drop_column("protocolos", "sla_paused_seconds")
    op.drop_index("ix_protocolos_sla_paused_at", table_name="protocolos")
    op.drop_column("protocolos", "sla_paused_at")
