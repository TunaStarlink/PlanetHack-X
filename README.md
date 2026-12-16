# PlanetHack-X

Multi-user X app for Twitch streamers. Each streamer connects their own X account and, later, posts their own clips to it. This pass is sign-in and the app shell.

## Run locally

```bash
make install-backend
make install-frontend
cp backend/.env.example backend/.env.local
```

Fill in `PHX_CLIENT_ID`, `PHX_CLIENT_SECRET`, and `PHX_TOKEN_ENC_KEY` in `backend/.env.local`. Then:

```bash
make backend
make frontend
```

Open http://127.0.0.1:5176/x/ (not `localhost`; the callback host and the cookie host have to match).

`make test` runs the backend tests. `make build` writes the frontend into `backend/static` for the `/x/` site.

## Environment

`PHX_CLIENT_ID` and `PHX_CLIENT_SECRET` are the X app's OAuth 2.0 client id and secret. `PHX_TOKEN_ENC_KEY` is a Fernet key for tokens stored in SQLite.

On StarlinkAI, `deploy/planethack-x.service` loads those three from the credstore into `$CREDENTIALS_DIRECTORY`. A sealed value wins over `backend/.env.local`. That file is the fallback for local dev, and it also holds `X_REDIRECT_URI`, `APP_URL`, `COOKIE_SECURE`, and `SQLITE_PATH`.

Register both callback URLs on the X app:

- http://127.0.0.1:5176/x/api/auth/x/callback
- https://planethack.space/x/api/auth/x/callback

On the public host, set `X_REDIRECT_URI` to the public callback, `APP_URL` to `https://planethack.space/x/`, and `COOKIE_SECURE=true`.

Development on StarlinkAI is the user unit at http://127.0.0.1:8020/x/. A push to `dev` republishes this checkout there. The droplet at https://planethack.space/x/ uses the same X app client id and secret, with its own Fernet key. A separate prod X app can wait. See [`docs/DEPLOY.md`](docs/DEPLOY.md).

Privacy is `/x/privacy`. Terms are `/x/terms`.
