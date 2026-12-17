#!/usr/bin/env bash
# Upgrade only an existing, running local markt project from schema 0011–0013.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
compose=(sudo docker compose -p markt)
pg=("${compose[@]}" exec -T postgres)
query() {
  "${pg[@]}" psql -X -U dispatch -d "$1" -v ON_ERROR_STOP=1 -Atc "$2"
}
version=$(query dispatch 'select version_num from alembic_version')
case "$version" in
  0011|0012|0013) ;;
  *) echo "Unsupported schema $version. See docs/production-readiness.md." >&2; exit 1 ;;
esac
"${compose[@]}" build api migrate worker relay
echo 'Stopping local writers for a consistent upgrade.'
"${compose[@]}" stop api worker relay
echo 'If an upgrade step fails, writers remain stopped. Keep the backup and consult the runbook.' >&2
dir="${HOME}/.local/share/lastmile/backups"
mkdir -p "$dir"
backup=$(mktemp "$dir/markt-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
scratch="restore_$(date +%s)_${RANDOM}"
"${pg[@]}" pg_dump -U dispatch -Fc dispatch > "$backup"
echo "Private database backup saved at $backup"
"${pg[@]}" createdb -U dispatch "$scratch"
cleanup_restore() {
  "${pg[@]}" dropdb -U dispatch "$scratch"
}
trap cleanup_restore EXIT
"${pg[@]}" pg_restore -U dispatch --exit-on-error --no-owner --no-acl -d "$scratch" < "$backup"
test "$(query "$scratch" 'select version_num from alembic_version')" = "$version"
query "$scratch" 'select count(*) as restored_orders from depot_orders'
cleanup_restore
trap - EXIT
echo 'Restore verified. Upgrading the local services.'
"${compose[@]}" run --rm migrate
"${compose[@]}" up --no-build -d --wait
test "$(query dispatch 'select version_num from alembic_version')" = 0013
echo 'Schema 0013 ready. Open http://127.0.0.1:8000/ops'
