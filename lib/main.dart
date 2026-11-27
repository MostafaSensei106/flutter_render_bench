import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/scheduler.dart';
import 'package:material_ui/material_ui.dart';

const ballsPerBatch = 80;
const spawnInterval = 3;
const benchmarkDuration = 33;
const maxBalls = 880;
const spriteSize = 64;
const spriteRadius = 30.0;

const useAtlas = bool.fromEnvironment('USE_ATLAS', defaultValue: true);

void main() {
  runApp(
    const MaterialApp(debugShowCheckedModeBanner: false, home: BenchmarkPage()),
  );
}

final class BallSimulation extends ChangeNotifier {
  math.Random _random = math.Random(42);

  final x = Float32List(maxBalls);
  final y = Float32List(maxBalls);
  final vx = Float32List(maxBalls);
  final vy = Float32List(maxBalls);
  final radius = Float32List(maxBalls);

  final transforms = Float32List(maxBalls * 4);
  final rects = Float32List(maxBalls * 4);
  final colors = Int32List(maxBalls);

  late Float32List activeTransforms;
  late Float32List activeRects;
  late Int32List activeColors;

  static const palette = <int>[
    0xFF0097A7,
    0xFFEC407A,
    0xFFFFCA28,
    0xFFAB47BC,
    0xFF26A69A,
    0xFF29B6F6,
    0xFFEF5350,
  ];

  int count = 0;

  double width = 0;
  double height = 0;

  BallSimulation() {
    for (int i = 0; i < maxBalls; i++) {
      final index = i * 4;

      rects[index] = 0;
      rects[index + 1] = 0;
      rects[index + 2] = spriteSize.toDouble();
      rects[index + 3] = spriteSize.toDouble();
    }

    _updateViews();
  }

  void _updateViews() {
    activeTransforms = Float32List.sublistView(transforms, 0, count * 4);

    activeRects = Float32List.sublistView(rects, 0, count * 4);

    activeColors = Int32List.sublistView(colors, 0, count);
  }

  void reset() {
    count = 0;
    _random = math.Random(42);
    _updateViews();
    notifyListeners();
  }

  void spawn(int amount) {
    final end = math.min(count + amount, maxBalls);
    final batchSize = end - count;

    if (batchSize <= 0) return;

    final centerX = width * 0.5;
    final centerY = height * 0.5;

    const tau = math.pi * 2;

    final angleStep = tau / batchSize;
    final rotation = _random.nextDouble() * tau;

    for (int i = count; i < end; i++) {
      final r = 6.0 + _random.nextDouble() * 7.0;

      final angle =
          rotation +
          (i - count) * angleStep +
          (_random.nextDouble() - 0.5) * angleStep;

      final speed = 100.0 + _random.nextDouble() * 250.0;

      radius[i] = r;

      x[i] = centerX;
      y[i] = centerY;

      vx[i] = math.cos(angle) * speed;
      vy[i] = math.sin(angle) * speed;

      colors[i] = palette[_random.nextInt(palette.length)];

      final index = i * 4;
      final scale = radius[i] / spriteRadius;
      final offset = spriteSize * 0.5 * scale;

      transforms[index] = scale;
      transforms[index + 1] = 0.0;
      transforms[index + 2] = centerX - offset;
      transforms[index + 3] = centerY - offset;
    }

    count = end;
    _updateViews();
  }

  void step(double dt) {
    final n = count;
    final w = width;
    final h = height;

    if (w <= 0 || h <= 0) return;

    for (int i = 0; i < n; i++) {
      final r = radius[i];

      double px = x[i] + vx[i] * dt;
      double py = y[i] + vy[i] * dt;

      final maxX = w - r;
      final maxY = h - r;

      if (maxX <= r) {
        px = w * 0.5;
      } else if (px < r || px > maxX) {
        final span = maxX - r;
        final reflected = (px - r) % (span * 2);

        if (reflected > span) {
          px = maxX - (reflected - span);
          vx[i] = -vx[i];
        } else {
          px = r + reflected;
        }
      }

      if (maxY <= r) {
        py = h * 0.5;
      } else if (py < r || py > maxY) {
        final span = maxY - r;
        final reflected = (py - r) % (span * 2);

        if (reflected > span) {
          py = maxY - (reflected - span);
          vy[i] = -vy[i];
        } else {
          py = r + reflected;
        }
      }

      x[i] = px;
      y[i] = py;

      final index = i * 4;
      final offset = spriteSize * 0.5 * transforms[index];

      transforms[index + 2] = px - offset;
      transforms[index + 3] = py - offset;
    }
    notifyListeners();
  }
}

final class BallPainter extends CustomPainter {
  final BallSimulation simulation;
  final ui.Image sprite;

  final Paint _atlasPaint = Paint()..filterQuality = FilterQuality.low;

  final Paint _circlePaint = Paint()..isAntiAlias = true;

