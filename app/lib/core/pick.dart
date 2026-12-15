import 'dart:io';

import 'package:file_picker/file_picker.dart';

/// A folder chosen by the user, as a local path (null when cancelled).
Future<String?> pickFolder({String? title}) async {
  final uri = await FilePicker.pickDirectory(dialogTitle: title);
  return uri?.toFilePath(windows: Platform.isWindows);
}
