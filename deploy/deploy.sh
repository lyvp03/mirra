#!/usr/bin/env bash
# Deploys Mirra on the VPS (B3 5-3; plan C11 section 5). Runs on the server, next to
# compose.prod.yml and Caddyfile; reads $MIRRA_HOME/env/infra.env (default /srv/mirra).
#
#   deploy.sh first [<sha>]     first deploy: data containers, MinIO users, migrations, seed,
#                               first Admin, services, reindex, terms version, payOS webhook, smoke
#   deploy.sh <sha>             later deploy: pull, pre-deploy dump, migrate core, restart core,
#                               migrate ai, restart ai, restart web, smoke
#   deploy.sh restore <dump>    stop the applications and restore a pre-deploy dump (rollback of
#                               a migration that cannot be undone; then run deploy.sh <old sha>)
#   deploy.sh minio-users       (re)create the per-service MinIO users (scripts/minio_users.py)
#   deploy.sh status            running tag and container states
#   deploy.sh jaeger            address for an SSH tunnel to the Jaeger UI
#
# <sha>: a commit (12 to 40 hex characters, becomes the image tag sha-<12>), or a tag as is
# (sha-..., main, v...). Environment: MIRRA_HOME, TRYON_TERMS_VERSION (first deploy, default
# 2026-12), HEALTH_TIMEOUT (seconds per service, default 180), SKIP_SMOKE=1.
set -Eeuo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MIRRA_HOME="${MIRRA_HOME:-/srv/mirra}"
INFRA_ENV="$MIRRA_HOME/env/infra.env"
CORE_ENV="$MIRRA_HOME/env/core.env"
AI_ENV="$MIRRA_HOME/env/ai.env"
COMPOSE_FILE="$HERE/compose.prod.yml"
BACKUP_DIR="$MIRRA_HOME/backups"
STATE_DIR="$MIRRA_HOME/state"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-180}"
KEEP_DUMPS=10
export MIRRA_HOME

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'deploy: %s\n' "$*" >&2; exit 1; }

dc() { docker compose -p mirra-prod -f "$COMPOSE_FILE" --env-file "$INFRA_ENV" "$@"; }

# Value of KEY in an env file (last assignment wins), without sourcing the file.
env_value() { sed -n "s/^$1=//p" "$2" | tail -n 1; }

normalize_tag() {
  local ref="$1"
  if [[ "$ref" =~ ^[0-9a-f]{12,40}$ ]]; then
    printf 'sha-%s\n' "${ref:0:12}"
  elif [[ "$ref" =~ ^(sha-[0-9a-f]{12}|main|v[0-9][0-9A-Za-z._-]*)$ ]]; then
    printf '%s\n' "$ref"
  else
    die "not a commit or image tag: $ref (give at least 12 hex characters of the commit)"
  fi
}

preflight() {
  command -v docker >/dev/null || die "docker is not installed"
  docker compose version >/dev/null || die "the docker compose plugin is missing"
  local file
  for file in "$INFRA_ENV" "$CORE_ENV" "$AI_ENV" "$COMPOSE_FILE" "$HERE/Caddyfile"; do
    [[ -f "$file" ]] || die "missing $file (README.md, 'Files on the server')"
  done
  for file in "$INFRA_ENV" "$CORE_ENV" "$AI_ENV"; do
    [[ "$(stat -c %a "$file")" == 600 ]] || echo "warning: $file should be mode 600" >&2
  done
  [[ -f "$MIRRA_HOME/keys/private.pem" ]] || die "missing $MIRRA_HOME/keys/private.pem (JWT key)"
  mkdir -p "$BACKUP_DIR" "$STATE_DIR"
  # Interpolation check: every ${VAR:?} is set.
  dc config -q || die "compose.prod.yml does not resolve with $INFRA_ENV"
}

container_of() { dc ps -q "$1" | head -n 1; }

wait_healthy() {
  local service id state deadline
  for service in "$@"; do
    deadline=$((SECONDS + HEALTH_TIMEOUT))
    printf 'waiting for %s to be healthy' "$service"
    while :; do
      id="$(container_of "$service")"
      state="$( [[ -n "$id" ]] && docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$id" || echo missing)"
      case "$state" in
        healthy) printf ' ok\n'; break ;;
        unhealthy | exited | dead | missing)
          printf ' %s\n' "$state"
          dc logs --tail 80 "$service" >&2 || true
          die "$service is $state" ;;
      esac
      if ((SECONDS >= deadline)); then
        printf ' timeout\n'
        dc logs --tail 80 "$service" >&2 || true
        die "$service not healthy after ${HEALTH_TIMEOUT}s"
      fi
      printf '.'
      sleep 3
    done
  done
}

