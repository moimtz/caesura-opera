// The screens drawn at laptop size, in English and in Spanish, with no engine running. Any overflow (the red
// stripes) makes a test fail.
import 'package:caesura_opera/core/i18n.dart';
import 'package:caesura_opera/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  for (final lang in uiLanguages.keys) {
    group('[$lang]', () {
      setUp(() => setUiLang(lang));
      tearDown(() => setUiLang('en'));

      testWidgets('genre selector: only opera is enabled', (tester) async {
        tester.view.physicalSize = const Size(1366, 768);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.reset);
        await tester.pumpWidget(const CaesuraApp());

        final opera = tester.widget<ListTile>(find.byKey(const ValueKey('genre-opera')));
        expect(opera.enabled, isTrue);
        final solo = tester.widget<ListTile>(find.byKey(const ValueKey('genre-solo')));
        expect(solo.enabled, isFalse);
        expect(find.text(tr('Coming soon')), findsNWidgets(4));
      });

      testWidgets('opera screen: three panes 20 / 40 / 40', (tester) async {
        tester.view.physicalSize = const Size(1366, 768);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.reset);
        await tester.pumpWidget(const CaesuraApp());
        await tester.tap(find.byKey(const ValueKey('genre-opera')));
        await tester.pumpAndSettle();

        final widths = [for (var i = 0; i < 3; i++) tester.getSize(find.byKey(ValueKey('pane-$i'))).width];
        expect(widths[1], closeTo(widths[0] * 2, 2));
        expect(widths[2], closeTo(widths[1], 1));
        expect(find.text(tr('Score text')), findsOneWidget);
      });
    });
  }
}
