"""Persistent SQLite logging & CSV/JSON export (Judging Criterion 6.4)."""

import csv
import io
import json
import os
import sqlite3
import threading
import time
from typing import Any


class LogStorage:
    """Thread-safe local event, evidence snapshot, and telemetry archive."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._snap_dir = os.path.join(os.path.dirname(db_path), "snapshots")
        os.makedirs(self._snap_dir, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    event_type TEXT NOT NULL,
                    hazard_type TEXT NOT NULL,
                    triage_category TEXT NOT NULL DEFAULT '',
                    zone TEXT NOT NULL,
                    x REAL NOT NULL,
                    y REAL NOT NULL,
                    confidence REAL NOT NULL,
                    pm25 REAL NOT NULL,
                    mq2_ratio REAL NOT NULL,
                    mq135_ratio REAL NOT NULL,
                    flame REAL NOT NULL,
                    temp_c REAL NOT NULL,
                    snapshot_file TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL
                )
                """
            )
            # Safe schema migration if DB existed from earlier run
            cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(events)").fetchall()
            }
            if "triage_category" not in cols:
                conn.execute(
                    "ALTER TABLE events ADD COLUMN triage_category TEXT NOT NULL DEFAULT ''"
                )
            if "snapshot_file" not in cols:
                conn.execute(
                    "ALTER TABLE events ADD COLUMN snapshot_file TEXT NOT NULL DEFAULT ''"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS telemetry_samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    state TEXT NOT NULL,
                    x REAL NOT NULL,
                    y REAL NOT NULL,
                    yaw REAL NOT NULL,
                    pm25 REAL NOT NULL,
                    mq2_ratio REAL NOT NULL,
                    mq135_ratio REAL NOT NULL,
                    flame REAL NOT NULL,
                    temp_c REAL NOT NULL,
                    humidity REAL NOT NULL,
                    ultrasonic_cm REAL NOT NULL,
                    battery_v REAL NOT NULL,
                    confidence REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_setting(self, key: str, value: Any) -> None:
        raw = json.dumps(value)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, raw),
            )
            conn.commit()

    def load_all_settings(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            for r in rows:
                try:
                    out[r["key"]] = json.loads(r["value"])
                except Exception:
                    continue
        return out

    def clear_logs(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            ev_count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            smp_count = conn.execute("SELECT COUNT(*) FROM telemetry_samples").fetchone()[0]
            conn.execute("DELETE FROM events")
            conn.execute("DELETE FROM telemetry_samples")
            conn.commit()
        if os.path.isdir(self._snap_dir):
            for name in os.listdir(self._snap_dir):
                fpath = os.path.join(self._snap_dir, name)
                if os.path.isfile(fpath):
                    try:
                        os.remove(fpath)
                    except OSError:
                        pass
        return {"events_cleared": int(ev_count), "samples_cleared": int(smp_count)}

    def record_event(
        self,
        *,
        event_type: str,
        hazard_type: str,
        triage_category: str = "",
        zone: str,
        x: float,
        y: float,
        confidence: float,
        pm25: float,
        mq2_ratio: float,
        mq135_ratio: float,
        flame: float,
        temp_c: float,
        summary: str,
        snapshot_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        ts = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO events (
                    timestamp, event_type, hazard_type, triage_category, zone, x, y,
                    confidence, pm25, mq2_ratio, mq135_ratio, flame, temp_c, summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    event_type,
                    hazard_type,
                    triage_category,
                    zone,
                    round(x, 3),
                    round(y, 3),
                    round(confidence, 3),
                    round(pm25, 1),
                    round(mq2_ratio, 2),
                    round(mq135_ratio, 2),
                    round(flame, 3),
                    round(temp_c, 2),
                    summary,
                ),
            )
            event_id = cur.lastrowid
            snap_name = ""
            if snapshot_bytes:
                snap_name = f"event_{event_id}.jpg"
                with open(os.path.join(self._snap_dir, snap_name), "wb") as f:
                    f.write(snapshot_bytes)
                conn.execute(
                    "UPDATE events SET snapshot_file = ? WHERE id = ?",
                    (snap_name, event_id),
                )
            conn.commit()

        return {
            "id": event_id,
            "timestamp": ts,
            "event_type": event_type,
            "hazard_type": hazard_type,
            "triage_category": triage_category,
            "zone": zone,
            "x": round(x, 2),
            "y": round(y, 2),
            "confidence": round(confidence, 2),
            "pm25": round(pm25, 1),
            "mq2_ratio": round(mq2_ratio, 2),
            "mq135_ratio": round(mq135_ratio, 2),
            "flame": round(flame, 2),
            "temp_c": round(temp_c, 1),
            "snapshot_url": f"/api/events/{event_id}/snapshot.jpg" if snap_name else "",
            "summary": summary,
        }

    def get_event_snapshot(self, event_id: int) -> bytes | None:
        path = os.path.join(self._snap_dir, f"event_{event_id}.jpg")
        if os.path.exists(path):
            with open(path, "rb") as f:
                return f.read()
        return None

    def record_telemetry(self, payload: dict[str, Any]) -> None:
        sensors = payload["sensors"]
        pose = payload["pose"]
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_samples (
                    timestamp, state, x, y, yaw, pm25, mq2_ratio, mq135_ratio,
                    flame, temp_c, humidity, ultrasonic_cm, battery_v, confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["timestamp"],
                    payload["state"],
                    pose["x"],
                    pose["y"],
                    pose["yaw"],
                    sensors["pm25"],
                    sensors["mq2_ratio"],
                    sensors["mq135_ratio"],
                    sensors["flame"],
                    sensors["temp_c"],
                    sensors["humidity"],
                    sensors["ultrasonic_cm"],
                    sensors["battery_v"],
                    payload["confidence"],
                ),
            )
            conn.commit()

    def get_recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                snap = d.pop("snapshot_file", "")
                d["snapshot_url"] = (
                    f"/api/events/{d['id']}/snapshot.jpg" if snap else ""
                )
                out.append(d)
            return out

    def export_events_csv(self) -> str:
        rows = self.get_recent_events(limit=500)
        if not rows:
            return "id,timestamp,event_type,hazard_type,zone,x,y,confidence,pm25,mq2_ratio,mq135_ratio,flame,temp_c,summary\n"
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue()

    def export_events_json(self) -> str:
        return json.dumps(self.get_recent_events(limit=500), indent=2)

    def get_telemetry_replay(self, limit: int = 160) -> list[dict[str, Any]]:
        """Return chronological pose/sonar/sensor archive for mission timeline replay."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM telemetry_samples ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in reversed(rows)]
