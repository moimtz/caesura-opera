// The suggestion boxes: Tab takes the suggestion; with nothing to suggest, Tab is left alone.
import 'package:caesura_opera/widgets/commit_field.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('Tab fills an empty box with its suggestion; Tab on a box with another value replaces it', (tester) async {
    final a = TextEditingController();
    final b = TextEditingController(text: 'Wolfgang Amadeus Mozart');
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: Column(children: [
          SuggestTextField(key: const ValueKey('a'), controller: a, label: 'Title', suggestion: 'Don Giovanni'),
          SuggestTextField(key: const ValueKey('b'), controller: b, label: 'Composer', suggestion: 'MOZART, Wolfgang Amadeus'),
        ]),
      ),
    ));
    expect(find.text('Don Giovanni'), findsOneWidget); // the grey hint
    expect(find.text('Tab: MOZART, Wolfgang Amadeus'), findsOneWidget); // under the box with another value

    await tester.tap(find.byKey(const ValueKey('a')));
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    expect(a.text, 'Don Giovanni');

    await tester.tap(find.byKey(const ValueKey('b')));
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    expect(b.text, 'MOZART, Wolfgang Amadeus');
    expect(find.textContaining('Tab:'), findsNothing); // nothing left to suggest
  });
}
