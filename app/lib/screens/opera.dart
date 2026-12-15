import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../core/app_state.dart';
import '../core/engine.dart';
import '../core/i18n.dart';
import '../core/pick.dart';
import '../core/opera_controller.dart';
import '../core/player.dart';
import '../core/project.dart';
import '../core/theme.dart';
import '../widgets/audio_navigator.dart';
import '../widgets/division_tree.dart';
import '../widgets/export_dialog.dart';
import '../widgets/new_project_dialog.dart';
import '../widgets/section_panel.dart';
import '../widgets/work_panel.dart';

/// What the opera screen talks to. main.dart uses the defaults (the real engine, started when needed, and the
/// real player); the tests provide fakes with a `Provider<OperaServices>`.
class OperaServices {
  const OperaServices({this.engine, this.player, this.startEngine = true, this.openOnStart});
  final EngineApi? engine;
  final TimelinePlayer Function()? player;
  final bool startEngine;
  final String? openOnStart; // a project folder to open at once
}

/// Opera screen: three panes 20 / 40 / 40 (tree of divisions / audio and lyrics / section and work), resizable.
class OperaScreen extends StatefulWidget {
  const OperaScreen({super.key});

  @override
  State<OperaScreen> createState() => _OperaScreenState();
}

class _OperaScreenState extends State<OperaScreen> {
  late final OperaServices _services = Provider.of<OperaServices?>(context, listen: false) ?? const OperaServices();
  late final OperaController c =
      OperaController(_services.engine ?? HttpEngine(), _services.player?.call() ?? AudioTimelinePlayer());
  final _focus = FocusNode(debugLabel: 'opera');
  List<double> _shares = [...kOperaPaneShares];
  String? _engineProblem; // null = ready
  bool _starting = false;

  @override
  void initState() {
    super.initState();
    c.addListener(_changed);
    if (_services.startEngine) _startEngine();
    if (_services.openOnStart != null) c.open(_services.openOnStart!);
  }

  void _changed() => setState(() {});

  Future<void> _startEngine() async {
    setState(() => (_starting = true, _engineProblem = null));
    final problem = await EngineLauncher(c.engine).ensure(context.read<AppState>().engineFolder);
    if (mounted) setState(() => (_starting = false, _engineProblem = problem));
  }

  @override
  void dispose() {
    c.removeListener(_changed);
    c.dispose();
    _focus.dispose();
    super.dispose();
  }

  // ------------------------------------------------------------------ actions
  Future<void> _new() async {
    final body = await showNewProjectDialog(context);
    if (body != null) await c.create(body);
    _focus.requestFocus();
  }

  Future<void> _open() async {
    final d = await pickFolder(title: tr('Choose the project folder (.caesura)'));
    if (d != null) await c.open(d);
    _focus.requestFocus();
  }

