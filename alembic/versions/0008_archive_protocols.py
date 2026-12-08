"""Add arquivado and arquivado_em fields to protocolos."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0008_archive_protocols"
down_revision = "0007_contextual_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {c["name"] for c in inspect(bind).get_columns("protocolos")}
    with op.batch_alter_table("protocolos") as batch:
        if "arquivado" not in columns:
            batch.add_column(
                sa.Column(
                    "arquivado",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "arquivado_em" not in columns:
            batch.add_column(sa.Column("arquivado_em", sa.DateTime(), nullable=True))

    indexes = {idx["name"] for idx in inspect(bind).get_indexes("protocolos")}
    if "ix_protocolos_arquivado" not in indexes:
        op.create_index("ix_protocolos_arquivado", "protocolos", ["arquivado"])


def downgrade() -> None:
    op.drop_index("ix_protocolos_arquivado", table_name="protocolos")
    with op.batch_alter_table("protocolos") as batch:
        batch.drop_column("arquivado_em")
        batch.drop_column("arquivado")
