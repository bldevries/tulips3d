/** Small sidebar rotation-rate-vs-time diagram (Ben: "add a plot to the
 * panel to the left showing the rotation of star 1 and star 2 (if present
 * in the data). Also in the same plot show the rotation of the binary") -
 * log10(omega) [rad/s] (y) vs frame index (x), with a vertical
 * current-frame marker. Shares its whole canvas-redraw-on-update()
 * implementation with MassTransferDiagram via TimeSeriesDiagram (see
 * that file's own docstring, and MassTransferDiagram's for why frame
 * index, not age, is the x-axis) - the one real difference is the
 * client-side log10 transform here: omega_surf (each star's own MESA
 * surface angular velocity) and the orbital rate derived from
 * period_days both arrive as raw linear rad/s, unlike log_abs_mdot
 * (which DataPrepTulips3D already log-transforms before export). That
 * transform matters because a tidally-desynchronized donor/accretor
 * pair's surface rotation rates can differ by ~1e5x (see binaryView.js's
 * own omega_reference_max comment) - a linear y-axis would flatten the
 * slower track down to an invisible line at 0.
 *
 * Putting all three rates on one shared-unit (rad/s) axis also makes
 * tidal (de)synchronization directly readable: whenever a star's own
 * track touches the orbital track, that star is rotating in lock-step
 * with the orbit at that point in time. */
import { TimeSeriesDiagram } from "./timeSeriesDiagram.js";

const OMEGA_FLOOR = 1e-10; // rad/s - avoids log10(0)/log10(negative) for a
// non-rotating star or any stray non-positive value; the slowest
// realistic MESA rotator is still many orders of magnitude above this.

export class RotationDiagram extends TimeSeriesDiagram {
  /** tracks (passed to setTracks): [{ omega, color, label }, ...], omega
   * a raw (not yet log-transformed) rad/s time series. */
  constructor(canvas) {
    super(canvas, {
      dataKey: "omega",
      yAxisLatex: "\\log_{10}(\\omega)\\ [\\mathrm{rad/s}]",
      toY: (raw) => Math.log10(Math.max(raw, OMEGA_FLOOR)),
    });
  }
}
