#!/usr/bin/env bash
# Executa o stack completo do sistema Lucía (PostgreSQL + API + Frontend)
# diretamente com Podman rootless no Fedora/Linux, sem precisar de docker,
# podman-compose, Python 3.14 ou Node.js instalados no host.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NETWORK_NAME="lucia-net"
PG_VOLUME="lucia_postgres_data"
PG_CONTAINER="lucia-postgres"
API_CONTAINER="lucia-api"
WEB_CONTAINER="lucia-frontend"
API_IMAGE="localhost/ia-lucia-api:latest"
WEB_IMAGE="localhost/ia-lucia-frontend:latest"
PG_IMAGE="docker.io/library/postgres:17-alpine"
PY_IMAGE="docker.io/library/python:3.14-slim"

load_dotenv() {
  local env_file="$ROOT_DIR/.env"
  [[ -f "$env_file" ]] || return 0
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
    if [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      local key="${BASH_REMATCH[1]}"
      local val="${BASH_REMATCH[2]}"
      # Remove aspas simples ou duplas externas, se houver.
      if [[ "$val" =~ ^\"(.*)\"$ ]]; then
        val="${BASH_REMATCH[1]}"
      elif [[ "$val" =~ ^\'(.*)\'$ ]]; then
        val="${BASH_REMATCH[1]}"
      fi
      # Não sobrescreve variáveis já definidas no ambiente atual.
      if [[ -z "${!key+x}" ]]; then
        export "$key=$val"
      fi
    fi
  done < "$env_file"
}

require_podman() {
  if ! command -v podman >/dev/null 2>&1; then
    echo "Erro: 'podman' não encontrado. No Fedora, instale com: sudo dnf install podman" >&2
    exit 1
  fi
}

generate_secret_key() {
  if command -v python3 >/dev/null 2>&1; then
    python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
  elif command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 32
  else
    head -c 48 /dev/urandom | base64 | tr -d '\n'
  fi
}

ensure_network_and_volume() {
  podman network exists "$NETWORK_NAME" 2>/dev/null || podman network create "$NETWORK_NAME" >/dev/null
  podman volume exists "$PG_VOLUME" 2>/dev/null || podman volume create "$PG_VOLUME" >/dev/null
}

start_postgres() {
  ensure_network_and_volume

  if podman container exists "$PG_CONTAINER"; then
    podman start "$PG_CONTAINER" >/dev/null
  else
    echo "Iniciando PostgreSQL ($PG_IMAGE)..."
    podman run -d \
      --name "$PG_CONTAINER" \
      --network "$NETWORK_NAME" \
      --network-alias postgres \
      -e POSTGRES_DB=lucia \
      -e POSTGRES_USER=lucia \
      -e POSTGRES_PASSWORD=lucia \
      -p 127.0.0.1:5432:5432 \
      -v "$PG_VOLUME:/var/lib/postgresql/data" \
      "$PG_IMAGE" >/dev/null
  fi

  echo -n "Aguardando PostgreSQL ficar pronto"
  for _ in $(seq 1 30); do
    if podman exec "$PG_CONTAINER" pg_isready -U lucia -d lucia >/dev/null 2>&1; then
      echo " OK"
      return 0
    fi
    echo -n "."
    sleep 1
  done
  echo " FALHOU" >&2
  podman logs --tail 30 "$PG_CONTAINER" >&2 || true
  exit 1
}

cmd_up() {
  require_podman
  load_dotenv

  if [[ -z "${SECRET_KEY:-}" ]]; then
    SECRET_KEY="$(generate_secret_key)"
    export SECRET_KEY
    echo "Aviso: SECRET_KEY não definida; usando chave temporária para esta sessão."
    echo "       Para manter sessões válidas entre reinícios, defina SECRET_KEY em .env."
  fi

  local lan_host="${LAN_HOST:-localhost}"
  local cors_origins="${CORS_ORIGINS:-http://localhost:5173,http://${lan_host}:5173}"
  local vite_api_url="${VITE_API_URL:-http://${lan_host}:8000}"

  start_postgres

  echo "Construindo imagem da API..."
  podman build -t "$API_IMAGE" -f "$ROOT_DIR/Dockerfile" "$ROOT_DIR"

  echo "Construindo imagem do Frontend (VITE_API_URL=$vite_api_url)..."
  podman build -t "$WEB_IMAGE" \
    --build-arg "VITE_API_URL=$vite_api_url" \
    -f "$ROOT_DIR/frontend/Dockerfile" \
    "$ROOT_DIR/frontend"

  podman rm -f "$API_CONTAINER" "$WEB_CONTAINER" >/dev/null 2>&1 || true

  local api_env_args=()
  if [[ -f "$ROOT_DIR/.env" ]]; then
    api_env_args+=(--env-file "$ROOT_DIR/.env")
  fi

  echo "Iniciando API em http://localhost:8000 ..."
  podman run -d \
    --name "$API_CONTAINER" \
    --network "$NETWORK_NAME" \
    "${api_env_args[@]}" \
    -e DATABASE_URL="postgresql+psycopg://lucia:lucia@postgres:5432/lucia" \
    -e SECRET_KEY="$SECRET_KEY" \
    -e CORS_ORIGINS="$cors_origins" \
    -p 8000:8000 \
    "$API_IMAGE" >/dev/null

  echo "Iniciando Frontend em http://localhost:5173 ..."
  podman run -d \
    --name "$WEB_CONTAINER" \
    --network "$NETWORK_NAME" \
    -p 5173:80 \
    "$WEB_IMAGE" >/dev/null

  echo ""
  echo "Lucía iniciado com sucesso via Podman!"
  echo "  Painel:  http://localhost:5173"
  echo "  API/Doc: http://localhost:8000/docs"
  echo "  Logs:    $0 logs api"
  echo "  Parar:   $0 down"
}

cmd_db() {
  require_podman
  start_postgres
  echo "PostgreSQL disponível em localhost:5432 (lucia/lucia, db: lucia)."
}

cmd_down() {
  require_podman
  local remove_volume="${1:-}"
  podman rm -f "$WEB_CONTAINER" "$API_CONTAINER" "$PG_CONTAINER" >/dev/null 2>&1 || true
  if [[ "$remove_volume" == "-v" || "$remove_volume" == "--volumes" ]]; then
    podman volume rm -f "$PG_VOLUME" >/dev/null 2>&1 || true
    echo "Containers e volume do PostgreSQL removidos."
  else
    echo "Containers removidos (dados preservados no volume '$PG_VOLUME')."
  fi
}

cmd_logs() {
  require_podman
  local target="${1:-api}"
  case "$target" in
    api) podman logs -f "$API_CONTAINER" ;;
    frontend|web) podman logs -f "$WEB_CONTAINER" ;;
    postgres|db) podman logs -f "$PG_CONTAINER" ;;
    *)
      echo "Serviço inválido: $target (use: api | frontend | postgres)" >&2
      exit 1
      ;;
  esac
}

cmd_status() {
  require_podman
  podman ps -a --filter "name=^lucia-" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
}

cmd_test() {
  require_podman
  echo "Executando lint (ruff), compileall e pytest em container Python 3.14..."
  podman run --rm \
    -v "$ROOT_DIR:/src:ro,z" \
    -w /tmp \
    "$PY_IMAGE" \
    sh -c '
      set -eu
      mkdir -p /tmp/work
      cd /tmp/work
      cp -r /src/app /src/alembic /src/tests /src/alembic.ini /src/pyproject.toml /src/requirements.txt /src/requirements-dev.txt /tmp/work/
      pip install --no-cache-dir -q -r requirements-dev.txt
      python -m ruff check app tests alembic
      python -m compileall -q app alembic tests
      python -m pytest -v --tb=short
    '
}

usage() {
  cat <<EOF
Uso: $0 <comando>

Comandos:
  up              Constrói e inicia PostgreSQL, API (:8000) e Frontend (:5173)
  db              Inicia apenas o PostgreSQL em 127.0.0.1:5432
  down [-v]       Para e remove os containers (-v também remove o volume do banco)
  logs [serviço]  Acompanha logs (api | frontend | postgres; padrão: api)
  status          Exibe o status dos containers do Lucía
  test            Roda ruff, compileall e pytest em container Python 3.14
EOF
}

case "${1:-up}" in
  up) cmd_up ;;
  db) cmd_db ;;
  down) cmd_down "${2:-}" ;;
  logs) cmd_logs "${2:-api}" ;;
  status) cmd_status ;;
  test) cmd_test ;;
  -h|--help|help) usage ;;
  *)
    echo "Comando desconhecido: $1" >&2
    usage >&2
    exit 1
    ;;
esac
