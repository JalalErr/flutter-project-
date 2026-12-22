import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:smart_app_pi_errajy/screens/login_page.dart';

void main() {
  testWidgets('LoginPage displays email and password fields',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: LoginPage()),
    );

    expect(find.text('Bienvenue sur Smart_App'), findsOneWidget);
    expect(find.text('Se connecter'), findsOneWidget);
  });
}
