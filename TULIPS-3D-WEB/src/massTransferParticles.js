import * as THREE from "three";

/** Mass-transfer particle stream for BinaryView (Ben: "add particles to
 * visualise the mass transfer. Link the amount of particles to the mass
 * transfer rate in the MESA data. Let the particles flow from the whole
 * side of the donor facing the accretor, through the L1 point, and onto
 * the accretor.") - a fixed pool of THREE.Points, each one following the
 * exact same two-straight-segments-through-L1 path as the existing
 * donor-accretor line, but starting from its OWN randomly-sampled point
 * on the donor's hemisphere facing the accretor (not just the single
 * on-axis point the line itself uses), converging to a point exactly at
 * L1 partway through, then re-spreading onto a smaller "hotspot" patch of
 * the accretor's own facing hemisphere - a reasonable simplified stand-in
 * for how a real stream impacts a confined region rather than uniformly
 * (same spirit as the Blender addon's own mass-transfer-particle work,
 * see that project's own docstrings, though this is a fresh,
 * independently-designed implementation rather than a port - Three.js has
 * no geometry-nodes equivalent to port from directly).
 *
 * Only `visibleCount` of `maxParticles` are actually drawn each frame
 * (via geometry.setDrawRange) - see binaryView.js's own
 * mdotToParticleCount() for how that count is derived from
 * data_t.log_abs_mdot. The UNUSED tail of the pool still gets its
 * position written every frame (cheap at this particle count) rather
 * than skipped, simplest way to guarantee the draw range always shows a
 * representative, not stale, subset. */

const MT_SPEED = 1 / 40; // artist pace (fraction of one full donor->accretor traverse per Time Index step) - NOT tied to the real mass-transfer timescale, which swings over many orders of magnitude across a run and would look either frozen or instantaneous if used directly - same reasoning as BinaryView's own ROTATION_SPEED.
const ACCRETOR_SPREAD_FRACTION = 0.35; // the stream narrows to a single exact point at L1, then re-spreads onto only a modest fraction of the accretor's own facing hemisphere (a "hotspot"), not its whole face.

// Shared with BinaryProfileView (the side-by-side Profile-mode particle
// stream between the two wedges, Ben: "add the option to the profile
// view that it can also show the mass-transfer particles") - exported
// from here, not redefined there, so the two views can never drift out
// of sync on what "enough mass transfer to show particles" means.
export const MT_MAX_PARTICLES = 600; // Ben: "make the particle flow a bit more dense" (was 300)
// Fixed physical thresholds (log10 Msun/yr), not derived from this
// dataset's own range - genuine Roche-lobe-overflow mass transfer in a
// close binary typically spans roughly this range; ambient stellar-wind
// mass loss (well below MIN) isn't the kind of "mass transfer" this
// feature is meant to visualise, so it correctly shows zero particles
// for that. Same role MASS_TRANSFER_MDOT_THRESHOLD plays in the Blender
// addon, just as a continuous ramp instead of a single hard cutoff -
// Ben: "Link the amount of particles to the mass transfer rate".
const MT_LOG_MDOT_MIN = -9.5;
const MT_LOG_MDOT_MAX = -5.0;

export function mdotToParticleCount(logMdot) {
  if (logMdot === undefined || !Number.isFinite(logMdot)) return 0;
  const frac = (logMdot - MT_LOG_MDOT_MIN) / (MT_LOG_MDOT_MAX - MT_LOG_MDOT_MIN);
  return Math.round(Math.max(0, Math.min(1, frac)) * MT_MAX_PARTICLES);
}

// Ben: "color the particles as the donor star effective temperature.
// But also let them become somewhat bluer in the L1 point and then
// while they move to the accretor start give them the effective
// temperature color of the accretor" - a fixed stylistic waypoint
// colour at the L1 midpoint (not itself derived from any physical
// quantity), lerped FROM the donor's own current Teff colour on the way
// in and TO the accretor's current Teff colour on the way out.
const L1_TINT = new THREE.Color(0x7ab8ff);
const _scratchColor = new THREE.Color();

/** Uniform-area sampling of a point on the unit-sphere hemisphere whose
 * pole is +X (sign=1) or -X (sign=-1) - the standard cylindrical-
 * projection construction (Archimedes' hat-box theorem: x uniform in
 * [0,1] times phi uniform in [0,2*pi) is already area-uniform on a
 * sphere, no rejection sampling needed). */
