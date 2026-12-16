#!/usr/bin/env bash
# Deploy PlanetHack-X to the planethack.space droplet from GitHub Actions
# (.github/workflows/deploy-prod.yml). Runs on the runner after the frontend
# build. Needs DEPLOY_SSH_TARGET (an ssh host that logs in as root).
#
# Copies the backend and the built frontend to /opt/planethack-x, installs
# Python requirements when they changed, and restarts planethack-x.service.
# It never touches the SQLite database (/var/lib/planethack-x), the sealed
# creds, the unit, or Caddy.
#
# Until scripts/droplet-setup-prod.sh has been run on the droplet, the unit
# does not exist. Then this script says so and exits 0 without copying.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${DEPLOY_SSH_TARGET:-}"
APP_DIR="${APP_DIR:-/opt/planethack-x}"
UNIT=planethack-x.service

if [[ ! "$TARGET" =~ ^[A-Za-z0-9._@:-]+$ ]]; then
  echo "DEPLOY_SSH_TARGET must be an ssh host" >&2
  exit 1
fi
if [[ ! -f "$ROOT/frontend/dist/index.html" ]]; then
  echo "missing frontend/dist/index.html; build the frontend first" >&2
  exit 1
fi

SSH=(ssh -o BatchMode=yes -o ConnectTimeout=20)

# ssh exits 255 when the connection itself fails; that is an error, not a skip.
state="$("${SSH[@]}" "$TARGET" "if systemctl cat $UNIT >/dev/null 2>&1; then echo installed; else echo missing; fi")" || {
  echo "::error::could not reach $TARGET over SSH"
  exit 1
}
if [[ "$state" != installed ]]; then
  echo "::notice::$UNIT is not installed on the droplet, so nothing was deployed. Prod setup is StarlinkAI #5."
  exit 0
fi

echo "== code"
"${SSH[@]}" "$TARGET" "mkdir -p $APP_DIR/backend $APP_DIR/frontend"
rsync -a --delete -e "${SSH[*]}" \
  --exclude .venv --exclude __pycache__ --exclude .pytest_cache \
  --exclude data --exclude static --exclude '.env*' \
  "$ROOT/backend/" "$TARGET:$APP_DIR/backend/"
rsync -a --delete -e "${SSH[*]}" "$ROOT/frontend/dist/" "$TARGET:$APP_DIR/backend/static/"

echo "== python requirements"
req_sum="$(sha256sum "$ROOT/backend/requirements.txt" | cut -d' ' -f1)"
"${SSH[@]}" "$TARGET" "set -e; cd $APP_DIR/backend
  if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
  if [ \"\$(cat .venv/.requirements.sha256 2>/dev/null)\" != '$req_sum' ]; then
    .venv/bin/pip install -q -r requirements.txt
    echo '$req_sum' > .venv/.requirements.sha256
  fi
  chown -R planethack-x:planethack-x $APP_DIR"

echo "== restart"
"${SSH[@]}" "$TARGET" "systemctl restart $UNIT"
for _ in $(seq 1 15); do
  if out="$("${SSH[@]}" "$TARGET" "curl -fsS http://127.0.0.1:8020/x/api/health" 2>/dev/null)"; then
    echo "$out"
    echo "deployed ${GITHUB_SHA:-local build}"
    exit 0
  fi
  sleep 2
done
echo "::error::$UNIT did not answer /x/api/health after the restart"
"${SSH[@]}" "$TARGET" "systemctl status $UNIT --no-pager -n 30 || true; journalctl -u $UNIT --no-pager -n 50 || true"
exit 1
