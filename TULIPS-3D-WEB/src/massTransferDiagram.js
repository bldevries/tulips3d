/** Small sidebar mass-transfer-rate-vs-time diagram (Ben: "make a third
 * graph below the core burning graph that displays mass transfer as a
 * function of time? Add a Vertical line that indicates the current
 * time/frame in the scene") - log|Mdot| (y) vs frame index (x, the same
 * Time Index the "Time" slider itself drives, not physical age - see
 * below for why), with a vertical line at the current frame. Shares its
 * whole canvas-redraw-on-update() implementation with RotationDiagram
 * via TimeSeriesDiagram (see that file's own docstring) - log_abs_mdot
 * already arrives pre-log-transformed from DataPrepTulips3D, so this
 * subclass needs no toY() transform at all, unlike RotationDiagram's.
 *
 * X-axis is frame index, not age, deliberately - this app's "Time" slider
 * and every other time-driven feature (HR/Core-Burning diagram markers,
 * the mass-transfer particle stream's own phase) already treat the frame
 * index as the one proxy for "time" the user actually scrubs, and frame
 * spacing is already non-uniform in real time for the log_to_end/
 * model_number time-scale types - plotting against frame index keeps the
 * vertical marker's x-position a trivial, exact i/(n-1) mapping (matching
 * the slider 1:1) instead of needing to interpolate a non-uniform age
 * array just to place one line. */
import { TimeSeriesDiagram } from "./timeSeriesDiagram.js";

export class MassTransferDiagram extends TimeSeriesDiagram {
  /** tracks (passed to setTracks): [{ mdot, color, label }, ...]. */
  constructor(canvas) {
    super(canvas, { dataKey: "mdot", yAxisLatex: "\\log_{10}|\\dot{M}|" });
  }
}