function sampleHemisphereDir(sign) {
  const u1 = Math.random(), u2 = Math.random();
  const r = Math.sqrt(Math.max(0, 1 - u1 * u1));
  const phi = 2 * Math.PI * u2;
  return new THREE.Vector3(sign * u1, r * Math.cos(phi), r * Math.sin(phi));
}

/** Builds the fixed particle pool once - positions are recomputed every
 * frame in updateMassTransferParticles, but each particle's own random
 * hemisphere direction and phase stagger (so they don't all move in
 * lockstep - the Blender addon's own particle work hit exactly this
 * "looks like one frozen clump" bug before staggering by index) are
 * fixed for the object's whole lifetime. */
export function buildMassTransferParticles(maxParticles) {
  const positions = new Float32Array(maxParticles * 3);
  const colors = new Float32Array(maxParticles * 3);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  geometry.setDrawRange(0, 0);

  const phases = new Float32Array(maxParticles);
  const dStarts = new Array(maxParticles);
  const dEnds = new Array(maxParticles);
  for (let i = 0; i < maxParticles; i++) {
    phases[i] = Math.random();
    dStarts[i] = sampleHemisphereDir(1);  // donor's own +X hemisphere, facing the accretor
    dEnds[i] = sampleHemisphereDir(-1);   // accretor's own -X hemisphere, facing the donor
  }
  return { geometry, phases, dStarts, dEnds, maxParticles };
}

/** Repositions and recolours the first `visibleCount` particles along
 * the donor-surface -> L1 -> accretor-surface path for the current
 * frame; `x1`/`x2`/`l1X` and `starRadius1`/`starRadius2` must already be
 * in the same (already radial-scaled, already userScale-multiplied)
 * world units BinaryView's own star meshes/donor-accretor line use.
 * `donorColor`/`accretorColor` are plain THREE.Color (BinaryView passes
 * its own luts.teffToColor() result for each star's CURRENT frame, same
 * colour the stars' own Teff-coloring mode uses, but computed
 * independently of that mode's own on/off state - the particle stream's
 * colouring was asked for as its own thing, not conditioned on that
 * toggle). */
export function updateMassTransferParticles(state, frame, x1, x2, l1X, starRadius1, starRadius2, visibleCount, donorColor, accretorColor) {
  const { geometry, phases, dStarts, dEnds, maxParticles } = state;
  const pos = geometry.attributes.position;
  const col = geometry.attributes.color;
  const n = Math.min(visibleCount, maxParticles);
  for (let i = 0; i < n; i++) {
    const t = (frame * MT_SPEED + phases[i]) % 1;
    let px, py, pz;
    if (t < 0.5) {
      // Donor surface -> L1: the hemisphere offset shrinks linearly to
      // exactly zero at L1, so every particle converges onto that single
      // point, same as the real Roche-lobe saddle-point physics the
      // existing donor-accretor line already relies on.
      const f = t / 0.5;
      const d = dStarts[i];
      const sx = x1 + d.x * starRadius1, sy = d.y * starRadius1, sz = d.z * starRadius1;
      px = sx + (l1X - sx) * f;
      py = sy * (1 - f);
      pz = sz * (1 - f);
      _scratchColor.copy(donorColor).lerp(L1_TINT, f);
    } else {
      // L1 -> accretor hotspot: re-spreading from zero back out to the
      // (deliberately smaller) accretor-side offset.
      const f = (t - 0.5) / 0.5;
      const d = dEnds[i];
      const ex = x2 + d.x * starRadius2 * ACCRETOR_SPREAD_FRACTION;
      const ey = d.y * starRadius2 * ACCRETOR_SPREAD_FRACTION;
      const ez = d.z * starRadius2 * ACCRETOR_SPREAD_FRACTION;
      px = l1X + (ex - l1X) * f;
      py = ey * f;
      pz = ez * f;
      _scratchColor.copy(L1_TINT).lerp(accretorColor, f);
    }
    pos.setXYZ(i, px, py, pz);
    col.setXYZ(i, _scratchColor.r, _scratchColor.g, _scratchColor.b);
  }
  geometry.setDrawRange(0, n);
  pos.needsUpdate = true;
  col.needsUpdate = true;
}
