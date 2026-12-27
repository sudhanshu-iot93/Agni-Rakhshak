# Firebase Realtime Database + Local LAN Dual-Sync Setup

AgniRakshak uses **Local LAN (FastAPI + WebSockets)** as its zero-latency primary link **plus** **Firebase Realtime Database (RTDB)** for synchronized cloud access across your **React Web Dashboard**, **Flutter Android/Windows App**, **UNO Q Rover**, and **UNO R4 WiFi Beacon**.

> **Why Dual-Sync?** College hackathon Wi-Fi often has captive portals or intermittent drops. Local LAN ensures your live judging demo never freezes, while Firebase gives full remote/mobile visibility whenever internet is connected.

---

## 1. Create Firebase Realtime Database (2 Minutes)

1. Go to the [Firebase Console](https://console.firebase.google.com/) → **Create Project** (e.g., `agnirakshak-live`).
2. Left menu → **Build** → **Realtime Database** → **Create Database** → Start in **Test Mode** (for the hackathon demo; restrict rules afterward!).
3. Copy your database URL, e.g.:
   `https://agnirakshak-live-default-rtdb.firebaseio.com` *(no trailing slash)*.

---

## 2. Database Schema

All devices read/write the exact same lightweight JSON tree:

```json
{
  "agnirakshak": {
    "live": {
      "timestamp": 1766210000,
      "state": "PATROL",
      "hazard_level": "NONE",
      "confidence": 0.08,
      "pose": { "x": 1.25, "y": 0.80, "yaw": 42.0, "zone": "Zone A - Corridor" },
      "sensors": {
        "pm25": 18.4,
        "mq2": 112.0,
        "mq135": 95.0,
        "flame": 0.02,
        "temp_c": 27.4,
        "humidity": 52.1,
        "ultrasonic_cm": 68.5,
        "battery_v": 11.9
      },
      "motors": { "left_pwm": 150, "right_pwm": 150, "mode": "AUTO" },
      "ai": { "source": "fusion+opencv", "label": "normal", "score": 0.08 },
      "beacon": { "siren_active": false, "silenced": false, "last_ack_by": "" }
    },
    "commands": {
      "patrol": true,
      "beacon_siren": false,
      "silence_siren": false,
      "manual_move": "STOP"
    },
    "alerts": {
      "-alert_id_1": {
        "timestamp": 1766210050,
        "hazard_type": "SMOKE + FLAME",
        "zone": "Zone B - Electrical Bay",
        "x": 2.4,
        "y": 1.6,
        "confidence": 0.94,
        "summary": "Elevated smoke (285 ug/m3) and IR flame confirmed."
      }
    }
  }
}
```

---

## 3. Where to Paste Your Firebase URL

1. **Arduino UNO Q (`firmware/unoq_agnirakshak/python/config.py`):**
   Set `FIREBASE_DB_URL = "https://your-project-default-rtdb.firebaseio.com"` (leave empty `""` for pure LAN mode).
2. **Arduino UNO R4 WiFi Beacon (`firmware/uno_r4_beacon/uno_r4_beacon.ino`):**
   Set `FIREBASE_HOST = "your-project-default-rtdb.firebaseio.com"` (host only, without `https://`) alongside your Wi-Fi SSID/password and optional `UNOQ_HOST` IP for direct LAN polling.
3. **React Web Dashboard & Flutter App:**
   Paste the Firebase RTDB URL (and/or UNO Q LAN IP) directly inside the **Engineer Mode → Connection Settings** panel in the UI (saved automatically in browser `localStorage` / Flutter `SharedPreferences`, no rebuild required during the hackathon!).
