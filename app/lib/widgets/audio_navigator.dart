import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../core/i18n.dart';
import '../core/opera_controller.dart';
import '../core/project.dart';
import '../core/theme.dart';

const _zooms = [2, 8, 30, 120]; // seconds per tile (engine/caesura_engine/views.py)
const _tileWidth = 512.0;

/// The audio of the work: the energy overview of the whole work (click to jump), the selected section with a
/// margin as a spectrogram (or waveform) with its cuts, and the transport.
class AudioNavigator extends StatefulWidget {
  const AudioNavigator({super.key, required this.controller});
  final OperaController controller;

  @override
  State<AudioNavigator> createState() => _AudioNavigatorState();
}

class _AudioNavigatorState extends State<AudioNavigator> {
  String layer = 'spectrogram';

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = c.project!;
    final cs = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SizedBox(height: 34, child: _Overview(controller: c)),
        const SizedBox(height: 6),
        Expanded(
          child: _MainView(controller: c, layer: layer),
        ),
        const SizedBox(height: 4),
        LayoutBuilder(
          builder: (context, box) {
            final compact = box.maxWidth < 640;
            return Row(
              children: [
                IconButton(
                  key: const ValueKey('play'),
                  tooltip: c.playing ? tr('Pause (space)') : tr('Play (space)'),
                  icon: Icon(
                    c.playing ? Icons.pause_circle_filled : Icons.play_circle_filled,
                    size: 28,
                    color: cs.primary,
                  ),
                  onPressed: c.togglePlay,
                ),
                IconButton(
                  tooltip: tr('Previous cut ([)'),
                  icon: const Icon(Icons.skip_previous),
                  onPressed: () => c.jumpCut(-1),
                ),
                IconButton(
                  tooltip: tr('Back 5 s (←)'),
                  icon: const Icon(Icons.replay_5),
                  onPressed: () => c.seekTo(c.position - 5),
                ),
                IconButton(
                  tooltip: tr('Forward 5 s (→)'),
                  icon: const Icon(Icons.forward_5),
                  onPressed: () => c.seekTo(c.position + 5),
                ),
                IconButton(
                  tooltip: tr('Next cut (])'),
                  icon: const Icon(Icons.skip_next),
                  onPressed: () => c.jumpCut(1),
                ),
                const SizedBox(width: kGap),
                Flexible(
                  child: Text(
                    '${formatTime(c.position)} / ${formatTime(p.duration, tenths: false)}',
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: kFsSmall, fontFeatures: [FontFeature.tabularFigures()]),
                  ),
                ),
                const Spacer(),
                Tooltip(
                  message: tr('Cut the section at the cursor (M)'),
                  child: compact
                      ? IconButton(
                          key: const ValueKey('cut-here'),
                          onPressed: p.sections.isEmpty ? null : c.splitAtCursor,
                          icon: const Icon(Icons.content_cut, size: 18),
                        )
                      : OutlinedButton.icon(
                          key: const ValueKey('cut-here'),
                          onPressed: p.sections.isEmpty ? null : c.splitAtCursor,
                          icon: const Icon(Icons.content_cut, size: 15),
                          label: Text(tr('Cut here')),
                        ),
                ),
                const SizedBox(width: kGap),
                SegmentedButton<String>(
                  showSelectedIcon: false,
                  segments: [
                    ButtonSegment(
                      value: 'spectrogram',
                      tooltip: tr('Spectrogram'),
                      icon: const Icon(Icons.graphic_eq, size: 16),
                    ),
                    ButtonSegment(
                      value: 'waveform',
                      tooltip: tr('Waveform'),
                      icon: const Icon(Icons.show_chart, size: 16),
                    ),
                  ],
                  selected: {layer},
                  onSelectionChanged: (s) => setState(() => layer = s.first),
                ),
              ],
            );
          },
        ),
      ],
    );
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
    return LayoutBuilder(
      builder: (context, box) {
        void jump(double dx) {
          final t = (dx / box.maxWidth).clamp(0.0, 1.0) * p.duration;
          final s = p.at(t);
          if (s != null) c.selectedId = s.id;
          c.seekTo(t);
        }

        return GestureDetector(
          key: const ValueKey('overview'),
          onTapDown: (d) => jump(d.localPosition.dx),
          onHorizontalDragUpdate: (d) => jump(d.localPosition.dx),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: CustomPaint(
              size: Size(box.maxWidth, box.maxHeight),
              painter: _OverviewPainter(p, c.overview, c.selectedId, c.position, Theme.of(context).colorScheme),
            ),
          ),
        );
      },
    );
  }
}

