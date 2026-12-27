"""Edge Impulse AI + OpenCV Flame Vision + 3-Stage Multi-Sensor Fusion Engine."""

from collections import deque
import glob
import io
import math
import os
import threading
import time
from typing import Any

import numpy as np

from config import AppConfig

try:
    import requests
except ImportError:
    requests = None

try:
    import cv2
except ImportError:
    cv2 = None

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
    ImageDraw = None

# Minimal valid 1x1 JPEG bytes used only when OpenCV is not installed on host PC
_FALLBACK_JPEG = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    b"\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c"
    b"\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c"
    b"\x1c $.' \",#\x1c\x1c(7),01444\x1f'9=82<.342\xff\xc0\x00\x0b\x08\x00"
    b"\x01\x00\x01\x01\x01\x11\x00\xff\xc4\x00\x1f\x00\x00\x01\x05\x01\x01"
    b"\x01\x01\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x01\x02\x03\x04\x05"
    b"\x06\x07\x08\t\n\x0b\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xfb\xd4P\xff\xd9"
)

try:
    from edge_impulse_linux.image import ImageImpulseRunner
    from edge_impulse_linux.runner import ImpulseRunner

    EDGE_IMPULSE_AVAILABLE = True
except ImportError:
    ImageImpulseRunner = None
    ImpulseRunner = None
    EDGE_IMPULSE_AVAILABLE = False


class IncidentAdvisor:
    """Triage playbook & optional future SLM (Small Language Model) advisory hook."""

    def classify_triage(
        self,
        hazard_type: str,
        sensors: dict[str, float],
        rate_of_rise: dict[str, Any],
    ) -> dict[str, str]:
        """Classify emergency class & provide actionable responder safety steps."""
        if "FLAME" in hazard_type:
            return {
                "category": "ACTIVE_OPEN_FLAME",
                "label": "Active Flame Signature",
                "extinguisher": "Class ABC / CO2",
                "action": "Evacuate personnel, isolate fuel/power, and deploy Class ABC/CO2 suppression.",
            }
        if "THERMAL" in hazard_type and ("SMOKE" in hazard_type or "GAS" in hazard_type):
            return {
                "category": "ELECTRICAL_OVERHEAT",
                "label": "Electrical Overheat / Arc Risk",
                "extinguisher": "CO2 Only (No Water!)",
                "action": "Cut local circuit breaker immediately. Do NOT spray water near energized panels.",
            }
        if "THERMAL" in hazard_type:
            return {
                "category": "THERMAL_HOTSPOT",
                "label": "Localized Thermal Anomaly",
                "extinguisher": "Inspect & De-energize",
                "action": "Inspect motors, breakers, or bearings for overheating before ignition.",
            }
        if rate_of_rise.get("early_smolder") and "SMOKE" not in hazard_type:
            return {
                "category": "INCIPIENT_SMOLDER",
                "label": "Early Pre-Ignition Smolder",
                "extinguisher": "Thermal Inspection",
                "action": "Rapid particulate/gas rise detected before open flame. Check concealed wiring.",
            }
        if "SMOKE" in hazard_type or "GAS" in hazard_type:
            return {
                "category": "TOXIC_GAS_LEAK",
                "label": "Smoke / Combustible Gas",
                "extinguisher": "Ventilate & Avoid Sparks",
                "action": "Ventilate zone immediately and avoid switching electrical loads.",
            }
        return {
            "category": "SAFE",
            "label": "Nominal Environment",
            "extinguisher": "Standby",
            "action": "Autonomous patrol active; all environmental channels within baseline.",
        }

    def generate_responder_brief(
        self,
        hazard_type: str,
        zone: str,
        sensors: dict[str, float],
        rate_of_rise: dict[str, Any] | None = None,
    ) -> str:
        """Return clear plain-English action guidance for non-technical responders."""
        triage = self.classify_triage(hazard_type, sensors, rate_of_rise or {})
        if triage["category"] == "ACTIVE_OPEN_FLAME":
            return (
                f"Active fire signature in {zone}. Smoke ({sensors['pm25']:.0f} ug/m3) "
                f"and flame confirmed. {triage['action']}"
            )
        if triage["category"] == "ELECTRICAL_OVERHEAT":
            return (
                f"Electrical overheat risk in {zone} ({sensors['temp_c']:.1f} C, "
                f"{sensors['pm25']:.0f} ug/m3 smoke). {triage['action']}"
            )
        if triage["category"] == "INCIPIENT_SMOLDER":
            return (
                f"Early smolder warning in {zone} (+{rate_of_rise.get('pm25_rate', 0):.1f} ug/m3/s). "
                f"{triage['action']}"
            )
        if "SMOKE" in hazard_type or "GAS" in hazard_type:
            return (
                f"Abnormal smoke or gas buildup in {zone}. {triage['action']}"
            )
        if "THERMAL" in hazard_type:
            return (
                f"Elevated temperature ({sensors['temp_c']:.1f} C) detected in {zone}. "
                f"{triage['action']}"
            )
        return f"Patrolling {zone}. Environment normal."


