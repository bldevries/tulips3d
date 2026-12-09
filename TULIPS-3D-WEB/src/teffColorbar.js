/** Small legend for the Teff->colour scale used to tint every star's
 * surface (see colorLuts.js's teffToColor) - Ben: "can you now also add
 * a color bar that shows the Teff values", then "put one or two
 * (binary) dots in the color bar that move to the right spot
 * corresponding to the time frame... Label them M1 and M2", then "the
 * surface color (Teff) need[s] units ... place latex format the TEFF
 * so the eff is subscript" (then corrected: "Put the Teff(K) units
 * below and not above the color bar"). Draws a horizontal gradient (the
 * same exaggerated colours actually used on the stars, not the raw
 * physical blackbody ones) with tick marks/labels at a few round Kelvin
 * values, plus an optional small triangle marker + label per star at
 * its CURRENT frame's log(Teff) - same convention as the sidebar
 * diagrams' own tick labels (plain canvas fillText, no KaTeX needed for
 * plain numbers) - EXCEPT the one title caption below it all
 * ("T_eff (K)"), which genuinely needs real math typesetting for the
 * subscript, so that one reuses the same KaTeX-overlay mechanism the
 * sidebar diagrams' own axis titles use (see katexLabel.js).
 *
 * The gradient/ticks are dataset-independent (a pure function of the
 * LUT), but the whole thing is still redrawn on every call (see
 * main.js's updateFrame) since markers move every frame and redrawing
 * ~270 gradient pixels is negligible next to the rest of a frame's work -
 * simpler than caching the static part separately. The KaTeX caption is
 * the one genuinely static piece - rendered once per canvas (cached in
 * _captionCache, keyed by the canvas element) rather than re-rendered
 * on every one of those calls. */
import { wrapCanvasWithOverlay, makeLatexLabel, positionLatexLabel } from "./katexLabel.js";

const TICK_K = [3000, 5000, 7000, 10000, 20000, 50000, 100000];
const MARKER_ROW_H = 9; // space for the "M1"/"M2" label text above the triangle
const TRI_W = 5;
const TRI_H = 5;
const BAR_TOP = MARKER_ROW_H + TRI_H;
const BAR_HEIGHT = 12;
const TICK_LEN = 3;
const TICK_LABEL_H = 9; // row below the ticks that the tick numbers occupy
const CAPTION_Y = BAR_TOP + BAR_HEIGHT + TICK_LEN + TICK_LABEL_H; // "T_eff (K)" KaTeX title, below everything else

const _tmpColor = {
  r: 0, g: 0, b: 0,
  setRGB(r, g, b) { this.r = r; this.g = g; this.b = b; return this; },
};

const _captionCache = new WeakMap();

function ensureCaption(canvas) {
  if (_captionCache.has(canvas)) return;
  const overlay = wrapCanvasWithOverlay(canvas);
  const label = makeLatexLabel(overlay, "T_{\\mathrm{eff}}\\ \\mathrm{(K)}", { fontSize: "11px" });
  positionLatexLabel(label, canvas.width / 2, CAPTION_Y, { align: "center", valign: "top" });
  _captionCache.set(canvas, label);
}

// Hot (high Teff) on the left, cold on the right - the traditional HR-
// diagram convention Ben asked for ("It is traditional to have hot to
// the left and cold to the right"), so x increases as logT DECREASES.
function xForLogT(logT, log_t_min, log_t_max, w) {
  const frac = (log_t_max - logT) / (log_t_max - log_t_min);
  return Math.min(Math.max(frac, 0), 1) * (w - 1);
}

/** markers: [{ logTeff, color, label }, ...] - entries with no usable
 * logTeff (undefined/null, e.g. a dataset missing that column) are
 * simply skipped, same as the HR/core-burning diagrams do. */
export function drawTeffColorbar(canvas, luts, markers = []) {
  ensureCaption(canvas);
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  const { log_t_min, log_t_max } = luts.teffLut;

  ctx.clearRect(0, 0, w, h);

  for (let x = 0; x < w; x++) {
    const frac = x / (w - 1);
    const logT = log_t_max - frac * (log_t_max - log_t_min); // hot-left/cold-right, see xForLogT
    luts.teffToColor(logT, _tmpColor);
    ctx.fillStyle = `rgb(${Math.round(_tmpColor.r * 255)}, ${Math.round(_tmpColor.g * 255)}, ${Math.round(_tmpColor.b * 255)})`;
    ctx.fillRect(x, BAR_TOP, 1, BAR_HEIGHT);
  }

  ctx.strokeStyle = "#262b38";
  ctx.strokeRect(0.5, BAR_TOP + 0.5, w - 1, BAR_HEIGHT - 1);

  ctx.font = "9px sans-serif";
  ctx.textBaseline = "top";
  for (const K of TICK_K) {
    const logT = Math.log10(K);
    if (logT < log_t_min || logT > log_t_max) continue;
    const x = xForLogT(logT, log_t_min, log_t_max, w);
    ctx.strokeStyle = "#262b38";
    ctx.beginPath();
    ctx.moveTo(x, BAR_TOP + BAR_HEIGHT);
    ctx.lineTo(x, BAR_TOP + BAR_HEIGHT + TICK_LEN);
    ctx.stroke();
    const label = K >= 1000 ? `${K / 1000}k` : `${K}`;
    ctx.fillStyle = "#8b93a7";
    ctx.textAlign = x < 14 ? "left" : x > w - 14 ? "right" : "center";
    ctx.fillText(label, x, BAR_TOP + BAR_HEIGHT + TICK_LEN + 1);
  }

  ctx.font = "bold 9px sans-serif";
  ctx.textBaseline = "top";
  for (const m of markers) {
    if (m.logTeff === undefined || m.logTeff === null) continue;
    const x = xForLogT(m.logTeff, log_t_min, log_t_max, w);

    ctx.fillStyle = m.color;
    ctx.beginPath();
    ctx.moveTo(x - TRI_W / 2, MARKER_ROW_H);
    ctx.lineTo(x + TRI_W / 2, MARKER_ROW_H);
    ctx.lineTo(x, MARKER_ROW_H + TRI_H);
    ctx.closePath();
    ctx.fill();

    if (m.label) {
      ctx.textAlign = x < 10 ? "left" : x > w - 10 ? "right" : "center";
      ctx.fillText(m.label, x, 0);
    }
  }
}
