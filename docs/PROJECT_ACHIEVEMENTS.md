# Project AgniRakshak (`GITACVPS004`) — Engineering Achievements & System Status

**Problem Statement:** CHAKRAVYUH 2.0 (`GITACVPS004`) — *Autonomous Fire Detection, Multi-Sensor Fusion, Hazard Localization & Emergency Response*  
**GitHub Repository:** `https://github.com/sudhanshu-iot93/Agni-Rakhshak` (`main` @ `fd982c3`, with latest Phase 1–3 live UNO Q upgrades ready in working tree)

---

## 1. End-to-End Dual-Brain Rover Architecture Built

1. **Arduino UNO Q STM32U585 Real-Time MCU Firmware ([sketch.ino](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/sketch/sketch.ino), [OledWireMini.h](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/sketch/OledWireMini.h), [sketch.yaml](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/sketch/sketch.yaml)):**
   * **Zero-Touch Boot:** Boots into 4-second adaptive sensor calibration (`MODE_WARMUP`) and transitions automatically to autonomous 4-zone patrol (`MODE_PATROL`).
   * **Smooth Differential Drive (`L298N` on `TIM3`):** Trapezoidal PWM velocity ramping prevents motor jerk and battery brownouts; supports chassis L/R bias calibration (`set_trim`) and low-battery safe stop (`INA219` `< 9.9 V`).
   * **Obstacle Avoidance & Homing:** Sweeping pan turret (`MG996R` via `Arduino_HardwareServo` on `D9`) + 7-sector ultrasonic scan (`sonarBins[0..6]`) drives narrow-passage wall centering, widest-corridor turn selection, corner anti-trap escape, and autonomous `MODE_RETURN_HOME`.
   * **Closed-Loop Flame Tracking:** 4-way 360° IR array (`N=A3`, `E=A4`, `S=A5`, `W=D10` `INPUT_PULLUP`) performs proportional IR gradient turning and creeps safely to a `42–44 cm` inspection standoff (`MODE_VERIFY`).
   * **Deterministic Sensor Polling:** 280 µs pulsed `Sharp GP2Y1014AU0F` PM2.5 (`A0`), `MQ-2` (`A1`), `MQ-135` (`A2`), non-blocking I²C `AHT30` (`0x38`), optional `MPU6050` gyro yaw (`0x68`), optional `MLX90614` (`0x5A`) hotspot IR temp, plus self-test diagnostic bitmask (`diagMask`).
   * **Solved Core Hardware Bugs on Live Board:**
     * Replaced `arduino:zephyr 1.0.0`'s buggy `pulseIn()` (`K_MSEC` instead of `K_USEC`, which stalled `loop()` for ~12s) with a bounded `micros()` ultrasonic echo capture (`<= 22.5 ms`).
     * Replaced AVR-dependent `Adafruit_SSD1306` with zero-dependency Wire-only [`OledWireMini.h`](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/sketch/OledWireMini.h) displaying mode, pose, pan angle, sonar, IR, PM2.5, AHT30, MQ-2, IMU/MPU status, and live Wi-Fi IP (`0x3C`).
     * Compacted `RouterBridge` telemetry (`rpc_get_telemetry`) to `v2` CSV (`<= 150` bytes), safely below `Arduino_RouterBridge`'s 256-byte ceiling.

