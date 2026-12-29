# 0005 - One Uvicorn worker per container

- Status: accepted · Date: 2026-12-29

## Decision
Every image runs `uvicorn --workers 1`; Kubernetes scales replicas (HPA 2-6). Prometheus counters stay exact per pod,
the in-memory rate limiter and Problem 11's in-memory alert feed have one owner per pod, and OMP/MKL threads are 1.

## Consequences
Per-pod rate limits multiply with replicas (the ingress adds a global 100 requests/s). Problem 11's feed is per pod;
a database is the target state (ARCHITECTURE.md section 6).
