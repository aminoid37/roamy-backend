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
if not settings.has_strong_secret_key:
    import logging
    logging.getLogger("roamy_vibes.security").warning(
        "SECRET_KEY is missing or weak in %s mode. Set a strong SECRET_KEY in backend/.env.",
        settings.environment,
    )

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()                                   # tables are created automatically
    with SessionLocal() as db:                  # optional first Super Admin from .env
        AuthService(db).bootstrap_superadmin(
            settings.superadmin_email,
            settings.superadmin_password,
            require_in_production=settings.is_production,
        )
        from app.services.group_tours_seed import seed_group_tours_starters
        seed_group_tours_starters(db)
        if settings.auto_seed_catalog:
            from app.seeds.catalog_seeder import seed_catalog_from_fixture
            seed_summary = seed_catalog_from_fixture(db)
            totals = seed_summary["totals"]
            import logging
            logging.getLogger("roamy_vibes.catalog_seed").info(
                "Startup catalog seed finished: inserted=%d updated=%d skipped=%d conflicts=%d",
                totals["inserted"],
                totals["updated"],
                totals["skipped"],
                totals["conflicts"],
            )
    get_rag()                                   # load the FAQ knowledge base
    yield


cors_origins = list(set(settings.cors_origin_list + [
    "https://localhost",
    "http://localhost",
    "capacitor://localhost",
    "ionic://localhost",
    "https://tour.aminoid.in",
    "http://localhost:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
    "https://roamy-frontend.vercel.app"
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
