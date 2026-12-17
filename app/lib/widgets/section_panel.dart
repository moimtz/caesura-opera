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

/// Why the app cuts at a place (the rules of the analysis, score_cuts/reasons.py).
const kCutRules = {
  'act': 'an act begins', 'number': 'printed number', 'contents': 'in the table of contents',
  'double_meter': 'double barline with a new time signature', 'double': 'double barline', 'heading': 'printed title',
  'scene': 'new scene', 'to_secco': 'a dry recitative begins', 'from_secco': 'a dry recitative ends', 'tempo': 'new tempo',
  'key': 'new key', 'dry_changes': 'the sound changes between recitative and orchestra', 'applause': 'applause ends',
  'pause': 'there is a pause', 'phrase_goes_on': 'someone is singing across it', 'just_begun': 'very near the place before',
};

/// The fields of the selected section, under the audio: its final name on top, the fields that build it,
/// and the actions on it.
class SectionFields extends StatelessWidget {
  const SectionFields({super.key, required this.controller});
  final OperaController controller;

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final p = c.project!;
    final s = c.selected;
    final cs = Theme.of(context).colorScheme;
    if (s == null) {
      return Padding(
        padding: const EdgeInsets.all(12),
        child: Text(tr('Select a section in the tree.'), style: TextStyle(color: cs.onSurfaceVariant)),
      );
    }
    final name = c.names[s.id];
    final warnings = [for (final w in (name?['warnings'] as List?) ?? const []) '$w'];
    final i = p.sections.indexWhere((x) => x.id == s.id);
    final previous = i > 0 ? p.sections[i - 1] : null;
    final singers = [
      for (final id in s.characters) '${p.cast.firstWhere((ch) => ch['id'] == id, orElse: () => {'name': id})['name']}'
    ].join(', ');
    final computed = (name?['title'] as String?) ?? '';

    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(computed.isEmpty ? tr('(untitled)') : computed, key: const ValueKey('final-title'),
          style: TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600, color: cs.primary)),
      Text('${tr('Track')} ${name?['track'] ?? '-'}  ·  ${(name?['path'] as String?) ?? ''}',
          maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
      if (s.why.isNotEmpty)
        Tooltip(
          message: tr('How often a place like this was a cut in the operas the app learnt from'),
          child: Text(
              '${tr('Cut here because')}: ${[for (final (rule, share) in s.why) '${tr(kCutRules[rule] ?? rule)} (${(share * 100).round()} %)'].join(' · ')}',
              key: const ValueKey('cut-why'), style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
        ),
      for (final w in warnings)
        Padding(
          padding: const EdgeInsets.only(top: 2),
          child: Row(children: [
            Icon(Icons.warning_amber, size: 14, color: cs.tertiary),
            const SizedBox(width: 4),
            Expanded(child: Text(tr(w), style: TextStyle(fontSize: kFsSmall, color: cs.tertiary))),
          ]),
        ),
      const SizedBox(height: 12),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(
          width: 96,
          child: CommitField(
            key: ValueKey('number-${s.id}'),
            label: tr('Number'),
            value: s.numberLabel ?? '',
            suggestion: s.numberLabel == null ? previous?.numberLabel : null,
            onCommit: (v) => c.setNumber(s.id, v),
          ),
        ),
        const SizedBox(width: 10),
        SizedBox(
          width: 200,
          child: Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: DropdownButtonFormField<String>(
              key: ValueKey('kind-${s.id}-${s.kind}'),
              initialValue: s.kind,
              isExpanded: true,
              decoration: InputDecoration(labelText: tr('Kind')),
              style: TextStyle(fontSize: kFsBody, color: cs.onSurface),
              items: [for (final k in kSectionKinds) DropdownMenuItem(value: k, child: Text(tr(kKindLabels[k] ?? k)))],
              onChanged: (k) => k == null ? null : c.setSection(s.id, {'kind': k}),
            ),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: CommitField(
            key: ValueKey('incipit-${s.id}'),
            label: tr('Incipit'),
            value: s.incipit,
            onCommit: (v) => c.setSection(s.id, {'incipit': v}),
          ),
        ),
      ]),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (s.kind == 'movement') ...[
          SizedBox(
            width: 200,
            child: CommitField(
              key: ValueKey('tempo-${s.id}'),
              label: tr('Tempo marking'),
              value: s.tempo ?? '',
              suggestion: s.tempo == null ? previous?.tempo : null,
              complete: (text) => c.engine.complete('tempos', text, null),
              onCommit: (v) => c.setSection(s.id, {'tempo_marking': v}),
            ),
          ),
          const SizedBox(width: 10),
        ],
        if (kKindsWithSingers.contains(s.kind)) ...[
          SizedBox(
            width: 220,
            child: CommitField(
              key: ValueKey('singers-${s.id}'),
              label: tr('Singers'),
              value: singers,
              complete: (text) async {
                // complete the last name typed (after the last comma) from the cast
                final parts = text.split(',');
                final last = parts.last.trim().toLowerCase();
                if (last.isEmpty) return <String>[];
                final names = [for (final ch in p.cast) '${ch['name']}'];
                final hit = names.where((n) => n.toLowerCase().startsWith(last)).firstOrNull;
                if (hit == null) return <String>[];
                return [[...parts.sublist(0, parts.length - 1).map((x) => x.trim()), hit].join(', ')];
              },
              onCommit: (v) => c.setSingers(s.id, v.split(',')),
            ),
          ),
          const SizedBox(width: 10),
        ],
        Expanded(
          child: CommitField(
            key: ValueKey('title-${s.id}'),
            label: tr('Title'),
            value: s.titleOverride ?? computed,
            // written by hand, it stays as written; emptied, it is built from the other fields again
            onCommit: (v) => c.setSection(s.id, {'title': v.trim()}),
            suffix: s.titleOverride == null
                ? null
                : IconButton(
                    key: const ValueKey('suggested-title'),
                    tooltip: tr('Use the suggested title'),
                    icon: const Icon(Icons.refresh, size: 16),
                    onPressed: () => c.setSection(s.id, {'title': ''}),
                  ),
          ),
        ),
      ]),
      Wrap(spacing: 8, runSpacing: 8, children: [
        OutlinedButton(onPressed: () => c.mergeNext(s.id), child: Text(tr('Join with the next section'))),
        OutlinedButton(onPressed: () => c.newAct(s.id), child: Text(tr('Start a new act here'))),
      ]),
    ]);
  }
}
