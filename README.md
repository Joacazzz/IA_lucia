# Lucía — Sistema de Atendimento e Comunicação Interna

Aplicação corporativa para registrar, tramitar e acompanhar solicitações entre
departamentos, combinada com **chat interno em tempo real**, **motor de workflow
com aprovações human-in-the-loop**, **SLA em horas úteis com feriados**,
**central de notificações**, **memória contextual**, **recuperação de senha
por e-mail (SMTP)** e **controle de acesso RBAC granular**.

O projeto é composto por uma API em **FastAPI + SQLAlchemy + Alembic + PostgreSQL**
e um painel em **React + Vite**, com comunicação bidirecional via **WebSocket**.

## Principais funcionalidades

- **Protocolos entre departamentos e modelos por setor**: abertura com origem,
  destino e próximo setor opcional, prioridade (`baixa`, `normal`, `alta`,
  `critica`), modelos de formulário configuráveis por setor (`protocolo_modelos`),
  priorização dos protocolos do setor do usuário Admin/Master no topo da fila,
  arquivamento de protocolos resolvidos/cancelados, exportação CSV e abertura de
  múltiplos protocolos simultâneos em janelas.
- **Comentários com menções e anexos**: histórico imutável e auditável,
  comentários internos com `@menções` (persistidas na aba **Menções**) e envio
  de arquivos **PDF e imagens** (upload ou `Ctrl+V`) com pré-visualização em
  modal.
- **Central de Notificações persistida**: notificações individuais no banco
  (`notificacoes`) para eventos de SLA, atribuição, encaminhamento de setor e
  menções, com filtro por tipo/não lidas e marcação individual ou em lote.
- **Chat interno (substituto ao WhatsApp da equipe)**:
  - Diretório de contatos pesquisável por nome, e-mail ou setor (`GET /chat/contacts`)
    com indicador de presença ao vivo (`ONLINE`, `OCUPADO`, `OFFLINE`).
  - Conversas diretas 1:1 sem duplicidade (`POST /chat/direct/{target_user_id}`).
  - Criação de grupos rápidos entre setores sem depender de permissão de admin
    (`POST /chat/groups`).
  - Entrega instantânea via WebSocket (`dm_send`), paginação por cursor (`before`),
    seletor de emojis, envio e pré-visualização de **anexos** (PDF, imagens, TXT,
    CSV, DOCX, XLSX, PPTX — até 5 MB por arquivo), badge de não lidas, toast e
    alerta sonoro.
  - **Converter em Protocolo**: transforma uma ou mais mensagens do chat em um
    protocolo oficial já preenchido com o contexto da conversa.
- **Workflow, SLA em horas úteis e Aprovações (Human-in-the-Loop)**: estados de
  workflow (`ABERTO`, `AGUARDANDO_DADO`, `EM_EXECUCAO`, `BLOQUEADO`, `CONCLUIDO`),
  cálculo de SLA em **horas úteis** considerando calendário de feriados
  (`feriados`, com seed de feriados nacionais recorrentes), alertas preventivos
  de vencimento/estagnação (via worker em background e webhook HMAC opcional) e
  fila de aprovações para ações sensíveis.
- **Autenticação segura, cadastro moderado e recuperação de senha por e-mail**:
  - Login com JWT (`HS256`), `auth_version` para revogação imediata de sessões e
    rate-limit persistido no banco (`login_attempts`).
  - Auto-cadastro moderado (`POST /auth/cadastro`): cria conta inativa com
    `pendente_aprovacao=True` na role de menor privilégio até aprovação de um
    administrador (`POST /usuarios/{id}/aprovar`) com definição obrigatória de setor.
  - Recuperação de senha self-service via SMTP (`POST /auth/forgot-password` e
    `POST /auth/reset-password`) com tokens opacos armazenados apenas em hash
    SHA-256 (`password_reset_tokens`), expiração configurável, uso único, proteção
    anti-enumeração e telas integradas em `LoginPage.jsx` (`/reset-password?token=...`).
