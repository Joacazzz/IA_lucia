import datetime as dt

from sqlalchemy import Boolean, Date, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...core.time import utcnow
from .base import Base


class Department(Base):
    __tablename__ = "departamentos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chave: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    nome: Mapped[str] = mapped_column(String(200))
    icone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ramal: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    horario: Mapped[str | None] = mapped_column(String(200), nullable=True)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    sla_horas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_atribuicao: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class Holiday(Base):
    __tablename__ = "feriados"
    __table_args__ = (
        UniqueConstraint("tenant_key", "data", "nome", name="uq_feriados_tenant_data_nome"),
        Index("ix_feriados_tenant_ativo_data", "tenant_key", "ativo", "data"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    data: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    tipo: Mapped[str] = mapped_column(
        String(30), default="municipal", server_default="municipal", nullable=False
    )
    recorrente: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    ativo: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False, index=True
    )
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
