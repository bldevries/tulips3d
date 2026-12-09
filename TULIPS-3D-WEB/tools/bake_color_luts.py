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
from DataPrepTulips3D import blackbody, colormodels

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

# --- 4. Mixing-type discrete palette (Ben: "the MESA data also contains
# mixing data (convection, overshooting, etc.) ... add a profile view
# ... that shows the different mixings in the model") ---
# Index = MESA's own mixing_type profile-column code (fixed since MESA
# r15140 - see mesa_data_interp.py's loadMesaData docstring for the full
# derivation/source). Hand-picked, maximally distinct hues rather than a
# sampled colormap (there's no natural ordering between mixing TYPES to
# gradient across, unlike the Teff/profile-scalar LUTs above) - re-tuned
# TWICE (Ben: "use clearly distinct colors for the different mixings",
# then specifically "give convective and minimum clearly different
# colors" - the first re-tune's cyan minimum_mixing still read as "a
# shade of" convective_mixing's blue at a glance). Each of the 7 common
# categories (everything except minimum/anonymous/leftover_convective/
# phase_separation, which are rare edge-case codes) gets its own
# canonical hue (blue/green/yellow/purple/orange/red); the 4 rare ones
# are placed in the gaps between those, as far from every common hue -
# and from each other - as the remaining hue-wheel room allows, so even
# a dataset that happens to hit one of them stays legible.
MIXING_NAMES = [
    "no_mixing", "convective_mixing", "overshoot_mixing", "semiconvective_mixing",
    "thermohaline_mixing", "rotation_mixing", "rayleigh_taylor_mixing", "minimum_mixing",
    "anonymous_mixing", "leftover_convective_mixing", "phase_separation_mixing",
]
MIXING_RGB = [
    (0.18, 0.18, 0.20),  # no_mixing - recessive dark gray
    (0.17, 0.49, 0.93),  # convective_mixing - blue (hue 215)
    (0.14, 0.77, 0.35),  # overshoot_mixing - green (hue 140)
    (0.96, 0.89, 0.15),  # semiconvective_mixing - yellow (hue 55)
    (0.64, 0.28, 0.82),  # thermohaline_mixing - purple (hue 280)
    (0.96, 0.55, 0.15),  # rotation_mixing - orange (hue 30)
    (0.88, 0.12, 0.19),  # rayleigh_taylor_mixing - red (hue 355)
    (0.41, 0.88, 0.12),  # minimum_mixing - lime/chartreuse (hue 97) - far from both blue and green
    (0.88, 0.32, 0.72),  # anonymous_mixing - pink (hue 317)
    (0.18, 0.72, 0.69),  # leftover_convective_mixing - teal (hue 177)
    (0.54, 0.16, 0.29),  # phase_separation_mixing - maroon (hue 340, dark)
]
with open(os.path.join(OUT_DIR, "mixing_palette.json"), "w") as f:
    json.dump({"names": MIXING_NAMES, "rgb": MIXING_RGB}, f)
print(f"Wrote mixing_palette.json ({len(MIXING_RGB)} mixing-type colours)")
