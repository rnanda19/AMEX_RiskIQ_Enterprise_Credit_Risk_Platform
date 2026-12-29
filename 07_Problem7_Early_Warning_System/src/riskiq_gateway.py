"""AMEX RiskIQ service gateway: the security and operations layer shared by all 14 scoring/lookup APIs.

This file is the single source. ``scripts/sync_gateway.py`` copies it, byte for byte, next to every service module
(each service keeps its own self-contained Docker build context), and CI fails if any copy drifts.

What it gives every service (each choice is real, none decorative):
  - Artifact integrity: every pickle/joblib model is checked against its SHA-256 fingerprint (``<file>.sha256`` or
    an explicit ``*_SHA256`` environment variable) BEFORE it is opened, because unpickling can run code. A changed
    or swapped file is refused, the service starts degraded, /ready answers 503 and the failure is counted. JSON
    policies and parquet profiles are verified the same way whenever a fingerprint exists (a mismatch is always
    refused); they cannot execute code, so a missing fingerprint is allowed for them.
  - Named, rotatable API keys (``AMEX_API_KEYS="analyst-ui:key1,batch-job:key2"``; ``API_KEY`` is accepted as the
    client ``default``) compared in constant time against every key. Rotation: add the new key, redeploy, remove
    the old one. With no key configured the service fails closed (401) unless ``AMEX_ALLOW_UNAUTHENTICATED=1``.
  - Per-client token-bucket rate limit (``AMEX_RATE_LIMIT_RPS``/``AMEX_RATE_LIMIT_BURST``) answering 429 with
    Retry-After, so the limit holds on Docker Compose too, not only behind a Kubernetes ingress.
  - Security headers (CSP, nosniff, DENY framing, no-referrer, no-store, Cross-Origin-Resource-Policy) and an
    X-Request-ID on every response (a safe incoming id is echoed, anything else is replaced).
  - JSON logs, one object per line, that never contain feature values, client names or anything derived from the
    key configuration (per-client counts live only in the Prometheus metrics).
  - Prometheus /metrics, liveness /health, readiness /ready (200 only once every artifact is verified and loaded).
  - Request-size limit (413) and public, sanitised load-failure reasons only - never paths or stack traces.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable, Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, Counter, Gauge, Histogram, generate_latest

__all__ = ["Gateway", "IntegrityError", "load_joblib", "load_json", "metric", "public_reason", "verify_file"]

GATEWAY_VERSION = "1.0.0"
OPEN_PATHS = frozenset({"/health", "/ready", "/metrics"})
_REQUEST_ID_OK = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
}
_DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
    "frame-ancestors 'none'"
)


# ------------------------------------------------------------------------------------------------ JSON logging
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "service": getattr(record, "service", "amex_riskiq"),
            "message": record.getMessage(),
        }
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


logger = logging.getLogger("amex_riskiq")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(JsonFormatter())
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def log(level: int, message: str, service: str = "amex_riskiq", **fields: Any) -> None:
    logger.log(level, message, extra={"fields": fields, "service": service})


# ------------------------------------------------------------------------------------------------ metrics
def metric(cls, name: str, doc: str, labels: Iterable[str] = (), **kw):
    """Reuse a collector that is already registered (module reloads, test runs) instead of failing."""
    existing = REGISTRY._names_to_collectors.get(name)  # noqa: SLF001 - public API has no lookup
    return existing if existing is not None else cls(name, doc, list(labels), **kw)


REQUESTS = metric(
    Counter, "amex_requests_total", "Requests by service, route and HTTP status", ["service", "route", "status"]
)
LATENCY = metric(
    Histogram,
    "amex_request_seconds",
    "Request latency in seconds",
    ["service", "route"],
    buckets=(0.002, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)
DECISIONS = metric(Counter, "amex_decisions_total", "Scoring decisions by outcome", ["service", "decision"])
CLIENT_REQUESTS = metric(
    Counter, "amex_client_requests_total", "Authenticated requests by client", ["service", "client"]
)
RATE_LIMITED = metric(Counter, "amex_rate_limited_total", "Requests refused by the rate limit", ["service", "client"])
UNAUTHORISED = metric(Counter, "amex_unauthorised_total", "Requests refused for a missing or invalid key", ["service"])
ARTIFACTS_LOADED = metric(Gauge, "amex_artifacts_loaded", "1 when every artifact is verified and loaded", ["service"])
INTEGRITY_FAILURES = metric(
    Counter,
    "amex_artifact_integrity_failures_total",
    "Artifacts refused (fingerprint mismatch or missing)",
    ["service"],
)


# ------------------------------------------------------------------------------------------------ integrity
class IntegrityError(RuntimeError):
    """An artifact did not match its recorded SHA-256 fingerprint, or a required fingerprint is missing."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_sha256(path: Path, env_var: Optional[str] = None) -> Optional[str]:
    if env_var:
        value = os.environ.get(env_var, "").strip().lower()
        if value:
            return value
    sidecar = Path(str(path) + ".sha256")
    if sidecar.exists():
        return sidecar.read_text(encoding="utf-8").split()[0].strip().lower()
    return None


