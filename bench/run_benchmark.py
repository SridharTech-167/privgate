"""Four-arm benchmark: no redaction | stock Presidio | PrivGate (date shift) | PrivGate (month-coarsened dates)."""
import json, os, re, statistics, sys, tempfile, time
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cryptography.fernet import Fernet
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import NlpEngineProvider
from app import detectors, generalise
from app.pipeline import Pipeline
from app.vault import Vault

DATA = os.path.join(os.path.dirname(__file__), "dataset.jsonl")
recs = [json.loads(l) for l in open(DATA)]


# ---------- arms ----------
def arm_none():
    return [r["text"] for r in recs], None, [0.0] * len(recs)


def arm_presidio():
    nlp = NlpEngineProvider(nlp_configuration={"nlp_engine_name": "spacy", "models": [
        {"lang_code": "en", "model_name": os.getenv("SPACY_MODEL", "en_core_web_sm")}]}).create_engine()
    eng = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])  # stock recognisers, all default entities
    eng.analyze(text="warm up", language="en")
    sent, lat = [], []
    for r in recs:
        t0 = time.perf_counter()
        res = eng.analyze(text=r["text"], language="en", score_threshold=0.5)
        keep = []
        for x in sorted(res, key=lambda x: (-(x.end - x.start), x.start)):
            if all(x.end <= k.start or x.start >= k.end for k in keep):
                keep.append(x)
        out = r["text"]
        for x in sorted(keep, key=lambda x: x.start, reverse=True):
            out = out[:x.start] + f"<{x.entity_type}>" + out[x.end:]
        lat.append((time.perf_counter() - t0) * 1000)
        sent.append(out)
    return sent, None, lat


def arm_privgate(mode):
    v = Vault(os.path.join(tempfile.mkdtemp(), "bench.db"), Fernet.generate_key().decode(), ttl=3600)
    p = Pipeline(v, date_mode=mode)
    detectors.analyzer().analyze(text="warm up", language="en")
    st = p.open(None)  # one session for the whole dataset (consistent tokens and date offset)
    st.data["__offset__"] = "9"  # fixed so results are reproducible (the gateway picks a random offset per session)
    sent, lat, ok = [], [], []
    for r in recs:
        t0 = time.perf_counter()
        s = p.redact(r["text"], st, [])
        p.commit(st)
        lat.append((time.perf_counter() - t0) * 1000)
        sent.append(s)
        ok.append(p.restore(s, st) == r["text"])
    return sent, ok, lat


# ---------- metrics ----------
def leaked(kind, value, sent):
    if kind == "name":
        return any(re.search(rf"\b{re.escape(t)}\b", sent, re.I) for t in value.split())
    if kind == "phone":
        return re.sub(r"[\s-]", "", value) in re.sub(r"[\s-]", "", sent)
    return value.lower() in sent.lower()


def direct_recall(sent):
    tot, leak = Counter(), Counter()
    for r, s in zip(recs, sent):
        for k, v in r["direct"].items():
            tot[k] += 1
            leak[k] += leaked(k, v, s)
            if k == "name":
                key = "name_seen" if r["name_seen"] else "name_unseen"
                tot[key] += 1
                leak[key] += leaked(k, v, s)
    return {k: round(100 * (1 - leak[k] / tot[k]), 1) for k in tot}


def released(r, s):
    low = s.lower()
    m = re.search(r"\[ROLE_\d+:([^\]]*)\]", s)
    role = r["role"] if r["role"].lower() in low else (m.group(1) if m else None)
    city = r["city"] if r["city"].lower() in low else None
    m = re.search(r"\[SITE_\d+:([^\]]*)\]", s)
    stype = r["site"] if re.search(rf"\b{r['site']}\b", low) else (m.group(1) if m else None)
    dspans = generalise.find_dates(s)
    m = re.search(r"\[DATE_\d+:([^\]]*)\]", s)
    if r["date_text"] in s:
        date, dkind = r["date_text"], "raw"
    elif dspans:
        date, dkind = s[dspans[0][0]:dspans[0][1]], "shifted"
    elif m:
        date, dkind = m.group(1), "month"
    else:
        date, dkind = None, "none"
    rkind = "raw" if r["role"].lower() in low else ("hint" if m_role(s) else "none")
    skind = "full" if (city and stype == r["site"]) else ("type" if stype else "none")
    return (role, city, stype, date), rkind, skind, dkind


def m_role(s):
    return re.search(r"\[ROLE_\d+:", s) is not None


W = {"raw": 1.0, "full": 1.0, "hint": 0.5, "type": 0.5, "shifted": 0.8, "month": 0.4, "none": 0.0}


def qi_and_utility(sent):
    rel = [released(r, s) for r, s in zip(recs, sent)]
    cnt = Counter(x[0] for x in rel)
    uniq = 100 * sum(cnt[x[0]] == 1 for x in rel) / len(rel)
    k3 = 100 * sum(cnt[x[0]] <= 3 for x in rel) / len(rel)
    util = 100 * statistics.mean((W[x[1]] + W[x[2]] + W[x[3]]) / 3 for x in rel)
    return round(uniq, 1), round(k3, 1), round(util, 1)


arms = {"No redaction": arm_none, "Stock Presidio": arm_presidio,
        "PrivGate (date shift)": lambda: arm_privgate("shift"), "PrivGate (month dates)": lambda: arm_privgate("month")}
rows, samples = [], {}
for name, fn in arms.items():
    sent, ok, lat = fn()
    d = direct_recall(sent)
    uniq, k3, util = qi_and_utility(sent)
    rows.append({"arm": name, "recall": d, "unique_match": uniq, "k_le_3": k3, "detail_retained": util,
                 "roundtrip": None if ok is None else round(100 * sum(ok) / len(ok), 1),
                 "lat_mean_ms": round(statistics.mean(lat), 1), "lat_p95_ms": round(sorted(lat)[int(.95 * len(lat))], 1)})
    samples[name] = sent[0]

hdr = "| Arm | Name | (seen) | (unseen) | Email | Phone | ID | Unique-match % | k<=3 % | Detail kept % | Round-trip % | Latency ms (mean/p95) |\n|---|---|---|---|---|---|---|---|---|---|---|---|\n"
g = lambda d, k: d.get(k, "-")
body = "".join(f"| {r['arm']} | {g(r['recall'],'name')} | {g(r['recall'],'name_seen')} | {g(r['recall'],'name_unseen')} | {g(r['recall'],'email')} | {g(r['recall'],'phone')} | {g(r['recall'],'id')} | {r['unique_match']} | {r['k_le_3']} | {r['detail_retained']} | {'-' if r['roundtrip'] is None else r['roundtrip']} | {r['lat_mean_ms']} / {r['lat_p95_ms']} |\n" for r in rows)
md = f"# Benchmark results ({len(recs)} synthetic records)\n\nDirect-ID columns = recall % (higher is better). Unique-match and k<=3 = lower is better.\n\n{hdr}{body}\n## Sample (record 0)\n" + "".join(f"- **{k}**: {v}\n" for k, v in samples.items())
open(os.path.join(os.path.dirname(__file__), "results.md"), "w").write(md)
json.dump(rows, open(os.path.join(os.path.dirname(__file__), "results.json"), "w"), indent=2)
os.makedirs(os.path.join(os.path.dirname(__file__), "..", "app", "static"), exist_ok=True)
json.dump({"n": len(recs), "rows": rows, "samples": samples},
          open(os.path.join(os.path.dirname(__file__), "..", "app", "static", "benchmark.json"), "w"), indent=2)
print(md)
