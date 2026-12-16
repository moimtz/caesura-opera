import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';

import 'engine.dart';
import 'player.dart';
import 'project.dart';
import 'score.dart';

/// State of the opera screen: the open project, its names, the selection, the playback and the edits.
/// Every change of the project is an edit sent to the engine, which answers with the new project.
class OperaController extends ChangeNotifier {
  OperaController(this.engine, this.player) {
    _subs.add(player.positions.listen((t) {
      position = t;
      _selectPlaying();
      // while playing, the view turns the page when the cursor leaves it (as in Audacity)
      if (player.playing && viewSpan != null && (t > viewStart + viewSpan! || t < viewStart)) {
        viewStart = _clampStart(t - viewSpan! * 0.02);
      }
      notifyListeners();
    }));
    _subs.add(player.playingChanges.listen((_) => notifyListeners()));
  }

  final EngineApi engine;
  final TimelinePlayer player;
  final _subs = <StreamSubscription>[];

  String? projectId;
  String? path; // the project file (.csra)
  ProjectView? project;
  Map<String, Map<String, dynamic>> names = {}; // section id -> {title, path, track, warnings}
  Map<String, dynamic>? overview;
  String? selectedId;
  double position = 0;
  bool busy = false;
  String? error; // last error, shown in a bar until dismissed
  bool engineLost = false; // the engine stopped answering: the screen starts it again and reopens the project

  // ------------------------------------------------------------------ the score
  ScoreData? score; // null: none, or not loaded yet
  String? scoreProblem; // why the score cannot be shown
  Map<String, dynamic>? followJob; // the following under way: {id, progress, message}
  Timer? _followPoll;

  Map? get _scoreInput => project?.json['inputs']['score'] as Map?;
  String? get scorePath => _scoreInput?['path'] as String?;
  String scorePageUrl(int page) => engine.scorePageUrl(projectId!, page, '${_scoreInput?['sha256']}'.substring(0, 8));

  /// The page that sounds at the cursor; without the bars, the one where its section begins.
  int get scorePage =>
      score?.at(position)?.bar.page ?? (project?.at(position)?.json['score_ref']?['page'] as num?)?.toInt() ?? 1;

  /// Grows each time the cursor is moved by the user (not by the playback): the score goes back to following it.
  int jumps = 0;

  Future<void> _loadScore() async {
    final id = projectId;
    score = null;
    scoreProblem = null;
    if (scorePath == null) return notifyListeners();
    try {
      final found = ScoreData(await engine.score(id!));
      if (projectId == id) {
        score = found;
        if (!found.followed) unawaited(_followScore());
      }
    } on EngineError catch (e) {
      if (e.code == 'unreachable') return _fail(e);
      if (projectId == id) scoreProblem = e.message;
    }
    notifyListeners();
  }

  Future<void> setScore(String path) async {
    await _guard(() async => project = ProjectView(await engine.setScore(projectId!, path)));
    if (error == null) await _loadScore();
  }

  /// Finds which bar of the score sounds at each moment, by itself, the first time that a project with a score is open.
  Future<void> _followScore() async {
    final id = projectId;
    if (id == null || followJob != null || score == null || score!.followed) return;
    try {
      final job = await engine.startFollow(id);
      if (projectId != id) return;
      followJob = {'id': job, 'progress': 0.0, 'message': ''};
      _followPoll?.cancel();
      _followPoll = Timer.periodic(const Duration(milliseconds: 500), (_) => _askFollow(job));
    } on EngineError catch (e) {
      if (!e.isConflict) return _fail(e);
      // another analysis is under way: when it ends
      _followPoll?.cancel();
      _followPoll = Timer(const Duration(seconds: 5), _followScore);
    }
    notifyListeners();
  }

  /// Corrects a bar of the score on its page; false if it cannot be done (the reason is shown).
  Future<bool> correctBar(Map<String, dynamic> correction) async {
    await _guard(() async => score = ScoreData({'pages': score!.pages, ...await engine.correctBar(projectId!, correction)}));
    return error == null;
  }

  Future<void> _askFollow(String id) async {
    try {
      final j = await engine.job(id);
      if (followJob?['id'] != id) return;
      if (['done', 'error', 'cancelled'].contains(j['status'])) {
        _endFollow();
        if (j['status'] == 'error') error = '${j['error']}';
        if (j['status'] == 'done') {
          await _loadScore();
        }
      } else {
        followJob = {...j, 'id': id};
      }
      notifyListeners();
    } on EngineError catch (e) {
      _endFollow();
      _fail(e);
    }
  }

  void _endFollow() {
    _followPoll?.cancel();
    followJob = null;
  }

