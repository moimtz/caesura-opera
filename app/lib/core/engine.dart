import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

/// An error answered by the engine ({error, message}) or a failed connection.
class EngineError implements Exception {
  EngineError(this.code, this.message, [this.status = 0]);
  final String code;
  final String message;
  final int status;
  bool get isConflict => status == 409;
  @override
  String toString() => message;
}

/// What the app asks the engine (shared/contracts/api.md). An interface, so the tests can use a fake one.
abstract class EngineApi {
  String get baseUrl;
  Future<Map<String, dynamic>> health();
  Future<(String, Map<String, dynamic>)> createProject(Map<String, dynamic> body);
  Future<(String, Map<String, dynamic>)> openProject(String path);
  Future<Map<String, dynamic>> edit(String id, int revision, Map<String, dynamic> op);
  Future<Map<String, dynamic>> importLabels(String id, String path);
  Future<List<Map<String, dynamic>>> naming(String id);
  Future<Map<String, dynamic>> tagSuggestions(String id);
  Future<Map<String, dynamic>> overview(String id);

  /// The files to play, one for each input (a format that the player does not open is converted the first time).
  Future<List<String>> playable(String id);
  Future<Map<String, dynamic>> people(String query, String? library);
  Future<Map<String, dynamic>> exportPlan(String id, String destination, Map<String, dynamic> options);
  Future<String> startExport(String id, String destination, Map<String, dynamic> options, Map<String, String> decisions);

  /// Cuts and names the work by itself (a job). `score`: a PDF to add to the project; `replace`: also over manual cuts.
  Future<String> startAutoCuts(String id, {String? score, bool replace = false});

  /// The pages of the project's score and the bar that sounds at each moment: {pages, bars}.
  Future<Map<String, dynamic>> score(String id);
  Future<Map<String, dynamic>> setScore(String id, String path);

  /// Corrects a bar: {op: time | split | join | undo, page, x, y, time}. Answers {bars, edits}.
  Future<Map<String, dynamic>> correctBar(String id, Map<String, dynamic> correction);

  /// Finds which bar sounds at each moment, without touching the cuts (a job).
  Future<String> startFollow(String id);
  Future<Map<String, dynamic>> job(String jobId);
  Future<void> cancelJob(String jobId);

  /// Tags, cover and duration of audio files, before a project exists: {values, suggestions, cover, duration}.
  Future<Map<String, dynamic>> inspect(List<String> audio, String? library);
  Future<Map<String, dynamic>> setCover(String id, String? path);
  Future<void> shutdown();

  /// Completions of what is typed: kind = people | orchestras | works | tempos | genres.
  Future<List<String>> complete(String kind, String text, String? library);

  /// URL of the project's cover (changes with the revision, so a new cover is not taken from the image cache).
  String coverUrl(String id, int revision) => '$baseUrl/projects/$id/cover?rev=$revision';

  /// URL of the picture of a page of the score (from 1). `score` tells one score from another to the image cache.
  String scorePageUrl(String id, int page, String score) => '$baseUrl/projects/$id/score/pages/$page.png?score=$score';

  /// URL of an image tile of the audio (spectrogram or waveform).
  String tileUrl(String id, String layer, int zoom, int index) => '$baseUrl/projects/$id/audio/tiles/$layer/$zoom/$index.png';
}

class HttpEngine extends EngineApi {
  HttpEngine({this.port = 8780, http.Client? client}) : _client = client ?? http.Client();
  final int port;
  final http.Client _client;

  @override
  String get baseUrl => 'http://127.0.0.1:$port';

