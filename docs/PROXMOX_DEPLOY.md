# Deploy do Sistema Lucía no Proxmox VE

Guia objetivo para rodar o **IA_lucia** em produção numa VM Linux no **Proxmox VE**, usando `docker-compose.prod.yml` (PostgreSQL 17 + FastAPI + React/Nginx + Caddy com suporte nativo a HTTPS e WebSocket).

---

## 1. Criar a VM no Proxmox VE

- **SO**: Ubuntu Server 24.04 LTS ou Debian 12
- **Recursos recomendados**: `2 vCPUs`, `2–4 GB RAM`, `30 GB` de disco (SCSI VirtIO + *Discard*)
- **Rede**: `vmbr0` com **IP fixo** (ex.: `192.168.1.50`)
- **Opções**: habilitar **Start at boot** e **QEMU Guest Agent**

Dentro da VM via SSH:
```bash
sudo apt update && sudo apt install -y git curl ca-certificates qemu-guest-agent
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker
```

---

## 2. Clonar e configurar o `.env`

```bash
sudo mkdir -p /opt/IA_lucia && sudo chown "$USER":"$USER" /opt/IA_lucia
git clone https://github.com/Joacazzz/IA_lucia.git /opt/IA_lucia
cd /opt/IA_lucia
cp .env.prod.example .env
chmod 600 .env
```

Gere chaves fortes para `SECRET_KEY` e `POSTGRES_PASSWORD`:
```bash
openssl rand -hex 32
openssl rand -base64 24
```

Edite `.env`:
- **Acesso interno por IP (HTTP porta 80)**:
  ```env
  SITE_ADDRESS=:80
  FRONTEND_URL=http://192.168.1.50
  CORS_ORIGINS=http://192.168.1.50
  VITE_API_URL=http://192.168.1.50/api
  ENABLE_HSTS=false
  ```
- **Acesso por domínio com HTTPS automático (Let's Encrypt via Caddy)**:
  ```env
  SITE_ADDRESS=lucia.seudominio.com.br
  FRONTEND_URL=https://lucia.seudominio.com.br
  CORS_ORIGINS=https://lucia.seudominio.com.br
  VITE_API_URL=https://lucia.seudominio.com.br/api
  ENABLE_HSTS=true
  ```

---

## 3. Subir o sistema

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

Verifique saúde dos serviços:
```bash
docker compose -f docker-compose.prod.yml ps
curl -sS http://localhost/api/health
```

- O container `api` executa `alembic upgrade head` automaticamente na inicialização.
- O Caddy encaminha `/api/*` (incluindo o WebSocket `/api/ws` → `/ws`) para `api:8000` e todas as demais rotas para `frontend:80`.
- O PostgreSQL permanece isolado na rede interna Docker, sem porta pública exposta.

---

## 4. Atualizações futuras

```bash
cd /opt/IA_lucia
./scripts/backup-postgres.sh
git pull --ff-only
docker compose -f docker-compose.prod.yml up -d --build
```

> Sempre que alterar `VITE_API_URL` no `.env`, reconstrua o container `frontend` (`--build`), pois a variável é embutida no bundle do Vite durante o build.

---

## 5. Backup automático e restauração

O script `scripts/backup-postgres.sh` gera backups comprimidos (`backups/lucia-YYYYMMDD-HHMMSS.sql.gz`), valida a integridade com `gzip -t` e aplica retenção automática (padrão: 14 dias).

### Agendar via `cron` (diariamente às 02:30)
```bash
crontab -e
```
Adicione:
```cron
30 2 * * * /opt/IA_lucia/scripts/backup-postgres.sh >> /var/log/lucia-backup.log 2>&1
```

### Restaurar um backup
```bash
cd /opt/IA_lucia
docker compose -f docker-compose.prod.yml stop api
gunzip -c backups/lucia-YYYYMMDD-HHMMSS.sql.gz \
  | docker compose -f docker-compose.prod.yml exec -T postgres psql -U lucia -d lucia
docker compose -f docker-compose.prod.yml start api
```

---

## Notas operacionais
- **Não aumente `--workers` do Uvicorn**: o `WSManager` mantém conexões WebSocket e presença em memória do processo (manter 1 worker).
- Combine o `pg_dump` diário com o backup agendado da VM no Proxmox (ou Proxmox Backup Server).
