import React from 'react';

const ARENA_W = 4.0;
const ARENA_H = 3.0;
const SVG_W = 440;
const SVG_H = 330;

function toSvgX(x) {
  return (x / ARENA_W) * SVG_W;
}
function toSvgY(y) {
  return SVG_H - (y / ARENA_H) * SVG_H;
}

export default function ArenaMap({ pose, hazards = [] }) {
  const trail = pose?.trail || [];
  const pointsStr = trail.map((p) => `${toSvgX(p.x).toFixed(1)},${toSvgY(p.y).toFixed(1)}`).join(' ');

  const rx = toSvgX(pose?.x ?? 0.5);
  const ry = toSvgY(pose?.y ?? 0.5);
  const yaw = -(pose?.yaw ?? 0);

  return (
    <svg
      viewBox={`0 0 ${SVG_W} ${SVG_H}`}
      style={{
        width: '100%',
        height: 'auto',
        maxHeight: 450,
        borderRadius: 12,
        background: '#080d17',
        border: '1px solid rgba(148,163,184,0.18)',
      }}
    >
      {/* Zone quadrants */}
      <rect x="0" y="0" width={SVG_W / 2} height={SVG_H / 2} fill="rgba(56,189,248,0.03)" />
      <rect x={SVG_W / 2} y="0" width={SVG_W / 2} height={SVG_H / 2} fill="rgba(168,85,247,0.03)" />
      <rect x="0" y={SVG_H / 2} width={SVG_W / 2} height={SVG_H / 2} fill="rgba(16,185,129,0.03)" />
      <rect x={SVG_W / 2} y={SVG_H / 2} width={SVG_W / 2} height={SVG_H / 2} fill="rgba(245,158,11,0.03)" />

      {/* Grid lines */}
      {[1, 2, 3].map((gx) => (
        <line
          key={`vx-${gx}`}
          x1={toSvgX(gx)}
          y1={0}
          x2={toSvgX(gx)}
          y2={SVG_H}
          stroke="rgba(148,163,184,0.12)"
          strokeDasharray={gx === 2 ? 'none' : '4 4'}
        />
      ))}
      {[1, 1.5, 2].map((gy) => (
        <line
          key={`hy-${gy}`}
          x1={0}
          y1={toSvgY(gy)}
          x2={SVG_W}
          y2={toSvgY(gy)}
          stroke="rgba(148,163,184,0.12)"
          strokeDasharray={gy === 1.5 ? 'none' : '4 4'}
        />
      ))}

      {/* Zone labels */}
      <text x="12" y="20" fill="#64748b" fontSize="11" fontWeight="600">Zone C: Storage Rack</text>
      <text x={SVG_W / 2 + 12} y="20" fill="#64748b" fontSize="11" fontWeight="600">Zone D: Chemical Shelf</text>
      <text x="12" y={SVG_H - 12} fill="#64748b" fontSize="11" fontWeight="600">Zone A: Corridor</text>
      <text x={SVG_W / 2 + 12} y={SVG_H - 12} fill="#64748b" fontSize="11" fontWeight="600">Zone B: Electrical Bay</text>

      {/* Rover path trail */}
      {pointsStr && (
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
    </svg>
  );
}