- **RBAC em 4 níveis com travas na camada de serviço**: `USER`, `OPERATOR`,
  `ADMIN` e `MASTER` (além de `atendente` legado e roles customizadas), com
  proteção do último `MASTER`, teto de promoção do `ADMIN`, isolamento row-level
  e auditoria de memórias exclusiva para `MASTER`.
- **Memória contextual**: memória de curto prazo (sessão/snapshots) e longo prazo
  (regras globais aprovadas + memória individual), injetadas silenciosamente no
  pipeline de chat/WebSocket.
- **Perfil de usuário e Departamentos configuráveis**: foto de perfil, status de
  presença (*disponível*, *ausente*, *volto já*, *horário de almoço*, *em reunião*,
  *home office*), identificação clara do setor e gestão completa dos setores,
  modelos de protocolo e feriados.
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
├── main.py                 # ponto de entrada da API (uvicorn app.main:app), middlewares e WebSocket /ws
├── api/routers/            # endpoints FastAPI:
│   ├── aprovacoes.py       # aprovações human-in-the-loop e regras/scan de workflow/SLA
│   ├── auth.py             # login, auto-cadastro, perfil (/auth/me), troca e recuperação de senha, ws-ticket
│   ├── chat.py             # chat interno (contatos, DM, grupos, mensagens, anexos e conversão)
│   ├── dashboard.py        # métricas operacionais e SLA
│   ├── departamentos.py    # gestão de setores, modelos de protocolo e calendário de feriados
│   ├── memoria.py          # memória contextual, snapshots e auditoria MASTER
│   ├── notificacoes.py     # central de notificações persistidas e menções
│   ├── protocolos.py       # fila, workflow, arquivamento, modelos, comentários e anexos
│   ├── roles.py            # catálogo de permissões e criação de roles
│   └── usuarios.py         # gestão e aprovação de usuários com travas RBAC
├── core/                   # config, middleware HTTP, segurança, RBAC, acesso, SLA útil e workflow
├── db/                     # modelos SQLAlchemy, sessão e seed inicial
├── migrations/             # utilitário de migração SQLite -> PostgreSQL
├── services/               # WebSocket manager, UserService, MemoryService, EmailService, Notifications e SLA worker
└── schemas.py              # modelos Pydantic de entrada e saída
alembic/versions/           # migrações versionadas (0001 a 0017_password_reset_tokens)
frontend/
└── src/
    ├── components/         # LoginPage, Modal, AttachmentPreviewModal, Toasts, ThemeToggle, ChartWidget
    │   ├── chat/           # ChatSidebar, ChatMessageList, ChatComposer, EmojiPickerPopover, modais e constants
    │   └── protocolos/     # ProtocolTable, ProtocolDetail, ProtocolWorkflowPanel, ProtocolHistorySection, NewProtocolModal e constants
    ├── hooks/              # useRealtime (WebSocket com reconexão)
    └── pages/              # Dashboard, Protocolos, Chat, Aprovacoes, Memoria,
                            # Usuarios, Departamentos, Roles, Mencoes, Notificacoes, Perfil
tests/
├── api/                    # testes de endpoints, chat, anexos, cadastro, reset de senha, SLA, notificações, segurança e config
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

`alembic upgrade head` aplica todas as revisões até `0017_password_reset_tokens`.
No startup, o seed cria os setores padrão (`suporte`, `rh`, `financeiro`, `obras`,
`juridico`, `ouvidoria`, `compras`, `ti`, `dev`), os feriados nacionais padrão,
modelos iniciais de protocolo, as roles de sistema e o usuário `MASTER` inicial
(`ADMIN_EMAIL` / `ADMIN_PASSWORD` só são usados se não houver nenhum usuário
cadastrado).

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

As variáveis abaixo podem ser configuradas via ambiente ou arquivo `.env` na raiz
(veja também [.env.example](./.env.example)):

