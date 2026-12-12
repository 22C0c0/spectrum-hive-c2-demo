"""Lightweight in-memory performance metrics for the demo backend."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any


class PerfTracker:
    def __init__(self, max_samples: int = 500):
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._request_count = 0
        self._error_count = 0
        self._total_ms = 0.0
        self._max_ms = 0.0
        self._samples = deque(maxlen=max_samples)
        self._paths: dict[str, dict[str, float | int]] = {}

    def record(self, path: str, method: str, status: int, duration_ms: float) -> None:
        key = f"{method} {path}"
        with self._lock:
            self._request_count += 1
            self._total_ms += duration_ms
            self._max_ms = max(self._max_ms, duration_ms)
            if status >= 400:
                self._error_count += 1
            self._samples.append(duration_ms)
            item = self._paths.setdefault(key, {"count": 0, "errors": 0, "totalMs": 0.0, "maxMs": 0.0})
            item["count"] = int(item["count"]) + 1
            item["totalMs"] = float(item["totalMs"]) + duration_ms
            item["maxMs"] = max(float(item["maxMs"]), duration_ms)
            if status >= 400:
                item["errors"] = int(item["errors"]) + 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            count = self._request_count
            avg = (self._total_ms / count) if count else 0.0
            samples = list(self._samples)
            p95 = 0.0
            if samples:
                ordered = sorted(samples)
                idx = min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))
                p95 = ordered[idx]
            top_paths = sorted(
                (
                    {
                        "route": route,
                        "count": stats["count"],
                        "errors": stats["errors"],
                        "avgMs": round(float(stats["totalMs"]) / max(1, int(stats["count"])), 3),
                        "maxMs": round(float(stats["maxMs"]), 3),
                    }
                    for route, stats in self._paths.items()
                ),
                key=lambda x: (int(x["count"]), float(x["maxMs"])),
                reverse=True,
            )[:10]
            return {
                "uptimeSeconds": round(time.time() - self._started_at, 3),
                "requests": count,
                "errors": self._error_count,
                "avgMs": round(avg, 3),
                "p95Ms": round(p95, 3),
                "maxMs": round(self._max_ms, 3),
                "topRoutes": top_paths,
            }
