import logging

from fastapi import FastAPI

from app.api.routes import admin, health, liff, webhook, worker
from app.config import settings
from app.db import Base, engine
from app import models  # noqa: F401 - ensure models are registered

logging.basicConfig(level=logging.INFO)

app = FastAPI(title=settings.app_name)


@app.on_event("startup")
def on_startup() -> None:
    # MVP: auto-create tables. For production, switch to Alembic migrations.
    Base.metadata.create_all(bind=engine)


app.include_router(health.router)
app.include_router(webhook.router)
app.include_router(worker.router)
app.include_router(liff.router)
app.include_router(admin.router)
