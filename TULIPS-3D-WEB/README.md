# TULIPS-3D-WEB

A browser-based (Three.js) viewer for the same prepped MESA data the
Blender addon in `repos/TULIPS-3D` visualizes - a user uploads one or
two exported bundles and can inspect a single star as a "Profile"
(internal radial structure) or two stars as a "Binary" (the whole
system: separation, Roche lobes, mass transfer). This is a working
prototype, not a port of every addon feature - see "Translation status"
below for exactly what's implemented vs. deferred.

## Why a new bundle format, not the existing pickle/EXR files

`DataPrepTulips3D.convertMesaData()` already writes everything as a
`MESA_data_dict.pkl` (raw numpy arrays) plus a `textures/` directory of
EXR images baked from that same pickle (see `mesa_data_interp.py`'s own
`save_to_texture()`). The EXR textures are a Blender-geometry-nodes-
specific derived artifact - GN can only sample image textures, not
Python arrays directly - not something a browser needs to round-trip
through, and the pickle itself isn't safely parseable in JS (numpy
array pickling uses numpy's own C reduce protocol, which generic JS
pickle parsers don't implement).

So: `DataPrepTulips3D.web_export` re-serializes the handful of arrays the
web viewer needs into a tiny bespoke format - a `.tulips3dweb` file (a zip
containing `manifest.json`, describing every array's dtype/shape/byte-
range, and `data.bin`, their concatenated raw bytes) - directly analogous
to how glTF separates JSON metadata from a binary buffer. **This is the
"prepped dataset" a user uploads.** `convertMesaData()` now calls this
automatically, right alongside its existing pickle/EXR output for the
Blender addon - every new dataset gets a `.tulips3dweb` bundle for free,
no separate step needed.

**One bundle can hold every `time_scale_type` DataPrepTulips3D was run
for (`log_to_end`/`linear`/`model_number`), and, for a binary, both stars
at once** (`web_export.export_for_web_combined()`, format_version 2) -
array names are namespaced per `time_scale_type` (and star), so it all
still fits in one flat `manifest.arrays` table; see `src/bundleLoader.js`
for how the browser side resolves one (time_scale_type[, star]) selection
back down to the same shape a single-variant bundle (format_version 1,
`export_for_web_dict()`) returns directly - every view class consumes
either shape identically. **This means dropping ONE file now gives a
binary dataset both the Profile and Binary views**, and gives any dataset
a "Time Scale" dropdown to switch between resamplings without re-
uploading. `tools/export_for_web.py` still exists as a thin CLI wrapper
around `export_for_web_dict()` for backfilling a single-variant bundle
onto a dataset that was prepped before any of this was automatic.

Combined bundles use **uncompressed (`ZIP_STORED`) zip entries, not
`ZIP_DEFLATED`**: this file is read from local disk, not downloaded over a
network, so on-disk size barely matters, but decompression speed does -
JSZip has no native zlib to call into in a browser (unlike Node, which
wraps native C zlib) and falls back to a much slower pure-JS inflate;
for a binary's combined bundle (hundreds of MB once every time_scale_type
and star are included) that gap is the difference between "a second" and
"the browser tab appears to hang for a minute-plus". A related real bug
this surfaced: `loadBundle()`'s own async unzip work is cooperative
(spread across many microtasks), and a continuously-rendering Three.js
scene competing for the same single JS thread stretched well under a
second of real work into that minute-plus stall - `main.js` now pauses
the render loop for the duration of a bundle load (see `animationPaused`
in `src/main.js`).

Two colour schemes the addon applies are *data-independent* pure
functions (Teff->blackbody-RGB, and the generic "MESA profile" scalar
gradient), so `tools/bake_color_luts.py` bakes both **once** into
`public/luts/*.json`, shipped as static web-app assets rather than
re-derived per dataset.

## Setup

```bash
npm install                                    # uses the committed package.json
conda run -n tulips3d_prep python tools/bake_color_luts.py   # only needed once, or after changing the colour schemes
npm run dev                                    # http://localhost:5173
```

To backfill a bundle onto a dataset that was prepped before this was
automatic (a brand new `convertMesaData()` run no longer needs this step):

```bash
conda run -n tulips3d_prep python tools/export_for_web.py \
    /path/to/prepped_data/t500_linear/star1/MESA_data_dict.pkl \
    my_star1.tulips3dweb
```

