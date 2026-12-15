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
  Future<(String, Map<String, dynamic>)> openProject(String folder);
  Future<Map<String, dynamic>> edit(String id, int revision, Map<String, dynamic> op);
  Future<Map<String, dynamic>> importLabels(String id, String path);
  Future<List<Map<String, dynamic>>> naming(String id);
  Future<Map<String, dynamic>> tagSuggestions(String id);
  Future<Map<String, dynamic>> overview(String id);
  Future<Map<String, dynamic>> people(String query, String? library);
  Future<Map<String, dynamic>> exportPlan(String id, String destination, Map<String, dynamic> options);
  Future<String> startExport(String id, String destination, Map<String, dynamic> options, Map<String, String> decisions);
  Future<Map<String, dynamic>> job(String jobId);
  Future<void> cancelJob(String jobId);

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
  Future<(String, Map<String, dynamic>)> openProject(String folder) async {
    final d = _map(await _send('POST', '/projects/open', {'folder': folder}));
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
  Future<Map<String, dynamic>> job(String jobId) async => _map(await _send('GET', '/jobs/$jobId'));

  @override
  Future<void> cancelJob(String jobId) async => _send('DELETE', '/jobs/$jobId');
}

/// Starts the engine when it is not running: `<engine>/.venv/Scripts/python.exe -m caesura_engine serve`, with this
/// app as its parent (the engine stops by itself when the app closes).
class EngineLauncher {
  EngineLauncher(this.api);
  final EngineApi api;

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
    final python = Platform.isWindows ? '$folder\\.venv\\Scripts\\python.exe' : '$folder/.venv/bin/python';
    if (!File(python).existsSync()) return 'engine_venv_missing';
    await Process.start(python, ['-m', 'caesura_engine', 'serve', '--parent', '$pid'],
        workingDirectory: folder, mode: ProcessStartMode.detached);
    for (var i = 0; i < 60; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 250));
      if (await isRunning()) return null;
    }
    return 'engine_did_not_start';
  }
}