class AgniAIEngine:
    """Combines Edge Impulse (.eim), OpenCV webcam vision, and sensor fusion."""

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self.advisor = IncidentAdvisor()

        self._vision_runner = None
        self._sensor_runner = None
        self._vision_http_url: str | None = None
        self._vision_http_dims: tuple[int, int] = (96, 96)
        self._sensor_http_url: str | None = None
        self._last_ei_probe_ts: float = 0.0
        self._cap = None
        self.camera_device_label: str = "Simulated" if cfg.simulate else "Searching USB UVC..."
        self._last_camera_scan_ts: float = 0.0
        self._cam_fail_streak: int = 0
        self._frame_lock = threading.Lock()
        self._last_jpeg: bytes = self._render_placeholder_jpeg("Camera Initializing")
        self._last_raw_jpeg: bytes | None = None
        self._latest_vision: dict[str, Any] = {
            "source": "initializing",
            "label": "normal",
            "score": 0.0,
        }
        self._sim_fire_flag: bool = False
        self._video_thread: threading.Thread | None = None
        self._video_running: bool = False
        self._prev_flame_mask: np.ndarray | None = None
        self._frame_counter: int = 0
        self._cached_boxes: list[tuple[int, int, int, int]] = []
        self._slope_history: deque[tuple[float, float, float, float]] = deque(maxlen=24)
        self._aruco_landmarks = {
            0: (0.40, 0.40, 45.0),
            1: (3.60, 0.40, 135.0),
            2: (3.60, 2.60, -135.0),
            3: (0.40, 2.60, -45.0),
        }
        self._aruco_detector = None
        if cv2 is not None and hasattr(cv2, "aruco"):
            try:
                dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
                params = cv2.aruco.DetectorParameters()
                self._aruco_detector = cv2.aruco.ArucoDetector(dictionary, params)
            except Exception:
                self._aruco_detector = None

        self.state: str = "PATROL" if cfg.auto_start_patrol else "IDLE"
        self._verify_started_at: float = 0.0
        self._last_alert_at: float = 0.0
        self._clear_since_at: float = 0.0

        self._init_edge_impulse()
        if not cfg.simulate:
            self._init_camera()

    def set_sim_fire(self, active: bool) -> None:
        self._sim_fire_flag = active

    def start_video_worker(self) -> None:
        """Start ~30 FPS capture thread with decoupled ~10 Hz AI inference."""
        if self._video_running:
            return
        self._video_running = True
        frame_delay = 1.0 / max(10, self._cfg.video_fps)

        def _worker() -> None:
            while self._video_running:
                t0 = time.time()
                vis = self.analyze_camera(sim_fire=self._sim_fire_flag)
                with self._frame_lock:
                    self._latest_vision = vis
                elapsed = time.time() - t0
                time.sleep(max(0.005, frame_delay - elapsed))

        self._video_thread = threading.Thread(target=_worker, daemon=True)
        self._video_thread.start()

    def get_latest_vision(self) -> dict[str, Any]:
        with self._frame_lock:
            return dict(self._latest_vision)

    @staticmethod
    def _docker_gateway_ip() -> str | None:
        try:
            with open("/proc/net/route", "r", encoding="utf-8") as f:
                for line in f.readlines()[1:]:
                    cols = line.strip().split()
                    if len(cols) >= 3 and cols[1] == "00000000":
                        hx = cols[2]
                        if len(hx) == 8:
                            octets = [str(int(hx[i : i + 2], 16)) for i in (6, 4, 2, 0)]
                            return ".".join(octets)
        except Exception:
            pass
        return None

    def _probe_ei_http(self) -> None:
        if requests is None:
            return
        self._last_ei_probe_ts = time.time()
        gw = self._docker_gateway_ip()
        if self._cfg.use_edge_impulse_vision and not self._vision_http_url:
            env_v = os.getenv("AGNI_EI_VISION_URL", "").strip().rstrip("/")
            urls = [u for u in (
                env_v,
                f"http://{gw}:1338" if gw else "",
                "http://172.17.0.1:1338",
                "http://127.0.0.1:1338",
                "http://agni-ei-vision:1337",
                "http://ei-classification-runner:1337",
                "http://ei-object-detection-runner:1337",
            ) if u]
            for u in urls:
                try:
                    res = requests.get(f"{u}/api/info", timeout=0.35)
                    if res.status_code == 200:
                        info = res.json()
                        mp = info.get("modelParameters", {})
                        w = int(mp.get("image_input_width", 96) or 96)
                        h = int(mp.get("image_input_height", 96) or 96)
                        if w > 0 and h > 0:
                            self._vision_http_dims = (w, h)
                        self._vision_http_url = u
                        break
                except Exception:
                    continue

        if self._cfg.use_edge_impulse_sensors and not self._sensor_http_url:
            env_s = os.getenv("AGNI_EI_SENSORS_URL", "").strip().rstrip("/")
            for u in [u for u in (
                env_s,
                f"http://{gw}:1339" if gw else "",
                "http://172.17.0.1:1339",
                "http://127.0.0.1:1339",
                "http://agni-ei-sensors:1337",
            ) if u]:
                try:
                    res = requests.get(f"{u}/api/info", timeout=0.35)
                    if res.status_code == 200:
                        self._sensor_http_url = u
                        break
                except Exception:
                    continue

    def _init_edge_impulse(self) -> None:
        self._probe_ei_http()
        if not EDGE_IMPULSE_AVAILABLE:
            return
        bricks_dir = "/home/arduino/.arduino-bricks/ei-models"
        vision_path = self._cfg.vision_eim_path
        if not os.path.exists(vision_path) and os.path.isdir(bricks_dir):
            matches = sorted(glob.glob(os.path.join(bricks_dir, "*vision*.eim"))) or sorted(
                glob.glob(os.path.join(bricks_dir, "*.eim"))
            )
            if matches:
                vision_path = matches[0]
        if self._cfg.use_edge_impulse_vision and os.path.exists(vision_path):
            try:
                runner = ImageImpulseRunner(vision_path)
                runner.init()
                self._vision_runner = runner
            except Exception:
                self._vision_runner = None

        sensors_path = self._cfg.sensors_eim_path
        if not os.path.exists(sensors_path) and os.path.isdir(bricks_dir):
            matches = sorted(glob.glob(os.path.join(bricks_dir, "*sensor*.eim")))
            if matches:
                sensors_path = matches[0]
        if self._cfg.use_edge_impulse_sensors and os.path.exists(sensors_path):
            try:
                runner = ImpulseRunner(sensors_path)
                runner.init()
                self._sensor_runner = runner
            except Exception:
                self._sensor_runner = None

    def _find_camera_candidates(self) -> list[tuple[Any, str]]:
        candidates: list[tuple[Any, str]] = []
        raw_cfg = str(self._cfg.camera_index).strip()
        if raw_cfg and raw_cfg.lower() != "auto":
            target: Any = int(raw_cfg) if raw_cfg.isdigit() else raw_cfg
            candidates.append((target, f"Configured ({raw_cfg})"))
            return candidates

        if os.name == "posix":
            # 1) Prefer stable USB UVC /dev/v4l/by-id links (excludes Qualcomm Venus codec nodes)
            by_id = sorted(glob.glob("/dev/v4l/by-id/*"))
            primary_links = [p for p in by_id if "-video-index0" in p]
            other_links = [p for p in by_id if p not in primary_links]
            for link in primary_links + other_links:
                candidates.append((link, os.path.basename(link)))

            # 2) Fallback: scan /sys/class/video4linux skipping venus/codec/isp/metadata nodes
            skip_tokens = ("venus", "codec", "isp", "camss", "metadata", "decoder", "encoder", "vdec", "venc")
            v4l_dirs = sorted(
                glob.glob("/sys/class/video4linux/video*"),
                key=lambda p: int(os.path.basename(p).replace("video", "") or 99),
            )
            for vdir in v4l_dirs:
                name_path = os.path.join(vdir, "name")
                dev_name = ""
                try:
                    with open(name_path, "r", encoding="utf-8", errors="ignore") as f:
                        dev_name = f.read().strip()
                except Exception:
                    pass
                if any(tok in dev_name.lower() for tok in skip_tokens):
                    continue
                dev_node = f"/dev/{os.path.basename(vdir)}"
                if os.path.exists(dev_node):
                    candidates.append((dev_node, f"{dev_node} ({dev_name or 'V4L2'})"))
        else:
            for idx in (0, 1, 2):
                candidates.append((idx, f"USB Camera #{idx}"))
        return candidates

    def _init_camera(self) -> None:
        if cv2 is None:
            self._cap = None
            self.camera_device_label = "OpenCV Unavailable"
            return
        self._last_camera_scan_ts = time.time()
        for target, label in self._find_camera_candidates():
            cap = None
            try:
                if os.name == "posix" and hasattr(cv2, "CAP_V4L2"):
                    cap = cv2.VideoCapture(target, cv2.CAP_V4L2)
                    if not cap.isOpened():
                        cap.release()
                        cap = cv2.VideoCapture(target)
                else:
                    cap = cv2.VideoCapture(target)
                if not cap.isOpened():
                    cap.release()
                    continue
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 480)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 360)
                cap.set(cv2.CAP_PROP_FPS, float(self._cfg.video_fps))
                ok, frame = cap.read()
                if ok and frame is not None and frame.size > 0:
                    self._cap = cap
                    self._cam_fail_streak = 0
                    self.camera_device_label = label
                    return
                cap.release()
            except Exception:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
        self._cap = None
        self.camera_device_label = "No USB Webcam (Hot-Plug Standby)"

    def _render_placeholder_jpeg(
        self, title: str, hazard_score: float = 0.0, sim_fire: bool = False
    ) -> bytes:
        if cv2 is None:
            if Image is not None and ImageDraw is not None:
                img = Image.new("RGB", (480, 360), (14, 19, 30))
                draw = ImageDraw.Draw(img)
                # Subtle grid lines + moving turret scan bar
                for gx in range(40, 480, 60):
                    draw.line([(gx, 24), (gx, 336)], fill=(26, 36, 56), width=1)
                for gy in range(40, 360, 60):
                    draw.line([(16, gy), (464, gy)], fill=(26, 36, 56), width=1)
                draw.rectangle([(12, 12), (468, 348)], outline=(52, 72, 104), width=2)

                sweep_x = int(240 + 165 * math.sin(time.time() * 1.4))
                draw.line([(sweep_x, 28), (sweep_x, 332)], fill=(40, 130, 180), width=2)
                draw.ellipse([(sweep_x - 10, 170), (sweep_x + 10, 190)], outline=(56, 189, 248), width=2)

                if sim_fire:
                    cx, cy = 248, 190
                    draw.ellipse([(cx - 46, cy - 46), (cx + 46, cy + 46)], fill=(230, 75, 20))
                    draw.ellipse([(cx - 24, cy - 22), (cx + 24, cy + 28)], fill=(255, 195, 30))
                    draw.rectangle([(cx - 64, cy - 64), (cx + 64, cy + 64)], outline=(239, 68, 68), width=3)
                    draw.text((cx - 58, cy - 82), "FLAME DETECTED 94%", fill=(255, 110, 110))

                draw.text((22, 22), title, fill=(235, 242, 252))
                draw.text(
                    (22, 326),
                    f"AI Score: {hazard_score * 100:.0f}%  |  Live Sim Stream",
                    fill=(110, 231, 183) if not sim_fire else (252, 165, 165),
                )
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=75)
                return buf.getvalue()
            return _FALLBACK_JPEG
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        frame[:] = (18, 22, 30)
        cv2.rectangle(frame, (8, 8), (312, 232), (48, 60, 82), 1)
        if sim_fire:
            cv2.circle(frame, (165, 130), 34, (0, 110, 255), -1)
            cv2.circle(frame, (165, 136), 18, (0, 220, 255), -1)
            cv2.rectangle(frame, (115, 82), (215, 178), (0, 60, 255), 2)
            cv2.putText(
                frame, "HAZARD 94%", (118, 76), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 80, 255), 2
            )
        cv2.putText(frame, title, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 240, 250), 1)
        cv2.putText(
            frame,
            f"AI Score: {hazard_score * 100:.0f}%",
            (16, 218),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (120, 220, 180),
            1,
        )
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        return buf.tobytes() if ok else b""

    def get_latest_jpeg(self) -> bytes:
        with self._frame_lock:
            return self._last_jpeg

    def capture_dataset_sample(self, label: str) -> dict[str, Any]:
        """Save the latest un-annotated frame into Edge Impulse dataset folder."""
        clean_label = "".join(ch for ch in label.lower() if ch.isalnum() or ch in ("_", "-")) or "normal"
        target_dir = os.path.join(self._cfg.dataset_dir, clean_label)
        os.makedirs(target_dir, exist_ok=True)
        fname = f"{clean_label}_{int(time.time() * 1000)}.jpg"
        fpath = os.path.join(target_dir, fname)
        with self._frame_lock:
            jpg = self._last_raw_jpeg or self._last_jpeg
        with open(fpath, "wb") as f:
            f.write(jpg)
        count = len([n for n in os.listdir(target_dir) if n.endswith(".jpg")])
        return {"ok": True, "label": clean_label, "file": fname, "class_count": count}

    def get_dataset_stats(self) -> dict[str, int]:
        if not os.path.isdir(self._cfg.dataset_dir):
            return {}
        stats: dict[str, int] = {}
        for entry in sorted(os.listdir(self._cfg.dataset_dir)):
            sub = os.path.join(self._cfg.dataset_dir, entry)
            if os.path.isdir(sub):
                stats[entry] = len([n for n in os.listdir(sub) if n.endswith(".jpg")])
        return stats

    def analyze_camera(self, sim_fire: bool = False) -> dict[str, Any]:
        """Run Edge Impulse vision .eim or OpenCV flame/bright-object detector."""
        if not self._cfg.simulate and self._cap is None and (time.time() - self._last_camera_scan_ts) >= 4.0:
            self._init_camera()

        if self._cap is None:
            score = 0.91 if sim_fire else 0.04
            label = "flame_detected" if sim_fire else "normal"
            title = (
                "UNO Q Vision (Simulated Feed)"
                if self._cfg.simulate
                else "UNO Q Live (Awaiting USB Webcam)"
            )
            jpg = self._render_placeholder_jpeg(title, hazard_score=score, sim_fire=sim_fire)
            with self._frame_lock:
                self._last_jpeg = jpg
            return {
                "source": "edge-impulse-sim" if (sim_fire and self._cfg.simulate) else ("opencv-sim" if self._cfg.simulate else "camera-standby"),
                "label": label,
                "score": score if self._cfg.simulate else 0.0,
            }

        ok, frame = self._cap.read()
        if not ok or frame is None:
            self._cam_fail_streak += 1
            if self._cam_fail_streak >= 15:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None
                self.camera_device_label = "Camera Disconnected (Re-scanning)"
            return {"source": "camera-unavailable", "label": "normal", "score": 0.0}
        self._cam_fail_streak = 0
        ok_raw, raw_buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if ok_raw:
            with self._frame_lock:
                self._last_raw_jpeg = raw_buf.tobytes()

        self._frame_counter += 1
        run_inference = (self._frame_counter % max(1, self._cfg.ai_vision_interval)) == 0
        cached = self.get_latest_vision()
        ai_source = cached.get("source", "opencv-hsv")
        ai_label = cached.get("label", "normal")
        ai_score = float(cached.get("score", 0.0))

        if not self._vision_http_url and (time.time() - self._last_ei_probe_ts) >= 12.0:
            self._probe_ei_http()

        if run_inference or ai_source == "initializing":
            ai_source = "opencv-hsv"
            ai_label = "normal"
            ai_score = 0.0
            ei_boxes: list[tuple[int, int, int, int]] = []
            fh, fw = frame.shape[:2]

            # 1) Edge Impulse .eim image classifier / FOMO (native runner OR HTTP sidecar)
            ei_res = None
            if self._vision_runner is not None:
                try:
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    features, _ = self._vision_runner.get_features_from_image(rgb)
                    ei_res = self._vision_runner.classify(features)
                except Exception:
                    ei_res = None
            elif self._vision_http_url and requests is not None and self._last_raw_jpeg:
                try:
                    r = requests.post(
                        f"{self._vision_http_url}/api/image",
                        files={"file": ("frame.jpg", io.BytesIO(self._last_raw_jpeg), "image/jpeg")},
                        timeout=0.5,
                    )
                    if r.status_code == 200:
                        ei_res = r.json()
                except Exception:
                    ei_res = None

            if ei_res:
                result_obj = ei_res.get("result", {})
                classification = result_obj.get("classification", {})
                bboxes = result_obj.get("bounding_boxes", [])
                if bboxes:
                    mw, mh = self._vision_http_dims
                    sx = fw / float(max(1, mw))
                    sy = fh / float(max(1, mh))
                    for bb in bboxes:
                        lbl = str(bb.get("label", ""))
                        val = float(bb.get("value", 0.0))
                        if any(k in lbl.lower() for k in ("fire", "flame", "smoke", "hazard")):
                            if val > ai_score:
                                ai_score = val
                                ai_label = lbl
                            bx = int(float(bb.get("x", 0)) * sx)
                            by = int(float(bb.get("y", 0)) * sy)
                            bw = max(14, int(float(bb.get("width", 16)) * sx))
                            bh = max(14, int(float(bb.get("height", 16)) * sy))
                            ei_boxes.append((bx, by, bw, bh))
                    ai_source = "edge-impulse-fomo"
                elif classification:
                    best_lbl = max(classification, key=classification.get)
                    best_val = float(classification[best_lbl])
                    ai_source = "edge-impulse-eim"
                    ai_label = best_lbl
                    if any(k in best_lbl.lower() for k in ("fire", "flame", "smoke", "hazard")):
                        ai_score = best_val
                    else:
                        ai_score = max(0.0, 1.0 - best_val) * 0.2

            # 2) OpenCV HSV flame-color + motion flicker check
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            lower_flame = np.array([0, 130, 190], dtype=np.uint8)
            upper_flame = np.array([32, 255, 255], dtype=np.uint8)
            mask = cv2.inRange(hsv, lower_flame, upper_flame)
            flame_ratio = float(np.count_nonzero(mask)) / float(mask.size)

            flicker_bonus = 0.0
            if self._prev_flame_mask is not None and self._prev_flame_mask.shape == mask.shape:
                diff = cv2.absdiff(mask, self._prev_flame_mask)
                flicker_ratio = float(np.count_nonzero(diff)) / float(mask.size)
                if flicker_ratio > 0.003:
                    flicker_bonus = 0.15
            self._prev_flame_mask = mask

            cv_score = min(1.0, (flame_ratio * 12.0) + flicker_bonus)
            if self._vision_runner is None and not self._vision_http_url:
                ai_score = cv_score
                ai_label = "flame_visual" if cv_score > 0.45 else "normal"
            else:
                ai_score = max(ai_score, cv_score * 0.85)

            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            boxes: list[tuple[int, int, int, int]] = list(ei_boxes)
            for cnt in contours:
                if cv2.contourArea(cnt) > 120:
                    boxes.append(cv2.boundingRect(cnt))
            self._cached_boxes = boxes

        aruco_hit = None
        if self._aruco_detector is not None and run_inference:
            try:
                corners, ids, _ = self._aruco_detector.detectMarkers(frame)
                if ids is not None and len(ids) > 0:
                    marker_id = int(ids[0][0])
                    if marker_id in self._aruco_landmarks:
                        mx, my, myaw = self._aruco_landmarks[marker_id]
                        aruco_hit = {"id": marker_id, "x": mx, "y": my, "yaw": myaw}
                    cv2.aruco.drawDetectedMarkers(frame, corners, ids)
            except Exception:
                pass

        # Draw cached AI overlays at full 30 FPS without stalling capture
        for (x, y, w, h) in self._cached_boxes:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 80, 255), 2)
        cv2.putText(
            frame,
            f"{ai_source}: {ai_label} ({ai_score * 100:.0f}%)",
            (8, 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 255, 180) if ai_score < 0.45 else (0, 80, 255),
            2,
        )
        ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 68])
        if ok_enc:
            with self._frame_lock:
                self._last_jpeg = buf.tobytes()

        return {
            "source": ai_source,
            "label": ai_label,
            "score": round(ai_score, 3),
            "aruco_hit": aruco_hit,
        }

    def _compute_rate_of_rise(self, sensors: dict[str, float]) -> dict[str, Any]:
        """Compute ~5s rolling slope to catch incipient smoldering before ignition."""
        now = time.time()
        self._slope_history.append(
            (now, sensors["pm25"], sensors["mq2_ratio"], sensors["temp_c"])
        )
        while self._slope_history and (now - self._slope_history[0][0]) > 6.0:
            self._slope_history.popleft()

        if len(self._slope_history) < 2:
            return {"pm25_rate": 0.0, "mq2_rate": 0.0, "temp_rate": 0.0, "early_smolder": False}

        oldest = self._slope_history[0]
        dt = max(0.5, now - oldest[0])
        pm_rate = (sensors["pm25"] - oldest[1]) / dt
        mq2_rate = (sensors["mq2_ratio"] - oldest[2]) / dt
        temp_rate = (sensors["temp_c"] - oldest[3]) / dt
        early_smolder = (
            pm_rate >= 10.0 or mq2_rate >= 0.14 or temp_rate >= 1.2
        ) and (sensors["pm25"] >= 45.0 or sensors["mq2_ratio"] >= 1.20 or sensors["temp_c"] >= 31.0)
        return {
            "pm25_rate": round(pm_rate, 1),
            "mq2_rate": round(mq2_rate, 2),
            "temp_rate": round(temp_rate, 2),
            "early_smolder": bool(early_smolder),
        }

    def evaluate_fusion(
        self, sensors: dict[str, float], vision: dict[str, Any], requested_mode: str
    ) -> dict[str, Any]:
        """Compute multi-sensor fusion risk, rate-of-rise smolder, and state machine."""
        rate_of_rise = self._compute_rate_of_rise(sensors)
        effective_temp = max(sensors["temp_c"], sensors.get("obj_temp_c", -99.0))

        # Normalize individual signals into [0, 1]
        pm_norm = min(1.0, max(0.0, (sensors["pm25"] - 35.0) / (self._cfg.pm25_danger_ugm3 - 35.0)))
        mq2_norm = min(
            1.0, max(0.0, (sensors["mq2_ratio"] - 1.05) / (self._cfg.gas_ratio_danger - 1.05))
        )
        mq135_norm = min(
            1.0, max(0.0, (sensors["mq135_ratio"] - 1.05) / (self._cfg.gas_ratio_danger - 1.05))
        )
        flame_norm = min(1.0, max(0.0, sensors["flame"]))
        temp_norm = min(
            1.0, max(0.0, (effective_temp - 30.0) / (self._cfg.temp_danger_c - 30.0))
        )
        vis_norm = float(vision["score"])

        # Optional Edge Impulse tabular sensor .eim inference (Python SDK OR HTTP sidecar)
        eim_sensor_score = None
        sensor_vec = [
            sensors["pm25"],
            sensors["mq2_ratio"],
            sensors["mq135_ratio"],
            sensors["flame"],
            sensors["temp_c"],
        ]
        if self._sensor_runner is not None:
            try:
                res = self._sensor_runner.classify(sensor_vec)
                cls = res.get("result", {}).get("classification", {})
                if cls:
                    eim_sensor_score = float(
                        max(cls.get("fire_confirmed", 0.0), cls.get("smoke_early", 0.0))
                    )
            except Exception:
                eim_sensor_score = None
        elif self._sensor_http_url and requests is not None:
            try:
                r = requests.post(
                    f"{self._sensor_http_url}/api/features",
                    json={"features": sensor_vec},
                    timeout=0.35,
                )
                if r.status_code == 200:
                    cls = r.json().get("result", {}).get("classification", {})
                    if cls:
                        eim_sensor_score = float(
                            max(cls.get("fire_confirmed", 0.0), cls.get("smoke_early", 0.0))
                        )
            except Exception:
                eim_sensor_score = None

        # Weighted fusion score
        weighted_score = (
            0.26 * pm_norm
            + 0.20 * mq2_norm
            + 0.12 * mq135_norm
            + 0.22 * flame_norm
            + 0.08 * temp_norm
            + 0.12 * vis_norm
        )

        # Require agreement from >= 2 modalities for fast confirmation (1.5s),
        # or sustained strong single-stimulus (2.6s) for safe smoke-free judge tests (IR/heat/smoke only).
        active_modalities = sum(
            [
                pm_norm >= 0.42,
                mq2_norm >= 0.40 or mq135_norm >= 0.45,
                flame_norm >= 0.42,
                temp_norm >= 0.45,
                vis_norm >= 0.48,
            ]
        )
        strong_single_stimulus = (
            pm_norm >= 0.90
            or mq2_norm >= 0.95
            or flame_norm >= 0.78
            or temp_norm >= 0.88
            or vis_norm >= 0.85
        )

        if eim_sensor_score is not None:
            confidence = round(0.55 * weighted_score + 0.45 * eim_sensor_score, 3)
        else:
            confidence = round(weighted_score, 3)

        # Boost confidence when multiple distinct physical modalities agree
        if active_modalities >= 2:
            confidence = round(min(1.0, max(confidence, 0.52 + 0.14 * active_modalities)), 3)
        elif strong_single_stimulus:
            confidence = round(max(confidence, 0.58), 3)
        elif rate_of_rise["early_smolder"]:
            confidence = round(max(confidence, 0.48), 3)

        # Determine dominant hazard label
        tags: list[str] = []
        if pm_norm >= 0.42:
            tags.append("SMOKE")
        if mq2_norm >= 0.40 or mq135_norm >= 0.45:
            tags.append("GAS")
        if flame_norm >= 0.42 or vis_norm >= 0.52:
            tags.append("FLAME")
        if temp_norm >= 0.45:
            tags.append("THERMAL")
        if not tags and rate_of_rise["early_smolder"]:
            tags.append("SMOLDER")
        hazard_type = " + ".join(tags) if tags else "NONE"

        now = time.time()
        newly_confirmed = False
        newly_cleared = False

        if requested_mode in ("IDLE", "WARMUP"):
            self.state = requested_mode
            self._verify_started_at = 0.0
            self._clear_since_at = 0.0
        elif self.state == "CONFIRMED_ALERT":
            # Hold alert for minimum judge-observation window, then auto-resume patrol if source cleared
            if confidence < self._cfg.auto_resume_clear_threshold and not strong_single_stimulus:
                if self._clear_since_at == 0.0:
                    self._clear_since_at = now
                elif (
                    (now - self._last_alert_at) >= self._cfg.alert_hold_before_auto_clear_s
                    and (now - self._clear_since_at) >= 2.5
                ):
                    self.state = requested_mode
                    self._verify_started_at = 0.0
                    self._clear_since_at = 0.0
                    newly_cleared = True
            else:
                self._clear_since_at = 0.0
                if strong_single_stimulus:
                    confidence = round(max(confidence, 0.78), 3)
        elif confidence >= self._cfg.confirmed_threshold and active_modalities >= 2:
            if self._verify_started_at == 0.0:
                self._verify_started_at = now
                self.state = "VERIFY"
            elif (now - self._verify_started_at) >= self._cfg.verify_duration_s:
                self.state = "CONFIRMED_ALERT"
                newly_confirmed = (now - self._last_alert_at) > 4.0
                if newly_confirmed:
                    self._last_alert_at = now
        elif strong_single_stimulus:
            if self._verify_started_at == 0.0:
                self._verify_started_at = now
                self.state = "VERIFY"
            elif (now - self._verify_started_at) >= self._cfg.single_sensor_verify_s:
                self.state = "CONFIRMED_ALERT"
                confidence = round(max(confidence, 0.78), 3)
                newly_confirmed = (now - self._last_alert_at) > 4.0
                if newly_confirmed:
                    self._last_alert_at = now
        elif confidence >= self._cfg.suspicious_threshold or rate_of_rise["early_smolder"]:
            if self._verify_started_at == 0.0:
                self._verify_started_at = now
            self.state = "VERIFY"
        else:
            self._verify_started_at = 0.0
            self.state = requested_mode

        hazard_level = "NONE"
        if self.state == "CONFIRMED_ALERT":
            hazard_level = "CRITICAL"
        elif self.state == "VERIFY":
            hazard_level = "WARNING"

        triage_hazard = hazard_type if hazard_level != "NONE" else "NONE"
        triage = self.advisor.classify_triage(triage_hazard, sensors, rate_of_rise)

        return {
            "state": self.state,
            "hazard_level": hazard_level,
            "hazard_type": hazard_type if hazard_level != "NONE" else "NONE",
            "confidence": confidence,
            "active_modalities": active_modalities,
            "newly_confirmed": newly_confirmed,
            "newly_cleared": newly_cleared,
            "rate_of_rise": rate_of_rise,
            "triage": triage,
            "ai_source": "edge-impulse-eim"
            if (self._vision_runner or self._vision_http_url or self._sensor_runner or self._sensor_http_url)
            else vision["source"],
        }

    def clear_alert(self) -> None:
        self._verify_started_at = 0.0
        self._clear_since_at = 0.0
        self.state = "PATROL"
