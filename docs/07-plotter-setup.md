# 7. Bachin TA4 plotter setup and calibration

## Connection
1. Power the plotter using its specified supply.
2. Connect it to the Windows PC by USB.
3. Identify the COM port in Device Manager.
4. Select the port in the host controller.
5. Close other serial monitors that may hold the port.

The current host opens serial at **115200 baud** with a 5-second timeout.

## Host initialization
The host sends line breaks, reads startup data, sets X/Y origin with `G92 X0 Y0`, performs its configured Z calibration move, sets `G92 Z0`, and sends `$1=255` to retain stepper holding torque. Verify machine mechanics and controller configuration before running on unfamiliar hardware.

## Current source defaults

| Setting | Default |
|---|---:|
| Pen down Z | 0.6 mm |
| Pen up Z | -5.0 mm |
| X/Y offsets | 0.0 mm |
| X/Y scales | 1.0 |
| Drawing feed | 2000 |
| Corner feed | 700 |
| Travel feed | 6000 |
| Pen move feed | 1200 |
| Pen-up feed | 3000 |

These are code defaults, not universal safe values. Host UI exposes pen pressure, X/Y offsets, X/Y scale and Draw Test Frame.

## Stroke-to-G-code
Android normalizes points to 595 × 842 points. Host converts points to millimetres using 25.4/72 mm per point, applies X/Y scale and offsets, and inverts Y. It deduplicates, smooths, resamples and simplifies paths, limits segment length and plans feed rates around curves.

The generated program uses metric and absolute positioning (`G21`, `G90`, `G94`). It moves to each stroke start, lowers the pen, draws, lifts the pen and returns to X0 Y0. Current defaults use `G1 Z-5.00` for pen-up and `G1 Z0.60` for pen-down. Do not substitute generic M3/M5 mappings.

## Calibration
1. Load scrap paper and confirm origin.
2. Connect host and wait for Machine ready.
3. Draw Test Frame.
4. Measure rectangle and corner marks.
5. Adjust X/Y offsets and scale in small increments.
6. Repeat until output fits the paper.
7. Test pen pressure before a real job.

Pause handling finishes active motion, lifts the pen, waits and lowers it on resume. Abort sends a GRBL soft reset and runs the host return/recalibration sequence. Keep an operator near the machine's power/stop control.
