import * as THREE from "three";
import { loadBundle } from "./bundleLoader.js";
import { loadColorLuts } from "./colorLuts.js";
import { drawTeffColorbar } from "./teffColorbar.js";
import { updateProfileColorLegend } from "./profileColorLegend.js";
import { renderInfoPanel, sciTex, fixedTex } from "./infoPanel.js";
import { createSceneRig } from "./sceneSetup.js";
import { ProfileView } from "./profileView.js";
import { BinaryProfileView } from "./binaryProfileView.js";
import { BinaryView, pointMassRadiusRsun } from "./binaryView.js";
import { outerRadiusSeriesForBundle } from "./starGeometry.js";
import { HRDiagram } from "./hrDiagram.js";
import { CoreBurningDiagram } from "./coreBurningDiagram.js";
import { MassTransferDiagram } from "./massTransferDiagram.js";
import { RotationDiagram } from "./rotationDiagram.js";
import { RadiusDiagram } from "./radiusDiagram.js";
import { initTooltips } from "./tooltip.js";

// Every tooltip target is static markup already in index.html (data-tooltip
// attributes), so this can run immediately - no need to wait for a dataset
// to load first.
initTooltips();

const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const viewerEl = document.getElementById("viewer");
const canvasContainer = document.getElementById("canvas-container");
const sidebarLeft = document.getElementById("sidebar-left");
const sidebarRight = document.getElementById("sidebar-right");
const toggleSidebarLeftBtn = document.getElementById("toggle-sidebar-left");
const toggleSidebarRightBtn = document.getElementById("toggle-sidebar-right");
const btnReload = document.getElementById("btn-reload");
const logoHomeLink = document.getElementById("logo-home-link");
const modeProfileBtn = document.getElementById("mode-profile");
const modeBinaryBtn = document.getElementById("mode-binary");
const timeScaleSection = document.getElementById("time-scale-section");
const timeScaleSelect = document.getElementById("time-scale-select");
const timeScaleLabel = document.getElementById("time-scale-label");
const profileControls = document.getElementById("profile-controls");
const binaryControls = document.getElementById("binary-controls");
const starLabelsSection = document.getElementById("star-labels-section");
const timeSlider = document.getElementById("time-slider");
const btnPlay = document.getElementById("btn-play");
const timeReadout = document.getElementById("time-readout");
const profileSelect = document.getElementById("profile-select");
const radialScaleSelect = document.getElementById("radial-scale-select");
const showRotationArrow = document.getElementById("show-rotation-arrow");
const rotationArrowSection = document.getElementById("rotation-arrow-section");
const showRadiusAxis = document.getElementById("show-radius-axis");
const useTeffColoring = document.getElementById("use-teff-coloring");
const showStarLabels = document.getElementById("show-star-labels");
const rotateAroundCM = document.getElementById("rotate-around-cm");
const autoCamera = document.getElementById("auto-camera");
const showRochelobes = document.getElementById("show-rochelobes");
const showRochelobeDroplets = document.getElementById("show-rochelobe-droplets");
const showPotentialGrid = document.getElementById("show-potential-grid");
const potentialGridWireframe = document.getElementById("potential-grid-wireframe");
const showDonorAccretorLine = document.getElementById("show-donor-accretor-line");
const showMassTransferParticles = document.getElementById("show-mass-transfer-particles");
const showOrigin = document.getElementById("show-origin");
const showOrbitPaths = document.getElementById("show-orbit-paths");
const showLPoints = document.getElementById("show-lpoints");
const showRotationArrows = document.getElementById("show-rotation-arrows");
const showRadiusAxes = document.getElementById("show-radius-axes");
const infoPanel = document.getElementById("info-panel");
const hrDiagramSection = document.getElementById("hr-diagram-section");
const hrDiagram = new HRDiagram(document.getElementById("hr-diagram"));
const coreBurningSection = document.getElementById("core-burning-section");
const coreBurningDiagram = new CoreBurningDiagram(document.getElementById("core-burning-diagram"));
const massTransferDiagramSection = document.getElementById("mass-transfer-diagram-section");
const massTransferDiagram = new MassTransferDiagram(document.getElementById("mass-transfer-diagram"));
const rotationDiagramSection = document.getElementById("rotation-diagram-section");
const rotationDiagram = new RotationDiagram(document.getElementById("rotation-diagram"));
const radiusDiagramSection = document.getElementById("radius-diagram-section");
const radiusDiagram = new RadiusDiagram(document.getElementById("radius-diagram"));
const teffColorbar = document.getElementById("teff-colorbar");
const profileColorLegend = document.getElementById("profile-color-legend");

// Fixed per-star colours for the HR/core-burning diagrams (and nothing
// else) - M1/M2's own HTML labels elsewhere in the app are plain
// var(--text), so this is a new, small, self-contained convention just
// for telling the two tracks/markers apart at a glance. Shared between
// both diagrams so the same star reads as the same colour in each.
const HR_COLOR_SINGLE = "#6fb7ff"; // same as --accent
const HR_COLOR_M1 = "#6fb7ff";
const HR_COLOR_M2 = "#ff9d5c";
// Third, distinct colour for the rotation diagram's orbital-rate track -
// deliberately not blue/orange (already M1/M2) so all three lines stay
// visually distinct on one shared axis.
const ROTATION_COLOR_ORBITAL = "#8ee6a0";

// radiusDiagram's own y-axis title, keyed by the active radial scale -
// matches radialScaleSelect's own <option value="..."> values exactly
// (see radialScale.js's own MASS/RSUN/LOGR modes) - Binary mode always
// uses RSUN (it has no Radial Scale control of its own at all), see
// updateRadiusTracks's own doc comment.
const RADIUS_Y_AXIS_LATEX = {
  MASS: "M\\ [M_\\odot]",
  RSUN: "R\\ [R_\\odot]",
  LOGR: "\\log_{10}(R / R_\\odot)",
};

let rig, luts;
// Guards against two overlapping handleFiles() calls (e.g. clicking a
// second example-bundle button, or dropping a file, while a previous
// load is still downloading/unpacking) - both would otherwise mutate the
// same rawBundles/profileView/binaryView/rig state concurrently, with
// whichever call's microtasks happen to interleave last winning and the
// other's dispose/rebuild calls potentially firing against objects the
// "losing" call already tore down. Bumped by btnReload too, so a stale
// in-flight load's eventual completion (it still has to actually finish
// downloading/unpacking - no real network cancellation here) sees the
// mismatch and exits quietly in handleFiles' own finally without
// touching dropzone/viewer visibility or re-building views out from
// under whatever the user did next.
let isLoadingBundle = false;
let loadGeneration = 0;

function setBundleLoadingUIEnabled(enabled) {
  fileInput.disabled = !enabled;
  for (const btn of document.querySelectorAll("#standard-bundles button[data-url]")) {
    btn.disabled = !enabled;
  }
}

let mode = "profile"; // "profile" | "binary" - which VIEW is shown; independent of how many files are loaded
let profileView = null; // ProfileView (1 file loaded) or BinaryProfileView (2 files, profileView.isBinary === true)
let binaryView = null;
let labelLayer = null;
// The raw loadBundle() result(s) for whatever's currently loaded (1 or 2
// of them) - kept around (not just the resolved views built from them)
// so the "Time Scale" dropdown can rebuild the views for a different
// time_scale_type WITHOUT re-reading any files, by re-resolving a
// combined bundle's own getVariant() - see applyTimeScaleSelection().
let rawBundles = [];
// Whether the CURRENTLY LOADED data can show a Binary view at all - true
// for two uploaded files, OR one combined bundle that itself contains
// both stars (Ben: "if it is a binary, just bundle the two stars into
// one tulips3dweb bundle since the user can now switch between Profile
// and Binary view") - independent of `mode` (which view is ACTIVE).
let isBinaryCapable = false;
// 0 = no point-mass companion in the currently loaded dataset; 1 or 2 =
// that star NUMBER has no real stellar model at all (a MESA
// point_mass_index companion - almost always a compact object, e.g. a
// black hole/neutron star, in this project's own data) - see
// getPointMassIndex. Only ever set for a single-file, non-isBinary raw
// bundle (the shape DataPrepTulips3D.web_export produces for this case -
// there's only ever one real star's data to export at all); 0 otherwise.
let pointMassCompanionIndex = 0;
// Resolved from rawBundles exactly like b1/b2 (see applyTimeScaleSelection),
// but ALWAYS at the "model_number" time_scale_type when the loaded data
// has one, regardless of whatever timeScaleSelect currently says - the
// sidebar diagrams (HR, Core Burning, Mass Transfer, Rotation, Radius)
// read from these instead of b1/b2, so their own x-axis/data never
// changes when the user switches the 3D view's own Time Scale (Ben:
// "change the diagrams on the right such that they always use the Model
// Number data and do not switch to Log->End or Linear even if the user
// selects those in the drop down"). Falls back to whatever IS available
// (resolveDiagramBundle's own fallback) for a dataset with no
// model_number variant at all (or a legacy, single-variant bundle) -
// same bundle b1/b2 would have resolved to in that case, so the
// diagrams simply behave as before for that data.
let diagramBundle1 = null, diagramBundle2 = null;
let frame = 0;
let playing = false;
let playTimer = null;
let hasFitOnce = false;

const PLAY_INTERVAL_MS = 80;

function stopPlayback() {
  if (playTimer !== null) { clearInterval(playTimer); playTimer = null; }
  playing = false;
  btnPlay.textContent = "▶ Play";
}

function togglePlayback() {
  if (playing) { stopPlayback(); return; }
  playing = true;
  btnPlay.textContent = "⏸ Pause";
  playTimer = setInterval(() => {
    const maxFrame = Number(timeSlider.max);
    frame = frame >= maxFrame ? 0 : frame + 1; // loop back to the start
    timeSlider.value = String(frame);
    updateFrame();
  }, PLAY_INTERVAL_MS);
}

function setupDropzone() {
  ["dragenter", "dragover"].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => { e.preventDefault(); dropzone.classList.add("dragover"); })
  );
  ["dragleave", "drop"].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => { e.preventDefault(); dropzone.classList.remove("dragover"); })
  );
  dropzone.addEventListener("drop", (e) => handleFiles(e.dataTransfer.files).catch((err) => console.error("[handleFiles] threw:", err)));
  fileInput.addEventListener("change", (e) => handleFiles(e.target.files).catch((err) => console.error("[handleFiles] threw:", err)));
}

// Gated on import.meta.env.DEV (true under `vite`, statically false - and
// tree-shaken out entirely - under `vite build`) so these genuinely dev-
// only hooks don't ship as an undocumented window API in production
// (LUMO review finding).
if (import.meta.env.DEV) window.__debugHandleFiles = (fileList) => handleFiles(fileList); // dev-only hook for tools/debug_*.mjs scripts

