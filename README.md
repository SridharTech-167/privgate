# PrivGate: a privacy-first AI gateway

**Live demo:** [LIVE_LINK_HERE](https://privgate-8unf.onrender.com/) &nbsp;|&nbsp; **Docs:** [architecture](docs/architecture.md), [threat model](docs/threat-model.md), [privacy metrics](docs/privacy-metrics.md)

Team Tech Dynamo (Sridhar V, Surya V, Thirumalaivasan N). ActTrident AI Hackathon 2026, Open Innovation track.

PrivGate sits between your apps and an LLM provider. It removes names and IDs, blurs the ordinary details that could still point to one person, sends only that version to the model, and puts the real values back into the answer.

## The problem

- Teams want to use external LLMs but cannot send confidential data.
- Tools that mask names and numbers still leak. "HR lead, Coimbatore plant, 12 March" can point to one person even with the name removed.
- Heavy masking ruins the answer, so people bypass the tool.


## Our approach

A request passes through five steps: **detect, generalise, pseudonymise, call the model, restore.**

| | Text |
|---|---|
| You type | Summarise the complaint from Priya, HR lead at the Coimbatore plant, filed 12 March. Contact: priya@acme.in, 98765 43210. |
| The model receives | Summarise the complaint from [PERSON_1], [ROLE_1:department lead] at the [SITE_1:manufacturing site], filed [DATE_1:March]. Contact: [EMAIL_1], [PHONE_1]. |
| You see | The answer, with the real values restored from an encrypted vault. |

What we think is different: we do not only mask direct identifiers. We **measure** how many records can still be told apart by a combination of ordinary details (role, site, date), before and after redaction, and compare that with a stock Presidio baseline. That measurement changed one of our design decisions (see below).

Not claimed: replacing enterprise gateways, or guaranteeing privacy.

## Architecture

```mermaid
flowchart LR
  A[User or app] --> B[Detect<br/>direct + indirect] --> C[Policy] --> D[Pseudonymise] --> E[Provider adapter] --> F[(LLM provider)]
  F --> G[Reply scan] --> H[Restore] --> I[Answer]
  D -.-> V[(Encrypted vault)]
  H -.-> V
  C -.-> L[(Audit chain)]
```

Python, FastAPI, Microsoft Presidio with spaCy, Fernet encryption, SQLite, Docker, Gemini API. Full detail in [docs/architecture.md](docs/architecture.md).

## What is implemented

**Built and tested (18 automated tests)**
- OpenAI-style gateway: `POST /v1/chat/completions`, plus `POST /v1/redact`.
- Direct-identifier detection with Presidio plus custom recognisers for Indian phone and landline numbers, Aadhaar, PAN, employee IDs, voter ID, passport, IFSC code, bank account and PIN code (the last three count only when a context word such as "account" or "PIN" is nearby), and a built-in name list.
- Indirect-detail handling: job roles and work sites are generalised; dates are either shifted by a hidden offset or reduced to the month.
- Encrypted per-session vault with expiry, and exact restoration of the original values.
- JSON support: `POST /v1/redact/json` and `POST /v1/restore/json`. Only text values change; field names such as `email` or `phone` are used as hints.
- Reply scan that flags identifiers the model produced on its own.
- Provider allowlist, and an optional bearer API key.
- Hash-chained audit log that stores counts and timings only, never text.
- Live dashboard, benchmark, load-test script, Docker setup, deployment.

**Partly built**
- Reply scan flags but does not block.
- Policy is limited to the provider allowlist and the date mode.
- Role and site detection is rule-based and covers a fixed list.
- State is in local SQLite, so one node is the supported setup.

**Not built**
- Prompt-injection and exfiltration defence on model replies.
- Rate limiting, key rotation, per-user accounts.
- Languages other than English.
- A measured answer-quality score with a real model (a script exists, see below).

## Results

Benchmark: 300 synthetic records across HR, healthcare and fintech, compared with stock Presidio. Reproducible with the commands below.

| Arm | Names caught | PAN and employee ID caught | Records still unique on role, site and date (lower is better) | Detail kept (proxy) |
|---|---|---|---|---|
| No redaction | 0% | 0% | 100% | 100% |
| Stock Presidio | 79.3% | 52.5% | 22.7% | 57.3% |
| PrivGate, date shift | 84.0% | 100% | 94.7% | 65.9% |
| PrivGate, month dates | 84.0% | 100% | 8.7% | 52.5% |

What the numbers say:
- Shifting dates alone barely helps (94.7% still unique), because every date stays distinct. Keeping only the month brings it to 8.7%. **We therefore recommend `DATE_MODE=month`.**
- PrivGate catches all PAN and employee IDs; stock Presidio catches about half.
- Unseen names are the weak spot: 69.0% caught, against 72.9% for stock Presidio. Names in our built-in list are caught 100%.
- Restoring the redacted text returns the original exactly in 100% of records.

Limits of this evidence: the data is synthetic and written by us, our role and site lists overlap with the dataset, "detail kept" is a proxy with published weights and not measured answer quality, and the unique-match rate describes this dataset only. Details: [docs/privacy-metrics.md](docs/privacy-metrics.md).

**Answer quality with a real model:** not yet measured in this submission. `python bench/utility_llm.py 30 month` (needs a Gemini key) runs a model-as-judge comparison.

**Load test:** `python bench/load_test.py --url <your-url>` measures requests per second and latency percentiles against a running instance.

## Quick start

Requires Python 3.11 or 3.12 (newer versions may lack prebuilt spaCy packages).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # Windows: copy .env.example .env
python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
# paste the printed key after PRIVGATE_VAULT_KEY= in .env (one line, no quotes)
uvicorn app.main:app --env-file .env
```

Open http://localhost:8000 for the dashboard and http://localhost:8000/docs for the API pages. The demo model needs no key.

**Docker:** `cp .env.example .env`, set the vault key, then `docker compose up --build`.

**Gemini (optional):** put `GEMINI_API_KEY=...` in `.env` and restart. Pick "Gemini" in the dashboard.

**Tests and benchmark**
```bash
pytest -q
python bench/gen_data.py
python bench/run_benchmark.py
```

### Settings (`.env`)

| Variable | Purpose |
|---|---|
| `PRIVGATE_VAULT_KEY` | Fernet key that encrypts stored originals. Generate your own. |
| `PRIVGATE_VAULT_PATH`, `PRIVGATE_AUDIT_PATH` | Database files |
| `PRIVGATE_SESSION_TTL` | Session lifetime in seconds (default 3600) |
| `DATE_MODE` | `month` (recommended) or `shift` |
| `ALLOWED_PROVIDERS`, `DEFAULT_PROVIDER` | Which model providers may receive data |
| `PRIVGATE_API_KEY` | Optional. If set, callers must send `Authorization: Bearer <key>` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Optional Gemini access |
| `SPACY_MODEL` | NLP model name (default `en_core_web_sm`) |

### API examples

```bash
# Redact a text and see what would be sent
curl -s localhost:8000/v1/redact -H "Content-Type: application/json" \
  -d '{"text":"Complaint from Priya, HR lead at the Coimbatore plant, filed 12 March.","date_mode":"month"}'

# Chat through the gateway (demo model)
curl -s localhost:8000/v1/chat/completions -H "Content-Type: application/json" \
  -d '{"model":"mock","messages":[{"role":"user","content":"Summarise the complaint from Priya, HR lead, filed 12 March."}]}'

# JSON: redact, then restore with the session id from the X-PrivGate-Session response header
curl -si localhost:8000/v1/redact/json -H "Content-Type: application/json" \
  -d '{"data":{"name":"Harshita Annamalai","note":"Raised on 12 March at the Coimbatore plant"}}'
```

On Windows, use the `/docs` page or Git Bash for these examples.

## Project layout

```
app/        gateway, pipeline, detectors, generalisation, vault, audit, providers, dashboard
bench/      dataset generator, benchmark, load test, utility check, results
docs/       architecture, threat model, privacy metrics
tests/      automated tests
```

## Design decisions we made, and why

- **Month-level dates by default.** Our benchmark showed that shifting dates does not reduce how many records are unique; reducing to the month does.
- **Flag, not block, on suspicious replies.** Blocking needs a policy we have not tested yet, so for now replies are flagged and counted in the audit log.
- **SQLite for the vault.** Simple and enough for one node; the vault sits behind a small interface so a shared database can replace it.
- **Audit log holds no personal data.** Counts and timings only, so the log cannot become a second leak.

## Known limitations

English text only. Role and site detection covers a fixed list. Some names are missed, especially unfamiliar ones. Benchmark data is synthetic. One node only. The free hosting tier sleeps when idle and resets its databases on restart. PrivGate reduces re-identification risk and does not guarantee privacy.

## Future work

Reply policy (block or rewrite links and unexpected identifiers), rate limits and per-user keys, key rotation, a shared vault for several nodes, more languages, a larger name model, and a measured answer-quality study with real model judging.

## AI and open-source disclosure

| Tool | How we used it |
|---|---|
| Claude (Anthropic) | AI coding and writing assistant. It helped write the gateway code, tests, benchmark scripts, dashboard and drafts of the documentation. We ran, tested and deployed the result. |
| Gemini API | The LLM provider the gateway can call |


**What we did ourselves:** the idea, the problem framing, the Presidio-baseline and DPDP angle (our Round 1 submission); the product decisions and priorities during the build, including choosing to publish without a license and to run the public demo on the built-in demo model by default; running, testing and debugging the code; fixing setup problems; pushing the repository to GitHub; deploying it on Render; and preparing this submission.

Open-source components: FastAPI, Uvicorn, Pydantic, Microsoft Presidio, spaCy and its small English model, cryptography (Fernet), httpx, pytest, SQLite, Docker. Hosting on Render.

## Team and contributions

| Member | What they did |
|---|---|
| Sridhar V — Team Leader | Led the end-to-end project lifecycle. Framed the core idea and problem statement (Round 1), set development priorities, directed the build, ran and tested the codebase, resolved setup and environment issues, pushed the repository to GitHub, deployed the live application on Render, and finalized the submission. |
| Surya V — Team Member | Assisted with feature implementation, contributed to core module development, and supported functional testing during the build phase. |
| Thirumalaivasan N — Team Member | Contributed to component development, assisted with integration, and helped review deliverables for the final submission. |

## Rights

Copyright (c) 2026 Team Tech Dynamo. All rights reserved. This repository is shared for evaluation in the ActTrident AI Hackathon 2026. Open-source components used (FastAPI, Presidio, spaCy and others) remain under their own licenses.
