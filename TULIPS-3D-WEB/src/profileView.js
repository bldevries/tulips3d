import * as THREE from "three";
import {
  buildOuterSphereGeometry,
  buildPieFaceGeometry,
  updatePieFaceGeometry,
  makeProfileSampler,
  makeChemSampler,
  profileValueRange,
} from "./starGeometry.js";
import { createStarMaterial } from "./starMaterial.js";
import { createEnergyMixingMaterial } from "./energyMixingMaterial.js";
import { applyProfileRadialScale } from "./radialScale.js";
import { markBloomed, disposeObject3D } from "./sceneSetup.js";
import { arrayMax } from "./utils.js";
import { makeRotationArrow, updateRotationArrowLength } from "./rotationArrow.js";
import { makeRadiusAxis } from "./radiusAxis.js";
import { bilinearSample2D } from "./bundleLoader.js";

const R_SEGMENTS = 48;
const THETA_SEGMENTS = 48;
const WEDGE_ANGLE = Math.PI / 6; // 30 degrees, matching the addon's own default phi_step

/** The single-star "profile" view: a partial sphere (Teff-coloured
 * outer shell) with two flat half-disc cross-section "pages" exposed
 * in the wedge gap, coloured by whichever MESA profile quantity (or
 * chemical composition) is currently selected - the direct ThreeJS
 * equivalent of tulips3dGeometrySimple.make_star_pie. */
