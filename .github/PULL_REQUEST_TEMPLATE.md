## What does this change?

Describe the change and which `ProblemN_.../` (or `shared/`, or root infra) it touches.

## Type of change

- [ ] Bug fix (non-breaking)
- [ ] New notebook / problem
- [ ] Infra / CI / tooling (no change to computed output)
- [ ] Documentation only
- [ ] Model / methodology change (see below)

## Verification checklist

Per `CONTRIBUTING.md` — check every box that applies before requesting review:

- [ ] `make check` passes (black, isort, flake8, mypy, all test suites, notebook syntax, generated-file checks)
- [ ] If `shared/riskiq_gateway.py` changed: `python scripts/sync_gateway.py` was run
- [ ] If a model or policy file changed: reviewed, then re-fingerprinted with `python scripts/fingerprint_artifacts.py`
- [ ] If saved results changed: `python scripts/build_site.py` was run (README block and website)
- [ ] If this changes a notebook's computed output: re-ran it end to end and confirmed every
      downstream number/report/artifact is still consistent (no stale cached figures)
- [ ] No absolute/local file paths introduced into any notebook or public-facing file
- [ ] No fabricated numbers — every new figure is either computed live or an explicit, labeled
      `ASSUMPTION`

## If this is a model/methodology change

- [ ] The relevant `MODEL_CARD.md` is updated with the real, re-measured numbers
- [ ] Statistical validation was re-run (chi-square/PSI/bootstrap CI/calibration, as applicable)
      and the real result is included in this PR's description
