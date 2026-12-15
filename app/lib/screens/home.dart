import 'package:flutter/material.dart';

import '../core/genres.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import 'opera.dart';
import 'settings.dart';

/// Start screen: the genre selector. Only active genres open their screen; the others say "Coming soon".
class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  void _open(BuildContext context, Genre g) {
    if (g.id == 'opera') {
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => const OperaScreen()));
    }
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: const Padding(padding: EdgeInsets.only(left: 12), child: Text('caesura-opera')),
        actions: [
          IconButton(
            key: const ValueKey('open-settings'),
            tooltip: tr('Settings'),
            icon: const Icon(Icons.settings_outlined),
            onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const SettingsScreen())),
          ),
          const SizedBox(width: kGap),
        ],
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 360),
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.all(16),
            children: [
              Text(tr('Choose a genre'),
                  style: TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600, color: cs.primary)),
              const SizedBox(height: 8),
              Card(
                elevation: 0,
                color: cs.surfaceContainerLowest,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(kRadius),
                  side: BorderSide(color: cs.outlineVariant),
                ),
                clipBehavior: Clip.antiAlias,
                child: Column(children: [
                  for (final (i, g) in kGenres.indexed) ...[
                    if (i > 0) const Divider(),
                    ListTile(
                      key: ValueKey('genre-${g.id}'),
                      enabled: g.active,
                      title: Text(g.label, style: const TextStyle(fontSize: kFsBody)),
                      subtitle: g.active ? null : Text(tr('Coming soon'), style: const TextStyle(fontSize: kFsTiny)),
                      trailing: g.active ? Icon(Icons.chevron_right, size: kIconSize, color: cs.primary) : null,
                      onTap: g.active ? () => _open(context, g) : null,
                    ),
                  ],
                ]),
              ),
              const SizedBox(height: 12),
              Text('v$kAppVersion',
                  style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant), textAlign: TextAlign.center),
            ],
          ),
        ),
      ),
    );
  }
}
