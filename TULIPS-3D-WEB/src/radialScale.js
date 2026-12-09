/** Mirrors generate_nodes.py's add_radial_scale_switch math exactly
 * (Mass/Rsun/LogR modes) - see that function's own docstring in the
 * Blender addon for the full derivation. LOGR: log10(max(|x|,eps)) +
 * offset, re-signed if signedPosition (for a CM-relative position that
 * can be negative) or left unsigned (for a size/extent that's always
 * positive by construction). */
const EPS = 1e-6;
const LOG_RADIUS_OFFSET = 3.0;

export function applyRadialScale(rawRsun, mode, signedPosition = false) {
  if (mode === "MASS" || mode === "RSUN") return rawRsun;
  // LOGR
  const signVal = signedPosition ? Math.sign(rawRsun) || 1 : 1;
  const magnitude = signedPosition ? Math.abs(rawRsun) : rawRsun;
  const logged = Math.log10(Math.max(magnitude, EPS)) + LOG_RADIUS_OFFSET;
  return signedPosition ? logged * signVal : logged;
}

/** The star pie's own PER-VERTEX radial profile (the thing that builds
 * the actual wedge shape) needs an offset log10 transform (same
 * log10(x)+3 idea as applyRadialScale above) that stays monotonic AND
 * keeps the star's true physical centre plotted at the mesh's own
 * centre (r=0) - neither of which the Blender addon's own two log10
 * chains (the general add_radial_scale_switch's epsilon-floor-then-log,
 * or add_geo_nodes_profile's own un-floored chain, which relies on
 * Blender's native "safe log" treating non-positive input as 0) get
 * right for this specific use, because both were designed for
 * system-wide quantities that are never actually 0 (an orbital
 * separation, a star's overall radius) - not a per-vertex radial
 * profile that legitimately starts at the star's exact centre, where
 * the true physical radius IS 0 (confirmed empirically: the first grid
 * point of data_radial_remap_rsun is always exactly 0 for every frame).
 * An epsilon floor there gives log10(1e-6)+3 = -3, a large NEGATIVE
 * displayed radius that flips that entire innermost vertex ring through
 * the origin (a real bug a user reported: "the radial scale at log10
 * does not show the wedge properly" - a ghostly mirrored half-disc
 * poking out the back of the star). Blender's own native-safe-log
 * convention instead gives 0+3 = +3 - no fold, but still wrong: it's
 * HIGHER than the very next grid point (e.g. raw=0.01 Rsun gives
 * log10(0.01)+3=1, well below 3), producing a visible bump-then-dip
 * right where the wedge should taper smoothly to a point (same bug
 * report, same screenshot). So: treat the true centre (raw<=0) as an
 * explicit special case (displayed radius exactly 0, bypassing the log
 * entirely - every radial mode should plot the centre at the centre),
 * and separately floor every other point's log value at 0 too (a
 * physical radial profile's raw radius is monotonically non-decreasing
 * outward, and log10 preserves that ordering for any genuinely positive
 * input, but a very small positive raw - e.g. 1e-4 Rsun on some other
 * dataset - could otherwise still log out as a transient negative dip
 * right next to the now-0 centre). Together these guarantee a properly
 * tapered, strictly non-decreasing wedge radius with neither a fold nor
 * a bump, for any dataset's actual numbers. */
export function applyProfileRadialScale(rawRsun, mode) {
  if (mode === "MASS" || mode === "RSUN") return rawRsun;
  if (rawRsun <= 0) return 0;
  return Math.max(0, Math.log10(rawRsun) + LOG_RADIUS_OFFSET);
}
