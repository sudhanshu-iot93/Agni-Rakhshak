import React from 'react';

const MAX_CM = 180;
const CX = 150;
const CY = 165;
const R = 128;

function polarToXY(angleDeg, cm) {
  const clamped = Math.max(8, Math.min(MAX_CM, cm));
  const distPx = (clamped / MAX_CM) * R;
  // Map servo angle 35..145 -> screen arc from right (+55°) to left (-55°) around straight-up (-90°)
  const rad = ((-90 + (90 - angleDeg)) * Math.PI) / 180;
  return {
    x: CX + distPx * Math.cos(rad),
    y: CY + distPx * Math.sin(rad),
  };
}

export default function SonarRadar({ scan = [], panDeg = 90 }) {
  const bins = scan.length
    ? scan
    : [
        { angle: 35, cm: 120 },
        { angle: 53, cm: 120 },
        { angle: 71, cm: 120 },
        { angle: 89, cm: 120 },
        { angle: 107, cm: 120 },
        { angle: 125, cm: 120 },
        { angle: 143, cm: 120 },
      ];

  const points = bins.map((b) => polarToXY(b.angle, b.cm));
  const polyPoints = [
    `${CX},${CY}`,
    ...points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`),
    `${CX},${CY}`,
  ].join(' ');

  const sweepTip = polarToXY(panDeg, MAX_CM);
  const minDist = Math.min(...bins.map((b) => b.cm));

  return (
    <div>
      <svg
        viewBox="0 0 300 185"
        style={{
          width: '100%',
          height: 'auto',
          maxHeight: 215,
          background: '#080d17',
          borderRadius: 12,
          border: '1px solid rgba(148,163,184,0.18)',
        }}
      >
        {[0.33, 0.66, 1.0].map((f) => (
          <circle
            key={f}
            cx={CX}
            cy={CY}
            r={R * f}
            fill="none"
            stroke="rgba(56,189,248,0.16)"
            strokeDasharray="4 4"
          />
        ))}
        {/* Danger Zone 30cm Ring */}
        <circle
          cx={CX}
          cy={CY}
          r={(30 / MAX_CM) * R}
          fill="rgba(239,68,68,0.12)"
          stroke="rgba(239,68,68,0.45)"
        />
        {/* FOV Bounds (35° - 145°) */}
        {[35, 90, 145].map((a) => {
          const end = polarToXY(a, MAX_CM);
          return (
            <line
              key={a}
              x1={CX}
              y1={CY}
              x2={end.x}
              y2={end.y}
              stroke="rgba(148,163,184,0.15)"
            />
          );
        })}

        {/* Scanned Free-Space Polygon */}
        <polygon
          points={polyPoints}
          fill="rgba(16,185,129,0.18)"
          stroke="#10b981"
          strokeWidth="2"
          strokeLinejoin="round"
        />

        {/* Obstacle Echo Dots */}
        {points.map((p, idx) => (
          <circle
            key={idx}
            cx={p.x}
            cy={p.y}
            r={bins[idx].cm < 35 ? 4.5 : 3.2}
            fill={bins[idx].cm < 35 ? '#ef4444' : '#38bdf8'}
          />
        ))}

        {/* Live Pan Beam */}
        <line
          x1={CX}
          y1={CY}
          x2={sweepTip.x}
          y2={sweepTip.y}
          stroke="#38bdf8"
          strokeWidth="2.4"
          strokeOpacity="0.85"
        />
        <circle cx={CX} cy={CY} r="5" fill="#f8fafc" />

        <text x="12" y="18" fill="#94a3b8" fontSize="10" fontWeight="600">
          35°..145° TURRET SONAR
        </text>
        <text
          x="288"
          y="18"
          textAnchor="end"
          fill={minDist < 32 ? '#fca5a5' : '#6ee7b7'}
          fontSize="11"
          fontWeight="700"
        >
          MIN: {minDist.toFixed(0)} cm
        </text>
      </svg>
    </div>
  );
}
