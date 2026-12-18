import * as THREE from "three";
import { buildOuterSphereGeometry } from "./starGeometry.js";
import { createStarMaterial } from "./starMaterial.js";
import { buildRocheLobeGeometry, updateRocheLobeGeometry } from "./rocheLobe.js";
import { buildPotentialSurfaceGeometry, updatePotentialSurfaceGeometry } from "./potentialSurface.js";
import { buildMassTransferParticles, updateMassTransferParticles, MT_MAX_PARTICLES, mdotToParticleCount } from "./massTransferParticles.js";
import { applyRadialScale } from "./radialScale.js";
import { markBloomed, disposeObject3D } from "./sceneSetup.js";
import { arrayMax } from "./utils.js";
import { makeRotationArrow, updateRotationArrowLength } from "./rotationArrow.js";
import { makeRadiusAxis } from "./radiusAxis.js";

// Schwarzschild radius R_s = 2GM/c^2 of a MESA point-mass companion (a
// real binary component with no stellar model of its own - almost always
// a compact object, e.g. a black hole or neutron star, in this project's
// own data - see point_mass_index) at its CURRENT mass, Ben: "lets try to
// make this sphere as large as its event horizon would be". In solar
// units, R_s(Rsun) = SCHWARZSCHILD_RSUN_PER_MSUN * M(Msun): the Sun's own
// R_s is ~2.9533 km (2*G*Msun/c^2), and Rsun itself is ~695,700 km (IAU
// nominal), giving this ratio. Genuinely tiny next to a real star's own
// radius (a 10 Msun black hole is ~30 km, vs. tens-to-hundreds of Rsun for
// the real donor) - that's physically correct, not a bug.
export const SCHWARZSCHILD_RSUN_PER_MSUN = 2.9533 / 695700;

/** The Schwarzschild radius (Rsun) of a MESA point-mass companion at
 * mesh slot `slotNr` (1 or 2), at the given frame - a plain function of
 * (bundle, slotNr, frame) with no BinaryView instance needed, reading
 * that slot's own mass straight off `star_${slotNr}_mass`, one of the
 * universal data_t fields present regardless of which star number is
 * the point mass (MESA's binary module tracks both stars' masses even
 * when one has no stellar model of its own - see BinaryView's own
 * sharedBundle docstring). Falls back to a tiny (not zero - a zero
 * mesh scale/plotted radius is a degenerate, not just small, value)
 * default if that mass is ever missing. Exported (not just this
 * class's own private _pointMassRadiusRsun, which just delegates here)
 * so main.js's Radius diagram can compute the same quantity directly
 * against whichever bundle it needs (not necessarily the one actually
 * driving the live 3D view - Ben: "always use the Model Number data"). */
export function pointMassRadiusRsun(bundle, slotNr, frame) {
  const m = bundle.getDataT(`star_${slotNr}_mass`)?.[frame];
  return m !== undefined && m > 0 ? SCHWARZSCHILD_RSUN_PER_MSUN * m : 1e-6;
}

const ORBIT_PATH_SEGMENTS = 128;
// Same M1/M2 colour convention as the HR/core-burning/rotation-rate
// diagrams and the star labels (main.js's own HR_COLOR_M1/HR_COLOR_M2) -
// duplicated here rather than imported since this file has no existing
// dependency on main.js's constants (same "small constant, OK to repeat"
// precedent as ROTATION_COLOR_ORBITAL in rotationDiagram.js).
const ORBIT_COLOR_M1 = 0x6fb7ff;
const ORBIT_COLOR_M2 = 0xff9d5c;

/** A unit circle (radius 1) lying flat in the XY plane (z=0 for every
 * point) - BinaryView already places both stars at z=0 (position.set(x,
 * 0, 0)) and spins "Rotate Around CM" entirely within that same plane
 * (group.rotation.z), so this is exactly the plane a star's own orbit
 * around the CM lies in. Scaled per-frame (mesh.scale.setScalar) to the
 * star's own CURRENT distance from the CM, rather than rebuilt - see
 * this file's own update() and setShowOrbitPaths's docstring for why a
 * uniformly-scaled circle (not a true ellipse) is the right shape for
 * every dataset this app actually loads. */