### Banco, sessão e segurança HTTP

| Variável | Padrão | Uso |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://lucia:lucia@localhost:5432/lucia` | URL do PostgreSQL (ou SQLite em testes). |
| `SECRET_KEY` | *(gerada em dev local)* | Assinatura JWT. Obrigatória fora do banco local. |
| `CORS_ORIGINS` | `""` | Origens permitidas separadas por vírgula. |
| `TOKEN_HORAS` | `8` | Validade do token JWT em horas. |
| `TIMEZONE` | `America/Sao_Paulo` | Fuso horário usado em protocolos, SLA útil e dashboard. |
| `ADMIN_EMAIL` | `admin@lucia.com` | E-mail do primeiro usuário `MASTER`. |
| `ADMIN_PASSWORD` | `""` | Senha do primeiro `MASTER` (vazio gera senha aleatória no log). |
| `ENABLE_API_DOCS` | `true` | Desative (`false`) em produção para ocultar `/docs`, `/redoc` e `/openapi.json`. |
| `ENABLE_HSTS` | `false` | Ativa `Strict-Transport-Security` quando a API for servida somente via HTTPS. |
| `MAX_REQUEST_BODY_BYTES` | `41943040` (40 MB) | Limite máximo de payload HTTP (retorna `413`). |
| `WS_MAX_MESSAGE_BYTES` | `16384` | Tamanho máximo de mensagem recebida via WebSocket. |
| `WS_MAX_MESSAGES_PER_MINUTE` | `120` | Rate-limit de mensagens WebSocket por conexão. |

### SLA, alertas e memória contextual

| Variável | Padrão | Uso |
|---|---|---|
| `SLA_WORKER_ENABLED` | `true` | Ativa o monitor periódico de SLA e protocolos estagnados. |
| `SLA_CHECK_INTERVAL_SECONDS` | `60` | Intervalo de verificação do worker de SLA. |
| `SLA_WARNING_MINUTES` | `60` | Antecedência de alerta antes do vencimento do SLA. |
| `STALLED_PROTOCOL_HOURS` | `24` | Horas sem atualização para sinalizar protocolo parado. |
| `ALERT_WEBHOOK_URL` | `""` | Webhook HTTP(S) opcional para alertas operacionais (anti-SSRF: apenas a URL configurada é aceita). |
| `ALERT_WEBHOOK_SECRET` | `""` | Segredo HMAC opcional para assinar chamadas (`X-Lucia-Signature`). |
| `REQUIRE_APPROVAL_FOR_CONFIG_CHANGES` | `false` | Exige aprovação humana para alterações de configuração. |
| `MEMORY_SHORT_TERM_TTL_SECONDS` | `3600` | TTL da memória efêmera de curto prazo. |
| `MEMORY_SHORT_TERM_MAX_ITEMS` | `40` | Limite de itens na janela de curto prazo. |
| `MEMORY_EMBEDDING_DIMS` | `64` | Dimensão dos vetores da memória contextual. |

### E-mail transacional (SMTP) e recuperação de senha

| Variável | Padrão | Uso |
|---|---|---|
| `SMTP_HOST` | `""` | Servidor SMTP (vazio desativa o envio com log de aviso). |
| `SMTP_PORT` | `587` | Porta SMTP (`587` para STARTTLS ou `465` para SSL). |
| `SMTP_USER` | `""` | Usuário SMTP para autenticação. |
| `SMTP_PASSWORD` | `""` | Senha ou App Password SMTP. |
| `SMTP_FROM_EMAIL` | `""` | Endereço remetente (usa `SMTP_USER` se vazio). |
| `SMTP_FROM_NAME` | `Sistema Lucía` | Nome de exibição do remetente. |
| `SMTP_USE_TLS` | `true` | Habilita STARTTLS (não pode ser usado com `SMTP_USE_SSL=true`). |
| `SMTP_USE_SSL` | `false` | Habilita conexão SSL direta (SMTPS). |
| `SMTP_TIMEOUT_SECONDS` | `10` | Timeout de conexão SMTP em segundos. |
| `FRONTEND_URL` | `http://localhost:5173` | URL base do painel usada nos links de recuperação (`/reset-password?token=...`). |
| `PASSWORD_RESET_TOKEN_MINUTES` | `30` | Validade do token de redefinição de senha em minutos. |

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
2. **Teto de promoção do `ADMIN`**: contas `ADMIN` só criam, editam, aprovam,
   resetam senha ou alteram roles de contas `USER` e `OPERATOR`. Tentar alterar
   um `ADMIN`/`MASTER` ou promover alguém para esses níveis retorna `HTTP 403 Forbidden`.
