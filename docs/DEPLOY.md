# Deploying PlanetHack-X

Development is the StarlinkAI unit at http://127.0.0.1:8020/x/. It uses the dev X app and the sealed `PHX_CLIENT_ID`, `PHX_CLIENT_SECRET`, and `PHX_TOKEN_ENC_KEY` already on this machine. Production is https://planethack.space/x/ and needs its own X app. That app is not created yet, so production deploy does not start the service.

`.github/workflows/deploy.yml` builds the frontend and runs the backend tests on every push and pull request. The tests run with `backend/static` filled, which is how the unit serves the pages.

- Pushing `dev`, or running the workflow by hand with target `development`, copies the app onto `~/PlanetHack-X` and restarts `planethack-x.service`. The job runs on a self-hosted runner labeled `starlinkai`. It leaves `.venv`, `data/`, and `.env.local` in place. Local edits in that checkout are overwritten.
- Pushing `main`, or running the workflow by hand with target `production`, copies the app to `/opt/planethack-x`. If the prod unit or the three prod creds are missing, it stops and changes nothing.

## Runner

Install the GitHub Actions runner on StarlinkAI as user tunas, as a user service, on TunaStarlink/PlanetHack-X. Labels: `self-hosted`, `linux`, `starlinkai`.

## Production, when the X app exists

On the droplet:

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

That reloads Caddy. It restores the previous Caddyfile if validation, compose, or the homepage fails.

The droplet SSH secrets are the same three as on TunaStarlink/PlanetHack (`DROPLET_HOST`, `DROPLET_SSH_KEY`, `DROPLET_KNOWN_HOSTS`). The steps that create the key are in that repo's `docs/DEPLOY-ACTIONS.md`.
