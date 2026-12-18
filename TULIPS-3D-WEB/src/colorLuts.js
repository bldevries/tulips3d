import * as THREE from "three";

/** Real blackbody colours (see teffToColor below) stay very close to
 * white across most of the star-forming range - true physical ~3000K
 * is a pale orange, ~30000K a pale blue, never the vivid red/blue a
 * viewer expects (Ben: "the colors do not really come out clear as red
 * or as blue... can you make a color scale that exaggerates the colors
 * a bit more"). Rather than re-deriving the baked LUT itself (that's a
 * whole separate conda/matplotlib pipeline, see bake_color_luts.py, and
 * is shared physics with the Blender addon), teffToColor below pushes
 * each sampled colour's hue toward pure red/blue and deepens it, scaled
 * by how far that temperature sits from the ~6500K white point - so the
 * physical ordering (and a near-white middle) is kept, just visually
 * punchier at both ends. */
const TEFF_WHITE_K = 6500;
const EXAGGERATE_HUE = 0.85; // 0 = untouched physical hue, 1 = fully pure red/blue
const EXAGGERATE_SAT = 1.0; // 0 = untouched saturation, 1 = fully saturated
const EXAGGERATE_DARKEN = 0.4; // 0 = untouched lightness, 1 = fully darkened at the extremes
const EXAGGERATE_GAMMA = 0.55; // <1 front-loads the effect so even moderate temps look pushed

function rgbToHsl(r, g, b) {
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  let h = 0, s = 0;
  const l = (max + min) / 2;
  const d = max - min;
  if (d !== 0) {
    s = d / (1 - Math.abs(2 * l - 1));
    switch (max) {
      case r: h = ((g - b) / d) % 6; break;
      case g: h = (b - r) / d + 2; break;
      default: h = (r - g) / d + 4; break;
    }
    h /= 6;
    if (h < 0) h += 1;
  }
  return [h, s, l];
}

function hslToRgb(h, s, l, out) {
  const c = (1 - Math.abs(2 * l - 1)) * s;
  const x = c * (1 - Math.abs(((h * 6) % 2) - 1));
  const m = l - c / 2;
  let r, g, b;
  if (h < 1 / 6) [r, g, b] = [c, x, 0];
  else if (h < 2 / 6) [r, g, b] = [x, c, 0];
  else if (h < 3 / 6) [r, g, b] = [0, c, x];
  else if (h < 4 / 6) [r, g, b] = [0, x, c];
  else if (h < 5 / 6) [r, g, b] = [x, 0, c];
  else [r, g, b] = [c, 0, x];
  return out.setRGB(r + m, g + m, b + m);
}

/** Loads the three static colour LUTs baked once by
 * tools/bake_color_luts.py (log10(Teff)->RGB blackbody colours, the
 * generic MESA-profile-scalar gradient, and the discrete chemical-
 * composition palette) and returns sampling functions matching exactly
 * what the Blender addon's own DataPrepTulips3D.output_formats colour
 * functions produce. */
