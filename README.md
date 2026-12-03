# Lucía — Sistema de Atendimento

Aplicação para registrar e acompanhar solicitações de atendimento. O projeto tem
uma API em FastAPI e um painel em React/Vite, com dashboard, protocolos,
usuários, departamentos e notificações em tempo real.

## Requisitos

- Python 3.14
- Node.js e npm

A versão de Python do projeto está indicada em `.python-version`.

## Estrutura do projeto

```text
app/
├── main.py                 # ponto de entrada da API (uvicorn app.main:app)
├── api/routers/            # endpoints FastAPI
├── core/                   # configuração, segurança e permissões RBAC
├── db/                     # modelos, conexão e seed do PostgreSQL
├── migrations/             # Alembic e ferramentas de migração de dados
├── services/               # serviços compartilhados, como WebSocket
└── schemas.py              # modelos de entrada e saída da API
frontend/                   # painel React/Vite
tests/
├── api/
├── migrations/
└── rbac/
```

O painel, dependências, CI e configurações de deploy permanecem em seus
diretórios/locais próprios. Os testes continuam sendo executados da raiz com
`python -m pytest -q`.

## Executar localmente com Docker

Com Docker Desktop e o Compose v2 instalados, é possível iniciar a aplicação
sem instalar Python ou Node.js. O Compose inicia a API, o painel e um
PostgreSQL local; os dados do banco ficam no volume `postgres_data`.

Na raiz do projeto, no PowerShell, gere uma chave para esta sessão e inicie os
serviços:

```powershell
$env:SECRET_KEY = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
docker compose up --build
```

Abra <http://localhost:5173> para o painel e <http://localhost:8000/docs> para
a documentação da API. Para parar os serviços, use `Ctrl+C` e depois
`docker compose down`. Os dados do PostgreSQL permanecem no volume para a próxima
execução. Para removê-los também, use `docker compose down -v`.

Para permitir testes em outra máquina da mesma rede, copie `.env.example` para
`.env`, defina `SECRET_KEY` com uma chave aleatória e `LAN_HOST` com o IPv4
local desta máquina. Se a aplicação já estiver em uso, mantenha a `SECRET_KEY`
atual para preservar as sessões. Depois reconstrua os serviços com
`docker compose up -d --build`. A outra máquina acessa
`http://<LAN_HOST>:5173`. O IP pode mudar conforme a rede; confira novamente
antes de compartilhar. O PostgreSQL fica apenas na rede interna do Docker e não
é publicado no host.

O container aplica `alembic upgrade head` antes de iniciar a API. O primeiro
início cria os dados iniciais. Se `ADMIN_PASSWORD` não estiver
configurada, a senha aleatória do administrador inicial aparece nos logs da
API (`docker compose logs api`); guarde-a e troque-a após o login. A chave
gerada acima só vale enquanto a variável existir no terminal. Para manter os
tokens válidos entre sessões, guarde o mesmo valor em `SECRET_KEY` no `.env`
local (não versionado) antes de reiniciar; gerar outra chave invalida os tokens
anteriores. Essa configuração é somente para desenvolvimento local; não use
os serviços ou credenciais padrão em produção.

## Executar localmente no Windows

Abra um PowerShell na pasta do projeto. Se `py -3.14` não estiver disponível,
use `python` quando ele já apontar para Python 3.14.

### 1. Configurar o PostgreSQL

Inicie o PostgreSQL local pelo Compose:

```powershell
docker compose up -d postgres
```

Configure a conexão e a chave no arquivo `.env` na raiz:

```dotenv
DATABASE_URL=postgresql+psycopg://lucia:lucia@localhost:5432/lucia
SECRET_KEY=<chave-gerada>
```

Não compartilhe nem versione esse arquivo. Gere `SECRET_KEY` com
`python -c "import secrets; print(secrets.token_urlsafe(48))"`.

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

Se o ambiente virtual já estiver ativo, não é necessário criá-lo novamente.
Com a API em execução:

- Documentação interativa: <http://localhost:8000/docs>
- Verificação de saúde: <http://localhost:8000/health>

`alembic upgrade head` cria/atualiza o schema antes do início da API. O seed
cria departamentos, roles e administrador padrão; `ADMIN_EMAIL` e
`ADMIN_PASSWORD` são usadas somente se ainda não houver usuário cadastrado.

