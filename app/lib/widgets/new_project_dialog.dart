import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/app_state.dart';
import '../core/engine.dart';
import '../core/i18n.dart';
import '../core/languages.dart';
import '../core/pick.dart';
import '../core/project.dart';
import '../core/theme.dart';
import 'commit_field.dart';

/// Asks for the inputs of a new work project; returns the body of POST /projects, or null.
/// The tags already in the audio files are shown and can be edited; the album and the tracks are made later.
Future<Map<String, dynamic>?> showNewProjectDialog(BuildContext context, EngineApi engine) =>
    showDialog<Map<String, dynamic>>(context: context, builder: (_) => _NewProjectDialog(engine: engine));

class _NewProjectDialog extends StatefulWidget {
  const _NewProjectDialog({required this.engine});
  final EngineApi engine;

  @override
  State<_NewProjectDialog> createState() => _NewProjectDialogState();
}

class _NewProjectDialogState extends State<_NewProjectDialog> {
  final _title = TextEditingController();
  final _composer = TextEditingController();
  final _artist = TextEditingController();
  Map<String, dynamic> _suggestions = {};
  String? _orchestra;
  List<String> _audio = [];
  double? _duration;
  String? _cover, _score, _parent;
  String _language = 'it';
  bool _coverChosen = false; // chosen by hand: the audio's cover no longer replaces it
  bool _reading = false;
  String? _error;

  String _sep(String path) => path.contains('\\') ? '\\' : '/';
  String _dirOf(String path) => path.substring(0, path.lastIndexOf(_sep(path)));
  String _nameOf(String path) => path.substring(path.lastIndexOf(_sep(path)) + 1);

  /// The project file: `<title>.csra`, next to the audio unless another folder was chosen.
  String? get _file {
    final parent = _parent ?? (_audio.isEmpty ? null : _dirOf(_audio.first));
    final raw = _title.text.trim().isEmpty ? tr('Untitled project') : _title.text.trim();
    final title = raw.replaceAll(RegExp(r'[<>:"/\\|?*]'), '');
    return parent == null ? null : '$parent${_sep(parent)}$title.csra';
  }

