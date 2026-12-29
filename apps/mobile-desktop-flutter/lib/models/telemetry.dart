import 'dart:math' as math;

class TrailPoint {
  final double x;
  final double y;
  final double yaw;

  const TrailPoint({required this.x, required this.y, required this.yaw});

  factory TrailPoint.fromJson(Map<String, dynamic> json) {
    return TrailPoint(
      x: (json['x'] as num?)?.toDouble() ?? 0.5,
      y: (json['y'] as num?)?.toDouble() ?? 0.5,
      yaw: (json['yaw'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class HazardPin {
  final int id;
  final double x;
  final double y;
  final String zone;
  final String hazardType;
  final double confidence;
  final String summary;

  const HazardPin({
    required this.id,
    required this.x,
    required this.y,
    required this.zone,
    required this.hazardType,
    required this.confidence,
    required this.summary,
  });

  factory HazardPin.fromJson(Map<String, dynamic> json) {
    return HazardPin(
      id: (json['id'] as num?)?.toInt() ?? 1,
      x: (json['x'] as num?)?.toDouble() ?? 0.0,
      y: (json['y'] as num?)?.toDouble() ?? 0.0,
      zone: json['zone']?.toString() ?? 'Unknown Zone',
      hazardType: json['hazard_type']?.toString() ?? 'HAZARD',
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      summary: json['summary']?.toString() ?? '',
    );
  }
}

class SonarBin {
  final int angle;
  final double cm;

  const SonarBin({required this.angle, required this.cm});

  factory SonarBin.fromJson(Map<String, dynamic> json) {
    return SonarBin(
      angle: (json['angle'] as num?)?.toInt() ?? 90,
      cm: (json['cm'] as num?)?.toDouble() ?? 120.0,
    );
  }
}

class GridCell {
  final int col;
  final int row;
  final double val;

  const GridCell({required this.col, required this.row, required this.val});

  factory GridCell.fromList(List<dynamic> raw) {
    return GridCell(
      col: raw.isNotEmpty ? (raw[0] as num?)?.toInt() ?? 0 : 0,
      row: raw.length > 1 ? (raw[1] as num?)?.toInt() ?? 0 : 0,
      val: raw.length > 2 ? (raw[2] as num?)?.toDouble() ?? 0.0 : 0.0,
    );
  }
}

class AlertEvent {
  final int id;
  final double timestamp;
  final String hazardType;
  final String triageCategory;
  final String zone;
  final double x;
  final double y;
  final double confidence;
  final double pm25;
  final double mq2Ratio;
  final double flame;
  final double tempC;
  final String snapshotUrl;
  final String summary;

  const AlertEvent({
    required this.id,
    required this.timestamp,
    required this.hazardType,
    required this.triageCategory,
    required this.zone,
    required this.x,
    required this.y,
    required this.confidence,
    required this.pm25,
    required this.mq2Ratio,
    required this.flame,
    required this.tempC,
    required this.snapshotUrl,
    required this.summary,
  });

  factory AlertEvent.fromJson(Map<String, dynamic> json) {
    return AlertEvent(
      id: (json['id'] as num?)?.toInt() ?? 0,
      timestamp: (json['timestamp'] as num?)?.toDouble() ?? 0,
      hazardType: json['hazard_type']?.toString() ?? 'ALERT',
      triageCategory: json['triage_category']?.toString() ?? '',
      zone: json['zone']?.toString() ?? '',
      x: (json['x'] as num?)?.toDouble() ?? 0,
      y: (json['y'] as num?)?.toDouble() ?? 0,
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0,
      pm25: (json['pm25'] as num?)?.toDouble() ?? 0,
      mq2Ratio: (json['mq2_ratio'] as num?)?.toDouble() ?? 1,
      flame: (json['flame'] as num?)?.toDouble() ?? 0,
      tempC: (json['temp_c'] as num?)?.toDouble() ?? 26,
      snapshotUrl: json['snapshot_url']?.toString() ?? '',
      summary: json['summary']?.toString() ?? '',
    );
  }
}

class RoverTelemetry {
  final double timestamp;
  final String state;
  final String hazardLevel;
  final String hazardType;
  final double confidence;
  final int activeModalities;
  final double x;
  final double y;
  final double yaw;
  final String zone;
  final List<TrailPoint> trail;
  final List<SonarBin> sonarScan;
  final List<HazardPin> hazards;
  final int arucoResets;
  final double pm25;
  final double pm25Rate;
  final bool earlySmolder;
  final double mq2V;
  final double mq2Ratio;
  final int mq2Ppm;
  final double mq135V;
  final double mq135Ratio;
  final int mq135Ppm;
  final bool mqHeating;
  final double flame;
  final double flameN;
  final double flameE;
  final double flameS;
  final double flameW;
  final String flameDir;
  final double tempC;
  final double objTempC;
  final double humidity;
  final double ultrasonicCm;
  final double batteryV;
  final int leftPwm;
  final int rightPwm;
  final int panDeg;
  final bool autoSweep;
  final int waypoint;
  final String motorMode;
  final bool imuOk;
  final bool pumpActive;
  final bool pumpInterlocked;
  final bool suppressArmed;
  final bool suppressActive;
  final bool invertLeft;
  final bool invertRight;
  final int trimPwm;
  final int speedScalePct;
  final int waypointCount;
  final bool autoRthLowBat;
  final double arenaWidth;
  final double arenaHeight;
  final int gridCols;
  final int gridRows;
  final List<List<double>> waypoints;
  final List<GridCell> occCells;
  final List<GridCell> heatCells;
  final List<List<double>> rthPath;
  final bool plumeActive;
  final String plumeLabel;
  final int? rescanWpIdx;
  final int rescanDueS;
  final String aiSource;
  final String aiLabel;
  final double visionScore;
  final double inferenceMs;
  final double fusionMs;
  final bool calibrated;
  final bool cameraRotate180;
  final String sensorsMlpLabel;
  final double sensorsMlpConf;
  final bool sensorsMlpAvailable;
  final String slmAdvisory;
  final bool evacuationActive;
  final String evacuationRoute;
  final List<String> wireFaults;
  final bool oledOk;
  final bool aht30Ok;
  final bool mpu6050Ok;
  final bool ultrasonicOk;
  final String triageCategory;
  final String triageLabel;
  final String triageExtinguisher;
  final String brief;
  final bool sirenActive;
  final bool silenced;
  final List<AlertEvent> events;

  const RoverTelemetry({
    required this.timestamp,
    required this.state,
    required this.hazardLevel,
    required this.hazardType,
    required this.confidence,
    required this.activeModalities,
    required this.x,
    required this.y,
    required this.yaw,
    required this.zone,
    required this.trail,
    required this.sonarScan,
    required this.hazards,
    required this.arucoResets,
    required this.pm25,
    required this.pm25Rate,
    required this.earlySmolder,
    required this.mq2V,
    required this.mq2Ratio,
    this.mq2Ppm = 0,
    required this.mq135V,
    required this.mq135Ratio,
    this.mq135Ppm = 0,
    this.mqHeating = false,
    required this.flame,
    required this.flameN,
    required this.flameE,
    required this.flameS,
    required this.flameW,
    required this.flameDir,
    required this.tempC,
    required this.objTempC,
    required this.humidity,
    required this.ultrasonicCm,
    required this.batteryV,
    required this.leftPwm,
    required this.rightPwm,
    required this.panDeg,
    required this.autoSweep,
    required this.waypoint,
    required this.motorMode,
    required this.imuOk,
    required this.pumpActive,
    this.pumpInterlocked = false,
    this.suppressArmed = false,
    this.suppressActive = false,
    this.invertLeft = false,
    this.invertRight = false,
    this.trimPwm = 0,
    this.speedScalePct = 100,
    this.waypointCount = 4,
    this.autoRthLowBat = false,
    this.arenaWidth = 4.0,
    this.arenaHeight = 3.0,
    this.gridCols = 16,
    this.gridRows = 12,
    this.waypoints = const [
      [1.0, 0.75],
      [3.0, 0.75],
      [3.0, 2.25],
      [1.0, 2.25],
    ],
    this.occCells = const [],
    this.heatCells = const [],
    this.rthPath = const [],
    this.plumeActive = false,
    this.plumeLabel = 'Stable Ambient',
    this.rescanWpIdx,
    this.rescanDueS = 0,
    required this.aiSource,
    required this.aiLabel,
    required this.visionScore,
    this.inferenceMs = 0.0,
    this.fusionMs = 0.0,
    this.calibrated = false,
    this.cameraRotate180 = false,
    this.sensorsMlpLabel = 'normal',
    this.sensorsMlpConf = 0.0,
    this.sensorsMlpAvailable = false,
    this.slmAdvisory = '',
    this.evacuationActive = false,
    this.evacuationRoute = '',
    this.wireFaults = const [],
    this.oledOk = false,
    this.aht30Ok = false,
    this.mpu6050Ok = false,
    this.ultrasonicOk = false,
    required this.triageCategory,
    required this.triageLabel,
    required this.triageExtinguisher,
    required this.brief,
    required this.sirenActive,
    required this.silenced,
    required this.events,
  });

  factory RoverTelemetry.initialDemo() {
    return const RoverTelemetry(
      timestamp: 0,
      state: 'PATROL',
      hazardLevel: 'NONE',
      hazardType: 'NONE',
      confidence: 0.08,
      activeModalities: 0,
      x: 0.85,
      y: 0.75,
      yaw: 26.0,
      zone: 'Zone A - Entrance Corridor',
      trail: [
        TrailPoint(x: 0.5, y: 0.5, yaw: 20),
        TrailPoint(x: 0.85, y: 0.75, yaw: 26),
      ],
      sonarScan: [
        SonarBin(angle: 35, cm: 112),
        SonarBin(angle: 53, cm: 124),
        SonarBin(angle: 71, cm: 135),
        SonarBin(angle: 89, cm: 118),
        SonarBin(angle: 107, cm: 96),
        SonarBin(angle: 125, cm: 84),
        SonarBin(angle: 143, cm: 76),
      ],
      hazards: [],
      arucoResets: 0,
      pm25: 18.4,
      pm25Rate: 0.0,
      earlySmolder: false,
      mq2V: 0.86,
      mq2Ratio: 1.01,
      mq135V: 0.84,
      mq135Ratio: 0.99,
      flame: 0.03,
      flameN: 0.03,
      flameE: 0.02,
      flameS: 0.02,
      flameW: 0.02,
      flameDir: 'N',
      tempC: 27.3,
      objTempC: 27.8,
      humidity: 51.0,
      ultrasonicCm: 68.0,
      batteryV: 11.9,
      leftPwm: 155,
      rightPwm: 155,
      panDeg: 90,
      autoSweep: true,
      waypoint: 1,
      motorMode: 'PATROL',
      imuOk: true,
      pumpActive: false,
      aiSource: 'edge-impulse-sim',
      aiLabel: 'normal',
      visionScore: 0.04,
      triageCategory: 'SAFE',
      triageLabel: 'Nominal Environment',
      triageExtinguisher: 'Standby',
      brief: 'Patrolling Zone A - Entrance Corridor. Environment normal.',
      sirenActive: false,
      silenced: false,
      events: [],
    );
  }

  factory RoverTelemetry.fromJson(Map<String, dynamic> json) {
    final pose = (json['pose'] as Map<String, dynamic>?) ?? {};
    final sensors = (json['sensors'] as Map<String, dynamic>?) ?? {};
    final motors = (json['motors'] as Map<String, dynamic>?) ?? {};
    final ai = (json['ai'] as Map<String, dynamic>?) ?? {};
    final beacon = (json['beacon'] as Map<String, dynamic>?) ?? {};
    final arena = (json['arena'] as Map<String, dynamic>?) ?? {};
    final diag = (json['diagnostics'] as Map<String, dynamic>?) ?? {};
    final rescan = json['rescan_pending'] as Map<String, dynamic>?;
    final plume = (arena['plume_vector'] as Map<String, dynamic>?) ?? {};
    final mlp = (ai['sensors_mlp'] as Map<String, dynamic>?) ?? {};
    final slm = (ai['slm_advisory'] as Map<String, dynamic>?) ?? {};
    final evac = (ai['evacuation'] as Map<String, dynamic>?) ?? {};

    final trailRaw = (pose['trail'] as List?) ?? [];
    final scanRaw = (json['sonar_scan'] as List?) ?? [];
    final hazardsRaw = (json['hazards'] as List?) ?? [];
    final eventsRaw = (json['events'] as List?) ?? [];
    final wpRaw = (arena['waypoints'] as List?) ?? [];
    final occRaw = (arena['occ_cells'] as List?) ?? [];
    final heatRaw = (arena['heat_cells'] as List?) ?? [];
    final rthRaw = (arena['rth_path'] as List?) ?? [];
    final faultsRaw = (diag['faults'] as List?) ?? [];
    final flameDirs = (sensors['flame_dirs'] as Map<String, dynamic>?) ?? {};
    final ror = (json['rate_of_rise'] as Map<String, dynamic>?) ?? {};
    final triage = (ai['triage'] as Map<String, dynamic>?) ?? {};

    return RoverTelemetry(
      timestamp: (json['timestamp'] as num?)?.toDouble() ?? 0,
      state: json['state']?.toString() ?? 'IDLE',
      hazardLevel: json['hazard_level']?.toString() ?? 'NONE',
      hazardType: json['hazard_type']?.toString() ?? 'NONE',
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      activeModalities: (json['active_modalities'] as num?)?.toInt() ?? 0,
      x: (pose['x'] as num?)?.toDouble() ?? 0.5,
      y: (pose['y'] as num?)?.toDouble() ?? 0.5,
      yaw: (pose['yaw'] as num?)?.toDouble() ?? 0.0,
      zone: pose['zone']?.toString() ?? 'Zone A - Corridor',
      trail: trailRaw
          .whereType<Map<String, dynamic>>()
          .map(TrailPoint.fromJson)
          .toList(),
      sonarScan: scanRaw
          .whereType<Map<String, dynamic>>()
          .map(SonarBin.fromJson)
          .toList(),
      hazards: hazardsRaw
          .whereType<Map<String, dynamic>>()
          .map(HazardPin.fromJson)
          .toList(),
      arucoResets: (pose['aruco_resets'] as num?)?.toInt() ?? 0,
      pm25: (sensors['pm25'] as num?)?.toDouble() ?? 0.0,
      pm25Rate: (ror['pm25_rate'] as num?)?.toDouble() ?? 0.0,
      earlySmolder: (ror['early_smolder'] as bool?) ?? false,
      mq2V: (sensors['mq2_v'] as num?)?.toDouble() ?? 0.85,
      mq2Ratio: (sensors['mq2_ratio'] as num?)?.toDouble() ?? 1.0,
      mq2Ppm: (sensors['mq2_ppm'] as num?)?.toInt() ?? 0,
      mq135V: (sensors['mq135_v'] as num?)?.toDouble() ?? 0.85,
      mq135Ratio: (sensors['mq135_ratio'] as num?)?.toDouble() ?? 1.0,
      mq135Ppm: (sensors['mq135_ppm'] as num?)?.toInt() ?? 0,
      mqHeating: (sensors['mq_heating'] as bool?) ?? false,
      flame: (sensors['flame'] as num?)?.toDouble() ?? 0.0,
      flameN: (flameDirs['N'] as num?)?.toDouble() ?? (sensors['flame'] as num?)?.toDouble() ?? 0.0,
      flameE: (flameDirs['E'] as num?)?.toDouble() ?? 0.0,
      flameS: (flameDirs['S'] as num?)?.toDouble() ?? 0.0,
      flameW: (flameDirs['W'] as num?)?.toDouble() ?? 0.0,
      flameDir: flameDirs['dominant']?.toString() ?? 'N',
      tempC: (sensors['temp_c'] as num?)?.toDouble() ?? 26.0,
      objTempC: (sensors['obj_temp_c'] as num?)?.toDouble() ?? -99.0,
      humidity: (sensors['humidity'] as num?)?.toDouble() ?? 50.0,
      ultrasonicCm: (sensors['ultrasonic_cm'] as num?)?.toDouble() ?? 100.0,
      batteryV: (sensors['battery_v'] as num?)?.toDouble() ?? 11.9,
      leftPwm: (motors['left_pwm'] as num?)?.toInt() ?? 0,
      rightPwm: (motors['right_pwm'] as num?)?.toInt() ?? 0,
      panDeg: (motors['pan_deg'] as num?)?.toInt() ?? 90,
      autoSweep: (motors['auto_sweep'] as bool?) ?? true,
      waypoint: (motors['waypoint'] as num?)?.toInt() ?? 1,
      motorMode: motors['mode']?.toString() ?? 'IDLE',
      imuOk: (motors['imu_ok'] as bool?) ?? false,
      pumpActive: (motors['pump_active'] as bool?) ?? false,
      pumpInterlocked: (motors['pump_interlocked'] as bool?) ?? false,
      suppressArmed: (motors['suppress_armed'] as bool?) ?? false,
      suppressActive: (motors['suppress_active'] as bool?) ?? false,
      invertLeft: (motors['invert_left'] as bool?) ?? false,
      invertRight: (motors['invert_right'] as bool?) ?? false,
      trimPwm: (motors['trim_pwm'] as num?)?.toInt() ?? 0,
      speedScalePct: (motors['speed_scale_pct'] as num?)?.toInt() ?? 100,
      waypointCount: (motors['waypoint_count'] as num?)?.toInt() ?? 4,
      autoRthLowBat: (motors['auto_rth_low_bat'] as bool?) ?? false,
      arenaWidth: (arena['width_m'] as num?)?.toDouble() ?? 4.0,
      arenaHeight: (arena['height_m'] as num?)?.toDouble() ?? 3.0,
      gridCols: (arena['cols'] as num?)?.toInt() ?? 16,
      gridRows: (arena['rows'] as num?)?.toInt() ?? 12,
      waypoints: wpRaw
          .whereType<List>()
          .where((w) => w.length >= 2)
          .map((w) => [(w[0] as num).toDouble(), (w[1] as num).toDouble()])
          .toList(),
      occCells: occRaw.whereType<List>().map(GridCell.fromList).toList(),
      heatCells: heatRaw.whereType<List>().map(GridCell.fromList).toList(),
      rthPath: rthRaw
          .whereType<List>()
          .where((w) => w.length >= 2)
          .map((w) => [(w[0] as num).toDouble(), (w[1] as num).toDouble()])
          .toList(),
      plumeActive: (plume['active'] as bool?) ?? false,
      plumeLabel: plume['label']?.toString() ?? 'Stable Ambient',
      rescanWpIdx: (rescan?['wp_idx'] as num?)?.toInt(),
      rescanDueS: (rescan?['due_in_s'] as num?)?.toInt() ?? 0,
      aiSource: ai['source']?.toString() ?? 'fusion',
      aiLabel: ai['label']?.toString() ?? 'normal',
      visionScore: (ai['vision_score'] as num?)?.toDouble() ?? 0.0,
      inferenceMs: (ai['inference_ms'] as num?)?.toDouble() ?? 0.0,
      fusionMs: (ai['fusion_ms'] as num?)?.toDouble() ?? 0.0,
      calibrated: (ai['calibrated'] as bool?) ?? false,
      cameraRotate180: (ai['camera_rotate_180'] as bool?) ?? false,
      sensorsMlpLabel: mlp['label']?.toString() ?? 'normal',
      sensorsMlpConf: (mlp['confidence'] as num?)?.toDouble() ?? 0.0,
      sensorsMlpAvailable: (mlp['available'] as bool?) ?? false,
      slmAdvisory: slm['summary']?.toString() ?? '',
      evacuationActive: (evac['active'] as bool?) ?? false,
      evacuationRoute: evac['route']?.toString() ?? '',
      wireFaults: faultsRaw.map((e) => e.toString()).toList(),
      oledOk: (diag['oled_ok'] as bool?) ?? false,
      aht30Ok: (diag['aht30_ok'] as bool?) ?? false,
      mpu6050Ok: (diag['mpu6050_ok'] as bool?) ?? false,
      ultrasonicOk: (diag['ultrasonic_ok'] as bool?) ?? false,
      triageCategory: triage['category']?.toString() ?? 'SAFE',
      triageLabel: triage['label']?.toString() ?? 'Nominal Environment',
      triageExtinguisher: triage['extinguisher']?.toString() ?? 'Standby',
      brief: ai['brief']?.toString() ?? 'Monitoring environment.',
      sirenActive: (beacon['siren_active'] as bool?) ?? false,
      silenced: (beacon['silenced'] as bool?) ?? false,
      events: eventsRaw
          .whereType<Map<String, dynamic>>()
          .map(AlertEvent.fromJson)
          .toList(),
    );
  }

  RoverTelemetry copyWith({
    String? state,
    String? hazardLevel,
    String? hazardType,
    double? confidence,
    int? activeModalities,
    double? x,
    double? y,
    double? yaw,
    String? zone,
    List<TrailPoint>? trail,
    List<SonarBin>? sonarScan,
    List<HazardPin>? hazards,
    double? pm25,
    double? pm25Rate,
    bool? earlySmolder,
    double? mq2Ratio,
    double? mq135Ratio,
    double? flame,
    double? flameN,
    double? flameE,
    double? flameS,
    double? flameW,
    String? flameDir,
    double? tempC,
    double? objTempC,
    double? ultrasonicCm,
    int? leftPwm,
    int? rightPwm,
    int? panDeg,
    bool? autoSweep,
    int? waypoint,
    String? motorMode,
    bool? pumpActive,
    bool? suppressArmed,
    int? trimPwm,
    int? speedScalePct,
    bool? calibrated,
    String? sensorsMlpLabel,
    double? sensorsMlpConf,
    String? slmAdvisory,
    bool? evacuationActive,
    String? evacuationRoute,
    String? aiLabel,
    double? visionScore,
    String? triageCategory,
    String? triageLabel,
    String? triageExtinguisher,
    String? brief,
    bool? sirenActive,
    bool? silenced,
    List<AlertEvent>? events,
  }) {
    return RoverTelemetry(
      timestamp: DateTime.now().millisecondsSinceEpoch / 1000.0,
      state: state ?? this.state,
      hazardLevel: hazardLevel ?? this.hazardLevel,
      hazardType: hazardType ?? this.hazardType,
      confidence: confidence ?? this.confidence,
      activeModalities: activeModalities ?? this.activeModalities,
      x: x ?? this.x,
      y: y ?? this.y,
      yaw: yaw ?? this.yaw,
      zone: zone ?? this.zone,
      trail: trail ?? this.trail,
      sonarScan: sonarScan ?? this.sonarScan,
      hazards: hazards ?? this.hazards,
      arucoResets: arucoResets,
      pm25: pm25 ?? this.pm25,
      pm25Rate: pm25Rate ?? this.pm25Rate,
      earlySmolder: earlySmolder ?? this.earlySmolder,
      mq2V: (mq2Ratio ?? this.mq2Ratio) * 0.85,
      mq2Ratio: mq2Ratio ?? this.mq2Ratio,
      mq2Ppm: mq2Ppm,
      mq135V: (mq135Ratio ?? this.mq135Ratio) * 0.85,
      mq135Ratio: mq135Ratio ?? this.mq135Ratio,
      mq135Ppm: mq135Ppm,
      mqHeating: mqHeating,
      flame: flame ?? this.flame,
      flameN: flameN ?? this.flameN,
      flameE: flameE ?? this.flameE,
      flameS: flameS ?? this.flameS,
      flameW: flameW ?? this.flameW,
      flameDir: flameDir ?? this.flameDir,
      tempC: tempC ?? this.tempC,
      objTempC: objTempC ?? this.objTempC,
      humidity: humidity,
      ultrasonicCm: ultrasonicCm ?? this.ultrasonicCm,
      batteryV: batteryV,
      leftPwm: leftPwm ?? this.leftPwm,
      rightPwm: rightPwm ?? this.rightPwm,
      panDeg: panDeg ?? this.panDeg,
      autoSweep: autoSweep ?? this.autoSweep,
      waypoint: waypoint ?? this.waypoint,
      motorMode: motorMode ?? this.motorMode,
      imuOk: imuOk,
      pumpActive: pumpActive ?? this.pumpActive,
      pumpInterlocked: pumpInterlocked,
      suppressArmed: suppressArmed ?? this.suppressArmed,
      suppressActive: suppressActive,
      invertLeft: invertLeft,
      invertRight: invertRight,
      trimPwm: trimPwm ?? this.trimPwm,
      speedScalePct: speedScalePct ?? this.speedScalePct,
      waypointCount: waypointCount,
      autoRthLowBat: autoRthLowBat,
      arenaWidth: arenaWidth,
      arenaHeight: arenaHeight,
      gridCols: gridCols,
      gridRows: gridRows,
      waypoints: waypoints,
      occCells: occCells,
      heatCells: heatCells,
      rthPath: rthPath,
      plumeActive: plumeActive,
      plumeLabel: plumeLabel,
      rescanWpIdx: rescanWpIdx,
      rescanDueS: rescanDueS,
      aiSource: aiSource,
      aiLabel: aiLabel ?? this.aiLabel,
      visionScore: visionScore ?? this.visionScore,
      inferenceMs: inferenceMs,
      fusionMs: fusionMs,
      calibrated: calibrated ?? this.calibrated,
      cameraRotate180: cameraRotate180,
      sensorsMlpLabel: sensorsMlpLabel ?? this.sensorsMlpLabel,
      sensorsMlpConf: sensorsMlpConf ?? this.sensorsMlpConf,
      sensorsMlpAvailable: sensorsMlpAvailable,
      slmAdvisory: slmAdvisory ?? this.slmAdvisory,
      evacuationActive: evacuationActive ?? this.evacuationActive,
      evacuationRoute: evacuationRoute ?? this.evacuationRoute,
      wireFaults: wireFaults,
      oledOk: oledOk,
      aht30Ok: aht30Ok,
      mpu6050Ok: mpu6050Ok,
      ultrasonicOk: ultrasonicOk,
      triageCategory: triageCategory ?? this.triageCategory,
      triageLabel: triageLabel ?? this.triageLabel,
      triageExtinguisher: triageExtinguisher ?? this.triageExtinguisher,
      brief: brief ?? this.brief,
      sirenActive: sirenActive ?? this.sirenActive,
      silenced: silenced ?? this.silenced,
      events: events ?? this.events,
    );
  }

  RoverTelemetry stepDemo(String demoHazard) {
    const dt = 0.5;
    double nx = x;
    double ny = y;
    double nyaw = yaw;
    int lPwm = 0;
    int rPwm = 0;

    if (motorMode == 'PATROL' && state != 'CONFIRMED_ALERT' && state != 'VERIFY') {
      lPwm = 155;
      rPwm = 155;
      final rad = nyaw * math.pi / 180.0;
      final candX = nx + 0.32 * dt * math.cos(rad);
      final candY = ny + 0.32 * dt * math.sin(rad);
      if (candX < 0.35 || candX > 3.65) {
        nyaw = (180 - nyaw + 14) % 360;
        lPwm = 150;
        rPwm = -150;
      } else if (candY < 0.35 || candY > 2.65) {
        nyaw = (-nyaw + 11) % 360;
        lPwm = -150;
        rPwm = 150;
      } else {
        nx = candX;
        ny = candY;
      }
    }

    final nextZone = nx < 2.0
        ? (ny < 1.5 ? 'Zone A - Entrance Corridor' : 'Zone C - Storage Rack')
        : (ny < 1.5 ? 'Zone B - Electrical Bay' : 'Zone D - Chemical Shelf');

    final jitter = math.sin(DateTime.now().millisecondsSinceEpoch / 700.0) * 0.04;
    double nextPm25 = 18.5 + jitter.abs() * 45.0;
    double nextMq2 = 1.01 + jitter;
    double nextMq135 = 0.99 - jitter * 0.5;
    double nextFlame = 0.03;
    double nextTemp = 27.3 + jitter * 3.0;
    double nextVis = 0.05;
    String nextState = motorMode == 'IDLE' ? 'IDLE' : 'PATROL';
    String nextLevel = 'NONE';
    String nextType = 'NONE';
    double nextConf = 0.08;
    int nextMod = 0;
    String nextTriageCat = 'SAFE';
    String nextTriageLbl = 'Nominal Environment';
    String nextTriageExt = 'Standby';
    double nextPm25Rate = 0.2;
    bool nextSmolder = false;
    String nextBrief = 'Patrolling $nextZone. Environment normal.';
    List<HazardPin> nextHazards = List.of(hazards);
    List<AlertEvent> nextEvents = List.of(events);
    bool nextSiren = sirenActive;

    if (demoHazard == 'fire') {
      nextPm25 = 272.0;
      nextMq2 = 2.34;
      nextMq135 = 1.96;
      nextFlame = 0.89;
      nextTemp = 46.5;
      nextVis = 0.92;
      nextState = 'CONFIRMED_ALERT';
      nextLevel = 'CRITICAL';
      nextType = 'SMOKE + GAS + FLAME';
      nextConf = 0.94;
      nextMod = 4;
      nextSiren = !silenced;
      nextTriageCat = 'ACTIVE_OPEN_FLAME';
      nextTriageLbl = 'Active Flame Signature';
      nextTriageExt = 'Class ABC / CO2';
      nextBrief =
          'Active fire signature in $nextZone. Smoke (272 ug/m3) and IR flame confirmed.';

      final alreadyPinned = nextHazards.any(
        (h) => math.sqrt(math.pow(h.x - nx, 2) + math.pow(h.y - ny, 2)) < 0.45,
      );
      if (!alreadyPinned) {
        final px = double.parse(nx.toStringAsFixed(2));
        final py = double.parse(ny.toStringAsFixed(2));
        nextHazards.add(HazardPin(
          id: nextHazards.length + 1,
          x: px,
          y: py,
          zone: nextZone,
          hazardType: nextType,
          confidence: nextConf,
          summary: nextBrief,
        ));
        nextEvents.insert(
          0,
          AlertEvent(
            id: nextEvents.length + 1,
            timestamp: DateTime.now().millisecondsSinceEpoch / 1000.0,
            hazardType: nextType,
            triageCategory: nextTriageCat,
            zone: nextZone,
            x: px,
            y: py,
            confidence: nextConf,
            pm25: nextPm25,
            mq2Ratio: nextMq2,
            flame: nextFlame,
            tempC: nextTemp,
            snapshotUrl: '',
            summary: nextBrief,
          ),
        );
      }
    } else if (demoHazard == 'smoke') {
      nextPm25 = 225.0;
      nextMq2 = 2.05;
      nextMq135 = 1.82;
      nextFlame = 0.12;
      nextTemp = 33.8;
      nextVis = 0.31;
      nextState = 'VERIFY';
      nextLevel = 'WARNING';
      nextType = 'SMOKE + GAS';
      nextConf = 0.59;
      nextMod = 2;
      nextTriageCat = 'TOXIC_GAS_LEAK';
      nextTriageLbl = 'Smoke / Combustible Gas';
      nextTriageExt = 'Ventilate & Avoid Sparks';
      nextBrief = 'Elevated smoke & gas in $nextZone. Verifying readings.';
    } else if (demoHazard == 'ir_test') {
      nextFlame = 0.88;
      nextState = 'CONFIRMED_ALERT';
      nextLevel = 'CRITICAL';
      nextType = 'FLAME';
      nextConf = 0.78;
      nextMod = 1;
      nextSiren = !silenced;
      nextTriageCat = 'ACTIVE_OPEN_FLAME';
      nextTriageLbl = 'Active Flame Signature';
      nextTriageExt = 'Class ABC / CO2';
      nextBrief = 'Sustained IR flame test confirmed in $nextZone.';
    } else if (demoHazard == 'heat_test') {
      nextTemp = 46.2;
      nextState = 'CONFIRMED_ALERT';
      nextLevel = 'CRITICAL';
      nextType = 'THERMAL';
      nextConf = 0.78;
      nextMod = 1;
      nextSiren = !silenced;
      nextTriageCat = 'THERMAL_HOTSPOT';
      nextTriageLbl = 'Localized Thermal Anomaly';
      nextTriageExt = 'Inspect & De-energize';
      nextBrief = 'Elevated temperature (${nextTemp.toStringAsFixed(1)} C) detected in $nextZone.';
    } else if (demoHazard == 'smolder_test') {
      nextPm25 = 95.0;
      nextMq2 = 1.42;
      nextTemp = 32.5;
      nextPm25Rate = 16.4;
      nextSmolder = true;
      nextState = 'VERIFY';
      nextLevel = 'WARNING';
      nextType = 'SMOLDER';
      nextConf = 0.51;
      nextTriageCat = 'INCIPIENT_SMOLDER';
      nextTriageLbl = 'Early Pre-Ignition Smolder';
      nextTriageExt = 'Thermal Inspection';
      nextBrief = 'Early smolder warning in $nextZone (+16.4 ug/m3/s). Check concealed wiring.';
    }

    final nextTrail = List<TrailPoint>.of(trail)
      ..add(TrailPoint(x: nx, y: ny, yaw: nyaw));
    if (nextTrail.length > 120) {
      nextTrail.removeAt(0);
    }

    const scanAngles = [35, 53, 71, 89, 107, 125, 143];
    final nextScan = List.generate(7, (idx) {
      final cm = 75.0 + 42.0 * math.sin(DateTime.now().millisecondsSinceEpoch / 1100.0 + idx * 0.7);
      return SonarBin(angle: scanAngles[idx], cm: double.parse(cm.toStringAsFixed(1)));
    });

    return copyWith(
      state: nextState,
      hazardLevel: nextLevel,
      hazardType: nextType,
      confidence: nextConf,
      activeModalities: nextMod,
      x: double.parse(nx.toStringAsFixed(2)),
      y: double.parse(ny.toStringAsFixed(2)),
      yaw: double.parse(nyaw.toStringAsFixed(1)),
      zone: nextZone,
      trail: nextTrail,
      sonarScan: nextScan,
      hazards: nextHazards,
      pm25: double.parse(nextPm25.toStringAsFixed(1)),
      pm25Rate: nextPm25Rate,
      earlySmolder: nextSmolder,
      mq2Ratio: double.parse(nextMq2.toStringAsFixed(2)),
      mq135Ratio: double.parse(nextMq135.toStringAsFixed(2)),
      flame: double.parse(nextFlame.toStringAsFixed(2)),
      flameN: double.parse(nextFlame.toStringAsFixed(2)),
      flameE: demoHazard == 'fire' ? 0.72 : 0.02,
      flameS: 0.02,
      flameW: 0.02,
      flameDir: 'N',
      tempC: double.parse(nextTemp.toStringAsFixed(1)),
      objTempC: double.parse((nextTemp + (demoHazard == 'fire' || demoHazard == 'heat_test' ? 22.0 : 0.6)).toStringAsFixed(1)),
      ultrasonicCm: double.parse(
        (58.0 + math.sin(DateTime.now().millisecondsSinceEpoch / 900.0) * 16.0)
            .toStringAsFixed(1),
      ),
      leftPwm: lPwm,
      rightPwm: rPwm,
      panDeg: autoSweep
          ? (90 + (55 * math.sin(DateTime.now().millisecondsSinceEpoch / 1100.0)).round())
          : panDeg,
      aiLabel: demoHazard == 'fire'
          ? 'flame_detected'
          : (demoHazard == 'smoke' ? 'smoke_early' : 'normal'),
      visionScore: nextVis,
      triageCategory: nextTriageCat,
      triageLabel: nextTriageLbl,
      triageExtinguisher: nextTriageExt,
      sensorsMlpLabel: demoHazard == 'fire'
          ? 'fire_confirmed'
          : (demoHazard == 'smoke' || demoHazard == 'smolder_test' ? 'smoke_early' : 'normal'),
      sensorsMlpConf: demoHazard == 'clear' ? 0.99 : 0.96,
      slmAdvisory: demoHazard == 'fire'
          ? '[$nextTriageCat] Deploy $nextTriageExt in $nextZone.'
          : '',
      evacuationActive: demoHazard == 'fire',
      evacuationRoute: demoHazard == 'fire'
          ? 'Evacuate opposite corridor away from $nextZone.'
          : 'All corridors clear.',
      speedScalePct: (nextSmolder || nextState == 'VERIFY') ? 65 : 100,
      brief: nextBrief,
      sirenActive: nextSiren,
      events: nextEvents.take(15).toList(),
    );
  }
}
