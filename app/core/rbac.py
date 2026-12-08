PERMISSIONS = (
    {"codigo": "dashboard.read", "descricao": "Visualizar o dashboard"},
    {"codigo": "protocolos.read", "descricao": "Consultar protocolos"},
    {"codigo": "protocolos.create", "descricao": "Criar protocolos"},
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
    "protocolos.read": 2,
    "memoria.read": 2,
    "protocolos.create": 3,
    "memoria.write": 3,
    "protocolos.update": 4,
    "aprovacoes.read": 5,
    "departamentos.update": 10,
    "usuarios.read": 10,
    "roles.read": 10,
    "aprovacoes.decide": 15,
    "usuarios.update": 20,
    "usuarios.create": 20,
    "roles.create": 20,
}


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
    "admin": {
        "nome": "Administrador",
        "descricao": "Acesso administrativo às funções do sistema.",
        "permissoes": sorted(PERMISSION_CODES),
    },
    "atendente": {
        "nome": "Atendente",
        "descricao": "Consulta o dashboard e gerencia o atendimento de protocolos.",
        "permissoes": [
            "aprovacoes.read",
            "dashboard.read",
            "departamentos.read",
            "memoria.read",
            "memoria.write",
            "protocolos.create",
            "protocolos.read",
            "protocolos.update",
        ],
    },
}
