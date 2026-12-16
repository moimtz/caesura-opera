import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../core/app_state.dart';
import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/score.dart';
import '../core/theme.dart';
import 'audio_navigator.dart' show kEndColor, kStartColor;
import 'auto_cuts_dialog.dart' show analysisStep, pickScorePdf;

/// The full score beside the audio. Four buttons say how it goes with the cursor: the line inside the bar, the bar alone, only
/// the page, or nothing. The arrows (or the page box) look at any other page, and the score stays there until the cursor is moved
/// or the target button is pressed. A click on a bar moves the cursor to it.
///
/// With the pencil, the score is corrected on the page: the lines of the cuts are dragged, and a click on a bar offers what can
/// be done with it (its moment, a cut, its barlines). The right button offers the same at any time.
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
  bool _correcting = false;
  (String, Offset)? _dragged; // a cut being moved on the page: its section and where the mouse is
  (int, double, double)? _shown; // page, top and left of the bar last brought into view

  OperaController get c => widget.controller;
  ScoreFollow get _mode => context.read<AppState>().scoreFollow;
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

  void _toCursor() => setState(() {
        _own = _mode == ScoreFollow.off ? c.scorePage : null;
        _shown = null;
      });

  void _setMode(ScoreFollow mode) {
    final at = page;
    context.read<AppState>().setScoreFollow(mode);
    setState(() {
      _own = mode == ScoreFollow.off ? at : null; // without following, it stays where it is
      _jumps = c.jumps;
      _shown = null;
    });
  }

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

  // ------------------------------------------------------------------ corrections
  Size get _size => (_sheet.currentContext!.findRenderObject()! as RenderBox).size;

  /// The section whose cut is drawn at a point of the page (a few pixels around its line), or null.
  String? _cutAt(Offset at) {
    final size = _size;
    for (final s in c.project!.sections.skip(1)) {
      final p = c.score!.at(s.start);
      if (p == null || p.bar.page != page) continue;
      final b = p.bar, x = (b.left + (b.right - b.left) * p.share) * size.width;
      if ((x - at.dx).abs() <= 9 && b.holds((b.left + b.right) / 2, at.dy / size.height)) return s.id;
    }
    return null;
  }

  Future<void> _drop() async {
    final (id, at) = _dragged!;
    setState(() => _dragged = null);
    final time = c.score!.timeOf(page, at.dx / _size.width, at.dy / _size.height);
    if (time != null) await c.moveCut(id, 'start', time, snap: true);
  }

  Future<void> _menu(Offset local, Offset global) async {
    final score = c.score!, at = page, x = local.dx / _size.width, y = local.dy / _size.height;
    final bar = score.barAt(at, x, y);
    if (bar == null) return;
    final now = c.position; // the moment of the click, though the music goes on
    // a section nearly always begins with a bar: its first half stands for its beginning
    final time = bar.time == null ? null : (x < (bar.left + bar.right) / 2 ? bar.time! : score.timeOf(at, x, y) ?? bar.time!);
    final s = c.selected;
    final title = s == null ? '' : (c.names[s.id]?['title'] as String?) ?? s.incipit;
    final choice = await showMenu<String>(
      context: context,
      position: RelativeRect.fromLTRB(global.dx, global.dy, global.dx, global.dy),
      items: [
        PopupMenuItem(enabled: false, height: 28, child: Text(
            time == null ? tr('This bar was not heard in the recording') : tr('Bar of {t}', {'t': formatTime(bar.time!)}),
            style: const TextStyle(fontSize: kFsSmall))),
        PopupMenuItem(value: 'time', child: Text(tr('This bar sounds at the cursor ({t})', {'t': formatTime(now)}))),
        if (time != null) ...[
          const PopupMenuDivider(),
          PopupMenuItem(value: 'cut', child: Text(tr('Cut here'))),
          if (s != null && s.id != c.project!.sections.first.id)
            PopupMenuItem(value: 'start', child: Text(tr('Bring here the start of "{s}"', {'s': title}), overflow: TextOverflow.ellipsis)),
        ],
        const PopupMenuDivider(),
        PopupMenuItem(value: 'split', child: Text(tr('Add a barline here'))),
        PopupMenuItem(value: 'join', child: Text(tr('Join with the next bar'))),
        if (score.edits > 0) ...[
          const PopupMenuDivider(),
          PopupMenuItem(value: 'undo', child: Text(tr('Undo the last correction of bars'))),
        ],
      ],
    );
    final point = {'page': at, 'x': x, 'y': y};
    switch (choice) {
      case 'time':
        await c.correctBar({'op': 'time', ...point, 'time': now});
      case 'cut':
        await c.cutAt(time!, snap: true);
      case 'start':
        await c.moveCut(s!.id, 'start', time!, snap: true);
      case 'split' || 'join':
        await c.correctBar({'op': choice, ...point});
      case 'undo':
        await c.correctBar({'op': 'undo'});
    }
  }

  @override
  Widget build(BuildContext context) {
    final mode = context.select<AppState, ScoreFollow>((s) => s.scoreFollow);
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
    if (mode == ScoreFollow.off) {
      _own ??= c.scorePage;
    } else if (_own != null && c.jumps != _jumps) {
      _own = null; // the user moved the cursor: the score goes with it
    }
    final place = score.at(c.position);
    final here = place != null && place.bar.page == page ? place : null;
    if (_own == null && mode != ScoreFollow.page && here != null && _shown != (page, here.bar.top, here.bar.left)) {
      _shown = (page, here.bar.top, here.bar.left);
      WidgetsBinding.instance.addPostFrameCallback((_) => _reveal(here.bar));
    }
    if (!_pageFocus.hasFocus && _page.text != '$page') _page.text = '$page';
    return Column(children: [
      _bar(cs, score, mode),
      if (c.followJob case final job?) _reading(job, small),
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
                  child: SizedBox(width: width, child: _sheetOf(context, score, width, here, mode)),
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

  Widget _sheetOf(BuildContext context, ScoreData score, double width, ScorePlace? here, ScoreFollow mode) {
    final at = page;
    return GestureDetector(
      key: const ValueKey('score-page'),
      onTapUp: (d) {
        if (_correcting) {
          _menu(d.localPosition, d.globalPosition);
          return;
        }
        final size = _size;
        final t = score.timeOf(at, d.localPosition.dx / size.width, d.localPosition.dy / size.height);
        if (t == null) return;
        c.seekTo(t);
        c.ensureVisible(t);
      },
      onSecondaryTapUp: (d) => _menu(d.localPosition, d.globalPosition),
      onPanDown: !_correcting
          ? null
          : (d) {
              final id = _cutAt(d.localPosition);
              if (id != null) setState(() => _dragged = (id, d.localPosition));
            },
      onPanUpdate: !_correcting ? null : (d) => _dragged == null ? null : setState(() => _dragged = (_dragged!.$1, d.localPosition)),
      onPanEnd: !_correcting ? null : (_) => _dragged == null ? null : _drop(),
      onPanCancel: !_correcting ? null : () => setState(() => _dragged = null),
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
              here: mode == ScoreFollow.note || mode == ScoreFollow.bar ? here : null,
              line: mode == ScoreFollow.note,
              bars: _correcting ? score.on(at) : const [],
              dragged: _dragged?.$2,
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

  Widget _bar(ColorScheme cs, ScoreData score, ScoreFollow mode) {
    Widget button(String key, String tip, IconData icon, VoidCallback? press, {bool on = false}) => IconButton(
          key: ValueKey(key),
          tooltip: tip,
          style: IconButton.styleFrom(
              minimumSize: const Size(30, 30), padding: const EdgeInsets.all(3), tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              backgroundColor: on ? cs.secondaryContainer : null),
          icon: Icon(icon, size: 18, color: on ? cs.primary : null),
          onPressed: press,
        );
    final away = mode == ScoreFollow.off ? page != c.scorePage : _own != null;
    return Container(
      width: double.infinity,
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: cs.outlineVariant))),
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 3),
      child: Wrap(
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 6,
        runSpacing: 2,
        children: [
          Row(mainAxisSize: MainAxisSize.min, children: [
            button('score-previous', tr('Previous page'), Icons.chevron_left, page > 1 ? () => _turn(page - 1) : null),
            SizedBox(
              width: 48,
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
            Text(' / ${score.pages}', style: const TextStyle(fontSize: kFsSmall)),
            button('score-next', tr('Next page'), Icons.chevron_right, page < score.pages ? () => _turn(page + 1) : null),
            button('score-follow', tr('Go back to the page of the cursor'), Icons.my_location, away ? _toCursor : null),
          ]),
          Row(mainAxisSize: MainAxisSize.min, children: [
            for (final (m, icon, tip) in [
              (ScoreFollow.note, Icons.music_note, tr('Follow with a line inside the bar')),
              (ScoreFollow.bar, Icons.view_week_outlined, tr('Follow bar by bar')),
              (ScoreFollow.page, Icons.insert_drive_file_outlined, tr('Only turn the page')),
              (ScoreFollow.off, Icons.block, tr('Do not follow')),
            ])
              button('follow-${m.name}', tip, icon, () => _setMode(m), on: mode == m),
          ]),
          Row(mainAxisSize: MainAxisSize.min, children: [
            if (score.followed)
              button('score-correct', tr('Correct the bars and the cuts on the score'), Icons.edit_outlined,
                  () => setState(() => _correcting = !_correcting), on: _correcting),
            if (_correcting && score.edits > 0)
              button('score-undo', tr('Undo the last correction of bars'), Icons.undo, () => c.correctBar({'op': 'undo'})),
            button('score-zoom-out', tr('Smaller (Ctrl+wheel)'), Icons.zoom_out, _zoom > 1 ? () => _setZoom(_zoom / 1.3) : null),
            button('score-zoom-in', tr('Larger (Ctrl+wheel)'), Icons.zoom_in, _zoom < 5 ? () => _setZoom(_zoom * 1.3) : null),
          ]),
        ],
      ),
    );
  }

  /// While the score of a new project is read: how far it is. The rest of the app can be used meanwhile.
  Widget _reading(Map<String, dynamic> job, TextStyle small) => Padding(
        key: const ValueKey('score-reading'),
        padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          LinearProgressIndicator(value: (job['progress'] as num?)?.toDouble()),
          const SizedBox(height: 4),
          Text(analysisStep('${job['message'] ?? ''}'), style: small),
        ]),
      );
}

