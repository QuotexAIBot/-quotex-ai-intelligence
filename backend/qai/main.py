"""FastAPI entry point with interactive docs at /docs.
Run: uvicorn qai.main:app --app-dir backend"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import __version__
from .http import RateLimiter, endpoint
from .server import DIST, cors_options, lifespan
from .service import App, ROUTES

core, limiter = App(), RateLimiter()
app = FastAPI(title="Quotex AI Intelligence API", version=__version__,
              description="Analysis only. Send 'Authorization: Bearer <token>' from /api/auth/login. See docs/API.md.",
              lifespan=lifespan(core))
app.add_middleware(CORSMiddleware, **cors_options())
for method, path, role, fn, summary in ROUTES:
    app.add_api_route(path, endpoint(core, limiter, role, fn), methods=[method],
                      summary=summary + (f" [{role}]" if role else " [public]"), response_model=None)
if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True))
