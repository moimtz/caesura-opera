import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/theme.dart';

const _zooms = [2, 8, 30, 120, 600, 2400]; // seconds per tile (engine/caesura_engine/views.py)
const _tileWidth = 512.0;
const kMainViewHeight = 170.0; // the spectrogram
const _chipRowHeight = 30.0;
const _cursorRowHeight = 11.0; // the triangle of the cursor

/// Colours of the cuts of the selected section: its start (green) and its end (red), lines and chips.
const kStartColor = Color(0xFF2EA043);
const kEndColor = Color(0xFFE5484D);

/// The audio of the work, navigated as in Audacity:
/// - the overview of the whole work, with the visible part framed (click or drag to move);
/// - the spectrogram (or waveform) of the visible part: wheel = scroll left/right, Ctrl+wheel = zoom around the
///   mouse, click = cursor, drag the coloured lines (or the chips under them) = move the cuts of the section;
/// - the start and end chips of the selected section, under its lines;
/// - the transport.
/// The view never zooms or jumps by itself when cutting; it starts fitted to the whole work.
class AudioNavigator extends StatefulWidget {
  const AudioNavigator({super.key, required this.controller});
  final OperaController controller;

  @override
  State<AudioNavigator> createState() => _AudioNavigatorState();
}

class _AudioNavigatorState extends State<AudioNavigator> {
  String layer = 'spectrogram';
  String? _dragEdge; // 'start' | 'end' while a cut of the selected section is dragged
  double? _dragTime;

  OperaController get c => widget.controller;

