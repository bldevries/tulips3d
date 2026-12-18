import * as THREE from "three";
import { bilinearSample2D, nearestSample2D } from "./bundleLoader.js";
import { applyProfileRadialScale } from "./radialScale.js";

/** The star's outer Teff-coloured shell - a WEDGE-SHAPED PIECE of the
 * sphere (like a slice of pie/cake: a curved outer-crust surface
 * spanning just `wedgeAngle` of azimuth, capped by the two flat
 * cross-section faces below), matching tulips3dGeometrySimple's own
 * make_star_pie design: the rest of the star (the other
 * 360-wedgeAngle degrees) isn't rendered at all, so the slice is the
 * prominent, visible thing, not a small notch missing from an
 * otherwise-whole star (a real bug caught from a screenshot: the first
 * version of this function kept the LARGE complementary arc and cut
 * out a thin sliver - the exact opposite emphasis from "visualize a
 * slice"). Built directly as a partial THREE.SphereGeometry rather
 * than via a boolean operation (ThreeJS/WebGL has no native CSG, and
 * none is needed here - SphereGeometry's phiStart/phiLength already
 * parameterize exactly this). THREE's SphereGeometry poles sit on
 * +-Y; rotated -90° about X here so poles sit on +-Z instead, matching
 * this project's Z-up convention (see make_pie_side's own
 * z = r*cos(theta)) and the pie cross-section wedge below.
 * wedgeAngle=2*PI gives a seamless full sphere - used for the binary
 * view's two stars.
 *
 * phiStart is fixed at PI/2 - wedgeAngle, not 0: profileView.js's two
 * flat pie faces sit at local rotation.z = 0 and = wedgeAngle, which
 * (after working through this function's own rotateX(-PI/2) and
 * THREE.SphereGeometry's x=-r*cos(phi)*sin(theta)/z=r*sin(phi)*sin(theta)
 * vertex formula) land at sphere azimuth phi = PI/2 and PI/2 - wedgeAngle
 * respectively - NOT phi = 0 and wedgeAngle. A phiStart of 0 therefore
 * built the curved crust at the wrong azimuth entirely, so it didn't
 * meet the two flat faces' actual edges (a real bug caught from a
 * screenshot: the wedge "shell" didn't cover the open edges of the two
 * pie faces as it should). This fixed offset is harmless for the
 * binary view's wedgeAngle=2*PI full-sphere case, since phiStart is
 * irrelevant once phiLength already spans the whole circle. */
export function buildOuterSphereGeometry(radius, wedgeAngle = Math.PI / 6, widthSegments = 48, heightSegments = 32) {
  const phiStart = Math.PI / 2 - wedgeAngle;
  const geo = new THREE.SphereGeometry(
    radius, widthSegments, heightSegments,
    phiStart, wedgeAngle, // phiStart, phiLength - keep ONLY this slice, aligned with the pie faces
    0, Math.PI
  );
  geo.rotateX(-Math.PI / 2);
  return geo;
}

/** One flat half-disc "page" of the pie cross-section - a polar
 * (r, theta) grid in the local X=0 plane, theta in [0, pi] measured
 * from +Z (the same convention and vertex layout as
 * tulips3dGeometrySimple.make_pie_side: x=0, y=r*sin(theta),
 * z=r*cos(theta)). Vertex colours are filled in separately per frame
 * by colorPieVertices() below - this just builds position/index. */
