"""Converts an existing DataPrepTulips3D output (a MESA_data_dict.pkl,
whatever directory convertMesaData() wrote it into) into a single
self-contained .tulips3dweb bundle the TULIPS-3D-WEB app can load in a
browser - no Blender, no EXR, no pickle parsing in JS.

The actual bundle-writing logic now lives in
DataPrepTulips3D.web_export.export_for_web_dict() (convertMesaData() itself
calls it automatically now, right alongside the existing pickle/EXR output
for the Blender addon - see that function's own comment) - this script is
just a thin CLI wrapper for re-exporting an already-prepped dataset's
pickle on its own, e.g. one prepped before this feature existed.

Usage:
    conda run -n tulips3d_prep python tools/export_for_web.py \\
        /path/to/prepped_data/t500_linear/star1/MESA_data_dict.pkl \\
        output/star1.tulips3dweb
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "DataPrepTulips3D"))
from DataPrepTulips3D.mesa_data_interp import load_from_pickle
from DataPrepTulips3D.web_export import export_for_web_dict


def export_for_web(pickle_path, out_path):
    d = load_from_pickle(pickle_path)
    return export_for_web_dict(d, out_path)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    export_for_web(sys.argv[1], sys.argv[2])
