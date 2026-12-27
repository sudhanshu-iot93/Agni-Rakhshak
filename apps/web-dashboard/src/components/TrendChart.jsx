import React from 'react';

export default function TrendChart({ history }) {
  const w = 520;
  const h = 160;
  const pad = 12;

  const makePath = (key, maxVal) => {
    if (!history.length) return '';
    return history
      .map((item, idx) => {
        const x = pad + (idx / Math.max(1, history.length - 1)) * (w - pad * 2);
        const norm = Math.min(1, Math.max(0, (item[key] ?? 0) / maxVal));
        const y = h - pad - norm * (h - pad * 2);
        return `${idx === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');
  };

  return (
    <div>
      <svg
        viewBox={`0 0 ${w} ${h}`}
        style={{
          width: '100%',
          height: 'auto',
          background: '#080d17',
          borderRadius: 12,
          border: '1px solid rgba(148,163,184,0.16)',
        }}
      >
        {[0.25, 0.5, 0.75].map((f) => (
          <line
            key={f}
            x1={pad}
            y1={h - pad - f * (h - pad * 2)}
            x2={w - pad}
            y2={h - pad - f * (h - pad * 2)}
            stroke="rgba(148,163,184,0.1)"
          />
        ))}
        <path d={makePath('pm25', 320)} fill="none" stroke="#38bdf8" strokeWidth="2.2" />
        <path d={makePath('mq2_ratio', 3.0)} fill="none" stroke="#f59e0b" strokeWidth="2.2" />
        <path d={makePath('flame', 1.0)} fill="none" stroke="#ef4444" strokeWidth="2.2" />
        <path d={makePath('temp_c', 60)} fill="none" stroke="#10b981" strokeWidth="2" />
      </svg>
      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginTop: 8, fontSize: '0.76rem', color: '#94a3b8' }}>
        <span><strong style={{ color: '#38bdf8' }}>●</strong> PM2.5 (µg/m³)</span>
        <span><strong style={{ color: '#f59e0b' }}>●</strong> MQ-2 Ratio</span>
        <span><strong style={{ color: '#ef4444' }}>●</strong> IR Flame</span>
        <span><strong style={{ color: '#10b981' }}>●</strong> AHT30 Temp (°C)</span>
      </div>
    </div>
  );
}
