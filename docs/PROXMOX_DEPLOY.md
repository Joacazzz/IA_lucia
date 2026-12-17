# Deploy do Sistema Lucía no Proxmox VE

Guia completo e objetivo para colocar o **IA_lucia** em produção numa VM Linux no **Proxmox VE**, usando `docker-compose.prod.yml` (PostgreSQL 17 + FastAPI não-root + React/Nginx + Caddy com suporte nativo a HTTPS automático e WebSocket).

---

## 1. Criar e preparar a VM no Proxmox VE

- **SO**: Ubuntu Server 24.04 LTS ou Debian 12
- **Recursos recomendados**: `2 vCPUs`, `2–4 GB RAM`, `30 GB` de disco (SCSI VirtIO + *Discard* + *SSD emulation*)
- **Rede**: `vmbr0` com **IP fixo** (ex.: `192.168.1.50`) — e VLAN/bridge privada opcional se for integrar o agente Hermes
- **Opções da VM**: habilitar **Start at boot** e **QEMU Guest Agent**

Dentro da VM via SSH:
```bash
sudo apt update && sudo apt install -y git curl ca-certificates ufw qemu-guest-agent
sudo systemctl enable --now qemu-guest-agent

# Instalar Docker Engine + Docker Compose v2
curl -fsSL https://get.docker.com | sudo sh
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
newgrp docker
```

### Firewall básico da VM (UFW)
```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp comment 'SSH'
sudo ufw allow 80/tcp comment 'HTTP Lucía (Caddy)'
sudo ufw allow 443/tcp comment 'HTTPS Lucía (Caddy)'
sudo ufw enable
sudo ufw status
```

> O PostgreSQL permanece isolado na rede interna Docker (`lucia_net`), sem porta exposta no host.

---

## 2. Clonar e configurar o `.env`

```bash
sudo mkdir -p /opt/IA_lucia && sudo chown "$USER":"$USER" /opt/IA_lucia
git clone https://github.com/Joacazzz/IA_lucia.git /opt/IA_lucia
cd /opt/IA_lucia
```

### Opção rápida (recomendada) — bootstrap automatizado

Use o script `scripts/proxmox-deploy.sh`, que gera `POSTGRES_PASSWORD`, `SECRET_KEY` e `ADMIN_PASSWORD` com entropia forte em formato seguro para URL e aplica `chmod 600 .env`:

- **Acesso interno por IP (HTTP porta 80)**:
  ```bash
  ./scripts/proxmox-deploy.sh init --ip 192.168.1.50
  ```