// Built-in example bundles, served as static assets from public/examples/
// (see index.html's own data-url/data-filename attributes) - lets a user
// try the app without having a .tulips3dweb of their own yet.
//
// Downloaded bytes are kept in-memory per data-url (Ben: switching
// resolution/example and then back to a big one shouldn't re-download it)
// for the lifetime of the page - a reload still re-fetches, same as any
// normal browser cache. Caching the raw bytes (not the parsed bundle
// returned by loadBundle) keeps this low-risk: handleFiles/loadBundle run
// exactly as before on every click, just skipping the network fetch when
// cached, so there's no risk of two loads sharing mutable parsed state.
// Memory cost is the tradeoff: every distinct example resolution the user
// has ever clicked this session stays resident (up to ~570MB each for the
// "High" tier) - acceptable since this only grows from the user's own
// deliberate clicks, never automatically.
const bundleByteCache = new Map();

function setupStandardBundleButtons() {
  for (const btn of document.querySelectorAll("#standard-bundles button[data-url]")) {
    const label = btn.querySelector(".btn-label");
    const fill = btn.querySelector(".btn-progress-fill");
    const originalText = label.textContent;
    const setFill = (pct) => { fill.style.width = `${Math.min(Math.max(pct, 0), 100)}%`; };

    btn.addEventListener("click", async () => {
      // Disable every bundle button (not just this one) immediately, so a
      // second click elsewhere can't start its own concurrent download
      // while this one is still fetching/unpacking (see loadGeneration's
      // doc comment for the state-corruption risk that would otherwise
      // follow) - re-enabled in this handler's own finally below,
      // regardless of how it ends (success, error, or abandoned below).
      setBundleLoadingUIEnabled(false);
      // Captured BEFORE the download starts (unlike handleFiles' own
      // myGeneration, captured only once the download has already
      // finished) - this is the one load-generation token that actually
      // spans the whole fetch, so btnReload bumping loadGeneration mid-
      // download is visible to the checks below, not just to a check
      // that only runs after the download is already done.
      const myGeneration = ++loadGeneration;
      setFill(0);
      try {
        const url = btn.dataset.url;
        let bytes = bundleByteCache.get(url);
        if (!bytes) {
          const res = await fetch(`${import.meta.env.BASE_URL}${url}`);
          if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);

          // Some of these bundles are hundreds of MB (the binary example is
          // ~500MB) - stream the body manually so real download progress
          // can be shown instead of a button that just sits on "Loading…"
          // for however long the transfer takes. The download is the one
          // phase that's actually visible mid-flight: unzipping data.bin
          // and building the scene afterwards are CPU-bound synchronous
          // work that blocks the main thread solid (confirmed: even a
          // tight setInterval poll can't get a single tick in during the
          // ~1-1.5s unzip of a 570MB payload), so there's no point trying
          // to animate a sub-progress bar through that part - it would
          // never get painted. "Unpacking…" just communicates that the
          // (real, unavoidable) pause after 100% download is expected.
          //
          // Chunks are merged into one plain Uint8Array, NOT a Blob/File -
          // confirmed Chrome throws NotReadableError reading back a Blob's
          // own .arrayBuffer() once it's hundreds of MB (reproduced in
          // isolation: fails purely on total size, even for a single
          // contiguous piece, not on chunk count) - see handleFiles' own
          // comment on the { name, bytes } shape this produces.
          const total = Number(res.headers.get("content-length")) || 0;
          const reader = res.body.getReader();
          const chunks = [];
          let received = 0;
          for (;;) {
            // btnReload (or a different button/file winning the race at
            // handleFiles' own isLoadingBundle guard) invalidated this
            // attempt mid-download - stop pulling more chunks and bail
            // out without ever reaching handleFiles, rather than finish
            // downloading hundreds of MB just to throw them away one
            // line later.
            if (myGeneration !== loadGeneration) { reader.cancel().catch(() => {}); return; }
            const { done, value } = await reader.read();
            if (done) break;
            chunks.push(value);
            received += value.length;
            if (total) {
              const frac = received / total;
              setFill(frac * 100);
              label.textContent = `Downloading… ${Math.round(frac * 100)}%`;
            } else {
              label.textContent = `Downloading… ${(received / 1e6).toFixed(0)} MB`;
            }
          }
          bytes = new Uint8Array(received);
          let offset = 0;
          for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
          bundleByteCache.set(url, bytes);
        }
        // Same staleness check as inside the download loop above, for the
        // already-cached (no loop at all) path, and as a final check for
        // the just-downloaded path too.
        if (myGeneration !== loadGeneration) return;

        setFill(100);
        label.textContent = "Unpacking…";
        await handleFiles([{ name: btn.dataset.filename, _tulipsBytes: bytes }], myGeneration);
      } catch (err) {
        console.error("[standard bundle] failed to load:", err);
        alert(`Failed to load example: ${err.message}`);
      } finally {
        btn.disabled = false;
        label.textContent = originalText;
        setFill(0);
        setBundleLoadingUIEnabled(true);
      }
    });
  }
}

// A real uploaded File (drag/drop or <input type=file>, backed by the
// actual file on disk - NOT the in-memory synthetic Blob the standard-
// bundle downloader avoids, see setupStandardBundleButtons' own comment
// on "hundreds of MB") is still subject to a separate, much higher
// Chromium Blob-read limit: confirmed directly (see the .tulips3dweb-
// too-large investigation) that a real 7.4 GB File upload fails with
// `NotReadableError: The requested file could not be read, typically
// due to permission problems...` when JSZip.loadAsync(file) tries to
// read it, while a real 546-571 MB File upload works fine - a genuine
// browser limitation (reading a Blob/File back via .arrayBuffer() once
// it's multiple GB), not anything this app's own code can work around
// without a from-scratch streaming zip reader. 2 GiB is a conservative
// line comfortably above every dataset that has ever loaded
// successfully and comfortably below the one that's failed, used here
// to warn BEFORE wasting time on an attempt already known to fail, with
// a clear explanation instead of that cryptic "permission problems"
// wording - see the catch block below for the same message as a
// fallback in case a file slips past this check.
const LARGE_FILE_WARNING_BYTES = 2 * 1024 ** 3;

function tooLargeForBrowserMessage(name, sizeBytes) {
  const gb = (sizeBytes / 1024 ** 3).toFixed(1);
  return (
    `"${name}" is ${gb} GB, which is too large for the browser to open.\n\n` +
    `Browsers (Chrome included) cannot reliably read a file this big through the File/Blob API, no matter how it's compressed - this is a browser limitation, not something this app can work around client-side.\n\n` +
    `Fix: re-prep this dataset at a lower t_resolution (e.g. t1000, the standard used for every other example in this project) instead of the full native MESA model count. That should bring the bundle down to well under 1 GB - see the DataPrepTulips3D tutorial's section on choosing t_resolution.`
  );
}

