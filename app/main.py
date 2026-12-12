"""FastAPI entry point.

    uvicorn app.main:app --reload
"""
from __future__ import annotations

import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from loguru import logger
from sqlalchemy import text

from .config import settings
from .database import SessionLocal, engine, init_db
from .routes import building_routes, dxf_routes, image_routes, render_routes
from .websocket import progress

logger.remove()
logger.add(sys.stderr, level="DEBUG" if settings.DEBUG else "INFO",
           format="<green>{time:HH:mm:ss}</green> | <level>{level: <7}</level> | {message}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("{} started; database = {}", settings.APP_NAME, engine.url.render_as_string(hide_password=True))
    yield


app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan,
              description="Generates 2D CAD, DXF, elevations, a section and a 3D model of a Ground + 5 floor building.")

app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory=str(settings.STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(settings.TEMPLATE_DIR))

app.include_router(image_routes.router)
app.include_router(dxf_routes.router)
app.include_router(render_routes.router)
app.include_router(building_routes.router)
app.include_router(progress.router)


@app.get("/", include_in_schema=False)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"app_name": settings.APP_NAME})


@app.get("/health", tags=["system"])
def health():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": "up" if db_ok else "down",
            "dialect": engine.dialect.name, "app": settings.APP_NAME}


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Invalid input", "errors": exc.errors()})


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on {} {}", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error",
                                                   "error": str(exc) if settings.DEBUG else None})