export async function loadColorLuts() {
  const [teffLut, profileLut, chemPalette, mixingPalette] = await Promise.all([
    fetch(`${import.meta.env.BASE_URL}luts/teff_lut.json`).then((r) => r.json()),
    fetch(`${import.meta.env.BASE_URL}luts/profile_gradient_lut.json`).then((r) => r.json()),
    fetch(`${import.meta.env.BASE_URL}luts/chem_palette.json`).then((r) => r.json()),
    fetch(`${import.meta.env.BASE_URL}luts/mixing_palette.json`).then((r) => r.json()),
  ]);

  const whiteT = (Math.log10(TEFF_WHITE_K) - teffLut.log_t_min) / (teffLut.log_t_max - teffLut.log_t_min);

  function teffToColor(logTeff, out = new THREE.Color()) {
    const t = (logTeff - teffLut.log_t_min) / (teffLut.log_t_max - teffLut.log_t_min);
    const idx = Math.min(Math.max(Math.round(t * (teffLut.n_samples - 1)), 0), teffLut.n_samples - 1);
    const [r, g, b] = teffLut.rgb[idx];

    const span = t < whiteT ? whiteT : 1 - whiteT;
    const signedDist = Math.min(Math.max((t - whiteT) / (span || 1), -1), 1);
    const mag = Math.pow(Math.abs(signedDist), EXAGGERATE_GAMMA);
    const targetHue = signedDist < 0 ? 0 : 240 / 360;

    let [h, s, l] = rgbToHsl(r, g, b);
    h += (targetHue - h) * EXAGGERATE_HUE * mag;
    s = Math.min(1, s + (1 - s) * EXAGGERATE_SAT * mag);
    l -= l * EXAGGERATE_DARKEN * mag * 0.5;
    return hslToRgb(h, s, l, out);
  }

  /** `range`: {min, max} - the ACTUAL span of the quantity currently
   * being coloured (e.g. one profile column's real min/max across the
   * whole loaded dataset - see ProfileView.getColorRange), not
   * profileLut's own baked vmin/vmax (Ben: "the he4 scale does not make
   * sense and differences are not visible very well ... it is better to
   * check for the min and max in the data and use that as scale",
   * generalized to every plain numeric profile quantity - mass, logT,
   * logRho, en, etc - not just he4). profileLut's baked rgb samples are
   * still the fixed colour RAMP itself (same Purples_r+hot_r merge the
   * Blender addon uses - see tools/bake_color_luts.py); only the
   * value->[0,1] normalization driving which sample gets picked is now
   * per-quantity/per-dataset instead of a single shared fixed domain. */
  function profileValueToColor(value, range, out = new THREE.Color()) {
    const span = range.max - range.min;
    const t = span > 0 ? (value - range.min) / span : 0.5;
    const idx = Math.min(Math.max(Math.round(t * (profileLut.n_samples - 1)), 0), profileLut.n_samples - 1);
    const [r, g, b] = profileLut.rgb[idx];
    return out.setRGB(r, g, b);
  }

  function chemIdToColor(speciesId, out = new THREE.Color()) {
    const idx = Math.min(Math.max(Math.round(speciesId), 0), chemPalette.rgba.length - 1);
    const [r, g, b] = chemPalette.rgba[idx];
    return out.setRGB(r, g, b);
  }

  /** mixing_type is a categorical MESA profile code, but which integer
   * means what CHANGED at MESA release r15140 (e.g. code 2 is
   * "softened convective mixing" pre-r15140 but "overshoot mixing"
   * post-r15140) - so unlike chemIdToColor above, this needs to know
   * WHICH of mixing_palette.json's two tables applies to the bundle this
   * value came from. `tableName`: the bundle manifest's own
   * "mixing_type_table" ("pre_r15140" or "post_r15140" - see
   * DataPrepTulips3D.mixing_types), defaulting to "post_r15140" (every
   * older bundle predating this manifest key is post_r15140 anyway).
   * Each table's own `codes` array is contiguous (so direct index
   * arithmetic works), but NOT necessarily 0-based - post_r15140 starts
   * at -1 ("crystallized"). */
  function mixingIdToColor(mixingTypeId, tableName, out = new THREE.Color()) {
    const table = mixingPalette[tableName] ?? mixingPalette.post_r15140;
    const idx = Math.min(Math.max(Math.round(mixingTypeId) - table.codes[0], 0), table.rgb.length - 1);
    const [r, g, b] = table.rgb[idx];
    return out.setRGB(r, g, b);
  }

  /** Same table lookup as mixingIdToColor, but the "Energy & Mixing"
   * profile mode's own marking pattern id (0 = no marking, see
   * bake_color_luts.py's MIXING_PATTERN_BY_NAME) instead of a colour -
   * that mode's fill colour is already the energy quantity, so the
   * pattern alone distinguishes mixing categories there. */
  function mixingIdToPattern(mixingTypeId, tableName) {
    const table = mixingPalette[tableName] ?? mixingPalette.post_r15140;
    const idx = Math.min(Math.max(Math.round(mixingTypeId) - table.codes[0], 0), table.pattern.length - 1);
    return table.pattern[idx];
  }

  return { teffLut, profileLut, chemPalette, mixingPalette, teffToColor, profileValueToColor, chemIdToColor, mixingIdToColor, mixingIdToPattern };
}
