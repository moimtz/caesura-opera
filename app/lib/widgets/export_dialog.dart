import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/app_state.dart';
import '../core/engine.dart';
import '../core/i18n.dart';
import '../core/pick.dart';
import '../core/opera_controller.dart';
import '../core/theme.dart';

/// Export: options, the preview of the tree (nothing written yet), then the writing with its progress.
Future<void> showExportDialog(BuildContext context, OperaController controller) =>
    showDialog<void>(context: context, barrierDismissible: false, builder: (_) => _ExportDialog(controller: controller));

class _ExportDialog extends StatefulWidget {
  const _ExportDialog({required this.controller});
  final OperaController controller;

  @override
  State<_ExportDialog> createState() => _ExportDialogState();
}

class _ExportDialogState extends State<_ExportDialog> {
  late String destination = context.read<AppState>().exportFolder;
  String format = 'mp3';
  int bitrate = 320;
  bool cover = true;
  String existing = 'skip'; // what to do with files that already exist: skip | overwrite
  Map<String, dynamic>? plan;
  String? jobId;
  Map<String, dynamic>? job;
  String? error;
  Timer? _poll;

  Map<String, dynamic> get options => {'format': format, 'mp3_bitrate': bitrate, 'cover': cover};

  Future<void> _preview() async {
    final c = widget.controller;
    setState(() => error = null);
    try {
      final p = await c.engine.exportPlan(c.projectId!, destination, options);
      setState(() => plan = p);
    } on EngineError catch (e) {
      setState(() => error = e.message);
    }
  }

