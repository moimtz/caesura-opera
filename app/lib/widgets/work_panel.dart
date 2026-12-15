import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/app_state.dart';
import '../core/engine.dart';
import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/theme.dart';
import 'commit_field.dart';

/// The work: title and people (in the library's SURNAME, Name form), the tags of the album, the naming
/// options and the cast.
class WorkPanel extends StatefulWidget {
  const WorkPanel({super.key, required this.controller});
  final OperaController controller;

  @override
  State<WorkPanel> createState() => _WorkPanelState();
}

class _WorkPanelState extends State<WorkPanel> {
  Map<String, dynamic>? _suggested;
  int _suggestedRevision = -1;

  Future<void> _refreshSuggestions() async {
    final c = widget.controller;
    final rev = c.project!.revision;
    if (rev == _suggestedRevision) return;
    _suggestedRevision = rev;
    try {
      final s = await c.engine.tagSuggestions(c.projectId!);
      if (mounted) setState(() => _suggested = s);
    } on EngineError {
      // the panel still works without suggestions
    }
  }

  /// The library form of a person's name, from the authority list of the library (Settings).
  Future<void> _libraryForm(String field, String current) async {
    if (current.trim().isEmpty) return;
    final c = widget.controller;
    final library = context.read<AppState>().libraryFolder;
    try {
      final r = await c.engine.people(current, library);
      final form = r['proposal'] as String? ?? current;
      if (form != current) await c.setWork({field: form});
    } on EngineError catch (e) {
      c.error = e.message;
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = c.project!;
    final cs = Theme.of(context).colorScheme;
    _refreshSuggestions();
    String tag(String key) => (v(p.tags[key]) as String?) ?? '';
    Widget person(String field, String label, String value) => CommitField(
          key: ValueKey('work-$field'),
          label: label,
          hint: 'SURNAME, Name',
          value: value,
          onCommit: (x) => c.setWork({field: x}),
          suffix: IconButton(
            tooltip: tr('Use the form of the library'),
            icon: const Icon(Icons.auto_fix_high, size: 16),
            onPressed: () => _libraryForm(field, value),
          ),
        );
    Widget section(String t) => Padding(
          padding: const EdgeInsets.only(top: 8, bottom: 8),
          child: Text(t, style: TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600, color: cs.primary)),
        );
    return ListView(padding: const EdgeInsets.all(12), children: [
      section(tr('Work')),
      CommitField(key: const ValueKey('work-title'), label: tr('Title'), value: p.title, onCommit: (x) => c.setWork({'title': x})),
      person('composer', tr('Composer'), p.composer),
      section(tr('Tags')),
      person('artist', tr('Conductor (artist)'), tag('artist')),
      CommitField(key: const ValueKey('work-orchestra'), label: tr('Orchestra'), hint: 'Berliner Philharmoniker',
          value: tag('orchestra'), onCommit: (x) => c.setWork({'orchestra': x})),
      CommitField(
        key: const ValueKey('work-album'),
        label: tr('Album'),
        hint: (_suggested?['album'] as String?) ?? '',
        value: tag('album'),
        onCommit: (x) => c.setWork({'album': x}),
      ),
      if (_suggested != null)
        Text('${tr('Suggested')}: ${_suggested!['album']}  ·  ${tr('Genre')}: ${_suggested!['genre']}',
            style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
      section(tr('Names')),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: Text(tr('Recitatives end with "- Recitativo"'), style: const TextStyle(fontSize: kFsBody)),
        value: p.naming['recitative_suffix'] as bool? ?? true,
        onChanged: (x) => c.setWork({'naming': {'recitative_suffix': x}}),
      ),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: Text(tr('Duets name their two singers'), style: const TextStyle(fontSize: kFsBody)),
        value: p.naming['duet_characters'] as bool? ?? false,
        onChanged: (x) => c.setWork({'naming': {'duet_characters': x}}),
      ),
      section(tr('Cast')),
      _CastEditor(controller: c),
    ]);
  }
}

class _CastEditor extends StatelessWidget {
  const _CastEditor({required this.controller});
  final OperaController controller;

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final cast = [for (final ch in c.project!.cast) Map<String, dynamic>.from(ch)];
    final cs = Theme.of(context).colorScheme;
    void save() => c.setCast(cast);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final (i, ch) in cast.indexed)
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            flex: 3,
            child: CommitField(key: ValueKey('cast-name-${ch['id']}'), label: tr('Name'), value: '${ch['name']}',
                onCommit: (x) {
                  ch['name'] = x;
                  save();
                }),
          ),
          const SizedBox(width: 6),
          Expanded(
            flex: 2,
            child: CommitField(key: ValueKey('cast-poss-${ch['id']}'), label: tr('"of" form'), hint: 'del Duca',
                value: '${ch['possessive'] ?? ''}', onCommit: (x) {
                  ch['possessive'] = x;
                  save();
                }),
          ),
          const SizedBox(width: 6),
          Expanded(
            flex: 2,
            child: CommitField(key: ValueKey('cast-label-${ch['id']}'), label: tr('In the .lrc'), value: '${ch['lrc_label']}',
                onCommit: (x) {
                  ch['lrc_label'] = x;
                  save();
                }),
          ),
          IconButton(
            tooltip: tr('Remove'),
            icon: Icon(Icons.close, size: 16, color: cs.error),
            onPressed: () {
              cast.removeAt(i);
              save();
            },
          ),
        ]),
      Align(
        alignment: Alignment.centerLeft,
        child: _AddCharacter(onAdd: (name) {
          cast.add({'name': name});
          save();
        }),
      ),
    ]);
  }
}

class _AddCharacter extends StatefulWidget {
  const _AddCharacter({required this.onAdd});
  final ValueChanged<String> onAdd;

  @override
  State<_AddCharacter> createState() => _AddCharacterState();
}

class _AddCharacterState extends State<_AddCharacter> {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  void _add() {
    final name = _text.text.trim();
    if (name.isEmpty) return;
    widget.onAdd(name);
    _text.clear();
  }

  @override
  Widget build(BuildContext context) => Row(children: [
        SizedBox(
          width: 200,
          child: TextField(
            key: const ValueKey('add-character'),
            controller: _text,
            style: const TextStyle(fontSize: kFsBody),
            decoration: InputDecoration(hintText: tr('New character')),
            onSubmitted: (_) => _add(),
          ),
        ),
        const SizedBox(width: 6),
        OutlinedButton(onPressed: _add, child: Text(tr('Add'))),
      ]);
}