  void _scroll(PointerSignalEvent event, double Function(double) timeAt) {
    if (event is! PointerScrollEvent) return;
    GestureBinding.instance.pointerSignalResolver.register(event, (e) {
      final s = e as PointerScrollEvent;
      final keys = HardwareKeyboard.instance;
      if (keys.isControlPressed) {
        c.zoom(s.scrollDelta.dy < 0 ? 1.25 : 1 / 1.25, anchor: timeAt(s.localPosition.dx));
      } else {
        final px = s.scrollDelta.dx != 0 ? s.scrollDelta.dx : s.scrollDelta.dy;
        if (c.pxPerSec > 0) c.pan(px / c.pxPerSec);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final p = c.project!;
    final cs = Theme.of(context).colorScheme;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SizedBox(height: 34, child: _Overview(controller: c)),
      const SizedBox(height: 6),
      LayoutBuilder(builder: (context, box) {
        c.setViewWidth(box.maxWidth);
        final span = c.viewSpan ?? math.max(1.0, p.duration);
        final from = c.viewStart;
        final pps = box.maxWidth / span;
        double x(double t) => (t - from) * pps;
        double t(double dx) => (from + dx / pps).clamp(0.0, p.duration);
        final s = c.selected;

        String? nearEdge(double dx) {
          if (s == null) return null;
          if ((dx - x(s.start)).abs() < 8) return 'start';
          if ((dx - x(s.end)).abs() < 8) return 'end';
          return null;
        }

        void dragStart(String? edge, double dx) => setState(() {
              _dragEdge = edge;
              c.draggingCut = edge != null;
              _dragTime = edge == null ? null : t(dx);
              if (edge == null) c.seekTo(t(dx));
            });
        void dragUpdate(double dx) => setState(() {
              if (_dragEdge != null) {
                _dragTime = t(dx);
              } else {
                c.seekTo(t(dx));
              }
            });
        void dragEnd() {
          final edge = _dragEdge, time = _dragTime;
          setState(() => _dragEdge = _dragTime = null);
          c.draggingCut = false;
          if (edge != null && time != null && s != null) c.moveCut(s.id, edge, time);
        }

        final startT = s == null ? null : (_dragEdge == 'start' ? _dragTime! : s.start);
        final endT = s == null ? null : (_dragEdge == 'end' ? _dragTime! : s.end);
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Listener(
            onPointerSignal: (e) => _scroll(e, (dx) => t(dx)),
            child: MouseRegion(
              cursor: SystemMouseCursors.precise,
              child: GestureDetector(
                key: const ValueKey('main-view'),
                onTapDown: (d) => c.seekTo(t(d.localPosition.dx)),
                onHorizontalDragStart: (d) => dragStart(nearEdge(d.localPosition.dx), d.localPosition.dx),
                onHorizontalDragUpdate: (d) => dragUpdate(d.localPosition.dx),
                onHorizontalDragEnd: (_) => dragEnd(),
                child: SizedBox(
                  height: kMainViewHeight,
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: ColoredBox(
                      color: Colors.black,
                      child: Stack(children: [
                        ..._tiles(from, span, pps),
                        if (s != null) ...[
                          Positioned(left: 0, width: x(s.start).clamp(0.0, box.maxWidth), top: 0, bottom: 0,
                              child: ColoredBox(color: Colors.black.withValues(alpha: 0.4))),
                          Positioned(left: x(s.end).clamp(0.0, box.maxWidth), right: 0, top: 0, bottom: 0,
                              child: ColoredBox(color: Colors.black.withValues(alpha: 0.4))),
                        ],
                        Positioned.fill(
                          child: CustomPaint(
                            painter: _CutsPainter(
                              sections: p.sections, from: from, pxPerSec: pps, start: startT, end: endT,
                              position: c.position, overview: c.overview, color: cs.primary, cursor: cs.error,
                            ),
                          ),
                        ),
                        Positioned(
                          left: 6,
                          top: 4,
                          child: Text('${formatTime(from)} – ${formatTime(from + span)}',
                              style: const TextStyle(fontSize: kFsTiny, color: Colors.white70)),
                        ),
                      ]),
                    ),
                  ),
                ),
              ),
            ),
          ),
          // the triangle under the cursor (it can be dragged), with the lines of the cuts going on down to their chips
          GestureDetector(
            key: const ValueKey('cursor-row'),
            behavior: HitTestBehavior.opaque,
            onTapDown: (d) => c.seekTo(t(d.localPosition.dx)),
            onHorizontalDragUpdate: (d) => c.seekTo(t(d.localPosition.dx)),
            child: SizedBox(
              height: _cursorRowHeight,
              child: ClipRect(
                child: CustomPaint(
                  painter: _CursorPainter(x: x(c.position), start: startT == null ? null : x(startT),
                      end: endT == null ? null : x(endT), color: cs.error),
                ),
              ),
            ),
          ),
          // the start and end of the selected section, under their lines (drag them to move the cut)
          SizedBox(
            height: _chipRowHeight,
            child: Stack(clipBehavior: Clip.none, children: [
              if (s != null)
                for (final (edge, time) in [('start', startT!), ('end', endT!)])
                  _CutChip(
                    key: ValueKey('chip-$edge'),
                    label: formatTime(time),
                    tooltip: edge == 'start' ? tr('Start') : tr('End'),
                    x: x(time),
                    width: box.maxWidth,
                    color: edge == 'start' ? kStartColor : kEndColor,
                    onTap: () => c.seekTo(time),
                    onDragStart: () => dragStart(edge, x(time)),
                    onDragBy: (dx) => setState(() => _dragTime = (_dragTime! + dx / pps).clamp(0.0, p.duration)),
                    onDragEnd: dragEnd,
                  ),
            ]),
          ),
        ]);
      }),
      _Transport(controller: c, layer: layer, onLayer: (l) => setState(() => layer = l)),
    ]);
  }

  List<Widget> _tiles(double from, double span, double pps) {
    final zoom = _zooms.lastWhere((z) => _tileWidth / z >= pps, orElse: () => _zooms.first);
    final to = from + span;
    return [
      for (var i = (from / zoom).floor(); i * zoom < to; i++)
        Positioned(
          left: (i * zoom - from) * pps,
          width: zoom * pps + 0.5,
          top: 0,
          bottom: 0,
          child: Image.network(
            c.engine.tileUrl(c.projectId!, layer, zoom, i),
            fit: BoxFit.fill,
            gaplessPlayback: true,
            filterQuality: FilterQuality.medium,
            errorBuilder: (_, _, _) => const SizedBox(),
          ),
        ),
    ];
  }
}

// ---------------------------------------------------------------------------------------------- cut chips

