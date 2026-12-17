#!/usr/bin/env bash
# Utilitário operacional para bootstrap, validação, deploy, atualização e
# restauração do Sistema Lucía em produção numa VM Linux no Proxmox VE.
#
# Uso:
#   ./scripts/proxmox-deploy.sh init [--ip 192.168.1.50 | --domain lucia.seudominio.com.br] [--with-hermes]
#   ./scripts/proxmox-deploy.sh check
#   ./scripts/proxmox-deploy.sh up
#   ./scripts/proxmox-deploy.sh update
#   ./scripts/proxmox-deploy.sh status
#   ./scripts/proxmox-deploy.sh logs [api|frontend|caddy|postgres]
#   ./scripts/proxmox-deploy.sh restore backups/lucia-YYYYMMDD-HHMMSS.sql.gz

set -euo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

COMPOSE_FILE="${COMPOSE_FILE:-$ROOT_DIR/docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-$ROOT_DIR/.env}"
ENV_EXAMPLE="$ROOT_DIR/.env.prod.example"

generate_hex() {
  local bytes="${1:-32}"
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "$bytes"
  elif command -v python3 >/dev/null 2>&1; then
    python3 -c "import secrets; print(secrets.token_hex($bytes))"
  else
    od -An -tx1 -N "$bytes" /dev/urandom | tr -d ' \n'
    echo ""
  fi
}

