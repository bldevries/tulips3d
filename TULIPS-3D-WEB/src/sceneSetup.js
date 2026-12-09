import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";

/** Objects on this layer (in ADDITION to their default layer 0 - see
 * markBloomed below) glow under bloom; everything else (notably the
 * pie faces' own MESA-profile/chemical vertex colours, which can be
 * just as bright as the star's own emissive colour) is excluded. Plain
 * per-pixel-brightness bloom (a single UnrealBloomPass over the whole
 * composited frame) can't make that distinction - it bloomed the pie
 * data too, which looked like genuine emission that it isn't - so this
 * uses the standard ThreeJS "selective bloom" two-pass technique
 * instead: render the scene with every non-bloom-layer mesh swapped to
 * a flat black material through the bloom pass, then additively
 * combine that bloom-only texture with a normal full-colour render. */
export const BLOOM_LAYER = 1;
export function markBloomed(object3d) { object3d.layers.enable(BLOOM_LAYER); }

/** Frees the GPU-side resources (VBO/IBO buffers, compiled shader
 * programs, textures) a ThreeJS object tree holds - scene.remove()
 * alone only unlinks objects from the scene graph, it does NOT release
 * any of this, so repeatedly rebuilding a view's whole group (e.g. on
 * every Time Scale dropdown change, or on every new dataset load - see
 * applyTimeScaleSelection/buildViews in main.js) leaks VRAM until the
 * WebGL context is eventually lost. Call this BEFORE scene.remove() on
 * a view's own dispose(). A mesh's .material can be a single material
 * or an array (multi-material mesh) - handle both. */
export function disposeObject3D(root) {
  root.traverse((obj) => {
    obj.geometry?.dispose();
    const materials = Array.isArray(obj.material) ? obj.material : obj.material ? [obj.material] : [];
    for (const mat of materials) {
      for (const key of Object.keys(mat)) {
        if (mat[key]?.isTexture) mat[key].dispose();
      }
      mat.dispose();
    }
  });
}

const bloomLayer = new THREE.Layers();
bloomLayer.set(BLOOM_LAYER);
const darkMaterial = new THREE.MeshBasicMaterial({ color: 0x000000 });
const materialCache = new Map();
function darkenNonBloomed(obj) {
  if (obj.isMesh && !bloomLayer.test(obj.layers)) {
    materialCache.set(obj.uuid, obj.material);
    obj.material = darkMaterial;
  }
}
function restoreMaterial(obj) {
  const original = materialCache.get(obj.uuid);
  if (original) {
    obj.material = original;
    materialCache.delete(obj.uuid);
  }
}
const bloomMixShader = {
  uniforms: { baseTexture: { value: null }, bloomTexture: { value: null } },
  vertexShader: `
    varying vec2 vUv;
    void main() {
      vUv = uv;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `,
  fragmentShader: `
    uniform sampler2D baseTexture;
    uniform sampler2D bloomTexture;
    varying vec2 vUv;
    void main() {
      gl_FragColor = texture2D(baseTexture, vUv) + vec4(1.0) * texture2D(bloomTexture, vUv);
    }
  `,
};

/** Shared renderer/camera/controls/bloom rig - the ThreeJS equivalent
 * of the Blender addon's own auto-added compositor Bloom node group +
 * Shade Smooth (see tulips3d-compositor-bloom-shade-smooth memory):
 * UnrealBloomPass gives the same "glowing emissive star" look, and
 * Three.js meshes are smooth-shaded by default (flatShading: false)
 * so there's no separate "shade smooth" step needed at all here. */
