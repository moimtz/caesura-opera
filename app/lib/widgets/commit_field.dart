import 'package:flutter/material.dart';

import '../core/theme.dart';

/// A text box that sends its value when Enter is pressed or the box loses focus (not on every key), and
/// follows the value from outside while it is not being edited.
class CommitField extends StatefulWidget {
  const CommitField({super.key, required this.label, required this.value, required this.onCommit, this.hint,
      this.suffix});
  final String label;
  final String value;
  final String? hint;
  final Widget? suffix;
  final ValueChanged<String> onCommit;

  @override
  State<CommitField> createState() => _CommitFieldState();
}

class _CommitFieldState extends State<CommitField> {
  late final _text = TextEditingController(text: widget.value);
  final _focus = FocusNode();

  @override
  void initState() {
    super.initState();
    _focus.addListener(() {
      if (!_focus.hasFocus) _commit();
    });
  }

  @override
  void didUpdateWidget(CommitField old) {
    super.didUpdateWidget(old);
    if (!_focus.hasFocus && widget.value != _text.text) _text.text = widget.value;
  }

  void _commit() {
    if (_text.text != widget.value) widget.onCommit(_text.text);
  }

  @override
  void dispose() {
    _text.dispose();
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: TextField(
          controller: _text,
          focusNode: _focus,
          style: const TextStyle(fontSize: kFsBody),
          decoration: InputDecoration(labelText: widget.label, hintText: widget.hint, suffixIcon: widget.suffix),
          onSubmitted: (_) => _commit(),
        ),
      );
}
