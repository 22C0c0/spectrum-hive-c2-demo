#!/usr/bin/env python3
"""Simple load/latency benchmark for the Spectrum Hive backend API.

Example:
  python3 scripts/benchmark_api.py --base-url http://127.0.0.1:8765 --requests 200 --concurrency 8
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed


def timed_get(url: str) -> tuple[bool, float]:
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            resp.read()
            ok = 200 <= resp.status < 300
    except Exception:
        ok = False
    return ok, (time.perf_counter() - t0) * 1000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--path", default="/api/state")
    args = parser.parse_args()

    url = args.base_url.rstrip("/") + args.path
    total = max(1, args.requests)
    conc = max(1, args.concurrency)

    results: list[float] = []
    errors = 0
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=conc) as ex:
        futs = [ex.submit(timed_get, url) for _ in range(total)]
        for fut in as_completed(futs):
            ok, ms = fut.result()
            results.append(ms)
            if not ok:
                errors += 1
    elapsed = time.perf_counter() - started

    results_sorted = sorted(results)
    def pct(p: float) -> float:
        if not results_sorted:
            return 0.0
        idx = min(len(results_sorted) - 1, int((p / 100) * (len(results_sorted) - 1)))
        return results_sorted[idx]

    summary = {
        "url": url,
        "requests": total,
        "concurrency": conc,
        "errors": errors,
        "elapsedSeconds": round(elapsed, 3),
        "rps": round(total / elapsed, 2) if elapsed else 0.0,
        "avgMs": round(statistics.mean(results), 3) if results else 0.0,
        "p50Ms": round(pct(50), 3),
        "p95Ms": round(pct(95), 3),
        "maxMs": round(max(results), 3) if results else 0.0,
    }
    print(json.dumps(summary, indent=2))
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
