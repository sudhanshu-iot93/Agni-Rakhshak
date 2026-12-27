"""Pose tracking, trail management, and named zone localization (Level 3)."""

from collections import deque
import math
import time
from typing import Any

from config import AppConfig


class LocalizationTracker:
    """Tracks rover (x, y, yaw), path trail, zones, and hazard pins."""

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self.trail: deque[dict[str, float]] = deque(maxlen=180)
        self.hazards: list[dict[str, Any]] = []
        self._last_trail_ts = 0.0

    def resolve_zone(self, x: float, y: float) -> str:
        for name, xmin, xmax, ymin, ymax in self._cfg.zones:
            if xmin <= x <= xmax and ymin <= y <= ymax:
                return name
        return "Zone A - Main Floor"

    def update_pose(self, x: float, y: float, yaw: float) -> dict[str, Any]:
        x_clamped = max(0.0, min(self._cfg.arena_width_m, x))
        y_clamped = max(0.0, min(self._cfg.arena_height_m, y))
        zone = self.resolve_zone(x_clamped, y_clamped)

        now = time.time()
        should_push = (now - self._last_trail_ts) >= 0.4
        if self.trail:
            last = self.trail[-1]
            dist = math.hypot(x_clamped - last["x"], y_clamped - last["y"])
            if dist < 0.04:
                should_push = False

        if should_push:
            self.trail.append(
                {
                    "x": round(x_clamped, 3),
                    "y": round(y_clamped, 3),
                    "yaw": round(yaw, 1),
                }
            )
            self._last_trail_ts = now

        return {
            "x": round(x_clamped, 3),
            "y": round(y_clamped, 3),
            "yaw": round(yaw, 1),
            "zone": zone,
            "trail": list(self.trail),
        }

    def add_hazard_pin(
        self,
        *,
        x: float,
        y: float,
        hazard_type: str,
        confidence: float,
        summary: str,
    ) -> dict[str, Any]:
        zone = self.resolve_zone(x, y)
        # Merge with recent nearby pin (<0.45m) to avoid cluttering the map
        for pin in self.hazards:
            if math.hypot(pin["x"] - x, pin["y"] - y) < 0.45:
                pin["confidence"] = round(max(pin["confidence"], confidence), 2)
                pin["hazard_type"] = hazard_type
                pin["summary"] = summary
                pin["timestamp"] = time.time()
                return pin

        pin = {
            "id": len(self.hazards) + 1,
            "x": round(x, 2),
            "y": round(y, 2),
            "zone": zone,
            "hazard_type": hazard_type,
            "confidence": round(confidence, 2),
            "summary": summary,
            "timestamp": time.time(),
        }
        self.hazards.append(pin)
        if len(self.hazards) > 25:
            self.hazards.pop(0)
        return pin

    def reset(self) -> None:
        self.trail.clear()
        self.hazards.clear()
