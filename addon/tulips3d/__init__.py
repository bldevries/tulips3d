

if "bpy" in locals():
    import importlib
    importlib.reload(generate_nodes)
    importlib.reload(tulips3dGeometrySimple)
    importlib.reload(blender_keys_tulips)
else:
    from . import tulips3dGeometrySimple
    from . import generate_nodes
    from . import blender_keys_tulips as key


import bpy
from bpy.props import (
    FloatProperty,
    StringProperty,
    IntProperty,
    EnumProperty,
    CollectionProperty
)

import sys, os
from time import time
import numpy as np
import pickle

bl_info = {
    "name": "Tulips3D",
    "author": "B.L. de Vries",
    "version": (0, 0, 1.1),
    # Found via code review, not a user report: this was still (4, 5, 0)
    # even though setup_compositor_bloom (called unconditionally at the top
    # of both tulips3d_create_binary and tulips3d_create_star_profile_pie)
    # uses scene.compositing_node_group, a Blender 5.x-only API - the
    # Blender 4.5 compositor is a completely different, non-node-group
    # shape (scene.node_tree/use_nodes) with no such attribute at all, so
    # both of this addon's main operators would raise an immediate
    # AttributeError on 4.5. Bumped to match what every test this project
    # actually runs against (Blender 5.2 LTS).
    "blender": (5, 2, 0),          # <-- target version
    "location": "Properties > Scene",
    "description": "Adds a 3D visualisation of the output of the MESA stellar evolution code.",
    "category": "Object",
}

BLENDER_STAR_SCALE = 10.

# Mirrors DataPrepTulips3D.core_burning.BURN_STAGE_LABELS exactly (Ben:
# "MESA tracks the core temperature and density and it plots this showing
# which type of burning is happening (H, He, C and O)... could you add
# this to the prepped data?") - duplicated here rather than imported,
# since the addon deliberately has NO dependency on DataPrepTulips3D at
# all (it only needs bpy/numpy - see tulips3d-dataprep-tutorial memory).
CORE_BURNING_STAGE_LABELS = {0: "None", 1: "H", 2: "He", 3: "C", 4: "O"}

# Ben: "let's try this mass transfer along a previous route [the funnel
# tube]... for now remove the particles from the visualisation (leave
# them in the code)." Keeps tulips3d_create_binary from building the
# particle-pool object at all - flip back to True to re-enable it; the
# implementation itself (add_geo_nodes_particle_pool,
# make_particle_pool_mesh, create_material_particle_pool, and the
# massTransferParticleRate/massTransferFlowSpeed properties) is untouched.
#
# The funnel/tube itself (the "previous route" mentioned above -
# add_geo_nodes_mass_transfer_stream, make_mass_transfer_stream_mesh,
# create_material_mass_transfer_stream) was later removed entirely (Ben:
# "take the funnel approach for the mass transfer out of the code and
# UI... I want to build on this particle and curve method more") in
# favor of the donor->accretor guide-line Curve object (see
# add_donor_accretor_line_drivers) combined with Blender's own native
# Curve Guide particle physics, set up directly by the user in Blender's
# own Physics/Particle UI rather than baked into this addon. This CR3BP
# particle-pool approach stays dormant/untouched below, independent of
# that decision.
CREATE_MASS_TRANSFER_PARTICLES = False

# ######################################################
#
# ######################################################
def load_from_pickle(filepath):
    '''Reads a dict from a pickle file'''
    dbfile = open(filepath, 'rb')
    data_dict = pickle.load(dbfile)
    return data_dict

# ######################################################
# Compositor Bloom - Ben: "add a Compositor Node to it and add to the
# default node a Bloom node that makes the stars shine" (both the
# single-star pie and the binary visualisation). Blender 5.2's own
# compositor is now a node-GROUP system (same NodeTree family as
# Geometry/Shader node groups - `scene.compositing_node_group`, a
# reusable datablock in `bpy.data.node_groups`), not the old fixed
# per-scene "Render Layers -> Composite" pair from earlier Blender
# versions - `CompositorNodeComposite` doesn't even exist anymore,
# replaced by a plain `NodeGroupOutput` reading the group's own declared
# "Image" output socket. The Glare node's own long-standing `glare_type`
# Python enum property is ALSO gone in this version - "which glare
# effect" is now an input SOCKET of type NodeSocketMenu named "Type",
# whose valid values are the human-readable labels themselves (verified
# directly): 'Bloom', 'Ghosts', 'Streaks', 'Fog Glow', 'Simple Star',
# 'Sun Beams', 'Kernel' - not the old uppercase identifiers.
# ######################################################
def setup_compositor_bloom(scene):
    '''Ensures scene has a compositor node group with EXACTLY ONE
    'Bloom'-type Glare node in its output chain: Render Layers -> Bloom
    -> Group Output (and Viewer, for a live preview) - adding the whole
    chain if none exists yet.

    SELF-HEALING, not just idempotent - Ben hit this twice: "You now add
    two bloom nodes to the compositor nodes, only one is needed", then
    (after a first fix that only made NEW duplicates less likely, not
    already-existing ones go away) showed a screenshot of two Bloom
    nodes chained in series in the SAME tree, then "Just make this"
    with a screenshot of the correct single-Bloom target layout. Rather
    than keep chasing every possible way a second Bloom node could have
    appeared (redo-panel undo/rerun, manual duplication, etc.), this
    function now actively DETECTS and COLLAPSES any extra Bloom-type
    Glare nodes it finds back down to exactly one, every time it runs -
    an enforced end-state instead of a one-shot creation guard, so it
    repairs an already-broken file too, not just prevents new breakage.'''
    ng = scene.compositing_node_group
    if ng is None:
        # Reuse an existing tree with a Bloom node already in it if one
        # exists anywhere (e.g. scene.compositing_node_group itself got
        # reset by Blender's own undo without the datablock being
        # deleted - a real, confirmed scenario, not just theoretical).
        for ng_candidate in bpy.data.node_groups:
            if ng_candidate.bl_idname == 'CompositorNodeTree' and any(
                n.bl_idname == 'CompositorNodeGlare' for n in ng_candidate.nodes
            ):
                ng = ng_candidate
                scene.compositing_node_group = ng
                break

    if ng is None:
        ng = bpy.data.node_groups.new("Compositor", type='CompositorNodeTree')
        ng.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
        scene.compositing_node_group = ng
        rlayers = ng.nodes.new("CompositorNodeRLayers")
        out_node = ng.nodes.new("NodeGroupOutput")
        upstream_socket = rlayers.outputs['Image']
    else:
        out_node = next((n for n in ng.nodes if n.bl_idname == 'NodeGroupOutput'), None)
        if out_node is None:
            print("Warning: scene's own compositor node group has no Group Output node - "
                  "Bloom node not added (leaving the existing setup untouched).")
            return

        # --- Collapse any existing Glare nodes down to exactly one ---
        glare_nodes = [n for n in ng.nodes if n.bl_idname == 'CompositorNodeGlare']
        if len(glare_nodes) >= 1:
            keep = glare_nodes[0]
            keep.name = "Bloom"
            keep.label = "Bloom"
            keep.inputs['Type'].default_value = 'Bloom'
            for extra in glare_nodes[1:]:
                # Reconnect whatever fed the extra node directly to
                # whatever it fed, then remove it - keeps the rest of
                # the chain intact instead of just deleting blindly.
                upstream_link = extra.inputs['Image'].links[0] if extra.inputs['Image'].is_linked else None
                if upstream_link is not None:
                    for dl in list(extra.outputs['Image'].links):
                        ng.links.new(upstream_link.from_socket, dl.to_socket)
                ng.nodes.remove(extra)
            # Make sure Group Output AND Viewer both read from the one
            # surviving Bloom node, matching the intended layout exactly
            # - Ben: "remove the floating connection that is not going
            # anywhere" (a stray link off Bloom's own output, left over
            # from whatever earlier broken state produced the duplicate
            # in the first place - the reconnect loop above only
            # touches links belonging to the REMOVED nodes, not any
            # pre-existing stray link on the survivor itself). Clear
            # EVERY existing outgoing link from every output of the
            # kept node first (Image/Glare/Highlights - only Image
            # should ever be connected to anything), then add back
            # exactly the two wanted ones - guarantees no leftover
            # dangling link can survive, regardless of where it came
            # from.
            viewer = next((n for n in ng.nodes if n.bl_idname == 'CompositorNodeViewer'), None)
            if viewer is None:
                viewer = ng.nodes.new("CompositorNodeViewer")
            for out_socket in keep.outputs:
                for stray_link in list(out_socket.links):
                    ng.links.remove(stray_link)
            ng.links.new(keep.outputs['Image'], out_node.inputs[0])
            ng.links.new(keep.outputs['Image'], viewer.inputs[0])
            return

        if not out_node.inputs[0].is_linked:
            print("Warning: scene's own compositor node group has no recognizable output link - "
                  "Bloom node not added (leaving the existing setup untouched).")
            return
        upstream_socket = out_node.inputs[0].links[0].from_socket

    glare = ng.nodes.new("CompositorNodeGlare")
    glare.name = "Bloom"
    glare.label = "Bloom"
    glare.inputs['Type'].default_value = 'Bloom'
    ng.links.new(upstream_socket, glare.inputs['Image'])
    ng.links.new(glare.outputs['Image'], out_node.inputs[0])
    viewer = ng.nodes.new("CompositorNodeViewer")
    ng.links.new(glare.outputs['Image'], viewer.inputs[0])

