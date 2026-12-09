import katex from "katex";
import "katex/dist/katex.min.css";

/** Shared layout constants for the four sidebar plots' axes (Ben: "the
 * labels on the graphs are not aligned well, they sometimes fall into
 * the plot or over the numbers - give it some more space and align it
 * nicely"). KaTeX-rendered labels are noticeably taller/wider than the
 * old plain "9px sans-serif" canvas tick text they replaced, so the
 * original (tighter) padding/offsets left over from the canvas-only era
 * were too cramped once real math typesetting went in - these were
 * re-derived from actual measured label bounding boxes (getBoundingClientRect()
 * against the worst-case diagram, Mass Transfer Rate's "-106.9"-style
 * wide negative tick numbers + its multi-glyph log|Mdot| title), not
 * guessed, and are shared by all four diagrams so their plot boxes also
 * line up with each other in the sidebar. Layout, left to right along
 * the y-axis margin: [rotated y-axis title column] [gap] [right-aligned
 * tick numbers column] [gap] [plot area] - the tick numbers are
 * right-aligned against a fixed edge (not left-aligned at a fixed start,
 * the old approach) specifically so a wide number like "-106.9" grows
 * LEFT away from the plot instead of right INTO it. */
export const AXIS_PAD = { l: 54, r: 10, t: 8, b: 34 };
export const Y_AXIS_TITLE_X = 9; // rotated title column, left edge
export const Y_TICK_RIGHT_X = AXIS_PAD.l - 5; // tick numbers' right-aligned edge
export const X_TICK_BOTTOM_OFFSET = 11; // tick row's baseline, this far below the plot's own bottom edge
export const X_TITLE_BOTTOM_OFFSET = 3; // title row's bottom, this far above the canvas's own bottom edge

/** Shared helper for the four sidebar plots (HRDiagram, CoreBurningDiagram,
 * MassTransferDiagram, RotationDiagram) - Ben: "use latex formatting for
 * the labels and axes names in the plots". Canvas 2D's own fillText has no
 * real math typesetting (subscripts, Greek letters, a dot-over-M for
 * Mdot, …), so anything genuinely math-flavoured (M_1, log T_eff, omega,
 * …) is rendered as real KaTeX HTML and laid on top of the canvas in an
 * absolutely-positioned overlay div instead. Tick NUMBERS stay plain
 * canvas text (redrawn every frame; not math notation worth the
 * per-frame KaTeX cost) - only axis titles, per-track labels, and (for
 * CoreBurningDiagram) the ignition-curve labels move over to this.
 *
 * Positions are set/updated via plain style.left/top writes, not
 * re-render - KaTeX rendering only happens once per label's lifetime
 * (construction, or setTracks() rebuilding the per-track set), since
 * that's the expensive part; repositioning on every update(frame) is a
 * cheap style write, same cost class as the 3D view's own
 * positionLabel() in main.js. */

/** Wraps `canvas` in a position:relative container (inserted in its
 * place in the DOM) with an absolutely-positioned, same-size,
 * pointer-events:none overlay div on top of it, and returns that overlay.
 * Safe to call exactly once per canvas (each diagram class's own
 * constructor). */
export function wrapCanvasWithOverlay(canvas) {
  const wrapper = document.createElement("div");
  wrapper.style.position = "relative";
  wrapper.style.width = `${canvas.width}px`;
  wrapper.style.height = `${canvas.height}px`;
  canvas.parentNode.insertBefore(wrapper, canvas);
  wrapper.appendChild(canvas);

  const overlay = document.createElement("div");
  overlay.style.position = "absolute";
  overlay.style.inset = "0";
  overlay.style.pointerEvents = "none";
  overlay.style.overflow = "hidden";
  wrapper.appendChild(overlay);
  return overlay;
}

/** Renders bare TeX source (no $ delimiters) into a freshly created,
 * absolutely-positioned div appended to `overlay`, and returns the
 * element so the caller can position/reposition/show/hide it. `color`
 * matches this app's own per-track colour-coding; `rotateDeg` (e.g. -90)
 * renders a vertical axis title using the standard
 * rotate()+translateX(-50%) CSS trick - see positionLatexLabel's own
 * docstring for how the anchor point interacts with it. */
