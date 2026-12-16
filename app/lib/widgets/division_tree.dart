import 'package:flutter/material.dart';

import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/theme.dart';

/// Tree of divisions: Acts > Numbers > Sections, in the style of the library app's tree ([+]/[-] boxes, guide
/// lines, 28 px rows, 16 px indent). A section shows its final title; a click selects it, moves
/// the cursor to it and fits it in the spectrogram; while playing, the section of the cursor is the one lit.
class DivisionTree extends StatefulWidget {
  const DivisionTree({super.key, required this.controller});
  final OperaController controller;

  @override
  State<DivisionTree> createState() => _DivisionTreeState();
}

class _Row {
  _Row({required this.key, required this.depth, required this.label, required this.lines, this.section,
      this.expandable = false, this.warning = false, this.manual = false, this.holds = const {}});
  final String key;
  final int depth;
  final String label;
  final List<bool> lines; // for each level above the parent: its ancestor has siblings below, so its line goes on
  final SectionRef? section;
  final bool expandable;
  final bool warning;
  final bool manual;
  final Set<String> holds; // ids of the sections under an act or a number
  bool last = false;
}

class _DivisionTreeState extends State<DivisionTree> {
  final _collapsed = <String>{};
  final _scroll = ScrollController();
  String? _lit; // the section last brought into view

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  /// Brings the highlighted row into view when the highlight moves (the cursor went into another section).
  void _reveal(int row) {
    if (!mounted || !_scroll.hasClients) return;
    final p = _scroll.position, top = row * kTreeRowHeight;
    if (top >= p.pixels && top + kTreeRowHeight <= p.pixels + p.viewportDimension) return;
    _scroll.animateTo((top - p.viewportDimension / 3).clamp(0.0, p.maxScrollExtent),
        duration: const Duration(milliseconds: 200), curve: Curves.easeOut);
  }

  List<_Row> _rows(ProjectView p) {
    final c = widget.controller;
    final rows = <_Row>[];
    final acts = p.acts;
    for (final (ai, act) in acts.indexed) {
      final actKey = 'a$act';
      // the act's folder name, as the conventions write it ("Atto II"), from the path of its first section
      final first = p.sections.firstWhere((s) => s.act == act);
      final parts = ((c.names[first.id]?['path'] as String?) ?? '').split('/');
      final actLabel = parts.length >= 2 ? parts[parts.length - 2] : roman(act);
      rows.add(_Row(key: actKey, depth: 0, label: actLabel, lines: const [], expandable: true,
          holds: {for (final s in p.sections) if (s.act == act) s.id})..last = ai == acts.length - 1);
      if (_collapsed.contains(actKey)) continue;
      // numbers: consecutive sections of the act with the same label
      final groups = <(String?, List<SectionRef>)>[];
      for (final s in p.sections.where((s) => s.act == act)) {
        if (groups.isNotEmpty && s.numberLabel != null && groups.last.$1 == s.numberLabel) {
          groups.last.$2.add(s);
        } else {
          groups.add((s.numberLabel, [s]));
        }
      }
      for (final (gi, (label, secs)) in groups.indexed) {
        final groupLast = gi == groups.length - 1;
        if (label == null || secs.length == 1) {
          final s = secs.single;
          rows.add(_section(c, s, 1, const [])..last = groupLast);
          continue;
        }
        final key = '$actKey-$gi';
        rows.add(_Row(key: key, depth: 1, label: '$label.', lines: const [], expandable: true,
            holds: {for (final s in secs) s.id})..last = groupLast);
        if (_collapsed.contains(key)) continue;
        for (final (si, s) in secs.indexed) {
          rows.add(_section(c, s, 2, [!groupLast])..last = si == secs.length - 1);
        }
      }
    }
    return rows;
  }

  _Row _section(OperaController c, SectionRef s, int depth, List<bool> lines) {
    final name = c.names[s.id];
    final title = (name?['title'] as String?) ?? s.incipit;
    final warnings = (name?['warnings'] as List?) ?? const [];
    return _Row(key: s.id, depth: depth, label: title.isEmpty ? tr('(untitled)') : title, lines: lines, section: s,
        warning: warnings.isNotEmpty, manual: s.hasManualEdits);
  }

