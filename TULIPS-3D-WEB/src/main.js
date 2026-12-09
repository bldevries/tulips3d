import * as THREE from "three";
import { loadBundle } from "./bundleLoader.js";
import { loadColorLuts } from "./colorLuts.js";
import { drawTeffColorbar } from "./teffColorbar.js";
import { updateProfileColorLegend } from "./profileColorLegend.js";
import { renderInfoPanel, sciTex, fixedTex } from "./infoPanel.js";
import { createSceneRig } from "./sceneSetup.js";
import { ProfileView } from "./profileView.js";
import { BinaryProfileView } from "./binaryProfileView.js";
import { BinaryView } from "./binaryView.js";
import { HRDiagram } from "./hrDiagram.js";
import { CoreBurningDiagram } from "./coreBurningDiagram.js";
import { MassTransferDiagram } from "./massTransferDiagram.js";
import { RotationDiagram } from "./rotationDiagram.js";
import { initTooltips } from "./tooltip.js";

// Every tooltip target is static markup already in index.html (data-tooltip
// attributes), so this can run immediately - no need to wait for a dataset
// to load first.
initTooltips();

const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const viewerEl = document.getElementById("viewer");
const canvasContainer = document.getElementById("canvas-container");
const btnReload = document.getElementById("btn-reload");
const modeProfileBtn = document.getElementById("mode-profile");
const modeBinaryBtn = document.getElementById("mode-binary");
const timeScaleSection = document.getElementById("time-scale-section");
const timeScaleSelect = document.getElementById("time-scale-select");
const profileControls = document.getElementById("profile-controls");
const binaryControls = document.getElementById("binary-controls");
const timeSlider = document.getElementById("time-slider");
const btnPlay = document.getElementById("btn-play");
const timeReadout = document.getElementById("time-readout");
const profileSelect = document.getElementById("profile-select");
const radialScaleSelect = document.getElementById("radial-scale-select");
const showRotationArrow = document.getElementById("show-rotation-arrow");
const rotationArrowSection = document.getElementById("rotation-arrow-section");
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
const infoPanel = document.getElementById("info-panel");
const hrDiagramSection = document.getElementById("hr-diagram-section");
const hrDiagram = new HRDiagram(document.getElementById("hr-diagram"));
const coreBurningSection = document.getElementById("core-burning-section");
const coreBurningDiagram = new CoreBurningDiagram(document.getElementById("core-burning-diagram"));
const massTransferDiagramSection = document.getElementById("mass-transfer-diagram-section");
const massTransferDiagram = new MassTransferDiagram(document.getElementById("mass-transfer-diagram"));
const rotationDiagramSection = document.getElementById("rotation-diagram-section");
const rotationDiagram = new RotationDiagram(document.getElementById("rotation-diagram"));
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

