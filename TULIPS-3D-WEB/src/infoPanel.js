/** Renders the right-sidebar "Info" panel (age/Teff/mass/radius/etc. for
 * the current frame) as real KaTeX math instead of plain text - Ben:
 * "use scientific notation and use latex formatting" for this panel,
 * matching the LaTeX treatment already used for the sidebar diagrams'
 * own axis titles (see katexLabel.js) and the Teff colorbar's caption.
 *
 * Linear-scale quantities that can span many orders of magnitude across
 * a run (age, period, separation, mass, radius) go through sciTex() for
 * proper "m \times 10^{e}" scientific notation. Quantities that are
 * already log-scaled (log Teff, log|Mdot|) are NOT additionally put in
 * scientific notation - doing so would be redundant (log-scaling exists
 * precisely to compress a wide dynamic range into a small, already
 * easy-to-read number) - they just get proper LaTeX subscripts instead.
 *
 * Each line is built as one TeX string mixing \text{} (for labels/units,
 * upright and spacing-preserving) with real math (subscripts, \odot,
 * \dot{M}, …) and rendered with a single katex.render call - simpler
 * than mixing separate text nodes and math spans. */
import katex from "katex";
import "katex/dist/katex.min.css";

const MISSING = "\\text{-}";

/** Formats `value` as a TeX scientific-notation fragment, e.g.
 * 14712493.4 -> "1.471 \times 10^{7}". Drops the "\times 10^{e}" part
 * when e===0 (e.g. 5.213 stays "5.213", not "5.213 \times 10^{0}") -
 * exponent-0 is the common case for Rsun-scale radii/masses, and
 * writing it out would just be clutter, not genuine scientific
 * notation. `sig` is the number of digits after the decimal point in
 * the mantissa (same precision toExponential/toFixed takes). */
export function sciTex(value, sig = 3) {
  if (value === undefined || value === null || Number.isNaN(value)) return MISSING;
  if (value === 0) return (0).toFixed(sig);
  const neg = value < 0;
  const [mantissa, expPart] = Math.abs(value).toExponential(sig).split("e");
  const exp = parseInt(expPart, 10);
  const sign = neg ? "-" : "";
  return exp === 0 ? `${sign}${mantissa}` : `${sign}${mantissa} \\times 10^{${exp}}`;
}

/** Plain fixed-point TeX fragment for already-log-scaled quantities
 * (log Teff, log|Mdot|) - no scientific notation, see file doc comment. */
export function fixedTex(value, digits = 3) {
  if (value === undefined || value === null || Number.isNaN(value)) return MISSING;
  return value.toFixed(digits);
}

/** container: the always-present #info-panel div. lines: array of bare
 * TeX strings (no $ delimiters), one per displayed line. */
export function renderInfoPanel(container, lines) {
  container.innerHTML = "";
  for (const tex of lines) {
    const el = document.createElement("div");
    el.className = "info-line";
    try {
      katex.render(tex, el, { throwOnError: false, displayMode: false });
    } catch {
      el.textContent = tex;
    }
    container.appendChild(el);
  }
}
