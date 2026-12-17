from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import STORAGE_DIR, ensure_storage_dirs
from app.database import init_db
from app.routes.health import router as health_router
from app.routes.projects import router as projects_router
from app.routes.upload import router as upload_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize storage directories and SQLite database on application startup."""
    init_db()
    yield


ensure_storage_dirs()

app = FastAPI(
    title="AI House Renovation API",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/storage", StaticFiles(directory=str(STORAGE_DIR)), name="storage")

app.include_router(health_router)
app.include_router(upload_router)
app.include_router(projects_router)