/// The bar that sounds, with the cursor inside it, and the cuts on the page.
class _BarPainter extends CustomPainter {
  _BarPainter({required this.here, required this.line, required this.bars, required this.dragged, required this.starts,
      required this.color, required this.cursor});
  final ScorePlace? here;
  final bool line; // also the place inside the bar
  final List<ScoreBar> bars; // all of them, while they are corrected
  final Offset? dragged; // a cut on its way to another place
  final List<(ScorePlace, Color)> starts;
  final Color color, cursor;

  @override
  void paint(Canvas canvas, Size size) {
    Rect box(ScoreBar b) => Rect.fromLTRB(b.left * size.width, b.top * size.height - 4, b.right * size.width, b.bottom * size.height + 4);
    for (final b in bars) {
      if (b.time == null) canvas.drawRect(box(b), Paint()..color = Colors.black.withValues(alpha: 0.10)); // not heard
      canvas.drawRect(box(b), Paint()
        ..color = color.withValues(alpha: 0.55)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1);
      if (b.corrected) canvas.drawCircle(box(b).topLeft + const Offset(7, 7), 4, Paint()..color = color);
    }
    void mark(ScorePlace p, Color color, double width) {
      final b = p.bar, x = (b.left + (b.right - b.left) * p.share) * size.width;
      canvas.drawLine(Offset(x, b.top * size.height - 8), Offset(x, b.bottom * size.height + 8), Paint()
        ..color = color
        ..strokeWidth = width);
    }

    for (final (p, color) in starts) {
      mark(p, color, 2);
    }
    if (here case final p?) {
      canvas.drawRect(box(p.bar), Paint()..color = color.withValues(alpha: 0.14));
      if (line) mark(p, cursor, 1.5);
    }
    if (dragged case final at?) {
      canvas.drawLine(Offset(at.dx, at.dy - 60), Offset(at.dx, at.dy + 60), Paint()
        ..color = kStartColor
        ..strokeWidth = 3);
    }
  }

  @override
  bool shouldRepaint(_BarPainter o) => true;
}
