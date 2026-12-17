/// Read-only helpers over the project JSON (shared/contracts/project.schema.json). The app never changes the
/// project itself: it asks the engine for an edit and gets the new project back.
library;

/// The plain value of a {value, source, confidence} object.
dynamic v(dynamic field) => field is Map && field.containsKey('source') ? field['value'] : field;

String? sourceOf(dynamic field) => field is Map ? field['source'] as String? : null;

/// One section with where it sits.
class SectionRef {
  SectionRef(this.act, this.numberLabel, this.json);
  final int act;
  final String? numberLabel;
  final Map<String, dynamic> json;

  String get id => json['id'] as String;
  double get start => (v(json['start']) as num).toDouble();
  double get end => (v(json['end']) as num).toDouble();
  double get duration => end - start;
  String get kind => (v(json['kind']) as String?) ?? 'other';
  String get incipit => (v(json['incipit']) as String?) ?? '';
  String? get tempo => v(json['tempo_marking']) as String?;
  String? get titleOverride => v(json['title']) as String?;
  List<String> get characters => [for (final c in (v(json['characters']) as List?) ?? const []) '$c'];
  /// The rules that speak for an automatic cut, and how often each one is right; none if it was moved by hand.
  List<(String, double)> get why => [
        for (final w in ((json['start'] as Map?)?['why'] as List?) ?? const []) ('${w['rule']}', (w['share'] as num).toDouble()),
      ];
  bool get hasManualEdits => ['kind', 'incipit', 'start', 'end', 'title'].any((k) => sourceOf(json[k]) == 'manual');
}

class ProjectView {
  ProjectView(this.json)
      : sections = [
          for (final a in (json['acts'] as List).cast<Map<String, dynamic>>())
            for (final n in (a['numbers'] as List).cast<Map<String, dynamic>>())
              for (final s in (n['sections'] as List).cast<Map<String, dynamic>>())
                SectionRef(a['index'] as int, v(n['label']) as String?, s),
        ];

  final Map<String, dynamic> json;
  final List<SectionRef> sections;

  int get revision => (json['revision'] as int?) ?? 0;
  String get title => (v(json['work']['title']) as String?) ?? '';
  String get composer => (v(json['work']['composer']) as String?) ?? '';
  String get language => json['work']['language'] as String? ?? 'it'; // sung
  List<Map<String, dynamic>> get audio => (json['inputs']['audio'] as List).cast<Map<String, dynamic>>();
  List<Map<String, dynamic>> get cast => (json['cast'] as List).cast<Map<String, dynamic>>();
  Map<String, dynamic> get tags => ((json['tags'] as Map?) ?? const {}).cast<String, dynamic>();
  Map<String, dynamic> get naming => ((json['naming'] as Map?) ?? const {}).cast<String, dynamic>();
  Map<String, dynamic> get export => ((json['export'] as Map?) ?? const {}).cast<String, dynamic>();

  double get duration {
    var t = 0.0;
    for (final f in audio) {
      t = ((f['offset'] as num?)?.toDouble() ?? t) + (f['duration'] as num).toDouble();
    }
    return t;
  }

  SectionRef? byId(String? id) => sections.where((s) => s.id == id).firstOrNull;

  /// The section playing at `time` (the last one starting at or before it).
  SectionRef? at(double time) {
    SectionRef? found;
    for (final s in sections) {
      if (s.start <= time + 1e-6 && time < s.end) return s;
      if (s.start <= time) found = s;
    }
    return found;
  }

  List<int> get acts => {for (final s in sections) s.act}.toList()..sort();
}

const kSectionKinds = [
  'overture', 'prelude', 'introduzione', 'scena', 'recitativo', 'recitativo_accompagnato', 'arioso', 'aria',
  'cavatina', 'cabaletta', 'canzonetta', 'ballata', 'romanza', 'duettino', 'duetto', 'terzetto', 'quartetto',
  'quintetto', 'sestetto', 'settetto', 'coro', 'duetto_con_coro', 'aria_con_coro', 'movement', 'intermezzo',
  'ballet', 'other',
];

/// Kinds whose suffix names the singer(s), so the panel offers the characters.
const kKindsWithSingers = {'arioso', 'aria', 'cavatina', 'cabaletta', 'ballata', 'romanza', 'duettino', 'duetto'};

String roman(int n) {
  const table = [(1000, 'M'), (900, 'CM'), (500, 'D'), (400, 'CD'), (100, 'C'), (90, 'XC'), (50, 'L'), (40, 'XL'),
    (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I')];
  final b = StringBuffer();
  for (final (value, letters) in table) {
    while (n >= value) {
      b.write(letters);
      n -= value;
    }
  }
  return b.toString();
}

/// 1:02:03.4 or 2:03.4
String formatTime(double seconds, {bool tenths = true}) {
  if (seconds.isNaN || seconds < 0) seconds = 0;
  final h = seconds ~/ 3600, m = (seconds % 3600) ~/ 60, s = seconds % 60;
  final sec = tenths ? s.toStringAsFixed(1).padLeft(4, '0') : s.floor().toString().padLeft(2, '0');
  return h > 0 ? '$h:${m.toString().padLeft(2, '0')}:$sec' : '$m:$sec';
}
