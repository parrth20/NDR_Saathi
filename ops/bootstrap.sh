#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 server (AWS, Oracle Cloud or any VPS; x86 or ARM).
# Run ON the server:
#   ssh ndr 'bash -s' < ops/bootstrap.sh 1-2-3-4.sslip.io [you@example.com]
# Safe to re-run: every step checks whether it is already done.
set -euo pipefail

DOMAIN="$1"   # a name pointing at this server, e.g. <ip-with-dashes>.sslip.io (free)
EMAIL="${2:-}"  # optional: Let's Encrypt sends certificate expiry warnings here
APP=/srv/ndr-saathi
REPO=https://github.com/parrth20/NDR_Saathi.git

echo "== packages: docker, certbot, firewall, auto security updates =="
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -yq \
  docker.io docker-compose-v2 git certbot fail2ban unattended-upgrades
[ -f /etc/iptables/rules.v4 ] || sudo apt-get install -yq ufw   # Oracle images use iptables
sudo usermod -aG docker "$USER"
sudo dpkg-reconfigure -f noninteractive unattended-upgrades

echo "== docker logs: rotate at 10 MB x 3 files so the disk never fills =="
echo '{"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"}}' \
  | sudo tee /etc/docker/daemon.json >/dev/null
sudo systemctl restart docker

echo "== 2 GB swap (free-tier servers have 1 GB RAM) =="
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== SSH: keys only, no root login =="
printf 'PasswordAuthentication no\nPermitRootLogin no\n' \
  | sudo tee /etc/ssh/sshd_config.d/99-ndr.conf >/dev/null
sudo systemctl reload ssh

echo "== firewall: only SSH, HTTP, HTTPS =="
if [ -f /etc/iptables/rules.v4 ]; then
  # Oracle Cloud images ship their own iptables rules (allow 22, reject the rest) and say
  # not to use ufw. Open 80/443 above the REJECT line and save. Also open them in the
  # subnet's security list in the Oracle console.
  # Edit the saved file (not "netfilter-persistent save", which would also save Docker's rules).
  for port in 80 443; do
    rule="-A INPUT -p tcp -m state --state NEW -m tcp --dport $port -j ACCEPT"
    grep -qF -- "$rule" /etc/iptables/rules.v4 \
      || sudo sed -i "/-A INPUT -j REJECT/i $rule" /etc/iptables/rules.v4
    sudo iptables -C INPUT -p tcp --dport $port -j ACCEPT 2>/dev/null \
      || sudo iptables -I INPUT 5 -p tcp -m state --state NEW --dport $port -j ACCEPT
  done
else
  sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
  sudo ufw --force enable
fi

echo "== app code =="
sudo mkdir -p "$APP" && sudo chown "$USER": "$APP"
[ -d "$APP/.git" ] || git clone "$REPO" "$APP"

echo "== .env with fresh random secrets (only if missing) =="
if [ ! -f "$APP/.env" ]; then
  cat > "$APP/.env" <<ENV
DJANGO_SECRET_KEY=$(openssl rand -hex 32)
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=$DOMAIN
POSTGRES_DB=saathi
POSTGRES_USER=saathi
POSTGRES_PASSWORD=$(openssl rand -hex 16)
POSTGRES_HOST=db
REDIS_URL=redis://redis:6379/0
TMS_BASE_URL=https://d2fx6o52qv8n2b.cloudfront.net
TMS_RATE_PER_MIN=30
EVAL_HOOKS=1
APP_NUM_PROXIES=1
# Fill these in by hand (never commit them):
TMS_POLL_API_KEYS=
ANTHROPIC_API_KEY=
ENV
  chmod 600 "$APP/.env"
fi

echo "== HTTPS certificate (port 80 must be free: run before nginx starts) =="
# Renewal runs automatically (certbot's systemd timer); nginx pauses a few seconds.
if [ ! -d /etc/letsencrypt/live/ndr ]; then
  if [ -n "$EMAIL" ]; then CONTACT=(-m "$EMAIL"); else CONTACT=(--register-unsafely-without-email); fi
  sudo certbot certonly --standalone --non-interactive --agree-tos "${CONTACT[@]}" \
    --cert-name ndr -d "$DOMAIN" \
    --pre-hook "docker compose -f $APP/docker-compose.yml stop nginx" \
    --post-hook "docker compose -f $APP/docker-compose.yml up -d nginx"  # "up": works before nginx was ever created
fi

echo "== nightly database backup (02:30, kept 7 days) =="
sudo mkdir -p /srv/backups && sudo chown "$USER": /srv/backups
# "|| true": with no crontab yet, grep finds nothing and would stop the script (pipefail).
( crontab -l 2>/dev/null | grep -v ops/backup.sh || true; echo "30 2 * * * $APP/ops/backup.sh" ) | crontab -

echo "== auto deploy: main is deployed once GitHub CI passes (every 2 min) =="
sed "s/^User=.*/User=$USER/" "$APP/ops/systemd/ndr-autodeploy.service" \
  | sudo tee /etc/systemd/system/ndr-autodeploy.service >/dev/null
sudo cp "$APP/ops/systemd/ndr-autodeploy.timer" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ndr-autodeploy.timer

echo "== start everything =="
cd "$APP"
sudo docker compose up -d --build
sudo docker compose exec -T api python manage.py migrate --noinput
sudo docker compose ps
echo "Done. Check: curl -I https://$DOMAIN/healthz"
echo "Next: add keys to $APP/.env, then: docker compose up -d"
echo "Ops login: docker compose exec api python manage.py createsuperuser"
