"""Bakes the two colour schemes the TULIPS-3D Blender addon applies to
MESA data into static lookup tables (LUTs) the web app ships once,
independent of any uploaded dataset:

1. teff_lut.json - log10(Teff) -> RGB, using the EXACT same physical
   blackbody-radiation model DataPrepTulips3D.output_formats.set_color_map_blackbody
   uses (blackbody.py's Planck-law spectrum -> colormodels.py's CIE 1931
   colour-matching integral -> sRGB), reused unmodified here (both are
   pure-Python/numpy, no Blender dependency) - sampled at 1024 points
   log-spaced from 2,000 K to 100,000 K (a practical range comfortably
   covering every star this project has ever produced, from the ~3,000 K
   coolest giant to Cygnus X-1's ~40,000 K donor).
2. profile_gradient_lut.json - the generic "MESA Profile" scalar colour
   scheme (density, temperature, energy generation rate, ...), baked from
   the same mergeCmaps(Purples_r, hot_r) matplotlib colormap and
   Normalize(vmin=-10, vmax=10) that set_color_map_tulips uses - sampled
   uniformly at 256 steps across that fixed [-10, 10] range.

Both are pure functions of their own input (never of a specific MESA
run), so baking them once here and shipping the JSON as static web-app
assets is strictly simpler/more honest than re-deriving them per
uploaded dataset - this script is run once (or whenever one of the two
upstream colour definitions changes), not part of the per-dataset
export pipeline (see export_for_web.py for that).

Run with the same tulips3d_prep conda env DataPrepTulips3D itself uses
(needs matplotlib + DataPrepTulips3D importable):
    conda run -n tulips3d_prep python tools/bake_color_luts.py
"""
import json
import os
import sys

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "DataPrepTulips3D"))
from DataPrepTulips3D import blackbody, colormodels, mixing_types

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "public", "luts")
os.makedirs(OUT_DIR, exist_ok=True)

# --- 1. Teff -> RGB (blackbody) ---
N_TEFF = 1024
log_t_min, log_t_max = np.log10(2000.0), np.log10(100000.0)
log_t_samples = np.linspace(log_t_min, log_t_max, N_TEFF)

teff_rgb = []
for log_t in log_t_samples:
    rgb = [c / 255 for c in colormodels.irgb_from_xyz(blackbody.blackbody_color(10 ** log_t))]
    teff_rgb.append([max(0.0, min(1.0, c)) for c in rgb])

with open(os.path.join(OUT_DIR, "teff_lut.json"), "w") as f:
    json.dump({
        "log_t_min": log_t_min,
        "log_t_max": log_t_max,
        "n_samples": N_TEFF,
        "rgb": teff_rgb,
    }, f)
print(f"Wrote teff_lut.json ({N_TEFF} samples, {log_t_min:.3f}-{log_t_max:.3f} log10(K))")

# --- 2. Generic profile-scalar gradient (Purples_r + hot_r merge) ---
N_PROFILE = 256
vmin, vmax = -10.0, 10.0

# Mirror mp.plot().mergeCmaps([Purples_r, hot_r], [[0,0.5],[0.5,1.0]])
# directly (avoids needing a MESA LOGS directory just to instantiate
# mesaPlot.plot()) - a mergeCmaps call just builds a new Colormap whose
# first half samples Purples_r over [0,1] and second half samples hot_r
# over [0,1], each squeezed into its own half of the merged map's domain.
cmap1, cmap2 = plt.cm.Purples_r, plt.cm.hot_r
merged_colors = np.vstack([
    cmap1(np.linspace(0, 1, 128)),
    cmap2(np.linspace(0, 1, 128)),
])

norm_samples = np.linspace(0, 1, N_PROFILE)
profile_rgb = []
for s in norm_samples:
    idx = min(int(s * (len(merged_colors) - 1)), len(merged_colors) - 1)
    profile_rgb.append(merged_colors[idx][:3].tolist())

