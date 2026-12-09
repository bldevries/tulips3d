import * as THREE from "three";
import { markBloomed } from "./sceneSetup.js";

/** A simple cone+cylinder arrow along the pole, length driven by a
 * star's own surface angular velocity (omega_surf) - the ThreeJS
 * equivalent of generate_nodes.add_geo_nodes_rotation_arrow. Shared by
 * ProfileView (one arrow, built directly in its constructor) and
 * BinaryView (one per star) - the two previously carried byte-identical
 * copies of this construction code (and of updateRotationArrowLength
 * below), kept in sync only by a "must match" doc comment rather than
 * anything the code itself enforced (LUMO review finding).
 *
 * The group's own scale only ever carries FIXED thickness (X/Y) - its Z
 * stays 1 always. Length is instead applied to the shaft child's own
 * scale.y (its pre-rotation, geometry-local height axis, stretched
 * before the child's own rotation.x=90 is applied - so only the shaft,
 * never the head) - Ben: "the length of the head of the arrow still
 * seems to scale with the size of the star or with the length of the
 * arrow". The head's own scale stays (1,1,1) forever; only its
 * position.z moves each frame (see updateRotationArrowLength) to sit at
 * the current shaft tip. */
export function makeRotationArrow() {
  const arrowGroup = new THREE.Group();
  // Thicker + more saturated + bloomed than the first cut (Ben: "make
  // the rotation arrows a bit more pronounced") - shaft/head radii
  // roughly doubled and markBloomed added so they glow like the star's
  // own emissive crust, instead of competing visually as a thin flat
  // line against it.
  const shaft = new THREE.Mesh(
    new THREE.CylinderGeometry(0.07, 0.07, 1, 8),
    new THREE.MeshBasicMaterial({ color: 0xff2fa8 })
  );
  shaft.rotation.x = Math.PI / 2;
  const head = new THREE.Mesh(
    new THREE.ConeGeometry(0.17, 0.42, 8),
    new THREE.MeshBasicMaterial({ color: 0xff2fa8 })
  );
  head.rotation.x = Math.PI / 2;
  markBloomed(shaft);
  markBloomed(head);
  arrowGroup.add(shaft, head);
  arrowGroup.visible = false;
  arrowGroup._shaft = shaft;
  arrowGroup._head = head;
  return arrowGroup;
}

// The cone's rest height, as constructed in makeRotationArrow above -
// needed here too so the head can be repositioned to sit right at the
// current shaft tip. A single constant in this one module now, instead
// of two independently-hardcoded "must match" copies (one per view).
const HEAD_LEN = 0.42;

/** Sets one rotation arrow's length (shaft only - see makeRotationArrow's
 * own docstring) and fixed head position for the current frame.
 * shaftLen is in the group's own local units (its rest shaft spans
 * z=[0,1] at shaftLen=1). */
export function updateRotationArrowLength(arrow, shaftLen) {
  arrow._shaft.scale.y = shaftLen;
  arrow._shaft.position.z = shaftLen / 2;
  arrow._head.position.z = shaftLen + HEAD_LEN / 2;
}
