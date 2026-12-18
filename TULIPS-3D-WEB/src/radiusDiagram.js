/** Small sidebar radius-vs-time diagram (Ben: "add another diagram on
 * the right that shows the radius (using the radius set in the profile
 * view) of the stars as a function of frame; in the binary view just
 * Rsun") - radius (y) vs frame index (x, same convention as
 * MassTransferDiagram/RotationDiagram - see MassTransferDiagram's own
 * docstring for why frame index, not age), with a vertical current-frame
 * marker. Shares its whole canvas-redraw-on-update() implementation with
 * those two via TimeSeriesDiagram.
 *
 * UNLIKE those two (always the same physical quantity, in the same
 * unit, for the dataset's whole lifetime), this diagram's own Y-AXIS
 * TITLE changes meaning depending on which view is active and, in
 * Profile mode, which Radial Scale is selected - "radius" there can
 * mean physical Rsun, enclosed Msun, or log10(Rsun), matching whatever
 * the pie's own outer edge currently represents; Binary mode always
 * uses physical Rsun (it has no Radial Scale control of its own at
 * all). main.js's own updateRadiusTracks() calls setYAxisLabel()
 * (TimeSeriesDiagram's own method) with the right title every time it
 * rebuilds this diagram's tracks. */
import { TimeSeriesDiagram } from "./timeSeriesDiagram.js";

export class RadiusDiagram extends TimeSeriesDiagram {
  /** tracks (passed to setTracks): [{ radius, color, label }, ...]. */
  constructor(canvas) {
    super(canvas, { dataKey: "radius", yAxisLatex: "R\\ [R_\\odot]" });
  }
}
