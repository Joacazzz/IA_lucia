"""Add global memory approval columns for 4-tier RBAC governance."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0009_rbac_global_memory"
down_revision = "0008_archive_protocols"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {c["name"] for c in inspect(bind).get_columns("memorias_longo_prazo")}
    with op.batch_alter_table("memorias_longo_prazo") as batch:
        if "aprovada" not in columns:
            batch.add_column(
                sa.Column(
                    "aprovada",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "aprovada_por_user_id" not in columns:
            batch.add_column(
                sa.Column("aprovada_por_user_id", sa.Integer(), nullable=True)
            )
        if "aprovada_por_role" not in columns:
            batch.add_column(
                sa.Column("aprovada_por_role", sa.String(40), nullable=True)
            )
        if "aprovada_em" not in columns:
            batch.add_column(
                sa.Column("aprovada_em", sa.DateTime(), nullable=True)
            )

    indexes = {idx["name"] for idx in inspect(bind).get_indexes("memorias_longo_prazo")}
    if "ix_memorias_longo_prazo_aprovada" not in indexes:
        op.create_index("ix_memorias_longo_prazo_aprovada", "memorias_longo_prazo", ["aprovada"])


def downgrade() -> None:
    op.drop_index("ix_memorias_longo_prazo_aprovada", table_name="memorias_longo_prazo")
    with op.batch_alter_table("memorias_longo_prazo") as batch:
        batch.drop_column("aprovada_em")
        batch.drop_column("aprovada_por_role")
        batch.drop_column("aprovada_por_user_id")
        batch.drop_column("aprovada")