// externalGeneration: passed by setupStandardBundleButtons, which already
// captured its OWN loadGeneration token before starting its (possibly
// long) download - using that one here instead of bumping a fresh one
// means a btnReload click mid-download is still honored below, even
// though the download itself happened entirely before this call. Omitted
// (and bumped fresh here instead) for the drag/drop and <input type=file>
// callers, whose whole load - unlike the button path - happens entirely
// inside this function with no separate pre-call phase to go stale during.
async function handleFiles(fileList, externalGeneration) {
  const files = Array.from(fileList).filter((f) => f.name.endsWith(".tulips3dweb"));
  if (files.length === 0) return;

  // Bail out (rather than overlap) if a previous call is still in flight -
  // UI-level disabling (setBundleLoadingUIEnabled) should normally prevent
  // this from even being reachable, but drag/drop isn't gated by `disabled`
  // the way the file input and buttons are, so this is the real guard.
  if (isLoadingBundle) {
    console.warn("[handleFiles] ignoring: a bundle load is already in progress");
    return;
  }
  isLoadingBundle = true;
  setBundleLoadingUIEnabled(false);
  const myGeneration = externalGeneration ?? ++loadGeneration;

  try {
  for (const f of files) {
    if (typeof f.size === "number" && f.size > LARGE_FILE_WARNING_BYTES) {
      alert(tooLargeForBrowserMessage(f.name, f.size));
      return;
    }
  }
  if (files.length > 2) {
    alert(`${files.length} files dropped, but only the first 2 are used (TULIPS-3D-WEB shows at most one star, or a binary's two stars, per bundle).`);
  }
  // Accepts real File objects (drag/drop, <input type=file>) as before, or
  // a plain { name, _tulipsBytes: Uint8Array } produced by the example-
  // bundle downloader (see setupStandardBundleButtons) - that path
  // deliberately never wraps the downloaded bytes in a Blob/File at all,
  // since Chrome throws a NotReadableError reading a Blob's own
  // .arrayBuffer() back once it's hundreds of MB (confirmed: fails purely
  // on size, not chunk count, even for a single contiguous piece - a real
  // Chromium Blob-storage limitation, not anything specific to this app).
  // NOTE: deliberately NOT named `.bytes` - Blob/File instances already
  // have their own native `.bytes()` method in modern Chrome, so an
  // `f.bytes ?? f` check would silently grab that unrelated function off
  // a real uploaded File instead of falling through to the File itself.
  const bundleSources = files.map((f) => f._tulipsBytes ?? f);

  if (!luts) {
    luts = await loadColorLuts();
    drawTeffColorbar(teffColorbar, luts);
  }

  // Load before touching any UI state (Ben's LUMO review: a bad/corrupt
  // bundle used to throw AFTER the dropzone was already hidden and the
  // (still-empty) viewer shown, stranding the user looking at a broken
  // viewer with no star loaded and no visible error at all) - on failure,
  // alert() + bail out here, leaving the dropzone exactly as it was.
  animationPaused = true;
  let loaded;
  try {
    loaded = await Promise.all(bundleSources.slice(0, 2).map(loadBundle));
  } catch (err) {
    console.error("[handleFiles] failed to load bundle:", err);
    // Fallback for the same too-large-for-the-browser failure the size
    // check above already tries to catch before this point - belt and
    // suspenders in case a file's .size was somehow unavailable/wrong,
    // or a future caller bypasses that check (see LARGE_FILE_WARNING_BYTES'
    // own comment for the full explanation of this specific error).
    if (err.name === "NotReadableError") {
      const f = files.find((f) => typeof f.size === "number");
      alert(f ? tooLargeForBrowserMessage(f.name, f.size) : `Failed to load file: the browser couldn't read it, most likely because it's too large (multi-GB .tulips3dweb files are known to fail here - try re-prepping at a lower t_resolution).`);
    } else {
      alert(`Failed to load file: ${err.message}`);
    }
    return;
  } finally {
    animationPaused = false;
  }
  // A newer load (another button/file, or btnReload bumping loadGeneration)
  // started while the above was downloading/unpacking - discard this one
  // silently rather than clobbering whatever that newer call already did.
  if (myGeneration !== loadGeneration) return;
  rawBundles = loaded;
  if (import.meta.env.DEV) window.__debugRawBundles = rawBundles; // dev-only hook for tools/debug_*.mjs

  dropzone.classList.add("hidden");
  viewerEl.classList.remove("hidden");

  if (!rig) {
    rig = createSceneRig(canvasContainer);
    if (import.meta.env.DEV) window.__debugRig = rig; // dev-only hook for tools/debug_*.mjs scripts
    rig.scene.add(new THREE.PointLight(0xffffff, 0.3, 0, 2));
    labelLayer = document.createElement("div");
    labelLayer.id = "label-layer";
    canvasContainer.appendChild(labelLayer);
    animate();
  }

  // A genuinely new dataset gets the default canned initial camera angle
  // again (see fitCameraToScene's own comment) - a later Time Scale
  // switch on the SAME dataset does NOT reset this (see
  // applyTimeScaleSelection), matching the Profile<->Binary mode-switch
  // policy of only ever re-picking the distance once an angle exists.
  hasFitOnce = false;
  // Binary-capable either from two uploaded files (legacy per-star
  // bundles), or from ONE combined bundle that already contains both
  // stars itself (Ben: "if it is a binary, just bundle the two stars
  // into one tulips3dweb bundle since the user can now switch between
  // Profile and Binary view") - `.isBinary` only exists on a combined
  // (format_version >= 2) loadBundle() result, so this is false/absent
  // (not just falsy by coincidence) for every legacy single-file case,
  // preserving that path's exact old behaviour.
  // A single-file, non-binary-shaped bundle can still be binary-capable:
  // one real star plus a MESA point-mass companion (point_mass_index) -
  // DataPrepTulips3D exports this as a single-star-shaped bundle (there's
  // only one real star's data to export), but the one real star's own
  // leaf manifest still carries point_mass_index (baked unconditionally
  // by web_export._collect_leaf) saying which star number has no real
  // model - see getPointMassIndex and buildViews's own point-mass branch.
  pointMassCompanionIndex = files.length === 1 && !rawBundles[0].isBinary ? getPointMassIndex(rawBundles[0]) : 0;
  isBinaryCapable = files.length === 2 || (files.length === 1 && !!rawBundles[0].isBinary) || pointMassCompanionIndex !== 0;

  // Only a combined bundle (Ben: "bundle the linear, log_to_end and
  // model_number data ... into one tulips3dweb bundle and give the user
  // ... the choice") can have more than one time_scale_type to choose
  // between - a legacy (format_version 1) bundle always has exactly one,
  // its own top-level manifest.time_scale_type. Either way, show the
  // section: with a real choice, the dropdown; with just the one, a
  // plain label in its place saying which time scale is actually loaded
  // (Ben: "could you mention which time scale is present and loaded from
  // the data?") rather than hiding the section with no indication at all.
  const combined = rawBundles.find((b) => b.isCombined);
  // A legacy (format_version 1) load can be ONE file, or TWO separate
  // per-star files (rawBundles.length === 2, see resolveBundle's binary
  // branch below) - each star's own bundle carries its own
  // manifest.time_scale_type independently, with nothing enforcing they
  // match. Dedupe via Set so the common (matching, or single-file) case
  // still shows just the one type; a genuine mismatch shows both rather
  // than silently reporting only rawBundles[0]'s (star 1's) value while
  // star 2 might actually be a different time_scale_type entirely.
  const availableTimeScaleTypes = combined
    ? combined.timeScaleTypes
    : [...new Set(rawBundles.map((b) => b.manifest.time_scale_type))];
  // Only a combined bundle's dropdown is ever actually selectable
  // (resolveBundle ignores timeScaleSelect.value entirely for a non-
  // combined bundle) - a legacy load always shows the label, even in the
  // 2-distinct-types mismatch case above, since there's no real menu of
  // options to switch between.
  const hasTimeScaleChoice = !!combined && availableTimeScaleTypes.length > 1;
  timeScaleSection.classList.remove("hidden");
  timeScaleSelect.classList.toggle("hidden", !hasTimeScaleChoice);
  timeScaleLabel.classList.toggle("hidden", hasTimeScaleChoice);
  if (hasTimeScaleChoice) {
    if (!availableTimeScaleTypes.includes(timeScaleSelect.value)) {
      timeScaleSelect.value = availableTimeScaleTypes.includes("log_to_end") ? "log_to_end" : availableTimeScaleTypes[0];
    }
  } else {
    if (combined) timeScaleSelect.value = availableTimeScaleTypes[0];
    timeScaleLabel.textContent = availableTimeScaleTypes.map(timeScaleDisplayName).join(" / ");
  }

  applyTimeScaleSelection(false);
  } finally {
    isLoadingBundle = false;
    setBundleLoadingUIEnabled(true);
  }
}

/** Reads a raw (unresolved) loadBundle() result's own point_mass_index -
 * 0 (no point mass) or the star NUMBER (1 or 2) that has no real stellar
 * model. web_export._collect_leaf bakes this onto EVERY leaf manifest
 * unconditionally (defaulting to 0), and it's a run-wide scalar (constant
 * across every time_scale_type - see mesa_data_interp.py's own
 * point_mass_index detection), so this is always present and any single
 * variant/time_scale_type answers it identically - no need to resolve
 * against whatever the Time Scale dropdown currently says. */
function getPointMassIndex(raw) {
  if (!raw) return 0;
  if (raw.isCombined) {
    const ts = raw.timeScaleTypes[0];
    const variant = raw.manifest.variants[ts];
    const leaf = raw.isBinary ? variant.star1 : variant;
    return leaf.point_mass_index ?? 0;
  }
  return raw.manifest.point_mass_index ?? 0;
}

/** The exact same display text #time-scale-select's own <option> shows
 * for a given time_scale_type value - reused for #time-scale-label so the
 * two never drift apart. Falls back to the raw value itself if it's ever
 * something the static <option> list doesn't know about. */
function timeScaleDisplayName(ts) {
  return timeScaleSelect.querySelector(`option[value="${ts}"]`)?.textContent ?? ts;
}

/** Resolves one raw loadBundle() result down to the plain
 * { manifest, getArray, getDataT } shape every view class expects - a
 * combined bundle needs an explicit (time_scale_type, star) selection
 * via its own getVariant(); a legacy bundle already IS that shape, so is
 * returned unchanged (starNr is meaningless for it). */
function resolveBundle(raw, starNr) {
  return raw.isCombined ? raw.getVariant(timeScaleSelect.value, starNr) : raw;
}

/** Same idea as resolveBundle, but ALWAYS at the "model_number"
 * time_scale_type (falling back to whichever variant IS available if
 * that one isn't) regardless of timeScaleSelect.value - see
 * diagramBundle1/diagramBundle2's own doc comment for why. */
function resolveDiagramBundle(raw, starNr) {
  if (!raw.isCombined) return raw; // only one variant exists at all - nothing to pin
  const ts = raw.timeScaleTypes.includes("model_number") ? "model_number" : raw.timeScaleTypes[0];
  return raw.getVariant(ts, starNr);
}

/** Shared star1/star2-from-rawBundles resolution logic - which of
 * rawBundles[0]/[1] is star 1 vs star 2 (or whether there's a second
 * real star at all) depends only on isBinaryCapable/rawBundles.length/
 * binary_nr, never on which `resolverFn` (resolveBundle or
 * resolveDiagramBundle) is used to actually read each one's data out -
 * so both applyTimeScaleSelection's own b1/b2 (follows the Time Scale
 * dropdown) and its diagramBundle1/diagramBundle2 (pinned - see that
 * pair's own doc comment) run this exact same branching, just with a
 * different resolver. */
function resolveStarPair(resolverFn) {
  let x1, x2 = null;
  if (isBinaryCapable) {
    if (rawBundles.length === 2) {
      // Two separate (legacy) files: figure out which is star1 vs star2
      // via binary_nr if present, else fall back to upload order.
      const resolvedA = resolverFn(rawBundles[0], 1);
      const resolvedB = resolverFn(rawBundles[1], 2);
      [x1, x2] = resolvedA.manifest.binary_nr === 2
        ? [resolverFn(rawBundles[1], 1), resolverFn(rawBundles[0], 2)]
        : [resolvedA, resolvedB];
    } else if (rawBundles[0].isBinary) {
      // One combined binary bundle, both real stars: both come from the
      // SAME raw bundle, just resolved with a different starNr.
      x1 = resolverFn(rawBundles[0], 1);
      x2 = resolverFn(rawBundles[0], 2);
    } else {
      // One real star plus a MESA point-mass companion
      // (pointMassCompanionIndex !== 0) - there is no second real bundle
      // to resolve at all; x2 stays null and BinaryView synthesizes the
      // companion itself from this one real star's own data (see
      // buildViews's own point-mass branch).
      x1 = resolverFn(rawBundles[0], 1);
    }
  } else {
    x1 = resolverFn(rawBundles[0], 1);
  }
  return [x1, x2];
}

/** Re-resolves `rawBundles` for whatever the Time Scale dropdown
 * currently says (or, for a legacy bundle, just resolves it as-is) and
 * (re)builds the views from scratch - shared by a fresh file load
 * (`preserveMode=false`, so a binary-capable load defaults to showing
 * Binary first same as always) and the Time Scale dropdown's own change
 * handler (`preserveMode=true`, so switching time_scale_type on an
 * already-loaded dataset doesn't unexpectedly flip the user from
 * whichever view they were already looking at). Also re-resolves
 * diagramBundle1/diagramBundle2 (always "model_number", independent of
 * the dropdown - see their own doc comment) so the sidebar diagrams stay
 * pinned even though the 3D view's own b1/b2 just changed. */
function applyTimeScaleSelection(preserveMode) {
  if (rawBundles.length === 0) return;

  stopPlayback();
  profileView?.dispose(); profileView = null;
  binaryView?.dispose(); binaryView = null;
  labelLayer.innerHTML = "";

  const [b1, b2] = resolveStarPair(resolveBundle);
  [diagramBundle1, diagramBundle2] = resolveStarPair(resolveDiagramBundle);

  buildViews(b1, b2, preserveMode, pointMassCompanionIndex);
}

/** Feeds the HR diagram the whole dataset's logTeff/log_L time series
 * straight off the resolved bundle(s) - independent of which VIEW
 * (Profile/Binary) is currently active, since both read off the exact
 * same b1/b2 (see buildViews below), so the HR diagram doesn't need its
 * own mode-awareness at all. log_L is a newer, opportunistic data_t key
 * (see hrDiagram.js's own docstring) - older bundles won't have it, so
 * the whole sidebar section is hidden rather than shown empty/broken. */
