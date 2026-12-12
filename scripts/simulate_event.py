#!/usr/bin/env python3
"""CLI helper to trigger backend simulation actions.

Examples:
  python3 scripts/simulate_event.py --base-url http://127.0.0.1:8765 simulate
  python3 scripts/simulate_event.py --base-url http://127.0.0.1:8765 step --step rf
  python3 scripts/simulate_event.py --base-url http://127.0.0.1:8765 reset
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request


def post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("state")
    sub.add_parser("simulate")
    sub.add_parser("reset")
    step = sub.add_parser("step")
    step.add_argument("--step", default="next")
    mode = sub.add_parser("mode")
    mode.add_argument("mode", choices=["Tactical Defense", "Smart City IoT", "Congested EW"])
    action = sub.add_parser("action")
    action.add_argument("action", choices=["track", "evidence", "reallocate"])
    action.add_argument("target_id")
    sim_start = sub.add_parser("sim-start")
    sim_start.add_argument("--speed", type=float, default=1.0)
    sim_start.add_argument("--tick-hz", type=float, default=2.0)
    sub.add_parser("sim-stop")
    sim_tick = sub.add_parser("sim-tick")
    sim_tick.add_argument("--steps", type=int, default=10)
    sim_tick.add_argument("--dt", type=float, default=0.5)

    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    if args.cmd == "state":
        data = get(base + "/api/state")
    elif args.cmd == "simulate":
        data = post(base + "/api/simulate", {})
    elif args.cmd == "reset":
        data = post(base + "/api/reset", {})
    elif args.cmd == "step":
        data = post(base + "/api/simulate/step", {"step": args.step})
    elif args.cmd == "mode":
        data = post(base + "/api/mode", {"mode": args.mode})
    elif args.cmd == "action":
        data = post(base + "/api/action", {"action": args.action, "targetId": args.target_id})
    elif args.cmd == "sim-start":
        data = post(base + "/api/sim/start", {"speed": args.speed, "tickHz": args.tick_hz})
    elif args.cmd == "sim-stop":
        data = post(base + "/api/sim/stop", {})
    elif args.cmd == "sim-tick":
        data = post(base + "/api/sim/tick", {"steps": args.steps, "dt": args.dt})
    else:
        parser.error("unknown command")
        return 2

    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
