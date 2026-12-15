import 'package:flutter/material.dart';

import '../core/i18n.dart';
import '../core/theme.dart';

/// Opera screen: three panes 20 / 40 / 40 (tree of divisions / audio and lyrics / score text).
/// Phase 0 draws only the frame; each pane is filled in the app phase (see docs/TODO.md).
class OperaScreen extends StatelessWidget {
  const OperaScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final panes = [
      (Icons.account_tree_outlined, tr('Divisions')),
      (Icons.graphic_eq, tr('Audio and lyrics')),
      (Icons.library_music_outlined, tr('Score text')),
    ];
    return Scaffold(
      appBar: AppBar(
        title: Text(tr('Untitled project')),
        actions: [
          OutlinedButton(onPressed: null, child: Text(tr('Automatic cuts'))),
          const SizedBox(width: kGap),
          OutlinedButton(onPressed: null, child: Text(tr('Manual cuts'))),
          const SizedBox(width: 16),
          FilledButton(onPressed: null, child: Text(tr('Export'))),
          const SizedBox(width: 12),
        ],
      ),
      body: Row(
        children: [
          for (var i = 0; i < panes.length; i++) ...[
            if (i > 0) const VerticalDivider(),
            Expanded(
              flex: (kOperaPaneShares[i] * 100).round(),
              child: ColoredBox(
                key: ValueKey('pane-$i'),
                color: Theme.of(context).colorScheme.surfaceContainerLowest,
                child: Column(children: [
                  PaneHeader(icon: panes[i].$1, title: panes[i].$2),
                  const Expanded(child: SizedBox()),
                ]),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
