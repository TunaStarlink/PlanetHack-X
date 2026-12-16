#!/usr/bin/env bash
# Prepare the droplet for PlanetHack-X.
#   install                      user, dirs, venv, unit. Does not start without creds.
#   caddy                        add /x and reload Caddy. Restores the backup if that fails.
#   caddy-file <dir>             same file edit, no Docker. For a local check.
#   seal-fernet                  new Fernet key, sealed, never printed.
#   seal PHX_CLIENT_ID|PHX_CLIENT_SECRET
#                                reads the value from a prompt, then seals it.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SITE="${PHX_CADDY_DIR:-/root/planethack}"

die() {
  echo "$1" >&2
  exit 1
}

insert_caddy() {
  local dir="$1"
  local caddy="$dir/Caddyfile"
  local snippet="$ROOT/deploy/caddy-x.snippet"
  local tmp
  [[ -f "$caddy" ]] || die "missing $caddy"
  [[ -f "$snippet" ]] || die "missing $snippet"
  if grep -F -q 'handle /x/*' "$caddy" || grep -F -q 'handle /x {' "$caddy"; then
    echo "Caddyfile already routes /x"
    return 0
  fi
  if ! grep -F -q "$(printf '\thandle /media/* {')" "$caddy"; then
    die "Caddyfile has no /media handle to insert before"
  fi
  tmp="$(mktemp)"
  awk -v snippet="$snippet" '
    BEGIN {
      while ((getline line < snippet) > 0) {
        buf = buf line "\n"
      }
    }
    index($0, "\thandle /media/* {") == 1 && !done {
      printf "%s", buf
      done = 1
    }
    { print }
  ' "$caddy" > "$tmp"
  if ! grep -q 'host.docker.internal:8020' "$tmp"; then
    rm -f "$tmp"
    die "failed to insert the /x routes"
  fi
  mv "$tmp" "$caddy"
  echo "added /x routes to $caddy"
}

write_override() {
  local dir="$1"
  local override="$dir/docker-compose.override.yml"
  if [[ -f "$override" ]]; then
    if grep -q 'host.docker.internal' "$override"; then
      echo "compose override already reaches the host"
      return 0
    fi
    die "$override exists and does not mention host.docker.internal. Left it alone."
  fi
  cp "$ROOT/deploy/docker-compose.override.yml" "$override"
  echo "wrote $override"
}

restore_caddy() {
  local backup="$1"
  cp -a "$backup/Caddyfile" "$SITE/Caddyfile"
  if [[ -f "$backup/docker-compose.override.yml" ]]; then
    cp -a "$backup/docker-compose.override.yml" "$SITE/docker-compose.override.yml"
  else
    rm -f "$SITE/docker-compose.override.yml"
  fi
}

allow_caddy_bridge() {
  local cid ip prefix
  cid="$(docker ps -qf name=planethack-caddy-1)"
  [[ -n "$cid" ]] || die "planethack-caddy-1 is not running"
  ip="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$cid")"
  [[ "$ip" =~ ^([0-9]+)\.([0-9]+)\.[0-9]+\.[0-9]+$ ]] || die "could not read the Caddy container address"
  prefix="${BASH_REMATCH[1]}.${BASH_REMATCH[2]}.0.0/16"
  if ufw status | grep -F "$prefix" | grep -q '8020'; then
    echo "ufw already allows $prefix to 8020"
    return 0
  fi
  ufw allow from "$prefix" to any port 8020 proto tcp comment 'planethack-x from caddy'
  echo "ufw allows $prefix to reach port 8020"
}

