# PrivGate threat model

Status labels: **Built** exists and is tested, **Partial** exists with stated gaps, **Planned** is not implemented.

## 1. What is being protected

| Asset | Where it lives |
|---|---|
| Original values (names, IDs, dates, roles, sites) | Vault, encrypted; also in the caller's own request |
| Vault key | Environment variable `PRIVGATE_VAULT_KEY` |
| Session ids | Returned in the `X-PrivGate-Session` header |
| Provider API keys | Environment variables |
| Audit log | `audit.db` |
| Model replies | Returned to the caller; scanned on the way |

## 2. Trust boundaries and assumptions

- **Caller to gateway.** Encryption in transit is provided by the hosting platform (HTTPS on Render). PrivGate itself does not terminate TLS.
- **Gateway to provider.** Only redacted text crosses this boundary. The provider is treated as semi-trusted: it may log or retain what it receives.
- **Gateway to storage.** The gateway host and its disk are trusted. Anyone with both the database file and the environment variables can read stored originals.
- **Detection is imperfect.** Anything the detectors miss is sent to the provider as written. The benchmark measures how often this happens on synthetic data.

## 3. Threats and controls

| # | Threat | Control in this project | Status |
|---|---|---|---|
| 1 | Vault database stolen | Values encrypted with Fernet; sessions expire (default 1 hour); expired sessions purged | Built |
| 2 | Vault key leaked or lost | Key kept in an environment variable, never in the repo; a warning is logged when a temporary key is used. No rotation and no re-encryption | Partial |
| 3 | Session id stolen or guessed | 128 bits of randomness, short lifetime. Anyone holding a valid id can restore originals through `/v1/restore/json` or by reusing it in chat, because ids are not bound to a client | Partial |
| 4 | Audit log leaks data | Log holds counts, timings and a hashed session reference only. A test checks that no names or values appear | Built |
| 5 | Audit log tampered with | Hash chain detects edits to earlier entries. Someone with full database access could rewrite the whole chain, so it is tamper-evident, not tamper-proof; anchoring the latest hash elsewhere would close this | Partial |
| 6 | Data sent to an unapproved provider | Provider allowlist enforced before any call | Built |
| 7 | Unauthorised use of the gateway | Optional bearer API key. No per-user accounts | Partial |
| 8 | Abuse or overload | JSON size, depth and value-count limits. No rate limiting | Partial |
| 9 | Model repeats or invents identifiers | Reply is scanned and flagged. Replies are not blocked | Partial |
| 10 | Prompt injection or data exfiltration through replies (for example a link or image that carries data) | Not handled | Planned |
| 11 | Identifiers missed by the detectors | Presidio plus custom recognisers, a name list, and field-name hints for JSON. Unseen names are caught 69.0% of the time on the benchmark | Partial |
| 12 | Re-identification through combinations of ordinary details | Roles and sites generalised; dates reduced to the month. Unique-match rate falls from 100% to 8.7% on the benchmark | Built, measured on synthetic data |
| 13 | Provider retains or trains on data | Only placeholders and generalised details leave. Retention is governed by the provider's terms, which PrivGate cannot change | Reduced, not removed |
| 14 | Secrets in source control | `.gitignore` excludes `.env` and databases; `.env.example` holds no values | Built |
| 15 | Vulnerable dependencies | Main packages pinned in `requirements.txt`. No automated scanning | Partial |
| 16 | Request bodies in logs | The application does not log request or response text | Built |

## 4. Residual risks

- A detector miss exposes that value to the provider.
- Generalised details still carry some information. Lower exposure is not zero exposure.
- Whoever controls the gateway host can read stored originals.
- The benchmark does not prove privacy outside its synthetic dataset.

## 5. Mapping to India's DPDP Act, 2023

This is an informal engineering mapping, not legal advice. PrivGate can support compliance work but does not make a deployment compliant on its own.

| Principle | How PrivGate helps | What PrivGate does not do |
|---|---|---|
| Purpose limitation and data minimisation | Only pseudonymised, generalised text is sent to the model; the model sees what it needs for the task | Decide whether the purpose is lawful or what data should be collected |
| Reasonable security safeguards | Encryption at rest, optional API key, provider allowlist, audit log, input limits | Key rotation, user-level access control, penetration testing |
| Storage limitation and erasure | Vault sessions expire automatically (default 1 hour). The vault code has a delete function, but there is no public erase endpoint yet | Erase data held by the calling application or by the provider |
| Accountability | Hash-chained log of every request, without personal data | Identify individual users or produce legal reports |
| Cross-border concerns | Reduces the personal data that reaches an overseas provider; the allowlist lets an operator restrict providers | Guarantee that no personal data is sent, or pick compliant providers |
| Consent, notice, and data-principal rights | Not addressed | Collect consent, give notices, handle access and correction requests |
| Breach handling | Audit log helps investigation | Detect or report breaches |

## 6. Next steps if development continued

1. Output policy for replies: block or rewrite links, images and unexpected identifiers.
2. Per-client rate limits and per-user API keys.
3. Vault key rotation with re-encryption.
4. A public erase endpoint for a session.
5. External anchoring of the audit chain's latest hash.
6. Dependency scanning in CI.
