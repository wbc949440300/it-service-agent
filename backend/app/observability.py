"""请求 ID、结构化访问日志、Prometheus 指标和 API 限流。"""

import json
import logging
import os
import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from limits import parse
from limits.storage import storage_from_string
from limits.strategies import FixedWindowRateLimiter
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware

from app.errors import error_body


logger = logging.getLogger("app.access")
REQUESTS = Counter(
    "it_agent_http_requests_total",
    "HTTP 请求总数",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "it_agent_http_request_duration_seconds",
    "HTTP 请求耗时",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
RATE_LIMITED = Counter(
    "it_agent_rate_limited_total",
    "被限流的请求总数",
    ["route"],
)

# 业务页面使用严格 CSP，禁止内联脚本和外部资源。
STRICT_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'self'; form-action 'self'"
)
# Swagger/ReDoc 页面依赖内联初始化脚本，只对这两个路径单独放行。
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in ("request_id", "method", "path", "status", "duration_ms"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())


def normalized_route(path: str) -> str:
    """去除动态 ID，避免 Prometheus 标签基数无限增长。"""

    patterns = (
        (r"^/api/tickets/[^/]+$", "/api/tickets/{ticket_id}"),
        (r"^/api/agent/runs/[^/]+$", "/api/agent/runs/{thread_id}"),
        (
            r"^/api/agent/approvals/[^/]+/resume$",
            "/api/agent/approvals/{thread_id}/resume",
        ),
    )
    for pattern, name in patterns:
        if re.match(pattern, path):
            return name
    return path


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        supplied_id = request.headers.get("X-Request-ID", "")
        request_id = supplied_id if re.fullmatch(r"[A-Za-z0-9-]{8,64}", supplied_id) else str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - started
        route = normalized_route(request.url.path)
        REQUESTS.labels(request.method, route, str(response.status_code)).inc()
        LATENCY.labels(request.method, route).observe(duration)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        docs_paths = {"/docs", "/redoc"}
        csp = DOCS_CSP if request.url.path in docs_paths else STRICT_CSP
        response.headers["Content-Security-Policy"] = csp
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": route,
                "status": response.status_code,
                "duration_ms": round(duration * 1000, 2),
            },
        )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        storage_uri = os.getenv("RATE_LIMIT_STORAGE_URI", "memory://")
        self.limiter = FixedWindowRateLimiter(storage_from_string(storage_uri))
        self.default_limit = parse(os.getenv("RATE_LIMIT_DEFAULT", "120/minute"))
        self.auth_limit = parse(os.getenv("RATE_LIMIT_AUTH", "10/minute"))
        self.agent_limit = parse(os.getenv("RATE_LIMIT_AGENT", "5/minute"))

    def _limit_for(self, path: str):
        if path in {"/api/auth/login", "/api/auth/register"}:
            return self.auth_limit
        if path == "/api/agent/tickets":
            return self.agent_limit
        return self.default_limit

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if os.getenv("RATE_LIMIT_ENABLED", "true").lower() != "true" or path in {
            "/health",
            "/metrics",
        } or path.startswith("/app"):
            return await call_next(request)

        route = normalized_route(path)
        client_ip = request.client.host if request.client else "unknown"
        item = self._limit_for(path)
        if not self.limiter.hit(item, client_ip, route):
            window = self.limiter.get_window_stats(item, client_ip, route)
            retry_after = max(1, int(window.reset_time - time.time()))
            RATE_LIMITED.labels(route).inc()
            return JSONResponse(
                status_code=429,
                content=error_body("rate_limit_exceeded", "请求过于频繁，请稍后重试"),
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)


def register_observability(app: FastAPI) -> None:
    configure_logging()
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(ObservabilityMiddleware)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