function updateHRTracks(b1, b2) {
  const tracks = b2
    ? [
        { logTeff: b1.getDataT("logTeff"), logL: b1.getDataT("log_L"), color: HR_COLOR_M1, label: "M1" },
        { logTeff: b2.getDataT("logTeff"), logL: b2.getDataT("log_L"), color: HR_COLOR_M2, label: "M2" },
      ]
    : [{ logTeff: b1.getDataT("logTeff"), logL: b1.getDataT("log_L"), color: HR_COLOR_SINGLE, label: null }];
  const hasData = hrDiagram.setTracks(tracks);
  hrDiagramSection.classList.toggle("hidden", !hasData);
}

// log_center_T/log_center_Rho are the preferred, more readable spelling;
// some older MESA run directories only exported the abbreviated
// log_cntr_T/log_cntr_Rho for the exact same quantity - mirrors
// mesa_data_interp.py's own fallback for classify_core_burning (see
// core_burning.py's docstring).
function getLogCenterT(b) { return b.getDataT("log_center_T") ?? b.getDataT("log_cntr_T"); }
function getLogCenterRho(b) { return b.getDataT("log_center_Rho") ?? b.getDataT("log_cntr_Rho"); }

/** Feeds the core-burning (TRho) diagram the whole dataset's
 * log_center_T/log_center_Rho time series - same independence from the
 * active Profile/Binary view, and same graceful-hide-if-missing policy,
 * as updateHRTracks right above. */
function updateCoreBurningTracks(b1, b2) {
  const tracks = b2
    ? [
        { logRho: getLogCenterRho(b1), logT: getLogCenterT(b1), color: HR_COLOR_M1, label: "M1" },
        { logRho: getLogCenterRho(b2), logT: getLogCenterT(b2), color: HR_COLOR_M2, label: "M2" },
      ]
    : [{ logRho: getLogCenterRho(b1), logT: getLogCenterT(b1), color: HR_COLOR_SINGLE, label: null }];
  const hasData = coreBurningDiagram.setTracks(tracks);
  coreBurningSection.classList.toggle("hidden", !hasData);
}

/** Feeds the mass-transfer-rate-vs-time diagram the whole dataset's
 * log_abs_mdot time series - same independence from the active Profile/
 * Binary view, and same graceful-hide-if-missing policy, as
 * updateHRTracks/updateCoreBurningTracks above, EXCEPT this diagram is
 * binary-only: log_abs_mdot also exists for a single star (ordinary
 * stellar-wind mass loss) but a mass-TRANSFER-rate diagram has no
 * meaning without a companion to transfer to/from, so it's hidden
 * unconditionally whenever there's no second star, regardless of
 * whether that column happens to be present. Unlike HR/core-burning (one
 * value plotted against another), log_abs_mdot is plotted against frame
 * index directly, so M1/M2 are genuinely different curves here (donor
 * and accretor generally have different instantaneous mass-loss/gain
 * magnitudes), not just two labels on what would otherwise be the exact
 * same line. */
function updateMassTransferTracks(b1, b2, pointMassIndex = 0) {
  if (!b2 && pointMassIndex === 0) {
    massTransferDiagramSection.classList.add("hidden");
    return;
  }
  // log_abs_mdot is one of the universal (not actually star-specific)
  // data_t fields duplicated onto both real stars' own dicts (see
  // binaryView.js's own sharedBundle doc) - for a point-mass companion
  // there's only the one real bundle to read it off at all, so a single
  // track is shown instead of two, labelled by whichever star number is
  // actually real (point_mass_index names the OTHER one).
  const tracks = b2
    ? [
        { mdot: b1.getDataT("log_abs_mdot"), color: HR_COLOR_M1, label: "M1" },
        { mdot: b2.getDataT("log_abs_mdot"), color: HR_COLOR_M2, label: "M2" },
      ]
    : [{ mdot: b1.getDataT("log_abs_mdot"), color: HR_COLOR_SINGLE, label: pointMassIndex === 1 ? "M2" : "M1" }];
  const hasData = massTransferDiagram.setTracks(tracks);
  massTransferDiagramSection.classList.toggle("hidden", !hasData);
}

/** Feeds the rotation-rate-vs-time diagram the whole dataset's omega_surf
 * (each star's own MESA surface angular velocity, rad/s - absent entirely
 * for a run without rotation physics, same omega_surf column
 * binaryView.js's own rotation arrows read) plus the binary's orbital
 * angular velocity, 2*pi/(period_days*86400) - a plain Keplerian
 * circular-orbit rate, not dependent on omega_surf/rotation_flag at all,
 * so it's always derivable for a binary (see binaryView.js's own
 * _omegaOrbNormalized comment). Binary-only, same as
 * updateMassTransferTracks right above and for the same reason: a
 * rotation-vs-ORBIT comparison has no meaning without an orbit. */
function updateRotationTracks(b1, b2, pointMassIndex = 0) {
  if (!b2 && pointMassIndex === 0) {
    rotationDiagramSection.classList.add("hidden");
    return;
  }
  const periodDays = b1.getDataT("period_days");
  const omegaOrb = periodDays ? Array.from(periodDays, (p) => (2 * Math.PI) / (p * 86400)) : null;
  // A point-mass companion has no rotation data of its own at all (no
  // omega_surf column - it's not a real stellar model) - just the one
  // real star's own spin vs. the orbit, same labelling convention as
  // updateMassTransferTracks right above.
  const tracks = b2
    ? [
        { omega: b1.getDataT("omega_surf"), color: HR_COLOR_M1, label: "M1" },
        { omega: b2.getDataT("omega_surf"), color: HR_COLOR_M2, label: "M2" },
        { omega: omegaOrb, color: ROTATION_COLOR_ORBITAL, label: "Orbit" },
      ]
    : [
        { omega: b1.getDataT("omega_surf"), color: HR_COLOR_SINGLE, label: pointMassIndex === 1 ? "M2" : "M1" },
        { omega: omegaOrb, color: ROTATION_COLOR_ORBITAL, label: "Orbit" },
      ];
  const hasData = rotationDiagram.setTracks(tracks);
  rotationDiagramSection.classList.toggle("hidden", !hasData);
}

/** This mesh slot's (1 or 2) own Schwarzschild radius (Rsun), across
 * EVERY frame - see pointMassRadiusRsun's own docstring (binaryView.js)
 * for the physics; `bundle` is always diagramBundle1 in practice (the
 * one real star's own bundle still carries star_${slotNr}_mass for
 * BOTH slots - see BinaryView's own sharedBundle doc), never a bundle
 * that's itself the point mass (there isn't one). */
function schwarzschildRadiusSeries(bundle, slotNr) {
  const tRes = bundle.manifest.t_resolution;
  const out = new Float32Array(tRes);
  for (let f = 0; f < tRes; f++) out[f] = pointMassRadiusRsun(bundle, slotNr, f);
  return out;
}

/** Feeds the radius-vs-time diagram (Ben: "add another diagram on the
 * right that shows the radius (using the radius set in the profile
 * view) of the stars as a function of frame; in the binary view just
 * Rsun" - later: "always use the Model Number data"). Like the other
 * four diagrams, this reads diagramBundle1/diagramBundle2 (pinned to
 * "model_number", not whatever the 3D view's own Time Scale dropdown
 * says), but UNLIKE them it isn't built once per load in buildViews -
 * its Y-UNIT still depends on the CURRENTLY ACTIVE mode (Profile mode
 * shows whatever the pie's own outer edge currently renders as,
 * following the Radial Scale dropdown; Binary mode always shows true
 * physical Rsun, the same quantity BinaryView itself always renders
 * stars at - it has no Radial Scale control at all), so this needs
 * re-running from several different places (every mode switch, every
 * Radial Scale change, not just on load) that don't all have a
 * diagramBundle1/2 pair of their own handy - reads module state
 * directly instead of taking parameters, for that reason. */
function updateRadiusTracks() {
  if (mode === "profile" && profileView) {
    radiusDiagram.setYAxisLabel(RADIUS_Y_AXIS_LATEX[radialScaleSelect.value] ?? RADIUS_Y_AXIS_LATEX.RSUN);
    const tracks = diagramBundle2
      ? [
          { radius: outerRadiusSeriesForBundle(diagramBundle1, radialScaleSelect.value), color: HR_COLOR_M1, label: "M1" },
          { radius: outerRadiusSeriesForBundle(diagramBundle2, radialScaleSelect.value), color: HR_COLOR_M2, label: "M2" },
        ]
      : [{ radius: outerRadiusSeriesForBundle(diagramBundle1, radialScaleSelect.value), color: HR_COLOR_SINGLE, label: pointMassCompanionIndex === 1 ? "M2" : "M1" }];
    const hasData = radiusDiagram.setTracks(tracks);
    radiusDiagramSection.classList.toggle("hidden", !hasData);
  } else if (mode === "binary" && binaryView) {
    radiusDiagram.setYAxisLabel(RADIUS_Y_AXIS_LATEX.RSUN);
    // A point-mass slot has no bundle of its own at all - its radius
    // comes from diagramBundle1 (the one real star) regardless of
    // which slot NUMBER that real star actually is.
    const radiusSlot = (slotNr) => slotNr === pointMassCompanionIndex
      ? schwarzschildRadiusSeries(diagramBundle1, slotNr)
      : outerRadiusSeriesForBundle(slotNr === 1 ? diagramBundle1 : diagramBundle2, "RSUN");
    const tracks = [
      { radius: radiusSlot(1), color: HR_COLOR_M1, label: "M1" },
      { radius: radiusSlot(2), color: HR_COLOR_M2, label: "M2" },
    ];
    const hasData = radiusDiagram.setTracks(tracks);
    radiusDiagramSection.classList.toggle("hidden", !hasData);
  } else {
    radiusDiagramSection.classList.add("hidden");
  }
}

/** Shows the "MESA Profile" panel's Rotation Arrow toggle only for a
 * dataset that actually has omega_surf (same presence check
 * ProfileView/BinaryView already use to decide whether to build an
 * arrow mesh at all - see profileView.js's/binaryView.js's own
 * omegaSurf fields) - Ben: "In the profile view, only show the option
 * Rotation Arrow if there is rotation data". For a binary's side-by-
 * side Profile mode (BinaryProfileView, isBinary === true), either
 * star having the column is enough to show the one shared toggle,
 * matching setShowArrow's own fan-out to both pv1/pv2. If a dataset
 * without rotation data is loaded while the toggle happened to be left
 * checked from a previous (rotating) dataset, force it back off too -
 * otherwise the checkbox would show "checked" for a control that's now
 * hidden and silently does nothing. */
