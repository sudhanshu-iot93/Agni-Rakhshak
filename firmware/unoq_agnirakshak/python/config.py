"""Configuration for Project AgniRakshak UNO Q Linux MPU."""

from dataclasses import dataclass, field
import os


@dataclass
class AppConfig:
    """Runtime settings controllable via environment variables or API."""

    # Server & Execution Mode
    simulate: bool = os.getenv("AGNI_SIMULATE", "false").lower() == "true"
    auto_start_patrol: bool = True
    host: str = os.getenv("AGNI_HOST", "0.0.0.0")
    port: int = int(os.getenv("AGNI_PORT", "8085"))

    # Cloud & Beacon Integration
    firebase_db_url: str = os.getenv("AGNI_FIREBASE_URL", "").rstrip("/")
    beacon_host: str = os.getenv("AGNI_BEACON_HOST", "")  # Auto-discovered via UDP 4210 or manual IP
    beacon_udp_port: int = int(os.getenv("AGNI_BEACON_UDP_PORT", "4210"))

    # Camera & Edge Impulse AI ("auto" skips Qualcomm Venus codec nodes on UNO Q)
    camera_index: str = os.getenv("AGNI_CAMERA_INDEX", "auto")
    camera_width: int = int(os.getenv("AGNI_CAMERA_WIDTH", "640"))
    camera_height: int = int(os.getenv("AGNI_CAMERA_HEIGHT", "480"))
    jpeg_quality: int = int(os.getenv("AGNI_JPEG_QUALITY", "76"))
    video_fps: int = 30
    ai_vision_interval: int = 3  # Background AI target rate (~10 Hz) decoupled from 30 FPS capture
    use_edge_impulse_vision: bool = True
    use_edge_impulse_sensors: bool = True
    vision_eim_path: str = os.getenv(
        "AGNI_VISION_EIM",
        os.path.join(os.path.dirname(__file__), "..", "models", "vision.eim"),
    )
    sensors_eim_path: str = os.getenv(
        "AGNI_SENSORS_EIM",
        os.path.join(os.path.dirname(__file__), "..", "models", "sensors.eim"),
    )
    sensors_mlp_path: str = os.getenv(
        "AGNI_SENSORS_MLP",
        os.path.join(os.path.dirname(__file__), "..", "models", "sensors_mlp.json"),
    )
    slm_url: str = os.getenv("AGNI_SLM_URL", "").strip().rstrip("/")
    dataset_dir: str = os.getenv(
        "AGNI_DATASET_DIR",
        os.path.join(os.path.dirname(__file__), "..", "dataset"),
    )

    # Arena Geometry & Dynamic Patrol Waypoints (meters)
    arena_width_m: float = 4.0
    arena_height_m: float = 3.0
    waypoints: list[list[float]] = field(
        default_factory=lambda: [[1.0, 0.75], [3.0, 0.75], [3.0, 2.25], [1.0, 2.25]]
    )

    # Multi-Sensor Baselines & Hazard Thresholds
    pm25_warn_ugm3: float = 110.0
    pm25_danger_ugm3: float = 210.0
    mq2_baseline_v: float = 0.85
    mq135_baseline_v: float = 0.85
    gas_ratio_warn: float = 1.45
    gas_ratio_danger: float = 2.00
    flame_warn: float = 0.35
    flame_danger: float = 0.62
    temp_warn_c: float = 36.0
    temp_danger_c: float = 44.0

    # Autonomous False-Alarm Filter & Auto-Resume Timing
    verify_duration_s: float = 1.5
    single_sensor_verify_s: float = 2.6
    suspicious_threshold: float = 0.42
    confirmed_threshold: float = 0.68
    alert_hold_before_auto_clear_s: float = 10.0
    auto_resume_clear_threshold: float = 0.28

    # Database Path
    db_path: str = os.path.join(os.path.dirname(__file__), "agnirakshak_logs.db")

    # Zone definitions: (name, x_min, x_max, y_min, y_max)
    zones: list[tuple[str, float, float, float, float]] = field(
        default_factory=lambda: [
            ("Zone A - Entrance Corridor", 0.0, 2.0, 0.0, 1.5),
            ("Zone B - Electrical Bay", 2.0, 4.0, 0.0, 1.5),
            ("Zone C - Storage Rack", 0.0, 2.0, 1.5, 3.0),
            ("Zone D - Chemical Shelf", 2.0, 4.0, 1.5, 3.0),
        ]
    )