2. **Arduino UNO Q Qualcomm `QRB2210` Linux MPU Server ([main.py](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/python/main.py), [ai_engine.py](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/python/ai_engine.py), [localization.py](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/python/localization.py), [storage.py](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/python/storage.py), [config.py](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/python/config.py)):**
   * **Decoupled Zero-Lag Video Engine:** Captures USB UVC webcams (auto-skipping Qualcomm codec nodes `/dev/video0–1` with 4s hot-plug retry) OR incoming Wi-Fi browser/phone frames (`POST /api/camera/push`) at ~30 FPS (`CAP_PROP_BUFFERSIZE = 1`), overlays tactical HUD + cached bounding boxes, and wakes `/api/video_feed` streams via `threading.Condition` (`wait_next_frame`) while running AI inference separately at ~10 Hz.
   * **Multi-Sensor Fusion & Triage (`AgniAIEngine` & `IncidentAdvisor`):** Fuses Edge Impulse `.eim` + OpenCV HSV flame/flicker + PM2.5/MQ-2/MQ-135/4-way IR/AHT30 + 6s rate-of-rise early smolder detector, classifies emergency triage (`ACTIVE_OPEN_FLAME`, `ELECTRICAL_OVERHEAT`, `INCIPIENT_SMOLDER`, `TOXIC_GAS_LEAK`), enforces an **Electrical-Fire Water Lockout** on `dry_pump`, and auto-clears/resumes patrol after hazard normalization.
   * **Localization & Persistence:** Clamped arena odometry + `DICT_4X4_50` ArUco visual drift resets + `project_hazard_pose()` hazard pin projection along turret heading, backed by SQLite telemetry/event logs, evidence JPEG snapshots, CSV/JSON export (`/api/logs/export`), printable incident audit report (`/api/report`), pre-flight self-test (`/api/preflight`), and chronological mission replay (`/api/replay`).
   * **Non-Blocking Cloud, Beacon & Auto-Boot:** Background daemon worker queues Beacon HTTP + Firebase RTDB sync without blocking the 4 Hz loop; UDP `:4210` listener auto-discovers the UNO R4 Beacon IP; configured as boot default app (`arduino-app-cli properties set default user:agnirakshak`) serving built React SPA directly on `:8085`.

---

## 2. Edge Impulse AI Dataset, Training & On-Device Deployment

