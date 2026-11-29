PERMISSIONS = (
    {"codigo": "dashboard.read", "descricao": "Visualizar o dashboard"},
    {"codigo": "protocolos.read", "descricao": "Consultar protocolos"},
    {"codigo": "protocolos.create", "descricao": "Criar protocolos"},
    {"codigo": "protocolos.update", "descricao": "Atualizar protocolos"},
    {"codigo": "atendentes.read", "descricao": "Consultar atendentes"},
    {"codigo": "atendentes.create", "descricao": "Cadastrar atendentes"},
    {"codigo": "atendentes.delete", "descricao": "Desativar atendentes"},
    {"codigo": "departamentos.read", "descricao": "Consultar setores"},
    {"codigo": "departamentos.update", "descricao": "Configurar setores e SLA"},
    {"codigo": "usuarios.read", "descricao": "Consultar usuários"},
    {"codigo": "usuarios.create", "descricao": "Cadastrar usuários"},
    {"codigo": "roles.read", "descricao": "Consultar roles e permissões"},
    {"codigo": "roles.create", "descricao": "Criar roles"},
)

PERMISSION_CODES = frozenset(permission["codigo"] for permission in PERMISSIONS)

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
            "dashboard.read",
            "departamentos.read",
            "protocolos.create",
            "protocolos.read",
            "protocolos.update",
        ],
    },
}
