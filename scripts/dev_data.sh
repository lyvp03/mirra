#!/usr/bin/env bash
# Moves the data of the dev shop (docker-compose.yml) between machines. Git holds the code and the
# seed only; accounts, orders, chats, settings and pictures live in Docker volumes.
#
#   bash scripts/dev_data.sh save DIR           writes DIR/mirra.dump and DIR/minio.tar
#   bash scripts/dev_data.sh restore DIR --yes  REPLACES this machine's data with them
#
# Run it in Git Bash on Windows. DIR must stay private: it holds accounts and customers' photos.
# Not in DIR: the .env files (provider keys) and .dev-keys/ (make new ones: scripts/dev_keys.py),
# and Redis, which only holds short-lived data. For production see deploy/README.md.
set -euo pipefail

usage() { sed -n '5,6p' "$0" | cut -c3-; exit 2; }
[ $# -ge 2 ] || usage
mode="$1" dir="$2"
export MSYS_NO_PATHCONV=1 # Git Bash must leave /data alone
case "$dir" in /* | [A-Za-z]:*) ;; *) dir="$PWD/$dir" ;; esac
cd "$(dirname "$0")/.."

in_db() { docker compose exec -T postgres sh -c "$1"; }
# A shell in the MinIO volume, from an image compose has anyway (MinIO's own may have no tar).
in_pictures() {
  docker run --rm -i --volumes-from "$(docker compose ps -aq minio)" --workdir /data \
    --entrypoint sh pgvector/pgvector:pg17 -c "$1"
}

case "$mode" in
save)
  mkdir -p "$dir"
  in_db 'pg_dump -Fc -n core -n ai -U "$POSTGRES_USER" "$POSTGRES_DB"' >"$dir/mirra.dump"
  in_pictures 'tar -cf - --exclude=./.minio.sys/tmp .' >"$dir/minio.tar"
  ls -lh "$dir/mirra.dump" "$dir/minio.tar"
  ;;
restore)
  [ -s "$dir/mirra.dump" ] && [ -s "$dir/minio.tar" ] || { echo "no backup in $dir" >&2; exit 1; }
  [ "${3:-}" = "--yes" ] || { echo "this REPLACES the data of this machine: add --yes" >&2; exit 2; }
  docker compose up -d --wait postgres minio
  in_db 'pg_restore --clean --if-exists --exit-on-error --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    <"$dir/mirra.dump"
  docker compose stop minio
  in_pictures 'find . -mindepth 1 -delete && tar -xf -' <"$dir/minio.tar"
  docker compose up -d --wait minio
  in_db 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
select (select count(*) from core.products) as products,
       (select count(*) from core.product_images) as pictures,
       (select count(*) from core.orders) as orders;
SQL
  ;;
*) usage ;;
esac