function buildOrbitRingGeometry(segments) {
  const positions = new Float32Array((segments + 1) * 3);
  for (let i = 0; i <= segments; i++) {
    const theta = (i / segments) * Math.PI * 2;
    positions[i * 3] = Math.cos(theta);
    positions[i * 3 + 1] = Math.sin(theta);
    positions[i * 3 + 2] = 0;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  return geo;
}

/** The binary "whole system" view: two full stars (reusing the same
 * outer-sphere rig the profile view uses, just with no wedge cut),
 * positioned along the X axis by their own distance from the centre
 * of mass, plus their Roche lobes and the donor-accretor mass-transfer
 * line - the ThreeJS equivalent of tulips3d_create_binary. Binary
 * radial scale is locked to RSUN (matching the addon's own choice -
 * see SIDEBAR_PT_tulips3d_panel's own comment on why). */
export class BinaryView {
  /** `pointMassIndex`: 0 for a genuine two-real-star binary (bundleStar1/
   * bundleStar2 both non-null, as always); 1 or 2 when that mesh SLOT has
   * no real stellar model at all - a MESA point_mass_index companion -
   * in which case the OTHER of bundleStar1/bundleStar2 is null and this
   * one real bundle is passed in whichever slot it actually belongs to
   * (see main.js's own buildViews). That one real bundle still carries
   * every run-wide/system-level quantity for BOTH slots (separation,
   * r1/r2, masses, Roche lobes, L-points, mass-transfer rate... - see
   * this.sharedBundle below and mesa_data_interp.py, which bakes these
   * redundantly onto the one real star's own dict regardless of whether
   * its companion is a point mass), so only that slot's own star-SPECIFIC
   * data (its rendered radius, Teff colour, rotation) is actually
   * missing - synthesized instead by _makePointMassSphere/
   * _pointMassRadiusRsun (grey sphere, sized to its own current
   * Schwarzschild radius). */
  constructor(scene, bundleStar1, bundleStar2, luts, pointMassIndex = 0) {
    this.scene = scene;
    this.b1 = bundleStar1;
    this.b2 = bundleStar2;
    this.luts = luts;
    this.pointMassIndex = pointMassIndex;
    // Whichever of b1/b2 is non-null - see this class's own docstring
    // above for why this always holds every universal/system-wide field,
    // regardless of which slot it's sitting in.
    this.sharedBundle = bundleStar1 ?? bundleStar2;

    this.group = new THREE.Group();
    scene.add(this.group);

    this.star1 = this.pointMassIndex === 1 ? this._makePointMassMesh() : this._makeStar();
    this.star2 = this.pointMassIndex === 2 ? this._makePointMassMesh() : this._makeStar();
    this.group.add(this.star1.mesh, this.star2.mesh);

    const nShared = this.sharedBundle.manifest;
    this.rocheLobesEnabled = nShared.has_rochelobe;
    if (this.rocheLobesEnabled) {
      this.rlGeo1 = buildRocheLobeGeometry(nShared.nr_Th_RL, nShared.nr_Phi_RL);
      this.rlGeo2 = buildRocheLobeGeometry(nShared.nr_Th_RL, nShared.nr_Phi_RL);
      const rlMatWire = () => new THREE.MeshBasicMaterial({ color: 0x55d6ff, wireframe: true, transparent: true, opacity: 0.55 });
      // MeshBasicMaterial (unlit), not MeshStandardMaterial - this scene
      // has almost no direct light (just a dim ambient + a weak point
      // light at the origin, see sceneSetup.js/main.js), so a lit
      // material's surface colour came out nearly black - a real bug a
      // user reported ("Solid Droplets ... seems to remove the Roche
      // lobes completely", confirmed via a screenshot: the droplet was
      // there, just rendering as an almost-invisible dark smudge).
      // depthWrite:false avoids the self-occlusion a closed, transparent
      // DoubleSide surface otherwise gets from its own back faces.
      const rlMatSolid = () => new THREE.MeshBasicMaterial({ color: 0x8cdcff, transparent: true, opacity: 0.35, side: THREE.DoubleSide, depthWrite: false });
      this.rlMatWire1 = rlMatWire(); this.rlMatWire2 = rlMatWire();
      this.rlMatSolid1 = rlMatSolid(); this.rlMatSolid2 = rlMatSolid();
      this.rlMesh1 = new THREE.Mesh(this.rlGeo1, this.rlMatWire1);
      this.rlMesh2 = new THREE.Mesh(this.rlGeo2, this.rlMatWire2);
      // Roche lobe local +X = "toward companion" (see rocheLobe.js's own
      // docstring) - star1 sits on -X, its companion is at +X, so no
      // flip needed; star2 sits on +X, its companion is at -X, so its
      // whole lobe is mirrored 180 degrees about Z.
      this.rlMesh2.rotation.z = Math.PI;
      this.group.add(this.rlMesh1, this.rlMesh2);
      this.showDroplets = false;
    }

    // Roche potential-surface "landscape" (data_rochelobe_potential_grid)
    // - a displaced height-map grid, same (theta/phi-grid-style) baked-
    // array-driven pattern as the Roche lobes above, just open/flat
    // instead of closed/radial. Older exported bundles (predating this
    // feature in DataPrepTulips3D) simply won't have it, same guard
    // pattern as has_rochelobe above.
    this.potentialGridEnabled = !!nShared.has_potential_grid;
    if (this.potentialGridEnabled) {
      const nx = nShared.nr_x_potential, ny = nShared.nr_y_potential;
      this.potentialGeo = buildPotentialSurfaceGeometry(nx, ny);
      // Same visual-knob values as the Blender addon's own
      // add_geo_nodes_potential_surface call site (height_scale=3.0,
      // z_offset=1.0) - see potentialSurface.js's own docstring for why
      // no extra BLENDER_STAR_SCALE-equivalent factor is needed here.
      this.POTENTIAL_HEIGHT_SCALE = 3.0;
      this.POTENTIAL_Z_OFFSET = 1.0;
      // Mostly-transparent yellow fill + opaque blue wire, mirroring
      // create_material_wireframe's own two fixed material slots
      // (pot_mat / pot_wire_mat) - MeshBasicMaterial (unlit) throughout,
      // same reason as the Roche lobe materials above.
      this.potentialMatSolid = new THREE.MeshBasicMaterial({ color: 0xffe61a, transparent: true, opacity: 0.12, side: THREE.DoubleSide, depthWrite: false });
      this.potentialMatWire = new THREE.MeshBasicMaterial({ color: 0x4db3ff, wireframe: true, transparent: true, opacity: 0.55 });
      // Both meshes share one BufferGeometry (updating it once in
      // update() moves both at once) - Three.js has no "generate real
      // wire-tube geometry from edges" equivalent to Blender's Wireframe
      // modifier, so "wireframe-only" vs "solid+wireframe overlay" is
      // just two meshes toggled independently instead of one mesh's
      // use_replace flag - see _applyPotentialGridVisibility.
      this.potentialMeshSolid = new THREE.Mesh(this.potentialGeo, this.potentialMatSolid);
      this.potentialMeshWire = new THREE.Mesh(this.potentialGeo, this.potentialMatWire);
      this.potentialMeshSolid.visible = false;
      this.potentialMeshWire.visible = false;
      this.group.add(this.potentialMeshSolid, this.potentialMeshWire);
      // Matches the Blender addon's own defaults: showPotentialGrid
      // False, potentialSurfaceWireframe (wireframe-only) True.
      this.potentialGridVisible = false;
      this.potentialSurfaceWireframeOnly = true;
    }

    // Donor-accretor mass-transfer line (through L1, two straight
    // segments - see add_l1_piecewise_x) - rebuilt each frame since the
    // endpoints move.
    this.lineMaterial = new THREE.LineBasicMaterial({ color: 0xdddddd });
    this.lineGeo = new THREE.BufferGeometry();
    this.line = new THREE.Line(this.lineGeo, this.lineMaterial);
    this.group.add(this.line);

    // Origin (CM) marker - Ben: "the camera position seems to change
    // with time... or is this because of changes in the location of
    // the stars?" - the latter: the CM sits at this group's own local
    // (0,0,0) BY CONSTRUCTION (every position above is already CM-
    // relative), and the camera is only ever re-fit on load/mode-switch/
    // time-scale-switch, never on a plain time-scrub (see main.js's own
    // fitCameraToScene comment) - so for a system whose separation grows
    // as dramatically as this one's does (period widens 8.4->141.6
    // days), the stars visibly drift away from a camera framing that was
    // only ever sized for frame 0. This marker makes that fixed CM
    // visible so the distinction is obvious at a glance. On by default
    // (cheap, and directly clarifies that exact question) - unlike the
    // L-points below, which are more specialised and off by default.
    this.originMarker = new THREE.Mesh(
      new THREE.SphereGeometry(1, 12, 8),
      new THREE.MeshBasicMaterial({ color: 0xaaaaaa })
    );
    this.group.add(this.originMarker);
    this.showOrigin = true;

    // Orbit paths (Ben: "add a curve ... for each star in the binary
    // that is its current orbit in the CM frame ... should change with
    // time step depending on the data") - each star's own path around
    // the CM, one shared unit-circle geometry (see
    // buildOrbitRingGeometry's own docstring for why a circle, not a
    // true ellipse) scaled every frame (see update()) to that star's
    // own CURRENT distance from the CM (r1/r2) - unlike the fixed-size
    // origin/L-point markers above, this is deliberately NOT frozen to
    // frame 0's scale, since the whole point is to show how the orbit
    // ITSELF is currently sized, which can change a lot over a run with
    // mass transfer (this dataset's own separation grows ~6.5x). Off by
    // default, same as the other specialised/optional overlays
    // (Roche lobes, L-points, rotation arrows).
    this.orbitRingGeo = buildOrbitRingGeometry(ORBIT_PATH_SEGMENTS);
    this.orbitPath1 = new THREE.Line(
      this.orbitRingGeo,
      new THREE.LineBasicMaterial({ color: ORBIT_COLOR_M1, transparent: true, opacity: 0.45 })
    );
    this.orbitPath2 = new THREE.Line(
      this.orbitRingGeo,
      new THREE.LineBasicMaterial({ color: ORBIT_COLOR_M2, transparent: true, opacity: 0.45 })
    );
    this.orbitPath1.visible = this.orbitPath2.visible = false;
    this.group.add(this.orbitPath1, this.orbitPath2);
    this.showOrbitPaths = false;

    // L1/L2/L3 Lagrange-point markers (Ben: "show ... the L1/L2/L3
    // points (optional)") - data_t.L{1,2,3}_dist_from_CM are already
    // baked (same signed CM-relative-distance convention as r1/r2 and
    // the existing donor-accretor line's own L1_dist_from_CM use below),
    // so no new bundle data is needed - only L1 was actually being READ
    // before (for the donor-accretor line's middle point), L2/L3 simply
    // had no marker object to drive. Guarded the same way as the Roche
    // lobe/potential-grid features above, for older bundles that
    // predate L2/L3 (has_equipotential_rings implies these were baked
    // together - see DataPrepTulips3D.roche_lobe).
    this.lPointsEnabled = !!(
      this.sharedBundle.getDataT("L1_dist_from_CM") &&
      this.sharedBundle.getDataT("L2_dist_from_CM") &&
      this.sharedBundle.getDataT("L3_dist_from_CM")
    );
    if (this.lPointsEnabled) {
      const lMat = (color) => new THREE.MeshBasicMaterial({ color });
      this.l1Marker = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), lMat(0xffe14d));
      this.l2Marker = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), lMat(0xff8c42));
      this.l3Marker = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), lMat(0xff5ca8));
      this.l1Marker.visible = this.l2Marker.visible = this.l3Marker.visible = false;
      this.group.add(this.l1Marker, this.l2Marker, this.l3Marker);
      this.showLPoints = false;
    }

    // Fixed marker size, computed ONCE here from frame 0's own
    // separation rather than recomputed from the CURRENT frame's
    // separation in update() - a real bug reported: "the origin and L
    // points in the webapp grow in size" - this binary's own separation
    // grows ~6.5x over its run (mass transfer widens the orbit, period
    // 8.4->141.6 days), and sizing the markers off the live per-frame
    // separation meant they visibly swelled right along with it. Markers
    // are reference points, not physical objects with their own size -
    // they should stay a constant, readable size for the whole dataset,
    // just scaled once to roughly match THIS dataset's own overall
    // scale (so it isn't comically large for a tight orbit or invisibly
    // tiny for a wide one).
    const sepArr = this.sharedBundle.getDataT("binary_separation");
    const sep0 = sepArr?.[0] ?? 1;
    this._markerRsun = Math.max(sep0 * 0.02, 1e-6);

    this.userScale = 1.0;

    // Mass-transfer particle stream (Ben: "add particles to visualise
    // the mass transfer ... Make an option to switch the particle
    // visualisation of the mass transfer off") - see
    // massTransferParticles.js's own docstring for the path/sampling/
    // colouring design. Point size tied to the same fixed per-dataset
    // reference scale as the origin/L-point markers above
    // (this._markerRsun, a bit smaller than their own sphere radius)
    // rather than a hardcoded constant, for the same reason: stellar/
    // orbital scale spans ~1 to ~1000+ Rsun across this project's
    // datasets. vertexColors (per-particle Teff-derived colour, see
    // update()'s own this._mtDonorColor/_mtAccretorColor) + AdditiveBlending
    // (glowing-gas look) - note sceneSetup.js's own selective-bloom
    // darkenNonBloomed() only ever swaps Mesh materials, so a
    // THREE.Points object like this one is never darkened for the
    // bloom-only pass regardless of markBloomed - it already blooms "for
    // free", which happens to suit a hot-gas stream, so left as-is
    // rather than worked around.
    this.mtState = buildMassTransferParticles(MT_MAX_PARTICLES);
    this.mtMaterial = new THREE.PointsMaterial({
      vertexColors: true,
      size: applyRadialScale(this._markerRsun, "RSUN", false) * this.userScale * 0.6,
      sizeAttenuation: true,
      transparent: true,
      opacity: 0.85,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    this.mtPoints = new THREE.Points(this.mtState.geometry, this.mtMaterial);
    this.group.add(this.mtPoints);
    this.massTransferParticlesEnabled = true;
    // Scratch THREE.Color objects, reused every frame (see update()) -
    // avoids allocating one per frame for a value that's only ever read
    // immediately after being written.
    this._mtDonorColor = new THREE.Color();
    this._mtAccretorColor = new THREE.Color();
    // Scratch THREE.Vector3 objects, reused every frame (see update()'s
    // own star1Pos/star2Pos/originPos/l1Pos/l2Pos/l3Pos) - same reasoning
    // as the Color scratch objects above, just missed when those world-
    // position reads were added.
    this._star1Pos = new THREE.Vector3();
    this._star2Pos = new THREE.Vector3();
    this._originPos = new THREE.Vector3();
    this._l1Pos = new THREE.Vector3();
    this._l2Pos = new THREE.Vector3();
    this._l3Pos = new THREE.Vector3();

    this.useTeffColoring = true;

    // ROTATION ARROWS - one per star, pointing straight up (+Z - same
    // "spin axis perpendicular to the orbital plane" convention as the
    // Blender addon's own add_geo_nodes_rotation_arrow), length scaled
    // to that star's own current surface rotation rate (omega_surf).
    // Absent entirely - not just hidden - for a star with no rotation
    // data at all (same idiom as ProfileView's own this.omegaSurf guard;
    // see also the Blender addon's init.py comment: "if there is no
    // rotation data for the stars, do not show the arrow"). Both arrows
    // share ONE physical reference scale (the larger of the two stars'
    // own max surface omega, not each independently normalized to its
    // own history) so a slower-spinning star's arrow reads as visibly
    // shorter than its faster companion's, matching the addon's own
    // omega_reference_max design - not merely internally self-consistent
    // the way ProfileView's single-star arrow (normalized to its own
    // max) gets away with.
    this.omegaSurf1 = this.b1?.getDataT("omega_surf") ?? null;
    this.omegaSurf2 = this.b2?.getDataT("omega_surf") ?? null;
    const omegaMaxes = [this.omegaSurf1, this.omegaSurf2].filter(Boolean).map(arrayMax);
    this._omegaReferenceMax = omegaMaxes.length ? arrayMax(omegaMaxes) : 1;
    this.rotArrow1 = this.omegaSurf1 ? makeRotationArrow() : null;
    this.rotArrow2 = this.omegaSurf2 ? makeRotationArrow() : null;
    if (this.rotArrow1) this.group.add(this.rotArrow1);
    if (this.rotArrow2) this.group.add(this.rotArrow2);
    this.showRotationArrows = false;

    // RADIUS AXES - one per star, a fixed vertical ruler sized to that
    // star's own maximum physical radius across the WHOLE run (see
    // radiusAxis.js's own docstring; same feature as ProfileView's own
    // identical axis) - a real star's own max r_max_rsun, or a point-mass
    // companion's own max Schwarzschild radius (mirroring
    // pointMassRadiusRsun's formula, just over the whole mass history
    // rather than one frame, since the max radius is reached at the max
    // mass for that linear relationship). Built with the EXACT same
    // RSUN transform (applyRadialScale(v, "RSUN", false) * userScale)
    // the stars' own meshes use below - BinaryView's radial scale is
    // always locked to RSUN (see this class's own docstring), so unlike
    // ProfileView there's no per-mode rebuild needed, but using the same
    // named transform (rather than a separately-hardcoded `v * userScale`)
    // keeps the two visibly tied together rather than relying on them
    // just happening to currently compute the same thing.
    const maxRsun1 = this.star1.isPointMass
      ? Math.max(arrayMax(this.sharedBundle.getDataT("star_1_mass") ?? []) * SCHWARZSCHILD_RSUN_PER_MSUN, 1e-6)
      : Math.max(arrayMax(this.b1?.getArray("r_max_rsun") ?? []), 1e-6);
    const maxRsun2 = this.star2.isPointMass
      ? Math.max(arrayMax(this.sharedBundle.getDataT("star_2_mass") ?? []) * SCHWARZSCHILD_RSUN_PER_MSUN, 1e-6)
      : Math.max(arrayMax(this.b2?.getArray("r_max_rsun") ?? []), 1e-6);
    const axisToScene = (v) => applyRadialScale(v, "RSUN", false) * this.userScale;
    this.radiusAxis1 = makeRadiusAxis(maxRsun1, axisToScene, "R☉");
    this.radiusAxis2 = makeRadiusAxis(maxRsun2, axisToScene, "R☉");
    this.group.add(this.radiusAxis1, this.radiusAxis2);
    this.showRadiusAxes = false;

    // "Rotate Around CM" (Ben: "let the two stars rotate around the
    // CM... rotating the whole binary system around the origin") -
    // direct port of generate_nodes.add_orbital_rotation_driver's own
    // design: period_days is always present for a binary (it's what
    // DataPrepTulips3D itself derives omega_orb FROM - omega_orb =
    // 2*pi/(period_days*86400), a plain Keplerian circular-orbit rate,
    // not dependent on MESA's rotation_flag physics at all - see
    // mesa_data_interp.py's own comment), so this is computed directly
    // here rather than needing a new baked array in the .tulips3dweb
    // bundle. Deliberately NOT integrated over real elapsed time (an
    // earlier Blender version was, and was rejected: star_age spans the
    // whole main-sequence lifetime while the interesting mass-transfer
    // phase is only its last sliver, so the log_to_end-resampled time
    // grid jumps by tens of millions of years between early frames - on
    // the order of BILLIONS of real orbits at a typical ~8-day period,
    // accumulated into one Time Index step - numerically fine, visually
    // useless). Instead: an artist-controlled overall pace (rotations
    // per Time Index step, at the run's single fastest orbital point),
    // scaled down everywhere else by the true relative orbital speed at
    // that frame, trapezoidally accumulated step by step.
    const periodDays = this.sharedBundle.getDataT("period_days");
    if (periodDays && periodDays.length > 1) {
      const omegaOrb = Array.from(periodDays, (p) => (2 * Math.PI) / (p * 86400));
      const maxOmega = arrayMax(omegaOrb);
      this._omegaOrbNormalized = maxOmega > 0 ? omegaOrb.map((v) => v / maxOmega) : null;
    } else {
      this._omegaOrbNormalized = null;
    }
    this.rotateAroundCM = false;
    // Fixed, not user-adjustable (Ben: keep it "as is default now" and
    // drop the slider) - originally matched Blender's own rotationSpeed
    // default (0.1), halved per Ben's own follow-up ("a bit too fast").
    this.ROTATION_SPEED = 0.05;
    this._rebuildRotationCumArray();
  }

  /** Builds the cumulative-rotation-angle-per-frame lookup table once
   * (see tulips3d_orbital_rotation_lookup's own docstring for the exact
   * same trapezoidal-accumulation math) - ROTATION_SPEED is fixed, so
   * unlike that Python original (which has to recompute this live for
   * an adjustable rate) this never needs rebuilding after construction.
   * frame is always a whole Time Index step in this app (the time
   * slider has no fractional values), so this also never needs to
   * interpolate between cum[] entries - a direct index is exact. */
  _rebuildRotationCumArray() {
    if (!this._omegaOrbNormalized) { this._rotationCum = null; return; }
    const arr = this._omegaOrbNormalized;
    const cum = new Float64Array(arr.length);
    for (let i = 1; i < arr.length; i++) {
      cum[i] = cum[i - 1] + this.ROTATION_SPEED * 2 * Math.PI * 0.5 * (arr[i - 1] + arr[i]);
    }
    this._rotationCum = cum;
  }

  setRotateAroundCM(v) { this.rotateAroundCM = v; }

  _makeStar() {
    const geo = buildOuterSphereGeometry(1, Math.PI * 2, 48, 32); // full sphere, no wedge
    const mat = createStarMaterial(3.0);
    const mesh = new THREE.Mesh(geo, mat);
    markBloomed(mesh);
    return { mesh, mat };
  }

  /** A MESA point-mass companion's stand-in: a plain grey sphere, same
   * base geometry as a real star (so position/scale handling in update()
   * can stay unified) but a flat MeshBasicMaterial, not createStarMaterial's
   * Teff/noise shader - there's no profile or Teff data for it at all.
   * MeshBasicMaterial (unlit), not a lit material, for the same reason as
   * the Roche lobe/potential-grid materials above: this scene has almost
   * no direct light, so a lit grey sphere would render nearly black. Not
   * markBloomed - it isn't a light source. `isPointMass` lets update()
   * skip the Teff-coloring/shader-time-uniform logic that only applies to
   * a real star's own material. */
  _makePointMassMesh() {
    const geo = buildOuterSphereGeometry(1, Math.PI * 2, 48, 32);
    const mat = new THREE.MeshBasicMaterial({ color: 0x888888 });
    const mesh = new THREE.Mesh(geo, mat);
    return { mesh, mat, isPointMass: true };
  }

  /** The Schwarzschild radius (Rsun) of the point-mass companion at mesh
   * SLOT `slotNr` (1 or 2 - whichever this.pointMassIndex names), at the
   * given frame - see pointMassRadiusRsun's own docstring. */
  _pointMassRadiusRsun(slotNr, frame) {
    return pointMassRadiusRsun(this.sharedBundle, slotNr, frame);
  }

  // Rotation arrows now built via rotationArrow.js's shared
  // makeRotationArrow()/updateRotationArrowLength() - same rest geometry
  // (cone+cylinder along local +Z) as ProfileView's own arrow, kept as a
  // sibling of the two star meshes in this.group (not a child of a star
  // mesh, whose own scale.setScalar would otherwise distort the arrow)
  // so it can be positioned/scaled independently in update(). See that
  // module's own docstring for the scale/length convention.

  setShowRotationArrows(v) {
    this.showRotationArrows = v;
    if (this.rotArrow1) this.rotArrow1.visible = v;
    if (this.rotArrow2) this.rotArrow2.visible = v;
  }

  setShowRadiusAxes(v) {
    this.showRadiusAxes = v;
    this.radiusAxis1.visible = v;
    this.radiusAxis2.visible = v;
  }

  setRocheLobesVisible(v) {
    if (this.rocheLobesEnabled) { this.rlMesh1.visible = v; this.rlMesh2.visible = v; }
  }
  setRocheLobeDroplets(v) {
    if (!this.rocheLobesEnabled) return;
    this.showDroplets = v;
    this.rlMesh1.material = v ? this.rlMatSolid1 : this.rlMatWire1;
    this.rlMesh2.material = v ? this.rlMatSolid2 : this.rlMatWire2;
  }
  setDonorAccretorLineVisible(v) { this.line.visible = v; }
  setMassTransferParticlesVisible(v) { this.massTransferParticlesEnabled = v; this.mtPoints.visible = v; }

  setShowOrigin(v) { this.showOrigin = v; this.originMarker.visible = v; }
  setShowOrbitPaths(v) {
    this.showOrbitPaths = v;
    this.orbitPath1.visible = v;
    this.orbitPath2.visible = v;
  }
  setShowLPoints(v) {
    if (!this.lPointsEnabled) return;
    this.showLPoints = v;
    this.l1Marker.visible = v; this.l2Marker.visible = v; this.l3Marker.visible = v;
  }

  setShowPotentialGrid(v) {
    if (!this.potentialGridEnabled) return;
    this.potentialGridVisible = v;
    this._applyPotentialGridVisibility();
  }
  setPotentialSurfaceWireframe(v) {
    if (!this.potentialGridEnabled) return;
    this.potentialSurfaceWireframeOnly = v;
    this._applyPotentialGridVisibility();
  }
  _applyPotentialGridVisibility() {
    // true (wireframe-only): hide the solid fill, show just the wire mesh
    // - matches use_replace=True on Blender's single Wireframe-modifier
    // mesh. false (overlay): both visible together.
    this.potentialMeshSolid.visible = this.potentialGridVisible && !this.potentialSurfaceWireframeOnly;
    this.potentialMeshWire.visible = this.potentialGridVisible;
  }

  update(frame) {
    const dtShared = (k) => this.sharedBundle.getDataT(k);
    const sep = dtShared("binary_separation")?.[frame] ?? 1;

    const r1 = Math.abs(dtShared("r1")?.[frame] ?? sep * 0.5);
    const r2 = Math.abs(dtShared("r2")?.[frame] ?? sep * 0.5);
    const x1 = applyRadialScale(-r1, "RSUN", true) * this.userScale;
    const x2 = applyRadialScale(r2, "RSUN", true) * this.userScale;
    this.star1.mesh.position.set(x1, 0, 0);
    this.star2.mesh.position.set(x2, 0, 0);

    // Orbit paths: a circle of radius = this star's own current distance
    // from the CM, i.e. exactly the path x1/x2 above already sit on -
    // always kept in sync (not gated on this.showOrbitPaths) for the
    // same "cheap, just a scale write, stay current whether visible or
    // not" reasoning as the rest of this method.
    this.orbitPath1.scale.setScalar(Math.abs(x1));
    this.orbitPath2.scale.setScalar(Math.abs(x2));

    const rMax1 = this.star1.isPointMass ? this._pointMassRadiusRsun(1, frame) : (this.b1.getArray("r_max_rsun")?.[frame] ?? 1);
    const rMax2 = this.star2.isPointMass ? this._pointMassRadiusRsun(2, frame) : (this.b2.getArray("r_max_rsun")?.[frame] ?? 1);
    const starRadius1 = applyRadialScale(rMax1, "RSUN", false) * this.userScale;
    const starRadius2 = applyRadialScale(rMax2, "RSUN", false) * this.userScale;
    this.star1.mesh.scale.setScalar(starRadius1);
    this.star2.mesh.scale.setScalar(starRadius2);

    // Radius axes - anchored at each star's own current centre, offset
    // sideways by a multiple of its CURRENT on-screen radius (not the
    // axis's own fixed, maximum-radius length) just enough to clear the
    // star mesh at any frame. Offset along +X (not Y) - both stars sit
    // on the X axis (star1 at -X, star2 at +X), so a viewer looking
    // ORTHOGONAL to that star-star line (i.e. face-on, from off the X
    // axis - the natural way to actually see both stars side by side
    // rather than one eclipsing the other) sees world X as the left-
    // right screen axis - Ben: "put the two axis on the left of the
    // stars when you look orthogonal to the line connecting the two
    // stars". A single fixed WORLD direction (not a per-star mirrored
    // "outer side") on purpose, since "the left" is one shared screen
    // direction from that one viewpoint, not a property of each star
    // individually. +X (not -X) confirmed empirically by rendering from
    // exactly that orthogonal viewpoint (camera on the Y axis looking at
    // the origin, +Z up) and checking which side each axis actually
    // landed on - from there, +X renders as screen-LEFT (e.g. star2,
    // further +X than star1, renders on the left; a -X offset put each
    // axis on the wrong, outward side instead).
    this.radiusAxis1.position.set(x1 + starRadius1 * 1.3, 0, 0);
    this.radiusAxis2.position.set(x2 + starRadius2 * 1.3, 0, 0);

    const logTeff1 = this.star1.isPointMass ? undefined : this.b1.getDataT("logTeff")?.[frame];
    const logTeff2 = this.star2.isPointMass ? undefined : this.b2.getDataT("logTeff")?.[frame];
    if (this.useTeffColoring) {
      if (logTeff1 !== undefined) this.luts.teffToColor(logTeff1, this.star1.mat.uniforms.uColor.value);
      if (logTeff2 !== undefined) this.luts.teffToColor(logTeff2, this.star2.mat.uniforms.uColor.value);
    }
    // A point-mass slot's own material is a plain MeshBasicMaterial (see
    // _makePointMassMesh) - no uColor/uTime shader uniforms to drive.
    if (!this.star1.isPointMass) this.star1.mat.uniforms.uTime.value = frame * 0.1;
    if (!this.star2.isPointMass) this.star2.mat.uniforms.uTime.value = frame * 0.1;

    if (this.rotArrow1 || this.rotArrow2) {
      // Thickness (the arrow's local X/Y, see rotationArrow.js's own
      // rest geometry) is a FIXED reference size - this._markerRsun, the
      // same "stable, dataset-appropriate" constant the origin/L-point
      // markers below use, not either star's own current radius (Ben:
      // "make it bigger and not scale with the size of the star") - two
      // stars of very different sizes (or one star that grows/shrinks a
      // lot over the run) would otherwise get visibly mismatched arrow
      // thicknesses despite representing the same kind of quantity.
      // Length (local Z) is UNCHANGED - still tied to each star's own
      // current radius and rotation rate, so the arrow still visibly
      // pokes out from that star's own current surface.
      const thickness = applyRadialScale(this._markerRsun, "RSUN", false) * this.userScale * 2.5;
      if (this.rotArrow1) {
        const len = 0.4 + 1.6 * (this.omegaSurf1[frame] / (this._omegaReferenceMax || 1));
        this.rotArrow1.position.set(x1, 0, starRadius1);
        this.rotArrow1.scale.set(thickness, thickness, 1);
        updateRotationArrowLength(this.rotArrow1, starRadius1 * 0.8 * len);
      }
      if (this.rotArrow2) {
        const len = 0.4 + 1.6 * (this.omegaSurf2[frame] / (this._omegaReferenceMax || 1));
        this.rotArrow2.position.set(x2, 0, starRadius2);
        this.rotArrow2.scale.set(thickness, thickness, 1);
        updateRotationArrowLength(this.rotArrow2, starRadius2 * 0.8 * len);
      }
    }

    if (this.rocheLobesEnabled) {
      const nShared = this.sharedBundle.manifest;
      const shape1 = this.sharedBundle.getArray("data_rochelobe_shape_1");
      const shape2 = this.sharedBundle.getArray("data_rochelobe_shape_2");
      const nGrid = nShared.nr_Th_RL * nShared.nr_Phi_RL;
      const scale = applyRadialScale(1, "RSUN", false) * this.userScale;
      const frame1 = shape1.subarray(frame * nGrid, (frame + 1) * nGrid);
      const frame2 = shape2.subarray(frame * nGrid, (frame + 1) * nGrid);
      // subarray() never throws - past the real end of the underlying
      // array it just silently returns a shorter slice (e.g. a bundle
      // whose baked Roche-lobe data doesn't actually cover
      // t_resolution frames) - and updateRocheLobeGeometry blindly
      // indexes it assuming exactly nGrid elements, so a short slice
      // would otherwise read undefined -> NaN vertex positions with no
      // error anywhere (LUMO review finding: "silently wrong geometry",
      // can even make the whole mesh vanish via a NaN bounding sphere).
      // Guard explicitly instead: skip this frame's geometry update
      // (leaving whatever valid shape was there before) and warn once,
      // rather than corrupt the mesh silently every frame this recurs.
      if (frame1.length === nGrid && frame2.length === nGrid) {
        const scaledFrame1 = Float32Array.from(frame1, (v) => v * scale);
        const scaledFrame2 = Float32Array.from(frame2, (v) => v * scale);
        updateRocheLobeGeometry(this.rlGeo1, nShared.nr_Th_RL, nShared.nr_Phi_RL, scaledFrame1);
        updateRocheLobeGeometry(this.rlGeo2, nShared.nr_Th_RL, nShared.nr_Phi_RL, scaledFrame2);
        this.rlMesh1.position.set(x1, 0, 0);
        this.rlMesh2.position.set(x2, 0, 0);
      } else if (!this._warnedRocheLobeTruncated) {
        this._warnedRocheLobeTruncated = true;
        console.error(`[binaryView] Roche lobe shape data shorter than expected at frame ${frame} (got ${frame1.length}/${frame2.length}, expected ${nGrid} each) - bundle may be truncated/corrupt; skipping the Roche lobe geometry update whenever this recurs.`);
      }
    }

    if (this.potentialGridEnabled) {
      const nShared = this.sharedBundle.manifest;
      const nx = nShared.nr_x_potential, ny = nShared.nr_y_potential;
      const nGrid = nx * ny;
      const potArr = this.sharedBundle.getArray("data_rochelobe_potential_grid");
      const phiFrame = potArr.subarray(frame * nGrid, (frame + 1) * nGrid);
      // Same truncation guard as the Roche lobe block above - see its
      // own comment.
      if (phiFrame.length === nGrid) {
        // Recomputed every frame regardless of current visibility (same
        // choice as the Roche lobe geometry above) so toggling the
        // "Show potential grid" checkbox mid-playback shows the right
        // frame immediately, with no extra updateFrame() call needed from
        // that checkbox's own change handler.
        updatePotentialSurfaceGeometry(
          this.potentialGeo, nx, ny,
          nShared.potential_x_range, nShared.potential_y_range,
          phiFrame, sep, r1,
          this.POTENTIAL_HEIGHT_SCALE, this.POTENTIAL_Z_OFFSET, this.userScale
        );
      } else if (!this._warnedPotentialGridTruncated) {
        this._warnedPotentialGridTruncated = true;
        console.error(`[binaryView] potential grid data shorter than expected at frame ${frame} (got ${phiFrame.length}, expected ${nGrid}) - bundle may be truncated/corrupt; skipping the potential-grid geometry update whenever this recurs.`);
      }
    }

    // Donor-accretor line through L1 (two straight segments, see
    // add_l1_piecewise_x's own docstring for why this is exact, not an
    // approximation).
    const l1Dist = dtShared("L1_dist_from_CM")?.[frame];
    let l1X;
    if (l1Dist !== undefined) {
      l1X = applyRadialScale(l1Dist, "RSUN", true) * this.userScale;
      this.lineGeo.setFromPoints([
        new THREE.Vector3(x1, 0, 0),
        new THREE.Vector3(l1X, 0, 0),
        new THREE.Vector3(x2, 0, 0),
      ]);

      // Mass-transfer particle count tracks the CURRENT frame's own
      // mass-transfer rate (Ben: "Link the amount of particles to the
      // mass transfer rate in the MESA data") - recomputed every frame
      // regardless of massTransferParticlesEnabled, same "always update,
      // just toggle the mesh's own .visible" policy as the Roche lobes/
      // potential grid above, so the checkbox shows the right frame
      // immediately when re-enabled mid-playback.
      const visibleCount = mdotToParticleCount(dtShared("log_abs_mdot")?.[frame]);
      // Independent of useTeffColoring (that toggle is for the STAR
      // surfaces specifically) - the particle stream's own colouring
      // was asked for separately (Ben: "color the particles as the
      // donor star effective temperature ... give them the effective
      // temperature color of the accretor").
      if (logTeff1 !== undefined) this.luts.teffToColor(logTeff1, this._mtDonorColor);
      if (logTeff2 !== undefined) this.luts.teffToColor(logTeff2, this._mtAccretorColor);
      updateMassTransferParticles(
        this.mtState, frame, x1, x2, l1X, starRadius1, starRadius2, visibleCount,
        this._mtDonorColor, this._mtAccretorColor
      );
    }

    // Origin (CM) + L1/L2/L3 marker sizing/positioning - this._markerRsun
    // is fixed (computed once at construction from frame 0's own
    // separation, see its own comment there), not recomputed from the
    // CURRENT frame's separation - markers are reference points, not
    // physical objects that should grow as the system itself does.
    const markerScale = applyRadialScale(this._markerRsun, "RSUN", false) * this.userScale;
    this.originMarker.scale.setScalar(markerScale);
    if (this.lPointsEnabled) {
      const l2Dist = dtShared("L2_dist_from_CM")?.[frame];
      const l3Dist = dtShared("L3_dist_from_CM")?.[frame];
      if (l1X !== undefined) { this.l1Marker.position.set(l1X, 0, 0); this.l1Marker.scale.setScalar(markerScale); }
      if (l2Dist !== undefined) {
        this.l2Marker.position.set(applyRadialScale(l2Dist, "RSUN", true) * this.userScale, 0, 0);
        this.l2Marker.scale.setScalar(markerScale);
      }
      if (l3Dist !== undefined) {
        this.l3Marker.position.set(applyRadialScale(l3Dist, "RSUN", true) * this.userScale, 0, 0);
        this.l3Marker.scale.setScalar(markerScale);
      }
    }

    // Rotating this.group itself (rather than each child individually)
    // is what makes "the whole system rotate together" free - every
    // star, Roche lobe and the donor-accretor line are already
    // positioned in LOCAL space relative to this group, so they're all
    // carried around rigidly by this one parent rotation, exactly as
    // add_orbital_rotation_driver's own docstring describes for the
    // Blender empty it drives.
    this.group.rotation.z = this.rotateAroundCM && this._rotationCum ? this._rotationCum[frame] : 0;
    // Three.js doesn't recompute matrixWorld until the next render -
    // the M1/M2 world positions below are read synchronously in this
    // same tick (for the HTML label overlay), before any render would
    // otherwise pick up this rotation (the same stale-matrix gotcha
    // documented in main.js's fitCameraToScene).
    this.group.updateMatrixWorld(true);
    // Reused scratch Vector3s (see constructor), not `new THREE.Vector3()`
    // per call - this runs every frame, and the result is only ever read
    // synchronously in this same tick (by updateFrame()'s label-overlay
    // code below), never retained across frames.
    const star1Pos = this.star1.mesh.getWorldPosition(this._star1Pos);
    const star2Pos = this.star2.mesh.getWorldPosition(this._star2Pos);
    const originPos = this.originMarker.getWorldPosition(this._originPos);
    const l1Pos = this.lPointsEnabled ? this.l1Marker.getWorldPosition(this._l1Pos) : undefined;
    const l2Pos = this.lPointsEnabled ? this.l2Marker.getWorldPosition(this._l2Pos) : undefined;
    const l3Pos = this.lPointsEnabled ? this.l3Marker.getWorldPosition(this._l3Pos) : undefined;

    return {
      // worldRadius is the star's radius in the SAME scene/world units as
      // pos (post radial-scale-transform, post userScale) - radiusRsun is
      // always the raw physical Rsun value instead, so it's NOT directly
      // comparable to pos for any distance/framing math (e.g. Auto
      // Camera's own per-frame extent calculation in main.js).
      star1: { pos: star1Pos, radiusRsun: rMax1, worldRadius: starRadius1, logTeff: logTeff1, mass: dtShared("star_1_mass")?.[frame], isPointMass: this.star1.isPointMass ?? false },
      star2: { pos: star2Pos, radiusRsun: rMax2, worldRadius: starRadius2, logTeff: logTeff2, mass: dtShared("star_2_mass")?.[frame], isPointMass: this.star2.isPointMass ?? false },
      originPos, l1Pos, l2Pos, l3Pos,
      periodDays: dtShared("period_days")?.[frame],
      separationRsun: sep,
      logAbsMdot: dtShared("log_abs_mdot")?.[frame],
      age: dtShared("age")?.[frame],
    };
  }

  // Both the whole-system BinaryView and a binary dataset's own
  // BinaryProfileView (two wedges) coexist in the same scene once a
  // binary is loaded - whichever one the "View" sidebar buttons aren't
  // currently showing needs to be hidden, or its stars/Roche lobes/
  // donor-accretor line would render superimposed on top of the other
  // view's own geometry (a real bug: ghostly overlapping shapes and a
  // stray line showing up in Profile mode for a binary).
  setVisible(v) { this.group.visible = v; }

  dispose() {
    disposeObject3D(this.group);
    this.scene.remove(this.group);
  }
}
