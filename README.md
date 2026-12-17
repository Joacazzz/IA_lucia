# Lucía — Sistema de Atendimento e Comunicação Interna

Aplicação corporativa para registrar, tramitar e acompanhar solicitações entre
departamentos, combinada com **chat interno em tempo real**, **motor de workflow
com aprovações human-in-the-loop**, **SLA em horas úteis com feriados**,
**central de notificações**, **memória contextual**, **recuperação de senha
por e-mail (SMTP)** e **controle de acesso RBAC granular**.

O projeto é composto por uma API em **FastAPI + SQLAlchemy + Alembic + PostgreSQL**
e um painel em **React + Vite**, com comunicação bidirecional via **WebSocket**.

## Principais funcionalidades

- **Protocolos entre departamentos, modelos, anexos e filtros avançados**:
  abertura com origem, destino e próximo setor opcional, prioridade (`baixa`,
  `normal`, `alta`, `critica`), envio de até 5 **anexos já na abertura**
  (PDF/imagens, upload ou `Ctrl+V`), modelos de formulário configuráveis por
  setor (`protocolo_modelos`), **filtros avançados** (prioridade, responsável,
  sem atribuição, modelo e período), priorização do setor do Admin/Master no
  topo da fila, **atribuição automática por menor carga** configurável por setor
  (`auto_atribuicao`), arquivamento de encerrados, exportação CSV e abertura de
  múltiplos protocolos simultâneos em janelas.
- **Comentários com menções, anexos e pesquisa de satisfação (CSAT)**: histórico
  imutável e auditável, comentários internos com `@menções` (persistidas na aba
  **Menções**), anexos PDF/imagem com pré-visualização em modal e **avaliação
  CSAT (1–5 estrelas + comentário)** pelo solicitante após resolução, alimentando
  métricas de satisfação no Dashboard.
- **Central de Notificações persistida**: notificações individuais no banco
  (`notificacoes`) para eventos de SLA, atribuição (manual ou automática),
  encaminhamento de setor, menções e avaliações CSAT, com filtro por tipo/não
  lidas e marcação individual ou em lote.
- **Chat interno 2.0 (substituto ao WhatsApp da equipe)**:
  - Diretório de contatos pesquisável por nome, e-mail ou setor (`GET /chat/contacts`)
    com indicador de presença ao vivo (`ONLINE`, `OCUPADO`, `OFFLINE`).
  - Conversas diretas 1:1 sem duplicidade (`POST /chat/direct/{target_user_id}`).
  - **Gestão completa de grupos**: criação rápida entre setores (`POST /chat/groups`),
    renomeação (`PATCH /chat/groups/{id}`), adição/remoção de participantes e
    saída do grupo (`GroupSettingsModal`).
  - **Mensagens ricas em tempo real**: entrega via WebSocket (`dm_send`),
    **reply/citação** de mensagens, **edição** (`edited_at`), **exclusão
    soft-delete** (`deleted_at`), **reações com emojis** (toggle + picker rápido),
    indicador **"digitando..."** ao vivo (`dm_typing`), **confirmação de leitura
    (`✓`/`✓✓`)** em tempo real (`dm_read`), paginação por cursor (`before`),
    **busca dentro da conversa** (texto, nome de arquivo e filtro *Só anexos*),
    seletor de emojis, envio e pré-visualização de **anexos** (PDF, imagens, TXT,
    CSV, DOCX, XLSX, PPTX — até 5 MB por arquivo), badge de não lidas, toast e
    alerta sonoro.
  - **Converter em Protocolo**: transforma uma ou mais mensagens do chat em um
    protocolo oficial já preenchido com o contexto da conversa.
