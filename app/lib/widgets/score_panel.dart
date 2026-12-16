import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/score.dart';
import '../core/theme.dart';
import 'audio_navigator.dart' show kEndColor, kStartColor;
import 'auto_cuts_dialog.dart' show analysisStep, pickScorePdf;

/// The full score beside the audio: the page of the cursor, with the bar that sounds. The page turns by itself with the
/// cursor; the arrows (or the page box) look at any other page, and the score stays there until the cursor is moved or
/// the target button is pressed. A click on a bar moves the cursor to it.
class ScorePanel extends StatefulWidget {
  const ScorePanel({super.key, required this.controller, this.pickScore});
  final OperaController controller;
  final Future<String?> Function()? pickScore;

  @override
  State<ScorePanel> createState() => _ScorePanelState();
}

class _ScorePanelState extends State<ScorePanel> {
  int? _own; // the page the user turned to; null: the one of the cursor
  int _jumps = 0;
  double _zoom = 1;
  final _down = ScrollController(), _across = ScrollController();
  final _sheet = GlobalKey(), _page = TextEditingController(), _pageFocus = FocusNode();
  (int, double, double)? _shown; // page, top and left of the bar last brought into view

  OperaController get c => widget.controller;
  int get page => (_own ?? c.scorePage).clamp(1, math.max(1, c.score?.pages ?? 1));

  @override
  void dispose() {
    _down.dispose();
    _across.dispose();
    _page.dispose();
    _pageFocus.dispose();
    super.dispose();
  }

  void _turn(int to) => setState(() {
        _own = to.clamp(1, c.score!.pages);
        _jumps = c.jumps;
        if (_down.hasClients) _down.jumpTo(0);
      });

  void _follow() => setState(() {
        _own = null;
        _shown = null;
      });

  void _setZoom(double z) => setState(() {
        _zoom = z.clamp(1.0, 5.0);
        _shown = null;
      });

