# Spectrum Hive — C2 Command Console (Demo)

Interactive prototype for a **Spectrum Hive** Command & Control (C2) dashboard focused on AI-native multi-modal drone sensing and radio spectrum analytics (0–6 GHz).

This repo now includes:
- a **frontend** single-page dashboard (`index.html`)
- a small **Python backend** (`server.py` + `backend/`) that serves the UI and exposes JSON APIs
- **scripts** for running the server, triggering simulations, and exporting reports
- **scenario data** and basic backend tests

## Highlights

- Tactical dark-mode C2 layout (command bar, airspace/radar panel, RF spectrum analyzer, threat feed, resilience/ops panels)
- Animated RF spectrum view (0–6 GHz) with band markers and signal classification overlays
- Live waterfall display and clickable signal inspector
- Tri-modal fusion indicators (RF / Acoustic / Video-EO)
- Simulation controls (run/reset/pause), event filtering, and report export
- Backend API for scenario state, simulation steps, operator actions, and report storage

## Project structure

```text
.
├── index.html                 # Frontend dashboard (React + Tailwind via CDN)
├── server.py                  # Python stdlib HTTP server (static + API)
├── backend/
│   ├── __init__.py
│   ├── simulator.py           # Scenario state + simulation logic
│   └── storage.py             # Report persistence
├── data/
│   └── scenario_default.json  # Default scenario/config data
├── scripts/
│   ├── run_server.sh          # Start backend server
│   ├── simulate_event.py      # CLI for API simulation/actions
│   └── export_report.py       # CLI for server-side report export
├── tests/
│   └── test_backend.py        # Basic API tests (unittest)
└── reports/                   # Exported JSON reports (generated)
```

## Run locally (recommended: backend + frontend)

Requires Python 3.10+ (stdlib only).

```bash
./scripts/run_server.sh
# or
python3 server.py --host 127.0.0.1 --port 8765
```

Then open: <http://127.0.0.1:8765/>

## Frontend-only mode

You can also open `index.html` directly in a browser.  
Note: the demo uses CDN-hosted libraries (React/Tailwind/fonts), so an internet connection is required.

## Backend API (demo)

- `GET /api/health` — health check
- `GET /api/state` — current scenario state (includes `sim` status/stats)
- `GET /api/events?limit=50&severity=threat` — event feed
- `GET /api/signals` — signal list
- `GET /api/targets` — target list
- `GET /api/metrics` — server perf metrics (uptime/route latency)
- `GET /api/scenarios` — scenario presets
- `POST /api/scenario/load` — load preset (`{"id":"congested-ew"}`)
- `GET /api/stream` — SSE live state updates (pushes when state version changes)
- `POST /api/reset` — reset scenario
- `POST /api/mode` — set mode (`{"mode":"Congested EW"}`)
- `POST /api/simulate` — run full staged simulation
- `POST /api/simulate/step` — run a simulation step (`{"step":"next"}`)
- `POST /api/sim/start` — start continuous drone sensing simulation (`{"speed":2,"tickHz":4}`)
- `POST /api/sim/stop` — stop/pause continuous simulation
- `POST /api/sim/tick` — advance simulation manually/batched (`{"steps":10,"dt":0.5}`)
- `POST /api/action` — operator action (`{"action":"track","targetId":"T-04"}`)
- `POST /api/export` — save JSON report on server (`reports/`)

## CLI script examples

```bash
# run full simulation against local backend
python3 scripts/simulate_event.py simulate

# step-by-step
python3 scripts/simulate_event.py step --step scan
python3 scripts/simulate_event.py step --step rf

# operator action
python3 scripts/simulate_event.py action track T-04

# export server-side report
python3 scripts/export_report.py --name demo
```

## Tests

```bash
python3 -m unittest tests/test_backend.py
```

## Notes

- This is a prototype/demo for presentation purposes (not production-hardened).
- The backend stores state in memory and writes exported reports to `reports/`.
- The frontend can run standalone; the backend adds a simple integration/demo API layer.
