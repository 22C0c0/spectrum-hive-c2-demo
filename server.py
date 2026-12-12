#!/usr/bin/env python3
"""Spectrum Hive demo backend.

Serves the static frontend and exposes a small JSON API for scenario state,
simulation events, and report export.

Runs with Python stdlib only.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from backend.perf import PerfTracker
from backend.simulator import SpectrumHiveSimulator
from backend.storage import ReportStore

ROOT = Path(__file__).resolve().parent
DEFAULT_DATA = ROOT / "data" / "scenario_default.json"
REPORTS_DIR = ROOT / "reports"


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


class SpectrumHiveHandler(SimpleHTTPRequestHandler):
    """HTTP handler for static files + API routes."""

    simulator: SpectrumHiveSimulator
    store: ReportStore
    perf: PerfTracker
    root_dir: Path
    static_cache_seconds: int = 60

    def __init__(self, *args, directory: str | None = None, **kwargs):
        self._start_time = time.perf_counter()
        self._status_code = 200
        super().__init__(*args, directory=directory, **kwargs)

    # ---------- helpers ----------
    def _send_json(self, payload: dict | list, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        accept = self.headers.get("Accept-Encoding", "")
        use_gzip = "gzip" in accept.lower() and len(body) > 512
        if use_gzip:
            body = gzip.compress(body)
        self._status_code = status
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Accept-Encoding")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON body: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _api_error(self, status: int, message: str) -> None:
        self._send_json({"ok": False, "error": message}, status=status)

    def _record_perf(self) -> None:
        try:
            duration_ms = (time.perf_counter() - self._start_time) * 1000
            path = urlparse(self.path).path
            self.perf.record(path=path, method=self.command, status=getattr(self, "_status_code", 200), duration_ms=duration_ms)
        except Exception:
            pass

    # ---------- CORS ----------
    def do_OPTIONS(self) -> None:  # noqa: N802
        self._status_code = HTTPStatus.NO_CONTENT
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    # ---------- routing ----------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            return self._send_json({"ok": True, "service": "spectrum-hive-backend", "status": "healthy", "uptime": self.perf.snapshot()["uptimeSeconds"]})

        if path == "/api/scenarios":
            return self._send_json({"ok": True, "scenarios": self.simulator.list_scenarios(), "activeScenario": self.simulator.active_scenario_id})

        if path == "/api/state":
            return self._send_json({"ok": True, "state": self.simulator.get_state()})

        if path == "/api/metrics":
            return self._send_json({"ok": True, "metrics": self.perf.snapshot(), "stateVersion": self.simulator.version})

        if path == "/api/events":
            qs = parse_qs(parsed.query)
            limit = int(qs.get("limit", ["50"])[0])
            severity = qs.get("severity", [None])[0]
            return self._send_json({"ok": True, "events": self.simulator.get_events(limit=limit, severity=severity)})

        if path == "/api/signals":
            return self._send_json({"ok": True, "signals": self.simulator.get_state()["signals"]})

        if path == "/api/targets":
            return self._send_json({"ok": True, "targets": self.simulator.get_state()["targets"]})

        if path == "/api/stream":
            # Server-Sent Events (SSE): push state updates when version changes.
            self._status_code = 200
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            last_version = None
            try:
                # Initial snapshot
                state = self.simulator.get_state()
                last_version = state.get("version")
                payload = json.dumps({"type": "state", "state": state}, ensure_ascii=False, separators=(",", ":"))
                self.wfile.write(f"event: state\ndata: {payload}\n\n".encode("utf-8"))
                self.wfile.flush()
                while True:
                    time.sleep(1.0)
                    state = self.simulator.get_state()
                    v = state.get("version")
                    if v != last_version:
                        last_version = v
                        payload = json.dumps({"type": "state", "state": state}, ensure_ascii=False, separators=(",", ":"))
                        self.wfile.write(f"event: state\ndata: {payload}\n\n".encode("utf-8"))
                    else:
                        # keepalive comment to prevent idle disconnects
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                return

        if path == "/api/report/latest":
            report = self.store.latest_report()
            if not report:
                return self._api_error(404, "No reports found")
            return self._send_json({"ok": True, "report": report})

        # Static frontend
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json_body()
        except ValueError as exc:
            return self._api_error(400, str(exc))

        if path == "/api/reset":
            state = self.simulator.reset()
            return self._send_json({"ok": True, "state": state})

        if path == "/api/scenario/load":
            scenario_id = body.get("id")
            if not isinstance(scenario_id, str) or not scenario_id:
                return self._api_error(400, "Field 'id' is required")
            try:
                state = self.simulator.load_scenario(scenario_id)
            except ValueError as exc:
                return self._api_error(400, str(exc))
            return self._send_json({"ok": True, "state": state, "activeScenario": self.simulator.active_scenario_id})

        if path == "/api/mode":
            mode = body.get("mode")
            if not isinstance(mode, str) or not mode:
                return self._api_error(400, "Field 'mode' is required")
            try:
                state = self.simulator.set_mode(mode)
            except ValueError as exc:
                return self._api_error(400, str(exc))
            return self._send_json({"ok": True, "state": state})

        if path == "/api/simulate":
            # Run the full staged scenario on the backend and return resulting state.
            state = self.simulator.run_full_simulation()
            return self._send_json({"ok": True, "state": state})

        if path == "/api/simulate/step":
            step = body.get("step", "next")
            if not isinstance(step, str):
                return self._api_error(400, "Field 'step' must be a string")
            try:
                result = self.simulator.run_step(step)
            except ValueError as exc:
                return self._api_error(400, str(exc))
            return self._send_json({"ok": True, "result": result, "state": self.simulator.get_state()})

        if path == "/api/sim/start":
            speed = float(body.get("speed", 1.0))
            tick_hz = float(body.get("tickHz", 2.0))
            state = self.simulator.start_sim(speed=speed, tick_hz=tick_hz)
            return self._send_json({"ok": True, "state": state})

        if path == "/api/sim/stop":
            state = self.simulator.stop_sim()
            return self._send_json({"ok": True, "state": state})

        if path == "/api/sim/tick":
            steps = int(body.get("steps", 1))
            dt = float(body.get("dt", 0.5))
            state = self.simulator.tick_sim(steps=steps, dt=dt)
            return self._send_json({"ok": True, "state": state})

        if path == "/api/action":
            action = body.get("action")
            target_id = body.get("targetId")
            if action not in {"track", "evidence", "reallocate"}:
                return self._api_error(400, "action must be one of: track, evidence, reallocate")
            if not isinstance(target_id, str) or not target_id:
                return self._api_error(400, "targetId is required")
            try:
                event = self.simulator.operator_action(action, target_id)
            except ValueError as exc:
                return self._api_error(400, str(exc))
            return self._send_json({"ok": True, "event": event, "state": self.simulator.get_state()})

        if path == "/api/events":
            # Manual event ingestion (useful for integrations/tests)
            required = ["severity", "msg", "source"]
            missing = [k for k in required if not body.get(k)]
            if missing:
                return self._api_error(400, f"Missing fields: {', '.join(missing)}")
            event = self.simulator.push_event(
                severity=str(body["severity"]),
                msg=str(body["msg"]),
                source=str(body["source"]),
            )
            return self._send_json({"ok": True, "event": event}, status=201)

        if path == "/api/export":
            state = self.simulator.get_state()
            name = body.get("name") if isinstance(body.get("name"), str) else None
            path_written = self.store.save_report(state, name=name)
            return self._send_json({"ok": True, "path": str(path_written), "report": state})

        return self._api_error(404, f"Unknown API route: {path}")

    def end_headers(self) -> None:
        # Cache static assets a bit; APIs explicitly override with no-store.
        path = urlparse(self.path).path
        if not path.startswith("/api/") and self.command in {"GET", "HEAD"}:
            self.send_header("Cache-Control", f"public, max-age={self.static_cache_seconds}")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        # Quieter, consistent logs
        print(f"[spectrum-hive] {self.address_string()} - {fmt % args}")

    def close(self) -> None:
        try:
            self._record_perf()
        finally:
            super().close()


def load_scenarios(data_dir: Path) -> list[dict]:
    scenarios = []
    if data_dir.exists():
        for p in sorted(data_dir.glob("*.json")):
            try:
                data = load_json(p)
            except Exception:
                continue
            scenarios.append({
                "id": p.stem,
                "name": data.get("name", p.stem),
                "description": data.get("description", ""),
                "data": data,
            })
    return scenarios


def run_server(host: str, port: int, data_path: Path) -> None:
    scenario = load_json(data_path)
    scenarios = load_scenarios(ROOT / "data" / "scenarios")
    active_id = data_path.stem if data_path.parent.name == "scenarios" else "tactical-defense"
    if not any(s.get("id") == active_id for s in scenarios):
        scenarios.insert(0, {"id": active_id, "name": scenario.get("name", active_id), "description": scenario.get("description", ""), "data": scenario})
    simulator = SpectrumHiveSimulator(scenario, scenarios=scenarios, active_scenario_id=active_id)
    store = ReportStore(REPORTS_DIR)
    perf = PerfTracker()
    store.ensure()

    # Bind shared state to handler class (simple for demo)
    SpectrumHiveHandler.simulator = simulator
    SpectrumHiveHandler.store = store
    SpectrumHiveHandler.perf = perf
    SpectrumHiveHandler.root_dir = ROOT

    # Background drone-sensing simulation loop (server-side, batched/efficient)
    def _sim_loop():
        while True:
            try:
                state = simulator.get_state()
                sim = state.get("sim", {}) if isinstance(state, dict) else {}
                if sim.get("running"):
                    tick_hz = float(sim.get("tickHz", 2.0) or 2.0)
                    tick_hz = max(0.5, min(10.0, tick_hz))
                    simulator.tick_sim(steps=1, dt=max(0.1, 1.0 / tick_hz))
                    time.sleep(1.0 / tick_hz)
                else:
                    time.sleep(0.25)
            except Exception:
                time.sleep(0.5)

    threading.Thread(target=_sim_loop, name="sim-loop", daemon=True).start()

    server = ThreadingHTTPServer((host, port), SpectrumHiveHandler)
    print(f"Spectrum Hive backend running on http://{host}:{port}")
    print(f"Serving frontend from: {ROOT}")
    print("API: /api/health, /api/state, /api/simulate, /api/export, /api/metrics")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Spectrum Hive demo backend server")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="Path to scenario JSON")
    args = parser.parse_args()
    run_server(args.host, args.port, Path(args.data))


if __name__ == "__main__":
    main()
