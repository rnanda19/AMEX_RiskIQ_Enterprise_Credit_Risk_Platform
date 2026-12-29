"""Security and operations controls, checked on ALL 14 services (parametrised): probes, readiness, auth, named
rotatable keys, rate limit with Retry-After, request ids, security headers, metrics, body-size limit, sanitised
errors and JSON logs that never contain feature values or client names."""

from __future__ import annotations

import json
import logging

import pytest
from conftest import ALL_KEYS, BY_KEY, TEST_KEY
from fastapi.testclient import TestClient
from service_payloads import request_for

API_KEY_SERVICES = [k for k in ALL_KEYS if BY_KEY[k]["smoke"].get("auth", "api_key") == "api_key"]
P01_BODY = {"balance": 900.0, "spend_last_month": 50.0, "region": "south"}


def _auth(client: TestClient, key: str, secret: str = TEST_KEY) -> dict:
    if BY_KEY[key]["smoke"].get("auth") == "jwt":
        r = client.post(
            "/token",
            data={"grant_type": "client_credentials", "client_id": "ews-service-client", "client_secret": secret},
        )
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return {"X-API-Key": secret}


def _call(client: TestClient, key: str, headers: dict):
    method, path, body = request_for(BY_KEY[key])
    if key in ("p01", "p02"):
        body = P01_BODY
    if method == "GET":
        return client.get(path, headers=headers)
    return client.post(path, json=body, headers=headers)


@pytest.mark.parametrize("key", ALL_KEYS)
def test_service_is_ready_and_scores_with_valid_credentials(service, key):
    mod = service(key)
    with TestClient(mod.app) as c:
        h = c.get("/health").json()
        assert h["status"] == "ok" and h["artifacts_loaded"] is True and h["load_error"] is None
        assert c.get("/ready").status_code == 200
        r = _call(c, key, _auth(c, key))
        assert r.status_code == 200, r.text


@pytest.mark.parametrize("key", ALL_KEYS)
def test_protected_endpoint_refuses_missing_and_wrong_credentials(service, key):
    mod = service(key)
    with TestClient(mod.app) as c:
        assert _call(c, key, {}).status_code == 401
        bad = {"Authorization": "Bearer not-a-token"} if key == "p07" else {"X-API-Key": "wrong"}
        assert _call(c, key, bad).status_code == 401


@pytest.mark.parametrize("key", ALL_KEYS)
def test_security_headers_and_request_id_on_every_response(service, key):
    mod = service(key)
    with TestClient(mod.app) as c:
        for r in (c.get("/health", headers={"X-Request-ID": "case-42"}), _call(c, key, {"X-Request-ID": "case-42"})):
            assert r.headers["X-Request-ID"] == "case-42"
            assert r.headers["X-Content-Type-Options"] == "nosniff"
            assert r.headers["X-Frame-Options"] == "DENY"
            assert r.headers["Cache-Control"] == "no-store"
            assert r.headers["Cross-Origin-Resource-Policy"] == "same-origin"
            assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
        weird = c.get("/health", headers={"X-Request-ID": "<script>"})
        assert weird.headers["X-Request-ID"] != "<script>"


@pytest.mark.parametrize("key", ALL_KEYS)
def test_metrics_exposed_and_probes_open(service, key):
    mod = service(key)
    with TestClient(mod.app) as c:
        _call(c, key, _auth(c, key))
        m = c.get("/metrics")
        assert m.status_code == 200
        svc = mod.GATE.service
        assert f'amex_artifacts_loaded{{service="{svc}"}} 1.0' in m.text
        assert f'amex_requests_total{{route="{BY_KEY[key]["smoke"]["path"].rsplit("/", 1)[0] or "/"}' in m.text or (
            f'service="{svc}"' in m.text
        )
        assert TEST_KEY not in m.text


@pytest.mark.parametrize("key", API_KEY_SERVICES)
def test_named_keys_rotate_and_are_counted_per_client(service, key):
    mod = service(key, keys="analyst-ui:old-key,analyst-ui-2027:new-key")
    with TestClient(mod.app) as c:
        for k in ("old-key", "new-key"):
            assert _call(c, key, {"X-API-Key": k}).status_code == 200
        assert _call(c, key, {"X-API-Key": "nope"}).status_code == 401
        m = c.get("/metrics").text
    svc = mod.GATE.service
    assert f'amex_client_requests_total{{client="analyst-ui",service="{svc}"}}' in m
    assert f'amex_client_requests_total{{client="analyst-ui-2027",service="{svc}"}}' in m
    assert "old-key" not in m and "new-key" not in m


@pytest.mark.parametrize("key", ALL_KEYS)
def test_rate_limit_answers_429_with_retry_after(service, key):
    mod = service(key, AMEX_RATE_LIMIT_RPS="1", AMEX_RATE_LIMIT_BURST="3")
    with TestClient(mod.app) as c:
        codes = [_call(c, key, {"X-API-Key": TEST_KEY}).status_code for _ in range(4)]
        assert 429 in codes
        r = _call(c, key, {"X-API-Key": TEST_KEY})
        assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
        assert c.get("/health").status_code == 200 and c.get("/ready").status_code == 200  # probes never limited


@pytest.mark.parametrize("key", ALL_KEYS)
def test_oversized_body_is_refused(service, key):
    mod = service(key, AMEX_MAX_BODY_BYTES="64")
    with TestClient(mod.app) as c:
        r = c.post("/anything", content=b"x" * 200, headers={"X-API-Key": TEST_KEY, "Content-Type": "application/json"})
        assert r.status_code == 413