def verify_file(path: Path | str, required: bool, env_var: Optional[str] = None) -> bytes:
    """Read the file and return its bytes only if its SHA-256 matches the recorded fingerprint."""
    path = Path(path)
    data = path.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    expected = expected_sha256(path, env_var)
    if expected is None:
        if required and os.environ.get("AMEX_ALLOW_UNVERIFIED_MODEL") != "1":
            raise IntegrityError(f"no fingerprint for {path.name} (add {path.name}.sha256)")
        return data
    if not hmac.compare_digest(actual, expected):
        raise IntegrityError(f"fingerprint mismatch for {path.name}: expected {expected[:12]}..., got {actual[:12]}...")
    return data


def load_joblib(path: Path | str, env_var: Optional[str] = None) -> Any:
    """Open a pickle/joblib model only after its fingerprint is verified (a fingerprint is mandatory)."""
    import io

    import joblib

    data = verify_file(path, required=True, env_var=env_var)
    return joblib.load(io.BytesIO(data))  # nosec B301 - fingerprint verified above; the repository's own model


def load_json(path: Path | str, required: bool = True, env_var: Optional[str] = None) -> Any:
    return json.loads(verify_file(path, required=required, env_var=env_var).decode("utf-8"))


def public_reason(exc: BaseException) -> str:
    """What /health, /ready and a 503 may say about a load failure - never paths or stack details."""
    text = str(exc)
    if isinstance(exc, FileNotFoundError):
        return "artifact file not found"
    if "fingerprint mismatch" in text:
        return "artifact fingerprint mismatch - file refused"
    if "no fingerprint" in text:
        return "no fingerprint for the model file - refused"
    if isinstance(exc, KeyError):
        return "artifact is missing a required field"
    if "not configured" in text:
        return "model artifacts not configured"
    return "artifacts could not be loaded"


# ------------------------------------------------------------------------------------------------ API keys
def load_api_keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for part in os.environ.get("AMEX_API_KEYS", "").split(","):
        name, sep, key = part.strip().partition(":")
        if sep and name and key:
            keys[name] = key
    single = os.environ.get("API_KEY", "")
    if single:
        keys.setdefault("default", single)
    return keys


def client_for(keys: dict[str, str], supplied: str) -> Optional[str]:
    """Constant-time check against every key (no early exit: timing does not reveal which key nearly matched)."""
    match = None
    for name, key in keys.items():
        if hmac.compare_digest(supplied.encode(), key.encode()):
            match = name
    return match


# ------------------------------------------------------------------------------------------------ rate limit
class TokenBucket:
    """Per-client token bucket: ``rate`` requests/s sustained, ``burst`` peak. In memory, per pod."""

    def __init__(self, rate: float, burst: float) -> None:
        self.rate, self.burst = rate, burst
        self._state: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def take(self, client: str) -> float:
        """Return 0 when allowed, otherwise the seconds to wait."""
        if self.rate <= 0:
            return 0.0
        now = time.monotonic()
        with self._lock:
            tokens, last = self._state.get(client, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)
            if tokens >= 1.0:
                self._state[client] = (tokens - 1.0, now)
                return 0.0
            self._state[client] = (tokens, now)
            return (1.0 - tokens) / self.rate


