import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../core/i18n.dart';
import '../core/pick.dart';
import '../core/theme.dart';

/// Asks for the inputs of a new work project; returns the body of POST /projects, or null.
Future<Map<String, dynamic>?> showNewProjectDialog(BuildContext context) =>
    showDialog<Map<String, dynamic>>(context: context, builder: (_) => const _NewProjectDialog());

class _NewProjectDialog extends StatefulWidget {
  const _NewProjectDialog();

  @override
  State<_NewProjectDialog> createState() => _NewProjectDialogState();
}

class _NewProjectDialogState extends State<_NewProjectDialog> {
  final _title = TextEditingController();
  final _composer = TextEditingController();
  List<String> _audio = [];
  String? _cover, _score, _parent;

  String _sep(String path) => path.contains('\\') ? '\\' : '/';
  String _dirOf(String path) => path.substring(0, path.lastIndexOf(_sep(path)));
  String _nameOf(String path) => path.substring(path.lastIndexOf(_sep(path)) + 1);

  String? get _folder {
    final parent = _parent ?? (_audio.isEmpty ? null : _dirOf(_audio.first));
    final title = _title.text.trim().isEmpty ? tr('Untitled project') : _title.text.trim();
    return parent == null ? null : '$parent${_sep(parent)}$title.caesura';
  }

  Future<void> _pickAudio() async {
    final files = await FilePicker.pickFiles(
        type: FileType.custom, allowedExtensions: ['flac', 'wav', 'mp3', 'm4a', 'ogg', 'aiff', 'ape', 'wv']);
    if (files.isNotEmpty) setState(() => _audio = [for (final f in files) if (f.path != null) f.path!]..sort());
  }

  Future<void> _pickFile(List<String> ext, void Function(String) set) async {
    final path = (await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ext))?.path;
    if (path != null) setState(() => set(path));
  }

  @override
  void dispose() {
    _title.dispose();
    _composer.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    Widget fileRow(String label, String? value, VoidCallback pick, {VoidCallback? clear}) => Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Row(children: [
            SizedBox(width: 120, child: Text(label, style: const TextStyle(fontSize: kFsBody))),
            Expanded(
              child: Text(value ?? tr('(none)'), maxLines: 2, overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: kFsSmall, color: value == null ? cs.onSurfaceVariant : cs.onSurface)),
            ),
            if (clear != null && value != null) IconButton(icon: const Icon(Icons.close, size: 16), onPressed: clear),
            OutlinedButton(onPressed: pick, child: Text(tr('Choose'))),
          ]),
        );
    return AlertDialog(
      title: Text(tr('New project')),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            fileRow(tr('Audio'), _audio.isEmpty ? null : _audio.map(_nameOf).join(', '), _pickAudio),
            Text(tr('Several files are played one after the other, in name order.'),
                style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
            const SizedBox(height: 12),
            TextField(controller: _title, decoration: InputDecoration(labelText: tr('Title'), hintText: 'Don Giovanni'),
                onChanged: (_) => setState(() {})),
            const SizedBox(height: 10),
            TextField(controller: _composer, decoration: InputDecoration(labelText: tr('Composer'), hintText: 'MOZART, Wolfgang Amadeus')),
            const SizedBox(height: 12),
            fileRow(tr('Cover'), _cover == null ? null : _nameOf(_cover!), () => _pickFile(['jpg', 'jpeg', 'png'], (p) => _cover = p),
                clear: () => setState(() => _cover = null)),
            fileRow(tr('Full score'), _score == null ? null : _nameOf(_score!), () => _pickFile(['pdf', 'musicxml', 'mxl', 'xml'], (p) => _score = p),
                clear: () => setState(() => _score = null)),
            fileRow(tr('Project folder'), _folder, () async {
              final d = await pickFolder();
              if (d != null) setState(() => _parent = d);
            }),
          ]),
        ),
      ),
      actions: [
        TextButton(style: cancelButton(context), onPressed: () => Navigator.pop(context), child: Text(tr('Cancel'))),
        FilledButton(
          key: const ValueKey('create-project'),
          onPressed: _audio.isEmpty
              ? null
              : () => Navigator.pop(context, {
                    'folder': _folder,
                    'audio': _audio,
                    'genre': 'opera',
                    'language': 'it',
                    if (_title.text.trim().isNotEmpty) 'title': _title.text.trim(),
                    if (_composer.text.trim().isNotEmpty) 'composer': _composer.text.trim(),
                    'cover': ?_cover,
                    'score': ?_score,
                  }),
          child: Text(tr('Create')),
        ),
      ],
    );
  }
}
