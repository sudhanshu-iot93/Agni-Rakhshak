/**
 * Dual-mode telemetry adapter for AgniRakshak Web Dashboard:
 *  - 'lan'      : WebSocket + REST directly against Arduino UNO Q (:8000)
 *  - 'firebase' : Firebase RTDB REST polling & commands
 *  - 'demo'     : Self-contained local browser simulator for UI previews
 */

export function createInitialDemoState() {
  return {
    timestamp: Date.now() / 1000,
    simulated: true,
    state: 'PATROL',
    hazard_level: 'NONE',
    hazard_type: 'NONE',
    confidence: 0.08,
    active_modalities: 0,
    pose: {
      x: 1.15,
      y: 0.95,
      yaw: 24,
      zone: 'Zone A - Entrance Corridor',
      aruco_resets: 0,
      last_aruco_id: null,
      trail: [
        { x: 0.5, y: 0.5, yaw: 20 },
        { x: 0.85, y: 0.72, yaw: 22 },
        { x: 1.15, y: 0.95, yaw: 24 },
      ],
    },
    sonar_scan: [
      { angle: 35, cm: 112 },
      { angle: 53, cm: 124 },
      { angle: 71, cm: 135 },
      { angle: 89, cm: 118 },
      { angle: 107, cm: 96 },
      { angle: 125, cm: 84 },
      { angle: 143, cm: 76 },
    ],
    hazards: [],
    arena: {
      width_m: 4.0,
      height_m: 3.0,
      cols: 16,
      rows: 12,
      occ_cells: [],
      heat_cells: [],
      rth_path: [],
      plume_vector: { active: false, dir_deg: 0, label: 'Stable Ambient' },
      waypoints: [
        [1.0, 0.75],
        [3.0, 0.75],
        [3.0, 2.25],
        [1.0, 2.25],
      ],
    },
    rescan_pending: null,
    sensors: {
      pm25: 19.2,
      mq2_v: 0.86,
      mq2_ratio: 1.01,
      mq2_ppm: 4,
      mq135_v: 0.84,
      mq135_ratio: 0.99,
      mq135_ppm: 0,
      mq_heating: false,
      flame: 0.03,
      flame_dirs: { N: 0.03, E: 0.02, S: 0.02, W: 0.02, dominant: 'N' },
      temp_c: 27.4,
      humidity: 51.0,
      obj_temp_c: 28.0,
      ultrasonic_cm: 72.5,
      battery_v: 11.9,
    },
    rate_of_rise: {
      pm25_rate: 0.0,
      mq2_rate: 0.0,
      temp_rate: 0.0,
      early_smolder: false,
    },
    motors: {
      left_pwm: 155,
      right_pwm: 155,
      pan_deg: 90,
      auto_sweep: true,
      waypoint: 1,
      waypoint_count: 4,
      mode: 'PATROL',
      imu_ok: true,
      pump_active: false,
      pump_interlocked: false,
      suppress_armed: false,
      suppress_active: false,
      invert_left: false,
      invert_right: false,
      trim_pwm: 0,
      speed_scale_pct: 100,
    },
    diagnostics: {
      oled_ok: true,
      aht30_ok: true,
      mpu6050_ok: false,
      mlx90614_ok: false,
      ina219_ok: true,
      ultrasonic_ok: true,
      faults: [],
    },
    ai: {
      source: 'edge-impulse-sim',
      label: 'normal',
      vision_score: 0.04,
      inference_ms: 16.5,
      fusion_ms: 0.4,
      calibrated: true,
      camera_rotate_180: false,
      evacuation: { active: false, route: 'All corridors clear for normal traffic.' },
      sensors_mlp: {
        available: true,
        label: 'normal',
        confidence: 0.99,
      },
      slm_advisory: {
        source: 'standby',
        summary: '',
      },
      triage: {
        category: 'SAFE',
        label: 'Nominal Environment',
        extinguisher: 'Standby',
        action: 'Autonomous patrol active; all environmental channels within baseline.',
      },
      brief: 'Patrolling Zone A - Entrance Corridor. Environment normal.',
    },
    beacon: {
      siren_active: false,
      silenced: false,
      last_ack_by: '',
      beacon_host: '',
    },
    events: [],
  };
}

