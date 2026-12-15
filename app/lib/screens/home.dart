import 'package:flutter/material.dart';

import '../core/genres.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import 'opera.dart';

/// Start screen: the genre selector. Only active genres open their screen; the others say "Coming soon".
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  void _open(Genre g) {
    if (g.id == 'opera') {
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => const OperaScreen()));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('caesura-opera', style: TextStyle(fontSize: kFsTitle)),
        actions: [
          PopupMenuButton<String>(
            tooltip: tr('Language'),
            icon: const Icon(Icons.language),
            onSelected: (code) => setState(() => setUiLang(code)),
            itemBuilder: (_) => [
              for (final e in uiLanguages.entries) PopupMenuItem(value: e.key, child: Text(e.value)),
            ],
          ),
        ],
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 360),
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.all(16),
            children: [
              Text(tr('Choose a genre'), style: const TextStyle(fontSize: kFsSection)),
              const SizedBox(height: 8),
              for (final g in kGenres)
                ListTile(
                  key: ValueKey('genre-${g.id}'),
                  enabled: g.active,
                  title: Text(g.label),
                  subtitle: g.active ? null : Text(tr('Coming soon')),
                  onTap: g.active ? () => _open(g) : null,
                ),
              const SizedBox(height: 8),
              Text('v$kAppVersion', style: const TextStyle(fontSize: kFsTiny), textAlign: TextAlign.center),
            ],
          ),
        ),
      ),
    );
  }
}
