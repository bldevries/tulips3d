import { ProfileView } from "./profileView.js";

/** The binary dataset's own "Profile" mode (Ben: "When the profile view
 * is active for the binary I want a wedge shown for each star... that
 * evolve next to each other and showing the same mesa profile") - two
 * ordinary single-star ProfileView instances placed side by side, NOT
 * at their real orbital separation (that's what the "Binary" view
 * already shows - this is purely a side-by-side layout for directly
 * comparing their internal structure), sharing one "MESA Profile"/
 * "Radial Scale" selection between them, since there's only one set of
 * those controls in the sidebar. Mirrors BinaryView's own dual-star +
 * M1/M2-label pattern, just for two independent wedges instead of one
 * orbital system.
 *
 * `isBinary = true` is how main.js tells this apart from a plain
 * single-star ProfileView without an instanceof check (ProfileView has
 * no such field, so it reads as falsy there) - used to pick the right
 * info-panel layout and camera-fit/label handling. */
export class BinaryProfileView {
  constructor(scene, bundleStar1, bundleStar2, luts) {
    this.pv1 = new ProfileView(scene, bundleStar1, luts);
    this.pv2 = new ProfileView(scene, bundleStar2, luts);
    this.isBinary = true;
  }

  // t_resolution/prof_labels/chem_abun are assumed shared across both
  // stars of one binary dataset - the same assumption BinaryView itself
  // already makes throughout (e.g. reading Roche-lobe grid dimensions
  // only from b1.manifest).
  get bundle() { return this.pv1.bundle; }
  get profLabels() { return this.pv1.profLabels; }
  get chemAbun() { return this.pv1.chemAbun; }
  get colorMode() { return this.pv1.colorMode; }

  setColorMode(mode) { this.pv1.setColorMode(mode); this.pv2.setColorMode(mode); }
  setRadialMode(mode) { this.pv1.setRadialMode(mode); this.pv2.setRadialMode(mode); }
  setShowArrow(v) { this.pv1.setShowArrow(v); this.pv2.setShowArrow(v); }

  update(frame) {
    const info1 = this.pv1.update(frame);
    const info2 = this.pv2.update(frame);

    // Side-by-side layout, recomputed every frame from each wedge's own
    // CURRENT rendered (radial-scale-transformed) size - outerMesh.scale
    // is already that exact number post-transform (see ProfileView's
    // own update()) - so the gap stays collision-free however much the
    // stars grow/shrink across the run, or however differently MASS/
    // LOGR mode compresses their size relative to RSUN.
    const r1 = this.pv1.outerMesh.scale.x;
    const r2 = this.pv2.outerMesh.scale.x;
    const gap = (r1 + r2) * 1.3 + 0.5;
    // Offset along Y, not X: fitCameraToScene's default profile-mode
    // camera direction sits almost entirely along world +X (tuned to
    // frame a single wedge's own azimuth), i.e. looking nearly straight
    // down the X axis - separating the two wedges along X (an earlier
    // version of this code) put one almost directly in front of the
    // other from that viewing angle, not "next to each other" at all.
    // Y lies roughly left-right on screen from that same camera angle,
    // so the wedges actually land side by side; each wedge's own flat
    // pie faces already lie in their local X=0 plane (see
    // buildPieFaceGeometry), so shifting the whole group along Y is a
    // plain parallel translation - it doesn't distort either wedge.
    this.pv1.group.position.y = -gap / 2;
    this.pv2.group.position.y = gap / 2;

    return {
      star1: { ...info1, pos: this.pv1.group.position.clone() },
      star2: { ...info2, pos: this.pv2.group.position.clone() },
      // Farthest Y-distance from the origin to either wedge's own outer
      // edge, in current scene units - main.js's fitCameraToScene reads
      // this directly (instead of re-deriving the gap formula itself)
      // to frame both wedges on load.
      sceneExtent: gap / 2 + Math.max(r1, r2),
    };
  }

  // See BinaryView's own setVisible for why this is needed: both views
  // coexist in the scene for a binary dataset, so switching the "View"
  // sidebar buttons must hide whichever one isn't currently selected.
  setVisible(v) { this.pv1.group.visible = v; this.pv2.group.visible = v; }

  dispose() {
    this.pv1.dispose();
    this.pv2.dispose();
  }
}
