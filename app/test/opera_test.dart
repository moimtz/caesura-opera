// The opera screen with a fake engine and player: drawn at laptop size in English and Spanish, light and dark
// (any overflow fails), and its main actions send the right edits to the engine.
import 'package:caesura_opera/core/app_state.dart';
import 'package:caesura_opera/core/i18n.dart';
import 'package:caesura_opera/core/opera_controller.dart';
import 'package:caesura_opera/screens/opera.dart';
import 'package:caesura_opera/core/theme.dart';
import 'package:caesura_opera/widgets/auto_cuts_dialog.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'fakes.dart';

Future<FakeEngine> pumpOpera(WidgetTester tester,
    {String lang = 'en', Brightness b = Brightness.light, String exportFolder = ''}) async {
  tester.view.physicalSize = const Size(1366, 768);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues({'ui_lang': lang, 'export_folder': exportFolder});
  final state = AppState();
  await state.init();
  final engine = FakeEngine();
  await tester.pumpWidget(MultiProvider(
    providers: [
      ChangeNotifierProvider.value(value: state),
      Provider<OperaServices?>.value(
          value: OperaServices(engine: engine, player: FakePlayer.new, startEngine: false, openOnStart: 'D:/Work/Don Giovanni.csra')),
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

  testWidgets('Tags tab: the suggested album shows in the empty box and Tab takes it', (tester) async {
    final engine = await pumpOpera(tester);
    await tester.tap(find.text('Tags'));
    await tester.pumpAndSettle();
    const album = 'Don Giovanni - MOZART, Wolfgang Amadeus (Berliner Philharmoniker)';
    expect(find.text(album), findsOneWidget); // as the grey hint of the empty Album box
    final box = find.descendant(of: find.byKey(const ValueKey('tag-album')), matching: find.byType(TextField));
    await tester.ensureVisible(box);
    await tester.tap(box);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    expect(engine.ops.last, {'op': 'set_work', 'fields': {'album': album}});
  });

  testWidgets('the view starts fitted to the whole work; M does not move it; Ctrl+wheel zooms, wheel scrolls', (tester) async {
    await pumpOpera(tester);
    final state = tester.state(find.byType(OperaScreen)) as dynamic;
    final c = state.c;
    final total = c.project.duration as double;
    expect(c.viewSpan, closeTo(total, 0.01));
    expect(c.viewStart, 0);

    await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
    await tester.pumpAndSettle();
    expect(c.viewSpan, closeTo(total, 0.01)); // cutting never zooms

    final view = tester.getCenter(find.byKey(const ValueKey('main-view')));
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendEventToBinding(PointerScrollEvent(position: view, scrollDelta: const Offset(0, -100)));
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    final zoomed = c.viewSpan as double;
    expect(zoomed, lessThan(total));

    final before = c.viewStart as double;
    await tester.sendEventToBinding(PointerScrollEvent(position: view, scrollDelta: const Offset(0, 100)));
    await tester.pumpAndSettle();
    expect(c.viewStart, greaterThan(before));
    expect(c.viewSpan, zoomed); // scrolling keeps the zoom

    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(c.viewSpan, closeTo(total, 0.01));
  });

  testWidgets('the start and end chips are under the spectrogram, with only the time', (tester) async {
    await pumpOpera(tester);
    final view = tester.getRect(find.byKey(const ValueKey('main-view')));
    for (final edge in ['start', 'end']) {
      final chip = find.byKey(ValueKey('chip-$edge'));
      expect(chip, findsOneWidget);
      final text = find.descendant(of: chip, matching: find.byType(Text));
      expect(tester.widget<Text>(text).data, matches(RegExp(r'^[◂ ]*\d+:\d{2}(:\d{2})?[.\d]*[ ▸]*$')));
      expect(tester.getRect(text).top, greaterThan(view.bottom));
    }
  });

  testWidgets('space plays and pauses, also after clicking a button', (tester) async {
    await pumpOpera(tester);
    final state = tester.state(find.byType(OperaScreen)) as dynamic;
    await tester.tap(find.byKey(const ValueKey('cut-here')));
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pumpAndSettle();
    expect(state.c.playing, isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pumpAndSettle();
    expect(state.c.playing, isFalse);
  });

  for (final lang in uiLanguages.keys) {
    testWidgets('[$lang] automatic cuts: choose the score, cut, and see the result', (tester) async {
      final engine = FakeEngine();
      final c = OperaController(engine, FakePlayer());
      addTearDown(c.dispose);
      await c.open('D:/Work/Don Giovanni.csra');
      setUiLang(lang);
      await tester.pumpWidget(MaterialApp(
        theme: buildTheme(Brightness.light),
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () => showAutoCutsDialog(context, c, pickScore: () async => 'D:/Scores/don_giovanni.pdf'),
              child: const Text('open'),
            ),
          ),
        ),
      ));
      await tester.tap(find.text('open'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('pick-score')));
      await tester.pumpAndSettle();
      expect(find.text('don_giovanni.pdf'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('start-auto')));
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pumpAndSettle();
      expect(engine.autoScore, 'D:/Scores/don_giovanni.pdf');
      expect(find.text(tr('Done: {n} sections. Check the cuts before exporting.', {'n': 12})), findsOneWidget);
    });
  }

  testWidgets('the Automatic cuts button opens its dialog', (tester) async {
    await pumpOpera(tester, lang: 'es');
    await tester.tap(find.byKey(const ValueKey('automatic-cuts')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('start-auto')), findsOneWidget);
  });

  testWidgets('the export preview is a folder tree under the destination', (tester) async {
    await pumpOpera(tester, exportFolder: 'D:/Library');
    await tester.tap(find.byKey(const ValueKey('export')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Preview'));
    await tester.pumpAndSettle();
    Finder inDialog(Finder f) => find.descendant(of: find.byType(AlertDialog), matching: f);
    for (final folder in ['MOZART, Wolfgang Amadeus', 'Operas', 'Don Giovanni', 'Atto I']) {
      expect(inDialog(find.text(folder)), findsOneWidget); // each folder once
    }
    expect(inDialog(find.text('Overture.mp3')), findsOneWidget);
    expect(inDialog(find.text('cover.jpg')), findsOneWidget);
    expect(inDialog(find.textContaining('D:/Library/MOZART')), findsNothing); // no full paths
  });
}
