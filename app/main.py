"""PrivGate: privacy-first AI gateway (OpenAI-style proxy) with a live dashboard."""
import json, os, time, uuid
from typing import Any
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import detectors, jsonredact, providers
from .audit import AuditLog
from .pipeline import Pipeline
from .vault import Vault

app = FastAPI(title="PrivGate", version="0.2.0")
vault = Vault(os.getenv("PRIVGATE_VAULT_PATH", "vault.db"), os.getenv("PRIVGATE_VAULT_KEY"),
              int(os.getenv("PRIVGATE_SESSION_TTL", "3600")))
audit = AuditLog(os.getenv("PRIVGATE_AUDIT_PATH", "audit.db"))
pipe = Pipeline(vault)
detectors.analyzer().analyze(text="warm up", language="en")  # load the NLP model at start-up, not on the first request
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def allowed_providers() -> set[str]:
    return {p.strip() for p in os.getenv("ALLOWED_PROVIDERS", "mock,gemini").split(",")}


def auth(authorization: str | None = Header(default=None)):
    key = os.getenv("PRIVGATE_API_KEY")
    if key and authorization != f"Bearer {key}":
        raise HTTPException(401, "Invalid or missing API key")


def check_mode(mode):
    if mode not in (None, "shift", "month"):
        raise HTTPException(422, "date_mode must be 'shift' or 'month'")


def counts(items):
    by = {}
    for i in items:
        by[i["type"]] = by.get(i["type"], 0) + 1
    return {"direct": sum(1 for i in items if i["kind"] == "direct"),
            "indirect": sum(1 for i in items if i["kind"] == "indirect"), "by_type": by}


def public(items):  # what the browser needs to draw highlights (no weights)
    return [{k: i[k] for k in ("start", "end", "type", "kind", "original", "sent", "via") if k in i} for i in items]


def exposure(items):
    return {"before": round(sum(i["before_w"] for i in items), 2), "after": round(sum(i["after_w"] for i in items), 2)}


class Msg(BaseModel):
    role: str
    content: str


class ChatReq(BaseModel):
    model: str = "mock"
    messages: list[Msg]
    date_mode: str | None = None


class JsonReq(BaseModel):
    data: Any
    date_mode: str | None = None


class RedactReq(BaseModel):
    text: str
    date_mode: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def config():
    return {"version": app.version, "providers": {"mock": True, "gemini": bool(os.getenv("GEMINI_API_KEY"))},
            "allowed": sorted(allowed_providers()), "date_mode": pipe.date_mode,
            "session_ttl": vault.ttl, "auth_required": bool(os.getenv("PRIVGATE_API_KEY"))}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/v1/redact", dependencies=[Depends(auth)])
def redact(req: RedactReq, response: Response, x_privgate_session: str | None = Header(default=None)):
    check_mode(req.date_mode)
    t0 = time.perf_counter()
    st = pipe.open(x_privgate_session)
    out, items = pipe.analyze(req.text, st, req.date_mode)
    pipe.commit(st)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    audit.log({"route": "redact", "session": audit.session_ref(st.sid), "provider": None,
               "counts": counts(items), "redaction_ms": ms, "response_flags": 0})
    response.headers["X-PrivGate-Session"] = st.sid
    return {"redacted": out, "redactions": [{"type": i["type"], "sent": i["sent"]} for i in items],
            "spans": public(items), "exposure": exposure(items)}


