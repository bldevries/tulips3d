/** Small sidebar Hertzsprung-Russell diagram (Ben: "add a hertzsprung-
 * russell diagram die both the profile and binary views that shows the
 * star(s) position in it") - log L (y, increasing upward) vs logTeff (x,
 * DECREASING to the right - the standard HR-diagram convention, hot blue
 * stars on the left, cool red stars on the right). This is a plain 2D
 * canvas overlay in the sidebar, not a 3D scene object - it's the same
 * small physics plot regardless of whether Profile or Binary mode is
 * currently active, since both read off the same underlying bundle(s)
 * (see main.js's updateHRTracks(), called from buildViews() rather than
 * from the view classes themselves).
 *
 * logTeff is already exported for every bundle (used for the star's own
 * Teff-tinted colour); log_L is a newer, opportunistic addition to
 * DataPrepTulips3D's loadMesaHistory() labels list - like the rotation
 * columns documented elsewhere in this app, it's picked up generically
 * if-and-only-if the source MESA run's own history.data has it, so an
 * older bundle predating this feature simply won't have a "log_L"
 * data_t key. setTracks() reports whether it found anything usable so
 * main.js can hide this sidebar section entirely in that case, rather
 * than show an empty/broken plot. */
import {
  wrapCanvasWithOverlay, makeLatexLabel, positionLatexLabel, removeLatexLabel, labelToLatex,
  AXIS_PAD, Y_AXIS_TITLE_X, Y_TICK_RIGHT_X, X_TICK_BOTTOM_OFFSET, X_TITLE_BOTTOM_OFFSET,
} from "./katexLabel.js";

export class HRDiagram {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.tracks = []; // [{ logTeff: Float32Array, logL: Float32Array, color, label }]
    this._bounds = null;
    this._pad = AXIS_PAD;