# ######################################################
# OPERATOR: CREATE BINARY SYSTEM 
# ######################################################
class tulips3d_create_binary(bpy.types.Operator):
    """Operator to add Tulips3D star pie with profile data"""
    bl_idname = "object.tulips3d_create_binary"
    bl_label = "Create binary"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        settings = context.scene.Tulips3DSettingsUI
        print(f"Creating binary")

        setup_compositor_bloom(context.scene)

        # ---------------------------------------------
        # Create Meshes for Star 1 and RL1
        ob_name1 = settings.ob_name_star1
        directory1 = settings.dir_path_star1
        nr_Th1 = settings.mesh_th_nr_steps_star1
        d1 = load_from_pickle(os.path.join(directory1, "MESA_data_dict.pkl"))
        # Must match the ACTUAL baked Roche-lobe shape resolution (read here,
        # before the mesh is built) - not a hardcoded guess. A mismatch here
        # was a real bug: the two stars' tube tips wouldn't meet exactly at
        # L1 (see make_star_and_rochelobe's docstring for the full
        # explanation - a neighbour-lookup modulus computed from the wrong
        # path length).
        rl_shape_info_1 = d1[key.dir_structure].get(key.rochelobe_shape_filename_1)
        rl_n_theta_1, rl_n_phi_1 = 24, 24
        if rl_shape_info_1:
            rl_n_theta_1 = rl_shape_info_1["n_theta"]
            rl_n_phi_1 = rl_shape_info_1["n_phi"]
        ob_star1, RL_sphere1 = tulips3dGeometrySimple.make_star_and_rochelobe(\
            ob_name=ob_name1,\
            R=BLENDER_STAR_SCALE, \
            nr_R = d1[key.r_resolution], \
            nr_Th = nr_Th1, \
            phi_start = 0.0, phi_step=30.0/360*2*np.pi, verbose_timing=False,\
            rochelobe_x_sign=1.0, rochelobe_n_theta=rl_n_theta_1, rochelobe_n_phi=rl_n_phi_1,\
            )
        for i, (k, v) in enumerate(d1.items()): ob_star1[k] = v
        # The Roche lobe doesn't get the full data dict (it would double the
        # already-heavy per-object custom-property storage for no benefit) - just
        # the small info fields the sidebar needs when this object is selected.
        RL_sphere1[key.t_resolution] = d1.get(key.t_resolution, "unknown")
        RL_sphere1[key.t_resolution_orig] = d1.get(key.t_resolution_orig, "unknown")
        RL_sphere1[key.time_scale_type] = d1.get(key.time_scale_type, "unknown")

        # ---------------------------------------------
        # Create Meshes for Star 2 and RL2
        ob_name2 = settings.ob_name_star2
        directory2 = settings.dir_path_star2
        nr_Th2 = settings.mesh_th_nr_steps_star2
        d2 = load_from_pickle(os.path.join(directory2, "MESA_data_dict.pkl"))
        rl_shape_info_2 = d2[key.dir_structure].get(key.rochelobe_shape_filename_2)
        rl_n_theta_2, rl_n_phi_2 = 24, 24
        if rl_shape_info_2:
            rl_n_theta_2 = rl_shape_info_2["n_theta"]
            rl_n_phi_2 = rl_shape_info_2["n_phi"]
        ob_star2, RL_sphere2 = tulips3dGeometrySimple.make_star_and_rochelobe(\
            ob_name=ob_name2,\
            R=BLENDER_STAR_SCALE, \
            nr_R = d2[key.r_resolution], \
            nr_Th = nr_Th2, \
            phi_start = 0.0, phi_step=30.0/360*2*np.pi, verbose_timing=False,\
            rochelobe_x_sign=-1.0, rochelobe_n_theta=rl_n_theta_2, rochelobe_n_phi=rl_n_phi_2,\
            )
        for i, (k, v) in enumerate(d2.items()): ob_star2[k] = v
        RL_sphere2[key.t_resolution] = d2.get(key.t_resolution, "unknown")
        RL_sphere2[key.t_resolution_orig] = d2.get(key.t_resolution_orig, "unknown")
        RL_sphere2[key.time_scale_type] = d2.get(key.time_scale_type, "unknown")

        # ---------------------------------------------
        # Combine all the meshes in an empty
        # REUSE the existing "Binary" empty if one is already there, rather
        # than deleting it and creating a fresh one (unlike every other
        # object this function creates, which DOES delete-then-recreate via
        # delete_existing_object). Without this, rebuilding a second time in
        # the same session can't reuse the "Binary" name (Blender
        # auto-suffixes to "Binary.001"), which cascades into every child
        # object named empty.name + "_..." (donor-accretor line, frame
        # display, L2/L3 equipotential rings) also getting a new,
        # differently-prefixed name each time - see
        # [[tulips3d-stale-object-duplicate-bug]] for the original version
        # of this exact class of bug.
        #
        # DELETING it (tried first, then reverted) is actively WORSE than
        # the original bug: many child objects (L1/L2/L3 markers, Roche
        # lobe droplets, the potential surface, equipotential rings, the
        # donor-accretor line) have their own hide_viewport/hide_render
        # driven by add_visibility_toggle_driver's driver, whose variable
        # targets THIS SPECIFIC "Binary" object as its `id` - deleting that
        # object invalidates every one of those drivers on the OLD run's
        # objects (still alive at this point, not yet reached by their own
        # delete_existing_object call further down), which then evaluate
        # their "show" variable as 0/missing, forcing hide_viewport=True.
        # Once hidden, Object.select_set(True) silently no-ops (confirmed
        # directly: ob.select_get() stays False after calling it), so their
        # own later delete_existing_object("die_of_hide_viewport") call sees
        # context.selected_objects == [] and bpy.ops.object.delete() quietly
        # returns {'CANCELLED'} instead of raising - the object survives as
        # a permanent, never-visible-again orphan. Reusing the SAME "Binary"
        # object instance instead keeps every driver's target id valid
        # across rebuilds, since re-running the same add_*_driver calls on
        # the same paths is itself idempotent (driver_add reuses an
        # existing driver at that path rather than duplicating it).
        empty = bpy.data.objects.get("Binary")
        if empty is None:
            bpy.ops.object.empty_add(type="PLAIN_AXES")
            empty = bpy.context.active_object
            empty.name = "Binary"

        empty.select_set(True)
        ob_star1.select_set(True)
        RL_sphere1.select_set(True)
        ob_star2.select_set(True)
        RL_sphere2.select_set(True)
        bpy.context.view_layer.objects.active = empty
        bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
        bpy.ops.object.select_all(action='DESELECT')

        # binaryScale lives on the shared "Binary" empty (single source of truth),
        # and is exposed in the sidebar when any star/rochelobe child is selected -
        # see SIDEBAR_PT_tulips3d_panel.draw(). Every object's radius/distance Math
        # nodes get a driver reading this same property (add_binary_scale_driver in
        # generate_nodes.py), so one slider rescales the whole system together.
        empty.binaryScale = 0.01

        # Ben: "you can disable the Radial Scale setting in the binary
        # case (leave it for the pies, it works well there). In the
        # binary case you can set the Radial Scale by default to
        # Physical Radius in Rsun" - the underlying Mass/Rsun/LogR switch
        # mechanism (add_radial_scale_switch, see [[tulips3d-radial-
        # scale-system-wide]]) stays fully wired up for every object in
        # the binary, just locked to RSUN here and no longer exposed as a
        # sidebar control for binaries (see SIDEBAR_PT_tulips3d_panel.draw) -
        # the single-star pie's own "MESA Profile" section still exposes
        # its own object's radialCoordinateMode, untouched, and still
        # defaults to MASS as before.
        empty.radialCoordinateMode = 'RSUN'

        # ---------------------------------------------
        # ROTATE AROUND CM - Ben: "let the two stars rotate around the CM
        # ... rotating the whole binary system around the origin." Rotating
        # the "Binary" empty ITSELF carries every child (stars, Roche
        # lobes, labels, markers, arrows, potential surface, mass-transfer
        # stream) around together for free, since they're all positioned
        # in LOCAL space relative to it. Speed is artist-controlled
        # (rotationSpeed, rotations per Time Index step) but modulated by
        # the true relative orbital angular velocity (omega_orb, normalized
        # to its own run's max here) - NOT integrated over real elapsed
        # time (see add_orbital_rotation_driver's docstring for why a
        # first, fully-physical version of this was rejected: billions of
        # accumulated real orbits across the star's early, widely-spaced
        # frames). Toggled off by default (rotateAroundCM's own default) -
        # "system oriented as it is now, along the x axis".
        omega_orb_array = d1[key.data_t].get("omega_orb")
        if omega_orb_array is not None:
            omega_orb_normalized = np.asarray(omega_orb_array) / np.max(omega_orb_array)
            empty["binaryOmegaOrbNormalized"] = omega_orb_normalized.tolist()
            generate_nodes.add_orbital_rotation_driver(empty)
        else:
            print("Warning: 'omega_orb' not found in prepped data - "
                  "the Rotate Around CM toggle will have no effect.")

        # ---------------------------------------------
        # Start adding the GEO NODES and SHADERS
        star_radius_attr_name = "StarRadiusAttribute"
        Teff_attr_name = "TeffAttribute"

        # ---------------------------------------------
        # STAR 1
        text_dir1 = d1[key.dir_structure][key.texture_dir]
        text_path1 = os.path.join(directory1, text_dir1)
        
        data_t = d1[key.dir_structure][key.data_t_filename_and_max]
        rmax_units_label = "Rmax_Rsun" #"Rmax"
        Rmax_exr_filename = data_t[rmax_units_label]["filename"]
        Rmax_exr_max_val = data_t[rmax_units_label]["max_value"]
        Rmax_exr_path = os.path.join(text_path1, Rmax_exr_filename)
        # Captured under star-1-specific names since Rmax_exr_path/
        # Rmax_exr_max_val get reassigned by star 2's own block below (same
        # variable names reused per-star, matching r1/r2's own convention)
        # - needed again later for the mass-transfer stream, which needs
        # BOTH stars' own radius at once.
        Rmax1_exr_path, Rmax1_exr_max_val = Rmax_exr_path, Rmax_exr_max_val

        # Mass-coordinate ("Rmax") alternative to the physical-radius
        # ("Rmax_Rsun") texture above - same alt_radius_texture_path the
        # single-star pie already uses, now also wired into the binary's
        # own star_sph object (Ben: "This should work for both the pies
        # as well as the binary visualisations").
        Rmax_mass_exr_path1, Rmax_mass_exr_max_val1 = None, None
        if "Rmax" in data_t:
            Rmax_mass_exr_path1 = os.path.join(text_path1, data_t["Rmax"]["filename"])
            Rmax_mass_exr_max_val1 = data_t["Rmax"]["max_value"]

        Teff_exr_filename = data_t["colored_logTeff"]["filename"]
        Teff_exr_path = os.path.join(text_path1, Teff_exr_filename)
        print(os.path.isfile(Teff_exr_path), Teff_exr_path)

        # Distance of star 1 to the binary's center of mass, as a function of time
        # (computed in DataPrepTulips3D.mesa_data_interp.loadMesaHistory from
        # binary_separation/v_orb_1/v_orb_2). Center of mass sits at the origin;
        # star 1 is displaced to the -X side.
        r1_exr_path, r1_exr_max_val = None, None
        if "r1" in data_t:
            r1_exr_path = os.path.join(text_path1, data_t["r1"]["filename"])
            r1_exr_max_val = data_t["r1"]["max_value"]
        else:
            print("Warning: 'r1' not found in prepped data - star 1 will stay at the origin (no orbital separation).")

        generate_nodes.add_geo_nodes_profile(ob_star1, \
                    scale_radius=empty.binaryScale,\
                    radius_texture_path=Rmax_exr_path, \
                    texture_max_value=Rmax_exr_max_val, \
                    teff_texture_path=Teff_exr_path,\
                    star_radius_attr_name=star_radius_attr_name, \
                    Teff_attr_name=Teff_attr_name,\
                    distance_texture_path=r1_exr_path,\
                    distance_texture_max_value=r1_exr_max_val,\
                    distance_sign=-1.0,\
                    nr_of_files=d1.get(key.t_resolution, 498),\
                    binary_scale_source_obj=empty,\
                    base_mesh_radius=BLENDER_STAR_SCALE,\
                    alt_radius_texture_path=Rmax_mass_exr_path1,\
                    alt_radius_texture_max_value=Rmax_mass_exr_max_val1,\
                    radial_scale_mode_source_obj=empty,\
                    drive_object_location=True)
        material_name = ob_star1.name+"_Teff_mat"
        ob_star1.data.materials.append(
            generate_nodes.create_material_pie_shell(material_name, color_attr_name=Teff_attr_name, add_surface_detail=True, \
                emission_strength_source_obj=empty, time_index_source_obj=empty, \
                surface_texture_path=settings.star_surface_texture_path or None, \
                teff_toggle_source_obj=empty))

        # ---------------------------------------------
        # ROCHE LOBE STAR 1 - physically-shaped equipotential surface (see
        # DataPrepTulips3D.roche_lobe/testing/NOTES.md), not the old
        # Eggleton-scalar-radius ring. shape_texture_path/max_value/n_theta/
        # n_phi come from the rochelobe_shape_filename_1 dir_structure entry
        # baked by save_to_texture; radius_texture_path/texture_max_value are
        # unused in this mode (add_geo_nodes_profile ignores them when
        # shape_texture_path is given).
        star_nr = "1"
        mdot_exr_filename = data_t["log_abs_mdot"]["filename"]
        mdot_exr_path = os.path.join(text_path1, mdot_exr_filename)
        print(os.path.isfile(mdot_exr_path), mdot_exr_path)

        # rl_shape_info_1/rl_n_theta_1/rl_n_phi_1 already looked up above
        # (needed early, before make_star_and_rochelobe built the mesh) -
        # just extract the path/max_value here.
        rl_shape_path_1, rl_shape_max_1 = None, None
        if rl_shape_info_1:
            rl_shape_path_1 = os.path.join(text_path1, rl_shape_info_1["filename"])
            rl_shape_max_1 = rl_shape_info_1["max_value"]
        else:
            print("Warning: Roche lobe shape grid not found in prepped data for star 1 - "
                  "the Roche lobe mesh will not be deformed (stays at its rest/unit shape).")

        generate_nodes.add_geo_nodes_profile(RL_sphere1, \
                    scale_radius=empty.binaryScale,\
                    radius_texture_path=None, texture_max_value=1.0, teff_texture_path=mdot_exr_path,\
                    star_radius_attr_name=star_radius_attr_name, \
                    Teff_attr_name="Mdot_attr",\
                    distance_texture_path=r1_exr_path,\
                    distance_texture_max_value=r1_exr_max_val,\
                    distance_sign=-1.0,\
                    nr_of_files=d1.get(key.t_resolution, 498),\
                    binary_scale_source_obj=empty,\
                    base_mesh_radius=BLENDER_STAR_SCALE,\
                    radial_scale_mode_source_obj=empty,\
                    shape_texture_path=rl_shape_path_1, shape_texture_max_value=rl_shape_max_1,\
                    shape_n_theta=rl_n_theta_1, shape_n_phi=rl_n_phi_1)
        material_name = RL_sphere1.name+"_rochelobe_mat"
        rl1_mat = generate_nodes.create_material_pie_shell(
            material_name, color_attr_name="Mdot_attr", transparency=empty.rochelobeTransparency)
        RL_sphere1.data.materials.append(rl1_mat)
        generate_nodes.add_rochelobe_transparency_driver(rl1_mat, empty)

        # ---------------------------------------------
        # "M1" label above star 1 - tracks the star's own orbital offset AND
        # current radius (so it stays a fixed height above the surface as
        # the star grows/shrinks, not a fixed world-space height), scales
        # with binaryScale like everything else, and faces the y direction
        # (Ben's explicit request) rather than tracking the camera.
        if r1_exr_path is not None:
            m1_label = generate_nodes.create_star_label(
                ob_name1 + "_M1_label", "M1",
                radius_texture_path=Rmax_exr_path, radius_texture_max_value=Rmax_exr_max_val,
                distance_texture_path=r1_exr_path, distance_texture_max_value=r1_exr_max_val, distance_sign=-1.0,
                nr_of_files=d1.get(key.t_resolution, 498), x_offset=0.4,
                binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,
                radial_scale_mode_source_obj=empty)
            m1_label.parent = empty
            generate_nodes.add_visibility_toggle_driver(m1_label, empty, "showStarLabels")
        else:
            print("Warning: 'r1' not found in prepped data - M1 label not created.")

        # ---------------------------------------------
        # STAR 2
        text_dir2 = d2[key.dir_structure][key.texture_dir]
        text_path2 = os.path.join(directory2, text_dir2)
        
        data_t2 = d2[key.dir_structure][key.data_t_filename_and_max]
        rmax_units_label = "Rmax_Rsun" #"Rmax"
        Rmax_exr_filename = data_t2[rmax_units_label]["filename"]
        Rmax_exr_max_val = data_t2[rmax_units_label]["max_value"]
        Rmax_exr_path = os.path.join(text_path2, Rmax_exr_filename)
        Rmax2_exr_path, Rmax2_exr_max_val = Rmax_exr_path, Rmax_exr_max_val

        Rmax_mass_exr_path2, Rmax_mass_exr_max_val2 = None, None
        if "Rmax" in data_t2:
            Rmax_mass_exr_path2 = os.path.join(text_path2, data_t2["Rmax"]["filename"])
            Rmax_mass_exr_max_val2 = data_t2["Rmax"]["max_value"]

        Teff_exr_filename = data_t2["colored_logTeff"]["filename"]
        Teff_exr_path = os.path.join(text_path2, Teff_exr_filename)
        print(os.path.isfile(Teff_exr_path), Teff_exr_path)

        # Distance of star 2 to the binary's center of mass, as a function of time.
        # Star 2 is displaced to the +X side, opposite star 1.
        r2_exr_path, r2_exr_max_val = None, None
        if "r2" in data_t2:
            r2_exr_path = os.path.join(text_path2, data_t2["r2"]["filename"])
            r2_exr_max_val = data_t2["r2"]["max_value"]
        else:
            print("Warning: 'r2' not found in prepped data - star 2 will stay at the origin (no orbital separation).")

        generate_nodes.add_geo_nodes_profile(ob_star2, \
                    scale_radius=empty.binaryScale,\
                    radius_texture_path=Rmax_exr_path, \
                    texture_max_value=Rmax_exr_max_val, \
                    teff_texture_path=Teff_exr_path,\
                    star_radius_attr_name=star_radius_attr_name, \
                    Teff_attr_name=Teff_attr_name,\
                    distance_texture_path=r2_exr_path,\
                    distance_texture_max_value=r2_exr_max_val,\
                    distance_sign=1.0,\
                    nr_of_files=d2.get(key.t_resolution, 498),\
                    binary_scale_source_obj=empty,\
                    base_mesh_radius=BLENDER_STAR_SCALE,\
                    alt_radius_texture_path=Rmax_mass_exr_path2,\
                    alt_radius_texture_max_value=Rmax_mass_exr_max_val2,\
                    radial_scale_mode_source_obj=empty,\
                    drive_object_location=True)
        material_name = ob_star2.name+"_Teff_mat"
        ob_star2.data.materials.append(
            generate_nodes.create_material_pie_shell(material_name, \
                color_attr_name=Teff_attr_name, add_surface_detail=True, \
                emission_strength_source_obj=empty, time_index_source_obj=empty, \
                surface_texture_path=settings.star_surface_texture_path or None, \
                teff_toggle_source_obj=empty))

        # ---------------------------------------------
        # ROCHE LOBE STAR 2 - see the star 1 section above for the full
        # explanation of the shape-texture mode.
        star_nr = "2"
        mdot_exr_filename = data_t2["log_abs_mdot"]["filename"]
        mdot_exr_path = os.path.join(text_path2, mdot_exr_filename)
        print(os.path.isfile(mdot_exr_path), mdot_exr_path)

        # rl_shape_info_2/rl_n_theta_2/rl_n_phi_2 already looked up above
        # (needed early, before make_star_and_rochelobe built the mesh) -
        # just extract the path/max_value here.
        rl_shape_path_2, rl_shape_max_2 = None, None
        if rl_shape_info_2:
            rl_shape_path_2 = os.path.join(text_path2, rl_shape_info_2["filename"])
            rl_shape_max_2 = rl_shape_info_2["max_value"]
        else:
            print("Warning: Roche lobe shape grid not found in prepped data for star 2 - "
                  "the Roche lobe mesh will not be deformed (stays at its rest/unit shape).")

        generate_nodes.add_geo_nodes_profile(RL_sphere2, \
                    scale_radius=empty.binaryScale,\
                    radius_texture_path=None, \
                    texture_max_value=1.0, \
                    teff_texture_path=mdot_exr_path,\
                    star_radius_attr_name=star_radius_attr_name, \
                    Teff_attr_name="Mdot_attr",\
                    distance_texture_path=r2_exr_path,\
                    distance_texture_max_value=r2_exr_max_val,\
                    distance_sign=1.0,\
                    nr_of_files=d2.get(key.t_resolution, 498),\
                    binary_scale_source_obj=empty,\
                    base_mesh_radius=BLENDER_STAR_SCALE,\
                    radial_scale_mode_source_obj=empty,\
                    shape_texture_path=rl_shape_path_2, shape_texture_max_value=rl_shape_max_2,\
                    shape_n_theta=rl_n_theta_2, shape_n_phi=rl_n_phi_2)
        material_name = RL_sphere2.name+"_rochelobe_mat"
        rl2_mat = generate_nodes.create_material_pie_shell(
            material_name, color_attr_name="Mdot_attr", transparency=empty.rochelobeTransparency)
        RL_sphere2.data.materials.append(rl2_mat)
        generate_nodes.add_rochelobe_transparency_driver(rl2_mat, empty)

        # ---------------------------------------------
        # "M2" label above star 2 - see the M1 section above for the full
        # explanation.
        if r2_exr_path is not None:
            m2_label = generate_nodes.create_star_label(
                ob_name2 + "_M2_label", "M2",
                radius_texture_path=Rmax_exr_path, radius_texture_max_value=Rmax_exr_max_val,
                distance_texture_path=r2_exr_path, distance_texture_max_value=r2_exr_max_val, distance_sign=1.0,
                nr_of_files=d2.get(key.t_resolution, 498), x_offset=0.4,
                binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,
                radial_scale_mode_source_obj=empty)
            m2_label.parent = empty
            generate_nodes.add_visibility_toggle_driver(m2_label, empty, "showStarLabels")
        else:
            print("Warning: 'r2' not found in prepped data - M2 label not created.")

        # ---------------------------------------------
        # ROTATION ARROWS - one per star, pointing straight up (+Z - the
        # project-wide "spin axis" convention, see
        # add_geo_nodes_rotation_arrow's docstring), length scaled to that
        # star's own current surface rotation rate (Ben: "if there is
        # rotation of the stars, visualise the rotation of the stars by
        # showing the rotation vector above them... make the arrow longer
        # if the rotation is faster"). Absent entirely - not just hidden -
        # for a star with no rotation data at all (Ben: "if there is no
        # rotation data for the stars, do not show the arrow"), e.g. a
        # MESA run with rotation physics off (DataPrepTulips3D.
        # loadMesaProfileScalarSurface returns None for that star, so
        # "omega_surf" is simply absent from data_t/data_t2, same idiom as
        # every other optional quantity in this function). Both arrows
        # share ONE physical reference scale (the larger of the two stars'
        # own max surface omega, not each independently normalized to its
        # own history) so they're directly comparable to each other, not
        # just internally self-consistent.
        omega_info_1 = data_t.get("omega_surf")
        omega_info_2 = data_t2.get("omega_surf")
        omega_reference_max = max(
            [info["max_value"] for info in (omega_info_1, omega_info_2) if info is not None],
            default=None)

        for arrow_star_nr, omega_info, dist_path, dist_max, dist_sign, rmax_path, rmax_max, d_star, ob_name_star, text_path_star in (
            (1, omega_info_1, r1_exr_path, r1_exr_max_val, -1.0, Rmax1_exr_path, Rmax1_exr_max_val, d1, ob_name1, text_path1),
            (2, omega_info_2, r2_exr_path, r2_exr_max_val, 1.0, Rmax2_exr_path, Rmax2_exr_max_val, d2, ob_name2, text_path2),
        ):
            if omega_info is not None:
                omega_exr_path = os.path.join(text_path_star, omega_info["filename"])

                arrow = tulips3dGeometrySimple.make_rotation_arrow_mesh(f"{ob_name_star}_rotation_arrow")
                arrow.select_set(True)
                empty.select_set(True)
                bpy.context.view_layer.objects.active = empty
                bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
                bpy.ops.object.select_all(action='DESELECT')

                generate_nodes.add_geo_nodes_rotation_arrow(
                    arrow,
                    omega_texture_path=omega_exr_path, omega_texture_max_value=omega_info["max_value"],
                    omega_reference_max=omega_reference_max,
                    radius_texture_path=rmax_path, radius_texture_max_value=rmax_max,
                    distance_texture_path=dist_path, distance_texture_max_value=dist_max, distance_sign=dist_sign,
                    nr_of_files=d_star.get(key.t_resolution, 498),
                    binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,
                    arrow_scale_source_obj=empty, radial_scale_mode_source_obj=empty)

                arrow.data.materials.append(
                    generate_nodes.create_material_rotation_arrow(arrow.name + "_mat"))
                generate_nodes.add_visibility_toggle_driver(arrow, empty, "showRotationArrows")
            else:
                print(f"Warning: 'omega_surf' not found in prepped data for star {arrow_star_nr} - "
                      f"rotation arrow not created (rotation physics was probably off for this run).")

        # ---------------------------------------------
        # L1 (inner Lagrangian) point marker - sits between the two stars,
        # where the two Roche lobes physically meet (see roche_lobe.py /
        # add_geo_nodes_l1_marker). L1_dist_from_CM is computed identically
        # in both stars' own prep passes (same reasoning as r1/r2 both being
        # present in each star's own data_t), so either d1 or d2 works -
        # arbitrarily uses d1's.
        l1_marker = None
        l1_info = data_t.get("L1_dist_from_CM")
        if l1_info:
            l1_exr_path = os.path.join(text_path1, l1_info["filename"])
            l1_exr_max_val = l1_info["max_value"]

            l1_marker = tulips3dGeometrySimple.make_sphere(ob_name1+"_L1_marker", 1.0)
            l1_marker["pie_type"] = "l1_marker"
            l1_marker.select_set(True)
            empty.select_set(True)
            bpy.context.view_layer.objects.active = empty
            bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
            bpy.ops.object.select_all(action='DESELECT')

            generate_nodes.add_geo_nodes_l1_marker(l1_marker, \
                        distance_texture_path=l1_exr_path, distance_texture_max_value=l1_exr_max_val,\
                        nr_of_files=d1.get(key.t_resolution, 498),\
                        binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,\
                        marker_scale_source_obj=empty, radial_scale_mode_source_obj=empty)

            l1_mat = bpy.data.materials.new(l1_marker.name+"_mat")
            l1_mat.use_nodes = True
            l1_mat.node_tree.nodes.clear()
            l1_emission = l1_mat.node_tree.nodes.new("ShaderNodeEmission")
            l1_emission.inputs[0].default_value = (1.0, 1.0, 0.4, 1.0)  # bright yellow-white, distinct from any star's Teff hue
            l1_emission.inputs[1].default_value = 3.0
            l1_output = l1_mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
            l1_mat.node_tree.links.new(l1_emission.outputs[0], l1_output.inputs[0])
            l1_marker.data.materials.append(l1_mat)
        else:
            print("Warning: 'L1_dist_from_CM' not found in prepped data - L1 marker not created.")

        # ---------------------------------------------
        # L2/L3 (outer Lagrangian) point markers - same construction as the
        # L1 marker above (Ben: "make a marker for the L2 and L3 locations
        # just as for the L1"), just reusing add_geo_nodes_l1_marker as-is:
        # it's already fully generic (any signed distance-from-CM texture,
        # no L1-specific assumption baked in), so no new geo-nodes function
        # is needed - just the new L2_dist_from_CM/L3_dist_from_CM textures.
        lx_markers = {}  # label -> marker object, needed again below to Z-lift onto the potential landscape
        for marker_key, label, color in (
            ("L2_dist_from_CM", "L2", (1.0, 0.55, 0.1, 1.0)),   # orange, matches no other element - distinct from the now-all-yellow equipotential rings
            ("L3_dist_from_CM", "L3", (0.85, 0.2, 0.75, 1.0)),  # magenta
        ):
            marker_info = data_t.get(marker_key)
            if marker_info:
                marker_exr_path = os.path.join(text_path1, marker_info["filename"])
                marker_exr_max_val = marker_info["max_value"]

                lx_marker = tulips3dGeometrySimple.make_sphere(f"{ob_name1}_{label}_marker", 1.0)
                lx_marker["pie_type"] = f"{label.lower()}_marker"
                lx_marker.select_set(True)
                empty.select_set(True)
                bpy.context.view_layer.objects.active = empty
                bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
                bpy.ops.object.select_all(action='DESELECT')

                generate_nodes.add_geo_nodes_l1_marker(lx_marker, \
                            distance_texture_path=marker_exr_path, distance_texture_max_value=marker_exr_max_val,\
                            nr_of_files=d1.get(key.t_resolution, 498),\
                            binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,\
                            marker_scale_source_obj=empty, radial_scale_mode_source_obj=empty)

                lx_mat = bpy.data.materials.new(lx_marker.name+"_mat")
                lx_mat.use_nodes = True
                lx_mat.node_tree.nodes.clear()
                lx_emission = lx_mat.node_tree.nodes.new("ShaderNodeEmission")
                lx_emission.inputs[0].default_value = color
                lx_emission.inputs[1].default_value = 3.0
                lx_output = lx_mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
                lx_mat.node_tree.links.new(lx_emission.outputs[0], lx_output.inputs[0])
                lx_marker.data.materials.append(lx_mat)
                lx_markers[label] = lx_marker
            else:
                print(f"Warning: '{marker_key}' not found in prepped data - {label} marker not created.")

        # ---------------------------------------------
        # Full 3D transparent Roche-lobe "droplet" surface, one per star - an
        # ADDITIONAL object alongside (not a replacement for) RL_sphere1/2's
        # own flat tube and its "..._L1_equipotential" duplicate on the
        # potential-surface landscape below (Ben: "change the
        # Star_Pie_?_rochelobe_sph_L1_equipotential for both stars to be a
        # three dimensional 'spherical' surface... make the rochelobe
        # transparent so you can see the stars inside... leave the
        # equipotentials in the grid unchanged" - the "_L1_equipotential"
        # name was already taken by the landscape ring, so this gets its own
        # distinct name, "..._droplet", rather than colliding with/replacing
        # it as an earlier pass here mistakenly did). Positioned AT the star
        # itself (same r1/r2 distance-from-CM as RL_sphere1/2), not on the
        # landscape, so the actual star surface is directly comparable to -
        # and, once large enough, visible poking through - its own Roche
        # lobe.
        for rl_sphere, rl_shape_path, rl_shape_max, rl_n_theta, rl_n_phi, dist_path, dist_max, dist_sign, rl_x_sign, d_star in (
            (RL_sphere1, rl_shape_path_1, rl_shape_max_1, rl_n_theta_1, rl_n_phi_1, r1_exr_path, r1_exr_max_val, -1.0, 1.0, d1),
            (RL_sphere2, rl_shape_path_2, rl_shape_max_2, rl_n_theta_2, rl_n_phi_2, r2_exr_path, r2_exr_max_val, 1.0, -1.0, d2),
        ):
            if rl_shape_path is not None and dist_path is not None:
                droplet = tulips3dGeometrySimple.make_roche_lobe_mesh(
                    rl_sphere.name + "_droplet", n_theta=rl_n_theta, n_phi=rl_n_phi)
                droplet.select_set(True)
                empty.select_set(True)
                bpy.context.view_layer.objects.active = empty
                bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
                bpy.ops.object.select_all(action='DESELECT')

                generate_nodes.add_geo_nodes_rochelobe_droplet(
                    droplet,
                    shape_texture_path=rl_shape_path, shape_texture_max_value=rl_shape_max,
                    shape_n_theta=rl_n_theta, shape_n_phi=rl_n_phi,
                    distance_texture_path=dist_path, distance_texture_max_value=dist_max,
                    distance_sign=dist_sign, x_sign=rl_x_sign,
                    nr_of_files=d_star.get(key.t_resolution, 498),
                    binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,
                    radial_scale_mode_source_obj=empty)

                droplet_mat = generate_nodes.create_material_rochelobe_droplet(
                    droplet.name + "_mat", transparency=empty.rochelobeTransparency)
                droplet.data.materials.append(droplet_mat)
                generate_nodes.add_rochelobe_transparency_driver(droplet_mat, empty)
                generate_nodes.add_visibility_toggle_driver(droplet, empty, "showRocheLobeDroplets")
            else:
                print(f"Warning: Roche lobe shape grid and/or distance-from-CM data not found for "
                      f"'{rl_sphere.name}' - 3D Roche lobe droplet not created.")

        # ---------------------------------------------
        # MASS TRANSFER - log_abs_mdot is computed identically in both
        # stars' own prep passes (same reasoning as
        # L1_dist_from_CM/phi_l1_softened above), so either d1 or d2's copy
        # works - arbitrarily uses d1's. Historically this block also built
        # a funnel/tube object connecting the two stars' own surfaces (Ben:
        # "make a connection between the two stars ... that visualizes the
        # mass transfer"); that was removed (Ben: "take the funnel approach
        # for the mass transfer out of the code and UI... I want to build
        # on this particle and curve method more") in favor of the
        # donor->accretor guide line + Curve Guide particle physics (see
        # CREATE_MASS_TRANSFER_PARTICLES's own comment above) - only the
        # mdot calibration below (still needed by the dormant CR3BP
        # particle-pool code just below it) remains from that block.
        mdot_info = data_t.get("log_abs_mdot")
        mdot_raw_array = None
        if mdot_info and r1_exr_path is not None and r2_exr_path is not None:
            mdot_exr_path_stream = os.path.join(text_path1, mdot_info["filename"])
            mdot_exr_max_val_stream = mdot_info["max_value"]
            # The actual per-frame min/max of THIS run's own log_abs_mdot,
            # read straight from the raw (unbaked) array - calibrates the
            # opacity ramp to this dataset's own dynamic range (a fixed
            # constant threshold would either never look transparent, or
            # never look opaque, depending on how active this particular
            # binary's mass transfer happens to be).
            mdot_raw_array = np.array(d1[key.data_t]["log_abs_mdot"])
            mdot_data_min = float(mdot_raw_array.min())
            mdot_data_max = float(mdot_raw_array.max())
            # Also baked directly onto the empty as a plain custom
            # ID-property list (Ben: "add a mass transfer threshold to the
            # UI sidebar... set the scale... to 0.0 [or] (0.2, 0.2, 0.2)")
            # - read back later by add_mass_transfer_particle_scale_driver
            # via a SCRIPTED driver on ParticleMassTransfer's own scale, the
            # same array-baked-as-custom-property technique
            # add_orbital_rotation_driver already uses for
            # "binaryOmegaOrbNormalized" (an object-transform property can't
            # sample an animated image texture directly).
            empty["massTransferMdotArray"] = mdot_raw_array.tolist()

            # --- Mass-transfer PARTICLE stream (Ben: "I want the donor to
            # emit particles towards the accretor... nr of particles should
            # be proportional to the mass transfer... governed by the
            # potential you calculated... start with a slow launch seed so
            # that particles get captured (through a rosette)... let's take
            # out the Coriolis force... show the mass transfer between the
            # stars") - built from a pre-baked trajectory pool (see
            # DataPrepTulips3D.mass_transfer_particles.bake_particle_pool /
            # generate_nodes.add_geo_nodes_particle_pool's own docstrings for
            # the two-clock design). Reuses this same block's mdot
            # calibration (mdot_data_min/max) for the particles' live count.
            pool_info = d1[key.dir_structure].get(key.particle_pool_filename)
            if CREATE_MASS_TRANSFER_PARTICLES and pool_info:
                pool_exr_path = os.path.join(text_path1, pool_info["filename"])
                particles = tulips3dGeometrySimple.make_particle_pool_mesh(
                    empty.name + "_mass_transfer_particles", n_particles=pool_info["n_particles"])
                particles.select_set(True)
                empty.select_set(True)
                bpy.context.view_layer.objects.active = empty
                bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
                bpy.ops.object.select_all(action='DESELECT')

                generate_nodes.add_geo_nodes_particle_pool(
                    particles,
                    pool_texture_path=pool_exr_path,
                    pool_x_max_value=pool_info["x_max_value"], pool_y_max_value=pool_info["y_max_value"],
                    pool_z_max_value=pool_info["z_max_value"],
                    n_particles=pool_info["n_particles"], n_local_steps=pool_info["n_local_steps"],
                    n_keyframes=pool_info["n_keyframes"], n_frames_total=d1.get(key.t_resolution, 498),
                    r1_texture_path=r1_exr_path, r1_texture_max_value=r1_exr_max_val,
                    mdot_texture_path=mdot_exr_path_stream, mdot_texture_max_value=mdot_exr_max_val_stream,
                    mdot_data_min=mdot_data_min, mdot_data_max=mdot_data_max,
                    nr_of_files=d1.get(key.t_resolution, 498),
                    binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,
                    rate_source_obj=empty, flow_speed_source_obj=empty)

                particles.data.materials.append(
                    generate_nodes.create_material_particle_pool(particles.name + "_mat"))
                generate_nodes.add_visibility_toggle_driver(particles, empty, "showMassTransferParticles")
            elif not CREATE_MASS_TRANSFER_PARTICLES:
                print("Mass transfer particle stream disabled (CREATE_MASS_TRANSFER_PARTICLES=False) - "
                      "use the donor->accretor guide line as a Curve Guide force field instead.")
            else:
                print("Warning: particle pool data not found in prepped data - "
                      "mass transfer particle stream not created.")
        else:
            print("Warning: 'log_abs_mdot' and/or r1/r2 not found in prepped data - "
                  "mass transfer mdot calibration not available.")

        # ---------------------------------------------
        # DONOR->ACCRETOR GUIDE LINE - a real Blender Curve object with a
        # genuine 2-point Bezier spline, positioned via ordinary property
        # DRIVERS on the spline's own point/handle coordinates (NOT a
        # Geometry Nodes modifier, unlike every other object built in
        # this function) - Ben: "add ... a BezierCurve that is straight
        # and has one endpoint fixed on star1 and the other endpoint on
        # star2 ... I want a bezier curve, because I want to make it into
        # a Force Field using Curve Guide. That is not possible like this
        # because the line is generated by geometry nodes and has no
        # vertices" - see add_donor_accretor_line_drivers's own docstring
        # for the full "drivers can't sample an image texture, so a
        # SCRIPTED driver reads image.pixels directly in Python instead"
        # explanation. (Briefly changed to run star1's own surface -> the
        # L1 point instead, then reverted back to star1->star2 - Ben:
        # "can you then revert a previous change for the curve... I want
        # it again from M1 to M2 now.") Independent of mdot/log_abs_mdot
        # (unlike the funnel/particles above) - only needs each star's own
        # distance-from-CM + own-radius textures, both unconditionally
        # available whenever r1/r2 themselves are.
        if r1_exr_path is not None and r2_exr_path is not None:
            donor_line = tulips3dGeometrySimple.make_donor_accretor_line(
                empty.name + "_donor_accretor_line")
            donor_line.select_set(True)
            empty.select_set(True)
            bpy.context.view_layer.objects.active = empty
            bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
            bpy.ops.object.select_all(action='DESELECT')

            generate_nodes.add_donor_accretor_line_drivers(
                donor_line,
                r1_texture_path=r1_exr_path, r1_texture_max_value=r1_exr_max_val,
                r2_texture_path=r2_exr_path, r2_texture_max_value=r2_exr_max_val,
                radius1_texture_path=Rmax1_exr_path, radius1_texture_max_value=Rmax1_exr_max_val,
                radius2_texture_path=Rmax2_exr_path, radius2_texture_max_value=Rmax2_exr_max_val,
                nr_of_files=d1.get(key.t_resolution, 498),
                binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)

            donor_line.data.materials.append(
                generate_nodes.create_material_donor_accretor_line(donor_line.name + "_mat"))

            # Curve-native thickness (data.bevel_depth, not a geo-nodes
            # Set Curve Radius) - same two-variable combined-driver shape
            # as add_geo_nodes_l1_marker's own marker_scale_node, so one
            # sidebar slider (donorAccretorLineRadius) resizes it,
            # combined with the shared binaryScale.
            dr_bevel = donor_line.data.driver_add("bevel_depth").driver
            var_radius = dr_bevel.variables.new()
            var_radius.name = "radius"
            var_radius.targets[0].id_type = 'OBJECT'
            var_radius.targets[0].id = empty
            var_radius.targets[0].data_path = "donorAccretorLineRadius"
            var_scale3 = dr_bevel.variables.new()
            var_scale3.name = "scale"
            var_scale3.targets[0].id_type = 'OBJECT'
            var_scale3.targets[0].id = empty
            var_scale3.targets[0].data_path = "binaryScale"
            dr_bevel.expression = f"{BLENDER_STAR_SCALE} * radius * scale"

            generate_nodes.add_visibility_toggle_driver(donor_line, empty, "showDonorAccretorLine")

            # --- Particle system on the donor + Curve Guide field on the
            # line above, so a real Blender-physics mass-transfer stream
            # is ready to go with no manual setup - Ben: "When creating a
            # binary visualisation, I want a particle system on the donor
            # star and set gravity in the Field Weights by default to
            # zero. Then put a Force Field, type=Curve Guide, on the
            # Donor-Accretor line." Verified directly (headless) that a
            # particle system added to ob_star1 gets its own modifier
            # placed AFTER ob_star1's existing Geometry Nodes modifier in
            # the stack, so particles emit from the star's real
            # EVALUATED (properly scaled/positioned) surface - not the
            # tiny unit-sphere base mesh - matching donor_line's own
            # real-world position exactly (both ultimately trace back to
            # the same object.location fix - see
            # [[tulips3d-star-force-field-location]]). Everything else
            # about the particle system/field is left at Blender's own
            # defaults - only gravity and the field type were actually
            # requested.
            #
            # Particle system: added directly via obj.modifiers.new(type=
            # 'PARTICLE_SYSTEM') - a pure data-API call, NOT
            # bpy.ops.object.particle_system_add() - a real bug found in
            # Ben's own interactive Blender session (IndexError on
            # ob_star1.particle_systems[-1]): the operator's own poll()
            # depends on the target object being properly
            # selected/active in the CURRENT context, which held up in a
            # totally fresh headless scene but silently no-op'd
            # ('CANCELLED', nothing added) in Ben's real session even
            # after first adding an explicit select_all/select_set fix -
            # switching to the modifier-API call sidesteps context/
            # selection/poll entirely (verified directly: works even
            # with no active object and nothing selected at all).
            # Creating the modifier this way appends it to the END of
            # obj.modifiers, same as the operator - still lands AFTER
            # ob_star1's existing Geometry Nodes modifier, so particles
            # still emit from the star's real evaluated surface exactly
            # as before (re-verified).
            # Instance-object sphere the particles render as - Ben: "add
            # a UV Sphere to the scene. Call the sphere object
            # 'ParticleMassTransfer' and add it to the Binary empty
            # object in the outliner. Place the ParticleMassTransfer
            # object at z=100 out of sight." A literal, non-prefixed
            # name (unlike every other object here, which gets
            # empty.name-prefixed) per Ben's own explicit naming -
            # reuses tulips3dGeometrySimple.make_sphere (the same
            # helper the L1/L2/L3 markers already use), which also
            # handles deleting a stale old one on rebuild.
            particle_instance_ob = tulips3dGeometrySimple.make_sphere("ParticleMassTransfer", 1.0)
            particle_instance_ob.select_set(True)
            empty.select_set(True)
            bpy.context.view_layer.objects.active = empty
            bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
            bpy.ops.object.select_all(action='DESELECT')
            particle_instance_ob.location = (0.0, 0.0, 100.0)
            # Scale is now LIVE, not a static (0.2, 0.2, 0.2) constant -
            # Ben: "add a mass transfer threshold to the UI sidebar...
            # When mdot is below this threshold set the scale... to
            # 0.0. When it is above or equal to the threshold set the
            # scale to (0.2, 0.2, 0.2)." Needs this frame's own baked
            # mdot array (see just above) - falls back to the previous
            # static (0.2, 0.2, 0.2) if that data wasn't available at all
            # (e.g. log_abs_mdot missing from this dataset).
            if mdot_raw_array is not None:
                generate_nodes.add_mass_transfer_particle_scale_driver(particle_instance_ob, empty)
            else:
                particle_instance_ob.scale = (0.2, 0.2, 0.2)
                print("Warning: 'log_abs_mdot' not found in prepped data - "
                      "ParticleMassTransfer scale left at a static (0.2, 0.2, 0.2), "
                      "not gated by the Mdot Threshold.")
            particle_instance_ob.data.materials.clear()
            particle_instance_ob.data.materials.append(
                generate_nodes.create_material_particle_mass_transfer(
                    particle_instance_ob.name + "_mat", emission_strength_source_obj=empty))

            mod = ob_star1.modifiers.new(name="ParticleSystem", type='PARTICLE_SYSTEM')
            donor_psys = mod.particle_system
            donor_psys.name = "MassTransferParticles"
            donor_psys.settings.name = ob_star1.name + "_mass_transfer_particles"
            donor_psys.settings.effector_weights.gravity = 0.0
            # Render each particle as the ParticleMassTransfer sphere
            # above (Ben: "set the Render option 'Render as' to
            # object... put the ParticleMassTransfer object into the
            # 'Instance Object' setting. Set 'Scale Randomness' to 0.8
            # by default. Set the 'Scale' to 0.01 by default.")
            donor_psys.settings.render_type = 'OBJECT'
            donor_psys.settings.instance_object = particle_instance_ob
            donor_psys.settings.particle_size = 0.02
            donor_psys.settings.size_random = 0.8
            # Ben: "In the particle system set Number to 10000" - the
            # Emission panel's own particle count.
            donor_psys.settings.count = 10000

            # Force Field: unlike the particle system above, there is no
            # data-API way to create a NEW FieldSettings on an object
            # (obj.field is None until an operator instantiates it) -
            # forcefield_toggle() is genuinely required here. Still
            # apply the same "select AND make active" fix as before for
            # this one, since its own poll does need that.
            bpy.ops.object.select_all(action='DESELECT')
            donor_line.select_set(True)
            bpy.context.view_layer.objects.active = donor_line
            bpy.ops.object.forcefield_toggle()
            if donor_line.field is None:
                print("Warning: bpy.ops.object.forcefield_toggle() did not add a Force Field to "
                      f"'{donor_line.name}' - Curve Guide field not created.")
            else:
                donor_line.field.type = 'GUIDE'
                # Ben: "By default set the clumping in the force field of
                # the donor-acc line to 0.8" - guide_clump_amount is what
                # actually pulls guided particles IN toward the curve
                # (without it, a particle keeps its own perpendicular
                # offset from the curve for its whole life instead of
                # converging onto it - see the earlier "particles don't
                # follow the curve" investigation).
                donor_line.field.guide_clump_amount = 0.8
                # Ben: "In the Force Field of the Binary_donor_acc_line
                # set by default Free to 0.04 and Shape to -0.22."
                donor_line.field.guide_free = 0.04
                donor_line.field.guide_clump_shape = -0.22
            bpy.ops.object.select_all(action='DESELECT')
        else:
            print("Warning: 'r1'/'r2' not found in prepped data - donor->accretor line not created.")

        # ---------------------------------------------
        # ROCHE POTENTIAL SURFACE - prototype "landscape" visualization of the
        # full Roche potential (see DataPrepTulips3D.roche_lobe.
        # roche_potential_surface_grid / testing/NOTES.md), as opposed to the
        # single equipotential-contour Roche lobes above. Wireframe-rendered,
        # floating above/around the system, purely a shape overlay (no data
        # coloring) - kept alongside the existing tube+L1 marker, not
        # replacing them. Computed identically in both stars' prep passes
        # (same reasoning as L1_dist_from_CM), so either d1 or d2 works.
        pot_info = d1[key.dir_structure].get(key.rochelobe_potential_filename)
        sep_info = data_t.get("binary_separation")
        if pot_info and sep_info:
            pot_exr_path = os.path.join(text_path1, pot_info["filename"])
            pot_exr_max_val = pot_info["max_value"]
            pot_x_range = pot_info["x_range"]
            pot_y_range = pot_info["y_range"]
            pot_n_x = pot_info["n_x"]
            pot_n_y = pot_info["n_y"]

            sep_exr_path = os.path.join(text_path1, sep_info["filename"])
            sep_exr_max_val = sep_info["max_value"]

            potential_surface = tulips3dGeometrySimple.make_roche_potential_surface_mesh(
                ob_name1 + "_potential_surface", pot_x_range, pot_y_range, n_x=pot_n_x, n_y=pot_n_y)
            potential_surface["pie_type"] = "potential_surface"
            potential_surface.select_set(True)
            empty.select_set(True)
            bpy.context.view_layer.objects.active = empty
            bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
            bpy.ops.object.select_all(action='DESELECT')

            generate_nodes.add_geo_nodes_potential_surface(
                potential_surface,
                height_texture_path=pot_exr_path, height_texture_max_value=pot_exr_max_val,
                x_range=pot_x_range, y_range=pot_y_range, n_x=pot_n_x, n_y=pot_n_y,
                separation_texture_path=sep_exr_path, separation_texture_max_value=sep_exr_max_val,
                r1_texture_path=r1_exr_path, r1_texture_max_value=r1_exr_max_val,
                nr_of_files=d1.get(key.t_resolution, 498),
                height_scale=3.0, z_offset=1.0,
                binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,
                radial_scale_mode_source_obj=empty)

            # Slot 0: the solid surface look (Ben: "when the wireframe is
            # solid, give it a 0.95 transparency and give it a yellow
            # color") - a fixed look, always used by the mesh's own
            # original faces. Only actually visible when use_replace=False
            # below (in "wireframe-only" mode the original faces are
            # entirely removed from the modifier's output, so this slot
            # goes unused/invisible then).
            pot_mat = generate_nodes.create_material_wireframe(
                potential_surface.name + "_mat", color=(1.0, 0.9, 0.1, 1.0), strength=2.0, transparency=0.95)
            potential_surface.data.materials.append(pot_mat)

            # Slot 1: the wireframe look, unchanged from before (opaque
            # blue) - material_offset=1 below shifts the modifier's own
            # generated wire-tube geometry onto this slot, so it keeps
            # this fixed look in BOTH modes: alone (wireframe-only, Ben:
            # "as is now") when use_replace=True, or overlaid ON TOP of
            # slot 0's solid surface (Ben: "show also the wireframe over
            # the solid color") when use_replace=False.
            pot_wire_mat = generate_nodes.create_material_wireframe(
                potential_surface.name + "_wire_mat", color=(0.3, 0.7, 1.0, 1.0), strength=2.0)
            potential_surface.data.materials.append(pot_wire_mat)

            # Ben: "add a toggle... that toggles between a wireframe look
            # (as is now) and a solid surface look for the potential" ->
            # then: "could you show also the wireframe over the solid
            # color?" - so the modifier itself stays permanently enabled;
            # what the potentialSurfaceWireframe toggle actually drives is
            # use_replace (True = wire tubes REPLACE the original faces,
            # "wireframe only"; False = wire tubes are ADDED alongside
            # them, "solid + wire overlay") - see material_offset above
            # for how the two material slots line up with this.
            generate_nodes.add_wireframe_modifier(
                potential_surface, thickness=0.15, binary_scale_source_obj=empty, base_thickness=0.15,
                material_offset=1, use_replace_source_obj=empty, use_replace_prop_name="potentialSurfaceWireframe")

            generate_nodes.add_visibility_toggle_driver(potential_surface, empty, "showPotentialGrid")

            # --- L1 equipotential ring, drawn ON the landscape (Ben: "draw
            # the equipotential that goes through the L1 point in the
            # grid") - the existing Roche-lobe curves (RL_sphere1/2) ARE,
            # by definition, exactly this equipotential (L1 sits on the
            # Roche lobe boundary), and are already correctly positioned in
            # Blender (CM-centered, same convention the surface above is
            # now aligned to). Rather than editing those objects (must stay
            # untouched - "keep the tube for now aswell"), duplicate them
            # and add ONE extra Z-lift modifier that places the duplicate at
            # the landscape's own elevation for Phi(L1), using the same
            # height/z_offset formula as the surface itself. Ben: "leave the
            # equipotentials ... in the grid unchanged" - this object (and
            # its name, "..._L1_equipotential") stays exactly as it was;
            # the new 3D transparent droplet above is a separate,
            # additional object ("..._droplet") so the two don't collide.
            phi_l1_info = data_t.get("phi_l1_softened")
            if phi_l1_info:
                phi_l1_exr_path = os.path.join(text_path1, phi_l1_info["filename"])
                phi_l1_exr_max_val = phi_l1_info["max_value"]

                # L1 marker itself was floating at Z=0 (add_geo_nodes_l1_marker
                # only ever positions it in X) - Ben: "the L1,2,3 points are now
                # floating above the potential grid, can you put them exactly
                # on the grid?" Lift it onto the landscape with the exact same
                # height/z_offset formula as the surface and the L1
                # equipotential ring below (same phi_l1_softened value, since
                # every point of the Roche lobe boundary - including L1 itself -
                # sits at exactly this one potential value by construction).
                if l1_marker is not None:
                    generate_nodes.add_geo_nodes_z_lift(
                        l1_marker,
                        height_texture_path=phi_l1_exr_path, height_texture_max_value=phi_l1_exr_max_val,
                        nr_of_files=d1.get(key.t_resolution, 498),
                        height_scale=3.0, z_offset=1.0,
                        binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)
                    generate_nodes.add_visibility_toggle_driver(l1_marker, empty, "showLPointMarkers")

                for rl_sphere, suffix in ((RL_sphere1, "1"), (RL_sphere2, "2")):
                    # Same missing-guard bug as create_frame_index_display/
                    # create_star_label (found via code review, not a user
                    # report) - this is the one object in the whole file
                    # created via .copy() rather than one of
                    # tulips3dGeometrySimple's own helpers, so it never got
                    # this check either.
                    tulips3dGeometrySimple.delete_existing_object(rl_sphere.name + "_L1_equipotential")
                    ring = rl_sphere.copy()
                    ring.data = rl_sphere.data.copy()
                    ring.name = rl_sphere.name + "_L1_equipotential"
                    bpy.context.collection.objects.link(ring)
                    # .copy() already preserves .parent/.matrix_parent_inverse
                    # from rl_sphere (already correctly parented to empty
                    # when it was originally built), so the duplicate starts
                    # out exactly co-located with the original - no re-parent
                    # needed, the Z-lift modifier below does the rest.

                    generate_nodes.add_geo_nodes_z_lift(
                        ring,
                        height_texture_path=phi_l1_exr_path, height_texture_max_value=phi_l1_exr_max_val,
                        nr_of_files=d1.get(key.t_resolution, 498),
                        height_scale=3.0, z_offset=1.0,
                        binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)

                    # Independent material, bright/distinct from both the
                    # star's own Roche-lobe Mdot-shaded tube and the
                    # wireframe landscape - a highlighted "you are here"
                    # ring on the potential surface.
                    ring.data.materials.clear()
                    ring_mat = generate_nodes.create_material_wireframe(
                        ring.name + "_mat", color=(1.0, 0.75, 0.75, 1.0), strength=4.0)
                    ring.data.materials.append(ring_mat)
                    generate_nodes.add_visibility_toggle_driver(ring, empty, "showEquipotentialLines")
            else:
                print("Warning: 'phi_l1_softened' not found in prepped data - "
                      "L1 equipotential ring not created.")

            # --- L2/L3 "outer" equipotential rings, drawn on the landscape
            # the same way as the L1 ring above (Ben: "add the L2 and L3
            # equipotentials to the wireframe"). Unlike L1's ring, there's
            # no pre-existing correctly-shaped object to duplicate - L2/L3's
            # merged boundary (enclosing BOTH stars) isn't the kind of
            # per-star radius-from-center shape add_geo_nodes_profile's
            # shape-texture mode handles - so these are built from scratch
            # via make_equipotential_ring_mesh + add_geo_nodes_equipotential_ring.
            for ring_filename_key, height_key, label in (
                (key.rochelobe_l2_ring_filename, "phi_l2_softened", "L2"),
                (key.rochelobe_l3_ring_filename, "phi_l3_softened", "L3"),
            ):
                ring_info = d1[key.dir_structure].get(ring_filename_key)
                height_info = data_t.get(height_key)
                if ring_info and height_info and r1_exr_path is not None:
                    outer_ring = tulips3dGeometrySimple.make_equipotential_ring_mesh(
                        f"{empty.name}_{label}_equipotential", n_theta=ring_info["n_theta"])
                    outer_ring.select_set(True)
                    empty.select_set(True)
                    bpy.context.view_layer.objects.active = empty
                    bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
                    bpy.ops.object.select_all(action='DESELECT')

                    generate_nodes.add_geo_nodes_equipotential_ring(
                        outer_ring,
                        ring_texture_path=os.path.join(text_path1, ring_info["filename"]),
                        ring_x_max_value=ring_info["x_max_value"], ring_y_max_value=ring_info["y_max_value"],
                        n_theta=ring_info["n_theta"],
                        height_texture_path=os.path.join(text_path1, height_info["filename"]),
                        height_texture_max_value=height_info["max_value"],
                        r1_texture_path=r1_exr_path, r1_texture_max_value=r1_exr_max_val,
                        nr_of_files=d1.get(key.t_resolution, 498),
                        height_scale=3.0, z_offset=1.0,
                        binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE,
                        radial_scale_mode_source_obj=empty)

                    # Lift the L2/L3 marker itself onto the landscape too, same
                    # reasoning/formula as the L1 marker above.
                    lx_marker_obj = lx_markers.get(label)
                    if lx_marker_obj is not None:
                        generate_nodes.add_geo_nodes_z_lift(
                            lx_marker_obj,
                            height_texture_path=os.path.join(text_path1, height_info["filename"]),
                            height_texture_max_value=height_info["max_value"],
                            nr_of_files=d1.get(key.t_resolution, 498),
                            height_scale=3.0, z_offset=1.0,
                            binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)
                        generate_nodes.add_visibility_toggle_driver(lx_marker_obj, empty, "showLPointMarkers")

                    # Wireframe (used for the main surface and the L1 ring's
                    # duplicated tube) silently drops loose-edge-only
                    # geometry - make_equipotential_ring_mesh's bare closed
                    # loop has no faces at all, so it needs Skin instead
                    # (verified: Wireframe gave 0 evaluated vertices here).
                    # Ben: "same thickness and aesthetic as the L1 contour" -
                    # matched via the SAME shared Object.rochelobeThickness
                    # sidebar slider the L1 tubes use (thickness_source_obj),
                    # not a fixed constant - Ben: "Thickness feature of the
                    # roche lobes only works on the two L1 curves, not the
                    # other equipotentials."
                    generate_nodes.add_skin_modifier(
                        outer_ring, radius=BLENDER_STAR_SCALE * empty.rochelobeThickness,
                        binary_scale_source_obj=empty, base_thickness=BLENDER_STAR_SCALE * 0.03,
                        thickness_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)

                    # Same color/brightness as the L1 ring - all three
                    # equipotentials now read as one consistent "family".
                    outer_mat = generate_nodes.create_material_wireframe(
                        outer_ring.name + "_mat", color=(1.0, 0.75, 0.75, 1.0), strength=4.0)
                    outer_ring.data.materials.append(outer_mat)
                    generate_nodes.add_visibility_toggle_driver(outer_ring, empty, "showEquipotentialLines")
                else:
                    print(f"Warning: '{label}' equipotential ring data not found in prepped data - "
                          f"{label} ring not created.")
        else:
            print("Warning: Roche potential surface grid and/or binary_separation not found "
                  "in prepped data - potential surface not created.")

        # Frame-number readout (+ age/radii/separation/mass-transfer), floating
        # above the system - Ben: "I want this one to not track the camera
        # anymore, but simply position it about the singe star or binary
        # system. It can be aimed in the y direction. Make sure it scales
        # with the Scale settings and with the radius settings." Position,
        # text size, AND its height above the system (now MAX(both stars'
        # own current radius) + margin, not a fixed world-space height) are
        # all driven by binaryScale (binary_scale_source_obj=empty), so it
        # grows/shrinks/moves with the rest of the system.
        extra_lines = []

        def add_line(data_dict, data_key, path_base, label, suffix, decimals, unit_divisor=1.0):
            if data_key in data_dict:
                extra_lines.append({
                    "label": label,
                    "texture_path": os.path.join(path_base, data_dict[data_key]["filename"]),
                    "texture_max_value": data_dict[data_key]["max_value"] / unit_divisor,
                    "suffix": suffix,
                    "decimals": decimals,
                })
            else:
                print(f"Warning: '{data_key}' not found in prepped data - frame display will skip its line.")

        add_line(data_t, "age", text_path1, "Age: ", " Myr", 1, unit_divisor=1.0e6)
        add_line(data_t, "Rmax_Rsun", text_path1, "R1: ", " Rsun", 1)
        add_line(data_t2, "Rmax_Rsun", text_path2, "R2: ", " Rsun", 1)
        add_line(data_t, "star_1_mass", text_path1, "M1: ", " Msun", 2)
        add_line(data_t, "star_2_mass", text_path1, "M2: ", " Msun", 2)
        add_line(data_t, "binary_separation", text_path1, "Sep: ", " Rsun", 1)
        add_line(data_t, "log_abs_mdot", text_path1, "Mdot: ", " (log Msun/yr)", 2)

        # Core burning stage (Ben: "MESA tracks the core temperature and
        # density and it plots this showing which type of burning is
        # happening (H, He, C and O)... for example in the info panel
        # show what M1 and M2 are burning at the time") - a CATEGORICAL
        # value (DataPrepTulips3D.core_burning.classify_core_burning's own
        # 0-4 integer code), not a plain number, so it's a separate
        # category_lines entry rather than another add_line() call.
        category_lines = []

        def add_category_line(data_dict, data_key, path_base, label):
            if data_key in data_dict:
                category_lines.append({
                    "label": label,
                    "texture_path": os.path.join(path_base, data_dict[data_key]["filename"]),
                    "texture_max_value": data_dict[data_key]["max_value"],
                    "value_labels": CORE_BURNING_STAGE_LABELS,
                })
            else:
                print(f"Warning: '{data_key}' not found in prepped data - frame display will skip its line.")

        add_category_line(data_t, "core_burning_stage", text_path1, "M1 burning: ")
        add_category_line(data_t2, "core_burning_stage", text_path2, "M2 burning: ")

        # radius_info deliberately NOT passed any more - Ben: "It still
        # moves around when I change the time index. Mostly up and down
        # when the donor star also changes size... It might be located
        # in the geometry nodes" (correct diagnosis - it's baked into
        # this object's own Transform node inside its modifier, so
        # unparenting it from the binary empty doesn't stop it). Falls
        # back to create_frame_index_display's own plain-fixed-height
        # behavior (just `location[2]`, no live tracking of anything) -
        # same underlying mechanism as removing binaryScale-tracking
        # just before this, for the same "makes animating difficult"
        # reason.
        text_display = generate_nodes.create_frame_index_display(
            empty.name + "_frame_display", location=(0, 0, BLENDER_STAR_SCALE * 2.0),
            binary_scale_source_obj=empty, extra_lines=extra_lines, category_lines=category_lines,
            nr_of_files=d1.get(key.t_resolution, 498))
        text_display.parent = empty
        generate_nodes.add_visibility_toggle_driver(text_display, empty, "showFrameDisplay")

        return {'FINISHED'}


