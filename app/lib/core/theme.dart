import 'package:flutter/material.dart';

// ============================================================================================================
//  LOOK OF THE APP. Change these values to fine-tune it (save, then "r" in `flutter run` to see the change).
// ============================================================================================================

/// Version shown in the app (keep it equal to `version:` in pubspec.yaml and to the engine's `__version__`).
const kAppVersion = '0.1.0';

/// Type scale, from the biggest to the smallest. The whole app uses only these sizes, so the hierarchy stays
/// the same everywhere: change one value and every text of that level changes.
const kFsTitle = 17.0; //   window titles, top bar
const kFsSection = 14.0; // section titles of Settings, headings
const kFsBody = 13.0; //    general text: tree, lists, menus, lyrics
const kFsSmall = 12.0; //   labels, buttons
const kFsTiny = 11.0; //    secondary details, pane headers, notes under a box

/// Height of buttons with text and of the boxes next to them.
const kButtonHeight = 28.0;
const kControlHeight = 28.0;

/// Corner radius of buttons, boxes and cards.
const kRadius = 8.0;

/// Space between small controls (smaller = more compact).
const kGap = 6.0;

/// Height of the header of each pane ("DIVISIONS", "SCORE TEXT"...).
const kPaneHeaderHeight = 30.0;

/// Tree of divisions: row height and indentation per level (as in the library app's tree).
const kTreeRowHeight = 28.0;
const kTreeIndent = 16.0;

/// Opera screen: share of the width of each pane (tree / audio and section / tags and score). They add up to 1.
const kOperaPaneShares = [0.19, 0.44, 0.37];

/// Time the mouse must rest on something before its tooltip appears.
const kTooltipDelay = Duration(seconds: 2);

/// Height of the options of the dropdowns and menus.
const kMenuItemHeight = 36.0;

/// Size of the small icons (pane headers, info buttons).
const kIconSize = 17.0;

/// Transparency of secondary things (hints in the boxes, pane header titles): 0 = invisible, 1 = solid.
const kHintAlpha = 0.55;
const kFaintAlpha = 0.6;

// ============================================================================================================

