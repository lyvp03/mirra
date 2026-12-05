#!/usr/bin/env bash
# The read-only role of the nightly backup (B3 5-6, B6 3-5): `pg_dump -n core -n ai` runs as
# `mirra_backup`, which may read every table of both schemas and write nothing. Must run as a
# Postgres SUPERUSER. Safe to run again (an existing role keeps its password).
#
# - mounted as /docker-entrypoint-initdb.d/30-init-backup.sh (after 10-init-ai.sh, 20-init-core.sh),
#   it runs once when the pg_data volume is empty; production passes BACKUP_DB_PASSWORD.
#   On an older volume (the script reads POSTGRES_USER and POSTGRES_DB from the container):
#     docker compose exec -T postgres bash -s < docker/postgres/init-backup.sh
#   with another password: docker compose exec -T -e BACKUP_DB_PASSWORD=... postgres bash -s < ...
# - CI: run explicitly with PGHOST/PGPASSWORD set.
#
# Note: no `set -u` / `exit` here, because the postgres entrypoint may *source* this file.
set -eo pipefail

: "${POSTGRES_USER:?POSTGRES_USER is required}"
: "${POSTGRES_DB:?POSTGRES_DB is required}"
BACKUP_DB_USER="${BACKUP_DB_USER:-mirra_backup}"
BACKUP_DB_PASSWORD="${BACKUP_DB_PASSWORD:-mirra_backup_dev}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v backup_user="$BACKUP_DB_USER" -v backup_pass="$BACKUP_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'backup_user', :'backup_pass')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'backup_user') \gexec

-- pg_read_all_data (PostgreSQL 14+): SELECT on every table and sequence and USAGE on every
-- schema, in every database, now and later; no write of any kind.
SELECT format('GRANT pg_read_all_data TO %I', :'backup_user') \gexec
-- A second guard: its sessions start read-only.
SELECT format('ALTER ROLE %I SET default_transaction_read_only = on', :'backup_user') \gexec
SQL

echo "init-backup: read-only role ${BACKUP_DB_USER} ready"
