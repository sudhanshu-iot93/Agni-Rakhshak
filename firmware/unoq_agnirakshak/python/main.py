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
import base64
from contextlib import asynccontextmanager
import json
import math
import os
import queue
import socket
import threading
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
    waypoints: list[list[float]] | None = None
    arena_width_m: float | None = None
    arena_height_m: float | None = None
    trim_pwm: int | None = None
    invert_left: bool | None = None
    invert_right: bool | None = None


class SimHazardRequest(BaseModel):
    hazard: str = "fire"  # "fire", "smoke", "ir_test", "heat_test", "clear"


class RoverSimulator:
    """Realistic autonomous waypoint patrol simulator for dry runs."""

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self.waypoints: list[list[float]] = [list(wp) for wp in cfg.waypoints]
        self.x = 0.65
        self.y = 0.65
        self.yaw = 15.0
        self.wp_idx = 1 if len(self.waypoints) > 1 else 0
        self.hazard_mode = "clear"
        self.manual_left = 0
        self.manual_right = 0
        self.pan_deg = 90
        self.auto_sweep = True
        self.speed_scale_pct = 100
        self.trim_pwm = 0
        self.battery_v = 11.95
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
        if mode in ("PATROL", "RETURN_HOME") and self.waypoints:
            self.wp_idx = self.wp_idx % len(self.waypoints)
            tx, ty = self.waypoints[self.wp_idx]
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            if dist < 0.25:
                if mode == "RETURN_HOME":
                    if self.wp_idx + 1 < len(self.waypoints):
                        self.wp_idx += 1
                        tx, ty = self.waypoints[self.wp_idx]
                        dx, dy = tx - self.x, ty - self.y
                else:
                    self.wp_idx = (self.wp_idx + 1) % len(self.waypoints)
                    tx, ty = self.waypoints[self.wp_idx]
                    dx, dy = tx - self.x, ty - self.y

            if mode == "RETURN_HOME" and dist < 0.25 and self.wp_idx + 1 >= len(self.waypoints):
                left_pwm, right_pwm = 0, 0
            else:
                target_yaw = math.degrees(math.atan2(dy, dx))
                err = ((target_yaw - self.yaw + 180.0) % 360.0) - 180.0
                turn_cmd = max(-75.0, min(75.0, err * 1.4))
                self.yaw = ((self.yaw + turn_cmd * dt + 180.0) % 360.0) - 180.0
                scale = max(0.6, min(1.25, self.speed_scale_pct / 100.0))
                base_spd = (155 if abs(err) < 35 else 105) * scale
                left_pwm = int(max(-200, min(200, base_spd - err * 0.6)))
                right_pwm = int(max(-200, min(200, base_spd + err * 0.6)))

                rad = math.radians(self.yaw)
                speed_mps = (0.34 if abs(err) < 35 else 0.14) * scale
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
            "vbat": round(self.battery_v, 2),
            "lpwm": left_pwm,
            "rpwm": right_pwm,
            "imu": 1,
            "diag": 63,
        }


