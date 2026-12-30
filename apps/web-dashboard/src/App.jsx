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
  Database,
  Download,
  FileText,
  Flame,
  Home,
  Layers,
  MapPin,
  Maximize2,
  Palette,
  Pause,
  Play,
  Radar,
  Radio,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Square,
  UserCheck,
  Video,
  Volume2,
  VolumeX,
  Wrench,
  X,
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
  const [theme, setTheme] = useState(() => localStorage.getItem('agni_v2_theme') || 'fireops');
  const [tempUnit, setTempUnit] = useState(() => localStorage.getItem('agni_v2_temp_unit') || 'C');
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
  const [hudEnabled, setHudEnabled] = useState(true);
  const [streamNonce, setStreamNonce] = useState(0);
  const [camPushActive, setCamPushActive] = useState(false);
  const [camPushNote, setCamPushNote] = useState('');
  const [preflight, setPreflight] = useState(null);
  const [replayData, setReplayData] = useState([]);
  const [replayIdx, setReplayIdx] = useState(0);
  const [lockoutNote, setLockoutNote] = useState('');
  const [editingWaypoints, setEditingWaypoints] = useState(false);
  const [draftWaypoints, setDraftWaypoints] = useState([]);
  const [arenaWInput, setArenaWInput] = useState('4.0');
  const [arenaHInput, setArenaHInput] = useState('3.0');
  const [trimPwm, setTrimPwm] = useState(0);
  const [showOcc, setShowOcc] = useState(true);
  const [showHeat, setShowHeat] = useState(true);
  const [showWaypoints, setShowWaypoints] = useState(true);
  const [showTrail, setShowTrail] = useState(true);
  const [videoTheater, setVideoTheater] = useState(false);
  const [datasetStats, setDatasetStats] = useState({});
  const [captureNote, setCaptureNote] = useState('');
  const isLiveLan = (sourceMode === 'lan' || sourceMode === 'auto') && connStatus === 'online';
  const lastSpokenAlertRef = useRef('');
  const camStreamRef = useRef(null);
  const camPushTimerRef = useRef(null);
  const retryTimerRef = useRef(null);
  const holdTimerRef = useRef(null);

  const playAlertChime = () => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      osc.frequency.setValueAtTime(1180, ctx.currentTime + 0.12);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.28);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.3);
    } catch {
      // ignore blocked audio context
    }
  };

  const demoHazardRef = useRef(demoHazard);
  demoHazardRef.current = demoHazard;

  useEffect(() => {
    localStorage.setItem('agni_v2_profile', profile);
  }, [profile]);

  useEffect(() => {
    localStorage.setItem('agni_v2_theme', theme);
    if (typeof document !== 'undefined') {
      document.documentElement.dataset.theme = theme;
    }
  }, [theme]);

  useEffect(() => {
    localStorage.setItem('agni_v2_temp_unit', tempUnit);
  }, [tempUnit]);

  const fmtTemp = (c) => {
    const val = Number(c ?? 26);
    if (tempUnit === 'F') return `${(val * 1.8 + 32).toFixed(1)}°F`;
    return `${val.toFixed(1)}°C`;
  };

  const captureTrainingSample = async (label) => {
    if (!isLiveLan) return;
    try {
      const base = lanUrl.replace(/\/$/, '');
      const res = await fetch(`${base}/api/dataset/capture?label=${encodeURIComponent(label)}`, { method: 'POST' });
      if (res.ok) {
        const d = await res.json();
        setCaptureNote(`Saved ${label} frame #${d.class_count}`);
        const st = await fetch(`${base}/api/dataset/stats`);
        if (st.ok) setDatasetStats((await st.json()).counts || {});
      }
    } catch {
      setCaptureNote('Dataset capture failed');
    }
  };

  useEffect(() => {
    localStorage.setItem('agni_v2_voice', String(voiceEnabled));
  }, [voiceEnabled]);

  useEffect(() => {
    return () => {
      if (camPushTimerRef.current) clearInterval(camPushTimerRef.current);
      if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
      if (camStreamRef.current) {
        camStreamRef.current.getTracks().forEach((t) => t.stop());
      }
    };
  }, []);

  const stopDeviceCamBridge = () => {
    if (camPushTimerRef.current) {
      clearInterval(camPushTimerRef.current);
      camPushTimerRef.current = null;
    }
    if (camStreamRef.current) {
      camStreamRef.current.getTracks().forEach((t) => t.stop());
      camStreamRef.current = null;
    }
    setCamPushActive(false);
  };

  const toggleDeviceCamBridge = async () => {
    if (camPushActive) {
      stopDeviceCamBridge();
      setCamPushNote('');
      return;
    }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      setCamPushNote('Browser camera requires localhost or HTTPS context.');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'environment' },
        audio: false,
      });
      camStreamRef.current = stream;
      const video = document.createElement('video');
      video.srcObject = stream;
      video.muted = true;
      await video.play();
      const canvas = document.createElement('canvas');
      canvas.width = 480;
      canvas.height = 360;
      const ctx = canvas.getContext('2d');
      const pushUrl = `${lanUrl.replace(/\/$/, '')}/api/camera/push`;
      let inFlight = false;
      setCamPushActive(true);
      setCamPushNote('Streaming local camera -> UNO Q Vision AI');
      camPushTimerRef.current = setInterval(() => {
        if (inFlight || video.readyState < 2 || !ctx) return;
        inFlight = true;
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(
          async (blob) => {
            try {
              if (blob) {
                await fetch(pushUrl, { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: blob });
              }
            } catch {
              // ignore transient Wi-Fi drop
            } finally {
              inFlight = false;
            }
          },
          'image/jpeg',
          0.74
        );
      }, 75);
    } catch (err) {
      stopDeviceCamBridge();
      setCamPushNote(`Cam denied/unavailable (${err?.message || 'error'})`);
    }
  };

  const fetchPreflight = async () => {
    if (!isLiveLan) return;
    try {
      const res = await fetch(`${lanUrl.replace(/\/$/, '')}/api/preflight`);
      if (res.ok) setPreflight(await res.json());
    } catch {
      // ignore
    }
  };

  const fetchReplay = async () => {
    if (!isLiveLan) return;
    try {
      const res = await fetch(`${lanUrl.replace(/\/$/, '')}/api/replay?limit=160`);
      if (res.ok) {
        const d = await res.json();
        setReplayData(d.samples || []);
        setReplayIdx(Math.max(0, (d.samples || []).length - 1));
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (telemetry.hazard_level === 'CRITICAL') {
      const key = `${telemetry.hazard_type}-${telemetry.pose?.zone}`;
      if (lastSpokenAlertRef.current !== key) {
        lastSpokenAlertRef.current = key;
        playAlertChime();
        if (voiceEnabled && typeof window !== 'undefined' && 'speechSynthesis' in window) {
          window.speechSynthesis.cancel();
          const utter = new SpeechSynthesisUtterance(
            `Critical alert. ${telemetry.ai?.triage?.label || telemetry.hazard_type} detected in ${telemetry.pose?.zone}.`
          );
          window.speechSynthesis.speak(utter);
        }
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
      const res = await sendLanCommand(lanUrl, { action, ...extra });
      if (res && res.interlocked) {
        setLockoutNote(res.reason || 'Water pump locked out on electrical overheat.');
      } else if (action === 'dry_pump' || action === 'acknowledge' || action === 'patrol') {
        setLockoutNote('');
      }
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

  const startHoldDrive = (leftPwm, rightPwm) => {
    if (holdTimerRef.current) clearInterval(holdTimerRef.current);
    dispatchCommand('manual_move', { left_pwm: leftPwm, right_pwm: rightPwm });
    if (leftPwm !== 0 || rightPwm !== 0) {
      holdTimerRef.current = setInterval(() => {
        dispatchCommand('manual_move', { left_pwm: leftPwm, right_pwm: rightPwm });
      }, 260);
    }
  };

  const stopHoldDrive = () => {
    if (holdTimerRef.current) {
      clearInterval(holdTimerRef.current);
      holdTimerRef.current = null;
      dispatchCommand('manual_move', { left_pwm: 0, right_pwm: 0 });
    }
  };

  useEffect(() => {
    if (profile !== 'engineer') return undefined;
    const keyMap = {
      w: [170, 170],
      arrowup: [170, 170],
      s: [-160, -160],
      arrowdown: [-160, -160],
      a: [-165, 165],
      arrowleft: [-165, 165],
      d: [165, -165],
      arrowright: [165, -165],
    };
    const onKeyDown = (e) => {
      if (e.repeat) return;
      const tag = (e.target?.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const k = e.key.toLowerCase();
      if (k === ' ') {
        e.preventDefault();
        stopHoldDrive();
        dispatchCommand('manual_move', { left_pwm: 0, right_pwm: 0 });
      } else if (keyMap[k]) {
        e.preventDefault();
        startHoldDrive(keyMap[k][0], keyMap[k][1]);
      }
    };
    const onKeyUp = (e) => {
      const k = e.key.toLowerCase();
      if (keyMap[k]) stopHoldDrive();
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('keyup', onKeyUp);
      if (holdTimerRef.current) clearInterval(holdTimerRef.current);
    };
  }, [profile, isLiveLan, sourceMode, lanUrl]);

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

          <div className="profile-switch" role="group" aria-label="Theme">
            {[
              ['fireops', 'FireOps'],
              ['emerald', 'Emerald'],
              ['daylight', 'Daylight'],
            ].map(([id, label]) => (
              <button
                key={id}
                className={`profile-btn ${theme === id ? 'active' : ''}`}
                style={{ padding: '5px 10px', fontSize: '0.75rem' }}
                onClick={() => setTheme(id)}
                title={`Switch to ${label} theme`}
              >
                <Palette size={13} /> {label}
              </button>
            ))}
          </div>

          <button
            className="btn sm"
            onClick={() => setTempUnit((u) => (u === 'C' ? 'F' : 'C'))}
            title="Switch Temperature Units"
          >
            °{tempUnit}
          </button>

          <button
            className="btn"
            style={{ padding: '6px 11px', fontSize: '0.8rem' }}
            onClick={() => setVoiceEnabled((v) => !v)}
            title="Toggle Voice Alerts"
          >
            {voiceEnabled ? <Volume2 size={15} color="var(--cyan)" /> : <VolumeX size={15} color="var(--muted)" />}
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

      {/* Universal Mission & Safety Command Deck */}
      <section className="command-deck">
        <div className="action-row">
          {telemetry.motors?.mode !== 'PATROL' || telemetry.state === 'IDLE' ? (
            <button className="btn success sm" onClick={() => dispatchCommand('patrol')}>
              <Play size={14} /> Start Patrol
            </button>
          ) : (
            <button className="btn sm" onClick={() => dispatchCommand('pause')}>
              <Pause size={14} /> Pause Rover
            </button>
          )}
          <button className="btn sm" onClick={() => dispatchCommand('return_home')}>
            <Home size={14} /> A* Return Home
          </button>
          <button
            className={`btn sm ${telemetry.beacon?.siren_active ? 'danger' : ''}`}
            onClick={() => dispatchCommand(telemetry.beacon?.siren_active ? 'silence_beacon' : 'trigger_beacon')}
          >
            {telemetry.beacon?.siren_active ? <BellOff size={14} /> : <Bell size={14} />}
            {telemetry.beacon?.siren_active ? 'Silence Beacon' : 'Test Beacon'}
          </button>
          <button
            className={`btn sm ${telemetry.motors?.suppress_armed ? 'warning' : ''}`}
            onClick={() => dispatchCommand('arm_suppression')}
          >
            Auto-Suppress: {telemetry.motors?.suppress_active ? 'SWEEPING' : telemetry.motors?.suppress_armed ? 'ARMED' : 'OFF'}
          </button>
          <button
            className={`btn sm ${telemetry.ai?.calibrated ? 'success' : ''}`}
            onClick={() => dispatchCommand('calibrate')}
          >
            {telemetry.ai?.calibrated ? 'Room Calibrated' : 'Calibrate Room'}
          </button>
          <button className="btn sm" onClick={() => dispatchCommand('reset_pose')}>
            <RotateCcw size={14} /> Clear Map
          </button>
        </div>

        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className={`badge ${telemetry.mcu_connected || telemetry.simulated ? 'safe' : 'warn'}`}>
            MCU: {telemetry.mcu_connected ? 'LIVE' : 'SIM'}
          </span>
          <span className={`badge ${telemetry.ai?.sensors_mlp?.available ? 'info' : 'warn'}`}>
            MLP: {telemetry.ai?.sensors_mlp?.label || 'idle'} ({Math.round((telemetry.ai?.sensors_mlp?.confidence ?? 0) * 100)}%)
          </span>
          {(telemetry.diagnostics?.faults || []).length > 0 ? (
            <span className="badge danger" title={telemetry.diagnostics.faults.join(', ')}>
              <ShieldAlert size={12} /> {telemetry.diagnostics.faults.length} Unwired/Fault
            </span>
          ) : (
            <span className="badge safe">All Sensors Wired</span>
          )}
        </div>
      </section>

      {/* RESPONDER PROFILE (Full-Width 3-Column Command Center) */}
      {profile === 'responder' && (
        <>
          <div className="responder-grid">
            <div className="card">
              <div className="card-head">
                <div className="card-title">
                  <MapPin size={18} color="var(--accent)" />
                  Live Facility Patrol Map
                </div>
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
                  <button className={`btn sm ${showOcc ? 'primary' : ''}`} onClick={() => setShowOcc((v) => !v)}>
                    <Layers size={12} /> Obstacles
                  </button>
                  <button className={`btn sm ${showHeat ? 'primary' : ''}`} onClick={() => setShowHeat((v) => !v)}>
                    Heat
                  </button>
                  <button className={`btn sm ${showWaypoints ? 'primary' : ''}`} onClick={() => setShowWaypoints((v) => !v)}>
                    Route
                  </button>
                  <button className={`btn sm ${showTrail ? 'primary' : ''}`} onClick={() => setShowTrail((v) => !v)}>
                    Trail
                  </button>
                </div>
              </div>
              <p className="card-sub" style={{ marginBottom: 8 }}>
                <strong>{telemetry.pose?.zone}</strong> ({telemetry.pose?.x}m, {telemetry.pose?.y}m, {telemetry.pose?.yaw}°) • Waypoint {telemetry.motors?.waypoint ?? 1}/{telemetry.motors?.waypoint_count ?? 4}
              </p>
              <ArenaMap
                pose={telemetry.pose}
                hazards={telemetry.hazards}
                arenaWidth={telemetry.arena?.width_m ?? 4.0}
                arenaHeight={telemetry.arena?.height_m ?? 3.0}
                waypoints={telemetry.arena?.waypoints || []}
                occCells={telemetry.arena?.occ_cells || []}
                heatCells={telemetry.arena?.heat_cells || []}
                rthPath={telemetry.arena?.rth_path || []}
                gridCols={telemetry.arena?.cols ?? 16}
                gridRows={telemetry.arena?.rows ?? 12}
                showOcc={showOcc}
                showHeat={showHeat}
                showWaypoints={showWaypoints}
                showTrail={showTrail}
              />
              <div className="legend-row">
                <span><i className="legend-dot" style={{ background: '#94a3b8' }} />Obstacle</span>
                <span><i className="legend-dot" style={{ background: '#f59e0b' }} />Thermal/Gas</span>
                <span><i className="legend-dot" style={{ background: '#10b981' }} />Patrol WP</span>
                <span><i className="legend-dot" style={{ background: '#22d3ee' }} />A* Return</span>
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
                {telemetry.arena?.plume_vector?.active && (
                  <span className="badge warn">
                    Plume: {telemetry.arena.plume_vector.label}
                  </span>
                )}
                {telemetry.motors?.suppress_active && (
                  <span className="badge danger">NOZZLE SWEEP SUPPRESSION ACTIVE</span>
                )}
                {telemetry.rescan_pending && (
                  <span className="badge warn">
                    Priority Re-Scan: WP {telemetry.rescan_pending.wp_idx} ({telemetry.rescan_pending.zone}) in {telemetry.rescan_pending.due_in_s}s
                  </span>
                )}
              </div>
              {telemetry.ai?.evacuation?.active && (
                <p className="card-sub" style={{ marginTop: 8, color: '#67e8f9' }}>
                  <strong>Evacuation Route:</strong> {telemetry.ai.evacuation.route}
                </p>
              )}
              {telemetry.ai?.slm_advisory?.summary && (
                <p className="card-sub" style={{ marginTop: 6, color: '#cbd5e1' }}>
                  <strong>Edge SLM Advisory:</strong> {telemetry.ai.slm_advisory.summary}
                </p>
              )}
            </div>

            <div className="card">
              <div className="card-head">
                <div className="card-title">
                  <Camera size={18} color="#38bdf8" />
                  Rover Visual Feed
                </div>
                <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                  {isLiveLan && (
                    <span className="badge info mono" style={{ fontSize: '0.72rem' }}>
                      {Math.round(telemetry.camera_fps ?? 0)} FPS
                    </span>
                  )}
                  <span className="card-sub">
                    {telemetry.ai?.label === 'normal' ? 'Normal' : `Hazard (${telemetry.ai?.label})`}
                  </span>
                </div>
              </div>

              <div className="camera-frame">
                {isLiveLan ? (
                  <img
                    key={`${lanUrl}-${hudEnabled}-${streamNonce}`}
                    src={`${lanUrl.replace(/\/$/, '')}/api/video_feed?hud=${hudEnabled ? 1 : 0}&r=${streamNonce}`}
                    alt="Rover Live MJPEG Stream"
                    onError={() => {
                      if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
                      retryTimerRef.current = setTimeout(() => setStreamNonce((n) => n + 1), 1500);
                    }}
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
                  <span>Status: {telemetry.state} • Pan: {telemetry.motors?.pan_deg ?? 90}° • {telemetry.ai?.source || 'AI'}</span>
                  <span>Confidence: {Math.round((telemetry.confidence ?? 0) * 100)}%</span>
                </div>
              </div>

              {isLiveLan && (
                <>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8, alignItems: 'center' }}>
                    <button
                      className="btn sm"
                      onClick={() => {
                        setHudEnabled((h) => !h);
                        dispatchCommand('toggle_hud');
                      }}
                    >
                      HUD: {hudEnabled ? 'ON' : 'OFF'}
                    </button>
                    <button
                      className={`btn sm ${telemetry.ai?.camera_rotate_180 ? 'primary' : ''}`}
                      onClick={() => dispatchCommand('rotate_camera')}
                    >
                      Rotate 180°
                    </button>
                    <button className="btn sm" onClick={() => setVideoTheater(true)}>
                      <Maximize2 size={12} /> Expand
                    </button>
                    <button className="btn sm" onClick={() => setStreamNonce((n) => n + 1)}>
                      <RefreshCw size={12} /> Reconnect
                    </button>
                    <a
                      className="btn sm"
                      style={{ textDecoration: 'none' }}
                      href={`${lanUrl.replace(/\/$/, '')}/api/snapshot.jpg`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <Download size={12} /> Snapshot
                    </a>
                    <button
                      className={`btn sm ${camPushActive ? 'danger' : ''}`}
                      onClick={toggleDeviceCamBridge}
                    >
                      <Video size={12} /> {camPushActive ? 'Stop Device Cam' : 'Use Device Cam'}
                    </button>
                  </div>

                  {/* Quick Turret Pan Aim + Dataset Capture */}
                  <div style={{ marginTop: 10, padding: '8px 10px', borderRadius: 10, background: 'var(--surface-elevated)', border: '1px solid var(--border)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                      <span className="card-sub mono">Turret Aim: {panSlider}°</span>
                      <div style={{ display: 'flex', gap: 4 }}>
                        <button className="btn sm" onClick={() => { setPanSlider(35); dispatchCommand('set_pan', { pan_deg: 35, auto_sweep: false }); }}>35° R</button>
                        <button className="btn sm" onClick={() => { setPanSlider(90); dispatchCommand('set_pan', { pan_deg: 90, auto_sweep: false }); }}>90° C</button>
                        <button className="btn sm" onClick={() => { setPanSlider(145); dispatchCommand('set_pan', { pan_deg: 145, auto_sweep: false }); }}>145° L</button>
                        <button className={`btn sm ${telemetry.motors?.auto_sweep ? 'primary' : ''}`} onClick={() => dispatchCommand('set_pan', { pan_deg: 90, auto_sweep: true })}>Auto</button>
                      </div>
                    </div>
                    <input
                      type="range"
                      min="20"
                      max="160"
                      value={panSlider}
                      onChange={(e) => {
                        const deg = Number(e.target.value);
                        setPanSlider(deg);
                        dispatchCommand('set_pan', { pan_deg: deg, auto_sweep: false });
                      }}
                      style={{ width: '100%' }}
                    />
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginTop: 6 }}>
                      <span className="card-sub"><Database size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />Capture AI Sample:</span>
                      <button className="btn sm" onClick={() => captureTrainingSample('normal')}>+ Normal ({datasetStats.normal ?? 0})</button>
                      <button className="btn sm" onClick={() => captureTrainingSample('flame_source')}>+ Flame ({datasetStats.flame_source ?? 0})</button>
                      <button className="btn sm" onClick={() => captureTrainingSample('smoke_hazard')}>+ Smoke ({datasetStats.smoke_hazard ?? 0})</button>
                    </div>
                    {captureNote && <p className="card-sub" style={{ marginTop: 4, color: 'var(--safe)' }}>{captureNote}</p>}
                  </div>
                </>
              )}
              {camPushNote && <p className="card-sub" style={{ marginTop: 4 }}>{camPushNote}</p>}

              <div className="metric-grid" style={{ marginTop: 10, marginBottom: 0, gridTemplateColumns: 'repeat(2, 1fr)' }}>
                <div className="metric-card">
                  <div className="metric-label"><span>Air / Dust</span><span>{telemetry.sensors?.mq_heating ? 'WARMING' : 'CLEAN'}</span></div>
                  <div className="metric-val" style={{ fontSize: '1rem' }}>
                    {telemetry.sensors?.pm25 ?? 0} µg/m³ • ~{telemetry.sensors?.mq2_ppm ?? 0} ppm
                  </div>
                </div>
                <div className="metric-card">
                  <div className="metric-label"><span>Temp / Power</span><span>{telemetry.motors?.speed_scale_pct ?? 100}% SPD</span></div>
                  <div className="metric-val" style={{ fontSize: '1rem' }}>
                    {fmtTemp(telemetry.sensors?.temp_c)} • {telemetry.sensors?.battery_v > 0 ? `${telemetry.sensors.battery_v.toFixed(1)}V` : '3S Ready'}
                  </div>
                </div>
                <div className="metric-card">
                  <div className="metric-label"><span>Beacon Siren</span></div>
                  <div className="metric-val" style={{ fontSize: '1rem' }}>
                    {telemetry.beacon?.siren_active ? 'SOUNDING' : 'STANDBY'}
                  </div>
                </div>
                <div className="metric-card">
                  <div className="metric-label"><span>360° IR Watch</span></div>
                  <div className="metric-val" style={{ fontSize: '1rem' }}>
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
                  <span className="card-sub mono">Pan {telemetry.motors?.pan_deg ?? 90}° • WP {telemetry.motors?.waypoint ?? 1}/{telemetry.motors?.waypoint_count ?? 4}</span>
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
              <div className="metric-label"><span>MQ-2 Gas Ratio</span><span className="mono">{telemetry.sensors?.mq_heating ? 'WARMING' : 'A1'}</span></div>
              <div className="metric-val">{telemetry.sensors?.mq2_ratio}×<span className="metric-unit">~{telemetry.sensors?.mq2_ppm ?? 0}ppm ({telemetry.sensors?.mq2_v}V)</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label"><span>MQ-135 Air Ratio</span><span className="mono">{telemetry.sensors?.mq_heating ? 'WARMING' : 'A2'}</span></div>
              <div className="metric-val">{telemetry.sensors?.mq135_ratio}×<span className="metric-unit">~{telemetry.sensors?.mq135_ppm ?? 0}ppm ({telemetry.sensors?.mq135_v}V)</span></div>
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
              <div className="metric-val">{fmtTemp(telemetry.sensors?.temp_c)}<span className="metric-unit">{telemetry.sensors?.humidity}%</span></div>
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
            <div className="metric-card">
              <div className="metric-label"><span>Sensors Neural MLP</span><span className="mono">{telemetry.ai?.sensors_mlp?.available ? '3s WIN' : 'IDLE'}</span></div>
              <div className="metric-val" style={{ fontSize: '1.1rem' }}>
                {telemetry.ai?.sensors_mlp?.label || 'normal'}
                <span className="metric-unit">{Math.round((telemetry.ai?.sensors_mlp?.confidence ?? 0) * 100)}%</span>
              </div>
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
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <button
                    className={`btn ${editingWaypoints ? 'primary' : ''}`}
                    onClick={() => {
                      if (!editingWaypoints) {
                        setArenaWInput(String(telemetry.arena?.width_m ?? 4.0));
                        setArenaHInput(String(telemetry.arena?.height_m ?? 3.0));
                        setDraftWaypoints([]);
                      }
                      setEditingWaypoints((v) => !v);
                    }}
                  >
                    {editingWaypoints ? 'Cancel Edit' : 'Edit Waypoints'}
                  </button>
                  <button className="btn" onClick={() => dispatchCommand('reset_pose')}>
                    <RotateCcw size={14} /> Zero Origin
                  </button>
                </div>
              </div>
              <ArenaMap
                pose={telemetry.pose}
                hazards={telemetry.hazards}
                arenaWidth={editingWaypoints ? Number(arenaWInput) || 4.0 : (telemetry.arena?.width_m ?? 4.0)}
                arenaHeight={editingWaypoints ? Number(arenaHInput) || 3.0 : (telemetry.arena?.height_m ?? 3.0)}
                waypoints={editingWaypoints ? draftWaypoints : (telemetry.arena?.waypoints || [])}
                occCells={telemetry.arena?.occ_cells || []}
                heatCells={telemetry.arena?.heat_cells || []}
                rthPath={telemetry.arena?.rth_path || []}
                gridCols={telemetry.arena?.cols ?? 16}
                gridRows={telemetry.arena?.rows ?? 12}
                editable={editingWaypoints}
                onAddWaypoint={(pt) => {
                  setDraftWaypoints((prev) => (prev.length >= 6 ? prev : [...prev, pt]));
                }}
              />
              {editingWaypoints && (
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 10 }}>
                  <label className="card-sub mono">
                    W(m):
                    <input
                      type="number"
                      step="0.5"
                      min="1.5"
                      max="12"
                      value={arenaWInput}
                      onChange={(e) => setArenaWInput(e.target.value)}
                      style={{ width: 60, marginLeft: 4 }}
                    />
                  </label>
                  <label className="card-sub mono">
                    H(m):
                    <input
                      type="number"
                      step="0.5"
                      min="1.5"
                      max="12"
                      value={arenaHInput}
                      onChange={(e) => setArenaHInput(e.target.value)}
                      style={{ width: 60, marginLeft: 4 }}
                    />
                  </label>
                  <button
                    className="btn primary"
                    disabled={draftWaypoints.length < 2}
                    onClick={() => {
                      dispatchCommand('set_waypoints', {
                        waypoints: draftWaypoints,
                        arena_width_m: Number(arenaWInput) || 4.0,
                        arena_height_m: Number(arenaHInput) || 3.0,
                      });
                      setEditingWaypoints(false);
                    }}
                  >
                    Apply {draftWaypoints.length} Waypoints
                  </button>
                  <button className="btn" onClick={() => setDraftWaypoints([])}>
                    Clear Pins
                  </button>
                  <button
                    className="btn"
                    onClick={() => {
                      const def = [[1.0, 0.75], [3.0, 0.75], [3.0, 2.25], [1.0, 2.25]];
                      setArenaWInput('4.0');
                      setArenaHInput('3.0');
                      setDraftWaypoints(def);
                      dispatchCommand('set_waypoints', {
                        waypoints: def,
                        arena_width_m: 4.0,
                        arena_height_m: 3.0,
                      });
                      setEditingWaypoints(false);
                    }}
                  >
                    Reset 4×3m
                  </button>
                </div>
              )}
              <p className="card-sub mono" style={{ marginTop: 8 }}>
                Pose: ({telemetry.pose?.x}m, {telemetry.pose?.y}m, {telemetry.pose?.yaw}°) | WP {telemetry.motors?.waypoint ?? 1}/{telemetry.motors?.waypoint_count ?? 4} | Spd: {telemetry.motors?.speed_scale_pct ?? 100}% | L298N: L={telemetry.motors?.left_pwm} R={telemetry.motors?.right_pwm} | IMU: {telemetry.motors?.imu_ok ? 'MPU6050' : 'EST'} | Bat: {telemetry.sensors?.battery_v > 0 ? `${telemetry.sensors.battery_v.toFixed(1)}V` : '3S Pack'}
              </p>
            </div>
          </div>

          <div className="grid-3">
            {/* Manual D-Pad Control */}
          <div className="card">
              <div className="card-head">
                <div className="card-title"><Cpu size={18} color="#38bdf8" /> Diagnostic Override (L298N)</div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <button
                    className={`btn ${telemetry.motors?.pump_interlocked ? 'danger' : ''}`}
                    onClick={() => dispatchCommand('dry_pump')}
                  >
                    Dry Pump: {telemetry.motors?.pump_interlocked ? 'LOCKED (CO2)' : telemetry.motors?.pump_active ? 'ON' : 'OFF'}
                  </button>
                  <button
                    className={`btn ${telemetry.motors?.suppress_armed ? 'warning' : ''}`}
                    onClick={() => dispatchCommand('arm_suppression')}
                  >
                    Auto-Suppress: {telemetry.motors?.suppress_active ? 'SWEEPING' : telemetry.motors?.suppress_armed ? 'ARMED' : 'OFF'}
                  </button>
                  <button
                    className={`btn ${telemetry.ai?.calibrated ? 'success' : ''}`}
                    onClick={() => dispatchCommand('calibrate')}
                  >
                    {telemetry.ai?.calibrated ? 'Room Calibrated' : 'Calibrate Room'}
                  </button>
                  <button className="btn" onClick={() => dispatchCommand('return_home')}>
                    <Home size={14} /> A* Return Home
                  </button>
                </div>
              </div>
              {lockoutNote && (
                <p className="card-sub" style={{ color: '#fca5a5', marginBottom: 8 }}>
                  <ShieldAlert size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  {lockoutNote}
                </p>
              )}
              <div className="dpad">
                <div />
                <button
                  className="btn"
                  title="Hold Forward (W / Up Arrow)"
                  onPointerDown={() => startHoldDrive(170, 170)}
                  onPointerUp={stopHoldDrive}
                  onPointerLeave={stopHoldDrive}
                  onPointerCancel={stopHoldDrive}
                ><ArrowUp size={18} /></button>
                <div />
                <button
                  className="btn"
                  title="Hold Turn Left (A / Left Arrow)"
                  onPointerDown={() => startHoldDrive(-165, 165)}
                  onPointerUp={stopHoldDrive}
                  onPointerLeave={stopHoldDrive}
                  onPointerCancel={stopHoldDrive}
                ><ArrowLeft size={18} /></button>
                <button className="btn danger" title="Stop (Space)" onClick={() => { stopHoldDrive(); dispatchCommand('manual_move', { left_pwm: 0, right_pwm: 0 }); }}><Square size={16} /></button>
                <button
                  className="btn"
                  title="Hold Turn Right (D / Right Arrow)"
                  onPointerDown={() => startHoldDrive(165, -165)}
                  onPointerUp={stopHoldDrive}
                  onPointerLeave={stopHoldDrive}
                  onPointerCancel={stopHoldDrive}
                ><ArrowRight size={18} /></button>
                <div />
                <button
                  className="btn"
                  title="Hold Reverse (S / Down Arrow)"
                  onPointerDown={() => startHoldDrive(-160, -160)}
                  onPointerUp={stopHoldDrive}
                  onPointerLeave={stopHoldDrive}
                  onPointerCancel={stopHoldDrive}
                ><ArrowDown size={18} /></button>
                <div />
              </div>
              <p className="card-sub" style={{ textAlign: 'center', marginTop: 4 }}>
                Hold button or use WASD / Arrow keys (Space = Stop)
              </p>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'center', marginTop: 8 }}>
                <button className="btn" style={{ padding: '4px 8px', fontSize: '0.75rem' }} onClick={() => dispatchCommand('test_motor', { value: 'left' })}>
                  Test Left Wheel
                </button>
                <button className="btn" style={{ padding: '4px 8px', fontSize: '0.75rem' }} onClick={() => dispatchCommand('test_motor', { value: 'right' })}>
                  Test Right Wheel
                </button>
                <button
                  className={`btn ${telemetry.motors?.invert_left ? 'warning' : ''}`}
                  style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                  onClick={() => dispatchCommand('set_motor_invert', { invert_left: !telemetry.motors?.invert_left })}
                >
                  Flip L: {telemetry.motors?.invert_left ? 'INV' : 'NORM'}
                </button>
                <button
                  className={`btn ${telemetry.motors?.invert_right ? 'warning' : ''}`}
                  style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                  onClick={() => dispatchCommand('set_motor_invert', { invert_right: !telemetry.motors?.invert_right })}
                >
                  Flip R: {telemetry.motors?.invert_right ? 'INV' : 'NORM'}
                </button>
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
              <div style={{ marginTop: 10 }}>
                <div className="card-sub" style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                  <span>L/R Motor Trim: {trimPwm > 0 ? `+${trimPwm}` : trimPwm} PWM</span>
                  <button
                    className="btn"
                    style={{ padding: '2px 8px', fontSize: '0.72rem' }}
                    onClick={() => {
                      setTrimPwm(0);
                      dispatchCommand('set_trim', { trim_pwm: 0 });
                    }}
                  >
                    Center
                  </button>
                </div>
                <input
                  type="range"
                  min="-40"
                  max="40"
                  value={trimPwm}
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    setTrimPwm(v);
                    dispatchCommand('set_trim', { trim_pwm: v });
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

          {/* Judge Pre-Flight Check & Mission Replay (Engineer Mode) */}
          <div className="grid-2" style={{ marginBottom: 14 }}>
            <div className="card">
              <div className="card-head">
                <div className="card-title"><ShieldCheck size={18} color="#38bdf8" /> Pre-Flight Hardware Diagnostics</div>
                <button className="btn" onClick={fetchPreflight} disabled={!isLiveLan}>
                  <RefreshCw size={14} /> Run Self-Check
                </button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {[
                  ['MCU Bridge', preflight?.mcu_bridge ?? !telemetry.simulated],
                  ['Vision AI (.eim)', preflight?.edge_impulse_vision ?? String(telemetry.ai?.source || '').includes('edge-impulse')],
                  ['Sensors Neural MLP', preflight?.sensors_mlp_available ?? telemetry.ai?.sensors_mlp?.available],
                  ['Room Calibrated', preflight?.calibrated ?? telemetry.ai?.calibrated],
                  ['Camera Live', preflight?.camera_live ?? ((telemetry.camera_fps ?? 0) > 0 && !String(telemetry.camera_device || '').includes('No USB'))],
                  ['OLED (0x3C)', preflight?.oled_ok ?? telemetry.diagnostics?.oled_ok],
                  ['AHT30 (0x38)', preflight?.aht30_ok ?? telemetry.diagnostics?.aht30_ok],
                  ['MPU6050 IMU', preflight?.mpu6050_ok ?? telemetry.diagnostics?.mpu6050_ok],
                  ['Ultrasonic', preflight?.ultrasonic_ok ?? telemetry.diagnostics?.ultrasonic_ok],
                  ['Beacon Auto-Link', preflight?.beacon_linked ?? Boolean(telemetry.beacon?.beacon_host)],
                ].map(([label, ok]) => (
                  <span key={label} className={`badge ${ok ? 'info' : 'warn'}`} style={{ padding: '4px 8px' }}>
                    {label}: {ok ? 'OK' : 'WAIT'}
                  </span>
                ))}
                {(telemetry.diagnostics?.faults || []).length > 0 && (
                  <span className="badge danger" style={{ padding: '4px 8px' }}>
                    Wire Faults: {telemetry.diagnostics.faults.join(', ')}
                  </span>
                )}
              </div>
              <p className="card-sub mono" style={{ marginTop: 8 }}>
                Cam: {telemetry.camera_device || 'Standby'} ({Math.round(telemetry.camera_fps ?? 0)} FPS) | Vision: {telemetry.ai?.inference_ms ?? 0}ms | Fusion: {telemetry.ai?.fusion_ms ?? 0}ms | Beacon: {telemetry.beacon?.beacon_host || 'Auto-Scanning UDP :4210'}
              </p>
            </div>

            <div className="card">
              <div className="card-head">
                <div className="card-title"><Activity size={18} color="#38bdf8" /> Mission Timeline Replay</div>
                <button className="btn" onClick={fetchReplay} disabled={!isLiveLan}>
                  Load Replay ({replayData.length})
                </button>
              </div>
              {replayData.length === 0 ? (
                <p className="card-sub">Click "Load Replay" while connected to scrub recorded patrol trajectory &amp; sensor history.</p>
              ) : (
                <div>
                  <input
                    type="range"
                    min="0"
                    max={Math.max(0, replayData.length - 1)}
                    value={Math.min(replayIdx, replayData.length - 1)}
                    onChange={(e) => setReplayIdx(Number(e.target.value))}
                    style={{ width: '100%', marginBottom: 8 }}
                  />
                  {(() => {
                    const s = replayData[Math.min(replayIdx, replayData.length - 1)];
                    return s ? (
                      <div className="mono card-sub" style={{ fontSize: '0.8rem', lineHeight: 1.55 }}>
                        <div><strong>{new Date(s.timestamp * 1000).toLocaleTimeString()}</strong> • Mode: <strong>{s.state}</strong> • Pose: ({s.x}m, {s.y}m, {s.yaw}°)</div>
                        <div>PM2.5: {s.pm25} | MQ-2: {s.mq2_ratio}× | Flame: {Math.round(s.flame * 100)}% | Temp: {s.temp_c}°C | US: {s.ultrasonic_cm}cm</div>
                      </div>
                    ) : null;
                  })()}
                </div>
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
                {isLiveLan && (
                  <button className="btn danger" onClick={() => dispatchCommand('clear_logs')}>
                    Clear Logs
                  </button>
                )}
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
      {videoTheater && (
        <div className="modal-backdrop" onClick={() => setVideoTheater(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="card-head">
              <div className="card-title">
                <Camera size={18} color="var(--accent)" /> Live Rover Vision — {telemetry.state} ({Math.round(telemetry.camera_fps ?? 0)} FPS)
              </div>
              <button className="btn sm" onClick={() => setVideoTheater(false)}>
                <X size={14} /> Close
              </button>
            </div>
            <div style={{ width: '100%', maxHeight: '76vh', aspectRatio: '4 / 3', background: 'var(--map-bg)', borderRadius: 12, overflow: 'hidden' }}>
              <img
                src={`${lanUrl.replace(/\/$/, '')}/api/video_feed?hud=${hudEnabled ? 1 : 0}&r=${streamNonce}`}
                alt="Expanded Rover Feed"
                style={{ width: '100%', height: '100%', objectFit: 'contain' }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
