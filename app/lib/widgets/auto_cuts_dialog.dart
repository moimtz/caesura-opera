import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../core/engine.dart';
import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/theme.dart';

/// Automatic cuts: the full score (asked once, kept in the project), then the analysis with its progress. The engine
/// leaves the sections in the project, which is read again at the end.
Future<void> showAutoCutsDialog(BuildContext context, OperaController controller, {Future<String?> Function()? pickScore}) =>
    showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (_) => _AutoCutsDialog(controller: controller, pickScore: pickScore ?? pickScorePdf));

Future<String?> pickScorePdf() async =>
    (await FilePicker.pickFile(dialogTitle: tr('Full score'), type: FileType.custom, allowedExtensions: ['pdf']))?.path;

/// The engine tells its steps in English; a page counter keeps its numbers.
String analysisStep(String message) {
  final page = RegExp(r'^score page (\d+) of (\d+)$').firstMatch(message);
  if (page != null) return tr('Reading the score: page {n} of {t}', {'n': page.group(1)!, 't': page.group(2)!});
  return switch (message) {
    'listening' => tr('Listening to the recording...'),
    'following the score' => tr('Following the recording on the score...'),
    'choosing' => tr('Choosing the cuts...'),
    'looking up the opera' => tr('Looking up the opera...'),
    'listening to the words' => tr('Listening to the words...'),
    _ => message,
  };
}

class _AutoCutsDialog extends StatefulWidget {
  const _AutoCutsDialog({required this.controller, required this.pickScore});
  final OperaController controller;
  final Future<String?> Function() pickScore;

  @override
  State<_AutoCutsDialog> createState() => _AutoCutsDialogState();
}

class _AutoCutsDialogState extends State<_AutoCutsDialog> {
  late final String? _kept = v(widget.controller.project?.json['inputs']?['score']?['path']) as String?;
  late String? score = _kept;
  late final bool _manual = widget.controller.project!.sections.length > 1 &&
      widget.controller.project!.sections.any((s) => s.hasManualEdits);
  String? jobId;
  Map<String, dynamic>? job;
  String? error;
  Timer? _poll;

  Future<void> _start() async {
    final c = widget.controller;
    setState(() => (error = null, job = null));
    try {
      final id = await c.engine.startAutoCuts(c.projectId!, score: score == _kept ? null : score, replace: _manual);
      if (!mounted) return;
      setState(() => jobId = id);
      _poll = Timer.periodic(const Duration(milliseconds: 500), (_) => _ask(id));
    } on EngineError catch (e) {
      if (mounted) setState(() => error = e.message);
    }
  }

  Future<void> _ask(String id) async {
    try {
      final j = await widget.controller.engine.job(id);
      if (!mounted) return;
      if (['done', 'error', 'cancelled'].contains(j['status'])) {
        _poll?.cancel();
        if (j['status'] == 'done') await widget.controller.reload();
      }
      if (mounted) setState(() => job = j);
    } on EngineError catch (e) {
      _poll?.cancel();
      if (mounted) setState(() => error = e.message);
    }
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final status = job?['status'] as String?;
    final over = ['done', 'error', 'cancelled'].contains(status);
    final running = jobId != null && !over;
    final small = TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant);
    final name = score?.replaceAll('\\', '/').split('/').last;
    return AlertDialog(
      title: Text(tr('Automatic cuts')),
      content: SizedBox(
        width: 520,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(tr('The app follows the recording on its full score to find where each section begins, and names it.'),
              style: const TextStyle(fontSize: kFsBody)),
          const SizedBox(height: 12),
          Row(children: [
            Icon(Icons.menu_book_outlined, size: 16, color: cs.onSurfaceVariant),
            const SizedBox(width: 8),
            Expanded(
              child: Text(name ?? tr('No score: only the sound will be used, with worse cuts and no names.'),
                  overflow: TextOverflow.ellipsis, maxLines: 2, style: const TextStyle(fontSize: kFsBody)),
            ),
            const SizedBox(width: 8),
            OutlinedButton(
              key: const ValueKey('pick-score'),
              onPressed: running
                  ? null
                  : () async {
                      final path = await widget.pickScore();
                      if (path != null && mounted) setState(() => (score = path, jobId = null, job = null));
                    },
              child: Text(tr('Full score (PDF)')),
            ),
          ]),
          const SizedBox(height: 10),
          if (jobId == null) ...[
            Text(tr('The first time a score is read it takes about 10 to 15 minutes; then it is kept.'), style: small),
            if (_manual) ...[
              const SizedBox(height: 6),
              Text(tr('The cuts and names of this project will be replaced.'),
                  style: TextStyle(fontSize: kFsSmall, color: cs.error)),
            ],
          ] else ...[
            LinearProgressIndicator(value: (job?['progress'] as num?)?.toDouble()),
            const SizedBox(height: 6),
            Text(
              switch (status) {
                'done' => tr('Done: {n} sections. Check the cuts before exporting.', {'n': job?['result']?['sections'] ?? 0}),
                'error' => '${tr('Error')}: ${job?['error']}',
                'cancelled' => tr('Cancelled.'),
                _ => analysisStep('${job?['message'] ?? ''}'),
              },
              style: TextStyle(fontSize: kFsSmall, color: status == 'error' ? cs.error : null),
            ),
          ],
          if (error != null) Text(error!, style: TextStyle(color: cs.error, fontSize: kFsSmall)),
        ]),
      ),
      actions: [
        if (running)
          TextButton(style: cancelButton(context), onPressed: () => widget.controller.engine.cancelJob(jobId!), child: Text(tr('Stop')))
        else
          TextButton(onPressed: () => Navigator.pop(context), child: Text(status == 'done' ? tr('Close') : tr('Cancel'))),
        if (!running && status != 'done')
          FilledButton(key: const ValueKey('start-auto'), onPressed: _start, child: Text(tr('Cut'))),
      ],
    );
  }
}
