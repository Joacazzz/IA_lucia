# Lucía — Sistema de Atendimento e Comunicação Interna

Aplicação corporativa para registrar, tramitar e acompanhar solicitações entre
departamentos, combinada com **chat interno em tempo real**, **motor de workflow
com aprovações human-in-the-loop**, **memória contextual** e **controle de acesso
RBAC granular**.

O projeto é composto por uma API em **FastAPI + SQLAlchemy + Alembic + PostgreSQL**
e um painel em **React + Vite**, com comunicação bidirecional via **WebSocket**.

## Principais funcionalidades

- **Protocolos entre departamentos**: abertura com origem, destino e próximo setor
  opcional, encaminhamento por etapas, priorização dos protocolos do setor do
  usuário Admin/Master no topo da fila, arquivamento de protocolos resolvidos ou
  encerrados e abertura de múltiplos protocolos simultâneos em janelas.
- **Comentários com menções e anexos**: histórico auditável, comentários internos
  com `@menções` (persistidas na aba **Menções**) e envio de arquivos **PDF e
  imagens** diretamente nos comentários.
- **Chat interno (substituto ao WhatsApp da equipe)**:
  - Diretório de contatos pesquisável por nome, e-mail ou setor (`GET /chat/contacts`)
    com indicador de presença ao vivo (`ONLINE`, `OCUPADO`, `OFFLINE`).
  - Conversas diretas 1:1 sem duplicidade (`POST /chat/direct/{target_user_id}`).
  - Criação de grupos rápidos entre setores sem depender de permissão de admin
    (`POST /chat/groups`).
  - Entrega instantânea via WebSocket (`dm_send`), paginação por cursor (`before`),
    badge de não lidas, toast e alerta sonoro.
  - **Converter em Protocolo**: transforma uma ou mais mensagens do chat em um
    protocolo oficial já preenchido com o contexto da conversa.
- **Workflow, SLA e Aprovações (Human-in-the-Loop)**: estados de workflow
  (`ABERTO`, `EM_ANDAMENTO`, `AGUARDANDO_APROVACAO`, `CONCLUIDO`), cálculo de SLA
  em horas corridas, alertas de atraso/estagnação e fila de aprovações para ações
  sensíveis.
- **RBAC em 4 níveis com travas na camada de serviço**: `USER`, `OPERATOR`,
  `ADMIN` e `MASTER` (além de `atendente` legado), com proteção do último `MASTER`,
  teto de promoção do `ADMIN`, isolamento row-level e auditoria de memórias
  exclusiva para `MASTER`.
- **Memória contextual**: memória de curto prazo (sessão/snapshots) e longo prazo
  (regras globais aprovadas + memória individual), injetadas silenciosamente no
  pipeline de chat/WebSocket.
- **Perfil de usuário e Departamentos configuráveis**: foto de perfil, status de
  presença (*disponível*, *ausente*, *volto já*, *horário de almoço*, *em reunião*,
  *home office*), identificação clara do setor e edição completa das configurações
  dos setores (nome, ramal, e-mail, horário de funcionamento e SLA) pelo `MASTER`.
- **Dashboard e interface responsiva**: gráficos vivos de volume, status, atrasos
  e tempo médio de resolução, tema claro suave e tema escuro, além de relógio ao
  vivo no cabeçalho.

## Requisitos

- Python 3.14 (indicado em `.python-version`)
- Node.js e npm
- PostgreSQL (local via Docker Compose ou gerenciado)

## Estrutura do projeto

```text
app/
├── main.py                 # ponto de entrada da API (uvicorn app.main:app) e WebSocket /ws
├── api/routers/            # endpoints FastAPI:
│   ├── aprovacoes.py       # aprovações human-in-the-loop
│   ├── auth.py             # login, auto-cadastro, perfil (/auth/me), senha e ws-ticket
│   ├── chat.py             # chat interno (contatos, DM, grupos, mensagens e conversão)
│   ├── dashboard.py        # métricas operacionais e SLA
│   ├── departamentos.py    # gestão e configuração de setores
│   ├── memoria.py          # memória contextual, snapshots e auditoria MASTER
│   ├── notificacoes.py     # menções persistidas
│   ├── protocolos.py       # fila, workflow, arquivamento, comentários e anexos
│   ├── roles.py            # catálogo de permissões e criação de roles
│   └── usuarios.py         # gestão de usuários com travas RBAC
├── core/                   # config, segurança, RBAC, escopo de acesso e workflow
├── db/                     # modelos SQLAlchemy, sessão e seed inicial
├── migrations/             # utilitário de migração SQLite -> PostgreSQL
├── services/               # WebSocket manager, UserService, MemoryService e SLA worker
└── schemas.py              # modelos Pydantic de entrada e saída
alembic/versions/           # migrações versionadas (0001 a 0012_direct_chat)
frontend/
└── src/pages/              # Dashboard, Protocolos, Chat, Aprovacoes, Memoria,
                            # Usuarios, Departamentos, Roles, Mencoes, Notificacoes, Perfil
tests/
├── api/                    # testes de endpoints, chat, anexos, perfil e workflow
├── migrations/             # testes do Alembic e do importador SQLite -> PostgreSQL
└── rbac/                   # testes da matriz de roles e das 4 travas de serviço
```