class _CutChip extends StatelessWidget {
  const _CutChip({super.key, required this.label, required this.tooltip, required this.x, required this.width,
      required this.color, required this.onTap, required this.onDragStart, required this.onDragBy,
      required this.onDragEnd});
  final String label, tooltip;
  final double x, width;
  final Color color;
  final VoidCallback onTap;
  final VoidCallback onDragStart;
  final ValueChanged<double> onDragBy; // pixels moved since the last update
  final VoidCallback onDragEnd;

  @override
  Widget build(BuildContext context) {
    final visible = x >= 0 && x <= width;
    // centred under its line; a cut out of view is pinned to that edge, with an arrow towards it
    final at = x.clamp(0.0, width).toDouble();
    final shift = !visible ? (x < 0 ? 0.0 : -1.0) : -0.5;
    final text = visible ? label : (x < 0 ? '◂ $label' : '$label ▸');
    return Stack(clipBehavior: Clip.none, children: [
      if (visible) Positioned(left: at - 1, top: 0, width: 2, height: 7, child: ColoredBox(color: color)),
      Positioned(
        left: at,
        top: 6,
        child: FractionalTranslation(
          translation: Offset(shift, 0),
          child: Tooltip(
            message: tooltip,
            child: GestureDetector(
              onTap: onTap,
              onHorizontalDragStart: (_) => onDragStart(),
              onHorizontalDragUpdate: (d) => onDragBy(d.delta.dx),
              onHorizontalDragEnd: (_) => onDragEnd(),
              child: MouseRegion(
                cursor: SystemMouseCursors.resizeColumn,
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                  decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(9)),
                  child: Text(text,
                      style: const TextStyle(
                          fontSize: kFsTiny, color: Colors.white, fontWeight: FontWeight.w600,
                          fontFeatures: [FontFeature.tabularFigures()])),
                ),
              ),
            ),
          ),
        ),
      ),
    ]);
  }
}

// ---------------------------------------------------------------------------------------------- transport

class _Transport extends StatelessWidget {
  const _Transport({required this.controller, required this.layer, required this.onLayer});
  final OperaController controller;
  final String layer;
  final ValueChanged<String> onLayer;

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final p = c.project!;
    final cs = Theme.of(context).colorScheme;
    return LayoutBuilder(builder: (context, box) {
      final compact = box.maxWidth < 680;
      final row = Row(children: [
        IconButton(
          key: const ValueKey('play'),
          tooltip: !c.soundReady ? tr('Preparing the sound...') : c.playing ? tr('Pause (space)') : tr('Play (space)'),
          icon: c.soundReady
              ? Icon(c.playing ? Icons.pause_circle_filled : Icons.play_circle_filled, size: 28, color: cs.primary)
              : const SizedBox.square(dimension: 22, child: CircularProgressIndicator(strokeWidth: 2)),
          onPressed: c.soundReady ? c.togglePlay : null,
        ),
        IconButton(
          key: const ValueKey('stop'),
          tooltip: tr('Stop and go back to where it began (S)'),
          icon: const Icon(Icons.stop),
          onPressed: c.stop,
        ),
        IconButton(tooltip: tr('Previous cut ([)'), icon: const Icon(Icons.skip_previous), onPressed: () => c.jumpCut(-1)),
        IconButton(tooltip: tr('Next cut (])'), icon: const Icon(Icons.skip_next), onPressed: () => c.jumpCut(1)),
        const SizedBox(width: kGap),
        Flexible(
          child: Text(compact ? formatTime(c.position) : '${formatTime(c.position)} / ${formatTime(p.duration, tenths: false)}',
              key: const ValueKey('clock'),
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: kFsSmall, fontFeatures: [FontFeature.tabularFigures()])),
        ),
        if (!compact) const Spacer(),
        IconButton(tooltip: tr('Zoom out (Ctrl+3, Ctrl+wheel)'), icon: const Icon(Icons.zoom_out), onPressed: () => c.zoom(1 / 1.5)),
        IconButton(tooltip: tr('Zoom in (Ctrl+1, Ctrl+wheel)'), icon: const Icon(Icons.zoom_in), onPressed: () => c.zoom(1.5)),
        IconButton(tooltip: tr('Fit the section (Ctrl+E)'), icon: const Icon(Icons.fit_screen), onPressed: c.zoomToSection),
        IconButton(tooltip: tr('Fit the whole work (Ctrl+F)'), icon: const Icon(Icons.zoom_out_map), onPressed: c.fitAll),
        const SizedBox(width: kGap),
        Tooltip(
          message: tr('Cut the section at the cursor (M)'),
          child: compact
              ? IconButton(
                  key: const ValueKey('cut-here'),
                  onPressed: p.sections.isEmpty ? null : c.splitAtCursor,
                  icon: const Icon(Icons.content_cut, size: 18))
              : OutlinedButton.icon(
                  key: const ValueKey('cut-here'),
                  onPressed: p.sections.isEmpty ? null : c.splitAtCursor,
                  icon: const Icon(Icons.content_cut, size: 15),
                  label: Text(tr('Cut here'))),
        ),
        const SizedBox(width: kGap),
        SegmentedButton<String>(
          showSelectedIcon: false,
          segments: [
            ButtonSegment(value: 'spectrogram', tooltip: tr('Spectrogram'), icon: const Icon(Icons.graphic_eq, size: 16)),
            ButtonSegment(value: 'waveform', tooltip: tr('Waveform'), icon: const Icon(Icons.show_chart, size: 16)),
          ],
          selected: {layer},
          onSelectionChanged: (s) => onLayer(s.first),
        ),
      ]);
      if (!compact) return row;
      // a narrow pane: smaller buttons, so that the clock keeps its place
      return IconButtonTheme(
        data: IconButtonThemeData(
            style: IconButton.styleFrom(minimumSize: const Size(30, 30), padding: const EdgeInsets.all(3),
                tapTargetSize: MaterialTapTargetSize.shrinkWrap)),
        child: row,
      );
    });
  }
}

