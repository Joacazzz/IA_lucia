"""Add pendente_aprovacao flag to usuarios for moderated self-registration."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0014_pending_registration"
down_revision = "0013_chat_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {col["name"] for col in inspect(bind).get_columns("usuarios")}
    if "pendente_aprovacao" not in cols:
        op.add_column(
            "usuarios",
            sa.Column(
                "pendente_aprovacao",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )
        op.create_index(
            "ix_usuarios_pendente_aprovacao",
            "usuarios",
            ["pendente_aprovacao"],
        )


def downgrade() -> None:
    op.drop_index("ix_usuarios_pendente_aprovacao", table_name="usuarios")
    op.drop_column("usuarios", "pendente_aprovacao")
