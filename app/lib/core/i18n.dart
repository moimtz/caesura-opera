import 'l10n_es.dart';

/// Interface language. The texts are written in English in the code and wrapped in tr('...'); the
/// translations live in one table per language (l10n_es.dart). A text missing from the table is shown in
/// English, so a forgotten translation never breaks the app.
///
/// Placeholders: tr('{n} sections', {'n': 5}) -> '5 secciones' with '{n} sections': '{n} secciones'.

/// Languages offered (code -> name in that language).
const uiLanguages = {'en': 'English', 'es': 'Español'};

const _tables = <String, Map<String, String>>{'es': es};

String _lang = 'en';

/// Current interface language ('en', 'es').
String get uiLang => _lang;

void setUiLang(String code) => _lang = uiLanguages.containsKey(code) ? code : 'en';

String tr(String en, [Map<String, Object?> args = const {}]) {
  var s = _tables[_lang]?[en] ?? en;
  args.forEach((k, v) => s = s.replaceAll('{$k}', '${v ?? ''}'));
  return s;
}