Drop **one** `.tulips3dweb` file on the page - a combined bundle
(format_version 2) gives you both the Profile and Binary views if it's a
binary dataset, plus a "Time Scale" dropdown if it covers more than one
`time_scale_type`. The legacy two-file flow (a binary's separate star1 +
star2 single-variant bundles) still works too. `sample_data/` has three
ready-made legacy example bundles (an 11 Msun single star, and the two
stars of the `binary_spin_contact_8.4days_5Msun_3.125Msun` test binary)
for trying it immediately without running the exporter.

The dropzone page also has two "built-in example" buttons (no files
needed at all) - "11 Solar mass single star" and "Binary example" -
backed by combined bundles checked into `public/examples/` (copies of
the `single_11Msun_van_Eva`/`binary_8.4days_5Msun_3.125Msun_van_Eva`
production datasets' own `prepped_data/MESA_data_dict.tulips3dweb`,
fetched client-side and routed through the exact same `handleFiles()`
path a real drag-and-drop uses). The binary one is ~571MB (see the
uncompressed-bundle note above) - fine to serve locally, but worth
reconsidering (e.g. a smaller/lower-resolution example, or hosting it
separately) if this app is ever deployed somewhere repo size or
bandwidth actually matters.

`tools/smoke_test.mjs` is a Puppeteer script that loads both sample
bundles, scrubs time, switches colouring modes, and toggles Roche
lobes, saving screenshots - the fastest way to re-verify the app still
works after a change (`node tools/smoke_test.mjs`, needs the dev server
already running and a local Chrome install).

## Translation status

