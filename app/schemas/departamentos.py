import datetime as dt
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from .common import HolidayType, ORM, UtcDateTime, _normalize_email, _strip_optional


class DepartamentoOut(ORM):
    id: int
    chave: str
    nome: str
    icone: Optional[str] = None
    ramal: Optional[str] = None
    email: Optional[str] = None
    horario: Optional[str] = None
    descricao: Optional[str] = None
    sla_horas: Optional[int] = None
    auto_atribuicao: bool = False
    ativo: bool


class DepartamentoCreate(BaseModel):
    chave: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    nome: str = Field(min_length=2, max_length=200)
    icone: Optional[str] = Field(default="🏢", max_length=40)
    ramal: Optional[str] = Field(default=None, max_length=40)
    email: Optional[EmailStr] = None
    horario: Optional[str] = Field(default=None, max_length=200)
    descricao: Optional[str] = Field(default=None, max_length=1000)
    sla_horas: Optional[int] = Field(default=None, ge=1, le=8760)
    auto_atribuicao: bool = False

    @field_validator("nome", mode="before")
    @classmethod
    def strip_department_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("icone", "ramal", "horario", "descricao", mode="before")
    @classmethod
    def clean_create_text(cls, value):
        return _strip_optional(value)

    @field_validator("email", mode="before")
    @classmethod
    def clean_create_email(cls, value):
        cleaned = _strip_optional(value)
        return _normalize_email(cleaned) if cleaned is not None else None


class DepartamentoUpdate(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=2, max_length=200)
    icone: Optional[str] = Field(default=None, max_length=40)
    sla_horas: Optional[int] = Field(default=None, ge=1, le=8760)
    auto_atribuicao: Optional[bool] = None
    ramal: Optional[str] = Field(default=None, max_length=40)
    email: Optional[EmailStr] = None
    horario: Optional[str] = Field(default=None, max_length=200)
    descricao: Optional[str] = Field(default=None, max_length=1000)
    ativo: Optional[bool] = None
    solicitar_aprovacao: bool = False
    motivo: Optional[str] = Field(default=None, max_length=500)

    @field_validator("nome", mode="before")
    @classmethod
    def strip_update_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("icone", "ramal", "horario", "descricao", mode="before")
    @classmethod
    def clean_department_text(cls, value):
        return _strip_optional(value)

    @field_validator("email", mode="before")
    @classmethod
    def clean_department_email(cls, value):
        cleaned = _strip_optional(value)
        return _normalize_email(cleaned) if cleaned is not None else None


class FeriadoIn(BaseModel):
    data: dt.date
    nome: str = Field(min_length=2, max_length=160)
    tipo: HolidayType = "municipal"
    recorrente: bool = False

    @field_validator("nome", mode="before")
    @classmethod
    def strip_holiday_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class FeriadoOut(ORM):
    id: int
    data: dt.date
    nome: str
    tipo: HolidayType
    recorrente: bool
    ativo: bool
    criado_em: UtcDateTime
