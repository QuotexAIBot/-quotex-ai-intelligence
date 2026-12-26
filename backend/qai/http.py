"""Request handling shared by both servers: auth, roles, rate limiting, size limits, errors."""
import collections
import json
import logging
import os
import time
from dataclasses import dataclass

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from .auth import ApiError, ROLES

MAX_BODY = 8_000_000
log = logging.getLogger("qai")


@dataclass
class Ctx:
    user: dict | None
    query: dict
    body: dict


class RateLimiter:
    """In-memory sliding window per client; adequate for a single free-tier instance."""

    def __init__(self):
        self.hits = collections.defaultdict(collections.deque)

    def check(self, key, limit):
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            raise ApiError(429, "Too many requests; wait a minute")
        q.append(now)


def endpoint(app, limiter, role, fn):
    async def handle(request: Request):
        try:
            ip = request.client.host if request.client else "?"
            if os.environ.get("TRUST_PROXY") == "1" and "x-forwarded-for" in request.headers:
                ip = request.headers["x-forwarded-for"].split(",")[-1].strip()
            raw = b""
            async for chunk in request.stream():
                raw += chunk
                if len(raw) > MAX_BODY:
                    raise ApiError(413, "Request too large")
            try:
                body = json.loads(raw) if raw else {}
            except ValueError:
                raise ApiError(400, "Body must be JSON")
            if not isinstance(body, dict):
                raise ApiError(400, "Body must be a JSON object")
            header = request.headers.get("authorization", "")

            def work():
                limit = app.settings()["security"]["rate_limit_per_min"]
                if request.url.path.startswith("/api/auth/") and request.method == "POST":
                    limiter.check(("auth", ip), 10)
                limiter.check(("all", ip), limit)
                user = None
                if role:
                    if not header.startswith("Bearer "):
                        raise ApiError(401, "Sign in required")
                    user = app.auth.user(header[7:])
                    if ROLES.get(user["role"], 0) < ROLES[role]:
                        raise ApiError(403, f"This action needs the {role} role")
                return fn(app, Ctx(user, dict(request.query_params), body))

            return JSONResponse(await run_in_threadpool(work), headers={"Cache-Control": "no-store"})
        except ApiError as e:
            return JSONResponse({"error": e.message}, e.status)
        except Exception:
            log.exception("Unhandled error on %s", request.url.path)
            return JSONResponse({"error": "Internal server error"}, 500)

    return handle
