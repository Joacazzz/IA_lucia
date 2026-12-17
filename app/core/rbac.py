PERMISSIONS = (
    # Permissões canônicas por escopo (USER / OPERATOR / ADMIN / MASTER)
    {"codigo": "protocol:own", "descricao": "Criar e acompanhar os próprios protocolos"},
    {"codigo": "protocol:queue", "descricao": "Assumir, transicionar e resolver fila operacional"},
    {"codigo": "protocol:approve", "descricao": "Aprovação human-in-the-loop"},
    {"codigo": "memory:individual", "descricao": "Uso automático de memória individual e limpar a própria"},
    {"codigo": "memory:global_manage", "descricao": "Criar, editar e aprovar regras/memórias globais"},
    {"codigo": "memory:audit", "descricao": "Inspecionar memórias e logs detalhados (exclusivo MASTER)"},
    {"codigo": "metrics:read", "descricao": "Dashboards e métricas operacionais"},
    {"codigo": "users:manage_ops", "descricao": "Criar e editar contas USER e OPERATOR"},
    {"codigo": "users:manage_all", "descricao": "Promover e gerenciar contas ADMIN e MASTER"},
    {"codigo": "system:config", "descricao": "Chaves IA, modelos, provedores e infraestrutura"},
    {"codigo": "chat:internal_access", "descricao": "Acessar o chat interno da equipe (DMs e grupos)"},
    # Permissões granulares de recurso (compatibilidade com roles customizadas)
    {"codigo": "dashboard.read", "descricao": "Visualizar o dashboard"},
    {"codigo": "protocolos.read", "descricao": "Consultar protocolos"},
    {"codigo": "protocolos.read_all", "descricao": "Consultar todos os protocolos do tenant (leitura global)"},
    {"codigo": "protocolos.create", "descricao": "Criar protocolos"},
    {"codigo": "protocolos.comment", "descricao": "Adicionar comentários e diagnósticos em protocolos"},
    {"codigo": "protocolos.update", "descricao": "Atualizar protocolos"},
    {"codigo": "departamentos.read", "descricao": "Consultar setores"},
    {"codigo": "departamentos.update", "descricao": "Configurar setores e SLA"},
    {"codigo": "usuarios.read", "descricao": "Consultar usuários"},
    {"codigo": "usuarios.create", "descricao": "Cadastrar usuários"},
    {"codigo": "usuarios.update", "descricao": "Editar e desativar usuários"},
    {"codigo": "roles.read", "descricao": "Consultar roles e permissões"},
    {"codigo": "roles.create", "descricao": "Criar roles"},
    {"codigo": "aprovacoes.read", "descricao": "Consultar pendências de aprovação"},
    {"codigo": "aprovacoes.decide", "descricao": "Aprovar ou rejeitar ações sensíveis"},
    {"codigo": "memoria.read", "descricao": "Consultar memória contextual e snapshots"},
    {"codigo": "memoria.write", "descricao": "Gravar memórias e consolidar snapshots"},
)

PERMISSION_CODES = frozenset(permission["codigo"] for permission in PERMISSIONS)

PERMISSION_WEIGHTS = {
    "dashboard.read": 1,
    "departamentos.read": 1,
    "protocol:own": 1,
    "memory:individual": 1,
    "protocolos.read": 2,
    "memoria.read": 2,
    "protocolos.create": 3,
    "protocolos.comment": 3,
    "memoria.write": 3,
    "protocol:queue": 4,
    "chat:internal_access": 4,
    "protocolos.update": 4,
    "aprovacoes.read": 5,
    "metrics:read": 6,
    "protocolos.read_all": 6,
    "departamentos.update": 10,
    "usuarios.read": 10,
    "roles.read": 10,
    "protocol:approve": 12,
    "aprovacoes.decide": 15,
    "memory:global_manage": 16,
    "users:manage_ops": 18,
    "usuarios.update": 20,
    "usuarios.create": 20,
    "roles.create": 20,
    "memory:audit": 30,
    "users:manage_all": 30,
    "system:config": 30,
}