export class ProfileView {
  /** `axisSideSign`: which side (local +Y or -Y) the radius axis sits on
   * (see this.radiusAxis below) - only ever -1 for a plain single-star
   * load; BinaryProfileView passes +1 for its second wedge, so each of
   * its two side-by-side wedges' axis points AWAY from the other instead
   * of both pointing the same fixed world direction and colliding once
   * shifted next to each other (same "x_sign flip needed for star 2"
   * idiom as the Roche lobe geometry elsewhere in this project). */
  constructor(scene, bundle, luts, axisSideSign = -1) {
    this.scene = scene;
    this.bundle = bundle;
    this.luts = luts;
    this.axisSideSign = axisSideSign;

    this.group = new THREE.Group();
    scene.add(this.group);

    const outerGeo = buildOuterSphereGeometry(1, WEDGE_ANGLE, 48, 32);
    this.starMaterial = createStarMaterial(3.0);
    this.outerMesh = new THREE.Mesh(outerGeo, this.starMaterial);
    markBloomed(this.outerMesh); // the Teff-emissive crust glows; the pie faces below deliberately don't
    this.group.add(this.outerMesh);

    // MeshBasicMaterial (unlit) rather than a lit material - this is a
    // data-colour visualization (whichever MESA profile/chemical
    // composition is selected), not a physically-shaded surface, so it
    // should show the exact vertex colour regardless of scene lighting
    // (matching the Blender addon's own emission-only pie shader). Not
    // marked bloomed: these vertex colours can be just as bright as the
    // star's own emissive colour, but they're data, not light - bloom
    // on them would read as spurious extra emission (a real bug a user
    // caught: "do not do the bloom effect on the inside half circles
    // with the profile data on it").
    const pieMaterial = new THREE.MeshBasicMaterial({
      vertexColors: true,
      side: THREE.DoubleSide,
    });
    // "Energy & Mixing" mode's own material (see energyMixingMaterial.js)
    // - stateless (no per-mesh uniforms), so both pie faces can safely
    // share the one instance rather than needing a clone each like
    // pieMaterial above.
    this.energyMixingMaterial = createEnergyMixingMaterial();
    this.pieMaterial1 = pieMaterial;
    this.pieMaterial2 = pieMaterial.clone();
    this.pieGeo1 = buildPieFaceGeometry(R_SEGMENTS, THETA_SEGMENTS);
    this.pieGeo2 = buildPieFaceGeometry(R_SEGMENTS, THETA_SEGMENTS);
    this.pieMesh1 = new THREE.Mesh(this.pieGeo1, this.pieMaterial1);
    this.pieMesh2 = new THREE.Mesh(this.pieGeo2, this.pieMaterial2);
    this.pieMesh2.rotation.z = WEDGE_ANGLE;
    this.group.add(this.pieMesh1, this.pieMesh2);

    // Rotation-rate arrow (omega_surf) - a simple cone+cylinder along
    // the pole, length driven by the star's own surface angular
    // velocity (see generate_nodes.add_geo_nodes_rotation_arrow).
    //
    // See rotationArrow.js's own docstring for the arrow's scale/length
    // convention - shared with BinaryView's own identical arrows.
    this.rotationArrow = makeRotationArrow();
    this.group.add(this.rotationArrow);

    const m = bundle.manifest;
    this.profTR = bundle.getArray("data_prof_t_r");
    // m.has_chem_abun was a dead guard - DataPrepTulips3D's web_export.py
    // never actually sets that field, so this was always truthy. The
    // real, always-present signal is n_theta_chem itself: 0 (not just
    // absent) for a run with no real per-species composition data at all
    // (e.g. a MESA run with no profile files, only history-file zone
    // data - see mesa_data_interp.py's loadMesaProfileFromHistoryZones,
    // which bakes a genuinely zero-width chem_abun_id array for exactly
    // this reason) - bundle.getArray still returns a valid-but-empty
    // Float32Array for that case, which is truthy, so this.chemAbun was
    // silently "present" with nothing to actually sample (Ben: "the
    // chemical composition is given as an option, but no data is shown
    // on the pie").
    this.chemAbun = (m.n_theta_chem ?? 0) > 0 ? bundle.getArray("data_chem_abun") : null;
    this.rMaxRsun = bundle.getArray("r_max_rsun");
    this.radialRemap = m.has_radial_remap ? bundle.getArray("data_radial_remap_rsun") : null;
    this.massProfileIndex = m.prof_labels.indexOf("mass");
    this.omegaSurf = bundle.getDataT("omega_surf");

    // Default to the "en" profile (enclosed-mass-ish MESA column, the
    // last of the default profiles list) rather than prof_labels[0]
    // ("mass") - Ben's own preferred default; falls back to prof_labels[0]
    // for any dataset that doesn't happen to include an "en" column.
    this.colorMode = m.prof_labels.includes("en") ? "en" : m.prof_labels[0];
    // Default radial scale is "Enclosed Mass" (Ben's own preferred
    // default), not "RSUN" - see radialScale.js's own MASS/RSUN/LOGR
    // modes.
    this.radialMode = "MASS";
    this.userScale = 1.0;
    this.showArrow = false;

    // Radius axis (see radiusAxis.js's own docstring) - a fixed vertical
    // ruler beside the wedge, sized to this star's own maximum extent
    // across the WHOLE run under the CURRENT radial mode, not the
    // current frame's - rebuilt (not just repositioned) by
    // _rebuildRadiusAxis() below whenever radialMode changes, since its
    // own quantity/units/tick layout depend on that mode.
    this.showRadiusAxis = false;
    this.radiusAxis = null;
    this._rebuildRadiusAxis();

    // labelIdx -> {min, max}, see getColorRange() below - a full-dataset
    // scan is wasted work to repeat every animation frame, so each
    // label's real range is computed once and kept here for this view's
    // lifetime (a fresh ProfileView is always created for a newly
    // loaded bundle, so there's no staleness risk from caching).
    this._profileRangeCache = new Map();
    // Set externally by BinaryProfileView to a range COMBINING both
    // stars' own data, so the one shared legend/colour scale in binary
    // Profile mode actually describes both wedges - see
    // BinaryProfileView._syncColorRange. null (the default) means "use
    // this view's own data range", the right behaviour for a plain
    // single-star load.
    this._colorRangeOverride = null;
  }

  get profLabels() { return this.bundle.manifest.prof_labels; }

