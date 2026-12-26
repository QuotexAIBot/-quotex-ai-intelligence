"""Starlette entry point (tested). Also serves the built frontend if present.
Run: uvicorn qai.server:create_app --factory --app-dir backend"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .http import RateLimiter, endpoint
from .service import App, ROUTES

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def cors_options():
    origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    return {"allow_origins": origins, "allow_methods": ["GET", "POST", "PUT"],
            "allow_headers": ["Authorization", "Content-Type"]}


def lifespan(core: App):
    """Run the background scheduler for as long as the server is up."""
    @asynccontextmanager
    async def run(_app):
        core.scheduler.start()
        try:
            yield
        finally:
            core.scheduler.stop()
    return run


def create_app(core: App | None = None):
    core, limiter = core or App(), RateLimiter()
    routes = [Route(path, endpoint(core, limiter, role, fn), methods=[method])
              for method, path, role, fn, _ in ROUTES]
    if DIST.is_dir():
        routes.append(Mount("/", StaticFiles(directory=DIST, html=True)))
    return Starlette(routes=routes, middleware=[Middleware(CORSMiddleware, **cors_options())],
                     lifespan=lifespan(core))