# ######################################################
# OPERATOR: STAR PROFILE PIE
# ######################################################
class tulips3d_create_star_profile_pie(bpy.types.Operator):
    """Operator to add Tulips3D star pie with profile data"""
    bl_idname = "object.tulips3d_create_star_profile_pie"
    bl_label = "Create profile"
    bl_options = {'REGISTER', 'UNDO'}


    star_name: bpy.props.StringProperty(
        name="Star Name",
        default="star1"
    )

    def execute(self, context):
        settings = context.scene.Tulips3DSettingsUI
        print(f"Creating star profile for {self.star_name}")

        setup_compositor_bloom(context.scene)

        if self.star_name == "star1":
            ob_name = settings.ob_name_star1
            directory = settings.dir_path_star1
            nr_Th = settings.mesh_th_nr_steps_star1
            nr_R = settings.mesh_r_nr_steps_star1
        elif self.star_name == "star2":
            ob_name = settings.ob_name_star2
            directory = settings.dir_path_star2
            nr_Th = settings.mesh_th_nr_steps_star2
            nr_R = settings.mesh_r_nr_steps_star2

        d = load_from_pickle(os.path.join(directory, "MESA_data_dict.pkl"))

        ob = tulips3dGeometrySimple.make_star_pie(\
            ob_name=ob_name,\
            R=BLENDER_STAR_SCALE, \
            nr_R = nr_R, \
            nr_Th = nr_Th, \
            texture_path="",\
            # Ben: "rotate the pie that is made for a single star by 90
            # degrees around the z axis. That way the inside of the star
            # faces an observer on the y axis" - phi_start rotates the
            # WHOLE pie assembly (make_star_pie's own empty.rotation_euler[2]
            # = phi_start) around Z, same axis/units convention as phi_step
            # right below.
            phi_start = 90.0/360*2*np.pi, phi_step=30.0/360*2*np.pi, \
            verbose_timing=False,\
            )

        for i, (k, v) in enumerate(d.items()):
            ob[k] = v

        for sub_ob in ob.children:
            print()
            print(sub_ob.name)
            print(d[key.dir_structure][key.data_t_filename_and_max].keys())
            text_dir = d[key.dir_structure][key.texture_dir]
            text_path = os.path.join(directory, text_dir)
            
            data_t = d[key.dir_structure][key.data_t_filename_and_max]
            # "Rmax_Rsun" (physical radius) is the PRIMARY/default whole-
            # object-size texture - matches the binary code path
            # (tulips3d_create_binary), which always uses "Rmax_Rsun" for
            # its own stars' sizing, so a star shown as a single-star pie
            # is on the same physical scale as the same star shown in the
            # binary visualization. "Rmax" (the mass-coordinate max) is the
            # ALTERNATE texture the sidebar toggle can switch to instead -
            # Ben: "the data_5.0_Rmax.exr texture contains the radius in
            # units of mass. That is a typical way to look at stars and how
            # they evolve over time... make the toggle change these
            # textures... only available for the star pies... leave the
            # binary visualisation untouched."
            Rmax_exr_filename = data_t["Rmax_Rsun"]["filename"]
            Rmax_exr_max_val = data_t["Rmax_Rsun"]["max_value"]
            Rmax_exr_path = os.path.join(text_path, Rmax_exr_filename)
            print(os.path.isfile(Rmax_exr_path), Rmax_exr_path)

            Rmax_mass_exr_path, Rmax_mass_exr_max_val = None, None
            if "Rmax" in data_t:
                Rmax_mass_exr_path = os.path.join(text_path, data_t["Rmax"]["filename"])
                Rmax_mass_exr_max_val = data_t["Rmax"]["max_value"]
            else:
                print("Warning: 'Rmax' (mass-coordinate) not found in prepped data - "
                      "the Rsun/Mass radial-scale toggle will have no effect (Rsun only).")

            Teff_exr_filename = data_t["colored_logTeff"]["filename"]
            Teff_exr_path = os.path.join(text_path, Teff_exr_filename)
            print(os.path.isfile(Teff_exr_path), Teff_exr_path)

            profile_label = "chem"
            profile_path = get_profile_texture_path(d, directory, profile_label)

            star_radius_attr_name = "StarRadiusAttribute"
            Teff_attr_name = "TeffAttribute"
            if sub_ob["pie_type"] == "pie":
                generate_nodes.add_geo_nodes_profile(sub_ob, \
                    radius_texture_path=Rmax_exr_path, \
                    texture_max_value=Rmax_exr_max_val, \
                    teff_texture_path=Teff_exr_path,\
                    star_radius_attr_name=star_radius_attr_name, \
                    Teff_attr_name=Teff_attr_name, \
                    nr_of_files=d.get(key.t_resolution, 498), \
                    binary_scale_source_obj=ob, \
                    alt_radius_texture_path=Rmax_mass_exr_path, \
                    alt_radius_texture_max_value=Rmax_mass_exr_max_val, \
                    radial_scale_mode_source_obj=ob, \
                    profile_color_texture_path=profile_path)
                material_name = ob.name+"_"+sub_ob.name+"_mat"
                sub_ob.data.materials.append(
                    generate_nodes.create_material_profile(material_name))
            elif sub_ob["pie_type"] == "outer_sph":
                generate_nodes.add_geo_nodes_profile(sub_ob, \
                    radius_texture_path=Rmax_exr_path, \
                    texture_max_value=Rmax_exr_max_val, \
                    teff_texture_path=Teff_exr_path,\
                    star_radius_attr_name=star_radius_attr_name, \
                    Teff_attr_name=Teff_attr_name, \
                    nr_of_files=d.get(key.t_resolution, 498), \
                    binary_scale_source_obj=ob, \
                    alt_radius_texture_path=Rmax_mass_exr_path, \
                    alt_radius_texture_max_value=Rmax_mass_exr_max_val, \
                    radial_scale_mode_source_obj=ob)
                material_name = ob.name+"_"+sub_ob.name+"_Teff_mat"
                sub_ob.data.materials.append(
                    generate_nodes.create_material_pie_shell(material_name, \
                        color_attr_name=Teff_attr_name, add_surface_detail=True, \
                        time_index_source_obj=ob))

        # ---------------------------------------------
        # ROTATION ARROW - see tulips3d_create_binary's own block for the
        # full explanation. No orbital offset for a standalone star
        # (distance_texture_path=None, X stays 0), and the reference scale
        # is just this star's own max surface omega (no companion to
        # compare against).
        omega_info = data_t.get("omega_surf")
        if omega_info is not None:
            omega_exr_path = os.path.join(text_path, omega_info["filename"])

            arrow = tulips3dGeometrySimple.make_rotation_arrow_mesh(f"{ob_name}_rotation_arrow")
            arrow.select_set(True)
            ob.select_set(True)
            bpy.context.view_layer.objects.active = ob
            bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
            bpy.ops.object.select_all(action='DESELECT')

            generate_nodes.add_geo_nodes_rotation_arrow(
                arrow,
                omega_texture_path=omega_exr_path, omega_texture_max_value=omega_info["max_value"],
                omega_reference_max=omega_info["max_value"],
                radius_texture_path=Rmax_exr_path, radius_texture_max_value=Rmax_exr_max_val,
                nr_of_files=d.get(key.t_resolution, 498),
                binary_scale_source_obj=ob, base_mesh_radius=BLENDER_STAR_SCALE,
                arrow_scale_source_obj=ob, radial_scale_mode_source_obj=ob)

            arrow.data.materials.append(
                generate_nodes.create_material_rotation_arrow(arrow.name + "_mat"))
            generate_nodes.add_visibility_toggle_driver(arrow, ob, "showRotationArrows")
        else:
            print("Warning: 'omega_surf' not found in prepped data - "
                  "rotation arrow not created (rotation physics was probably off for this run).")

        # Frame-number + age readout, floating above the star - Ben: "I want
        # this one to not track the camera anymore, but simply position it
        # about the singe star or binary system. It can be aimed in the y
        # direction. Make sure it scales with the Scale settings and with
        # the radius settings."
        extra_lines = []
        if "age" in data_t:
            extra_lines.append({
                "label": "Age: ",
                "texture_path": os.path.join(text_path, data_t["age"]["filename"]),
                "texture_max_value": data_t["age"]["max_value"] / 1.0e6,
                "suffix": " Myr",
                "decimals": 1,
            })
        else:
            print("Warning: 'age' not found in prepped data - frame display will skip its line.")

        # Core burning stage - see the binary operator's own equivalent
        # block for the full explanation.
        category_lines = []
        if "core_burning_stage" in data_t:
            category_lines.append({
                "label": "Burning: ",
                "texture_path": os.path.join(text_path, data_t["core_burning_stage"]["filename"]),
                "texture_max_value": data_t["core_burning_stage"]["max_value"],
                "value_labels": CORE_BURNING_STAGE_LABELS,
            })
        else:
            print("Warning: 'core_burning_stage' not found in prepped data - frame display will skip its line.")

        # radius_info deliberately NOT passed any more - see the binary
        # operator's own equivalent comment for the full explanation
        # (Ben: "It still moves around when I change the time index...
        # It might be located in the geometry nodes").
        text_display = generate_nodes.create_frame_index_display(
            ob.name + "_frame_display", location=(0, 0, BLENDER_STAR_SCALE * 0.5),
            extra_lines=extra_lines, category_lines=category_lines, binary_scale_source_obj=ob,
            nr_of_files=d.get(key.t_resolution, 498))
        text_display.parent = ob
        # Ben: "the info panel does not face the y direction" for the star
        # pie specifically (distinct from the binary's own "upside down"
        # bug, fixed in create_frame_index_display itself) - root-caused to
        # `ob` (the pie's root empty, this display's parent) now carrying
        # its own Z rotation (phi_start, since "rotate the pie ... by 90
        # degrees around the z axis"). A plain (no matrix_parent_inverse)
        # parent assignment inherits that rotation on top of the display's
        # own fixed local orientation, spinning it away from +Y by however
        # much the pie itself is rotated. Counter-rotate here so the panel's
        # ABSOLUTE world facing direction stays independent of the pie's own
        # (purely cosmetic, cutaway-opening) orientation.
        text_display.rotation_euler[2] = -ob.rotation_euler[2]
        generate_nodes.add_visibility_toggle_driver(text_display, ob, "showFrameDisplay")

        return {'FINISHED'}
    # return {'CANCELLED'}


