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
 * container, four possible renderings depending on colorMode:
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
 *  - "__energy_mixing__": the "en" gradient bar, plus a second legend
 *    below it listing (most-common first) whichever mixing-type
 *    categories actually occur AND carry a real marking pattern - see
 *    bake_color_luts.py's MIXING_PATTERN_BY_NAME and
 *    energyMixingMaterial.js; "no mixing" (and anything else mapped to
 *    pattern id 0) is always left out, same as the reference diagram
 *    this mode is modelled on.
 *  - anything else (mass/logT/logRho/he4/en, or any future plain
 *    numeric profile column): a continuous gradient bar over that
 *    quantity's own ACTUAL {min, max} across the whole loaded dataset
 *    (Ben: "the he4 scale does not make sense and differences are not
 *    visible very well ... check for the min and max in the data and
 *    use that as scale", generalized here to every plain numeric
 *    profile column, not just he4 - see ProfileView.getColorRange and
 *    colorLuts.js's profileValueToColor) - NOT the Blender addon's own
 *    shared, fixed [-10, 10] domain, which only ever coincidentally
 *    suited whichever quantities happened to span roughly that range
 *    (he4, a [0, 1] mass fraction, being the clearest counterexample:
 *    its real data occupied a sliver in the middle of that scale, so
 *    almost the whole gradient's colour range was wasted on values that
 *    never occur) - plus a units caption looked up from PROFILE_UNITS
 *    below (standard MESA profile-column units; "en" is MESA's own
 *    sign(eps_nuc)*log10(max(1,|eps_nuc|)) "burn_type" encoding, erg/g/s
 *    - confirmed against MESA's own history_columns.list documentation).
 */
// Keyed by canonical semantic name (mixing_palette.json's own "names"
// entries, shared across both the pre_r15140/post_r15140 tables - see
// DataPrepTulips3D.mixing_types) rather than by raw integer code, since
// the SAME name can sit at a different code in each table (e.g.
// "overshoot_mixing" is code 3 pre-r15140, code 2 post-r15140) - keying
// by code here would silently mislabel whichever table isn't currently
// active. "anonymous_mixing" is deliberately null - see file doc comment.
const MIXING_DISPLAY_NAMES = {
  no_mixing: "no mixing",
  convective_mixing: "convective",
  softened_convective_mixing: "softened convective",
  overshoot_mixing: "overshoot",
  semiconvective_mixing: "semiconvective",
  thermohaline_mixing: "thermohaline",
  rotation_mixing: "rotation",
  rayleigh_taylor_mixing: "rayleigh-taylor",
  minimum_mixing: "minimum",
  anonymous_mixing: null,
  leftover_convective_mixing: "leftover convective",
  phase_separation_mixing: "phase separation",
  crystallized: "crystallized",
};

const GRADIENT_TICK_COUNT = 5; // evenly spaced across [vmin, vmax], including both endpoints - same count the old fixed [-10,-5,0,5,10] scale used

/** A short, readable label for one tick value - 3 significant figures,
 * trailing zeros/decimal point stripped (toPrecision keeps them,
 * Number() back out drops them) so an integer-valued tick (the common
 * case for mass/logT) still reads as e.g. "7" rather than "7.00". */
function formatTickValue(v) {
  if (v === 0) return "0";
  return String(Number(v.toPrecision(3)));
}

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
 * binary's side-by-side profile mode) fall into each of `codes`' integer
 * bins of the named plain profile column (e.g. "mixing_type"). `codes`
 * must be contiguous but need not start at 0 (post_r15140's mixing_type
 * codes start at -1, "crystallized" - see mixingIdToColor's own doc
 * comment in colorLuts.js). Skips datasets that don't have the column at
 * all (same "just absent" idiom used throughout this app) and any
 * NaN/out-of-range sample. */
function countProfileLabelOccurrences(views, labelName, codes) {
  const counts = new Array(codes.length).fill(0);
  const minCode = codes[0];
  for (const v of views) {
    const idx = v.bundle.manifest.prof_labels.indexOf(labelName);
    if (idx < 0) continue;
    const { t_resolution, r_resolution } = v.bundle.manifest;
    const sliceLen = t_resolution * r_resolution;
    const start = idx * sliceLen;
    for (let i = 0; i < sliceLen; i++) {
      const pos = Math.round(v.profTR[start + i]) - minCode;
      if (pos >= 0 && pos < counts.length) counts[pos]++;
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

// "Energy & Mixing" mode's marking patterns (see
// bake_color_luts.py's MIXING_PATTERN_BY_NAME and
// energyMixingMaterial.js's own GLSL copies of these same shapes) - drawn
// here with plain canvas 2D primitives purely for the legend icon, kept
// visually consistent with (not pixel-identical to) the shader's
// procedural versions.
function drawPatternIcon(ctx, w, h, patternId) {
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#1b1f29";
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = "#aab2c5";
  ctx.fillStyle = "#aab2c5";
  ctx.lineWidth = 1;
  const step = 6; // kept coarser than the 3D marking's own frequency (see
  // energyMixingMaterial.js) - matching that density 1:1 made the pattern
  // blur into a flat grey smear rather than a recognisable hatch shape.
  const diag = (dir) => {
    for (let off = -h; off < w + h; off += step) {
      ctx.beginPath();
      if (dir > 0) { ctx.moveTo(off, 0); ctx.lineTo(off - h, h); }
      else { ctx.moveTo(off, 0); ctx.lineTo(off + h, h); }
      ctx.stroke();
    }
  };
  switch (patternId) {
    case 1: // dots
      for (let y = step / 2; y < h; y += step) {
        for (let x = step / 2; x < w; x += step) {
          ctx.beginPath();
          ctx.arc(x, y, 2.2, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      break;
    case 2: // crosshatch
      diag(1); diag(-1);
      break;
    case 3: // diagonal "/"
      diag(1);
      break;
    case 4: // diagonal "\"
      diag(-1);
      break;
    case 5: // horizontal
      for (let y = step / 2; y < h; y += step) {
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
      }
      break;
    case 6: // vertical
      for (let x = step / 2; x < w; x += step) {
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
      }
      break;
  }
}

/** Same row layout as buildSwatchGrid, but each entry's "swatch" is a
 * tiny canvas showing its marking pattern rather than a solid colour -
 * used by the "Energy & Mixing" legend, where the fill colour is always
 * the energy gradient and the pattern alone is what distinguishes one
 * mixing category from another. */
function buildPatternSwatchGrid(entries) {
  const wrap = document.createElement("div");
  wrap.className = "color-legend-swatches";
  wrap.style.gridTemplateRows = `repeat(${Math.ceil(entries.length / 2)}, auto)`;
  for (const { patternId, label } of entries) {
    const row = document.createElement("div");
    row.className = "color-legend-row";
    const sw = document.createElement("canvas");
    sw.className = "color-legend-swatch color-legend-pattern-icon";
    sw.width = 28; sw.height = 20;
    drawPatternIcon(sw.getContext("2d"), sw.width, sw.height, patternId);
    const lbl = document.createElement("span");
    lbl.textContent = label;
    row.appendChild(sw);
    row.appendChild(lbl);
    wrap.appendChild(row);
  }
  return wrap;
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

/** `range`: {min, max} - this quantity's own actual data range (see
 * ProfileView.getColorRange), NOT profileLut's baked-in domain (that's
 * just the fixed underlying colour ramp now - see colorLuts.js's
 * profileValueToColor). */
function buildGradientBar(luts, range, unitsCaption) {
  const wrap = document.createElement("div");

  const canvas = document.createElement("canvas");
  canvas.className = "gradient-colorbar";
  canvas.width = 268;
  canvas.height = 30;
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  const { min: vmin, max: vmax } = range;
  const span = vmax - vmin;
  const BAR_TOP = 2, BAR_HEIGHT = 12, TICK_LEN = 3;

  const tmp = { r: 0, g: 0, b: 0, setRGB(r, g, b) { this.r = r; this.g = g; this.b = b; return this; } };
  for (let x = 0; x < w; x++) {
    const value = vmin + (x / (w - 1)) * span;
    luts.profileValueToColor(value, range, tmp);
    ctx.fillStyle = `rgb(${Math.round(tmp.r * 255)}, ${Math.round(tmp.g * 255)}, ${Math.round(tmp.b * 255)})`;
    ctx.fillRect(x, BAR_TOP, 1, BAR_HEIGHT);
  }
  ctx.strokeStyle = "#262b38";
  ctx.strokeRect(0.5, BAR_TOP + 0.5, w - 1, BAR_HEIGHT - 1);

  ctx.font = "9px sans-serif";
  ctx.textBaseline = "top";
  ctx.fillStyle = "#8b93a7";
  // Evenly spaced across the data's own actual range (including both
  // endpoints, same 5-tick count the old fixed [-10,-5,0,5,10] scale
  // used) - degenerate (vmax === vmin, e.g. a quantity that's perfectly
  // constant across the whole dataset) falls back to one centered tick
  // rather than dividing by a zero span.
  const tickValues = span > 0
    ? Array.from({ length: GRADIENT_TICK_COUNT }, (_, i) => vmin + (i / (GRADIENT_TICK_COUNT - 1)) * span)
    : [vmin];
  for (const tickValue of tickValues) {
    const x = span > 0 ? ((tickValue - vmin) / span) * (w - 1) : (w - 1) / 2;
    ctx.strokeStyle = "#262b38";
    ctx.beginPath();
    ctx.moveTo(x, BAR_TOP + BAR_HEIGHT);
    ctx.lineTo(x, BAR_TOP + BAR_HEIGHT + TICK_LEN);
    ctx.stroke();
    ctx.textAlign = x < 10 ? "left" : x > w - 10 ? "right" : "center";
    ctx.fillText(formatTickValue(tickValue), x, BAR_TOP + BAR_HEIGHT + TICK_LEN + 1);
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
    // Which table (pre_r15140/post_r15140) applies is a per-bundle
    // property (see mixingIdToColor's own doc comment) - for a binary
    // whose two stars somehow came from different MESA versions, the
    // first view's table wins for the WHOLE legend, same simplification
    // `manifest` above already makes for everything else.
    const tableName = manifest?.mixing_type_table ?? "post_r15140";
    const table = luts.mixingPalette[tableName] ?? luts.mixingPalette.post_r15140;
    const counts = countProfileLabelOccurrences(views, "mixing_type", table.codes);
    const entries = table.names
      .map((name, i) => ({ rgb: table.rgb[i], label: MIXING_DISPLAY_NAMES[name], count: counts[i] }))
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
  } else if (colorMode === "__energy_mixing__") {
    // Energy gradient bar first (identical to plain "en" mode - see
    // ProfileView.getColorRange's own "__energy_mixing__" -> "en" alias),
    // then the mixing-marking legend below it - only categories that
    // actually occur AND carry a real marking (patternId > 0) are listed,
    // matching the reference diagram's own convention of leaving
    // "no mixing" (and anything else left deliberately unmarked) out of
    // the legend entirely.
    const range = profileView.getColorRange(colorMode) ?? { min: 0, max: 1 };
    container.appendChild(buildGradientBar(luts, range, PROFILE_UNITS.en ?? null));

    const tableName = manifest?.mixing_type_table ?? "post_r15140";
    const table = luts.mixingPalette[tableName] ?? luts.mixingPalette.post_r15140;
    const counts = countProfileLabelOccurrences(views, "mixing_type", table.codes);
    const entries = table.names
      .map((name, i) => ({ patternId: table.pattern[i], label: MIXING_DISPLAY_NAMES[name], count: counts[i] }))
      .filter((e) => e.label && e.count > 0 && e.patternId > 0)
      .sort((a, b) => b.count - a.count);
    if (entries.length > 0) {
      const grid = buildPatternSwatchGrid(entries);
      grid.classList.add("color-legend-pattern-section"); // extra gap below the gradient bar's units caption - see style.css
      container.appendChild(grid);
    }
  } else {
    const range = profileView.getColorRange(colorMode) ?? { min: 0, max: 1 };
    container.appendChild(buildGradientBar(luts, range, PROFILE_UNITS[colorMode] ?? null));
  }
}
