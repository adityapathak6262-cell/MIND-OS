import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from threading import Lock
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, Request

ALLOWED_ROLES = frozenset({"student", "teacher", "admin"})
LOGGER = logging.getLogger("mindos.security")


@dataclass(frozen=True)
class ApiKeyIdentity:
    name: str
    tenant_id: str
    role: str
    student_id: str | None = None
    key_digest: bytes = b""


@dataclass(frozen=True)
class AppSettings:
    mode: str
    api_keys: tuple[ApiKeyIdentity, ...]
    cors_origins: tuple[str, ...]
    max_request_bytes: int
    rate_limit_per_minute: int

    @property
    def demo_mode(self) -> bool:
        return self.mode == "demo"


def load_settings() -> AppSettings:
    mode = os.getenv("APP_MODE", "demo").strip().lower()
    if mode not in {"demo", "production"}:
        raise RuntimeError("APP_MODE must be 'demo' or 'production'.")

    try:
        raw_keys: Any = json.loads(os.getenv("API_KEYS_JSON", "[]"))
    except json.JSONDecodeError as error:
        raise RuntimeError("API_KEYS_JSON must be a valid JSON array.") from error
    if not isinstance(raw_keys, list):
        raise RuntimeError("API_KEYS_JSON must be a JSON array.")

    identities = []
    names = set()
    key_digests = set()
    for item in raw_keys:
        if not isinstance(item, dict):
            raise RuntimeError("Each API_KEYS_JSON entry must be an object.")
        key = item.get("key")
        name = item.get("name")
        tenant_id = item.get("tenant_id")
        role = item.get("role")
        student_id = item.get("student_id")
        normalized_name = name.strip() if isinstance(name, str) else ""
        if (
            not isinstance(key, str)
            or len(key) < 32
            or not normalized_name
            or normalized_name in names
            or not isinstance(tenant_id, str)
            or not tenant_id.strip()
            or not isinstance(role, str)
            or role not in ALLOWED_ROLES
        ):
            raise RuntimeError(
                "API key entries need a unique name, a key of at least 32 characters, "
                "a tenant_id, and a student/teacher/admin role."
            )
        if role == "student" and (not isinstance(student_id, str) or not student_id.strip()):
            raise RuntimeError("Student API keys must include their student_id.")
        if mode == "production" and tenant_id.strip() == "demo":
            raise RuntimeError("The demo tenant cannot be configured as a production API-key tenant.")
        key_digest = hashlib.sha256(key.encode("utf-8")).digest()
        if key_digest in key_digests:
            raise RuntimeError("Each API key must be unique.")
        identities.append(
            ApiKeyIdentity(
                name=normalized_name,
                tenant_id=tenant_id.strip(),
                role=role,
                student_id=student_id.strip() if isinstance(student_id, str) else None,
                key_digest=key_digest,
            )
        )
        names.add(normalized_name)
        key_digests.add(key_digest)

    if mode == "production" and not identities:
        raise RuntimeError("Production mode requires at least one API key in API_KEYS_JSON.")

    origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.getenv("CORS_ORIGINS", "").split(",")
        if origin.strip()
    )
    for origin in origins:
        parsed = urlparse(origin)
        if not parsed.scheme or not parsed.netloc or parsed.path not in ("", "/"):
            raise RuntimeError("CORS_ORIGINS entries must be origin URLs without a path.")
        if mode == "production" and parsed.scheme != "https":
            raise RuntimeError("Production CORS_ORIGINS must use HTTPS.")

    try:
        max_request_bytes = int(os.getenv("MAX_REQUEST_BYTES", "32768"))
        rate_limit = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    except ValueError as error:
        raise RuntimeError("Request and rate limits must be positive integers.") from error
    if max_request_bytes < 1024 or rate_limit < 1:
        raise RuntimeError("MAX_REQUEST_BYTES and RATE_LIMIT_PER_MINUTE must be positive and reasonable.")

    return AppSettings(mode, tuple(identities), origins, max_request_bytes, rate_limit)


def resolve_identity(request: Request) -> ApiKeyIdentity | None:
    settings: AppSettings = request.app.state.settings
    if settings.demo_mode:
        return ApiKeyIdentity("local-demo", "demo", "admin")
    supplied = request.headers.get("X-API-Key", "")
    supplied_digest = hashlib.sha256(supplied.encode("utf-8")).digest()
    for identity in settings.api_keys:
        if hmac.compare_digest(supplied_digest, identity.key_digest):
            return identity
    return None


def require_roles(*roles: str):
    allowed = frozenset(roles)

    async def dependency(request: Request) -> ApiKeyIdentity:
        identity = resolve_identity(request)
        if identity is None:
            raise HTTPException(401, "A valid API key is required.")
        if identity.role not in allowed:
            raise HTTPException(403, "This API key does not have the required role.")
        request.state.identity = identity
        return identity

    return dependency


