# Deploying PlanetHack-X

Development is the StarlinkAI unit at http://127.0.0.1:8020/x/. The droplet at https://planethack.space/x/ uses the same X app: the same `PHX_CLIENT_ID` and `PHX_CLIENT_SECRET`. Each host has its own `PHX_TOKEN_ENC_KEY`, so a token database from one box cannot be read on the other. A separate prod X app can wait.

`.github/workflows/deploy.yml` builds the frontend and runs the backend tests on every push and pull request. The tests run with `backend/static` filled, which is how the unit serves the pages.

- Pushing `dev`, or running the workflow by hand with target `development`, copies the app onto `~/PlanetHack-X` and restarts `planethack-x.service`. The job runs on a self-hosted runner labeled `starlinkai`. It leaves `.venv`, `data/`, and `.env.local` in place. Local edits in that checkout are overwritten.
- Pushing `main`, or running the workflow by hand with target `production`, copies the app to `/opt/planethack-x`. If the prod unit or the three prod creds are missing, it stops and changes nothing.

## Runner

Install the GitHub Actions runner on StarlinkAI as user tunas, as a user service, on TunaStarlink/PlanetHack-X. Labels: `self-hosted`, `linux`, `starlinkai`.

## Droplet

The droplet copies the dev app's client id and secret. It does not reuse the dev Fernet key. On the droplet:

```bash
sudo bash scripts/droplet-setup-prod.sh install
sudo bash scripts/droplet-setup-prod.sh seal PHX_CLIENT_ID
sudo bash scripts/droplet-setup-prod.sh seal PHX_CLIENT_SECRET
sudo bash scripts/droplet-setup-prod.sh seal-fernet
```

`seal` reads the value from a prompt. `seal-fernet` generates a new key and seals it without printing it. Then run the production workflow by hand. After local health passes, add the Caddy route:

```bash
sudo bash scripts/droplet-setup-prod.sh caddy
```

That reloads Caddy. It restores the previous Caddyfile if validation, compose, or the homepage fails. It then allows TCP 8020 from the Caddy container's bridge only, and checks `https://planethack.space/x/api/health`. The public interface stays closed. If that health check fails, the new Caddyfile is left in place and the script exits non-zero.

The droplet SSH secrets are the same three as on TunaStarlink/PlanetHack (`DROPLET_HOST`, `DROPLET_SSH_KEY`, `DROPLET_KNOWN_HOSTS`). The steps that create the key are in that repo's `docs/DEPLOY-ACTIONS.md`.
