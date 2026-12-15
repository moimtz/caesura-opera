import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../core/i18n.dart';
import '../core/theme.dart';

/// Completions of what has been typed (the first one is offered), or an empty list.
typedef Completer = Future<List<String>> Function(String text);

/// A text box with suggestions. Grey text inside an empty box is always a suggestion (never just an example):
/// **Tab** takes it. While typing, a completion (from the library, the cast, the tempo markings...) shows below
/// ("Tab: ..."), and Tab takes it too; a second Tab moves on.
class SuggestTextField extends StatefulWidget {
  const SuggestTextField({
    super.key,
    required this.controller,
    required this.label,
    this.suggestion,
    this.hint,
    this.complete,
    this.focusNode,
    this.onSubmitted,
    this.onAccepted,
    this.suffix,
  });
  final TextEditingController controller;
  final String label;
  final String? suggestion; // a fixed suggestion (the library form of a name, the computed album...)
  final String? hint; // grey text when there is nothing to suggest (avoid examples: they look like suggestions)
  final Completer? complete; // completions while typing
  final FocusNode? focusNode;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onAccepted; // a suggestion was taken with Tab
  final Widget? suffix;

  @override
  State<SuggestTextField> createState() => _SuggestTextFieldState();
}

class _SuggestTextFieldState extends State<SuggestTextField> {
  late final FocusNode _focus = widget.focusNode ?? FocusNode();
  String? _completion;
  String _completedFor = '';
  int _asked = 0;

  /// What Tab would take now: a completion of the typed text, else the fixed suggestion.
  String get _offer {
    final text = widget.controller.text.trim();
    final c = _completedFor == widget.controller.text ? _completion : null;
    if (text.isNotEmpty && c != null && c.trim().toLowerCase() != text.toLowerCase()) return c.trim();
    return widget.suggestion?.trim() ?? '';
  }

  bool get _offers {
    final s = _offer;
    return s.isNotEmpty && s != widget.controller.text.trim();
  }

  Future<void> _askCompletion() async {
    final text = widget.controller.text;
    final ask = ++_asked;
    if (widget.complete == null || text.trim().isEmpty || !_focus.hasFocus) {
      _completion = null;
      return;
    }
    await Future<void>.delayed(const Duration(milliseconds: 200)); // wait for a pause in the typing
    if (ask != _asked) return;
    try {
      final found = await widget.complete!(text);
      if (!mounted || ask != _asked) return;
      setState(() {
        _completion = found.isEmpty ? null : found.first;
        _completedFor = text;
      });
    } on Exception {
      // no completion
    }
  }

  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_changed);
  }

  /// Tab on the box: take the suggestion (handled here, before Tab moves the focus on).
  KeyEventResult _key(FocusNode node, KeyEvent event) {
    if (event is KeyDownEvent && event.logicalKey == LogicalKeyboardKey.escape) {
      _focus.unfocus(); // Esc leaves the box, so the keys (space, M...) work on the audio again
      return KeyEventResult.handled;
    }
    if (event is KeyDownEvent &&
        event.logicalKey == LogicalKeyboardKey.tab &&
        !HardwareKeyboard.instance.isShiftPressed &&
        _offers) {
      final s = _offer;
      _completion = null;
      widget.controller.value = TextEditingValue(
        text: s,
        selection: TextSelection.collapsed(offset: s.length),
      );
      widget.onAccepted?.call(s);
      setState(() {});
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  void _changed() {
    if (!mounted) return;
    if (widget.controller.text != _completedFor) _askCompletion();
    setState(() {});
  }

  @override
  void dispose() {
    widget.controller.removeListener(_changed);
    if (widget.focusNode == null) _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final empty = widget.controller.text.isEmpty;
    final offers = _offers;
    return Focus(
      canRequestFocus: false,
      skipTraversal: true,
      onKeyEvent: _key,
      child: TextField(
        controller: widget.controller,
        focusNode: _focus,
        style: const TextStyle(fontSize: kFsBody),
        decoration: InputDecoration(
          labelText: widget.label,
          floatingLabelBehavior: offers && empty ? FloatingLabelBehavior.always : null,
          hintText: offers && empty ? _offer : widget.hint,
          helperText: offers && !empty ? tr('Tab: {s}', {'s': _offer}) : null,
          helperMaxLines: 2,
          suffixIcon: widget.suffix,
        ),
        onSubmitted: widget.onSubmitted,
      ),
    );
  }
}

/// A [SuggestTextField] bound to a value of the project: it sends the value when Enter is pressed, when the
/// box loses focus or when a suggestion is accepted (not on every key), and follows the value from outside
/// while it is not being edited.
class CommitField extends StatefulWidget {
  const CommitField({
    super.key,
    required this.label,
    required this.value,
    required this.onCommit,
    this.hint,
    this.complete,
    this.suggestion,
    this.suffix,
  });
  final String label;
  final String value;
  final String? hint;
  final String? suggestion;
  final Completer? complete;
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
    child: SuggestTextField(
      controller: _text,
      focusNode: _focus,
      label: widget.label,
      hint: widget.hint,
      suggestion: widget.suggestion,
      complete: widget.complete,
      suffix: widget.suffix,
      onSubmitted: (_) {
        _commit();
        _focus.unfocus(); // Enter leaves the box, so the keys (space, M...) work on the audio again
      },
      onAccepted: (_) => _commit(),
    ),
  );
}