  Future<void> _importLabels() async {
    final path = (await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ['txt']))?.path;
    if (path == null) return;
    if (c.project!.sections.isNotEmpty) {
      if (!mounted) return;
      final ok = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(tr('Import labels')),
          content: Text(tr('The labels replace every section of the project. Continue?')),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: Text(tr('Cancel'))),
            FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(tr('Replace'))),
          ],
        ),
      );
      if (ok != true) return;
    }
    await c.importLabels(path);
  }

  bool _editingText() {
    final ctx = FocusManager.instance.primaryFocus?.context;
    return ctx != null && (ctx.widget is EditableText || ctx.findAncestorWidgetOfExactType<EditableText>() != null);
  }

  KeyEventResult _key(FocusNode node, KeyEvent e) {
    if ((e is! KeyDownEvent && e is! KeyRepeatEvent) || !c.isOpen || _editingText()) return KeyEventResult.ignored;
    final k = e.logicalKey;
    if (k == LogicalKeyboardKey.space && e is KeyDownEvent) {
      c.togglePlay();
    } else if (k == LogicalKeyboardKey.arrowLeft) {
      c.seekTo(c.position - 5);
    } else if (k == LogicalKeyboardKey.arrowRight) {
      c.seekTo(c.position + 5);
    } else if (k == LogicalKeyboardKey.bracketLeft) {
      c.jumpCut(-1);
    } else if (k == LogicalKeyboardKey.bracketRight) {
      c.jumpCut(1);
    } else if (k == LogicalKeyboardKey.keyM && e is KeyDownEvent) {
      c.splitAtCursor();
    } else {
      return KeyEventResult.ignored;
    }
    return KeyEventResult.handled;
  }

  // ------------------------------------------------------------------ build
  @override
  Widget build(BuildContext context) {
    final p = c.project;
    return Focus(
      focusNode: _focus,
      autofocus: true,
      onKeyEvent: _key,
      child: Scaffold(
        appBar: AppBar(
          title: Text(p == null ? tr('Opera') : (p.title.isEmpty ? tr('Untitled project') : p.title)),
          actions: [
            if (c.busy) const Padding(padding: EdgeInsets.all(14), child: SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))),
            if (p != null) ...[
              OutlinedButton.icon(onPressed: _importLabels, icon: const Icon(Icons.label_outline, size: 16), label: Text(tr('Import labels'))),
              const SizedBox(width: kGap),
              Tooltip(
                message: tr('After the analysis of the full score (coming soon)'),
                child: OutlinedButton(onPressed: null, child: Text(tr('Automatic cuts'))),
              ),
              const SizedBox(width: kGap),
              OutlinedButton(
                key: const ValueKey('manual-cuts'),
                onPressed: p.sections.isEmpty ? c.startManual : null,
                child: Text(tr('Manual cuts')),
              ),
              const SizedBox(width: 16),
              FilledButton(
                key: const ValueKey('export'),
                onPressed: p.sections.isEmpty ? null : () => showExportDialog(context, c),
                child: Text(tr('Export')),
              ),
            ],
            PopupMenuButton<String>(
              tooltip: tr('Project'),
              onSelected: (v) => switch (v) { 'new' => _new(), 'open' => _open(), _ => c.close() },
              itemBuilder: (_) => [
                PopupMenuItem(value: 'new', child: Text(tr('New project...'))),
                PopupMenuItem(value: 'open', child: Text(tr('Open project...'))),
                if (p != null) PopupMenuItem(value: 'close', child: Text(tr('Close project'))),
              ],
            ),
            const SizedBox(width: 8),
          ],
        ),
        body: Column(children: [
          if (c.error != null)
            MaterialBanner(
              content: Text(tr(c.error!), style: const TextStyle(fontSize: kFsBody)),
              leading: Icon(Icons.error_outline, color: Theme.of(context).colorScheme.error),
              actions: [TextButton(onPressed: c.dismissError, child: Text(tr('Close')))],
            ),
          Expanded(child: _body()),
        ]),
      ),
    );
  }

  Widget _body() {
    final cs = Theme.of(context).colorScheme;
    if (_starting) {
      return Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
        const CircularProgressIndicator(),
        const SizedBox(height: 12),
        Text(tr('Starting the engine...')),
      ]));
    }
    if (_engineProblem != null) {
      final text = switch (_engineProblem) {
        'engine_not_found' => tr('The engine folder was not found. Choose it in Settings (the "engine" folder of the project).'),
        'engine_venv_missing' => tr('The engine has no .venv yet. Create it: in the engine folder, python -m venv .venv, then .venv\\Scripts\\python.exe -m pip install -e .'),
        _ => tr('The engine did not start. Run it by hand to see why: .venv\\Scripts\\python.exe -m caesura_engine serve'),
      };
      return Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Icon(Icons.power_off, size: 32, color: cs.error),
            const SizedBox(height: 8),
            Text(text, textAlign: TextAlign.center),
            const SizedBox(height: 12),
            FilledButton(onPressed: _startEngine, child: Text(tr('Try again'))),
          ]),
        ),
      );
    }
    if (!c.isOpen) {
      return Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(tr('Cut an opera into its sections'), style: TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600, color: cs.primary)),
          const SizedBox(height: 16),
          Row(mainAxisSize: MainAxisSize.min, children: [
            FilledButton.icon(key: const ValueKey('new-project'), onPressed: _new, icon: const Icon(Icons.add, size: 16), label: Text(tr('New project'))),
            const SizedBox(width: 12),
            OutlinedButton.icon(key: const ValueKey('open-project'), onPressed: _open, icon: const Icon(Icons.folder_open, size: 16), label: Text(tr('Open project'))),
          ]),
        ]),
      );
    }
    return LayoutBuilder(builder: (context, box) {
      final width = box.maxWidth;
      Widget divider(int i) => MouseRegion(
            cursor: SystemMouseCursors.resizeColumn,
            child: GestureDetector(
              behavior: HitTestBehavior.translucent,
              onHorizontalDragUpdate: (d) => setState(() {
                final delta = d.delta.dx / width;
                final a = (_shares[i] + delta).clamp(0.12, 0.7);
                final b = _shares[i + 1] - (a - _shares[i]);
                if (b >= 0.12) _shares = [..._shares]..[i] = a..[i + 1] = b;
              }),
              child: const SizedBox(width: 6, child: VerticalDivider(width: 6)),
            ),
          );
      Widget pane(int i, Widget child) => SizedBox(
            key: ValueKey('pane-$i'),
            width: (width - 12) * _shares[i],
            child: Material(color: cs.surfaceContainerLowest, child: child),
          );
      return Row(children: [
        pane(0, Column(children: [
          PaneHeader(icon: Icons.account_tree_outlined, title: tr('Divisions')),
          Expanded(child: DivisionTree(controller: c)),
        ])),
        divider(0),
        pane(1, Column(children: [
          PaneHeader(icon: Icons.graphic_eq, title: tr('Audio')),
          Expanded(
            flex: 3,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(8, 8, 8, 4),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                _WorkHeader(controller: c),
                const SizedBox(height: 8),
                Expanded(child: AudioNavigator(controller: c)),
              ]),
            ),
          ),
          PaneHeader(icon: Icons.lyrics_outlined, title: tr('Lyrics')),
          Expanded(
            flex: 1,
            child: Center(
              child: Text(tr('The lyrics come after the sectioner.'),
                  style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant)),
            ),
          ),
        ])),
        divider(1),
        pane(2, DefaultTabController(
          length: 2,
          child: Column(children: [
            Container(
              height: kPaneHeaderHeight + 6,
              decoration: BoxDecoration(color: cs.surfaceContainer, border: Border(bottom: BorderSide(color: cs.outlineVariant))),
              child: TabBar(
                labelStyle: const TextStyle(fontSize: kFsSmall, fontWeight: FontWeight.w600),
                tabs: [Tab(text: tr('Section')), Tab(text: tr('Work'))],
              ),
            ),
            Expanded(child: TabBarView(children: [SectionPanel(controller: c), WorkPanel(controller: c)])),
          ]),
        )),
      ]);
    });
  }
}

