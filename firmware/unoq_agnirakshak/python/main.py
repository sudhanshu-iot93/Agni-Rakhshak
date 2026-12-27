"""Project AgniRakshak (GITACVPS004) — Arduino UNO Q Linux MPU Orchestrator.

Runs on Arduino UNO Q Debian Linux (via Arduino App Lab) or on any PC with `--simulate`.
Exposes:
  - FastAPI REST + WebSocket server (:8000) for React Web & Flutter Android/Windows apps
  - Arduino RouterBridge RPC polling/control for the STM32U585 MCU
  - Edge Impulse + OpenCV vision & multi-sensor fusion state machine
  - Dual-sync to Firebase Realtime Database & UNO R4 WiFi Emergency Desk Beacon
"""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import math
import os
import socket
import time
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import requests
import uvicorn

from ai_engine import AgniAIEngine
from config import AppConfig
from localization import LocalizationTracker
from storage import LogStorage

try:
    from arduino.app_utils import Bridge as RouterBridge

    BRIDGE_AVAILABLE = True
except ImportError:
    RouterBridge = None
    BRIDGE_AVAILABLE = False


class CommandRequest(BaseModel):
    action: str
    value: str | None = None
    left_pwm: int | None = None
    right_pwm: int | None = None
    pan_deg: int | None = None
    auto_sweep: bool | None = None
    firebase_db_url: str | None = None
    beacon_host: str | None = None


class SimHazardRequest(BaseModel):
    hazard: str = "fire"  # "fire", "smoke", "ir_test", "heat_test", "clear"