- **Workflow, SLA em horas úteis com pausa automática e Aprovações (Human-in-the-Loop)**:
  estados de workflow (`ABERTO`, `AGUARDANDO_DADO`, `EM_EXECUCAO`, `BLOQUEADO`,
  `CONCLUIDO`), cálculo de SLA em **horas úteis** considerando expediente do
  setor e calendário de feriados (`feriados`), **pausa automática de SLA** nos
  estados `AGUARDANDO_DADO` e `BLOQUEADO` (com prorrogação exata em horas úteis
  ao retomar), alertas preventivos de vencimento/estagnação (via worker em
  background e webhook HMAC opcional) e fila de aprovações para ações sensíveis.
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
- **Dashboard e interface responsiva**: gráficos vivos de volume, status, atrasos,
  tempo médio de resolução e **satisfação CSAT (média global, % satisfeitos e
  nota por setor)**, tema claro suave e tema escuro, além de relógio ao vivo no
  cabeçalho.

## Requisitos

- Python 3.14 (indicado em `.python-version`)
- Node.js e npm
- PostgreSQL (local via Docker Compose ou gerenciado)

## Estrutura do projeto

```text
app/
├── main.py                 # ponto de entrada da API (uvicorn app.main:app), lifespan e middlewares
├── api/
│   ├── ws.py               # endpoint WebSocket /ws (presença, chat em tempo real e contexto curto)
│   └── routers/            # endpoints FastAPI (camada HTTP fina delegando para services):
│       ├── aprovacoes.py   # aprovações human-in-the-loop e regras/scan de workflow/SLA
│       ├── auth.py         # login, auto-cadastro, perfil (/auth/me), troca e recuperação de senha, ws-ticket
│       ├── chat.py         # chat interno 2.0 (contatos, DM, grupos, replies, edições, reações, busca, anexos e conversão)
│       ├── dashboard.py    # métricas operacionais, SLA e CSAT
│       ├── departamentos.py# gestão de setores, auto-atribuição, modelos de protocolo e feriados
│       ├── memoria.py      # memória contextual, snapshots e auditoria MASTER
│       ├── notificacoes.py # central de notificações persistidas e menções
│       ├── protocolos.py   # fila, filtros avançados, workflow, SLA pausável, CSAT, modelos, comentários e anexos
│       ├── roles.py        # catálogo de permissões e criação de roles
│       └── usuarios.py     # gestão e aprovação de usuários com travas RBAC
├── core/                   # infraestrutura transversal: config, middleware HTTP, segurança, RBAC e tempo (utcnow)
├── db/
│   ├── database.py         # engine e sessão SQLAlchemy
│   ├── seed.py             # carga inicial idempotente
│   └── models/             # modelos SQLAlchemy separados por domínio (user, department, protocol, chat, memory, notification)
├── schemas/                # schemas Pydantic separados por domínio (common, auth, departamentos, protocolos, memoria, chat, notificacoes, dashboard)
├── services/               # regras de negócio e serviços compartilhados:
│   ├── memory/             # pacote de memória contextual (embeddings, short_term, long_term, snapshots, service)
│   ├── access_service.py   # filtros row-level de visibilidade de protocolos
│   ├── assignment_service.py# auto-atribuição por menor carga
│   ├── attachments_service.py# validação/sanitização unificada de anexos (protocolos e chat)
│   ├── chat_service.py     # persistência, hidratação e regras do chat interno
│   ├── department_rules.py # regras compartilhadas de campos restritos a MASTER
│   ├── email_service.py    # envio SMTP de recuperação de senha
│   ├── notification_service.py# persistência de notificações
│   ├── protocol_service.py # lógica de protocolos, templates, comentários, histórico e CSAT
│   ├── realtime_service.py # WebSocket manager e presença em memória
│   ├── sla_service.py      # cálculo de SLA em horas úteis, pausas e feriados
│   ├── sla_worker.py       # worker de varredura de prazos e escalonamento
│   ├── user_service.py     # regras de usuários e travas RBAC
│   ├── webhooks.py         # serviço de webhooks HMAC-SHA256 com retries/backoff e anti-SSRF
│   └── workflow_service.py # máquina de estados, intenções e handoff intersetorial
└── migrations/             # utilitário de migração SQLite -> PostgreSQL
alembic/versions/           # migrações versionadas (0001 a 0020_chat_v2)
deploy/
└── Caddyfile               # proxy reverso de produção (HTTP LAN / HTTPS Let's Encrypt + WebSocket)
docs/
├── PROXMOX_DEPLOY.md       # guia completo de deploy em produção no Proxmox VE
├── HERMES_INTEGRATION.md   # integração privada Lucía <-> Hermes (webhooks HMAC + API Key restrita)
└── REFATORACAO.md          # histórico de refatoração e decisões arquiteturais
scripts/
├── proxmox-deploy.sh       # bootstrap, preflight check, up, update e restore no Proxmox VE
├── backup-postgres.sh      # backup comprimido (pg_dump + gzip -t + retenção) compatível com cron
└── run-podman.sh           # execução local e suíte de testes via Podman (Linux/Fedora)
docker-compose.prod.yml     # stack de produção (PostgreSQL 17 + API + Frontend + Caddy)
.env.prod.example           # modelo de variáveis de ambiente para produção (Proxmox VE)
.github/workflows/          # ci.yml (lint, Postgres 17, rollback, smoke test, Docker, Caddy/Compose, CI Gate) e cd.yml (deploy pós-CI)
frontend/
├── nginx.conf              # roteamento SPA (fallback /index.html) e headers de segurança em produção
└── src/
    ├── services/           # api.js (cliente HTTP, sessão e URL WebSocket)
    ├── hooks/              # useRealtime, useDebounced
    ├── utils/              # constants.js, format.js, files.js, id.js
    ├── components/
    │   ├── ui/             # Badges, Modal, AttachmentPreviewModal, Toasts, ThemeToggle, ChartWidget
    │   ├── chat/           # ChatSidebar, ChatMessageList, ChatComposer, EmojiPickerPopover, GroupSettingsModal, modais e constants
    │   ├── departamentos/  # DepartamentoCard, DepartmentFormModal, HolidaysSection, TemplatesSection
    │   ├── memoria/        # SemanticSearchSection, ShortTermMemorySection, LongTermMemorySection, SnapshotsSection, MemoryAuditSection
    │   ├── protocolos/     # ProtocolTable, ProtocolFiltersBar, ProtocolDetail, ProtocolWorkflowPanel, ProtocolHistorySection, ProtocolCsatBox, NewProtocolModal e constants
    │   └── usuarios/       # UsersTable, UserFormModal, ResetPasswordModal, UserActionModals
    └── pages/              # LoginPage, Dashboard, Protocolos, Chat, Aprovacoes, Memoria,
                            # Usuarios, Departamentos, Roles, Mencoes, Notificacoes, Perfil
tests/
├── api/                    # testes integrados de endpoints, chat 2.0, anexos, cadastro, reset de senha, SLA/pausa, auto-atribuição, CSAT e notificações
├── migrations/             # testes do Alembic e do importador SQLite -> PostgreSQL
├── rbac/                   # testes da matriz de roles e das 4 travas de serviço
└── unit/                   # testes unitários de configuração e hardening de segurança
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

## Executar no Linux / Fedora (Podman ou nativo)

O projeto é compatível com **Fedora Linux** tanto via **Podman** (padrão no Fedora) quanto em execução nativa.

### Opção 1 — Com Podman puro (recomendado no Fedora)

Não requer `docker`, `podman-compose`, Python 3.14 nem Node.js instalados no host (apenas `podman`, já incluso no Fedora Workstation):

```bash
chmod +x scripts/run-podman.sh
./scripts/run-podman.sh up
```

Comandos úteis:

```bash
./scripts/run-podman.sh status        # estado dos containers
./scripts/run-podman.sh logs api      # logs da API (inclui senha inicial do MASTER)
./scripts/run-podman.sh test          # roda ruff, compileall e pytest em container Python 3.14
./scripts/run-podman.sh down          # para containers preservando o banco
./scripts/run-podman.sh down -v       # para containers e remove o volume do banco
```

Se preferir usar `podman compose` com o `docker-compose.yml` diretamente:

```bash
sudo dnf install -y podman-compose
export SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
podman compose up --build
```

### Opção 2 — Nativo no Fedora (sem container para API/Painel)

> **Nota sobre a versão do Python no Fedora 45+:** o projeto fixa Python **3.14** (`.python-version`) e utiliza `bcrypt==4.0.1` + `passlib==1.7.4` + `psycopg[binary]`. No Fedora 45, o `python3` do sistema é o **3.15**, que pode exigir compilação nativa das extensões ou falhar sem `python3.14`. Instale o `python3.14` (ou use a Opção 1 via Podman).

```bash
sudo dnf install -y python3.14 nodejs npm
./scripts/run-podman.sh db

