"""Add feriados table for business-hours SLA calculation."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0015_business_sla_holidays"
down_revision = "0014_pending_registration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "feriados" not in inspect(bind).get_table_names():
        op.create_table(
            "feriados",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_key", sa.String(60), nullable=False, server_default="default"),
            sa.Column("data", sa.Date(), nullable=False),
            sa.Column("nome", sa.String(160), nullable=False),
            sa.Column("tipo", sa.String(30), nullable=False, server_default="municipal"),
            sa.Column("recorrente", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("criado_em", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("tenant_key", "data", "nome", name="uq_feriados_tenant_data_nome"),
        )
        op.create_index("ix_feriados_tenant_key", "feriados", ["tenant_key"])
        op.create_index("ix_feriados_data", "feriados", ["data"])
        op.create_index("ix_feriados_ativo", "feriados", ["ativo"])
        op.create_index("ix_feriados_tenant_ativo_data", "feriados", ["tenant_key", "ativo", "data"])


def downgrade() -> None:
    op.drop_index("ix_feriados_tenant_ativo_data", table_name="feriados")
    op.drop_index("ix_feriados_ativo", table_name="feriados")
    op.drop_index("ix_feriados_data", table_name="feriados")
    op.drop_index("ix_feriados_tenant_key", table_name="feriados")
    op.drop_table("feriados")
