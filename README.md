# Lucía — Sistema de Atendimento

Aplicação para registrar e acompanhar solicitações de atendimento. O projeto tem
uma API em FastAPI e um painel em React/Vite, com dashboard, protocolos,
atendentes, departamentos e notificações em tempo real.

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
├── db/                     # conexão, helpers e seed do MongoDB
├── migrations/             # ferramentas de migração de dados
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
sem instalar Python, Node.js ou configurar o Atlas. O Compose inicia a API, o
painel e um MongoDB local; os dados do banco ficam no volume `mongo_data`.

Na raiz do projeto, no PowerShell, gere uma chave para esta sessão e inicie os
serviços:

```powershell
$env:SECRET_KEY = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
docker compose up --build
```

Abra <http://localhost:5173> para o painel e <http://localhost:8000/docs> para
a documentação da API. Para parar os serviços, use `Ctrl+C` e depois
`docker compose down`. Os dados do MongoDB permanecem no volume para a próxima
execução. Para removê-los também, use `docker compose down -v`.

O primeiro início cria os dados iniciais. Se `ADMIN_PASSWORD` não estiver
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

### 1. Configurar o MongoDB Atlas

Crie um cluster no MongoDB Atlas, um usuário de banco de dados e configure o
acesso de rede para a API. Copie a connection string do Atlas para o arquivo
`.env` na raiz:

```dotenv
MONGODB_URI=mongodb+srv://<usuario>:<senha>@<cluster>/
MONGODB_DATABASE=lucia
SECRET_KEY=<chave-gerada>
```

Substitua os marcadores pelos dados do seu cluster e codifique caracteres
especiais da senha na URL. Remova a variável antiga `DATABASE_URL`, se ainda
existir no `.env`. Não compartilhe nem versione esse arquivo.
Gere `SECRET_KEY` com
`python -c "import secrets; print(secrets.token_urlsafe(48))"`.

### 2. Preparar e iniciar a API

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
uvicorn app.main:app --reload
```

Se o ambiente virtual já estiver ativo, não é necessário criá-lo novamente.
Com a API em execução:

- Documentação interativa: <http://localhost:8000/docs>
- Verificação de saúde: <http://localhost:8000/health>

O primeiro início cria as coleções, índices e departamentos padrão. As
configurações `ADMIN_EMAIL` e `ADMIN_PASSWORD` são usadas somente se ainda não
houver usuário cadastrado.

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
separadamente.

## Configuração da API

As configurações podem vir de variáveis de ambiente ou de um arquivo `.env` na
raiz. As principais são:

| Variável | Uso |
|---|---|
| `MONGODB_URI` | Connection string do MongoDB Atlas. |
| `MONGODB_DATABASE` | Nome da base; por padrão, `lucia`. |
| `SECRET_KEY` | Chave de assinatura dos tokens. Obrigatória fora do MongoDB local. |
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
`departamentos.update`, `usuarios.create` e `atendentes.delete`. A API valida as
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

O admin consulta protocolos de todos os setores. Outros papéis ficam limitados
ao próprio setor; usuários sem setor não recebem protocolos. O dashboard, as
rotas de detalhe e as notificações WebSocket aplicam o mesmo escopo. A API
limita tentativas de login a cinco por combinação de IP e e-mail em uma janela
de 15 minutos. E-mails são validados e normalizados para minúsculas.

Protocolos podem ser atribuídos a atendentes ativos do mesmo setor por usuários
com `protocolos.update`. O painel oferece o filtro “Meus protocolos”; ele
identifica o atendente pelo mesmo e-mail da conta autenticada. Sem cadastro de
atendente com esse e-mail, a lista pessoal fica vazia. O histórico e os
comentários são internos e seguem o mesmo escopo de setor; comentários exigem
`protocolos.update`. Exclusão física de protocolos não é oferecida: use o
status `Cancelado`. Criação, alterações de status, atribuições e comentários
ficam registrados no histórico.

Quem tem `departamentos.update` configura o SLA em horas corridas na tela de
Departamentos (de 1 a 8760 horas; vazio desativa o prazo). O prazo configurado
é copiado para protocolos novos, portanto mudanças futuras não alteram o prazo
dos protocolos existentes. Protocolos ativos além do prazo aparecem como
atrasados; resolução e cancelamento encerram a contagem. O dashboard apresenta
atrasos por departamento e o tempo médio entre criação e resolução por
departamento e no total. Cancelados não entram na média de resolução.

O WebSocket é autenticado por tickets de uso único, válidos por 60 segundos:
o painel os solicita em `POST /auth/ws-ticket` e os utiliza ao abrir `/ws`.
### Importar dados do antigo SQLite

Se já houver dados em `lucia.db`, faça a importação **antes de iniciar a API
com o novo banco**. O destino no Atlas precisa estar vazio; a ferramenta
interrompe a importação se encontrar dados para evitar duplicações.

Com `MONGODB_URI` e `MONGODB_DATABASE` configurados no `.env`, execute na raiz:

```powershell
python -m app.migrations.migrate_sqlite_to_mongo .\lucia.db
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

