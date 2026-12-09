import { BURN_CURVES } from "./coreBurningCurves.js";
import {
  wrapCanvasWithOverlay, makeLatexLabel, positionLatexLabel, removeLatexLabel, labelToLatex, setLatexLabelVisible,
  AXIS_PAD, Y_AXIS_TITLE_X, Y_TICK_RIGHT_X, X_TICK_BOTTOM_OFFSET, X_TITLE_BOTTOM_OFFSET,
} from "./katexLabel.js";

/** Small sidebar core-temperature/density ("TRho") diagram (Ben: "MESA
 * tracks the core temperature and pressure and a graph with those
 * indicating core burning. This is the graph MESA also shows during
 * calculation. With lines in there indicating hydrogen, helium, etc
 * burning.") - log T_center (y, increasing upward) vs log Rho_center (x,
 * increasing to the right), the same orientation as MESA's own pgstar
 * TRho_Profile plot, with the four fixed H/He/C/O ignition boundary
 * curves (see coreBurningCurves.js) drawn as dashed reference lines - the
 * exact same curves DataPrepTulips3D's core_burning.classify_core_burning
 * already compares each frame's (log_center_T, log_center_Rho) against to
 * derive the discrete "core_burning_stage" the info panel/Blender addon
 * show; this plots the full underlying trajectory instead of just the
 * current discrete label, same relationship hrDiagram.js has to logTeff.
 *
 * Structurally a near-twin of HRDiagram (same canvas-redraw-on-
 * updateFrame() approach, same track/marker/label drawing) - kept as a
 * separate class rather than factored into one shared base, since the two
 * genuinely differ (axis reversal + no reference curves for HR; neither
 * axis reversed + four fixed reference curves here) and each is already
 * small enough that sharing code would cost more in indirection than it
 * saves.
 *
 * log_center_T/log_center_Rho are plain existing data_t keys (not a new
 * export) - some older MESA run directories only have the abbreviated
 * log_cntr_T/log_cntr_Rho spelling for the exact same quantity (see
 * mesa_data_interp.py's own fallback for classify_core_burning), so
 * setTracks() callers should pass whichever one the bundle actually has. */
export class CoreBurningDiagram {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.tracks = []; // [{ logRho: Float32Array, logT: Float32Array, color, label }]
    this._bounds = null;
    this._pad = AXIS_PAD;

