import 'dart:async';

import 'package:audioplayers/audioplayers.dart';

/// Plays the work timeline: the project's audio files one after the other. An interface, so tests use a fake.
abstract class TimelinePlayer {
  /// Current position on the work timeline, in seconds.
  Stream<double> get positions;
  Stream<bool> get playingChanges;
  double get position;
  bool get playing;
  void load(List<Map<String, dynamic>> files);
  Future<void> seek(double time);
  Future<void> play();
  Future<void> pause();
  Future<void> dispose();
}

class AudioTimelinePlayer implements TimelinePlayer {
  AudioTimelinePlayer() {
    _subs.add(_player.onPositionChanged.listen((p) => _emit(_offset + p.inMicroseconds / 1e6)));
    _subs.add(_player.onPlayerComplete.listen((_) => _next()));
  }

  final _player = AudioPlayer();
  final _subs = <StreamSubscription>[];
  final _positions = StreamController<double>.broadcast();
  final _playing = StreamController<bool>.broadcast();
  List<({String path, double offset, double duration})> _files = [];
  int _current = -1;
  double _offset = 0;
  double _position = 0;
  bool _isPlaying = false;

  @override
  Stream<double> get positions => _positions.stream;
  @override
  Stream<bool> get playingChanges => _playing.stream;
  @override
  double get position => _position;
  @override
  bool get playing => _isPlaying;

  void _emit(double t) {
    _position = t;
    _positions.add(t);
  }

  void _setPlaying(bool p) {
    _isPlaying = p;
    _playing.add(p);
  }

  @override
  void load(List<Map<String, dynamic>> files) {
    var offset = 0.0;
    _files = [
      for (final f in files)
        (
          path: f['path'] as String,
          offset: offset = (f['offset'] as num?)?.toDouble() ?? offset,
          duration: (f['duration'] as num).toDouble(),
        ),
    ];
    _current = -1;
  }

  int _fileAt(double t) {
    for (var i = 0; i < _files.length; i++) {
      if (t < _files[i].offset + _files[i].duration) return i;
    }
    return _files.length - 1;
  }

  Future<void> _open(int i) async {
    if (i == _current) return;
    _current = i;
    _offset = _files[i].offset;
    await _player.setSource(DeviceFileSource(_files[i].path));
  }

  @override
  Future<void> seek(double time) async {
    if (_files.isEmpty) return;
    final i = _fileAt(time.clamp(0, double.infinity));
    await _open(i);
    final local = (time - _files[i].offset).clamp(0.0, _files[i].duration);
    await _player.seek(Duration(microseconds: (local * 1e6).round()));
    _emit(_files[i].offset + local);
  }

  @override
  Future<void> play() async {
    if (_files.isEmpty) return;
    if (_current < 0) await seek(_position);
    await _player.resume();
    _setPlaying(true);
  }

  @override
  Future<void> pause() async {
    await _player.pause();
    _setPlaying(false);
  }

  Future<void> _next() async {
    if (_current + 1 < _files.length) {
      await _open(_current + 1);
      await _player.resume();
    } else {
      _setPlaying(false);
    }
  }

  @override
  Future<void> dispose() async {
    for (final s in _subs) {
      await s.cancel();
    }
    await _player.dispose();
    await _positions.close();
    await _playing.close();
  }
}
