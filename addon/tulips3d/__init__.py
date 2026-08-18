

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
    "blender": (4, 5, 0),          # <-- target version
    "location": "Properties > Scene",
    "description": "Adds a 3D visualisation of the output of the MESA stellar evolution code.",
    "category": "Object",
}

BLENDER_STAR_SCALE = 10.

# ######################################################
#
# ######################################################
def load_from_pickle(filepath):
    '''Reads a dict from a pickle file'''
    dbfile = open(filepath, 'rb')    
    data_dict = pickle.load(dbfile)
    return data_dict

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
        empty.binaryScale = 0.1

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
                    base_mesh_radius=BLENDER_STAR_SCALE)
        material_name = ob_star1.name+"_Teff_mat"
        ob_star1.data.materials.append(
            generate_nodes.create_material_pie_shell(material_name, color_attr_name=Teff_attr_name, add_surface_detail=True))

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
                    shape_texture_path=rl_shape_path_1, shape_texture_max_value=rl_shape_max_1,\
                    shape_n_theta=rl_n_theta_1, shape_n_phi=rl_n_phi_1)
        material_name = RL_sphere1.name+"_rochelobe_mat"
        RL_sphere1.data.materials.append(
                    generate_nodes.create_material_pie_shell(material_name, color_attr_name="Mdot_attr", transparency=RL_sphere1.rochelobeTransparency))

        # ---------------------------------------------
        # STAR 2
        text_dir2 = d2[key.dir_structure][key.texture_dir]
        text_path2 = os.path.join(directory2, text_dir2)
        
        data_t2 = d2[key.dir_structure][key.data_t_filename_and_max]
        rmax_units_label = "Rmax_Rsun" #"Rmax"
        Rmax_exr_filename = data_t2[rmax_units_label]["filename"]
        Rmax_exr_max_val = data_t2[rmax_units_label]["max_value"]
        Rmax_exr_path = os.path.join(text_path2, Rmax_exr_filename)
        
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
                    base_mesh_radius=BLENDER_STAR_SCALE)
        material_name = ob_star2.name+"_Teff_mat"
        ob_star2.data.materials.append(
            generate_nodes.create_material_pie_shell(material_name, \
                color_attr_name=Teff_attr_name, add_surface_detail=True))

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
                    shape_texture_path=rl_shape_path_2, shape_texture_max_value=rl_shape_max_2,\
                    shape_n_theta=rl_n_theta_2, shape_n_phi=rl_n_phi_2)
        material_name = RL_sphere2.name+"_rochelobe_mat"
        RL_sphere2.data.materials.append(
                    generate_nodes.create_material_pie_shell(material_name, \
                        color_attr_name="Mdot_attr", transparency=RL_sphere2.rochelobeTransparency))

        # ---------------------------------------------
        # L1 (inner Lagrangian) point marker - sits between the two stars,
        # where the two Roche lobes physically meet (see roche_lobe.py /
        # add_geo_nodes_l1_marker). L1_dist_from_CM is computed identically
        # in both stars' own prep passes (same reasoning as r1/r2 both being
        # present in each star's own data_t), so either d1 or d2 works -
        # arbitrarily uses d1's.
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
                        binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)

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
                            binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)

                lx_mat = bpy.data.materials.new(lx_marker.name+"_mat")
                lx_mat.use_nodes = True
                lx_mat.node_tree.nodes.clear()
                lx_emission = lx_mat.node_tree.nodes.new("ShaderNodeEmission")
                lx_emission.inputs[0].default_value = color
                lx_emission.inputs[1].default_value = 3.0
                lx_output = lx_mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
                lx_mat.node_tree.links.new(lx_emission.outputs[0], lx_output.inputs[0])
                lx_marker.data.materials.append(lx_mat)
            else:
                print(f"Warning: '{marker_key}' not found in prepped data - {label} marker not created.")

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
                binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)

            generate_nodes.add_wireframe_modifier(
                potential_surface, thickness=0.15, binary_scale_source_obj=empty, base_thickness=0.15)

            pot_mat = generate_nodes.create_material_wireframe(
                potential_surface.name + "_mat", color=(0.3, 0.7, 1.0, 1.0), strength=2.0)
            potential_surface.data.materials.append(pot_mat)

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
            # height/z_offset formula as the surface itself.
            phi_l1_info = data_t.get("phi_l1_softened")
            if phi_l1_info:
                phi_l1_exr_path = os.path.join(text_path1, phi_l1_info["filename"])
                phi_l1_exr_max_val = phi_l1_info["max_value"]

                for rl_sphere, suffix in ((RL_sphere1, "1"), (RL_sphere2, "2")):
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
                        ring.name + "_mat", color=(1.0, 0.9, 0.2, 1.0), strength=4.0)
                    ring.data.materials.append(ring_mat)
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
                        binary_scale_source_obj=empty, base_mesh_radius=BLENDER_STAR_SCALE)

                    # Wireframe (used for the main surface and the L1 ring's
                    # duplicated tube) silently drops loose-edge-only
                    # geometry - make_equipotential_ring_mesh's bare closed
                    # loop has no faces at all, so it needs Skin instead
                    # (verified: Wireframe gave 0 evaluated vertices here).
                    # Ben: "same thickness and aesthetic as the L1 contour" -
                    # L1's actual tube radius is base_mesh_radius *
                    # rochelobeThickness (default 0.03) * binaryScale (see
                    # generate_nodes.add_geo_nodes_profile's shape_tube_radius) -
                    # matched here exactly via the same base_thickness value
                    # and a binaryScale driver on every skin vertex.
                    generate_nodes.add_skin_modifier(
                        outer_ring, radius=BLENDER_STAR_SCALE * 0.03,
                        binary_scale_source_obj=empty, base_thickness=BLENDER_STAR_SCALE * 0.03)

                    # Same color/brightness as the L1 ring - all three
                    # equipotentials now read as one consistent "family".
                    outer_mat = generate_nodes.create_material_wireframe(
                        outer_ring.name + "_mat", color=(1.0, 0.9, 0.2, 1.0), strength=4.0)
                    outer_ring.data.materials.append(outer_mat)
                else:
                    print(f"Warning: '{label}' equipotential ring data not found in prepped data - "
                          f"{label} ring not created.")
        else:
            print("Warning: Roche potential surface grid and/or binary_separation not found "
                  "in prepped data - potential surface not created.")

        # Frame-number readout (+ age/radii/separation/mass-transfer), floating
        # above the system, always facing camera. Both its position and text
        # size are driven by binaryScale (binary_scale_source_obj=empty), so it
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

        text_display = generate_nodes.create_frame_index_display(
            empty.name + "_frame_display", location=(0, 0, BLENDER_STAR_SCALE * 3),
            binary_scale_source_obj=empty, extra_lines=extra_lines)
        text_display.parent = empty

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

        if self.star_name == "star1":
            ob_name = settings.ob_name_star1
            directory = settings.dir_path_star1
            nr_Th = settings.mesh_th_nr_steps_star1
        elif self.star_name == "star2":
            ob_name = settings.ob_name_star2
            directory = settings.dir_path_star2
            nr_Th = settings.mesh_th_nr_steps_star2

        d = load_from_pickle(os.path.join(directory, "MESA_data_dict.pkl"))

        ob = tulips3dGeometrySimple.make_star_pie(\
            ob_name=ob_name,\
            R=BLENDER_STAR_SCALE, \
            nr_R = d[key.r_resolution], \
            nr_Th = nr_Th, \
            texture_path="",\
            phi_start = 0.0, phi_step=30.0/360*2*np.pi, \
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
            rmax_units_label = "Rmax" #"Rmax"
            Rmax_exr_filename = data_t[rmax_units_label]["filename"]
            Rmax_exr_max_val = data_t[rmax_units_label]["max_value"]
            Rmax_exr_path = os.path.join(text_path, Rmax_exr_filename)
            print(os.path.isfile(Rmax_exr_path), Rmax_exr_path)
            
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
                    Teff_attr_name=Teff_attr_name)
                material_name = ob.name+"_"+sub_ob.name+"_mat"
                sub_ob.data.materials.append(
                    generate_nodes.create_material_profile(material_name, \
                        data_texture_path=profile_path))
            elif sub_ob["pie_type"] == "outer_sph":
                generate_nodes.add_geo_nodes_profile(sub_ob, \
                    radius_texture_path=Rmax_exr_path, \
                    texture_max_value=Rmax_exr_max_val, \
                    teff_texture_path=Teff_exr_path,\
                    star_radius_attr_name=star_radius_attr_name, \
                    Teff_attr_name=Teff_attr_name)
                material_name = ob.name+"_"+sub_ob.name+"_Teff_mat"
                sub_ob.data.materials.append(
                    generate_nodes.create_material_pie_shell(material_name, \
                        color_attr_name=Teff_attr_name, add_surface_detail=True))

        # Frame-number + age readout, floating above the star, always facing camera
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

        text_display = generate_nodes.create_frame_index_display(
            ob.name + "_frame_display", location=(0, 0, BLENDER_STAR_SCALE * 1.5),
            extra_lines=extra_lines)
        text_display.parent = ob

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

            mat = ob.material_slots[0].material
            print("Mat name", mat.name)
            # if material_name in mat.name:
                # print("Mat naming: ", material_name, mat.name)
            print(mat)
            
            profile_path2 = get_profile_texture_path(ob.parent, directory, selected_profile)
            print("Update succes: ", generate_nodes.update_material_profile(mat, profile_path2))