def get_profile_texture_path(d, directory, profile_label):
    '''Retrieves the path to the texture containing the data for the profile label'''
    text_dir = d[key.dir_structure][key.texture_dir]
    text_path = os.path.join(directory, text_dir)
    if profile_label == "chem":
        profile_dir_name = "chem_abun_color"
        profile_path = os.path.join(text_path, profile_dir_name)
        profile_path = os.path.join(\
                        profile_path, \
                        d[key.dir_structure][key.chem_abun_filename].replace("#", "0"))
        print(os.path.isfile(profile_path), profile_path)

    else:
        profile_dir_name = profile_label
        profile_path = os.path.join(text_path, profile_dir_name)
        profile_path = os.path.join(\
                        profile_path, \
                        d[key.dir_structure][key.data_t_r_filename].replace("#", "0"))
        print(os.path.isfile(profile_path), profile_path)

    return profile_path

def get_time_resolution_info(ob):
    '''Returns (resampled, original, time_scale_type) MESA time-step info for a
    tulips3d object, for display in the sidebar. Looks in whichever place
    actually holds the data: single-star profile/outer-shell sub-objects carry
    it on their parent "empty" (tulips3d_create_star_profile_pie sets the whole
    data dict there), while binary star/Roche-lobe objects carry it directly on
    themselves (tulips3d_create_binary). Returns (None, None, None) if not found
    on either.'''
    for data_source in (ob, ob.parent):
        if data_source is not None and key.t_resolution in data_source.keys():
            return (data_source.get(key.t_resolution),
                    data_source.get(key.t_resolution_orig, "unknown"),
                    data_source.get(key.time_scale_type, "unknown"))
    return None, None, None

