"""Add auto_atribuicao to departamentos and CSAT rating columns to protocolos."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0019_auto_assign_and_csat"
down_revision = "0018_sla_pause"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    dept_cols = {col["name"] for col in insp.get_columns("departamentos")}
    if "auto_atribuicao" not in dept_cols:
        op.add_column(
            "departamentos",
            sa.Column("auto_atribuicao", sa.Boolean(), nullable=False, server_default=sa.false()),
        )

    proto_cols = {col["name"] for col in insp.get_columns("protocolos")}
    if "csat_nota" not in proto_cols:
        op.add_column("protocolos", sa.Column("csat_nota", sa.Integer(), nullable=True))
        op.create_index("ix_protocolos_csat_nota", "protocolos", ["csat_nota"])
    if "csat_comentario" not in proto_cols:
        op.add_column("protocolos", sa.Column("csat_comentario", sa.Text(), nullable=True))
    if "csat_avaliado_em" not in proto_cols:
        op.add_column("protocolos", sa.Column("csat_avaliado_em", sa.DateTime(), nullable=True))
        op.create_index("ix_protocolos_csat_avaliado_em", "protocolos", ["csat_avaliado_em"])
    if "csat_avaliado_por_user_id" not in proto_cols:
        op.add_column(
            "protocolos",
            sa.Column(
                "csat_avaliado_por_user_id",
                sa.Integer(),
                nullable=True,
            ),
        )


def downgrade() -> None:
    with op.batch_alter_table("protocolos") as batch_op:
        batch_op.drop_index("ix_protocolos_csat_avaliado_em")
        batch_op.drop_index("ix_protocolos_csat_nota")
        batch_op.drop_column("csat_avaliado_por_user_id")
        batch_op.drop_column("csat_avaliado_em")
        batch_op.drop_column("csat_comentario")
        batch_op.drop_column("csat_nota")
    with op.batch_alter_table("departamentos") as batch_op:
        batch_op.drop_column("auto_atribuicao")
