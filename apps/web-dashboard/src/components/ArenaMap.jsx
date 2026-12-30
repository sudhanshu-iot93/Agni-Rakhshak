import React from 'react';

const SVG_W = 440;
const SVG_H = 330;

export default function ArenaMap({
  pose,
  hazards = [],
  arenaWidth = 4.0,
  arenaHeight = 3.0,
  waypoints = [],
  occCells = [],
  heatCells = [],
  rthPath = [],
  gridCols = 16,
  gridRows = 12,
  showOcc = true,
  showHeat = true,
  showWaypoints = true,
  showTrail = true,
  editable = false,
  onAddWaypoint = null,
}) {
  const safeW = Math.max(1.5, Number(arenaWidth) || 4.0);
  const safeH = Math.max(1.5, Number(arenaHeight) || 3.0);
  const cols = Math.max(4, Number(gridCols) || 16);
  const rows = Math.max(4, Number(gridRows) || 12);

  const toSvgX = (x) => (x / safeW) * SVG_W;
  const toSvgY = (y) => SVG_H - (y / safeH) * SVG_H;
  const cellW = SVG_W / cols;
  const cellH = SVG_H / rows;

  const trail = pose?.trail || [];
  const pointsStr = trail.map((p) => `${toSvgX(p.x).toFixed(1)},${toSvgY(p.y).toFixed(1)}`).join(' ');
  const rthStr = rthPath.map((p) => `${toSvgX(p[0]).toFixed(1)},${toSvgY(p[1]).toFixed(1)}`).join(' ');

  const rx = toSvgX(pose?.x ?? 0.5);
  const ry = toSvgY(pose?.y ?? 0.5);
  const yaw = -(pose?.yaw ?? 0);

  const handleSvgClick = (e) => {
    if (!editable || typeof onAddWaypoint !== 'function') return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const normX = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const normY = Math.max(0, Math.min(1, 1 - (e.clientY - rect.top) / rect.height));
    const mx = Number(Math.max(0.25, Math.min(safeW - 0.25, normX * safeW)).toFixed(2));
    const my = Number(Math.max(0.25, Math.min(safeH - 0.25, normY * safeH)).toFixed(2));
    onAddWaypoint([mx, my]);
  };

  const wpPointsStr = waypoints.map((wp) => `${toSvgX(wp[0]).toFixed(1)},${toSvgY(wp[1]).toFixed(1)}`).join(' ');

  const xGrid = [];
  for (let x = 1; x < safeW; x += 1) xGrid.push(x);
  const yGrid = [];
  for (let y = 1; y < safeH; y += 1) yGrid.push(y);

  return (
    <svg
      viewBox={`0 0 ${SVG_W} ${SVG_H}`}
      onClick={handleSvgClick}
      style={{
        width: '100%',
        height: 'auto',
        maxHeight: 450,
        borderRadius: 12,
        background: 'var(--map-bg)',
        border: editable ? '1px solid var(--accent)' : '1px solid var(--border)',
        cursor: editable ? 'crosshair' : 'default',
      }}
    >
      {/* Zone quadrants */}
      <rect x="0" y="0" width={SVG_W / 2} height={SVG_H / 2} fill="rgba(56,189,248,0.03)" />
      <rect x={SVG_W / 2} y="0" width={SVG_W / 2} height={SVG_H / 2} fill="rgba(168,85,247,0.03)" />
      <rect x="0" y={SVG_H / 2} width={SVG_W / 2} height={SVG_H / 2} fill="rgba(16,185,129,0.03)" />
      <rect x={SVG_W / 2} y={SVG_H / 2} width={SVG_W / 2} height={SVG_H / 2} fill="rgba(245,158,11,0.03)" />

      {/* Spatial Thermal / Gas Heatmap Overlay */}
      {showHeat && heatCells.map(([c, r, val], idx) => (
        <rect
          key={`heat-${idx}`}
          x={c * cellW}
          y={SVG_H - (r + 1) * cellH}
          width={cellW + 0.5}
          height={cellH + 0.5}
          fill={val >= 0.55 ? `rgba(239,68,68,${(0.18 + val * 0.42).toFixed(2)})` : `rgba(245,158,11,${(0.12 + val * 0.36).toFixed(2)})`}
        />
      ))}

      {/* 2D Ultrasonic Occupancy Grid Obstacles */}
      {showOcc && occCells.map(([c, r, val], idx) => (
        <rect
          key={`occ-${idx}`}
          x={c * cellW + 1}
          y={SVG_H - (r + 1) * cellH + 1}
          width={Math.max(2, cellW - 2)}
          height={Math.max(2, cellH - 2)}
          rx="2"
          fill={`rgba(148,163,184,${Math.min(0.68, 0.25 + val * 0.42).toFixed(2)})`}
        />
      ))}

      {/* Center quadrant dividers */}
      <line x1={SVG_W / 2} y1={0} x2={SVG_W / 2} y2={SVG_H} stroke="rgba(148,163,184,0.16)" />
      <line x1={0} y1={SVG_H / 2} x2={SVG_W} y2={SVG_H / 2} stroke="rgba(148,163,184,0.16)" />

      {/* Meter grid lines */}
      {xGrid.map((gx) => (
        <line
          key={`vx-${gx}`}
          x1={toSvgX(gx)}
          y1={0}
          x2={toSvgX(gx)}
          y2={SVG_H}
          stroke="rgba(148,163,184,0.1)"
          strokeDasharray="4 4"
        />
      ))}
      {yGrid.map((gy) => (
        <line
          key={`hy-${gy}`}
          x1={0}
          y1={toSvgY(gy)}
          x2={SVG_W}
          y2={toSvgY(gy)}
          stroke="rgba(148,163,184,0.1)"
          strokeDasharray="4 4"
        />
      ))}

      {/* Zone labels */}
      <text x="12" y="20" fill="#64748b" fontSize="11" fontWeight="600">Zone C: Storage Rack</text>
      <text x={SVG_W / 2 + 12} y="20" fill="#64748b" fontSize="11" fontWeight="600">Zone D: Chemical Shelf</text>
      <text x="12" y={SVG_H - 12} fill="#64748b" fontSize="11" fontWeight="600">Zone A: Corridor</text>
      <text x={SVG_W / 2 + 12} y={SVG_H - 12} fill="#64748b" fontSize="11" fontWeight="600">Zone B: Electrical Bay</text>
      <text x={SVG_W - 12} y={SVG_H - 12} textAnchor="end" fill="#475569" fontSize="10" fontWeight="600">
        {safeW.toFixed(1)}m × {safeH.toFixed(1)}m
      </text>

      {/* Planned Safe Return A* Path */}
      {rthStr && (
        <polyline
          fill="none"
          stroke="#22d3ee"
          strokeWidth="2.2"
          strokeDasharray="6 4"
          points={rthStr}
        />
      )}

      {/* Dynamic Patrol Waypoint Route */}
      {showWaypoints && waypoints.length >= 2 && (
        <polygon
          fill="none"
          stroke="rgba(16,185,129,0.35)"
          strokeWidth="1.5"
          strokeDasharray="5 4"
          points={wpPointsStr}
        />
      )}
      {showWaypoints && waypoints.map((wp, i) => {
        const wx = toSvgX(wp[0]);
        const wy = toSvgY(wp[1]);
        return (
          <g key={`wp-${i}`}>
            <circle cx={wx} cy={wy} r="8" fill="rgba(16,185,129,0.18)" stroke="#10b981" strokeWidth="1.4" />
            <text x={wx} y={wy + 3.5} textAnchor="middle" fill="#6ee7b7" fontSize="9.5" fontWeight="700">
              {i + 1}
            </text>
          </g>
        );
      })}

      {/* Rover path trail */}
      {showTrail && pointsStr && (
        <polyline
          fill="none"
          stroke="#38bdf8"
          strokeWidth="2.5"
          strokeOpacity="0.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={pointsStr}
        />
      )}

      {/* Hazard pins */}
      {hazards.map((h) => {
        const hx = toSvgX(h.x);
        const hy = toSvgY(h.y);
        return (
          <g key={h.id}>
            <circle cx={hx} cy={hy} r="16" fill="rgba(239,68,68,0.22)" />
            <circle cx={hx} cy={hy} r="7" fill="#ef4444" stroke="#fff" strokeWidth="2" />
            <text x={hx + 11} y={hy + 4} fill="#fca5a5" fontSize="11" fontWeight="700">
              {h.hazard_type} ({h.x}m, {h.y}m)
            </text>
          </g>
        );
      })}

      {/* Rover marker & heading cone */}
      <g transform={`translate(${rx}, ${ry}) rotate(${yaw})`}>
        <polygon points="24,-10 0,0 24,10" fill="rgba(56,189,248,0.22)" />
        <circle r="10" fill="#38bdf8" stroke="#0b101b" strokeWidth="2.5" />
        <line x1="0" y1="0" x2="14" y2="0" stroke="#0b101b" strokeWidth="2.5" strokeLinecap="round" />
      </g>

      {editable && (
        <text x={SVG_W / 2} y="18" textAnchor="middle" fill="#38bdf8" fontSize="10.5" fontWeight="700">
          Click map to drop waypoint (max 6)
        </text>
      )}
    </svg>
  );
}