def get_prof_enum(scene, context):
    ''' Called when an object gets selected. Updated the dropdown menu for profile selection in the sidebar'''
    items = []
    if len(context.selected_objects) > 0:
        ob = context.selected_objects[0]
        print("Getting enum list", ob)

        if "pie_type" in ob.keys() and ob.parent:
            if ob['pie_type'] == "pie":
                for k in list(ob.parent[key.prof_labels])+["chem"]:
                    items.append((k, k, ""))
    print("  ", items)
    return items

def update_profile(scene, context):
    selected_profile = context.object.mesaProfileEnum
    selected = context.selected_objects

    settings = context.scene.Tulips3DSettingsUI

    if len(selected) > 0:
        ob = context.selected_objects[0]

        # Use whichever star's directory this pie's parent empty actually belongs
        # to (was previously hardcoded to star 1's directory always, which would
        # silently look in the wrong place - and so fail - for a star 2 pie).
        if ob.parent and ob.parent.name == settings.ob_name_star2:
            directory = settings.dir_path_star2
        else:
            directory = settings.dir_path_star1

        if ob["pie_type"] == "pie":
            print("Updating", ob.name)

            # The image being swapped now lives in ob's OWN geometry-nodes
            # modifier (the "Profile Color Image" node), not in the material -
            # see create_material_profile's docstring for why.
            profile_path2 = get_profile_texture_path(ob.parent, directory, selected_profile)
            print("Update succes: ", generate_nodes.update_geo_nodes_profile_color(ob, profile_path2, is_chem=(selected_profile == "chem")))


