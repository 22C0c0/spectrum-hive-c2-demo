"""Simple file-based storage for exported reports."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class ReportStore:
    def __init__(self, directory: Path):
        self.directory = directory

    def ensure(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)

    def save_report(self, state: dict[str, Any], name: str | None = None) -> Path:
        self.ensure()
        safe = "".join(c for c in (name or "") if c.isalnum() or c in ("-", "_"))[:40]
        suffix = f"-{safe}" if safe else ""
        path = self.directory / f"report-{utc_stamp()}{suffix}.json"
        payload = {
            "generatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "reportType": "spectrum-hive-situation-report",
            "state": state,
        }
        with path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return path

    def latest_report(self) -> dict[str, Any] | None:
        self.ensure()
        files = sorted(self.directory.glob("report-*.json"))
        if not files:
            return None
        path = files[-1]
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        data["_path"] = str(path)
        return data