  Future<dynamic> _send(String method, String path, [Object? body, Duration timeout = const Duration(seconds: 30)]) async {
    final uri = Uri.parse('$baseUrl$path');
    http.Response r;
    try {
      final req = http.Request(method, uri)..headers['Content-Type'] = 'application/json';
      if (body != null) req.body = jsonEncode(body);
      r = await http.Response.fromStream(await _client.send(req).timeout(timeout));
    } on TimeoutException {
      throw EngineError('timeout', 'The engine did not answer in time.');
    } on Exception catch (e) {
      throw EngineError('unreachable', 'The engine is not running ($e).');
    }
    final text = utf8.decode(r.bodyBytes);
    final data = text.isEmpty ? null : jsonDecode(text);
    if (r.statusCode >= 400) {
      final m = data is Map ? data : const {};
      throw EngineError('${m['error'] ?? 'error'}', '${m['message'] ?? text}', r.statusCode);
    }
    return data;
  }

  Map<String, dynamic> _map(dynamic d) => (d as Map).cast<String, dynamic>();

  @override
  Future<Map<String, dynamic>> health() async => _map(await _send('GET', '/health', null, const Duration(seconds: 2)));

  @override
  Future<(String, Map<String, dynamic>)> createProject(Map<String, dynamic> body) async {
    final d = _map(await _send('POST', '/projects', body, const Duration(minutes: 10)));
    return (d['id'] as String, _map(d['project']));
  }

  @override
  Future<(String, Map<String, dynamic>)> openProject(String path) async {
    // an old project takes its recording inside the first time it is opened
    final d = _map(await _send('POST', '/projects/open', {'path': path}, const Duration(minutes: 10)));
    return (d['id'] as String, _map(d['project']));
  }

  @override
  Future<Map<String, dynamic>> edit(String id, int revision, Map<String, dynamic> op) async =>
      _map(await _send('POST', '/projects/$id/edit', {'revision': revision, ...op}));

  @override
  Future<Map<String, dynamic>> importLabels(String id, String path) async =>
      _map(await _send('POST', '/projects/$id/labels', {'path': path}));

  @override
  Future<List<Map<String, dynamic>>> naming(String id) async =>
      [for (final n in await _send('GET', '/projects/$id/naming') as List) _map(n)];

  @override
  Future<Map<String, dynamic>> tagSuggestions(String id) async => _map(await _send('GET', '/projects/$id/tags/suggestions'));

  @override
  Future<Map<String, dynamic>> overview(String id) async =>
      _map(await _send('GET', '/projects/$id/audio/overview', null, const Duration(minutes: 10)));

  @override
  Future<List<String>> playable(String id) async =>
      [for (final f in _map(await _send('GET', '/projects/$id/audio/playable', null, const Duration(minutes: 20)))['files'] as List) '$f'];

  @override
  Future<Map<String, dynamic>> people(String query, String? library) async {
    final q = Uri(queryParameters: {'q': query, if (library != null && library.isNotEmpty) 'library': library}).query;
    return _map(await _send('GET', '/people?$q', null, const Duration(minutes: 2)));
  }

  @override
  Future<Map<String, dynamic>> exportPlan(String id, String destination, Map<String, dynamic> options) async =>
      _map(await _send('POST', '/projects/$id/export', {'destination': destination, 'options': options, 'dry_run': true}));

  @override
  Future<String> startExport(String id, String destination, Map<String, dynamic> options, Map<String, String> decisions) async {
    final d = _map(await _send('POST', '/projects/$id/export',
        {'destination': destination, 'options': options, 'dry_run': false, 'decisions': decisions}));
    return d['job'] as String;
  }

  @override
  Future<String> startAutoCuts(String id, {String? score, bool replace = false}) async {
    final d = _map(await _send('POST', '/projects/$id/auto', {'score': ?score, 'replace': replace}, const Duration(minutes: 2)));
    return d['job'] as String;
  }

  @override
  Future<Map<String, dynamic>> score(String id) async =>
      _map(await _send('GET', '/projects/$id/score', null, const Duration(minutes: 2)));

  @override
  Future<Map<String, dynamic>> setScore(String id, String path) async =>
      _map(await _send('POST', '/projects/$id/score', {'path': path}, const Duration(minutes: 2)));

