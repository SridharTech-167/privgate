import os, tempfile, time
os.environ["PRIVGATE_VAULT_PATH"] = os.path.join(tempfile.gettempdir(), "privgate_test.db")
os.environ["PRIVGATE_AUDIT_PATH"] = os.path.join(tempfile.gettempdir(), "privgate_audit_test.db")
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from app.main import app
from app.vault import Vault
from app import generalise

client = TestClient(app)
EX = "Summarise the complaint from Priya, HR lead at the Coimbatore plant, filed 12 March."


def test_vault_roundtrip_and_expiry(tmp_path):
    v = Vault(str(tmp_path / "v.db"), Fernet.generate_key().decode(), ttl=1)
    sid = v.new_session()
    v.put(sid, "[PERSON_1]", "Priya")
    assert v.load(sid)["[PERSON_1]"] == "Priya"
    raw = (tmp_path / "v.db").read_bytes()
    assert b"Priya" not in raw  # encrypted at rest
    time.sleep(1.2)
    assert v.load(sid) == {}


def test_date_shift_preserves_interval():
    a = generalise.shift_date_text("12 March", 9)
    b = generalise.shift_date_text("20 March", 9)
    assert a == "21 March" and b == "29 March"


def test_example_from_deck():
    r = client.post("/v1/chat/completions", json={"model": "mock", "messages": [{"role": "user", "content": EX}]}).json()
    sent = r["privgate"]["sent_to_llm"][0]["content"]
    for secret in ("Priya", "Coimbatore", "HR lead", "12 March"):
        assert secret not in sent
    ans = r["choices"][0]["message"]["content"]
    for real in ("Priya", "Coimbatore plant", "HR lead", "12 March"):
        assert real in ans


def test_indian_ids_redacted():
    t = "Employee EMP-4521 has PAN ABCDE1234F and mobile 98765 43210."
    r = client.post("/v1/redact", json={"text": t}).json()["redacted"]
    for s in ("EMP-4521", "ABCDE1234F", "98765 43210"):
        assert s not in r


