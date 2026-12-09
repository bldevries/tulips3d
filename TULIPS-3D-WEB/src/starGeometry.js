import * as THREE from "three";
import { bilinearSample2D, nearestSample2D } from "./bundleLoader.js";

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
  geo.setIndex(indices);
  return geo;
}

/** Re-displaces + re-colours a pie face geometry for the current frame.
 * radiusAtFrac(rFrac, thetaFrac) -> radius in scene units (already
 * through whatever radial-scale transform is active).
 * colorAtFrac(rFrac, thetaFrac) -> THREE.Color. */
export function updatePieFaceGeometry(geo, rSegments, thetaSegments, radiusAtFrac, colorAtFrac) {
  const pos = geo.attributes.position;
  const col = geo.attributes.color;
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
    }
  }
  pos.needsUpdate = true;
  col.needsUpdate = true;
  geo.computeVertexNormals();
}

/** Builds a sampler for data_prof_t_r[labelIndex] at a given frame,
 * returning a (rFrac,thetaFrac)->value function - radial profile data
 * has no theta dependence at all (a 1D profile), so thetaFrac is
 * accepted but ignored; kept symmetric with the chem sampler below so
 * both can share updatePieFaceGeometry's colorAtFrac signature. */
export function makeProfileSampler(profTR, labelIndex, nTime, rResolution, frame) {
  const sliceOffset = (labelIndex * nTime + frame) * rResolution;
  return (rFrac) => {
    const ri = Math.min(Math.round(rFrac * (rResolution - 1)), rResolution - 1);
    return profTR[sliceOffset + ri];
  };
}

/** Same idea for the categorical dominant-species chem_abun map
 * (time, r, theta) - nearest-sample only (interpolating species IDs is
 * meaningless, see bundleLoader.nearestSample2D's own comment). */
export function makeChemSampler(chemAbun, nTheta, rResolution, frame) {
  const frameOffset = frame * rResolution * nTheta;
  return (rFrac, thetaFrac) => {
    const ri = Math.min(Math.round(rFrac * (rResolution - 1)), rResolution - 1);
    const ti = Math.min(Math.round(thetaFrac * (nTheta - 1)), nTheta - 1);
    return chemAbun[frameOffset + ri * nTheta + ti];
  };
}