### 3. Preparar e iniciar o painel

Em outro terminal PowerShell:

```powershell
Set-Location .\frontend
npm install
npm run dev
```

Abra o endereço indicado pelo Vite, normalmente <http://localhost:5173>.

Para apontar o painel para uma API diferente, crie ou ajuste `frontend\.env`:

```dotenv
VITE_API_URL=http://localhost:8000
```

Na API, configure `CORS_ORIGINS=http://localhost:5173` para permitir o painel
local. O padrão é vazio e não libera origens automaticamente.

Reinicie o Vite depois de alterar esse arquivo. A URL deve ser a origem da API,
sem `/` no final. O endereço usado pelo painel em produção deve ser configurado
separadamente durante o build. Se `VITE_API_URL` estiver ausente no build de
produção, o painel exibirá uma mensagem de configuração em vez de uma tela
branca.

## Configuração da API

As configurações podem vir de variáveis de ambiente ou de um arquivo `.env` na
raiz. As principais são:

| Variável | Uso |
|---|---|
| `DATABASE_URL` | URL de conexão PostgreSQL; localmente, Compose em `localhost:5432`. |
| `SECRET_KEY` | Chave de assinatura dos tokens. Obrigatória fora do banco local. |
| `CORS_ORIGINS` | Origens permitidas, separadas por vírgula. |
| `ADMIN_EMAIL` | E-mail usado para criar o primeiro usuário administrador. |
| `ADMIN_PASSWORD` | Senha usada para criar o primeiro usuário administrador. |
| `TOKEN_HORAS` | Duração dos tokens de autenticação, em horas. |
| `TIMEZONE` | Fuso horário dos dados do dashboard. |

`ADMIN_PASSWORD` fica vazio por padrão. Se não for configurada antes da criação
do primeiro admin, a API gera uma senha aleatória e a registra no log de
inicialização; copie-a de forma segura e troque-a após o primeiro login.
`CORS_ORIGINS` também fica vazio por padrão (nenhuma origem liberada). Em
desenvolvimento local, permita explicitamente `http://localhost:5173`; em
produção, configure somente a origem pública do painel.

Defina `ADMIN_EMAIL` e `ADMIN_PASSWORD` antes da primeira inicialização para
escolher as credenciais do administrador inicial. Não compartilhe nem versione
arquivos `.env` ou chaves secretas.

## Controle de acesso (RBAC)

O acesso é concedido pelas permissões da role associada ao usuário. As roles
iniciais são `admin` e `atendente`: `admin` recebe as permissões do catálogo,
enquanto `atendente` consulta o dashboard e consulta, cria e atualiza
protocolos. As demais ações ficam negadas até que sejam atribuídas a uma role.

O catálogo separa permissões por recurso e ação, por exemplo
`protocolos.read`, `protocolos.create`, `protocolos.update`,
`departamentos.update`, `usuarios.create` e `usuarios.update`. A API valida as
permissões em cada endpoint; esconder uma opção no painel não substitui essa
verificação.

Usuários têm uma role (`papel`) e um setor (`departamento_chave`). O setor
`dev` é criado junto com `ti`. A consulta de roles e do catálogo está em
`GET /roles` e `GET /roles/permissoes`; a criação fica em `POST /roles`.
Mesmo com a permissão `roles.create`, a API só aceita criar roles de usuários
ativos dos setores `ti` ou `dev`. Um administrador inicial sem setor não pode
criar roles: use `POST /usuarios` para cadastrar um usuário administrativo no
setor de TI ou Dev e faça login com essa conta.

Usuários e roles podem ser cadastrados também nas respectivas telas do painel.

As solicitações são exclusivamente entre departamentos diferentes. Usuários
abrem solicitações a partir do próprio setor; o admin escolhe origem e destino.
Também é possível indicar um segundo destino opcional. O primeiro destino
trabalha a etapa atual e, ao resolvê-la, a solicitação reabre automaticamente
para o próximo setor; só a resolução da última etapa encerra o protocolo. Quem
abriu e os setores envolvidos podem consultar e comentar; somente o setor da
etapa atual ou o admin pode alterar status e atribuição. Usuários sem setor só
veem solicitações que abriram. O dashboard, as rotas de detalhe e as
notificações WebSocket aplicam o mesmo escopo. A API
limita tentativas de login a cinco por combinação de IP e e-mail em uma janela
de 15 minutos. E-mails são validados e normalizados para minúsculas.

