from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from .common import (
    ORM,
    PresenceStatus,
    _normalize_cpf,
    _normalize_email,
    _normalize_telefone,
    _strip_optional,
    _validate_foto_perfil,
)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)


class CadastroIn(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    sobrenome: str = Field(min_length=1, max_length=120)
    email: EmailStr
    telefone: str = Field(min_length=10, max_length=25)
    cpf: str = Field(min_length=11, max_length=20)
    senha: str = Field(min_length=8, max_length=72)

    @field_validator("nome", "sobrenome", mode="before")
    @classmethod
    def strip_name_parts(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)

    @field_validator("telefone")
    @classmethod
    def validate_telefone(cls, value):
        return _normalize_telefone(value)

    @field_validator("cpf")
    @classmethod
    def validate_cpf(cls, value):
        return _normalize_cpf(value)


class WSTicketOut(BaseModel):
    ticket: str
    expires_in: int


class TrocarSenhaIn(BaseModel):
    senha_atual: str = Field(min_length=1, max_length=256)
    senha_nova: str = Field(min_length=8, max_length=72)


class ForgotPasswordIn(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    senha_nova: str = Field(min_length=8, max_length=72)

    @field_validator("token", mode="before")
    @classmethod
    def strip_token(cls, value):
        return value.strip() if isinstance(value, str) else value


class UsuarioOut(ORM):
    id: int
    nome: str
    sobrenome: Optional[str] = None
    email: str
    telefone: Optional[str] = None
    cpf: Optional[str] = None
    foto_perfil: Optional[str] = None
    status_presenca: PresenceStatus = "disponivel"
    papel: str
    papel_nome: str = ""
    tenant_key: str = "default"
    departamento_chave: Optional[str] = None
    departamento_nome: Optional[str] = None
    departamento_icone: Optional[str] = None
    ativo: bool
    pendente_aprovacao: bool = False
    permissoes: list[str] = Field(default_factory=list)


class CadastroOut(BaseModel):
    pendente_aprovacao: bool = True
    mensagem: str
    user: UsuarioOut


class UsuarioPublicoOut(ORM):
    """Projeção mínima de usuário para listas abertas (menções, responsáveis).

    Não expõe dados pessoais sensíveis (CPF, telefone) nem a matriz de permissões.
    """
    id: int
    nome: str
    email: str
    foto_perfil: Optional[str] = None
    status_presenca: PresenceStatus = "disponivel"
    papel: str
    departamento_chave: Optional[str] = None
    ativo: bool


class PerfilUpdateIn(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sobrenome: Optional[str] = Field(default=None, max_length=120)
    telefone: Optional[str] = None
    foto_perfil: Optional[str] = None
    status_presenca: Optional[PresenceStatus] = None

    @field_validator("sobrenome", "telefone", mode="before")
    @classmethod
    def clean_optional_fields(cls, value):
        return _strip_optional(value)

    @field_validator("telefone")
    @classmethod
    def validate_optional_telefone(cls, value):
        return _normalize_telefone(value) if value is not None else None

    @field_validator("foto_perfil")
    @classmethod
    def validate_foto(cls, value):
        return _validate_foto_perfil(value)


class UsuarioIn(BaseModel):
    nome: str
    sobrenome: Optional[str] = Field(default=None, max_length=120)
    email: EmailStr
    telefone: Optional[str] = None
    cpf: Optional[str] = None
    senha: str = Field(min_length=8, max_length=72)
    papel: str = Field(default="atendente", min_length=2, max_length=40)
    departamento_chave: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)

    @field_validator("sobrenome", "telefone", "cpf", mode="before")
    @classmethod
    def clean_optional_fields(cls, value):
        return _strip_optional(value)

    @field_validator("telefone")
    @classmethod
    def validate_optional_telefone(cls, value):
        return _normalize_telefone(value) if value is not None else None

    @field_validator("cpf")
    @classmethod
    def validate_optional_cpf(cls, value):
        return _normalize_cpf(value) if value is not None else None


class UsuarioUpdate(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sobrenome: Optional[str] = Field(default=None, max_length=120)
    email: Optional[EmailStr] = None
    telefone: Optional[str] = None
    cpf: Optional[str] = None
    foto_perfil: Optional[str] = None
    status_presenca: Optional[PresenceStatus] = None
    papel: Optional[str] = Field(default=None, min_length=2, max_length=40)
    departamento_chave: Optional[str] = None
    ativo: Optional[bool] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)

    @field_validator("sobrenome", "telefone", "cpf", mode="before")
    @classmethod
    def clean_optional_fields(cls, value):
        return _strip_optional(value)

    @field_validator("telefone")
    @classmethod
    def validate_optional_telefone(cls, value):
        return _normalize_telefone(value) if value is not None else None

    @field_validator("cpf")
    @classmethod
    def validate_optional_cpf(cls, value):
        return _normalize_cpf(value) if value is not None else None

    @field_validator("foto_perfil")
    @classmethod
    def validate_foto(cls, value):
        return _validate_foto_perfil(value)


class UsuarioResetSenhaIn(BaseModel):
    senha_nova: str = Field(min_length=8, max_length=72)


class UsuarioAprovarIn(BaseModel):
    departamento_chave: str = Field(min_length=1, max_length=40)
    papel: Optional[str] = Field(default=None, min_length=2, max_length=40)

    @field_validator("departamento_chave", "papel", mode="before")
    @classmethod
    def strip_approval_fields(cls, value):
        return value.strip() if isinstance(value, str) else value


class PermissionOut(BaseModel):
    codigo: str
    descricao: str


class RoleIn(BaseModel):
    chave: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    nome: str = Field(min_length=2, max_length=80)
    descricao: str = Field(default="", max_length=300)
    permissoes: list[str] = Field(default_factory=list, max_length=50)


class RoleOut(ORM):
    id: int
    chave: str
    nome: str
    descricao: str = ""
    permissoes: list[str]
    ativo: bool
    sistema: bool = False
