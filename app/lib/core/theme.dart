import 'package:flutter/material.dart';

// ============================================================================================================
//  LOOK OF THE APP. Change these values to fine-tune it (save, then "r" in `flutter run` to see the change).
// ============================================================================================================

/// Version shown in the app (keep it equal to `version:` in pubspec.yaml and to the engine's `__version__`).
const kAppVersion = '0.1.0';

/// Type scale, from the biggest to the smallest. The whole app uses only these sizes.
const kFsTitle = 17.0; //   window titles, top bar
const kFsSection = 14.0; // pane titles
const kFsBody = 13.0; //    general text: tree, lists, menus
const kFsSmall = 12.0; //   labels, buttons
const kFsTiny = 11.0; //    secondary details

/// Opera screen: share of the width of each pane (tree / audio and lyrics / score text). They add up to 1.
const kOperaPaneShares = [0.20, 0.40, 0.40];

ThemeData buildTheme() {
  final base = ThemeData(colorSchemeSeed: const Color(0xFF6B4E2E), useMaterial3: true);
  return base.copyWith(
    textTheme: base.textTheme.copyWith(
      titleMedium: base.textTheme.titleMedium?.copyWith(fontSize: kFsTitle),
      titleSmall: base.textTheme.titleSmall?.copyWith(fontSize: kFsSection),
      bodyMedium: base.textTheme.bodyMedium?.copyWith(fontSize: kFsBody),
      bodySmall: base.textTheme.bodySmall?.copyWith(fontSize: kFsSmall),
      labelSmall: base.textTheme.labelSmall?.copyWith(fontSize: kFsTiny),
    ),
  );
}
