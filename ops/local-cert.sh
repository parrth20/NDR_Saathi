#!/usr/bin/env bash
# Laptop only: a self-signed certificate so nginx can serve HTTPS on localhost.
# Same folder layout as Let's Encrypt, so nginx/ndr.conf is the same everywhere.
# Then put LETSENCRYPT_DIR=./ops/local-certs in .env
set -euo pipefail
DIR="$(dirname "$0")/local-certs/live/ndr"
mkdir -p "$DIR"
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=localhost" \
  -keyout "$DIR/privkey.pem" -out "$DIR/fullchain.pem" 2>/dev/null
echo "Wrote $DIR"
