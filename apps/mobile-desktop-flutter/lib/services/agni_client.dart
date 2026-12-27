import 'dart:async';
import 'dart:convert';
import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

import '../models/telemetry.dart';

class AgniClient {
  WebSocketChannel? _channel;
  StreamSubscription? _wsSub;
  Timer? _pollTimer;

  void disconnect() {
    _pollTimer?.cancel();
    _pollTimer = null;
    _wsSub?.cancel();
    _wsSub = null;
    _channel?.sink.close();
    _channel = null;
  }

  Future<void> connectLan({
    required String lanBaseUrl,
    required void Function(RoverTelemetry) onTelemetry,
    required void Function(String status) onStatus,
  }) async {
    disconnect();
    final clean = lanBaseUrl.trim().replaceAll(RegExp(r'/$'), '');
    final wsUrl = '${clean.replaceFirst(RegExp(r'^http'), 'ws')}/ws';

    try {
      final channel = WebSocketChannel.connect(Uri.parse(wsUrl));
      _channel = channel;
      await channel.ready.timeout(const Duration(seconds: 2));
      if (_channel != channel) return;
      onStatus('online');
      _wsSub = channel.stream.listen(
        (msg) {
          try {
            final map = jsonDecode(msg.toString()) as Map<String, dynamic>;
            onTelemetry(RoverTelemetry.fromJson(map));
            onStatus('online');
          } catch (_) {}
        },
        onError: (_) => onStatus('offline'),
        onDone: () => onStatus('offline'),
      );
    } catch (_) {
      onStatus('offline');
    }
  }

  void connectFirebase({
    required String firebaseUrl,
    required void Function(RoverTelemetry) onTelemetry,
    required void Function(String status) onStatus,
  }) {
    disconnect();
    final clean = firebaseUrl.trim().replaceAll(RegExp(r'/$'), '');
    if (clean.isEmpty) {
      onStatus('offline');
      return;
    }

    _pollTimer = Timer.periodic(const Duration(milliseconds: 1200), (_) async {
      try {
        final res = await http
            .get(Uri.parse('$clean/agnirakshak/live.json'))
            .timeout(const Duration(seconds: 2));
        if (res.statusCode == 200 && res.body != 'null') {
          final map = jsonDecode(res.body) as Map<String, dynamic>;
          onTelemetry(RoverTelemetry.fromJson(map));
          onStatus('online');
        } else {
          onStatus('offline');
        }
      } catch (_) {
        onStatus('offline');
      }
    });
  }

  Future<void> sendLanCommand(
    String lanBaseUrl,
    Map<String, dynamic> payload,
  ) async {
    final clean = lanBaseUrl.trim().replaceAll(RegExp(r'/$'), '');
    await http
        .post(
          Uri.parse('$clean/api/command'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(payload),
        )
        .timeout(const Duration(seconds: 2));
  }

  Future<void> sendSimHazard(String lanBaseUrl, String hazard) async {
    final clean = lanBaseUrl.trim().replaceAll(RegExp(r'/$'), '');
    await http
        .post(
          Uri.parse('$clean/api/simulate/hazard'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'hazard': hazard}),
        )
        .timeout(const Duration(seconds: 2));
  }

  Future<void> sendFirebaseCommand(
    String firebaseUrl,
    Map<String, dynamic> patch,
  ) async {
    final clean = firebaseUrl.trim().replaceAll(RegExp(r'/$'), '');
    if (clean.isEmpty) return;
    await http
        .patch(
          Uri.parse('$clean/agnirakshak/commands.json'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(patch),
        )
        .timeout(const Duration(seconds: 2));
  }

  Future<void> pushBeaconDirect({
    required String beaconIp,
    required String endpoint,
    required String zone,
    required String summary,
  }) async {
    final host = beaconIp.trim();
    if (host.isEmpty) return;
    try {
      await http
          .post(
            Uri.parse('http://$host/$endpoint'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'zone': zone, 'summary': summary}),
          )
          .timeout(const Duration(milliseconds: 1400));
    } catch (_) {}
  }
}
