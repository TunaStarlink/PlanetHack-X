#!/usr/bin/env bash
# Publish this checkout onto the StarlinkAI dev app and restart its user unit.
# Leaves .venv, data/, .env.local, and the sealed creds alone.
#
# PHX_DEV_ROOT defaults to ~/PlanetHack-X, which is what planethack-x.service uses.
# DEPLOY_SINK copies into that directory and does not restart anything.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
dest="${PHX_DEV_ROOT:-$HOME/PlanetHack-X}"
if [[ -n "${DEPLOY_SINK:-}" ]]; then
  dest="$DEPLOY_SINK"
fi

static_src="$ROOT/backend/static"
if [[ ! -f "$static_src/index.html" ]]; then
  static_src="$ROOT/frontend/dist"
fi
if [[ ! -f "$static_src/index.html" ]]; then
  echo "missing built frontend. Build frontend/ or download the artifact into backend/static." >&2
  exit 1
fi

mkdir -p "$dest/backend/static"
rsync -a --delete \
  --exclude '.venv/' \
  --exclude 'data/' \
  --exclude '__pycache__/' \
  --exclude '.pytest_cache/' \
  --exclude 'static/' \
  --exclude '.env' \
  --exclude '.env.local' \
  --exclude '.requirements.sha256' \
  --exclude '*.sqlite' \
  "$ROOT/backend/" "$dest/backend/"
rsync -a --delete "$static_src/" "$dest/backend/static/"

if [[ -n "${DEPLOY_SINK:-}" ]]; then
  echo "dev copy is at $dest"
  exit 0
fi

py="$dest/backend/.venv/bin/python"
if [[ ! -x "$py" ]]; then
  echo "no venv at $dest/backend/.venv. The unit was not restarted." >&2
  exit 1
fi

stamp="$dest/backend/.requirements.sha256"
sum="$(sha256sum "$dest/backend/requirements.txt" | awk '{print $1}')"
if [[ ! -f "$stamp" || "$(cat "$stamp")" != "$sum" ]]; then
  if [[ -x "$dest/backend/.venv/bin/pip" ]]; then
    "$dest/backend/.venv/bin/pip" install -q -r "$dest/backend/requirements.txt"
  elif command -v uv >/dev/null 2>&1; then
    # This host's venv was built with uv, so it has no pip binary.
    uv pip install --python "$py" -r "$dest/backend/requirements.txt"
  else
    echo "requirements changed and the venv has no pip or uv. The unit was not restarted." >&2
    exit 1
  fi
  printf '%s\n' "$sum" > "$stamp"
fi

systemctl --user restart planethack-x.service
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS --max-time 2 http://127.0.0.1:8020/x/api/health >/dev/null; then
    echo "dev health ok"
    exit 0
  fi
  sleep 1
done
echo "dev health check failed" >&2
exit 1
