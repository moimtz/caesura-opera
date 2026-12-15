import 'package:flutter/material.dart';

import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/theme.dart';
import 'commit_field.dart';

/// Kind names shown in the interface (English; translated with tr).
const kKindLabels = {
  'overture': 'Overture', 'prelude': 'Prelude', 'introduzione': 'Introduction', 'scena': 'Scene',
  'recitativo': 'Recitative', 'recitativo_accompagnato': 'Accompanied recitative', 'arioso': 'Arioso',
  'aria': 'Aria', 'cavatina': 'Cavatina', 'cabaletta': 'Cabaletta', 'canzonetta': 'Canzonetta', 'ballata': 'Ballad',
  'romanza': 'Romance', 'duettino': 'Duettino', 'duetto': 'Duet', 'terzetto': 'Trio', 'quartetto': 'Quartet',
  'quintetto': 'Quintet', 'sestetto': 'Sextet', 'settetto': 'Septet', 'coro': 'Chorus',
  'duetto_con_coro': 'Duet with chorus', 'aria_con_coro': 'Aria with chorus', 'movement': 'Movement (tempo)',
  'intermezzo': 'Intermezzo', 'ballet': 'Ballet', 'other': 'Other',
};

/// The selected section: its final name and every field that builds it.
class SectionPanel extends StatelessWidget {
  const SectionPanel({super.key, required this.controller});
  final OperaController controller;

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final s = c.selected;
    final cs = Theme.of(context).colorScheme;
    if (s == null) {
      return Center(child: Text(tr('Select a section in the tree.'), style: TextStyle(color: cs.onSurfaceVariant)));
    }
    final name = c.names[s.id];
    final warnings = [for (final w in (name?['warnings'] as List?) ?? const []) '$w'];
    final cast = c.project!.cast;
    return ListView(padding: const EdgeInsets.all(12), children: [
      // the final name, as it will be written
      Text((name?['title'] as String?) ?? '', key: const ValueKey('final-title'),
          style: TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600, color: cs.primary)),
      const SizedBox(height: 2),
      Text('${tr('Track')} ${name?['track'] ?? '-'}  ·  ${(name?['path'] as String?) ?? ''}',
          style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
      for (final w in warnings)
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Row(children: [
            Icon(Icons.warning_amber, size: 14, color: cs.tertiary),
            const SizedBox(width: 4),
            Expanded(child: Text(tr(w), style: TextStyle(fontSize: kFsSmall, color: cs.tertiary))),
          ]),
        ),
      const Divider(height: 24),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(
          width: 90,
          child: CommitField(
            key: ValueKey('number-${s.id}'),
            label: tr('Number'),
            hint: 'IV, Xb',
            value: s.numberLabel ?? '',
            onCommit: (v) => c.setNumber(s.id, v),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: DropdownButtonFormField<String>(
              key: ValueKey('kind-${s.id}'),
              initialValue: s.kind,
              isExpanded: true,
              decoration: InputDecoration(labelText: tr('Kind')),
              style: TextStyle(fontSize: kFsBody, color: cs.onSurface),
              items: [for (final k in kSectionKinds) DropdownMenuItem(value: k, child: Text(tr(kKindLabels[k] ?? k)))],
              onChanged: (k) => k == null ? null : c.setSection(s.id, {'kind': k}),
            ),
          ),
        ),
      ]),
      CommitField(
        key: ValueKey('incipit-${s.id}'),
        label: tr('Incipit'),
        hint: tr('First phrase, with its punctuation'),
        value: s.incipit,
        onCommit: (v) => c.setSection(s.id, {'incipit': v}),
      ),
      if (s.kind == 'movement')
        CommitField(
          key: ValueKey('tempo-${s.id}'),
          label: tr('Tempo marking'),
          hint: 'Allegro assai',
          value: s.tempo ?? '',
          onCommit: (v) => c.setSection(s.id, {'tempo_marking': v}),
        ),
      if (kKindsWithSingers.contains(s.kind)) ...[
        Text(tr('Singers'), style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant)),
        const SizedBox(height: 4),
        if (cast.isEmpty)
          Text(tr('Add the characters in the Work tab.'), style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant))
        else
          Wrap(spacing: 6, runSpacing: 4, children: [
            for (final ch in cast)
              FilterChip(
                label: Text('${ch['name']}', style: const TextStyle(fontSize: kFsSmall)),
                selected: s.characters.contains(ch['id']),
                onSelected: (on) {
                  final ids = [...s.characters];
                  on ? ids.add(ch['id'] as String) : ids.remove(ch['id']);
                  c.setSection(s.id, {'characters': ids});
                },
              ),
          ]),
        const SizedBox(height: 10),
      ],
      CommitField(
        key: ValueKey('title-${s.id}'),
        label: tr('Title (manual)'),
        hint: tr('Empty: built from the fields above'),
        value: s.titleOverride ?? '',
        onCommit: (v) => c.setSection(s.id, {'title': v}),
      ),
      const Divider(height: 20),
      Text(tr('Cuts'), style: TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant)),
      const SizedBox(height: 4),
      _CutRow(label: tr('Start'), time: s.start, onSet: () => c.moveCut(s.id, 'start', c.position)),
      _CutRow(label: tr('End'), time: s.end, onSet: () => c.moveCut(s.id, 'end', c.position)),
      Padding(
        padding: const EdgeInsets.only(top: 2),
        child: Text('${tr('Duration')}: ${formatTime(s.duration)}', style: const TextStyle(fontSize: kFsSmall)),
      ),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, children: [
        OutlinedButton(onPressed: () => c.mergeNext(s.id), child: Text(tr('Join with the next section'))),
        OutlinedButton(onPressed: () => c.newAct(s.id), child: Text(tr('Start a new act here'))),
      ]),
    ]);
  }
}

class _CutRow extends StatelessWidget {
  const _CutRow({required this.label, required this.time, required this.onSet});
  final String label;
  final double time;
  final VoidCallback onSet;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 4),
        child: Row(children: [
          SizedBox(width: 60, child: Text(label, style: const TextStyle(fontSize: kFsBody))),
          Text(formatTime(time), style: const TextStyle(fontSize: kFsBody, fontFeatures: [FontFeature.tabularFigures()])),
          const Spacer(),
          TextButton(onPressed: onSet, child: Text(tr('Set at the cursor'))),
        ]),
      );
}
