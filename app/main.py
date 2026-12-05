from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from ai.rag.rag_service import get_rag
from app.api.routes import api_router
from app.config.logging import setup_logging
from app.config.settings import get_settings
from app.database.session import SessionLocal, init_db
from app.exceptions.errors import register_exception_handlers
from app.services.auth_service import AuthService

settings = get_settings()
setup_logging(settings.debug)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()                                   # tables are created automatically
    with SessionLocal() as db:                  # optional first Super Admin from .env
        AuthService(db).bootstrap_superadmin(settings.superadmin_email, settings.superadmin_password)
        from app.services.group_tours_seed import seed_group_tours_starters
        seed_group_tours_starters(db)
    get_rag()                                   # load the FAQ knowledge base
    yield


cors_origins = list(set(settings.cors_origin_list + [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
]))

app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
register_exception_handlers(app)
app.include_router(api_router, prefix=settings.api_v1_prefix)

# Serve uploaded images as static files
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


@app.get("/", include_in_schema=False)
def root():
    return {"app": settings.app_name, "docs": "/docs", "api": settings.api_v1_prefix}