export function buildPieFaceGeometry(rSegments, thetaSegments) {
  const positions = [];
  const uvs = []; // (rFrac, thetaFrac) stashed in uv for per-frame recoloring/redisplacement
  for (let it = 0; it <= thetaSegments; it++) {
    const thetaFrac = it / thetaSegments;
    for (let ir = 0; ir <= rSegments; ir++) {
      const rFrac = ir / rSegments;
      positions.push(0, 0, 0); // filled in by updatePieFaceGeometry
      uvs.push(rFrac, thetaFrac);
    }
  }
  const indices = [];
  const stride = rSegments + 1;
  for (let it = 0; it < thetaSegments; it++) {
    for (let ir = 0; ir < rSegments; ir++) {
      const a = it * stride + ir;
      const b = a + 1;
      const c = a + stride;
      const d = c + 1;
      indices.push(a, b, d, a, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geo.setAttribute("color", new THREE.Float32BufferAttribute(new Float32Array(positions.length), 3));
  // Per-vertex mixing-type marking pattern id (see energyMixingMaterial.js)
  // - only read by the "Energy & Mixing" colour mode's own ShaderMaterial,
  // but kept on every pie face geometry (not conditionally added) so
  // updatePieFaceGeometry's own signature stays uniform across all modes.
  geo.setAttribute("aPattern", new THREE.Float32BufferAttribute(new Float32Array(positions.length / 3), 1));
  geo.setIndex(indices);
  return geo;
}

const _noPattern = () => 0;

/** Re-displaces + re-colours a pie face geometry for the current frame.
 * radiusAtFrac(rFrac, thetaFrac) -> radius in scene units (already
 * through whatever radial-scale transform is active).
 * colorAtFrac(rFrac, thetaFrac) -> THREE.Color.
 * patternAtFrac(rFrac, thetaFrac) -> marking pattern id (see
 * energyMixingMaterial.js), only meaningful in "Energy & Mixing" mode -
 * defaults to "no marking" everywhere else. */
export function updatePieFaceGeometry(geo, rSegments, thetaSegments, radiusAtFrac, colorAtFrac, patternAtFrac = _noPattern) {
  const pos = geo.attributes.position;
  const col = geo.attributes.color;
  const pat = geo.attributes.aPattern;
  const stride = rSegments + 1;
  const c = new THREE.Color();
  for (let it = 0; it <= thetaSegments; it++) {
    const thetaFrac = it / thetaSegments;
    const theta = thetaFrac * Math.PI;
    const sinT = Math.sin(theta), cosT = Math.cos(theta);
    for (let ir = 0; ir <= rSegments; ir++) {
      const rFrac = ir / rSegments;
      const r = radiusAtFrac(rFrac, thetaFrac);
      const idx = it * stride + ir;
      pos.setXYZ(idx, 0, r * sinT, r * cosT);
      colorAtFrac(rFrac, thetaFrac, c);
      col.setXYZ(idx, c.r, c.g, c.b);
      pat.setX(idx, patternAtFrac(rFrac, thetaFrac));
    }
  }
  pos.needsUpdate = true;
  col.needsUpdate = true;
  pat.needsUpdate = true;
  geo.computeVertexNormals();
}

let _warnedProfileRangeTruncated = false;

/** Scans the WHOLE (every frame, every radius) slice of `profTR` for one
 * profile label index, returning its actual {min, max} - used to build a
 * colour scale that actually spans the data (Ben: "the he4 scale does
 * not make sense and differences are not visible very well ... check
 * for the min and max in the data and use that as scale"), instead of
 * the Blender addon's own shared, fixed [-10, 10] domain (see
 * colorLuts.js's profileValueToColor), which only ever coincidentally
 * suited whichever quantities happen to span roughly that range -
 * generalized here to every plain numeric profile column (mass, logT,
 * logRho, he4, en, ...), not just he4. Meant to be called once per
 * (dataset, label) and cached by the caller (see
 * ProfileView.getColorRange) - a full-dataset scan on every animation
 * frame would be wasted work. Same (labelIndex * nTime + frame) *
 * rResolution slicing convention as makeProfileSampler below, just
 * scanning every frame's slice instead of one. */
export function profileValueRange(profTR, labelIndex, nTime, rResolution) {
  const sliceLen = nTime * rResolution;
  const start = labelIndex * sliceLen;
  const end = Math.min(start + sliceLen, profTR.length);
  if (end <= start) {
    if (!_warnedProfileRangeTruncated) {
      _warnedProfileRangeTruncated = true;
      console.error(`[starGeometry] profile data (data_prof_t_r) has no data at all for label index ${labelIndex} (bundle may be truncated/corrupt) - falling back to a [0, 1] colour range.`);
    }
    return { min: 0, max: 1 };
  }
  let min = Infinity, max = -Infinity;
  for (let i = start; i < end; i++) {
    const v = profTR[i];
    if (v < min) min = v;
    if (v > max) max = v;
  }
  return { min, max };
}

/** The star's own outer radius (rFrac=1.0) under `radialMode` (Mass/
 * Rsun/LogR - see radialScale.js), at EVERY frame - the exact same
 * quantity ProfileView's own outerMesh renders at (see its
 * _rawRadiusAtFrac(frame, 1.0)), computed directly from a bundle's own
 * baked arrays rather than requiring a live ProfileView instance. This
 * lets main.js's Radius diagram read this off a FIXED bundle (the
 * "always use the Model Number data" one - Ben) that isn't necessarily
 * the one actually driving the 3D view.
 *
 * In MASS mode this is the "mass" profile column's own value at
 * rFrac=1 - exactly data_prof_t_r[massLabelIndex, frame, r_resolution-1],
 * the same value makeProfileSampler(...)(1.0) would return (its own
 * `ri = round(1.0*(rResolution-1))` always resolves to the last grid
 * index), just read directly rather than through that sampler's
 * closure. In RSUN/LOGR mode it's r_max_rsun[frame] - the general-
 * purpose radial remap (data_radial_remap_rsun, used for every OTHER
 * rFrac) is unnecessary here specifically: that array is normalized
 * to exactly 1.0 at rFrac=1 for every frame by construction (see
 * ProfileView._physicalRadiusRsunAtFrac's own comment), so
 * 1.0 * r_max_rsun[frame] is already the exact answer. */
export function outerRadiusSeriesForBundle(bundle, radialMode) {
  const m = bundle.manifest;
  const tRes = m.t_resolution, rRes = m.r_resolution;
  const rMaxRsun = bundle.getArray("r_max_rsun");
  const out = new Float32Array(tRes);
  if (radialMode === "MASS") {
    const massLabelIndex = m.prof_labels.indexOf("mass");
    const profTR = massLabelIndex >= 0 ? bundle.getArray("data_prof_t_r") : null;
    for (let f = 0; f < tRes; f++) {
      const raw = profTR ? profTR[(massLabelIndex * tRes + f) * rRes + (rRes - 1)] : (rMaxRsun?.[f] ?? 1);
      out[f] = applyProfileRadialScale(raw, radialMode);
    }
  } else {
    for (let f = 0; f < tRes; f++) out[f] = applyProfileRadialScale(rMaxRsun?.[f] ?? 1, radialMode);
  }
  return out;
}

let _warnedProfileSamplerTruncated = false;

/** Builds a sampler for data_prof_t_r[labelIndex] at a given frame,
 * returning a (rFrac,thetaFrac)->value function - radial profile data
 * has no theta dependence at all (a 1D profile), so thetaFrac is
 * accepted but ignored; kept symmetric with the chem sampler below so
 * both can share updatePieFaceGeometry's colorAtFrac signature. */
export function makeProfileSampler(profTR, labelIndex, nTime, rResolution, frame) {
  const sliceOffset = (labelIndex * nTime + frame) * rResolution;
  // Same truncated-bundle risk binaryView.js already guards against for
  // the Roche lobe/potential-grid arrays (LUMO review finding: a short
  // array silently reads undefined -> NaN vertex positions/colors with
  // no error anywhere) - checked once here at sampler-creation time
  // rather than per-vertex, since this is called once per frame but
  // sampled rSegments*thetaSegments times.
  if (sliceOffset + rResolution > profTR.length) {
    if (!_warnedProfileSamplerTruncated) {
      _warnedProfileSamplerTruncated = true;
      console.error(`[starGeometry] profile data (data_prof_t_r) shorter than expected at frame ${frame}, label ${labelIndex} (need ${sliceOffset + rResolution}, got ${profTR.length}) - bundle may be truncated/corrupt; returning 0 for out-of-range samples whenever this recurs.`);
    }
    return () => 0;
  }
  return (rFrac) => {
    const ri = Math.min(Math.round(rFrac * (rResolution - 1)), rResolution - 1);
    return profTR[sliceOffset + ri];
  };
}

let _warnedChemSamplerTruncated = false;

/** Same idea for the categorical dominant-species chem_abun map
 * (time, r, theta) - nearest-sample only (interpolating species IDs is
 * meaningless, see bundleLoader.nearestSample2D's own comment). */
export function makeChemSampler(chemAbun, nTheta, rResolution, frame) {
  const frameOffset = frame * rResolution * nTheta;
  // Same truncated-bundle guard as makeProfileSampler above.
  if (frameOffset + rResolution * nTheta > chemAbun.length) {
    if (!_warnedChemSamplerTruncated) {
      _warnedChemSamplerTruncated = true;
      console.error(`[starGeometry] chemical abundance data (data_chem_abun) shorter than expected at frame ${frame} (need ${frameOffset + rResolution * nTheta}, got ${chemAbun.length}) - bundle may be truncated/corrupt; returning species 0 for out-of-range samples whenever this recurs.`);
    }
    return () => 0;
  }
  return (rFrac, thetaFrac) => {
    const ri = Math.min(Math.round(rFrac * (rResolution - 1)), rResolution - 1);
    const ti = Math.min(Math.round(thetaFrac * (nTheta - 1)), nTheta - 1);
    return chemAbun[frameOffset + ri * nTheta + ti];
  };
}
