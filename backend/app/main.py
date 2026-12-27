"""FastAPI application entry point with structured JSON request logging."""

import logging
import time
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

try:
    from pythonjsonlogger.json import JsonFormatter
except ImportError:  # pragma: no cover - python-json-logger < 3
    from pythonjsonlogger.jsonlogger import JsonFormatter

from app.api.deps import limiter
from app.api.v1 import auth, projects, uploads
from app.core.config import get_settings


def _configure_logging() -> logging.Logger:
    logger = logging.getLogger("framedeck.access")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


access_logger = _configure_logging()
settings = get_settings()

app = FastAPI(title="Frame Deck API", version="0.1.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Bootstrap-Secret"],
)


@app.middleware("http")
async def json_request_logger(request: Request, call_next):
    request_id = str(uuid4())
    request.state.request_id = request_id
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-ID"] = request_id

    access_logger.info(
        "http_request",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
            "request_id": request_id,
            "user_id": getattr(request.state, "user_id", None),
        },
    )
    return response


@app.get("/healthz", tags=["health"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}


api_v1 = APIRouter(prefix="/api/v1")


@api_v1.get("/healthz", tags=["health"])
def api_healthz() -> dict[str, str]:
    return {"status": "ok"}


api_v1.include_router(auth.router)
api_v1.include_router(projects.router)
api_v1.include_router(uploads.router)

app.include_router(api_v1)