    this.overlay = wrapCanvasWithOverlay(canvas);
    this._trackLabelEls = [];
    // One persistent label per fixed ignition curve (never rebuilt - the
    // four curves themselves never change, only their on-screen position
    // as the view bounds change, same as the axis titles below).
    this._curveLabelEls = BURN_CURVES.map((curve) =>
      makeLatexLabel(this.overlay, labelToLatex(curve.label), { color: curve.color, fontSize: "10px" })
    );
    const { l, t, b } = this._pad;
    const plotW = canvas.width - l - this._pad.r, plotH = canvas.height - t - b;
    this._xAxisLabel = makeLatexLabel(this.overlay, "\\log\\,\\rho_c");
    positionLatexLabel(this._xAxisLabel, l + plotW / 2, canvas.height - X_TITLE_BOTTOM_OFFSET, { align: "center", valign: "bottom" });
    this._yAxisLabel = makeLatexLabel(this.overlay, "\\log\\,T_c", { rotateDeg: -90 });
    positionLatexLabel(this._yAxisLabel, Y_AXIS_TITLE_X, t + plotH / 2);
  }

  /** tracks: [{ logRho, logT, color, label }, ...]. Entries with no
   * usable logRho/logT array are dropped. Returns true if at least one
   * track remains (main.js uses this to show/hide the whole section). */
  setTracks(tracks) {
    this.tracks = tracks.filter((t) => t.logRho && t.logT && t.logRho.length && t.logT.length);
    this._trackLabelEls.forEach(removeLatexLabel);
    this._trackLabelEls = this.tracks.map((t) =>
      t.label ? makeLatexLabel(this.overlay, labelToLatex(t.label), { color: t.color, fontSize: "11px" }) : null
    );
    if (this.tracks.length === 0) { this._bounds = null; return false; }

    let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
    for (const t of this.tracks) {
      const n = Math.min(t.logRho.length, t.logT.length);
      for (let i = 0; i < n; i++) {
        const x = t.logRho[i], y = t.logT[i];
        if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
        if (x < xMin) xMin = x; if (x > xMax) xMax = x;
        if (y < yMin) yMin = y; if (y > yMax) yMax = y;
      }
    }
    if (!Number.isFinite(xMin)) { this._bounds = null; return false; }
    // 8% padding each side (minimum absolute floor for a near-flat track)
    // so the track/markers never sit flush against the plot border - same
    // choice as hrDiagram.js's own setTracks().
    const padX = Math.max((xMax - xMin) * 0.08, 0.02);
    const padY = Math.max((yMax - yMin) * 0.08, 0.02);
    this._bounds = { xMin: xMin - padX, xMax: xMax + padX, yMin: yMin - padY, yMax: yMax + padY };
    return true;
  }

  _toPx(logRho, logT) {
    const { xMin, xMax, yMin, yMax } = this._bounds;
    const { l, r, t, b } = this._pad;
    const plotW = this.canvas.width - l - r, plotH = this.canvas.height - t - b;
    const fx = (logRho - xMin) / ((xMax - xMin) || 1);
    const fy = (logT - yMin) / ((yMax - yMin) || 1);
    return [l + fx * plotW, t + (1 - fy) * plotH];
  }

  /** Redraws the whole (small) canvas from scratch - axes, the four fixed
   * ignition curves (clipped to the current view via ctx.clip(), rather
   * than manually filtering points - they're tabulated over a far wider
   * logRho/logT range than any single run's own track ever needs), each
   * track's full trajectory, and a marker at `frame` for each track. Only
   * called when the actual data frame changes (main.js's updateFrame()),
   * same as hrDiagram.js's own update(). */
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
      const logRhoTick = xMin + f * (xMax - xMin);
      const [px] = this._toPx(logRhoTick, yMin);
      ctx.strokeStyle = "rgba(255,255,255,0.06)";
      ctx.beginPath(); ctx.moveTo(px, t); ctx.lineTo(px, t + plotH); ctx.stroke();
      ctx.fillStyle = "#8b93a7";
      ctx.textAlign = "left";
      ctx.fillText(logRhoTick.toFixed(1), Math.min(Math.max(px - 11, l), l + plotW - 22), t + plotH + X_TICK_BOTTOM_OFFSET);

      const logTTick = yMin + f * (yMax - yMin);
      const [, py] = this._toPx(xMin, logTTick);
      ctx.strokeStyle = "rgba(255,255,255,0.06)";
      ctx.beginPath(); ctx.moveTo(l, py); ctx.lineTo(l + plotW, py); ctx.stroke();
      ctx.fillStyle = "#8b93a7";
      // Right-aligned against a fixed edge - see AXIS_PAD's own docstring.
      ctx.textAlign = "right";
      ctx.fillText(logTTick.toFixed(2), Y_TICK_RIGHT_X, Math.min(Math.max(py + 3, t + 8), t + plotH));
      ctx.textAlign = "left";
    }
    // Fixed ignition curves, clipped to the plot rectangle - each curve
    // is tabulated over a much wider range than any one run's own
    // (zoomed-in) track bounds, so letting the canvas clip handles that
    // instead of filtering points per curve.
    ctx.save();
    ctx.beginPath();
    ctx.rect(l, t, plotW, plotH);
    ctx.clip();
    for (const curve of BURN_CURVES) {
      ctx.beginPath();
      for (let i = 0; i < curve.logRho.length; i++) {
        const [px, py] = this._toPx(curve.logRho[i], curve.logT[i]);
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = curve.color;
      ctx.globalAlpha = 0.65;
      ctx.lineWidth = 1.2;
      ctx.stroke();
    }
    ctx.restore();
    ctx.globalAlpha = 1;

    // Curve labels - placed at each curve's own LEFTMOST (lowest logRho)
    // tabulated point that actually falls within the current view, just
    // inside the plot box to that point's left (right-aligned text, so it
    // grows further left/inward rather than off the curve), so the label
    // only appears when that curve is visibly in frame (skipped entirely
    // otherwise, same "hide rather than show something misleading" policy
    // as the whole section's own hasData check). Previously this anchored
    // to the curve's RIGHTMOST point and offset up-and-right with no
    // clamping, so a curve exiting near the plot's right or top edge pushed
    // its own label off the canvas entirely ("He"/"C"/"O" falling off
    // screen). Anchoring to the opposite (left) end fixed that, but the
    // first clamp here only bounded the label's own ANCHOR point (its
    // right edge, since align:"right") against the plot's left edge `l` -
    // the label's actual rendered box extends further left from that
    // anchor by its own (unknown in advance) text width, so a label near
    // the plot's left edge still spilled past `l` into the margin, sitting
    // on top of the y-axis line/tick numbers rather than "in the plot area,
    // not on the axis" (Ben's next correction). Measuring each label's own
    // already-rendered offsetWidth/offsetHeight (cheap - it's already in
    // the DOM every frame, no extra render) and clamping against that
    // keeps the label's full box - not just its anchor point - inside
    // [l, l+plotW] x [t, t+plotH], i.e. strictly within the plot rectangle.
    BURN_CURVES.forEach((curve, ci) => {
      const labelEl = this._curveLabelEls[ci];
      let best = null;
      for (let i = 0; i < curve.logRho.length; i++) {
        const x = curve.logRho[i], y = curve.logT[i];
        if (x >= xMin && x <= xMax && y >= yMin && y <= yMax) {
          if (!best || x < best[0]) best = [x, y];
        }
      }
      if (!best) { setLatexLabelVisible(labelEl, false); return; }
      setLatexLabelVisible(labelEl, true);
      const [px, py] = this._toPx(best[0], best[1]);
      const margin = 3;
      const labelW = labelEl.offsetWidth || 0;
      const labelH = labelEl.offsetHeight || 0;
      // align:"right" -> box spans [labelX - labelW, labelX]; valign:"middle"
      // -> box spans [labelY - labelH/2, labelY + labelH/2].
      const labelX = Math.min(Math.max(px - 4, l + labelW + margin), l + plotW - margin);
      const labelY = Math.min(Math.max(py, t + labelH / 2 + margin), t + plotH - labelH / 2 - margin);
      positionLatexLabel(labelEl, labelX, labelY, { align: "right", valign: "middle" });
    });

    this.tracks.forEach((track, ti) => {
      const n = Math.min(track.logRho.length, track.logT.length);
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const [px, py] = this._toPx(track.logRho[i], track.logT[i]);
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.strokeStyle = track.color;
      ctx.globalAlpha = 0.55;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.globalAlpha = 1;

      const i = Math.min(frame, n - 1);
      if (i < 0) return;
      const [px, py] = this._toPx(track.logRho[i], track.logT[i]);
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
