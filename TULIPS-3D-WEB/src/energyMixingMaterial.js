import * as THREE from "three";

/** The "Energy & Mixing" profile mode's own material: fills exactly like
 * the ordinary per-vertex gradient colouring (the "color" attribute,
 * already holding the energy-generation/loss gradient colour - see
 * profileView.js), then draws a marking ("hatch") pattern on top wherever
 * the "aPattern" attribute (see starGeometry.js) says a mixing-type zone
 * applies - the direct ThreeJS equivalent of the reference matplotlib
 * diagram's filled energy-generation contours overlaid with hatched
 * convective/overshoot zone outlines. A plain vertex-colour
 * MeshBasicMaterial can't do the second part (hatching needs a
 * per-fragment procedural pattern, not something a per-vertex colour can
 * express at this geometry's ~48-segment resolution without visibly
 * blocky edges), hence a dedicated ShaderMaterial for this one mode only
 * - every other colour mode keeps using the plain MeshBasicMaterial (see
 * ProfileView's own material-swap in update()).
 *
 * Pattern ids (must match bake_color_luts.py's MIXING_PATTERN_BY_NAME):
 *   0 = no marking, 1 = dots, 2 = crosshatch, 3 = diagonal "/",
 *   4 = diagonal "\", 5 = horizontal lines, 6 = vertical lines.
 *
 * The pattern is tiled in the pie face's own flat local (y, z) plane
 * (normalized by the star's current outer radius, via uOuterRadius - set
 * once per frame from ProfileView.update()), NOT in (rFrac, thetaFrac)
 * polar space - tiling by theta fraction would stretch each cell's
 * physical size with radius (a fixed angular step spans a tiny arc near
 * the centre but a huge one near the edge) and bend every pattern into
 * rings curving around the centre (Ben: "make the pattern not go round
 * the centre ... just be oriented horizontally") - exactly the opposite
 * of a flat, Cartesian matplotlib hatch like the reference diagram's. */
export function createEnergyMixingMaterial() {
  return new THREE.ShaderMaterial({
    side: THREE.DoubleSide,
    uniforms: {
      uOuterRadius: { value: 1 },
    },
    vertexShader: /* glsl */ `
      attribute vec3 color;
      attribute float aPattern;
      uniform float uOuterRadius;
      varying vec3 vColor;
      varying float vPattern;
      varying vec2 vPos2D;
      void main() {
        vColor = color;
        vPattern = aPattern;
        vPos2D = position.yz / uOuterRadius;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vColor;
      varying float vPattern;
      varying vec2 vPos2D;

      // Cell-local coordinates for a square tiling of the flat (y, z)
      // plane at the given frequency - shared by every pattern below.
      vec2 cell(float freq) { return fract(vPos2D * freq) - 0.5; }

      float dots(float freq) {
        return 1.0 - smoothstep(0.14, 0.22, length(cell(freq)));
      }
      float crosshatch(float freq) {
        vec2 p = cell(freq);
        float d = min(abs(p.x - p.y), abs(p.x + p.y));
        return 1.0 - smoothstep(0.08, 0.16, d);
      }
      float diagonal(float freq, float dir) {
        float d = abs(fract((vPos2D.x * dir + vPos2D.y) * freq * 0.5 + 0.5) - 0.5);
        return 1.0 - smoothstep(0.09, 0.17, d);
      }
      float stripes(float freq, bool horizontal) {
        vec2 p = cell(freq);
        float d = abs(horizontal ? p.y : p.x);
        return 1.0 - smoothstep(0.08, 0.16, d);
      }

      void main() {
        float pid = floor(vPattern + 0.5);
        float freq = 36.0;
        float mask = 0.0;
        if (pid > 0.5 && pid < 1.5) mask = dots(freq);
        else if (pid > 1.5 && pid < 2.5) mask = crosshatch(freq);
        else if (pid > 2.5 && pid < 3.5) mask = diagonal(freq, 1.0);
        else if (pid > 3.5 && pid < 4.5) mask = diagonal(freq, -1.0);
        else if (pid > 4.5 && pid < 5.5) mask = stripes(freq, true);
        else if (pid > 5.5 && pid < 6.5) mask = stripes(freq, false);

        vec3 markColor = vec3(0.12, 0.12, 0.14);
        vec3 col = mix(vColor, markColor, mask * 0.85);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
}
