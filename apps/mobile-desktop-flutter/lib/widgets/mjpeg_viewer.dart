import 'dart:async';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

/// Lightweight cross-platform (Android + Windows) MJPEG live stream viewer.
/// Scans JPEG SOI (0xFF 0xD8) and EOI (0xFF 0xD9) markers directly from `/api/video_feed`.
class MjpegViewer extends StatefulWidget {
  final String streamUrl;
  final Widget fallback;

  const MjpegViewer({
    super.key,
    required this.streamUrl,
    required this.fallback,
  });

  @override
  State<MjpegViewer> createState() => _MjpegViewerState();
}

class _MjpegViewerState extends State<MjpegViewer> {
  http.Client? _client;
  StreamSubscription<List<int>>? _sub;
  Uint8List? _currentFrame;
  bool _hasError = false;
  final List<int> _buffer = [];

  @override
  void initState() {
    super.initState();
    _startStream();
  }

  @override
  void didUpdateWidget(covariant MjpegViewer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.streamUrl != widget.streamUrl) {
      _stopStream();
      _startStream();
    }
  }

  void _stopStream() {
    _sub?.cancel();
    _sub = null;
    _client?.close();
    _client = null;
    _buffer.clear();
  }

  Future<void> _startStream() async {
    _hasError = false;
    final client = http.Client();
    _client = client;

    try {
      final request = http.Request('GET', Uri.parse(widget.streamUrl));
      final response = await client.send(request).timeout(const Duration(seconds: 4));
      if (response.statusCode != 200) {
        if (mounted) setState(() => _hasError = true);
        return;
      }

      _sub = response.stream.listen(
        (chunk) {
          _buffer.addAll(chunk);
          // Prevent unbounded buffer if malformed stream arrives
          if (_buffer.length > 512 * 1024) {
            _buffer.removeRange(0, _buffer.length - 128 * 1024);
          }

          while (true) {
            int start = -1;
            for (int i = 0; i < _buffer.length - 1; i++) {
              if (_buffer[i] == 0xFF && _buffer[i + 1] == 0xD8) {
                start = i;
                break;
              }
            }
            if (start < 0) {
              _buffer.clear();
              break;
            }
            if (start > 0) {
              _buffer.removeRange(0, start);
            }

            int end = -1;
            for (int i = 2; i < _buffer.length - 1; i++) {
              if (_buffer[i] == 0xFF && _buffer[i + 1] == 0xD9) {
                end = i + 2;
                break;
              }
            }
            if (end < 0) break;

            final frame = Uint8List.fromList(_buffer.sublist(0, end));
            _buffer.removeRange(0, end);
            if (mounted) {
              setState(() {
                _currentFrame = frame;
                _hasError = false;
              });
            }
          }
        },
        onError: (_) {
          if (mounted) setState(() => _hasError = true);
        },
        onDone: () {
          if (mounted) setState(() => _hasError = true);
        },
        cancelOnError: true,
      );
    } catch (_) {
      if (mounted) setState(() => _hasError = true);
    }
  }

  @override
  void dispose() {
    _stopStream();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_hasError || _currentFrame == null) {
      return widget.fallback;
    }
    return Image.memory(
      _currentFrame!,
      fit: BoxFit.cover,
      gaplessPlayback: true,
    );
  }
}
