"""Criação dos dados iniciais (executado no startup após as migrações)."""
import datetime as dt
import logging
import secrets

from ..core.config import settings
from ..core.rbac import ROLE_DEFAULTS
from ..core.security import hash_password
from . import database
from ..core.time import utcnow
from .models import Department, Holiday, ProtocolTemplate, Role, User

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


MODELOS_PROTOCOLO_PADRAO = [
    {
        "departamento_chave": "ti",
        "nome": "Acesso a Sistema / Novo Usuário",
        "descricao": "Liberação de login, permissões, e-mail corporativo ou acesso a sistemas internos.",
        "prioridade": "normal",
        "sla_horas": 8,
        "campos": [
            {"key": "sistema", "label": "Sistema / Plataforma", "type": "select", "required": True, "options": ["E-mail Corporativo", "ERP / Financeiro", "VPN / Rede", "Sistema de Protocolos", "Outro"]},
            {"key": "colaborador", "label": "Nome do colaborador", "type": "text", "required": True, "placeholder": "Nome completo e matrícula"},
            {"key": "perfil_acesso", "label": "Perfil de acesso desejado", "type": "text", "required": True, "placeholder": "ex.: Leitura, Operador, Gestor"},
            {"key": "justificativa", "label": "Justificativa", "type": "textarea", "required": False, "placeholder": "Motivo da solicitação"},
        ],
    },
    {
        "departamento_chave": "ti",
        "nome": "Incidente Crítico / Sistema Indisponível",
        "descricao": "Indisponibilidade de sistema, rede ou equipamento crítico que bloqueia o trabalho.",
        "prioridade": "critica",
        "sla_horas": 2,
        "campos": [
            {"key": "sistema_afetado", "label": "Sistema ou equipamento afetado", "type": "text", "required": True, "placeholder": "ex.: Servidor de arquivos, ERP, Rede Wi-Fi"},
            {"key": "impacto", "label": "Abrangência do impacto", "type": "select", "required": True, "options": ["Todo o órgão", "Setor inteiro", "Equipe específica", "Individual"]},
            {"key": "horario_inicio", "label": "Horário de início", "type": "text", "required": False, "placeholder": "ex.: Hoje às 09h15"},
            {"key": "erro_detalhes", "label": "Mensagem de erro / detalhes", "type": "textarea", "required": True, "placeholder": "Descreva o comportamento observado"},
        ],
    },
    {
        "departamento_chave": "compras",
        "nome": "Requisição de Compra / Cotação",
        "descricao": "Solicitação de aquisição de materiais, equipamentos ou contratação de serviços.",
        "prioridade": "normal",
        "sla_horas": 24,
        "campos": [
            {"key": "item_servico", "label": "Item ou serviço solicitado", "type": "text", "required": True, "placeholder": "Especificação clara do item"},
            {"key": "quantidade", "label": "Quantidade", "type": "number", "required": True, "placeholder": "ex.: 10"},
            {"key": "centro_custo", "label": "Centro de custo / Dotação", "type": "text", "required": True, "placeholder": "ex.: Manutenção predial / TI"},
            {"key": "valor_estimado", "label": "Valor estimado (R$)", "type": "text", "required": False, "placeholder": "ex.: 2.500,00"},
            {"key": "prazo_desejado", "label": "Data desejada para entrega", "type": "date", "required": False},
            {"key": "justificativa", "label": "Justificativa da aquisição", "type": "textarea", "required": False, "placeholder": "Por que este item/serviço é necessário?"},
        ],
    },
    {
        "departamento_chave": "obras",
        "nome": "Vistoria / Licença ou Manutenção de Obra",
        "descricao": "Pedido de vistoria técnica, alvará, reforma ou manutenção predial/viária.",
        "prioridade": "alta",
        "sla_horas": 16,
        "campos": [
            {"key": "local_obra", "label": "Endereço / Local da obra", "type": "text", "required": True, "placeholder": "Rua, número, bairro ou prédio público"},
            {"key": "tipo_demanda", "label": "Tipo de solicitação", "type": "select", "required": True, "options": ["Vistoria técnica", "Alvará / Licença", "Manutenção predial", "Reforma / Adequação"]},
            {"key": "responsavel_local", "label": "Contato / Responsável no local", "type": "text", "required": True, "placeholder": "Nome e telefone/ramal"},
            {"key": "processo_anterior", "label": "Nº de processo anterior (se houver)", "type": "text", "required": False, "placeholder": "Opcional"},
            {"key": "detalhes", "label": "Descrição técnica da intervenção", "type": "textarea", "required": False, "placeholder": "Metragem, urgência ou observações"},
        ],
    },
]


def init_db() -> None:
    with database.SessionLocal.begin() as db:
        _seed_departamentos(db)
        _seed_feriados(db)
        _seed_modelos_protocolo(db)
        _seed_roles(db)
        _seed_admin(db)


def _seed_modelos_protocolo(db) -> None:
    if db.query(ProtocolTemplate.id).first():
        return
    agora = utcnow()
    for tpl in MODELOS_PROTOCOLO_PADRAO:
        if not db.query(Department).filter_by(chave=tpl["departamento_chave"]).first():
            continue
        db.add(ProtocolTemplate(
            tenant_key="default",
            departamento_chave=tpl["departamento_chave"],
            nome=tpl["nome"],
            descricao=tpl["descricao"],
            prioridade=tpl["prioridade"],
            sla_horas=tpl["sla_horas"],
            campos=tpl["campos"],
            ativo=True,
            criado_em=agora,
            atualizado_em=agora,
        ))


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
    db.flush()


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
