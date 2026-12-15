import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/app_state.dart';
import '../core/i18n.dart';
import '../core/pick.dart';
import '../core/theme.dart';

/// Settings: language, palette and mode (System / Light / Dark).
class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    final cs = Theme.of(context).colorScheme;
    Widget section(String t) => Padding(
          padding: const EdgeInsets.fromLTRB(16, 20, 16, 4),
          child: Text(t, style: TextStyle(fontSize: kFsSection, fontWeight: FontWeight.w600, color: cs.primary)),
        );
    return Scaffold(
      appBar: AppBar(title: Text(tr('Settings'))),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 640),
          child: ListView(
            padding: const EdgeInsets.only(bottom: 24),
            children: [
              section(tr('Interface')),
              ListTile(
                title: Text(tr('Language')),
                trailing: DropdownButton<String>(
                  key: const ValueKey('settings-language'),
                  value: uiLang,
                  isDense: true,
                  underline: const SizedBox(),
                  items: [
                    for (final e in uiLanguages.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
                  ],
                  onChanged: (v) => v == null ? null : s.setLanguage(v),
                ),
              ),
              section(tr('Appearance')),
              ListTile(
                title: Text(tr('Mode')),
                subtitle: Text(tr('System follows the light or dark mode of Windows.')),
                trailing: SegmentedButton<ThemeMode>(
                  key: const ValueKey('settings-mode'),
                  showSelectedIcon: false,
                  segments: [
                    ButtonSegment(value: ThemeMode.system, label: Text(tr('System'))),
                    ButtonSegment(value: ThemeMode.light, label: Text(tr('Light'))),
                    ButtonSegment(value: ThemeMode.dark, label: Text(tr('Dark'))),
                  ],
                  selected: {s.themeMode},
                  onSelectionChanged: (v) => s.setTheme(v.first),
                ),
              ),
              ListTile(
                title: Text(tr('Palette')),
                subtitle: Text(tr('Colours of the app; each palette has a light and a dark version.')),
                trailing: DropdownButton<String>(
                  key: const ValueKey('settings-palette'),
                  value: s.palette.id,
                  isDense: true,
                  underline: const SizedBox(),
                  items: [
                    for (final p in kPalettes)
                      DropdownMenuItem(
                        value: p.id,
                        child: Row(mainAxisSize: MainAxisSize.min, children: [
                          PaletteSwatch(p),
                          const SizedBox(width: 8),
                          Text(tr(p.name)),
                        ]),
                      ),
                  ],
                  onChanged: (id) => id == null ? null : s.setPalette(paletteById(id)),
                ),
              ),
              section(tr('Folders')),
              for (final (key, title, help, value) in [
                ('library_folder', tr('Music library'), tr('Its people (SURNAME, Name folders and tags) are the list of names to follow.'), s.libraryFolder),
                ('export_folder', tr('Export destination'), tr('Where the export dialog starts (usually the library).'), s.exportFolder),
                ('engine_folder', tr('Engine'), tr('The "engine" folder of caesura-opera. Empty: found next to the app.'), s.engineFolder),
              ])
                ListTile(
                  key: ValueKey('settings-$key'),
                  title: Text(title),
                  subtitle: Text(value.isEmpty ? help : value),
                  trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                    if (value.isNotEmpty)
                      IconButton(tooltip: tr('Clear'), icon: const Icon(Icons.close, size: 16), onPressed: () => s.setFolder(key, '')),
                    OutlinedButton(
                      onPressed: () async {
                        final d = await pickFolder(title: title);
                        if (d != null) await s.setFolder(key, d);
                      },
                      child: Text(tr('Choose')),
                    ),
                  ]),
                ),
              const SizedBox(height: 16),
              Center(
                child: Text('caesura-opera v$kAppVersion',
                    style: TextStyle(fontSize: kFsTiny, color: cs.onSurfaceVariant)),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