class RoverSimulator:
    """Realistic 4-zone autonomous waypoint patrol simulator for dry runs."""

    WAYPOINTS = [(1.0, 0.75), (3.0, 0.75), (3.0, 2.25), (1.0, 2.25)]

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self.x = 0.65
        self.y = 0.65
        self.yaw = 15.0
        self.wp_idx = 1
        self.hazard_mode = "clear"
        self.manual_left = 0
        self.manual_right = 0
        self.pan_deg = 90
        self.auto_sweep = True
        self._tick = 0
        self._smolder_ticks = 0
        self._scan_bins = [120.0] * 7

    def _raycast_wall(self, angle_deg: float) -> float:
        rad = math.radians(angle_deg)
        dx, dy = math.cos(rad), math.sin(rad)
        dists = []
        if dx > 1e-3:
            dists.append((self._cfg.arena_width_m - self.x) / dx)
        elif dx < -1e-3:
            dists.append((0.0 - self.x) / dx)
        if dy > 1e-3:
            dists.append((self._cfg.arena_height_m - self.y) / dy)
        elif dy < -1e-3:
            dists.append((0.0 - self.y) / dy)
        m = min([d for d in dists if d > 0], default=1.5)
        return round(max(18.0, min(180.0, m * 100.0)), 1)

    def step(self, mode: str, dt: float) -> dict[str, Any]:
        self._tick += 1
        left_pwm, right_pwm = 0, 0
        if mode == "PATROL":
            tx, ty = self.WAYPOINTS[self.wp_idx]
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            if dist < 0.25:
                self.wp_idx = (self.wp_idx + 1) % len(self.WAYPOINTS)
                tx, ty = self.WAYPOINTS[self.wp_idx]
                dx, dy = tx - self.x, ty - self.y

            target_yaw = math.degrees(math.atan2(dy, dx))
            err = ((target_yaw - self.yaw + 180.0) % 360.0) - 180.0
            turn_cmd = max(-75.0, min(75.0, err * 1.4))
            self.yaw = ((self.yaw + turn_cmd * dt + 180.0) % 360.0) - 180.0
            base_spd = 155 if abs(err) < 35 else 105
            left_pwm = int(max(-200, min(200, base_spd - err * 0.6)))
            right_pwm = int(max(-200, min(200, base_spd + err * 0.6)))

            rad = math.radians(self.yaw)
            speed_mps = 0.34 if abs(err) < 35 else 0.14
            self.x = max(0.3, min(self._cfg.arena_width_m - 0.3, self.x + speed_mps * dt * math.cos(rad)))
            self.y = max(0.3, min(self._cfg.arena_height_m - 0.3, self.y + speed_mps * dt * math.sin(rad)))
        elif mode == "MANUAL":
            left_pwm, right_pwm = self.manual_left, self.manual_right
            avg = (left_pwm + right_pwm) * 0.5 / 255.0
            diff = (right_pwm - left_pwm) / 255.0
            self.yaw = ((self.yaw + diff * 80.0 * dt + 180.0) % 360.0) - 180.0
            rad = math.radians(self.yaw)
            self.x = max(0.2, min(self._cfg.arena_width_m - 0.2, self.x + avg * 0.35 * dt * math.cos(rad)))
            self.y = max(0.2, min(self._cfg.arena_height_m - 0.2, self.y + avg * 0.35 * dt * math.sin(rad)))

        # Baseline clean air readings with realistic gentle jitter
        jitter = math.sin(self._tick * 0.3) * 0.03
        pm25 = 18.0 + abs(jitter) * 80.0
        mq2_v = self._cfg.mq2_baseline_v + jitter
        mq135_v = self._cfg.mq135_baseline_v - jitter * 0.6
        flame = 0.03
        temp_c = 27.2 + jitter * 4.0
        humidity = 51.5

        if self.hazard_mode == "fire":
            pm25 = 265.0 + jitter * 120.0
            mq2_v = 1.98 + jitter
            mq135_v = 1.72 + jitter
            flame = 0.86
            temp_c = 46.8
        elif self.hazard_mode == "smoke":
            pm25 = 240.0 + jitter * 100.0
            mq2_v = 1.85 + jitter
            mq135_v = 1.65 + jitter
            flame = 0.14
            temp_c = 34.5
        elif self.hazard_mode == "ir_test":
            flame = 0.88
        elif self.hazard_mode in ("heat_test", "thermal"):
            temp_c = 46.2
            mq2_v = 1.02
        elif self.hazard_mode == "smolder_test":
            self._smolder_ticks += 1
            pm25 = min(185.0, 26.0 + self._smolder_ticks * 8.5)
            mq2_v = min(1.55, self._cfg.mq2_baseline_v + self._smolder_ticks * 0.06)
            temp_c = min(35.0, 27.5 + self._smolder_ticks * 0.3)
        else:
            self._smolder_ticks = 0

        if mode == "PATROL" and self.auto_sweep:
            self.pan_deg = int(90 + 55 * math.sin(self._tick * 0.22))

        bin_idx = max(0, min(6, (self.pan_deg - 35) // 16))
        scan_angle = self.yaw + (self.pan_deg - 90)
        measured_cm = self._raycast_wall(scan_angle)
        self._scan_bins[bin_idx] = measured_cm

        fn, fe, fs, fw = flame, 0.02, 0.02, 0.02
        fdir = "N"
        if self.hazard_mode == "fire":
            fe = 0.78
            fdir = "N"

        return {
            "x": self.x,
            "y": self.y,
            "yaw": self.yaw,
            "pm25": pm25,
            "mq2_v": mq2_v,
            "mq135_v": mq135_v,
            "flame": flame,
            "fn": fn,
            "fe": fe,
            "fs": fs,
            "fw": fw,
            "fdir": fdir,
            "temp_c": temp_c,
            "hum": humidity,
            "obj_c": round(temp_c + (24.0 if self.hazard_mode in ("fire", "heat_test") else 0.6), 1),
            "us_cm": measured_cm,
            "scan": list(self._scan_bins),
            "pan": self.pan_deg,
            "wp": self.wp_idx + 1,
            "vbat": 11.95,
            "lpwm": left_pwm,
            "rpwm": right_pwm,
            "imu": 1,
        }


class AgniRakshakRuntime:
    """Core runtime tying Bridge/Sim, AI fusion, Firebase, Beacon, and WebSockets."""

    MODE_MAP = {"IDLE": 0, "PATROL": 1, "MANUAL": 2, "VERIFY": 3, "CONFIRMED_ALERT": 4}

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg
        self.storage = LogStorage(cfg.db_path)
        self.loc = LocalizationTracker(cfg)
        self.ai = AgniAIEngine(cfg)
        self.sim = RoverSimulator(cfg)

        self.requested_mode = "PATROL" if cfg.auto_start_patrol else "IDLE"
        self.beacon_siren_active = False
        self.beacon_silenced = False
        self.last_ack_by = ""
        self.pump_active = False
        self.aruco_resets = 0
        self.last_aruco_id: int | None = None
        self._last_aruco_ts = 0.0

        self.clients: set[WebSocket] = set()
        self.latest_state: dict[str, Any] = {}
        self.mcu_connected: bool = False
        self._learned_host_ip: str = ""
        self.lan_ip: str = self._detect_lan_ip()
        self._last_ip_push_ts: float = 0.0
        self._last_log_db_ts = 0.0
        self._last_firebase_ts = 0.0
        self._last_cmd_poll_ts = 0.0
        self._last_step_ts = time.time()

    @staticmethod
    def _detect_lan_ip() -> str:
        env_ip = os.getenv("AGNI_HOST_IP", "").strip()
        if env_ip:
            return env_ip
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
        return "unoq-local"

    @staticmethod
    def _parse_mcu_payload(raw: Any) -> dict[str, Any] | None:
        if isinstance(raw, dict):
            return raw
        if not isinstance(raw, str):
            return None
        txt = raw.strip()
        if not txt:
            return None
        if txt.startswith("{"):
            return json.loads(txt)
        if txt.startswith("v2,"):
            p = txt.split(",")
            if len(p) >= 33:
                return {
                    "mode": int(float(p[1])),
                    "x": float(p[2]),
                    "y": float(p[3]),
                    "yaw": float(p[4]),
                    "pm25": float(p[5]),
                    "mq2_v": float(p[6]),
                    "mq135_v": float(p[7]),
                    "mq2_b": float(p[8]),
                    "mq135_b": float(p[9]),
                    "flame": float(p[10]),
                    "fn": float(p[11]),
                    "fe": float(p[12]),
                    "fs": float(p[13]),
                    "fw": float(p[14]),
                    "fdir": (p[15] or "N")[0],
                    "temp_c": float(p[16]),
                    "hum": float(p[17]),
                    "obj_c": float(p[18]),
                    "us_cm": float(p[19]),
                    "pan": int(float(p[20])),
                    "wp": int(float(p[21])),
                    "scan": [float(p[i]) for i in range(22, 29)],
                    "vbat": float(p[29]),
                    "lpwm": int(float(p[30])),
                    "rpwm": int(float(p[31])),
                    "imu": int(float(p[32])),
                }
        return None

    def _call_mcu_telemetry(self) -> dict[str, Any] | None:
        if self.cfg.simulate or not BRIDGE_AVAILABLE:
            return None
        try:
            raw = RouterBridge.call("get_telemetry")
            return self._parse_mcu_payload(raw)
        except Exception:
            return None

    def _push_lan_ip_to_mcu(self, force: bool = False) -> None:
        if self.cfg.simulate or not BRIDGE_AVAILABLE:
            return
        now = time.time()
        if not force and (now - self._last_ip_push_ts) < 15.0:
            return
        self._last_ip_push_ts = now
        self.lan_ip = self._learned_host_ip or self._detect_lan_ip()
        try:
            RouterBridge.call("set_ip", self.lan_ip)
        except Exception:
            pass

    def _send_mcu_mode(self, mode_name: str) -> None:
        if self.cfg.simulate or not BRIDGE_AVAILABLE:
            return
        try:
            RouterBridge.call("set_mode", self.MODE_MAP.get(mode_name, 0))
        except Exception:
            pass

    def _send_mcu_alert(self, active: bool, level: int = 1) -> None:
        if self.cfg.simulate or not BRIDGE_AVAILABLE:
            return
        try:
            RouterBridge.call("set_alert", 1 if active else 0, level)
        except Exception:
            pass

    def _push_beacon(self, active: bool, summary: str = "", zone: str = "") -> None:
        if not self.cfg.beacon_host:
            return
        url = f"http://{self.cfg.beacon_host}/{'alert' if active else 'clear'}"
        try:
            requests.post(
                url,
                json={"active": active, "summary": summary, "zone": zone},
                timeout=1.2,
            )
        except Exception:
            pass

    def _sync_firebase_live(self, state: dict[str, Any]) -> None:
        if not self.cfg.firebase_db_url:
            return
        try:
            requests.put(
                f"{self.cfg.firebase_db_url}/agnirakshak/live.json",
                json=state,
                timeout=1.5,
            )
        except Exception:
            pass

    def _push_firebase_alert(self, alert_obj: dict[str, Any]) -> None:
        if not self.cfg.firebase_db_url:
            return
        try:
            requests.post(
                f"{self.cfg.firebase_db_url}/agnirakshak/alerts.json",
                json=alert_obj,
                timeout=1.5,
            )
        except Exception:
            pass

    def _poll_firebase_commands(self) -> None:
        if not self.cfg.firebase_db_url:
            return
        try:
            res = requests.get(
                f"{self.cfg.firebase_db_url}/agnirakshak/commands.json", timeout=1.2
            )
            if res.status_code != 200 or not res.json():
                return
            cmds = res.json()
            if cmds.get("silence_siren"):
                self.handle_command(CommandRequest(action="silence_beacon"))
                requests.patch(
                    f"{self.cfg.firebase_db_url}/agnirakshak/commands.json",
                    json={"silence_siren": False},
                    timeout=1.0,
                )
            elif cmds.get("beacon_siren") and not self.beacon_siren_active:
                self.handle_command(CommandRequest(action="trigger_beacon"))
        except Exception:
            pass

    def handle_command(self, cmd: CommandRequest) -> dict[str, Any]:
        action = cmd.action.lower()
        if action == "patrol":
            self.requested_mode = "PATROL"
            self.ai.clear_alert()
            self._send_mcu_mode("PATROL")
            self._send_mcu_alert(False, 0)
        elif action == "pause":
            self.requested_mode = "IDLE"
            self.ai.state = "IDLE"
            self._send_mcu_mode("IDLE")
        elif action == "manual_move":
            self.requested_mode = "MANUAL"
            self.ai.state = "MANUAL"
            l_pwm = cmd.left_pwm or 0
            r_pwm = cmd.right_pwm or 0
            self.sim.manual_left = l_pwm
            self.sim.manual_right = r_pwm
            self._send_mcu_mode("MANUAL")
            if not self.cfg.simulate and BRIDGE_AVAILABLE:
                try:
                    RouterBridge.call("set_drive", l_pwm, r_pwm)
                except Exception:
                    pass
        elif action == "trigger_beacon":
            self.beacon_siren_active = True
            self.beacon_silenced = False
            self._send_mcu_alert(True, 2)
            self._push_beacon(True, "Manual Emergency Siren Activated", "All Zones")
        elif action == "silence_beacon":
            self.beacon_siren_active = False
            self.beacon_silenced = True
            self.last_ack_by = cmd.value or "Operator"
            self._send_mcu_alert(False, 0)
            self._push_beacon(False, "Silenced by Operator", "")
        elif action == "acknowledge":
            self.beacon_siren_active = False
            self.beacon_silenced = False
            self.last_ack_by = cmd.value or "Operator"
            self.sim.hazard_mode = "clear"
            self.ai.clear_alert()
            self.requested_mode = "PATROL"
            self._send_mcu_alert(False, 0)
            self._send_mcu_mode("PATROL")
            self._push_beacon(False, "Alert Acknowledged", "")
        elif action == "reset_pose":
            self.loc.reset()
            self.sim.x, self.sim.y, self.sim.yaw = 0.5, 0.5, 0.0
            if not self.cfg.simulate and BRIDGE_AVAILABLE:
                try:
                    RouterBridge.call("reset_pose")
                except Exception:
                    pass
        elif action == "dry_pump":
            self.pump_active = not self.pump_active
            if not self.cfg.simulate and BRIDGE_AVAILABLE:
                try:
                    RouterBridge.call("set_pump", 1 if self.pump_active else 0)
                except Exception:
                    pass
        elif action == "set_pan":
            if cmd.pan_deg is not None:
                self.sim.pan_deg = max(0, min(180, cmd.pan_deg))
            if cmd.auto_sweep is not None:
                self.sim.auto_sweep = cmd.auto_sweep
            if self.latest_state and "motors" in self.latest_state:
                self.latest_state["motors"]["pan_deg"] = self.sim.pan_deg
                self.latest_state["motors"]["auto_sweep"] = self.sim.auto_sweep
            if not self.cfg.simulate and BRIDGE_AVAILABLE:
                try:
                    RouterBridge.call(
                        "set_pan",
                        self.sim.pan_deg,
                        1 if self.sim.auto_sweep else 0,
                    )
                except Exception:
                    pass
        elif action == "update_settings":
            if cmd.firebase_db_url is not None:
                self.cfg.firebase_db_url = cmd.firebase_db_url.rstrip("/")
            if cmd.beacon_host is not None:
                self.cfg.beacon_host = cmd.beacon_host.strip()

        return {"ok": True, "action": action, "mode": self.requested_mode}

    def step_once(self) -> dict[str, Any]:
        now = time.time()
        dt = max(0.05, min(0.5, now - self._last_step_ts))
        self._last_step_ts = now

        raw = self._call_mcu_telemetry()
        self.mcu_connected = raw is not None
        mcu_warming_up = bool(raw is not None and raw.get("mode") == 5)
        if self.mcu_connected:
            self._push_lan_ip_to_mcu()
        if raw is None:
            raw = self.sim.step(self.ai.state if self.ai.state != "IDLE" else self.requested_mode, dt)

        mq2_base = max(0.1, float(raw.get("mq2_b", self.cfg.mq2_baseline_v)))
        mq135_base = max(0.1, float(raw.get("mq135_b", self.cfg.mq135_baseline_v)))
        mq2_ratio = round(raw["mq2_v"] / mq2_base, 2)
        mq135_ratio = round(raw["mq135_v"] / mq135_base, 2)

        sensors = {
            "pm25": round(raw["pm25"], 1),
            "mq2_v": round(raw["mq2_v"], 2),
            "mq2_ratio": mq2_ratio,
            "mq135_v": round(raw["mq135_v"], 2),
            "mq135_ratio": mq135_ratio,
            "flame": round(raw["flame"], 3),
            "flame_dirs": {
                "N": round(raw.get("fn", raw["flame"]), 2),
                "E": round(raw.get("fe", 0.0), 2),
                "S": round(raw.get("fs", 0.0), 2),
                "W": round(raw.get("fw", 0.0), 2),
                "dominant": raw.get("fdir", "N"),
            },
            "temp_c": round(raw["temp_c"], 2),
            "humidity": round(raw["hum"], 1),
            "obj_temp_c": round(float(raw.get("obj_c", -99.0)), 1),
            "ultrasonic_cm": round(raw["us_cm"], 1),
            "battery_v": round(raw["vbat"], 2),
        }

        self.ai.set_sim_fire(self.sim.hazard_mode == "fire")
        vision = self.ai.get_latest_vision()
        if vision.get("source") == "initializing":
            vision = self.ai.analyze_camera(sim_fire=(self.sim.hazard_mode == "fire"))

        # ArUco Visual Landmark Drift Reset (Level 3 accuracy)
        aruco_hit = vision.get("aruco_hit")
        if aruco_hit and (now - self._last_aruco_ts) > 4.0:
            self._last_aruco_ts = now
            self.aruco_resets += 1
            self.last_aruco_id = aruco_hit["id"]
            raw["x"], raw["y"], raw["yaw"] = aruco_hit["x"], aruco_hit["y"], aruco_hit["yaw"]
            if not self.cfg.simulate and BRIDGE_AVAILABLE:
                try:
                    RouterBridge.call("set_pose", aruco_hit["x"], aruco_hit["y"], aruco_hit["yaw"])
                except Exception:
                    pass

        fusion = self.ai.evaluate_fusion(sensors, vision, "WARMUP" if mcu_warming_up else self.requested_mode)
        pose = self.loc.update_pose(raw["x"], raw["y"], raw["yaw"])
        rate_of_rise = fusion.get("rate_of_rise", {})
        triage = fusion.get("triage", {})

        # Sync state down to MCU cleanly
        if not mcu_warming_up and fusion["state"] in ("VERIFY", "CONFIRMED_ALERT"):
            self._send_mcu_mode(fusion["state"])

        if fusion.get("newly_cleared"):
            self.beacon_siren_active = False
            self._send_mcu_alert(False, 0)
            self._send_mcu_mode(self.requested_mode)
            self._push_beacon(False, "Hazard cleared; autonomous patrol resumed", pose["zone"])
            self.storage.record_event(
                event_type="CLEARED",
                hazard_type="RESOLVED",
                triage_category="SAFE",
                zone=pose["zone"],
                x=pose["x"],
                y=pose["y"],
                confidence=fusion["confidence"],
                pm25=sensors["pm25"],
                mq2_ratio=mq2_ratio,
                mq135_ratio=mq135_ratio,
                flame=sensors["flame"],
                temp_c=sensors["temp_c"],
                summary=f"Conditions normalized in {pose['zone']}. Rover resumed autonomous patrol.",
            )

        if fusion["newly_confirmed"]:
            brief = self.ai.advisor.generate_responder_brief(
                fusion["hazard_type"], pose["zone"], sensors, rate_of_rise
            )
            self.loc.add_hazard_pin(
                x=pose["x"],
                y=pose["y"],
                hazard_type=fusion["hazard_type"],
                confidence=fusion["confidence"],
                summary=brief,
            )
            event_obj = self.storage.record_event(
                event_type="ALERT",
                hazard_type=fusion["hazard_type"],
                triage_category=triage.get("category", ""),
                zone=pose["zone"],
                x=pose["x"],
                y=pose["y"],
                confidence=fusion["confidence"],
                pm25=sensors["pm25"],
                mq2_ratio=mq2_ratio,
                mq135_ratio=mq135_ratio,
                flame=sensors["flame"],
                temp_c=sensors["temp_c"],
                summary=brief,
                snapshot_bytes=self.ai.get_latest_jpeg(),
            )
            self.beacon_siren_active = True
            self.beacon_silenced = False
            self._send_mcu_alert(True, 2)
            self._push_beacon(True, brief, pose["zone"])
            self._push_firebase_alert(event_obj)

        scan_angles = [35, 53, 71, 89, 107, 125, 143]
        raw_scan = raw.get("scan") or [sensors["ultrasonic_cm"]] * 7
        sonar_scan = [
            {"angle": scan_angles[i], "cm": round(float(raw_scan[i]), 1)}
            for i in range(min(7, len(raw_scan)))
        ]

        payload = {
            "timestamp": round(now, 2),
            "simulated": self.cfg.simulate or not self.mcu_connected,
            "mcu_connected": self.mcu_connected,
            "camera_device": self.ai.camera_device_label,
            "lan_ip": self.lan_ip,
            "state": fusion["state"],
            "hazard_level": fusion["hazard_level"],
            "hazard_type": fusion["hazard_type"],
            "confidence": fusion["confidence"],
            "active_modalities": fusion["active_modalities"],
            "pose": {
                **pose,
                "aruco_resets": self.aruco_resets,
                "last_aruco_id": self.last_aruco_id,
            },
            "sonar_scan": sonar_scan,
            "hazards": self.loc.hazards,
            "sensors": sensors,
            "rate_of_rise": rate_of_rise,
            "motors": {
                "left_pwm": raw["lpwm"],
                "right_pwm": raw["rpwm"],
                "pan_deg": raw.get("pan", self.sim.pan_deg),
                "auto_sweep": self.sim.auto_sweep,
                "waypoint": raw.get("wp", self.sim.wp_idx + 1),
                "mode": self.requested_mode,
                "imu_ok": bool(raw["imu"]),
                "pump_active": self.pump_active,
            },
            "ai": {
                "source": fusion["ai_source"],
                "label": vision["label"],
                "vision_score": vision["score"],
                "triage": triage,
                "brief": self.ai.advisor.generate_responder_brief(
                    fusion["hazard_type"] if fusion["hazard_level"] != "NONE" else "NONE",
                    pose["zone"],
                    sensors,
                    rate_of_rise,
                ),
            },
            "beacon": {
                "siren_active": self.beacon_siren_active,
                "silenced": self.beacon_silenced,
                "last_ack_by": self.last_ack_by,
                "beacon_host": self.cfg.beacon_host,
            },
            "events": self.storage.get_recent_events(limit=15),
        }

        self.latest_state = payload

        if now - self._last_log_db_ts >= 3.0:
            self.storage.record_telemetry(payload)
            self._last_log_db_ts = now

        if now - self._last_firebase_ts >= 1.2:
            self._sync_firebase_live(payload)
            self._last_firebase_ts = now

        if now - self._last_cmd_poll_ts >= 1.5:
            self._poll_firebase_commands()
            self._last_cmd_poll_ts = now

        return payload


cfg = AppConfig()
runtime = AgniRakshakRuntime(cfg)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    runtime.ai.start_video_worker()

    async def telemetry_loop() -> None:
        while True:
            state = await asyncio.to_thread(runtime.step_once)
            dead: list[WebSocket] = []
            for ws in list(runtime.clients):
                try:
                    await ws.send_json(state)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                runtime.clients.discard(ws)
            await asyncio.sleep(0.25)

    task = asyncio.create_task(telemetry_loop())
    try:
        yield
    finally:
        task.cancel()
        runtime.ai._video_running = False


app = FastAPI(title="Project AgniRakshak API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def capture_lan_host_ip(request: Request, call_next):
    host_hdr = (request.headers.get("host") or "").split(":")[0].strip()
    if host_hdr and not host_hdr.startswith(("127.", "localhost", "172.17.", "172.19.")):
        if host_hdr != runtime._learned_host_ip:
            runtime._learned_host_ip = host_hdr
            runtime.lan_ip = host_hdr
            runtime._push_lan_ip_to_mcu(force=True)
    return await call_next(request)


@app.get("/api/health")
def get_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "simulate": runtime.cfg.simulate,
        "bridge_available": BRIDGE_AVAILABLE,
        "mcu_connected": runtime.mcu_connected,
        "camera_device": runtime.ai.camera_device_label,
        "edge_impulse_vision": bool(runtime.ai._vision_runner or runtime.ai._vision_http_url),
        "edge_impulse_sensors": bool(runtime.ai._sensor_runner or runtime.ai._sensor_http_url),
        "vision_http_url": runtime.ai._vision_http_url,
        "lan_ip": runtime.lan_ip,
        "firebase_configured": bool(runtime.cfg.firebase_db_url),
        "beacon_host": runtime.cfg.beacon_host,
    }


@app.post("/api/dataset/capture")
def post_dataset_capture(label: str = "normal") -> dict[str, Any]:
    """Save clean webcam frame into dataset/<label>/ for Edge Impulse .eim training."""
    return runtime.ai.capture_dataset_sample(label)


@app.get("/api/dataset/stats")
def get_dataset_stats() -> dict[str, Any]:
    return {"dataset_dir": runtime.cfg.dataset_dir, "counts": runtime.ai.get_dataset_stats()}


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    if not runtime.latest_state:
        return runtime.step_once()
    return runtime.latest_state


@app.get("/api/logs")
def get_logs(limit: int = 50) -> dict[str, Any]:
    return {"events": runtime.storage.get_recent_events(limit=limit)}


@app.get("/api/logs/export")
def export_logs(format: str = "csv") -> Response:
    if format.lower() == "json":
        return Response(
            content=runtime.storage.export_events_json(),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=agnirakshak_logs.json"},
        )
    return Response(
        content=runtime.storage.export_events_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=agnirakshak_logs.csv"},
    )


@app.get("/api/snapshot.jpg")
def get_snapshot() -> Response:
    return Response(content=runtime.ai.get_latest_jpeg(), media_type="image/jpeg")


@app.get("/api/events/{event_id}/snapshot.jpg")
def get_event_snapshot(event_id: int) -> Response:
    data = runtime.storage.get_event_snapshot(event_id)
    if data is None:
        data = runtime.ai.get_latest_jpeg()
    return Response(content=data, media_type="image/jpeg")


@app.get("/api/report")
def get_html_report() -> HTMLResponse:
    """Printable Incident Audit Report with saved evidence photos (Judging 6.4)."""
    events = runtime.storage.get_recent_events(limit=40)
    rows_html = "".join(
        f"""
        <tr>
          <td>{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['timestamp']))}</td>
          <td><strong>{e['event_type']}</strong><br/><small>{e.get('triage_category','')}</small></td>
          <td>{e['hazard_type']}</td>
          <td>{e['zone']}<br/><small>({e['x']}m, {e['y']}m)</small></td>
          <td>PM2.5: {e['pm25']}<br/>MQ2: {e['mq2_ratio']}x<br/>Flame: {int(e['flame']*100)}%<br/>Temp: {e['temp_c']}C</td>
          <td>{int(e['confidence']*100)}%</td>
          <td>{f"<img src='/api/events/{e['id']}/snapshot.jpg' width='140' style='border-radius:6px'/>" if e.get('snapshot_url') else '—'}</td>
        </tr>
        """
        for e in events
    )
    html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8"/>
<title>Project AgniRakshak — Incident Audit Report</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 28px; color: #0f172a; }}
  h1 {{ margin-bottom: 4px; }}
  .meta {{ color: #475569; margin-bottom: 18px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; }}
  @media print {{ button {{ display: none; }} }}
</style>
</head>
<body>
  <button onclick="window.print()" style="float:right;padding:8px 14px;cursor:pointer;">Print / Save PDF</button>
  <h1>Project AgniRakshak (GITACVPS004) — Incident Audit Report</h1>
  <div class="meta">Generated {time.strftime('%Y-%m-%d %H:%M:%S')} | Total Logged Events: {len(events)}</div>
  <table>
    <thead>
      <tr><th>Timestamp</th><th>Type / Triage</th><th>Hazard</th><th>Zone &amp; Pose</th><th>Sensor Snapshot</th><th>Confidence</th><th>Evidence Photo</th></tr>
    </thead>
    <tbody>
      {rows_html or '<tr><td colspan="7">No incidents recorded in this session.</td></tr>'}
    </tbody>
  </table>
</body>
</html>"""
    return HTMLResponse(content=html)


@app.get("/api/video_feed")
async def video_feed(request: Request, max_frames: int | None = None) -> StreamingResponse:
    """Smooth ~30 FPS MJPEG live stream directly from the UNO Q webcam."""

    frame_sleep = 1.0 / max(10, runtime.cfg.video_fps)

    async def frame_generator():
        sent = 0
        while True:
            if await request.is_disconnected():
                break
            jpg = runtime.ai.get_latest_jpeg()
            if jpg:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
                sent += 1
                if max_frames is not None and sent >= max_frames:
                    break
            await asyncio.sleep(frame_sleep)

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/command")
def post_command(cmd: CommandRequest) -> dict[str, Any]:
    return runtime.handle_command(cmd)


@app.post("/api/simulate/hazard")
def post_sim_hazard(req: SimHazardRequest) -> dict[str, Any]:
    runtime.sim.hazard_mode = req.hazard
    if req.hazard == "clear":
        runtime.ai.clear_alert()
        runtime.beacon_siren_active = False
    return {"ok": True, "hazard_mode": req.hazard}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    runtime.clients.add(ws)
    try:
        if runtime.latest_state:
            await ws.send_json(runtime.latest_state)
        while True:
            msg = await ws.receive_text()
            if msg:
                try:
                    data = json.loads(msg)
                    if "action" in data:
                        runtime.handle_command(CommandRequest(**data))
                except Exception:
                    pass
    except WebSocketDisconnect:
        runtime.clients.discard(ws)


_STATIC_UI_DIR = os.path.join(os.path.dirname(__file__), "static_ui")
if os.path.isdir(_STATIC_UI_DIR) and os.path.exists(os.path.join(_STATIC_UI_DIR, "index.html")):
    _ASSETS_DIR = os.path.join(_STATIC_UI_DIR, "assets")
    if os.path.isdir(_ASSETS_DIR):
        app.mount("/assets", StaticFiles(directory=_ASSETS_DIR), name="ui-assets")

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def serve_ui_root():
        return FileResponse(os.path.join(_STATIC_UI_DIR, "index.html"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Project AgniRakshak UNO Q Server")
    parser.add_argument("--simulate", action="store_true", help="Run without UNO Q hardware")
    parser.add_argument("--port", type=int, default=runtime.cfg.port)
    args = parser.parse_args()
    if args.simulate:
        runtime.cfg.simulate = True
        runtime.requested_mode = "PATROL"
    uvicorn.run(app, host=runtime.cfg.host, port=args.port)