function updateRotationArrowVisibility(pv) {
  const hasRotation = pv.isBinary ? !!(pv.pv1.omegaSurf || pv.pv2.omegaSurf) : !!pv.omegaSurf;
  rotationArrowSection.classList.toggle("hidden", !hasRotation);
  if (!hasRotation && showRotationArrow.checked) {
    showRotationArrow.checked = false;
    pv.setShowArrow(false);
  }
}

/** Constructs ProfileView/BinaryView/BinaryProfileView from already-
 * resolved bundle(s) (see applyTimeScaleSelection) - b2 is non-null only
 * for a genuine two-real-star binary; null for both a plain single star
 * (pointMassIndex also 0) and a real star plus a MESA point-mass
 * companion (pointMassIndex 1 or 2, distinguishing the two). */
/** Syncs a freshly constructed ProfileView/BinaryProfileView's own
 * defaults into the sidebar controls that display/drive it - profile-
 * select is rebuilt from scratch right before this by populateProfileDropdown
 * so it can't go stale on its own, but radial-scale-select is a fixed,
 * never-rebuilt set of options whose displayed value otherwise silently
 * survives from whatever a previous dataset left it at while a fresh
 * view always starts at its own hardcoded "MASS" default - that mismatch
 * was a real reported bug (dropdown reads "Enclosed Mass" for a brand
 * new load, but the star actually renders in Rsun mode until the user
 * re-picks it). Shared by all three buildViews() branches (single star,
 * two-real-star binary, point-mass), which previously repeated this
 * identically. */
function syncProfileControlsToView(pv) {
  profileSelect.value = pv.colorMode;
  updateProfileColorLegend(profileColorLegend, pv.colorMode, luts, pv);
  updateRotationArrowVisibility(pv);
  radialScaleSelect.value = "MASS";
  pv.setRadialMode("MASS");
  pv.setShowRadiusAxis(showRadiusAxis.checked);
}

/** Syncs a freshly constructed BinaryView to whatever every binary-only
 * sidebar checkbox already displays - each one defaults internally to
 * its own hardcoded value regardless of what the checkbox currently
 * shows (which, like radial-scale-select above, can be left toggled
 * from a previous load in the same page session). Without this, a
 * freshly built BinaryView would silently mismatch the sidebar until the
 * user re-touched each checkbox - a real reported bug for the Roche-lobe
 * droplets case ("Default the Solid Droplets are ticked, but do not
 * show") that would otherwise recur for every other toggle here too.
 * Shared by both buildViews() branches that construct a BinaryView
 * (two-real-star binary and point-mass), which previously repeated this
 * identically. */
function applyBinaryViewToggleState(view) {
  view.setRocheLobesVisible(showRochelobes.checked);
  view.setRocheLobeDroplets(showRochelobeDroplets.checked);
  view.setShowPotentialGrid(showPotentialGrid.checked);
  view.setPotentialSurfaceWireframe(potentialGridWireframe.checked);
  view.setDonorAccretorLineVisible(showDonorAccretorLine.checked);
  view.setMassTransferParticlesVisible(showMassTransferParticles.checked);
  view.setShowOrigin(showOrigin.checked);
  view.setShowOrbitPaths(showOrbitPaths.checked);
  view.setShowLPoints(showLPoints.checked);
  view.setShowRotationArrows(showRotationArrows.checked);
  view.setShowRadiusAxes(showRadiusAxes.checked);
  view.setRotateAroundCM(rotateAroundCM.checked);
}

function buildViews(b1, b2, preserveMode, pointMassIndex = 0) {
  const binaryCapableHere = !!b2 || pointMassIndex !== 0;
  mode = preserveMode ? mode : (binaryCapableHere ? "binary" : "profile");
  modeBinaryBtn.disabled = !binaryCapableHere;
  // The M1/M2 label toggle is shared between BinaryView and
  // BinaryProfileView's own label sets (see makeStarLabelsFor/
  // updateLabelPositions), so - unlike the rest of #binary-controls -
  // it needs to stay reachable in BOTH modes, not just Binary mode
  // (Ben: "the M1 and M2 labels can not be turned on/off in the profile
  // view" - the checkbox existed and already worked, it just lived
  // inside the Binary-mode-only sidebar section). Only a real two-star
  // binary (b2 truthy) ever has a BinaryProfileView label set at all
  // (see buildViews's own b2 branch below) - a point-mass companion's
  // Profile mode is just the one real star with no M1/M2 distinction to
  // label, so the section stays hidden there, same as for a plain
  // single star.
  starLabelsSection.classList.toggle("hidden", !b2);
  // diagramBundle1/diagramBundle2 (NOT this function's own b1/b2 - see
  // their own doc comment), so these five sidebar diagrams stay pinned
  // to "model_number" regardless of whichever time_scale_type the 3D
  // view itself is currently showing.
  updateHRTracks(diagramBundle1, diagramBundle2);
  updateCoreBurningTracks(diagramBundle1, diagramBundle2);
  updateMassTransferTracks(diagramBundle1, diagramBundle2, pointMassIndex);
  updateRotationTracks(diagramBundle1, diagramBundle2, pointMassIndex);

  if (!binaryCapableHere) {
    profileView = new ProfileView(rig.scene, b1, luts);
    if (import.meta.env.DEV) window.__debugProfileView = profileView; // dev-only hook for tools/debug_*.mjs
    populateProfileDropdown(profileView);
    syncProfileControlsToView(profileView);
    setTimeRange(b1.manifest.t_resolution);
  } else if (b2) {
    binaryView = new BinaryView(rig.scene, b1, b2, luts);
    if (import.meta.env.DEV) window.__debugBinaryView = binaryView; // dev-only hook for tools/debug_*.mjs scripts
    applyBinaryViewToggleState(binaryView);
    makeStarLabelsFor(binaryView);
    makeMarkerLabelsFor(binaryView);

    // A binary dataset also gets its own "Profile" mode: a wedge per
    // star, side by side, sharing one MESA Profile/Radial Scale
    // selection (Ben: "When the profile view is active for the binary
    // I want a wedge shown for each star... that evolve next to each
    // other and showing the same mesa profile"). Built eagerly here
    // (not lazily on first switch to Profile mode) so switching between
    // the two is instant and both share the exact same loaded bundles.
    profileView = new BinaryProfileView(rig.scene, b1, b2, luts);
    if (import.meta.env.DEV) window.__debugProfileView = profileView; // dev-only hook for tools/debug_*.mjs
    populateProfileDropdown(profileView);
    syncProfileControlsToView(profileView);
    makeStarLabelsFor(profileView);

    setTimeRange(b1.manifest.t_resolution);
  } else {
    // One real star (b1) plus a MESA point-mass companion
    // (pointMassIndex !== 0, b2 null) - Ben: "make the webapp understand
    // one real star + one point mass and still show something sensible
    // in Binary mode". Profile mode is just this one real star's own
    // internal structure (a plain ProfileView, not a two-wedge
    // BinaryProfileView - there's no second wedge's worth of profile
    // data to show at all for a point mass); Binary mode shows the whole
    // system, with the companion rendered as a grey sphere sized to its
    // own current Schwarzschild radius (see binaryView.js's own
    // _makePointMassMesh/_pointMassRadiusRsun).
    profileView = new ProfileView(rig.scene, b1, luts);
    if (import.meta.env.DEV) window.__debugProfileView = profileView; // dev-only hook for tools/debug_*.mjs
    populateProfileDropdown(profileView);
    syncProfileControlsToView(profileView);

    // pointMassIndex names which SLOT (1 or 2) has no real model - the
    // one real bundle b1 is passed in whichever OTHER slot it actually
    // belongs to, null in its own (see BinaryView's own docstring for why
    // this is enough: b1 alone carries every run-wide quantity regardless
    // of which slot it sits in).
    binaryView = new BinaryView(
      rig.scene,
      pointMassIndex === 1 ? null : b1,
      pointMassIndex === 2 ? null : b1,
      luts,
      pointMassIndex
    );
    if (import.meta.env.DEV) window.__debugBinaryView = binaryView; // dev-only hook for tools/debug_*.mjs scripts
    applyBinaryViewToggleState(binaryView);
    makeStarLabelsFor(binaryView);
    makeMarkerLabelsFor(binaryView);

    setTimeRange(b1.manifest.t_resolution);
  }

  setModeUI();

  frame = 0;
  timeSlider.value = 0;
  // Two passes: the first gives fitCameraToScene the current radii/
  // separation to size the camera from; the second re-runs with the
  // camera now actually in its fit position, since the HTML M1/M2
  // label overlay projects off the camera synchronously, in this same
  // tick, before any render loop tick would otherwise pick up the fit.
  fitCameraToScene(updateFrame());
  updateFrame();
}

/** Stellar radii across this project's datasets span ~1 to ~1000+ Rsun
 * (main sequence to giant), so a fixed camera distance can't work for
 * every dataset - set a sensible initial distance from the actual
 * current scale at load time (once, not every frame, so it doesn't
 * fight the user's own OrbitControls zoom afterward). */
function fitCameraToScene(info) {
  let extent = 1;
  if (mode === "profile" && info) {
    // info.sceneExtent only exists for BinaryProfileView (two wedges
    // side by side, already sized off each wedge's own CURRENT rendered
    // scale - see binaryProfileView.js). A plain single-star ProfileView
    // returns renderedOuterRadius - the star's actual on-screen size in
    // the CURRENT radial mode (Mass/Rsun/LogR) - NOT outerRadiusRsun
    // (always the true physical Rsun size, regardless of radial mode,
    // used by the info panel only) - sizing the camera off the physical
    // Rsun value while the mesh itself renders at a very different
    // MASS-mode or LOGR-mode number put the camera effectively inside
    // the wedge (a real bug, only visible once "Enclosed Mass" became
    // the default radial scale instead of "Rsun", where the two numbers
    // always happened to be identical).
    extent = info.sceneExtent ?? info.renderedOuterRadius ?? 1;
  } else if (mode === "binary" && info) {
    // Sized off the CURRENT frame only (frame 0 on a fresh load) - Ben:
    // "I want [the initial zoom] to have a nice zoomed in view of the
    // initial time frame (not ... a zoom fit for the whole timeline).
    // Since now the user can enable auto cam to make things nice when
    // pressing play" - staying framed as the system evolves during
    // playback is now Auto Camera's job (see updateAutoCamera), not
    // this one-shot fit's; a dataset-wide worst-case scan (the old
    // behaviour, computeMaxBinaryExtent, removed) often left this fit
    // much further out than frame 0 alone actually needs. Same per-star
    // "distance from CM to far edge" extent updateAutoCamera itself
    // uses - not the old fallback's separationRsun/2 shorthand, which
    // silently assumed an equal mass split (wrong for this project's
    // own very unequal-mass binaries).
    extent = Math.max(
      info.star1.pos.length() + (info.star1.worldRadius ?? info.star1.radiusRsun ?? 0),
      info.star2.pos.length() + (info.star2.worldRadius ?? info.star2.radiusRsun ?? 0)
    );
  }
  const dist = extent * EXTENT_TO_CAMERA_DIST;
  // Default direction looks squarely at the profile view's own pie
  // slice by default (the slice spans azimuth 0-WEDGE_ANGLE around Z
  // given buildOuterSphereGeometry's phiStart/rotateX convention - see
  // that function's own docstring; this targets azimuth ~15 degrees,
  // the middle of a 30-degree slice) - irrelevant for the binary view's
  // own full spheres, but harmless there too. Only applied on the very
  // first fit for a freshly loaded dataset; a later re-fit (not done
  // per-frame any more, see this function's own call sites) would
  // otherwise fight the user's own orbit.
  if (!hasFitOnce) { rig.camera.position.set(0.97, 0.26, 0.4); hasFitOnce = true; }
  rig.camera.position.setLength(dist);
  rig.camera.near = Math.max(extent * 0.001, 0.001);
  rig.camera.far = dist * 100;
  rig.camera.updateProjectionMatrix();
  rig.controls.target.set(0, 0, 0);
  rig.controls.update();
  // OrbitControls.update() repositions the camera but THREE doesn't
  // recompute matrixWorld until the next render - project() (used for
  // the M1/M2 HTML label overlay, called synchronously right after
  // this from the same load/scrub handler, before any render tick has
  // happened yet) would otherwise read a stale matrix from BEFORE this
  // reposition.
  rig.camera.updateMatrixWorld(true);
}

