# 0004 - MLflow alias follows the recorded production verdict

- Status: accepted · Date: 2026-12-29

## Decision
`mlops/register_model.py` registers the three committed real models (Problems 5, 6, 9) with their saved holdout
metrics and fingerprint, and sets alias `champion` only when Problem 14's aggregation records the problem as
recommended for production, otherwise `conditional`. It refuses to register a file whose fingerprint does not match.

## Consequences
The registry cannot promote a model that the governance record has not recommended.
