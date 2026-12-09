import * as THREE from "three";

/** Builds the Roche lobe base mesh - an explicit (theta x phi) vertex
 * grid at rest radius 1.0 where each vertex's rest position IS its own
 * unit direction vector: theta is the polar angle from the LOCAL +X
 * axis (the direction toward the companion star) in [0, pi], phi is
 * the azimuth about that same local-X axis in [0, 2pi) - this exact
 * convention, vertex order, and (theta, phi) linspace match
 * tulips3dGeometrySimple.make_roche_lobe_mesh (and the baked
 * data_rochelobe_shape_{1,2} grids' own indexing), so sampling
 * shapeArray[frame, iTheta, jPhi] and scaling each vertex along its own
 * rest direction reproduces the same teardrop/Roche-potential shape. */
export function buildRocheLobeGeometry(nTheta, nPhi) {
  const positions = [];
  for (let i = 0; i < nTheta; i++) {
    const theta = (Math.PI * i) / (nTheta - 1);
    for (let j = 0; j < nPhi; j++) {
      const phi = (2 * Math.PI * j) / nPhi;
      positions.push(Math.cos(theta), Math.sin(theta) * Math.cos(phi), Math.sin(theta) * Math.sin(phi));
    }
  }
  const indices = [];
  const vidx = (i, j) => i * nPhi + (j % nPhi);
  for (let i = 0; i < nTheta - 1; i++) {
    for (let j = 0; j < nPhi; j++) {
      indices.push(vidx(i, j), vidx(i, j + 1), vidx(i + 1, j + 1));
      indices.push(vidx(i, j), vidx(i + 1, j + 1), vidx(i + 1, j));
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setIndex(indices);
  geo.userData.restPositions = new Float32Array(positions);
  return geo;
}

/** Displaces each vertex along its own rest direction by
 * shapeFrame[iTheta, jPhi] (Rsun, already scaled by the caller). */
export function updateRocheLobeGeometry(geo, nTheta, nPhi, shapeFrame) {
  const pos = geo.attributes.position;
  const rest = geo.userData.restPositions;
  for (let i = 0; i < nTheta; i++) {
    for (let j = 0; j < nPhi; j++) {
      const idx = i * nPhi + j;
      const r = shapeFrame[idx];
      pos.setXYZ(idx, rest[idx * 3] * r, rest[idx * 3 + 1] * r, rest[idx * 3 + 2] * r);
    }
  }
  pos.needsUpdate = true;
  geo.computeVertexNormals();
}
