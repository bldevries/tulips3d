/** Shared base for the two near-identical "value vs frame index, with a
 * vertical current-frame marker" sidebar diagrams (MassTransferDiagram,
 * RotationDiagram) - same canvas-redraw-on-update() approach, same
 * track/colour/hide-if-missing policy, same axis-grid/tick-label layout.
 * The two differ only in which data key each track carries its series
 * under, the y-axis title, and whether the raw value needs a transform
 * (RotationDiagram's log10) before plotting - see each subclass's own
 * docstring for why frame index (not physical age) is the x-axis, and
 * for the log-transform's own rationale.
 *
 * Does NOT cover HRDiagram or CoreBurningDiagram - both plot one value
 * against ANOTHER value (not against frame index), and CoreBurningDiagram
 * specifically has axis-reversal + reference-curve-overlay needs this
 * base class doesn't; forcing those two into this shape would cost more
 * than the duplication it would remove. */
import {
  wrapCanvasWithOverlay, makeLatexLabel, positionLatexLabel, removeLatexLabel, labelToLatex,
  AXIS_PAD, Y_AXIS_TITLE_X, Y_TICK_RIGHT_X, X_TICK_BOTTOM_OFFSET, X_TITLE_BOTTOM_OFFSET,
} from "./katexLabel.js";

export class TimeSeriesDiagram {
  /** dataKey: the field name each track object carries its series under
   * (e.g. "mdot", "omega"). yAxisLatex: KaTeX source for the y-axis
   * title. toY(raw): optional transform applied to each raw sample
   * before plotting (identity if omitted). */
  constructor(canvas, { dataKey, yAxisLatex, toY = (v) => v }) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this._dataKey = dataKey;
    this._toY = toY;
    this.tracks = [];
    this._bounds = null;
    this._pad = AXIS_PAD;