| Blender addon feature | Web status | Notes |
|---|---|---|
| Star "pie" cross-section (radius x theta polar grid, two wedge faces) | **Done** | Custom `BufferGeometry` matching `make_pie_side`'s exact vertex layout; per-vertex colour from either a continuous MESA profile (density, logT, ...) or the discrete dominant-species map |
| Outer Teff-coloured shell with wedge cut | **Done** | `THREE.SphereGeometry`'s native `phiStart`/`phiLength` replaces Blender's boolean-modifier cut entirely - no CSG needed |
| Teff blackbody colouring | **Done** | Baked LUT, same underlying physical model (`blackbody.py` + `colormodels.py`), not an approximation |
| Chemical-composition discrete colouring | **Done** | Exact same 19-colour palette copied verbatim |
| Generic MESA-profile scalar colouring | **Done** | Baked gradient LUT (same `Purples_r`+`hot_r` merge, same vmin/vmax) |
| Radial scale modes (Mass / Rsun / log10 Rsun) | **Done** | Mirrors `add_radial_scale_switch`'s exact math; Rsun mode uses the real non-uniform `data_radial_remap_rsun` grid when present, falls back to a documented uniform-spacing approximation for older exports that predate it |
| Surface "flare" shader | **Approximated** | GLSL fbm noise stand-in for the addon's own Blender noise/Voronoi node chain - comparable look, not bit-identical |
| Binary star positioning or separation | **Done** | Signed distance-from-CM convention (donor -X, accretor +X) |
| Binary dataset's own "Profile" mode (one wedge per star) | **Done** | `BinaryProfileView` - two ordinary `ProfileView`s placed side by side (not at real orbital separation), sharing one MESA Profile/Radial Scale selection; loading a single-star bundle disables the Binary button entirely (no second star to show) - a combined binary bundle (see below) enables it from one dropped file |
| Combined bundle (every `time_scale_type` + both binary stars in one file) + "Time Scale" selector | **Done** | `web_export.export_for_web_combined()`/format_version 2; `src/bundleLoader.js`'s `getVariant()` resolves one (time_scale_type[, star]) selection back to the plain shape every view class already expects; switching the dropdown rebuilds the current view(s) in place (no re-upload) and preserves whichever of Profile/Binary was already active |
| Roche lobes (teardrop shape via per-vertex radius grid) | **Done** | Same (theta, phi) grid convention as `make_roche_lobe_mesh`; wireframe and solid-droplet render modes both wired to the one geometry |
| Donor-accretor mass-transfer line (through L1) | **Done** | Two straight segments via the real baked `L1_dist_from_CM`, matching `add_l1_piecewise_x`'s own geometric argument |
| M1/M2 labels, frame/info display | **Done, simplified** | HTML/CSS overlays (`CSS2DRenderer`-style projection) instead of Blender's 3D-text-mesh geometry nodes - arguably a genuine improvement for a web UI, not just a workaround |
| Bloom + smooth shading | **Done** | `UnrealBloomPass` + Three.js's own default smooth shading - no addon-side Shade Smooth step needed at all |
| Starry background | **Done** | `scene.background` set once in `sceneSetup.js` (an equirectangular Milky Way photo, `public/textures/8k_stars_milky_way_ALT.png`) - shared by both views automatically, since Profile/Binary are just visibility-toggled content in the one scene; excluded from the bloom pass specifically (swapped to `null` for just that render) so individual background stars don't pick up a glow halo. `scene.backgroundRotation.x = -Math.PI/2` compensates for Three.js's equirect sampling always treating world +Y as the texture's own pole axis, regardless of `camera.up` - this app is Z-up (see `camera.up.set(0,0,1)`), so without it the band (already horizontal in the raw file) would read as tilted ~90 degrees for this app's own viewer; verified directly by sweeping the camera's azimuth at a fixed Z-up "horizon" and confirming the band's bright core renders centred and horizontal |
| TULIPS-3D logo | **Done** | `public/images/Tulips3D_acronym_text_transparent.png` (copied from `repos/TULIPS-3D/images/`), shown large (5x, 280px) and centred above the dropzone on the landing page (full image, including its own "Tool for Understanding..." tagline - legible at that size), and small (2x, 56px) in the viewer's top-left corner (`.viewer-logo`, `pointer-events: none` so it doesn't block OrbitControls). Both sit on a light `.logo-card` backing plate - the PNG's wordmark is plain black, which would be unreadable directly against this app's dark theme, and a CSS colour filter would have also wrecked the tulip icon's own real brand colours. The viewer's small version hides the tagline (illegible at 56px) via a plain rectangle (`.logo-tagline-mask`, coloured the same as the card background) positioned over just that corner of the UNTOUCHED, unscaled-beyond-56px image - a row-based crop was tried first and reverted, since the icon's own circle dips down far enough to share rows with the tagline, clipping rows also sliced into the icon |
| Rotation-rate arrow (single star) | **Done** | Simple cone+cylinder scaled by `omega_surf`, absent when a dataset has no rotation data |
| Rotation-rate arrows (binary, both stars) | **Not yet wired into BinaryView** | Same mesh/logic as the profile view's own arrow; straightforward follow-up |
| Roche potential-surface "landscape" + wireframe toggle | **Done** | `potentialSurface.js` - a displaced height-map grid (Z = softened Roche potential, no sign flip, so the stars read as craters not peaks) built from the already-exported `data_rochelobe_potential_grid`; "Show potential grid" + "Wireframe only" checkboxes mirror `showPotentialGrid`/`potentialSurfaceWireframe`, implemented as two meshes (solid fill + wire overlay) sharing one geometry, since Three.js has no real wire-tube-generating modifier to toggle `use_replace` on |
| Origin (CM) + L1/L2/L3 point markers | **Done** | Small coloured spheres, a FIXED size for the whole dataset (computed once from frame 0's own separation, not recomputed per frame - an earlier version sized them off the CURRENT frame's separation and they visibly grew right along with a widening orbit, a real reported bug); both optional ("Reference Points" sidebar section) - origin on by default (clarifies that the camera, not the CM, is what's fixed when a system's separation changes a lot over its run), L-points off |
| L2/L3 equipotential rings (the full boundary curves, not just the point markers above) | **Not implemented** | Data (`data_rochelobe_l2_ring`/`_l3_ring`) is already exported; straightforward `THREE.Line` addition |
| "Rotate Around CM" orbital spin | **Done** | `omega_orb` is derived client-side from `period_days` (same `2*pi/(period_days*86400)` formula DataPrepTulips3D itself uses) rather than needing a new baked bundle field; same artist-rate-times-normalized-real-speed trapezoidal accumulation, rotating the whole `BinaryView` group rigidly |
| Mass-transfer CR3BP particle pool | **Superseded by a new, independent web-only particle stream** | See "New features" below - this is not a port of the (still-dormant) Blender CR3BP system |
| Real star-surface image texture upload | **Not implemented** | Would be a standard `THREE.Texture` map; deferred to keep v1 scope tight |
| Blender sidebar's exact live mass-transfer-particle threshold/emission sliders | **Not implemented** | No particle system to threshold yet (see CR3BP row above) |

