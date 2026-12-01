#!/usr/bin/env bash
# Database bootstrap for core_api. Must run as a Postgres SUPERUSER, after init-ai.sh (which
# creates the test database). Safe to run again.
#
# - dev: mounted into /docker-entrypoint-initdb.d/, runs once when the pg_data volume is empty.
#   On an older volume: docker compose exec postgres bash /docker-entrypoint-initdb.d/20-init-core.sh
# - CI:  run explicitly with PGHOST/PGPASSWORD set (see .github/workflows/ci.yml).
#
# Note: no `set -u` / `exit` here, because the postgres entrypoint may *source* this file.
set -eo pipefail

: "${POSTGRES_USER:?POSTGRES_USER is required}"
: "${POSTGRES_DB:?POSTGRES_DB is required}"
: "${CORE_DB_PASSWORD:?CORE_DB_PASSWORD is required}"
CORE_DB_USER="${CORE_DB_USER:-mirra_core}"
CORE_TEST_DB="${AI_TEST_DB:-${POSTGRES_DB}_test}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v core_user="$CORE_DB_USER" -v core_pass="$CORE_DB_PASSWORD" -v test_db="$CORE_TEST_DB" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'core_user', :'core_pass')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'core_user') \gexec

SELECT format('CREATE DATABASE %I', :'test_db')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'test_db') \gexec
SQL

for db in "$POSTGRES_DB" "$CORE_TEST_DB"; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" \
    -v core_user="$CORE_DB_USER" -v db="$db" <<'SQL'
-- CONNECT + CREATE lets mirra_core create (and own) its schema `core`; nothing else.
SELECT format('GRANT CONNECT, CREATE ON DATABASE %I TO %I', :'db', :'core_user') \gexec
SQL
done

echo "init-core: role ${CORE_DB_USER}, databases ${POSTGRES_DB} and ${CORE_TEST_DB} ready"
