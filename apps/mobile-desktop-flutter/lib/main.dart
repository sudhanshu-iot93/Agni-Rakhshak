import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'models/telemetry.dart';
import 'services/agni_client.dart';
import 'widgets/arena_map_painter.dart';
import 'widgets/mjpeg_viewer.dart';

void main() {
  runApp(const AgniRakshakApp());
}

class AgniRakshakApp extends StatelessWidget {
  const AgniRakshakApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Project AgniRakshak',
      debugShowCheckedModeBanner: false,
      theme: ThemeData.dark().copyWith(
        scaffoldBackgroundColor: const Color(0xFF0B101B),
        colorScheme: const ColorScheme.dark(
          primary: Color(0xFF38BDF8),
          secondary: Color(0xFF10B981),
          error: Color(0xFFEF4444),
          surface: Color(0xFF121928),
        ),
        cardTheme: CardThemeData(
          color: const Color(0xFF121928),
          elevation: 0,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
            side: BorderSide(color: Colors.blueGrey.withValues(alpha: 0.2)),
          ),
        ),
      ),
      home: const DashboardScreen(),
    );
  }
}

class DashboardScreen extends StatefulWidget {
  const DashboardScreen({super.key});

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  final AgniClient _client = AgniClient();

  String _profile = 'responder'; // 'responder' (simple) or 'engineer' (technical)
  String _sourceMode = 'auto'; // 'auto' | 'lan' | 'firebase' | 'demo'
  String _connStatus = 'demo';
  String _demoHazard = 'clear';

  late final TextEditingController _lanCtrl;
  late final TextEditingController _fbCtrl;
  late final TextEditingController _beaconCtrl;

  RoverTelemetry _telemetry = RoverTelemetry.initialDemo();
  final List<RoverTelemetry> _history = [];
  Timer? _demoTimer;
  Timer? _autoRetryTimer;
  double _panSlider = 90.0;

  bool get _isDesktop =>
      !kIsWeb &&
      (defaultTargetPlatform == TargetPlatform.windows ||
          defaultTargetPlatform == TargetPlatform.linux ||
          defaultTargetPlatform == TargetPlatform.macOS);

  String get _defaultLanUrl =>
      _isDesktop ? 'http://localhost:8085' : 'http://192.168.43.10:8085';

  bool get _isLiveLan =>
      (_sourceMode == 'lan' || _sourceMode == 'auto') && _connStatus == 'online';

  @override
  void initState() {
    super.initState();
    _lanCtrl = TextEditingController(text: _defaultLanUrl);
    _fbCtrl = TextEditingController(text: '');
    _beaconCtrl = TextEditingController(text: '');
    _loadPrefsAndStart();
  }