with open(os.path.join(OUT_DIR, "profile_gradient_lut.json"), "w") as f:
    json.dump({
        "vmin": vmin,
        "vmax": vmax,
        "n_samples": N_PROFILE,
        "rgb": profile_rgb,
    }, f)
print(f"Wrote profile_gradient_lut.json ({N_PROFILE} samples, vmin={vmin}, vmax={vmax})")

# --- 3. Chemical-composition discrete palette (copied verbatim) ---
CMAP_RGBA = [(0.25098039215686274, 0.7686274509803922, 1.0, 1.0), (0.39215686274509803, 0.7098039215686275, 0.9647058823529412, 1.0), (0.1607843137254902, 0.3843137254901961, 1.0, 1.0),
        (0.7764705882352941, 1.0, 0.0, 1.0), (0.09411764705882353, 1.0, 1.0, 1.0), (0.0, 0.7843137254901961, 0.3254901960784314, 1.0), (0.4117647058823529, 0.9411764705882353, 0.6823529411764706, 1.0),
        (0.5529411764705883, 0.43137254901960786, 0.38823529411764707, 1.0), (0.36470588235294116, 0.25098039215686274, 0.21568627450980393, 1.0), (0.7411764705882353, 0.7411764705882353, 0.7411764705882353, 1.0),
        (0.1843137254901961, 0.0196078431372549, 0.5882352941176471, 1.0), (0.28627450980392155, 0.011764705882352941, 0.6274509803921569, 1.0), (0.3803921568627451, 0.0, 0.6549019607843137, 1.0),
        (0.5294117647058824, 0.027450980392156862, 0.6509803921568628, 1.0), (0.7294117647058823, 0.2, 0.5333333333333333, 1.0), (0.8705882352941177, 0.3803921568627451, 0.39215686274509803, 1.0),
        (0.9019607843137255, 0.4235294117647059, 0.3607843137254902, 1.0), (0.9294117647058824, 0.4745098039215686, 0.3254901960784314, 1.0), (0.996078431372549, 0.7176470588235294, 0.17647058823529413, 1.0)]

with open(os.path.join(OUT_DIR, "chem_palette.json"), "w") as f:
    json.dump({"rgba": CMAP_RGBA}, f)
print(f"Wrote chem_palette.json ({len(CMAP_RGBA)} species colours)")

# --- 4. Mixing-type discrete palette(s) (Ben: "the MESA data also
# contains mixing data (convection, overshooting, etc.) ... add a profile
# view ... that shows the different mixings in the model") ---
# MESA's own mixing_type integer-code numbering for this column CHANGED
# at release r15140 - DataPrepTulips3D.mixing_types.MIXING_TYPES (copied
# directly from MESA's own const/public/const_def.f90) is the single
# source of truth for both tables, imported here rather than duplicated.
# Colours are assigned ONCE per canonical semantic name - not per raw
# integer code - so e.g. "convective mixing" is the same blue whether it
# came from an old or new MESA run, even where the raw codes differ
# between tables (e.g. "overshoot mixing" is code 3 pre-r15140 but code 2
# post-r15140); each table's own {codes, names, rgb} triple below is then
# built by looking up that one shared colour per name. Hand-picked,
# maximally distinct hues rather than a sampled colormap (no natural
# ordering between mixing TYPES to gradient across) - re-tuned TWICE on
# real feedback (Ben: "use clearly distinct colors for the different
# mixings", then specifically "give convective and minimum clearly
# different colors" - the first re-tune's cyan minimum_mixing still read
# as "a shade of" convective_mixing's blue at a glance). Two more hues
# added here for the two names that exist in only one table
# ("softened convective mixing": pre-r15140 only; "crystallized":
# post-r15140 only), placed to stay maximally distinct from every hue
# already in use.
def _canon(name):
    return name.replace("-", " ").replace(" ", "_")

