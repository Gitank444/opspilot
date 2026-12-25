# OpsPilot – build plan

Status key: `[ ]` not started, `[~]` in progress, `[x]` done **and checked**.
If work is interrupted, resume at the first item that is not `[x]`.

## Milestones
- [x] M0 Environment, packaging, config
- [x] M1 Incident simulator: 5 services, 12 seeded scenarios, red herrings, isolated ground truth
- [x] M2 Runbooks + hybrid retrieval (BM25 + local embeddings)
- [x] M3 Tools, provider interface (Ollama, Anthropic, replay), agent loop, citation verifier
- [x] M4 SQLite store, approval gate, simulated remediation, audit log
- [x] M5 FastAPI + SSE
- [x] M6 Evaluation command + single-prompt baseline
- [x] M7 Streamlit dashboard
- [x] M8 Tests, ruff, mypy, GitHub Actions
- [x] M9 README, INTERVIEW_GUIDE
- [x] M10 End-to-end check: break -> investigate -> report -> approve -> recovery
- [x] M11 Dashboard redesign (animated service map, bundled fonts) and README rewrite
- [x] M12 Dark, compact restyle of all pages

## Key decisions
| Decision | Why |
|---|---|
| Truth lives in `opspilot/vault/`, imported only by the evaluator and the remediation engine | One import boundary that a test can enforce |
| Agent receives an `IncidentView`, which has no scenario key or fault information | Nothing to leak, even through a tool bug |
| Metrics and logs are generated from a seed, never stored | Reproducible, small database |
| Investigation events are persisted, SSE only tails them | A dashboard rerun or reconnect never restarts anything |
| Approval is a compare-and-swap in SQLite | A double click cannot apply a fix twice |
| Replay runs through the same loop and tools as a live model | The demo exercises real code, but is labelled and excluded from accuracy |
