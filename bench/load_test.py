"""Small load test for a running PrivGate instance (uses the demo model, so no provider quota is spent).

Examples:
  python bench/load_test.py --url http://localhost:8000
  python bench/load_test.py --url https://your-app.onrender.com --n 60 --concurrency 5
Be gentle with a public free-tier link: it is a shared, low-power machine.
"""
import argparse, asyncio, json, statistics, time
import httpx

TEXT = "Summarise the complaint from Priya, HR lead at the Coimbatore plant, filed 12 March. Contact: priya@acme.in, 98765 43210."
JSON_DOC = {"employee": {"name": "Harshita Annamalai", "email": "h.annamalai@example.in"},
            "note": "Raised on 12 March at the Coimbatore plant by an HR manager."}


async def one(client, kind, url):
    t0 = time.perf_counter()
    try:
        if kind == "json":
            r = await client.post(url + "/v1/redact/json", json={"data": JSON_DOC})
        else:
            r = await client.post(url + "/v1/chat/completions",
                                  json={"model": "mock", "messages": [{"role": "user", "content": TEXT}]})
        ok = r.status_code == 200
        code = r.status_code
    except httpx.HTTPError as e:
        ok, code = False, type(e).__name__
    return (time.perf_counter() - t0) * 1000, ok, code


async def main(a):
    url = a.url.rstrip("/")
    async with httpx.AsyncClient(timeout=a.timeout) as client:
        try:  # warm-up: also wakes a sleeping free-tier instance
            await client.get(url + "/health", timeout=120)
        except httpx.HTTPError as e:
            raise SystemExit(f"Cannot reach {url}: {type(e).__name__}")
        sem = asyncio.Semaphore(a.concurrency)

        async def guarded():
            async with sem:
                return await one(client, a.kind, url)

        t0 = time.perf_counter()
        res = await asyncio.gather(*[guarded() for _ in range(a.n)])
        wall = time.perf_counter() - t0
    lat = sorted(x[0] for x in res if x[1])
    errors = [x[2] for x in res if not x[1]]
    pct = lambda p: round(lat[min(len(lat) - 1, int(p * len(lat)))], 1) if lat else None
    out = {"url": url, "endpoint": "redact/json" if a.kind == "json" else "chat/completions (demo model)",
           "requests": a.n, "concurrency": a.concurrency, "wall_seconds": round(wall, 2),
           "requests_per_second": round(a.n / wall, 1), "ok": len(lat), "errors": len(errors),
           "error_codes": sorted({str(e) for e in errors}), "latency_ms": {
               "mean": round(statistics.mean(lat), 1) if lat else None, "p50": pct(.5), "p95": pct(.95), "p99": pct(.99)}}
    print(json.dumps(out, indent=2))
    if a.out:
        json.dump(out, open(a.out, "w"), indent=2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--concurrency", type=int, default=10)
    ap.add_argument("--kind", choices=["chat", "json"], default="chat")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--out", help="optional path to save the results as JSON")
    asyncio.run(main(ap.parse_args()))
