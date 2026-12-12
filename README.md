# PrivGate: Privacy-First AI Gateway
Gateway between users/apps and external LLMs that reduces direct *and indirect* re-identification risk while keeping answers useful.

## Quick start
```bash
cp .env.example .env        # set PRIVGATE_VAULT_KEY (see file)
docker compose up --build   # http://localhost:8000  (demo UI at /, API docs at /docs)
# or: pip install -r requirements.txt && uvicorn app.main:app --reload
pytest -q
```
Use any OpenAI-style client: change only the base URL to `http://localhost:8000/v1`.

## Dashboard
Open `/` for the live dashboard: a three-sheet view (what you wrote, what the model receives, your restored answer), per-request exposure index, change ledger, benchmark evidence (`/static/benchmark.json`, produced by `bench/run_benchmark.py`), the hash-chained audit log (`/v1/audit`) with chain verification, and the architecture and threat model.

## API
`POST /v1/chat/completions` (OpenAI-style, optional `date_mode`: `month` or `shift`), `POST /v1/redact`, `GET /v1/audit`, `GET /api/config`, `GET /health`. Interactive docs at `/docs`.

## Status
Done: gateway, detection (Presidio + custom recognisers), generalisation, date shift or month-level dates, encrypted vault, restore, response scan, provider allowlist, hash-chained audit log, dashboard, benchmark, tests.
TODO: architecture document, demo video, deployment link.

## AI & open-source disclosure
| Item | Use |
|---|---|
| Microsoft Presidio, spaCy | direct PII detection |
| FastAPI, cryptography, SQLite | gateway, vault |
| Gemini API | LLM provider |
| Claude (Anthropic) | AI assistant used for code scaffolding and review; team reviewed and understands all code |

## Benchmark (reproducible)
```bash
python bench/gen_data.py            # 300 synthetic records, seeded
python bench/run_benchmark.py       # writes bench/results.md and results.json
GEMINI_API_KEY=... python bench/utility_llm.py 30 month   # Gemini-as-judge utility (optional)
```
Arms: no redaction, stock Presidio, PrivGate (date shift), PrivGate (month-level dates, `DATE_MODE=month`).
Metrics: direct-ID recall, unique-match rate (share of records whose role+site+date tuple, as released, is unique in the dataset), k<=3 rate, detail kept (a proxy with published weights, see `bench/run_benchmark.py`), restore round-trip, latency.
See `bench/results.md` for the latest numbers. Caveats: synthetic data; role and site vocabularies overlap with PrivGate's lookup tables, so indirect-ID results are optimistic; detail-kept is a proxy, not a measured answer quality.

## Rights
Copyright (c) 2026 Team Tech Dynamo. All rights reserved.
This repository is shared for evaluation in the ActTrident AI Hackathon 2026.
Open-source components used (FastAPI, Presidio, spaCy and others) remain under their own licenses.