// Same "bounding extent -> camera distance" factor fitCameraToScene uses
// above (roughly an exact 45deg-FOV edge fit plus ~15% padding) - used
// as the BASIS for Auto Camera's own distance below, not shared
// directly, so that one can be tuned independently (Ben: "could the
// auto cam be slightly further out, just slightly") without changing
// this static one-shot fit's own long-established distance.
const EXTENT_TO_CAMERA_DIST = 3.0;

// Auto Camera's own padding on top of the base factor above - a little
// extra breathing room beyond the static fit's own framing.
const AUTO_CAMERA_EXTRA_PADDING = 1.2;

// How far the camera's distance eases toward its newly computed ideal
// value on each render tick, rather than snapping straight to it (a
// visible jump cut every time the ideal distance changes a little) -
// assumes a roughly steady 60fps, same as the rest of this app (no
// delta-time clock exists anywhere else here either, see animate()).
// 0.06 settles to within ~5% of a new target in about a second.
const AUTO_CAMERA_SMOOTHING = 0.06;

/** Auto Camera (Ben: "an option ... that automatically zooms and moves
 * the camera so the binary is always nicely in view ... not too far out
 * and not too far in, but that you can clearly see the surface color
 * and the mass transfer"). Unlike fitCameraToScene's own one-shot,
 * dataset-wide-worst-case fit (sized to never crop anything across the
 * WHOLE timeline, so it's often much further out than any single frame
 * actually needs), this recomputes the ideal distance from the CURRENT
 * frame's own star positions/radii every render tick and eases the
 * camera toward it - zooming in during a close/compact phase (so
 * surface colour and the donor-accretor mass-transfer line/particles,
 * which only ever span the gap between the two stars, read clearly)
 * and back out again if the system widens. Orbiting (drag-rotate) stays
 * fully under the user's own control throughout - only the camera's
 * distance from, and the controls' target at, the system's own center
 * of mass are taken over (see the checkbox's own change handler, which
 * disables OrbitControls' zoom/pan while this is on so the two don't
 * fight each other). */
// Auto Camera only ever repositions the camera in Binary mode (see
// updateAutoCamera's own early-return below) - OrbitControls' zoom/pan
// must stay locked ONLY while that's actually true, not just while the
// checkbox happens to be checked. Must be re-run on every mode switch
// as well as on the checkbox's own change event, or switching to Profile
// mode with Auto Camera left checked leaves zoom/pan stuck disabled even
// though nothing is actually driving the camera there anymore.
function updateCameraControlsEnabled() {
  const locked = autoCamera.checked && mode === "binary";
  rig.controls.enableZoom = !locked;
  rig.controls.enablePan = !locked;
}

function updateAutoCamera() {
  if (!autoCamera.checked || mode !== "binary" || !lastBinaryInfo) return;
  const info = lastBinaryInfo;
  const extent = Math.max(
    info.star1.pos.length() + (info.star1.worldRadius ?? 0),
    info.star2.pos.length() + (info.star2.worldRadius ?? 0)
  );
  const idealDist = Math.max(extent * EXTENT_TO_CAMERA_DIST * AUTO_CAMERA_EXTRA_PADDING, 1e-6);

  rig.controls.target.set(0, 0, 0);
  const dir = rig.camera.position.clone().normalize();
  if (dir.lengthSq() === 0) dir.set(0.97, 0.26, 0.4).normalize();
  const currentDist = rig.camera.position.length();
  const newDist = currentDist + (idealDist - currentDist) * AUTO_CAMERA_SMOOTHING;
  rig.camera.position.copy(dir).multiplyScalar(newDist);
  rig.camera.near = Math.max(extent * 0.001, 0.001);
  rig.camera.far = newDist * 100;
  rig.camera.updateProjectionMatrix();
}

function setTimeRange(tRes) {
  timeSlider.max = String(tRes - 1);
}

function setModeUI() {
  modeProfileBtn.classList.toggle("active", mode === "profile");
  modeBinaryBtn.classList.toggle("active", mode === "binary");
  profileControls.classList.toggle("hidden", mode !== "profile");
  binaryControls.classList.toggle("hidden", mode !== "binary");
  // For a binary dataset, BinaryView and BinaryProfileView both exist
  // in the scene at once (so switching "View" is instant) - only one
  // should actually be visible/rendered at a time. A plain single-star
  // ProfileView has no setVisible at all (nothing else ever competes
  // with it), so this safely no-ops for that case.
  binaryView?.setVisible(mode === "binary");
  profileView?.setVisible?.(mode === "profile");
  updateRadiusTracks();
}

// Every other prof_label is shown verbatim (matches this dropdown's own
// long-standing convention of raw MESA column names, e.g. "en"/"logRho")
// - "mixing_type" alone gets a readable override since, unlike those, it's
// rendered with a special discrete palette (see profileView.js) rather
// than the generic numeric gradient, same reasoning as "chemical
// composition" below.
const PROFILE_LABEL_OVERRIDES = { mixing_type: "Mixing type", en: "Energy generation" };
const CHEM_COLOR_MODE_LABEL = "Chemical composition";
const ENERGY_MIXING_COLOR_MODE_LABEL = "Energy & Mixing";

/** The exact same display text profileSelect's own <option> shows for a
 * given colorMode - reused for the color-legend heading too (Ben: "name
 * [the color bar] after what is selected in the MESA Profile dropdown"),
 * so the two can never drift out of sync. */
function profileOptionLabel(colorMode) {
  if (colorMode === "__chem__") return CHEM_COLOR_MODE_LABEL;
  if (colorMode === "__energy_mixing__") return ENERGY_MIXING_COLOR_MODE_LABEL;
  return PROFILE_LABEL_OVERRIDES[colorMode] ?? colorMode;
}

function populateProfileDropdown(pv) {
  profileSelect.innerHTML = "";
  for (const label of pv.profLabels) {
    const opt = document.createElement("option");
    opt.value = label; opt.textContent = profileOptionLabel(label);
    profileSelect.appendChild(opt);
  }
  if (pv.chemAbun) {
    const opt = document.createElement("option");
    opt.value = "__chem__"; opt.textContent = CHEM_COLOR_MODE_LABEL;
    profileSelect.appendChild(opt);
  }
  // Colours by "en" (energy generation/loss) as normal, then marks the
  // mixing-type zones on top (Ben: wants both shown together, like the
  // reference diagram's filled energy contours with hatched mixing-zone
  // overlays) - only offered when the dataset actually has both columns.
  if (pv.profLabels.includes("en") && pv.profLabels.includes("mixing_type")) {
    const opt = document.createElement("option");
    opt.value = "__energy_mixing__"; opt.textContent = ENERGY_MIXING_COLOR_MODE_LABEL;
    profileSelect.appendChild(opt);
  }
}

// Used for both BinaryView (the whole-system view) and BinaryProfileView
// (the two-wedges-side-by-side view) - a binary dataset gets BOTH sets
// of M1/M2 labels built up front, alongside each other in the DOM, with
// updateLabelPositions() below showing/hiding whichever set matches the
// currently active mode.
function makeStarLabelsFor(view) {
  const l1 = document.createElement("div");
  l1.className = "star-label"; l1.textContent = "M1";
  const l2 = document.createElement("div");
  l2.className = "star-label"; l2.textContent = "M2";
  labelLayer.appendChild(l1); labelLayer.appendChild(l2);
  view._labels = { l1, l2 };
}

// Origin (CM) + L1/L2/L3 marker labels - BinaryView-only (BinaryProfileView
// has no such markers at all, see binaryView.js), so unlike makeStarLabelsFor
// this is never called for profileView.
function makeMarkerLabelsFor(view) {
  const o = document.createElement("div");
  o.className = "star-label"; o.textContent = "O";
  const l1 = document.createElement("div");
  l1.className = "star-label"; l1.textContent = "L1";
  const l2 = document.createElement("div");
  l2.className = "star-label"; l2.textContent = "L2";
  const l3 = document.createElement("div");
  l3.className = "star-label"; l3.textContent = "L3";
  labelLayer.appendChild(o); labelLayer.appendChild(l1); labelLayer.appendChild(l2); labelLayer.appendChild(l3);
  view._markerLabels = { o, l1, l2, l3 };
}

function projectToScreen(worldPos) {
  const v = worldPos.clone().project(rig.camera);
  const w = canvasContainer.clientWidth, h = canvasContainer.clientHeight;
  return { x: (v.x * 0.5 + 0.5) * w, y: (-v.y * 0.5 + 0.5) * h, visible: v.z < 1 };
}

// The M1/M2 (and origin/L-point) world positions only change when
// updateFrame() runs (time scrub, mode switch, dataset load) - but
// OrbitControls lets the user freely orbit/zoom the CAMERA at any time,
// entirely outside that flow (every animate() tick, via drag/scroll),
// which moves these labels' correct SCREEN position just as much as
// moving the stars would. A user reported exactly this: "the M1 and M2
// markers do not follow the stars when you change the view" -
// updateLabelPositions() re-projects the last-known world positions
// using whatever the camera's current matrix is, and is called every
// render tick (see animate()), not only when the underlying data changes.
let lastBinaryInfo = null;
let lastProfileBinaryInfo = null;

