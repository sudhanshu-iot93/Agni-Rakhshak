"""Pose tracking, 2D occupancy SLAM-lite, A* safe return, thermal heatmap, and zone localization."""

from collections import deque
import heapq
import math
import time
from typing import Any

from config import AppConfig


class LocalizationTracker:
    """Tracks rover (x, y, yaw), 2D occupancy grid, thermal plume heatmap, and hazard pins."""

    CELL_M = 0.25

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self.trail: deque[dict[str, float]] = deque(maxlen=180)
        self.breadcrumbs: deque[list[float]] = deque(maxlen=40)
        self.hazards: list[dict[str, Any]] = []
        self.waypoints: list[list[float]] = [list(wp) for wp in cfg.waypoints]
        self.priority_rescan: dict[str, Any] | None = None
        self.rth_path: list[list[float]] = []
        self.plume_vector: dict[str, Any] = {"active": False, "dir_deg": 0.0, "label": "Stable Ambient"}
        self._last_trail_ts = 0.0
        self._last_heat_ts = 0.0
        self._plume_history: deque[tuple[float, float, float, float]] = deque(maxlen=20)
        self._init_grids()

    def _init_grids(self) -> None:
        self.grid_cols = max(6, min(48, int(round(self._cfg.arena_width_m / self.CELL_M))))
        self.grid_rows = max(6, min(48, int(round(self._cfg.arena_height_m / self.CELL_M))))
        self._occ_grid = [[0.0] * self.grid_cols for _ in range(self.grid_rows)]
        self._heat_grid = [[0.0] * self.grid_cols for _ in range(self.grid_rows)]
        self.rth_path = []

    def _to_cell(self, x: float, y: float) -> tuple[int, int]:
        cw = self._cfg.arena_width_m / self.grid_cols
        ch = self._cfg.arena_height_m / self.grid_rows
        c = max(0, min(self.grid_cols - 1, int(x / max(1e-4, cw))))
        r = max(0, min(self.grid_rows - 1, int(y / max(1e-4, ch))))
        return c, r

    def _to_world(self, c: int, r: int) -> list[float]:
        cw = self._cfg.arena_width_m / self.grid_cols
        ch = self._cfg.arena_height_m / self.grid_rows
        return [round((c + 0.5) * cw, 2), round((r + 0.5) * ch, 2)]

    def set_arena(
        self,
        width_m: float | None = None,
        height_m: float | None = None,
        waypoints: list[list[float]] | None = None,
    ) -> None:
        dims_changed = False
        if width_m is not None and 1.5 <= width_m <= 12.0:
            new_w = round(float(width_m), 2)
            dims_changed = dims_changed or abs(new_w - self._cfg.arena_width_m) > 0.05
            self._cfg.arena_width_m = new_w
        if height_m is not None and 1.5 <= height_m <= 12.0:
            new_h = round(float(height_m), 2)
            dims_changed = dims_changed or abs(new_h - self._cfg.arena_height_m) > 0.05
            self._cfg.arena_height_m = new_h

        hw = self._cfg.arena_width_m * 0.5
        hh = self._cfg.arena_height_m * 0.5
        self._cfg.zones = [
            ("Zone A - Entrance Corridor", 0.0, hw, 0.0, hh),
            ("Zone B - Electrical Bay", hw, self._cfg.arena_width_m, 0.0, hh),
            ("Zone C - Storage Rack", 0.0, hw, hh, self._cfg.arena_height_m),
            ("Zone D - Chemical Shelf", hw, self._cfg.arena_width_m, hh, self._cfg.arena_height_m),
        ]
        if dims_changed:
            self._init_grids()

        if waypoints and len(waypoints) >= 2:
            cleaned = [
                [
                    round(max(0.2, min(self._cfg.arena_width_m - 0.2, float(wp[0]))), 2),
                    round(max(0.2, min(self._cfg.arena_height_m - 0.2, float(wp[1]))), 2),
                ]
                for wp in waypoints[:6]
                if len(wp) >= 2
            ]
            if len(cleaned) >= 2:
                self.waypoints = cleaned
                self._cfg.waypoints = cleaned

    def nearest_waypoint_idx(self, x: float, y: float) -> int:
        if not self.waypoints:
            return 0
        return min(
            range(len(self.waypoints)),
            key=lambda i: math.hypot(self.waypoints[i][0] - x, self.waypoints[i][1] - y),
        )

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
            if not self.breadcrumbs or math.hypot(
                x_clamped - self.breadcrumbs[-1][0], y_clamped - self.breadcrumbs[-1][1]
            ) >= 0.45:
                self.breadcrumbs.append([round(x_clamped, 2), round(y_clamped, 2)])

        return {
            "x": round(x_clamped, 3),
            "y": round(y_clamped, 3),
            "yaw": round(yaw, 1),
            "zone": zone,
            "trail": list(self.trail),
        }

    def update_occupancy(
        self, x: float, y: float, yaw_deg: float, sonar_scan: list[dict[str, float]]
    ) -> None:
        """Ray-cast sonar bins into the 2D occupancy grid (SLAM-lite)."""
        rc, rr = self._to_cell(x, y)
        self._occ_grid[rr][rc] = max(-1.0, self._occ_grid[rr][rc] - 0.35)

        for b in sonar_scan:
            dist_cm = float(b.get("cm", 120.0))
            if dist_cm < 12.0 or dist_cm > 220.0:
                continue
            angle = float(b.get("angle", 90.0))
            world_rad = math.radians(yaw_deg + (angle - 90.0))
            ray_m = min(1.55, dist_cm / 100.0)
            steps = max(1, int(ray_m / 0.16))
            for s in range(1, steps):
                d = (s / float(steps)) * (ray_m - 0.08)
                fx = x + d * math.cos(world_rad)
                fy = y + d * math.sin(world_rad)
                if 0.0 <= fx <= self._cfg.arena_width_m and 0.0 <= fy <= self._cfg.arena_height_m:
                    fc, fr = self._to_cell(fx, fy)
                    self._occ_grid[fr][fc] = max(-1.0, self._occ_grid[fr][fc] - 0.12)
            if 15.0 <= dist_cm <= 145.0:
                hx = x + ray_m * math.cos(world_rad)
                hy = y + ray_m * math.sin(world_rad)
                if 0.05 <= hx <= self._cfg.arena_width_m - 0.05 and 0.05 <= hy <= self._cfg.arena_height_m - 0.05:
                    hc, hr = self._to_cell(hx, hy)
                    self._occ_grid[hr][hc] = min(1.0, self._occ_grid[hr][hc] + 0.38)

    def update_heatmap(self, x: float, y: float, sensors: dict[str, float]) -> None:
        """Accumulate thermal/gas/particulate spatial intensity and estimate plume drift."""
        now = time.time()
        if (now - self._last_heat_ts) < 0.2:
            return
        self._last_heat_ts = now

        for r in range(self.grid_rows):
            row = self._heat_grid[r]
            for c in range(self.grid_cols):
                if row[c] > 0.01:
                    row[c] *= 0.992
                else:
                    row[c] = 0.0

        pm_r = max(0.0, min(1.0, (sensors.get("pm25", 0.0) - 35.0) / 160.0))
        gas_r = max(0.0, min(1.0, (sensors.get("mq2_ratio", 1.0) - 1.08) / 1.2))
        eff_t = max(sensors.get("temp_c", 26.0), sensors.get("obj_temp_c", -99.0))
        tmp_r = max(0.0, min(1.0, (eff_t - 30.0) / 22.0))
        cell_risk = max(pm_r, gas_r, tmp_r, min(1.0, sensors.get("flame", 0.0) * 0.95))

        cc, cr = self._to_cell(x, y)
        self._heat_grid[cr][cc] = max(self._heat_grid[cr][cc], min(1.0, cell_risk))

        # Estimate plume drift direction from weighted thermal/gas centroid shift
        num_x = 0.0
        num_y = 0.0
        tot = 0.0
        for r in range(self.grid_rows):
            for c in range(self.grid_cols):
                v = self._heat_grid[r][c]
                if v >= 0.18:
                    wx, wy = self._to_world(c, r)
                    num_x += wx * v
                    num_y += wy * v
                    tot += v
        if tot >= 0.25:
            cx, cy = num_x / tot, num_y / tot
            self._plume_history.append((now, cx, cy, tot))
            if len(self._plume_history) >= 4:
                old = self._plume_history[0]
                dx, dy = cx - old[1], cy - old[2]
                if math.hypot(dx, dy) >= 0.12:
                    deg = (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0
                    dirs = ["E", "NE", "N", "NW", "W", "SW", "S", "SE"]
                    cardinal = dirs[int((deg + 22.5) // 45.0) % 8]
                    target_z = self.resolve_zone(
                        max(0.1, min(self._cfg.arena_width_m - 0.1, cx + dx * 2.5)),
                        max(0.1, min(self._cfg.arena_height_m - 0.1, cy + dy * 2.5)),
                    )
                    short_z = target_z.split("-")[0].strip()
                    self.plume_vector = {
                        "active": True,
                        "dir_deg": round(deg, 1),
                        "label": f"Spreading {cardinal} -> {short_z}",
                    }
                    return
            self.plume_vector = {
                "active": True,
                "dir_deg": 0.0,
                "label": f"Localized Hotspot in {self.resolve_zone(cx, cy).split('-')[0].strip()}",
            }
        else:
            self.plume_vector = {"active": False, "dir_deg": 0.0, "label": "Stable Ambient"}

    def plan_safe_return(
        self, start_x: float, start_y: float, goal_x: float = 0.5, goal_y: float = 0.5
    ) -> list[list[float]]:
        """Plan collision-free A* path around mapped obstacles (max 6 MCU waypoints)."""
        sc, sr = self._to_cell(start_x, start_y)
        gc, gr = self._to_cell(goal_x, goal_y)

        if (sc, sr) == (gc, gr):
            self.rth_path = [[round(goal_x, 2), round(goal_y, 2)]]
            return self.rth_path

        def _is_blocked(c: int, r: int) -> bool:
            if (c, r) in ((sc, sr), (gc, gr)):
                return False
            return self._occ_grid[r][c] > 0.30

        pq: list[tuple[float, int, int]] = [(0.0, sc, sr)]
        came: dict[tuple[int, int], tuple[int, int] | None] = {(sc, sr): None}
        g_cost: dict[tuple[int, int], float] = {(sc, sr): 0.0}

        neighbors = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
                     (-1, -1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (1, 1, 1.414)]
        found = False
        while pq:
            _f, cc, cr = heapq.heappop(pq)
            if (cc, cr) == (gc, gr):
                found = True
                break
            cur_g = g_cost[(cc, cr)]
            for dc, dr, step_cost in neighbors:
                nc, nr = cc + dc, cr + dr
                if not (0 <= nc < self.grid_cols and 0 <= nr < self.grid_rows):
                    continue
                if _is_blocked(nc, nr):
                    continue
                if dc != 0 and dr != 0 and (_is_blocked(cc + dc, cr) or _is_blocked(cc, cr + dr)):
                    continue
                # Slight proximity penalty near obstacles to hug corridor centers
                wall_pen = 0.35 if any(
                    0 <= nc + ac < self.grid_cols
                    and 0 <= nr + ar < self.grid_rows
                    and self._occ_grid[nr + ar][nc + ac] > 0.30
                    for ac, ar in ((-1, 0), (1, 0), (0, -1), (0, 1))
                ) else 0.0
                ng = cur_g + step_cost + wall_pen
                if ng < g_cost.get((nc, nr), 1e9):
                    g_cost[(nc, nr)] = ng
                    h = math.hypot(gc - nc, gr - nr)
                    came[(nc, nr)] = (cc, cr)
                    heapq.heappush(pq, (ng + h, nc, nr))

        if found:
            raw_cells: list[tuple[int, int]] = []
            cur: tuple[int, int] | None = (gc, gr)
            while cur is not None:
                raw_cells.append(cur)
                cur = came[cur]
            raw_cells.reverse()
            # Keep turning vertices only so path stays <= 6 waypoints
            pts = [self._to_world(c, r) for c, r in raw_cells]
            pts[-1] = [round(goal_x, 2), round(goal_y, 2)]
            if len(pts) > 2:
                turns = [pts[0]]
                for i in range(1, len(pts) - 1):
                    v1 = (pts[i][0] - turns[-1][0], pts[i][1] - turns[-1][1])
                    v2 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                    if abs(v1[0] * v2[1] - v1[1] * v2[0]) > 0.04:
                        turns.append(pts[i])
                turns.append(pts[-1])
                pts = turns
            # Downsample evenly if > 6 vertices, always preserving end goal
            if len(pts) > 6:
                idxs = [int(i * (len(pts) - 1) / 5) for i in range(5)] + [len(pts) - 1]
                pts = [pts[i] for i in idxs]
            if len(pts) < 2:
                pts = [[round(start_x, 2), round(start_y, 2)], [round(goal_x, 2), round(goal_y, 2)]]
            self.rth_path = pts
            return self.rth_path

        if len(self.breadcrumbs) >= 2:
            rev = list(reversed(list(self.breadcrumbs)))[:5]
            rev.append([round(goal_x, 2), round(goal_y, 2)])
            self.rth_path = rev
            return self.rth_path

        self.rth_path = [[round(start_x, 2), round(start_y, 2)], [round(goal_x, 2), round(goal_y, 2)]]
        return self.rth_path

    def get_map_overlays(self) -> dict[str, Any]:
        """Serialize sparse obstacle & thermal heatmap cells plus plume spread."""
        occ = [
            [c, r, round(self._occ_grid[r][c], 2)]
            for r in range(self.grid_rows)
            for c in range(self.grid_cols)
            if self._occ_grid[r][c] >= 0.25
        ]
        heat = [
            [c, r, round(self._heat_grid[r][c], 2)]
            for r in range(self.grid_rows)
            for c in range(self.grid_cols)
            if self._heat_grid[r][c] >= 0.14
        ]
        return {
            "cols": self.grid_cols,
            "rows": self.grid_rows,
            "occ_cells": occ[:120],
            "heat_cells": heat[:120],
            "rth_path": self.rth_path,
            "plume_vector": self.plume_vector,
        }

    def project_hazard_pose(
        self, x: float, y: float, yaw_deg: float, pan_deg: int, dist_cm: float
    ) -> tuple[float, float]:
        """Project hazard position ahead along turret heading rather than rover center."""
        offset_m = 0.45
        if 15.0 <= dist_cm <= 160.0:
            offset_m = max(0.25, min(1.25, dist_cm / 100.0))
        world_rad = math.radians(yaw_deg + (pan_deg - 90))
        hx = max(0.05, min(self._cfg.arena_width_m - 0.05, x + offset_m * math.cos(world_rad)))
        hy = max(0.05, min(self._cfg.arena_height_m - 0.05, y + offset_m * math.sin(world_rad)))
        return round(hx, 2), round(hy, 2)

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
        self.breadcrumbs.clear()
        self.hazards.clear()
        self._plume_history.clear()
        self._last_heat_ts = 0.0
        self.plume_vector = {"active": False, "dir_deg": 0.0, "label": "Stable Ambient"}
        self._init_grids()