1. **Curated Vision & Sensor Datasets ([ml_training](file:///c:/Users/sudha/chakravyuh%20hackathon/ml_training)):**
   * **Vision (`ei_vision_dataset` via [download_and_prepare.py](file:///c:/Users/sudha/chakravyuh%20hackathon/ml_training/download_and_prepare.py)):** Downloaded, extracted, validated (`0` corrupt), and deduplicated (`72` dupes removed) **`3,579` real `320×240` RGB JPEGs** from `DeepQuestAI/Fire-Smoke-Dataset` (v1) + `CAIR`:
     * Training (`3,153`): `normal` (`1,330`), `flame_source` (`930`), `smoke_hazard` (`893`).
     * Testing (`426`): `normal` (`207`), `flame_source` (`119`), `smoke_hazard` (`100`).
     * Uploaded all **`3,579` images (`0` failures)** via [upload_to_edge_impulse.py](file:///c:/Users/sudha/chakravyuh%20hackathon/ml_training/upload_to_edge_impulse.py) into Edge Impulse project `1201178`.
   * **Sensors (`ei_sensors_dataset` via [generate_sensors_dataset.py](file:///c:/Users/sudha/chakravyuh%20hackathon/ml_training/generate_sensors_dataset.py)):** Generated **`760` balanced `4 Hz` CSV sequences (`9,120` rows)** across `normal`, `smoke_early`, `fire_confirmed`, and `false_alarm_light` (`100%` 5-fold CV local RandomForest baseline; ready for a second Edge Impulse project).
2. **Trained & Deployed Vision `.eim` on UNO Q:**
   * Trained **`MobileNetV2 160×160 0.35`** (`35` cycles, `lr = 0.001`, `Unoptimized (float32)`) achieving **`91.4%` validation accuracy**, **`0.52` loss**, and **`0.98` ROC AUC** (`FLAME_SOURCE: 92.6%`, `NORMAL: 92.6%`, `SMOKE_HAZARD: 88.3%`).
   * Built & downloaded the **`arduino-uno-q` (`float32`)** `.eim` binary (`15,478,776` bytes / `14.76 MB`, 64-bit ARM64 ELF) via [fetch_eim.py](file:///c:/Users/sudha/chakravyuh%20hackathon/ml_training/fetch_eim.py) and deployed persistently on UNO Q inside `agni-ei-vision` (`ghcr.io/arduino/app-bricks/ei-models-runner:0.12.1` on `:1338`).
   * Added `/api/dataset/capture` and `/api/dataset/stats` for capturing live competition-room frames once your USB camera is attached.

---

## 3. Multi-Platform Apps, Emergency Beacon & Documentation

* **React Web Dashboard ([apps/web-dashboard](file:///c:/Users/sudha/chakravyuh%20hackathon/apps/web-dashboard)):** Full-width responsive Command Center with same-menu **Responder** (simple) / **Engineer** (technical) switchable profiles, TTS voice alerts, auto-detect LAN/Firebase/Demo sync, live 2D arena map & sonar radar, MJPEG player (`FPS` badge, `HUD` toggle, auto-reconnect watchdog, Snapshot, **Use Device Cam** browser streamer), Pre-Flight diagnostics, Mission Timeline Replay slider, Return Home, water-lockout warning, and audit exports — compiled and bundled directly into `firmware/unoq_agnirakshak/python/static_ui/`.
* **Flutter Android & Windows App ([apps/mobile-desktop-flutter](file:///c:/Users/sudha/chakravyuh%20hackathon/apps/mobile-desktop-flutter)):** Matching Responder/Engineer UI, live arena map & sonar painters, MJPEG stream viewer, WebSocket/Firebase sync, and responsive phone + desktop layouts.
* **Arduino UNO R4 WiFi Desk Beacon ([uno_r4_beacon.ino](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/uno_r4_beacon/uno_r4_beacon.ino)):** 12×8 LED Matrix status animations, `0x3C` SSD1306 OLED, dual-tone siren (`D8`), pushbutton silence/test (`D2`), LAN CORS HTTP server (`:80`), optional Firebase RTDB polling, and UDP `:4210` auto-discovery broadcast.
* **Guides & Deployment Tooling:** [README.md](file:///c:/Users/sudha/chakravyuh%20hackathon/README.md), [HARDWARE_WIRING_GUIDE.md](file:///c:/Users/sudha/chakravyuh%20hackathon/docs/HARDWARE_WIRING_GUIDE.md), [EDGE_IMPULSE_SETUP.md](file:///c:/Users/sudha/chakravyuh%20hackathon/docs/EDGE_IMPULSE_SETUP.md), [FIREBASE_SETUP.md](file:///c:/Users/sudha/chakravyuh%20hackathon/docs/FIREBASE_SETUP.md), [deploy_to_unoq.ps1](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/unoq_agnirakshak/scripts/deploy_to_unoq.ps1), and [start_demo.ps1](file:///c:/Users/sudha/chakravyuh%20hackathon/start_demo.ps1).

---

## 4. Verified Results So Far & Remaining Physical Items

### Observed Verified Checks (Last Run Before Handoff)
* **UNO Q STM32 Firmware:** Compiled (`119,332` bytes flash / `50,676` bytes RAM on `arduino:zephyr 1.0.0`) and flashed cleanly onto device `2829847043`.
* **Live UNO Q Runtime over Wi-Fi (`http://10.151.120.178:8085/`):**
  * `GET /` `200 OK` | `GET /api/preflight` `200 OK` | `GET /api/replay` (`160` samples) | `GET /api/health` (`mcu_connected: true`, `camera_fps: 29.9`, `edge_impulse_vision: true`, `vision_http_url: http://172.19.0.1:1338`).
  * Real inference on `vision.eim` container (`14–24 ms` per frame); `POST /api/camera/push` with real flame test JPEG returned `"ai": {"source": "edge-impulse-eim", "label": "flame_source", "vision_score": 1.0}`; 15-frame `/api/video_feed` burst measured `23.9 FPS` end-to-end over Wi-Fi.
* **Host Builds & Tests:** React `vite build` (`2.99s`), Python `py_compile` + FastAPI `TestClient` (`PHASE_1_2_BACKEND_VERIFIED`), Flutter `flutter analyze --no-pub` (`No issues found!`) and `flutter test --no-pub` (`2/2` passed).

### Remaining Steps for Final Hardware Trials
1. Wire the 4WD rover chassis, L298N, 3S battery + 5V/3.3V bucks, 3.3V dividers, sensors, OLED, turret servo, and USB UVC webcam per [HARDWARE_WIRING_GUIDE.md](file:///c:/Users/sudha/chakravyuh%20hackathon/docs/HARDWARE_WIRING_GUIDE.md).
2. Flash [uno_r4_beacon.ino](file:///c:/Users/sudha/chakravyuh%20hackathon/firmware/uno_r4_beacon/uno_r4_beacon.ino) onto the Arduino UNO R4 WiFi with your Wi-Fi SSID/password.
3. *(Optional)* Upload [ei_sensors_dataset](file:///c:/Users/sudha/chakravyuh%20hackathon/ml_training/ei_sensors_dataset) to a second Edge Impulse project for `sensors.eim`, print 4 corner `DICT_4X4_50` ArUco tags, and push the latest Phase 1–3 working-tree updates to GitHub (`fd982c3` -> `HEAD`).
