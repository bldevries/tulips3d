import JSZip from "jszip";

/** Parses a .tulips3dweb bundle (produced by DataPrepTulips3D.web_export)
 * - two possible shapes, both sharing one data.bin via a flat
 * manifest.arrays[name] offset/length table:
 *
 * - format_version 1 (legacy, still produced by the standalone
 *   tools/export_for_web.py CLI and old per-time_scale_type exports):
 *   one dataset, one time_scale_type, unprefixed array names - returns
 *   { manifest, getArray(name), getDataT(key) } directly, exactly as
 *   before.
 * - format_version 2 (combined - see web_export.export_for_web_combined):
 *   ONE bundle covering every time_scale_type DataPrepTulips3D produced
 *   (Ben: "bundle the linear, log_to_end and model_number data ...
 *   bundles into one ... and give the user ... the choice"), and, for a
 *   binary, BOTH stars at once (Ben: "if it is a binary, just bundle the
 *   two stars into one ... bundle since the user can now switch between
 *   Profile and Binary view") - array names are prefixed per
 *   `${timeScaleType}` (single star) or `${timeScaleType}.star${nr}`
 *   (binary), matching `manifest.variants[timeScaleType]` (or
 *   `.star1`/`.star2`) holding that slice's own per-leaf metadata
 *   (t_resolution, prof_labels, etc. - the exact same fields a
 *   format_version-1 manifest has at its own top level). Returns
 *   { manifest, isCombined: true, isBinary, timeScaleTypes,
 *   getVariant(timeScaleType, starNr) } - getVariant() resolves one
 *   selection down to the SAME { manifest, getArray, getDataT } shape a
 *   format_version-1 bundle returns directly, so every view class
 *   (ProfileView/BinaryView/BinaryProfileView) and the rest of main.js
 *   consumes either format identically, with zero format-awareness of
 *   their own - only main.js's bundle-loading/time-scale-selection code
 *   needs to know the difference. */
export async function loadBundle(file) {
  const zip = await JSZip.loadAsync(file);

  const manifestEntry = zip.file("manifest.json");
  if (!manifestEntry) throw new Error("not a valid .tulips3dweb bundle (missing manifest.json)");
  const manifestText = await manifestEntry.async("string");
  let manifest;
  try {
    manifest = JSON.parse(manifestText);
  } catch {
    throw new Error("not a valid .tulips3dweb bundle (manifest.json is not valid JSON)");
  }

  const dataEntry = zip.file("data.bin");
  if (!dataEntry) throw new Error("not a valid .tulips3dweb bundle (missing data.bin)");
  const dataBuf = await dataEntry.async("arraybuffer");

  // Validate the whole offset/length table up front - cheap (pure
  // arithmetic over the manifest, not the actual array data) and turns a
  // hand-edited/corrupt manifest into one clear error here instead of a
  // RangeError (out-of-bounds offset) or silently-wrong data (misaligned
  // offset/length) deep inside whichever view happens to read that array
  // first. 4-byte alignment is required since every array is Float32.
  if (!manifest.arrays || typeof manifest.arrays !== "object") {
    throw new Error("not a valid .tulips3dweb bundle (manifest.json has no arrays table)");
  }
  for (const [name, meta] of Object.entries(manifest.arrays)) {
    const { offset, length } = meta ?? {};
    if (
      !Number.isInteger(offset) || !Number.isInteger(length) ||
      offset < 0 || length < 0 || offset % 4 !== 0 || length % 4 !== 0 ||
      offset + length > dataBuf.byteLength
    ) {
      throw new Error(`not a valid .tulips3dweb bundle (corrupt array entry "${name}")`);
    }
  }

  const cache = new Map();
  function getArrayRaw(name) {
    if (cache.has(name)) return cache.get(name);
    const meta = manifest.arrays[name];
    if (!meta) return null;
    const arr = new Float32Array(dataBuf, meta.offset, meta.length / 4);
    cache.set(name, arr);
    return arr;
  }

  if (manifest.format_version >= 2) {
    function getVariant(timeScaleType, starNr) {
      let leafManifest = manifest.variants[timeScaleType];
      let prefix = timeScaleType;
      if (manifest.is_binary) {
        leafManifest = leafManifest[`star${starNr}`];
        prefix = `${timeScaleType}.star${starNr}`;
      }
      function getArray(name) { return getArrayRaw(`${prefix}.${name}`); }
      function getDataT(key) { return getArray(`data_t.${key}`); }
      return { manifest: leafManifest, getArray, getDataT };
    }
    return {
      manifest,
      isCombined: true,
      isBinary: !!manifest.is_binary,
      timeScaleTypes: manifest.time_scale_types,
      getVariant,
    };
  }

  function getArray(name) { return getArrayRaw(name); }
  function getDataT(key) { return getArray(`data_t.${key}`); }
  return { manifest, getArray, getDataT };
}

/** Bilinear sample of a (nRows x nCols) row-major Float32Array at
 * normalized fractional coordinates (rowFrac, colFrac) in [0,1]. Used
 * to resample baked profile/chem grids onto whatever mesh resolution
 * the viewer itself renders at, matching the texture-sampling approach
 * the Blender addon's geometry nodes use (see add_geo_nodes_profile's
 * own docstring: "radius_fraction, theta_fraction"). */
export function bilinearSample2D(arr, nRows, nCols, rowFrac, colFrac) {
  const r = Math.min(Math.max(rowFrac, 0), 1) * (nRows - 1);
  const c = Math.min(Math.max(colFrac, 0), 1) * (nCols - 1);
  const r0 = Math.floor(r), r1 = Math.min(r0 + 1, nRows - 1);
  const c0 = Math.floor(c), c1 = Math.min(c0 + 1, nCols - 1);
  const fr = r - r0, fc = c - c0;
  const v00 = arr[r0 * nCols + c0];
  const v01 = arr[r0 * nCols + c1];
  const v10 = arr[r1 * nCols + c0];
  const v11 = arr[r1 * nCols + c1];
  const v0 = v00 * (1 - fc) + v01 * fc;
  const v1 = v10 * (1 - fc) + v11 * fc;
  return v0 * (1 - fr) + v1 * fr;
}

/** Nearest-sample version (for categorical data like the dominant-
 * species chem_abun ID map, where interpolating between two discrete
 * IDs is meaningless). */
export function nearestSample2D(arr, nRows, nCols, rowFrac, colFrac) {
  const r = Math.round(Math.min(Math.max(rowFrac, 0), 1) * (nRows - 1));
  const c = Math.round(Math.min(Math.max(colFrac, 0), 1) * (nCols - 1));
  return arr[r * nCols + c];
}