- **Acesso por domínio com HTTPS automático (Let's Encrypt via Caddy)**:
  ```bash
  ./scripts/proxmox-deploy.sh init --domain lucia.seudominio.com.br
  ```
- **Já incluindo segredos da integração com o agente Hermes**:
  ```bash
  ./scripts/proxmox-deploy.sh init --ip 192.168.1.50 --with-hermes
  ```

### Opção manual

```bash
cp .env.prod.example .env
chmod 600 .env

# Gere chaves fortes (use hex para garantir compatibilidade total):
openssl rand -hex 32   # SECRET_KEY
openssl rand -hex 24   # POSTGRES_PASSWORD
openssl rand -hex 16   # ADMIN_PASSWORD
```

Edite `.env`:
- **Acesso interno por IP (HTTP porta 80)**:
  ```env
  SITE_ADDRESS=:80
  FRONTEND_URL=http://192.168.1.50
  CORS_ORIGINS=http://192.168.1.50
  VITE_API_URL=/api
  ENABLE_HSTS=false
  ENABLE_API_DOCS=false
  ```
- **Acesso por domínio com HTTPS automático (Let's Encrypt via Caddy)**:
  ```env
  SITE_ADDRESS=lucia.seudominio.com.br
  FRONTEND_URL=https://lucia.seudominio.com.br
  CORS_ORIGINS=https://lucia.seudominio.com.br
  VITE_API_URL=/api
  ENABLE_HSTS=true
  ENABLE_API_DOCS=false
  ```

> **Por que `VITE_API_URL=/api`?** Como o Caddy serve o painel (`/`) e a API (`/api/*`, incluindo WebSocket `/api/ws` → `/ws`) na **mesma origem**, o frontend resolve automaticamente HTTP/HTTPS e `ws://`/`wss://` em tempo de execução. Assim você pode trocar o IP da VM ou migrar para domínio HTTPS sem precisar reconstruir a imagem do frontend.

---

## 3. Validar e subir o sistema

```bash
./scripts/proxmox-deploy.sh check
./scripts/proxmox-deploy.sh up
```

(Ou manualmente: `docker compose -f docker-compose.prod.yml up -d --build`)

Verifique saúde dos serviços:
```bash
./scripts/proxmox-deploy.sh status
curl -sS http://127.0.0.1/api/health
# Resposta esperada: {"status":"ok","database":"ok"}
```

- O container `api` executa `alembic upgrade head` automaticamente na inicialização e roda como usuário não-root (`lucia`).
- O endpoint `/api/health` valida a conexão real com o PostgreSQL (`SELECT 1`).
- O Caddy aguarda `api` e `frontend` saudáveis (`service_healthy`) antes de expor o tráfego nas portas 80/443.
- Após o primeiro login com `ADMIN_EMAIL` / `ADMIN_PASSWORD`, altere a senha do usuário `MASTER` na tela **Perfil**.

---

## 4. Integração privada com o agente Hermes (opcional)

Se você roda o agente **Hermes** em outra VM/LXC no mesmo Proxmox VE, configure `ALERT_WEBHOOK_URL`, `ALERT_WEBHOOK_SECRET` e `HERMES_API_KEY` no `.env` e siga o guia dedicado em [HERMES_INTEGRATION.md](./HERMES_INTEGRATION.md).

---

## 5. Atualizações futuras (manual ou automática via GitHub Actions)

### Atualização manual
O comando abaixo faz backup prévio do PostgreSQL, aplica `git pull --ff-only`, reconstrói os containers e valida `/api/health`:

```bash
cd /opt/IA_lucia
./scripts/proxmox-deploy.sh update
```

### Atualização automática (GitHub Actions Self-Hosted Runner)
O workflow [.github/workflows/cd.yml](../.github/workflows/cd.yml) possui o job `deploy-proxmox` configurado para rodar em um **Self-Hosted Runner** com a label `proxmox-lucia`. Sempre que o **CI** passar em um push/merge na `main` (ou via *Run workflow* manual), o runner executa automaticamente `./scripts/proxmox-deploy.sh update` em `/opt/IA_lucia` com trava `flock`, backup automático do PostgreSQL e validação de `/api/health`.

---

## 6. Backup automático e restauração

O script `scripts/backup-postgres.sh` gera backups comprimidos (`backups/lucia-YYYYMMDD-HHMMSS.sql.gz`), valida a integridade com `gzip -t`, funciona de forma segura via `cron` e aplica retenção automática (padrão: 14 dias).

### Agendar via `cron` (diariamente às 02:30)
```bash
crontab -e
```
Adicione:
```cron
30 2 * * * /opt/IA_lucia/scripts/backup-postgres.sh >> /var/log/lucia-backup.log 2>&1
```

Garanta permissão de escrita no arquivo de log (se não estiver no crontab do `root`):
```bash
sudo touch /var/log/lucia-backup.log && sudo chown "$USER":"$USER" /var/log/lucia-backup.log
```

### Restaurar um backup
```bash
cd /opt/IA_lucia
./scripts/proxmox-deploy.sh restore backups/lucia-YYYYMMDD-HHMMSS.sql.gz
```

O comando valida o `.sql.gz` com `gzip -t`, para a `api`, restaura o banco usando `POSTGRES_USER`/`POSTGRES_DB` do `.env` com `psql -v ON_ERROR_STOP=1`, reinicia a `api` e confirma `/api/health`.

---

## Notas operacionais
- **Não aumente `--workers` do Uvicorn**: o `WSManager` mantém conexões WebSocket e presença em memória do processo (manter 1 worker).
- Combine o `pg_dump` diário com o backup agendado da VM no Proxmox VE (ou Proxmox Backup Server), com o **QEMU Guest Agent** ativo para *fs-freeze* consistente.
- O `docker-compose.prod.yml` já configura rotação de logs JSON (`10m` × 3 arquivos por container) e `restart: unless-stopped` para recuperação automática após reinicializações da VM.
