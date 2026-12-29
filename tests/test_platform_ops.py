"""Generated files, website links, workflows and configuration are current and consistent."""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest
import yaml
from conftest import ROOT, SERVICES

SCRIPTS = ["gen_platform.py", "build_site.py", "sync_gateway.py", "fingerprint_artifacts.py", "build_architecture.py"]


@pytest.mark.parametrize("script", SCRIPTS)
def test_generated_files_are_current(script):
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / script), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_no_local_paths_or_usernames_left():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts/sanitize_paths.py"), "--check"], capture_output=True, text=True
    )
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("page", ["index.html", "reports/index.html", "architecture.html"])
def test_every_site_link_resolves_with_exact_case(page):
    html = (ROOT / page).read_text(encoding="utf-8")
    base = (ROOT / page).parent
    links = re.findall(r'(?:href|src)="([^"#]+)"', html)
    local = [u for u in links if not u.startswith(("http", "mailto:", "/"))]
    assert local
    for u in local:
        target = (base / u).resolve()
        if u.endswith("/"):
            target = target / "index.html"
        assert target.exists(), f"{page}: {u}"
        rel = target.relative_to(ROOT.resolve())
        assert str(rel) in {str(p.relative_to(ROOT.resolve())) for p in target.parent.iterdir()}, f"case mismatch {u}"


def test_readme_numbers_match_the_saved_rollup():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    data = json.loads(
        (ROOT / "14_Problem14_Executive_Decision_Support_Dashboard/src/executive_dashboard_data.json").read_text()
    )
    total = data["total_platform_net_value_usd"]
    assert f"${total:,.2f}" in readme and f"${total / 1e6:.2f}M" in readme and f"${total * 12 / 1e9:.2f}B" in readme
    assert (
        round(
            sum(r["financial_value_usd"] for r in data["rows"] if r["problem_number"] in data["included_problems"]), 2
        )
        == total
    )


def test_compose_kubernetes_and_prometheus_cover_all_services():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    k8s = list(yaml.safe_load_all((ROOT / "deploy/k8s/base/services.yaml").read_text()))
    prom = (ROOT / "deploy/observability/prometheus.yml").read_text()
    deployments = {d["metadata"]["name"]: d for d in k8s if d and d["kind"] == "Deployment"}
    for s in SERVICES:
        svc = compose["services"][f"{s['key']}-{s['name']}"]
        assert svc["read_only"] is True
        d = deployments[f"amex-{s['key']}-{s['name']}"]["spec"]["template"]["spec"]
        c = d["containers"][0]
        assert d["securityContext"]["runAsUser"] == 10001 and d["securityContext"]["runAsGroup"] == 10001
        assert c["securityContext"]["readOnlyRootFilesystem"] is True
        assert c["readinessProbe"]["httpGet"]["path"] == "/ready"
        assert f"{s['key']}-{s['name']}:{s['port']}" in prom
    for d in k8s:
        if d:
            assert d["metadata"].get("namespace") == "amex-riskiq", d["metadata"]["name"]
    for img in ("prom/prometheus", "grafana/grafana", "prom/alertmanager"):
        assert "@sha256:" in next(
            v["image"] for v in compose["services"].values() if v.get("image", "").startswith(img)
        )


def test_dockerfiles_are_pinned_non_root_single_worker():
    for p in ROOT.glob("*/src/docker/Dockerfile"):
        t = p.read_text()
        assert "FROM python:3.11-slim@sha256:" in t, p
        assert "USER 10001:10001" in t and '"--workers", "1"' in t and "HEALTHCHECK" in t and "/ready" in t, p


def test_workflows_pin_third_party_actions_by_sha():
    for wf in (ROOT / ".github/workflows").glob("*.yml"):
        for use in re.findall(r"uses:\s*([^\s#]+)", wf.read_text()):
            if use.startswith(("actions/", "github/", "./")):
                continue
            assert re.search(r"@[0-9a-f]{40}$", use), f"{wf.name}: {use} not pinned by commit"


def test_alertmanager_secret_is_never_committed():
    am = (ROOT / "deploy/observability/alertmanager/alertmanager.yml").read_text()
    assert "url_file:" in am and "hooks.slack.com" not in am
    assert "deploy/observability/alertmanager/secrets/" in (ROOT / ".gitignore").read_text()


def test_grafana_dashboard_is_valid():
    d = json.loads((ROOT / "deploy/observability/grafana/dashboards/amex-riskiq.json").read_text())
    assert d["panels"] and all(p["targets"] for p in d["panels"])
