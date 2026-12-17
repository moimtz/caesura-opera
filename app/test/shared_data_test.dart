// The app's copies of shared/data against the files themselves (the repository root is one folder up).
import 'dart:convert';
import 'dart:io';

import 'package:caesura_opera/core/genres.dart';
import 'package:caesura_opera/core/languages.dart';
import 'package:flutter_test/flutter_test.dart';

/// A file of shared/data, searched upwards from the current folder.
Map<String, dynamic> sharedData(String name) {
  var dir = Directory.current;
  for (var i = 0; i < 4; i++) {
    final f = File('${dir.path}/shared/data/$name');
    if (f.existsSync()) return jsonDecode(f.readAsStringSync()) as Map<String, dynamic>;
    dir = dir.parent;
  }
  throw StateError('shared/data/$name not found');
}

void main() {
  test('kGenres is equal to shared/data/genres.json', () {
    final genres = (sharedData('genres.json')['genres'] as List).cast<Map<String, dynamic>>();
    expect([for (final g in kGenres) {'id': g.id, 'active': g.active}], genres);
  });

  test('the sung languages are those of shared/data/languages.json', () {
    final table = sharedData('languages.json')..removeWhere((k, _) => k.startsWith('_'));
    expect(kSungLanguages, {for (final e in table.entries) e.key: (e.value as Map)['name']});
  });
}