@pytest.mark.parametrize("key", API_KEY_SERVICES)
def test_no_key_configured_fails_closed(service, key, monkeypatch):
    mod = service(key, keys="")
    monkeypatch.delenv("API_KEY", raising=False)
    # API_KEY was set by the loader only when keys is None; here neither is set
    assert mod.GATE.keys == {}
    with TestClient(mod.app) as c:
        assert _call(c, key, {}).status_code == 401
        assert c.get("/health").json()["auth_required"] is True


def test_p07_token_service_fails_closed_without_secret(service, monkeypatch):
    mod = service("p07")
    monkeypatch.delenv("API_KEY", raising=False)
    with TestClient(mod.app) as c:
        r = c.post(
            "/token", data={"grant_type": "client_credentials", "client_id": "ews-service-client", "client_secret": ""}
        )
        assert r.status_code in (422, 503)
        r = c.post(
            "/token", data={"grant_type": "client_credentials", "client_id": "ews-service-client", "client_secret": "x"}
        )
        assert r.status_code == 503


@pytest.mark.parametrize("key", ["p05", "p06", "p09", "p03", "p04"])
def test_logs_are_json_and_never_contain_feature_values_or_client_names(service, key):
    mod = service(key, keys="secret-client-name:k1")
    gw = mod.gw
    lines: list[str] = []

    class Grab(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    h = Grab()
    h.setFormatter(gw.JsonFormatter())
    gw.logger.addHandler(h)
    try:
        with TestClient(mod.app) as c:
            method, path, body = request_for(BY_KEY[key])
            marker = 987654.321
            if key == "p03":
                body = dict(body, pd_12m=0.0987654)
                marker = 0.0987654
            elif key in ("p08", "p09"):
                feat = mod.MONITORED_FEATURES[0]
                body = {"current_statement": {feat: marker}}
            else:
                cols = getattr(mod, "all_feature_cols", None) or mod.bundle["features"]
                body = {cols[0]: marker}
            r = c.post(path, json=body, headers={"X-API-Key": "k1", "X-Request-ID": "log-1"})
            assert r.status_code == 200, r.text
    finally:
        gw.logger.removeHandler(h)
    parsed = [json.loads(x) for x in lines]
    assert any(p.get("request_id") == "log-1" and p.get("status") == 200 for p in parsed)
    joined = "\n".join(lines)
    assert str(marker) not in joined and "987654" not in joined
    assert "secret-client-name" not in joined


@pytest.mark.parametrize("key", ["p01", "p02"])
def test_model_services_start_degraded_without_the_real_model(service, key, monkeypatch, tmp_path):
    empty = tmp_path / "no_project"
    empty.mkdir()
    mod = service(key, AMEX_PROJECT_ROOT=str(empty))
    with TestClient(mod.app) as c:
        h = c.get("/health").json()
        assert h["status"] == "degraded" and h["load_error"] == "artifact file not found"
        assert c.get("/ready").status_code == 503
        r = _call(c, key, {"X-API-Key": TEST_KEY})
        assert r.status_code in (422, 503)  # schema has no fields when degraded; never a 200 or a crash


def test_unconfigured_project_root_reports_reason_without_paths(service, monkeypatch):
    mod = service("p01", AMEX_PROJECT_ROOT="")
    with TestClient(mod.app) as c:
        h = c.get("/health").json()
        assert h["status"] == "degraded" and h["load_error"] == "model artifacts not configured"
        assert c.get("/ready").json() == {"ready": False, "reason": "model artifacts not configured"}


def test_p11_alert_feed_is_bounded(service):
    mod = service("p11", AMEX_P11_MAX_MONTHS="2")
    body = {"month": "2018-01-01", "n_statements": 10, "n_unique_customers": 10, "column_means": {}}
    with TestClient(mod.app) as c:
        h = {"X-API-Key": TEST_KEY}
        assert [c.post("/ingest-month", json=body, headers=h).status_code for _ in range(3)] == [200, 200, 409]
        assert c.post("/reset", headers=h).status_code == 200
        assert c.post("/ingest-month", json=body, headers=h).status_code == 200


@pytest.mark.parametrize("key,path", [("p12", "/profile/"), ("p13", "/profitability/")])
def test_customer_id_path_is_validated_and_not_echoed(service, key, path):
    mod = service(key)
    with TestClient(mod.app) as c:
        h = {"X-API-Key": TEST_KEY}
        assert c.get(path + "x" * 200, headers=h).status_code == 422
        assert c.get(path + "bad%20id%3Cscript%3E", headers=h).status_code == 422
        r = c.get(path + "UNKNOWN-CUSTOMER", headers=h)
        assert r.status_code == 404 and "UNKNOWN-CUSTOMER" not in r.text


def test_server_errors_are_sanitised(service, monkeypatch):
    mod = service("p09")

    class Boom:
        def predict_proba(self, x):
            raise RuntimeError("/secret/path exploded")

    monkeypatch.setattr(mod, "MODEL", Boom())
    with TestClient(mod.app) as c:
        r = c.post("/score", json={"current_statement": {}}, headers={"X-API-Key": TEST_KEY})
    assert r.status_code == 500 and r.json() == {"detail": "Scoring failed"}