  Future<void> _loadPrefsAndStart() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) return;
    setState(() {
      _profile = prefs.getString('agni_v2_profile') ?? 'responder';
      _sourceMode = prefs.getString('agni_v2_source') ?? 'auto';
      _lanCtrl.text = prefs.getString('agni_v2_lan') ?? _defaultLanUrl;
      _fbCtrl.text = prefs.getString('agni_v2_fb') ?? '';
      _beaconCtrl.text = prefs.getString('agni_v2_beacon') ?? '';
    });
    _reconnect();
  }

  Future<void> _savePrefs() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('agni_v2_profile', _profile);
    await prefs.setString('agni_v2_source', _sourceMode);
    await prefs.setString('agni_v2_lan', _lanCtrl.text.trim());
    await prefs.setString('agni_v2_fb', _fbCtrl.text.trim());
    await prefs.setString('agni_v2_beacon', _beaconCtrl.text.trim());
  }

  void _pushTelemetry(RoverTelemetry next) {
    if (!mounted) return;
    setState(() {
      _telemetry = next;
      _history.add(next);
      if (_history.length > 45) _history.removeAt(0);
    });
  }

  void _startDemoFallback() {
    _demoTimer?.cancel();
    _demoTimer = Timer.periodic(const Duration(milliseconds: 500), (_) {
      if (_isLiveLan) return;
      _pushTelemetry(_telemetry.stepDemo(_demoHazard));
    });
  }

  void _reconnect() {
    _demoTimer?.cancel();
    _demoTimer = null;
    _autoRetryTimer?.cancel();
    _autoRetryTimer = null;
    _client.disconnect();

    if (_sourceMode == 'demo') {
      setState(() => _connStatus = 'demo');
      _startDemoFallback();
    } else if (_sourceMode == 'lan' || _sourceMode == 'auto') {
      if (_sourceMode == 'auto') {
        setState(() => _connStatus = 'demo');
        _startDemoFallback();
      }
      void attemptLan() {
        _client.connectLan(
          lanBaseUrl: _lanCtrl.text,
          onTelemetry: _pushTelemetry,
          onStatus: (s) {
            if (!mounted) return;
            setState(() {
              _connStatus = (s == 'offline' && _sourceMode == 'auto') ? 'demo' : s;
            });
          },
        );
      }

      attemptLan();
      _autoRetryTimer = Timer.periodic(const Duration(seconds: 4), (_) {
        if (!_isLiveLan) attemptLan();
      });
    } else if (_sourceMode == 'firebase') {
      _client.connectFirebase(
        firebaseUrl: _fbCtrl.text,
        onTelemetry: _pushTelemetry,
        onStatus: (s) {
          if (mounted) setState(() => _connStatus = s);
        },
      );
    }
  }

  Future<void> _dispatchCommand(String action, {Map<String, dynamic>? extra}) async {
    if (_sourceMode == 'demo' || (_sourceMode == 'auto' && !_isLiveLan)) {
      setState(() {
        if (action == 'patrol') {
          _telemetry = _telemetry.copyWith(state: 'PATROL', motorMode: 'PATROL');
        } else if (action == 'pause') {
          _telemetry = _telemetry.copyWith(state: 'IDLE', motorMode: 'IDLE');
        } else if (action == 'trigger_beacon') {
          _telemetry = _telemetry.copyWith(sirenActive: true, silenced: false);
        } else if (action == 'silence_beacon') {
          _telemetry = _telemetry.copyWith(sirenActive: false, silenced: true);
        } else if (action == 'acknowledge') {
          _demoHazard = 'clear';
          _telemetry = _telemetry.copyWith(
            state: 'PATROL',
            hazardLevel: 'NONE',
            hazardType: 'NONE',
            sirenActive: false,
            silenced: false,
            motorMode: 'PATROL',
          );
        } else if (action == 'reset_pose') {
          _telemetry = _telemetry.copyWith(x: 0.5, y: 0.5, trail: [], hazards: []);
        } else if (action == 'dry_pump') {
          _telemetry = _telemetry.copyWith(pumpActive: !_telemetry.pumpActive);
        }
      });
      return;
    }

    try {
      if (_isLiveLan || _sourceMode == 'lan') {
        await _client.sendLanCommand(_lanCtrl.text, {'action': action, ...?extra});
      } else if (_sourceMode == 'firebase') {
        final patch = <String, dynamic>{};
        if (action == 'trigger_beacon') patch['beacon_siren'] = true;
        if (action == 'silence_beacon') patch['silence_siren'] = true;
        if (action == 'patrol') patch['patrol'] = true;
        if (patch.isNotEmpty) {
          await _client.sendFirebaseCommand(_fbCtrl.text, patch);
        }
      }
    } catch (_) {}

    if (action == 'trigger_beacon' ||
        action == 'silence_beacon' ||
        action == 'acknowledge') {
      final endpoint = action == 'trigger_beacon'
          ? 'alert'
          : (action == 'silence_beacon' ? 'silence' : 'clear');
      await _client.pushBeaconDirect(
        beaconIp: _beaconCtrl.text,
        endpoint: endpoint,
        zone: _telemetry.zone,
        summary: 'Mobile/Desktop Command',
      );
    }
  }

  Future<void> _triggerSimHazard(String type) async {
    if (_isLiveLan) {
      try {
        await _client.sendSimHazard(_lanCtrl.text, type);
      } catch (_) {}
    } else {
      setState(() => _demoHazard = type);
    }
  }

  @override
  void dispose() {
    _demoTimer?.cancel();
    _autoRetryTimer?.cancel();
    _client.disconnect();
    _lanCtrl.dispose();
    _fbCtrl.dispose();
    _beaconCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final isDanger = _telemetry.hazardLevel == 'CRITICAL';
    final isWarn = _telemetry.hazardLevel == 'WARNING' || _telemetry.state == 'WARMUP';

    final statusColor = isDanger
        ? const Color(0xFFEF4444)
        : (isWarn ? const Color(0xFFF59E0B) : const Color(0xFF10B981));

    final headline = isDanger
        ? 'FIRE HAZARD DETECTED — ${_telemetry.zone}'
        : _telemetry.hazardLevel == 'WARNING'
            ? 'CHECKING ANOMALY — ${_telemetry.zone}'
            : _telemetry.state == 'WARMUP'
                ? 'SENSOR WARMUP — CALIBRATING'
                : _telemetry.state == 'IDLE'
                    ? 'ROVER PAUSED — STANDBY'
                    : 'ALL CLEAR — ${_telemetry.zone}';

    return Scaffold(
      appBar: AppBar(
        backgroundColor: const Color(0xFF121928),
        surfaceTintColor: Colors.transparent,
        titleSpacing: 16,
        title: Row(
          children: [
            Container(
              padding: const EdgeInsets.all(7),
              decoration: BoxDecoration(
                gradient: const LinearGradient(
                  colors: [Color(0xFFF97316), Color(0xFFEF4444)],
                ),
                borderRadius: BorderRadius.circular(10),
              ),
              child: const Icon(Icons.local_fire_department, size: 20, color: Colors.white),
            ),
            const SizedBox(width: 10),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    'Project AgniRakshak',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                    overflow: TextOverflow.ellipsis,
                  ),
                  Text(
                    'GITACVPS004 • Live Command',
                    style: TextStyle(fontSize: 11, color: Color(0xFF94A3B8)),
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
          ],
        ),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: SegmentedButton<String>(
              showSelectedIcon: false,
              style: ButtonStyle(
                visualDensity: VisualDensity.compact,
                textStyle: WidgetStateProperty.all(
                  const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                ),
              ),
              segments: const [
                ButtonSegment(value: 'responder', label: Text('Responder')),
                ButtonSegment(value: 'engineer', label: Text('Engineer')),
              ],
              selected: {_profile},
              onSelectionChanged: (sel) {
                setState(() => _profile = sel.first);
                _savePrefs();
              },
            ),
          ),
        ],
      ),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final isWide = constraints.maxWidth >= 860;
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              _buildHeroCard(statusColor, headline),
              const SizedBox(height: 14),
              if (_profile == 'responder')
                _buildResponderView(isWide, statusColor)
              else
                _buildEngineerView(isWide),
            ],
          );
        },
      ),
    );
  }

  Widget _buildHeroCard(Color statusColor, String headline) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(16),
        color: statusColor.withValues(alpha: 0.13),
        border: Border.all(color: statusColor.withValues(alpha: 0.45)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                _telemetry.hazardLevel == 'CRITICAL'
                    ? Icons.warning_amber_rounded
                    : Icons.verified_user_rounded,
                color: statusColor,
                size: 28,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      headline,
                      style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      _telemetry.brief,
                      style: const TextStyle(color: Color(0xFFCBD5E1), fontSize: 13),
                    ),
                    if (_telemetry.triageCategory != 'SAFE') ...[
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: [
                          Chip(
                            visualDensity: VisualDensity.compact,
                            backgroundColor: const Color(0x33EF4444),
                            label: Text(
                              _telemetry.triageLabel,
                              style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                            ),
                          ),
                          Chip(
                            visualDensity: VisualDensity.compact,
                            backgroundColor: const Color(0x2838BDF8),
                            label: Text(
                              'Recommended: ${_telemetry.triageExtinguisher}',
                              style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: const Color(0xFF0B101B),
                  borderRadius: BorderRadius.circular(99),
                ),
                child: Text(
                  _sourceMode == 'demo'
                      ? 'DEMO'
                      : (_connStatus == 'online' ? 'LIVE' : 'OFFLINE'),
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    color: _connStatus == 'online'
                        ? const Color(0xFF10B981)
                        : const Color(0xFFF59E0B),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _pipelineChip('1. Auto-Patrol', _telemetry.state == 'PATROL', false),
              _pipelineChip('2. Verify', _telemetry.state == 'VERIFY', false),
              _pipelineChip('3. Localized', _telemetry.state == 'CONFIRMED_ALERT', true),
              _pipelineChip('4. Beacon Alert', _telemetry.sirenActive, true),
            ],
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 10,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: const Color(0x2238BDF8),
                  borderRadius: BorderRadius.circular(99),
                  border: Border.all(color: const Color(0x5538BDF8)),
                ),
                child: const Text(
                  '100% Autonomous • Hands-Free',
                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: Color(0xFF7DD3FC)),
                ),
              ),
              if (_telemetry.sirenActive)
                FilledButton.icon(
                  style: FilledButton.styleFrom(
                    backgroundColor: const Color(0xFFF59E0B),
                    foregroundColor: Colors.black,
                  ),
                  onPressed: () => _dispatchCommand('silence_beacon'),
                  icon: const Icon(Icons.notifications_off),
                  label: const Text('Silence Siren'),
                ),
              if (_telemetry.hazardLevel != 'NONE')
                FilledButton.icon(
                  onPressed: () => _dispatchCommand('acknowledge'),
                  icon: const Icon(Icons.check_circle_outline),
                  label: const Text('Reset & Resume'),
                ),
              if (_profile == 'engineer')
                OutlinedButton.icon(
                  onPressed: () => _dispatchCommand(
                    _telemetry.motorMode == 'PATROL' && _telemetry.state != 'IDLE'
                        ? 'pause'
                        : 'patrol',
                  ),
                  icon: Icon(
                    _telemetry.motorMode == 'PATROL' && _telemetry.state != 'IDLE'
                        ? Icons.pause
                        : Icons.play_arrow,
                  ),
                  label: Text(
                    _telemetry.motorMode == 'PATROL' && _telemetry.state != 'IDLE'
                        ? 'Diagnostic Pause'
                        : 'Resume Auto-Patrol',
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _pipelineChip(String label, bool active, bool isAlert) {
    final bg = active
        ? (isAlert ? const Color(0x33EF4444) : const Color(0x2B38BDF8))
        : const Color(0xFF0E1524);
    final border = active
        ? (isAlert ? const Color(0xFFEF4444) : const Color(0xFF38BDF8))
        : Colors.blueGrey.withValues(alpha: 0.25);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: border),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 11,
          fontWeight: active ? FontWeight.w800 : FontWeight.w600,
          color: active ? Colors.white : const Color(0xFF94A3B8),
        ),
      ),
    );
  }

  Widget _buildResponderView(bool isWide, Color statusColor) {
    final mapCard = Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                const Expanded(
                  child: Text(
                    'Live Facility Map',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Text(
                  '(${_telemetry.x}m, ${_telemetry.y}m)',
                  style: const TextStyle(fontSize: 12, color: Color(0xFF94A3B8)),
                ),
              ],
            ),
            const SizedBox(height: 12),
            AspectRatio(
              aspectRatio: 4 / 3,
              child: CustomPaint(
                painter: ArenaMapPainter(
                  roverX: _telemetry.x,
                  roverY: _telemetry.y,
                  yawDeg: _telemetry.yaw,
                  trail: _telemetry.trail,
                  hazards: _telemetry.hazards,
                ),
              ),
            ),
          ],
        ),
      ),
    );

    final visionCard = Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Rover Visual & Safety Summary',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 12),
            AspectRatio(
              aspectRatio: 4 / 3,
              child: Container(
                decoration: BoxDecoration(
                  color: const Color(0xFF080D17),
                  borderRadius: BorderRadius.circular(12),
                ),
                clipBehavior: Clip.antiAlias,
                child: _isLiveLan
                    ? MjpegViewer(
                        streamUrl:
                            '${_lanCtrl.text.trim().replaceAll(RegExp(r'/$'), '')}/api/video_feed',
                        fallback: _cameraPlaceholder(statusColor),
                      )
                    : _cameraPlaceholder(statusColor),
              ),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: _smallInfoTile(
                    'Beacon Siren',
                    _telemetry.sirenActive ? 'SOUNDING' : 'STANDBY',
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _smallInfoTile(
                    '360° IR Watch',
                    _telemetry.flame >= 0.35
                        ? 'IR ${_telemetry.flameDir} (${(_telemetry.flame * 100).round()}%)'
                        : 'CLEAR (N/E/S/W)',
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );

    final sonarCard = Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                const Expanded(
                  child: Text(
                    'Live Mini-Sonar Radar',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Text(
                  'Pan ${_telemetry.panDeg}° • WP ${_telemetry.waypoint}/4',
                  style: const TextStyle(fontSize: 12, color: Color(0xFF94A3B8)),
                ),
              ],
            ),
            const SizedBox(height: 12),
            SizedBox(
              height: 175,
              width: double.infinity,
              child: CustomPaint(
                painter: SonarRadarPainter(
                  scan: _telemetry.sonarScan,
                  panDeg: _telemetry.panDeg,
                ),
              ),
            ),
          ],
        ),
      ),
    );

    final alertsCard = Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Recent Safety Notifications',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 10),
            if (_telemetry.events.isEmpty)
              const Text(
                'No fire or smoke alerts recorded during this session.',
                style: TextStyle(color: Color(0xFF94A3B8), fontSize: 13),
              )
            else
              ..._telemetry.events.map(
                (ev) => ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: _isLiveLan && ev.snapshotUrl.isNotEmpty
                      ? ClipRRect(
                          borderRadius: BorderRadius.circular(8),
                          child: Image.network(
                            '${_lanCtrl.text.trim().replaceAll(RegExp(r'/$'), '')}${ev.snapshotUrl}',
                            width: 54,
                            height: 44,
                            fit: BoxFit.cover,
                            errorBuilder: (_, _, _) => const CircleAvatar(
                              backgroundColor: Color(0x33EF4444),
                              child: Icon(Icons.local_fire_department, color: Color(0xFFEF4444)),
                            ),
                          ),
                        )
                      : const CircleAvatar(
                          backgroundColor: Color(0x33EF4444),
                          child: Icon(Icons.local_fire_department, color: Color(0xFFEF4444)),
                        ),
                  title: Text(
                    '${ev.hazardType} • ${ev.zone}',
                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                  ),
                  subtitle: Text(ev.summary, style: const TextStyle(fontSize: 12)),
                ),
              ),
          ],
        ),
      ),
    );

    return Column(
      children: [
        if (isWide)
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(flex: 6, child: mapCard),
              const SizedBox(width: 14),
              Expanded(flex: 5, child: visionCard),
            ],
          )
        else ...[
          mapCard,
          const SizedBox(height: 14),
          visionCard,
        ],
        const SizedBox(height: 14),
        if (isWide)
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(flex: 5, child: sonarCard),
              const SizedBox(width: 14),
              Expanded(flex: 6, child: alertsCard),
            ],
          )
        else ...[
          sonarCard,
          const SizedBox(height: 14),
          alertsCard,
        ],
      ],
    );
  }

  Widget _buildEngineerView(bool isWide) {
    final metrics = [
      ('Sharp PM2.5', '${_telemetry.pm25} µg/m³', 'A0'),
      ('MQ-2 Gas', '${_telemetry.mq2Ratio}×', '${_telemetry.mq2V}V'),
      ('MQ-135 Air', '${_telemetry.mq135Ratio}×', '${_telemetry.mq135V}V'),
      ('4-Way IR', '${(_telemetry.flame * 100).round()}% (${_telemetry.flameDir})', 'N/E/S/W'),
      ('AHT30 Temp', '${_telemetry.tempC}°C', '${_telemetry.humidity}% RH'),
      ('Turret US/Pan', '${_telemetry.ultrasonicCm} cm', '${_telemetry.panDeg}° (D9/D11)'),
      ('AI Fusion', '${(_telemetry.confidence * 100).round()}%', _telemetry.aiSource),
      ('Smolder Slope', '${_telemetry.pm25Rate}/s', _telemetry.earlySmolder ? 'RISING' : 'STEADY'),
      ('ArUco Resets', '${_telemetry.arucoResets}', _telemetry.objTempC > -50 ? '${_telemetry.objTempC}°C' : 'CV'),
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: metrics
              .map(
                (m) => SizedBox(
                  width: isWide ? 185 : 165,
                  child: Card(
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Expanded(
                                child: Text(
                                  m.$1,
                                  style: const TextStyle(fontSize: 11, color: Color(0xFF94A3B8)),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                              const SizedBox(width: 6),
                              Flexible(
                                child: Text(
                                  m.$3,
                                  style: const TextStyle(fontSize: 10, color: Color(0xFF64748B)),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 6),
                          Text(m.$2, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                        ],
                      ),
                    ),
                  ),
                ),
              )
              .toList(),
        ),
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Live Multi-Sensor Trend • Modalities ${_telemetry.activeModalities}/5',
                  style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 10),
                SizedBox(
                  height: 150,
                  width: double.infinity,
                  child: CustomPaint(painter: TrendChartPainter(history: _history)),
                ),
                const SizedBox(height: 8),
                const Text(
                  'Blue: PM2.5 | Amber: MQ-2 | Red: IR Flame | Green: AHT30 Temp',
                  style: TextStyle(fontSize: 11, color: Color(0xFF94A3B8)),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    const Expanded(
                      child: Text(
                        'Manual L298N Control & Safe Hazard Test',
                        style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    TextButton.icon(
                      onPressed: () => _dispatchCommand('reset_pose'),
                      icon: const Icon(Icons.restart_alt, size: 18),
                      label: const Text('Zero Origin'),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 18,
                  runSpacing: 14,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Column(
                      children: [
                        IconButton.filledTonal(
                          onPressed: () => _dispatchCommand(
                            'manual_move',
                            extra: {'left_pwm': 170, 'right_pwm': 170},
                          ),
                          icon: const Icon(Icons.arrow_upward),
                        ),
                        Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            IconButton.filledTonal(
                              onPressed: () => _dispatchCommand(
                                'manual_move',
                                extra: {'left_pwm': -165, 'right_pwm': 165},
                              ),
                              icon: const Icon(Icons.arrow_back),
                            ),
                            const SizedBox(width: 6),
                            IconButton.filled(
                              style: IconButton.styleFrom(backgroundColor: const Color(0xFFEF4444)),
                              onPressed: () => _dispatchCommand(
                                'manual_move',
                                extra: {'left_pwm': 0, 'right_pwm': 0},
                              ),
                              icon: const Icon(Icons.stop, color: Colors.white),
                            ),
                            const SizedBox(width: 6),
                            IconButton.filledTonal(
                              onPressed: () => _dispatchCommand(
                                'manual_move',
                                extra: {'left_pwm': 165, 'right_pwm': -165},
                              ),
                              icon: const Icon(Icons.arrow_forward),
                            ),
                          ],
                        ),
                        IconButton.filledTonal(
                          onPressed: () => _dispatchCommand(
                            'manual_move',
                            extra: {'left_pwm': -160, 'right_pwm': -160},
                          ),
                          icon: const Icon(Icons.arrow_downward),
                        ),
                      ],
                    ),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Pose: (${_telemetry.x}m, ${_telemetry.y}m, ${_telemetry.yaw}°) • WP ${_telemetry.waypoint}/4',
                          style: const TextStyle(fontSize: 12, color: Color(0xFF94A3B8)),
                        ),
                        Text(
                          'PWM L=${_telemetry.leftPwm} R=${_telemetry.rightPwm} • Pan ${_telemetry.panDeg}° • IMU: ${_telemetry.imuOk ? 'MPU6050' : 'EST'} • Bat: ${_telemetry.batteryV > 0 ? '${_telemetry.batteryV.toStringAsFixed(1)}V' : '3S'}',
                          style: const TextStyle(fontSize: 12, color: Color(0xFF94A3B8)),
                        ),
                        Text(
                          'IR N:${(_telemetry.flameN * 100).round()}% E:${(_telemetry.flameE * 100).round()}% S:${(_telemetry.flameS * 100).round()}% W:${(_telemetry.flameW * 100).round()}%',
                          style: const TextStyle(fontSize: 11, color: Color(0xFF94A3B8)),
                        ),
                        Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text('Pan ${_panSlider.round()}°', style: const TextStyle(fontSize: 12)),
                            SizedBox(
                              width: 150,
                              child: Slider(
                                value: _panSlider,
                                min: 0,
                                max: 180,
                                onChanged: (v) {
                                  setState(() => _panSlider = v);
                                  _dispatchCommand(
                                    'set_pan',
                                    extra: {'pan_deg': v.round(), 'auto_sweep': false},
                                  );
                                },
                              ),
                            ),
                            TextButton(
                              onPressed: () => _dispatchCommand(
                                'set_pan',
                                extra: {'pan_deg': 90, 'auto_sweep': true},
                              ),
                              child: const Text('Auto'),
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            ElevatedButton(
                              onPressed: () => _triggerSimHazard('fire'),
                              child: const Text('Test Fire'),
                            ),
                            ElevatedButton(
                              onPressed: () => _triggerSimHazard('smoke'),
                              child: const Text('Test Smoke'),
                            ),
                            ElevatedButton(
                              onPressed: () => _triggerSimHazard('smolder_test'),
                              child: const Text('Test Smolder'),
                            ),
                            ElevatedButton(
                              onPressed: () => _triggerSimHazard('ir_test'),
                              child: const Text('Test IR'),
                            ),
                            ElevatedButton(
                              onPressed: () => _triggerSimHazard('heat_test'),
                              child: const Text('Test Heat'),
                            ),
                            ElevatedButton(
                              onPressed: () => _triggerSimHazard('clear'),
                              child: const Text('Clear'),
                            ),
                            OutlinedButton(
                              onPressed: () => _dispatchCommand('dry_pump'),
                              child: Text('Dry Pump: ${_telemetry.pumpActive ? 'ON' : 'OFF'}'),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Connection & Dual-Sync Settings (LAN + Firebase + Beacon)',
                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _sourceMode,
                  isExpanded: true,
                  decoration: const InputDecoration(
                    labelText: 'Telemetry Source',
                    border: OutlineInputBorder(),
                  ),
                  items: const [
                    DropdownMenuItem(
                      value: 'auto',
                      child: Text('Auto-Detect (LAN → Demo Fallback)', overflow: TextOverflow.ellipsis),
                    ),
                    DropdownMenuItem(
                      value: 'lan',
                      child: Text('UNO Q Local LAN (FastAPI/WS)', overflow: TextOverflow.ellipsis),
                    ),
                    DropdownMenuItem(
                      value: 'firebase',
                      child: Text('Firebase Realtime Database', overflow: TextOverflow.ellipsis),
                    ),
                    DropdownMenuItem(
                      value: 'demo',
                      child: Text('Built-In Demo Simulator', overflow: TextOverflow.ellipsis),
                    ),
                  ],
                  onChanged: (val) {
                    if (val != null) {
                      setState(() => _sourceMode = val);
                      _savePrefs();
                      _reconnect();
                    }
                  },
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _lanCtrl,
                  decoration: const InputDecoration(
                    labelText: 'UNO Q LAN URL (e.g. http://192.168.43.10:8085)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _fbCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Firebase RTDB URL (e.g. https://your-db.firebaseio.com)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _beaconCtrl,
                  decoration: const InputDecoration(
                    labelText: 'UNO R4 Beacon IP (Optional, e.g. 192.168.43.55)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                FilledButton(
                  onPressed: () {
                    _savePrefs();
                    _reconnect();
                    if (_sourceMode == 'lan') {
                      _dispatchCommand(
                        'update_settings',
                        extra: {
                          'firebase_db_url': _fbCtrl.text.trim(),
                          'beacon_host': _beaconCtrl.text.trim(),
                        },
                      );
                    }
                  },
                  child: const Text('Save & Connect'),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    const Expanded(
                      child: Text(
                        'System Audit Logs (Judging 6.4)',
                        style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    OutlinedButton.icon(
                      onPressed: () {
                        final csvLines = [
                          'id,timestamp,hazard_type,zone,x,y,pm25,mq2_ratio,flame,temp_c,confidence',
                          ..._telemetry.events.map(
                            (e) =>
                                '${e.id},${e.timestamp},"${e.hazardType}","${e.zone}",${e.x},${e.y},${e.pm25},${e.mq2Ratio},${e.flame},${e.tempC},${e.confidence}',
                          ),
                        ].join('\n');
                        Clipboard.setData(ClipboardData(text: csvLines));
                        ScaffoldMessenger.of(context).showSnackBar(
                          const SnackBar(
                            content: Text('Audit CSV copied to clipboard'),
                            duration: Duration(seconds: 2),
                          ),
                        );
                      },
                      icon: const Icon(Icons.copy_all, size: 16),
                      label: const Text('Copy CSV'),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                if (_telemetry.events.isEmpty)
                  const Text(
                    'No incidents logged yet.',
                    style: TextStyle(fontSize: 12, color: Color(0xFF94A3B8)),
                  )
                else
                  ..._telemetry.events.map(
                    (ev) => Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: const Color(0xFF0E1524),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${ev.hazardType} • ${ev.zone} (${ev.x}m, ${ev.y}m)',
                              style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 3),
                            Text(
                              'PM2.5: ${ev.pm25} | MQ2: ${ev.mq2Ratio}x | Flame: ${(ev.flame * 100).round()}% | Temp: ${ev.tempC}C | Conf: ${(ev.confidence * 100).round()}%',
                              style: const TextStyle(fontSize: 11, color: Color(0xFF94A3B8)),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _cameraPlaceholder(Color statusColor) {
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.videocam_rounded, size: 42, color: statusColor),
          const SizedBox(height: 8),
          Text(
            _telemetry.hazardLevel == 'CRITICAL'
                ? 'Visual Flame Signature Confirmed'
                : 'UNO Q Webcam Standby Preview',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Text(
            'Confidence: ${(_telemetry.confidence * 100).round()}%',
            style: const TextStyle(fontSize: 12, color: Color(0xFF94A3B8)),
          ),
        ],
      ),
    );
  }

  Widget _smallInfoTile(String label, String value) {
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: const Color(0xFF182235),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: const TextStyle(fontSize: 11, color: Color(0xFF94A3B8))),
          const SizedBox(height: 4),
          Text(value, style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w800)),
        ],
      ),
    );
  }
}