// ---------------------------------------------------------------------------------------------- overview

class _Overview extends StatelessWidget {
  const _Overview({required this.controller});
  final OperaController controller;

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final p = c.project!;
    return LayoutBuilder(builder: (context, box) {
      double time(double dx) => (dx / box.maxWidth).clamp(0.0, 1.0) * p.duration;
      // a click moves the cursor there (and the view, keeping its zoom); a drag moves the view
      void center(double dx) {
        final span = c.viewSpan ?? p.duration;
        c.pan(time(dx) - span / 2 - c.viewStart);
      }

      return GestureDetector(
        key: const ValueKey('overview'),
        onTapDown: (d) {
          final t = time(d.localPosition.dx);
          final s = p.at(t);
          if (s != null) c.selectedId = s.id;
          c.ensureVisible(t);
          c.seekTo(t);
        },
        onHorizontalDragUpdate: (d) => center(d.localPosition.dx),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: CustomPaint(
            size: Size(box.maxWidth, box.maxHeight),
            painter: _OverviewPainter(p, c.overview, c.selectedId, c.position, c.viewStart, c.viewSpan,
                Theme.of(context).colorScheme),
          ),
        ),
      );
    });
  }
}

class _OverviewPainter extends CustomPainter {
  _OverviewPainter(this.p, this.overview, this.selected, this.position, this.viewStart, this.viewSpan, this.cs);
  final ProjectView p;
  final Map<String, dynamic>? overview;
  final String? selected;
  final double position, viewStart;
  final double? viewSpan;
  final ColorScheme cs;

