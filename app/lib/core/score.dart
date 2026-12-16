import 'dart:math' as math;

/// A bar of the full score: when it sounds and where it is on its page (shares of the page's size).
class ScoreBar {
  ScoreBar(List<dynamic> raw)
      : time = (raw[0] as num).toDouble(),
        page = (raw[1] as num).toInt(),
        left = (raw[2] as num).toDouble(),
        top = (raw[3] as num).toDouble(),
        right = (raw[4] as num).toDouble(),
        bottom = (raw[5] as num).toDouble();
  final double time, left, top, right, bottom;
  final int page; // from 1
}

/// A moment of the recording on the score: a bar and how much of it has sounded (0 to 1).
typedef ScorePlace = ({ScoreBar bar, double share});

/// The full score of the project: its pages and, once the recording has been followed on it, its bars in time.
class ScoreData {
  ScoreData(Map<String, dynamic> json)
      : pages = (json['pages'] as num).toInt(),
        bars = [for (final b in json['bars'] as List? ?? const []) ScoreBar(b as List)];
  final int pages;
  final List<ScoreBar> bars;

  bool get followed => bars.isNotEmpty;

  int _indexAt(double time) {
    var low = 0, high = bars.length - 1;
    while (low < high) {
      final mid = (low + high + 1) ~/ 2;
      bars[mid].time <= time + 1e-6 ? low = mid : high = mid - 1;
    }
    return low;
  }

  ScorePlace? at(double time) {
    if (bars.isEmpty) return null;
    final i = _indexAt(time);
    final bar = bars[i];
    final end = i + 1 < bars.length ? bars[i + 1].time : bar.time + 2;
    return (bar: bar, share: ((time - bar.time) / math.max(0.01, end - bar.time)).clamp(0.0, 1.0));
  }

  /// The moment of a point of a page, or null away from the bars.
  double? timeOf(int page, double x, double y) {
    for (final (i, b) in bars.indexed) {
      if (b.page != page || x < b.left || x > b.right || y < b.top - 0.02 || y > b.bottom + 0.02) continue;
      final end = i + 1 < bars.length ? bars[i + 1].time : b.time;
      return b.time + (x - b.left) / math.max(1e-6, b.right - b.left) * (end - b.time);
    }
    return null;
  }
}
