#!/usr/bin/env bash
# CD: deploy new commits on main, but only once GitHub CI has passed for them.
# Runs every 2 minutes from a systemd timer (ops/systemd/), installed by ops/bootstrap.sh.
# Pull, not push: GitHub never needs SSH access, and port 22 stays closed to the internet.
# Logs: journalctl -u ndr-autodeploy
set -euo pipefail

APP=/srv/ndr-saathi
REPO_SLUG="${REPO_SLUG:-parrth20/NDR_Saathi}"   # public repo: the checks API needs no token
cd "$APP"
exec 9>/tmp/ndr-autodeploy.lock
flock -n 9 || exit 0   # a deploy is still running

git fetch -q origin main
NEW=$(git rev-parse origin/main)
[ "$NEW" = "$(git rev-parse HEAD)" ] && exit 0

# All CI check runs for this commit must be finished and green. Still running -> try next time.
STATE=$(curl -fsS "https://api.github.com/repos/$REPO_SLUG/commits/$NEW/check-runs" | python3 -c '
import json, sys
runs = json.load(sys.stdin).get("check_runs", [])
if any(r["status"] != "completed" for r in runs) or not runs:
    print("wait")
else:
    print("ok" if all(r["conclusion"] == "success" for r in runs) else "failed")')
if [ "$STATE" != "ok" ]; then
  echo "DEPLOY_SKIPPED commit=${NEW:0:7} ci=$STATE"
  exit 0
fi

echo "DEPLOY_START commit=${NEW:0:7}"
git merge -q --ff-only origin/main
docker compose up -d --build          # builds first; running containers stay up if the build fails
docker compose exec -T api python manage.py migrate --noinput
docker compose exec -T nginx nginx -s reload
docker image prune -f >/dev/null
echo "DEPLOY_DONE commit=${NEW:0:7}"