export function stepDemoState(prev, demoHazard) {
  const dt = 0.5;
  let { x, y, yaw, trail } = prev.pose;
  let leftPwm = 0;
  let rightPwm = 0;

  if (prev.motors.mode === 'PATROL' && prev.state !== 'CONFIRMED_ALERT' && prev.state !== 'VERIFY') {
    leftPwm = 155;
    rightPwm = 155;
    const rad = (yaw * Math.PI) / 180;
    const nx = x + 0.32 * dt * Math.cos(rad);
    const ny = y + 0.32 * dt * Math.sin(rad);
    if (nx < 0.35 || nx > 3.65) {
      yaw = (180 - yaw + 14) % 360;
      leftPwm = 150;
      rightPwm = -150;
    } else if (ny < 0.35 || ny > 2.65) {
      yaw = (-yaw + 11) % 360;
      leftPwm = -150;
      rightPwm = 150;
    } else {
      x = nx;
      y = ny;
    }
  }

  const zone =
    x < 2
      ? y < 1.5
        ? 'Zone A - Entrance Corridor'
        : 'Zone C - Storage Rack'
      : y < 1.5
      ? 'Zone B - Electrical Bay'
      : 'Zone D - Chemical Shelf';

  const jitter = Math.sin(Date.now() / 700) * 0.04;
  let pm25 = 18.5 + Math.abs(jitter) * 40;
  let mq2Ratio = 1.01 + jitter;
  let mq135Ratio = 0.99 - jitter * 0.5;
  let flame = 0.03;
  let tempC = 27.3 + jitter * 3;
  let visionScore = 0.05;
  let state = prev.motors.mode === 'IDLE' ? 'IDLE' : 'PATROL';
  let hazardLevel = 'NONE';
  let hazardType = 'NONE';
  let confidence = 0.08;
  let activeModalities = 0;
  let brief = `Patrolling ${zone}. Environment normal.`;
  let hazards = prev.hazards;
  let events = prev.events;
  let siren = prev.beacon.siren_active;

  let triage = {
    category: 'SAFE',
    label: 'Nominal Environment',
    extinguisher: 'Standby',
    action: 'Autonomous patrol active; all environmental channels within baseline.',
  };
  let pm25Rate = 0.2;
  let mq2Rate = 0.01;
  let tempRate = 0.02;
  let earlySmolder = false;

  if (demoHazard === 'fire') {
    pm25 = 272.0;
    mq2Ratio = 2.34;
    mq135Ratio = 1.96;
    flame = 0.89;
    tempC = 46.5;
    visionScore = 0.92;
    state = 'CONFIRMED_ALERT';
    hazardLevel = 'CRITICAL';
    hazardType = 'SMOKE + GAS + FLAME';
    confidence = 0.94;
    activeModalities = 4;
    siren = !prev.beacon.silenced;
    triage = {
      category: 'ACTIVE_OPEN_FLAME',
      label: 'Active Flame Signature',
      extinguisher: 'Class ABC / CO2',
      action: 'Evacuate personnel, isolate fuel/power, and deploy Class ABC/CO2 suppression.',
    };
    brief = `Active fire signature in ${zone}. Smoke (272 ug/m3) and IR flame confirmed. ${triage.action}`;
    if (!hazards.some((h) => Math.hypot(h.x - x, h.y - y) < 0.45)) {
      const pin = {
        id: hazards.length + 1,
        x: Number(x.toFixed(2)),
        y: Number(y.toFixed(2)),
        zone,
        hazard_type: hazardType,
        confidence,
        summary: brief,
        timestamp: Date.now() / 1000,
      };
      hazards = [...hazards, pin];
      events = [
        {
          id: events.length + 1,
          timestamp: Date.now() / 1000,
          event_type: 'ALERT',
          hazard_type: hazardType,
          triage_category: triage.category,
          zone,
          x: pin.x,
          y: pin.y,
          confidence,
          pm25,
          mq2_ratio: mq2Ratio,
          mq135_ratio: mq135Ratio,
          flame,
          temp_c: tempC,
          snapshot_url: '',
          summary: brief,
        },
        ...events,
      ].slice(0, 15);
    }
  } else if (demoHazard === 'smoke') {
    pm25 = 225.0;
    mq2Ratio = 2.05;
    mq135Ratio = 1.82;
    flame = 0.12;
    tempC = 33.8;
    visionScore = 0.31;
    state = 'VERIFY';
    hazardLevel = 'WARNING';
    hazardType = 'SMOKE + GAS';
    confidence = 0.59;
    activeModalities = 2;
    triage = {
      category: 'TOXIC_GAS_LEAK',
      label: 'Smoke / Combustible Gas',
      extinguisher: 'Ventilate & Avoid Sparks',
      action: 'Ventilate zone immediately and avoid switching electrical loads.',
    };
    brief = `Elevated smoke & gas in ${zone}. ${triage.action}`;
  } else if (demoHazard === 'ir_test') {
    flame = 0.88;
    state = 'CONFIRMED_ALERT';
    hazardLevel = 'CRITICAL';
    hazardType = 'FLAME';
    confidence = 0.78;
    activeModalities = 1;
    siren = !prev.beacon.silenced;
    triage = {
      category: 'ACTIVE_OPEN_FLAME',
      label: 'Active Flame Signature',
      extinguisher: 'Class ABC / CO2',
      action: 'Evacuate personnel, isolate fuel/power, and deploy Class ABC/CO2 suppression.',
    };
    brief = `Sustained IR flame test confirmed in ${zone}. ${triage.action}`;
  } else if (demoHazard === 'heat_test') {
    tempC = 46.2;
    state = 'CONFIRMED_ALERT';
    hazardLevel = 'CRITICAL';
    hazardType = 'THERMAL';
    confidence = 0.78;
    activeModalities = 1;
    siren = !prev.beacon.silenced;
    triage = {
      category: 'THERMAL_HOTSPOT',
      label: 'Localized Thermal Anomaly',
      extinguisher: 'Inspect & De-energize',
      action: 'Inspect motors, breakers, or bearings for overheating before ignition.',
    };
    brief = `Elevated temperature (${tempC.toFixed(1)} C) detected in ${zone}. ${triage.action}`;
  } else if (demoHazard === 'smolder_test') {
    pm25 = 95.0;
    mq2Ratio = 1.42;
    tempC = 32.5;
    pm25Rate = 16.4;
    mq2Rate = 0.18;
    tempRate = 1.4;
    earlySmolder = true;
    state = 'VERIFY';
    hazardLevel = 'WARNING';
    hazardType = 'SMOLDER';
    confidence = 0.51;
    triage = {
      category: 'INCIPIENT_SMOLDER',
      label: 'Early Pre-Ignition Smolder',
      extinguisher: 'Thermal Inspection',
      action: 'Rapid particulate/gas rise detected before open flame. Check concealed wiring.',
    };
    brief = `Early smolder warning in ${zone} (+16.4 ug/m3/s). ${triage.action}`;
  }

  const nextTrail = [...trail, { x: Number(x.toFixed(2)), y: Number(y.toFixed(2)), yaw }].slice(-120);
  const scanAngles = [35, 53, 71, 89, 107, 125, 143];
  const sonarScan = scanAngles.map((a, idx) => ({
    angle: a,
    cm: Number((75 + 42 * Math.sin(Date.now() / 1100 + idx * 0.7)).toFixed(1)),
  }));

  return {
    ...prev,
    timestamp: Date.now() / 1000,
    state,
    hazard_level: hazardLevel,
    hazard_type: hazardType,
    confidence,
    active_modalities: activeModalities,
    pose: {
      x: Number(x.toFixed(2)),
      y: Number(y.toFixed(2)),
      yaw: Number(yaw.toFixed(1)),
      zone,
      aruco_resets: prev.pose?.aruco_resets ?? 0,
      last_aruco_id: prev.pose?.last_aruco_id ?? null,
      trail: nextTrail,
    },
    sonar_scan: sonarScan,
    hazards,
    sensors: {
      ...prev.sensors,
      pm25: Number(pm25.toFixed(1)),
      mq2_v: Number((0.85 * mq2Ratio).toFixed(2)),
      mq2_ratio: Number(mq2Ratio.toFixed(2)),
      mq135_v: Number((0.85 * mq135Ratio).toFixed(2)),
      mq135_ratio: Number(mq135Ratio.toFixed(2)),
      flame: Number(flame.toFixed(2)),
      flame_dirs: {
        N: Number(flame.toFixed(2)),
        E: demoHazard === 'fire' ? 0.72 : 0.02,
        S: 0.02,
        W: 0.02,
        dominant: 'N',
      },
      temp_c: Number(tempC.toFixed(1)),
      obj_temp_c: Number((tempC + (demoHazard === 'fire' || demoHazard === 'heat_test' ? 22.0 : 0.6)).toFixed(1)),
      ultrasonic_cm: Number((58 + Math.sin(Date.now() / 900) * 16).toFixed(1)),
    },
    rate_of_rise: {
      pm25_rate: pm25Rate,
      mq2_rate: mq2Rate,
      temp_rate: tempRate,
      early_smolder: earlySmolder,
    },
    motors: {
      ...prev.motors,
      left_pwm: leftPwm,
      right_pwm: rightPwm,
      speed_scale_pct: earlySmolder || state === 'VERIFY' ? 65 : 100,
      pan_deg: prev.motors?.auto_sweep !== false ? Math.round(90 + 55 * Math.sin(Date.now() / 1100)) : (prev.motors?.pan_deg ?? 90),
    },
    ai: {
      source: demoHazard === 'clear' ? 'edge-impulse-sim' : 'edge-impulse+fusion',
      label: demoHazard === 'fire' ? 'flame_detected' : demoHazard === 'smoke' ? 'smoke_early' : 'normal',
      vision_score: visionScore,
      sensors_mlp: {
        available: true,
        label: demoHazard === 'fire' ? 'fire_confirmed' : demoHazard === 'smoke' || demoHazard === 'smolder_test' ? 'smoke_early' : 'normal',
        confidence: demoHazard === 'clear' ? 0.99 : 0.96,
      },
      slm_advisory: demoHazard === 'fire'
        ? { source: 'edge-heuristic-slm', summary: `[${triage.category}] Deploy ${triage.extinguisher} in ${zone}.` }
        : { source: 'standby', summary: '' },
      inference_ms: 16.8,
      fusion_ms: 0.45,
      calibrated: prev.ai?.calibrated ?? true,
      evacuation: demoHazard === 'fire'
        ? { active: true, zone, route: `Evacuate away from ${zone}; keep primary access route open for responders.` }
        : { active: false, route: 'All corridors clear for normal traffic.' },
      triage,
      brief,
    },
    beacon: {
      ...prev.beacon,
      siren_active: siren,
    },
    events,
  };
}

export async function sendLanCommand(baseUrl, payload) {
  const res = await fetch(`${baseUrl.replace(/\/$/, '')}/api/command`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return res.json();
}

export async function sendSimHazard(baseUrl, hazard) {
  const res = await fetch(`${baseUrl.replace(/\/$/, '')}/api/simulate/hazard`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hazard }),
  });
  return res.json();
}

export async function sendFirebaseCommand(firebaseUrl, patchObj) {
  const clean = firebaseUrl.replace(/\/$/, '');
  const res = await fetch(`${clean}/agnirakshak/commands.json`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patchObj),
  });
  return res.json();
}
