# Auto-deploy PlanetHack-X from main

`.github/workflows/deploy-prod.yml` builds the frontend and runs the backend
tests on every push and pull request. On `main` it then runs
`scripts/ci-deploy-prod.sh`, which copies `backend/` and the built frontend
(as `backend/static/`) to `/opt/planethack-x` on the droplet, installs Python
requirements when `requirements.txt` changed, restarts
`planethack-x.service`, and checks `/x/api/health`.

It does not touch the SQLite database in `/var/lib/planethack-x`, the sealed
creds, the unit, or Caddy.

The deploy does nothing, and says so, while the repo secrets are missing or
`planethack-x.service` is not installed on the droplet.

## What prod still needs (StarlinkAI #5)

PlanetHack-X has only run in dev on StarlinkAI. Before a deploy can serve
https://planethack.space/x/, the droplet needs:

1. Prod X creds, separate from dev: OAuth 2.0 Client ID and Client Secret,
   with `https://planethack.space/x/api/auth/x/callback` registered, and a
   new Fernet key for `PHX_TOKEN_ENC_KEY`.
2. Those three sealed on the droplet as system creds:

   ```bash
   sudo install -d -m 700 /etc/credstore.encrypted
   systemd-ask-password -n "PHX_CLIENT_ID:" | sudo systemd-creds encrypt --name=PHX_CLIENT_ID - /etc/credstore.encrypted/PHX_CLIENT_ID.cred
   systemd-ask-password -n "PHX_CLIENT_SECRET:" | sudo systemd-creds encrypt --name=PHX_CLIENT_SECRET - /etc/credstore.encrypted/PHX_CLIENT_SECRET.cred
   python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" | sudo systemd-creds encrypt --name=PHX_TOKEN_ENC_KEY - /etc/credstore.encrypted/PHX_TOKEN_ENC_KEY.cred
   sudo chmod 600 /etc/credstore.encrypted/PHX_*.cred
   ```

3. The app user, folders and unit: `sudo bash scripts/droplet-setup-prod.sh`
   from a checkout on the droplet. It installs
   `deploy/planethack-x-prod.service` as a system unit running as
   `planethack-x`, with `X_REDIRECT_URI`, `APP_URL` and `COOKIE_SECURE=true`
   set for prod.
4. The first deploy, which copies the code and starts the app. Run the
   workflow by hand from the Actions tab.
5. The Caddy route: `sudo bash scripts/droplet-setup-prod.sh caddy`. It backs
   up the Caddyfile and compose file, adds `deploy/Caddyfile.prod` before the
   `/media` handle, and adds `docker-compose.override.yml` so Caddy, which
   runs in a container, can reach the app on the host at
   `host.docker.internal:8020`. It validates the config and restores the
   backup if Caddy rejects it.

The PlanetHack auto-deploy does not write the Caddyfile, so it will not
remove the `/x` route. `scripts/push-public.sh` in PlanetHack copies the
repo's Caddyfile over the droplet's, which would remove it. After step 5,
bring `deploy/public/Caddyfile` in PlanetHack in line with the droplet, or
stop using `push-public.sh` for Caddy.

The app listens on port 8020 on all interfaces so the Caddy container can
reach it. ufw on the droplet allows only 22, 80 and 443, so 8020 stays
closed from outside. Check with `ufw status`.

## Deploy key and secrets

The deploy key and the secret names are the same as for PlanetHack. The
one-time steps are in PlanetHack `docs/DEPLOY-ACTIONS.md`. Add the same
three secrets to TunaStarlink/PlanetHack-X, Settings, Secrets and
variables, Actions:

- `DROPLET_HOST`
- `DROPLET_SSH_KEY`
- `DROPLET_KNOWN_HOSTS`

## Rollback

Re-run the workflow of an earlier commit from the Actions tab, or revert on
main. The database is not part of a deploy.