  setColorMode(mode) { this.colorMode = mode; }
  setRadialMode(mode) { this.radialMode = mode; this._rebuildRadiusAxis(); }

  /** (Re)builds this.radiusAxis for the CURRENT radialMode - Ben: "make
   * the radial axis the same scale as the selected radial scale" - so
   * unlike everything else built once in the constructor, this needs to
   * re-run on every setRadialMode() call too, not just at load: Mass
   * mode plots enclosed mass (Msun), not radius at all, so its own
   * maximum extent and the transform mapping it to scene units are both
   * entirely different from Rsun/LogR mode's. Using the star's own exact
   * transform (applyProfileRadialScale) - rather than a separate always-
   * Rsun path - is also what fixes a real bug a user reported in the
   * earlier always-Rsun version: Mass mode's on-screen size is a
   * completely different NUMBER than the true physical Rsun size (e.g.
   * ~11 for an 11 Msun star's enclosed mass vs ~1000 Rsun for its real
   * giant-phase radius), so building the axis in Rsun regardless of mode
   * put it on a different number line than the Mass-scaled star right
   * next to it - sending it rendering far away instead of beside the
   * star. */
  _rebuildRadiusAxis() {
    if (this.radiusAxis) { this.group.remove(this.radiusAxis); disposeObject3D(this.radiusAxis); }
    const m = this.bundle.manifest;
    let maxRaw, caption;
    if (this.radialMode === "MASS" && this.massProfileIndex >= 0) {
      // Max, across every frame, of the mass profile's own OUTER
      // (rFrac=1) raw value - same source/indexing as
      // starGeometry.outerRadiusSeriesForBundle's own MASS branch, just
      // reduced to one number instead of a per-frame series.
      const tRes = m.t_resolution, rRes = m.r_resolution;
      maxRaw = 0;
      for (let f = 0; f < tRes; f++) {
        const v = this.profTR[(this.massProfileIndex * tRes + f) * rRes + (rRes - 1)];
        if (v > maxRaw) maxRaw = v;
      }
      caption = "M☉";
    } else {
      maxRaw = arrayMax(this.rMaxRsun);
      caption = "R☉";
    }
    this.radiusAxis = makeRadiusAxis(maxRaw, (v) => applyProfileRadialScale(v, this.radialMode) * this.userScale, caption);
    this.radiusAxis.visible = this.showRadiusAxis;
    this.group.add(this.radiusAxis);
  }
  setColorRangeOverride(range) { this._colorRangeOverride = range; }

  /** The actual {min, max} to colour `colorMode` against - this view's
   * own data (cached per label, see constructor), or the shared override
   * BinaryProfileView installs for its two wedges. Returns null for
   * "mixing_type"/"__chem__" (discrete palettes, no gradient range
   * applies) or an unknown colorMode. "__energy_mixing__" shares "en"'s
   * own range/cache entry - it colours by the exact same energy quantity,
   * just with mixing-type marking drawn on top (see update() below). */
  getColorRange(colorMode) {
    if (colorMode === "mixing_type" || colorMode === "__chem__") return null;
    if (this._colorRangeOverride) return this._colorRangeOverride;
    const effectiveLabel = colorMode === "__energy_mixing__" ? "en" : colorMode;
    const labelIdx = this.profLabels.indexOf(effectiveLabel);
    if (labelIdx < 0) return null;
    if (!this._profileRangeCache.has(labelIdx)) {
      const m = this.bundle.manifest;
      this._profileRangeCache.set(labelIdx, profileValueRange(this.profTR, labelIdx, m.t_resolution, m.r_resolution));
    }
    return this._profileRangeCache.get(labelIdx);
  }
  setShowArrow(v) { this.rotationArrow.visible = v; this.showArrow = v; }
  setShowRadiusAxis(v) { this.radiusAxis.visible = v; this.showRadiusAxis = v; }