  /// Scrolls to the bar that sounds when it is out of view: its whole system if it fits.
  void _reveal(ScoreBar bar) {
    final size = (_sheet.currentContext?.findRenderObject() as RenderBox?)?.size;
    if (!mounted || size == null || !_down.hasClients || !_across.hasClients) return;
    void bring(ScrollController s, double from, double to) {
      final p = s.position, long = p.viewportDimension;
      if (from >= p.pixels && to <= p.pixels + long) return;
      if (to - from > long && p.pixels >= from - 12 && p.pixels <= to - long / 2) return; // inside a system taller than the view
      s.animateTo((from - 12).clamp(0.0, p.maxScrollExtent), duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
    }

    bring(_down, bar.top * size.height, bar.bottom * size.height);
    bring(_across, bar.left * size.width, bar.right * size.width);
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final small = TextStyle(fontSize: kFsSmall, color: cs.onSurfaceVariant);
    final score = c.score;
    if (score == null) {
      final waiting = c.scorePath != null && c.scoreProblem == null;
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: waiting
              ? const CircularProgressIndicator()
              : Column(mainAxisSize: MainAxisSize.min, children: [
                  Icon(Icons.menu_book_outlined, size: 28, color: cs.onSurfaceVariant),
                  const SizedBox(height: 8),
                  Text(c.scoreProblem ?? tr('This project has no score yet.'), textAlign: TextAlign.center, style: small),
                  const SizedBox(height: 10),
                  OutlinedButton(
                    key: const ValueKey('choose-score'),
                    onPressed: c.busy
                        ? null
                        : () async {
                            final path = await (widget.pickScore ?? pickScorePdf)();
                            if (path != null) await c.setScore(path);
                          },
                    child: Text(tr('Full score (PDF)')),
                  ),
                ]),
        ),
      );
    }
    if (_own != null && c.jumps != _jumps) _own = null; // the user moved the cursor: the score goes with it
    final place = score.at(c.position);
    final here = place != null && place.bar.page == page ? place : null;
    if (_own == null && here != null && _shown != (page, here.bar.top, here.bar.left)) {
      _shown = (page, here.bar.top, here.bar.left);
      WidgetsBinding.instance.addPostFrameCallback((_) => _reveal(here.bar));
    }
    if (!_pageFocus.hasFocus && _page.text != '$page') _page.text = '$page';
    return Column(children: [
      _bar(cs, score),
      if (!score.followed || c.followJob != null) _followStrip(cs, small),
      Expanded(
        child: LayoutBuilder(builder: (context, box) {
          final width = box.maxWidth * _zoom;
          return Listener(
            onPointerSignal: (e) {
              if (e is! PointerScrollEvent || !HardwareKeyboard.instance.isControlPressed) return;
              GestureBinding.instance.pointerSignalResolver.register(e, (_) => _setZoom(_zoom * (e.scrollDelta.dy < 0 ? 1.2 : 1 / 1.2)));
            },
            child: Scrollbar(
              controller: _down,
              child: SingleChildScrollView(
                controller: _down,
                child: SingleChildScrollView(
                  controller: _across,
                  scrollDirection: Axis.horizontal,
                  child: SizedBox(width: width, child: _sheetOf(context, score, width, here)),
                ),
              ),
            ),
          );
        }),
      ),
    ]);
  }

  ImageProvider _picture(int page, double width) {
    // a few sizes only, so that a resize of the pane does not ask for the picture again and again
    final pixels = ((width * MediaQuery.devicePixelRatioOf(context)) / 500).ceil() * 500;
    return ResizeImage(NetworkImage(c.scorePageUrl(page)), width: math.min(2500, pixels));
  }

  Widget _sheetOf(BuildContext context, ScoreData score, double width, ScorePlace? here) {
    final at = page;
    return GestureDetector(
      key: const ValueKey('score-page'),
      onTapUp: (d) {
        final size = (_sheet.currentContext!.findRenderObject()! as RenderBox).size;
        final t = score.timeOf(at, d.localPosition.dx / size.width, d.localPosition.dy / size.height);
        if (t == null) return;
        c.seekTo(t);
        c.ensureVisible(t);
      },
      child: Stack(key: _sheet, children: [
        ColoredBox(
          color: Colors.white,
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: width * 1.3, minWidth: width),
            child: Image(
              image: _picture(at, width),
              width: width,
              fit: BoxFit.fitWidth,
              alignment: Alignment.topCenter,
              gaplessPlayback: true,
              filterQuality: FilterQuality.medium,
              frameBuilder: (context, child, frame, _) {
                if (frame != null && at < score.pages) {
                  WidgetsBinding.instance.addPostFrameCallback((_) {
                    if (context.mounted) precacheImage(_picture(at + 1, width), context, onError: (_, _) {});
                  });
                }
                return child;
              },
              errorBuilder: (_, _, _) => SizedBox(
                height: 120,
                child: Center(child: Text(tr('This page cannot be shown.'), style: const TextStyle(color: Colors.black54))),
              ),
            ),
          ),
        ),
        Positioned.fill(
          child: CustomPaint(
            painter: _BarPainter(
              here: here,
              starts: [
                for (final s in c.project!.sections)
                  if (score.at(s.start) case final p? when p.bar.page == at) (p, s.id == c.selectedId ? kStartColor : Colors.black38),
                if (c.selected case final SectionRef s?)
                  if (score.at(s.end) case final p? when p.bar.page == at && s.end < c.project!.duration - 0.1) (p, kEndColor),
              ],
              color: Theme.of(context).colorScheme.primary,
              cursor: Theme.of(context).colorScheme.error,
            ),
          ),
        ),
      ]),
    );
  }

  Widget _bar(ColorScheme cs, ScoreData score) {
    final following = _own == null;
    Widget button(String key, String tip, IconData icon, VoidCallback? press, {bool on = false}) => IconButton(
          key: ValueKey(key),
          tooltip: tip,
          visualDensity: VisualDensity.compact,
          icon: Icon(icon, size: 18, color: on ? cs.primary : null),
          onPressed: press,
        );
    return Container(
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: cs.outlineVariant))),
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 2),
      child: Row(children: [
        button('score-previous', tr('Previous page'), Icons.chevron_left, page > 1 ? () => _turn(page - 1) : null),
        SizedBox(
          width: 52,
          child: TextField(
            key: const ValueKey('score-page-number'),
            controller: _page,
            focusNode: _pageFocus,
            textAlign: TextAlign.center,
            keyboardType: TextInputType.number,
            inputFormatters: [FilteringTextInputFormatter.digitsOnly],
            style: const TextStyle(fontSize: kFsSmall),
            decoration: const InputDecoration(isDense: true, contentPadding: EdgeInsets.symmetric(horizontal: 4, vertical: 7)),
            onSubmitted: (text) {
              _pageFocus.unfocus();
              final to = int.tryParse(text);
              if (to != null) _turn(to);
            },
          ),
        ),
        Flexible(child: Text(' / ${score.pages}', maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: kFsSmall))),
        button('score-next', tr('Next page'), Icons.chevron_right, page < score.pages ? () => _turn(page + 1) : null),
        const Spacer(),
        button('score-follow', following ? tr('The page follows the cursor') : tr('Go back to the page of the cursor'),
            following ? Icons.my_location : Icons.location_searching, following ? () => _turn(page) : _follow, on: following),
        button('score-zoom-out', tr('Smaller (Ctrl+wheel)'), Icons.zoom_out, _zoom > 1 ? () => _setZoom(_zoom / 1.3) : null),
        button('score-zoom-in', tr('Larger (Ctrl+wheel)'), Icons.zoom_in, _zoom < 5 ? () => _setZoom(_zoom * 1.3) : null),
      ]),
    );
  }

  /// Without the bars in time, the page only changes where a section begins: the way to find them.
  Widget _followStrip(ColorScheme cs, TextStyle small) {
    final job = c.followJob;
    return Container(
      color: cs.surfaceContainer,
      padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
      child: Row(children: [
        Expanded(
          child: job == null
              ? Text(tr('To see the bar that sounds, the app must follow the recording on the score. The cuts are not touched.'), style: small)
              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  LinearProgressIndicator(value: (job['progress'] as num?)?.toDouble()),
                  const SizedBox(height: 4),
                  Text(analysisStep('${job['message'] ?? ''}'), style: small),
                ]),
        ),
        const SizedBox(width: 8),
        job == null
            ? FilledButton(key: const ValueKey('follow-score'), onPressed: c.busy ? null : c.followScore, child: Text(tr('Follow')))
            : TextButton(onPressed: c.cancelFollow, child: Text(tr('Stop'))),
      ]),
    );
  }
}

/// The bar that sounds, with the cursor inside it, and the cuts on the page.
class _BarPainter extends CustomPainter {
  _BarPainter({required this.here, required this.starts, required this.color, required this.cursor});
  final ScorePlace? here;
  final List<(ScorePlace, Color)> starts;
  final Color color, cursor;

  @override
  void paint(Canvas canvas, Size size) {
    void line(ScorePlace p, Color color, double width) {
      final b = p.bar, x = (b.left + (b.right - b.left) * p.share) * size.width;
      canvas.drawLine(Offset(x, b.top * size.height - 8), Offset(x, b.bottom * size.height + 8), Paint()
        ..color = color
        ..strokeWidth = width);
    }

    for (final (p, color) in starts) {
      line(p, color, 2);
    }
    if (here case final p?) {
      final b = p.bar;
      canvas.drawRect(Rect.fromLTRB(b.left * size.width, b.top * size.height - 4, b.right * size.width, b.bottom * size.height + 4),
          Paint()..color = color.withValues(alpha: 0.14));
      line(p, cursor, 1.5);
    }
  }

  @override
  bool shouldRepaint(_BarPainter o) => true;
}
