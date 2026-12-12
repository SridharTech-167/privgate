"""Real utility check: Gemini answers the original and the redacted-then-restored prompt; Gemini judges 1-5.
Usage: GEMINI_API_KEY=... python bench/utility_llm.py [N=30] [shift|month]"""
import json, os, random, re, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cryptography.fernet import Fernet
from app.pipeline import Pipeline
from app.providers import GeminiProvider
from app.vault import Vault

N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
mode = sys.argv[2] if len(sys.argv) > 2 else "month"
recs = [json.loads(l) for l in open(os.path.join(os.path.dirname(__file__), "dataset.jsonl"))]
random.Random(7).shuffle(recs)
llm = GeminiProvider()
p = Pipeline(Vault(os.path.join(tempfile.mkdtemp(), "u.db"), Fernet.generate_key().decode()), date_mode=mode)
st = p.open(None)
ask = lambda t: llm.complete([{"role": "user", "content": t}])
scores, unrestored = [], 0
for r in recs[:N]:
    a = ask(r["text"])
    sent = p.redact(r["text"], st, []); p.commit(st)
    b = p.restore(ask(sent), st)
    unrestored += len(re.findall(r"\[[A-Z_]+_\d+", b))
    j = ask("Answer A is the reference. Rate 1-5 how fully Answer B preserves the useful information of A "
            "(5 = equivalent, 1 = useless). Reply with one digit only.\n\nA:\n" + a + "\n\nB:\n" + b)
    if m := re.search(r"[1-5]", j):
        scores.append(int(m.group()))
    time.sleep(1)
print(f"mode={mode} n={len(scores)} mean utility={sum(scores)/max(1,len(scores)):.2f}/5 unrestored placeholders={unrestored}")
