# PrivGate architecture

PrivGate is a gateway that sits between an application and an LLM provider. It removes direct identifiers, generalises details that could still point to one person, sends only that version to the model, and restores the real values in the answer.

Applications change one setting, the base URL. Every stage is a separate module.

## 1. Request and response flow

```mermaid
flowchart LR
  subgraph Request path
    A[User or app] --> B[Detect<br/>direct + indirect]
    B --> C[Resolve overlaps<br/>and apply policy]
    C --> D[Pseudonymise<br/>tokens, generalise]
    D --> E[Provider adapter]
    E --> F[(LLM provider)]
  end
  subgraph Response path
    F --> G[Reply scan<br/>flags new identifiers]
    G --> H[Restore real values]
    H --> I[Answer to user]
  end
  D -. stores originals .-> V[(Encrypted vault)]
  H -. reads originals .-> V
  C -. one event per request .-> L[(Audit chain)]
```

Steps for `POST /v1/chat/completions`:

1. **Open a session.** A new session is created, or the one named in the `X-PrivGate-Session` header is reused if it has not expired.
2. **Detect.** Direct identifiers come from Microsoft Presidio plus custom recognisers. Indirect details (job role, work site, dates) come from rules in `generalise.py`.
3. **Resolve overlaps.** If two detections overlap, the longer one wins. On a tie, a person name wins over other labels.
4. **Pseudonymise.** Direct identifiers become placeholders such as `[PERSON_1]`. Roles and sites become `[ROLE_1:department manager]`. Dates are shifted or reduced to the month (see section 4). The originals are stored in the vault.
5. **Call the provider** through an adapter, with the redacted messages only.
6. **Scan the reply** for direct identifiers the model produced on its own. Findings are flagged in the response and counted in the audit log.
7. **Restore** the real values from the vault and return the answer.
8. **Audit.** One event is written, containing counts and timings only.

## 2. Modules

| File | Responsibility |
|---|---|
| `app/main.py` | HTTP API, optional bearer-key check, provider allowlist, audit calls, static dashboard |
| `app/pipeline.py` | The pipeline: open session, analyse text, tokenise whole fields, commit, restore, scan reply |
| `app/detectors.py` | Presidio analyzer with custom recognisers (Indian phone and landline, Aadhaar, PAN, employee ID, voter ID, passport, IFSC, bank account, PIN code) and a name list |
| `app/generalise.py` | Role lookup table, site rule, date detection, date shifting, month-only hints |
| `app/jsonredact.py` | Walks a JSON document and redacts string values; uses field names as hints |
| `app/vault.py` | Encrypted per-session storage of original values, with expiry |
| `app/audit.py` | Hash-chained event log |
| `app/providers.py` | One adapter per provider (Gemini, demo model) behind a common interface |
| `app/static/` | Dashboard (`index.html`) and benchmark data (`benchmark.json`) |
| `bench/` | Dataset generator, benchmark runner, load test, utility check |

## 3. Data stores

**Vault** (`vault.db`, SQLite)

| Table | Columns | Notes |
|---|---|---|
| `sessions` | `sid`, `expires` | `sid` is a random URL-safe token. Default lifetime 3600 seconds. |
| `items` | `sid`, `k`, `v` | `k` is a token such as `[PERSON_1]`; `v` is the original value encrypted with Fernet. |

The encryption key comes from `PRIVGATE_VAULT_KEY`. If it is missing, an ephemeral key is generated at start-up and a warning is logged, which makes stored values unreadable after a restart. Expired sessions are purged when a new session is created.

**Audit log** (`audit.db`, SQLite)

Each row holds a sequence number, a UTC timestamp, a JSON body, the previous row's hash and its own hash, where `hash = SHA-256(previous hash + body)`. The body contains the route, a shortened SHA-256 of the session id, the provider name, counts by identifier type, redaction time and the number of reply flags. It never contains request text, identifiers or original values. `GET /v1/audit` returns recent events and re-verifies the whole chain.

## 4. Handling dates

Two modes, set by `DATE_MODE` or per request:

- `shift`: every date in a session moves by the same hidden offset (3 to 30 days, forwards or backwards). Intervals and order are preserved.
- `month`: only the month is kept, for example `[DATE_1:March]`.

The benchmark shows why `month` is the recommended default. A consistent shift keeps every date distinct, so records stay unique within a dataset. Reducing to the month brings the unique-match rate from 94.7% to 8.7% (see `docs/privacy-metrics.md`). The cost is less detail for the model.

## 5. Provider adapters and policy

- `providers.pick(model)` maps a model name to an adapter. `gemini*` uses the Gemini adapter; anything else uses `DEFAULT_PROVIDER`.
- The provider allowlist (`ALLOWED_PROVIDERS`) is checked before any data leaves the gateway. A provider that is not allowed returns HTTP 403.
- Adding a provider means adding one class with a `complete(messages)` method and registering it.
- The demo provider is a local stub used for development and for the public demo, so no provider quota is spent.

## 6. Design patterns and where they are used

| Pattern | Where | Note |
|---|---|---|
| Proxy | `main.py` | One entry point with an OpenAI-style request shape |
| Pipeline | `pipeline.py` | Fixed stage order inside `analyze()`; not yet configurable at run time |
| Strategy | `detectors.py`, `generalise.py` | A different method per data type |
| Adapter | `providers.py` | One class per provider |
| Repository | `vault.py` | Storage behind a small method set, though it is a concrete SQLite class and not an abstract interface |

## 7. Deployment

- `Dockerfile` builds a Python 3.11 image, installs `requirements.txt` (including the spaCy English model) and starts `uvicorn`.
- `docker-compose.yml` runs the same image with a mounted data folder for the databases.
- Configuration is by environment variables, listed in `.env.example`.
- The reference deployment runs on Render's free tier, which sleeps when idle and resets the local databases on every restart.

## 8. Scalability: what exists and what does not

Today the gateway keeps state in two local SQLite files, so a single node is the supported configuration. The detection work is CPU-bound and takes a few milliseconds per request on the benchmark machine (see `bench/results.md`); measured throughput is in `docs/performance.md` once the load test has been run.

Path to several nodes, none of which is built yet:

1. Move the vault behind a shared database or key-value store. `vault.py` already isolates this behind `new_session`, `alive`, `put`, `load`, `delete` and `purge`.
2. Move the audit log to a shared store with a single writer, or keep one chain per node and anchor the latest hash externally.
3. Run several stateless gateway processes behind a load balancer. With a shared vault, no sticky sessions are needed.
4. Add rate limiting at the load balancer or in the app.

## 9. Known limits

- English text only.
- Role and site detection is rule-based and covers only the listed roles and the pattern "Name + site word".
- The small spaCy model misses some names. In the benchmark, names not in the built-in list are caught 69.0% of the time.
- The reply scan flags new identifiers but does not block the reply.
- There is no rate limiting, key rotation or per-user authentication.
- The benchmark uses synthetic data written by the same team, so its indirect-identifier results are optimistic.