export function createSceneRig(container) {
  const scene = new THREE.Scene();
  // Flat colour until the real starfield texture below finishes loading
  // (async - the rig itself, and the rest of the app, doesn't wait on it).
  scene.background = new THREE.Color(0x05060a);
  // Shared by both views (Profile and Binary each just toggle visibility
  // of their own content within this one scene/rig - see main.js's
  // setModeUI - so setting it once here covers both, no per-view
  // wiring needed).
  new THREE.TextureLoader().load(`${import.meta.env.BASE_URL}textures/8k_stars_milky_way_ALT.png`, (tex) => {
    tex.mapping = THREE.EquirectangularReflectionMapping;
    tex.colorSpace = THREE.SRGBColorSpace;
    scene.background = tex;
    // Three.js's equirect sampling always treats WORLD +Y as the texture's
    // own pole axis (the raw image's horizontal mid-band - where this
    // particular photo's Milky Way band already sits - maps to the plane
    // where the sampled direction's Y-component is 0), regardless of
    // camera.up - but this app's whole scene is Z-up (see camera.up.set
    // above), so the plane the USER perceives as horizontal is Z=0, not
    // Y=0. Left alone, the band would appear tilted ~90 degrees from
    // what the raw file itself shows. scene.backgroundRotation rotates
    // the sampling direction before that Y-is-the-pole lookup; rotating
    // -90 degrees about X maps (x,y,z) -> (x,z,-y), i.e. the ACTUAL
    // world-Z component becomes what gets sampled as the pole axis -
    // bringing the band back to horizontal for this app's own Z-up
    // viewer, matching the raw file.
    scene.backgroundRotation.x = -Math.PI / 2;
  });

  const camera = new THREE.PerspectiveCamera(
    45,
    container.clientWidth / container.clientHeight,
    0.01,
    1e6
  );
  camera.position.set(0, -8, 4);
  camera.up.set(0, 0, 1); // Z-up, matching the Blender addon's own convention

  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(container.clientWidth, container.clientHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  container.appendChild(renderer.domElement);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;

  scene.add(new THREE.AmbientLight(0x404040, 1.5));

  const renderPass = new RenderPass(scene, camera);

  const bloomComposer = new EffectComposer(renderer);
  bloomComposer.renderToScreen = false;
  bloomComposer.addPass(renderPass);
  const bloomPass = new UnrealBloomPass(
    new THREE.Vector2(container.clientWidth, container.clientHeight),
    0.4, // strength - was 0.9, toned down (user: "very strong")
    0.5, // radius
    0.25 // threshold
  );
  bloomComposer.addPass(bloomPass);

  const mixPass = new ShaderPass(
    new THREE.ShaderMaterial({
      uniforms: {
        baseTexture: { value: null },
        bloomTexture: { value: bloomComposer.renderTarget2.texture },
      },
      vertexShader: bloomMixShader.vertexShader,
      fragmentShader: bloomMixShader.fragmentShader,
    }),
    "baseTexture"
  );

  const composer = new EffectComposer(renderer);
  composer.addPass(renderPass);
  composer.addPass(mixPass);
  composer.addPass(new OutputPass());

  function resize() {
    const w = container.clientWidth, h = container.clientHeight;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    composer.setSize(w, h);
    bloomComposer.setSize(w, h);
  }
  window.addEventListener("resize", resize);

  function render() {
    controls.update();
    // The starfield background isn't a mesh, so darkenNonBloomed/
    // restoreMaterial (which only ever swap Mesh.material) can't exclude
    // it from the bloom-only pass the way every other non-bloomed object
    // is excluded - a per-pixel-bright starfield left in would itself
    // get blurred and added back on top of itself via the mix shader
    // below, giving every star a halo it shouldn't have. Swapping to a
    // plain black background for just the bloom pass keeps it in the
    // same "doesn't glow" category as the Roche lobes/potential grid/etc.
    const bg = scene.background;
    scene.background = null;
    scene.traverse(darkenNonBloomed);
    bloomComposer.render();
    scene.traverse(restoreMaterial);
    scene.background = bg;
    composer.render();
  }

  return { scene, camera, renderer, controls, composer, bloomComposer, bloomPass, render, resize };
}
