// A fake engine (the example project of shared/contracts, edits recorded) and a silent player, so the opera
// screen can be drawn and used in tests without Python, ffmpeg or audio.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:caesura_opera/core/engine.dart';
import 'package:caesura_opera/core/player.dart';

Map<String, dynamic> sharedJson(String relative) {
  var dir = Directory.current;
  for (var i = 0; i < 4; i++) {
    final f = File('${dir.path}/shared/$relative');
    if (f.existsSync()) return jsonDecode(f.readAsStringSync()) as Map<String, dynamic>;
    dir = dir.parent;
  }
  throw StateError('shared/$relative not found');
}

class FakeEngine extends EngineApi {
  FakeEngine() : project = sharedJson('contracts/project_example.json') {
    (project['tags'] as Map).remove('album'); // so the panel has an album to suggest
  }
  Map<String, dynamic> project;
  final ops = <Map<String, dynamic>>[];

  @override
  String get baseUrl => 'http://fake';

  List<Map<String, dynamic>> get _sections => [
        for (final a in project['acts'] as List)
          for (final n in a['numbers'] as List)
            for (final s in n['sections'] as List) s as Map<String, dynamic>,
      ];

  @override
  Future<Map<String, dynamic>> health() async => {'version': 'test', 'ffmpeg': true};
  @override
  Future<(String, Map<String, dynamic>)> createProject(Map<String, dynamic> body) async => ('p1', project);
  @override
  Future<(String, Map<String, dynamic>)> openProject(String folder) async => ('p1', project);

  @override
  Future<Map<String, dynamic>> edit(String id, int revision, Map<String, dynamic> op) async {
    ops.add(op);
    if (op['op'] == 'set_section') {
      final s = _sections.firstWhere((s) => s['id'] == op['section']);
      (op['fields'] as Map).forEach((k, v) => s[k] = {'value': v, 'source': 'manual', 'confidence': 1});
    }
    project = {...project, 'revision': (project['revision'] as int) + 1};
    return project;
  }

  @override
  Future<Map<String, dynamic>> importLabels(String id, String path) async => project;

  @override
  Future<List<Map<String, dynamic>>> naming(String id) async => [
        for (final (i, s) in _sections.indexed)
          {
            'section': s['id'],
            'title': i == 0 ? 'Overture' : 'I. ${s['incipit']['value']}',
            'path': 'MOZART, Wolfgang Amadeus/Operas/Don Giovanni/Atto I/x.mp3',
            'track': i + 1,
            'warnings': i == 1 ? ['the section has no incipit yet'] : <String>[],
          },
      ];

  @override
  Future<Map<String, dynamic>> tagSuggestions(String id) async =>
      {'album': 'Don Giovanni - MOZART, Wolfgang Amadeus (Berliner Philharmoniker)', 'artist': '', 'composer': '', 'genre': 'Classical'};
  @override
  Future<Map<String, dynamic>> overview(String id) async => {'hop': 60.0, 'duration': 10390.9, 'rms': List.filled(174, 0.5)};
  @override
  Future<Map<String, dynamic>> people(String query, String? library) async => {'people': [], 'proposal': query};
  @override
  Future<Map<String, dynamic>> exportPlan(String id, String destination, Map<String, dynamic> options) async {
    const work = 'MOZART, Wolfgang Amadeus/Operas/Don Giovanni';
    return {
      'files': [
        {'section': 's1', 'track': 1, 'path': '$destination/$work/Atto I/Overture.mp3', 'exists': false, 'action': 'write'},
        {'section': 's2', 'track': 2, 'path': '$destination/$work/Atto I/I. Notte e giorno faticar.mp3', 'exists': true, 'action': 'ask'},
      ],
      'warnings': [],
      'tags': {},
      'cover': '$destination/$work/cover.jpg',
    };
  }
  String? autoScore;
  bool? autoReplace;
  @override
  Future<String> startAutoCuts(String id, {String? score, bool replace = false}) async {
    autoScore = score;
    autoReplace = replace;
    return 'auto1';
  }

  bool followed = true;
  @override
  Future<Map<String, dynamic>> score(String id) async => {
        'pages': 512,
        // a bar of a minute each, two on a page, from page 5
        'bars': [
          if (followed)
            for (var k = 0; k < 174; k++) [k * 60.0, 5 + k ~/ 2, k.isEven ? 0.1 : 0.5, 0.1, k.isEven ? 0.5 : 0.9, 0.4],
        ],
      };
  @override
  Future<Map<String, dynamic>> setScore(String id, String path) async => project;
  @override
  Future<List<String>> playable(String id) async => [for (final f in project['inputs']['audio'] as List) '${f['path']}'];
  final corrections = <Map<String, dynamic>>[];
  @override
  Future<Map<String, dynamic>> correctBar(String id, Map<String, dynamic> correction) async {
    correction['op'] == 'undo' ? corrections.removeLast() : corrections.add(correction);
    return {...await score(id), 'edits': corrections.length};
  }

  @override
  Future<String> startFollow(String id) async {
    followed = true;
    return 'follow1';
  }

  @override
  Future<String> startExport(String id, String destination, Map<String, dynamic> options, Map<String, String> decisions) async => 'j1';
  @override
  Future<Map<String, dynamic>> job(String jobId) async => jobId == 'auto1'
      ? {'status': 'done', 'progress': 1.0, 'result': {'sections': 12, 'used_score': true}}
      : {'status': 'done', 'progress': 1.0, 'result': []};
  @override
  Future<void> cancelJob(String jobId) async {}
  @override
  Future<Map<String, dynamic>> inspect(List<String> audio, String? library) async => {
        'values': {'title': 'Don Giovanni', 'composer': 'Wolfgang Amadeus Mozart', 'artist': 'KARAJAN, Herbert von',
            'orchestra': 'Berliner Philharmoniker', 'album': ''},
        'suggestions': {'composer': 'MOZART, Wolfgang Amadeus'},
        'duration': 10390.9,
        'cover': null,
      };
  @override
  Future<Map<String, dynamic>> setCover(String id, String? path) async => project;
  @override
  Future<void> shutdown() async {}
  @override
  Future<List<String>> complete(String kind, String text, String? library) async => switch (kind) {
        'people' => ['KARAJAN, Herbert von', 'MOZART, Wolfgang Amadeus']
            .where((n) => n.toLowerCase().startsWith(text.toLowerCase()))
            .toList(),
        'tempos' => ['Allegro', 'Allegro assai', 'Andante'].where((n) => n.startsWith(text)).toList(),
        _ => <String>[],
      };
}

class FakePlayer implements TimelinePlayer {
  final _pos = StreamController<double>.broadcast();
  final _play = StreamController<bool>.broadcast();
  double _position = 0;
  bool _playing = false;

  /// The music goes on to a moment.
  void reach(double t) => _pos.add(_position = t);

  @override
  Stream<double> get positions => _pos.stream;
  @override
  Stream<bool> get playingChanges => _play.stream;
  @override
  double get position => _position;
  @override
  bool get playing => _playing;
  @override
  void load(List<Map<String, dynamic>> files) {}
  @override
  Future<void> seek(double time) async => _position = time;
  @override
  Future<void> play() async => _play.add(_playing = true);
  @override
  Future<void> pause() async => _play.add(_playing = false);
  @override
  Future<void> dispose() async {}
}
