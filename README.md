# Project AgniRakshak (`GITACVPS004`) — Complete System Monorepo

> **CHAKRAVYUH 2.0 Hackathon** | *Autonomous Fire Detection, Multi-Sensor Fusion, Hazard Localization & Emergency Response*

AgniRakshak upgrades an existing 4WD EC rover chassis (L298N + IR Flame + Ultrasonic + OLED + Dry Pump) with the **Arduino UNO Q** dual-brain platform (`Qualcomm QRB2210` Linux + `STM32U585` MCU), **AeroSense Edge** environmental sensors (`Sharp GP2Y1014AU0F PM2.5`, `MQ-2`, `MQ-135`, `AHT30`), **Edge Impulse** AI inference, an **Arduino UNO R4 WiFi Desk Beacon**, **React Web Dashboard**, and **Flutter Android + Windows App** with **Firebase RTDB + Local LAN Dual-Sync**.

---

## Repository Structure

```text
.
├── README.md                              # Overview & quick-start guide
├── docs/
│   ├── HARDWARE_WIRING_GUIDE.md           # Full UNO Q + L298N + 3.3V divider + Power + UNO R4 Beacon wiring
│   ├── EDGE_IMPULSE_SETUP.md              # Training & deploying .eim models on UNO Q + future SLM hook
│   └── FIREBASE_SETUP.md                  # Firebase RTDB setup + offline-first LAN sync guide
├── firmware/
│   ├── unoq_agnirakshak/                  # Arduino App Lab project for Arduino UNO Q
│   │   ├── app.yaml                       # App Lab manifest
│   │   ├── sketch/
│   │   │   ├── sketch.ino                 # STM32U585 real-time firmware (L298N, Sharp 280us, AHT30, OLED, IMU, Bridge RPC)
│   │   │   └── sketch.yaml                # arduino:zephyr:unoq build profile
│   │   └── python/
│   │       ├── main.py                    # Linux MPU server: RPC bridge, FastAPI/WS, Firebase, Beacon push
│   │       ├── ai_engine.py               # Edge Impulse (.eim) + OpenCV flame check + 3-stage false-alarm fusion
│   │       ├── localization.py            # (x, y, yaw) dead reckoning + arena zone mapping
│   │       ├── storage.py                 # Persistent SQLite/JSON event logs + CSV/JSON export (Judging 6.4)
│   │       ├── config.py                  # Thresholds, Wi-Fi/Firebase/Beacon config, Simulator mode
│   │       └── requirements.txt
│   └── uno_r4_beacon/
│       └── uno_r4_beacon.ino              # UNO R4 WiFi Desk Beacon (12x8 LED Matrix + OLED + Siren + HTTP/Firebase)
└── apps/
    ├── web-dashboard/                     # React + Vite Dashboard (Responder + Engineer switchable profiles)
    └── mobile-desktop-flutter/            # Flutter Android & Windows App (Responder + Engineer switchable profiles)
```

---

## Key Engineering Highlights

1. **Dual-Profile UI/UX (Web, Android, Windows):**
   - **Responder Mode (Default, Non-Technical):** Plain-English safety banner (`ALL CLEAR`, `INVESTIGATING`, `FIRE DETECTED`), live 2D arena map with hazard pin, webcam confirmation snapshot, and one-tap **Start/Pause Patrol** & **Trigger/Silence Beacon Siren** buttons.
   - **Engineer Mode (Same Top Menu Toggle):** Live PM2.5 / MQ-2 / MQ-135 / IR Flame / AHT30 charts, Edge Impulse confidence, `(x, y, yaw°)` pose & L298N PWM telemetry, battery voltage, **Export CSV/JSON Logs**, manual rover D-pad, and connection/simulation controls.
2. **Offline-Proof Dual Sync (Local LAN + Firebase RTDB):**
   - **Local LAN Primary:** The UNO Q hosts a FastAPI + WebSocket server on port `8085` with SQLite persistence so demos work on a phone hotspot with zero internet dependency.
   - **Firebase Cloud Sync:** When internet is available, UNO Q mirrors live telemetry & alerts to Firebase Realtime Database so React, Flutter (Android/Windows), and the UNO R4 Beacon stay synchronized anywhere.
3. **False-Alarm Reduction State Machine (Judging 6.1):**
   - `PATROL` → `VERIFY` (stops for ~1.5 s to cross-verify PM2.5 + MQ-2 + MQ-135 + IR Flame + AHT30 + Webcam/Edge Impulse) → `CONFIRMED_ALERT`.
4. **Hardware-Safe 3.3V Integration on UNO Q:**
   - Dedicated resistor dividers protect UNO Q's 3.3V pins (`A0–A5`, `ECHO`) from 5V sensor signals (`Sharp GP2Y1014`, `MQ-2`, `MQ-135`, `HC-SR04`), PWM timers stay separated (`TIM3` for L298N motors, `TIM4` for pan servo), and open-wire probes isolate disconnected IR channels safely.
5. **Production Navigation, Safety & Operator Controls:**
   - Real-time 2D ultrasonic occupancy grid + thermal plume heatmap + A\* obstacle-avoiding `RETURN_HOME`.
   - Armed `MODE_SUPPRESS` nozzle sweep guarded by electrical-fire (`CO2 Only`) lockout, `900 ms` manual-drive deadman watchdog, hold-to-drive + `WASD` control, L/R wheel polarity swap, `180°` webcam flip, SQLite persisted configuration, and `Clear Logs`.
   - UNO R4 Beacon automatically falls back to a `192.168.4.1` SoftAP setup portal (`AgniBeacon-Setup`) with `EEPROM` credential storage if venue Wi-Fi changes.

---

## Quick Start

1. **Hardware Wiring:** Follow [HARDWARE_WIRING_GUIDE.md](docs/HARDWARE_WIRING_GUIDE.md).
2. **Arduino UNO Q Rover:** Open `firmware/unoq_agnirakshak` in **Arduino App Lab** (or run `python/main.py --simulate` on any PC for instant software testing without hardware!).
3. **UNO R4 WiFi Beacon:** Flash `firmware/uno_r4_beacon/uno_r4_beacon.ino` via Arduino IDE (`WiFiS3`, `Arduino_LED_Matrix`, `Adafruit_SSD1306`, `Adafruit_GFX`).
4. **React Web Dashboard:**
   ```bash
   cd apps/web-dashboard
   npm install
   npm run dev
   ```
5. **Flutter Android & Windows App:**
   ```bash
   cd apps/mobile-desktop-flutter
   flutter pub get
   flutter run -d windows   # or -d android
   ```