ThemeData buildTheme(Brightness b, [AppPalette palette = defaultPalette]) {
  final p = b == Brightness.dark ? palette.dark : palette.light;
  final cs = p.scheme(b);
  final base = ThemeData(
    useMaterial3: true,
    colorScheme: cs,
    visualDensity: VisualDensity.compact,
    scaffoldBackgroundColor: p.background,
    extensions: [p],
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(kRadius));
  final border = BorderSide(color: cs.outlineVariant);
  const pad = EdgeInsets.symmetric(horizontal: 12, vertical: 4);
  const minSize = Size(0, kButtonHeight);
  const label = TextStyle(fontSize: kFsSmall, fontWeight: FontWeight.w600);
  // buttons: framed, rounded, background a bit lighter than the page
  final framed = ButtonStyle(
    shape: WidgetStatePropertyAll(shape),
    side: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.disabled)
        ? BorderSide(color: cs.outlineVariant.withValues(alpha: 0.5))
        : border),
    backgroundColor: WidgetStateProperty.resolveWith(
        (s) => s.contains(WidgetState.disabled) ? cs.surfaceContainerLow : cs.surfaceContainerHigh),
    padding: const WidgetStatePropertyAll(pad),
    minimumSize: const WidgetStatePropertyAll(minSize),
    visualDensity: VisualDensity.standard,
    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
    textStyle: const WidgetStatePropertyAll(label),
  );
  final m = Typography.material2021().englishLike.merge(base.textTheme);
  TextStyle? sz(TextStyle? s, double size, [FontWeight? w]) => s?.copyWith(fontSize: size, fontWeight: w, height: 1.35);
  final text = m.copyWith(
    headlineSmall: sz(m.headlineSmall, kFsTitle + 1),
    titleLarge: sz(m.titleLarge, kFsTitle, FontWeight.w600),
    titleMedium: sz(m.titleMedium, kFsSection + 1, FontWeight.w600),
    titleSmall: sz(m.titleSmall, kFsSection, FontWeight.w600),
    bodyLarge: sz(m.bodyLarge, kFsBody),
    bodyMedium: sz(m.bodyMedium, kFsBody),
    bodySmall: sz(m.bodySmall, kFsTiny),
    labelLarge: sz(m.labelLarge, kFsSmall, FontWeight.w600),
    labelMedium: sz(m.labelMedium, kFsSmall),
    labelSmall: sz(m.labelSmall, kFsTiny),
  );
  return base.copyWith(
    textTheme: text,
    appBarTheme: AppBarTheme(
      titleSpacing: 4,
      backgroundColor: cs.surfaceContainer,
      surfaceTintColor: Colors.transparent,
      shape: Border(bottom: BorderSide(color: cs.outlineVariant)),
      titleTextStyle: TextStyle(fontSize: kFsTitle + 1, fontWeight: FontWeight.w600, color: cs.onSurface),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(style: framed),
    textButtonTheme: TextButtonThemeData(style: framed),
    // main buttons (Export, Save, Open...): the palette's action colour
    filledButtonTheme: FilledButtonThemeData(
      style: ButtonStyle(
        backgroundColor: WidgetStateProperty.resolveWith(
            (s) => s.contains(WidgetState.disabled) ? p.action.withValues(alpha: 0.35) : p.action),
        foregroundColor: WidgetStateProperty.resolveWith(
            (s) => s.contains(WidgetState.disabled) ? p.onAction.withValues(alpha: 0.7) : p.onAction),
        iconColor: WidgetStatePropertyAll(p.onAction),
        shape: WidgetStatePropertyAll(shape),
        padding: const WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 14, vertical: 4)),
        minimumSize: const WidgetStatePropertyAll(minSize),
        visualDensity: VisualDensity.standard,
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
        textStyle: const WidgetStatePropertyAll(label),
      ),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: ButtonStyle(
        visualDensity: VisualDensity.compact,
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
        textStyle: const WidgetStatePropertyAll(TextStyle(fontSize: kFsSmall)),
        side: WidgetStatePropertyAll(border),
      ),
    ),
    iconButtonTheme: const IconButtonThemeData(style: ButtonStyle(iconSize: WidgetStatePropertyAll(20))),
    inputDecorationTheme: InputDecorationTheme(
      isDense: true,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(kRadius)),
      contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 11),
      hintStyle: TextStyle(fontSize: kFsBody, color: cs.onSurfaceVariant.withValues(alpha: kHintAlpha)),
      labelStyle: TextStyle(fontSize: kFsBody, color: cs.onSurfaceVariant),
      floatingLabelStyle: TextStyle(fontSize: kFsSmall, color: cs.primary),
    ),
    cardTheme: CardThemeData(shape: shape),
    dividerTheme: DividerThemeData(color: cs.outlineVariant, space: 1, thickness: 1),
    dialogTheme: DialogThemeData(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(kRadius * 1.5)),
      titleTextStyle: TextStyle(fontSize: kFsTitle, fontWeight: FontWeight.w600, color: cs.onSurface),
      contentTextStyle: TextStyle(fontSize: kFsBody, height: 1.4, color: cs.onSurface),
    ),
    menuTheme: const MenuThemeData(
      style: MenuStyle(
        padding: WidgetStatePropertyAll(EdgeInsets.symmetric(vertical: 6)),
        visualDensity: VisualDensity(horizontal: -2, vertical: -2),
      ),
    ),
    menuButtonTheme: const MenuButtonThemeData(
      style: ButtonStyle(
        minimumSize: WidgetStatePropertyAll(Size(0, kMenuItemHeight + 8)),
        padding: WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 16)),
        visualDensity: VisualDensity(horizontal: 0, vertical: -2),
        side: WidgetStatePropertyAll(BorderSide.none),
        backgroundColor: WidgetStatePropertyAll(Colors.transparent),
        shape: WidgetStatePropertyAll(RoundedRectangleBorder()),
        textStyle: WidgetStatePropertyAll(TextStyle(fontSize: kFsBody)),
      ),
    ),
    popupMenuTheme: const PopupMenuThemeData(labelTextStyle: WidgetStatePropertyAll(TextStyle(fontSize: kFsBody))),
    listTileTheme: const ListTileThemeData(dense: true),
    tooltipTheme: TooltipThemeData(
      waitDuration: kTooltipDelay,
      textStyle: TextStyle(fontSize: kFsSmall, color: cs.onInverseSurface),
      decoration: BoxDecoration(color: cs.inverseSurface.withValues(alpha: 0.94), borderRadius: BorderRadius.circular(6)),
    ),
  );
}

// ------------------------------------------------------------------------------------------------------------
//  COLOUR LOGIC OF THE BUTTONS
//   action, filled  main action of the screen or window: Export, Save, Open, Done
//   neutral, framed secondary actions: Automatic cuts, Manual cuts, Import .txt...
//   red text        cancel, remove, clear and similar (they undo or throw away): cancelButton()
//   red, filled     the confirmation of something that deletes: dangerButton()
// ------------------------------------------------------------------------------------------------------------

/// Cancel / remove / clear buttons: framed, with red text.
ButtonStyle cancelButton(BuildContext context) {
  final cs = Theme.of(context).colorScheme;
  return TextButton.styleFrom(foregroundColor: cs.error, iconColor: cs.error);
}