class AgniRakshakRuntime:
    """Core runtime tying Bridge/Sim, AI fusion, Firebase, Beacon, and WebSockets."""

    MODE_MAP = {
        "IDLE": 0,
        "PATROL": 1,
        "MANUAL": 2,
        "VERIFY": 3,
        "CONFIRMED_ALERT": 4,
        "RETURN_HOME": 6,
    }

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
        self.pump_interlocked = False
        self.aruco_resets = 0
        self.last_aruco_id: int | None = None
        self._last_aruco_ts = 0.0
        self._last_diag_mask = 0
        self._last_fault_mask = 0
        self._beacon_auto_discovered = False
        self.trim_pwm = 0
        self.speed_scale_pct = 100
        self._last_speed_scale_sent = -1
        self._last_clean_flag_sent: bool | None = None
        self._auto_rth_triggered = False
        self.auto_suppress_armed = False
        self.suppress_active = False
        self._suppress_started_at = 0.0
        self._suppress_cooldown_until = 0.0
        self._saved_patrol_waypoints: list[list[float]] | None = None
        self._rescan_wp_idx: int | None = None
        self._rescan_due_ts = 0.0
        self.invert_left: bool = False
        self.invert_right: bool = False
        self._was_mcu_connected: bool = False
        self._motor_test_until: float = 0.0
        self._boot_ts: float = time.time()

        self._load_persisted_settings()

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

        # Non-blocking background queues so telemetry_loop never stalls on Wi-Fi/HTTP
        self._net_running = False
        self._net_queue: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=24)
        self._pending_fb_live: dict[str, Any] | None = None
        self._fb_lock = threading.Lock()
        self._net_thread: threading.Thread | None = None
        self._udp_thread: threading.Thread | None = None

    def _load_persisted_settings(self) -> None:
        saved = self.storage.load_all_settings()
        if not saved:
            return
        if "trim_pwm" in saved:
            self.trim_pwm = max(-40, min(40, int(saved["trim_pwm"])))
            self.sim.trim_pwm = self.trim_pwm
        if "invert_left" in saved:
            self.invert_left = bool(saved["invert_left"])
        if "invert_right" in saved:
            self.invert_right = bool(saved["invert_right"])
        if "camera_rotate_180" in saved:
            self.ai.camera_rotate_180 = bool(saved["camera_rotate_180"])
        if "firebase_db_url" in saved:
            self.cfg.firebase_db_url = str(saved["firebase_db_url"]).rstrip("/")
        if "beacon_host" in saved:
            self.cfg.beacon_host = str(saved["beacon_host"]).strip()
        if "auto_suppress_armed" in saved:
            self.auto_suppress_armed = bool(saved["auto_suppress_armed"])
        if "calibration" in saved and isinstance(saved["calibration"], dict):
            cal = saved["calibration"]
            self.ai.bg_orange_baseline = float(cal.get("bg_orange_baseline", 0.0))
            self.ai.pm25_baseline_offset = float(cal.get("pm25_baseline_offset", 0.0))
            self.ai.calibrated_at = float(cal.get("calibrated_at", 0.0))
        if "waypoints" in saved or "arena_width_m" in saved or "arena_height_m" in saved:
            self.loc.set_arena(
                width_m=saved.get("arena_width_m"),
                height_m=saved.get("arena_height_m"),
                waypoints=saved.get("waypoints"),
            )
            self.sim.waypoints = [list(wp) for wp in self.loc.waypoints]

    def _sync_settings_to_mcu(self) -> None:
        self._send_mcu_call("set_trim", self.trim_pwm)
        self._send_mcu_call("set_motor_invert", -1 if self.invert_left else 1, -1 if self.invert_right else 1)
        self._send_mcu_call("set_arena", self.cfg.arena_width_m, self.cfg.arena_height_m)
        wp_csv = ";".join(f"{wp[0]:.2f},{wp[1]:.2f}" for wp in self.loc.waypoints[:6])
        self._send_mcu_call("set_waypoints", wp_csv)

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
                    "diag": int(float(p[33])) if len(p) >= 34 else 0,
                    "fault": int(float(p[34])) if len(p) >= 35 else 0,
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

    def _send_mcu_call(self, fn: str, *args: Any) -> None:
        if self.cfg.simulate or not BRIDGE_AVAILABLE:
            return
        try:
            RouterBridge.call(fn, *args)
        except Exception:
            pass

    def _send_mcu_alert(self, active: bool, level: int = 1) -> None:
        self._send_mcu_call("set_alert", 1 if active else 0, level)

    def start_background_services(self) -> None:
        if self._net_running:
            return
        self._net_running = True

        def _net_worker() -> None:
            while self._net_running:
                try:
                    kind, data = self._net_queue.get(timeout=0.35)
                except queue.Empty:
                    kind, data = None, None

                if kind == "beacon":
                    self._send_beacon_http(**data)
                elif kind == "slm":
                    self.ai.slm_advisory = self.ai.advisor.query_slm_advisory(
                        hazard_type=data["hazard_type"],
                        zone=data["zone"],
                        sensors=data["sensors"],
                        triage=data["triage"],
                        confidence=data["confidence"],
                        slm_url=self.cfg.slm_url,
                    )
                elif kind == "fb_alert" and self.cfg.firebase_db_url:
                    try:
                        requests.post(f"{self.cfg.firebase_db_url}/agnirakshak/alerts.json", json=data, timeout=1.5)
                    except Exception:
                        pass
                elif kind == "fb_poll" and self.cfg.firebase_db_url:
                    self._poll_firebase_commands_sync()

                fb_payload = None
                with self._fb_lock:
                    if self._pending_fb_live is not None:
                        fb_payload = self._pending_fb_live
                        self._pending_fb_live = None
                if fb_payload is not None and self.cfg.firebase_db_url:
                    try:
                        requests.put(f"{self.cfg.firebase_db_url}/agnirakshak/live.json", json=fb_payload, timeout=1.5)
                    except Exception:
                        pass

        def _udp_beacon_listener() -> None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.settimeout(1.0)
            try:
                sock.bind(("0.0.0.0", self.cfg.beacon_udp_port))
            except Exception:
                sock.close()
                return
            while self._net_running:
                try:
                    msg, addr = sock.recvfrom(256)
                    if msg.startswith(b"AGNI_BEACON"):
                        sender_ip = addr[0]
                        if not self.cfg.beacon_host or self._beacon_auto_discovered:
                            if self.cfg.beacon_host != sender_ip:
                                self.cfg.beacon_host = sender_ip
                                self._beacon_auto_discovered = True
                except socket.timeout:
                    continue
                except Exception:
                    break
            sock.close()

        self._net_thread = threading.Thread(target=_net_worker, daemon=True)
        self._udp_thread = threading.Thread(target=_udp_beacon_listener, daemon=True)
        self._net_thread.start()
        self._udp_thread.start()

    def _enqueue_net(self, kind: str, data: Any) -> None:
        try:
            self._net_queue.put_nowait((kind, data))
        except queue.Full:
            pass

    def _send_beacon_http(self, active: bool, summary: str = "", zone: str = "") -> None:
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

    def _push_beacon(self, active: bool, summary: str = "", zone: str = "") -> None:
        if self.cfg.beacon_host:
            self._enqueue_net("beacon", {"active": active, "summary": summary, "zone": zone})

    def _sync_firebase_live(self, state: dict[str, Any]) -> None:
        if not self.cfg.firebase_db_url:
            return
        with self._fb_lock:
            self._pending_fb_live = state

    def _push_firebase_alert(self, alert_obj: dict[str, Any]) -> None:
        if self.cfg.firebase_db_url:
            self._enqueue_net("fb_alert", alert_obj)

    def _poll_firebase_commands(self) -> None:
        if self.cfg.firebase_db_url:
            self._enqueue_net("fb_poll", None)

    def _poll_firebase_commands_sync(self) -> None:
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
            self._auto_rth_triggered = False
            self.suppress_active = False
            self._send_mcu_call("set_suppress", 0)
            if self._saved_patrol_waypoints:
                self.loc.set_arena(waypoints=self._saved_patrol_waypoints)
                self.sim.waypoints = [list(wp) for wp in self.loc.waypoints]
                self.sim.wp_idx = 0
                wp_csv = ";".join(f"{wp[0]:.2f},{wp[1]:.2f}" for wp in self.loc.waypoints[:6])
                self._send_mcu_call("set_waypoints", wp_csv)
                self._saved_patrol_waypoints = None
            self.loc.rth_path = []
            self.ai.clear_alert()
            self._send_mcu_mode("PATROL")
            self._send_mcu_alert(False, 0)
            self._send_mcu_call("set_speed_scale", 100)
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
        elif action == "return_home":
            self._saved_patrol_waypoints = [list(wp) for wp in self.loc.waypoints]
            rth_path = self.loc.plan_safe_return(self.sim.x, self.sim.y)
            self.sim.waypoints = [list(wp) for wp in rth_path]
            self.sim.wp_idx = 0
            wp_csv = ";".join(f"{wp[0]:.2f},{wp[1]:.2f}" for wp in rth_path[:6])
            self._send_mcu_call("set_waypoints", wp_csv)
            self.requested_mode = "RETURN_HOME"
            self.suppress_active = False
            self._send_mcu_call("set_suppress", 0)
            self.ai.clear_alert()
            self.ai.state = "RETURN_HOME"
            self._send_mcu_mode("RETURN_HOME")
            self._send_mcu_alert(False, 0)
        elif action == "arm_suppression":
            val = str(cmd.value or "").strip().lower()
            if val in ("1", "true", "on", "yes"):
                self.auto_suppress_armed = True
            elif val in ("0", "false", "off", "no"):
                self.auto_suppress_armed = False
            else:
                self.auto_suppress_armed = not self.auto_suppress_armed
            if not self.auto_suppress_armed and self.suppress_active:
                self.suppress_active = False
                self.pump_active = False
                self._send_mcu_call("set_suppress", 0)
            self.storage.save_setting("auto_suppress_armed", self.auto_suppress_armed)
        elif action == "calibrate":
            cur_pm = float((self.latest_state.get("sensors") or {}).get("pm25", 0.0))
            cal = self.ai.calibrate_environment(pm25=cur_pm)
            self.storage.save_setting("calibration", cal)
            self._send_mcu_call("notify_clean", 1)
            return {"ok": True, "action": action, "calibration": cal, "mode": self.requested_mode}
        elif action == "rotate_camera":
            self.ai.camera_rotate_180 = not self.ai.camera_rotate_180
            self.storage.save_setting("camera_rotate_180", self.ai.camera_rotate_180)
            return {"ok": True, "action": action, "camera_rotate_180": self.ai.camera_rotate_180}
        elif action == "set_motor_invert":
            if cmd.invert_left is not None:
                self.invert_left = bool(cmd.invert_left)
            if cmd.invert_right is not None:
                self.invert_right = bool(cmd.invert_right)
            self.storage.save_setting("invert_left", self.invert_left)
            self.storage.save_setting("invert_right", self.invert_right)
            self._send_mcu_call("set_motor_invert", -1 if self.invert_left else 1, -1 if self.invert_right else 1)
        elif action == "test_motor":
            side = (cmd.value or "both").lower()
            lp = 145 if side in ("left", "both") else 0
            rp = 145 if side in ("right", "both") else 0
            self.requested_mode = "MANUAL"
            self.ai.state = "MANUAL"
            self.sim.manual_left = lp
            self.sim.manual_right = rp
            self._motor_test_until = time.time() + 0.70
            self._send_mcu_mode("MANUAL")
            self._send_mcu_call("set_drive", lp, rp)
        elif action == "clear_logs":
            counts = self.storage.clear_logs()
            self.loc.hazards.clear()
            return {"ok": True, "action": action, **counts}
        elif action == "toggle_hud":
            self.ai.hud_enabled = not self.ai.hud_enabled
        elif action == "set_trim":
            trim = max(-40, min(40, int(cmd.trim_pwm or 0)))
            self.trim_pwm = trim
            self.sim.trim_pwm = trim
            self.storage.save_setting("trim_pwm", trim)
            self._send_mcu_call("set_trim", trim)
        elif action == "set_waypoints":
            self.loc.set_arena(
                width_m=cmd.arena_width_m,
                height_m=cmd.arena_height_m,
                waypoints=cmd.waypoints,
            )
            self.sim.waypoints = [list(wp) for wp in self.loc.waypoints]
            self.sim.wp_idx = 0
            self.storage.save_setting("arena_width_m", self.cfg.arena_width_m)
            self.storage.save_setting("arena_height_m", self.cfg.arena_height_m)
            self.storage.save_setting("waypoints", self.loc.waypoints)
            if cmd.arena_width_m is not None or cmd.arena_height_m is not None:
                self._send_mcu_call("set_arena", self.cfg.arena_width_m, self.cfg.arena_height_m)
            wp_csv = ";".join(f"{wp[0]:.2f},{wp[1]:.2f}" for wp in self.loc.waypoints[:6])
            self._send_mcu_call("set_waypoints", wp_csv)
        elif action == "dry_pump":
            triage_cat = (self.latest_state.get("ai", {}).get("triage", {}) or {}).get("category", "")
            if not self.pump_active and triage_cat == "ELECTRICAL_OVERHEAT":
                self.pump_interlocked = True
                return {
                    "ok": False,
                    "interlocked": True,
                    "reason": "CO2 Only - Water Lockout engaged on Electrical Overheat hazard",
                    "mode": self.requested_mode,
                }
            self.pump_interlocked = False
            self.pump_active = not self.pump_active
            self._send_mcu_call("set_pump", 1 if self.pump_active else 0)
        elif action == "set_pan":
            if cmd.pan_deg is not None:
                self.sim.pan_deg = max(0, min(180, cmd.pan_deg))
            if cmd.auto_sweep is not None:
                self.sim.auto_sweep = cmd.auto_sweep
            if self.latest_state and "motors" in self.latest_state:
                self.latest_state["motors"]["pan_deg"] = self.sim.pan_deg
                self.latest_state["motors"]["auto_sweep"] = self.sim.auto_sweep
            self._send_mcu_call("set_pan", self.sim.pan_deg, 1 if self.sim.auto_sweep else 0)
        elif action == "update_settings":
            if cmd.firebase_db_url is not None:
                self.cfg.firebase_db_url = cmd.firebase_db_url.rstrip("/")
                self.storage.save_setting("firebase_db_url", self.cfg.firebase_db_url)
            if cmd.beacon_host is not None:
                self.cfg.beacon_host = cmd.beacon_host.strip()
                self.storage.save_setting("beacon_host", self.cfg.beacon_host)

        return {"ok": True, "action": action, "mode": self.requested_mode}

    @staticmethod
    def _decode_faults(mask: int) -> list[str]:
        names = [
            "IR_N_OPEN",
            "IR_E_OPEN",
            "IR_S_OPEN",
            "IR_W_FAULT",
            "SHARP_PM25_RAIL",
            "MQ2_RAIL",
            "MQ135_RAIL",
            "ULTRASONIC_TIMEOUT",
        ]
        return [names[i] for i in range(len(names)) if (mask & (1 << i))]

    def step_once(self) -> dict[str, Any]:
        now = time.time()
        dt = max(0.05, min(0.5, now - self._last_step_ts))
        self._last_step_ts = now

        raw = self._call_mcu_telemetry()
        self.mcu_connected = raw is not None
        if self.mcu_connected and not self._was_mcu_connected:
            self._sync_settings_to_mcu()
        self._was_mcu_connected = self.mcu_connected
        mcu_warming_up = bool(raw is not None and raw.get("mode") == 5)
        if self.mcu_connected:
            self._push_lan_ip_to_mcu()
        if self._motor_test_until > 0.0 and now >= self._motor_test_until:
            self._motor_test_until = 0.0
            self.sim.manual_left = 0
            self.sim.manual_right = 0
            self._send_mcu_call("set_drive", 0, 0)
        if raw is None:
            raw = self.sim.step(self.ai.state if self.ai.state != "IDLE" else self.requested_mode, dt)
        self._last_diag_mask = int(raw.get("diag", 0))
        self._last_fault_mask = int(raw.get("fault", 0))

        mq2_base = max(0.1, float(raw.get("mq2_b", self.cfg.mq2_baseline_v)))
        mq135_base = max(0.1, float(raw.get("mq135_b", self.cfg.mq135_baseline_v)))
        mq2_ratio = round(raw["mq2_v"] / mq2_base, 2)
        mq135_ratio = round(raw["mq135_v"] / mq135_base, 2)
        mq2_ppm = int(round(max(0.0, (mq2_ratio - 1.0) * 420.0)))
        mq135_ppm = int(round(max(0.0, (mq135_ratio - 1.0) * 180.0)))
        mq_heating = bool((now - self._boot_ts) < 25.0)

        sensors = {
            "pm25": round(raw["pm25"], 1),
            "mq2_v": round(raw["mq2_v"], 2),
            "mq2_ratio": mq2_ratio,
            "mq2_ppm": mq2_ppm,
            "mq135_v": round(raw["mq135_v"], 2),
            "mq135_ratio": mq135_ratio,
            "mq135_ppm": mq135_ppm,
            "mq_heating": mq_heating,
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

        self.ai.update_hud_meta(
            pan_deg=int(raw.get("pan", self.sim.pan_deg)),
            state=fusion["state"],
            zone=pose["zone"],
            us_cm=sensors["ultrasonic_cm"],
        )

        # Visual Flame Azimuth Servoing during active verification
        if fusion["state"] == "VERIFY" and vision.get("score", 0.0) >= 0.35:
            self._send_mcu_call("set_target_offset", float(fusion.get("vision_x_offset", 0.0)))

        # Adaptive cruise scaling (slow steady probe on early smolder / verify)
        target_spd = 65 if (rate_of_rise.get("early_smolder") or fusion["state"] == "VERIFY") else 100
        if target_spd != self._last_speed_scale_sent:
            self._last_speed_scale_sent = target_spd
            self.speed_scale_pct = target_spd
            self.sim.speed_scale_pct = target_spd
            self._send_mcu_call("set_speed_scale", target_spd)

        # Calm clean-air signal for MOX baseline drift adaptation
        is_calm = bool(
            fusion["state"] == "PATROL"
            and fusion["confidence"] < 0.20
            and not rate_of_rise.get("early_smolder")
        )
        if is_calm != self._last_clean_flag_sent:
            self._last_clean_flag_sent = is_calm
            self._send_mcu_call("notify_clean", 1 if is_calm else 0)

        # Priority Zone Re-Scan scheduler: revisit smoldering spots 18s after verify clears
        if rate_of_rise.get("early_smolder") and fusion["state"] == "VERIFY":
            nearest_wp = self.loc.nearest_waypoint_idx(pose["x"], pose["y"])
            self._rescan_wp_idx = nearest_wp
            self._rescan_due_ts = now + 18.0
            self.loc.priority_rescan = {"wp_idx": nearest_wp + 1, "zone": pose["zone"], "due_in_s": 18}
        elif self._rescan_wp_idx is not None:
            if now >= self._rescan_due_ts and self.requested_mode == "PATROL" and fusion["state"] == "PATROL":
                self.sim.wp_idx = self._rescan_wp_idx % max(1, len(self.loc.waypoints))
                self._send_mcu_call("set_waypoint_idx", self._rescan_wp_idx)
                self._rescan_wp_idx = None
                self.loc.priority_rescan = None
            elif self.loc.priority_rescan is not None:
                self.loc.priority_rescan["due_in_s"] = max(0, int(round(self._rescan_due_ts - now)))

        # Auto Low-Battery Return-to-Home when wired 3S Li-Ion pack drops below 10.3V
        if (
            0.5 < sensors["battery_v"] < 10.3
            and not self._auto_rth_triggered
            and self.requested_mode == "PATROL"
            and fusion["state"] != "CONFIRMED_ALERT"
        ):
            self._auto_rth_triggered = True
            self._saved_patrol_waypoints = [list(wp) for wp in self.loc.waypoints]
            rth_path = self.loc.plan_safe_return(pose["x"], pose["y"])
            self.sim.waypoints = [list(wp) for wp in rth_path]
            self.sim.wp_idx = 0
            wp_csv = ";".join(f"{wp[0]:.2f},{wp[1]:.2f}" for wp in rth_path[:6])
            self._send_mcu_call("set_waypoints", wp_csv)
            self.requested_mode = "RETURN_HOME"
            self.ai.state = "RETURN_HOME"
            self._send_mcu_mode("RETURN_HOME")
            self.storage.record_event(
                event_type="POWER_RTH",
                hazard_type="LOW_BATTERY",
                triage_category="SYSTEM",
                zone=pose["zone"],
                x=pose["x"],
                y=pose["y"],
                confidence=1.0,
                pm25=sensors["pm25"],
                mq2_ratio=mq2_ratio,
                mq135_ratio=mq135_ratio,
                flame=sensors["flame"],
                temp_c=sensors["temp_c"],
                summary=f"Auto A* Return-to-Home triggered at {sensors['battery_v']:.2f}V (<10.3V).",
            )

        # Auto safety lockout if Electrical Overheat fires while pump was active
        if triage.get("category") == "ELECTRICAL_OVERHEAT":
            self.pump_interlocked = True
            if self.pump_active or self.suppress_active:
                self.pump_active = False
                self.suppress_active = False
                self._send_mcu_call("set_suppress", 0)
        elif fusion["hazard_level"] == "NONE":
            self.pump_interlocked = False

        # Armed Autonomous Approach, Nozzle Sweep & Suppression (blocked on Electrical fires)
        if (
            self.auto_suppress_armed
            and fusion["state"] == "CONFIRMED_ALERT"
            and triage.get("category") != "ELECTRICAL_OVERHEAT"
            and not self.suppress_active
            and now >= self._suppress_cooldown_until
        ):
            self.suppress_active = True
            self.pump_active = True
            self._suppress_started_at = now
            self._send_mcu_call("set_suppress", 1)
            self.storage.record_event(
                event_type="SUPPRESSION",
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
                summary=f"Armed autonomous nozzle sweep activated in {pose['zone']} (3.8s pulse).",
            )
        elif self.suppress_active and (
            (now - self._suppress_started_at) >= 4.0 or fusion["state"] != "CONFIRMED_ALERT"
        ):
            self.suppress_active = False
            self.pump_active = False
            self._suppress_cooldown_until = now + 15.0
            self._send_mcu_call("set_suppress", 0)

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
            hx, hy = self.loc.project_hazard_pose(
                pose["x"], pose["y"], pose["yaw"], int(raw.get("pan", 90)), sensors["ultrasonic_cm"]
            )
            hzone = self.loc.resolve_zone(hx, hy)
            self.loc.add_hazard_pin(
                x=hx,
                y=hy,
                hazard_type=fusion["hazard_type"],
                confidence=fusion["confidence"],
                summary=brief,
            )
            event_obj = self.storage.record_event(
                event_type="ALERT",
                hazard_type=fusion["hazard_type"],
                triage_category=triage.get("category", ""),
                zone=hzone,
                x=hx,
                y=hy,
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
            self._push_beacon(True, brief, hzone)
            self._push_firebase_alert(event_obj)
            self._enqueue_net(
                "slm",
                {
                    "hazard_type": fusion["hazard_type"],
                    "zone": hzone,
                    "sensors": sensors,
                    "triage": triage,
                    "confidence": fusion["confidence"],
                },
            )

        scan_angles = [35, 53, 71, 89, 107, 125, 143]
        raw_scan = raw.get("scan") or [sensors["ultrasonic_cm"]] * 7
        sonar_scan = [
            {"angle": scan_angles[i], "cm": round(float(raw_scan[i]), 1)}
            for i in range(min(7, len(raw_scan)))
        ]
        self.loc.update_occupancy(pose["x"], pose["y"], pose["yaw"], sonar_scan)
        self.loc.update_heatmap(pose["x"], pose["y"], sensors)
        evacuation = self.ai.advisor.recommend_evacuation(
            pose["zone"], fusion["hazard_type"] if fusion["hazard_level"] != "NONE" else "NONE"
        )

        payload = {
            "timestamp": round(now, 2),
            "simulated": self.cfg.simulate or not self.mcu_connected,
            "mcu_connected": self.mcu_connected,
            "camera_device": self.ai.camera_device_label,
            "camera_fps": self.ai.camera_fps,
            "hud_enabled": self.ai.hud_enabled,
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
            "arena": {
                "width_m": self.cfg.arena_width_m,
                "height_m": self.cfg.arena_height_m,
                "waypoints": self.loc.waypoints,
                **self.loc.get_map_overlays(),
            },
            "rescan_pending": self.loc.priority_rescan,
            "sensors": sensors,
            "rate_of_rise": rate_of_rise,
            "motors": {
                "left_pwm": raw["lpwm"],
                "right_pwm": raw["rpwm"],
                "pan_deg": raw.get("pan", self.sim.pan_deg),
                "auto_sweep": self.sim.auto_sweep,
                "waypoint": raw.get("wp", self.sim.wp_idx + 1),
                "waypoint_count": len(self.loc.waypoints),
                "mode": self.requested_mode,
                "imu_ok": bool(raw["imu"]),
                "pump_active": self.pump_active,
                "pump_interlocked": self.pump_interlocked,
                "suppress_armed": self.auto_suppress_armed,
                "suppress_active": self.suppress_active,
                "invert_left": self.invert_left,
                "invert_right": self.invert_right,
                "trim_pwm": self.trim_pwm,
                "speed_scale_pct": self.speed_scale_pct,
                "auto_rth_low_bat": self._auto_rth_triggered,
            },
            "diagnostics": {
                "oled_ok": bool(self._last_diag_mask & 1),
                "aht30_ok": bool(self._last_diag_mask & 2),
                "mpu6050_ok": bool(self._last_diag_mask & 4),
                "mlx90614_ok": bool(self._last_diag_mask & 8),
                "ina219_ok": bool(self._last_diag_mask & 16),
                "ultrasonic_ok": bool(self._last_diag_mask & 32),
                "fault_mask": self._last_fault_mask,
                "faults": self._decode_faults(self._last_fault_mask),
                "beacon_auto_discovered": self._beacon_auto_discovered,
            },
            "ai": {
                "source": fusion["ai_source"],
                "label": vision["label"],
                "vision_score": vision["score"],
                "vision_x_offset": fusion.get("vision_x_offset", 0.0),
                "inference_ms": fusion.get("inference_ms", 0.0),
                "fusion_ms": fusion.get("fusion_ms", 0.0),
                "calibrated": fusion.get("calibrated", False),
                "camera_rotate_180": self.ai.camera_rotate_180,
                "triage": triage,
                "evacuation": evacuation,
                "sensors_mlp": fusion.get("sensors_mlp", {}),
                "slm_advisory": fusion.get("slm_advisory", {}),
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
    runtime.start_background_services()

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
        runtime._net_running = False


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
        "camera_fps": runtime.ai.camera_fps,
        "hud_enabled": runtime.ai.hud_enabled,
        "edge_impulse_vision": bool(runtime.ai._vision_runner or runtime.ai._vision_http_url),
        "edge_impulse_sensors": bool(runtime.ai._sensor_runner or runtime.ai._sensor_http_url or runtime.ai._sensors_mlp),
        "sensors_mlp_available": bool(runtime.ai._sensors_mlp is not None),
        "slm_configured": bool(runtime.cfg.slm_url),
        "vision_http_url": runtime.ai._vision_http_url,
        "lan_ip": runtime.lan_ip,
        "firebase_configured": bool(runtime.cfg.firebase_db_url),
        "beacon_host": runtime.cfg.beacon_host,
        "beacon_auto_discovered": runtime._beacon_auto_discovered,
    }


@app.get("/api/preflight")
def get_preflight() -> dict[str, Any]:
    """Judge-ready pre-run self-diagnostic across MCU, sensors, camera, AI, and alerts."""
    diag = runtime._last_diag_mask
    return {
        "mcu_bridge": runtime.mcu_connected or runtime.cfg.simulate,
        "camera_live": ("No USB" not in runtime.ai.camera_device_label) or runtime.cfg.simulate,
        "camera_fps": runtime.ai.camera_fps,
        "edge_impulse_vision": bool(runtime.ai._vision_runner or runtime.ai._vision_http_url),
        "edge_impulse_sensors": bool(runtime.ai._sensor_runner or runtime.ai._sensor_http_url or runtime.ai._sensors_mlp),
        "sensors_mlp_available": bool(runtime.ai._sensors_mlp is not None),
        "slm_configured": bool(runtime.cfg.slm_url),
        "calibrated": runtime.ai.calibrated_at > 0.0,
        "inference_ms": runtime.ai.inference_ms,
        "fusion_ms": runtime.ai.fusion_ms,
        "faults": runtime._decode_faults(runtime._last_fault_mask),
        "oled_ok": bool(diag & 1),
        "aht30_ok": bool(diag & 2),
        "mpu6050_ok": bool(diag & 4),
        "mlx90614_ok": bool(diag & 8),
        "ina219_ok": bool(diag & 16),
        "ultrasonic_ok": bool(diag & 32),
        "beacon_linked": bool(runtime.cfg.beacon_host),
        "firebase_linked": bool(runtime.cfg.firebase_db_url),
    }


@app.get("/api/replay")
def get_mission_replay(limit: int = 160) -> dict[str, Any]:
    """Return time-ordered pose, sensor history, and incidents for timeline replay."""
    return {
        "samples": runtime.storage.get_telemetry_replay(limit=limit),
        "events": runtime.storage.get_recent_events(limit=30),
    }


@app.post("/api/logs/clear")
def post_clear_logs() -> dict[str, Any]:
    return runtime.handle_command(CommandRequest(action="clear_logs"))


@app.post("/api/camera/push")
async def post_camera_push(request: Request) -> dict[str, Any]:
    """Accept raw JPEG or JSON {image_base64} from a companion browser/phone camera."""
    ctype = (request.headers.get("content-type") or "").lower()
    raw_bytes = b""
    if "application/json" in ctype:
        data = await request.json()
        b64 = str(data.get("image_base64", "")).split(",")[-1]
        if b64:
            raw_bytes = base64.b64decode(b64)
    elif "multipart/form-data" in ctype:
        form = await request.form()
        up = form.get("file")
        if up is not None:
            raw_bytes = await up.read()
    else:
        raw_bytes = await request.body()

    ok = runtime.ai.push_external_jpeg(raw_bytes)
    return {"ok": ok, "fps": runtime.ai.camera_fps, "camera_device": runtime.ai.camera_device_label}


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
async def video_feed(request: Request, max_frames: int | None = None, hud: int | None = None) -> StreamingResponse:
    """Zero-lag sequence-driven MJPEG live stream (~30 FPS) decoupled from AI inference."""
    if hud is not None:
        runtime.ai.hud_enabled = (hud != 0)

    async def frame_generator():
        sent = 0
        last_seq = -1
        while True:
            if await request.is_disconnected():
                break
            seq, jpg = await asyncio.to_thread(runtime.ai.wait_next_frame, last_seq, 0.25)
            last_seq = seq
            if jpg:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
                sent += 1
                if max_frames is not None and sent >= max_frames:
                    break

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