load_dotenv() {
  [[ -f "$ENV_FILE" ]] || return 1
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
    if [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      local key="${BASH_REMATCH[1]}"
      local val="${BASH_REMATCH[2]}"
      if [[ "$val" =~ ^\"(.*)\"$ ]]; then
        val="${BASH_REMATCH[1]}"
      elif [[ "$val" =~ ^\'(.*)\'$ ]]; then
        val="${BASH_REMATCH[1]}"
      fi
      export "$key=$val"
    fi
  done < "$ENV_FILE"
}

set_env_var() {
  local file="$1"
  local key="$2"
  local value="$3"
  local tmp="${file}.tmp"
  awk -v k="$key" -v v="$value" '
    BEGIN { updated = 0 }
    $0 ~ "^[[:space:]]*" k "=" {
      print k "=" v
      updated = 1
      next
    }
    { print }
    END {
      if (!updated) print k "=" v
    }
  ' "$file" > "$tmp"
  mv "$tmp" "$file"
}

require_docker_compose() {
  if ! command -v docker >/dev/null 2>&1; then
    echo "Erro: 'docker' não encontrado. Instale com: curl -fsSL https://get.docker.com | sudo sh" >&2
    exit 1
  fi
  if ! docker compose version >/dev/null 2>&1; then
    echo "Erro: plugin 'docker compose' (v2) não encontrado." >&2
    exit 1
  fi
}

dc() {
  docker compose --project-directory "$ROOT_DIR" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

wait_for_health() {
  local http_port="${HTTP_PORT:-80}"
  local url="http://127.0.0.1:${http_port}/api/health"
  echo -n "Aguardando API saudável em ${url}"
  for _ in $(seq 1 40); do
    if curl -fsS --max-time 3 "$url" >/dev/null 2>&1; then
      echo " OK"
      curl -fsS --max-time 3 "$url"
      echo ""
      return 0
    fi
    echo -n "."
    sleep 2
  done
  echo " FALHOU" >&2
  dc ps >&2 || true
  dc logs --tail 40 api caddy >&2 || true
  return 1
}

cmd_init() {
  local ip=""
  local domain=""
  local with_hermes=false
  local force=false

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --ip)
        ip="${2:-}"
        shift 2
        ;;
      --domain)
        domain="${2:-}"
        shift 2
        ;;
      --with-hermes)
        with_hermes=true
        shift
        ;;
      --force)
        force=true
        shift
        ;;
      *)
        echo "Opção desconhecida para init: $1" >&2
        exit 1
        ;;
    esac
  done

  if [[ -n "$ip" && -n "$domain" ]]; then
    echo "Erro: informe apenas --ip OU --domain, não ambos." >&2
    exit 1
  fi

  if [[ -f "$ENV_FILE" && "$force" != true ]]; then
    echo "Erro: $ENV_FILE já existe. Use --force para sobrescrever ou edite o arquivo manualmente." >&2
    exit 1
  fi

  cp "$ENV_EXAMPLE" "$ENV_FILE"
  chmod 600 "$ENV_FILE"

  local pg_pass secret_key admin_pass
  pg_pass="$(generate_hex 24)"
  secret_key="$(generate_hex 32)"
  admin_pass="$(generate_hex 16)"

  set_env_var "$ENV_FILE" "POSTGRES_PASSWORD" "$pg_pass"
  set_env_var "$ENV_FILE" "SECRET_KEY" "$secret_key"
  set_env_var "$ENV_FILE" "ADMIN_PASSWORD" "$admin_pass"
  set_env_var "$ENV_FILE" "VITE_API_URL" "/api"
  set_env_var "$ENV_FILE" "ENABLE_API_DOCS" "false"

  if [[ -n "$domain" ]]; then
    set_env_var "$ENV_FILE" "SITE_ADDRESS" "$domain"
    set_env_var "$ENV_FILE" "FRONTEND_URL" "https://${domain}"
    set_env_var "$ENV_FILE" "CORS_ORIGINS" "https://${domain}"
    set_env_var "$ENV_FILE" "ENABLE_HSTS" "true"
  else
    local target_ip="${ip:-$(hostname -I 2>/dev/null | awk '{print $1}')}"
    target_ip="${target_ip:-192.168.1.50}"
    set_env_var "$ENV_FILE" "SITE_ADDRESS" ":80"
    set_env_var "$ENV_FILE" "FRONTEND_URL" "http://${target_ip}"
    set_env_var "$ENV_FILE" "CORS_ORIGINS" "http://${target_ip}"
    set_env_var "$ENV_FILE" "ENABLE_HSTS" "false"
  fi

  local hermes_key="" webhook_secret=""
  if [[ "$with_hermes" == true ]]; then
    hermes_key="$(generate_hex 32)"
    webhook_secret="$(generate_hex 32)"
    set_env_var "$ENV_FILE" "HERMES_API_KEY" "$hermes_key"
    set_env_var "$ENV_FILE" "ALERT_WEBHOOK_SECRET" "$webhook_secret"
  fi

  chmod 600 "$ENV_FILE"

  echo "Arquivo $ENV_FILE gerado com permissão 600."
  echo "  ADMIN_EMAIL:    admin@lucia.com"
  echo "  ADMIN_PASSWORD: ${admin_pass}  (salve em local seguro e altere após o primeiro login)"
  if [[ "$with_hermes" == true ]]; then
    echo "  HERMES_API_KEY:       ${hermes_key}"
    echo "  ALERT_WEBHOOK_SECRET: ${webhook_secret}"
    echo "  Lembre-se de definir ALERT_WEBHOOK_URL no .env com o IP interno do Hermes."
  fi
  echo ""
  echo "Revise $ENV_FILE e execute: $0 up"
}

cmd_check() {
  local errors=0
  local warnings=0

  if [[ ! -f "$ENV_FILE" ]]; then
    echo "[ERRO] Arquivo $ENV_FILE não encontrado. Execute '$0 init' ou copie .env.prod.example." >&2
    exit 1
  fi

  load_dotenv

  if [[ -z "${POSTGRES_PASSWORD:-}" || "${POSTGRES_PASSWORD}" == *"troque-por-uma-senha"* ]]; then
    echo "[ERRO] POSTGRES_PASSWORD está vazio ou com valor placeholder." >&2
    errors=$((errors + 1))
  fi

  if [[ -z "${SECRET_KEY:-}" || "${#SECRET_KEY}" -lt 32 ]]; then
    echo "[ERRO] SECRET_KEY deve estar definida com pelo menos 32 caracteres (use: openssl rand -hex 32)." >&2
    errors=$((errors + 1))
  fi

  if [[ "${ADMIN_PASSWORD:-}" == *"troque-por-uma-senha"* ]]; then
    echo "[ERRO] ADMIN_PASSWORD ainda está com o valor placeholder de exemplo." >&2
    errors=$((errors + 1))
  fi

  if [[ -z "${FRONTEND_URL:-}" ]]; then
    echo "[ERRO] FRONTEND_URL não definida." >&2
    errors=$((errors + 1))
  fi

  if [[ -z "${CORS_ORIGINS:-}" ]]; then
    echo "[ERRO] CORS_ORIGINS não definida." >&2
    errors=$((errors + 1))
  fi

  if [[ "${ENABLE_HSTS:-false}" == "true" && "${FRONTEND_URL:-}" != https://* ]]; then
    echo "[ERRO] ENABLE_HSTS=true requer FRONTEND_URL com https:// (domínio válido no Caddy)." >&2
    errors=$((errors + 1))
  fi

  if [[ "${ENABLE_API_DOCS:-false}" == "true" ]]; then
    echo "[AVISO] ENABLE_API_DOCS=true expõe /docs em produção; recomenda-se false."
    warnings=$((warnings + 1))
  fi

  if [[ -n "${ALERT_WEBHOOK_URL:-}" && -z "${ALERT_WEBHOOK_SECRET:-}" ]]; then
    echo "[AVISO] ALERT_WEBHOOK_URL está definida sem ALERT_WEBHOOK_SECRET (webhooks sem assinatura HMAC)."
    warnings=$((warnings + 1))
  fi

  if [[ -n "${HERMES_API_KEY:-}" && "${#HERMES_API_KEY}" -lt 24 ]]; then
    echo "[AVISO] HERMES_API_KEY curta (< 24 chars); recomenda-se gerar com 'openssl rand -hex 32'."
    warnings=$((warnings + 1))
  fi

  local perm
  perm="$(stat -c '%a' "$ENV_FILE" 2>/dev/null || true)"
  if [[ -n "$perm" && "$perm" != "600" && "$perm" != "400" ]]; then
    echo "[AVISO] Permissão de $ENV_FILE é $perm; recomenda-se: chmod 600 $ENV_FILE"
    warnings=$((warnings + 1))
  fi

  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    if ! dc config -q; then
      echo "[ERRO] Falha ao validar $COMPOSE_FILE com docker compose config." >&2
      errors=$((errors + 1))
    fi
  else
    echo "[AVISO] Docker Compose não disponível neste host; pulando 'docker compose config'."
    warnings=$((warnings + 1))
  fi

  if (( errors > 0 )); then
    echo "Preflight falhou com $errors erro(s) e $warnings aviso(s)." >&2
    exit 1
  fi

  echo "Preflight OK ($warnings aviso(s)). Pronto para deploy no Proxmox."
}

cmd_up() {
  require_docker_compose
  cmd_check
  dc up -d --build
  wait_for_health
}

cmd_update() {
  require_docker_compose
  cmd_check
  echo "1/4 Executando backup pré-atualização do PostgreSQL..."
  "$ROOT_DIR/scripts/backup-postgres.sh"
  echo "2/4 Atualizando código via git pull --ff-only..."
  git pull --ff-only
  echo "3/4 Reconstruindo e reiniciando serviços..."
  dc up -d --build
  echo "4/4 Verificando saúde da aplicação..."
  wait_for_health
}

cmd_status() {
  require_docker_compose
  dc ps
}

cmd_logs() {
  require_docker_compose
  local service="${1:-}"
  if [[ -n "$service" ]]; then
    dc logs -f --tail 100 "$service"
  else
    dc logs -f --tail 100
  fi
}

cmd_restore() {
  require_docker_compose
  local backup_file="${1:-}"
  if [[ -z "$backup_file" || ! -f "$backup_file" ]]; then
    echo "Erro: informe um arquivo de backup válido (.sql.gz)." >&2
    echo "Uso: $0 restore backups/lucia-YYYYMMDD-HHMMSS.sql.gz" >&2
    exit 1
  fi
  load_dotenv
  local pg_user="${POSTGRES_USER:-lucia}"
  local pg_db="${POSTGRES_DB:-lucia}"

  echo "Validando integridade de $backup_file..."
  gzip -t "$backup_file"

  echo "Parando serviço api durante restauração..."
  dc stop api
  trap 'dc start api >/dev/null 2>&1 || true' EXIT

  echo "Restaurando banco '$pg_db' (usuário '$pg_user')..."
  gunzip -c "$backup_file" | dc exec -T postgres psql -v ON_ERROR_STOP=1 -U "$pg_user" -d "$pg_db"

  echo "Reiniciando serviço api..."
  dc start api
  trap - EXIT
  wait_for_health
  echo "Restauração concluída com sucesso."
}

usage() {
  cat <<EOF
Uso: $0 <comando> [opções]

Comandos:
  init [--ip IP | --domain DOMINIO] [--with-hermes] [--force]
      Gera .env de produção a partir de .env.prod.example com segredos fortes.
  check
      Valida .env, permissões, coerência de HTTPS/HSTS e docker-compose.prod.yml.
  up
      Executa check, sobe/reconstrói a stack de produção e valida /api/health.
  update
      Faz backup do PostgreSQL, git pull --ff-only, rebuild e valida /api/health.
  status
      Exibe o status dos containers da stack de produção.
  logs [serviço]
      Acompanha logs (api | frontend | caddy | postgres).
  restore <arquivo.sql.gz>
      Valida e restaura backup do PostgreSQL com parada segura da API.
EOF
}

case "${1:-help}" in
  init) shift; cmd_init "$@" ;;
  check) cmd_check ;;
  up) cmd_up ;;
  update) cmd_update ;;
  status) cmd_status ;;
  logs) cmd_logs "${2:-}" ;;
  restore) cmd_restore "${2:-}" ;;
  -h|--help|help) usage ;;
  *)
    echo "Comando desconhecido: $1" >&2
    usage >&2
    exit 1
    ;;
esac