cmd="${1:-install}"
case "$cmd" in
  caddy-file)
    [[ -n "${2:-}" ]] || die "usage: droplet-setup-prod.sh caddy-file <dir>"
    insert_caddy "$2"
    write_override "$2"
    ;;
  install)
    [[ "$(id -u)" -eq 0 ]] || die "install runs as root on the droplet"
    if ! id planethack-x >/dev/null 2>&1; then
      useradd --system --no-create-home --shell /usr/sbin/nologin planethack-x
    fi
    mkdir -p /opt/planethack-x/backend /var/lib/planethack-x /etc/credstore.encrypted
    if ! python3 -c 'import ensurepip' >/dev/null 2>&1; then
      apt-get update -qq
      apt-get install -y python3-venv
    fi
    if [[ ! -x /opt/planethack-x/backend/.venv/bin/pip ]]; then
      rm -rf /opt/planethack-x/backend/.venv
      python3 -m venv /opt/planethack-x/backend/.venv
    fi
    chown -R planethack-x:planethack-x /opt/planethack-x /var/lib/planethack-x
    install -m 644 "$ROOT/deploy/planethack-x-prod.service" /etc/systemd/system/planethack-x.service
    systemctl daemon-reload
    if [[ -f /etc/credstore.encrypted/PHX_CLIENT_ID.cred && -f /etc/credstore.encrypted/PHX_CLIENT_SECRET.cred && -f /etc/credstore.encrypted/PHX_TOKEN_ENC_KEY.cred ]]; then
      systemctl enable --now planethack-x.service
      echo "unit enabled"
    else
      echo "unit installed. Prod creds are not sealed, so the service was not started."
    fi
    ;;
  caddy)
    [[ "$(id -u)" -eq 0 ]] || die "caddy runs as root on the droplet"
    [[ -f "$SITE/Caddyfile" ]] || die "missing $SITE/Caddyfile"
    stamp="$(date -u +%Y%m%dT%H%M%SZ)"
    backup="$SITE/backup-$stamp"
    mkdir -p "$backup"
    cp -a "$SITE/Caddyfile" "$SITE/docker-compose.yml" "$backup/"
    if [[ -f "$SITE/docker-compose.override.yml" ]]; then
      cp -a "$SITE/docker-compose.override.yml" "$backup/"
    fi
    insert_caddy "$SITE"
    write_override "$SITE"
    set -a
    # shellcheck disable=SC1091
    source "$SITE/.env"
    set +a
    if ! docker run --rm \
      -v "$SITE/Caddyfile:/etc/caddy/Caddyfile:ro" \
      -e "PUBLIC_HOST=${PUBLIC_HOST}" \
      caddy:2.8 \
      caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile; then
      restore_caddy "$backup"
      die "Caddy rejected the file. Restored $backup"
    fi
    if ! (cd "$SITE" && docker compose up -d); then
      restore_caddy "$backup"
      cp -a "$backup/docker-compose.yml" "$SITE/docker-compose.yml"
      (cd "$SITE" && docker compose up -d) || true
      die "docker compose failed. Restored $backup and tried to bring Caddy back."
    fi
    homepage_ok=0
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
      if curl -fsS --max-time 5 "https://planethack.space/" -o /dev/null; then
        homepage_ok=1
        break
      fi
      sleep 2
    done
    if [[ "$homepage_ok" != 1 ]]; then
      restore_caddy "$backup"
      (cd "$SITE" && docker compose up -d) || true
      die "homepage failed after the reload. Restored $backup"
    fi
    allow_caddy_bridge
    x_ok=0
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      if curl -fsS --max-time 5 "https://planethack.space/x/api/health" | grep -q '"ok":true'; then
        x_ok=1
        break
      fi
      sleep 1
    done
    if [[ "$x_ok" != 1 ]]; then
      die "homepage is up. https://planethack.space/x/api/health did not return ok. Left the Caddyfile in place."
    fi
    echo "Caddy is serving /x via host.docker.internal:8020"
    ;;
  seal-fernet)
    [[ "$(id -u)" -eq 0 ]] || die "seal-fernet runs as root on the droplet"
    mkdir -p /etc/credstore.encrypted
    python3 -c 'import base64, os, sys; sys.stdout.buffer.write(base64.urlsafe_b64encode(os.urandom(32)))' \
      | systemd-creds encrypt --name=PHX_TOKEN_ENC_KEY - /etc/credstore.encrypted/PHX_TOKEN_ENC_KEY.cred
    chmod 600 /etc/credstore.encrypted/PHX_TOKEN_ENC_KEY.cred
    echo "sealed PHX_TOKEN_ENC_KEY"
    ;;
  seal)
    [[ "${2:-}" == "PHX_CLIENT_ID" || "${2:-}" == "PHX_CLIENT_SECRET" ]] || die "usage: droplet-setup-prod.sh seal PHX_CLIENT_ID|PHX_CLIENT_SECRET"
    [[ "$(id -u)" -eq 0 ]] || die "seal runs as root on the droplet"
    mkdir -p /etc/credstore.encrypted
    systemd-ask-password -n "$2: " \
      | systemd-creds encrypt --name="$2" - "/etc/credstore.encrypted/$2.cred"
    chmod 600 "/etc/credstore.encrypted/$2.cred"
    echo "sealed $2"
    ;;
  *)
    die "usage: droplet-setup-prod.sh install|caddy|caddy-file <dir>|seal-fernet|seal PHX_CLIENT_ID|PHX_CLIENT_SECRET"
    ;;
esac