class RequestSecurityMiddleware:
    def __init__(self, app, max_request_bytes: int, rate_limit: int):
        self.app = app
        self.max_request_bytes = max_request_bytes
        self.rate_limit = rate_limit
        self.requests = defaultdict(deque)
        self.lock = Lock()
        self.active_settings = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        app = scope.get("app")
        settings = getattr(getattr(app, "state", None), "settings", None)
        max_request_bytes = settings.max_request_bytes if settings else self.max_request_bytes
        rate_limit = settings.rate_limit_per_minute if settings else self.rate_limit
        if settings is not self.active_settings:
            with self.lock:
                if settings is not self.active_settings:
                    self.requests.clear()
                    self.active_settings = settings
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                oversized = int(content_length) > max_request_bytes
            except ValueError:
                oversized = True
            if oversized:
                await self._respond(send, 413, b'{"error":"Request body too large."}')
                return

        request_headers = {key.lower(): value for key, value in scope.get("headers", [])}
        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        key = (client_ip,)
        now = time.monotonic()
        rate_limited = False
        if scope["method"] != "OPTIONS":
            with self.lock:
                events = self.requests[key]
                while events and events[0] <= now - 60:
                    events.popleft()
                if len(events) >= rate_limit:
                    rate_limited = True
                else:
                    events.append(now)
                if len(self.requests) > 10000:
                    cutoff = now - 60
                    for old_key in tuple(self.requests):
                        if not self.requests[old_key] or self.requests[old_key][-1] <= cutoff:
                            self.requests.pop(old_key, None)
        if rate_limited:
            await self._respond(send, 429, b'{"error":"Rate limit exceeded."}')
            return

        origin = request_headers.get(b"origin", b"").decode("latin-1")
        if scope["method"] == "OPTIONS" and settings and origin in settings.cors_origins:
            await send(
                {
                    "type": "http.response.start",
                    "status": 204,
                    "headers": [
                        (b"access-control-allow-origin", origin.encode("latin-1")),
                        (b"access-control-allow-headers", b"Content-Type, X-API-Key"),
                        (b"access-control-allow-methods", b"GET, POST, DELETE, OPTIONS"),
                        (b"access-control-max-age", b"600"),
                        (b"vary", b"Origin"),
                        (b"content-length", b"0"),
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return

        chunks = []
        size = 0
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > max_request_bytes:
                await self._respond(send, 413, b'{"error":"Request body too large."}')
                return
            chunks.append(chunk)
            more_body = message.get("more_body", False)

        body = b"".join(chunks)
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        async def secure_send(message):
            if message["type"] == "http.response.start":
                response_headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() not in (
                        b"server",
                        b"x-content-type-options",
                        b"x-frame-options",
                        b"referrer-policy",
                        b"cache-control",
                    )
                ]
                response_headers.extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"strict-origin-when-cross-origin"),
                        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                        (
                            b"content-security-policy",
                            b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
                        ),
                    ]
                )
                if not scope.get("path", "").startswith("/assets/"):
                    response_headers.append((b"cache-control", b"no-store"))
                if settings and settings.mode == "production":
                    response_headers.append((b"strict-transport-security", b"max-age=31536000"))
                if settings and origin in settings.cors_origins:
                    response_headers.extend(
                        [
                            (b"access-control-allow-origin", origin.encode("latin-1")),
                            (b"vary", b"Origin"),
                            (b"access-control-allow-headers", b"Content-Type, X-API-Key"),
                            (b"access-control-allow-methods", b"GET, POST, DELETE, OPTIONS"),
                        ]
                    )
                message["headers"] = response_headers
                state = scope.get("state", {})
                identity = state.get("identity")
                if (
                    identity
                    and app
                    and (scope["method"] != "GET" or scope.get("path", "").startswith("/api/privacy/"))
                    and scope.get("path") != "/health"
                ):
                    try:
                        await asyncio.to_thread(
                            self._write_audit_event,
                            app,
                            identity,
                            scope["method"],
                            scope.get("path", ""),
                            message["status"],
                        )
                    except Exception:
                        LOGGER.exception("Failed to persist API audit event")
            await send(message)

        await self.app(scope, replay, secure_send)

    @staticmethod
    def _write_audit_event(app, identity, method: str, path: str, status: int):
        with app.state.pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    "SELECT set_config('app.tenant_id', %s, TRUE)",
                    (identity.tenant_id,),
                )
                conn.execute(
                    """
                    INSERT INTO audit_events (
                        tenant_id, actor, role, action, resource, status_code
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        identity.tenant_id,
                        identity.name,
                        identity.role,
                        method,
                        path,
                        status,
                    ),
                )

    @staticmethod
    async def _respond(send, status: int, body: bytes):
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"retry-after", b"60") if status == 429 else (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
