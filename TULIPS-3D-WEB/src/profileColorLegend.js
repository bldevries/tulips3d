/** Small legend/colorbar shown at the bottom of the left "MESA Profile"
 * panel, explaining whatever colour scheme the current colorMode
 * actually uses (Ben: "add a legenda ... that explains what each color
 * means. Only show this when mixing is selected. Also ... add a color
 * bar for the energy generation when en is selected. Also show color
 * bars for mass, logT, logRho, he4 ... show an explanation of the
 * colors when chemical composition is selected", then "do not show the
 * anonymous [mixing type]", then "list the colors in the information
 * part in order of how much it occurs[,] and leave out the colors that
 * do not occur in the data set the user is viewing" - this last one
 * SUPERSEDES an earlier, now-removed "order of heaviness" request for
 * the chemical-composition legend specifically: occurrence count is now
 * the one ordering/filtering rule for both discrete legends). One
 * container, three possible renderings depending on colorMode:
 *  - "mixing_type": discrete swatches, one per mixing-process category
 *    that ACTUALLY OCCURS somewhere in the currently-loaded dataset(s)
 *    (both stars' full profile grid, every time step - not just the
 *    current frame), most-common first - anonymous_mixing is also
 *    always excluded regardless of occurrence (MESA's own fallback/
 *    "unhandled case" code, not a real physical process worth
 *    explaining in a legend; still a real palette entry so data that
 *    hits it still renders in some color, just never documented here).
 *  - "__chem__": discrete swatches, one per isotope that's ever actually
 *    the DOMINANT species somewhere in the dataset, most-common first
 *    (chem_elem_labels is bundle-specific - the isotope list a MESA
 *    run's profile_columns.list enables can differ run to run - zipped
 *    by INDEX with chemPalette, exactly how chemIdToColor itself
 *    indexes it, so the legend can never drift out of sync with the
 *    real mapping).
 *  - anything else (mass/logT/logRho/he4/en, or any future plain
 *    numeric profile column): a continuous gradient bar over
 *    profileLut's own fixed [-10, 10] domain - the SAME fixed scale
 *    every one of these quantities is actually colored with (see
 *    colorLuts.js's profileValueToColor), not a per-quantity rescale -
 *    plus a units caption looked up from PROFILE_UNITS below (standard
 *    MESA profile-column units; "en" is MESA's own
 *    sign(eps_nuc)*log10(max(1,|eps_nuc|)) "burn_type" encoding, erg/g/s
 *    - confirmed against MESA's own history_columns.list documentation).
 */
const MIXING_DISPLAY_NAMES = [
  "no mixing", "convective", "overshoot", "semiconvective", "thermohaline",
  "rotation", "rayleigh-taylor", "minimum", null, "leftover convective", "phase separation",
]; // index 8 (anonymous_mixing) is deliberately null - see file doc comment

const GRADIENT_TICKS = [-10, -5, 0, 5, 10];

// Units captions for the plain numeric profile columns (Ben: "All profile
// options need units with the color bar, for example logT now has
// none") - standard MESA profile-column units (mass in Msun, logT/logRho
// in log10(K)/log10(g/cm^3), a mass fraction for he4), matching this
// app's own existing "Msun"/"Rsun" plain-text convention (see the Info
// panel) rather than a `M_\odot`-style symbol. Any future plain numeric
// column not listed here just gets no caption, same as before.
const PROFILE_UNITS = {
  mass: "(Msun, enclosed)",
  logT: "log₁₀(T / K)",
  logRho: "log₁₀(ρ / g·cm⁻³)",
  he4: "(mass fraction)",
  en: "sign·log₁₀|ε| (erg g⁻¹ s⁻¹)",
};

function isotopeDisplayName(name) {
  const m = /^([a-z]+)(\d+)$/i.exec(name);
  if (!m) return name;
  return m[1][0].toUpperCase() + m[1].slice(1) + "-" + m[2];
}

/** Counts how many (time, radius) grid points across ALL given
 * ProfileView instances (one for a single star, two - pv1/pv2 - for a
 * binary's side-by-side profile mode) fall into each of `numCategories`
 * integer bins of the named plain profile column (e.g. "mixing_type").
 * Skips datasets that don't have the column at all (same "just absent"
 * idiom used throughout this app) and any NaN/out-of-range sample. */
function countProfileLabelOccurrences(views, labelName, numCategories) {
  const counts = new Array(numCategories).fill(0);
  for (const v of views) {
    const idx = v.bundle.manifest.prof_labels.indexOf(labelName);
    if (idx < 0) continue;
    const { t_resolution, r_resolution } = v.bundle.manifest;
    const sliceLen = t_resolution * r_resolution;
    const start = idx * sliceLen;
    for (let i = 0; i < sliceLen; i++) {
      const cat = Math.round(v.profTR[start + i]);
      if (cat >= 0 && cat < numCategories) counts[cat]++;
    }
  }
  return counts;
}

/** Same idea for the categorical chem_abun (dominant-species-per-cell)
 * data, which is (time, radius, theta) rather than (time, radius). */
function countChemOccurrences(views, numSpecies) {
  const counts = new Array(numSpecies).fill(0);
  for (const v of views) {
    if (!v.chemAbun) continue;
    for (let i = 0; i < v.chemAbun.length; i++) {
      const cat = Math.round(v.chemAbun[i]);
      if (cat >= 0 && cat < numSpecies) counts[cat]++;
    }
  }
  return counts;
}

