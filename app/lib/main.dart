import 'package:flutter/material.dart';

import 'core/theme.dart';
import 'screens/home.dart';

void main() => runApp(const CaesuraApp());

class CaesuraApp extends StatelessWidget {
  const CaesuraApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'caesura-opera',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      home: const HomeScreen(),
    );
  }
}