3. **Filtro de escopo Row-Level**: `USER` lista e consulta apenas protocolos onde
   é o criador (`criado_por_user_id == current_user.id`); `OPERATOR`, `ADMIN` e
   `MASTER` operam na fila de acordo com seu escopo/setor.
4. **Injeção silenciosa de memória**: o pipeline de chat/WebSocket carrega
   automaticamente memórias globais aprovadas + individuais do usuário sem expor
   metadados de memória no payload do frontend para `USER`, `OPERATOR` e `ADMIN`;
   a rota de auditoria `GET /admin/memories/audit` é exclusiva para `MASTER`.

### Regras adicionais de segurança

- **Hardening HTTP**: `SecurityHeadersMiddleware` adiciona `X-Content-Type-Options`,
  `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, COOP/CORP,
  CSP restritiva para rotas de API e HSTS opcional; `MaxBodySizeMiddleware`
  bloqueia payloads acima de `MAX_REQUEST_BODY_BYTES` inclusive em `chunked`.
- **Rate-limit persistido no banco (`login_attempts`)**:
  - Login: **5 tentativas** por IP + e-mail e **20** por conta em janela de 15 min (`HTTP 429`).
  - Auto-cadastro: **10 tentativas** por IP em 15 min.
  - Recuperação/redefinição de senha: **10** por IP e **5** por e-mail em 15 min.
- **Revogação imediata de sessões**: desativar conta, alterar e-mail/role/setor
  ou trocar/redefinir senha incrementa `auth_version` e invalida imediatamente
  JWTs e conexões WebSocket ativas.
- **Recuperação de senha segura**: `POST /auth/forgot-password` retorna sempre
  `200 OK` com mensagem neutra (anti-enumeração), grava apenas o SHA-256 do token
  em `password_reset_tokens`, invalida tokens anteriores do mesmo usuário e
  consome o token atomicamente em `POST /auth/reset-password`.
- **Auto-cadastro moderado**: `POST /auth/cadastro` cria o usuário com a role
  ativa de menor privilégio, `ativo=False` e `pendente_aprovacao=True`, notificando
  administradores via WebSocket até a aprovação com definição de setor.
- **Criação de roles**: `POST /roles` exige `roles.create`, pertencimento ativo
  aos setores `ti` ou `dev` e bloqueia concessão de permissões superiores às do
  próprio ator.

## Protocolos, modelos, anexos, arquivamento e SLA

- Solicitações são abertas entre departamentos diferentes, com suporte a um
  segundo setor encadeado (`departamento_proximo_chave`). Ao concluir a etapa
  atual, o protocolo reabre automaticamente para o próximo setor.
- Cada setor pode cadastrar **modelos de protocolo** (`protocolo_modelos`) com
  campos estruturados (`text`, `textarea`, `select`, `number`, `date`), prioridade
  e SLA próprio em horas úteis.
- Na tela de **Protocolos**, contas `ADMIN`/`MASTER` veem primeiro os protocolos
  ligados ao seu próprio setor e, abaixo, os demais setores.
- Protocolos em estado **Resolvido** ou **Cancelado** podem ser arquivados e
  restaurados (`POST /protocolos/{numero}/arquivar` e `/desarquivar`). Exclusão
  física não é utilizada.
- Comentários suportam `@menções` de usuários dos setores envolvidos e aceitam
  até 5 anexos em **PDF e imagem** (`PNG`, `JPEG`, `WEBP`, `GIF`, máx. 5 MB cada).
- O SLA é calculado em **horas úteis** (desconsiderando finais de semana e
  feriados cadastrados na tabela `feriados`) e copiado para novos protocolos no
  momento da abertura.

## Chat interno e WebSocket

### Endpoints principais do Chat

| Método e Rota | Descrição |
|---|---|
| `GET /chat/contacts?q=termo` | Busca equipe interna ativa por nome, e-mail ou setor, retornando `is_online` e `online_status` (`ONLINE`, `OCUPADO`, `OFFLINE`). |
| `POST /chat/direct/{target_user_id}` | Abre ou cria conversa 1:1 sem duplicidade (`dm_key` único por par de usuários e tenant). |
| `POST /chat/groups` | Cria grupo rápido entre setores com os participantes selecionados. |
| `GET /chat/conversations` | Lista conversas ordenadas por `last_message_at DESC` com última mensagem e contagem de não lidas. |
| `GET /chat/conversations/{id}/messages?limit=50&before=...` | Histórico com paginação por cursor (`before`). |
| `POST /chat/conversations/{id}/messages` | Envio via REST (com suporte a anexos) e broadcast em tempo real. |
| `GET /chat/conversations/{id}/attachments/{att_id}` | Visualização ou download (`?download=true`) autenticado de anexos do chat. |
| `POST /chat/conversations/{id}/read` | Marca a conversa como lida e zera o contador de não lidas. |
| `POST /chat/conversations/{id}/convert-protocol` | Converte mensagens selecionadas da conversa em um protocolo oficial e vincula o número às mensagens. |

### Fluxo WebSocket (`/ws`)

- Autenticação por ticket de uso único válido por 60 segundos obtido em
  `POST /auth/ws-ticket` (armazenado como digest SHA-256 em `ws_tickets`).
- O `WSManager` mantém `active_connections: dict[int, list[WebSocket]]` (suportando
  múltiplas abas por usuário), notificando presença (`chat_presence`) ao conectar e
  desconectar.
- Mensagens `{"type": "dm_send", "conversation_id": ..., "content": "..."}` são
  validadas quanto à permissão `chat:internal_access` e participação na conversa,
  persistidas em `direct_messages` e entregues apenas aos participantes.

## Perfil de usuário e Departamentos

- Na aba **Perfil** (`PATCH /auth/me`), qualquer usuário autenticado pode editar
  nome, sobrenome, telefone, foto de perfil e status de presença (`disponivel`,
  `ausente`, `volto_ja`, `horario_almoco`, `em_reuniao`, `home_office`), além de
  alterar a própria senha em `POST /auth/trocar-senha`.
- Na aba **Departamentos**, usuários `MASTER` podem editar dinamicamente nome,
  ícone, ramal, e-mail, horário de funcionamento, descrição, SLA e status ativo
  dos setores, além de gerenciar modelos de protocolo e o calendário de feriados.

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
`ADMIN_EMAIL`, `ADMIN_PASSWORD`, `CORS_ORIGINS`, `FRONTEND_URL` e as credenciais
`SMTP_*` para recuperação de senha. Desative `ENABLE_API_DOCS=false` e ative
`ENABLE_HSTS=true` atrás de HTTPS. Não utilize as credenciais locais do Compose
em produção.

Docker e Render iniciam o Uvicorn com `--proxy-headers --forwarded-allow-ips='*'`
para respeitar o IP encaminhado pelo proxy reverso no rate-limit. Use essa flag
apenas atrás de um proxy confiável.

Para histórico de decisões arquiteturais e melhorias anteriores, consulte
[REFATORACAO.md](./REFATORACAO.md).