  Future<void> _menu(BuildContext context, Offset at, SectionRef s) async {
    final c = widget.controller;
    final choice = await showMenu<String>(
      context: context,
      position: RelativeRect.fromLTRB(at.dx, at.dy, at.dx, at.dy),
      items: [
        PopupMenuItem(value: 'split', child: Text(tr('Cut at the cursor (M)'))),
        PopupMenuItem(value: 'merge', child: Text(tr('Join with the next section'))),
        PopupMenuItem(value: 'act', child: Text(tr('Start a new act here'))),
      ],
    );
    switch (choice) {
      case 'split':
        await c.splitAtCursor();
      case 'merge':
        await c.mergeNext(s.id);
      case 'act':
        await c.newAct(s.id);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = c.project;
    if (p == null) return const SizedBox();
    final cs = Theme.of(context).colorScheme;
    final rows = _rows(p);
    if (rows.isEmpty) {
      return Padding(
        padding: const EdgeInsets.all(12),
        child: Text(tr('No sections yet. Press "Manual cuts" or import Audacity labels.'),
            style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant)),
      );
    }
    // a closed act or number is lit in the place of the section it hides
    bool lit(_Row r) => r.section != null ? r.section!.id == c.selectedId : _collapsed.contains(r.key) && r.holds.contains(c.selectedId);
    if (_lit != c.selectedId) {
      _lit = c.selectedId;
      final row = rows.indexWhere(lit);
      if (row >= 0) WidgetsBinding.instance.addPostFrameCallback((_) => _reveal(row));
    }
    return LayoutBuilder(builder: (context, box) {
      final indent = box.maxWidth < 220 ? kTreeIndent * 0.6 : kTreeIndent;
      return ListView.builder(
        key: const ValueKey('division-tree'),
        controller: _scroll,
        itemCount: rows.length,
        itemExtent: kTreeRowHeight,
        itemBuilder: (context, i) {
          final r = rows[i];
          final selected = lit(r);
          final playing = r.section != null && p.at(c.position)?.id == r.section!.id;
          return GestureDetector(
            onSecondaryTapDown: r.section == null ? null : (d) => _menu(context, d.globalPosition, r.section!),
            child: InkWell(
              key: ValueKey('tree-${r.key}'),
              onTap: () {
                if (r.section != null) {
                  c.select(r.section!.id, fit: true);
                } else {
                  setState(() => _collapsed.contains(r.key) ? _collapsed.remove(r.key) : _collapsed.add(r.key));
                }
              },
              child: Container(
                color: selected ? cs.secondaryContainer : null,
                padding: const EdgeInsets.only(left: 6, right: 6),
                child: Row(children: [
                  CustomPaint(
                    size: Size(indent * r.depth + 14, kTreeRowHeight),
                    painter: _GuidePainter(r, indent, cs.outlineVariant),
                    child: SizedBox(
                      width: indent * r.depth + 14,
                      child: Align(
                        alignment: Alignment.centerRight,
                        child: r.expandable ? _Box(open: !_collapsed.contains(r.key)) : const SizedBox(width: 11),
                      ),
                    ),
                  ),
                  const SizedBox(width: kGap),
                  if (playing) Padding(padding: const EdgeInsets.only(right: 4), child: Icon(Icons.play_arrow, size: 13, color: cs.primary)),
                  Expanded(
                    child: Text(r.label,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: kFsBody,
                          fontWeight: r.section == null ? FontWeight.w600 : FontWeight.normal,
                          color: r.section == null ? cs.primary : cs.onSurface,
                        )),
                  ),
                  if (r.manual) Tooltip(message: tr('Edited by hand'), child: Icon(Icons.edit, size: 12, color: cs.onSurfaceVariant)),
                  if (r.warning)
                    Tooltip(
                      message: [for (final w in (c.names[r.key]?['warnings'] as List? ?? const [])) tr('$w')].join('\n'),
                      child: Padding(padding: const EdgeInsets.only(left: 4), child: Icon(Icons.warning_amber, size: 14, color: cs.tertiary)),
                    ),
                ]),
              ),
            ),
          );
        },
      );
    });
  }
}

class _Box extends StatelessWidget {
  const _Box({required this.open});
  final bool open;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Container(
      width: 11,
      height: 11,
      decoration: BoxDecoration(color: cs.surface, border: Border.all(color: cs.outline, width: 1)),
      child: Icon(open ? Icons.remove : Icons.add, size: 9, color: cs.onSurfaceVariant),
    );
  }
}

class _GuidePainter extends CustomPainter {
  _GuidePainter(this.row, this.indent, this.color);
  final _Row row;
  final double indent;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..strokeWidth = 1;
    final mid = size.height / 2;
    for (var level = 0; level < row.depth - 1 && level < row.lines.length; level++) {
      if (row.lines[level]) {
        final x = indent * level + 8.5;
        canvas.drawLine(Offset(x, 0), Offset(x, size.height), paint);
      }
    }
    if (row.depth > 0) {
      final x = indent * (row.depth - 1) + 8.5;
      canvas.drawLine(Offset(x, 0), Offset(x, row.last ? mid : size.height), paint);
      canvas.drawLine(Offset(x, mid), Offset(size.width - (row.expandable ? 11 : 0), mid), paint);
    }
  }

  @override
  bool shouldRepaint(_GuidePainter old) => old.row != row || old.color != color;
}