let rig, luts;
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
function setupStandardBundleButtons() {
  for (const btn of document.querySelectorAll("#standard-bundles button[data-url]")) {
    const label = btn.querySelector(".btn-label");
    const fill = btn.querySelector(".btn-progress-fill");
    const originalText = label.textContent;
    const setFill = (pct) => { fill.style.width = `${Math.min(Math.max(pct, 0), 100)}%`; };

    btn.addEventListener("click", async () => {
      btn.disabled = true;
      setFill(0);
      try {
        const res = await fetch(`${import.meta.env.BASE_URL}${btn.dataset.url}`);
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
        const bytes = new Uint8Array(received);
        let offset = 0;
        for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }

        setFill(100);
        label.textContent = "Unpacking…";
        await handleFiles([{ name: btn.dataset.filename, _tulipsBytes: bytes }]);
      } catch (err) {
        console.error("[standard bundle] failed to load:", err);
        alert(`Failed to load example: ${err.message}`);
      } finally {
        btn.disabled = false;
        label.textContent = originalText;
        setFill(0);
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

async function handleFiles(fileList) {
  const files = Array.from(fileList).filter((f) => f.name.endsWith(".tulips3dweb"));
  if (files.length === 0) return;

  for (const f of files) {
    if (typeof f.size === "number" && f.size > LARGE_FILE_WARNING_BYTES) {
      alert(tooLargeForBrowserMessage(f.name, f.size));
      return;
    }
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
  // ... the choice") has more than one time_scale_type to choose between
  // at all - the dropdown is hidden entirely for a legacy single-
  // time_scale_type bundle, nothing to pick.
  const combined = rawBundles.find((b) => b.isCombined);
  timeScaleSection.classList.toggle("hidden", !combined);
  if (combined && !combined.timeScaleTypes.includes(timeScaleSelect.value)) {
    timeScaleSelect.value = combined.timeScaleTypes.includes("log_to_end") ? "log_to_end" : combined.timeScaleTypes[0];
  }

  applyTimeScaleSelection(false);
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

/** Resolves one raw loadBundle() result down to the plain
 * { manifest, getArray, getDataT } shape every view class expects - a
 * combined bundle needs an explicit (time_scale_type, star) selection
 * via its own getVariant(); a legacy bundle already IS that shape, so is
 * returned unchanged (starNr is meaningless for it). */
function resolveBundle(raw, starNr) {
  return raw.isCombined ? raw.getVariant(timeScaleSelect.value, starNr) : raw;
}

/** Re-resolves `rawBundles` for whatever the Time Scale dropdown
 * currently says (or, for a legacy bundle, just resolves it as-is) and
 * (re)builds the views from scratch - shared by a fresh file load
 * (`preserveMode=false`, so a binary-capable load defaults to showing
 * Binary first same as always) and the Time Scale dropdown's own change
 * handler (`preserveMode=true`, so switching time_scale_type on an
 * already-loaded dataset doesn't unexpectedly flip the user from
 * whichever view they were already looking at). */
function applyTimeScaleSelection(preserveMode) {
  if (rawBundles.length === 0) return;

  stopPlayback();
  profileView?.dispose(); profileView = null;
  binaryView?.dispose(); binaryView = null;
  labelLayer.innerHTML = "";

  let b1, b2 = null;
  if (isBinaryCapable) {
    if (rawBundles.length === 2) {
      // Two separate (legacy) files: figure out which is star1 vs star2
      // via binary_nr if present, else fall back to upload order.
      const resolvedA = resolveBundle(rawBundles[0], 1);
      const resolvedB = resolveBundle(rawBundles[1], 2);
      [b1, b2] = resolvedA.manifest.binary_nr === 2
        ? [resolveBundle(rawBundles[1], 1), resolveBundle(rawBundles[0], 2)]
        : [resolvedA, resolvedB];
    } else if (rawBundles[0].isBinary) {
      // One combined binary bundle, both real stars: both come from the
      // SAME raw bundle, just resolved with a different starNr.
      b1 = resolveBundle(rawBundles[0], 1);
      b2 = resolveBundle(rawBundles[0], 2);
    } else {
      // One real star plus a MESA point-mass companion
      // (pointMassCompanionIndex !== 0) - there is no second real bundle
      // to resolve at all; b2 stays null and BinaryView synthesizes the
      // companion itself from this one real star's own data (see
      // buildViews's own point-mass branch).
      b1 = resolveBundle(rawBundles[0], 1);
    }
  } else {
    b1 = resolveBundle(rawBundles[0], 1);
  }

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
function buildViews(b1, b2, preserveMode, pointMassIndex = 0) {
  const binaryCapableHere = !!b2 || pointMassIndex !== 0;
  mode = preserveMode ? mode : (binaryCapableHere ? "binary" : "profile");
  modeBinaryBtn.disabled = !binaryCapableHere;
  updateHRTracks(b1, b2);
  updateCoreBurningTracks(b1, b2);
  updateMassTransferTracks(b1, b2, pointMassIndex);
  updateRotationTracks(b1, b2, pointMassIndex);

  if (!binaryCapableHere) {
    profileView = new ProfileView(rig.scene, b1, luts);
    if (import.meta.env.DEV) window.__debugProfileView = profileView; // dev-only hook for tools/debug_*.mjs
    populateProfileDropdown(profileView);
    // profile-select is rebuilt from scratch above, but its selected
    // option still defaults to whichever <option> happens to be first in
    // that fresh DOM list - not necessarily the "en" default the
    // ProfileView itself just picked (see profileView.js's own
    // colorMode default) - so sync it explicitly.
    profileSelect.value = profileView.colorMode;
    updateProfileColorLegend(profileColorLegend, profileView.colorMode, luts, profileView);
    updateRotationArrowVisibility(profileView);
    // Unlike profile-select (rebuilt from scratch above, so it can't go
    // stale), radial-scale-select is a fixed, never-rebuilt set of
    // options - its displayed value silently survives from whatever a
    // previous dataset left it at, while a freshly constructed
    // ProfileView always starts at its own hardcoded "MASS" default.
    // That mismatch is exactly the reported bug (dropdown reads
    // "Enclosed Mass" for a brand new load, but the star actually
    // renders in Rsun mode until the user re-picks it) - force both
    // back to the same known default together on every load.
    radialScaleSelect.value = "MASS";
    profileView.setRadialMode("MASS");
    setTimeRange(b1.manifest.t_resolution);
  } else if (b2) {
    binaryView = new BinaryView(rig.scene, b1, b2, luts);
    if (import.meta.env.DEV) window.__debugBinaryView = binaryView; // dev-only hook for tools/debug_*.mjs scripts
    binaryView.setRocheLobesVisible(showRochelobes.checked);
    // A freshly constructed BinaryView always defaults internally to the
    // wireframe material (showDroplets=false), regardless of whatever
    // the "Solid droplets" checkbox currently displays (which, like
    // radial-scale-select above, can be left checked from a previous
    // load in the same page session) - without this sync call the two
    // stayed mismatched until the user toggled the checkbox off and
    // back on (a real bug reported: "Default the Solid Droplets are
    // ticked, but do not show").
    binaryView.setRocheLobeDroplets(showRochelobeDroplets.checked);
    binaryView.setShowPotentialGrid(showPotentialGrid.checked);
    binaryView.setPotentialSurfaceWireframe(potentialGridWireframe.checked);
    binaryView.setDonorAccretorLineVisible(showDonorAccretorLine.checked);
    binaryView.setMassTransferParticlesVisible(showMassTransferParticles.checked);
    binaryView.setShowOrigin(showOrigin.checked);
    binaryView.setShowOrbitPaths(showOrbitPaths.checked);
    binaryView.setShowLPoints(showLPoints.checked);
    binaryView.setShowRotationArrows(showRotationArrows.checked);
    // Same checkbox-staleness class of bug as above: sync the freshly
    // constructed BinaryView to whatever this checkbox already
    // displays, rather than letting it silently sit at its own
    // hardcoded default until the user re-touches it.
    binaryView.setRotateAroundCM(rotateAroundCM.checked);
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
    profileSelect.value = profileView.colorMode; // see single-file branch's own comment above
    updateProfileColorLegend(profileColorLegend, profileView.colorMode, luts, profileView);
    updateRotationArrowVisibility(profileView);
    radialScaleSelect.value = "MASS";
    profileView.setRadialMode("MASS");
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
    profileSelect.value = profileView.colorMode; // see single-file branch's own comment above
    updateProfileColorLegend(profileColorLegend, profileView.colorMode, luts, profileView);
    updateRotationArrowVisibility(profileView);
    radialScaleSelect.value = "MASS";
    profileView.setRadialMode("MASS");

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
    binaryView.setRocheLobesVisible(showRochelobes.checked);
    binaryView.setRocheLobeDroplets(showRochelobeDroplets.checked);
    binaryView.setShowPotentialGrid(showPotentialGrid.checked);
    binaryView.setPotentialSurfaceWireframe(potentialGridWireframe.checked);
    binaryView.setDonorAccretorLineVisible(showDonorAccretorLine.checked);
    binaryView.setMassTransferParticlesVisible(showMassTransferParticles.checked);
    binaryView.setShowOrigin(showOrigin.checked);
    binaryView.setShowOrbitPaths(showOrbitPaths.checked);
    binaryView.setShowLPoints(showLPoints.checked);
    binaryView.setShowRotationArrows(showRotationArrows.checked);
    binaryView.setRotateAroundCM(rotateAroundCM.checked);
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
}

// Every other prof_label is shown verbatim (matches this dropdown's own
// long-standing convention of raw MESA column names, e.g. "en"/"logRho")
// - "mixing_type" alone gets a readable override since, unlike those, it's
// rendered with a special discrete palette (see profileView.js) rather
// than the generic numeric gradient, same reasoning as "chemical
// composition" below.
const PROFILE_LABEL_OVERRIDES = { mixing_type: "Mixing type", en: "Energy generation" };
const CHEM_COLOR_MODE_LABEL = "Chemical composition";

/** The exact same display text profileSelect's own <option> shows for a
 * given colorMode - reused for the color-legend heading too (Ben: "name
 * [the color bar] after what is selected in the MESA Profile dropdown"),
 * so the two can never drift out of sync. */
function profileOptionLabel(colorMode) {
  if (colorMode === "__chem__") return CHEM_COLOR_MODE_LABEL;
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

function positionLabel(el, worldPos) {
  const p = projectToScreen(worldPos);
  el.style.left = `${p.x}px`; el.style.top = `${p.y}px`;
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
function applyLabelPositions(labels, info) {
  if (!labels) return;
  const r1 = info.star1.renderedOuterRadius ?? info.star1.radiusRsun;
  const r2 = info.star2.renderedOuterRadius ?? info.star2.radiusRsun;
  const tooSmall1 = apparentPixelRadius(info.star1.pos, r1) < TINY_STAR_LABEL_PX;
  const tooSmall2 = apparentPixelRadius(info.star2.pos, r2) < TINY_STAR_LABEL_PX;
  if (showStarLabels.checked || tooSmall1) positionLabel(labels.l1, info.star1.pos); else hideLabel(labels.l1);
  if (showStarLabels.checked || tooSmall2) positionLabel(labels.l2, info.star2.pos); else hideLabel(labels.l2);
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
    applyLabelPositions(profileView._labels, lastProfileBinaryInfo);
  } else {
    hideLabelsOnly(profileView?.isBinary ? profileView._labels : null);
  }
}

function updateFrame() {
  hrDiagram.update(frame);
  coreBurningDiagram.update(frame);
  massTransferDiagram.update(frame);
  rotationDiagram.update(frame);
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

function wireUI() {
  btnReload.addEventListener("click", () => {
    stopPlayback();
    viewerEl.classList.add("hidden");
    dropzone.classList.remove("hidden");
    fileInput.value = "";
  });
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
  radialScaleSelect.addEventListener("change", () => { profileView?.setRadialMode(radialScaleSelect.value); updateFrame(); });
  showRotationArrow.addEventListener("change", () => { profileView?.setShowArrow(showRotationArrow.checked); updateFrame(); });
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