// `pixelYOffset`: shifts the label upward in screen space by this many
// CSS pixels after projection - purely 2D, so it clears the star's own
// on-screen silhouette (whatever its actual 3D orientation/camera angle)
// as long as the offset is at least that star's own apparent pixel
// radius - see applyLabelPositions's own offsetAboveStar branch below.
function positionLabel(el, worldPos, pixelYOffset = 0) {
  const p = projectToScreen(worldPos);
  el.style.left = `${p.x}px`; el.style.top = `${p.y - pixelYOffset}px`;
  el.style.visibility = p.visible ? "visible" : "hidden";
}

function hideLabel(el) { el.style.visibility = "hidden"; }

// How big a star's own rendered radius looks on screen right now, in
// pixels - using the actual camera distance and the fixed 45deg
// PerspectiveCamera fov (see sceneSetup.js; nothing in this app ever
// changes .fov or .zoom, so this stays accurate through any amount of
// OrbitControls dolly/orbit). `sceneRadius` must be in the same scene
// units the mesh is actually rendered at - see each call site below.
// Picked from real data, not a round guess: even an ordinarily-sized
// star can still commonly render only a handful of px across (the
// initial camera fit is only sized for frame 0 - see fitCameraToScene -
// and the static fit otherwise never re-sizes during playback unless
// Auto Camera is on, see updateAutoCamera) - that's small but still a
// visible blob, not what Ben meant by "very small ... cannot see it by
// eye". A genuinely lost star (e.g. frame 136 of the default binary
// example) measured well under 1px here; 2px leaves clear headroom
// above the normal small-but-visible range without flagging it too.
const TINY_STAR_LABEL_PX = 2;
function apparentPixelRadius(worldPos, sceneRadius) {
  if (!worldPos || !sceneRadius) return Infinity;
  const dist = rig.camera.position.distanceTo(worldPos);
  if (dist <= 0) return Infinity;
  const fovRad = THREE.MathUtils.degToRad(rig.camera.fov);
  return (sceneRadius / dist) / Math.tan(fovRad / 2) * (canvasContainer.clientHeight / 2);
}

// Ben: "at some points on the timeline a star may become very small and
// you cannot see it by eye - show the M1/M2 label when this happens so
// the user still knows where it is, even if labels are turned off."
// BinaryView's own radiusRsun is already the star's rendered scene-unit
// radius (radial scale is locked to RSUN for the whole-system view, see
// radialScale.js); BinaryProfileView's two wedges instead report that as
// renderedOuterRadius (radiusRsun there is always the TRUE physical size,
// regardless of the wedge's own Mass/Rsun/LogR radial mode - see
// profileView.js's own docstring) - falling back to whichever is present
// lets this same function serve both label sets.
// LABEL_CLEARANCE_MARGIN_PX: extra headroom beyond the star/wedge's own
// apparent on-screen radius before the label starts, so it reads as
// clearly "beside" the shape rather than just grazing its edge.
// MAX_LABEL_OFFSET_PX: apparentPixelRadius can blow up arbitrarily large
// (or Infinity) at extreme zoom - capped so a pathological value can't
// push the label wildly off-screen.
const LABEL_CLEARANCE_MARGIN_PX = 14;
const MAX_LABEL_OFFSET_PX = 300;

/** `offsetAboveStar`: true shifts each label upward in screen space by
 * that star's own apparent on-screen radius (plus a fixed clearance
 * margin) instead of placing it exactly at the star's position - Ben:
 * "in the profile view, can the labels be put just to the side of the
 * pie shaped profile, such that it does not overlap with the profile".
 * Used for BinaryProfileView's two side-by-side wedges, where the
 * star's "position" is the wedge's own center - a label placed exactly
 * there would sit right on top of the coloured profile data. Left false
 * (the default) for BinaryView, where the label marking the star's
 * actual orbital position is exactly the point. Purely a 2D screen-space
 * shift post-projection, so it clears the star's whole on-screen
 * silhouette regardless of the current camera angle - see
 * positionLabel's own comment. */
function applyLabelPositions(labels, info, offsetAboveStar = false) {
  if (!labels) return;
  const r1 = info.star1.renderedOuterRadius ?? info.star1.radiusRsun;
  const r2 = info.star2.renderedOuterRadius ?? info.star2.radiusRsun;
  const px1 = apparentPixelRadius(info.star1.pos, r1);
  const px2 = apparentPixelRadius(info.star2.pos, r2);
  const tooSmall1 = px1 < TINY_STAR_LABEL_PX;
  const tooSmall2 = px2 < TINY_STAR_LABEL_PX;
  const offset1 = offsetAboveStar ? Math.min(px1, MAX_LABEL_OFFSET_PX) + LABEL_CLEARANCE_MARGIN_PX : 0;
  const offset2 = offsetAboveStar ? Math.min(px2, MAX_LABEL_OFFSET_PX) + LABEL_CLEARANCE_MARGIN_PX : 0;
  if (showStarLabels.checked || tooSmall1) positionLabel(labels.l1, info.star1.pos, offset1); else hideLabel(labels.l1);
  if (showStarLabels.checked || tooSmall2) positionLabel(labels.l2, info.star2.pos, offset2); else hideLabel(labels.l2);
}

function hideLabelsOnly(labels) {
  if (!labels) return;
  hideLabel(labels.l1);
  hideLabel(labels.l2);
}

// Each marker label follows its OWN marker's own visibility checkbox
// (showOrigin / showLPoints - the latter controls L1/L2/L3 together, same
// grouping as binaryView.js's own setShowLPoints) rather than the
// separate "M1 / M2 labels" checkbox above - a label for a hidden marker
// would be meaningless.
function applyMarkerLabelPositions(labels, info) {
  if (!labels) return;
  if (showOrigin.checked && info.originPos) positionLabel(labels.o, info.originPos); else hideLabel(labels.o);
  if (showLPoints.checked && info.l1Pos) positionLabel(labels.l1, info.l1Pos); else hideLabel(labels.l1);
  if (showLPoints.checked && info.l2Pos) positionLabel(labels.l2, info.l2Pos); else hideLabel(labels.l2);
  if (showLPoints.checked && info.l3Pos) positionLabel(labels.l3, info.l3Pos); else hideLabel(labels.l3);
}

function hideMarkerLabelsOnly(labels) {
  if (!labels) return;
  hideLabel(labels.o); hideLabel(labels.l1); hideLabel(labels.l2); hideLabel(labels.l3);
}

// Both label sets (binaryView's AND profileView's, when the loaded
// dataset is a binary) live in the DOM at once - only the one matching
// the currently active mode is shown, the other is hidden.
function updateLabelPositions() {
  if (mode === "binary" && binaryView?._labels && lastBinaryInfo) applyLabelPositions(binaryView._labels, lastBinaryInfo);
  else hideLabelsOnly(binaryView?._labels);

  if (mode === "binary" && binaryView?._markerLabels && lastBinaryInfo) applyMarkerLabelPositions(binaryView._markerLabels, lastBinaryInfo);
  else hideMarkerLabelsOnly(binaryView?._markerLabels);

  if (mode === "profile" && profileView?.isBinary && profileView._labels && lastProfileBinaryInfo) {
    applyLabelPositions(profileView._labels, lastProfileBinaryInfo, true);
  } else {
    hideLabelsOnly(profileView?.isBinary ? profileView._labels : null);
  }
}

/** Converts the CURRENTLY ACTIVE frame (whatever time_scale_type the 3D
 * view itself is showing right now) into the equivalent frame index
 * within diagramBundle1's own pinned "model_number" time series, by
 * matching real age (star_age, years) - the closest thing to an exact
 * correspondence available (DataPrepTulips3D's own per-time_scale_type
 * age_indices, which WOULD give an exact match, isn't exported to the
 * web bundle at all - only the baked age array is). Used so the five
 * sidebar diagrams' own vertical current-frame marker (Ben: "they
 * should still indicate with the vertical line where the model in the
 * view currently is") lands on the right point even though their own
 * x-axis no longer follows the same frame numbering as the active view
 * once the two time scales actually differ. A plain linear scan (not a
 * binary search) - age is monotonic within one time_scale_type's own
 * resampling, but a binary search would need to assume that; a scan is
 * simple, correct regardless, and cheap at this project's usual
 * t_resolution (a few hundred to a couple thousand frames), run once
 * per frame tick. Falls back to the raw frame index unchanged if either
 * bundle's own age data is missing, so the marker still shows
 * SOMETHING rather than silently freezing at frame 0. */
function computeDiagramFrame() {
  if (!diagramBundle1) return frame;
  const activeBundle = mode === "profile" && profileView ? profileView.bundle
    : mode === "binary" && binaryView ? binaryView.sharedBundle
    : null;
  const activeAge = activeBundle?.getDataT("age")?.[frame];
  const targetAge = diagramBundle1.getDataT("age");
  if (activeAge === undefined || !targetAge) return frame;
  let bestI = 0, bestDiff = Infinity;
  for (let i = 0; i < targetAge.length; i++) {
    const d = Math.abs(targetAge[i] - activeAge);
    if (d < bestDiff) { bestDiff = d; bestI = i; }
  }
  return bestI;
}