  /** Raw (pre radial-scale-transform) radius at a given fractional
   * radius, in whatever unit the current colour-independent radial
   * mode naturally uses (Rsun for RSUN/LOGR, Msun for MASS) - see this
   * module's own file-level comment for why the overall star size and
   * the per-vertex radial profile share exactly this one function. */
  _rawRadiusAtFrac(frame, rFrac) {
    if (this.radialMode === "MASS" && this.massProfileIndex >= 0) {
      const rRes = this.bundle.manifest.r_resolution;
      const sampler = makeProfileSampler(this.profTR, this.massProfileIndex, this.bundle.manifest.t_resolution, rRes, frame);
      return sampler(rFrac);
    }
    return this._physicalRadiusRsunAtFrac(frame, rFrac);
  }

  /** The true physical radius in Rsun at a given fractional radius,
   * independent of the current radial-scale mode - used both by
   * _rawRadiusAtFrac above (for RSUN/LOGR) and by the info panel (which
   * always reports the real Rsun size, even while browsing in MASS or
   * LOGR mode - a user otherwise has no way to see the actual physical
   * radius once they've switched away from RSUN). */
  _physicalRadiusRsunAtFrac(frame, rFrac) {
    const rRes = this.bundle.manifest.r_resolution;
    if (this.radialRemap) {
      // data_radial_remap_rsun is normalized to [0,1] PER FRAME in the
      // source pickle itself (confirmed directly: max() == 1.0 for
      // every frame) - the same "value / max_value" convention
      // DataPrepTulips3D uses for every other baked texture - so it
      // must be multiplied by that frame's own r_max_rsun to recover
      // the true physical radius.
      const frac = bilinearSample2D(this.radialRemap, this.bundle.manifest.t_resolution, rRes, frame / (this.bundle.manifest.t_resolution - 1), rFrac);
      return frac * this.rMaxRsun[frame];
    }
    // Fallback: uniform spacing to the known outer radius (documented
    // approximation for older DataPrepTulips3D exports predating
    // data_radial_remap_rsun - see export_for_web.py's own comment).
    return rFrac * this.rMaxRsun[frame];
  }