/// Red main button, for confirming that something is deleted.
ButtonStyle dangerButton(BuildContext context) {
  final cs = Theme.of(context).colorScheme;
  return FilledButton.styleFrom(backgroundColor: cs.error, foregroundColor: cs.onError, iconColor: cs.onError);
}

/// Header of a pane ("Divisions", "Score text"): small icon and title in translucent grey, actions on the right.
class PaneHeader extends StatelessWidget {
  final IconData icon;
  final String title;
  final List<Widget> actions;
  const PaneHeader({super.key, required this.icon, required this.title, this.actions = const []});

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final faint = cs.onSurfaceVariant.withValues(alpha: kFaintAlpha);
    return Container(
      height: kPaneHeaderHeight,
      padding: const EdgeInsets.only(left: 12, right: 6),
      decoration: BoxDecoration(
        color: cs.surfaceContainer,
        border: Border(bottom: BorderSide(color: cs.outlineVariant)),
      ),
      child: IconTheme(
        data: IconThemeData(color: faint),
        child: Row(children: [
          Icon(icon, size: 15, color: faint),
          const SizedBox(width: kGap),
          Expanded(
            child: Text(title.toUpperCase(),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: kFsTiny, fontWeight: FontWeight.w700, color: faint, letterSpacing: 0.8)),
          ),
          ...actions,
        ]),
      ),
    );
  }
}

// ============================================================================================================
//  PALETTES (Settings > Palette). Each one has a light and a dark version; the mode (System, Light, Dark) is
//  chosen apart. To change a colour, edit its hex value (0xFF + RRGGBB). To add a palette: copy one
//  AppPalette(...) block, give it a new id, add it to kPalettes and add its name to l10n_es.dart.
// ============================================================================================================

/// Colours of one mode of a palette. It is also a ThemeExtension, so any widget can read them with
/// `paletteOf(context)` (e.g. the colours of the cuts and of the sections later).
@immutable
class PaletteColors extends ThemeExtension<PaletteColors> {
  final Color primary; //    titles, selected things, links
  final Color action; //     main buttons (Export, Save, Open)
  final Color onAction; //   text on the main buttons
  final Color background; // page
  final Color surface; //    panes
  final Color button; //     background of framed buttons and boxes
  final Color border; //     borders, dividers and tree guide lines
  final Color text; //       text
  final Color textMuted; //  secondary text
  final Color selection; //  selected tree row
  final Color highlight; //  the current lyrics block, matches
  final Color warning; //    doubtful cuts, values not confirmed
  final Color error; //      errors and delete buttons

  const PaletteColors({
    required this.primary,
    required this.action,
    required this.onAction,
    required this.background,
    required this.surface,
    required this.button,
    required this.border,
    required this.text,
    required this.textMuted,
    required this.selection,
    required this.highlight,
    required this.warning,
    required this.error,
  });

  /// Flutter's colour scheme with these colours (the roles not listed derive from the primary).
  ColorScheme scheme(Brightness b) {
    final seed = ColorScheme.fromSeed(seedColor: primary, brightness: b);
    final dark = b == Brightness.dark;
    return seed.copyWith(
      primary: primary,
      onPrimary: primary.computeLuminance() > 0.45 ? const Color(0xFF111111) : Colors.white,
      surface: background,
      onSurface: text,
      onSurfaceVariant: textMuted,
      surfaceContainerLowest: surface,
      surfaceContainerLow: surface,
      surfaceContainer: Color.lerp(background, button, 0.6),
      surfaceContainerHigh: button,
      surfaceContainerHighest: Color.lerp(button, border, 0.45),
      outlineVariant: border,
      outline: Color.lerp(border, textMuted, 0.5),
      secondaryContainer: selection,
      onSecondaryContainer: text,
      tertiary: warning,
      error: error,
      onError: dark ? const Color(0xFF601410) : Colors.white,
    );
  }

  @override
  PaletteColors copyWith() => this;

  @override
  PaletteColors lerp(ThemeExtension<PaletteColors>? other, double t) =>
      t < 0.5 || other is! PaletteColors ? this : other;
}

class AppPalette {
  final String id; //   saved in the settings
  final String name; // English name (translated with tr)
  final PaletteColors light;
  final PaletteColors dark;
  const AppPalette(this.id, this.name, this.light, this.dark);
}