export function makeLatexLabel(overlay, latex, { color, fontSize = "11px", rotateDeg = 0 } = {}) {
  const el = document.createElement("div");
  el.style.position = "absolute";
  el.style.fontSize = fontSize;
  el.style.lineHeight = "1";
  el.style.whiteSpace = "nowrap";
  el.style.color = color || "#8b93a7";
  el.dataset.rotateDeg = String(rotateDeg);
  // CSS's default transform-origin is the box's own CENTER, which depends
  // on the rendered text's length - for a rotated label that makes the
  // post-rotation footprint shift by a different amount for a short title
  // ("M_1") than a long one ("log_{10}(\omega)\ [rad/s]"), even with
  // identical positioning code (this was the actual bug behind "labels
  // fall over the numbers" surviving the first padding fix: Rotation
  // Rate's much longer title landed nowhere near where HR's did). Pinning
  // the origin to the box's own top-left corner instead makes the
  // rotated footprint's position purely a function of the box's HEIGHT
  // (constant - same font-size everywhere), never its width (text
  // length) - see positionLatexLabel's own docstring for the exact
  // geometry this then relies on.
  if (rotateDeg) el.style.transformOrigin = "left top";
  try {
    katex.render(latex, el, { throwOnError: false, displayMode: false });
  } catch {
    el.textContent = latex;
  }
  overlay.appendChild(el);
  return el;
}

/** Positions a label created by makeLatexLabel() so that (x, y) is:
 *  - for an unrotated label (rotateDeg 0): the point named by `align`/
 *    `valign` on the label's own box (e.g. align:"center", valign:
 *    "bottom" puts the label's bottom-center at (x, y) - used for the
 *    x-axis title and the horizontal tick-adjacent per-track labels).
 *  - for a rotated label (rotateDeg -90, the only value this app uses -
 *    vertical y-axis titles): (x, y) becomes the CENTER of the rotated
 *    box, full stop - both axes, regardless of the text's own rendered
 *    width. With transform-origin pinned to the box's own top-left
 *    corner (see makeLatexLabel), `rotate(deg) translateY(-50%)
 *    translateX(-50%)` first centers the (pre-rotation) box around its
 *    own top-left corner - translateX(-50%)/translateY(-50%) resolve
 *    against the box's own width/height respectively, same as any CSS
 *    percentage translate - and THEN rotates that already-self-centered
 *    box around that same corner. Rotating a box already centered on its
 *    own pivot leaves its center exactly on the pivot, so the final
 *    on-screen box winds up centered at (x, y) on BOTH axes: horizontal
 *    span = [x - h/2, x + h/2] (h = the box's own height, i.e. font
 *    thickness - constant, independent of text length) and vertical span
 *    = [y - w/2, y + w/2] (w = the box's own width, i.e. text length -
 *    varies per title, but centering absorbs that automatically instead
 *    of needing it measured in advance). This is what actually fixes
 *    "labels fall over the numbers": previously (no translateX, default
 *    center transform-origin) a long title like Rotation Rate's ended up
 *    shifted horizontally by HALF ITS OWN TEXT LENGTH more than a short
 *    one like HR's, even though both called this with the identical x. */
export function positionLatexLabel(el, x, y, { align = "left", valign = "top" } = {}) {
  el.style.left = `${x}px`;
  el.style.top = `${y}px`;
  const rotateDeg = Number(el.dataset.rotateDeg || 0);
  if (rotateDeg) {
    el.style.transform = `rotate(${rotateDeg}deg) translateY(-50%) translateX(-50%)`;
    return;
  }
  const tx = align === "center" ? "-50%" : align === "right" ? "-100%" : "0";
  const ty = valign === "middle" ? "-50%" : valign === "bottom" ? "-100%" : "0";
  el.style.transform = `translate(${tx}, ${ty})`;
}

export function setLatexLabelVisible(el, visible) {
  el.style.display = visible ? "" : "none";
}

export function removeLatexLabel(el) {
  el?.remove();
}

/** Converts this app's existing plain-string track/curve labels ("M1",
 * "M2", "H", "He", "Orbit", …) into TeX source, so every call site can go
 * on passing/storing the same plain strings they already did (main.js's
 * HR_COLOR_M1 track.label = "M1", coreBurningCurves.js's curve.label =
 * "H", …) instead of hand-writing TeX at each one. "M1"/"M2" (letter(s)
 * followed by digits) become a proper subscript (M_{1}); anything else
 * ("H", "He", "Orbit", …) is wrapped in \mathrm{} so it renders upright,
 * in the same font family as the math labels, rather than KaTeX's
 * default italic (which is only correct for actual variables). */
export function labelToLatex(label) {
  if (!label) return "";
  const m = /^([A-Za-z]+)(\d+)$/.exec(label);
  if (m) return `${m[1]}_{${m[2]}}`;
  return `\\mathrm{${label}}`;
}