## Executar localmente com Docker

Com Docker Desktop e Compose v2 instalados, é possível iniciar a API, o painel e
um PostgreSQL local sem instalar Python ou Node.js. Os dados do banco ficam no
volume `postgres_data`.

Na raiz do projeto, no PowerShell, gere uma chave para a sessão e suba os
serviços:

```powershell
$env:SECRET_KEY = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
docker compose up --build
```

Acesse <http://localhost:5173> para o painel e <http://localhost:8000/docs> para
a documentação Swagger/OpenAPI. Para parar os serviços, use `Ctrl+C` e depois
`docker compose down` (ou `docker compose down -v` para remover também o volume do
banco).

### Acesso pela rede local (LAN)

Para testar em outra máquina na mesma rede, copie `.env.example` para `.env`,
defina `SECRET_KEY` com uma chave fixa aleatória e `LAN_HOST` com o IPv4 local da
máquina. Em seguida execute `docker compose up -d --build` e acesse
`http://<LAN_HOST>:5173`. O PostgreSQL permanece restrito à rede interna do Docker.

> O container executa `alembic upgrade head` automaticamente antes de subir a API.
> Na primeira execução, se `ADMIN_PASSWORD` não estiver definida, uma senha
> aleatória é gerada e exibida nos logs (`docker compose logs api`). Guarde-a e
> altere-a após o login.

## Executar localmente no Windows (sem Docker para API/Painel)

### 1. Configurar o PostgreSQL

Inicie apenas o banco pelo Compose:

```powershell
docker compose up -d postgres
```

Configure `.env` na raiz do projeto (não versionado):

```dotenv
DATABASE_URL=postgresql+psycopg://lucia:lucia@localhost:5432/lucia
SECRET_KEY=<chave-gerada>
CORS_ORIGINS=http://localhost:5173
```

Gere `SECRET_KEY` com:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 2. Preparar e iniciar a API

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
alembic upgrade head
python -m pytest -q
uvicorn app.main:app --reload
```

Com a API em execução:

- Documentação interativa: <http://localhost:8000/docs>
- Verificação de saúde: <http://localhost:8000/health>

`alembic upgrade head` aplica todas as revisões até `0012_direct_chat`. No
startup, o seed cria os setores padrão (`suporte`, `rh`, `financeiro`, `obras`,
`juridico`, `ouvidoria`, `compras`, `ti`, `dev`), as roles de sistema e o usuário
`MASTER` inicial (`ADMIN_EMAIL` / `ADMIN_PASSWORD` só são usados se não houver
nenhum usuário cadastrado).

### 3. Preparar e iniciar o painel

Em outro terminal PowerShell:

```powershell
Set-Location .\frontend
npm install
npm run dev
```

Abra <http://localhost:5173>. Para apontar o painel para outra API, ajuste
`frontend\.env`:

```dotenv
VITE_API_URL=http://localhost:8000
```

Reinicie o Vite após alterar o arquivo. Em produção, `VITE_API_URL` deve ser
informada durante o build (sem `/` no final).

## Configuração da API

As variáveis abaixo podem ser configuradas via ambiente ou arquivo `.env` na raiz:

| Variável | Padrão | Uso |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://lucia:lucia@localhost:5432/lucia` | URL do PostgreSQL (ou SQLite em testes). |
| `SECRET_KEY` | *(gerada em dev local)* | Assinatura JWT. Obrigatória fora do banco local. |
| `CORS_ORIGINS` | `""` | Origens permitidas separadas por vírgula. |
| `TOKEN_HORAS` | `8` | Validade do token JWT em horas. |
| `TIMEZONE` | `America/Sao_Paulo` | Fuso horário usado em protocolos e dashboard. |
| `ADMIN_EMAIL` | `admin@lucia.com` | E-mail do primeiro usuário `MASTER`. |
| `ADMIN_PASSWORD` | `""` | Senha do primeiro `MASTER` (vazio gera senha aleatória no log). |
| `SLA_WORKER_ENABLED` | `true` | Ativa o monitor periódico de SLA e protocolos estagnados. |
| `SLA_CHECK_INTERVAL_SECONDS` | `60` | Intervalo de verificação do worker de SLA. |
| `SLA_WARNING_MINUTES` | `60` | Antecedência de alerta antes do vencimento do SLA. |
| `STALLED_PROTOCOL_HOURS` | `24` | Horas sem atualização para sinalizar protocolo parado. |
| `ALERT_WEBHOOK_URL` | `""` | Webhook opcional para alertas operacionais. |
| `ALERT_WEBHOOK_SECRET` | `""` | Segredo HMAC opcional para assinar chamadas ao webhook. |
| `REQUIRE_APPROVAL_FOR_CONFIG_CHANGES` | `false` | Exige aprovação humana para alterações de configuração. |
| `MEMORY_SHORT_TERM_TTL_SECONDS` | `3600` | TTL da memória efêmera de curto prazo. |
| `MEMORY_SHORT_TERM_MAX_ITEMS` | `40` | Limite de itens na janela de curto prazo. |
| `MEMORY_EMBEDDING_DIMS` | `64` | Dimensão dos vetores da memória contextual. |

