#!/usr/bin/env bash
# One-time PlanetHack-X prod setup on the planethack.space droplet (StarlinkAI #5).
# Run as root on the droplet from a checkout of this repo, for example
# /root/PlanetHack-X. Safe to run again.
#
#   bash scripts/droplet-setup-prod.sh          app user, folders, unit. Does not touch Caddy.
#   bash scripts/droplet-setup-prod.sh caddy    also adds the /x route to Caddy.
#
# It does not create the sealed creds. Seal them first (docs/DEPLOY-ACTIONS.md):
# the unit fails to start while /etc/credstore.encrypted/PHX_*.cred are missing.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CADDY_DIR=/root/planethack
MODE="${1:-app}"

if [[ "$(id -u)" != 0 ]]; then
  echo "run as root on the droplet" >&2
  exit 1
fi

if ! id planethack-x >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/planethack-x --shell /usr/sbin/nologin planethack-x
fi
install -d -o planethack-x -g planethack-x -m 750 /var/lib/planethack-x
install -d -o planethack-x -g planethack-x -m 755 /opt/planethack-x

missing=0
for n in PHX_CLIENT_ID PHX_CLIENT_SECRET PHX_TOKEN_ENC_KEY; do
  if [[ ! -s "/etc/credstore.encrypted/$n.cred" ]]; then
    echo "missing sealed cred /etc/credstore.encrypted/$n.cred"
    missing=1
  fi
done

install -m 644 "$ROOT/deploy/planethack-x-prod.service" /etc/systemd/system/planethack-x.service
systemctl daemon-reload
systemctl enable planethack-x.service
if [[ "$missing" == 0 ]]; then
  echo "unit installed and enabled; the first deploy from main starts it"
else
  echo "unit installed and enabled, but it will not start until the creds above are sealed"
fi

if [[ "$MODE" != caddy ]]; then
  echo "Caddy not changed. Run with 'caddy' to add the /x route."
  exit 0
fi

echo "== Caddy"
cd "$CADDY_DIR"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
cp -p Caddyfile "Caddyfile.bak-phx-$stamp"
cp -p docker-compose.yml "docker-compose.yml.bak-phx-$stamp"

if [[ ! -f docker-compose.override.yml ]]; then
  install -m 644 "$ROOT/deploy/docker-compose.override.yml" docker-compose.override.yml
elif ! grep -q host.docker.internal docker-compose.override.yml; then
  echo "docker-compose.override.yml exists and does not mention host.docker.internal; merge deploy/docker-compose.override.yml by hand" >&2
  exit 1
fi

if grep -q 'handle /x' Caddyfile; then
  echo "Caddyfile already has an /x handle"
else
  # Insert the /x handles before the /media handle.
  awk -v snippet="$ROOT/deploy/Caddyfile.prod" '
    !done && /^[[:space:]]*handle \/media\/\* \{/ {
      while ((getline line < snippet) > 0) if (line !~ /^#/ && line != "") print "\t" line
      print ""
      done=1
    }
    { print }
    END { if (!done) exit 3 }
  ' "Caddyfile.bak-phx-$stamp" > Caddyfile.new || { echo "no /media handle in Caddyfile; add deploy/Caddyfile.prod by hand" >&2; rm -f Caddyfile.new; exit 1; }
  mv Caddyfile.new Caddyfile
fi

docker compose up -d
if ! docker compose exec -T caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile; then
  echo "Caddy rejected the new config; restoring Caddyfile.bak-phx-$stamp" >&2
  cp -p "Caddyfile.bak-phx-$stamp" Caddyfile
  docker compose up -d --force-recreate caddy
  exit 1
fi
docker compose up -d --force-recreate caddy
echo "Caddy reloaded with the /x route. Backups: Caddyfile.bak-phx-$stamp, docker-compose.yml.bak-phx-$stamp"
curl -s -o /dev/null -w 'https://planethack.space/ %{http_code}\n' https://planethack.space/ || true
curl -s -o /dev/null -w 'https://planethack.space/x/api/health %{http_code}\n' https://planethack.space/x/api/health || true
