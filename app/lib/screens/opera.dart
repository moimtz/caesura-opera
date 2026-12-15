import 'package:flutter/material.dart';

import '../core/i18n.dart';
import '../core/theme.dart';

/// Opera screen: three panes 20 / 40 / 40 (tree of divisions / audio and lyrics / score text).
/// Phase 0 draws only the frame; each pane is filled in the app phase (see docs/TODO.md).
class OperaScreen extends StatelessWidget {
  const OperaScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final titles = [tr('Divisions'), tr('Audio and lyrics'), tr('Score text')];
    return Scaffold(
      appBar: AppBar(
        title: Text(tr('Untitled project'), style: const TextStyle(fontSize: kFsTitle)),
        actions: [
          TextButton(onPressed: null, child: Text(tr('Automatic cuts'))),
          TextButton(onPressed: null, child: Text(tr('Manual cuts'))),
          TextButton(onPressed: null, child: Text(tr('Export'))),
          const SizedBox(width: 8),
        ],
      ),
      body: Row(
        children: [
          for (var i = 0; i < titles.length; i++) ...[
            if (i > 0) const VerticalDivider(width: 1),
            Expanded(
              flex: (kOperaPaneShares[i] * 100).round(),
              child: _Pane(key: ValueKey('pane-$i'), title: titles[i]),
            ),
          ],
        ],
      ),
    );
  }
}

class _Pane extends StatelessWidget {
  const _Pane({super.key, required this.title});

  final String title;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(8),
      child: Align(
        alignment: Alignment.topLeft,
        child: Text(title, style: const TextStyle(fontSize: kFsSection), overflow: TextOverflow.ellipsis),
      ),
    );
  }
}
