#!/usr/bin/env bash
# Copy the app to the droplet and restart planethack-x.service.
# Leaves the SQLite database, the sealed creds, the unit, and Caddy alone.
# Stops without changing the droplet when DROPLET_HOST is unset, the unit
# is missing, or the three prod creds are not sealed.
#
# DEPLOY_SINK copies into that directory and does not talk to the droplet.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

static_src="$ROOT/backend/static"
if [[ ! -f "$static_src/index.html" ]]; then
  static_src="$ROOT/frontend/dist"
fi
if [[ ! -f "$static_src/index.html" ]]; then
  echo "missing built frontend" >&2
  exit 1
fi

publish_tree() {
  local dest="$1"
  mkdir -p "$dest/backend/static"
  rsync -a --delete \
    --exclude '.venv/' \
    --exclude 'data/' \
    --exclude '__pycache__/' \
    --exclude '.pytest_cache/' \
    --exclude 'tests/' \
    --exclude 'static/' \
    --exclude '.env' \
    --exclude '.env.local' \
    --exclude '*.sqlite' \
    "$ROOT/backend/" "$dest/backend/"
  rsync -a --delete "$static_src/" "$dest/backend/static/"
}

if [[ -n "${DEPLOY_SINK:-}" ]]; then
  publish_tree "$DEPLOY_SINK"
  echo "prod copy is at $DEPLOY_SINK"
  exit 0
fi

if [[ -n "${GITHUB_REF:-}" && "$GITHUB_REF" != "refs/heads/main" ]]; then
  echo "ref is $GITHUB_REF. Production deploy runs from main only. Nothing was changed."
  exit 0
fi

if [[ -z "${DROPLET_HOST:-}" ]]; then
  echo "DROPLET_HOST is not set. Tests passed. Nothing was deployed."
  exit 0
fi
if [[ ! "$DROPLET_HOST" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "DROPLET_HOST has unexpected characters" >&2
  exit 1
fi
if [[ -z "${DROPLET_SSH_KEY:-}" || -z "${DROPLET_KNOWN_HOSTS:-}" ]]; then
  echo "DROPLET_SSH_KEY or DROPLET_KNOWN_HOSTS is not set" >&2
  exit 1
fi

umask 077
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
key="$HOME/.ssh/planethack_gha_deploy"
known="$HOME/.ssh/known_hosts"
printf '%s\n' "$DROPLET_SSH_KEY" > "$key"
chmod 600 "$key"
printf '%s\n' "$DROPLET_KNOWN_HOSTS" > "$known"
chmod 600 "$known"
unset DROPLET_SSH_KEY

target="root@${DROPLET_HOST}"
ssh_opts=(
  -i "$key"
  -o BatchMode=yes
  -o IdentitiesOnly=yes
  -o StrictHostKeyChecking=yes
  -o UserKnownHostsFile="$known"
)

ssh_droplet() {
  # Callers pass one remote command string. It is not expanded again here.
  # shellcheck disable=SC2029
  ssh "${ssh_opts[@]}" "$target" "$@"
}

if ! ssh_droplet "systemctl cat planethack-x.service >/dev/null 2>&1"; then
  echo "planethack-x.service is not installed on the droplet. Nothing was changed."
  exit 0
fi
if ! ssh_droplet "test -f /etc/credstore.encrypted/PHX_CLIENT_ID.cred && test -f /etc/credstore.encrypted/PHX_CLIENT_SECRET.cred && test -f /etc/credstore.encrypted/PHX_TOKEN_ENC_KEY.cred"; then
  echo "Prod creds are not sealed on the droplet. Nothing was changed."
  exit 0
fi

export RSYNC_RSH="ssh -i ${key} -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=${known}"

remote_sum="$(ssh_droplet "sha256sum /opt/planethack-x/backend/requirements.txt 2>/dev/null" | awk '{print $1}' || true)"
local_sum="$(sha256sum "$ROOT/backend/requirements.txt" | awk '{print $1}')"

publish_tree_remote() {
  ssh_droplet "mkdir -p /opt/planethack-x/backend/static"
  rsync -a --delete \
    --exclude '.venv/' \
    --exclude 'data/' \
    --exclude '__pycache__/' \
    --exclude '.pytest_cache/' \
    --exclude 'tests/' \
    --exclude 'static/' \
    --exclude '.env' \
    --exclude '.env.local' \
    --exclude '*.sqlite' \
    "$ROOT/backend/" "${target}:/opt/planethack-x/backend/"
  rsync -a --delete "$static_src/" "${target}:/opt/planethack-x/backend/static/"
}
publish_tree_remote

if [[ "$remote_sum" != "$local_sum" ]]; then
  ssh_droplet "sudo -u planethack-x env HOME=/var/lib/planethack-x /opt/planethack-x/backend/.venv/bin/pip install -q -r /opt/planethack-x/backend/requirements.txt"
fi

ssh_droplet "systemctl enable planethack-x.service"
ssh_droplet "systemctl restart planethack-x.service"
ssh_droplet "for i in 1 2 3 4 5 6 7 8 9 10; do curl -fsS --max-time 2 http://127.0.0.1:8020/x/api/health && exit 0; sleep 1; done; echo 'local health failed' >&2; exit 1"

body="$(curl -fsS --max-time 20 "https://planethack.space/x/api/health" || true)"
if [[ "$body" == *'"ok":true'* ]]; then
  echo "public health ok"
else
  echo "notice: https://planethack.space/x/api/health is not the app yet. Local health passed."
fi