/// Cover and names of the work, above the audio.
class _WorkHeader extends StatelessWidget {
  const _WorkHeader({required this.controller});
  final OperaController controller;

  @override
  Widget build(BuildContext context) {
    final p = controller.project!;
    final cs = Theme.of(context).colorScheme;
    final coverPath = (p.json['inputs']['cover'] as Map?)?['path'] as String?;
    final album = (v(p.tags['album']) as String?) ?? '';
    return Row(children: [
      ClipRRect(
        borderRadius: BorderRadius.circular(kRadius),
        child: SizedBox.square(
          dimension: 56,
          child: coverPath != null && File(coverPath).existsSync()
              ? Image.file(File(coverPath), fit: BoxFit.cover)
              : ColoredBox(color: cs.surfaceContainerHigh, child: Icon(Icons.album, color: cs.onSurfaceVariant)),
        ),
      ),
      const SizedBox(width: 10),
      Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(p.title.isEmpty ? tr('Untitled project') : p.title,
              maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600)),
          Text([p.composer, album].where((x) => x.isNotEmpty).join('  ·  '),
              maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant)),
          Text('${p.sections.length} ${tr('sections')}  ·  ${formatTime(p.duration, tenths: false)}',
              style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
        ]),
      ),
    ]);
  }
}
