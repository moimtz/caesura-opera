import 'i18n.dart';

/// A genre of the genre selector. Each active genre has its own screen.
class Genre {
  const Genre(this.id, this.active);

  final String id;
  final bool active;

  /// Name shown in the interface (translated with tr).
  String get label => tr(_labels[id] ?? id);
}

const _labels = {
  'opera': 'Opera',
  'orchestral': 'Orchestral',
  'concerto': 'Concerto',
  'chamber': 'Chamber',
  'solo': 'Solo',
};

/// Copy of shared/data/genres.json (test/shared_data_test.dart keeps them equal).
const kGenres = [
  Genre('opera', true),
  Genre('orchestral', false),
  Genre('concerto', false),
  Genre('chamber', false),
  Genre('solo', false),
];