    this.overlay = wrapCanvasWithOverlay(canvas);
    this._trackLabelEls = [];
    // Axis titles are fixed, data-independent positions (same pad/canvas
    // size for the whole lifetime of this diagram) - rendered and placed
    // once here, never touched again.
    const { l, t, b } = this._pad;
    const plotW = canvas.width - l - this._pad.r, plotH = canvas.height - t - b;
    this._xAxisLabel = makeLatexLabel(this.overlay, "\\log T_{\\mathrm{eff}}");
    positionLatexLabel(this._xAxisLabel, l + plotW / 2, canvas.height - X_TITLE_BOTTOM_OFFSET, { align: "center", valign: "bottom" });
    this._yAxisLabel = makeLatexLabel(this.overlay, "\\log\\,(L / L_\\odot)", { rotateDeg: -90 });
    positionLatexLabel(this._yAxisLabel, Y_AXIS_TITLE_X, t + plotH / 2);
  }

  /** tracks: [{ logTeff, logL, color, label }, ...]. Entries with no
   * usable logTeff/logL array are dropped. Returns true if at least one
   * track remains (main.js uses this to show/hide the whole section). */
  setTracks(tracks) {
    this.tracks = tracks.filter((t) => t.logTeff && t.logL && t.logTeff.length && t.logL.length);
    this._trackLabelEls.forEach(removeLatexLabel);
    this._trackLabelEls = this.tracks.map((t) =>
      t.label ? makeLatexLabel(this.overlay, labelToLatex(t.label), { color: t.color, fontSize: "11px" }) : null
    );
    if (this.tracks.length === 0) { this._bounds = null; return false; }

    let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
    for (const t of this.tracks) {
      const n = Math.min(t.logTeff.length, t.logL.length);
      for (let i = 0; i < n; i++) {
        const x = t.logTeff[i], y = t.logL[i];
        if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
        if (x < xMin) xMin = x; if (x > xMax) xMax = x;
        if (y < yMin) yMin = y; if (y > yMax) yMax = y;
      }
    }
    if (!Number.isFinite(xMin)) { this._bounds = null; return false; }
    // 8% padding each side (minimum absolute floor for a near-flat
    // track, e.g. a single_sun run barely moving in one axis) so the
    // track/markers never sit flush against the plot border.
    const padX = Math.max((xMax - xMin) * 0.08, 0.02);
    const padY = Math.max((yMax - yMin) * 0.08, 0.02);
    this._bounds = { xMin: xMin - padX, xMax: xMax + padX, yMin: yMin - padY, yMax: yMax + padY };
    return true;
  }

  _toPx(logTeff, logL) {
    const { xMin, xMax, yMin, yMax } = this._bounds;
    const { l, r, t, b } = this._pad;
    const plotW = this.canvas.width - l - r, plotH = this.canvas.height - t - b;
    const fx = (logTeff - xMin) / ((xMax - xMin) || 1);
    const fy = (logL - yMin) / ((yMax - yMin) || 1);
    // X reversed: high Teff (hot/blue) on the left, matching every
    // textbook HR diagram.
    return [l + (1 - fx) * plotW, t + (1 - fy) * plotH];
  }

  /** Redraws the whole (small) canvas from scratch - axes, each track's
   * full evolutionary line, and a marker at `frame` for each track.
   * Only called when the actual data frame changes (main.js's
   * updateFrame(), not every rAF tick), so a full redraw is cheap
   * enough with no need for an offscreen background cache. */
  update(frame) {
    const ctx = this.ctx;
    const w = this.canvas.width, h = this.canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (!this._bounds) return;

    const { l, r, t, b } = this._pad;
    const plotW = w - l - r, plotH = h - t - b;
    const { xMin, xMax, yMin, yMax } = this._bounds;

    ctx.strokeStyle = "#262b38";
    ctx.lineWidth = 1;
    ctx.strokeRect(l + 0.5, t + 0.5, plotW, plotH);

    ctx.font = "9px sans-serif";
    ctx.fillStyle = "#8b93a7";
    const N_TICKS = 3;
    for (let i = 0; i <= N_TICKS; i++) {
      const f = i / N_TICKS;
      const logTeffTick = xMax - f * (xMax - xMin); // reversed axis
      const [px] = this._toPx(logTeffTick, yMin);
      ctx.strokeStyle = "rgba(255,255,255,0.06)";
      ctx.beginPath(); ctx.moveTo(px, t); ctx.lineTo(px, t + plotH); ctx.stroke();
      ctx.textAlign = "left";
      ctx.fillText(logTeffTick.toFixed(2), Math.min(Math.max(px - 11, l), l + plotW - 22), t + plotH + X_TICK_BOTTOM_OFFSET);

      const logLTick = yMin + f * (yMax - yMin);
      const [, py] = this._toPx(xMin, logLTick);
      ctx.beginPath(); ctx.moveTo(l, py); ctx.lineTo(l + plotW, py); ctx.stroke();
      // Right-aligned against a fixed edge (not left-aligned at a fixed
      // start) so a wide tick number grows away from the plot/y-axis
      // title instead of into them - see AXIS_PAD's own docstring.
      ctx.textAlign = "right";
      ctx.fillText(logLTick.toFixed(1), Y_TICK_RIGHT_X, Math.min(Math.max(py + 3, t + 8), t + plotH));
      ctx.textAlign = "left";
    }
    this.tracks.forEach((track, ti) => {
      const n = Math.min(track.logTeff.length, track.logL.length);
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const [px, py] = this._toPx(track.logTeff[i], track.logL[i]);
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.strokeStyle = track.color;
      ctx.globalAlpha = 0.55;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.globalAlpha = 1;

      const i = Math.min(frame, n - 1);
      if (i < 0) return;
      const [px, py] = this._toPx(track.logTeff[i], track.logL[i]);
      ctx.beginPath();
      ctx.arc(px, py, 4, 0, Math.PI * 2);
      ctx.fillStyle = track.color;
      ctx.fill();
      ctx.strokeStyle = "#0b0d12";
      ctx.lineWidth = 1.5;
      ctx.stroke();
      const labelEl = this._trackLabelEls[ti];
      if (labelEl) positionLatexLabel(labelEl, px + 6, py - 6, { valign: "bottom" });
    });
  }
}
