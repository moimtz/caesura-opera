import 'dart:ui' show AppExitResponse;

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:provider/provider.dart';

import 'core/app_state.dart';
import 'core/engine.dart';
import 'core/i18n.dart';
import 'core/theme.dart';
import 'screens/home.dart';

// ignore: unused_element (kept alive for the whole run)
AppLifecycleListener? _exitListener;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final state = AppState();
  await state.init();
  // when the window closes, stop the engine if this app started it (it would also stop by itself, a bit later)
  _exitListener = AppLifecycleListener(onExitRequested: () async {
    await EngineLauncher.shutdownIfStarted(HttpEngine());
    return AppExitResponse.exit;
  });
  runApp(ChangeNotifierProvider.value(value: state, child: const CaesuraApp()));
}

class CaesuraApp extends StatelessWidget {
  const CaesuraApp({super.key});

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return MaterialApp(
      title: 'caesura-opera',
      debugShowCheckedModeBanner: false,
      themeMode: s.themeMode,
      theme: buildTheme(Brightness.light, s.palette),
      darkTheme: buildTheme(Brightness.dark, s.palette),
      // Flutter's own texts (Copy, Paste, Back...) in the chosen language
      locale: Locale(uiLang),
      supportedLocales: [for (final l in uiLanguages.keys) Locale(l)],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: const HomeScreen(),
    );
  }
}
