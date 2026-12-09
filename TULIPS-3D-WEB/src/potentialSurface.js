import * as THREE from "three";

/** Builds the flat (ix, iy) quad-grid topology for the Roche potential-
 * surface "landscape" (generate_nodes.add_geo_nodes_potential_surface's
 * web equivalent) - a displaced height-map, not a closed shape like the
 * Roche lobe. Index flattening idx = iy*nx+ix matches
 * data_rochelobe_potential_grid's own (n_frames, n_y, n_x) row-major
 * layout exactly (DataPrepTulips3D's roche_potential_surface_grid builds
 * it via np.meshgrid(xs, ys) -> shape (n_y, n_x)), so no transpose is
 * needed, same as make_roche_potential_surface_mesh's own vidx(i,j) =
 * j*n_x+i convention. Only the topology (face indices) is built once
 * here - the actual vertex positions are fully recomputed every frame in
 * updatePotentialSurfaceGeometry, since the grid's physical XY footprint
 * scales with the time-varying orbital separation. */
export function buildPotentialSurfaceGeometry(nx, ny) {
  const positions = new Float32Array(nx * ny * 3);
  const indices = [];
  for (let iy = 0; iy < ny - 1; iy++) {
    for (let ix = 0; ix < nx - 1; ix++) {
      const a = iy * nx + ix;
      const b = iy * nx + ix + 1;
      const c = (iy + 1) * nx + ix + 1;
      const d = (iy + 1) * nx + ix;
      indices.push(a, b, c, a, c, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setIndex(indices);
  return geo;
}

/** Repositions every vertex for the current frame.
 *
 * XY footprint: `phiFrame`'s own grid is built in roche_potential_grid's
 * native frame - dimensionless (x,y) in units of the orbital separation,
 * with star 1 sitting at grid x=0 and star 2 at grid x=1
 * (roche_potential_softened's own convention). `xRange`/`yRange` (from
 * the bundle manifest's `potential_x_range`/`potential_y_range`) give
 * that grid's fixed-per-run extent. Scaling by `sep` converts to real
 * Rsun; subtracting `r1` (star 1's own CM-relative distance, always
 * positive here) from X only re-centres the whole landscape onto the
 * CM-relative frame every other BinaryView object already uses - this
 * is exact because r1 == x_com*sep (the same identity
 * add_geo_nodes_potential_surface's own `x_shifted = xy_scale_vec.X -
 * r1_scaled` relies on): grid x=0 (star 1, native frame) lands exactly
 * on BinaryView's own star 1 position (-r1), and grid x=1 (star 2) lands
 * on +r2, given r1+r2=sep. Y is left unscaled-by-anything-but-sep (no
 * CM shift needed there).
 *
 * No extra BLENDER_STAR_SCALE-style constant is needed, unlike the
 * Blender addon - see binaryView.js's own note on why this app positions
 * everything in raw Rsun units directly; binary mode also never exposes
 * a user-selectable radial scale (always RSUN, see applyRadialScale's
 * identity behaviour for that mode), so no applyRadialScale() call is
 * needed here either.
 *
 * Z (height): the Roche potential value itself (already gravitationally
 * softened by DataPrepTulips3D, so it's finite even at the stars'
 * own locations), with NO sign flip - Phi is negative everywhere, and
 * plotting +Phi directly means the deep potential wells at each star
 * read as craters/valleys, which is the physically-correct "rubber
 * sheet" picture (an earlier -Phi version plotted two tall peaks there
 * instead, and was wrong - see add_geo_nodes_potential_surface's own
 * history). `heightScale`/`zOffset` are the same purely-visual tuning
 * knobs as the Blender addon's own (height_scale=3.0, z_offset=1.0) -
 * zOffset lifts the far-field (near-zero-magnitude Phi) edges of the
 * grid clear of the binary system itself, so it reads as a separate
 * floating landscape rather than intersecting the stars/Roche lobes. */
export function updatePotentialSurfaceGeometry(geo, nx, ny, xRange, yRange, phiFrame, sep, r1, heightScale, zOffset, userScale) {
  const pos = geo.attributes.position;
  const [xMin, xMax] = xRange;
  const [yMin, yMax] = yRange;
  for (let iy = 0; iy < ny; iy++) {
    const yRest = yMin + ((yMax - yMin) * iy) / (ny - 1);
    const yWorld = yRest * sep * userScale;
    for (let ix = 0; ix < nx; ix++) {
      const xRest = xMin + ((xMax - xMin) * ix) / (nx - 1);
      const xWorld = (xRest * sep - r1) * userScale;
      const idx = iy * nx + ix;
      const zWorld = (phiFrame[idx] * heightScale + zOffset) * userScale;
      pos.setXYZ(idx, xWorld, yWorld, zWorld);
    }
  }
  pos.needsUpdate = true;
  geo.computeVertexNormals();
}
