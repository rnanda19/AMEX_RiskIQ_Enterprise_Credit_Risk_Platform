"""Smoke test one running AMEX RiskIQ container (standard library only, so CI and operators can run it anywhere).

    python3 scripts/smoke_test.py --service p05 --url http://127.0.0.1:8002 --key <API key>
    python3 scripts/smoke_test.py --service p01 --url http://127.0.0.1:8000 --key <key> --expect-degraded

Checks: liveness, readiness, auth (401 without a key), a real request to the service's main endpoint, security
headers, request-id echo and the Prometheus metrics. --expect-degraded is for Problems 1-2 in CI, where the real
champion model is deliberately absent: the container must start, say why it is degraded and answer /ready 503.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from platform_services import BY_KEY  # noqa: E402
from service_payloads import request_for  # noqa: E402


def call(url, method="GET", body=None, headers=None, form=None):
    data, hdrs = None, dict(headers or {})
    if body is not None:
        data, hdrs["Content-Type"] = json.dumps(body).encode(), "application/json"
    if form is not None:
        data, hdrs["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # nosec B310 - operator-supplied http(s) URL
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read().decode()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--service", required=True, choices=sorted(BY_KEY))
    ap.add_argument("--url", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--expect-degraded", action="store_true")
    a = ap.parse_args()
    s, base = BY_KEY[a.service], a.url.rstrip("/")
    failures: list[str] = []

    def check(cond: bool, what: str) -> None:
        print(("PASS " if cond else "FAIL ") + what)
        if not cond:
            failures.append(what)

    st, hdr, txt = call(base + "/health", headers={"X-Request-ID": "smoke-1"})
    health = json.loads(txt) if st == 200 else {}
    check(st == 200, "/health answers 200")
    check(hdr.get("x-request-id") == "smoke-1", "X-Request-ID is echoed")
    for h, v in (("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY")):
        check(hdr.get(h.lower()) == v, f"security header {h}: {v}")
    check("cross-origin-resource-policy" in hdr, "security header Cross-Origin-Resource-Policy")
    method, path, body = request_for(s)
    st_ready, _, ready_txt = call(base + "/ready")
    if a.expect_degraded:
        check(health.get("status") == "degraded", f"/health reports degraded ({health.get('load_error')})")
        check(st_ready == 503, "/ready answers 503 while the real model is absent")
        check("/" not in str(health.get("load_error")), "load error is sanitised (no paths)")
    else:
        check(health.get("status") == "ok" and health.get("artifacts_loaded") is True, "artifacts verified and loaded")
        check(st_ready == 200, "/ready answers 200")
    check(call(base + path, method, body)[0] == 401, f"{method} {path} without credentials -> 401")
    if s["smoke"].get("auth") == "jwt":
        st, _, txt = call(
            base + "/token",
            "POST",
            form={"grant_type": "client_credentials", "client_id": "ews-service-client", "client_secret": a.key},
        )
        check(st == 200, "/token issues a bearer token")
        auth = {"Authorization": "Bearer " + (json.loads(txt).get("access_token", "") if st == 200 else "")}
    else:
        auth = {"X-API-Key": a.key}
    st, _, txt = call(base + path, method, body, auth)
    if a.expect_degraded:
        check(st in (422, 503), f"{method} {path} refuses to score without the model ({st})")
    else:
        check(st == 200, f"{method} {path} with credentials -> 200")
        print("   ", txt[:300])
    st, _, metrics = call(base + "/metrics")
    check(st == 200 and "amex_requests_total" in metrics, "/metrics exposes amex_requests_total")
    check(a.key not in metrics, "metrics never contain the API key")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