def test_allowlist_blocks_provider(monkeypatch):
    monkeypatch.setenv("ALLOWED_PROVIDERS", "mock")
    r = client.post("/v1/chat/completions", json={"model": "gemini", "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 403


def test_session_consistency():
    r1 = client.post("/v1/redact", json={"text": "Priya met Rahul."})
    sid = r1.headers["X-PrivGate-Session"]
    r2 = client.post("/v1/redact", json={"text": "Rahul called Priya."}, headers={"X-PrivGate-Session": sid})
    assert r1.json()["redacted"].count("[PERSON_1") == 1
    assert "[PERSON_1" in r2.json()["redacted"] and "[PERSON_2" in r2.json()["redacted"]


def test_month_mode_keeps_only_month():
    from app.pipeline import Pipeline
    v = Vault(os.path.join(tempfile.gettempdir(), "pg_month.db"), Fernet.generate_key().decode())
    p = Pipeline(v, date_mode="month")
    st, rep = p.open(None), []
    out = p.redact("Filed on 12 March by Priya.", st, rep)
    assert "12" not in out and "March" in out
    assert p.restore(out, st) == "Filed on 12 March by Priya."


def test_spans_and_exposure():
    r = client.post("/v1/redact", json={"text": EX, "date_mode": "month"}).json()
    kinds = {x["type"]: x["kind"] for x in r["spans"]}
    assert kinds["PERSON"] == "direct" and kinds["ROLE"] == "indirect"
    for sp in r["spans"]:
        assert EX[sp["start"]:sp["end"]] == sp["original"]
    assert r["exposure"]["after"] < r["exposure"]["before"]


def test_audit_chain_verifies_and_detects_tampering():
    from app.audit import AuditLog
    path = os.path.join(tempfile.mkdtemp(), "a.db")
    a = AuditLog(path)
    for i in range(3):
        a.log({"route": "chat", "n": i})
    assert a.verify()["ok"] and a.verify()["count"] == 3
    import sqlite3
    with sqlite3.connect(path) as db:
        db.execute("UPDATE events SET body=replace(body,'\"n\":1','\"n\":9') WHERE seq=2")
    v = a.verify()
    assert not v["ok"] and v["broken_at"] == 2


def test_audit_stores_no_raw_values():
    client.post("/v1/chat/completions", json={"model": "mock", "messages": [{"role": "user", "content": EX}]})
    ev = client.get("/v1/audit").json()
    blob = str(ev["events"])
    for secret in ("Priya", "Coimbatore", "HR lead"):
        assert secret not in blob
    assert ev["verify"]["ok"]


def test_config_endpoint():
    c = client.get("/api/config").json()
    assert c["providers"]["mock"] is True and "date_mode" in c


DOC = {"patient": {"name": "Harshita Annamalai", "email": "harshita@example.in", "phone": "98765 43210"},
       "company_name": "Acme Textiles",
       "note": "Raised by Priya, HR lead at the Coimbatore plant, on 12 March.",
       "count": 3, "active": True, "tags": ["urgent", "hr"]}


def test_json_redacts_values_not_keys_and_restores():
    import json
    r = client.post("/v1/redact/json", json={"data": DOC, "date_mode": "month"})
    red = r.json()["redacted"]
    assert set(red) == set(DOC) and set(red["patient"]) == {"name", "email", "phone"}
    blob = json.dumps(red)
    for secret in ("Harshita", "harshita@example.in", "98765", "Priya", "Coimbatore", "12 March"):
        assert secret not in blob
    assert red["company_name"] == "Acme Textiles"      # key says company, not a person
    assert red["count"] == 3 and red["active"] is True  # non-strings untouched
    sid = r.headers["X-PrivGate-Session"]
    back = client.post("/v1/restore/json", json={"data": red}, headers={"X-PrivGate-Session": sid}).json()["restored"]
    assert back == DOC


def test_json_field_names_catch_unseen_names():
    r = client.post("/v1/redact/json", json={"data": {"full_name": "Zxqvl Brontmeyer", "city": "Pune"}}).json()
    assert r["redacted"]["full_name"].startswith("[PERSON_")
    assert r["redacted"]["city"] == "Pune"


def test_json_limits_and_expired_session():
    deep = cur = {}
    for _ in range(40):
        cur["a"] = {}
        cur = cur["a"]
    assert client.post("/v1/redact/json", json={"data": deep}).status_code == 422
    many = {"items": ["value number %d" % i for i in range(600)]}
    assert client.post("/v1/redact/json", json={"data": many}).status_code == 422
    r = client.post("/v1/restore/json", json={"data": {"a": "[PERSON_1]"}}, headers={"X-PrivGate-Session": "nope"})
    assert r.status_code == 404


def test_json_audit_has_no_raw_values():
    client.post("/v1/redact/json", json={"data": DOC})
    blob = str(client.get("/v1/audit").json()["events"])
    for secret in ("Harshita", "harshita@example.in", "Acme"):
        assert secret not in blob


def _fresh(mode="month"):
    from app.pipeline import Pipeline
    v = Vault(os.path.join(tempfile.mkdtemp(), "t.db"), Fernet.generate_key().decode())
    p = Pipeline(v, date_mode=mode)
    return p, p.open(None)


def test_numeric_dates_month_and_shift():
    for text in ("Filed on 12/03/2026.", "Joined on 03-01-2025.", "Due 7.8.2026."):
        p, st = _fresh("month")
        out, _ = p.analyze(text, st)
        assert "2026" not in out and "2025" not in out and p.restore(out, st) == text
    assert generalise.shift_date_text("12/03/2026", 9) == "21/03/2026"
    p, st = _fresh("shift")
    out, _ = p.analyze("Filed on 12/03/2026.", st)
    assert "12/03/2026" not in out and p.restore(out, st) == "Filed on 12/03/2026."


def test_more_indian_ids_need_their_context_words():
    p, st = _fresh()
    for text, secret in [("Voter ID ABC1234567 provided.", "ABC1234567"), ("Passport K1234567 provided.", "K1234567"),
                         ("IFSC SBIN0001234 noted.", "SBIN0001234"), ("Account number 123456789012 noted.", "123456789012"),
                         ("Call (044) 2345 6789 today.", "2345 6789"), ("Address PIN 641002.", "641002")]:
        out, _ = p.analyze(text, st)
        assert secret not in out, text
    out, _ = p.analyze("Order 123456789012 shipped, code K1234567.", st)  # no context word: left alone
    assert "123456789012" in out and "K1234567" in out


def test_more_roles_sites_and_names():
    p, st = _fresh()
    out, _ = p.analyze("The Chief Operating Officer visited the Chennai head office with Meera and Dilip.", st)
    for secret in ("Chief Operating Officer", "Chennai head office", "Meera", "Dilip"):
        assert secret not in out