  @override
  Future<Map<String, dynamic>> correctBar(String id, Map<String, dynamic> correction) async =>
      _map(await _send('POST', '/projects/$id/score/bars', correction));

  @override
  Future<String> startFollow(String id) async => _map(await _send('POST', '/projects/$id/follow'))['job'] as String;

  @override
  Future<Map<String, dynamic>> job(String jobId) async => _map(await _send('GET', '/jobs/$jobId'));

  @override
  Future<void> cancelJob(String jobId) async => _send('DELETE', '/jobs/$jobId');

  @override
  Future<Map<String, dynamic>> inspect(List<String> audio, String? library) async => _map(await _send(
      'POST', '/inspect', {'audio': audio, if (library != null && library.isNotEmpty) 'library': library},
      const Duration(minutes: 2)));

  @override
  Future<Map<String, dynamic>> setCover(String id, String? path) async =>
      _map(await _send('POST', '/projects/$id/cover', {'path': path}));

  @override
  Future<List<String>> complete(String kind, String text, String? library) async {
    final q = Uri(queryParameters: {'kind': kind, 'q': text, if (library != null && library.isNotEmpty) 'library': library}).query;
    final d = _map(await _send('GET', '/complete?$q', null, const Duration(minutes: 2)));
    return [for (final m in d['matches'] as List) '$m'];
  }

  @override
  Future<void> shutdown() async {
    try {
      await _send('POST', '/shutdown', null, const Duration(seconds: 2));
    } on EngineError {
      // already gone
    }
  }
}

/// Starts the engine when it is not running: `<engine>/.venv/Scripts/pythonw.exe -m caesura_engine serve` (no
/// console window), with this app as its parent and its output in `<engine>/logs/engine.log`. The app stops it
/// when it closes ([shutdownIfStarted]); if the app ends abruptly, the engine notices and stops by itself.
class EngineLauncher {
  EngineLauncher(this.api);
  final EngineApi api;

  /// Whether this app run started the engine (then it also stops it).
  static bool startedByApp = false;

  static Future<void> shutdownIfStarted(EngineApi api) async {
    if (startedByApp) await api.shutdown();
  }

  /// The engine folder: the one given in Settings, else found next to the app (searching up from the current
  /// folder and from the app's own folder, for `engine/caesura_engine`).
  static String? findEngineFolder([String? configured]) {
    bool ok(String d) => Directory('$d${Platform.pathSeparator}caesura_engine').existsSync();
    if (configured != null && configured.isNotEmpty && ok(configured)) return configured;
    for (final start in [Directory.current, File(Platform.resolvedExecutable).parent]) {
      var dir = start.absolute;
      for (var i = 0; i < 8; i++) {
        final candidate = '${dir.path}${Platform.pathSeparator}engine';
        if (ok(candidate)) return candidate;
        if (dir.parent.path == dir.path) break;
        dir = dir.parent;
      }
    }
    return null;
  }

  Future<bool> isRunning() async {
    try {
      await api.health();
      return true;
    } on EngineError {
      return false;
    }
  }

  /// Makes sure the engine answers; starts it if needed. Returns null when it runs, else an error text.
  Future<String?> ensure(String? configuredFolder) async {
    if (await isRunning()) return null;
    final folder = findEngineFolder(configuredFolder);
    if (folder == null) return 'engine_not_found';
    final sep = Platform.pathSeparator;
    final python = Platform.isWindows ? '$folder\\.venv\\Scripts\\pythonw.exe' : '$folder/.venv/bin/python';
    if (!File(python).existsSync()) return 'engine_venv_missing';
    await Process.start(python, ['-m', 'caesura_engine', 'serve', '--parent', '$pid', '--log', '$folder${sep}logs${sep}engine.log'],
        workingDirectory: folder, mode: ProcessStartMode.detached);
    startedByApp = true;
    for (var i = 0; i < 60; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 250));
      if (await isRunning()) return null;
    }
    return 'engine_did_not_start';
  }
}