### Provisionar no Render com Terraform

O arquivo `main.tf` provisiona um Web Service para a API e um site estático
para o painel. A API usa a base `lucia_teste`; escolha uma base vazia para que
o primeiro administrador seja criado com a senha gerada pelo Terraform.

No Windows, instale o Terraform (por exemplo, com
`winget install Hashicorp.Terraform`) e abra um novo PowerShell. Na página
**Account Settings** do Render, crie uma API key. O Owner ID é o ID do
workspace/conta e normalmente começa com `tea-` ou `usr-`; ele não é a API key
(que pode começar com `rnd-`).

Na raiz do repositório, defina as credenciais do provedor. A API key é pedida
como entrada oculta:

```powershell
$secureKey = Read-Host "Render API key" -AsSecureString
$env:RENDER_API_KEY = [System.Net.NetworkCredential]::new("", $secureKey).Password
$env:RENDER_OWNER_ID = "tea-SEU_OWNER_ID"
```

Crie o arquivo local de variáveis a partir do exemplo e substitua os valores
pelos dados reais do MongoDB Atlas e pelo e-mail administrativo:

```powershell
Copy-Item .\terraform.tfvars.example .\terraform.tfvars
notepad .\terraform.tfvars
```

Não coloque a API key, a URI do banco ou senhas no Git. `terraform.tfvars`,
arquivos de state e planos estão ignorados pelo `.gitignore`. O state local
contém a URI e os segredos gerados: mantenha-o privado e faça backup seguro.

Inicialize, valide e revise o plano antes de criar recursos:

```powershell
terraform init
terraform validate
terraform plan
terraform apply
```

Após confirmar o apply, consulte os endereços e obtenha a senha inicial do
administrador:

```powershell
terraform output -raw api_url
terraform output -raw panel_url
terraform output -raw admin_password
Invoke-RestMethod "$(terraform output -raw api_url)/health"
Start-Process (terraform output -raw panel_url)
```

Guarde a senha em local seguro e troque-a após o primeiro login. Ela só será a
senha do admin quando a base estiver vazia na primeira inicialização. Não
compartilhe o state nem a saída do comando de senha.

### API

O arquivo `render.yaml` prepara a API como Web Service no Render. Crie o serviço
a partir do repositório e informe as variáveis solicitadas:

- `MONGODB_URI`: connection string do Atlas.
- `MONGODB_DATABASE`: nome da base.
- `SECRET_KEY`: gere uma chave com
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- `ADMIN_EMAIL` e `ADMIN_PASSWORD`: credenciais iniciais do administrador.
- `CORS_ORIGINS`: origem pública do painel, sem barra final.

No Atlas, crie um usuário de banco com permissões apenas na base da aplicação e
permita a conexão de rede do serviço do Render. Não use a chave secreta de
desenvolvimento em produção.

### Painel

Publique `frontend` como site estático (por exemplo, no Render) e defina
`VITE_API_URL` com a URL pública da API, sem `/` no final. Recompile/republique
o painel depois de alterar essa variável. A origem do painel deve constar em
`CORS_ORIGINS` na API para login, chamadas HTTP e WebSocket funcionarem.

## Interface

O painel usa um tema claro, com tons suaves de verde e azul-petróleo, layout
responsivo, gráficos de status e atividade recente. As páginas incluem visão
geral, protocolos, atendentes, departamentos e notificações em tempo real.

Para detalhes sobre as mudanças de desempenho e decisões da refatoração, veja
[REFATORACAO.md](./REFATORACAO.md).
