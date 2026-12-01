import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session
from app.api import cards, ingest, settings, sources
from app.database import engine, init_db
from app.pipeline.retention import purge_expired_unsaved_notices
from app.scheduler import start_scheduler, stop_scheduler
from app.settings_store import ensure_defaults


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with Session(engine) as session:
        ensure_defaults(session)
        purge_expired_unsaved_notices(session)
    if os.environ.get("CAMPUS_HUB_DISABLE_SCHEDULER") != "1":
        start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title="Campus Info Hub API",
    version="0.1.0",
    description="个人校园多源通知聚合与 DDL 提醒中枢",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest.router)
app.include_router(cards.router)
app.include_router(sources.router)
app.include_router(settings.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "campus-info-hub"}


# Serve compiled React frontend if frontend/dist exists
FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