# ######################################################
# UI
# ######################################################

class Tulips3DSettingsUI(bpy.types.PropertyGroup):
    """Container for UI‑exposed settings"""
    ob_name_star1 : StringProperty(
        name="Object name",
        description="Name of the object in Blender",
        default="Star_Pie_1",
    )

    # file_path_data1d_default = '/Users/vries001/Dropbox/0_DATA_BEN/PHYSICS/PROJECTS/tulips3D/example_MESA_data/DataDictFormat/binary.pkl'
    dir_path_star1 : StringProperty(
        name="Star 1 directory",
        description="Directory containing the pickle file",
        # default=file_path_data1d_default,
        subtype="DIR_PATH"
    )

    ob_name_star2 : StringProperty(
        name="Object name",
        description="Name of the object in Blender",
        default="Star_Pie_2",
    )

    # file_path_data1d_default = '/Users/vries001/Dropbox/0_DATA_BEN/PHYSICS/PROJECTS/tulips3D/example_MESA_data/DataDictFormat/binary.pkl'
    dir_path_star2 : StringProperty(
        name="Star 2 directory",
        description="Directory containing the pickle file",
        # default=file_path_data1d_default,
        subtype="DIR_PATH"
    )

    phi_start_pie : FloatProperty(
        name="Phi start",
        description="Phi angle at which to start the pie",
        default=0.0,
        # min=3,
        # max=256,
    )

    mesh_th_nr_steps_star1 : IntProperty(
        name="Theta #steps mesh star 1",
        description="Number of angular (theta) steps in the pie mesh for star 1 - more steps means a finer angular grid, at the cost of more vertices",
        default=50,
        min=3,
        max=256,
    )
    mesh_th_nr_steps_star2 : IntProperty(
        name="Theta #steps mesh star 2",
        description="Number of angular (theta) steps in the pie mesh for star 2 - more steps means a finer angular grid, at the cost of more vertices",
        default=50,
        min=3,
        max=256,
    )

    # Ben: "what sets the amount vertices of the mesh in the radial and
    # theta direction? Could you add an option to select how many
    # vertices I get in both these directions?" Radial ring count
    # (make_pie_side's own nr_R) used to be sourced straight from the
    # baked data's own r_resolution (dataprep-time pixel count of the
    # profile/radius textures) - decoupled from that here since the pie
    # mesh's per-vertex radius/theta sampling is fully continuous
    # (normalized fraction-of-current-radius, not a texture pixel index -
    # see add_geo_nodes_profile), so the mesh's own vertex density has
    # never actually needed to match the baked texture's resolution.
    mesh_r_nr_steps_star1 : IntProperty(
        name="Radial #steps mesh star 1",
        description="Number of radial rings in the pie mesh for star 1 - more steps means a finer radial grid, at the cost of more vertices. Independent of the baked data's own r_resolution",
        default=50,
        min=3,
        max=256,
    )
    mesh_r_nr_steps_star2 : IntProperty(
        name="Radial #steps mesh star 2",
        description="Number of radial rings in the pie mesh for star 2 - more steps means a finer radial grid, at the cost of more vertices. Independent of the baked data's own r_resolution",
        default=50,
        min=3,
        max=256,
    )

    # Ben: "add a texture to the outside of the stars, which is then
    # altered to reflect the Teff color that is used now as well... give a
    # texture in Blender in the Properties tab part of our UI, before it
    # generates the binary visualisation, which will then be used on both
    # stars." Read by tulips3d_create_binary at Create-binary time (not a
    # live driver - the image is baked into each star's material's node
    # tree once, same as every other texture in this addon); shared by
    # both stars, one field for the whole system. Left empty (default),
    # both stars keep the existing purely-procedural noise/Voronoi surface
    # detail - see _build_star_surface_shader_network's own surface_texture_path
    # handling for the substitution logic.
    star_surface_texture_path : StringProperty(
        name="Star Surface Texture",
        description="Optional image (e.g. a real sun photo) applied to both stars' surfaces and tinted by their own Teff color, replacing the default procedural noise/Voronoi surface detail. Leave empty to keep the procedural detail",
        subtype="FILE_PATH",
        default="",
    )

class VIEW3D_PT_tulips3d_read_dir_panel(bpy.types.Panel):
    """Panel placed in the Properties editor → Scene tab"""
    bl_label = "Tulips3D Load File"
    bl_idname = "VIEW3D_PT_tulips3d_read_dir_panel"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"          # appears under the Scene tab

    def draw(self, context):
        layout = self.layout
        settings = context.scene.Tulips3DSettingsUI

        col = layout.column()

        col.separator(factor=1.0, type='LINE')
        col.label(text = "Star 1")

        col.prop(settings, "ob_name_star1")
        col.prop(settings, "dir_path_star1")
        col.prop(settings, "mesh_r_nr_steps_star1")
        col.prop(settings, "mesh_th_nr_steps_star1")

        col.separator()
        op_star1 = col.operator("object.tulips3d_create_star_profile_pie", icon='MESH_CUBE')
        op_star1.star_name="star1"


        col.separator(factor=1.0, type='LINE')
        col.label(text = "Star 2")

        col = layout.column()
        col.prop(settings, "ob_name_star2")
        col.prop(settings, "dir_path_star2")
        col.prop(settings, "mesh_r_nr_steps_star2")
        col.prop(settings, "mesh_th_nr_steps_star2")

        col.separator()
        op_star2 = col.operator("object.tulips3d_create_star_profile_pie", icon='MESH_CUBE')
        op_star2.star_name="star2"

        col.separator(factor=1.0, type='LINE')
        col.label(text = "Binary system")
        col.prop(settings, "star_surface_texture_path")
        op_binary = col.operator("object.tulips3d_create_binary", icon='MESH_CUBE')


class SIDEBAR_PT_tulips3d_panel(bpy.types.Panel):
    """ 3D viewport Sidebar panel """
    bl_label = "Tulips3D Sidebar"
    bl_idname = "SIDEBAR_PT_tulips3d_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Tulips3D"

    def draw(self, context):
        layout = self.layout

        col = layout.column()
        if len(bpy.context.selected_objects) > 0:
            ob = bpy.context.selected_objects[0]
            col.label(text = "Object: "+str(ob.name))
        else:
            col.label(text = "Object: ")

        if context.object:
            # Resolve binary_empty EARLY (this used to happen only further
            # down, after the MESA Time Steps section below) so that
            # section can fall back to it too - Ben: "I want this
            # information in the sidebar whichever object you click in the
            # binary." Most binary objects (potential surface, mass-
            # transfer stream, M1/M2 labels, L1/L2/L3 markers, rotation
            # arrows, the L2/L3 equipotential rings) are built fresh in
            # tulips3d_create_binary and never get t_resolution/pie_type
            # custom properties set on them directly - only the two
            # star_sph objects (the full prepped dict), the two
            # rochelobe_sph objects (a few keys), and anything .copy()'d
            # from those (e.g. the "..._L1_equipotential" duplicates) do.
            binary_empty = None
            if context.object.name == "Binary":
                binary_empty = context.object
            elif context.object.parent is not None and context.object.parent.name == "Binary":
                binary_empty = context.object.parent

            resampled, original, time_scale_type = get_time_resolution_info(context.object)
            if resampled is None and binary_empty is not None:
                # Every binary object lives at the same depth (a direct
                # child of "Binary" - confirmed for all of them: stars,
                # Roche lobes, droplets, labels, markers, potential
                # surface, mass-transfer stream, rotation arrows, frame
                # display), so this is a flat search for whichever
                # sibling actually carries the info, not a tree walk.
                for child in binary_empty.children:
                    resampled, original, time_scale_type = get_time_resolution_info(child)
                    if resampled is not None:
                        break

            if resampled is not None:
                col.label(text = "MESA Time Steps: ")
                col.label(text = f"  Resampled: {resampled}")
                col.label(text = f"  Original: {original}")
                col.label(text = f"  Sampling: {time_scale_type}")

                # Radial scale currently in effect for this object - Ben:
                # "for both the binary and profile objects also include
                # the radial scale (Rsun or Mass) that is used for the
                # object" - then, once a third mode (log(R)) was added:
                # "This should work for both the pies as well as the
                # binary visualisations." Both the single-star pie/
                # outer_sph objects AND the binary's own star_sph object
                # now read the SAME shared parent's radialCoordinateMode.
                # rochelobe_sph is NOT included here despite the name's
                # similarity - it's a per-vertex shape-texture-deformed
                # Roche-potential-equipotential tube (add_geo_nodes_profile's
                # shape_texture_path branch), not a single overall-size
                # value at all, so this toggle simply doesn't apply to it.
                # Every OTHER binary object (potential surface, mass-
                # transfer stream, labels, markers, rotation arrows, ...)
                # likewise has no radial-scale concept of its own, so this
                # line is omitted for all of them (radial_scale_label stays
                # None).
                radial_scale_label = None
                if 'pie_type' in context.object.keys() and context.object['pie_type'] in ("star_sph", "pie", "outer_sph") \
                        and context.object.parent is not None:
                    radial_scale_label = context.object.parent.bl_rna.properties["radialCoordinateMode"].enum_items[
                        context.object.parent.radialCoordinateMode].name
                if radial_scale_label is not None:
                    col.label(text = f"  Radial scale: {radial_scale_label}")

            if 'pie_type' in context.object.keys() and context.object['pie_type'] == "pie":
                col.separator(factor=1.0, type='LINE')
                col.label(text = "MESA Profile: ")
                col.prop(ob, "mesaProfileEnum")
                if context.object.parent is not None:
                    col.prop(context.object.parent, "radialCoordinateMode")
                    # Same shared Object.binaryScale property/driver the
                    # binary system uses (see add_geo_nodes_profile's
                    # binary_scale_source_obj) - reused here rather than
                    # a new property, so a star shown as a single-star
                    # pie is on the SAME physical Rsun-per-Blender-unit
                    # scale as the same star shown in the binary
                    # visualization. "Scale Binary" would be a confusing
                    # label outside a binary context, so overridden here.
                    col.prop(context.object.parent, "binaryScale", text="Scale Star")
                    # Every node previously driven directly by the scene
                    # frame now reads this instead (Ben: "instead link
                    # to an input in the sidebar... the user can
                    # animate the Time index in the sidebar with
                    # keyframes") - keyframe it here like any other
                    # property for full control over playback.
                    col.prop(context.object.parent, "timeIndex")
                    col.prop(context.object.parent, "showRotationArrows")
                    col.prop(context.object.parent, "rotationArrowScale", text="Arrow Scale")
                    col.prop(context.object.parent, "rotationArrowThickness", text="Arrow Thickness")
                    col.prop(context.object.parent, "rotationArrowRelativeScale")

                    col.separator(factor=1.0, type='LINE')
                    col.label(text = "Labels")
                    col.prop(context.object.parent, "showFrameDisplay")
                    col.prop(context.object.parent, "frameDisplayScale")

            if 'pie_type' in context.object.keys() and context.object['pie_type'] == "master":
                col.separator(factor=1.0, type='LINE')
                col.label(text = "Opening factor: ")
                col.prop(ob, "starOpeningFactor")

            # Binary-system controls: shown for ANY object belonging to a
            # binary system - whichever of its objects (star, Roche lobe
            # tube, 3D droplet, M1/M2 label, L1/L2/L3 marker, potential
            # surface, ...) happens to be selected, or the "Binary" empty
            # itself - not gated on the selected object's own pie_type, so
            # all three groups are always available together (Ben: "I want
            # the sidebar to always show all the options whichever object
            # of the binary you select"). All values live on the shared
            # "Binary" empty (one value for the whole system), so editing
            # any of them here always affects the whole binary regardless
            # of which object triggered this panel to show. (binary_empty
            # itself was already resolved above, before the MESA Time
            # Steps section.)
            if binary_empty is not None:
                # Reordered per Ben's request: Time first (the control
                # you're most likely to touch while scrubbing/animating),
                # then Binary System (the other whole-system control),
                # then per-star appearance groups (Star options, Rotation,
                # Roche Lobes, Mass Transfer) in roughly "what's on the
                # star itself" -> "what's between the stars" order.
                col.separator(factor=1.0, type='LINE')
                col.label(text = "Time")
                # Every node previously driven directly by the scene frame
                # (both stars' whole node graphs, Roche lobes, labels,
                # markers, potential surface, mass-transfer stream, frame
                # display) now reads this instead - keyframe it here for
                # full control over playback, independent of the scene frame.
                col.prop(binary_empty, "timeIndex")

                col.separator(factor=1.0, type='LINE')
                col.label(text = "Binary System")
                col.prop(binary_empty, "binaryScale")
                col.prop(binary_empty, "rotateAroundCM")
                col.prop(binary_empty, "rotationSpeed")
                # Radial Scale is deliberately NOT exposed here (Ben: "you
                # can disable the Radial Scale setting in the binary case
                # ... set it by default to Physical Radius in Rsun") -
                # tulips3d_create_binary locks binary_empty.
                # radialCoordinateMode to 'RSUN' at creation time instead
                # of leaving it user-adjustable; the underlying switch
                # mechanism (add_radial_scale_switch) stays fully wired up
                # for every object in the binary, just fixed to this one
                # mode. The single-star pie's own "MESA Profile" section
                # still exposes its own radialCoordinateMode control,
                # unaffected - see [[tulips3d-radial-scale-system-wide]].

                col.separator(factor=1.0, type='LINE')
                col.label(text = "Star options")
                col.prop(binary_empty, "starEmissionStrength")
                col.prop(binary_empty, "useTeffColoring")

                col.separator(factor=1.0, type='LINE')
                col.label(text = "Labels")
                col.prop(binary_empty, "showFrameDisplay")
                col.prop(binary_empty, "frameDisplayScale")
                col.prop(binary_empty, "showStarLabels")
                col.prop(binary_empty, "starLabelScale")

                col.separator(factor=1.0, type='LINE')
                col.label(text = "Rotation")
                col.prop(binary_empty, "showRotationArrows")
                col.prop(binary_empty, "rotationArrowScale", text="Arrow Scale")
                col.prop(binary_empty, "rotationArrowThickness", text="Arrow Thickness")
                col.prop(binary_empty, "rotationArrowRelativeScale")

                col.separator(factor=1.0, type='LINE')
                col.label(text = "Roche Lobes")
                col.prop(binary_empty, "showPotentialGrid")
                col.prop(binary_empty, "potentialSurfaceWireframe")
                col.prop(binary_empty, "showEquipotentialLines")
                col.prop(binary_empty, "rochelobeThickness")
                col.prop(binary_empty, "showLPointMarkers")
                col.prop(binary_empty, "lPointMarkerScale")
                col.prop(binary_empty, "showRocheLobeDroplets")
                col.prop(binary_empty, "rochelobeTransparency")

                col.separator(factor=1.0, type='LINE')
                col.label(text = "Mass Transfer")
                col.prop(binary_empty, "showDonorAccretorLine")
                col.prop(binary_empty, "donorAccretorLineRadius")
                col.prop(binary_empty, "massTransferParticleThreshold")
                col.prop(binary_empty, "massTransferParticleEmissionStrength")
                # showMassTransferParticles/massTransferFlowSpeed/
                # massTransferMdotThreshold stay registered (the dormant
                # CR3BP particle-pool code still reads them - see
                # CREATE_MASS_TRANSFER_PARTICLES's own comment) but are
                # left out of the sidebar since, with the pool disabled,
                # they currently control nothing visible - re-add rows here
                # if the pool is ever re-enabled.