class _OverviewPainter extends CustomPainter {
  _OverviewPainter(this.p, this.overview, this.selected, this.position, this.cs);
  final ProjectView p;
  final Map<String, dynamic>? overview;
  final String? selected;
  final double position;
  final ColorScheme cs;

  @override
  void paint(Canvas canvas, Size size) {
    final total = p.duration <= 0 ? 1.0 : p.duration;
    double x(double t) => t / total * size.width;
    canvas.drawRect(Offset.zero & size, Paint()..color = cs.surfaceContainerHigh);
    for (final (i, s) in p.sections.indexed) {
      final color = s.id == selected
          ? cs.primary.withValues(alpha: 0.28)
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
        final h = peak * (size.height - 4);
        canvas.drawLine(Offset(px, size.height - 2), Offset(px, size.height - 2 - h), paint);
      }
    }
    final cut = Paint()
      ..color = cs.outline
      ..strokeWidth = 1;
    for (final s in p.sections.skip(1)) {
      canvas.drawLine(Offset(x(s.start), 0), Offset(x(s.start), size.height), cut);
    }
    canvas.drawLine(
      Offset(x(position), 0),
      Offset(x(position), size.height),
      Paint()
        ..color = cs.error
        ..strokeWidth = 1.5,
    );
  }

  @override
  bool shouldRepaint(_OverviewPainter o) =>
      o.p != p || o.overview != overview || o.selected != selected || o.position != position || o.cs != cs;
}

// ---------------------------------------------------------------------------------------------- main view

class _MainView extends StatefulWidget {
  const _MainView({required this.controller, required this.layer});
  final OperaController controller;
  final String layer;

  @override
  State<_MainView> createState() => _MainViewState();
}

class _MainViewState extends State<_MainView> {
  String? _dragEdge; // 'start' | 'end' while a cut of the selected section is dragged
  double? _dragTime;