    this.overlay = wrapCanvasWithOverlay(canvas);
    this._trackLabelEls = [];
    const { l, t, b } = this._pad;
    const plotW = canvas.width - l - this._pad.r, plotH = canvas.height - t - b;
    this._xAxisLabel = makeLatexLabel(this.overlay, "\\mathrm{frame}");
    positionLatexLabel(this._xAxisLabel, l + plotW / 2, canvas.height - X_TITLE_BOTTOM_OFFSET, { align: "center", valign: "bottom" });
    this._yAxisLabel = makeLatexLabel(this.overlay, yAxisLatex, { rotateDeg: -90 });
    positionLatexLabel(this._yAxisLabel, Y_AXIS_TITLE_X, t + plotH / 2);
  }

  /** Swaps the y-axis title for a new one, in place - unlike the fixed
   * titles MassTransferDiagram/RotationDiagram use for their whole
   * lifetime, RadiusDiagram's own title genuinely changes meaning
   * (Enclosed Mass vs physical Rsun vs log10(Rsun)) depending on the
   * Profile view's own Radial Scale selection, so main.js re-calls this
   * whenever that (or the active Profile/Binary mode) changes. Removes
   * and recreates the label element (KaTeX has no in-place "re-render
   * with new source" API) at the exact same position the constructor
   * originally placed it at. */
  setYAxisLabel(latex) {
    removeLatexLabel(this._yAxisLabel);
    const { t, b } = this._pad;
    const plotH = this.canvas.height - t - b;
    this._yAxisLabel = makeLatexLabel(this.overlay, latex, { rotateDeg: -90 });
    positionLatexLabel(this._yAxisLabel, Y_AXIS_TITLE_X, t + plotH / 2);
  }

  /** tracks: [{ [dataKey]: Float32Array, color, label }, ...]. Entries
   * with no usable series are dropped. Returns true if at least one
   * track remains (main.js uses this to show/hide the whole section). */
  setTracks(tracks) {
    const key = this._dataKey;
    this.tracks = tracks.filter((t) => t[key] && t[key].length);
    this._trackLabelEls.forEach(removeLatexLabel);
    this._trackLabelEls = this.tracks.map((t) =>
      t.label ? makeLatexLabel(this.overlay, labelToLatex(t.label), { color: t.color, fontSize: "11px" }) : null
    );
    if (this.tracks.length === 0) { this._bounds = null; return false; }

    let n = 0, yMin = Infinity, yMax = -Infinity;
    for (const t of this.tracks) {
      const series = t[key];
      n = Math.max(n, series.length);
      for (let i = 0; i < series.length; i++) {
        const raw = series[i];
        if (!Number.isFinite(raw)) continue;
        const y = this._toY(raw);
        if (y < yMin) yMin = y; if (y > yMax) yMax = y;
      }
    }
    if (!Number.isFinite(yMin)) { this._bounds = null; return false; }
    // 8% padding (minimum absolute floor for a near-flat track) - same
    // choice as hrDiagram.js/coreBurningDiagram.js's own setTracks().
    const padY = Math.max((yMax - yMin) * 0.08, 0.1);
    this._bounds = { n, yMin: yMin - padY, yMax: yMax + padY };
    return true;
  }

  _toPx(i, y) {
    const { n, yMin, yMax } = this._bounds;
    const { l, r, t, b } = this._pad;
    const plotW = this.canvas.width - l - r, plotH = this.canvas.height - t - b;
    const fx = n > 1 ? i / (n - 1) : 0;
    const fy = (y - yMin) / ((yMax - yMin) || 1);
    return [l + fx * plotW, t + (1 - fy) * plotH];
  }

  /** Redraws the whole (small) canvas from scratch - axes, each track's
   * full line, and a vertical line + small dot (one per track) at the
   * current frame. Only called when the actual data frame changes
   * (main.js's updateFrame()). */
  update(frame) {
    const key = this._dataKey;
    const ctx = this.ctx;
    const w = this.canvas.width, h = this.canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (!this._bounds) return;

    const { l, r, t, b } = this._pad;
    const plotW = w - l - r, plotH = h - t - b;
    const { n, yMin, yMax } = this._bounds;

    ctx.strokeStyle = "#262b38";
    ctx.lineWidth = 1;
    ctx.strokeRect(l + 0.5, t + 0.5, plotW, plotH);

    ctx.font = "9px sans-serif";
    const N_TICKS = 3;
    for (let i = 0; i <= N_TICKS; i++) {
      const f = i / N_TICKS;
      const frameTick = Math.round(f * (n - 1));
      const [px] = this._toPx(frameTick, yMin);
      ctx.strokeStyle = "rgba(255,255,255,0.06)";
      ctx.beginPath(); ctx.moveTo(px, t); ctx.lineTo(px, t + plotH); ctx.stroke();
      ctx.fillStyle = "#8b93a7";
      ctx.textAlign = "left";
      ctx.fillText(String(frameTick), Math.min(Math.max(px - 11, l), l + plotW - 22), t + plotH + X_TICK_BOTTOM_OFFSET);

      const yTick = yMin + f * (yMax - yMin);
      const [, py] = this._toPx(0, yTick);
      ctx.beginPath(); ctx.moveTo(l, py); ctx.lineTo(l + plotW, py); ctx.stroke();
      ctx.fillStyle = "#8b93a7";
      // Right-aligned against a fixed edge - see AXIS_PAD's own docstring.
      ctx.textAlign = "right";
      ctx.fillText(yTick.toFixed(1), Y_TICK_RIGHT_X, Math.min(Math.max(py + 3, t + 8), t + plotH));
      ctx.textAlign = "left";
    }
    for (const track of this.tracks) {
      const series = track[key];
      ctx.beginPath();
      for (let i = 0; i < series.length; i++) {
        const [px, py] = this._toPx(i, this._toY(series[i]));
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.strokeStyle = track.color;
      ctx.globalAlpha = 0.7;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    // Vertical current-frame marker, clamped to the data's own range (a
    // track can be shorter than the slider's own max in principle, same
    // defensive clamp hrDiagram.js/coreBurningDiagram.js already apply to
    // their own current-frame dot).
    const fClamped = Math.min(Math.max(frame, 0), n - 1);
    const [vx] = this._toPx(fClamped, yMin);
    ctx.strokeStyle = "#e4e7ef";
    ctx.globalAlpha = 0.8;
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(vx, t); ctx.lineTo(vx, t + plotH); ctx.stroke();
    ctx.globalAlpha = 1;

    this.tracks.forEach((track, ti) => {
      const series = track[key];
      const i = Math.min(fClamped, series.length - 1);
      if (i < 0) return;
      const [px, py] = this._toPx(i, this._toY(series[i]));
      ctx.beginPath();
      ctx.arc(px, py, 3.5, 0, Math.PI * 2);
      ctx.fillStyle = track.color;
      ctx.fill();
      ctx.strokeStyle = "#0b0d12";
      ctx.lineWidth = 1.2;
      ctx.stroke();
      const labelEl = this._trackLabelEls[ti];
      if (labelEl) positionLatexLabel(labelEl, px + 6, py - 6, { valign: "bottom" });
    });
  }
}
