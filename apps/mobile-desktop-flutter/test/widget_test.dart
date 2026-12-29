import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agnirakshak_app/main.dart';
import 'package:agnirakshak_app/models/telemetry.dart';

void main() {
  testWidgets('AgniRakshak switches between Responder and Engineer profiles',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1280, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(const AgniRakshakApp());
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.text('Project AgniRakshak'), findsOneWidget);
    expect(find.text('Responder'), findsOneWidget);
    expect(find.text('Engineer'), findsOneWidget);
    expect(find.text('Live Facility Map'), findsOneWidget);
    expect(find.text('Live Mini-Sonar Radar'), findsOneWidget);

    await tester.tap(find.text('Engineer'));
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.text('Sharp PM2.5'), findsOneWidget);
    expect(find.text('Smolder Slope'), findsOneWidget);
    expect(find.text('ArUco Resets'), findsOneWidget);
    expect(find.text('Manual L298N Control & Safe Hazard Test'), findsOneWidget);
    expect(find.text('System Audit Logs (Judging 6.4)'), findsOneWidget);
    expect(find.text('Test Smolder'), findsOneWidget);
    expect(find.text('Test IR'), findsOneWidget);
    expect(find.text('Test Heat'), findsOneWidget);
  });

  testWidgets('AgniRakshak renders cleanly on narrow Android phone screen',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(const AgniRakshakApp());
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.text('Live Facility Map'), findsOneWidget);

    await tester.tap(find.text('Engineer'));
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text('Sharp PM2.5'), findsOneWidget);
    expect(find.text('Sensors MLP'), findsOneWidget);
    expect(find.text('AI Latency'), findsOneWidget);
    expect(find.text('Discover UNO Q'), findsOneWidget);
  });

  test('RoverTelemetry.fromJson parses SLAM grid, heatmap, RTH, evacuation, and wire faults', () {
    final t = RoverTelemetry.fromJson({
      'state': 'RETURN_HOME',
      'arena': {
        'width_m': 5.0,
        'height_m': 3.5,
        'cols': 20,
        'rows': 14,
        'occ_cells': [
          [4, 5, 0.8]
        ],
        'heat_cells': [
          [6, 7, 0.65]
        ],
        'rth_path': [
          [3.0, 2.0],
          [0.5, 0.5]
        ],
        'plume_vector': {'active': true, 'label': 'Spreading NE -> Zone D'},
        'waypoints': [
          [1.0, 1.0],
          [4.0, 2.5]
        ],
      },
      'motors': {
        'suppress_armed': true,
        'suppress_active': false,
        'invert_left': true,
        'invert_right': false,
        'trim_pwm': 6,
        'speed_scale_pct': 65,
      },
      'sensors': {
        'mq2_ppm': 210,
        'mq135_ppm': 90,
        'mq_heating': true,
      },
      'diagnostics': {
        'faults': ['IR_N_OPEN'],
        'oled_ok': true,
      },
      'ai': {
        'inference_ms': 14.2,
        'fusion_ms': 0.5,
        'calibrated': true,
        'camera_rotate_180': true,
        'sensors_mlp': {'available': true, 'label': 'fire_confirmed', 'confidence': 0.94},
        'evacuation': {'active': true, 'route': 'Evacuate West via Zone A.'},
      },
    });
    expect(t.arenaWidth, 5.0);
    expect(t.occCells.length, 1);
    expect(t.heatCells.length, 1);
    expect(t.rthPath.length, 2);
    expect(t.plumeActive, true);
    expect(t.wireFaults, ['IR_N_OPEN']);
    expect(t.sensorsMlpLabel, 'fire_confirmed');
    expect(t.evacuationActive, true);
    expect(t.trimPwm, 6);
    expect(t.invertLeft, true);
    expect(t.mq2Ppm, 210);
    expect(t.mqHeating, true);
    expect(t.cameraRotate180, true);
  });
}
