import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agnirakshak_app/main.dart';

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
  });
}