  update(frame) {
    const m = this.bundle.manifest;
    const rRes = m.r_resolution;
    const nTheta = m.n_theta_chem;

    const radiusAtFrac = (rFrac) =>
      applyProfileRadialScale(this._rawRadiusAtFrac(frame, rFrac), this.radialMode) * this.userScale;

    let colorAtFrac;
    let patternAtFrac;
    const isEnergyMixing = this.colorMode === "__energy_mixing__"
      && m.prof_labels.includes("en") && m.prof_labels.includes("mixing_type");
    if (this.colorMode === "__chem__" && this.chemAbun) {
      const chemSampler = makeChemSampler(this.chemAbun, nTheta, rRes, frame);
      colorAtFrac = (rFrac, thetaFrac, out) => this.luts.chemIdToColor(chemSampler(rFrac, thetaFrac), out);
    } else if (this.colorMode === "mixing_type" && m.prof_labels.includes("mixing_type")) {
      // Categorical (which mixing PROCESS dominates at this radius), not a
      // continuous quantity - needs the discrete mixingIdToColor lookup
      // below instead of the generic profileValueToColor gradient used by
      // every other profile scalar in the else branch.
      const labelIdx = m.prof_labels.indexOf("mixing_type");
      const sampler = makeProfileSampler(this.profTR, labelIdx, m.t_resolution, rRes, frame);
      const mixingTable = m.mixing_type_table ?? "post_r15140";
      colorAtFrac = (rFrac, _thetaFrac, out) => this.luts.mixingIdToColor(sampler(rFrac), mixingTable, out);
    } else if (isEnergyMixing) {
      // Fills exactly like the plain "en" gradient mode, then ALSO marks
      // (via the ShaderMaterial swapped in below) which mixing-type zone
      // each radius falls in - the direct equivalent of the reference
      // diagram's filled energy contours with hatched mixing-zone
      // overlays.
      const enIdx = m.prof_labels.indexOf("en");
      const enSampler = makeProfileSampler(this.profTR, enIdx, m.t_resolution, rRes, frame);
      const range = this.getColorRange("__energy_mixing__") ?? { min: 0, max: 1 };
      colorAtFrac = (rFrac, _thetaFrac, out) => this.luts.profileValueToColor(enSampler(rFrac), range, out);

      const mixIdx = m.prof_labels.indexOf("mixing_type");
      const mixSampler = makeProfileSampler(this.profTR, mixIdx, m.t_resolution, rRes, frame);
      const mixingTable = m.mixing_type_table ?? "post_r15140";
      patternAtFrac = (rFrac) => this.luts.mixingIdToPattern(mixSampler(rFrac), mixingTable);
    } else {
      const labelIdx = m.prof_labels.indexOf(this.colorMode);
      const sampler = makeProfileSampler(this.profTR, labelIdx < 0 ? 0 : labelIdx, m.t_resolution, rRes, frame);
      const range = this.getColorRange(this.colorMode) ?? { min: 0, max: 1 };
      colorAtFrac = (rFrac, _thetaFrac, out) => this.luts.profileValueToColor(sampler(rFrac), range, out);
    }

    // Only "Energy & Mixing" needs the hatch-pattern ShaderMaterial -
    // every other mode keeps the plain per-vertex-colour MeshBasicMaterial
    // (see constructor's own comment on why marking needs a dedicated
    // material).
    this.pieMesh1.material = isEnergyMixing ? this.energyMixingMaterial : this.pieMaterial1;
    this.pieMesh2.material = isEnergyMixing ? this.energyMixingMaterial : this.pieMaterial2;

    updatePieFaceGeometry(this.pieGeo1, R_SEGMENTS, THETA_SEGMENTS, radiusAtFrac, colorAtFrac, patternAtFrac);
    updatePieFaceGeometry(this.pieGeo2, R_SEGMENTS, THETA_SEGMENTS, radiusAtFrac, colorAtFrac, patternAtFrac);

    const outerRadius = radiusAtFrac(1.0);
    this.outerMesh.scale.setScalar(outerRadius);
    // Normalizes the "Energy & Mixing" shader's flat-plane pattern tiling
    // to this frame's own current outer radius (see
    // energyMixingMaterial.js) - keeps the marking's physical cell size a
    // consistent fraction of the star's size however much the star
    // grows/shrinks over the run, or however differently MASS/RSUN/LOGR
    // mode scales it.
    this.energyMixingMaterial.uniforms.uOuterRadius.value = outerRadius || 1;
    // Offset sideways by a multiple of the star's CURRENT on-screen size
    // (outerRadius - the exact same scene-unit number outerMesh.scale
    // was just set to above) - now that the axis itself is built in that
    // same per-mode scene-unit system (see _rebuildRadiusAxis), this is
    // guaranteed to clear the actual rendered wedge/crust at any frame,
    // in any radial mode, with no risk of the two disagreeing about
    // units (an earlier version offset by the star's true Rsun size
    // instead, which - while the axis was still being built in a
    // DIFFERENT always-Rsun system - could be smaller than the Mass- or
    // LogR-scaled mesh's actual on-screen radius, letting the axis sit
    // inside the star instead of beside it).
    const physicalOuterRsun = this._physicalRadiusRsunAtFrac(frame, 1.0);
    this.radiusAxis.position.y = this.axisSideSign * outerRadius * 1.3;

    const logTeff = this.bundle.getDataT("logTeff");
    if (logTeff) this.luts.teffToColor(logTeff[frame], this.starMaterial.uniforms.uColor.value);
    this.starMaterial.uniforms.uTime.value = frame * 0.1;

    if (this.omegaSurf) {
      const maxOmega = arrayMax(this.omegaSurf);
      const len = 0.4 + 1.6 * (this.omegaSurf[frame] / (maxOmega || 1));
      // Thickness (local X/Y) is a FIXED reference size - this star's
      // own FRAME-0 outer radius, in whatever units the current radial
      // mode displays - not the CURRENT frame's outer radius (Ben: "make
      // it bigger and not scale with the size of the star"): a star that
      // grows/shrinks a lot over its evolution (e.g. a giant-branch
      // expansion) would otherwise get a visibly swelling/shrinking
      // arrow despite the arrow itself representing an unrelated
      // quantity (rotation rate). Length (local Z) is UNCHANGED - still
      // tied to the CURRENT outer radius, so the arrow still visibly
      // pokes out from the star's current surface.
      //
      // Thickness/length multipliers re-tuned down from their original
      // 2.5/0.8 (Ben: "the rotation arrows ... are too thick, too long
      // and the head is too short [in the Profile view, though] fine in
      // the binary view"). BinaryView's own arrows use the exact same
      // rest geometry and the exact same thickness/length formula SHAPE
      // (a fixed reference times a coefficient), and matching its
      // measured object-space thickness/starRadius ratio (~0.54) here
      // still looked far too thick/long once actually rendered - because
      // Profile mode's camera sits MUCH closer to its one star (to fill
      // the frame) than Binary mode's does to its whole (much larger,
      // further away) system, so the SAME object-space proportion is
      // magnified far more by perspective here: the arrow's tip, being
      // the single closest point in the whole scene to a close-up
      // camera, grows disproportionately against the bulkier, more
      // "deep" star body behind it. 0.15 (thickness) / 0.35 (length,
      // replacing the shared 0.8 factor) were instead tuned directly by
      // rendering and eyeballing real frames at Profile's own actual
      // zoom level (both at low and at peak omega_surf, and in all three
      // radial-scale modes) until the shaft read as a thin line and the
      // cone head as a clean point again, rather than by re-deriving a
      // ratio against BinaryView's very different camera distance.
      const thickness = applyProfileRadialScale(this._rawRadiusAtFrac(0, 1.0), this.radialMode) * this.userScale * 0.15;
      this.rotationArrow.position.z = outerRadius;
      this.rotationArrow.scale.set(thickness, thickness, 1);
      updateRotationArrowLength(this.rotationArrow, outerRadius * 0.35 * len);
    } else {
      this.rotationArrow.visible = false;
    }

    return {
      age: this.bundle.getDataT("age")?.[frame],
      logTeff: logTeff?.[frame],
      // Always the TRUE physical size, independent of radialMode - for
      // the info panel (see _physicalRadiusRsunAtFrac's own docstring).
      outerRadiusRsun: physicalOuterRsun,
      // The star's CURRENT on-screen size (same number as
      // this.outerMesh.scale.x) - in MASS or LOGR mode this can be a
      // very different NUMBER than outerRadiusRsun above (e.g. ~11 for
      // an 11 Msun star's enclosed-mass scale vs. ~4 Rsun for its real
      // radius) - main.js's fitCameraToScene must size the camera off
      // THIS one, not outerRadiusRsun, or the camera can end up closer
      // to the origin than the mesh's own rendered edge (a real bug:
      // with "Enclosed Mass" as the default radial scale, every fresh
      // load rendered as an extreme, blurry close-up with the camera
      // effectively inside the wedge).
      renderedOuterRadius: outerRadius,
    };
  }

  // Needed because main.js's point-mass branch builds a plain ProfileView
  // AND a BinaryView side by side (same pattern as BinaryProfileView +
  // BinaryView for a real two-star binary) and toggles between them via
  // `profileView?.setVisible?.(...)` on mode switch - without this, that
  // optional call silently no-ops for a plain ProfileView (unlike
  // BinaryProfileView, which already has its own setVisible), leaving the
  // pie mesh visible underneath/behind the binary view after switching.
  setVisible(v) { this.group.visible = v; }

  dispose() {
    disposeObject3D(this.group);
    this.scene.remove(this.group);
  }
}
