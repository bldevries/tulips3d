import * as THREE from "three";

/** A fixed vertical "ruler" next to a star, sized to its own maximum
 * extent across the WHOLE loaded run (not just the current frame), with
 * tick marks + numeric labels at "nice" round intervals of whatever
 * quantity/units the current Radial Scale mode itself plots - Ben: "make
 * an axes line next to each star ... which gives an idea of the radial
 * scale of the star. Orient the axes vertically and make it as large as
 * the maximum radius of the star. Give it some tickmarks in solar
 * radius", then "make the radial axis the same scale as the selected
 * radial scale (profile) or the one used in the binary view" - i.e. the
 * SAME transform (and, in Profile view's Mass mode, the same underlying
 * quantity) the star's own outer radius uses (`toScene`, e.g.
 * `v => applyProfileRadialScale(v, radialMode) * userScale` - see
 * ProfileView's/BinaryView's own call sites), not always-physical-Rsun
 * regardless of mode (an earlier version was, and it put the axis's own
 * length on a completely different number line than the star's current
 * on-screen size in Mass mode - Msun values and Rsun values for the same
 * star can differ by orders of magnitude - which is what actually caused
 * it to render far away from the star instead of a scale mismatch being
 * merely cosmetic). `maxRawValue`/tick values are in the transform's own
 * INPUT units (Rsun normally, Msun in Profile view's Mass mode) -
 * `captionText` (e.g. "R☉"/"M☉") names those units for the caller,
 * since this module has no way to know which mode it was built for.
 *
 * Built ONCE, fully formed, from a fixed maxRawValue - a run's maximum
 * extent and its own nice tick layout are properties of the whole
 * dataset (and, in Profile view, the currently selected mode), not of
 * any one animation frame, unlike the star mesh itself: ProfileView
 * rebuilds (not just repositions) this on every setRadialMode() call for
 * exactly that reason. The owning view re-positions the returned group
 * every frame (it must track the star's current centre, and clear the
 * star's own CURRENT on-screen size, in the same scene units this axis
 * itself now uses) and toggles its own `.visible` - this module only
 * builds the static geometry. */
const AXIS_COLOR = 0xaab2c5;

/** Picks a "nice" (1/2/5 x 10^n) tick interval for a given maximum value,
 * targeting roughly `targetTicks` ticks - the standard human-readable
 * axis-labelling convention (same idea matplotlib/d3 use), so a tiny
 * ~2 Rsun dwarf and a ~1000 Rsun giant both get a sensible, round tick
 * spacing instead of either a cluttered mess or too few ticks to read. */
function niceTickStep(maxValue, targetTicks = 5) {
  const rough = maxValue / targetTicks;
  const magnitude = Math.pow(10, Math.floor(Math.log10(rough)));
  const norm = rough / magnitude;
  const step = norm < 1.5 ? 1 : norm < 3.5 ? 2 : norm < 7.5 ? 5 : 10;
  return step * magnitude;
}

/** A small canvas-texture billboard sprite showing a short text label -
 * used for the axis's numeric tick values and its "R☉" unit caption,
 * since this app has no other text-in-3D-space mechanism (the M1/M2/etc.
 * labels are DOM overlays tracking a 3D point instead, which would need
 * a new per-frame-tracked DOM element for every tick - overkill for a
 * handful of short, never-changing numbers). depthTest: false so a label
 * stays legible even when it ends up behind a large star's own mesh. */
function makeLabelSprite(text) {
  const canvas = document.createElement("canvas");
  canvas.width = 128; canvas.height = 48;
  const ctx = canvas.getContext("2d");
  ctx.font = "32px sans-serif";
  ctx.fillStyle = "#c7cdda";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(text, 4, canvas.height / 2);
  const texture = new THREE.CanvasTexture(canvas);
  const material = new THREE.SpriteMaterial({ map: texture, depthTest: false, transparent: true });
  const sprite = new THREE.Sprite(material);
  sprite.scale.set(canvas.width / canvas.height, 1, 1); // further scaled below to a world-appropriate size
  return sprite;
}

/** `toScene(rawValue)` maps a raw value (in `captionText`'s own units)
 * to this axis's own local scene-unit length - the exact same transform
 * the caller's star mesh itself uses, so the two can never land on
 * different number lines (see this module's own docstring). Built lying
 * along local +Z ("vertical" - this project's Z-up convention), starting
 * at local origin (the star's own centre, by construction of the
 * caller's positioning). `captionText`: a short unit label (e.g. "R☉" or
 * "M☉") shown once at the axis's own top end. */
export function makeRadiusAxis(maxRawValue, toScene, captionText) {
  const group = new THREE.Group();
  group.visible = false;

  const safeMax = Math.max(maxRawValue, 1e-6);
  const axisLen = toScene(safeMax);
  const lineMat = new THREE.LineBasicMaterial({ color: AXIS_COLOR });

  const mainGeo = new THREE.BufferGeometry();
  mainGeo.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0, 0, 0, axisLen], 3));
  group.add(new THREE.Line(mainGeo, lineMat));

  const tickHalfLen = axisLen * 0.025;
  const labelScale = axisLen * 0.07;
  const step = niceTickStep(safeMax);
  for (let v = 0; v <= safeMax + step * 1e-6; v += step) {
    const z = toScene(v);
    const tickGeo = new THREE.BufferGeometry();
    tickGeo.setAttribute("position", new THREE.Float32BufferAttribute([-tickHalfLen, 0, z, tickHalfLen, 0, z], 3));
    group.add(new THREE.Line(tickGeo, lineMat));

    const sprite = makeLabelSprite(v === 0 ? "0" : String(Math.round(v * 100) / 100));
    sprite.scale.multiplyScalar(labelScale);
    sprite.position.set(tickHalfLen * 3, 0, z);
    group.add(sprite);
  }

  const caption = makeLabelSprite(captionText);
  caption.scale.multiplyScalar(labelScale * 1.3);
  caption.position.set(0, 0, axisLen + labelScale);
  group.add(caption);

  return group;
}