  BallPainter({required this.simulation, required this.sprite})
    : super(repaint: simulation);

  @override
  void paint(Canvas canvas, Size size) {
    if (simulation.count == 0) return;

    if (useAtlas) {
      canvas.drawRawAtlas(
        sprite,
        simulation.activeTransforms,
        simulation.activeRects,
        simulation.activeColors,
        BlendMode.modulate,
        null,
        _atlasPaint,
      );
    } else {
      for (int i = 0; i < simulation.count; i++) {
        _circlePaint.color = Color(simulation.colors[i]);

        canvas.drawCircle(
          Offset(simulation.x[i], simulation.y[i]),
          simulation.radius[i],
          _circlePaint,
        );
      }
    }
  }

  @override
  bool shouldRepaint(covariant BallPainter oldDelegate) {
    return oldDelegate.sprite != sprite || oldDelegate.simulation != simulation;
  }
}

Future<ui.Image> generateSprite() async {
  final recorder = ui.PictureRecorder();
  final canvas = Canvas(recorder);

  final paint = Paint()
    ..color = Colors.white
    ..isAntiAlias = true;

  canvas.drawCircle(const Offset(32, 32), spriteRadius, paint);

  final picture = recorder.endRecording();

  try {
    return await picture.toImage(spriteSize, spriteSize);
  } finally {
    picture.dispose();
  }
}

class BenchmarkPage extends StatefulWidget {
  const BenchmarkPage({super.key});

  @override
  State<BenchmarkPage> createState() => _BenchmarkPageState();
}

class _BenchmarkPageState extends State<BenchmarkPage>
    with SingleTickerProviderStateMixin {
  final simulation = BallSimulation();

  final ballCount = ValueNotifier<int>(0);

  late final Ticker ticker;

  ui.Image? sprite;
  BallPainter? painter;

  bool running = false;
  bool finished = false;

  int previousMicros = 0;

  @override
  void initState() {
    super.initState();

    ticker = createTicker(_tick);

    _initialize();
  }

  Future<void> _initialize() async {
    final image = await generateSprite();

    if (!mounted) {
      image.dispose();
      return;
    }

    setState(() {
      sprite = image;

      painter = BallPainter(simulation: simulation, sprite: image);
    });
  }

  void _start() {
    if (running || sprite == null) return;

    simulation.reset();

    previousMicros = 0;

    simulation.spawn(ballsPerBatch);
    ballCount.value = simulation.count;

    setState(() {
      running = true;
      finished = false;
    });

    ticker.start();
  }

  void _tick(Duration elapsed) {
    const durationMicros = benchmarkDuration * 1000000;
    const intervalMicros = spawnInterval * 1000000;

    final micros = math.min(elapsed.inMicroseconds, durationMicros);

    final dt = (micros - previousMicros) / 1000000.0;

    previousMicros = micros;

    final targetCount = math.min(
      (micros ~/ intervalMicros + 1) * ballsPerBatch,
      maxBalls,
    );

    if (simulation.count < targetCount) {
      simulation.spawn(targetCount - simulation.count);

      ballCount.value = simulation.count;
    }

    simulation.step(dt);

    if (elapsed.inMicroseconds >= durationMicros) {
      ticker.stop();

      setState(() {
        running = false;
        finished = true;
      });
    }
  }

  @override
  void dispose() {
    ticker.dispose();
    simulation.dispose();
    ballCount.dispose();
    sprite?.dispose();

    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFFF8F8F8),
      body: LayoutBuilder(
        builder: (context, constraints) {
          simulation.width = constraints.maxWidth;
          simulation.height = constraints.maxHeight;

          return Stack(
            fit: StackFit.expand,
            children: [
              RepaintBoundary(
                child: CustomPaint(painter: painter, willChange: true),
              ),

              Positioned(
                top: 0,
                left: 16,
                child: SafeArea(
                  bottom: false,
                  child: RepaintBoundary(
                    child: ValueListenableBuilder<int>(
                      valueListenable: ballCount,
                      builder: (context, count, _) {
                        return DecoratedBox(
                          decoration: BoxDecoration(
                            color: Colors.black87,
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Text(
                              'FLUTTER\n'
                              '${useAtlas ? "RAW ATLAS" : "DRAW CIRCLE"}\n'
                              'Balls: $count / $maxBalls\n'
                              'Duration: 33s',
                              style: const TextStyle(
                                color: Colors.white,
                                fontSize: 13,
                                fontFamily: 'monospace',
                              ),
                            ),
                          ),
                        );
                      },
                    ),
                  ),
                ),
              ),

              if (!running)
                Center(
                  child: FilledButton(
                    onPressed: sprite == null ? null : _start,
                    child: Text(finished ? 'Run Again' : 'Start Benchmark'),
                  ),
                ),
            ],
          );
        },
      ),
    );
  }
}
