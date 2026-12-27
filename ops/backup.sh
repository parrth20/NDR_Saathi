#!/usr/bin/env bash
# Nightly Postgres dump, kept 7 days. Installed as a cron job by ops/bootstrap.sh.
# Restore: gunzip -c FILE | docker compose exec -T db psql -U "$POSTGRES_USER" "$POSTGRES_DB"
set -euo pipefail
APP=/srv/ndr-saathi
OUT=/srv/backups
mkdir -p "$OUT"
cd "$APP"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  | gzip > "$OUT/ndr-$(date +%F).sql.gz"
find "$OUT" -name 'ndr-*.sql.gz' -mtime +7 -delete
