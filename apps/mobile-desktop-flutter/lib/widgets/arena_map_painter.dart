import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../models/telemetry.dart';

class ArenaMapPainter extends CustomPainter {
  final double roverX;
  final double roverY;
  final double yawDeg;
  final List<TrailPoint> trail;
  final List<HazardPin> hazards;
  final double arenaW;
  final double arenaH;
  final int gridCols;
  final int gridRows;
  final List<GridCell> occCells;
  final List<GridCell> heatCells;
  final List<List<double>> rthPath;
  final List<List<double>> waypoints;

  const ArenaMapPainter({
    required this.roverX,
    required this.roverY,
    required this.yawDeg,
    required this.trail,
    required this.hazards,
    this.arenaW = 4.0,
    this.arenaH = 3.0,
    this.gridCols = 16,
    this.gridRows = 12,
    this.occCells = const [],
    this.heatCells = const [],
    this.rthPath = const [],
    this.waypoints = const [],
  });

  @override
  void paint(Canvas canvas, Size size) {
    final safeW = math.max(1.5, arenaW);
    final safeH = math.max(1.5, arenaH);
    final cols = math.max(4, gridCols);
    final rows = math.max(4, gridRows);
    final cellW = size.width / cols;
    final cellH = size.height / rows;

    final bgPaint = Paint()..color = const Color(0xFF080D17);
    canvas.drawRRect(
      RRect.fromRectAndRadius(Offset.zero & size, const Radius.circular(12)),
      bgPaint,
    );

    double toX(double x) => (x / safeW) * size.width;
    double toY(double y) => size.height - (y / safeH) * size.height;

    // Thermal / Gas Plume Heatmap Overlay
    for (final c in heatCells) {
      final rect = Rect.fromLTWH(
        c.col * cellW,
        size.height - (c.row + 1) * cellH,
        cellW + 0.5,
        cellH + 0.5,
      );
      final alpha = (0.14 + c.val * 0.42).clamp(0.1, 0.72);
      final color = c.val >= 0.55
          ? const Color(0xFFEF4444).withValues(alpha: alpha)
          : const Color(0xFFF59E0B).withValues(alpha: alpha);
      canvas.drawRect(rect, Paint()..color = color);
    }

    // 2D Ultrasonic Occupancy Grid Obstacles
    for (final o in occCells) {
      final rect = Rect.fromLTWH(
        o.col * cellW + 1,
        size.height - (o.row + 1) * cellH + 1,
        math.max(2.0, cellW - 2),
        math.max(2.0, cellH - 2),
      );
      canvas.drawRect(
        rect,
        Paint()..color = const Color(0xFF94A3B8).withValues(alpha: (0.25 + o.val * 0.4).clamp(0.2, 0.7)),
      );
    }

    final gridPaint = Paint()
      ..color = const Color(0x2294A3B8)
      ..strokeWidth = 1.0;

    for (var gx = 1; gx < safeW; gx++) {
      canvas.drawLine(
        Offset(toX(gx.toDouble()), 0),
        Offset(toX(gx.toDouble()), size.height),
        gridPaint,
      );
    }
    canvas.drawLine(Offset(size.width / 2, 0), Offset(size.width / 2, size.height), gridPaint);
    canvas.drawLine(Offset(0, size.height / 2), Offset(size.width, size.height / 2), gridPaint);
    for (var gy = 1; gy < safeH; gy++) {
      canvas.drawLine(
        Offset(0, toY(gy.toDouble())),
        Offset(size.width, toY(gy.toDouble())),
        gridPaint,
      );
    }

    // Zone labels
    void drawLabel(String text, Offset pos) {
      final tp = TextPainter(
        text: TextSpan(
          text: text,
          style: const TextStyle(
            color: Color(0xFF64748B),
            fontSize: 10,
            fontWeight: FontWeight.w600,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      tp.paint(canvas, pos);
    }

    drawLabel('Zone C: Storage', const Offset(8, 8));
    drawLabel('Zone D: Chemical', Offset(size.width / 2 + 8, 8));
    drawLabel('Zone A: Corridor', Offset(8, size.height - 20));
    drawLabel('Zone B: Electrical', Offset(size.width / 2 + 8, size.height - 20));

    // Planned A* Return-to-Home Path
    if (rthPath.length >= 2) {
      final rp = Path()..moveTo(toX(rthPath.first[0]), toY(rthPath.first[1]));
      for (var i = 1; i < rthPath.length; i++) {
        rp.lineTo(toX(rthPath[i][0]), toY(rthPath[i][1]));
      }
      canvas.drawPath(
        rp,
        Paint()
          ..color = const Color(0xFF22D3EE)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2.0,
      );
    }

    // Patrol Waypoints
    if (waypoints.length >= 2) {
      final wpPoly = Path()..moveTo(toX(waypoints.first[0]), toY(waypoints.first[1]));
      for (var i = 1; i < waypoints.length; i++) {
        wpPoly.lineTo(toX(waypoints[i][0]), toY(waypoints[i][1]));
      }
      wpPoly.close();
      canvas.drawPath(
        wpPoly,
        Paint()
          ..color = const Color(0x5510B981)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.4,
      );
    }
    for (var i = 0; i < waypoints.length; i++) {
      final pt = Offset(toX(waypoints[i][0]), toY(waypoints[i][1]));
      canvas.drawCircle(pt, 7, Paint()..color = const Color(0x3310B981));
      canvas.drawCircle(
        pt,
        7,
        Paint()
          ..color = const Color(0xFF10B981)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.3,
      );
    }

    // Rover Trail
    if (trail.length > 1) {
      final path = Path()..moveTo(toX(trail.first.x), toY(trail.first.y));
      for (var i = 1; i < trail.length; i++) {
        path.lineTo(toX(trail[i].x), toY(trail[i].y));
      }
      canvas.drawPath(
        path,
        Paint()
          ..color = const Color(0x9938BDF8)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2.4
          ..strokeCap = StrokeCap.round,
      );
    }

    // Hazard Pins
    for (final h in hazards) {
      final center = Offset(toX(h.x), toY(h.y));
      canvas.drawCircle(
        center,
        15,
        Paint()..color = const Color(0x38EF4444),
      );
      canvas.drawCircle(
        center,
        7,
        Paint()..color = const Color(0xFFEF4444),
      );
      canvas.drawCircle(
        center,
        7,
        Paint()
          ..color = Colors.white
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.6,
      );
    }

    // Rover Dot & Heading Arrow
    final roverCenter = Offset(toX(roverX), toY(roverY));
    final rad = -yawDeg * math.pi / 180.0;
    final tip = Offset(
      roverCenter.dx + 14 * math.cos(rad),
      roverCenter.dy + 14 * math.sin(rad),
    );

    canvas.drawCircle(
      roverCenter,
      16,
      Paint()..color = const Color(0x2E38BDF8),
    );
    canvas.drawCircle(
      roverCenter,
      9,
      Paint()..color = const Color(0xFF38BDF8),
    );
    canvas.drawLine(
      roverCenter,
      tip,
      Paint()
        ..color = const Color(0xFF080D17)
        ..strokeWidth = 2.6
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(covariant ArenaMapPainter oldDelegate) {
    return oldDelegate.roverX != roverX ||
        oldDelegate.roverY != roverY ||
        oldDelegate.yawDeg != yawDeg ||
        oldDelegate.trail.length != trail.length ||
        oldDelegate.hazards.length != hazards.length ||
        oldDelegate.occCells.length != occCells.length ||
        oldDelegate.heatCells.length != heatCells.length ||
        oldDelegate.waypoints.length != waypoints.length ||
        oldDelegate.rthPath.length != rthPath.length;
  }
}

class TrendChartPainter extends CustomPainter {
  final List<RoverTelemetry> history;

  const TrendChartPainter({required this.history});

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRRect(
      RRect.fromRectAndRadius(Offset.zero & size, const Radius.circular(12)),
      Paint()..color = const Color(0xFF080D17),
    );

    if (history.length < 2) return;
    const pad = 10.0;

    void drawSeries(double Function(RoverTelemetry) getter, double maxV, Color color) {
      final path = Path();
      for (var i = 0; i < history.length; i++) {
        final x = pad + (i / math.max(1, history.length - 1)) * (size.width - pad * 2);
        final norm = (getter(history[i]) / maxV).clamp(0.0, 1.0);
        final y = size.height - pad - norm * (size.height - pad * 2);
        if (i == 0) {
          path.moveTo(x, y);
        } else {
          path.lineTo(x, y);
        }
      }
      canvas.drawPath(
        path,
        Paint()
          ..color = color
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2.1,
      );
    }

    drawSeries((t) => t.pm25, 320.0, const Color(0xFF38BDF8));
    drawSeries((t) => t.mq2Ratio, 3.0, const Color(0xFFF59E0B));
    drawSeries((t) => t.flame, 1.0, const Color(0xFFEF4444));
    drawSeries((t) => t.tempC, 60.0, const Color(0xFF10B981));
  }

  @override
  bool shouldRepaint(covariant TrendChartPainter oldDelegate) {
    return oldDelegate.history.length != history.length;
  }
}

class SonarRadarPainter extends CustomPainter {
  final List<SonarBin> scan;
  final int panDeg;

  const SonarRadarPainter({required this.scan, required this.panDeg});

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRRect(
      RRect.fromRectAndRadius(Offset.zero & size, const Radius.circular(12)),
      Paint()..color = const Color(0xFF080D17),
    );

    final cx = size.width / 2;
    final cy = size.height - 16;
    final maxR = math.min(size.width * 0.45, size.height - 32);
    const maxCm = 180.0;

    Offset toPt(int angleDeg, double cm) {
      final d = (cm.clamp(8.0, maxCm) / maxCm) * maxR;
      final rad = (-90 + (90 - angleDeg)) * math.pi / 180.0;
      return Offset(cx + d * math.cos(rad), cy + d * math.sin(rad));
    }

    final ringPaint = Paint()
      ..color = const Color(0x2838BDF8)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.0;

    for (final f in [0.33, 0.66, 1.0]) {
      canvas.drawCircle(Offset(cx, cy), maxR * f, ringPaint);
    }

    canvas.drawCircle(
      Offset(cx, cy),
      (30.0 / maxCm) * maxR,
      Paint()..color = const Color(0x22EF4444),
    );

    final bins = scan.isNotEmpty
        ? scan
        : const [
            SonarBin(angle: 35, cm: 120),
            SonarBin(angle: 53, cm: 120),
            SonarBin(angle: 71, cm: 120),
            SonarBin(angle: 89, cm: 120),
            SonarBin(angle: 107, cm: 120),
            SonarBin(angle: 125, cm: 120),
            SonarBin(angle: 143, cm: 120),
          ];

    final poly = Path()..moveTo(cx, cy);
    final pts = <Offset>[];
    for (final b in bins) {
      final p = toPt(b.angle, b.cm);
      pts.add(p);
      poly.lineTo(p.dx, p.dy);
    }
    poly.close();

    canvas.drawPath(poly, Paint()..color = const Color(0x2E10B981));
    canvas.drawPath(
      poly,
      Paint()
        ..color = const Color(0xFF10B981)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.0,
    );

    for (var i = 0; i < pts.length; i++) {
      canvas.drawCircle(
        pts[i],
        bins[i].cm < 35 ? 4.5 : 3.0,
        Paint()..color = bins[i].cm < 35 ? const Color(0xFFEF4444) : const Color(0xFF38BDF8),
      );
    }

    final tip = toPt(panDeg, maxCm);
    canvas.drawLine(
      Offset(cx, cy),
      tip,
      Paint()
        ..color = const Color(0xCC38BDF8)
        ..strokeWidth = 2.2,
    );
    canvas.drawCircle(Offset(cx, cy), 4.5, Paint()..color = Colors.white);
  }

  @override
  bool shouldRepaint(covariant SonarRadarPainter oldDelegate) {
    return oldDelegate.panDeg != panDeg || oldDelegate.scan != scan;
  }
}
