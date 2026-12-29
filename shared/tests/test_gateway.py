"""Unit tests of shared/riskiq_gateway.py (the single source every service's vendored copy must equal)."""

import hashlib
import json

import pytest

from shared import riskiq_gateway as gw


def test_token_bucket_allows_burst_then_waits():
    b = gw.TokenBucket(rate=1.0, burst=2.0)
    assert b.take("a") == 0.0 and b.take("a") == 0.0
    wait = b.take("a")
    assert 0.0 < wait <= 1.0
    assert b.take("b") == 0.0  # per client
    assert gw.TokenBucket(rate=0, burst=1).take("a") == 0.0  # 0 turns the limit off


def test_named_keys_parse_and_constant_time_match(monkeypatch):
    monkeypatch.setenv("AMEX_API_KEYS", "ui:k1, batch:k2,broken,:nokey")
    monkeypatch.setenv("API_KEY", "k0")
    keys = gw.load_api_keys()
    assert keys == {"ui": "k1", "batch": "k2", "default": "k0"}
    assert gw.client_for(keys, "k2") == "batch" and gw.client_for(keys, "nope") is None


def test_verify_file_refuses_mismatch_and_missing_required(tmp_path, monkeypatch):
    monkeypatch.delenv("AMEX_ALLOW_UNVERIFIED_MODEL", raising=False)
    f = tmp_path / "policy.json"
    f.write_text(json.dumps({"a": 1}))
    assert gw.load_json(f, required=False) == {"a": 1}
    with pytest.raises(gw.IntegrityError, match="no fingerprint"):
        gw.load_json(f, required=True)
    (tmp_path / "policy.json.sha256").write_text(hashlib.sha256(f.read_bytes()).hexdigest() + "  policy.json\n")
    assert gw.load_json(f) == {"a": 1}
    f.write_text(json.dumps({"a": 2}))
    with pytest.raises(gw.IntegrityError, match="fingerprint mismatch"):
        gw.load_json(f, required=False)


def test_env_fingerprint_overrides_sidecar(tmp_path, monkeypatch):
    f = tmp_path / "m.bin"
    f.write_bytes(b"abc")
    monkeypatch.setenv("X_SHA", hashlib.sha256(b"abc").hexdigest())
    assert gw.verify_file(f, required=True, env_var="X_SHA") == b"abc"


@pytest.mark.parametrize(
    "exc,reason",
    [
        (FileNotFoundError("/secret/path/model.joblib"), "artifact file not found"),
        (gw.IntegrityError("fingerprint mismatch for m: ..."), "artifact fingerprint mismatch - file refused"),
        (gw.IntegrityError("no fingerprint for m"), "no fingerprint for the model file - refused"),
        (KeyError("x"), "artifact is missing a required field"),
        (RuntimeError("model artifacts not configured: set X"), "model artifacts not configured"),
        (ValueError("/home/user/boom"), "artifacts could not be loaded"),
    ],
)
def test_public_reasons_never_leak_paths(exc, reason):
    assert gw.public_reason(exc) == reason and "/" not in reason


def test_gateway_rejects_unknown_auth_mode():
    with pytest.raises(ValueError):
        gw.Gateway("x", auth="magic")