@app.post("/v1/chat/completions", dependencies=[Depends(auth)])
def chat(req: ChatReq, response: Response, x_privgate_session: str | None = Header(default=None)):
    check_mode(req.date_mode)
    name = providers.pick(req.model)
    if name not in allowed_providers():
        raise HTTPException(403, f"Provider '{name}' is not on the allowlist")
    t0 = time.perf_counter()
    st = pipe.open(x_privgate_session)
    safe, spans, all_items = [], [], []
    for m in req.messages:
        out, items = pipe.analyze(m.content, st, req.date_mode)
        safe.append({"role": m.role, "content": out})
        spans.append(public(items))
        all_items += items
    pipe.commit(st)
    t_redact = time.perf_counter() - t0
    t1 = time.perf_counter()
    try:
        raw = providers.get(name).complete(safe)
    except providers.ProviderError as e:
        raise HTTPException(502, str(e))
    t_llm = time.perf_counter() - t1
    t2 = time.perf_counter()
    flags = pipe.scan_response(raw)
    answer = pipe.restore(raw, st)
    t_post = time.perf_counter() - t2
    audit.log({"route": "chat", "session": audit.session_ref(st.sid), "provider": name, "counts": counts(all_items),
               "redaction_ms": round(t_redact * 1000, 1), "response_flags": len(flags)})
    response.headers["X-PrivGate-Session"] = st.sid
    return {
        "id": "chatcmpl-" + uuid.uuid4().hex[:12], "object": "chat.completion", "model": req.model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
        "privgate": {"provider": name, "redactions": [{"type": i["type"], "sent": i["sent"]} for i in all_items],
                     "sent_to_llm": safe, "spans": spans, "exposure": exposure(all_items),
                     "response_flags": flags, "redaction_ms": round(t_redact * 1000, 1),
                     "timings": {"redact_ms": round(t_redact * 1000, 1), "provider_ms": round(t_llm * 1000, 1),
                                 "restore_ms": round(t_post * 1000, 1)}},
    }


@app.get("/v1/audit", dependencies=[Depends(auth)])
def audit_view(limit: int = 20):
    return {"events": audit.recent(min(max(limit, 1), 100)), "verify": audit.verify()}


@app.post("/v1/redact/json", dependencies=[Depends(auth)])
def redact_json(req: JsonReq, response: Response, x_privgate_session: str | None = Header(default=None)):
    """Redact string values in any JSON document. Keys and non-string values are left unchanged."""
    check_mode(req.date_mode)
    if len(json.dumps(req.data)) > jsonredact.MAX_BYTES:
        raise HTTPException(413, "JSON is too large (limit 1 MB)")
    t0 = time.perf_counter()
    st = pipe.open(x_privgate_session)
    try:
        out, items = jsonredact.redact_json(req.data, pipe, st, req.date_mode or pipe.date_mode)
    except jsonredact.Limits as e:
        raise HTTPException(422, str(e))
    pipe.commit(st)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    audit.log({"route": "redact_json", "session": audit.session_ref(st.sid), "provider": None,
               "counts": counts(items), "redaction_ms": ms, "response_flags": 0})
    response.headers["X-PrivGate-Session"] = st.sid
    return {"redacted": out, "redactions": [{"type": i["type"], "sent": i["sent"]} for i in items],
            "items": public(items), "exposure": exposure(items), "timings": {"redact_ms": ms}}


@app.post("/v1/restore/json", dependencies=[Depends(auth)])
def restore_json(req: JsonReq, x_privgate_session: str | None = Header(default=None)):
    """Put real values back into a JSON document, using the session returned by /v1/redact/json."""
    if not vault.alive(x_privgate_session):
        raise HTTPException(404, "Session not found or expired. Send the X-PrivGate-Session value "
                                 "returned by /v1/redact/json.")
    t0 = time.perf_counter()
    st = pipe.open(x_privgate_session)
    try:
        out = jsonredact.restore_json(req.data, pipe, st)
    except jsonredact.Limits as e:
        raise HTTPException(422, str(e))
    ms = round((time.perf_counter() - t0) * 1000, 1)
    audit.log({"route": "restore_json", "session": audit.session_ref(st.sid), "provider": None,
               "counts": {"direct": 0, "indirect": 0, "by_type": {}}, "redaction_ms": ms, "response_flags": 0})
    return {"restored": out, "timings": {"restore_ms": ms}}
