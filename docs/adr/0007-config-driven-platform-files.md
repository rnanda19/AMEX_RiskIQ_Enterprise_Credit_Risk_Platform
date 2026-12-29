# 0007 - Generate platform files from one service registry

- Status: accepted · Date: 2026-12-29

## Decision
`scripts/platform_services.py` lists the 14 services (paths, ports, artifacts, mounts, smoke request).
`scripts/gen_platform.py` writes the 14 Dockerfiles, docker-compose.yml, the Kubernetes base and overlays, the
Prometheus targets, the k6 payloads and the CI/release matrix; `--check` in CI catches hand edits.

## Consequences
Adding a service is one registry entry plus its code; the 14 copies cannot drift apart.