## Controle de acesso (RBAC) e travas de segurança

O sistema trabalha com 4 roles canônicas (além de `atendente` para compatibilidade
legada e suporte a roles customizadas):

| Escopo / Permissão | `USER` | `OPERATOR` | `ADMIN` | `MASTER` |
|---|:---:|:---:|:---:|:---:|
| `protocol:own` (criar e acompanhar os próprios) | Sim | Sim | Sim | Sim |
| `protocol:queue` (assumir, transicionar e resolver fila) | — | Sim | Sim | Sim |
| `protocol:approve` (aprovação *human-in-the-loop*) | — | Sim | Sim | Sim |
| `chat:internal_access` (chat interno 1:1 e grupos) | — | Sim | Sim | Sim |
| `memory:individual` (memória individual automática) | Sim | Sim | Sim | Sim |
| `memory:global_manage` (criar/editar/aprovar regras globais) | — | — | Sim | Sim |
| `memory:audit` (auditoria de memórias e logs detalhados) | — | — | — | Sim |
| `metrics:read` (dashboards e métricas operacionais) | — | — | Sim | Sim |
| `users:manage_ops` (gerenciar contas `USER` e `OPERATOR`) | — | — | Sim | Sim |
| `users:manage_all` (promover/gerenciar `ADMIN` e `MASTER`) | — | — | — | Sim |
| `system:config` (configurações globais e infraestrutura) | — | — | — | Sim |

Além da validação por rota, a camada de serviço (`UserService` e `MemoryService`)
aplica **4 travas obrigatórias**:

1. **Proteção do último `MASTER`**: impede desativar, excluir ou rebaixar o único
   `MASTER` ativo no banco (`HTTP 409 Conflict`).
2. **Teto de promoção do `ADMIN`**: contas `ADMIN` só criam, editam ou alteram
   roles de contas `USER` e `OPERATOR`. Tentar alterar um `ADMIN`/`MASTER` ou
   promover alguém para esses níveis retorna `HTTP 403 Forbidden`.
3. **Filtro de escopo Row-Level**: `USER` lista e consulta apenas protocolos onde
   é o criador (`criado_por_user_id == current_user.id`); `OPERATOR`, `ADMIN` e
   `MASTER` operam na fila de acordo com seu escopo/setor.
4. **Injeção silenciosa de memória**: o pipeline de chat/WebSocket carrega
   automaticamente memórias globais aprovadas + individuais do usuário sem expor
   metadados de memória no payload do frontend para `USER`, `OPERATOR` e `ADMIN`;
   a rota de auditoria `GET /admin/memories/audit` é exclusiva para `MASTER`.

### Regras adicionais de segurança

- Limite de **5 tentativas de login** por combinação de IP + e-mail em janela de
  15 minutos (`HTTP 429`).
- Desativar conta, alterar role/setor ou redefinir senha incrementa `auth_version`
  e revoga imediatamente tokens e conexões WebSocket ativas.
- A criação de novas roles (`POST /roles`) exige `roles.create` e pertencimento
  ativo aos setores `ti` ou `dev` (ou permissão de `MASTER`).
- O auto-cadastro (`POST /auth/cadastro`) atribui automaticamente a role ativa de
  menor privilégio (`user`).

