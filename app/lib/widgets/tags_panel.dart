import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/app_state.dart';
import '../core/engine.dart';
import '../core/i18n.dart';
import '../core/languages.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/theme.dart';
import 'commit_field.dart';

/// The tags of the work, as a metadata editor: cover, title, composer, performer, orchestra, album and genre.
/// Each box shows the current value; a suggestion (the library's form of a name, the album built from the other
/// tags) is taken with Tab. The title and track of each file come from its section.
class TagsPanel extends StatefulWidget {
  const TagsPanel({super.key, required this.controller});
  final OperaController controller;

  @override
  State<TagsPanel> createState() => _TagsPanelState();
}

class _TagsPanelState extends State<TagsPanel> {
  Map<String, dynamic> _suggested = {};
  int _suggestedRevision = -1;
  final _forms = <String, String>{}; // a person's name as typed -> its library form

  Future<void> _refresh() async {
    final c = widget.controller;
    final p = c.project;
    if (p == null || p.revision == _suggestedRevision) return;
    _suggestedRevision = p.revision;
    final library = context.read<AppState>().libraryFolder;
    try {
      final s = await c.engine.tagSuggestions(c.projectId!);
      for (final name in [p.composer, (v(p.tags['artist']) as String?) ?? '']) {
        if (name.trim().isNotEmpty && !_forms.containsKey(name)) {
          _forms[name] = (await c.engine.people(name, library))['proposal'] as String? ?? name;
        }
      }
      if (mounted) setState(() => _suggested = s);
    } on EngineError {
      // the panel works without suggestions
    }
  }

  String? _form(String value) {
    final f = _forms[value];
    return f == null || f == value ? null : f;
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = c.project!;
    final cs = Theme.of(context).colorScheme;
    _refresh();
    String tag(String key) => (v(p.tags[key]) as String?) ?? '';
    final artist = tag('artist');
    Completer complete(String kind) =>
        (text) => c.engine.complete(kind, text, context.read<AppState>().libraryFolder);
    return ListView(padding: const EdgeInsets.all(12), children: [
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        InkWell(
          onTap: () async {
            final path = (await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ['jpg', 'jpeg', 'png']))?.path;
            if (path != null) await c.setCover(path);
          },
          borderRadius: BorderRadius.circular(kRadius),
          child: Container(
            width: 120,
            height: 120,
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              color: cs.surfaceContainerHigh,
              borderRadius: BorderRadius.circular(kRadius),
              border: Border.all(color: cs.outlineVariant),
            ),
            child: c.coverUrl != null
                ? Image.network(c.coverUrl!, fit: BoxFit.cover, gaplessPlayback: true,
                    errorBuilder: (_, _, _) => Icon(Icons.album, size: 36, color: cs.onSurfaceVariant))
                : Icon(Icons.album, size: 36, color: cs.onSurfaceVariant),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(tr('Cover'), style: const TextStyle(fontSize: kFsBody, fontWeight: FontWeight.w600)),
            Text(tr('Click the picture to change it.'), style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant)),
            if (c.hasCover)
              TextButton(style: cancelButton(context), onPressed: () => c.setCover(null), child: Text(tr('Remove'))),
          ]),
        ),
      ]),
      const SizedBox(height: 16),
      CommitField(key: const ValueKey('tag-title'), label: tr('Title'), value: p.title, complete: complete('works'),
          onCommit: (x) => c.setWork({'title': x})),
      CommitField(
        key: const ValueKey('tag-composer'),
        label: tr('Composer'),
        value: p.composer,
        suggestion: _form(p.composer),
        complete: complete('people'),
        onCommit: (x) => c.setWork({'composer': x}),
      ),
      Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: DropdownButtonFormField<String>(
          key: ValueKey('work-language-${p.language}'),
          initialValue: p.language,
          isExpanded: true,
          decoration: InputDecoration(labelText: tr('Sung in')),
          style: TextStyle(fontSize: kFsBody, color: cs.onSurface),
          items: [
            for (final l in {...kSungLanguages, if (!kSungLanguages.containsKey(p.language)) p.language: p.language}.entries)
              DropdownMenuItem(value: l.key, child: Text(l.value)),
          ],
          onChanged: (l) => l == null ? null : c.setWork({'language': l}),
        ),
      ),
      CommitField(
        key: const ValueKey('tag-artist'),
        label: tr('Performer (artist)'),
        value: artist,
        suggestion: _form(artist),
        complete: complete('people'),
        onCommit: (x) => c.setWork({'artist': x}),
      ),
      CommitField(key: const ValueKey('tag-orchestra'), label: tr('Orchestra'), value: tag('orchestra'),
          complete: complete('orchestras'), onCommit: (x) => c.setWork({'orchestra': x})),
      CommitField(
        key: const ValueKey('tag-album'),
        label: tr('Album'),
        value: tag('album'),
        suggestion: _suggested['album'] as String?,
        onCommit: (x) => c.setWork({'album': x}),
      ),
      CommitField(
        key: const ValueKey('tag-genre'),
        label: tr('Genre'),
        value: tag('genre'),
        suggestion: _suggested['genre'] as String?,
        complete: complete('genres'),
        onCommit: (x) => c.setWork({'genre': x}),
      ),
      Text(tr('Empty album or genre: the suggestion is used when exporting. Title and track come from each section.'),
          style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
    ]);
  }
}