  Future<void> _pickAudio() async {
    final files = await FilePicker.pickFiles(
        type: FileType.custom, allowedExtensions: ['flac', 'wav', 'mp3', 'm4a', 'ogg', 'opus', 'aac', 'aiff', 'ape', 'wv', 'webm', 'mkv', 'mp4']);
    if (files.isEmpty || !mounted) return;
    final library = context.read<AppState>().libraryFolder;
    setState(() {
      _audio = [for (final f in files) if (f.path != null) f.path!]..sort();
      _reading = true;
      _error = null;
    });
    try {
      final info = await widget.engine.inspect(_audio, library);
      final values = (info['values'] as Map).cast<String, dynamic>();
      if (!mounted) return;
      setState(() {
        // what the audio says fills the empty boxes; what was typed stays
        for (final (box, key) in [(_title, 'title'), (_composer, 'composer'), (_artist, 'artist')]) {
          if (box.text.trim().isEmpty) box.text = '${values[key] ?? ''}';
        }
        _orchestra = (values['orchestra'] as String?)?.trim().isEmpty ?? true ? null : values['orchestra'] as String;
        _suggestions = (info['suggestions'] as Map).cast<String, dynamic>();
        _duration = (info['duration'] as num?)?.toDouble();
        if (!_coverChosen) _cover = info['cover'] as String?;
      });
    } on EngineError catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _reading = false);
    }
  }

  /// Completions from the library (people, works) while typing.
  Completer _complete(String kind) =>
      (text) => widget.engine.complete(kind, text, context.read<AppState>().libraryFolder);

  Future<void> _pickCover() async {
    final path = (await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ['jpg', 'jpeg', 'png']))?.path;
    if (path != null) setState(() => (_cover = path, _coverChosen = true));
  }

  Future<void> _pickScore() async {
    final path = (await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ['pdf', 'musicxml', 'mxl', 'xml']))?.path;
    if (path != null) setState(() => _score = path);
  }

  @override
  void dispose() {
    _title.dispose();
    _composer.dispose();
    _artist.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    Widget fileRow(String label, String? value, VoidCallback pick, {VoidCallback? clear}) => Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Row(children: [
            SizedBox(width: 90, child: Text(label, style: const TextStyle(fontSize: kFsBody))),
            Expanded(
              child: Text(value ?? tr('(none)'), maxLines: 2, overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: kFsSmall, color: value == null ? cs.onSurfaceVariant : cs.onSurface)),
            ),
            if (clear != null && value != null)
              IconButton(tooltip: tr('Remove'), icon: const Icon(Icons.close, size: 16), onPressed: clear),
            const SizedBox(width: kGap),
            OutlinedButton(onPressed: pick, child: Text(tr('Choose'))),
          ]),
        );
    final audioText = _audio.isEmpty
        ? null
        : '${_audio.length == 1 ? _nameOf(_audio.first) : tr('{n} files', {'n': _audio.length})}'
            '${_duration == null ? '' : '  ·  ${formatTime(_duration!, tenths: false)}'}';
    return AlertDialog(
      title: Text(tr('New project')),
      content: SizedBox(
        width: 640,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            // the cover: from the audio, or chosen with a click
            Tooltip(
              message: tr('Choose the cover'),
              child: InkWell(
                key: const ValueKey('cover-box'),
                onTap: _pickCover,
                borderRadius: BorderRadius.circular(kRadius),
                child: Container(
                  width: 220,
                  height: 220,
                  clipBehavior: Clip.antiAlias,
                  decoration: BoxDecoration(
                    color: cs.surfaceContainerHigh,
                    borderRadius: BorderRadius.circular(kRadius),
                    border: Border.all(color: cs.outlineVariant),
                  ),
                  child: _cover != null && File(_cover!).existsSync()
                      ? Image.file(File(_cover!), fit: BoxFit.cover)
                      : Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                          Icon(Icons.album, size: 40, color: cs.onSurfaceVariant),
                          const SizedBox(height: 6),
                          Text(tr('Cover'), style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant)),
                        ]),
                ),
              ),
            ),
            const SizedBox(width: 16),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                fileRow(tr('Audio'), audioText, _pickAudio),
                fileRow(tr('Score'), _score == null ? null : _nameOf(_score!), _pickScore,
                    clear: () => setState(() => _score = null)),
                Row(children: [
                  SizedBox(width: 90, child: Text(tr('Sung in'), style: const TextStyle(fontSize: kFsBody))),
                  SizedBox(
                    width: 200,
                    child: DropdownButtonFormField<String>(
                      key: const ValueKey('np-language'),
                      initialValue: _language,
                      isExpanded: true,
                      style: TextStyle(fontSize: kFsBody, color: cs.onSurface),
                      items: [for (final l in kSungLanguages.entries) DropdownMenuItem(value: l.key, child: Text(l.value))],
                      onChanged: (l) => setState(() => _language = l ?? _language),
                    ),
                  ),
                ]),
                const Divider(height: 16),
                Row(children: [
                  Text(tr('Tags'), style: TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600, color: cs.primary)),
                  if (_reading) ...[
                    const SizedBox(width: 8),
                    const SizedBox.square(dimension: 14, child: CircularProgressIndicator(strokeWidth: 2)),
                  ],
                ]),
                const SizedBox(height: 10),
                SuggestTextField(key: const ValueKey('np-title'), controller: _title, label: tr('Title'),
                    suggestion: _suggestions['title'] as String?, complete: _complete('works')),
                const SizedBox(height: 10),
                SuggestTextField(key: const ValueKey('np-composer'), controller: _composer, label: tr('Composer'),
                    suggestion: _suggestions['composer'] as String?, complete: _complete('people')),
                const SizedBox(height: 10),
                SuggestTextField(key: const ValueKey('np-artist'), controller: _artist, label: tr('Performer'),
                    suggestion: _suggestions['artist'] as String?, complete: _complete('people')),
              ]),
            ),
          ]),
          if (_error != null)
            Padding(padding: const EdgeInsets.only(top: 8), child: Text(_error!, style: TextStyle(color: cs.error, fontSize: kFsSmall))),
        ]),
      ),
      actionsAlignment: MainAxisAlignment.spaceBetween,
      actions: [
        // where the project is kept (next to the audio unless chosen)
        Flexible(
          child: InkWell(
            onTap: () async {
              final d = await pickFolder(title: tr('Where to keep the project'));
              if (d != null) setState(() => _parent = d);
            },
            child: Text(_file == null ? '' : '${tr('Project')}: $_file',
                maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
          ),
        ),
        Row(mainAxisSize: MainAxisSize.min, children: [
          FilledButton(
            key: const ValueKey('create-project'),
            onPressed: _audio.isEmpty || _reading
                ? null
                : () => Navigator.pop(context, {
                      'path': _file,
                      'audio': _audio,
                      'genre': 'opera',
                      'language': _language,
                      if (_title.text.trim().isNotEmpty) 'title': _title.text.trim(),
                      if (_composer.text.trim().isNotEmpty) 'composer': _composer.text.trim(),
                      if (_artist.text.trim().isNotEmpty) 'artist': _artist.text.trim(),
                      'orchestra': ?_orchestra,
                      'cover': ?_cover,
                      'score': ?_score,
                    }),
            child: Text(tr('Create')),
          ),
          const SizedBox(width: 8),
          TextButton(style: cancelButton(context), onPressed: () => Navigator.pop(context), child: Text(tr('Cancel'))),
        ]),
      ],
    );
  }
}
