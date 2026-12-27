# Voice2Action — Execution Evidence, Receipts & Multilingual Explanations (Phase 7)

## Evidence Classification (`app/services/evidence_service.py`)

- `application_observed`: Step timings, skipped branches, and internal tool outcomes recorded by the engine.
- `provider_confirmed`: External API responses accepted by GitHub, Sarvam, or Telegram (note: Telegram acceptance proves API acceptance, not recipient read status).
- `derived_condition_result`: Deterministic boolean condition outcomes.
- `indeterminate`: Timed-out or interrupted external writes requiring human review.

## Downloadable Receipts & Checksum

- `GET /api/v1/runs/{run_id}/evidence`
- `GET /api/v1/runs/{run_id}/receipt?format=json|markdown`
- JSON receipts include a SHA-256 checksum over canonical JSON of `report` (excluding `checksum` itself). This checksum detects accidental corruption of exported JSON, not malicious database tampering.

## Multilingual Explanations (`app/services/explanation_service.py`)

- `POST /api/v1/runs/{run_id}/explain` and `POST /api/v1/workflows/{workflow_id}/explain-diff` generate Hindi (`hi-IN`), English (`en-IN`), or Hinglish explanations on demand via Sarvam LLM with deterministic fallback when unconfigured, paired with `POST /api/v1/ai/synthesize` (Bulbul TTS) in the UI.