# ######################################################
# REGISTERING AND STUFF
# ######################################################
classes = (
    Tulips3DSettingsUI,
    tulips3d_create_star_profile_pie,
    tulips3d_create_binary,
    VIEW3D_PT_tulips3d_read_dir_panel,
    SIDEBAR_PT_tulips3d_panel,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    # Attach the PropertyGroup to the scene
    bpy.types.Scene.Tulips3DSettingsUI = bpy.props.PointerProperty(type=Tulips3DSettingsUI)

    # Registers the SCRIPTED-driver helper function add_orbital_rotation_driver's
    # driver expression calls by name - see that function's docstring.
    # Provided by the addon itself (not text embedded in a .blend file), so
    # this does NOT trigger Blender's "auto-run python scripts" security
    # prompt for scripted drivers, unlike a function defined inside the
    # .blend itself would.
    bpy.app.driver_namespace['tulips3d_orbital_rotation_lookup'] = generate_nodes.tulips3d_orbital_rotation_lookup
    bpy.app.driver_namespace['tulips3d_mass_transfer_particle_scale_lookup'] = generate_nodes.tulips3d_mass_transfer_particle_scale_lookup
    bpy.app.driver_namespace['tulips3d_radial_coordinate_mode_index'] = generate_nodes.tulips3d_radial_coordinate_mode_index
    bpy.app.driver_namespace['tulips3d_donor_accretor_line_x'] = generate_nodes.tulips3d_donor_accretor_line_x
    bpy.app.driver_namespace['tulips3d_star_center_x'] = generate_nodes.tulips3d_star_center_x

    # The enum needs to be linked to the object (not scene), to update propertly
    # https://harlepengren.com/how-to-make-a-dynamic-dropdown-in-blender-python/
    bpy.types.Object.mesaProfileEnum = bpy.props.EnumProperty(name="",description="a dynamic list",\
        default = 0,\
        items=get_prof_enum,\
        update=update_profile)#mesaDataProfEnum_update)

    # Lives on the single-star pie's own shared "empty" parent (both the
    # "pie" and "outer_sph" sub-objects are its children - see
    # make_star_pie/tulips3d_create_star_profile_pie). No update= callback
    # needed: generate_nodes.add_geo_nodes_profile puts a driver directly
    # on each sub-object's own GeometryNodeIndexSwitch (built separately
    # per object, but reading this same property via a SCRIPTED driver
    # calling generate_nodes.tulips3d_radial_coordinate_mode_index)
    # selecting whether the WHOLE OBJECT's size is driven by the "Rmax"
    # (mass-coordinate), "Rmax_Rsun" (physical radius), or log10(Rmax_Rsun)
    # baked texture, so Blender's dependency graph propagates a change to
    # every object sharing this property automatically. Ben originally:
    # "the data_5.0_Rmax.exr texture contains the radius in units of mass.
    # That is a typical way to look at stars and how they evolve over
    # time... make the toggle change these textures... only available for
    # the star pies... leave the binary visualisation untouched" (hence
    # this was a plain BoolProperty, useRsunRadialCoordinate, at first) -
    # then: "add a third option (in the sidebar make it a dropdown
    # option), namely the log(R)... This way the true radius can be
    # visualized over the huge spatial scales of the star during
    # evolution", immediately followed by "This should work for both the
    # pies as well as the binary visualisations" - hence an EnumProperty
    # (a real dropdown, unlike a bool) now shared by every radius-scaled
    # object in this addon, single-star OR binary. Default 'MASS' matches
    # useRsunRadialCoordinate's own old default=False (mass coordinate) -
    # this addon's original, pre-existing single-star pie behavior (before
    # Rmax_Rsun was ever wired in at all).
    bpy.types.Object.radialCoordinateMode = bpy.props.EnumProperty(
        name="Radial Scale",
        description="What the whole object's size represents",
        items=[
            ('MASS', "Mass Coordinate", "Size represents the interior mass coordinate (Rmax) - a common way to visualize stellar structure/evolution"),
            ('RSUN', "Physical Radius (Rsun)", "Size represents the true physical radius, in solar radii"),
            ('LOGR', "log10(R) [Rsun]", "Size represents log10 of the physical radius in solar radii - compresses the huge radius changes a star goes through during its evolution (e.g. main sequence to giant) onto a comparable visual scale"),
        ],
        default='MASS',
    )

    # Lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_visibility_toggle_driver puts a driver directly on
    # the potential_surface object's hide_viewport/hide_render reading this
    # same property. Ben: "add a toggle... to hide/show the potential grid."
    bpy.types.Object.showPotentialGrid = bpy.props.BoolProperty(
        name="Show Potential Grid",
        description="Show or hide the Roche potential surface (wireframe landscape)",
        default=False,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_wireframe_modifier puts a driver directly on the
    # potential surface's own Wireframe modifier's use_replace reading
    # this same property. Ben: "add a toggle... that toggles between a
    # wireframe look (as is now) and a solid surface look for the
    # potential" - then, once solid mode existed: "could you show also
    # the wireframe over the solid color?" So True = wire tubes REPLACE
    # the solid faces (wireframe-only, today's default look); False = wire
    # tubes are ADDED alongside the solid faces (solid surface with the
    # wireframe overlaid on top).
    bpy.types.Object.potentialSurfaceWireframe = bpy.props.BoolProperty(
        name="Potential Surface Wireframe",
        description="Show the Roche potential surface as a wireframe only (on, default), or as a solid filled surface with the wireframe overlaid on top (off)",
        default=True,
    )

    # Also lives on the shared "Binary" empty, same pattern as
    # showPotentialGrid above - covers all 4 equipotential-ring objects (the
    # two per-star L1 rings on the landscape, and the L2/L3 rings).
    bpy.types.Object.showEquipotentialLines = bpy.props.BoolProperty(
        name="Show Equipotential Lines",
        description="Show or hide the L1/L2/L3 equipotential lines drawn on the potential grid",
        default=False,
    )

    # Radius of the Roche lobe curve's circular tube cross-section, as a
    # fraction of the star's base mesh radius (BLENDER_STAR_SCALE). Also
    # lives on the shared "Binary" empty now (see add_geo_nodes_profile's
    # shape_tube_radius). No update= callback needed: generate_nodes.
    # add_geo_nodes_profile puts a driver directly on the tube-radius Math
    # node reading this same
    # property (combined with binaryScale), so Blender's dependency graph
    # propagates a change live, same reasoning as binaryScale below.
    bpy.types.Object.rochelobeThickness = bpy.props.FloatProperty(
        name="Thickness",
        description="Radius of the Roche lobe curve's circular tube cross-section, as a fraction of the star's base mesh radius",
        default=0.03,
        min=0.001,
        max=0.3,
    )

    # Also lives on the shared "Binary" empty, same pattern as
    # showPotentialGrid above - covers all three L1/L2/L3 marker objects.
    bpy.types.Object.showLPointMarkers = bpy.props.BoolProperty(
        name="Show L1/L2/L3 Points",
        description="Show or hide the L1/L2/L3 Lagrangian point marker spheres",
        default=True,
    )

    # Also lives on the shared "Binary" empty, same pattern as
    # rochelobeThickness above. No update= callback needed: generate_nodes.
    # add_geo_nodes_l1_marker puts a driver directly on each L1/L2/L3
    # marker's Transform Scale socket reading this same property (combined
    # with binaryScale), so Blender's dependency graph propagates a change
    # to all three markers automatically. Ben: "add another option... a
    # scaling for the spheres that indicate the L1, L2, and L3 points.
    # Sometimes you cannot see them all too well." Default (0.15) matches
    # the fixed size the markers already used before this was adjustable.
    bpy.types.Object.lPointMarkerScale = bpy.props.FloatProperty(
        name="L-Point Marker Scale",
        description="Size of the L1/L2/L3 point marker spheres, as a fraction of the star's base mesh radius",
        default=0.15,
        min=0.01,
        max=10.0,  # raised from 1.0 - Ben: "make it possible to make the L points even larger than is possible now"
    )

    # Also lives on the shared "Binary" empty, same pattern as
    # showPotentialGrid above - covers both stars' 3D droplet objects.
    bpy.types.Object.showRocheLobeDroplets = bpy.props.BoolProperty(
        name="Show Roche Lobe Droplets",
        description="Show or hide the full-3D transparent Roche lobe droplet surfaces",
        default=False,
    )

    # Lives on the shared "Binary" empty (one value for both stars'
    # tubes AND both stars' 3D droplets together), same pattern as
    # binaryScale below. No update= callback needed:
    # generate_nodes.add_rochelobe_transparency_driver puts a driver
    # directly on each of the 4 materials' Mix Shader Fac input reading
    # this same property, so Blender's dependency graph propagates a
    # change to all of them automatically.
    bpy.types.Object.rochelobeTransparency = bpy.props.FloatProperty(
        name="Transparency",
        description="Mix Shader factor for the Roche lobe shells - both stars' tubes and 3D droplets (0 = fully opaque emission, 1 = fully transparent)",
        default=0.85,
        min=0.0,
        max=1.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_visibility_toggle_driver puts drivers directly on
    # the line object's hide_viewport/hide_render reading this property.
    # Ben: "add ... a BezierCurve that is straight and has one endpoint
    # fixed on star1 and the other endpoint on star2." (Briefly changed
    # to end at the L1 point instead, then reverted back to star2 - Ben:
    # "I want it again from M1 to M2 now.")
    bpy.types.Object.showDonorAccretorLine = bpy.props.BoolProperty(
        name="Show Donor-Accretor Line",
        description="Show a straight guide line from the donor's (star 1's) surface to the accretor's (star 2's) surface",
        default=True,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # a driver directly on the line's own curve.bevel_depth (Curve-native
    # thickness, not a geo-nodes Set Curve Radius) reads this property
    # combined with binaryScale - same two-variable driver shape as
    # lPointMarkerScale above. Small default - a subtle guide line, not
    # meant to visually dominate the scene.
    bpy.types.Object.donorAccretorLineRadius = bpy.props.FloatProperty(
        name="Donor-Accretor Line Radius",
        description="Thickness of the straight donor->accretor guide line, as a fraction of the star's base mesh radius",
        default=0.0,
        min=0.0,
        max=2.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_visibility_toggle_driver puts drivers directly on
    # the particle object's hide_viewport/hide_render reading this property.
    bpy.types.Object.showMassTransferParticles = bpy.props.BoolProperty(
        name="Show Particles",
        description="Show the mass-transfer particle stream (individual particles flying from the donor's L1 point to the accretor)",
        default=True,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_geo_nodes_particle_pool puts a driver directly on
    # the particle geometry-nodes' visible-count Math node reading this
    # property (combined with the baked mdot signal) - Ben: "the nr of
    # particles should be proportional to the mass transfer (proportionality
    # constant should be a setting)".
    bpy.types.Object.massTransferParticleRate = bpy.props.FloatProperty(
        name="Particle Rate",
        description="Proportionality constant between mass-transfer rate and how many of the baked particles are shown at once (higher = more particles visible for the same mdot)",
        default=1.0,
        min=0.0,
        max=5.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_geo_nodes_particle_pool puts a driver directly on
    # the fast scene-time-based local flight clock reading this property -
    # deliberately SEPARATE from timeIndex (see that function's own
    # docstring for why): this controls how fast particles visibly flow
    # from L1 to the accretor in real Blender playback time, independent of
    # which slow MESA frame/timeIndex is currently displayed.
    bpy.types.Object.massTransferFlowSpeed = bpy.props.FloatProperty(
        name="Particle Flow Speed",
        description="How fast particles visibly fly from L1 to the accretor, in local flight steps per Blender frame - independent of Time Index",
        default=1.0,
        min=0.0,
        max=20.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_geo_nodes_particle_pool puts a driver directly on
    # a hard visibility gate (the particle pool's own visible-count Math
    # node) reading this property - Ben: "there needs to be a whole stream
    # of particles... let's say you get a stream of particles only when
    # mdot is larger than 10^-7 (Msun/yr)". log_abs_mdot (the baked
    # quantity this compares against) is already log10(Mdot [Msun/yr]), so
    # this threshold is expressed the same way (log10, not linear Msun/yr)
    # for consistency with the underlying data and to avoid a fiddly
    # ~1e-7-scale linear slider - default -7.0 matches Ben's own suggested
    # value exactly. Untouched, just unused while the pool itself is
    # disabled (CREATE_MASS_TRANSFER_PARTICLES).
    bpy.types.Object.massTransferMdotThreshold = bpy.props.FloatProperty(
        name="Mdot Threshold (log10 Msun/yr)",
        description="Minimum log10(mass-transfer rate [Msun/yr]) for the mass-transfer particle stream to be visible at all - below this, no particles are shown regardless of Particle Rate. -7 = 1e-7 Msun/yr",
        default=-7.0,
        min=-20.0,
        max=0.0,
    )

    # Lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_mass_transfer_particle_scale_driver puts SCRIPTED
    # drivers directly on ParticleMassTransfer's own scale_x/y/z reading
    # this property (plus a per-frame log_abs_mdot array baked onto the
    # empty at creation time) - Ben: "add a mass transfer threshold to the
    # UI sidebar... Default it to -5... When mdot is below this threshold
    # set the scale... to 0.0. When it is above or equal to the threshold
    # set the scale to (0.2, 0.2, 0.2)." Same log10(Msun/yr) convention as
    # massTransferMdotThreshold above (a separate, currently-active control
    # for the LIVE ParticleMassTransfer sphere, not the dormant CR3BP
    # particle pool that one gates).
    bpy.types.Object.massTransferParticleThreshold = bpy.props.FloatProperty(
        name="Particle Threshold (log10 Msun/yr)",
        description="Minimum log10(mass-transfer rate [Msun/yr]) for the ParticleMassTransfer instance sphere to be visible - below this, its scale is forced to 0. -5 = 1e-5 Msun/yr",
        default=-5.0,
        min=-20.0,
        max=0.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.create_material_particle_mass_transfer puts a driver
    # directly on ParticleMassTransfer's own Emission shader Strength input
    # reading this property, same simple value=property pattern as
    # starEmissionStrength above - Ben: "add the Emission Strength from the
    # shader of the ParticleMassTransfer object into the Sidebar... Place
    # it under the Mass Transfer section." Default matches the shader's own
    # previous hardcoded default (15.0).
    bpy.types.Object.massTransferParticleEmissionStrength = bpy.props.FloatProperty(
        name="Particle Emission Strength",
        description="Strength of the ParticleMassTransfer instance sphere's own glow Emission shader",
        default=15.0,
        min=0.0,
        max=500.0,
    )

    # Lives on the shared "Binary" empty (one value for the whole system). No
    # update= callback needed: generate_nodes.add_binary_scale_driver puts a driver
    # on every object's radius/distance Math nodes reading this same property, so
    # Blender's dependency graph propagates a change to all of them automatically.
    bpy.types.Object.binaryScale = bpy.props.FloatProperty(
        name="Scale Binary",
        description="Scales the whole binary system (stellar radii + orbital separation) together, keeping them in proportion",
        default=0.01,
        min=0.0001,
        max=10.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_orbital_rotation_driver puts a SCRIPTED driver
    # directly on the empty's own rotation_euler Z axis reading this same
    # property (plus timeIndex and rotationSpeed, plus the baked
    # "binaryOmegaOrbNormalized" custom property). Ben: "let the two stars
    # rotate around the CM... When it is toggled off I want the system
    # oriented as it is now (along the x axis)" - default False matches
    # that.
    bpy.types.Object.rotateAroundCM = bpy.props.BoolProperty(
        name="Rotate Around CM",
        description="Rotate the whole binary system around its center of mass (the world origin) over time, at a rate that follows the true relative orbital speed. Off = fixed orientation along the X axis",
        default=False,
    )

    # Also lives on the shared "Binary" empty, read by the same
    # add_orbital_rotation_driver/tulips3d_orbital_rotation_lookup pair as
    # rotateAroundCM above. Ben's own design: NOT tied to the real orbital
    # period in absolute terms (an earlier, fully-physical version
    # accumulated billions of real orbits across the star's early, widely-
    # spaced frames - see that function's docstring) - this sets the
    # overall pace in rotations per Time Index step, at the point in the
    # run with the FASTEST relative orbital speed (the normalized rate
    # maxes out at 1.0 there); everywhere else the system rotates slower,
    # in proportion to the true relative orbital speed at that time.
    bpy.types.Object.rotationSpeed = bpy.props.FloatProperty(
        name="Rotation Speed",
        description="Rotations per Time Index step at the run's fastest orbital point, scaled down elsewhere to match the true relative orbital speed",
        default=0.1,
        min=0.0,
        max=5.0,
    )

    # Also lives on the shared "Binary" empty, same one-slider-for-both-stars
    # pattern as binaryScale above. No update= callback needed:
    # generate_nodes._build_star_surface_shader_network puts a driver
    # directly on each star's own glow Emission node reading this same
    # property, so Blender's dependency graph propagates a change to both
    # stars' materials automatically.
    bpy.types.Object.starEmissionStrength = bpy.props.FloatProperty(
        name="Emission Strength",
        description="Strength of the star surface's glow Emission shader (shared by both stars)",
        default=30.0,
        min=0.0,
        max=500.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes.add_visibility_toggle_driver puts a driver directly on
    # each M1/M2 label object's hide_viewport/hide_render reading this same
    # property, so Blender's dependency graph propagates a change to both
    # labels automatically. Ben: "make a toggle... to toggle the M1 and M2
    # labels on and off."
    bpy.types.Object.showStarLabels = bpy.props.BoolProperty(
        name="Show M1/M2 Labels",
        description="Show or hide the M1/M2 star name labels",
        default=True,
    )

    # Also lives on the shared "Binary" empty (or the single-star pie's own
    # root empty). No update= callback needed:
    # generate_nodes.add_visibility_toggle_driver puts a driver directly on
    # the frame-index display's hide_viewport/hide_render reading this same
    # property. Ben: "add a UI section in the sidebar called 'Labels' that
    # gives options for this info panel (give the option to show/hide it)".
    bpy.types.Object.showFrameDisplay = bpy.props.BoolProperty(
        name="Show Info Panel",
        description="Show or hide the floating Time Index / info text display",
        default=True,
    )

    # Also lives on the shared "Binary" empty (or the single-star pie's own
    # root empty). Multiplies on top of binaryScale rather than replacing it
    # (both drive the same Size input in generate_nodes.
    # create_frame_index_display) - same combined-driver pattern as
    # starLabelScale next to binaryScale. Ben: "add a scale option in the
    # sidebar to scale the info panel."
    bpy.types.Object.frameDisplayScale = bpy.props.FloatProperty(
        name="Info Panel Scale",
        description="Size of the floating Time Index / info text display, relative to its default size (multiplies on top of Scale Binary)",
        default=1.0,
        min=0.0,
        max=10.0,
    )

    # Also lives on the shared "Binary" empty. Multiplies on top of
    # binaryScale rather than replacing it (both drive the same Transform
    # node's Scale in generate_nodes.create_star_label) - so the "M1"/"M2"
    # labels still shrink/grow proportionally with the whole system via
    # binaryScale, and this just additionally scales them bigger/smaller
    # relative to that. No update= callback needed, same dependency-graph
    # propagation reasoning as binaryScale/starEmissionStrength above.
    bpy.types.Object.starLabelScale = bpy.props.FloatProperty(
        name="Label Scale",
        description="Size of the M1/M2 star labels, relative to their default size (multiplies on top of Scale Binary)",
        default=20.0,
        min=0.0,
        max=100.0,
    )

    # Also lives on the shared "Binary" empty. No update= callback needed:
    # generate_nodes._build_star_surface_shader_network puts a driver
    # directly on its color_toggle MixRGB node's Fac reading this same
    # property, same live dependency-graph propagation reasoning as every
    # other toggle here. Ben: "add a toggle in the sidebar, under Star
    # options, that toggles the Teff coloring on and off. So when it is on
    # it should be like it is now, when it is off it should use the
    # texture colors (if the texture is giving, with no texture, make the
    # star orange when the toggle is off)." Default True = today's
    # behavior (Teff-tinted).
    bpy.types.Object.useTeffColoring = bpy.props.BoolProperty(
        name="Use Teff Coloring",
        description="Tint the star surface by its real Teff color (on, default) or show the raw surface texture's own colors / a flat orange if no texture is given (off)",
        default=True,
    )

    # Lives on the shared "Binary" empty (for the binary) or the star-pie's
    # own root empty (for a single-star pie) - same shared-owner pattern as
    # binaryScale. Every node that used to be driven directly by the scene's
    # own frame number (Ben: "all nodes that are now directly driven by
    # frame number, instead link to an input in the sidebar") now reads this
    # property instead, via generate_nodes._add_time_index_driver - so the
    # user can keyframe THIS property (e.g. right-click -> Insert Keyframe,
    # or drag it while recording) for full control over playback speed/
    # easing/direction/holds, independent of the scene frame. 0 = the
    # first baked timestep, matching what the old mechanism's frame 1 meant.
    # No update= callback needed, same dependency-graph propagation
    # reasoning as binaryScale.
    bpy.types.Object.timeIndex = bpy.props.FloatProperty(
        name="Time Index",
        description="Which baked MESA timestep is displayed (0 = first). Animate this with keyframes instead of the scene frame for full control over playback",
        default=0.0,
    )

    # Lives on the shared "Binary" empty (for the binary) or the star-pie's
    # own root empty (for a single-star pie), same shared-owner pattern as
    # binaryScale/timeIndex above. No update= callback needed:
    # generate_nodes.add_visibility_toggle_driver puts a driver directly on
    # each rotation-arrow object's hide_viewport/hide_render reading this
    # same property. Ben: "make this an option you can toggle on and off in
    # the UI sidebar." Note this ONLY hides an arrow that was already built -
    # a star with no rotation data at all never gets an arrow object in the
    # first place (Ben: "if there is no rotation data for the stars, do not
    # show the arrow"), so this toggle has no effect for such a star.
    bpy.types.Object.showRotationArrows = bpy.props.BoolProperty(
        name="Show Rotation Arrows",
        description="Show or hide the rotation-rate arrows above each star (only present for stars with rotation data)",
        default=True,
    )

    # Also lives on the shared "Binary" empty / star-pie root empty, same
    # pattern as lPointMarkerScale above. No update= callback needed:
    # generate_nodes.add_geo_nodes_rotation_arrow puts a driver directly on
    # the arrow's Transform Scale (both its fixed thickness AND its omega-
    # driven length ceiling) reading this same property combined with
    # binaryScale.
    bpy.types.Object.rotationArrowScale = bpy.props.FloatProperty(
        name="Rotation Arrow Scale",
        description="Size of the rotation-rate arrows above each star, as a fraction of the star's base mesh radius",
        default=1.0,
        min=0.01,
        max=10.0,
    )

    # Also lives on the shared "Binary" empty / star-pie root empty. No
    # update= callback needed: generate_nodes.add_geo_nodes_rotation_arrow
    # puts a driver directly on a GeometryNodeSwitch reading this same
    # property (same driver-based pattern add_geo_nodes_profile's own
    # radialCoordinateMode toggle uses, though that one is a 3-way
    # EnumProperty via a GeometryNodeIndexSwitch, not a plain bool). True
    # (default) = each star's arrow
    # normalized to its OWN min/max rotation rate (always visible/legible);
    # False = both stars' arrows on one shared physical rad/s scale
    # (directly comparable, but a much-slower star's arrow can become
    # near-invisible - real binaries can differ by many orders of
    # magnitude here). Ben: "make it an option you can toggle in the
    # sidebar UI" (after testing showed a shared scale can make one star's
    # arrow effectively disappear).
    bpy.types.Object.rotationArrowRelativeScale = bpy.props.BoolProperty(
        name="Relative Arrow Scale",
        description="Scale each star's rotation arrow to its own min/max rotation rate (always visible) instead of one shared physical scale between both stars (directly comparable, but the slower star's arrow may be hard to see)",
        default=True,
    )

    # Also lives on the shared "Binary" empty / star-pie root empty. No
    # update= callback needed: generate_nodes.add_geo_nodes_rotation_arrow
    # puts a driver directly on the arrow's Transform Scale-X/Scale-Y
    # (girth only, NOT length) reading this same property, combined with
    # rotationArrowScale and binaryScale. Ben: "I would also like to be
    # able to make the arrow fatter/wider besides scale it" - a separate
    # multiplier from rotationArrowScale (which resizes the whole arrow,
    # thickness AND length ceiling together) so girth can be adjusted
    # independently.
    bpy.types.Object.rotationArrowThickness = bpy.props.FloatProperty(
        name="Rotation Arrow Thickness",
        description="Girth of the rotation-rate arrows, independent of their overall Rotation Arrow Scale (does not affect length)",
        default=1.0,
        min=0.1,
        max=10.0,
    )

def unregister():
    # Remove the properties first
    if hasattr(bpy.types.Scene, "Tulips3DSettingsUI"):
        del bpy.types.Scene.Tulips3DSettingsUI
    if hasattr(bpy.types.Object, "radialCoordinateMode"):
        del bpy.types.Object.radialCoordinateMode
    if hasattr(bpy.types.Object, "showPotentialGrid"):
        del bpy.types.Object.showPotentialGrid
    if hasattr(bpy.types.Object, "potentialSurfaceWireframe"):
        del bpy.types.Object.potentialSurfaceWireframe
    if hasattr(bpy.types.Object, "showEquipotentialLines"):
        del bpy.types.Object.showEquipotentialLines
    if hasattr(bpy.types.Object, "showLPointMarkers"):
        del bpy.types.Object.showLPointMarkers
    if hasattr(bpy.types.Object, "showRocheLobeDroplets"):
        del bpy.types.Object.showRocheLobeDroplets
    if hasattr(bpy.types.Object, "rochelobeTransparency"):
        del bpy.types.Object.rochelobeTransparency
    if hasattr(bpy.types.Object, "rochelobeThickness"):
        del bpy.types.Object.rochelobeThickness
    if hasattr(bpy.types.Object, "lPointMarkerScale"):
        del bpy.types.Object.lPointMarkerScale
    if hasattr(bpy.types.Object, "showDonorAccretorLine"):
        del bpy.types.Object.showDonorAccretorLine
    if hasattr(bpy.types.Object, "donorAccretorLineRadius"):
        del bpy.types.Object.donorAccretorLineRadius
    if hasattr(bpy.types.Object, "showMassTransferParticles"):
        del bpy.types.Object.showMassTransferParticles
    if hasattr(bpy.types.Object, "massTransferParticleRate"):
        del bpy.types.Object.massTransferParticleRate
    if hasattr(bpy.types.Object, "massTransferFlowSpeed"):
        del bpy.types.Object.massTransferFlowSpeed
    if hasattr(bpy.types.Object, "massTransferMdotThreshold"):
        del bpy.types.Object.massTransferMdotThreshold
    if hasattr(bpy.types.Object, "massTransferParticleThreshold"):
        del bpy.types.Object.massTransferParticleThreshold
    if hasattr(bpy.types.Object, "massTransferParticleEmissionStrength"):
        del bpy.types.Object.massTransferParticleEmissionStrength
    if hasattr(bpy.types.Object, "binaryScale"):
        del bpy.types.Object.binaryScale
    if hasattr(bpy.types.Object, "rotateAroundCM"):
        del bpy.types.Object.rotateAroundCM
    if hasattr(bpy.types.Object, "rotationSpeed"):
        del bpy.types.Object.rotationSpeed
    if hasattr(bpy.types.Object, "starEmissionStrength"):
        del bpy.types.Object.starEmissionStrength
    if hasattr(bpy.types.Object, "showStarLabels"):
        del bpy.types.Object.showStarLabels
    if hasattr(bpy.types.Object, "starLabelScale"):
        del bpy.types.Object.starLabelScale
    if hasattr(bpy.types.Object, "showFrameDisplay"):
        del bpy.types.Object.showFrameDisplay
    if hasattr(bpy.types.Object, "frameDisplayScale"):
        del bpy.types.Object.frameDisplayScale
    if hasattr(bpy.types.Object, "useTeffColoring"):
        del bpy.types.Object.useTeffColoring
    if hasattr(bpy.types.Object, "timeIndex"):
        del bpy.types.Object.timeIndex
    if hasattr(bpy.types.Object, "showRotationArrows"):
        del bpy.types.Object.showRotationArrows
    if hasattr(bpy.types.Object, "rotationArrowScale"):
        del bpy.types.Object.rotationArrowScale
    if hasattr(bpy.types.Object, "rotationArrowRelativeScale"):
        del bpy.types.Object.rotationArrowRelativeScale
    if hasattr(bpy.types.Object, "rotationArrowThickness"):
        del bpy.types.Object.rotationArrowThickness

    bpy.app.driver_namespace.pop('tulips3d_orbital_rotation_lookup', None)
    bpy.app.driver_namespace.pop('tulips3d_mass_transfer_particle_scale_lookup', None)
    bpy.app.driver_namespace.pop('tulips3d_radial_coordinate_mode_index', None)
    bpy.app.driver_namespace.pop('tulips3d_donor_accretor_line_x', None)
    bpy.app.driver_namespace.pop('tulips3d_star_center_x', None)

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            # This happens if the class was never registered or already removed
            pass 
