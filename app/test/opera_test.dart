// The opera screen with a fake engine and player: drawn at laptop size in English and Spanish, light and dark
// (any overflow fails), and its main actions send the right edits to the engine.
import 'package:caesura_opera/core/app_state.dart';
import 'package:caesura_opera/core/i18n.dart';
import 'package:caesura_opera/screens/opera.dart';
import 'package:caesura_opera/core/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'fakes.dart';

Future<FakeEngine> pumpOpera(WidgetTester tester, {String lang = 'en', Brightness b = Brightness.light}) async {
  tester.view.physicalSize = const Size(1366, 768);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues({'ui_lang': lang});
  final state = AppState();
  await state.init();
  final engine = FakeEngine();
  await tester.pumpWidget(MultiProvider(
    providers: [
      ChangeNotifierProvider.value(value: state),
      Provider<OperaServices?>.value(
          value: OperaServices(engine: engine, player: FakePlayer.new, startEngine: false, openOnStart: 'D:/Work/DG.caesura')),
    ],
    child: MaterialApp(theme: buildTheme(b), home: const OperaScreen()),
  ));
  await tester.pumpAndSettle();
  return engine;
}

void main() {
  tearDown(() => setUiLang('en'));

  for (final lang in uiLanguages.keys) {
    for (final b in Brightness.values) {
      testWidgets('[$lang, ${b.name}] the open project: tree, audio, section panel', (tester) async {
        await pumpOpera(tester, lang: lang, b: b);
        expect(find.byKey(const ValueKey('division-tree')), findsOneWidget);
        expect(find.text('Overture'), findsWidgets); // in the tree and as the final title of the selected section
        expect(find.byKey(const ValueKey('main-view')), findsOneWidget);
        expect(find.byKey(const ValueKey('final-title')), findsOneWidget);
        expect(find.text(tr('Divisions').toUpperCase()), findsOneWidget);
      });
    }
  }

  testWidgets('keyboard M cuts at the cursor; the section fields send set_section', (tester) async {
    final engine = await pumpOpera(tester);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
    await tester.pumpAndSettle();
    expect(engine.ops.last, {'op': 'split', 'section': 's1', 'time': 0.0});

    await tester.tap(find.text('I. Notte e giorno faticar').first);
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Notte e giorno faticar'), 'Notte e giorno faticar!');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(engine.ops.last, {'op': 'set_section', 'section': 's2', 'fields': {'incipit': 'Notte e giorno faticar!'}});
  });

  testWidgets('typing M in a text box does not cut', (tester) async {
    final engine = await pumpOpera(tester);
    await tester.tap(find.text('I. Notte e giorno faticar').first);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(TextField, 'Notte e giorno faticar'));
    await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
    await tester.pumpAndSettle();
    expect(engine.ops.where((o) => o['op'] == 'split'), isEmpty);
  });

  testWidgets('the Work tab shows the tags and the suggested album', (tester) async {
    await pumpOpera(tester);
    await tester.tap(find.text('Work').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('Suggested: Don Giovanni - MOZART'), findsOneWidget);
    expect(find.text('KARAJAN, Herbert von'), findsOneWidget);
  });
}
