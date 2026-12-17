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
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'fakes.dart';

Future<FakeEngine> pumpOpera(WidgetTester tester,
    {bool followed = true, String lang = 'en', Brightness b = Brightness.light, String exportFolder = ''}) async {
  tester.view.physicalSize = const Size(1366, 768);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues({'ui_lang': lang, 'export_folder': exportFolder});
  final state = AppState();
  await state.init();
  final engine = FakeEngine()..followed = followed;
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

  for (final lang in uiLanguages.keys) {
    testWidgets('[$lang] an automatic cut says why it is there', (tester) async {
      await pumpOpera(tester, lang: lang);
      expect(find.byKey(const ValueKey('cut-why')), findsNothing); // the first section begins with the recording
      await tester.tap(find.text('I. Notte e giorno faticar').first);
      await tester.pumpAndSettle();
      final said = tester.widget<Text>(find.byKey(const ValueKey('cut-why'))).data!;
      expect(said, contains('${tr('double barline with a new time signature')} (66 %)'));
    });
  }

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

  OperaController controllerOf(WidgetTester tester) => (tester.state(find.byType(OperaScreen)) as dynamic).c as OperaController;
  String shownPage(WidgetTester tester) =>
      tester.widget<TextField>(find.byKey(const ValueKey('score-page-number'))).controller!.text;

  testWidgets('a click on a section fits it in the spectrogram; the section of the cursor is the one lit', (tester) async {
    await pumpOpera(tester);
    final c = controllerOf(tester);
    await tester.tap(find.byKey(const ValueKey('tree-s2')));
    await tester.pumpAndSettle();
    final s = c.project!.byId('s2')!;
    expect(c.position, s.start);
    expect(c.viewSpan, closeTo(s.duration * 1.1, 1));
    final player = c.player as FakePlayer;
    await player.play();
    player.reach(s.start - 0.1); // a player may tell a moment a little before
    await tester.pump();
    expect(c.selectedId, 's2');
    player.reach(20); // the music is in the first section
    await tester.pump();
    expect(c.selectedId, 's1');
    player.reach(s.start + 1);
    await tester.pump();
    expect(c.selectedId, 's2');
    await c.seekTo(10);
    expect(c.selectedId, 's1');
    c.draggingCut = true; // its cuts are being moved: it stays
    await c.seekTo(s.start + 5);
    expect(c.selectedId, 's1');
    await player.pause();
    await tester.pumpAndSettle();
  });

  testWidgets('the score turns its page with the cursor, and can be looked at on its own', (tester) async {
    await pumpOpera(tester);
    final c = controllerOf(tester);
    expect(shownPage(tester), '5');
    await c.seekTo(10 * 60 + 5);
    await tester.pumpAndSettle();
    expect(shownPage(tester), '10');
    await tester.tap(find.byKey(const ValueKey('score-next')));
    await tester.pumpAndSettle();
    expect(shownPage(tester), '11');
    (c.player as FakePlayer).reach(20 * 60 + 5); // the music goes on, the page stays
    await tester.pumpAndSettle();
    expect(shownPage(tester), '11');
    await tester.tap(find.byKey(const ValueKey('score-follow')));
    await tester.pumpAndSettle();
    expect(shownPage(tester), '15');
    await tester.enterText(find.byKey(const ValueKey('score-page-number')), '7');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(shownPage(tester), '7');
    // a click on the first bar of page 7 (minute 4) moves the cursor there
    final sheet = tester.getRect(find.byKey(const ValueKey('score-page')));
    await tester.tapAt(sheet.topLeft + Offset(sheet.width * 0.3, sheet.height * 0.2));
    await tester.pumpAndSettle();
    expect(c.position, closeTo(4 * 60 + 30, 2));
  });

  testWidgets('a score not read yet is read by itself, without asking', (tester) async {
    await pumpOpera(tester, followed: false);
    final c = controllerOf(tester);
    await tester.pump(const Duration(milliseconds: 600));
    await tester.pumpAndSettle();
    expect(c.score!.followed, isTrue);
    expect(find.byKey(const ValueKey('score-reading')), findsNothing);
  });

  testWidgets('four ways to follow the score, kept for the next time', (tester) async {
    await pumpOpera(tester);
    final c = controllerOf(tester);
    final player = c.player as FakePlayer;
    for (final (way, turns) in [('note', true), ('page', true), ('bar', true), ('off', false)]) {
      await c.seekTo(0);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(ValueKey('follow-$way')));
      await tester.pumpAndSettle();
      expect((await SharedPreferences.getInstance()).getString('score_follow'), way);
      final before = shownPage(tester);
      player.reach(20 * 60 + 5);
      await tester.pumpAndSettle();
      expect(shownPage(tester), turns ? '15' : before, reason: way);
    }
    await tester.tap(find.byKey(const ValueKey('score-follow'))); // once, by hand
    await tester.pumpAndSettle();
    expect(shownPage(tester), '15');
  });

  for (final lang in uiLanguages.keys) {
    testWidgets('[$lang] the bars and the cuts are corrected on the page', (tester) async {
      final engine = await pumpOpera(tester, lang: lang);
      final c = controllerOf(tester);
      await c.seekTo(95);
      await tester.tap(find.byKey(const ValueKey('score-correct')));
      await tester.pumpAndSettle();
      Offset on(double x, double y) {
        final sheet = tester.getRect(find.byKey(const ValueKey('score-page')));
        return sheet.topLeft + Offset(sheet.width * x, sheet.height * y);
      }

      await tester.tapAt(on(0.55, 0.2)); // the second bar of page 5 (minute 1)
      await tester.pumpAndSettle();
      await tester.tap(find.text(tr('This bar sounds at the cursor ({t})', {'t': '1:35.0'})));
      await tester.pumpAndSettle();
      expect(engine.corrections.last, containsPair('time', 95.0));
      expect(engine.corrections.last, containsPair('page', 5));
      await tester.tap(find.byKey(const ValueKey('score-undo')));
      await tester.pumpAndSettle();
      expect(engine.corrections, isEmpty);

      await tester.tapAt(on(0.55, 0.2), buttons: kSecondaryButton); // the same with the right button
      await tester.pumpAndSettle();
      await tester.tap(find.text(tr('Cut here')).last);
      await tester.pumpAndSettle();
      expect(engine.ops.last, {'op': 'split', 'section': 's1', 'time': 60.0, 'snap': true});

      // the second section begins at 6:02 (page 8, its first bar): its line is dragged to the second one
      await c.seekTo(362);
      await tester.pumpAndSettle();
      final mouse = await tester.startGesture(on(0.1 + 0.4 * 2.4 / 60, 0.2), kind: PointerDeviceKind.mouse);
      for (final x in [0.2, 0.4, 0.6, 0.7]) {
        await mouse.moveTo(on(x, 0.2));
        await tester.pump(const Duration(milliseconds: 20));
      }
      await mouse.up();
      await tester.pumpAndSettle();
      expect(engine.ops.last, containsPair('op', 'move_cut'));
      expect(engine.ops.last, containsPair('edge', 'start'));
      expect(engine.ops.last['time'] as double, closeTo(7 * 60 + 30, 3));
    });
  }

  testWidgets('a small window: the clock is whole', (tester) async {
    await pumpOpera(tester);
    tester.view.physicalSize = const Size(1200, 680);
    await controllerOf(tester).seekTo(6000);
    await tester.pumpAndSettle();
    final clock = tester.renderObject<RenderParagraph>(find.descendant(of: find.byKey(const ValueKey('clock')), matching: find.byType(RichText)));
    expect(clock.constraints.maxWidth, greaterThanOrEqualTo(70)); // "1:40:00.0" in the font of the app (the test's is wider)
  });

  testWidgets('Stop goes back to where the playback began; Pause does not', (tester) async {
    await pumpOpera(tester);
    final c = controllerOf(tester);
    await c.seekTo(100);
    await c.togglePlay();
    (c.player as FakePlayer).reach(130);
    await tester.pump();
    await c.togglePlay();
    expect((c.position, c.playing), (130, false));
    await c.togglePlay();
    (c.player as FakePlayer).reach(150);
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('stop')));
    await tester.pumpAndSettle();
    expect((c.position, c.playing), (130, false));
  });

  testWidgets('the language of an opera is chosen among its tags', (tester) async {
    final engine = await pumpOpera(tester);
    await tester.tap(find.text('Tags'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('work-language-it')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Français').last);
    await tester.pumpAndSettle();
    expect(engine.ops.last, {'op': 'set_work', 'fields': {'language': 'fr'}});
  });

  testWidgets('the suggested title is already written; emptied or reset, it is built again', (tester) async {
    final engine = await pumpOpera(tester);
    final box = find.descendant(of: find.byKey(const ValueKey('title-s1')), matching: find.byType(TextField));
    expect(tester.widget<TextField>(box).controller!.text, 'Overture');
    expect(engine.ops, isEmpty);
    await tester.enterText(box, 'Sinfonia');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(engine.ops.last, {'op': 'set_section', 'section': 's1', 'fields': {'title': 'Sinfonia'}});
    await tester.tap(find.byKey(const ValueKey('suggested-title')));
    await tester.pumpAndSettle();
    expect(engine.ops.last, {'op': 'set_section', 'section': 's1', 'fields': {'title': ''}});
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