/** Two columns, filled top-to-bottom in the FIRST column before
 * continuing into the second (Ben: "not left to right and top to
 * bottom. But first top to bottom in the first column. Then continue
 * in the second column") - CSS grid's own auto-flow:column handles this
 * automatically once it knows how many rows make up one column, which
 * depends on entries.length (10 mixing types vs 19 isotopes), so that
 * part is set here per-call rather than as a fixed CSS rule. */
function buildSwatchGrid(entries) {
  const wrap = document.createElement("div");
  wrap.className = "color-legend-swatches";
  wrap.style.gridTemplateRows = `repeat(${Math.ceil(entries.length / 2)}, auto)`;
  for (const { rgb, label } of entries) {
    const row = document.createElement("div");
    row.className = "color-legend-row";
    const sw = document.createElement("span");
    sw.className = "color-legend-swatch";
    sw.style.background = `rgb(${Math.round(rgb[0] * 255)}, ${Math.round(rgb[1] * 255)}, ${Math.round(rgb[2] * 255)})`;
    const lbl = document.createElement("span");
    lbl.textContent = label;
    row.appendChild(sw);
    row.appendChild(lbl);
    wrap.appendChild(row);
  }
  return wrap;
}

function buildGradientBar(luts, unitsCaption) {
  const wrap = document.createElement("div");

  const canvas = document.createElement("canvas");
  canvas.className = "gradient-colorbar";
  canvas.width = 268;
  canvas.height = 24;
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  const { vmin, vmax } = luts.profileLut;
  const BAR_TOP = 2, BAR_HEIGHT = 12, TICK_LEN = 3;

  const tmp = { r: 0, g: 0, b: 0, setRGB(r, g, b) { this.r = r; this.g = g; this.b = b; return this; } };
  for (let x = 0; x < w; x++) {
    const value = vmin + (x / (w - 1)) * (vmax - vmin);
    luts.profileValueToColor(value, tmp);
    ctx.fillStyle = `rgb(${Math.round(tmp.r * 255)}, ${Math.round(tmp.g * 255)}, ${Math.round(tmp.b * 255)})`;
    ctx.fillRect(x, BAR_TOP, 1, BAR_HEIGHT);
  }
  ctx.strokeStyle = "#262b38";
  ctx.strokeRect(0.5, BAR_TOP + 0.5, w - 1, BAR_HEIGHT - 1);

  ctx.font = "9px sans-serif";
  ctx.textBaseline = "top";
  ctx.fillStyle = "#8b93a7";
  for (const tickValue of GRADIENT_TICKS) {
    if (tickValue < vmin || tickValue > vmax) continue;
    const x = ((tickValue - vmin) / (vmax - vmin)) * (w - 1);
    ctx.strokeStyle = "#262b38";
    ctx.beginPath();
    ctx.moveTo(x, BAR_TOP + BAR_HEIGHT);
    ctx.lineTo(x, BAR_TOP + BAR_HEIGHT + TICK_LEN);
    ctx.stroke();
    ctx.textAlign = x < 10 ? "left" : x > w - 10 ? "right" : "center";
    ctx.fillText(String(tickValue), x, BAR_TOP + BAR_HEIGHT + TICK_LEN + 1);
  }
  wrap.appendChild(canvas);

  if (unitsCaption) {
    const caption = document.createElement("div");
    caption.className = "color-legend-units";
    caption.textContent = unitsCaption;
    wrap.appendChild(caption);
  }
  return wrap;
}

/** container: the always-present <div> to fill. colorMode: the current
 * profileSelect value. luts: loadColorLuts()'s result. profileView: the
 * active ProfileView OR BinaryProfileView instance (its raw profTR/
 * chemAbun arrays are what occurrence counts are computed from; its
 * bundle.manifest.chem_elem_labels names the chemical-composition
 * entries). */
export function updateProfileColorLegend(container, colorMode, luts, profileView) {
  container.innerHTML = "";
  if (!profileView) return;
  const views = profileView.isBinary ? [profileView.pv1, profileView.pv2] : [profileView];
  const manifest = profileView.bundle.manifest;

  if (colorMode === "mixing_type") {
    const counts = countProfileLabelOccurrences(views, "mixing_type", luts.mixingPalette.rgb.length);
    const entries = luts.mixingPalette.rgb
      .map((rgb, i) => ({ rgb, label: MIXING_DISPLAY_NAMES[i], count: counts[i] }))
      .filter((e) => e.label && e.count > 0)
      .sort((a, b) => b.count - a.count);
    container.appendChild(buildSwatchGrid(entries));
  } else if (colorMode === "__chem__") {
    const labels = manifest?.chem_elem_labels ?? [];
    const counts = countChemOccurrences(views, labels.length);
    const entries = labels
      .map((name, i) => ({ rgb: luts.chemPalette.rgba[i] ?? [0.5, 0.5, 0.5], label: isotopeDisplayName(name), count: counts[i] }))
      .filter((e) => e.count > 0)
      .sort((a, b) => b.count - a.count);
    container.appendChild(buildSwatchGrid(entries));
  } else {
    container.appendChild(buildGradientBar(luts, PROFILE_UNITS[colorMode] ?? null));
  }
}
