"""FastAPI app. Lifespan: MongoDB only (Redis/stream consumer omitted until deployment)."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse, Response

from app.config import settings
from app.logging_config import setup_logging

setup_logging()

from app.api.approvals import router as approvals_router
from app.api.decide import router as decide_router
from app.api.policies import router as policies_router
from app.ui.router import router as ui_router
from app.db import check_db, close_db, init_db, start_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting application lifespan")
    await start_db()
    try:
        await init_db()
        logger.info("Database indexes initialized")
    except Exception as e:
        logger.warning("Database init failed (MongoDB may be down): %s", e)
    try:
        yield
    finally:
        await close_db()
        logger.info("Application shutdown complete")


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(policies_router)
app.include_router(decide_router)
app.include_router(approvals_router)
app.include_router(ui_router)


@app.get("/", include_in_schema=False)
async def root():
    """Redirect bare root to UI evaluate form."""
    return RedirectResponse(url="/ui/evaluate")


@app.get(
    "/favicon.ico",
    include_in_schema=False,
)
async def favicon() -> Response:
    """Return empty 204 so browsers stop 404-ing favicon."""
    return Response(status_code=204)


@app.get(
    "/apple-touch-icon.png",
    include_in_schema=False,
)
@app.get(
    "/apple-touch-icon-precomposed.png",
    include_in_schema=False,
)
async def apple_touch_icon() -> Response:
    """Return empty 204 so browsers stop 404-ing Apple touch icons."""
    return Response(status_code=204)


@app.get("/health")
async def health():
    """Returns 200 only if MongoDB is up. Redis check added at deployment."""
    db_ok = await check_db()
    if not db_ok:
        logger.warning("Health check failed: database down")
        return JSONResponse(
            content={"status": "unhealthy", "db": "down"},
            status_code=503,
        )
    logger.debug("Health check OK")
    return {"status": "ok", "db": "up"}