// The screens drawn at laptop size, in English and in Spanish, light and dark, with no engine running. Any
// overflow (the red stripes) makes a test fail.
import 'package:caesura_opera/core/app_state.dart';
import 'package:caesura_opera/core/i18n.dart';
import 'package:caesura_opera/core/theme.dart';
import 'package:caesura_opera/main.dart';
import 'package:caesura_opera/screens/opera.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

Future<AppState> pumpApp(WidgetTester tester, {required String lang, ThemeMode mode = ThemeMode.system}) async {
  tester.view.physicalSize = const Size(1366, 768);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues({'ui_lang': lang, 'theme': mode.name});
  final state = AppState();
  await state.init();
  await tester.pumpWidget(MultiProvider(providers: [
    ChangeNotifierProvider.value(value: state),
    Provider<OperaServices?>.value(value: const OperaServices(startEngine: false)),
  ], child: const CaesuraApp()));
  return state;
}

void main() {
  tearDown(() => setUiLang('en'));

  for (final lang in uiLanguages.keys) {
    for (final mode in [ThemeMode.light, ThemeMode.dark]) {
      group('[$lang, ${mode.name}]', () {
        testWidgets('genre selector: only opera is enabled', (tester) async {
          await pumpApp(tester, lang: lang, mode: mode);
          final opera = tester.widget<ListTile>(find.byKey(const ValueKey('genre-opera')));
          expect(opera.enabled, isTrue);
          final solo = tester.widget<ListTile>(find.byKey(const ValueKey('genre-solo')));
          expect(solo.enabled, isFalse);
          expect(find.text(tr('Coming soon')), findsNWidgets(4));
        });

        testWidgets('opera screen without a project: New and Open', (tester) async {
          await pumpApp(tester, lang: lang, mode: mode);
          await tester.tap(find.byKey(const ValueKey('genre-opera')));
          await tester.pumpAndSettle();
          expect(find.byKey(const ValueKey('new-project')), findsOneWidget);
          expect(find.byKey(const ValueKey('open-project')), findsOneWidget);
        });

        testWidgets('settings screen draws', (tester) async {
          await pumpApp(tester, lang: lang, mode: mode);
          await tester.tap(find.byKey(const ValueKey('open-settings')));
          await tester.pumpAndSettle();
          expect(find.text(tr('Palette')), findsOneWidget);
          expect(find.byKey(const ValueKey('settings-mode')), findsOneWidget);
        });
      });
    }
  }

  testWidgets('System is the default mode', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final state = AppState();
    await state.init();
    expect(state.themeMode, ThemeMode.system);
    expect(state.palette.id, defaultPalette.id);
  });

  testWidgets('choosing Dark changes the theme and is saved', (tester) async {
    final state = await pumpApp(tester, lang: 'en', mode: ThemeMode.light);
    await tester.tap(find.byKey(const ValueKey('open-settings')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Dark'));
    await tester.pumpAndSettle();
    expect(state.themeMode, ThemeMode.dark);
    expect(Theme.of(tester.element(find.text('Palette'))).brightness, Brightness.dark);
    expect((await SharedPreferences.getInstance()).getString('theme'), 'dark');
  });

  test('every palette name has its Spanish translation', () {
    setUiLang('es');
    for (final p in kPalettes) {
      expect(tr(p.name), isNot(p.name), reason: p.name);
    }
  });
}
