# Installation instructions

## Install Blender (5.2 LTS or newer)
Go to www.blender.org and download and install Blender. The addon
currently targets **Blender 5.2 LTS** - it uses some 5.x-only APIs (most
notably the compositor, used for the stars' glow effect), so an older
Blender version (4.5, 5.0) will not work correctly.

## Prepare your MESA data with DataPrepTulips3D
Before you can visualize anything in Blender, you need to turn a MESA
run into the data format the Tulips3D addon reads. This is a completely
separate step, done in a normal Python environment **outside** Blender -
Blender itself never needs to read raw MESA files directly.

Install our repository: https://github.com/bldevries/DataPrepTulips3D

Then follow its own tutorial for the details:
[`DataPrepTulips3D/tutorials/running-dataprep-on-a-mesa-run.md`](https://github.com/bldevries/DataPrepTulips3D/blob/main/tutorials/running-dataprep-on-a-mesa-run.md).
In short, you call one function per star:

```python
from DataPrepTulips3D.mesa_data_interp import convertMesaData

convertMesaData(
    mesa_LOGS_directory="<your MESA run>/LOGS",
    t_resolution=200,
    r_resolution=100,
    save_to_dir="<where you want the prepped data>",
    time_scale_type="log_to_end",
)
```

This produces an output **directory** (not a single file) containing
`MESA_data_dict.pkl` plus a `textures/` folder of `.exr` images - it's
this whole directory you'll point Tulips3D at inside Blender, in the
next section. For a binary system, run this once per star, into two
separate output directories (see the DataPrepTulips3D tutorial linked
above for the full binary example, including `is_binary`/`binary_nr`).

## Install the Tulips3D addon
Download the zipped addon here: https://github.com/bldevries/tulips3d/blob/main/addon/
Go into Blender
Navigate the menus: Edit > Preferences > Add-ons
Find the downward arrow in the top right of the window, click it and choose "Install from Disk..."
Search for the downloaded zip file and choose it.
Now Tulips3D is shown in the list and check if it is selected properly

<div align="center">
<img src="BlenderUI.png" alt="" width="720" height="auto">
</div>

Nothing else needs to be installed inside Blender itself - the addon
only uses `bpy` and `numpy` (both already bundled with Blender) and
reads `.exr` textures via Blender's own native image loader, so there is
no `mesaPlot`/`pip install` step to do inside Blender's own Python any
more.

## Where to find Tulips3D in the Blender UI
The data-loading UI is in the "Scene" tab of the "Properties" window
(usually on the right side of the default layout - one of the small tabs
running down its left edge). There you'll find a "Tulips3D Load File"
section with a "Star 1" group, a "Star 2" group, and a "Binary system"
group below them.

The rest of the controls (Time Index, radial scale, Roche lobes, mass
transfer, rotation, etc.) live in the 3D Viewport's own Sidebar instead.
Open it via View > Sidebar (or press N with the mouse over the 3D
Viewport) - a "Tulips3D" tab appears among the sidebar's other tabs.
This sidebar only shows anything once you've selected an object that
Tulips3D created (see below).

## Create a single star
For each star, fill in:
- **Object name**: what the created object should be called in Blender.
- **Star directory**: the prepped-data DIRECTORY from DataPrepTulips3D
  (the one containing `MESA_data_dict.pkl` and `textures/`), not the
  `.pkl` file itself directly.
- **Radial/Theta #steps mesh**: how finely the star's cutaway "pie" mesh
  is subdivided - higher looks smoother but costs more vertices.

Then press the **"Create profile"** button under that star to build it.
It should appear in the 3D View, offset to one side. To see the actual
colors, set the 3D Viewport's Viewport Shading to Rendered (the small
sphere icon in the top-right of the 3D Viewport).

You can do this independently for "Star 1" and "Star 2" - each "Create
profile" button only builds its own star as a standalone single-star
visualization (a cutaway pie showing internal structure, plus the full
outer shell), unrelated to the binary system below.

## Create a binary system
Once Star 1's and Star 2's directories are both filled in (their
"Object name"/mesh-resolution fields aren't used for this), scroll down
to the "Binary system" group and press **"Create binary"**. This builds
both stars together as one combined, physically-positioned binary
system - correct orbital separation, Roche lobes, the Roche potential
landscape, a donor→accretor mass-transfer visualization, and more - all
in one object hierarchy parented under a shared "Binary" empty.

Optionally, set **"Star Surface Texture"** (just above the "Create
binary" button) to a real image file (e.g. a photo of the Sun) before
clicking Create, to replace the default procedural surface detail on
both stars with that texture, tinted by each star's own Teff color.

## Using the sidebar
Select any object Tulips3D created (a star, the "Binary" empty, a Roche
lobe, ...) and open the Sidebar's "Tulips3D" tab (View > Sidebar). What
you see depends on what's selected:

- **A single-star pie** shows its own MESA Profile dropdown (pick which
  quantity is colored on the cutaway), the Radial Scale mode (Rsun /
  Mass / log₁₀ Rsun), a Scale slider, a Time Index field, and rotation-
  arrow controls.
- **Anything belonging to a binary** (select the star, a Roche lobe, or
  the "Binary" empty itself - the same controls show regardless) shows
  several groups: Time, Binary System (overall scale, rotate-around-
  center-of-mass), Star options, Rotation, Roche Lobes, and Mass
  Transfer. Explore these - each has its own tooltip explaining what it
  does.

**Important - Time Index no longer follows the Timeline automatically.**
Older versions of this addon tied the visualization directly to
Blender's own current frame, so scrubbing the Timeline animated it for
free. That's no longer the case: every part of the visualization now
reads a plain **Time Index** number/slider (in the sidebar, at the top
of the binary/pie controls) instead, and that number does nothing on its
own as you change frames - you need to actually **animate it yourself**,
the same way you'd animate any other property in Blender:
1. Select the object, open the sidebar, find "Time Index".
2. Move the Timeline playhead to your first frame, set Time Index to
   its starting value, right-click the field and choose "Insert
   Keyframe" (or enable auto-keying first).
3. Move to a later frame, change Time Index to a later value, insert
   another keyframe.
4. Play the animation (or scrub the Timeline) - Time Index now
   interpolates between your keyframes, and the whole visualization
   follows it.

This is more work up front than the old automatic behavior, but gives
you full control over playback speed and direction independent of the
scene's own frame rate/range.

Now you can try this out in Blender :)
