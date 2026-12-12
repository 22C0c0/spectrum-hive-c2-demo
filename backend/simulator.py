"""Core simulation/state logic for the Spectrum Hive demo backend."""

from __future__ import annotations

import copy
import random
import threading
import time
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _uid(prefix: str = "evt") -> str:
    return f"{prefix}-{int(time.time() * 1000)}-{random.randint(100, 999)}"


class SpectrumHiveSimulator:
    def __init__(self, scenario: dict[str, Any], scenarios: list[dict[str, Any]] | None = None, active_scenario_id: str = "tactical-defense"):
        self._scenario = copy.deepcopy(scenario)
        self._scenarios: dict[str, dict[str, Any]] = {}
        self._active_scenario_id = active_scenario_id
        self._state: dict[str, Any] = {}
        self._version = 0
        self._cached_state: dict[str, Any] | None = None
        self._cached_state_version = -1
        self._lock = threading.RLock()
        if scenarios:
            for item in scenarios:
                sid = str(item.get("id") or "").strip()
                if not sid:
                    continue
                self._scenarios[sid] = {
                    "id": sid,
                    "name": str(item.get("name") or sid),
                    "description": str(item.get("description") or ""),
                    "data": copy.deepcopy(item.get("data") or {}),
                }
        if not self._scenarios:
            self._scenarios[self._active_scenario_id] = {
                "id": self._active_scenario_id,
                "name": scenario.get("name", "Default Scenario"),
                "description": "Default scenario",
                "data": copy.deepcopy(scenario),
            }
        self.reset()

    @property
    def version(self) -> int:
        return self._version

    @property
    def active_scenario_id(self) -> str:
        return self._active_scenario_id

    def list_scenarios(self) -> list[dict[str, Any]]:
        items = []
        for sid, item in self._scenarios.items():
            data = item.get("data", {})
            items.append({
                "id": sid,
                "name": item.get("name", sid),
                "description": item.get("description", ""),
                "mode": data.get("mode"),
                "signalCount": len(data.get("signals", [])),
                "targetCount": len(data.get("targets", [])),
            })
        return sorted(items, key=lambda x: x["name"])

    def load_scenario(self, scenario_id: str) -> dict[str, Any]:
        with self._lock:
            if scenario_id not in self._scenarios:
                raise ValueError(f"Unknown scenario id: {scenario_id}")
            self._active_scenario_id = scenario_id
            self._scenario = copy.deepcopy(self._scenarios[scenario_id]["data"])
        return self.reset()

    def _touch(self) -> None:
        self._version += 1
        self._state["updatedAt"] = utc_now_iso()
        self._state["version"] = self._version
        self._state["scenarioId"] = self._active_scenario_id
        # invalidate cached snapshot
        self._cached_state = None
        self._cached_state_version = -1

    # --------- state ---------
    def reset(self) -> dict[str, Any]:
        with self._lock:
            base = copy.deepcopy(self._scenario)
            self._state = {
            "name": base.get("name", "Spectrum Hive Scenario"),
            "mode": base.get("mode", "Tactical Defense"),
            "alertLevel": base.get("alertLevel", "ELEVATED"),
            "metrics": base.get("metrics", {}),
            "fusion": base.get("fusion", {"rf": True, "acoustic": True, "video": True}),
            "fusionConfidence": base.get("fusionConfidence", {"rf": 94, "acoustic": 81, "video": 68, "fused": 96}),
            "signals": base.get("signals", []),
            "targets": base.get("targets", []),
            "events": base.get("events", [])[:60],
            "simCount": 0,
            "lastAction": "System initialized. Monitoring spectrum.",
            "updatedAt": utc_now_iso(),
            "version": self._version,
            "scenarioId": self._active_scenario_id,
            "sim": {
                "running": False,
                "speed": 1.0,
                "tickHz": 2.0,
                "ticks": 0,
                "tracked": 0,
                "hostile": 0,
                "lastTickMs": 0.0,
            },
        }
            self._ensure_target_dynamics()
            self._touch()
            self.push_event("ok", "Scenario reset. Baseline monitoring restored across 0–6 GHz.", "SYSTEM")
            return self.get_state()

    def get_state(self) -> dict[str, Any]:
        # Return a cached deep copy snapshot for the current version to reduce work on repeated reads.
        with self._lock:
            if self._cached_state is None or self._cached_state_version != self._version:
                self._cached_state = copy.deepcopy(self._state)
                self._cached_state_version = self._version
            return copy.deepcopy(self._cached_state)

    # --------- events ---------
    def push_event(self, severity: str, msg: str, source: str) -> dict[str, Any]:
        with self._lock:
            allowed = {"info", "ok", "warn", "threat"}
            sev = severity if severity in allowed else "info"
            event = {"id": _uid("evt"), "ts": utc_now_iso(), "severity": sev, "msg": msg, "source": source}
            events = self._state.setdefault("events", [])
            events.insert(0, event)
            if len(events) > 100:
                del events[100:]
            self._state["lastAction"] = msg
            self._touch()
            return copy.deepcopy(event)

    def get_events(self, limit: int = 50, severity: str | None = None) -> list[dict[str, Any]]:
        limit = max(1, min(200, int(limit)))
        with self._lock:
            events = list(self._state.get("events", []))
            if severity:
                events = [e for e in events if e.get("severity") == severity]
            return copy.deepcopy(events[:limit])

    # --------- mode / actions ---------
    def set_mode(self, mode: str) -> dict[str, Any]:
        allowed = {"Tactical Defense", "Smart City IoT", "Congested EW"}
        if mode not in allowed:
            raise ValueError(f"Unsupported mode: {mode}")
        with self._lock:
            self._state["mode"] = mode
            metrics = self._state.setdefault("metrics", {})
            if mode == "Congested EW":
                metrics["channelEff"] = 91.8
                metrics["jammingStatus"] = "Ready"
                self._state["alertLevel"] = "ELEVATED"
                msg = ("warn", "Mode set to Congested EW: dense emitter environment expected. Jamming mitigation on standby.", "OPERATOR")
            elif mode == "Smart City IoT":
                metrics["channelEff"] = 97.4
                metrics["jammingStatus"] = "Ready"
                if self._state.get("alertLevel") == "HIGH":
                    self._state["alertLevel"] = "ELEVATED"
                msg = ("info", "Mode set to Smart City IoT: prioritizing ISM/LoRa/Wi-Fi classification and coexistence.", "OPERATOR")
            else:
                metrics["channelEff"] = 96.2
                metrics["jammingStatus"] = "Ready"
                msg = ("info", "Mode set to Tactical Defense: full-spectrum threat monitoring prioritized.", "OPERATOR")
            self._touch()
        self.push_event(*msg)
        return self.get_state()

    def operator_action(self, action: str, target_id: str) -> dict[str, Any]:
        with self._lock:
            target = next((t for t in self._state.get("targets", []) if t.get("id") == target_id), None)
            if not target:
                raise ValueError(f"Unknown targetId: {target_id}")

            if action == "track":
                return self.push_event("info", f"Track lock engaged on {target_id} ({target.get('label','target')}). EO gimbal and RF bearing tracker slaved to target.", "OPERATOR")
            if action == "evidence":
                case = f"SH-{str(int(time.time()))[-6:]}"
                return self.push_event("ok", f"Evidence package logged for {target_id}: RF IQ snapshot, acoustic signature, EO frame capture. Case #{case}.", "OPERATOR")
            if action == "reallocate":
                metrics = self._state.setdefault("metrics", {})
                metrics["channelEff"] = max(88.0, float(metrics.get("channelEff", 95.0)) - 1.2)
                metrics["reallocated"] = int(metrics.get("reallocated", 0)) + 1
                metrics["jammingStatus"] = "Fallback Engaged"
                evt = self.push_event("warn", "Adaptive fallback executed: command links reallocated away from 2.4 GHz interference. Channel efficiency rebalancing...", "ORCHESTRATOR")
                # Complete the fallback immediately in backend "step" mode for simplicity.
                metrics["channelEff"] = 97.8
                metrics["jammingStatus"] = "Ready"
                self.push_event("ok", "Channel reallocation complete. Clean spectrum window secured at 5.18 GHz. Efficiency restored.", "ORCHESTRATOR")
                return evt

        raise ValueError("Unsupported action")

    # --------- drone sensing simulation (continuous) ---------
    def _ensure_target_dynamics(self) -> None:
        targets = self._state.setdefault("targets", [])
        for t in targets:
            # deterministic-ish per-target defaults without changing scenario meaning
            seed = sum(ord(c) for c in str(t.get("id", "T"))) % 17
            t.setdefault("vx", (0.008 + seed * 0.0005) * (1 if seed % 2 == 0 else -1))
            t.setdefault("vy", (0.006 + seed * 0.0003) * (1 if seed % 3 == 0 else -1))
            t.setdefault("heading", float(t.get("angle", 0)))
            t.setdefault("trackState", "TRACKED")
            t.setdefault("lastSeen", utc_now_iso())

    def start_sim(self, speed: float = 1.0, tick_hz: float = 2.0) -> dict[str, Any]:
        with self._lock:
            sim = self._state.setdefault("sim", {})
            sim["running"] = True
            sim["speed"] = max(0.2, min(5.0, float(speed)))
            sim["tickHz"] = max(0.5, min(10.0, float(tick_hz)))
            self._ensure_target_dynamics()
            self.push_event("info", f"Drone sensing simulation started (speed {sim['speed']:.1f}x, {sim['tickHz']:.1f} Hz).", "ORCHESTRATOR")
            return self.get_state()

    def stop_sim(self) -> dict[str, Any]:
        with self._lock:
            sim = self._state.setdefault("sim", {})
            sim["running"] = False
            self.push_event("ok", "Drone sensing simulation paused.", "ORCHESTRATOR")
            return self.get_state()

    def tick_sim(self, steps: int = 1, dt: float = 0.5) -> dict[str, Any]:
        """Advance simulation by N steps (server-side, fast and deterministic enough for demo)."""
        t0 = time.perf_counter()
        steps = max(1, min(200, int(steps)))
        dt = max(0.05, min(2.0, float(dt)))
        events_added = 0
        with self._lock:
            sim = self._state.setdefault("sim", {})
            speed = float(sim.get("speed", 1.0))
            targets = self._state.setdefault("targets", [])
            self._ensure_target_dynamics()
            for _ in range(steps):
                sim["ticks"] = int(sim.get("ticks", 0)) + 1
                for t in targets:
                    # Polar motion + slight radial drift to keep targets on radar
                    angle = float(t.get("angle", 0.0))
                    radius = float(t.get("radius", 0.5))
                    ang_vel = (float(t.get("vx", 0.01)) * 180.0) * dt * speed  # scaled to degrees
                    rad_vel = float(t.get("vy", 0.005)) * dt * speed
                    # Hostile targets move a bit more aggressively
                    if t.get("type") == "hostile":
                        ang_vel *= 1.6
                        rad_vel *= 1.4
                    angle = (angle + ang_vel) % 360.0
                    radius = radius + rad_vel
                    if radius < 0.18 or radius > 0.92:
                        t["vy"] = -float(t.get("vy", 0.005))
                        radius = max(0.18, min(0.92, radius))
                    t["angle"] = round(angle, 2)
                    t["radius"] = round(radius, 4)
                    t["bearing"] = f"{int(angle)%360:03d}°"
                    # Telemetry drift (lightweight)
                    if "alt" in t:
                        try:
                            alt_m = float(str(t["alt"]).split()[0])
                            alt_m = max(30.0, min(220.0, alt_m + (random.random() - 0.5) * 2.0 * speed))
                            t["alt"] = f"{alt_m:.0f} m"
                        except Exception:
                            pass
                    if "vel" in t:
                        try:
                            vel = float(str(t["vel"]).split()[0])
                            vel = max(0.0, min(30.0, vel + (random.random() - 0.5) * 0.6 * speed))
                            t["vel"] = f"{vel:.1f} m/s"
                        except Exception:
                            pass
                    # Confidence evolves slightly
                    conf = float(t.get("conf", 0.7))
                    conf = max(0.45, min(0.99, conf + (random.random() - 0.5) * 0.01))
                    t["conf"] = round(conf, 3)
                    t["lastSeen"] = utc_now_iso()

                # occasional sensing event (not every tick) to limit noise
                if sim["ticks"] % 4 == 0 and targets:
                    pick = targets[sim["ticks"] % len(targets)]
                    sev = "threat" if pick.get("type") == "hostile" else ("warn" if pick.get("type") == "unknown" else "info")
                    msg = f"Track update {pick.get('id')} {pick.get('label')}: bearing {pick.get('bearing')}, range {(float(pick.get('radius',0.5))*2):.2f} km, conf {int(float(pick.get('conf',0))*100)}%."
                    self.push_event(sev, msg, "SENSOR FUSION")
                    events_added += 1

            # summary metrics
            sim["tracked"] = len(targets)
            sim["hostile"] = sum(1 for t in targets if t.get("type") == "hostile")
            sim["lastTickMs"] = round((time.perf_counter() - t0) * 1000, 3)
            sim["running"] = bool(sim.get("running", False))
            self._touch()
        return self.get_state()

    # --------- simulation ---------
    def run_step(self, step: str) -> dict[str, Any]:
        steps = {
            "scan": self._step_scan,
            "rf": self._step_rf,
            "classify": self._step_classify,
            "acoustic": self._step_acoustic,
            "video": self._step_video,
            "confirm": self._step_confirm,
        }
        if step == "next":
            order = ["scan", "rf", "classify", "acoustic", "video", "confirm"]
            # pick next based on whether threat exists/confirmed
            has_threat = any(s.get("id") == "threat-sim" for s in self._state.get("signals", []))
            has_target = any(t.get("id") == "T-04" for t in self._state.get("targets", []))
            if not has_threat:
                step = "scan" if self._state.get("simCount", 0) == 0 else "rf"
            elif not has_target:
                # progress through mid stages
                conf = self._state.get("fusionConfidence", {})
                if conf.get("acoustic", 0) < 90:
                    step = "acoustic"
                else:
                    step = "video"
            elif self._state.get("alertLevel") != "HIGH":
                step = "confirm"
            else:
                step = "confirm"
            # But prefer deterministic first-run sequence
            if self._state.get("simCount", 0) == 0 and not has_threat:
                step = "scan"
        if step not in steps:
            raise ValueError(f"Unknown step: {step}")
        return steps[step]()

    def run_full_simulation(self) -> dict[str, Any]:
        # Deterministic full sequence for demos/tests
        self._step_scan()
        self._step_rf()
        self._step_classify()
        self._step_acoustic()
        self._step_video()
        self._step_confirm()
        return self.get_state()

    def _ensure_threat_signal(self, *, power: float, snr: float, protocol: str) -> None:
        signals = self._state.setdefault("signals", [])
        existing = next((s for s in signals if s.get("id") == "threat-sim"), None)
        payload = {
            "id": "threat-sim",
            "freq": 2.462,
            "bw": 0.06,
            "power": power,
            "protocol": protocol,
            "snr": snr,
            "type": "threat",
            "modulation": "FHSS / GFSK (inferred)",
            "note": "Frequency-hopping pattern inconsistent with registered Wi-Fi emitters. Burst cadence matches common UAV command link profile. Tri-modal confirmation in progress.",
        }
        if existing:
            existing.update(payload)
        else:
            signals.append(payload)

    def _ensure_threat_target(self, *, radius: float, conf: float, vel: str, alt: str = "118 m", bearing: str = "048°") -> None:
        targets = self._state.setdefault("targets", [])
        existing = next((t for t in targets if t.get("id") == "T-04"), None)
        payload = {
            "id": "T-04",
            "label": "HOSTILE UAS (SIM)",
            "angle": 48,
            "radius": radius,
            "type": "hostile",
            "alt": alt,
            "vel": vel,
            "bearing": bearing,
            "conf": conf,
        }
        if existing:
            existing.update(payload)
        else:
            targets.insert(0, payload)

    def _step_scan(self) -> dict[str, Any]:
        self._state["simCount"] = int(self._state.get("simCount", 0)) + 1
        event = self.push_event("info", "Live scan simulation initiated. Sweeping 0–6 GHz, correlating tri-modal sensors...", "ORCHESTRATOR")
        return {"step": "scan", "event": event}

    def _step_rf(self) -> dict[str, Any]:
        self._ensure_threat_signal(power=-58, snr=22.1, protocol="Unclassified FHSS Burst")
        event = self.push_event("warn", "Anomalous FHSS burst detected at 2.462 GHz. Bandwidth ~60 MHz. Not matching known Wi-Fi AP signature.", "RF SENSOR")
        return {"step": "rf", "event": event}

    def _step_classify(self) -> dict[str, Any]:
        self._ensure_threat_signal(power=-38, snr=41.7, protocol="Unknown FHSS Drone C2 Link")
        self._state.setdefault("fusionConfidence", {}).update({"rf": 97, "fused": 91.4})
        event = self.push_event("warn", "RF classification updated: pattern consistent with UAV C2 frequency-hopping link (2.400–2.483 GHz). SNR 41.7 dB.", "AI CORE")
        return {"step": "classify", "event": event}

    def _step_acoustic(self) -> dict[str, Any]:
        self._state.setdefault("fusionConfidence", {}).update({"acoustic": 93, "fused": 96.8})
        event = self.push_event("ok", "Acoustic array confirms micro-Doppler rotor signature (quad-rotor profile). Bearing 052°, range ~0.84 km.", "ACOUSTIC")
        return {"step": "acoustic", "event": event}

    def _step_video(self) -> dict[str, Any]:
        self._ensure_threat_target(radius=0.40, conf=0.98, vel="16.8 m/s", alt="112 m", bearing="049°")
        self._state.setdefault("fusionConfidence", {}).update({"video": 89, "fused": 98.7})
        event = self.push_event("threat", "EO/IR camera confirms visual contact: small quadcopter, no transponder. Track T-04 created.", "VIDEO/EO")
        return {"step": "video", "event": event}

    def _step_confirm(self) -> dict[str, Any]:
        self._state["alertLevel"] = "HIGH"
        self._state.setdefault("metrics", {})["falseAlarmSuppression"] = 99.1
        self._state.setdefault("fusionConfidence", {})["fused"] = 98.7
        event = self.push_event("threat", "TRI-MODAL CONFIRMATION: Unauthorized UAV (T-04). RF+Acoustic+Video fused confidence 98.7%. Operator action required.", "AI CORE")
        return {"step": "confirm", "event": event}