## Protocolos, anexos, arquivamento e SLA

- Solicitações são sempre abertas entre departamentos diferentes, com suporte a
  um segundo setor encadeado (`departamento_proximo_chave`). Ao resolver a etapa
  atual, o protocolo reabre automaticamente para o próximo setor.
- Na tela de **Protocolos**, contas `ADMIN`/`MASTER` veem primeiro os protocolos
  ligados ao seu próprio setor e, abaixo, os demais setores.
- Protocolos em estado **Resolvido** ou **Cancelado** podem ser arquivados e
  restaurados (`POST /protocolos/{numero}/arquivar` e `/desarquivar`). Exclusão
  física não é utilizada.
- Comentários exigem permissão de atualização, suportam `@menções` de usuários dos
  setores envolvidos e aceitam anexos em **PDF e imagem** (`PNG`, `JPEG`, `WEBP`,
  `GIF`).
- O SLA em horas corridas (1 a 8760h) é configurado por departamento e copiado
  para novos protocolos no momento da abertura.

## Chat interno e WebSocket

### Endpoints principais do Chat

| Método e Rota | Descrição |
|---|---|
| `GET /chat/contacts?q=termo` | Busca equipe interna ativa por nome, e-mail ou setor, retornando `is_online` e `online_status` (`ONLINE`, `OCUPADO`, `OFFLINE`). |
| `POST /chat/direct/{target_user_id}` | Abre ou cria conversa 1:1 sem duplicidade (`dm_key` único por par de usuários e tenant). |
| `POST /chat/groups` | Cria grupo rápido entre setores com os participantes selecionados. |
| `GET /chat/conversations` | Lista conversas ordenadas por `last_message_at DESC` com última mensagem e contagem de não lidas. |
| `GET /chat/conversations/{id}/messages?limit=50&before=...` | Histórico com paginação por cursor (`before`). |
| `POST /chat/conversations/{id}/messages` | Envio via REST (fallback) com broadcast em tempo real. |
| `POST /chat/conversations/{id}/read` | Marca a conversa como lida e zera o contador de não lidas. |
| `POST /chat/conversations/{id}/convert-protocol` | Converte mensagens selecionadas da conversa em um protocolo oficial e vincula o número às mensagens. |

### Fluxo WebSocket (`/ws`)

- Autenticação por ticket de uso único válido por 60 segundos obtido em
  `POST /auth/ws-ticket`.
- O `WSManager` mantém `active_connections: dict[int, list[WebSocket]]` (suportando
  múltiplas abas por usuário), notificando presença (`chat_presence`) ao conectar e
  desconectar.
- Mensagens `{"type": "dm_send", "conversation_id": ..., "content": "..."}` são
  validadas quanto à permissão `chat:internal_access` e participação na conversa,
  persistidas em `direct_messages` e entregues apenas aos participantes.

## Perfil de usuário e Departamentos

- Na aba **Perfil** (`PATCH /auth/me`), qualquer usuário autenticado pode editar
  nome, foto de perfil e status de presença (`disponivel`, `ausente`, `volto_ja`,
  `horario_almoco`, `em_reuniao`, `home_office`), visualizando claramente o setor
  ao qual pertence.
- Na aba **Departamentos**, usuários `MASTER` podem editar dinamicamente nome,
  ícone, ramal, e-mail, horário de funcionamento, descrição, SLA e status ativo de
  qualquer setor sem hardcode.

## Importar dados do antigo SQLite

Caso possua um banco legado `lucia.db`, execute a importação **antes da primeira
inicialização da API** com o PostgreSQL vazio:

```powershell
python -m app.migrations.migrate_sqlite_to_postgres .\lucia.db
```

## Testes e build

Na raiz do projeto, com o ambiente virtual ativo:

```powershell
python -m pytest -q
```

Para validar o build de produção do frontend:

```powershell
Set-Location .\frontend
npm run build
```

## Deploy

Para produção, configure `DATABASE_URL` (PostgreSQL gerenciado), `SECRET_KEY`,
`ADMIN_EMAIL`, `ADMIN_PASSWORD` e `CORS_ORIGINS`. Não utilize as credenciais
locais do Compose em produção.

Docker e Render iniciam o Uvicorn com `--proxy-headers --forwarded-allow-ips='*'`
para respeitar o IP encaminhado pelo proxy reverso no rate-limit de login. Use
essa flag apenas atrás de um proxy confiável.

Para histórico de decisões arquiteturais e melhorias anteriores, consulte
[REFATORACAO.md](./REFATORACAO.md).