# Workers have no health check: running, and not restarting, ten seconds after the start.
wait_running() {
  local service id
  sleep 10
  for service in "$@"; do
    id="$(container_of "$service")"
    [[ -n "$id" ]] || die "$service did not start"
    if [[ "$(docker inspect -f '{{.State.Running}} {{.State.Restarting}}' "$id")" != "true false" ]]; then
      dc logs --tail 80 "$service" >&2 || true
      die "$service is not running"
    fi
    echo "$service running"
  done
}

current_tag() { env_value MIRRA_TAG "$INFRA_ENV"; }

record_tag() {
  local new="$1" old
  old="$(current_tag)"
  if [[ -n "$old" && "$old" != "$new" ]]; then
    printf '%s\n' "$old" >"$STATE_DIR/previous-tag"
  fi
  if grep -q '^MIRRA_TAG=' "$INFRA_ENV"; then
    sed -i "s/^MIRRA_TAG=.*/MIRRA_TAG=$new/" "$INFRA_ENV"
  else
    printf 'MIRRA_TAG=%s\n' "$new" >>"$INFRA_ENV"
  fi
  printf '%s %s\n' "$(date -u +%FT%TZ)" "$new" >>"$STATE_DIR/deploys.log"
}

predeploy_dump() {
  local label="$1" user db file
  user="$(env_value POSTGRES_USER "$INFRA_ENV")"; user="${user:-postgres}"
  db="$(env_value POSTGRES_DB "$INFRA_ENV")"; db="${db:-mirra}"
  file="$BACKUP_DIR/predeploy-$(date -u +%Y%m%dT%H%M%SZ)-$label.dump"
  log "pre-deploy dump -> $file" >&2
  # Inside the postgres container: pg_dump matches the server (17); local socket, superuser.
  dc exec -T postgres pg_dump -U "$user" -d "$db" -Fc -n core -n ai >"$file"
  [[ -s "$file" ]] || die "the dump $file is empty"
  chmod 600 "$file"
  # Keep the newest $KEEP_DUMPS pre-deploy dumps (our own file names, no spaces).
  # shellcheck disable=SC2012
  ls -1t "$BACKUP_DIR"/predeploy-*.dump | tail -n +$((KEEP_DUMPS + 1)) | xargs -r rm -f
  echo "$file"  # the only line on stdout: the caller keeps it
}

minio_users() {
  local script="" candidate
  for candidate in "$HERE/minio_users.py" "$HERE/../scripts/minio_users.py"; do
    [[ -f "$candidate" ]] && { script="$candidate"; break; }
  done
  [[ -n "$script" ]] || die "minio_users.py not found next to deploy.sh (copy scripts/minio_users.py)"
  log "MinIO users (scripts/minio_users.py)"
  local name
  for name in MINIO_ROOT_USER MINIO_ROOT_PASSWORD MINIO_CORE_ACCESS_KEY MINIO_CORE_SECRET_KEY \
    MINIO_AI_ACCESS_KEY MINIO_AI_SECRET_KEY; do
    export "$name=$(env_value "$name" "$INFRA_ENV")"
  done
  # The core image ships the minio package; values pass by name, not on the command line.
  dc run --rm --no-deps -T \
    -e MINIO_ENDPOINT=minio:9000 -e MINIO_SECURE=false \
    -e MINIO_ROOT_USER -e MINIO_ROOT_PASSWORD \
    -e MINIO_CORE_ACCESS_KEY -e MINIO_CORE_SECRET_KEY \
    -e MINIO_AI_ACCESS_KEY -e MINIO_AI_SECRET_KEY \
    core-worker python - <"$script"
}

core_command() { dc run --rm --no-deps -T core-worker python -m core_api.workers "$@"; }
ai_command() { dc run --rm --no-deps -T ai-worker python -m ai_service.workers "$@"; }

start_applications() {
  log "core: migrate, then core-api and core-worker"
  dc run --rm --no-deps core-migrate
  dc up -d --no-deps core-api core-worker
  wait_healthy core-api
  wait_running core-worker

  log "ai: migrate, then ai-service and ai-worker"
  dc run --rm --no-deps ai-migrate
  dc up -d --no-deps ai-service ai-worker
  wait_healthy ai-service
  wait_running ai-worker

  log "web"
  dc up -d --no-deps web
  wait_healthy web

  log "caddy"
  if [[ -n "$(container_of caddy)" ]]; then
    dc up -d --no-deps caddy
    dc exec -T caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
  else
    dc up -d --no-deps caddy
  fi
}

smoke() {
  if [[ "${SKIP_SMOKE:-0}" == 1 ]]; then
    echo "smoke tests skipped (SKIP_SMOKE=1)"
  else
    log "smoke tests"
    "$HERE/smoke.sh" "$(env_value DOMAIN "$INFRA_ENV")"
  fi
}