  (double, double) _window(ProjectView p, SectionRef? s) {
    if (s == null) {
      final at = widget.controller.position;
      return (math.max(0, at - 30), math.min(p.duration, at + 30));
    }
    final margin = math.max(2.0, s.duration * 0.1);
    return (math.max(0.0, s.start - margin), math.min(p.duration, s.end + margin));
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = c.project!;
    final s = c.selected;
    final cs = Theme.of(context).colorScheme;
    return LayoutBuilder(
      builder: (context, box) {
        final (from, to) = _window(p, s);
        final span = math.max(0.5, to - from);
        final pxPerSec = box.maxWidth / span;
        final zoom = _zooms.lastWhere((z) => _tileWidth / z >= pxPerSec, orElse: () => _zooms.first);
        double x(double t) => (t - from) * pxPerSec;
        double t(double dx) => from + dx / pxPerSec;
        final tiles = <Widget>[
          for (var i = (from / zoom).floor(); i * zoom < to; i++)
            Positioned(
              left: x(i * zoom.toDouble()),
              width: zoom * pxPerSec + 0.5,
              top: 0,
              bottom: 0,
              child: Image.network(
                c.engine.tileUrl(c.projectId!, widget.layer, zoom, i),
                fit: BoxFit.fill,
                gaplessPlayback: true,
                filterQuality: FilterQuality.medium,
                errorBuilder: (_, _, _) => const SizedBox(),
              ),
            ),
        ];

        String? nearEdge(double dx) {
          if (s == null) return null;
          if ((dx - x(s.start)).abs() < 8) return 'start';
          if ((dx - x(s.end)).abs() < 8) return 'end';
          return null;
        }

        return MouseRegion(
          cursor: SystemMouseCursors.precise,
          child: GestureDetector(
            key: const ValueKey('main-view'),
            onTapDown: (d) => c.seekTo(t(d.localPosition.dx)),
            onHorizontalDragStart: (d) => setState(() {
              _dragEdge = nearEdge(d.localPosition.dx);
              _dragTime = _dragEdge == null ? null : t(d.localPosition.dx);
              if (_dragEdge == null) c.seekTo(t(d.localPosition.dx));
            }),
            onHorizontalDragUpdate: (d) => setState(() {
              if (_dragEdge != null) {
                _dragTime = t(d.localPosition.dx).clamp(0.0, p.duration);
              } else {
                c.seekTo(t(d.localPosition.dx));
              }
            }),
            onHorizontalDragEnd: (_) {
              final edge = _dragEdge, time = _dragTime;
              setState(() => _dragEdge = _dragTime = null);
              if (edge != null && time != null && s != null) c.moveCut(s.id, edge, time);
            },
            child: ClipRect(
              child: Container(
                color: Colors.black,
                child: Stack(
                  children: [
                    ...tiles,
                    // the parts outside the selected section, dimmed
                    if (s != null) ...[
                      Positioned(
                        left: 0,
                        width: math.max(0, x(s.start)),
                        top: 0,
                        bottom: 0,
                        child: ColoredBox(color: Colors.black.withValues(alpha: 0.45)),
                      ),
                      Positioned(
                        left: x(s.end),
                        right: 0,
                        top: 0,
                        bottom: 0,
                        child: ColoredBox(color: Colors.black.withValues(alpha: 0.45)),
                      ),
                    ],
                    Positioned.fill(
                      child: CustomPaint(
                        painter: _CutsPainter(
                          sections: p.sections,
                          from: from,
                          pxPerSec: pxPerSec,
                          selected: s,
                          position: c.position,
                          dragEdge: _dragEdge,
                          dragTime: _dragTime,
                          overview: c.overview,
                          color: cs.primary,
                          cursor: cs.error,
                        ),
                      ),
                    ),
                    Positioned(
                      left: 6,
                      top: 4,
                      child: Text(
                        '${formatTime(from)} – ${formatTime(to)}',
                        style: const TextStyle(fontSize: kFsTiny, color: Colors.white70),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

class _CutsPainter extends CustomPainter {
  _CutsPainter({
    required this.sections,
    required this.from,
    required this.pxPerSec,
    required this.selected,
    required this.position,
    required this.dragEdge,
    required this.dragTime,
    required this.overview,
    required this.color,
    required this.cursor,
  });
  final List<SectionRef> sections;
  final double from, pxPerSec, position;
  final SectionRef? selected;
  final String? dragEdge;
  final double? dragTime;
  final Map<String, dynamic>? overview;
  final Color color, cursor;

  @override
  void paint(Canvas canvas, Size size) {
    double x(double t) => (t - from) * pxPerSec;
    // thin volume envelope at the bottom (silences and applause)
    final rms = (overview?['rms'] as List?)?.cast<num>();
    if (rms != null) {
      final hop = (overview!['hop'] as num).toDouble();
      final path = Path()..moveTo(0, size.height);
      for (var px = 0.0; px <= size.width; px += 2) {
        final i = ((from + px / pxPerSec) / hop).floor().clamp(0, rms.length - 1);
        path.lineTo(px, size.height - rms[i].toDouble() * 28);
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
    if (selected != null) {
      final paint = Paint()
        ..color = color
        ..strokeWidth = 2.5;
      for (final (edge, time) in [('start', selected!.start), ('end', selected!.end)]) {
        final tt = dragEdge == edge ? dragTime! : time;
        canvas.drawLine(Offset(x(tt), 0), Offset(x(tt), size.height), paint);
        canvas.drawRect(Rect.fromCenter(center: Offset(x(tt), 8), width: 10, height: 14), paint);
      }
    }
    canvas.drawLine(
      Offset(x(position), 0),
      Offset(x(position), size.height),
      Paint()
        ..color = cursor
        ..strokeWidth = 1.5,
    );
  }

  @override
  bool shouldRepaint(_CutsPainter o) => true;
}
