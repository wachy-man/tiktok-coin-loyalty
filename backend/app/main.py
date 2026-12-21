import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse

from app.api.routes import admin, health, liff, webhook, worker
from app.config import settings
from app.db import Base, engine
from app import models  # noqa: F401 - ensure models are registered

logging.basicConfig(level=logging.INFO)

app = FastAPI(title=settings.app_name)

_LIFF_CANDIDATES = [
    Path(__file__).resolve().parents[2] / "liff" / "index.html",
    Path(__file__).resolve().parents[1] / "liff" / "index.html",
]


def _get_liff_index() -> Path | None:
    for p in _LIFF_CANDIDATES:
        if p.exists():
            return p
    return None


@app.on_event("startup")
def on_startup() -> None:
    # MVP: auto-create tables. For production, switch to Alembic migrations.
    Base.metadata.create_all(bind=engine)


app.include_router(health.router)
app.include_router(webhook.router)
app.include_router(worker.router)
app.include_router(liff.router)
app.include_router(admin.router)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/liff")


@app.get("/liff", include_in_schema=False)
@app.get("/liff/", include_in_schema=False)
def serve_liff():
    idx = _get_liff_index()
    if not idx:
        return {"ok": False, "detail": "LIFF frontend not found"}
    return FileResponse(idx, media_type="text/html; charset=utf-8")