def update_rochelobe_transparency(self, context):
    '''Update callback for Object.rochelobeTransparency: pushes the slider value
    into the Mix Shader Fac input of the Roche lobe shell material (see
    generate_nodes.create_material_pie_shell), live in the viewport/render.'''
    for slot in self.material_slots:
        mat = slot.material
        if mat is None or not mat.use_nodes:
            continue
        for node in mat.node_tree.nodes:
            if node.type == 'MIX_SHADER':
                node.inputs[0].default_value = self.rochelobeTransparency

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
        description="",
        default=50,
        # min=3,
        # max=256,
    )
    mesh_th_nr_steps_star2 : IntProperty(
        name="Theta #steps mesh star 2",
        description="",
        default=50,
        # min=3,
        # max=256,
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

        col.separator()
        op_star1 = col.operator("object.tulips3d_create_star_profile_pie", icon='MESH_CUBE')
        op_star1.star_name="star1"


        col.separator(factor=1.0, type='LINE')
        col.label(text = "Star 2")

        col = layout.column()
        col.prop(settings, "ob_name_star2")
        col.prop(settings, "dir_path_star2")

        col.separator()
        op_star2 = col.operator("object.tulips3d_create_star_profile_pie", icon='MESH_CUBE')
        op_star2.star_name="star2"

        col.separator(factor=1.0, type='LINE')
        col.label(text = "Binary system")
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
            if 'pie_type' in context.object.keys():

                resampled, original, time_scale_type = get_time_resolution_info(context.object)
                if resampled is not None:
                    col.label(text = "MESA Time Steps: ")
                    col.label(text = f"  Resampled: {resampled}")
                    col.label(text = f"  Original: {original}")
                    col.label(text = f"  Sampling: {time_scale_type}")

                if context.object['pie_type'] == "pie":
                    col.separator(factor=1.0, type='LINE')
                    col.label(text = "MESA Profile: ")
                    col.prop(ob, "mesaProfileEnum")

                    # col.separator(factor=1.0, type='LINE')
                    # col.label(text = "MESA time index: ")
                    # col.prop(ob, "mesaProfileTime")
                
                if context.object['pie_type'] == "master":
                    col.separator(factor=1.0, type='LINE')
                    col.label(text = "Opening factor: ")
                    col.prop(ob, "starOpeningFactor")

                if context.object['pie_type'] == "rochelobe_sph":
                    col.separator(factor=1.0, type='LINE')
                    col.label(text = "Roche Lobe: ")
                    col.prop(ob, "rochelobeTransparency")
                    col.prop(ob, "rochelobeThickness")

                if context.object['pie_type'] in ("star_sph", "rochelobe_sph") and context.object.parent:
                    col.separator(factor=1.0, type='LINE')
                    col.label(text = "Binary System: ")
                    col.prop(context.object.parent, "binaryScale")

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

    # The enum needs to be linked to the object (not scene), to update propertly
    # https://harlepengren.com/how-to-make-a-dynamic-dropdown-in-blender-python/
    bpy.types.Object.mesaProfileEnum = bpy.props.EnumProperty(name="",description="a dynamic list",\
        default = 0,\
        items=get_prof_enum,\
        update=update_profile)#mesaDataProfEnum_update)

    bpy.types.Object.rochelobeTransparency = bpy.props.FloatProperty(
        name="Transparency",
        description="Mix Shader factor for the Roche lobe shell (0 = fully opaque emission, 1 = fully transparent)",
        default=0.0,  # solid by default now that the shape is a thin ring, not a full sphere blob
        min=0.0,
        max=1.0,
        update=update_rochelobe_transparency,
    )

    # Radius of the Roche lobe curve's circular tube cross-section, as a
    # fraction of the star's base mesh radius (BLENDER_STAR_SCALE). No
    # update= callback needed: generate_nodes.add_geo_nodes_profile puts a
    # driver directly on the tube-radius Math node reading this same
    # property (combined with binaryScale), so Blender's dependency graph
    # propagates a change live, same reasoning as binaryScale below.
    bpy.types.Object.rochelobeThickness = bpy.props.FloatProperty(
        name="Thickness",
        description="Radius of the Roche lobe curve's circular tube cross-section, as a fraction of the star's base mesh radius",
        default=0.03,
        min=0.001,
        max=0.3,
    )

    # Lives on the shared "Binary" empty (one value for the whole system). No
    # update= callback needed: generate_nodes.add_binary_scale_driver puts a driver
    # on every object's radius/distance Math nodes reading this same property, so
    # Blender's dependency graph propagates a change to all of them automatically.
    bpy.types.Object.binaryScale = bpy.props.FloatProperty(
        name="Scale Binary",
        description="Scales the whole binary system (stellar radii + orbital separation) together, keeping them in proportion",
        default=0.1,
        min=0.0001,
        max=10.0,
    )

def unregister():
    # Remove the properties first
    if hasattr(bpy.types.Scene, "Tulips3DSettingsUI"):
        del bpy.types.Scene.Tulips3DSettingsUI
    if hasattr(bpy.types.Object, "rochelobeTransparency"):
        del bpy.types.Object.rochelobeTransparency
    if hasattr(bpy.types.Object, "rochelobeThickness"):
        del bpy.types.Object.rochelobeThickness
    if hasattr(bpy.types.Object, "binaryScale"):
        del bpy.types.Object.binaryScale

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            # This happens if the class was never registered or already removed
            pass 
