import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Bell,
  BellOff,
  Camera,
  CheckCircle2,
  Cpu,
  Download,
  FileText,
  Flame,
  MapPin,
  Pause,
  Play,
  Radar,
  Radio,
  RotateCcw,
  ShieldCheck,
  Sliders,
  Square,
  UserCheck,
  Volume2,
  VolumeX,
  Wrench,
} from 'lucide-react';
import ArenaMap from './components/ArenaMap';
import SonarRadar from './components/SonarRadar';
import TrendChart from './components/TrendChart';
import {
  createInitialDemoState,
  sendFirebaseCommand,
  sendLanCommand,
  sendSimHazard,
  stepDemoState,
} from './services/telemetryService';

export default function App() {
  // Switchable Profile in Top Menu: 'responder' (simple) vs 'engineer' (technical)
  const [profile, setProfile] = useState(() => localStorage.getItem('agni_v2_profile') || 'responder');
  const [sourceMode, setSourceMode] = useState(() => localStorage.getItem('agni_v2_source') || 'auto');
  const [lanUrl, setLanUrl] = useState(() => {
    const saved = localStorage.getItem('agni_v2_lan_url');
    if (saved) return saved;
    if (typeof window !== 'undefined' && window.location && !['5173', '5174', '4173'].includes(window.location.port)) {
      return window.location.origin;
    }
    return 'http://localhost:8085';
  });
  const [firebaseUrl, setFirebaseUrl] = useState(() => localStorage.getItem('agni_v2_fb_url') || '');
  const [beaconIp, setBeaconIp] = useState(() => localStorage.getItem('agni_v2_beacon_ip') || '');

  const [telemetry, setTelemetry] = useState(createInitialDemoState);
  const [history, setHistory] = useState([]);
  const [connStatus, setConnStatus] = useState('demo');
  const [demoHazard, setDemoHazard] = useState('clear');
  const [panSlider, setPanSlider] = useState(90);
  const [voiceEnabled, setVoiceEnabled] = useState(() => localStorage.getItem('agni_v2_voice') === 'true');
  const lastSpokenAlertRef = useRef('');

  const demoHazardRef = useRef(demoHazard);
  demoHazardRef.current = demoHazard;

  useEffect(() => {
    localStorage.setItem('agni_v2_profile', profile);
  }, [profile]);

  useEffect(() => {
    localStorage.setItem('agni_v2_voice', String(voiceEnabled));
  }, [voiceEnabled]);

  useEffect(() => {
    if (!voiceEnabled || typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    if (telemetry.hazard_level === 'CRITICAL') {
      const key = `${telemetry.hazard_type}-${telemetry.pose?.zone}`;
      if (lastSpokenAlertRef.current !== key) {
        lastSpokenAlertRef.current = key;
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(
          `Critical alert. ${telemetry.ai?.triage?.label || telemetry.hazard_type} detected in ${telemetry.pose?.zone}.`
        );
        window.speechSynthesis.speak(utter);
      }
    } else if (telemetry.hazard_level === 'NONE') {
      lastSpokenAlertRef.current = '';
    }
  }, [voiceEnabled, telemetry.hazard_level, telemetry.hazard_type, telemetry.pose?.zone, telemetry.ai?.triage?.label]);

  useEffect(() => {
    localStorage.setItem('agni_v2_source', sourceMode);
    localStorage.setItem('agni_v2_lan_url', lanUrl);
    localStorage.setItem('agni_v2_fb_url', firebaseUrl);
    localStorage.setItem('agni_v2_beacon_ip', beaconIp);
  }, [sourceMode, lanUrl, firebaseUrl, beaconIp]);

  // Append telemetry points for live trend chart
  const pushSample = (data) => {
    setTelemetry(data);
    setHistory((prev) => [
      ...prev.slice(-45),
      {
        pm25: data.sensors?.pm25 ?? 0,
        mq2_ratio: data.sensors?.mq2_ratio ?? 1,
        flame: data.sensors?.flame ?? 0,
        temp_c: data.sensors?.temp_c ?? 26,
      },
    ]);
  };

  // Connection lifecycle: Auto-Detect (Live LAN -> Demo fallback) | LAN | Firebase | Demo
  useEffect(() => {
    if (sourceMode === 'demo') {
      setConnStatus('demo');
      const timer = setInterval(() => {
        setTelemetry((prev) => {
          const next = stepDemoState(prev, demoHazardRef.current);
          setHistory((h) => [
            ...h.slice(-45),
            {
              pm25: next.sensors.pm25,
              mq2_ratio: next.sensors.mq2_ratio,
              flame: next.sensors.flame,
              temp_c: next.sensors.temp_c,
            },
          ]);
          return next;
        });
      }, 500);
      return () => clearInterval(timer);
    }

    if (sourceMode === 'lan' || sourceMode === 'auto') {
      const cleanHttp = lanUrl.replace(/\/$/, '');
      const wsUrl = cleanHttp.replace(/^http/, 'ws') + '/ws';
      let ws;
      let closed = false;
      let wsConnected = false;
      let retryTimer;

      const demoTimer =
        sourceMode === 'auto'
          ? setInterval(() => {
              if (wsConnected) return;
              setTelemetry((prev) => {
                const next = stepDemoState(prev, demoHazardRef.current);
                setHistory((h) => [
                  ...h.slice(-45),
                  {
                    pm25: next.sensors.pm25,
                    mq2_ratio: next.sensors.mq2_ratio,
                    flame: next.sensors.flame,
                    temp_c: next.sensors.temp_c,
                  },
                ]);
                return next;
              });
            }, 500)
          : null;

      const connect = () => {
        if (closed) return;
        try {
          ws = new WebSocket(wsUrl);
          ws.onopen = () => {
            wsConnected = true;
            setConnStatus('online');
          };
          ws.onmessage = (ev) => {
            try {
              pushSample(JSON.parse(ev.data));
            } catch {}
          };
          ws.onerror = () => {
            wsConnected = false;
            setConnStatus(sourceMode === 'auto' ? 'demo' : 'offline');
          };
          ws.onclose = () => {
            wsConnected = false;
            setConnStatus(sourceMode === 'auto' ? 'demo' : 'offline');
            if (!closed) {
              retryTimer = setTimeout(connect, sourceMode === 'auto' ? 3000 : 2000);
            }
          };
        } catch {
          wsConnected = false;
          setConnStatus(sourceMode === 'auto' ? 'demo' : 'offline');
        }
      };
      const bootTimer = setTimeout(connect, 60);

      return () => {
        closed = true;
        clearTimeout(bootTimer);
        if (retryTimer) clearTimeout(retryTimer);
        if (demoTimer) clearInterval(demoTimer);
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.close();
        }
      };
    }

    if (sourceMode === 'firebase') {
      if (!firebaseUrl.trim()) {
        setConnStatus('offline');
        return undefined;
      }
      const cleanFb = firebaseUrl.replace(/\/$/, '');
      const poll = setInterval(async () => {
        try {
          const res = await fetch(`${cleanFb}/agnirakshak/live.json`);
          if (!res.ok) throw new Error('Firebase error');
          const data = await res.json();
          if (data) {
            setConnStatus('online');
            pushSample(data);
          }
        } catch {
          setConnStatus('offline');
        }
      }, 1200);
      return () => clearInterval(poll);
    }
  }, [sourceMode, lanUrl, firebaseUrl]);

  const isLiveLan = (sourceMode === 'lan' || sourceMode === 'auto') && connStatus === 'online';

  const dispatchCommand = async (action, extra = {}) => {
    if (sourceMode === 'demo' || (sourceMode === 'auto' && !isLiveLan)) {
      setTelemetry((prev) => {
        if (action === 'patrol') return { ...prev, state: 'PATROL', motors: { ...prev.motors, mode: 'PATROL' } };
        if (action === 'pause') return { ...prev, state: 'IDLE', motors: { ...prev.motors, mode: 'IDLE' } };
        if (action === 'trigger_beacon') return { ...prev, beacon: { ...prev.beacon, siren_active: true, silenced: false } };
        if (action === 'silence_beacon') return { ...prev, beacon: { ...prev.beacon, siren_active: false, silenced: true } };
        if (action === 'acknowledge') {
          setDemoHazard('clear');
          return {
            ...prev,
            state: 'PATROL',
            hazard_level: 'NONE',
            hazard_type: 'NONE',
            beacon: { ...prev.beacon, siren_active: false, silenced: false, last_ack_by: 'Operator' },
          };
        }
        if (action === 'reset_pose') {
          return { ...prev, hazards: [], pose: { ...prev.pose, x: 0.5, y: 0.5, trail: [] } };
        }
        return prev;
      });
      return;
    }

    if (isLiveLan || sourceMode === 'lan') {
      await sendLanCommand(lanUrl, { action, ...extra });
    } else if (sourceMode === 'firebase' && firebaseUrl) {
      const fbPatch = {};
      if (action === 'trigger_beacon') fbPatch.beacon_siren = true;
      if (action === 'silence_beacon') fbPatch.silence_siren = true;
      if (action === 'patrol') fbPatch.patrol = true;
      await sendFirebaseCommand(firebaseUrl, fbPatch);
    }

    // Also allow direct UNO R4 Beacon HTTP control on LAN if configured
    if (beaconIp && (action === 'trigger_beacon' || action === 'silence_beacon' || action === 'acknowledge')) {
      const endpoint = action === 'trigger_beacon' ? 'alert' : action === 'silence_beacon' ? 'silence' : 'clear';
      fetch(`http://${beaconIp}/${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ zone: telemetry.pose?.zone || 'Dashboard', summary: 'Manual Trigger' }),
      }).catch(() => {});
    }
  };

  const triggerHazardTest = async (type) => {
    if (isLiveLan) {
      await sendSimHazard(lanUrl, type);
    } else {
      setDemoHazard(type);
    }
  };

  const heroClass =
    telemetry.hazard_level === 'CRITICAL'
      ? 'danger'
      : telemetry.hazard_level === 'WARNING' || telemetry.state === 'WARMUP'
      ? 'warn'
      : 'safe';

  const heroHeadline =
    telemetry.hazard_level === 'CRITICAL'
      ? `FIRE HAZARD DETECTED — ${telemetry.pose?.zone}`
      : telemetry.hazard_level === 'WARNING'
      ? `CHECKING ANOMALY — ${telemetry.pose?.zone}`
      : telemetry.state === 'WARMUP'
      ? 'SENSOR WARMUP — CALIBRATING ROOM BASELINES'
      : telemetry.state === 'IDLE'
      ? 'ROVER PAUSED — STANDBY MODE'
      : `ALL CLEAR — PATROLLING ${telemetry.pose?.zone}`;

  const exportLogs = (fmt) => {
    if (isLiveLan) {
      window.open(`${lanUrl.replace(/\/$/, '')}/api/logs/export?format=${fmt}`, '_blank');
      return;
    }
    const content =
      fmt === 'json'
        ? JSON.stringify(telemetry.events || [], null, 2)
        : [
            'id,timestamp,hazard_type,zone,x,y,confidence,summary',
            ...(telemetry.events || []).map(
              (e) =>
                `${e.id},${e.timestamp},"${e.hazard_type}","${e.zone}",${e.x},${e.y},${e.confidence},"${e.summary}"`
            ),
          ].join('\n');
    const blob = new Blob([content], { type: fmt === 'json' ? 'application/json' : 'text/csv' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `agnirakshak_logs.${fmt}`;
    a.click();
  };

  return (
    <div className="shell">
      {/* Top Bar with Same-Menu Switchable Profile */}
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">
            <Flame size={22} color="#fff" />
          </div>
          <div>
            <h1>Project AgniRakshak</h1>
            <p>Autonomous Fire Detection &amp; Emergency Response • GITACVPS004</p>
          </div>
        </div>

        <div className="topbar-controls">
          <div className="conn-pill">
            <span className={`dot ${connStatus}`} />
            <span>
              {isLiveLan
                ? telemetry.simulated
                  ? 'Simulator Live (LAN)'
                  : 'UNO Q Live LAN'
                : sourceMode === 'firebase'
                ? connStatus === 'online'
                  ? 'Firebase Cloud Sync'
                  : 'Firebase Offline'
                : sourceMode === 'lan'
                ? 'LAN Reconnecting...'
                : 'Built-In Demo'}
            </span>
          </div>

          <button
            className="btn"
            style={{ padding: '6px 11px', fontSize: '0.8rem' }}
            onClick={() => setVoiceEnabled((v) => !v)}
            title="Toggle Voice Alerts"
          >
            {voiceEnabled ? <Volume2 size={15} color="#38bdf8" /> : <VolumeX size={15} color="#94a3b8" />}
            {voiceEnabled ? 'Voice On' : 'Voice Muted'}
          </button>

          <div className="profile-switch" role="tablist" aria-label="Dashboard Profile">
            <button
              className={`profile-btn ${profile === 'responder' ? 'active' : ''}`}
              onClick={() => setProfile('responder')}
            >
              <UserCheck size={15} />
              Responder
            </button>
            <button
              className={`profile-btn ${profile === 'engineer' ? 'active' : ''}`}
              onClick={() => setProfile('engineer')}
            >
              <Wrench size={15} />
              Engineer
            </button>
          </div>
        </div>
      </header>

      {/* Universal Safety Banner */}
      <section className={`hero-banner ${heroClass}`}>
        <div className="hero-left">
          <div className="hero-badge">
            {heroClass === 'danger' ? (
              <AlertTriangle size={26} />
            ) : heroClass === 'warn' ? (
              <Radio size={26} />
            ) : (
              <ShieldCheck size={26} />
            )}
          </div>
          <div>
            <h2>{heroHeadline}</h2>
            <p>{telemetry.ai?.brief}</p>
            {telemetry.ai?.triage?.category && telemetry.ai.triage.category !== 'SAFE' && (
              <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                <span className="badge danger">{telemetry.ai.triage.label}</span>
                <span className="badge info">Recommended: {telemetry.ai.triage.extinguisher}</span>
              </div>
            )}
          </div>
        </div>

        <div className="action-row">
          <span className="badge info" style={{ alignSelf: 'center', padding: '7px 12px' }}>
            100% Autonomous • Hands-Free
          </span>

          {telemetry.beacon?.siren_active && (
            <button className="btn warning" onClick={() => dispatchCommand('silence_beacon')}>
              <BellOff size={16} /> Silence Siren
            </button>
          )}

          {telemetry.hazard_level !== 'NONE' && (
            <button className="btn primary" onClick={() => dispatchCommand('acknowledge')}>
              <CheckCircle2 size={16} /> Reset &amp; Resume
            </button>
          )}

          {profile === 'engineer' && (
            telemetry.motors?.mode !== 'PATROL' || telemetry.state === 'IDLE' ? (
              <button className="btn success" onClick={() => dispatchCommand('patrol')}>
                <Play size={16} /> Resume Auto-Patrol
              </button>
            ) : (
              <button className="btn" onClick={() => dispatchCommand('pause')}>
                <Pause size={16} /> Diagnostic Pause
              </button>
            )
          )}
        </div>
      </section>

      {/* Live Autonomous Pipeline */}
      <section className="pipeline-bar">
        <div className={`pipeline-step ${telemetry.state === 'PATROL' ? 'active' : ''}`}>
          <span className="step-num">1</span>
          <span><strong>Auto-Patrol</strong> &amp; Sweep</span>
        </div>
        <div className={`pipeline-step ${telemetry.state === 'VERIFY' ? 'active' : ''}`}>
          <span className="step-num">2</span>
          <span><strong>Multi-Sensor</strong> Verify</span>
        </div>
        <div className={`pipeline-step ${telemetry.state === 'CONFIRMED_ALERT' ? 'alert' : ''}`}>
          <span className="step-num">3</span>
          <span><strong>Zone &amp; Pose</strong> Localized</span>
        </div>
        <div className={`pipeline-step ${telemetry.beacon?.siren_active ? 'alert' : ''}`}>
          <span className="step-num">4</span>
          <span><strong>Beacon &amp; Cloud</strong> Alerted</span>
        </div>
      </section>

      {/* RESPONDER PROFILE (Full-Width 3-Column Command Center) */}
      {profile === 'responder' && (
        <>
          <div className="responder-grid">
            <div className="card">
              <div className="card-head">
                <div className="card-title">
                  <MapPin size={18} color="#38bdf8" />
                  Live Facility Patrol Map
                </div>
                <span className="card-sub">
                  <strong>{telemetry.pose?.zone}</strong> ({telemetry.pose?.x}m, {telemetry.pose?.y}m)
                </span>
              </div>
              <ArenaMap pose={telemetry.pose} hazards={telemetry.hazards} />
            </div>

            <div className="card">
              <div className="card-head">
                <div className="card-title">
                  <Camera size={18} color="#38bdf8" />
                  Rover Visual Feed
                </div>
                <span className="card-sub">
                  {telemetry.ai?.label === 'normal' ? 'Visual Check: Normal' : 'Visual Hazard Confirmed'}
                </span>
              </div>

              <div className="camera-frame">
                {isLiveLan ? (
                  <img
                    src={`${lanUrl.replace(/\/$/, '')}/api/video_feed`}
                    alt="Rover Live MJPEG Stream"
                  />
                ) : (
                  <div style={{ textAlign: 'center', padding: 24 }}>
                    <Flame
                      size={44}
                      color={telemetry.hazard_level === 'CRITICAL' ? '#ef4444' : '#38bdf8'}
                      style={{ marginBottom: 10 }}
                    />
                    <p style={{ fontWeight: 600 }}>
                      {telemetry.hazard_level === 'CRITICAL'
                        ? 'Visual Flame Signature Detected'
                        : 'UNO Q Live MJPEG Stream (Ready)'}
                    </p>
                    <p className="card-sub" style={{ marginTop: 4 }}>
                      Connect via UNO Q LAN IP for live video from the pan turret.
                    </p>
                  </div>
                )}
                <div className="camera-overlay">
                  <span>Status: {telemetry.state} • Pan: {telemetry.motors?.pan_deg ?? 90}°</span>
                  <span>Confidence: {Math.round((telemetry.confidence ?? 0) * 100)}%</span>
                </div>
              </div>

              <div className="metric-grid" style={{ marginTop: 12, marginBottom: 0 }}>
                <div className="metric-card">
                  <div className="metric-label"><span>Beacon Siren</span></div>
                  <div className="metric-val" style={{ fontSize: '1.05rem' }}>
                    {telemetry.beacon?.siren_active ? 'SOUNDING' : 'STANDBY'}
                  </div>
                </div>
                <div className="metric-card">
                  <div className="metric-label"><span>360° IR Watch</span></div>
                  <div className="metric-val" style={{ fontSize: '1.05rem' }}>
                    {(telemetry.sensors?.flame ?? 0) >= 0.35
                      ? `IR ${telemetry.sensors?.flame_dirs?.dominant ?? 'N'}`
                      : 'CLEAR (N/E/S/W)'}
                  </div>
                </div>
              </div>
            </div>

            <div className="responder-side-col">
              <div className="card">
                <div className="card-head">
                  <div className="card-title">
                    <Radar size={18} color="#38bdf8" />
                    Live Mini-Sonar Obstacle Radar
                  </div>
                  <span className="card-sub mono">Pan {telemetry.motors?.pan_deg ?? 90}° • WP {telemetry.motors?.waypoint ?? 1}/4</span>
                </div>
                <SonarRadar scan={telemetry.sonar_scan} panDeg={telemetry.motors?.pan_deg ?? 90} />
              </div>

              <div className="card" style={{ flex: 1 }}>
                <div className="card-head">
                  <div className="card-title">
                    <AlertTriangle size={18} color="#f59e0b" />
                    Recent Safety Notifications
                  </div>
                  {isLiveLan && (
                    <a
                      className="btn"
                      style={{ padding: '5px 10px', fontSize: '0.78rem', textDecoration: 'none' }}
                      href={`${lanUrl.replace(/\/$/, '')}/api/report`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <FileText size={14} /> Incident Report
                    </a>
                  )}
                </div>
                <div className="alert-list">
                  {(telemetry.events || []).length === 0 ? (
                    <p className="card-sub">No fire or smoke incidents recorded during this patrol session.</p>
                  ) : (
                    telemetry.events.map((ev) => (
                      <div className="alert-item" key={ev.id}>
                        <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                          {isLiveLan && ev.snapshot_url && (
                            <img
                              src={`${lanUrl.replace(/\/$/, '')}${ev.snapshot_url}`}
                              alt="Evidence"
                              style={{ width: 64, height: 48, objectFit: 'cover', borderRadius: 8, border: '1px solid rgba(148,163,184,0.25)', flexShrink: 0 }}
                            />
                          )}
                          <div>
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 3 }}>
                              <span className="badge danger">{ev.hazard_type}</span>
                              {ev.triage_category && <span className="badge info">{ev.triage_category}</span>}
                              <strong>{ev.zone}</strong>
                            </div>
                            <p style={{ fontSize: '0.82rem', color: '#cbd5e1' }}>{ev.summary}</p>
                          </div>
                        </div>
                        <span className="card-sub mono">
                          {new Date(ev.timestamp * 1000).toLocaleTimeString()}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </div>

          {telemetry.simulated && (
            <div className="card" style={{ marginBottom: 0, flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
              <div>
                <div className="card-title"><Flame size={16} color="#f59e0b" /> Pitch / Rehearsal Controls (Simulation Mode)</div>
                <span className="card-sub">Inject a safe smoke-free test event and watch the 4-stage autonomous pipeline &amp; auto-clear.</span>
              </div>
              <div className="action-row">
                <button className="btn danger" onClick={() => triggerHazardTest('fire')}>Simulate Fire</button>
                <button className="btn warning" onClick={() => triggerHazardTest('smoke')}>Simulate Smoke</button>
                <button className="btn warning" onClick={() => triggerHazardTest('smolder_test')}>Simulate Smolder</button>
                <button className="btn warning" onClick={() => triggerHazardTest('ir_test')}>Simulate IR</button>
                <button className="btn warning" onClick={() => triggerHazardTest('heat_test')}>Simulate Heat</button>
                <button className="btn success" onClick={() => triggerHazardTest('clear')}>Clear</button>
              </div>
            </div>
          )}
        </>
      )}

      {/* ENGINEER PROFILE (Technical Telemetry, Charts, Manual D-Pad, Logs, Settings) */}
      {profile === 'engineer' && (
        <>
          {/* Raw Multi-Sensor Readouts */}
          <section className="metric-grid">
            <div className="metric-card">
              <div className="metric-label"><span>Sharp PM2.5</span><span className="mono">A0</span></div>
              <div className="metric-val">{telemetry.sensors?.pm25}<span className="metric-unit">µg/m³</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>MQ-2 Gas Ratio</span><span className="mono">A1</span></div>
              <div className="metric-val">{telemetry.sensors?.mq2_ratio}×<span className="metric-unit">{telemetry.sensors?.mq2_v}V</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>MQ-135 Air Ratio</span><span className="mono">A2</span></div>
              <div className="metric-val">{telemetry.sensors?.mq135_ratio}×<span className="metric-unit">{telemetry.sensors?.mq135_v}V</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>4-Way IR Flame</span><span className="mono">N/E/S/W</span></div>
              <div className="metric-val">{Math.round((telemetry.sensors?.flame ?? 0) * 100)}<span className="metric-unit">% ({telemetry.sensors?.flame_dirs?.dominant ?? 'N'})</span></div>
              <div className="card-sub mono" style={{ marginTop: 4 }}>
                N:{Math.round((telemetry.sensors?.flame_dirs?.N ?? 0) * 100)} E:{Math.round((telemetry.sensors?.flame_dirs?.E ?? 0) * 100)} S:{Math.round((telemetry.sensors?.flame_dirs?.S ?? 0) * 100)} W:{Math.round((telemetry.sensors?.flame_dirs?.W ?? 0) * 100)}
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>AHT30 Temp / RH</span><span className="mono">I²C</span></div>
              <div className="metric-val">{telemetry.sensors?.temp_c}°C<span className="metric-unit">{telemetry.sensors?.humidity}%</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>Turret US / Pan</span><span className="mono">D9/D11</span></div>
              <div className="metric-val">{telemetry.sensors?.ultrasonic_cm}<span className="metric-unit">cm @ {telemetry.motors?.pan_deg ?? 90}°</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>Edge Impulse / Fusion</span><span className="mono">AI</span></div>
              <div className="metric-val">{Math.round((telemetry.confidence ?? 0) * 100)}<span className="metric-unit">%</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>Smolder Slope (Δ/s)</span><span className="mono">{telemetry.rate_of_rise?.early_smolder ? 'RISING' : 'STEADY'}</span></div>
              <div className="metric-val">{telemetry.rate_of_rise?.pm25_rate ?? 0}<span className="metric-unit">µg/m³/s</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>ArUco Drift Resets</span><span className="mono">CV</span></div>
              <div className="metric-val">{telemetry.pose?.aruco_resets ?? 0}<span className="metric-unit">{telemetry.sensors?.obj_temp_c > -50 ? `| ${telemetry.sensors.obj_temp_c}°C` : 'resets'}</span></div>
            </div>
          </section>

          <div className="grid-2">
          <div className="card">
              <div className="card-head">
                <div className="card-title">
                  <Activity size={18} color="#38bdf8" />
                  Live Multi-Sensor Fusion Trend
                </div>
                <span className="card-sub mono">
                  Modalities: {telemetry.active_modalities ?? 0}/5 • Source: {telemetry.ai?.source}
                </span>
              </div>
              <TrendChart history={history} />
            </div>

          <div className="card">
              <div className="card-head">
                <div className="card-title">
                  <MapPin size={18} color="#38bdf8" />
                  Odometry &amp; Arena Localization
                </div>
                <button className="btn" onClick={() => dispatchCommand('reset_pose')}>
                  <RotateCcw size={14} /> Zero Origin
                </button>
              </div>
              <ArenaMap pose={telemetry.pose} hazards={telemetry.hazards} />
              <p className="card-sub mono" style={{ marginTop: 8 }}>
                Pose: ({telemetry.pose?.x}m, {telemetry.pose?.y}m, {telemetry.pose?.yaw}°) | WP {telemetry.motors?.waypoint ?? 1}/4 | L298N: L={telemetry.motors?.left_pwm} R={telemetry.motors?.right_pwm} | IMU: {telemetry.motors?.imu_ok ? 'MPU6050' : 'EST'} | Bat: {telemetry.sensors?.battery_v > 0 ? `${telemetry.sensors.battery_v.toFixed(1)}V` : '3S Pack'}
              </p>
            </div>
          </div>

          <div className="grid-3">
            {/* Manual D-Pad Control */}
          <div className="card">
              <div className="card-head">
                <div className="card-title"><Cpu size={18} color="#38bdf8" /> Diagnostic Override (L298N)</div>
                <button className="btn" onClick={() => dispatchCommand('dry_pump')}>
                  Dry Pump: {telemetry.motors?.pump_active ? 'ON' : 'OFF'}
                </button>
              </div>
              <div className="dpad">
                <div />
                <button className="btn" onClick={() => dispatchCommand('manual_move', { left_pwm: 170, right_pwm: 170 })}><ArrowUp size={18} /></button>
                <div />
                <button className="btn" onClick={() => dispatchCommand('manual_move', { left_pwm: -165, right_pwm: 165 })}><ArrowLeft size={18} /></button>
                <button className="btn danger" onClick={() => dispatchCommand('manual_move', { left_pwm: 0, right_pwm: 0 })}><Square size={16} /></button>
                <button className="btn" onClick={() => dispatchCommand('manual_move', { left_pwm: 165, right_pwm: -165 })}><ArrowRight size={18} /></button>
                <div />
                <button className="btn" onClick={() => dispatchCommand('manual_move', { left_pwm: -160, right_pwm: -160 })}><ArrowDown size={18} /></button>
                <div />
              </div>
              <div style={{ marginTop: 12 }}>
                <div className="card-sub" style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                  <span>Turret Pan Servo (D9): {panSlider}°</span>
                  <button
                    className="btn"
                    style={{ padding: '3px 8px', fontSize: '0.75rem' }}
                    onClick={() => dispatchCommand('set_pan', { pan_deg: 90, auto_sweep: true })}
                  >
                    Auto-Sweep
                  </button>
                </div>
                <input
                  type="range"
                  min="0"
                  max="180"
                  value={panSlider}
                  onChange={(e) => {
                    const deg = Number(e.target.value);
                    setPanSlider(deg);
                    dispatchCommand('set_pan', { pan_deg: deg, auto_sweep: false });
                  }}
                  style={{ width: '100%' }}
                />
              </div>
            </div>

            {/* Safe Controlled Hazard Testing */}
          <div className="card">
              <div className="card-head">
                <div className="card-title"><Flame size={18} color="#f59e0b" /> Safe Test Injection</div>
                <span className="card-sub">Smoke-free verification</span>
              </div>
              <p className="card-sub" style={{ marginBottom: 12 }}>
                Test multi-sensor fusion, localization, and UNO R4 Beacon triggers safely without open flames.
              </p>
              <div className="action-row">
                <button className="btn danger" onClick={() => triggerHazardTest('fire')}>Test Fire</button>
                <button className="btn warning" onClick={() => triggerHazardTest('smoke')}>Test Smoke</button>
                <button className="btn warning" onClick={() => triggerHazardTest('smolder_test')}>Test Smolder</button>
                <button className="btn warning" onClick={() => triggerHazardTest('ir_test')}>Test IR</button>
                <button className="btn warning" onClick={() => triggerHazardTest('heat_test')}>Test Heat</button>
                <button className="btn success" onClick={() => triggerHazardTest('clear')}>Clear</button>
              </div>
            </div>

            {/* Connection & Firebase / Beacon Settings */}
          <div className="card">
              <div className="card-head">
                <div className="card-title"><Sliders size={18} color="#38bdf8" /> Sync &amp; Beacon Settings</div>
              </div>
              <div className="form-grid">
                <div className="input-group">
                  <label htmlFor="telemetry-source">Telemetry Source</label>
                  <select id="telemetry-source" name="telemetry-source" value={sourceMode} onChange={(e) => setSourceMode(e.target.value)}>
                    <option value="auto">Auto-Detect (Live LAN → Demo Fallback)</option>
                    <option value="lan">UNO Q Local LAN (FastAPI/WS)</option>
                    <option value="firebase">Firebase Realtime Database</option>
                    <option value="demo">Built-In Demo Simulator</option>
                  </select>
                </div>
                <div className="input-group">
                  <label htmlFor="unoq-lan-url">UNO Q LAN URL</label>
                  <input id="unoq-lan-url" name="unoq-lan-url" value={lanUrl} onChange={(e) => setLanUrl(e.target.value)} placeholder="http://localhost:8085" />
                </div>
                <div className="input-group">
                  <label htmlFor="firebase-rtdb-url">Firebase RTDB URL</label>
                  <input id="firebase-rtdb-url" name="firebase-rtdb-url" value={firebaseUrl} onChange={(e) => setFirebaseUrl(e.target.value)} placeholder="https://your-db.firebaseio.com" />
                </div>
                <div className="input-group">
                  <label htmlFor="beacon-ip">UNO R4 Beacon IP (Optional)</label>
                  <input id="beacon-ip" name="beacon-ip" value={beaconIp} onChange={(e) => setBeaconIp(e.target.value)} placeholder="192.168.43.55" />
                </div>
              </div>
              {isLiveLan && (
                <button
                  className="btn primary"
                  style={{ marginTop: 10 }}
                  onClick={() => dispatchCommand('update_settings', { firebase_db_url: firebaseUrl, beacon_host: beaconIp })}
                >
                  Push Config to UNO Q
                </button>
              )}
            </div>
          </div>

          {/* System Event Logs & Export (Judging 6.4) */}
          <div className="card">
            <div className="card-head">
              <div className="card-title">System Audit Logs (Judging 6.4)</div>
              <div className="action-row">
                {isLiveLan && (
                  <a
                    className="btn primary"
                    style={{ textDecoration: 'none' }}
                    href={`${lanUrl.replace(/\/$/, '')}/api/report`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <FileText size={14} /> Printable Report
                  </a>
                )}
                <button className="btn" onClick={() => exportLogs('csv')}><Download size={14} /> Export CSV</button>
                <button className="btn" onClick={() => exportLogs('json')}><Download size={14} /> Export JSON</button>
              </div>
            </div>
            <div className="log-table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Hazard</th>
                    <th>Zone &amp; Coords</th>
                    <th>PM2.5</th>
                    <th>MQ-2</th>
                    <th>Flame</th>
                    <th>Temp</th>
                    <th>Confidence</th>
                  </tr>
                </thead>
                <tbody className="mono">
                  {(telemetry.events || []).length === 0 ? (
                    <tr><td colSpan="8" style={{ color: '#94a3b8' }}>No incidents logged yet.</td></tr>
                  ) : (
                    telemetry.events.map((ev) => (
                      <tr key={ev.id}>
                        <td>{new Date(ev.timestamp * 1000).toLocaleTimeString()}</td>
                        <td>{ev.hazard_type}</td>
                        <td>{ev.zone} ({ev.x}, {ev.y})</td>
                        <td>{ev.pm25}</td>
                        <td>{ev.mq2_ratio}×</td>
                        <td>{Math.round(ev.flame * 100)}%</td>
                        <td>{ev.temp_c}°C</td>
                        <td>{Math.round(ev.confidence * 100)}%</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