function updateFrame() {
  const diagramFrame = computeDiagramFrame();
  hrDiagram.update(diagramFrame);
  coreBurningDiagram.update(diagramFrame);
  massTransferDiagram.update(diagramFrame);
  rotationDiagram.update(diagramFrame);
  radiusDiagram.update(diagramFrame);
  if (mode === "profile" && profileView) {
    const info = profileView.update(frame);
    timeReadout.textContent = `frame ${frame} / ${profileView.bundle.manifest.t_resolution - 1}`;
    if (profileView.isBinary) {
      lastProfileBinaryInfo = info;
      updateLabelPositions();
      renderInfoPanel(infoPanel, [
        `\\text{age: } ${sciTex(info.star1.age)}\\ \\text{yr}`,
        `M_{1}:\\ \\log T_{\\mathrm{eff}} = ${fixedTex(info.star1.logTeff)},\\ R = ${sciTex(info.star1.outerRadiusRsun)}\\ R_{\\odot}`,
        `M_{2}:\\ \\log T_{\\mathrm{eff}} = ${fixedTex(info.star2.logTeff)},\\ R = ${sciTex(info.star2.outerRadiusRsun)}\\ R_{\\odot}`,
      ]);
      drawTeffColorbar(teffColorbar, luts, [
        { logTeff: info.star1.logTeff, color: HR_COLOR_M1, label: "M1" },
        { logTeff: info.star2.logTeff, color: HR_COLOR_M2, label: "M2" },
      ]);
    } else {
      renderInfoPanel(infoPanel, [
        `\\text{age: } ${sciTex(info.age)}\\ \\text{yr}`,
        `\\log T_{\\mathrm{eff}} = ${fixedTex(info.logTeff)}`,
        ...(info.outerRadiusRsun !== undefined ? [`R = ${sciTex(info.outerRadiusRsun)}\\ R_{\\odot}`] : []),
      ]);
      drawTeffColorbar(teffColorbar, luts, [{ logTeff: info.logTeff, color: HR_COLOR_SINGLE, label: "M1" }]);
    }
    return info;
  } else if (mode === "binary" && binaryView) {
    const info = binaryView.update(frame);
    timeReadout.textContent = `frame ${frame} / ${binaryView.sharedBundle.manifest.t_resolution - 1}`;
    lastBinaryInfo = info;
    updateLabelPositions();
    renderInfoPanel(infoPanel, [
      `\\text{age: } ${sciTex(info.age)}\\ \\text{yr}`,
      `P_{\\mathrm{orb}} = ${sciTex(info.periodDays, 2)}\\ \\text{d}`,
      `a = ${sciTex(info.separationRsun, 2)}\\ R_{\\odot}`,
      // A point-mass star's own "(point mass)" tag goes on its M line
      // only, not repeated on its R line too (Ben: "R2 ... this line is
      // not complete" - the R line's own value is already long
      // (scientific notation + unit), and appending another whole
      // "\text{...}" phrase on top of that was overflowing the sidebar's
      // fixed 268px content width instead of wrapping cleanly - removing
      // the duplicate tag was simpler and more robust than trying to
      // shrink the font or re-wrap a single unbreakable KaTeX line).
      `M_{1} = ${sciTex(info.star1.mass)}\\ M_{\\odot}${info.star1.isPointMass ? "\\ \\text{(point mass)}" : ""}`,
      `R_{1} = ${sciTex(info.star1.radiusRsun, 2)}\\ R_{\\odot}`,
      `M_{2} = ${sciTex(info.star2.mass)}\\ M_{\\odot}${info.star2.isPointMass ? "\\ \\text{(point mass)}" : ""}`,
      `R_{2} = ${sciTex(info.star2.radiusRsun, 2)}\\ R_{\\odot}`,
      ...(info.logAbsMdot !== undefined ? [`\\log|\\dot{M}| = ${fixedTex(info.logAbsMdot)}`] : []),
    ]);
    drawTeffColorbar(teffColorbar, luts, [
      { logTeff: info.star1.logTeff, color: HR_COLOR_M1, label: "M1" },
      { logTeff: info.star2.logTeff, color: HR_COLOR_M2, label: "M2" },
    ]);
    return info;
  }
}

// Set true while a bundle is being read/unzipped (see handleFiles) - a
// combined bundle covering every time_scale_type (and, for a binary,
// both stars) can be hundreds of MB, and JSZip's extraction work is
// cooperative (spread across many microtasks, not one blocking call) -
// a continuously rendering scene competing for the same single JS thread
// was found to stretch well under a second of real extraction work into
// a minute-plus stall (confirmed directly: calling loadBundle() alone
// took ~0.9s, but the exact same file through the normal render-loop-
// running app took 6s just to open the zip and was still not done
// extracting data.bin a minute later). Nothing needs to render anyway
// while the old scene is about to be torn down and the new one doesn't
// exist yet, so pausing is free.
let animationPaused = false;

function animate() {
  requestAnimationFrame(animate);
  if (animationPaused) return;
  updateAutoCamera();
  rig.render();
  updateLabelPositions();
}

/** Leaves whatever's currently loaded and shows the landing page
 * (dropzone) again - shared by #btn-reload and the sidebar's own
 * TULIPS-3D logo (Ben: "make the tulips3d logo in the views on the top
 * left a link to the landing page"), so the two can never drift apart. */
function goToLandingPage() {
  // Invalidates any handleFiles() call still downloading/unpacking in
  // the background (see loadGeneration's own doc comment) - without
  // this, that stale call would otherwise finish moments later, flip
  // dropzone/viewer visibility back, and rebuild the view, silently
  // undoing this click.
  loadGeneration++;
  stopPlayback();
  viewerEl.classList.add("hidden");
  dropzone.classList.remove("hidden");
  fileInput.value = "";
}

function wireUI() {
  btnReload.addEventListener("click", goToLandingPage);
  // href="#" is just so this reads/behaves as a real link (hover cursor,
  // middle-click-safe semantics, no JS-dependent dead anchor) - the
  // actual navigation is this SPA's own view-toggle, not a real page
  // load, so the default "jump to #" behaviour is suppressed.
  logoHomeLink.addEventListener("click", (e) => { e.preventDefault(); goToLandingPage(); });
  // Lets the 3D view reclaim a sidebar's own width when it's not needed
  // (Ben: "a button... so that you can hide/show them") - the toggle
  // buttons themselves live in #canvas-container, NOT inside the
  // sidebars they control, so there's always a way to bring a hidden
  // one back (see style.css's own .sidebar-toggle comment). resize()
  // is called directly rather than waiting on a window "resize" event
  // (sceneSetup.js's own listener) - hiding/showing a sidebar changes
  // #canvas-container's own clientWidth without the BROWSER window
  // itself resizing, so that event never fires on its own.
  function toggleSidebar(panel, btn, openGlyph, closeGlyph) {
    const nowHidden = panel.classList.toggle("hidden");
    btn.textContent = nowHidden ? openGlyph : closeGlyph;
    rig?.resize();
  }
  toggleSidebarLeftBtn.addEventListener("click", () => toggleSidebar(sidebarLeft, toggleSidebarLeftBtn, "❯", "❮"));
  toggleSidebarRightBtn.addEventListener("click", () => toggleSidebar(sidebarRight, toggleSidebarRightBtn, "❮", "❯"));
  // The camera is only auto-fit once, right after loading a dataset
  // (see fitCameraToScene's own call site in handleFiles) - NOT on
  // every time-scrub, even though stellar radius can swing by 2+
  // orders of magnitude across a single evolutionary track (main
  // sequence to giant). An earlier version re-fit on every slider
  // move to compensate for that; in practice it just fought the user's
  // own zoom/orbit on every single scrub (Ben: "when you change the
  // time the camera position seems to default") - Blender itself
  // doesn't auto-adjust the viewport as you scrub timeIndex either, so
  // matching that (manual zoom only) is the right call, not a
  // regression.
  timeSlider.addEventListener("input", () => {
    stopPlayback(); // a manual scrub while playing would otherwise just get overwritten by the next timer tick
    frame = Number(timeSlider.value);
    updateFrame();
  });
  btnPlay.addEventListener("click", togglePlayback);
  // Rebuilds the views from the already-loaded bundle(s) at the newly
  // selected time_scale_type - no re-upload needed (see
  // applyTimeScaleSelection's own docstring for why preserveMode=true
  // here, unlike a fresh file load).
  timeScaleSelect.addEventListener("change", () => applyTimeScaleSelection(true));
  profileSelect.addEventListener("change", () => {
    profileView?.setColorMode(profileSelect.value);
    if (profileView) updateProfileColorLegend(profileColorLegend, profileSelect.value, luts, profileView);
    updateFrame();
  });
  radialScaleSelect.addEventListener("change", () => { profileView?.setRadialMode(radialScaleSelect.value); updateRadiusTracks(); updateFrame(); });
  showRotationArrow.addEventListener("change", () => { profileView?.setShowArrow(showRotationArrow.checked); updateFrame(); });
  showRadiusAxis.addEventListener("change", () => { profileView?.setShowRadiusAxis(showRadiusAxis.checked); updateFrame(); });
  useTeffColoring.addEventListener("change", () => { if (binaryView) binaryView.useTeffColoring = useTeffColoring.checked; updateFrame(); });
  rotateAroundCM.addEventListener("change", () => { binaryView?.setRotateAroundCM(rotateAroundCM.checked); updateFrame(); });
  // Zoom/pan are taken over by updateAutoCamera() every tick while this
  // is checked (see its own docstring) - disabling OrbitControls' own
  // zoom/pan input for that duration avoids the user's scroll/drag
  // fighting it every frame; re-enabling on uncheck leaves the camera
  // exactly where Auto Camera last put it, under full manual control
  // again, same as if the user had placed it there themselves.
  autoCamera.addEventListener("change", updateCameraControlsEnabled);
  showRochelobes.addEventListener("change", () => binaryView?.setRocheLobesVisible(showRochelobes.checked));
  showRochelobeDroplets.addEventListener("change", () => binaryView?.setRocheLobeDroplets(showRochelobeDroplets.checked));
  showPotentialGrid.addEventListener("change", () => binaryView?.setShowPotentialGrid(showPotentialGrid.checked));
  potentialGridWireframe.addEventListener("change", () => binaryView?.setPotentialSurfaceWireframe(potentialGridWireframe.checked));
  showDonorAccretorLine.addEventListener("change", () => binaryView?.setDonorAccretorLineVisible(showDonorAccretorLine.checked));
  showMassTransferParticles.addEventListener("change", () => binaryView?.setMassTransferParticlesVisible(showMassTransferParticles.checked));
  showOrigin.addEventListener("change", () => { binaryView?.setShowOrigin(showOrigin.checked); updateLabelPositions(); });
  showOrbitPaths.addEventListener("change", () => binaryView?.setShowOrbitPaths(showOrbitPaths.checked));
  showLPoints.addEventListener("change", () => { binaryView?.setShowLPoints(showLPoints.checked); updateLabelPositions(); });
  showRotationArrows.addEventListener("change", () => { binaryView?.setShowRotationArrows(showRotationArrows.checked); updateFrame(); });
  showRadiusAxes.addEventListener("change", () => { binaryView?.setShowRadiusAxes(showRadiusAxes.checked); updateFrame(); });
  showStarLabels.addEventListener("change", updateLabelPositions);
  // Unlike a time-scrub or colour-mode change (which deliberately never
  // re-fit the camera - see fitCameraToScene's own call site comment
  // above), switching between Binary (whole-system, separation-scale)
  // and Profile (single-star-radius-scale) for the same binary dataset
  // swings the natural viewing distance by orders of magnitude, so this
  // DOES re-fit - hasFitOnce being already true by this point means it
  // only re-picks the DISTANCE, preserving whatever orbit angle the user
  // has already set.
  modeProfileBtn.addEventListener("click", () => { if (profileView) { mode = "profile"; setModeUI(); updateCameraControlsEnabled(); fitCameraToScene(updateFrame()); } });
  modeBinaryBtn.addEventListener("click", () => { if (binaryView) { mode = "binary"; setModeUI(); updateCameraControlsEnabled(); fitCameraToScene(updateFrame()); } });
}

setupDropzone();
setupStandardBundleButtons();
wireUI();
