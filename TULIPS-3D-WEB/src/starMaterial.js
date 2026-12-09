import * as THREE from "three";

/** The star surface shader - an emissive Teff-tinted material with a
 * procedural animated noise "flare" overlay, the ThreeJS equivalent of
 * generate_nodes.py's _build_star_surface_shader_network (see
 * tulips3d-surface-flare-shader memory): granulated/dynamic look while
 * keeping the Teff colour dominant. A single uniform colour per star
 * (not per-fragment Teff sampling) since Teff is one scalar per frame,
 * not a spatially-varying quantity - updated each frame from outside. */
export function createStarMaterial(emissionStrength = 3.0) {
  const uniforms = {
    uColor: { value: new THREE.Color(0xffcc88) },
    uEmissionStrength: { value: emissionStrength },
    uTime: { value: 0 },
  };

  const material = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: /* glsl */ `
      varying vec3 vNormal;
      varying vec3 vPos;
      void main() {
        vNormal = normalize(normalMatrix * normal);
        vPos = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      uniform float uEmissionStrength;
      uniform float uTime;
      varying vec3 vNormal;
      varying vec3 vPos;

      // cheap 3D value noise (fbm) - a GLSL-native stand-in for the
      // addon's own Blender Voronoi/Noise texture node chain; not
      // bit-identical, just a comparable granulated/dynamic look.
      vec3 hash3(vec3 p) {
        p = vec3(dot(p, vec3(127.1, 311.7, 74.7)),
                  dot(p, vec3(269.5, 183.3, 246.1)),
                  dot(p, vec3(113.5, 271.9, 124.6)));
        return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
      }
      float noise(vec3 p) {
        vec3 i = floor(p), f = fract(p);
        vec3 u = f * f * (3.0 - 2.0 * f);
        return mix(
          mix(mix(dot(hash3(i + vec3(0,0,0)), f - vec3(0,0,0)),
                  dot(hash3(i + vec3(1,0,0)), f - vec3(1,0,0)), u.x),
              mix(dot(hash3(i + vec3(0,1,0)), f - vec3(0,1,0)),
                  dot(hash3(i + vec3(1,1,0)), f - vec3(1,1,0)), u.x), u.y),
          mix(mix(dot(hash3(i + vec3(0,0,1)), f - vec3(0,0,1)),
                  dot(hash3(i + vec3(1,0,1)), f - vec3(1,0,1)), u.x),
              mix(dot(hash3(i + vec3(0,1,1)), f - vec3(0,1,1)),
                  dot(hash3(i + vec3(1,1,1)), f - vec3(1,1,1)), u.x), u.y),
          u.z);
      }
      float fbm(vec3 p) {
        float v = 0.0, a = 0.5;
        for (int i = 0; i < 4; i++) { v += a * noise(p); p *= 2.0; a *= 0.5; }
        return v;
      }

      void main() {
        float flare = fbm(normalize(vPos) * 4.0 + vec3(0.0, 0.0, uTime * 0.05));
        float mask = 0.75 + 0.25 * flare;
        vec3 col = uColor * mask;
        gl_FragColor = vec4(col * uEmissionStrength, 1.0);
      }
    `,
  });

  return material;
}
