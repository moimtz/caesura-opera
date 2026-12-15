import 'dart:async';

import 'package:flutter/foundation.dart';

import 'engine.dart';
import 'player.dart';
import 'project.dart';

/// State of the opera screen: the open project, its names, the selection, the playback and the edits.
/// Every change of the project is an edit sent to the engine, which answers with the new project.
class OperaController extends ChangeNotifier {
  OperaController(this.engine, this.player) {
    _subs.add(player.positions.listen((t) {
      position = t;
      notifyListeners();
    }));
    _subs.add(player.playingChanges.listen((_) => notifyListeners()));
  }

  final EngineApi engine;
  final TimelinePlayer player;
  final _subs = <StreamSubscription>[];

  String? projectId;
  String? folder;
  ProjectView? project;
  Map<String, Map<String, dynamic>> names = {}; // section id -> {title, path, track, warnings}
  Map<String, dynamic>? overview;
  String? selectedId;
  double position = 0;
  bool busy = false;
  String? error; // last error, shown in a bar until dismissed

  bool get isOpen => project != null;
  bool get playing => player.playing;
  SectionRef? get selected => project?.byId(selectedId);

  // ------------------------------------------------------------------ open / create
  Future<void> _load(String id, Map<String, dynamic> json, String projectFolder) async {
    projectId = id;
    folder = projectFolder;
    project = ProjectView(json);
    player.load(project!.audio);
    selectedId = project!.sections.firstOrNull?.id;
    position = selected?.start ?? 0;
    overview = null;
    await _refreshNames();
    notifyListeners();
    unawaited(_loadOverview());
  }

  Future<void> _loadOverview() async {
    try {
      overview = await engine.overview(projectId!);
      notifyListeners();
    } on EngineError catch (e) {
      _fail(e);
    }
  }

  Future<void> open(String projectFolder) => _guard(() async {
        final (id, json) = await engine.openProject(projectFolder);
        await _load(id, json, projectFolder);
      });

  Future<void> create(Map<String, dynamic> body) => _guard(() async {
        final (id, json) = await engine.createProject(body);
        await _load(id, json, body['folder'] as String);
      });

  void close() {
    unawaited(player.pause());
    projectId = folder = selectedId = null;
    project = null;
    names = {};
    overview = null;
    notifyListeners();
  }

  // ------------------------------------------------------------------ edits
  Future<void> _refreshNames() async {
    final list = await engine.naming(projectId!);
    names = {for (final n in list) n['section'] as String: n};
  }

  /// Sends one edit; on a conflict (someone else saved) reloads the project and tells the user.
  Future<bool> edit(Map<String, dynamic> op) async {
    if (projectId == null) return false;
    var ok = false;
    await _guard(() async {
      try {
        project = ProjectView(await engine.edit(projectId!, project!.revision, op));
        ok = true;
      } on EngineError catch (e) {
        if (!e.isConflict) rethrow;
        final (_, json) = await engine.openProject(folder!);
        project = ProjectView(json);
        rethrow;
      } finally {
        if (project != null && project!.byId(selectedId) == null) selectedId = project!.sections.firstOrNull?.id;
        await _refreshNames();
      }
    });
    return ok;
  }

  Future<void> startManual() => edit({'op': 'start_manual'});

  /// M: cuts the section under the cursor at the cursor; selects the new second part.
  Future<void> splitAtCursor() async {
    final s = project?.at(position);
    if (s == null) return;
    final before = {for (final x in project!.sections) x.id};
    if (await edit({'op': 'split', 'section': s.id, 'time': position})) {
      selectedId = project!.sections.firstWhere((x) => !before.contains(x.id), orElse: () => s).id;
      notifyListeners();
    }
  }

  Future<void> mergeNext(String id) => edit({'op': 'merge_next', 'section': id});
  Future<void> newAct(String id) => edit({'op': 'new_act', 'section': id});
  Future<void> moveCut(String id, String edge, double time) => edit({'op': 'move_cut', 'section': id, 'edge': edge, 'time': time});
  Future<void> setNumber(String id, String? label) => edit({'op': 'set_number', 'section': id, 'label': label});
  Future<void> setSection(String id, Map<String, dynamic> fields) => edit({'op': 'set_section', 'section': id, 'fields': fields});
  Future<void> setWork(Map<String, dynamic> fields) => edit({'op': 'set_work', 'fields': fields});
  Future<void> setCast(List<Map<String, dynamic>> cast) => edit({'op': 'set_cast', 'cast': cast});

  Future<void> importLabels(String path) => _guard(() async {
        project = ProjectView(await engine.importLabels(projectId!, path));
        selectedId = project!.sections.firstOrNull?.id;
        await _refreshNames();
      });

  // ------------------------------------------------------------------ selection and playback
  void select(String id, {bool seek = true}) {
    selectedId = id;
    if (seek) {
      final s = project?.byId(id);
      if (s != null) unawaited(seekTo(s.start));
    }
    notifyListeners();
  }

  Future<void> seekTo(double t) async {
    final total = project?.duration ?? 0;
    position = t.clamp(0, total);
    notifyListeners();
    try {
      await player.seek(position);
    } on Exception catch (e) {
      error = '$e';
      notifyListeners();
    }
  }

  Future<void> togglePlay() async {
    try {
      player.playing ? await player.pause() : await player.play();
    } on Exception catch (e) {
      error = '$e';
    }
    notifyListeners();
  }

  /// [ and ]: jumps to the previous or next cut and selects that section.
  void jumpCut(int direction) {
    final p = project;
    if (p == null || p.sections.isEmpty) return;
    final starts = [for (final s in p.sections) s.start];
    double? target;
    if (direction > 0) {
      target = starts.where((t) => t > position + 0.05).firstOrNull;
    } else {
      target = starts.reversed.where((t) => t < position - 0.5).firstOrNull ?? 0;
    }
    if (target == null) return;
    final s = p.at(target);
    if (s != null) selectedId = s.id;
    unawaited(seekTo(target));
  }

  // ------------------------------------------------------------------ errors
  Future<void> _guard(Future<void> Function() body) async {
    busy = true;
    error = null;
    notifyListeners();
    try {
      await body();
    } on EngineError catch (e) {
      _fail(e);
    } finally {
      busy = false;
      notifyListeners();
    }
  }

  void _fail(EngineError e) {
    error = e.isConflict ? 'The project changed elsewhere: it was reloaded. Repeat the last change.' : e.message;
    notifyListeners();
  }

  void dismissError() {
    error = null;
    notifyListeners();
  }

  @override
  void dispose() {
    for (final s in _subs) {
      s.cancel();
    }
    player.dispose();
    super.dispose();
  }
}