## New features (not in the Blender addon)

- **Two-sidebar layout** - the viewer is now a 3-column layout: a left sidebar (logo, Load-different-file(s), View/Time-Scale/Time controls, and the Profile/Binary display-option sections), the 3D canvas in the middle, and a right sidebar (Info panel, HR diagram, Core Burning diagram). Previously everything but the logo lived in one right-hand sidebar and the logo floated as an absolutely-positioned overlay on top of the canvas.
- **HR diagram** (`src/hrDiagram.js`) - Ben: "add a hertzsprung-russell diagram [to] both the profile and binary views that shows the star(s) position in it". A small canvas plot of log L vs logTeff (x-axis reversed, hot/blue on the left, the standard convention), redrawn on every `updateFrame()`. Each star's full evolutionary track is drawn as a faint line with a marker (plus an "M1"/"M2" label for a binary) at the current frame. Shared between Profile and Binary mode - both read off the exact same resolved bundle(s), so the diagram has no mode-awareness of its own. `log_L` was a gap in `DataPrepTulips3D.loadMesaHistory()`'s opportunistic column list (added alongside `log_center_T`/`log_center_Rho`, see below) - MESA's own `history.data` already had it, it just wasn't being picked up; the whole section hides itself if a bundle predates this (no `log_L` data_t key), same policy as the rotation-arrow feature.
- **Mass-transfer particle stream** (`src/massTransferParticles.js`) - Ben: "add particles to visualise the mass transfer. Link the amount of particles to the mass transfer rate in the MESA data. Let the particles flow from the whole side of the donor facing the accretor, through the L1 point, and onto the accretor. Make an option to switch the particle visualisation of the mass transfer off." A fixed pool of 600 `THREE.Points` (bumped up from an initial 300 - Ben: "make the particle flow a bit more dense"), each with its own fixed random point on the donor's hemisphere facing the accretor and its own fixed random point on a smaller "hotspot" patch of the accretor's facing hemisphere (both uniform-area-sampled), travelling in two straight segments through the exact L1 position (same geometry the existing donor-accretor line already uses) with its own staggered phase so the flow looks continuous rather than one frozen clump. How many of the 600 are actually drawn each frame is a direct function of `data_t.log_abs_mdot` (clamped/linearly mapped between two fixed physical thresholds, -9.5 and -5.0 log10 Msun/yr - genuine RLOF mass transfer in a close binary typically falls in that range; residual stellar-wind mass loss well below it correctly shows zero particles). Each particle's own colour (a per-vertex `THREE.PointsMaterial({vertexColors: true})` attribute, not a single flat material colour) is the donor's own current Teff colour (the same `luts.teffToColor()` blackbody LUT the star surfaces themselves use, computed independently of the "Teff coloring" star-surface toggle) at the donor end, lerped to a fixed stylistic blue waypoint colour exactly at L1, then lerped from that blue back to the accretor's own current Teff colour by the time it reaches the accretor (Ben: "color the particles as the donor star effective temperature. But also let them become somewhat bluer in the L1 point and then while they move to the accretor start give them the effective temperature color of the accretor") - verified directly via the geometry's own colour attribute values at t~0/0.5/1 along the path, not just visually (this particular example binary's own donor/accretor are both so hot post-mass-transfer that the Teff LUT clamps both to a near-identical blue-white colour, which would otherwise make the donor-vs-accretor difference hard to see in a screenshot alone). "Particle stream" checkbox (Mass Transfer sidebar section, **on** by default) toggles visibility only - the positions/count/colours are still recomputed every frame regardless, same policy as the Roche lobes/potential grid. Not a port of the Blender addon's own (currently dormant) CR3BP particle work - Three.js has no geometry-nodes equivalent to port from, so this is an independent design built directly against this app's own existing L1/donor-accretor data.
- **Core Burning (T-Rho) diagram** (`src/coreBurningDiagram.js`) - Ben: "MESA tracks the core temperature and pressure and a graph with those indicating core burning. This is the graph MESA also shows during calculation. With lines in there indicating hydrogen, helium, etc burning." Same structure as the HR diagram (per-star track + current-frame marker, graceful hide-if-missing), plotting `log_center_T` vs `log_center_Rho` (falling back to the abbreviated `log_cntr_T`/`log_cntr_Rho` spelling some older MESA run directories use instead, same fallback `mesa_data_interp.py` already has for `core_burning_stage`), neither axis reversed. Overlaid with the four fixed H/He/C/O ignition boundary curves MESA's own pgstar `TRho_Profile` plot draws - the exact same reference curves `DataPrepTulips3D/core_burning.py`'s `classify_core_burning()` already compares each frame against to derive the single discrete `core_burning_stage` label the info panel shows elsewhere; this plots the full underlying trajectory against them instead of just that discrete label. The curve data itself is a second, manually-synced copy (`src/coreBurningCurves.js`) of `core_burning.py`'s own arrays - these are fixed physical constants, identical for every run, so not worth exporting into every bundle.
- **Mass Transfer Rate diagram** (`src/massTransferDiagram.js`) - Ben: "make a third graph below the core burning graph that displays mass transfer as a function of time? Add a Vertical line that indicates the current time/frame in the scene." Plots `log_abs_mdot` against frame index (deliberately frame index, not physical age - every other time-driven feature in this app, including the "Time" slider itself, already treats frame index as the one proxy for time the user scrubs, and frame spacing is non-uniform in real time for the `log_to_end`/`model_number` time-scale types, so a straight i/(n-1) mapping keeps the vertical marker trivial and exact). Same per-star-track/graceful-hide-if-missing structure as the other two diagrams, but unlike them M1 and M2 are genuinely different curves here (confirmed directly: up to a 2.14 dex difference between the two stars' own `log_abs_mdot` at points in the example binary), not just two labels on what would otherwise be one identical line. A thin vertical line plus a small dot per track marks the current frame, redrawn every `updateFrame()` tick (including during Play), so it visibly sweeps left-to-right across the whole history as the dataset plays or is scrubbed.

## Known rough edges

- Camera auto-fits to the dataset's own scale (stellar radius can span
  ~1 to 1000+ Rsun across one evolutionary track) on load and on a
  Profile<->Binary mode switch or Time Scale change, preserving the
  user's own orbit angle - but like the Blender addon itself, getting a
  specific "money shot" framing of the pie's narrow wedge opening is an
  interactive camera-orbit task, not something a single default angle
  solves for every dataset. It deliberately does NOT re-fit on a plain
  time-scrub or colour/radial-scale change (see `fitCameraToScene`'s own
  call sites in `main.js`) - for a binary whose separation changes a lot
  over its own run (e.g. `binary_8.4days_5Msun_3.125Msun_van_Eva` widens
  from ~35 to ~229 Rsun as mass transfer proceeds), this means the stars
  visibly drift away from wherever the camera was framed at load time,
  which can look like "the camera is moving" - it isn't (confirmed
  directly: `rig.camera.position` is bit-for-bit identical across every
  frame of a scrub); the system itself is what's growing. Click the
  active View button again (Profile or Binary) to force a re-fit at the
  current frame without reloading, or toggle "Show origin (CM)" (on by
  default) to see the one point that's actually fixed.
- `data_r_max_r_sun` (and by extension the profile view's own overall
  scale) is read from column 0 of its own 5-row array (one row per
  `prof_labels` entry) - every dataset checked so far has this redundant
  across the first 4 rows, but the 5th ('en') has shown a wildly
  different value in at least one real dataset; worth a defensive check
  if a future dataset's displayed size looks wrong.
- A combined bundle's uncompressed `ZIP_STORED` entries (see above) trade
  disk size for unzip speed - a binary's combined bundle covering all
  three `time_scale_type`s at t_resolution=1000 came out to ~570MB for one
  real production dataset (`binary_8.4days_5Msun_3.125Msun_van_Eva`),
  vs. ~184MB the same data would be `ZIP_DEFLATED`. Fine for a locally-
  dropped file; would need reconsidering (e.g. compress but decompress in
  a Web Worker, or let the user pick a subset of time_scale_types to
  export) if this format were ever served over a network instead.
