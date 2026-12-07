from collections import OrderedDict
import hashlib
import hmac
from math import ceil
from threading import Lock
from time import monotonic, time

from jwt import PyJWTError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.security import decode_access_token
from app.db import SessionLocal
from app.models.accounts import RequestBucket


class RateLimiter:
    """Bounded fixed-window counter for the single-process local API."""

    def __init__(self, max_clients: int = 10_000):
        self.windows: OrderedDict[tuple[str, str], tuple[float, int]] = OrderedDict()
        self.max_clients = max_clients
        self.lock = Lock()

    def check(self, key: tuple[str, str], limit: int) -> int | None:
        with self.lock:
            now = monotonic()
            while self.windows and next(iter(self.windows.values()))[0] <= now:
                self.windows.popitem(last=False)
            deadline, count = self.windows.get(key, (now + 60, 0))
            if count >= limit or (count == 0 and len(self.windows) >= self.max_clients):
                return max(1, ceil(deadline - now))
            self.windows[key] = (deadline, count + 1)
        return None


limiter = RateLimiter()


def consume_bucket(db: Session, host: str, category: str, limit: int, period: int = 60) -> int | None:
    now = int(time())
    key = hmac.new(settings.jwt_secret.encode(), f"{category}:{host}".encode(), hashlib.sha256).hexdigest()
    bucket = insert(RequestBucket).values(key=key, window=(now // period * period) // 60, hits=1)
    statement = bucket.on_conflict_do_update(
        index_elements=[RequestBucket.key, RequestBucket.window],
        set_={"hits": RequestBucket.hits + 1},
        where=RequestBucket.hits < limit,
    ).returning(RequestBucket.hits)
    hits = db.scalar(statement)
    return period - now % period if hits is None else None


def _shared_check(host: str, category: str, limit: int) -> int | None:
    with SessionLocal.begin() as db:
        return consume_bucket(db, host, category, limit)


async def limit_api_requests(request: Request, call_next):
    path = request.url.path.rstrip("/")
    if request.method != "OPTIONS" and path.startswith("/api/") and path != "/api/health":
        host = request.client.host if request.client else "unknown"
        account_action = path.startswith("/api/auth/") and request.method == "POST"
        category = "login" if account_action else "api"
        maximum = settings.login_requests_per_minute if account_action else settings.api_requests_per_minute
        if settings.portfolio_self_service and request.method == "POST" and path in {
            "/api/auth/register", "/api/auth/password-reset"
        }:
            category, maximum = "account-email", 3
        if settings.environment == "production":
            if not account_action:
                token = request.cookies.get("__Host-supportiq", "")
                if 0 < len(token) < 2048:
                    try:
                        identity = decode_access_token(token)
                        host = "account:" + identity["sub"]
                    except (PyJWTError, KeyError, TypeError):
                        pass
            try:
                retry = await run_in_threadpool(_shared_check, host, category, maximum)
            except SQLAlchemyError:
                return JSONResponse({"detail": "Request limits temporarily unavailable"}, status_code=503)
        else:
            retry = limiter.check((host, category), maximum)
        if retry is not None:
            return JSONResponse({"detail": "Request limit reached"}, status_code=429, headers={"Retry-After": str(retry)})
    return await call_next(request)