/// A. Stage: burgundy + green (default).
const defaultPalette = AppPalette(
  'stage',
  'Stage (burgundy and green)',
  PaletteColors(
    primary: Color(0xFF7A2E3A), action: Color(0xFF2E7D5B), onAction: Colors.white,
    background: Color(0xFFF8F5F4), surface: Color(0xFFFFFFFF), button: Color(0xFFF0EAE8),
    border: Color(0xFFD9CCC9), text: Color(0xFF241A1B), textMuted: Color(0xFF6A5A5C),
    selection: Color(0xFFF1DDE0), highlight: Color(0xFFFFE08A), warning: Color(0xFFA86400),
    error: Color(0xFFB3261E),
  ),
  PaletteColors(
    primary: Color(0xFFE3A0AA), action: Color(0xFF5CC08F), onAction: Color(0xFF06291A),
    background: Color(0xFF161213), surface: Color(0xFF1F191A), button: Color(0xFF2A2223),
    border: Color(0xFF46393B), text: Color(0xFFEDE4E5), textMuted: Color(0xFFB3A3A5),
    selection: Color(0xFF43262B), highlight: Color(0xFF6E5A1E), warning: Color(0xFFF5B860),
    error: Color(0xFFF2B8B5),
  ),
);

const kPalettes = <AppPalette>[
  defaultPalette,
  // B. Library: petrol + green (the library app's default)
  AppPalette(
    'library',
    'Library (petrol and green)',
    PaletteColors(
      primary: Color(0xFF2F5D62), action: Color(0xFF2E7D32), onAction: Colors.white,
      background: Color(0xFFF6F7F5), surface: Color(0xFFFFFFFF), button: Color(0xFFECEFEC),
      border: Color(0xFFCBD3D1), text: Color(0xFF1C2524), textMuted: Color(0xFF5B6866),
      selection: Color(0xFFD6E8E5), highlight: Color(0xFFFFE08A), warning: Color(0xFFB26A00),
      error: Color(0xFFB3261E),
    ),
    PaletteColors(
      primary: Color(0xFF7FC4C9), action: Color(0xFF66BB6A), onAction: Color(0xFF0B2A0D),
      background: Color(0xFF121615), surface: Color(0xFF1B2120), button: Color(0xFF262D2C),
      border: Color(0xFF3A4543), text: Color(0xFFE3EAE8), textMuted: Color(0xFFA3B1AE),
      selection: Color(0xFF24403D), highlight: Color(0xFF7A6215), warning: Color(0xFFFFB74D),
      error: Color(0xFFF2B8B5),
    ),
  ),
  // C. Paper: warm sepia + olive green
  AppPalette(
    'paper',
    'Paper (sepia and olive)',
    PaletteColors(
      primary: Color(0xFF6B4E2E), action: Color(0xFF4E7A27), onAction: Colors.white,
      background: Color(0xFFFAF7F0), surface: Color(0xFFFFFDF8), button: Color(0xFFF1ECE1),
      border: Color(0xFFDCD2BF), text: Color(0xFF2A2218), textMuted: Color(0xFF6E6250),
      selection: Color(0xFFEFE3CC), highlight: Color(0xFFFFE08A), warning: Color(0xFFA85A00),
      error: Color(0xFFB3261E),
    ),
    PaletteColors(
      primary: Color(0xFFD9B98F), action: Color(0xFF9CCC65), onAction: Color(0xFF1C2A08),
      background: Color(0xFF17140F), surface: Color(0xFF211D16), button: Color(0xFF2C271E),
      border: Color(0xFF4A4234), text: Color(0xFFEDE6DA), textMuted: Color(0xFFB5A994),
      selection: Color(0xFF3A3122), highlight: Color(0xFF6B5516), warning: Color(0xFFF0B35A),
      error: Color(0xFFF2B8B5),
    ),
  ),
];

AppPalette paletteById(String? id) => kPalettes.firstWhere((p) => p.id == id, orElse: () => defaultPalette);

/// Colours of the current palette and mode, from any widget.
PaletteColors paletteOf(BuildContext context) => Theme.of(context).extension<PaletteColors>() ?? defaultPalette.light;

/// Four dots with a palette's colours (light primary and action, dark primary and action), for Settings.
class PaletteSwatch extends StatelessWidget {
  final AppPalette palette;
  const PaletteSwatch(this.palette, {super.key});

  @override
  Widget build(BuildContext context) {
    Widget dot(Color c) => Container(
          width: 12,
          height: 12,
          margin: const EdgeInsets.only(right: 3),
          decoration:
              BoxDecoration(color: c, shape: BoxShape.circle, border: Border.all(color: Colors.black26, width: 0.5)),
        );
    return Row(mainAxisSize: MainAxisSize.min, children: [
      dot(palette.light.primary),
      dot(palette.light.action),
      const SizedBox(width: 4),
      dot(palette.dark.primary),
      dot(palette.dark.action),
    ]);
  }
}