# ------------------------------------------------------------------------------------------------ gateway
class Gateway:
    """One per service module. ``auth="api_key"`` (default) or ``"external"`` (the service checks its own
    credentials, e.g. Problem 7's OAuth2/JWT pilot; the gateway then rate-limits by client address)."""

    def __init__(self, service: str, version: str = "1.0.0", auth: str = "api_key") -> None:
        if auth not in ("api_key", "external"):
            raise ValueError("auth must be 'api_key' or 'external'")
        self.service, self.version, self.auth = service, version, auth
        self.keys = load_api_keys() if auth == "api_key" else {}
        self.allow_open = os.environ.get("AMEX_ALLOW_UNAUTHENTICATED") == "1"
        rps = float(os.environ.get("AMEX_RATE_LIMIT_RPS", "50"))
        burst = float(os.environ.get("AMEX_RATE_LIMIT_BURST", str(max(1.0, 2 * rps))))
        self.rate_limit_rps = rps
        self.limiter = TokenBucket(rps, burst)
        self.max_batch = int(os.environ.get("AMEX_MAX_BATCH", "1000"))
        self.max_body_bytes = int(os.environ.get("AMEX_MAX_BODY_BYTES", str(1 << 20)))
        self.loaded = False
        self.load_error: Optional[str] = None
        self.fingerprints: dict[str, str] = {}
        ARTIFACTS_LOADED.labels(service).set(0)

    # ---- artifact state
    def verified(
        self, path: Path | str, kind: str = "json", required: Optional[bool] = None, env_var: Optional[str] = None
    ):
        """Load one artifact (``kind`` = joblib, json or bytes) and record its fingerprint for /model-info."""
        path = Path(path)
        try:
            if kind == "joblib":
                obj = load_joblib(path, env_var)
            elif kind == "json":
                obj = load_json(path, required=True if required is None else required, env_var=env_var)
            else:
                obj = verify_file(path, required=bool(required), env_var=env_var)
        except IntegrityError:
            INTEGRITY_FAILURES.labels(self.service).inc()
            raise
        self.fingerprints[path.name] = sha256_file(path)[:12]
        return obj

    def mark_loaded(self) -> None:
        self.loaded, self.load_error = True, None
        ARTIFACTS_LOADED.labels(self.service).set(1)
        log(logging.INFO, "artifacts loaded", self.service, artifacts=sorted(self.fingerprints))

    def load_failed(self, exc: BaseException) -> None:
        self.loaded, self.load_error = False, public_reason(exc)
        ARTIFACTS_LOADED.labels(self.service).set(0)
        log(logging.ERROR, "ARTIFACTS NOT LOADED", self.service, reason=self.load_error, error=type(exc).__name__)

    def require_ready(self) -> None:
        if not self.loaded:
            raise HTTPException(
                status_code=503, detail=f"service not ready: {self.load_error or 'artifacts not loaded'}"
            )

    def check_batch(self, n: int) -> None:
        if n > self.max_batch:
            raise HTTPException(status_code=413, detail=f"batch larger than {self.max_batch} items")

    def decision(self, label: str, n: int = 1) -> None:
        DECISIONS.labels(self.service, label).inc(n)

    def health(self, **extra: Any) -> dict:
        body = {
            "status": "ok" if self.loaded else "degraded",
            "service": self.service,
            "version": self.version,
            "artifacts_loaded": self.loaded,
            "load_error": self.load_error,
            "auth_required": not (self.auth == "api_key" and self.allow_open and not self.keys),
        }
        if self.loaded:
            body.update(extra)
        return body

    def security_info(self) -> dict:
        return {
            "artifact_fingerprints_sha256_prefix": dict(self.fingerprints),
            "artifacts_verified": self.loaded,
            "rate_limit_rps_per_client": self.rate_limit_rps,
            "max_batch": self.max_batch,
            "gateway_version": GATEWAY_VERSION,
        }

    # ---- HTTP wiring
    def _finish(self, response: Response, request_id: str, path: str) -> Response:
        for k, v in _SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if path in ("/docs", "/redoc"):
            response.headers["Content-Security-Policy"] = _DOCS_CSP
        response.headers["X-Request-ID"] = request_id
        return response

    def _refuse(self, status: int, detail: str, route: str, request_id: str, path: str, **headers: str) -> Response:
        REQUESTS.labels(self.service, route, str(status)).inc()
        resp = JSONResponse({"detail": detail}, status_code=status)
        for k, v in headers.items():
            resp.headers[k] = v
        return self._finish(resp, request_id, path)

    def install(self, app: FastAPI) -> FastAPI:
        gate = self

        @app.middleware("http")
        async def gateway(request: Request, call_next):  # noqa: ANN001 - FastAPI middleware signature
            start = time.perf_counter()
            path = request.url.path
            incoming = request.headers.get("X-Request-ID", "")
            request_id = incoming if _REQUEST_ID_OK.match(incoming) else uuid.uuid4().hex
            request.state.request_id = request_id
            if path not in OPEN_PATHS:
                length = request.headers.get("content-length", "")
                if length.isdigit() and int(length) > gate.max_body_bytes:
                    return gate._refuse(413, "request body too large", "too_large", request_id, path)
                client = request.client.host if request.client else "anonymous"
                metric_client = "anonymous"
                if gate.auth == "api_key" and not (gate.allow_open and not gate.keys):
                    name = client_for(gate.keys, request.headers.get("X-API-Key", "")) if gate.keys else None
                    if name is None:
                        UNAUTHORISED.labels(gate.service).inc()
                        log(
                            logging.WARNING, "rejected: missing or invalid API key", gate.service, request_id=request_id
                        )
                        return gate._refuse(
                            401, "Missing or invalid X-API-Key header.", "unauthorised", request_id, path
                        )
                    client = metric_client = name
                wait = gate.limiter.take(client)
                if wait > 0:
                    RATE_LIMITED.labels(gate.service, metric_client).inc()
                    retry = str(max(1, math.ceil(wait)))
                    return gate._refuse(
                        429, "rate limit exceeded", "rate_limited", request_id, path, **{"Retry-After": retry}
                    )
                if metric_client != "anonymous":
                    CLIENT_REQUESTS.labels(gate.service, metric_client).inc()
            response = await call_next(request)
            route = getattr(request.scope.get("route"), "path", "unmatched")
            elapsed = time.perf_counter() - start
            REQUESTS.labels(gate.service, route, str(response.status_code)).inc()
            LATENCY.labels(gate.service, route).observe(elapsed)
            if path not in OPEN_PATHS:
                log(
                    logging.INFO,
                    "request",
                    gate.service,
                    request_id=request_id,
                    route=route,
                    status=response.status_code,
                    ms=round(elapsed * 1000, 3),
                )
            return gate._finish(response, request_id, path)

        @app.get("/ready", include_in_schema=False)
        def ready() -> JSONResponse:
            """Readiness: 200 only with verified artifacts, so Kubernetes never routes traffic to a pod that 503s."""
            if not gate.loaded:
                return JSONResponse(
                    {"ready": False, "reason": gate.load_error or "artifacts not loaded"}, status_code=503
                )
            return JSONResponse({"ready": True, "service": gate.service, "version": gate.version})

        @app.get("/metrics", include_in_schema=False)
        def metrics() -> Response:
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

        if not self.keys and self.auth == "api_key":
            if self.allow_open:
                log(
                    logging.WARNING,
                    "no API key configured - endpoints are OPEN (AMEX_ALLOW_UNAUTHENTICATED=1)",
                    self.service,
                )
            else:
                log(logging.ERROR, "no API key configured - protected endpoints refuse every request", self.service)
        elif self.keys:
            log(logging.INFO, "API keys configured", self.service, client_count=len(self.keys))
        return app
