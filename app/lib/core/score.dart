import 'dart:math' as math;

/// How the score goes with the recording: the bar and the line inside it, the bar alone, only the page, or not at all.
enum ScoreFollow { note, bar, page, off }

/// A bar of the full score: when it sounds and where it is on its page (shares of the page's size).
class ScoreBar {
  ScoreBar(List<dynamic> raw)
      : time = (raw[0] as num?)?.toDouble(),
        page = (raw[1] as num).toInt(),
        left = (raw[2] as num).toDouble(),
        top = (raw[3] as num).toDouble(),
        right = (raw[4] as num).toDouble(),
        bottom = (raw[5] as num).toDouble(),
        corrected = raw.length > 6 && raw[6] == 1;
  final double? time; // null: the app did not hear it in the recording
  final double left, top, right, bottom;
  final int page; // from 1
  final bool corrected; // its time was set by hand

  bool holds(double x, double y) => x >= left && x <= right && y >= top - 0.02 && y <= bottom + 0.02;
}

/// A moment of the recording on the score: a bar and how much of it has sounded (0 to 1).
typedef ScorePlace = ({ScoreBar bar, double share});

/// The full score of the project: its pages and, once the recording has been followed on it, its bars in time.
class ScoreData {
  ScoreData(Map<String, dynamic> json)
      : pages = (json['pages'] as num).toInt(),
        edits = (json['edits'] as num?)?.toInt() ?? 0,
        bars = [for (final b in json['bars'] as List? ?? const []) ScoreBar(b as List)] {
    heard = [for (final b in bars) if (b.time != null) b];
  }
  final int pages;
  final int edits; // corrections made by hand
  final List<ScoreBar> bars;
  late final List<ScoreBar> heard; // those with a time, in order

  bool get followed => heard.isNotEmpty;

  double _end(int i) => i + 1 < heard.length ? heard[i + 1].time! : heard[i].time! + 2;

  ScorePlace? at(double time) {
    if (heard.isEmpty) return null;
    var low = 0, high = heard.length - 1;
    while (low < high) {
      final mid = (low + high + 1) ~/ 2;
      heard[mid].time! <= time + 1e-6 ? low = mid : high = mid - 1;
    }
    final bar = heard[low];
    return (bar: bar, share: ((time - bar.time!) / math.max(0.01, _end(low) - bar.time!)).clamp(0.0, 1.0));
  }

  List<ScoreBar> on(int page) => [for (final b in bars) if (b.page == page) b];

  ScoreBar? barAt(int page, double x, double y) => bars.where((b) => b.page == page && b.holds(x, y)).firstOrNull;

  /// The moment of a point of a page, or null away from the bars that sound.
  double? timeOf(int page, double x, double y) {
    final i = heard.indexWhere((b) => b.page == page && b.holds(x, y));
    if (i < 0) return null;
    final b = heard[i];
    return b.time! + (x - b.left) / math.max(1e-6, b.right - b.left) * (_end(i) - b.time!);
  }
}