  Future<void> cancelFollow() async {
    final id = followJob?['id'] as String?;
    if (id != null) await engine.cancelJob(id).catchError((_) {});
  }

  // ------------------------------------------------------------------ the visible part of the audio
  /// First second shown in the main view, and how many seconds it shows (null until the view has a width: then
  /// the whole work is fitted to it). The view never moves or zooms by itself when cutting.
  double viewStart = 0;
  double? viewSpan;
  double viewWidth = 0; // pixels, set by the main view
  static const minSpan = 1.0; // seconds: the closest zoom

  double get pxPerSec => viewSpan == null || viewSpan == 0 ? 0 : viewWidth / viewSpan!;
  double get _total => project?.duration ?? 0;

  double _clampStart(double start) => start.clamp(0.0, math.max(0.0, _total - (viewSpan ?? _total)));

  void setViewWidth(double width) {
    viewWidth = width;
    if (viewSpan == null && _total > 0 && width > 0) viewSpan = _total; // first load: the whole work
  }

  void fitAll() {
    viewStart = 0;
    viewSpan = _total;
    notifyListeners();
  }

  /// Zooms by `factor` (>1 closer) keeping the time under the mouse (`anchor`) where it is.
  void zoom(double factor, {double? anchor}) {
    if (viewSpan == null) return;
    final at = anchor ?? position;
    final newSpan = (viewSpan! / factor).clamp(minSpan, math.max(minSpan, _total)).toDouble();
    final ratio = viewSpan! == 0 ? 0.5 : (at - viewStart) / viewSpan!;
    viewSpan = newSpan;
    viewStart = _clampStart(at - ratio * newSpan);
    notifyListeners();
  }

  void pan(double seconds) {
    viewStart = _clampStart(viewStart + seconds);
    notifyListeners();
  }

  /// Ctrl+E: the selected section fills the view (with a small margin).
  void zoomToSection() {
    final s = selected;
    if (s == null) return;
    final margin = s.duration * 0.05;
    viewSpan = (s.duration + 2 * margin).clamp(minSpan, math.max(minSpan, _total)).toDouble();
    viewStart = _clampStart(s.start - margin);
    notifyListeners();
  }

  /// Scrolls (without zooming) so that `t` is in view.
  void ensureVisible(double t) {
    if (viewSpan == null) return;
    if (t < viewStart || t > viewStart + viewSpan!) viewStart = _clampStart(t - viewSpan! * 0.1);
  }

  bool get isOpen => project != null;
  bool get hasCover => project?.json['inputs']['cover'] != null;
  String? get coverUrl => hasCover ? engine.coverUrl(projectId!, project!.revision) : null;
  bool get playing => player.playing;
  SectionRef? get selected => project?.byId(selectedId);

  // ------------------------------------------------------------------ the section of the cursor
  bool Function()? typing; // set by the screen: whether the user is writing in a box
  bool draggingCut = false;

  /// The selected section is the one of the cursor, except while the user writes in its fields or drags its cuts. A
  /// player may tell a moment a little before the one it was sent to, and the end of a section is still its own.
  void _selectPlaying() {
    if (draggingCut || (typing?.call() ?? false)) return;
    final now = selected;
    if (now != null && position >= now.start - 0.3 && position <= now.end + 0.001) return;
    selectedId = project?.at(position)?.id ?? selectedId;
  }

  // ------------------------------------------------------------------ open / create
  Future<void> _load(String id, Map<String, dynamic> json, String projectPath) async {
    projectId = id;
    path = projectPath;
    project = ProjectView(json);
    selectedId = project!.sections.firstOrNull?.id;
    position = selected?.start ?? 0;
    overview = null;
    unawaited(cancelFollow()); // of the project that was open
    _endFollow();
    _playedFrom = position;
    viewStart = 0;
    viewSpan = viewWidth > 0 ? project!.duration : null;
    await _refreshNames();
    notifyListeners();
    unawaited(_loadSound());
    unawaited(_loadOverview());
    unawaited(_loadScore());
  }

  bool soundReady = false; // false while the recording is converted to something that the player opens

  Future<void> _loadSound() async {
    final id = projectId;
    soundReady = false;
    player.load(const []);
    try {
      final files = await engine.playable(id!);
      if (projectId != id) return;
      player.load([for (final (i, f) in project!.audio.indexed) {...f, 'path': files[i]}]);
      await player.seek(position);
      soundReady = true;
      notifyListeners();
    } on EngineError catch (e) {
      _fail(e);
    } on Exception catch (e) {
      error = '$e';
      notifyListeners();
    }
  }

  Future<void> _loadOverview() async {
    try {
      overview = await engine.overview(projectId!);
      notifyListeners();
    } on EngineError catch (e) {
      _fail(e);
    }
  }

