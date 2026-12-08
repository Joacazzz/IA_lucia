"""Criação dos dados iniciais (executado no startup após as migrações)."""
import logging
import secrets

from ..core.config import settings
from ..core.rbac import ROLE_DEFAULTS
from ..core.security import hash_password
from . import database
from .documents import utcnow
from .models import Department, Role, User

log = logging.getLogger("lucia")

DEPARTAMENTOS = [
    ("suporte",    "Suporte Tecnico",          "🛠️", "1001", "suporte@empresa.com.br",    "Seg-Sex 08h-18h", "Problemas tecnicos e sistemas."),
    ("rh",         "Recursos Humanos",         "👥", "1002", "rh@empresa.com.br",         "Seg-Sex 08h-17h", "Admissao, ferias e beneficios."),
    ("financeiro", "Financeiro",               "💰", "1003", "financeiro@empresa.com.br", "Seg-Sex 09h-17h", "Pagamentos e cobracas."),
    ("obras",      "Secretaria de Obras",      "🏗️", "1004", "obras@empresa.com.br",      "Seg-Sex 07h-16h", "Licencas e alvaras."),
    ("juridico",   "Juridico",                 "⚖️", "1005", "juridico@empresa.com.br",   "Seg-Sex 09h-18h", "Contratos e compliance."),
    ("ouvidoria",  "Ouvidoria",                "📢", "1006", "ouvidoria@empresa.com.br",  "Seg-Sex 08h-18h", "Reclamacoes e sugestoes."),
    ("compras",    "Compras e Licitacoes",     "🛒", "1007", "compras@empresa.com.br",    "Seg-Sex 08h-17h", "Fornecedores e cotacoes."),
    ("ti",         "Tecnologia da Informacao", "💻", "1008", "ti@empresa.com.br",        "Seg-Sex 08h-18h", "Infraestrutura digital."),
    ("dev",        "Desenvolvimento",          "🧑‍💻", "1009", "dev@empresa.com.br",       "Seg-Sex 08h-18h", "Desenvolvimento e manutenção de sistemas."),
]


def init_db() -> None:
    with database.SessionLocal.begin() as db:
        _seed_departamentos(db)
        _seed_roles(db)
        _seed_admin(db)


def _seed_departamentos(db) -> None:
    for chave, nome, icone, ramal, email, horario, descricao in DEPARTAMENTOS:
        if db.query(Department).filter_by(chave=chave).first():
            continue
        db.add(Department(
            chave=chave,
            nome=nome,
            icone=icone,
            ramal=ramal,
            email=email,
            horario=horario,
            descricao=descricao,
            ativo=True,
        ))


def _seed_roles(db) -> None:
    for chave, defaults in ROLE_DEFAULTS.items():
        role = db.query(Role).filter_by(chave=chave).first()
        if role:
            if role.sistema:
                if chave == "admin":
                    required = {
                        "departamentos.update",
                        "usuarios.update",
                        "aprovacoes.read",
                        "aprovacoes.decide",
                        "memoria.read",
                        "memoria.write",
                    }
                    missing = required.difference(role.permissoes)
                    if missing:
                        role.permissoes = [*role.permissoes, *sorted(missing)]
                elif chave == "atendente":
                    required = {"aprovacoes.read", "memoria.read", "memoria.write"}
                    missing = required.difference(role.permissoes)
                    if missing:
                        role.permissoes = [*role.permissoes, *sorted(missing)]
            continue
        db.add(Role(
            chave=chave,
            **defaults,
            ativo=True,
            sistema=True,
            criado_em=utcnow(),
        ))


def _seed_admin(db) -> None:
    if db.query(User).first():
        return
    senha = settings.ADMIN_PASSWORD or secrets.token_urlsafe(12)
    db.add(User(
        nome="Administrador",
        email=settings.ADMIN_EMAIL,
        senha_hash=hash_password(senha),
        papel="admin",
        ativo=True,
        criado_em=utcnow(),
    ))
    if settings.ADMIN_PASSWORD:
        log.warning("Admin inicial criado: %s", settings.ADMIN_EMAIL)
    else:
        log.warning("Admin inicial criado: %s | senha temporária: %s (troque em POST /auth/trocar-senha)",
                    settings.ADMIN_EMAIL, senha)