  Future<void> _start() async {
    final c = widget.controller;
    final files = (plan!['files'] as List).cast<Map<String, dynamic>>();
    final decisions = {for (final f in files) if (f['action'] == 'ask') f['section'] as String: existing};
    try {
      final id = await c.engine.startExport(c.projectId!, destination, options, decisions);
      setState(() => jobId = id);
      _poll = Timer.periodic(const Duration(milliseconds: 400), (_) async {
        try {
          final j = await c.engine.job(id);
          if (!mounted) return;
          setState(() => job = j);
          if (['done', 'error', 'cancelled'].contains(j['status'])) _poll?.cancel();
        } on EngineError catch (e) {
          _poll?.cancel();
          if (mounted) setState(() => error = e.message);
        }
      });
    } on EngineError catch (e) {
      setState(() => error = e.message);
    }
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  /// The files to write as a folder tree under the destination (shown above), each folder once.
  List<Widget> _tree(BuildContext context, List<Map<String, dynamic>> files, String Function(String) actionLabel) {
    final cs = Theme.of(context).colorScheme;
    String rel(String path) {
      final p = path.replaceAll('\\', '/');
      final d = destination.replaceAll('\\', '/').replaceAll(RegExp(r'/+$'), '');
      return p.toLowerCase().startsWith('${d.toLowerCase()}/') ? p.substring(d.length + 1) : p;
    }

    final entries = [
      for (final f in files) (rel(f['path'] as String).split('/'), f),
      if (plan?['cover'] != null) (rel(plan!['cover'] as String).split('/'), <String, dynamic>{'cover': true}),
    ];
    final rows = <Widget>[];
    var open = <String>[]; // folders already shown, from the top
    Widget row(int depth, IconData icon, Widget label, {Widget? trailing}) => Padding(
          padding: EdgeInsets.only(left: depth * 18.0, top: 2, bottom: 2),
          child: Row(children: [
            Icon(icon, size: 15, color: cs.onSurfaceVariant),
            const SizedBox(width: 6),
            Expanded(child: label),
            ?trailing,
          ]),
        );
    for (final (parts, f) in entries) {
      final folders = parts.sublist(0, parts.length - 1);
      var same = 0;
      while (same < open.length && same < folders.length && open[same] == folders[same]) {
        same++;
      }
      for (var i = same; i < folders.length; i++) {
        rows.add(row(i, Icons.folder_outlined,
            Text(folders[i], style: const TextStyle(fontSize: kFsSmall, fontWeight: FontWeight.w600))));
      }
      open = folders;
      final name = parts.last;
      if (f['cover'] == true) {
        rows.add(row(folders.length, Icons.image_outlined, Text(name, style: const TextStyle(fontSize: kFsSmall))));
        continue;
      }
      final exists = f['exists'] == true;
      rows.add(row(
        folders.length,
        Icons.audio_file_outlined,
        Text(name, style: const TextStyle(fontSize: kFsSmall)),
        trailing: Text('${f['track']}  ·  ${actionLabel(f['action'] as String)}',
            style: TextStyle(fontSize: kFsTiny, color: exists ? cs.tertiary : cs.primary)),
      ));
    }
    return rows;
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final status = job?['status'] as String?;
    final running = jobId != null && !['done', 'error', 'cancelled'].contains(status);
    final files = (plan?['files'] as List?)?.cast<Map<String, dynamic>>() ?? const [];
    String actionLabel(String a) => switch (a) {
          'write' => tr('new'),
          'overwrite' => tr('overwrite'),
          'skip' => tr('skip'),
          _ => existing == 'overwrite' ? tr('overwrite') : tr('skip'),
        };
    return AlertDialog(
      title: Text(tr('Export')),
      content: SizedBox(
        width: 720,
        height: 460,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Expanded(
              child: Text(destination.isEmpty ? tr('Choose the destination (library root)') : destination,
                  overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: kFsBody)),
            ),
            OutlinedButton(
              onPressed: jobId != null
                  ? null
                  : () async {
                      final d = await pickFolder();
                      if (d != null) setState(() => (destination = d, plan = null));
                    },
              child: Text(tr('Destination')),
            ),
          ]),
          const SizedBox(height: 10),
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SegmentedButton<String>(
              segments: const [ButtonSegment(value: 'mp3', label: Text('MP3')), ButtonSegment(value: 'flac', label: Text('FLAC'))],
              selected: {format},
              onSelectionChanged: jobId != null ? null : (s) => setState(() => (format = s.first, plan = null)),
            ),
            if (format == 'mp3')
              DropdownButton<int>(
                value: bitrate,
                isDense: true,
                items: [for (final b in [192, 256, 320]) DropdownMenuItem(value: b, child: Text('$b kb/s'))],
                onChanged: jobId != null ? null : (b) => setState(() => bitrate = b ?? 320),
              ),
            Row(mainAxisSize: MainAxisSize.min, children: [
              Checkbox(value: cover, onChanged: jobId != null ? null : (x) => setState(() => cover = x ?? true)),
              Text(tr('Cover'), style: const TextStyle(fontSize: kFsBody)),
            ]),
            Row(mainAxisSize: MainAxisSize.min, children: [
              Text(tr('Existing files:'), style: const TextStyle(fontSize: kFsBody)),
              const SizedBox(width: 6),
              DropdownButton<String>(
                value: existing,
                isDense: true,
                items: [
                  DropdownMenuItem(value: 'skip', child: Text(tr('skip'))),
                  DropdownMenuItem(value: 'overwrite', child: Text(tr('overwrite'))),
                ],
                onChanged: jobId != null ? null : (x) => setState(() => existing = x ?? 'skip'),
              ),
            ]),
          ]),
          const Divider(height: 20),
          if (plan == null)
            Expanded(child: Center(child: Text(tr('Press "Preview" to see the files before writing them.'),
                style: TextStyle(color: cs.onSurfaceVariant))))
          else
            Expanded(
              child: ListView(children: [
                for (final w in (plan!['warnings'] as List)) Text('! ${tr('$w')}', style: TextStyle(color: cs.tertiary)),
                ..._tree(context, files, actionLabel),
              ]),
            ),
          if (jobId != null) ...[
            const SizedBox(height: 8),
            LinearProgressIndicator(value: (job?['progress'] as num?)?.toDouble()),
            const SizedBox(height: 4),
            Text(switch (status) {
              'done' => tr('Done: {n} files written.', {'n': (job?['result'] as List?)?.length ?? 0}),
              'error' => '${tr('Error')}: ${job?['error']}',
              'cancelled' => tr('Cancelled.'),
              _ => '${job?['message'] ?? ''}',
            }, style: const TextStyle(fontSize: kFsSmall)),
          ],
          if (error != null) Text(error!, style: TextStyle(color: cs.error, fontSize: kFsSmall)),
        ]),
      ),
      actions: [
        if (running)
          TextButton(style: cancelButton(context), onPressed: () => widget.controller.engine.cancelJob(jobId!), child: Text(tr('Stop')))
        else
          TextButton(onPressed: () => Navigator.pop(context), child: Text(jobId == null ? tr('Cancel') : tr('Close'))),
        if (jobId == null) OutlinedButton(onPressed: destination.isEmpty ? null : _preview, child: Text(tr('Preview'))),
        if (jobId == null)
          FilledButton(key: const ValueKey('start-export'), onPressed: plan == null || files.isEmpty ? null : _start, child: Text(tr('Export'))),
      ],
    );
  }
}
