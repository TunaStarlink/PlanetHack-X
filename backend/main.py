from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from config import API_PREFIX
from crypto import require_key
from db import init_db
from routers import auth, health


@asynccontextmanager
async def lifespan(_app: FastAPI):
    require_key()
    init_db()
    yield


app = FastAPI(title="PlanetHack-X", lifespan=lifespan)
app.include_router(health.router, prefix=API_PREFIX)
app.include_router(auth.router, prefix=API_PREFIX)


@app.api_route(
    f"{API_PREFIX}/{{rest:path}}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    include_in_schema=False,
)
def unknown_api(rest: str) -> None:
    # Registered after the real routes. Without it, the static GET catch-all
    # makes POST /x/api/* answer 405 once backend/static exists.
    del rest
    raise HTTPException(status_code=404)


_static = Path(__file__).resolve().parent / "static"


def _safe_static(rest: str) -> Path | None:
    root = _static.resolve()
    candidate = (root / rest).resolve()
    if not candidate.is_file():
        return None
    if candidate != root and root not in candidate.parents:
        return None
    return candidate


if _static.is_dir():

    @app.get("/x")
    def x_root():
        return RedirectResponse("/x/", status_code=302)

    @app.get("/x/")
    def spa_index():
        return FileResponse(_static / "index.html")

    @app.get("/x/{rest:path}")
    def spa(rest: str):
        if rest == "api" or rest.startswith("api/"):
            raise HTTPException(status_code=404)
        found = _safe_static(rest)
        if found is not None:
            return FileResponse(found)
        index = _static / "index.html"
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(status_code=404)
