"""HTTP boundary controls for a localhost API, as one pure-ASGI middleware.

Why a local-only API still needs these: a web page open in the analyst's browser can send
requests to http://127.0.0.1:8000. Binding to loopback does not stop that.

- Host allowlist ......... defeats DNS rebinding (a hostile domain re-pointed at 127.0.0.1).
- Origin / Fetch-Metadata . defeats cross-site form posts (multipart uploads need no CORS preflight).
- Bearer token (optional) . required whenever the API is bound to a non-loopback address.
- Rate limits ............ a runaway script cannot queue hours of CPU inference.
- Body size cap .......... rejected from Content-Length before the body is read.
- Response headers ....... no sniffing, no framing, no caching of case data, no referrer.
- Access log ............. method, path, status, duration, request id. Never query strings or bodies.

Pure ASGI (not BaseHTTPMiddleware) so server-sent-event streams pass through unbuffered.
"""
from __future__ import annotations

import hmac
import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

log = logging.getLogger("denial_copilot.http")

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")
PUBLIC_PATHS = {"/api/health"}  # liveness only; no case data


class SlidingWindowLimiter:
    """In-memory sliding window per key. Adequate for one process; a shared deployment would use the gateway or Redis."""

    def __init__(self, window_seconds: float = 60.0):
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, int(self.window - (now - q[0])) + 1)
            q.append(now)
            return True, 0


def _host_only(value: str) -> str:
    v = value.strip().lower()
    if v.startswith("["):  # [::1]:8000
        return v.split("]")[0] + "]"
    return v.rsplit(":", 1)[0] if ":" in v else v


class ApiGuardMiddleware:
    def __init__(self, app: Any, *, allowed_hosts: list[str], allowed_origins: list[str], api_token: str = "",
                 chat_per_minute: int = 20, write_per_minute: int = 120, max_body_bytes: int = 64 * 1024 * 1024):
        self.app = app
        self.allowed_hosts = {h.lower() for h in allowed_hosts} | {"[::1]"}
        self.allowed_origins = {o.rstrip("/").lower() for o in allowed_origins}
        self.api_token = api_token or ""
        self.chat_per_minute = chat_per_minute
        self.write_per_minute = write_per_minute
        self.max_body_bytes = max_body_bytes
        self.limiter = SlidingWindowLimiter()

    def _reject(self, scope: dict[str, Any], headers: dict[str, str]) -> tuple[int, str, dict[str, str]] | None:
        method, path = scope["method"], scope["path"]
        host = headers.get("host", "")
        if _host_only(host) not in self.allowed_hosts:
            return 400, "Host not allowed.", {}
        if method in UNSAFE_METHODS:
            origin = headers.get("origin", "").rstrip("/").lower()
            # Browsers always send Origin on cross-origin writes. Non-browser clients (CLI, tests) send none.
            if origin and origin not in self.allowed_origins and origin not in {f"http://{host.lower()}", f"https://{host.lower()}"}:
                return 403, "Cross-origin request refused.", {}
            if headers.get("sec-fetch-site", "").lower() == "cross-site":
                return 403, "Cross-site request refused.", {}
            try:
                if int(headers.get("content-length") or 0) > self.max_body_bytes:
                    return 413, "Request body too large.", {}
            except ValueError:
                return 400, "Invalid Content-Length.", {}
        if self.api_token and path.startswith("/api/") and path not in PUBLIC_PATHS and method != "OPTIONS":
            supplied = headers.get("authorization", "")
            scheme, _, token = supplied.partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip().encode(), self.api_token.encode()):
                return 401, "Authentication required.", {"WWW-Authenticate": "Bearer"}
        if method in UNSAFE_METHODS and path.startswith("/api/"):
            client = (scope.get("client") or ("unknown", 0))[0]
            bucket, limit = ("chat", self.chat_per_minute) if path.startswith("/api/chat") else ("write", self.write_per_minute)
            ok, retry = self.limiter.allow(f"{client}:{bucket}", limit)
            if not ok:
                return 429, "Too many requests. Slow down and retry.", {"Retry-After": str(retry)}
        return None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        path, method = scope["path"], scope["method"]
        request_id = uuid.uuid4().hex[:16]
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.perf_counter()
        status = {"code": 0}

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                h = MutableHeaders(scope=message)
                h["X-Request-ID"] = request_id
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
                h["Cross-Origin-Resource-Policy"] = "same-origin"
                h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                if not path.startswith(DOC_PATHS):
                    h["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
                    h["Cache-Control"] = "no-store"
            await send(message)

        try:
            rejection = self._reject(scope, headers)
            if rejection is not None:
                code, detail, extra = rejection
                await JSONResponse({"detail": detail}, status_code=code, headers=extra)(scope, receive, send_with_headers)
                return
            await self.app(scope, receive, send_with_headers)
        finally:
            # Path only: query strings can carry search terms such as claim references.
            log.info("request id=%s %s %s -> %s in %dms", request_id, method, path, status["code"] or "aborted",
                     int((time.perf_counter() - started) * 1000))