  Future<void> open(String projectPath) => _guard(() async {
        final (id, json) = await engine.openProject(projectPath);
        await _load(id, json, projectPath);
      });

  Future<void> create(Map<String, dynamic> body) => _guard(() async {
        final (id, json) = await engine.createProject(body);
        await _load(id, json, body['path'] as String);
      });

  /// Reads the project again after the engine has changed it (automatic cuts).
  Future<void> reload() => _guard(() async {
        final (_, json) = await engine.openProject(path!);
        project = ProjectView(json);
        selectedId = project!.sections.firstOrNull?.id;
        _selectPlaying();
        await _refreshNames();
        unawaited(_loadScore());
      });

  void close() {
    unawaited(cancelFollow());
    _endFollow();
    score = null;
    scoreProblem = null;
    unawaited(player.pause());
    projectId = path = selectedId = null;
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
        final (_, json) = await engine.openProject(path!);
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
  Future<void> splitAtCursor() => cutAt(position);

  /// Cuts the section that sounds at a moment. `snap`: at the pause beside it, for a cut made on the score.
  Future<void> cutAt(double time, {bool snap = false}) async {
    final s = project?.at(time);
    if (s == null) return;
    final before = {for (final x in project!.sections) x.id};
    if (await edit({'op': 'split', 'section': s.id, 'time': time, if (snap) 'snap': true})) {
      selectedId = project!.sections.firstWhere((x) => !before.contains(x.id), orElse: () => s).id;
      notifyListeners();
    }
  }

  Future<void> mergeNext(String id) => edit({'op': 'merge_next', 'section': id});
  Future<void> newAct(String id) => edit({'op': 'new_act', 'section': id});
  Future<void> moveCut(String id, String edge, double time, {bool snap = false}) =>
      edit({'op': 'move_cut', 'section': id, 'edge': edge, 'time': time, if (snap) 'snap': true});
  Future<void> setNumber(String id, String? label) => edit({'op': 'set_number', 'section': id, 'label': label});
  Future<void> setSection(String id, Map<String, dynamic> fields) => edit({'op': 'set_section', 'section': id, 'fields': fields});
  Future<void> setWork(Map<String, dynamic> fields) => edit({'op': 'set_work', 'fields': fields});
  Future<void> setCast(List<Map<String, dynamic>> cast) => edit({'op': 'set_cast', 'cast': cast});
  Future<void> setSingers(String id, List<String> names) => edit({'op': 'set_singers', 'section': id, 'names': names});

  Future<void> setCover(String? path) => _guard(() async {
        project = ProjectView(await engine.setCover(projectId!, path));
      });

  Future<void> importLabels(String path) => _guard(() async {
        project = ProjectView(await engine.importLabels(projectId!, path));
        selectedId = project!.sections.firstOrNull?.id;
        await _refreshNames();
      });

  // ------------------------------------------------------------------ selection and playback
  /// Chooses a section: the cursor goes to its start (`seek`) and it fills the view (`fit`).
  void select(String id, {bool seek = true, bool fit = false}) {
    selectedId = id;
    final s = project?.byId(id);
    if (s != null) {
      fit ? zoomToSection() : ensureVisible(s.start);
      if (seek) unawaited(seekTo(s.start));
    }
    notifyListeners();
  }

  Future<void> seekTo(double t) async {
    final total = project?.duration ?? 0;
    position = t.clamp(0, total);
    jumps++;
    if (player.playing) _playedFrom = position;
    _selectPlaying();
    notifyListeners();
    try {
      await player.seek(position);
    } on Exception catch (e) {
      error = '$e';
      notifyListeners();
    }
  }

  double _playedFrom = 0; // where the playback began: Stop goes back there

  /// Stops and goes back to where the playback began, so that Play repeats the same (Pause goes on from where it was).
  Future<void> stop() async {
    try {
      await player.pause();
    } on Exception catch (e) {
      error = '$e';
    }
    ensureVisible(_playedFrom);
    await seekTo(_playedFrom);
  }

  Future<void> togglePlay() async {
    if (!soundReady) return;
    if (!player.playing) _playedFrom = position;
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
    ensureVisible(target);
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
    if (e.code == 'unreachable' || e.code == 'timeout') {
      engineLost = true;
      error = null;
      notifyListeners();
      return;
    }
    error = e.isConflict ? 'The project changed elsewhere: it was reloaded. Repeat the last change.' : e.message;
    notifyListeners();
  }

  void dismissError() {
    error = null;
    notifyListeners();
  }

  @override
  void dispose() {
    _followPoll?.cancel();
    for (final s in _subs) {
      s.cancel();
    }
    player.dispose();
    super.dispose();
  }
}
