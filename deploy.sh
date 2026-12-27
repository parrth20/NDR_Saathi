#!/usr/bin/env bash
# Ship the latest pushed code to the server over SSH.
# Usage: ./deploy.sh            (uses the "ndr" host from ~/.ssh/config)
#        ./deploy.sh other-host
set -euo pipefail

HOST="${1:-ndr}"

ssh "$HOST" 'set -e
  cd /srv/ndr-saathi
  git pull --ff-only
  docker compose up -d --build
  docker compose exec -T api python manage.py migrate --noinput
  docker compose exec -T nginx nginx -s reload   # pick up nginx/*.conf changes
  docker image prune -f >/dev/null
  docker compose ps'
