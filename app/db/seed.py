"""Criação dos dados iniciais (executado no startup após as migrações)."""
import datetime as dt
import logging
import secrets

from ..core.config import settings
from ..core.rbac import ROLE_DEFAULTS
from ..core.security import hash_password
from . import database
from .documents import utcnow
from .models import Department, Holiday, Role, User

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


FERIADOS_NACIONAIS_PADRAO = [
    (1, 1, "Confraternização Universal"),
    (4, 21, "Tiradentes"),
    (5, 1, "Dia do Trabalho"),
    (9, 7, "Independência do Brasil"),
    (10, 12, "Nossa Senhora Aparecida"),
    (11, 2, "Finados"),
    (11, 15, "Proclamação da República"),
    (11, 20, "Dia da Consciência Negra"),
    (12, 25, "Natal"),
]


def init_db() -> None:
    with database.SessionLocal.begin() as db:
        _seed_departamentos(db)
        _seed_feriados(db)
        _seed_roles(db)
        _seed_admin(db)


def _seed_feriados(db) -> None:
    if db.query(Holiday.id).first():
        return
    ano = dt.date.today().year
    for mes, dia, nome in FERIADOS_NACIONAIS_PADRAO:
        db.add(Holiday(
            tenant_key="default",
            data=dt.date(ano, mes, dia),
            nome=nome,
            tipo="nacional",
            recorrente=True,
            ativo=True,
            criado_em=utcnow(),
        ))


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
                if chave == "master":
                    role.permissoes = sorted(set(defaults["permissoes"]))
                elif chave == "admin":
                    # Garante teto do ADMIN (sem permissões exclusivas de MASTER)
                    allowed = set(defaults["permissoes"])
                    current = set(role.permissoes or []) - {
                        "memory:audit",
                        "users:manage_all",
                        "system:config",
                    }
                    role.permissoes = sorted(current | allowed)
                elif chave in {"operator", "user", "atendente"}:
                    missing = set(defaults["permissoes"]).difference(role.permissoes or [])
                    if missing:
                        role.permissoes = sorted([*(role.permissoes or []), *missing])
            continue
        db.add(Role(
            chave=chave,
            **defaults,
            ativo=True,
            sistema=True,
            criado_em=utcnow(),
        ))


def _seed_admin(db) -> None:
    existing_user = db.query(User).first()
    if existing_user:
        # Garante que exista ao menos um MASTER ativo no sistema (promovendo a conta dona inicial)
        has_master = (
            db.query(User)
            .filter(User.papel == "master", User.ativo.is_(True))
            .first()
        )
        if not has_master:
            owner = (
                db.query(User)
                .filter(User.email == settings.ADMIN_EMAIL.strip().lower(), User.ativo.is_(True))
                .first()
                or db.query(User)
                .filter(User.papel == "admin", User.ativo.is_(True))
                .order_by(User.id.asc())
                .first()
            )
            if owner:
                owner.papel = "master"
                log.warning("Conta principal promovida para MASTER: %s", owner.email)
        return
    senha = settings.ADMIN_PASSWORD or secrets.token_urlsafe(12)
    db.add(User(
        nome="Administrador",
        email=settings.ADMIN_EMAIL,
        senha_hash=hash_password(senha),
        papel="master",
        ativo=True,
        criado_em=utcnow(),
    ))
    if settings.ADMIN_PASSWORD:
        log.warning("Master inicial criado: %s", settings.ADMIN_EMAIL)
    else:
        log.warning("Master inicial criado: %s | senha temporária: %s (troque em POST /auth/trocar-senha)",
                    settings.ADMIN_EMAIL, senha)