cmd_first() {
  local tag
  tag="$(normalize_tag "${1:-$(current_tag)}")"
  export MIRRA_TAG="$tag"
  preflight
  [[ -n "$(ls -A "$MIRRA_HOME/initdb" 2>/dev/null)" ]] || die "no bootstrap scripts in $MIRRA_HOME/initdb"
  [[ -f "$MIRRA_HOME/seed/mirra-data.zip" ]] || die "missing $MIRRA_HOME/seed/mirra-data.zip"

  log "pull $tag"
  dc --profile seed pull

  log "data containers"
  dc up -d postgres redis minio jaeger
  wait_healthy postgres redis minio

  minio_users

  log "migrations"
  dc run --rm --no-deps core-migrate
  dc run --rm --no-deps ai-migrate

  log "seed (catalog, settings, provinces; adds only what is missing)"
  dc --profile seed run --rm --no-deps core-seed

  if [[ -n "$(env_value ADMIN_EMAIL "$CORE_ENV")" ]]; then
    log "first Admin"
    core_command create-admin
  else
    echo "ADMIN_EMAIL is empty in core.env: no Admin created (run: deploy.sh first again later)"
  fi

  start_applications

  log "search index (ai-worker reindex)"
  ai_command reindex

  log "try-on terms version ${TRYON_TERMS_VERSION:-2026-12}"
  core_command set-setting tryon.terms_version "${TRYON_TERMS_VERSION:-2026-12}"

  if [[ "$(env_value PAYMENT_GATEWAY "$CORE_ENV")" == payos ]]; then
    log "payOS webhook"
    core_command confirm-webhook "https://$(env_value DOMAIN "$INFRA_ENV")/api/v1/payments/payos/webhook"
  else
    echo "PAYMENT_GATEWAY is not payos: webhook not registered"
  fi

  record_tag "$tag"
  smoke
  cat <<EOF

First deploy of $tag done. By hand now (README.md, "First deploy"):
  - one 1,000 VND VietQR order paid end to end (payOS)
  - one photo try-on (FASHN) and one webcam session (Decart)
  - remove ADMIN_PASSWORD from $CORE_ENV
EOF
}

cmd_deploy() {
  local tag old dump
  tag="$(normalize_tag "$1")"
  old="$(current_tag)"
  export MIRRA_TAG="$tag"
  preflight

  log "pull $tag (running: ${old:-none})"
  dc pull core-api ai-service web

  dump="$(predeploy_dump "${old:-none}-to-$tag")"
  ROLLBACK_HINT="Roll back: $0 ${old:-<previous sha>}. If a migration cannot be undone: $0 restore $dump, then $0 ${old:-<previous sha>}."
  # die() exits, so an EXIT trap (not ERR) catches every failure of the steps below.
  trap 'rc=$?; ((rc == 0)) || printf "\ndeploy of %s failed. %s\n" "$MIRRA_TAG" "$ROLLBACK_HINT" >&2' EXIT

  start_applications
  trap - EXIT

  record_tag "$tag"
  smoke
  echo
  echo "deployed $tag (previous: ${old:-none}; dump: $dump)"
}

cmd_restore() {
  local file="$1" user db answer
  [[ -s "$file" ]] || die "no such dump: $file"
  preflight
  user="$(env_value POSTGRES_USER "$INFRA_ENV")"; user="${user:-postgres}"
  db="$(env_value POSTGRES_DB "$INFRA_ENV")"; db="${db:-mirra}"
  read -r -p "Restore $file over schemas core and ai of $db? Writes since the dump are lost. [y/N] " answer
  [[ "$answer" == y || "$answer" == Y ]] || die "cancelled"
  log "stop the applications"
  dc stop caddy web ai-worker ai-service core-worker core-api
  log "restore $file"
  dc exec -T postgres pg_restore -U "$user" -d "$db" --clean --if-exists --exit-on-error \
    --single-transaction <"$file"
  echo "restored. Next: $0 <the sha the dump was taken from> (see the file name)"
}

cmd_status() {
  echo "MIRRA_TAG=$(current_tag)"
  [[ -f "$STATE_DIR/previous-tag" ]] && echo "previous: $(cat "$STATE_DIR/previous-tag")"
  dc ps
}

cmd_jaeger() {
  local ip
  ip="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$(container_of jaeger)" | awk '{print $1}')"
  echo "From your machine: ssh -N -L 16686:$ip:16686 <user>@<vps>, then open http://127.0.0.1:16686"
}

case "${1:-}" in
  first) shift; cmd_first "$@" ;;
  restore) [[ $# -eq 2 ]] || die "usage: $0 restore <dump file>"; cmd_restore "$2" ;;
  minio-users) preflight; minio_users ;;
  status) cmd_status ;;
  jaeger) cmd_jaeger ;;
  "" | -h | --help) sed -n '2,19p' "$0" ;;
  *) [[ $# -eq 1 ]] || die "usage: $0 <sha>"; cmd_deploy "$1" ;;
esac