MIXING_COLOR_BY_NAME = {
    "no_mixing": (0.18, 0.18, 0.20),  # recessive dark gray
    "convective_mixing": (0.17, 0.49, 0.93),  # blue (hue 215)
    "softened_convective_mixing": (0.42, 0.62, 0.95),  # pale/soft blue (hue 222) - a "softened" variant of convective_mixing's own hue; pre-r15140 only
    "overshoot_mixing": (0.14, 0.77, 0.35),  # green (hue 140)
    "semiconvective_mixing": (0.96, 0.89, 0.15),  # yellow (hue 55)
    "thermohaline_mixing": (0.64, 0.28, 0.82),  # purple (hue 280)
    "rotation_mixing": (0.96, 0.55, 0.15),  # orange (hue 30)
    "rayleigh_taylor_mixing": (0.88, 0.12, 0.19),  # red (hue 355)
    "minimum_mixing": (0.41, 0.88, 0.12),  # lime/chartreuse (hue 97) - far from both blue and green
    "anonymous_mixing": (0.88, 0.32, 0.72),  # pink (hue 317)
    "leftover_convective_mixing": (0.18, 0.72, 0.69),  # teal (hue 177)
    "phase_separation_mixing": (0.54, 0.16, 0.29),  # maroon (hue 340, dark)
    "crystallized": (0.90, 0.95, 0.98),  # near-white/ice, deliberately NOT hue-coded like the rest (a solid, inert phase - not a mixing PROCESS at all); post-r15140 only
}

# Marking ("hatch") pattern id per canonical name, for the "Energy &
# Mixing" profile mode (Ben: wants an option that colours by energy
# generation/loss as normal, then marks the mixing-type zones on top -
# matching the reference diagram's convective="o" dots / overshoot="x"
# crosshatch hatching over a filled energy-generation colour). Unlike
# MIXING_COLOR_BY_NAME above, this mode's fill colour is already taken by
# the energy quantity, so the pattern alone is the only signal
# distinguishing one mixing category from another here - ids are reused
# across a few names that are unlikely to ever co-occur in one dataset
# (e.g. "softened convective mixing" is pre-r15140-only, "leftover
# convective mixing" post-r15140-only - they share id 1 with
# "convective mixing" itself, consistent with all three being the same
# physical process). 0 = no marking at all (deliberately unmarked, same
# as the reference diagram leaving "no mixing" out of its legend
# entirely).
MIXING_PATTERN_BY_NAME = {
    "no_mixing": 0,
    "convective_mixing": 1,  # dots ("o")
    "softened_convective_mixing": 1,
    "overshoot_mixing": 2,  # crosshatch ("x")
    "semiconvective_mixing": 3,  # diagonal "/"
    "thermohaline_mixing": 4,  # diagonal "\"
    "rotation_mixing": 5,  # horizontal "-"
    "rayleigh_taylor_mixing": 6,  # vertical "|"
    "minimum_mixing": 3,
    "anonymous_mixing": 0,
    "leftover_convective_mixing": 1,
    "phase_separation_mixing": 6,
    "crystallized": 0,
}

mixing_tables = {}
for table_name, table in mixing_types.MIXING_TYPES.items():
    by_code = sorted(((code, _canon(name)) for name, code in table.items()), key=lambda kv: kv[0])
    codes = [c for c, _ in by_code]
    names = [n for _, n in by_code]
    rgb = [list(MIXING_COLOR_BY_NAME[n]) for n in names]
    pattern = [MIXING_PATTERN_BY_NAME[n] for n in names]
    mixing_tables[table_name] = {"codes": codes, "names": names, "rgb": rgb, "pattern": pattern}

with open(os.path.join(OUT_DIR, "mixing_palette.json"), "w") as f:
    json.dump(mixing_tables, f)
for table_name, table in mixing_tables.items():
    print(f"Wrote mixing_palette.json[{table_name}] ({len(table['rgb'])} mixing-type colours, codes {table['codes'][0]}..{table['codes'][-1]})")