ROLE_LEVELS = {
    "user": 10,
    "operator": 20,
    "atendente": 20,
    "admin": 30,
    "master": 40,
}

ADMIN_MANAGEABLE_ROLES = frozenset({"user", "operator", "atendente"})
ELEVATED_ROLES = frozenset({"admin", "master"})
MASTER_ONLY_PERMISSIONS = frozenset({
    "users:manage_all",
    "memory:audit",
    "system:config",
})
PRIVILEGED_ADMIN_ONLY_PERMISSIONS = frozenset({
    "users:manage_ops",
    "users:manage_all",
    "memory:global_manage",
    "memory:audit",
    "system:config",
    "protocolos.read_all",
})


def is_master(user: dict | None) -> bool:
    return bool(user and user.get("papel") == "master")


def is_admin_or_master(user: dict | None) -> bool:
    return bool(user and user.get("papel") in ELEVATED_ROLES)


def has_queue_access(user: dict | None) -> bool:
    if not user:
        return False
    if user.get("papel") in {"master", "admin", "operator", "atendente"}:
        return True
    perms = set(user.get("permissoes") or [])
    return "protocol:queue" in perms


def role_permission_rank(role) -> tuple[int, int, int, str]:
    perms = set(role.permissoes or [])
    weights = [PERMISSION_WEIGHTS.get(code, 100) for code in perms]
    return (
        max(weights, default=0),
        len(perms),
        sum(weights),
        role.chave,
    )


def get_lowest_permission_role(roles):
    active_roles = [role for role in roles if getattr(role, "ativo", True)]
    if not active_roles:
        return None
    return min(active_roles, key=role_permission_rank)


ROLE_DEFAULTS = {
    "master": {
        "nome": "Master",
        "descricao": "Controle total do sistema, auditoria de memórias, gestão de admins e infraestrutura.",
        "permissoes": sorted(PERMISSION_CODES),
    },
    "admin": {
        "nome": "Administrador",
        "descricao": "Gerencia operação, métricas, regras globais e contas USER/OPERATOR.",
        "permissoes": sorted({
            "protocol:own",
            "protocol:queue",
            "protocol:approve",
            "chat:internal_access",
            "memory:individual",
            "memory:global_manage",
            "metrics:read",
            "users:manage_ops",
            "dashboard.read",
            "protocolos.read",
            "protocolos.read_all",
            "protocolos.create",
            "protocolos.comment",
            "protocolos.update",
            "departamentos.read",
            "departamentos.update",
            "usuarios.read",
            "usuarios.create",
            "usuarios.update",
            "roles.read",
            "roles.create",
            "aprovacoes.read",
            "aprovacoes.decide",
            "memoria.read",
            "memoria.write",
        }),
    },
    "operator": {
        "nome": "Operador",
        "descricao": "Atua na fila operacional do setor e aprova ações human-in-the-loop.",
        "permissoes": sorted({
            "protocol:own",
            "protocol:queue",
            "protocol:approve",
            "chat:internal_access",
            "memory:individual",
            "protocolos.read",
            "protocolos.create",
            "protocolos.comment",
            "protocolos.update",
            "departamentos.read",
            "aprovacoes.read",
            "aprovacoes.decide",
            "memoria.read",
            "memoria.write",
        }),
    },
    "user": {
        "nome": "Usuário",
        "descricao": "Cria e acompanha apenas os próprios protocolos e memória individual.",
        "permissoes": sorted({
            "protocol:own",
            "memory:individual",
            "protocolos.read",
            "protocolos.create",
            "departamentos.read",
            "memoria.read",
            "memoria.write",
        }),
    },
    "atendente": {
        "nome": "Atendente",
        "descricao": "Perfil operacional legado compatível com a fila do setor.",
        "permissoes": sorted({
            "protocol:own",
            "protocol:queue",
            "chat:internal_access",
            "memory:individual",
            "aprovacoes.read",
            "dashboard.read",
            "departamentos.read",
            "memoria.read",
            "memoria.write",
            "protocolos.comment",
            "protocolos.create",
            "protocolos.read",
            "protocolos.update",
        }),
    },
}
