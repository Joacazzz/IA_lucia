#!/usr/bin/env bash
# Backup consistente (pg_dump comprimido) do PostgreSQL do Sistema Lucía.
#
# Compatível com Docker Compose (padrão em produção/Proxmox) e Podman local.
#
# Uso:
#   ./scripts/backup-postgres.sh
#   BACKUP_DIR=/mnt/backups/lucia RETENTION_DAYS=30 ./scripts/backup-postgres.sh
#
# Exemplo de cron diário às 02:30 na VM Proxmox:
#   30 2 * * * /opt/IA_lucia/scripts/backup-postgres.sh >> /var/log/lucia-backup.log 2>&1

set -euo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT_DIR/docker-compose.prod.yml}"
BACKUP_DIR="${BACKUP_DIR:-$ROOT_DIR/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
CONTAINER_ENGINE="${CONTAINER_ENGINE:-auto}"

load_dotenv() {
  local env_file="$ROOT_DIR/.env"
  [[ -f "$env_file" ]] || return 0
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
      if [[ -z "${!key+x}" ]]; then
        export "$key=$val"
      fi
    fi
  done < "$env_file"
}

load_dotenv

PG_DB="${POSTGRES_DB:-lucia}"
PG_USER="${POSTGRES_USER:-lucia}"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
OUT_FILE="$BACKUP_DIR/lucia-${TIMESTAMP}.sql.gz"
TMP_FILE="${OUT_FILE}.tmp"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

cleanup_tmp() {
  rm -f "$TMP_FILE"
}
trap cleanup_tmp EXIT

detect_engine() {
  if [[ "$CONTAINER_ENGINE" != "auto" ]]; then
    echo "$CONTAINER_ENGINE"
    return
  fi
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    echo "docker"
  elif command -v podman >/dev/null 2>&1; then
    echo "podman"
  else
    echo "Erro: nem 'docker compose' nem 'podman' encontrados no PATH." >&2
    exit 1
  fi
}

ENGINE="$(detect_engine)"

echo "[$(date -Iseconds)] Iniciando backup do banco '$PG_DB' via $ENGINE..."

if [[ "$ENGINE" == "docker" ]]; then
  compose_args=(--project-directory "$ROOT_DIR" -f "$COMPOSE_FILE")
  if [[ -f "$ROOT_DIR/.env" ]]; then
    compose_args+=(--env-file "$ROOT_DIR/.env")
  fi
  docker compose "${compose_args[@]}" exec -T postgres \
    pg_dump -U "$PG_USER" -d "$PG_DB" --clean --if-exists --no-owner --no-privileges \
    | gzip -9 > "$TMP_FILE"
elif [[ "$ENGINE" == "podman" ]]; then
  PG_CONTAINER="${PG_CONTAINER:-lucia-postgres}"
  podman exec "$PG_CONTAINER" \
    pg_dump -U "$PG_USER" -d "$PG_DB" --clean --if-exists --no-owner --no-privileges \
    | gzip -9 > "$TMP_FILE"
else
  echo "Erro: CONTAINER_ENGINE inválido: $ENGINE (use: auto | docker | podman)" >&2
  exit 1
fi

# Valida integridade do arquivo comprimido antes de promover.
gzip -t "$TMP_FILE"
chmod 600 "$TMP_FILE"
mv "$TMP_FILE" "$OUT_FILE"

SIZE="$(du -h "$OUT_FILE" | cut -f1)"
echo "[$(date -Iseconds)] Backup concluído: $OUT_FILE ($SIZE)"

if [[ "$RETENTION_DAYS" =~ ^[0-9]+$ ]] && (( RETENTION_DAYS > 0 )); then
  REMOVED="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'lucia-*.sql.gz' -mtime +"$RETENTION_DAYS" -print -delete | wc -l)"
  if (( REMOVED > 0 )); then
    echo "[$(date -Iseconds)] Retenção (${RETENTION_DAYS} dias): $REMOVED backup(s) antigo(s) removido(s)."
  fi
fi