python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export DATABASE_URL="postgresql+psycopg://lucia:lucia@localhost:5432/lucia"
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export CORS_ORIGINS="http://localhost:5173"
alembic upgrade head
python -m pytest -q
uvicorn app.main:app --reload
```

Em outro terminal para o painel:

```bash
cd frontend
npm install
npm run dev
```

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

`alembic upgrade head` aplica todas as revisões até `0020_chat_v2`.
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
| `ALERT_WEBHOOK_TIMEOUT_SECONDS` | `5` | Timeout por tentativa de envio de webhook (em segundos). |
| `ALERT_WEBHOOK_MAX_RETRIES` | `3` | Número máximo de tentativas de webhook em erros transitórios (408/429/5xx/rede). |
| `ALERT_WEBHOOK_RETRY_BACKOFF_SECONDS` | `1.0` | Base de backoff exponencial entre tentativas de webhook. |
| `HERMES_API_KEY` | `""` | API Key opcional (`X-API-Key` / `Bearer`) com escopo restrito (ler, abrir e comentar protocolos) para o agente Hermes. |
| `HERMES_ACTOR_NAME` | `"Agente Hermes"` | Nome exibido nos protocolos e comentários registrados pela conta de serviço do Hermes. |
| `HERMES_TENANT_KEY` | `"default"` | Tenant associado à conta de serviço do Hermes. |
| `HERMES_DEFAULT_ORIGIN_DEPARTMENT` | `"ti"` | Departamento de origem padrão quando o Hermes abrir protocolo sem informar origem. |
| `HERMES_WEBHOOK_ECHO_SELF` | `false` | Impede loop de webhook quando o próprio Hermes abre protocolo crítico. |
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

## Protocolos, modelos, anexos, SLA pausável, auto-atribuição e CSAT

- Solicitações são abertas entre departamentos diferentes (com suporte a até 5
  anexos PDF/imagem já na abertura) e segundo setor encadeado
  (`departamento_proximo_chave`). Ao concluir a etapa atual, o protocolo reabre
  automaticamente para o próximo setor.
- A listagem (`GET /protocolos`) suporta **filtros avançados** por `prioridade`,
  `responsavel_id` (`0` = sem atribuição), `modelo_id`, período (`criado_de` e
  `criado_ate`), atrasados e busca textual — refletidos também na exportação CSV.
- Cada setor pode cadastrar **modelos de protocolo** (`protocolo_modelos`) com
  campos estruturados (`text`, `textarea`, `select`, `number`, `date`), prioridade
  e SLA próprio em horas úteis, além de ativar a **atribuição automática por menor
  carga** (`auto_atribuicao`), que escolhe automaticamente o operador disponível
  (`disponivel` ou `home_office`) com menos protocolos ativos na abertura e no
  encaminhamento.
- Na tela de **Protocolos**, contas `ADMIN`/`MASTER` veem primeiro os protocolos
  ligados ao seu próprio setor e, abaixo, os demais setores.
- Protocolos em estado **Resolvido** ou **Cancelado** podem ser arquivados e
  restaurados (`POST /protocolos/{numero}/arquivar` e `/desarquivar`). Exclusão
  física não é utilizada.
- Comentários suportam `@menções` de usuários dos setores envolvidos e aceitam
  até 5 anexos em **PDF e imagem** (`PNG`, `JPEG`, `WEBP`, `GIF`, máx. 5 MB cada).
- O SLA é calculado em **horas úteis** (desconsiderando finais de semana e
  feriados em `feriados`) e **pausa automaticamente** em `AGUARDANDO_DADO` e
  `BLOQUEADO` (`sla_paused_at` / `sla_paused_seconds`), prorrogando o vencimento
  pelo tempo útil pausado ao retomar a execução e evitando alertas falsos.
- Ao concluir um protocolo como **Resolvido**, o solicitante pode registrar a
  **avaliação CSAT** (`POST /protocolos/{numero}/avaliacao`, nota 1 a 5 +
  comentário opcional), consolidada no **Dashboard** (`GET /dashboard/resumo`).

## Chat interno 2.0 e WebSocket

### Endpoints principais do Chat

| Método e Rota | Descrição |
|---|---|
| `GET /chat/contacts?q=termo` | Busca equipe interna ativa por nome, e-mail ou setor, retornando `is_online` e `online_status` (`ONLINE`, `OCUPADO`, `OFFLINE`). |
| `POST /chat/direct/{target_user_id}` | Abre ou cria conversa 1:1 sem duplicidade (`dm_key` único por par de usuários e tenant). |
| `POST /chat/groups` | Cria grupo rápido entre setores com os participantes selecionados. |
| `PATCH /chat/groups/{id}` | Renomeia um grupo interno. |
| `POST /chat/groups/{id}/members` | Adiciona novos participantes da equipe interna ao grupo. |
| `DELETE /chat/groups/{id}/members/{uid}` / `POST /chat/groups/{id}/leave` | Remove um membro (criador/admin) ou permite sair do grupo. |
| `GET /chat/conversations` | Lista conversas ordenadas por `last_message_at DESC` com última mensagem, `last_read_at` por participante e contagem de não lidas. |
| `GET /chat/conversations/{id}/messages?limit=50&before=...&q=...&somente_anexos=...` | Histórico com paginação por cursor (`before`), busca textual/por anexo, citações (`reply_to`) e reações agregadas. |
| `POST /chat/conversations/{id}/messages` | Envio via REST (com suporte a anexos e `reply_to_message_id`) e broadcast em tempo real. |
| `PATCH /chat/conversations/{id}/messages/{msg_id}` | Edita mensagem própria (`edited_at`) com atualização em tempo real (`dm_edited`). |
| `DELETE /chat/conversations/{id}/messages/{msg_id}` | Soft-delete de mensagem (autor ou admin/master), limpando anexos/reações (`dm_deleted`). |
| `POST /chat/conversations/{id}/messages/{msg_id}/reactions` | Alterna reação de emoji na mensagem com broadcast (`dm_reaction`). |
| `GET /chat/conversations/{id}/attachments/{att_id}` | Visualização ou download (`?download=true`) autenticado de anexos do chat. |
| `POST /chat/conversations/{id}/read` | Marca a conversa como lida, zera não lidas e emite confirmação de leitura (`dm_read`). |
| `POST /chat/conversations/{id}/convert-protocol` | Converte mensagens selecionadas da conversa em um protocolo oficial e vincula o número às mensagens. |

### Fluxo WebSocket (`/ws`)

- Autenticação por ticket de uso único válido por 60 segundos obtido em
  `POST /auth/ws-ticket` (armazenado como digest SHA-256 em `ws_tickets`).
- O `WSManager` mantém `active_connections: dict[int, list[WebSocket]]` (suportando
  múltiplas abas por usuário), notificando presença (`chat_presence`) ao conectar e
  desconectar.
- Mensagens `{"type": "dm_send", "conversation_id": ..., "content": "...", "reply_to_message_id": ...}`
  são validadas quanto à permissão `chat:internal_access` e participação na
  conversa, persistidas em `direct_messages` e entregues apenas aos participantes.
- Eventos `dm_typing` (indicador *"digitando..."*), `dm_read` (confirmação de
  leitura `✓✓`), `dm_edited`, `dm_deleted`, `dm_reaction` e `chat_group_updated`
  mantêm todas as abas e participantes sincronizados em tempo real.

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

## Testes, Lint e CI/CD

Na raiz do projeto, com o ambiente virtual ativo:

```powershell
python -m ruff check app tests alembic
python -m pytest -q
```

Para validar auditoria e build de produção do frontend:

```powershell
Set-Location .\frontend
npm audit --omit=dev --audit-level=high
npm run build
```

### Pipeline automatizado (GitHub Actions)

- **CI ([.github/workflows/ci.yml](./.github/workflows/ci.yml))**: executa em todos
  os pushes e PRs para `main` com `ruff check`, validação de head único do Alembic,
  teste de rollback/reaplicação (`alembic downgrade -1 && alembic upgrade head`) e
  suíte completa `pytest` contra **PostgreSQL 17**, **smoke test** real do Uvicorn
  (`/health`, `/auth/login`, `/auth/me`, `/auth/forgot-password`), `npm audit`,
  build Vite, build das imagens Docker (`Dockerfile` e `frontend/Dockerfile`) e o
  agregador **`CI Gate`** para proteção de branch.
- **CD ([.github/workflows/cd.yml](./.github/workflows/cd.yml))**: dispara o
  deploy de produção no Render (`RENDER_DEPLOY_HOOK_URL`) **somente após o CI
  passar na `main`**, seguido de verificação automática de saúde em
  `${PRODUCTION_API_URL}/health`.

## Deploy

### Produção em VM Linux / Proxmox VE (recomendado para rede interna / on-premise)

O projeto inclui uma stack completa de produção em [docker-compose.prod.yml](./docker-compose.prod.yml) com **PostgreSQL 17**, **FastAPI** (usuário não-root), **React/Nginx** e **Caddy** (HTTP LAN ou HTTPS automático via Let's Encrypt, com suporte nativo a WebSocket em `/api/ws` e `VITE_API_URL=/api`).

Consulte o passo a passo completo em [docs/PROXMOX_DEPLOY.md](./docs/PROXMOX_DEPLOY.md):

```bash
./scripts/proxmox-deploy.sh init --ip 192.168.1.50
./scripts/proxmox-deploy.sh check
./scripts/proxmox-deploy.sh up
```

Para integrar o agente **Hermes** via VLAN/rede privada no Proxmox VE (webhooks assinados com HMAC-SHA256 + `HERMES_API_KEY` de menor privilégio), consulte [docs/HERMES_INTEGRATION.md](./docs/HERMES_INTEGRATION.md).

### Deploy em nuvem (Render ou PaaS)

Para produção em PaaS, configure `DATABASE_URL` (PostgreSQL gerenciado), `SECRET_KEY`,
`ADMIN_EMAIL`, `ADMIN_PASSWORD`, `CORS_ORIGINS`, `FRONTEND_URL` e as credenciais
`SMTP_*` para recuperação de senha (veja [render.yaml](./render.yaml)). Desative
`ENABLE_API_DOCS=false` e ative `ENABLE_HSTS=true` atrás de HTTPS. Não utilize as
credenciais locais do Compose em produção.

O container do frontend ([frontend/Dockerfile](./frontend/Dockerfile)) inclui
[frontend/nginx.conf](./frontend/nginx.conf) com fallback SPA (`try_files`) para
rotas diretas como `/reset-password?token=...`.

Docker e Render iniciam o Uvicorn com `--proxy-headers --forwarded-allow-ips='*'`
para respeitar o IP encaminhado pelo proxy reverso no rate-limit. Use essa flag
apenas atrás de um proxy confiável.

Para histórico de decisões arquiteturais e melhorias anteriores, consulte
[docs/REFATORACAO.md](./docs/REFATORACAO.md).