  @override
  void paint(Canvas canvas, Size size) {
    final total = p.duration <= 0 ? 1.0 : p.duration;
    double x(double t) => t / total * size.width;
    canvas.drawRect(Offset.zero & size, Paint()..color = cs.surfaceContainerHigh);
    for (final (i, s) in p.sections.indexed) {
      final color = s.id == selected
          ? cs.primary.withValues(alpha: 0.3)
          : (i.isEven ? cs.secondaryContainer : cs.surfaceContainerHighest).withValues(alpha: 0.8);
      canvas.drawRect(Rect.fromLTRB(x(s.start), 0, x(s.end), size.height), Paint()..color = color);
    }
    final rms = (overview?['rms'] as List?)?.cast<num>();
    if (rms != null && rms.isNotEmpty) {
      final hop = (overview!['hop'] as num).toDouble();
      final paint = Paint()..color = cs.onSurfaceVariant.withValues(alpha: 0.55);
      final perPx = math.max(1, (rms.length / size.width).floor());
      for (var px = 0.0; px < size.width; px += 1) {
        final i = (px / size.width * total / hop).floor();
        var peak = 0.0;
        for (var k = i; k < math.min(rms.length, i + perPx); k++) {
          peak = math.max(peak, rms[k].toDouble());
        }
        canvas.drawLine(Offset(px, size.height - 2), Offset(px, size.height - 2 - peak * (size.height - 4)), paint);
      }
    }
    final cut = Paint()
      ..color = cs.outline
      ..strokeWidth = 1;
    for (final s in p.sections.skip(1)) {
      canvas.drawLine(Offset(x(s.start), 0), Offset(x(s.start), size.height), cut);
    }
    // the part shown in the spectrogram
    if (viewSpan != null && viewSpan! < total * 0.999) {
      final frame = Rect.fromLTWH(x(viewStart), 0.5, math.max(3, x(viewSpan!)), size.height - 1);
      canvas.drawRect(frame, Paint()..color = cs.primary.withValues(alpha: 0.10));
      canvas.drawRect(frame, Paint()
        ..color = cs.primary
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.5);
    }
    canvas.drawLine(Offset(x(position), 0), Offset(x(position), size.height), Paint()
      ..color = cs.error
      ..strokeWidth = 1.5);
  }

  @override
  bool shouldRepaint(_OverviewPainter o) => true;
}

// ---------------------------------------------------------------------------------------------- cuts

class _CursorPainter extends CustomPainter {
  _CursorPainter({required this.x, required this.start, required this.end, required this.color});
  final double x;
  final double? start, end;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    for (final (at, c) in [(start, kStartColor), (end, kEndColor)]) {
      if (at != null) {
        canvas.drawLine(Offset(at, 0), Offset(at, size.height), Paint()
          ..color = c
          ..strokeWidth = 2);
      }
    }
    final half = size.height * 0.75;
    canvas.drawPath(
        Path()
          ..moveTo(x, 0)
          ..lineTo(x - half, size.height)
          ..lineTo(x + half, size.height)
          ..close(),
        Paint()..color = color);
  }

  @override
  bool shouldRepaint(_CursorPainter o) => true;
}

class _CutsPainter extends CustomPainter {
  _CutsPainter({required this.sections, required this.from, required this.pxPerSec, required this.start,
      required this.end, required this.position, required this.overview, required this.color, required this.cursor});
  final List<SectionRef> sections;
  final double from, pxPerSec, position;
  final double? start, end;
  final Map<String, dynamic>? overview;
  final Color color, cursor;

  @override
  void paint(Canvas canvas, Size size) {
    double x(double t) => (t - from) * pxPerSec;
    final rms = (overview?['rms'] as List?)?.cast<num>();
    if (rms != null && rms.isNotEmpty) {
      final hop = (overview!['hop'] as num).toDouble();
      final path = Path()..moveTo(0, size.height);
      for (var px = 0.0; px <= size.width; px += 2) {
        final i = ((from + px / pxPerSec) / hop).floor().clamp(0, rms.length - 1);
        path.lineTo(px, size.height - rms[i].toDouble() * 24);
      }
      path.lineTo(size.width, size.height);
      canvas.drawPath(path, Paint()..color = Colors.white.withValues(alpha: 0.18));
    }
    final other = Paint()
      ..color = Colors.white.withValues(alpha: 0.5)
      ..strokeWidth = 1;
    for (final s in sections) {
      canvas.drawLine(Offset(x(s.start), 0), Offset(x(s.start), size.height), other);
    }
    for (final (t, c) in [(start, kStartColor), (end, kEndColor)]) {
      if (t != null) {
        canvas.drawLine(Offset(x(t), 0), Offset(x(t), size.height), Paint()
          ..color = c
          ..strokeWidth = 2.5);
      }
    }
    canvas.drawLine(Offset(x(position), 0), Offset(x(position), size.height), Paint()
      ..color = cursor
      ..strokeWidth = 1.5);
  }

  @override
  bool shouldRepaint(_CutsPainter o) => true;
}