Administradores com `usuarios.update` podem editar, desativar/reativar contas
e redefinir senhas. Desativar, alterar acesso ou redefinir a senha invalida as
sessões existentes. O responsável de um protocolo é um usuário ativo do setor
de destino; o filtro “Meus protocolos” usa diretamente a conta autenticada.
O histórico e os comentários são internos e seguem o mesmo escopo de setor;
comentários exigem `protocolos.update` e podem mencionar usuários ativos dos
setores envolvidos com `@`. Menções geram notificações individuais persistidas
no servidor e aparecem na aba **Menções**. Alterações de status, atribuições,
comentários e encaminhamentos geram alertas em tempo real com o detalhe da ação.
Exclusão física de protocolos não é oferecida: use o status `Cancelado`.
Criação, alterações de status, atribuições e comentários ficam registrados no
histórico. Registros antigos de atendentes são preservados e as atribuições
são migradas para usuários com e-mail igual.

Quem tem `departamentos.update` configura o SLA em horas corridas na tela de
Departamentos (de 1 a 8760 horas; vazio desativa o prazo). O prazo configurado
é copiado para protocolos novos, portanto mudanças futuras não alteram o prazo
dos protocolos existentes. Protocolos ativos além do prazo aparecem como
atrasados; resolução e cancelamento encerram a contagem. O dashboard apresenta
atrasos por departamento e o tempo médio entre criação e resolução por
departamento e no total. Cancelados não entram na média de resolução.

O WebSocket é autenticado por tickets de uso único, válidos por 60 segundos:
o painel os solicita em `POST /auth/ws-ticket` e os utiliza ao abrir `/ws`.
Alertas gerais em tempo real ficam salvos no navegador por usuário (até 100
eventos); menções ficam persistidas no servidor e sincronizam entre dispositivos.
A busca parcial de protocolos usa índices trigram do PostgreSQL; a extensão
`pg_trgm` é habilitada pela migração inicial do Alembic.

### Importar dados do antigo SQLite

Se já houver dados em `lucia.db`, faça a importação **antes da primeira
inicialização da API**. Inicie o PostgreSQL e configure `DATABASE_URL`; a
ferramenta aplica as migrações e exige que as tabelas de destino estejam vazias.

Execute na raiz:

```powershell
python -m app.migrations.migrate_sqlite_to_postgres .\lucia.db
```

O importador mantém os IDs, protocolos, usuários e senhas existentes. Guarde
uma cópia de segurança do arquivo SQLite e confira a contagem exibida antes de
continuar.

## Testes e build

Na raiz do projeto, com o ambiente virtual ativado:

```powershell
python -m pytest -q
```

Para verificar o build de produção do painel:

```powershell
Set-Location .\frontend
npm run build
```

## Deploy

Para produção, configure `DATABASE_URL` com a URL de um PostgreSQL gerenciado,
além de `SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` e `CORS_ORIGINS`. Não use
as credenciais locais do Compose em produção. O `render.yaml` declara o recurso
`lucia-postgres`, mas a API continua usando `DATABASE_URL` configurada
manualmente para preservar a conexão existente. O plano Free do Render tem
validade limitada e não deve ser usado para dados de produção.

## Interface

Em produção, Docker e Render iniciam o Uvicorn com `--proxy-headers
--forwarded-allow-ips='*'` para usar o IP encaminhado pelo proxy no limite de
tentativas de login. Use essa configuração somente atrás de um proxy confiável.
Falhas e bloqueios de login registram o endereço observado no log como `ip=...`.

O painel usa um tema claro, com tons suaves de verde e azul-petróleo, layout
responsivo, gráficos de status e atividade recente. As páginas incluem visão
geral, protocolos, usuários, departamentos e notificações em tempo real.

Para detalhes sobre as mudanças de desempenho e decisões da refatoração, veja
[REFATORACAO.md](./REFATORACAO.md).
