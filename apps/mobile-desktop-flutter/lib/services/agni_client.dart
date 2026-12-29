import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';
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

  Future<bool> _probeHealth(String baseUrl) async {
    try {
      final res = await http
          .get(Uri.parse('$baseUrl/api/health'))
          .timeout(const Duration(milliseconds: 450));
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body) as Map<String, dynamic>;
        return data['status'] == 'ok' && data.containsKey('mcu_connected');
      }
    } catch (_) {}
    return false;
  }

  Future<String?> discoverUnoQ({String? hintUrl}) async {
    final candidates = <String>{};
    if (hintUrl != null && hintUrl.trim().isNotEmpty) {
      candidates.add(hintUrl.trim().replaceAll(RegExp(r'/$'), ''));
    }
    candidates.addAll([
      'http://127.0.0.1:8085',
      'http://192.168.43.10:8085',
      'http://10.151.120.178:8085',
    ]);

    for (final url in candidates) {
      if (await _probeHealth(url)) return url;
    }

    if (kIsWeb) return null;
    try {
      final ifaces = await NetworkInterface.list(type: InternetAddressType.IPv4);
      final hosts = <String>[];
      for (final nic in ifaces) {
        for (final addr in nic.addresses) {
          final parts = addr.address.split('.');
          if (parts.length == 4 && !addr.address.startsWith('127.')) {
            final prefix = '${parts[0]}.${parts[1]}.${parts[2]}';
            for (var i = 1; i <= 254; i++) {
              final cand = 'http://$prefix.$i:8085';
              if (!candidates.contains(cand)) hosts.add(cand);
            }
          }
        }
      }
      for (var i = 0; i < hosts.length; i += 32) {
        final chunk = hosts.sublist(i, i + 32 > hosts.length ? hosts.length : i + 32);
        String? found;
        await Future.wait(chunk.map((u) async {
          if (found == null && await _probeHealth(u)) found = u;
        }));
        if (found != null) return found;
      }
    } catch (_) {}
    return null;
  }

  Future<Map<String, dynamic>?> fetchPreflight(String lanBaseUrl) async {
    final clean = lanBaseUrl.trim().replaceAll(RegExp(r'/$'), '');
    try {
      final res = await http
          .get(Uri.parse('$clean/api/preflight'))
          .timeout(const Duration(seconds: 2));
      if (res.statusCode == 200) return jsonDecode(res.body) as Map<String, dynamic>;
    } catch (_) {}
    return null;
  }

  Future<Map<String, dynamic>?> fetchReplay(String lanBaseUrl) async {
    final clean = lanBaseUrl.trim().replaceAll(RegExp(r'/$'), '');
    try {
      final res = await http
          .get(Uri.parse('$clean/api/replay?limit=120'))
          .timeout(const Duration(seconds: 2));
      if (res.statusCode == 200) return jsonDecode(res.body) as Map<String, dynamic>;
    } catch (_) {}
    return null;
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
