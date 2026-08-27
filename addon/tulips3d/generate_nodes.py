
import bpy
import math
import os
import numpy as np


# ######################################################
# ######################################################
# BINARY SYSTEM MATERIAL AND GEO NODES
# ######################################################
# ######################################################

# ######################################################
# ######################################################
# SINGLE STAR PROFILE MATERIAL AND GEO NODES
# ######################################################
# ######################################################

# ######################################################
# Driver helper: rotate the whole binary system around the CM (world
# origin) over time (Ben: "let the two stars rotate around the CM...
# rotating the whole binary system around the origin"). Speed is an
# artist-controlled rate (rotations per Time Index step), MODULATED by the
# real relative orbital angular velocity (Ben's own design, after a first,
# fully-physical cumulative-phase version was found to accumulate BILLIONS
# of real orbits across the star's own early, widely-time-spaced frames -
# numerically fine, but visually useless: animating through those frames
# would blur through all of that in one small Time Index step). Not tied
# to real elapsed time at all any more - see
# DataPrepTulips3D.mesa_data_interp's "omega_orb" (now a plain per-frame
# instantaneous rate, NOT integrated over real seconds).
# ######################################################
def tulips3d_orbital_rotation_lookup(obj_name, t, rotations_per_step):
    '''Registered in bpy.app.driver_namespace (see register()/unregister())
    so a SCRIPTED driver expression can call it by name. Computes the
    accumulated rotation (radians) at time index t: at each whole Time
    Index step, the system advances by
    `rotations_per_step * 2*pi * (that step's own normalized orbital rate)`
    - so the ARTIST sets the overall pace (rotations per step, not tied to
    real years/seconds at all), while the relative SPEED still tracks the
    true orbital motion (faster where the real period is shorter, e.g.
    once significant mass transfer has shrunk the orbit). Trapezoidal
    accumulation between whole steps, then linearly interpolated for
    fractional t - same pixel/step-centered interpolation idea as every
    other per-frame lookup in this file, just computed fresh in Python
    here (cheap - at most ~1000 elements) instead of via a baked texture,
    since it also depends on the LIVE rotations_per_step slider, which a
    texture baked once at data-prep time could never reflect.

    Looks up the per-frame normalized ([0,1], its own run's max = 1) rate
    array baked as a custom ID-property list on the named object (see
    add_orbital_rotation_driver's docstring for why this needs a real
    array + accumulation rather than a single linear driver expression).
    Returns 0.0 if the object or its rate array isn't found (defensive -
    should not normally happen, since the driver that calls this is only
    ever added alongside the array).'''
    obj = bpy.data.objects.get(obj_name)
    if obj is None or "binaryOmegaOrbNormalized" not in obj.keys():
        return 0.0
    arr = obj["binaryOmegaOrbNormalized"]
    n = len(arr)
    if n < 2:
        return 0.0
    arr = np.array(arr)
    increments = rotations_per_step * 2. * np.pi * 0.5 * (arr[1:] + arr[:-1])
    cum = np.concatenate([[0.], np.cumsum(increments)])
    return float(np.interp(t, np.arange(n), cum))


def add_orbital_rotation_driver(obj):
    '''Adds a driver to obj's own rotation_euler Z axis, spinning the WHOLE
    binary system around the CM (obj sits at the world origin) as time
    index advances, at a rate that's artist-controlled overall
    (obj.rotationSpeed, rotations per Time Index step) but modulated by the
    true relative orbital angular velocity (see
    tulips3d_orbital_rotation_lookup's docstring for why it's not simply
    the real physical rate). Rotating obj ITSELF (rather than each child
    individually) is what makes "the whole system rotate together" free of
    extra work - every star, Roche lobe, label, marker, arrow etc. is
    positioned in LOCAL space relative to obj (X offset from r1/r2, Z
    offset for labels/arrows), so they all get carried around rigidly by
    this one parent rotation. Rotation is around Z (this project's fixed
    "orbital-plane-normal" convention, same axis the rotation arrows point
    along - the orbital plane is the local XY plane by construction, since
    the two stars sit along local X).

    Caller must first set obj["binaryOmegaOrbNormalized"] =
    list(omega_orb_array / omega_orb_array.max()) (a plain Python list of
    floats in [0,1], not a numpy array - ID properties can't store those
    directly) before calling this. Toggled by obj.rotateAroundCM (Ben:
    default off, "system oriented as it is now, along the x axis") - a
    plain per-frame texture sample can't be read by an object-transform
    driver at all (same "drivers can't sample an animated image texture"
    limitation as the mass-transfer stream/rotation arrows - see their
    docstrings), but unlike those, this value only needs to reach a plain
    OBJECT PROPERTY (rotation_euler), not a geometry-nodes/material node
    tree - so instead of a stored-attribute detour, the whole rate array is
    stored directly as a custom ID-property list on obj and read back via
    a SCRIPTED driver calling tulips3d_orbital_rotation_lookup (registered
    in bpy.app.driver_namespace) - the standard Blender technique for "a
    driver needs more than a single linear expression of its input
    variables can express".'''
    dr = obj.driver_add("rotation_euler", 2).driver
    dr.type = 'SCRIPTED'
    var_t = dr.variables.new()
    var_t.name = "time_index"
    var_t.targets[0].id_type = 'OBJECT'
    var_t.targets[0].id = obj
    var_t.targets[0].data_path = "timeIndex"
    var_rate = dr.variables.new()
    var_rate.name = "rate"
    var_rate.targets[0].id_type = 'OBJECT'
    var_rate.targets[0].id = obj
    var_rate.targets[0].data_path = "rotationSpeed"
    var_r = dr.variables.new()
    var_r.name = "rotate"
    var_r.targets[0].id_type = 'OBJECT'
    var_r.targets[0].id = obj
    var_r.targets[0].data_path = "rotateAroundCM"
    dr.expression = f"tulips3d_orbital_rotation_lookup('{obj.name}', time_index, rate) if rotate else 0.0"


# ######################################################
# Driver helper: lets one shared property (binaryScale, on the "Binary" empty)
# live-rescale a node input across every object in a binary system at once.
# ######################################################
def add_binary_scale_driver(socket, texture_max_value, source_obj, sign=1.0):
    '''Adds a driver to a node input socket's default_value, so that
    value = texture_max_value * sign * source_obj.binaryScale, overriding
    whatever static default_value was set beforehand.'''
    dr = socket.driver_add("default_value").driver
    var = dr.variables.new()
    var.name = "scale"
    var.targets[0].id_type = 'OBJECT'
    var.targets[0].id = source_obj
    var.targets[0].data_path = "binaryScale"
    dr.expression = f"{texture_max_value} * {sign} * scale"

# ######################################################
# Driver helper: lets one shared property (rochelobeTransparency, on the
# "Binary" empty) live-control every Roche-lobe-related material's
# transparency at once - both stars' flat tubes AND both stars' full-3D
# droplets share this one value, so the "Roche Lobes" sidebar group's
# Transparency slider works no matter which binary object is selected.
# ######################################################
def add_rochelobe_transparency_driver(mat, source_obj):
    '''Adds a driver to mat's Mix Shader Fac input reading
    source_obj.rochelobeTransparency, overriding whatever static Fac value
    the material was built with. No-op if mat has no Mix Shader node (should
    not happen for create_material_pie_shell/create_material_rochelobe_droplet,
    both of which always build one).'''
    if mat is None or not mat.use_nodes:
        return
    for node in mat.node_tree.nodes:
        if node.type == 'MIX_SHADER':
            dr = node.inputs[0].driver_add("default_value").driver
            var = dr.variables.new()
            var.name = "transparency"
            var.targets[0].id_type = 'OBJECT'
            var.targets[0].id = source_obj
            var.targets[0].data_path = "rochelobeTransparency"
            dr.expression = "transparency"

# ######################################################
# Driver helper: lets one shared boolean property (e.g. showStarLabels, on
# the "Binary" empty) toggle an object's viewport/render visibility.
# ######################################################
def add_visibility_toggle_driver(obj, source_obj, prop_name):
    '''Adds drivers to obj.hide_viewport and obj.hide_render, both reading
    "not show" where show = source_obj.<prop_name> (a BoolProperty where
    True means "visible") - hide_* is True when hidden, the inverse of a
    "show" checkbox, so the expression negates it. Both hide_viewport and
    hide_render are ordinary animatable/drivable booleans in Blender.'''
    for path in ("hide_viewport", "hide_render"):
        dr = obj.driver_add(path).driver
        var = dr.variables.new()
        var.name = "show"
        var.targets[0].id_type = 'OBJECT'
        var.targets[0].id = source_obj
        var.targets[0].data_path = prop_name
        dr.expression = "not show"


# ######################################################
# Geometry nodes to add to the profile pies and outer
# pie shell
# ######################################################
def add_geo_nodes_profile(obj, radius_texture_path, texture_max_value, teff_texture_path, \
                    scale_radius=1, nr_of_files=498, \
                    star_radius_attr_name = "StarRadiusAttribute",\
                    Teff_attr_name = "TeffAttribute",\
                    distance_texture_path=None, distance_texture_max_value=None,\
                    distance_sign=1.0,\
                    binary_scale_source_obj=None,\
                    base_mesh_radius=1.0,\
                    shape_texture_path=None, shape_texture_max_value=None,\
                    shape_n_theta=24, shape_n_phi=24, shape_n_tube_sides=8,\
                    alt_radius_texture_path=None, alt_radius_texture_max_value=None,\
                    radial_scale_mode_source_obj=None,\
                    profile_color_texture_path=None, profile_color_attr_name="ProfileColorAttribute"\
                    ):
    ''' Creates geometry nodes to scale the star and to save the Teff and the star radius
    as attributes to use in the shader nodes.

    If binary_scale_source_obj is given (the shared "Binary" empty), the radius and
    (if present) distance Math nodes get a driver on top of their initial
    texture_max_value-based default_value, reading binary_scale_source_obj.binaryScale.
    This lets one shared property (editable from the sidebar on any object in the
    binary) live-rescale the whole system together, keeping stellar size and
    orbital separation in the same relative proportion. scale_radius is still used
    as the initial value (and is what single-star pies - which have no
    binary_scale_source_obj - keep using as a plain static factor).

    If distance_texture_path is given (a 1D EXR of the object's time-dependent
    distance to the binary center of mass, e.g. the "r1"/"r2" texture from
    DataPrepTulips3D), it is sampled with the same frame-driven UV used for the
    radius/Teff textures and fed into the same Transform node's Translation socket
    (along X), animating the object's offset from the origin alongside its radius.
    distance_sign flips which side of the center of mass the object sits on
    (e.g. -1.0 for star 1, +1.0 for star 2).

    base_mesh_radius must be the radius (in Blender units) the object's base mesh
    was actually built at (e.g. BLENDER_STAR_SCALE). This matters because the
    Transform node's Scale socket *multiplies* that pre-existing mesh size (so the
    radius conversion rate - Blender units per Rsun - implicitly includes it
    already), while Translation is an absolute offset with no such built-in
    factor. Without correcting for that here, a star's rendered radius and its
    rendered distance from the center of mass end up on two different Rsun-per-
    Blender-unit scales (one off by exactly base_mesh_radius from the other),
    which is what caused the two stars to visibly overlap/swallow the origin -
    not a data problem, both r1/r2 and Rmax_Rsun are correctly in solar radii.

    If shape_texture_path is given (a baked image SEQUENCE - one EXR per
    frame, each a (theta x phi) grid of radii - from
    DataPrepTulips3D.roche_lobe/save_to_texture's rochelobe_1/rochelobe_2
    baking, used for a physically-shaped Roche lobe CURVE built via
    tulips3dGeometrySimple.make_roche_lobe_curve), this REPLACES the uniform
    Scale-based sizing entirely (radius_texture_path/texture_max_value are
    ignored): each vertex reads its (theta, side) and rest centerline
    direction from stored named attributes ("PathTheta"/"PathSide"/
    "RochelobeRestDir"/"RochelobeZSign" - see make_roche_lobe_curve), samples
    the current frame's image at that angular slot, and is displaced along
    its own rest centerline direction by that radius (plus a small, roughly
    constant-width ribbon offset in Z) via GeometryNodeSetPosition, rather
    than the whole mesh being scaled uniformly. scale_transform_node's Scale
    socket is left at its default (1,1,1) in this mode; Translation (the CM
    offset) still works exactly as always. Because Set Position is an
    absolute operation (like Translation, unlike Scale), it does not get
    base_mesh_radius "for free" either - it is folded in explicitly here, the
    same reasoning as the distance/Translation case above. shape_ribbon_height
    is the ribbon's Z half-height as a fraction of base_mesh_radius.

    alt_radius_texture_path/alt_radius_texture_max_value (single-star pies
    only, not the binary - Ben: "make this toggle functionality only
    available for the star pies for now and leave the binary visualisation
    untouched"): an alternate whole-object-size texture (the "Rmax" -
    mass-coordinate - scalar, as opposed to radius_texture_path's own
    "Rmax_Rsun" physical radius) - "that is a typical way to look at stars
    and how they evolve over time." When given, builds a SECOND, parallel
    Image-node -> Separate XYZ -> (multiply by ITS OWN max_value) chain
    alongside the primary one, then a GeometryNodeSwitch (driven by
    radial_scale_mode_source_obj.useRsunRadialCoordinate, a plain bool -
    True picks the primary/Rsun chain, False picks this alt/Mass chain)
    selects which one actually reaches the Transform node's Scale socket -
    each chain keeps its OWN correctly-matched max_value multiply constant,
    so switching textures also switches to the right physical scale factor
    for whichever one is active. Ignored (no switch built at all) when not
    given, e.g. for the binary's own star_sph/rochelobe_sph calls - those
    keep exactly their original single-texture behavior.

    profile_color_texture_path (single-star "pie" objects only, via
    create_material_profile's replacement - see its own docstring): the
    per-radius MESA-profile color data (chem/logT/etc) used to be sampled
    directly in the material's own shader network, relying on Blender's
    native image-SEQUENCE auto-stepping (tied to scene.frame_current, with
    no drivable "which frame" field at all - confirmed empirically). Moved
    here instead, since GeometryNodeImageTexture's 'Frame' INPUT SOCKET *is*
    drivable (already used this way for the Roche-lobe/potential/ring shape
    textures above): each vertex's (radius_fraction, theta_fraction) - the
    same Z/R->arccos->/pi convention the old shader network used - samples
    this frame-driven image, and the result is stored as a
    profile_color_attr_name FLOAT_COLOR attribute the material just reads
    back via a plain Attribute node. radius_fraction reuses length_node/
    stat_node's Max output already computed below for StarRadiusAttribute,
    so it is scale-invariant (both numerator and denominator grow/shrink
    together as the star animates) and always matches StarRadiusAttribute
    exactly - no separate re-derivation needed.'''

    img_R = load_texture(radius_texture_path) if radius_texture_path else None
    img_alt_R = load_texture(alt_radius_texture_path) if alt_radius_texture_path else None
    img_Teff = load_texture(teff_texture_path)
    img_dist = load_texture(distance_texture_path) if distance_texture_path else None
    img_profile_color = load_texture(profile_color_texture_path) if profile_color_texture_path else None
    if img_profile_color is not None:
        img_profile_color.source = 'SEQUENCE'

    # === CREATE NODE GROUP & MODIFIER ===
    node_group_name = "NodeGroup"
    try:
        node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')
        print(f"✓ Created node group: '{node_group_name}'")
    except Exception as e:
        node_group = bpy.data.node_groups.get(node_group_name)
        if not node_group:
            print(f"Error creating node group: {e}")
            return None
        print(f"✓ Reused existing node group: '{node_group_name}'")
    
    # === SETUP MODIFIER ===
    mod_name = "mod_StoreRadiusStar"
    geom_mod = None
    for mod in obj.modifiers:
        if mod.type == 'NODES' and mod.name == mod_name:
            geom_mod = mod
            break
    
    if geom_mod is None:
        geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    
    geom_mod.node_group = node_group
    
    # === DEFINE INTERFACE ===
    if hasattr(node_group.interface, 'clear'):
        node_group.interface.clear()
    
    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    print("✓ Interface sockets defined")
    
    # Clear nodes
    for node in node_group.nodes:
        node_group.nodes.remove(node)
    node_group.links.clear()
    
    # IN/OUT NODES
    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-200, 0)
    
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (1200, 0)

    # SCALE GEOMETRY
    # Pixel-centered frame->U mapping (index = frame_current - 1, U =
    # (index+0.5)/nr_of_files) - matches add_geo_nodes_l1_marker's more
    # precise convention, NOT the original 'frame'/(nr_of_files+1) formula
    # here (which lands *between* pixel centers in general). That original
    # formula was a real, measured bug: for a fast-changing quantity (r1
    # during active mass transfer, verified changing by >1 Rsun per frame
    # around one specific frame) the resulting blend error was large enough
    # to visibly break the Roche-lobe tips' L1 alignment (Ben: "the two
    # parts of the L1 equipotential do not always connect") - r2 in the
    # same frame changes slowly, so distance_sign=+1 side error was
    # negligible while the -1 side's wasn't, exactly the asymmetric gap
    # observed. Fixed here (not just for Roche lobes) since it's the same
    # frame_input_vector_node/scale_frame_vector_node feeding every texture
    # sample in this function (radius, Teff, distance, shape) - all of them
    # had the same imprecision, just usually too small to notice on
    # smoothly-varying data.
    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1200, 0)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation="SCALE"
    scale_frame_vector_node.location = (-1000, 0)
    #print([i.type for i in list(scale_frame_vector_node.inputs)])
    scale_frame_vector_node.inputs[3].default_value = 1./nr_of_files
    # scale_frame_vector_node.location = (-800, -200)

    if not shape_texture_path:
        # Radius texture and image node
        radius_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
        radius_texture_node.location = (-700,-400)
        image_node = node_group.nodes.new("GeometryNodeInputImage")
        image_node.location = (-1000,-400)
        image_node.image = img_R

        sep_radius_text_node = node_group.nodes.new("ShaderNodeSeparateXYZ")
        sep_radius_text_node.location = (-400, -400)

        # HERE SCALE WITH THE MAX VALUE!
        scale_radius_math_node = node_group.nodes.new("ShaderNodeMath")
        scale_radius_math_node.location = (-200, -400)
        scale_radius_math_node.operation="MULTIPLY"
        scale_radius_math_node.inputs[1].default_value = texture_max_value*scale_radius

        if binary_scale_source_obj is not None:
            add_binary_scale_driver(scale_radius_math_node.inputs[1], texture_max_value, binary_scale_source_obj)

        # Mass<->Rsun whole-object-size toggle (single-star pies only - see
        # docstring): a second, parallel chain sampling the alternate
        # ("Mass"/"Rmax") texture, each chain keeping its own correctly-
        # matched max_value constant, switched by a GeometryNodeSwitch
        # rather than mutating one shared Image node's .image datablock -
        # driver-based, so both the "pie" and "outer_sph" objects (each
        # built by a separate call to this function) stay in sync from one
        # shared property with no Python update-callback needed.
        radius_scale_output = scale_radius_math_node
        if alt_radius_texture_path:
            alt_radius_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
            alt_radius_texture_node.location = (-700, -200)
            alt_image_node = node_group.nodes.new("GeometryNodeInputImage")
            alt_image_node.location = (-1000, -200)
            alt_image_node.image = img_alt_R

            alt_sep_radius_text_node = node_group.nodes.new("ShaderNodeSeparateXYZ")
            alt_sep_radius_text_node.location = (-400, -200)

            alt_scale_radius_math_node = node_group.nodes.new("ShaderNodeMath")
            alt_scale_radius_math_node.location = (-200, -200)
            alt_scale_radius_math_node.operation = "MULTIPLY"
            alt_scale_radius_math_node.inputs[1].default_value = alt_radius_texture_max_value*scale_radius
            if binary_scale_source_obj is not None:
                add_binary_scale_driver(alt_scale_radius_math_node.inputs[1], alt_radius_texture_max_value, binary_scale_source_obj)

            radius_switch_node = node_group.nodes.new("GeometryNodeSwitch")
            radius_switch_node.input_type = 'FLOAT'
            radius_switch_node.location = (50, -300)
            # False -> Mass (alt) chain, True -> Rsun (primary) chain -
            # matches Object.useRsunRadialCoordinate's own True=Rsun sense.
            if radial_scale_mode_source_obj is not None:
                dr = radius_switch_node.inputs['Switch'].driver_add("default_value").driver
                var = dr.variables.new()
                var.name = "mode"
                var.targets[0].id_type = 'OBJECT'
                var.targets[0].id = radial_scale_mode_source_obj
                var.targets[0].data_path = "useRsunRadialCoordinate"
                dr.expression = "mode"
            radius_scale_output = radius_switch_node

        combine_radius_text_node = node_group.nodes.new("ShaderNodeCombineXYZ")
        combine_radius_text_node.location = (0,-400)

    scale_transform_node = node_group.nodes.new("GeometryNodeTransform")
    scale_transform_node.location = (200,0)

    # Distance-from-center-of-mass texture (optional; used for binary orbital
    # positioning). Same frame-driven UV as the radius/Teff textures, sampled from
    # a separate 1D texture ("r1"/"r2" from DataPrepTulips3D), then fed into the
    # same Transform node's Translation socket (along X).
    if img_dist is not None:
        dist_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
        dist_texture_node.location = (-700, -700)
        image_node_dist = node_group.nodes.new("GeometryNodeInputImage")
        image_node_dist.location = (-1000, -700)
        image_node_dist.image = img_dist

        sep_dist_text_node = node_group.nodes.new("ShaderNodeSeparateXYZ")
        sep_dist_text_node.location = (-400, -700)

        # HERE SCALE WITH THE MAX VALUE (and flip sign depending on which side
        # of the center of mass this object sits on)! Re-use the same scale_radius
        # factor as the star's own radius: r1/r2 and Rmax_Rsun are both in the same
        # physical (Rsun) units, so applying the same conversion factor to both
        # keeps stellar size and orbital separation in consistent proportion.
        # Also apply base_mesh_radius: the radius path gets this factor "for free"
        # because Scale multiplies the pre-existing mesh size, but Translation is
        # an absolute offset with no such built-in factor - without it here, the
        # two ended up on different Rsun-per-Blender-unit scales (see docstring).
        scale_dist_math_node = node_group.nodes.new("ShaderNodeMath")
        scale_dist_math_node.location = (-200, -700)
        scale_dist_math_node.operation = "MULTIPLY"
        scale_dist_math_node.inputs[1].default_value = \
            distance_texture_max_value * scale_radius * distance_sign * base_mesh_radius

        if binary_scale_source_obj is not None:
            add_binary_scale_driver(scale_dist_math_node.inputs[1], distance_texture_max_value * base_mesh_radius, \
                                     binary_scale_source_obj, sign=distance_sign)

        combine_dist_text_node = node_group.nodes.new("ShaderNodeCombineXYZ")
        combine_dist_text_node.location = (0, -700)

    # Teff texture and image node
    Teff_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
    Teff_texture_node.location = (400,300)
    image_node_Teff = node_group.nodes.new("GeometryNodeInputImage")
    image_node_Teff.location = (100,250)
    image_node_Teff.image = img_Teff

    # Per-vertex Roche-lobe-CURVE texture (see docstring). The mesh
    # (tulips3dGeometrySimple.make_roche_lobe_curve) is a thin ribbon tracing
    # just the phi=0/phi=pi cross-section, so each vertex already carries
    # its own (theta, side) and centerline direction as STORED attributes
    # (no need to re-derive them from position via arccos/atan2 the way the
    # old full-3D-droplet version did - the ribbon's raw rest position
    # includes a small Z offset that would corrupt that derivation anyway).
    # Samples the current frame's baked radius grid at that angular slot and
    # displaces the vertex's centerline along its own rest direction by that
    # radius, then re-adds the small fixed ribbon Z-offset on top.
    if shape_texture_path:
        img_shape = load_texture(shape_texture_path)
        img_shape.source = 'SEQUENCE'
        img_shape.colorspace_settings.name = 'Non-Color'

        shape_theta_attr = node_group.nodes.new('GeometryNodeInputNamedAttribute')
        shape_theta_attr.data_type = 'FLOAT'
        shape_theta_attr.inputs[0].default_value = "PathTheta"
        shape_theta_attr.location = (-1200, -900)

        shape_side_attr = node_group.nodes.new('GeometryNodeInputNamedAttribute')
        shape_side_attr.data_type = 'FLOAT'
        shape_side_attr.inputs[0].default_value = "PathSide"
        shape_side_attr.location = (-1200, -1050)

        shape_restdir_attr = node_group.nodes.new('GeometryNodeInputNamedAttribute')
        shape_restdir_attr.data_type = 'FLOAT_VECTOR'
        shape_restdir_attr.inputs[0].default_value = "RochelobeRestDir"
        shape_restdir_attr.location = (-1200, -1200)

        shape_pathindex_attr = node_group.nodes.new('GeometryNodeInputNamedAttribute')
        shape_pathindex_attr.data_type = 'FLOAT'
        shape_pathindex_attr.inputs[0].default_value = "PathIndex"
        shape_pathindex_attr.location = (-1200, -1350)

        shape_tubeangle_attr = node_group.nodes.new('GeometryNodeInputNamedAttribute')
        shape_tubeangle_attr.data_type = 'FLOAT'
        shape_tubeangle_attr.inputs[0].default_value = "TubeAngle"
        shape_tubeangle_attr.location = (-1200, -1500)

        # theta_fraction = PathTheta/pi.
        shape_theta_frac = node_group.nodes.new('ShaderNodeMath')
        shape_theta_frac.operation = 'DIVIDE'
        shape_theta_frac.inputs[1].default_value = math.pi
        shape_theta_frac.location = (-600, -1000)

        # Row (image row axis runs opposite to the theta index used to build
        # it - row 0 of the loaded image reads back as theta=pi, not theta=0,
        # verified against known values from the pickle before wiring this up
        # "blind") then converted to a pixel-CENTER V coordinate, not a
        # pixel-edge one: vertices sit exactly at grid-aligned theta values,
        # so a naive V=1-theta_fraction lands exactly on a pixel boundary,
        # and Linear interpolation then blends 50/50 with the neighbouring
        # row - confirmed empirically as a content-dependent ~5% bias before
        # this fix (not a constant ratio like the earlier luminance bug, so
        # harder to spot; caught it by cross-checking sampled vertex
        # distances against known pickle values before trusting this "blind").
        shape_theta_flip = node_group.nodes.new('ShaderNodeMath')
        shape_theta_flip.operation = 'SUBTRACT'
        shape_theta_flip.inputs[0].default_value = 1.0
        shape_theta_flip.location = (-400, -1000)

        shape_row = node_group.nodes.new('ShaderNodeMath')
        shape_row.operation = 'MULTIPLY'
        shape_row.inputs[1].default_value = float(shape_n_theta - 1)
        shape_row.location = (-350, -1000)

        shape_row_center = node_group.nodes.new('ShaderNodeMath')
        shape_row_center.operation = 'ADD'
        shape_row_center.inputs[1].default_value = 0.5
        shape_row_center.location = (-300, -1000)

        shape_theta_v = node_group.nodes.new('ShaderNodeMath')
        shape_theta_v.operation = 'DIVIDE'
        shape_theta_v.inputs[1].default_value = float(shape_n_theta)
        shape_theta_v.location = (-250, -1000)

        # Column: PathSide=+1 (phi=0 half of the loop) -> column 0;
        # PathSide=-1 (phi=pi half) -> column n_phi/2 (phi=pi exactly, since
        # the baked phi grid is linspace(0, 2pi, n_phi, endpoint=False)).
        # phi_idx = (1-PathSide)/2 * (n_phi/2), then the same pixel-center
        # treatment as the row/V case above.
        shape_side_flip = node_group.nodes.new('ShaderNodeMath')
        shape_side_flip.operation = 'SUBTRACT'
        shape_side_flip.inputs[0].default_value = 1.0
        shape_side_flip.location = (-1000, -1050)

        shape_col = node_group.nodes.new('ShaderNodeMath')
        shape_col.operation = 'MULTIPLY'
        shape_col.inputs[1].default_value = float(shape_n_phi) / 4.  # (1/2) * (n_phi/2)
        shape_col.location = (-800, -1050)

        shape_col_center = node_group.nodes.new('ShaderNodeMath')
        shape_col_center.operation = 'ADD'
        shape_col_center.inputs[1].default_value = 0.5
        shape_col_center.location = (-700, -1050)

        shape_phi_u = node_group.nodes.new('ShaderNodeMath')
        shape_phi_u.operation = 'DIVIDE'
        shape_phi_u.inputs[1].default_value = float(shape_n_phi)
        shape_phi_u.location = (-600, -1050)

        shape_uv = node_group.nodes.new('ShaderNodeCombineXYZ')
        shape_uv.location = (0, -1100)

        shape_image_input = node_group.nodes.new('GeometryNodeInputImage')
        shape_image_input.image = img_shape
        shape_image_input.location = (-200, -900)

        shape_tex_node = node_group.nodes.new('GeometryNodeImageTexture')
        shape_tex_node.location = (200, -1000)
        # EXTEND (clamp, not repeat/wrap) avoids blending across the image
        # boundary at the poles, where U or V land exactly on 0 or 1.
        shape_tex_node.extension = 'EXTEND'
        shape_tex_node.interpolation = 'Linear'
        # Frame is a direct 0-based index into the baked sequence (verified
        # empirically against known per-frame values) - Blender's own
        # scene frame_current is 1-based, hence -1.
        if binary_scale_source_obj is not None:
            _add_time_index_driver(shape_tex_node.inputs['Frame'], "default_value", binary_scale_source_obj, expression='time_index')

        # IMPORTANT: connecting the Color output straight into a Float input
        # (as happens implicitly if you skip this) applies a Rec.709
        # luminance conversion (0.2126*R + 0.7152*G + 0.0722*B), not a plain
        # "take the R channel" - since this data lives only in R (G=B=0),
        # that would silently multiply every sampled value by 0.2126.
        # Confirmed by testing against known baked values before trusting
        # this in production - must explicitly separate the channel first.
        shape_sep_color = node_group.nodes.new('FunctionNodeSeparateColor')
        shape_sep_color.location = (400, -1000)

        shape_scale_math = node_group.nodes.new('ShaderNodeMath')
        shape_scale_math.operation = 'MULTIPLY'
        shape_scale_math.location = (600, -1000)
        # Set Position is an absolute operation (like Translation, unlike
        # Scale) - it doesn't get base_mesh_radius "for free", fold it in
        # explicitly (see docstring).
        shape_scale_math.inputs[1].default_value = shape_texture_max_value * scale_radius * base_mesh_radius

        if binary_scale_source_obj is not None:
            add_binary_scale_driver(shape_scale_math.inputs[1], shape_texture_max_value * base_mesh_radius, binary_scale_source_obj)

        shape_radial_scale = node_group.nodes.new('ShaderNodeVectorMath')
        shape_radial_scale.operation = 'SCALE'
        shape_radial_scale.location = (800, -1000)
        # This is the deformed CENTERLINE position for this vertex's own
        # ring (RochelobeRestDir * sampled_radius). It doubles as the field
        # sampled below (via GeometryNodeSampleIndex) to find where
        # NEIGHBOURING rings currently sit, since every vertex in a ring
        # computes the identical value from the same PathTheta/PathSide/
        # RochelobeRestDir - a plain per-point field, cheap to recompute
        # redundantly per vertex.

        # --- Live tangent frame, so the tube's circular cross-section stays
        # correctly oriented even as the lobe's shape deforms per frame (a
        # tangent computed once from the REST configuration would visibly
        # skew once animated - the whole reason this needs computing here,
        # not baked into the mesh at build time). The centerline always
        # lies in the Z=0 plane by construction (RochelobeRestDir has no Z
        # component and nothing ever adds one), so global Z is always a
        # valid second cross-section axis regardless of how the path
        # deforms - only the in-plane component needs live computation.
        n_path = 2 * shape_n_theta - 2

        # next_idx = (PathIndex + 1) mod n_path; prev_idx = (PathIndex - 1 +
        # n_path) mod n_path - then *n_tube_sides to get the actual mesh
        # point index of that ring's first vertex (every vertex in a ring
        # shares the same centerline value, so any one of them will do).
        shape_next_add = node_group.nodes.new('ShaderNodeMath')
        shape_next_add.operation = 'ADD'
        shape_next_add.inputs[1].default_value = 1.0
        shape_next_add.location = (-1000, -1350)

        shape_next_mod = node_group.nodes.new('ShaderNodeMath')
        shape_next_mod.operation = 'MODULO'
        shape_next_mod.inputs[1].default_value = float(n_path)
        shape_next_mod.location = (-900, -1350)

        shape_next_idx = node_group.nodes.new('ShaderNodeMath')
        shape_next_idx.operation = 'MULTIPLY'
        shape_next_idx.inputs[1].default_value = float(shape_n_tube_sides)
        shape_next_idx.location = (-800, -1350)

        shape_prev_sub = node_group.nodes.new('ShaderNodeMath')
        shape_prev_sub.operation = 'ADD'
        shape_prev_sub.inputs[1].default_value = float(n_path - 1)
        shape_prev_sub.location = (-1000, -1500)

        shape_prev_mod = node_group.nodes.new('ShaderNodeMath')
        shape_prev_mod.operation = 'MODULO'
        shape_prev_mod.inputs[1].default_value = float(n_path)
        shape_prev_mod.location = (-900, -1500)

        shape_prev_idx = node_group.nodes.new('ShaderNodeMath')
        shape_prev_idx.operation = 'MULTIPLY'
        shape_prev_idx.inputs[1].default_value = float(shape_n_tube_sides)
        shape_prev_idx.location = (-800, -1500)

        shape_sample_next = node_group.nodes.new('GeometryNodeSampleIndex')
        shape_sample_next.data_type = 'FLOAT_VECTOR'
        shape_sample_next.domain = 'POINT'
        shape_sample_next.location = (-600, -1350)

        shape_sample_prev = node_group.nodes.new('GeometryNodeSampleIndex')
        shape_sample_prev.data_type = 'FLOAT_VECTOR'
        shape_sample_prev.domain = 'POINT'
        shape_sample_prev.location = (-600, -1500)

        shape_tangent_raw = node_group.nodes.new('ShaderNodeVectorMath')
        shape_tangent_raw.operation = 'SUBTRACT'
        shape_tangent_raw.location = (-400, -1400)

        shape_tangent = node_group.nodes.new('ShaderNodeVectorMath')
        shape_tangent.operation = 'NORMALIZE'
        shape_tangent.location = (-250, -1400)

        shape_z_axis = node_group.nodes.new('ShaderNodeCombineXYZ')
        shape_z_axis.inputs[2].default_value = 1.0
        shape_z_axis.location = (-400, -1600)

        shape_cross = node_group.nodes.new('ShaderNodeVectorMath')
        shape_cross.operation = 'CROSS_PRODUCT'
        shape_cross.location = (-100, -1400)

        shape_in_plane_normal = node_group.nodes.new('ShaderNodeVectorMath')
        shape_in_plane_normal.operation = 'NORMALIZE'
        shape_in_plane_normal.location = (50, -1400)

        # --- Circular offset around the tube, using (in_plane_normal, Z) as
        # the two cross-section axes.
        shape_cos_angle = node_group.nodes.new('ShaderNodeMath')
        shape_cos_angle.operation = 'COSINE'
        shape_cos_angle.location = (-1000, -1650)

        shape_sin_angle = node_group.nodes.new('ShaderNodeMath')
        shape_sin_angle.operation = 'SINE'
        shape_sin_angle.location = (-1000, -1800)

        # Tube (circular cross-section) radius - a sidebar-adjustable
        # property (Object.rochelobeThickness, see __init__.py), shared on
        # the "Binary" empty like binaryScale/starEmissionStrength/
        # starLabelScale (one slider for both stars' tubes together, visible
        # regardless of which binary object is selected), combined with the
        # binaryScale driver everything else uses so it stays proportionally
        # sized as the whole system is rescaled. thickness_source_obj is the
        # empty when given (the normal binary case); falls back to obj itself
        # only if no shared source was passed in (kept for robustness, not
        # currently exercised - every caller passes binary_scale_source_obj).
        thickness_source_obj = binary_scale_source_obj if binary_scale_source_obj is not None else obj
        shape_tube_radius = node_group.nodes.new('ShaderNodeMath')
        shape_tube_radius.operation = 'MULTIPLY'
        shape_tube_radius.location = (-1200, -1750)
        shape_tube_radius.inputs[0].default_value = base_mesh_radius
        shape_tube_radius.inputs[1].default_value = getattr(thickness_source_obj, 'rochelobeThickness', 0.03)
        dr = shape_tube_radius.inputs[1].driver_add("default_value").driver
        var_thick = dr.variables.new()
        var_thick.name = "thickness"
        var_thick.targets[0].id_type = 'OBJECT'
        var_thick.targets[0].id = thickness_source_obj
        var_thick.targets[0].data_path = "rochelobeThickness"
        if binary_scale_source_obj is not None:
            var_scale = dr.variables.new()
            var_scale.name = "scale"
            var_scale.targets[0].id_type = 'OBJECT'
            var_scale.targets[0].id = binary_scale_source_obj
            var_scale.targets[0].data_path = "binaryScale"
            dr.expression = "thickness * scale"
        else:
            dr.expression = "thickness"

        shape_normal_amount = node_group.nodes.new('ShaderNodeMath')
        shape_normal_amount.operation = 'MULTIPLY'
        shape_normal_amount.location = (200, -1600)

        shape_z_amount = node_group.nodes.new('ShaderNodeMath')
        shape_z_amount.operation = 'MULTIPLY'
        shape_z_amount.location = (200, -1750)

        shape_normal_offset = node_group.nodes.new('ShaderNodeVectorMath')
        shape_normal_offset.operation = 'SCALE'
        shape_normal_offset.location = (400, -1500)

        shape_z_offset = node_group.nodes.new('ShaderNodeVectorMath')
        shape_z_offset.operation = 'SCALE'
        shape_z_offset.location = (400, -1650)

        shape_offset = node_group.nodes.new('ShaderNodeVectorMath')
        shape_offset.operation = 'ADD'
        shape_offset.location = (700, -1550)

        shape_final_pos = node_group.nodes.new('ShaderNodeVectorMath')
        shape_final_pos.operation = 'ADD'
        shape_final_pos.location = (1000, -1000)

        shape_set_position = node_group.nodes.new('GeometryNodeSetPosition')
        shape_set_position.location = (1200, -600)

    links = node_group.links
    link_frameVector_scale = links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])
    link_scale_TeffText = links.new(scale_frame_vector_node.outputs[0], Teff_texture_node.inputs[1])
    link_image_TeffText = links.new(image_node_Teff.outputs[0], Teff_texture_node.inputs[0])

    if not shape_texture_path:
        link_scale_RscaleText = links.new(scale_frame_vector_node.outputs[0], radius_texture_node.inputs[1])
        link_image_RscaleText = links.new(image_node.outputs[0], radius_texture_node.inputs[0])
        link_RscaleText_sepXYZ = links.new(radius_texture_node.outputs[0], sep_radius_text_node.inputs[0])
        link_sepXYZ_scaleR = links.new(sep_radius_text_node.outputs[0], scale_radius_math_node.inputs[0])

        if alt_radius_texture_path:
            links.new(scale_frame_vector_node.outputs[0], alt_radius_texture_node.inputs[1])
            links.new(alt_image_node.outputs[0], alt_radius_texture_node.inputs[0])
            links.new(alt_radius_texture_node.outputs[0], alt_sep_radius_text_node.inputs[0])
            links.new(alt_sep_radius_text_node.outputs[0], alt_scale_radius_math_node.inputs[0])
            links.new(scale_radius_math_node.outputs[0], radius_switch_node.inputs['True'])
            links.new(alt_scale_radius_math_node.outputs[0], radius_switch_node.inputs['False'])

        link_scaleR_combX = links.new(radius_scale_output.outputs[0], combine_radius_text_node.inputs[0])
        link_scaleR_combY = links.new(radius_scale_output.outputs[0], combine_radius_text_node.inputs[1])
        link_scaleR_combZ = links.new(radius_scale_output.outputs[0], combine_radius_text_node.inputs[2])
        # Name-based lookup (not a hardcoded index): Blender changed this node's socket
        # layout between versions (4.5 has no separate "Mode" socket, 5.2 does), which
        # shifts what a hardcoded index lands on. See tulips3d-geonodes-scale-socket memory.
        link_combXYZ_scaleTrans = links.new(combine_radius_text_node.outputs[0], scale_transform_node.inputs["Scale"])
    else:
        links.new(shape_theta_attr.outputs[0], shape_theta_frac.inputs[0])
        links.new(shape_theta_frac.outputs[0], shape_theta_flip.inputs[1])
        links.new(shape_theta_flip.outputs[0], shape_row.inputs[0])
        links.new(shape_row.outputs[0], shape_row_center.inputs[0])
        links.new(shape_row_center.outputs[0], shape_theta_v.inputs[0])

        links.new(shape_side_attr.outputs[0], shape_side_flip.inputs[1])
        links.new(shape_side_flip.outputs[0], shape_col.inputs[0])
        links.new(shape_col.outputs[0], shape_col_center.inputs[0])
        links.new(shape_col_center.outputs[0], shape_phi_u.inputs[0])

        links.new(shape_phi_u.outputs[0], shape_uv.inputs[0])       # U = column, pixel-centered
        links.new(shape_theta_v.outputs[0], shape_uv.inputs[1])     # V = flipped/rescaled row, pixel-centered
        links.new(shape_image_input.outputs[0], shape_tex_node.inputs['Image'])
        links.new(shape_uv.outputs[0], shape_tex_node.inputs['Vector'])
        links.new(shape_tex_node.outputs['Color'], shape_sep_color.inputs[0])
        links.new(shape_sep_color.outputs['Red'], shape_scale_math.inputs[0])
        links.new(shape_restdir_attr.outputs[0], shape_radial_scale.inputs[0])
        links.new(shape_scale_math.outputs[0], shape_radial_scale.inputs[3])

        # Next/prev ring vertex-index lookups (see node creation comments).
        links.new(shape_pathindex_attr.outputs[0], shape_next_add.inputs[0])
        links.new(shape_next_add.outputs[0], shape_next_mod.inputs[0])
        links.new(shape_next_mod.outputs[0], shape_next_idx.inputs[0])

        links.new(shape_pathindex_attr.outputs[0], shape_prev_sub.inputs[0])
        links.new(shape_prev_sub.outputs[0], shape_prev_mod.inputs[0])
        links.new(shape_prev_mod.outputs[0], shape_prev_idx.inputs[0])

        links.new(input_node.outputs[0], shape_sample_next.inputs['Geometry'])
        links.new(shape_radial_scale.outputs[0], shape_sample_next.inputs['Value'])
        links.new(shape_next_idx.outputs[0], shape_sample_next.inputs['Index'])

        links.new(input_node.outputs[0], shape_sample_prev.inputs['Geometry'])
        links.new(shape_radial_scale.outputs[0], shape_sample_prev.inputs['Value'])
        links.new(shape_prev_idx.outputs[0], shape_sample_prev.inputs['Index'])

        links.new(shape_sample_next.outputs[0], shape_tangent_raw.inputs[0])
        links.new(shape_sample_prev.outputs[0], shape_tangent_raw.inputs[1])
        links.new(shape_tangent_raw.outputs[0], shape_tangent.inputs[0])

        links.new(shape_tangent.outputs[0], shape_cross.inputs[0])
        links.new(shape_z_axis.outputs[0], shape_cross.inputs[1])
        links.new(shape_cross.outputs[0], shape_in_plane_normal.inputs[0])

        links.new(shape_tubeangle_attr.outputs[0], shape_cos_angle.inputs[0])
        links.new(shape_tubeangle_attr.outputs[0], shape_sin_angle.inputs[0])

        links.new(shape_cos_angle.outputs[0], shape_normal_amount.inputs[0])
        links.new(shape_tube_radius.outputs[0], shape_normal_amount.inputs[1])
        links.new(shape_sin_angle.outputs[0], shape_z_amount.inputs[0])
        links.new(shape_tube_radius.outputs[0], shape_z_amount.inputs[1])

        links.new(shape_in_plane_normal.outputs[0], shape_normal_offset.inputs[0])
        links.new(shape_normal_amount.outputs[0], shape_normal_offset.inputs[3])
        links.new(shape_z_axis.outputs[0], shape_z_offset.inputs[0])
        links.new(shape_z_amount.outputs[0], shape_z_offset.inputs[3])

        links.new(shape_normal_offset.outputs[0], shape_offset.inputs[0])
        links.new(shape_z_offset.outputs[0], shape_offset.inputs[1])

        links.new(shape_radial_scale.outputs[0], shape_final_pos.inputs[0])
        links.new(shape_offset.outputs[0], shape_final_pos.inputs[1])

        links.new(input_node.outputs[0], shape_set_position.inputs[0])
        links.new(shape_final_pos.outputs[0], shape_set_position.inputs['Position'])

    if img_dist is not None:
        link_scale_distText = links.new(scale_frame_vector_node.outputs[0], dist_texture_node.inputs[1])
        link_image_distText = links.new(image_node_dist.outputs[0], dist_texture_node.inputs[0])
        link_distText_sepXYZ = links.new(dist_texture_node.outputs[0], sep_dist_text_node.inputs[0])
        link_sepXYZ_scaleDist = links.new(sep_dist_text_node.outputs[0], scale_dist_math_node.inputs[0])
        link_scaleDist_combX = links.new(scale_dist_math_node.outputs[0], combine_dist_text_node.inputs[0])
        link_combDist_transTranslation = links.new(combine_dist_text_node.outputs[0], scale_transform_node.inputs["Translation"])


    # SAVING THE STAR RADIUS AS ATTRIBUTE
    pos_node = node_group.nodes.new('GeometryNodeInputPosition')
    pos_node.location = (0, -600)

    length_node = node_group.nodes.new('ShaderNodeVectorMath')
    length_node.operation = "LENGTH"
    length_node.location = (200, -600)

    # Better: Create Attribute Statistic to get max distance, then Mix with 1.0
    stat_node = node_group.nodes.new('GeometryNodeAttributeStatistic')
    stat_node.location = (400, -300)
    stat_node.data_type = 'FLOAT'
    stat_node.domain = 'POINT'
    print("✓ Created Attribute Statistic node")

    store_node = node_group.nodes.new('GeometryNodeStoreNamedAttribute')
    store_node.location = (600, 0)
    store_node.data_type = 'FLOAT'
    store_node.domain = 'POINT'
    store_node.inputs[2].default_value = star_radius_attr_name
    # name_sock = find_socket(store_node.inputs, name='Name')
    
    store_Teff_node = node_group.nodes.new('GeometryNodeStoreNamedAttribute')
    store_Teff_node.location = (900, 0)
    store_Teff_node.data_type = 'FLOAT_COLOR'
    store_Teff_node.domain = 'POINT'
    store_Teff_node.inputs[2].default_value = Teff_attr_name

    # Profile-color baking (see docstring) - only built when
    # profile_color_texture_path is given (single-star "pie" objects, from
    # create_material_profile's replacement).
    if img_profile_color is not None:
        profile_sep_pos = node_group.nodes.new('ShaderNodeSeparateXYZ')
        profile_sep_pos.location = (0, -900)

        profile_z_div_r = node_group.nodes.new('ShaderNodeMath')
        profile_z_div_r.operation = 'DIVIDE'
        profile_z_div_r.location = (200, -900)

        profile_acos = node_group.nodes.new('ShaderNodeMath')
        profile_acos.operation = 'ARCCOSINE'
        profile_acos.location = (400, -900)

        profile_theta_frac = node_group.nodes.new('ShaderNodeMath')
        profile_theta_frac.operation = 'DIVIDE'
        profile_theta_frac.inputs[1].default_value = math.pi
        profile_theta_frac.location = (600, -900)

        # radius fraction: this vertex's current (post-Transform) distance
        # from center, divided by the star's current (post-Transform) outer
        # radius (stat_node's own Max output, already computed above for
        # StarRadiusAttribute) - see docstring for why this is scale-invariant.
        profile_radius_frac = node_group.nodes.new('ShaderNodeMath')
        profile_radius_frac.operation = 'DIVIDE'
        profile_radius_frac.location = (200, -750)

        profile_uv = node_group.nodes.new('ShaderNodeCombineXYZ')
        profile_uv.location = (800, -800)

        profile_image_input = node_group.nodes.new('GeometryNodeInputImage')
        profile_image_input.name = "Profile Color Image"
        profile_image_input.image = img_profile_color
        profile_image_input.location = (800, -1000)

        profile_tex_node = node_group.nodes.new('GeometryNodeImageTexture')
        profile_tex_node.location = (1000, -900)
        # CLIP (not the default REPEAT) matches the old shader network's own
        # ShaderNodeTexImage.extension='CLIP' setting exactly.
        profile_tex_node.extension = 'CLIP'
        profile_tex_node.interpolation = 'Linear'
        if binary_scale_source_obj is not None:
            _add_time_index_driver(profile_tex_node.inputs['Frame'], "default_value", binary_scale_source_obj, expression='time_index')

        store_profile_color_node = node_group.nodes.new('GeometryNodeStoreNamedAttribute')
        store_profile_color_node.location = (1200, -900)
        store_profile_color_node.data_type = 'FLOAT_COLOR'
        store_profile_color_node.domain = 'POINT'
        store_profile_color_node.inputs[2].default_value = profile_color_attr_name

    # LINK THE NODES
    if shape_texture_path:
        link_in_transform = links.new(shape_set_position.outputs[0], scale_transform_node.inputs[0])
    else:
        link_in_transform = links.new(input_node.outputs[0], scale_transform_node.inputs[0])
    
    link_in_store = links.new(scale_transform_node.outputs[0], store_node.inputs[0])

    link_storeR_storeTeff = links.new(store_node.outputs[0], store_Teff_node.inputs[0])

    # The math node is a bit tricky in its output sockets
    if length_node.outputs[0].type == "VALUE": i = 0
    else: i = 1
    link_pos_length = links.new(pos_node.outputs[0], length_node.inputs[0])
    link_length_stat = links.new(length_node.outputs[i], stat_node.inputs[2])

    if img_profile_color is not None:
        links.new(pos_node.outputs[0], profile_sep_pos.inputs[0])
        links.new(profile_sep_pos.outputs[2], profile_z_div_r.inputs[0])
        links.new(length_node.outputs[i], profile_z_div_r.inputs[1])
        links.new(profile_z_div_r.outputs[0], profile_acos.inputs[0])
        links.new(profile_acos.outputs[0], profile_theta_frac.inputs[0])

        links.new(length_node.outputs[i], profile_radius_frac.inputs[0])
        links.new(stat_node.outputs[4], profile_radius_frac.inputs[1])

        links.new(profile_radius_frac.outputs[0], profile_uv.inputs[0])
        links.new(profile_theta_frac.outputs[0], profile_uv.inputs[1])

        links.new(profile_image_input.outputs[0], profile_tex_node.inputs['Image'])
        links.new(profile_uv.outputs[0], profile_tex_node.inputs['Vector'])

        links.new(store_Teff_node.outputs[0], store_profile_color_node.inputs[0])
        links.new(profile_tex_node.outputs['Color'], store_profile_color_node.inputs[3])

        link_store_out = links.new(store_profile_color_node.outputs[0], output_node.inputs[0])
    else:
        link_store_out = links.new(store_Teff_node.outputs[0], output_node.inputs[0])

    link_input_stat = links.new(scale_transform_node.outputs[0], stat_node.inputs[0])

    link_stat_store = links.new(stat_node.outputs[4], store_node.inputs[3])
    link_Teff_storeTeff = links.new(Teff_texture_node.outputs[0], store_Teff_node.inputs[3])

# ######################################################
# Full 3D Roche-lobe "droplet" surface (transparent), positioned AT the
# star itself - not a curve/ribbon, so you can see the actual star surface
# poking through it once it grows past the Roche lobe.
# ######################################################
def add_geo_nodes_rochelobe_droplet(obj, shape_texture_path, shape_texture_max_value, \
                    shape_n_theta, shape_n_phi, \
                    distance_texture_path=None, distance_texture_max_value=None, distance_sign=1.0, \
                    nr_of_files=498, scale_radius=1, x_sign=1.0, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0):
    '''Deforms tulips3dGeometrySimple.make_roche_lobe_mesh's full (theta x phi)
    droplet grid using the same baked rochelobe_1/rochelobe_2 shape texture
    sequence add_geo_nodes_profile's shape mode uses for the flat curve/tube
    (DataPrepTulips3D.roche_lobe.roche_lobe_radius_grid via save_to_texture),
    but samples it differently: that flat mesh stores (PathTheta/PathSide)
    as named attributes per vertex (only ever 2 discrete phi slots, phi=0 or
    phi=pi - it's a ribbon tracing one cross-section, not a full surface).
    This mesh instead has NO stored attributes at all - each vertex's own
    REST POSITION already *is* its own unit direction vector (see
    make_roche_lobe_mesh's docstring: x=cos(theta), y=sin(theta)*cos(phi),
    z=sin(theta)*sin(phi)), so theta/phi are re-derived from it directly via
    ArcCosine(x)=theta and a wrapped ArcTan2(z,y)=phi (Blender's ArcTan2
    output naturally ranges (-pi,pi], WRAPped into [0,2pi) to match the
    baked grid's own linspace(0, 2pi, n_phi, endpoint=False) convention).

    The theta->row mapping (fraction, flip, pixel-center) is identical to
    add_geo_nodes_profile's shape_theta_v chain - same underlying baked
    file, same row-storage orientation, verified there against known pickle
    values. The phi->column mapping needs its own formula though (continuous
    over the full [0, n_phi) range, not just 2 discrete slots): since the
    baked file's column axis is a straight, unreversed copy of the phi index
    (mesa_data_interp.save_to_texture writes d_2d[:, :, 0] = rl_array[t]
    directly, no column flip - only the row axis get reversed, a property of
    the image library's top-down row convention, not something that would
    touch columns), no column flip is applied here either - only a fresh
    "column flip" appearing later, if a render-based check ever contradicts
    this, would justify revisiting it.

    Because each vertex's rest position is already a unit vector, displacing
    it to the sampled physical radius is one Vector Math SCALE (rest
    position * radius) via GeometryNodeSetPosition - no separate normalize
    or centerline-direction attribute needed (unlike the ribbon case, which
    carries a RochelobeRestDir attribute distinct from its literal rest
    position because that mesh's rest position includes a small ribbon-width
    Z offset the direction shouldn't include).

    distance_texture_path/distance_texture_max_value/distance_sign are the
    same r1/r2-from-CM handling as add_geo_nodes_profile's Translation path -
    this object is meant to sit exactly where the star itself sits (not
    lifted onto the potential-surface landscape), so the star and its Roche
    lobe droplet can be visually compared directly.

    x_sign must match the make_star_and_rochelobe/make_roche_lobe_curve call's
    own rochelobe_x_sign for this same star (1.0 for star 1, -1.0 for star 2,
    see __init__.py) - make_roche_lobe_mesh's rest grid always puts theta=0 at
    local +X with no flip option of its own (unlike make_roche_lobe_curve,
    which takes x_sign directly), so without correcting for it here, star 2's
    droplet would pinch toward +X (away from star 1/L1) instead of toward it.

    IMPORTANT, two things that both had to be got right (each wrong once
    before landing on this, per Ben's own testing/feedback):

    1. This must be a *rigid rotation* of the finished shape, not a
    re-lookup. theta/phi are always derived from the RAW, unrotated rest
    position - Grid already has its own "local +X = toward companion"
    convention baked in for whichever star this is (via q'=1/q for star 2,
    same reasoning make_roche_lobe_curve's PathTheta/PathSide use the raw,
    unflipped build-time values regardless of its own x_sign) - so this is
    already the physically correct angle to sample, independent of how the
    mesh ends up placed in world space. An earlier version of this function
    fed the rotated position into the theta/phi lookup too, which samples
    the WRONG grid cell entirely (e.g. the far side/anti-companion radius
    for a vertex that should read the near side/L1-ward one) - a real
    shape-distortion bug, not just a placement one. Only the *displacement
    direction* (radial_scale_vec's Vector input, below) uses the rotated
    position - lookup and placement are deliberately fed from two different
    (pos_node vs pos_flipped) sources.

    2. The rotation itself must be a proper 180-degree rotation about Z
    (negating BOTH X and Y - determinant +1), not a plain mirror of X alone
    (determinant -1 - Ben: "the rochelobe of star 2 is wrongly orientated,
    it should be rotated around z by 180 degrees"). A pure X-mirror still
    samples a self-consistent, real Roche-lobe radius at every point (the
    potential is even in y and z separately, so nothing about it looks
    numerically "broken" on its own) but flips the mesh's *chirality* -
    relabels the physical +Y direction's data as -Y's, a real (if visually
    subtle) left/right mirror-image error, not just a reorientation.
    Applied as one Vector Math MULTIPLY on the raw rest position by
    (x_sign, x_sign, 1), feeding only radial_scale_vec.'''
    img_shape = load_texture(shape_texture_path)
    img_shape.source = 'SEQUENCE'
    img_shape.colorspace_settings.name = 'Non-Color'

    img_dist = load_texture(distance_texture_path) if distance_texture_path else None

    node_group_name = "NodeGroup"
    node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')

    mod_name = "mod_RochelobeDroplet"
    geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    geom_mod.node_group = node_group

    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-200, 0)
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (1400, 0)

    # Pixel-centered frame->U mapping - same convention as everywhere else
    # in this file (see add_geo_nodes_profile's own comment for the full
    # history of why this precise form matters).
    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1200, 400)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1000, 400)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files

    # --- theta/phi from rest position ---
    pos_node = node_group.nodes.new('GeometryNodeInputPosition')
    pos_node.location = (-1200, 0)

    # x_sign flip (see docstring) - a proper 180-degree rotation about Z
    # (negate X *and* Y, not X alone), applied once here, upstream of both
    # the theta/phi lookup and the final radial displacement, so both stay
    # consistent with each other.
    x_sign_vec = node_group.nodes.new('ShaderNodeCombineXYZ')
    x_sign_vec.inputs[0].default_value = x_sign
    x_sign_vec.inputs[1].default_value = x_sign
    x_sign_vec.inputs[2].default_value = 1.0
    x_sign_vec.location = (-1200, -200)

    pos_flipped = node_group.nodes.new('ShaderNodeVectorMath')
    pos_flipped.operation = 'MULTIPLY'
    pos_flipped.location = (-1050, 0)

    sep_pos = node_group.nodes.new('ShaderNodeSeparateXYZ')
    sep_pos.location = (-1000, 0)

    theta_node = node_group.nodes.new('ShaderNodeMath')
    theta_node.operation = 'ARCCOSINE'
    theta_node.location = (-800, 100)

    theta_frac = node_group.nodes.new('ShaderNodeMath')
    theta_frac.operation = 'DIVIDE'
    theta_frac.inputs[1].default_value = math.pi
    theta_frac.location = (-600, 100)

    # Row flip - see docstring, same empirically-verified reasoning as
    # add_geo_nodes_profile's shape_theta_flip (same baked file).
    theta_flip = node_group.nodes.new('ShaderNodeMath')
    theta_flip.operation = 'SUBTRACT'
    theta_flip.inputs[0].default_value = 1.0
    theta_flip.location = (-450, 100)

    row_node = node_group.nodes.new('ShaderNodeMath')
    row_node.operation = 'MULTIPLY'
    row_node.inputs[1].default_value = float(shape_n_theta - 1)
    row_node.location = (-300, 100)

    row_center = node_group.nodes.new('ShaderNodeMath')
    row_center.operation = 'ADD'
    row_center.inputs[1].default_value = 0.5
    row_center.location = (-150, 100)

    v_coord = node_group.nodes.new('ShaderNodeMath')
    v_coord.operation = 'DIVIDE'
    v_coord.inputs[1].default_value = float(shape_n_theta)
    v_coord.location = (0, 100)

    phi_raw = node_group.nodes.new('ShaderNodeMath')
    phi_raw.operation = 'ARCTAN2'
    phi_raw.location = (-800, -150)

    phi_wrapped = node_group.nodes.new('ShaderNodeMath')
    phi_wrapped.operation = 'WRAP'
    phi_wrapped.inputs[1].default_value = 0.0
    phi_wrapped.inputs[2].default_value = 2. * math.pi
    phi_wrapped.location = (-600, -150)

    phi_frac = node_group.nodes.new('ShaderNodeMath')
    phi_frac.operation = 'DIVIDE'
    phi_frac.inputs[1].default_value = 2. * math.pi
    phi_frac.location = (-450, -150)

    col_node = node_group.nodes.new('ShaderNodeMath')
    col_node.operation = 'MULTIPLY'
    col_node.inputs[1].default_value = float(shape_n_phi)
    col_node.location = (-300, -150)

    col_center = node_group.nodes.new('ShaderNodeMath')
    col_center.operation = 'ADD'
    col_center.inputs[1].default_value = 0.5
    col_center.location = (-150, -150)

    u_coord = node_group.nodes.new('ShaderNodeMath')
    u_coord.operation = 'DIVIDE'
    u_coord.inputs[1].default_value = float(shape_n_phi)
    u_coord.location = (0, -150)

    uv_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    uv_combine.location = (200, -50)

    shape_image_input = node_group.nodes.new('GeometryNodeInputImage')
    shape_image_input.image = img_shape
    shape_image_input.location = (200, -300)

    shape_tex_node = node_group.nodes.new('GeometryNodeImageTexture')
    shape_tex_node.location = (500, -100)
    # EXTEND (clamp, not repeat/wrap) avoids blending across the image
    # boundary where U or V land exactly on 0 or 1 (the poles, and the
    # phi=0/2pi seam).
    shape_tex_node.extension = 'EXTEND'
    shape_tex_node.interpolation = 'Linear'
    if binary_scale_source_obj is not None:
        _add_time_index_driver(shape_tex_node.inputs['Frame'], "default_value", binary_scale_source_obj, expression='time_index')

    # Same luminance-conversion gotcha as add_geo_nodes_profile - must
    # explicitly separate the channel, not link Color straight into a Float.
    sep_color = node_group.nodes.new('FunctionNodeSeparateColor')
    sep_color.location = (700, -100)

    radius_scale_math = node_group.nodes.new('ShaderNodeMath')
    radius_scale_math.operation = 'MULTIPLY'
    radius_scale_math.location = (900, -100)
    radius_scale_math.inputs[1].default_value = shape_texture_max_value * scale_radius * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(radius_scale_math.inputs[1], shape_texture_max_value * base_mesh_radius, \
                                 binary_scale_source_obj)

    radial_scale_vec = node_group.nodes.new('ShaderNodeVectorMath')
    radial_scale_vec.operation = 'SCALE'
    radial_scale_vec.location = (1100, 0)

    set_position = node_group.nodes.new('GeometryNodeSetPosition')
    set_position.location = (1300, 200)

    transform_node = node_group.nodes.new('GeometryNodeTransform')
    transform_node.location = (1600, 0)

    links = node_group.links
    links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])

    links.new(pos_node.outputs[0], pos_flipped.inputs[0])
    links.new(x_sign_vec.outputs[0], pos_flipped.inputs[1])
    # theta/phi lookup uses the RAW, unrotated rest position (see docstring) -
    # Grid already has its own "local +X = toward companion" convention
    # baked in for whichever star this is (via q'=1/q for star 2), so this
    # is already the physically correct angle regardless of how the mesh
    # ends up placed in world space. Only the final displacement direction
    # (radial_scale_vec, below) gets rotated.
    links.new(pos_node.outputs[0], sep_pos.inputs[0])
    links.new(sep_pos.outputs['X'], theta_node.inputs[0])
    links.new(theta_node.outputs[0], theta_frac.inputs[0])
    links.new(theta_frac.outputs[0], theta_flip.inputs[1])
    links.new(theta_flip.outputs[0], row_node.inputs[0])
    links.new(row_node.outputs[0], row_center.inputs[0])
    links.new(row_center.outputs[0], v_coord.inputs[0])

    links.new(sep_pos.outputs['Z'], phi_raw.inputs[0])
    links.new(sep_pos.outputs['Y'], phi_raw.inputs[1])
    links.new(phi_raw.outputs[0], phi_wrapped.inputs[0])
    links.new(phi_wrapped.outputs[0], phi_frac.inputs[0])
    links.new(phi_frac.outputs[0], col_node.inputs[0])
    links.new(col_node.outputs[0], col_center.inputs[0])
    links.new(col_center.outputs[0], u_coord.inputs[0])

    links.new(u_coord.outputs[0], uv_combine.inputs[0])   # U = column, pixel-centered
    links.new(v_coord.outputs[0], uv_combine.inputs[1])   # V = flipped/rescaled row, pixel-centered
    links.new(shape_image_input.outputs[0], shape_tex_node.inputs['Image'])
    links.new(uv_combine.outputs[0], shape_tex_node.inputs['Vector'])
    links.new(shape_tex_node.outputs['Color'], sep_color.inputs[0])
    links.new(sep_color.outputs['Red'], radius_scale_math.inputs[0])

    links.new(pos_flipped.outputs[0], radial_scale_vec.inputs[0])
    links.new(radius_scale_math.outputs[0], radial_scale_vec.inputs[3])

    links.new(input_node.outputs[0], set_position.inputs[0])
    links.new(radial_scale_vec.outputs[0], set_position.inputs['Position'])

    links.new(set_position.outputs[0], transform_node.inputs[0])

    if img_dist is not None:
        dist_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
        dist_texture_node.location = (-700, -500)
        image_node_dist = node_group.nodes.new("GeometryNodeInputImage")
        image_node_dist.location = (-1000, -500)
        image_node_dist.image = img_dist

        sep_dist_text_node = node_group.nodes.new("ShaderNodeSeparateXYZ")
        sep_dist_text_node.location = (-400, -500)

        scale_dist_math_node = node_group.nodes.new("ShaderNodeMath")
        scale_dist_math_node.location = (-200, -500)
        scale_dist_math_node.operation = "MULTIPLY"
        scale_dist_math_node.inputs[1].default_value = \
            distance_texture_max_value * scale_radius * distance_sign * base_mesh_radius

        if binary_scale_source_obj is not None:
            add_binary_scale_driver(scale_dist_math_node.inputs[1], distance_texture_max_value * base_mesh_radius, \
                                     binary_scale_source_obj, sign=distance_sign)

        combine_dist_text_node = node_group.nodes.new("ShaderNodeCombineXYZ")
        combine_dist_text_node.location = (0, -500)

        links.new(scale_frame_vector_node.outputs[0], dist_texture_node.inputs[1])
        links.new(image_node_dist.outputs[0], dist_texture_node.inputs[0])
        links.new(dist_texture_node.outputs[0], sep_dist_text_node.inputs[0])
        links.new(sep_dist_text_node.outputs[0], scale_dist_math_node.inputs[0])
        links.new(scale_dist_math_node.outputs[0], combine_dist_text_node.inputs[0])
        links.new(combine_dist_text_node.outputs[0], transform_node.inputs["Translation"])

    links.new(transform_node.outputs[0], output_node.inputs[0])

# ######################################################
# Simple fixed-color translucent shell material for the full 3D Roche-lobe
# droplet surface.
# ######################################################
def create_material_rochelobe_droplet(name, color=(0.55, 0.85, 1.0, 1.0), transparency=0.85, strength=1.2):
    '''Unlike create_material_pie_shell, tulips3dGeometrySimple.make_roche_lobe_mesh
    carries no per-vertex color attribute (no Mdot/Teff data baked onto it) - a
    Vertex Color-driven network would just read a missing attribute. This is a
    flat Emission+Transparent Mix Shader at a fixed pale color instead, distinct
    from every other colored element already in the scene (star surfaces:
    Teff-colored; Roche-lobe tubes: Mdot-colored; L1/L2/L3 equipotential rings on
    the potential-surface landscape: bright yellow wireframe) - a soft, ghostly
    shell so the actual star surface is clearly visible poking through it once
    the star grows past its Roche lobe. transparency is the Mix Shader Fac
    (0=fully opaque emission, 1=fully transparent) - same convention/default
    magnitude as Object.rochelobeTransparency.'''
    mat = bpy.data.materials.new(name)
    mat.blend_method = 'BLEND'
    mat.use_nodes = True
    mat.show_transparent_back = False
    nodes = mat.node_tree.nodes
    nodes.clear()
    links = mat.node_tree.links

    node_emission = nodes.new(type='ShaderNodeEmission')
    node_emission.inputs[0].default_value = color
    node_emission.inputs[1].default_value = strength
    node_emission.location = -100, 150

    node_trans = nodes.new(type='ShaderNodeBsdfTransparent')
    node_trans.location = -100, -50

    node_mix = nodes.new(type='ShaderNodeMixShader')
    node_mix.inputs[0].default_value = transparency
    node_mix.location = 200, 150

    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    node_output.location = 400, 150

    links.new(node_emission.outputs[0], node_mix.inputs[1])
    links.new(node_trans.outputs[0], node_mix.inputs[2])
    links.new(node_mix.outputs[0], node_output.inputs[0])
    return mat

# ######################################################
# Position the L1 (inner Lagrangian) point marker
# ######################################################
def add_geo_nodes_l1_marker(obj, distance_texture_path, distance_texture_max_value, \
                    nr_of_files=498, marker_scale=0.15, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0, \
                    marker_scale_source_obj=None):
    '''Positions a small marker object at the Lagrangian L1 point (between
    the two stars, where the two Roche lobes physically meet), using the
    same frame-driven single-scalar-texture pattern as add_geo_nodes_profile's
    distance/Translation handling (the "L1_dist_from_CM" texture from
    DataPrepTulips3D) - but simpler, since there's no radius/Teff to sample
    and no separate distance_sign: L1_dist_from_CM is already signed
    correctly (positive toward star 2, negative toward star 1), unlike
    r1/r2 which are unsigned distances combined with a per-star
    distance_sign. Like the distance/Translation case in
    add_geo_nodes_profile, this is an absolute-position operation, so
    base_mesh_radius must be folded in explicitly (no "for free" factor from
    an existing base mesh size). marker_scale sets a small, fixed visual
    size for the marker mesh (obj should be a small unit sphere, e.g.
    tulips3dGeometrySimple.make_sphere(name, 1.0)) - also tied to
    binaryScale via binary_scale_source_obj if given, so it stays
    proportionally sized as the whole system is scaled.

    marker_scale_source_obj (the shared "Binary" empty, like
    binary_scale_source_obj): if given, adds a second driver variable
    reading marker_scale_source_obj.lPointMarkerScale, multiplying on top of
    binaryScale (same combined-driver shape as add_geo_nodes_profile's
    shape_tube_radius) - lets one sidebar slider resize the L1/L2/L3 markers
    together, independent of the rest of the system (Ben: "sometimes you
    cannot see them all too well").'''
    img_dist = load_texture(distance_texture_path)

    node_group_name = "NodeGroup"
    node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')

    mod_name = "mod_L1Marker"
    geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    geom_mod.node_group = node_group

    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-200, 0)
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (800, 0)

    # Pixel-centered frame->U mapping (index = frame_current - 1, U =
    # (index+0.5)/nr_of_files) - a small, usually-unnoticeable blur for
    # smoothly-varying data, but very visible for anything that can swing
    # sharply in a single frame step (verified empirically here, back when
    # this function was first built: the un-centered convention was
    # blending ~44% of frame 2's very different L1_dist_from_CM value into
    # frame 1's position). add_geo_nodes_profile originally used a less
    # precise 'frame'/(nr_of_files+1) convention and eventually hit this
    # same class of bug on fast-changing r1/r2 during active mass transfer
    # (see [[tulips3d-binary-bugs]]/testing/NOTES.md) - it was later fixed
    # to use this identical convention, so both functions now agree.
    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1200, 0)
    # FunctionNodeInputVector stores its value in "vector", not
    # "default_value" - _add_time_index_driver takes the data_path
    # explicitly so it covers both cases.
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1000, 0)
    scale_frame_vector_node.inputs[3].default_value = 1./nr_of_files

    dist_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
    dist_texture_node.location = (-700, -300)
    # EXTEND (clamp), not the default REPEAT: L1_dist_from_CM can jump
    # dramatically between the first couple of frames (e.g. the binary
    # separation itself changing fast early in a run) - under REPEAT, frame 1
    # (near the texture's left edge) blends with the wrapped-around last
    # frame under Linear interpolation, causing a wildly wrong position right
    # at the start of the animation.
    dist_texture_node.extension = 'EXTEND'
    image_node_dist = node_group.nodes.new("GeometryNodeInputImage")
    image_node_dist.location = (-1000, -300)
    image_node_dist.image = img_dist

    sep_dist_text_node = node_group.nodes.new("ShaderNodeSeparateXYZ")
    sep_dist_text_node.location = (-400, -300)

    scale_dist_math_node = node_group.nodes.new("ShaderNodeMath")
    scale_dist_math_node.location = (-200, -300)
    scale_dist_math_node.operation = "MULTIPLY"
    scale_dist_math_node.inputs[1].default_value = distance_texture_max_value * base_mesh_radius

    if binary_scale_source_obj is not None:
        add_binary_scale_driver(scale_dist_math_node.inputs[1], distance_texture_max_value * base_mesh_radius, \
                                 binary_scale_source_obj)

    combine_dist_text_node = node_group.nodes.new("ShaderNodeCombineXYZ")
    combine_dist_text_node.location = (0, -300)

    # Marker size - binaryScale-driven so it stays proportionally visible as
    # the system is scaled, matching everything else in the scene, AND
    # (if marker_scale_source_obj is given) an additional lPointMarkerScale
    # driver on top so the marker can be resized independently via its own
    # sidebar slider (see docstring).
    marker_scale_node = node_group.nodes.new("ShaderNodeCombineXYZ")
    marker_scale_node.location = (0, -100)
    marker_scale_node.inputs[0].default_value = base_mesh_radius * marker_scale
    marker_scale_node.inputs[1].default_value = base_mesh_radius * marker_scale
    marker_scale_node.inputs[2].default_value = base_mesh_radius * marker_scale
    for i in range(3):
        if marker_scale_source_obj is not None and binary_scale_source_obj is not None:
            dr = marker_scale_node.inputs[i].driver_add("default_value").driver
            var_marker = dr.variables.new()
            var_marker.name = "marker"
            var_marker.targets[0].id = marker_scale_source_obj
            var_marker.targets[0].data_path = "lPointMarkerScale"
            var_scale = dr.variables.new()
            var_scale.name = "scale"
            var_scale.targets[0].id = binary_scale_source_obj
            var_scale.targets[0].data_path = "binaryScale"
            dr.expression = f"{base_mesh_radius} * marker * scale"
        elif binary_scale_source_obj is not None:
            add_binary_scale_driver(marker_scale_node.inputs[i], base_mesh_radius * marker_scale, binary_scale_source_obj)

    transform_node = node_group.nodes.new("GeometryNodeTransform")
    transform_node.location = (400, 0)

    links = node_group.links
    links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])
    links.new(scale_frame_vector_node.outputs[0], dist_texture_node.inputs[1])
    links.new(image_node_dist.outputs[0], dist_texture_node.inputs[0])
    links.new(dist_texture_node.outputs[0], sep_dist_text_node.inputs[0])
    links.new(sep_dist_text_node.outputs[0], scale_dist_math_node.inputs[0])
    links.new(scale_dist_math_node.outputs[0], combine_dist_text_node.inputs[0])
    links.new(combine_dist_text_node.outputs[0], transform_node.inputs["Translation"])
    links.new(marker_scale_node.outputs[0], transform_node.inputs["Scale"])
    links.new(input_node.outputs[0], transform_node.inputs[0])
    links.new(transform_node.outputs[0], output_node.inputs[0])

def _sample_scalar_texture(node_group, frame_vec_socket, image_path, x, y):
    '''Shared helper: samples one "data_t"-style scalar-per-frame texture
    (a single WIDE image, width=n_frames height=1, frame encoded as a
    pixel-centered horizontal position - NOT an image SEQUENCE, unlike the
    Roche-lobe shape/potential-surface textures elsewhere in this file) and
    returns the Math node output socket holding its raw normalized [0,1]
    R-channel value. frame_vec_socket is the shared pixel-centered
    frame->Vector.X socket (one frame_input_vector_node/scale_frame_vector_
    node pair reused for every scalar sample in the calling function, same
    reasoning as add_geo_nodes_profile reusing one for radius/Teff/distance).
    Caller is responsible for multiplying the returned value by that
    texture's own max_value to reconstruct the physical quantity.'''
    img = load_texture(image_path)
    image_node = node_group.nodes.new('GeometryNodeInputImage')
    image_node.image = img
    image_node.location = (x - 300, y)
    tex_node = node_group.nodes.new('GeometryNodeImageTexture')
    tex_node.location = (x - 100, y)
    sep_node = node_group.nodes.new('ShaderNodeSeparateXYZ')
    sep_node.location = (x + 100, y)
    node_group.links.new(image_node.outputs[0], tex_node.inputs[0])
    node_group.links.new(frame_vec_socket, tex_node.inputs[1])
    node_group.links.new(tex_node.outputs[0], sep_node.inputs[0])
    return sep_node.outputs['X']

# ######################################################
# Mass-transfer stream connecting the two stars
# ######################################################
def add_geo_nodes_mass_transfer_stream(obj, \
                    r1_texture_path, r1_texture_max_value, \
                    r2_texture_path, r2_texture_max_value, \
                    radius1_texture_path, radius1_texture_max_value, \
                    radius2_texture_path, radius2_texture_max_value, \
                    mdot_texture_path, mdot_texture_max_value, \
                    mdot_data_min, mdot_data_max, \
                    nr_of_files=498, \
                    thickness_source_obj=None, thickness=0.3, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0):
    '''Positions/sizes tulips3dGeometrySimple.make_mass_transfer_stream_mesh's
    rest tube (spanning local x=-1 to +1) so it stretches, per frame, from
    star 1's own surface to star 2's own surface - sampling each star's
    distance-from-CM (r1/r2) AND its own radius (radius1/radius2, the
    "Rmax_Rsun" texture already used elsewhere), so the endpoints land
    exactly on each star's photosphere on the side facing the companion,
    not at its center. Star 1 sits at negative X, star 2 at positive X (the
    project-wide convention - see add_geo_nodes_profile's distance_sign),
    so endpoint1 = -r1_phys + radius1_phys (moving INWARD/toward +X from
    star 1's center by its own radius) and endpoint2 = +r2_phys -
    radius2_phys (inward/toward -X from star 2's center). This is an
    absolute-position calculation (Translation/vertex displacement, not
    Scale), so base_mesh_radius must be folded in explicitly for every one
    of these four sampled quantities - same reasoning as
    add_geo_nodes_profile's distance/Translation handling.

    Opacity is driven by mdot (the same "log_abs_mdot" texture already used
    to color the Roche-lobe tubes' Mdot_attr) - Ben: "make it more opaque
    when the mdot is higher and more transparent and invisible when mdot is
    low." log_abs_mdot is baked as abs(value)/max(abs(value)) with the
    ORIGINAL (negative) max stored separately (see
    DataPrepTulips3D.mesa_data_interp.save_to_texture's log_abs_mdot
    special case) - reconstructed here via sampled*mdot_texture_max_value,
    exactly like every other texture's max_value convention. mdot_data_min/
    mdot_data_max (the actual min/max of this specific run's raw
    log_abs_mdot array, computed once in Python at build time - see
    __init__.py) calibrate the opacity ramp to this dataset's own dynamic
    range: opacity_signal = (log_mdot - mdot_data_min) / (mdot_data_max -
    mdot_data_min), so 0 at the quietest frame in the whole run and 1 at
    the most active one. Mix Shader Fac (the actual transparency value,
    0=opaque/1=transparent - see create_material_mass_transfer_stream) is
    1-opacity_signal, so peak transfer -> fully opaque, quiescent ->
    fully transparent/invisible. Stored as a per-vertex "StreamOpacity"
    named attribute (not a driver - drivers cannot sample an animated image
    texture) that the material reads via a plain Attribute node, same
    established pattern as TeffAttribute/Mdot_attr elsewhere in this file.

    thickness_source_obj (the shared "Binary" empty): if given, the tube's
    uniform Y/Z Scale is driven by thickness_source_obj.massTransferThickness
    combined with binaryScale (same two-variable driver shape as
    add_geo_nodes_profile's shape_tube_radius) - lets one sidebar slider
    resize the whole stream. thickness is the static fallback/initial value
    when no shared source is given.'''
    node_group_name = "NodeGroup"
    node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')

    mod_name = "mod_MassTransferStream"
    geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    geom_mod.node_group = node_group

    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-1400, 0)
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (1600, 0)

    # Shared pixel-centered frame->Vector.X, reused for every scalar sample
    # below (same convention as add_geo_nodes_profile/add_geo_nodes_l1_marker).
    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1400, -200)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1200, -200)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files
    node_group.links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])
    frame_vec = scale_frame_vector_node.outputs[0]

    # --- Distance-from-CM + own-radius sampling for both stars ---
    r1_raw = _sample_scalar_texture(node_group, frame_vec, r1_texture_path, -900, 300)
    r2_raw = _sample_scalar_texture(node_group, frame_vec, r2_texture_path, -900, 100)
    radius1_raw = _sample_scalar_texture(node_group, frame_vec, radius1_texture_path, -900, -100)
    radius2_raw = _sample_scalar_texture(node_group, frame_vec, radius2_texture_path, -900, -300)

    x1_math = node_group.nodes.new('ShaderNodeMath')  # -r1_phys (star 1: negative X)
    x1_math.operation = 'MULTIPLY'
    x1_math.location = (-700, 300)
    x1_math.inputs[1].default_value = -1.0 * r1_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(x1_math.inputs[1], r1_texture_max_value * base_mesh_radius, \
                                 binary_scale_source_obj, sign=-1.0)

    x2_math = node_group.nodes.new('ShaderNodeMath')  # +r2_phys (star 2: positive X)
    x2_math.operation = 'MULTIPLY'
    x2_math.location = (-700, 100)
    x2_math.inputs[1].default_value = r2_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(x2_math.inputs[1], r2_texture_max_value * base_mesh_radius, \
                                 binary_scale_source_obj)

    radius1_math = node_group.nodes.new('ShaderNodeMath')
    radius1_math.operation = 'MULTIPLY'
    radius1_math.location = (-700, -100)
    radius1_math.inputs[1].default_value = radius1_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(radius1_math.inputs[1], radius1_texture_max_value * base_mesh_radius, \
                                 binary_scale_source_obj)

    radius2_math = node_group.nodes.new('ShaderNodeMath')
    radius2_math.operation = 'MULTIPLY'
    radius2_math.location = (-700, -300)
    radius2_math.inputs[1].default_value = radius2_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(radius2_math.inputs[1], radius2_texture_max_value * base_mesh_radius, \
                                 binary_scale_source_obj)

    node_group.links.new(r1_raw, x1_math.inputs[0])
    node_group.links.new(r2_raw, x2_math.inputs[0])
    node_group.links.new(radius1_raw, radius1_math.inputs[0])
    node_group.links.new(radius2_raw, radius2_math.inputs[0])

    # endpoint1 = x1 + radius1 (inward, toward +X, from star 1's center to its surface)
    endpoint1_math = node_group.nodes.new('ShaderNodeMath')
    endpoint1_math.operation = 'ADD'
    endpoint1_math.location = (-500, 200)
    node_group.links.new(x1_math.outputs[0], endpoint1_math.inputs[0])
    node_group.links.new(radius1_math.outputs[0], endpoint1_math.inputs[1])

    # endpoint2 = x2 - radius2 (inward, toward -X, from star 2's center to its surface)
    endpoint2_math = node_group.nodes.new('ShaderNodeMath')
    endpoint2_math.operation = 'SUBTRACT'
    endpoint2_math.location = (-500, -200)
    node_group.links.new(x2_math.outputs[0], endpoint2_math.inputs[0])
    node_group.links.new(radius2_math.outputs[0], endpoint2_math.inputs[1])

    midpoint_add = node_group.nodes.new('ShaderNodeMath')
    midpoint_add.operation = 'ADD'
    midpoint_add.location = (-300, 100)
    node_group.links.new(endpoint1_math.outputs[0], midpoint_add.inputs[0])
    node_group.links.new(endpoint2_math.outputs[0], midpoint_add.inputs[1])

    midpoint_math = node_group.nodes.new('ShaderNodeMath')
    midpoint_math.operation = 'MULTIPLY'
    midpoint_math.inputs[1].default_value = 0.5
    midpoint_math.location = (-100, 100)
    node_group.links.new(midpoint_add.outputs[0], midpoint_math.inputs[0])

    halflen_sub = node_group.nodes.new('ShaderNodeMath')
    halflen_sub.operation = 'SUBTRACT'
    halflen_sub.location = (-300, -100)
    node_group.links.new(endpoint2_math.outputs[0], halflen_sub.inputs[0])
    node_group.links.new(endpoint1_math.outputs[0], halflen_sub.inputs[1])

    halflen_math = node_group.nodes.new('ShaderNodeMath')
    halflen_math.operation = 'MULTIPLY'
    halflen_math.inputs[1].default_value = 0.5
    halflen_math.location = (-100, -100)
    node_group.links.new(halflen_sub.outputs[0], halflen_math.inputs[0])

    translation_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    translation_combine.location = (100, 200)
    node_group.links.new(midpoint_math.outputs[0], translation_combine.inputs[0])

    # Uniform Y/Z thickness (X is the tube's own half-length, computed above).
    thickness_math = node_group.nodes.new('ShaderNodeMath')
    thickness_math.operation = 'MULTIPLY'
    thickness_math.location = (100, -300)
    thickness_math.inputs[0].default_value = base_mesh_radius
    thickness_math.inputs[1].default_value = thickness
    if thickness_source_obj is not None and binary_scale_source_obj is not None:
        dr2 = thickness_math.inputs[1].driver_add("default_value").driver
        var_thick = dr2.variables.new()
        var_thick.name = "thickness"
        var_thick.targets[0].id = thickness_source_obj
        var_thick.targets[0].data_path = "massTransferThickness"
        var_scale2 = dr2.variables.new()
        var_scale2.name = "scale"
        var_scale2.targets[0].id = binary_scale_source_obj
        var_scale2.targets[0].data_path = "binaryScale"
        dr2.expression = "thickness * scale"

    scale_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    scale_combine.location = (300, -100)
    node_group.links.new(halflen_math.outputs[0], scale_combine.inputs[0])
    node_group.links.new(thickness_math.outputs[0], scale_combine.inputs[1])
    node_group.links.new(thickness_math.outputs[0], scale_combine.inputs[2])

    transform_node = node_group.nodes.new('GeometryNodeTransform')
    transform_node.location = (600, 0)
    node_group.links.new(input_node.outputs[0], transform_node.inputs[0])
    node_group.links.new(translation_combine.outputs[0], transform_node.inputs["Translation"])
    node_group.links.new(scale_combine.outputs[0], transform_node.inputs["Scale"])

    # --- Mdot-driven opacity ---
    mdot_raw = _sample_scalar_texture(node_group, frame_vec, mdot_texture_path, -900, -600)
    mdot_math = node_group.nodes.new('ShaderNodeMath')  # reconstruct signed log_abs_mdot(t)
    mdot_math.operation = 'MULTIPLY'
    mdot_math.location = (-700, -600)
    mdot_math.inputs[1].default_value = mdot_texture_max_value
    node_group.links.new(mdot_raw, mdot_math.inputs[0])

    opacity_sub = node_group.nodes.new('ShaderNodeMath')
    opacity_sub.operation = 'SUBTRACT'
    opacity_sub.location = (-500, -600)
    opacity_sub.inputs[1].default_value = mdot_data_min
    node_group.links.new(mdot_math.outputs[0], opacity_sub.inputs[0])

    opacity_div = node_group.nodes.new('ShaderNodeMath')
    opacity_div.operation = 'DIVIDE'
    opacity_div.use_clamp = True
    opacity_div.location = (-300, -600)
    opacity_div.inputs[1].default_value = (mdot_data_max - mdot_data_min) if (mdot_data_max - mdot_data_min) != 0 else 1.0
    node_group.links.new(opacity_sub.outputs[0], opacity_div.inputs[0])

    fac_math = node_group.nodes.new('ShaderNodeMath')  # Fac = 1 - opacity_signal
    fac_math.operation = 'SUBTRACT'
    fac_math.use_clamp = True
    fac_math.inputs[0].default_value = 1.0
    fac_math.location = (-100, -600)
    node_group.links.new(opacity_div.outputs[0], fac_math.inputs[1])

    store_node = node_group.nodes.new('GeometryNodeStoreNamedAttribute')
    store_node.location = (900, 0)
    store_node.data_type = 'FLOAT'
    store_node.domain = 'POINT'
    store_node.inputs[2].default_value = "StreamOpacity"
    node_group.links.new(transform_node.outputs[0], store_node.inputs[0])
    node_group.links.new(fac_math.outputs[0], store_node.inputs[3])

    node_group.links.new(store_node.outputs[0], output_node.inputs[0])

# ######################################################
# Simple fixed-color translucent shell material for the mass-transfer
# stream, with per-frame opacity read from the "StreamOpacity" attribute
# add_geo_nodes_mass_transfer_stream stores (not a driver - see its
# docstring for why: drivers cannot sample an animated image texture).
# ######################################################
def create_material_mass_transfer_stream(name, color=(0.75, 0.92, 1.0, 1.0), strength=4.0):
    mat = bpy.data.materials.new(name)
    mat.blend_method = 'BLEND'
    mat.use_nodes = True
    mat.show_transparent_back = False
    nodes = mat.node_tree.nodes
    nodes.clear()
    links = mat.node_tree.links

    node_attr = nodes.new(type='ShaderNodeAttribute')
    node_attr.attribute_name = "StreamOpacity"
    node_attr.location = -400, 150

    node_emission = nodes.new(type='ShaderNodeEmission')
    node_emission.inputs[0].default_value = color
    node_emission.inputs[1].default_value = strength
    node_emission.location = -100, 150

    node_trans = nodes.new(type='ShaderNodeBsdfTransparent')
    node_trans.location = -100, -50

    node_mix = nodes.new(type='ShaderNodeMixShader')
    node_mix.location = 200, 150

    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    node_output.location = 400, 150

    links.new(node_attr.outputs['Fac'], node_mix.inputs[0])
    links.new(node_emission.outputs[0], node_mix.inputs[1])
    links.new(node_trans.outputs[0], node_mix.inputs[2])
    links.new(node_mix.outputs[0], node_output.inputs[0])

    return mat

# ######################################################
# Rotation-rate arrow above a star (Ben: "if there is rotation of the
# stars, visualise the rotation of the stars by showing the rotation
# vector above them... make the arrow longer if the rotation is faster")
# ######################################################
def add_geo_nodes_rotation_arrow(obj, \
                    omega_texture_path, omega_texture_max_value, omega_reference_max, \
                    radius_texture_path, radius_texture_max_value, \
                    distance_texture_path=None, distance_texture_max_value=1.0, distance_sign=1.0, \
                    nr_of_files=498, z_margin=0.3, \
                    length_at_reference_max=2.5, thickness_frac=0.12, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0, \
                    arrow_scale_source_obj=None):
    '''Positions a make_rotation_arrow_mesh (rest length 1.0, along local
    +Z) just above a star's own CURRENT surface, pointing straight up
    (+Z - see that function's docstring for why: MESA's 1D rotation model
    has no 3D orientation, so +Z/perpendicular-to-the-orbital-plane is the
    project-wide convention for "the spin axis", matching every other
    "above the star" object here).

    Position: X = the star's own orbital offset (same distance_texture_path/
    distance_sign/max_value convention as add_geo_nodes_profile/
    create_star_label - pass None for a standalone single star with no
    orbital offset, leaving X=0); Z = the star's own CURRENT radius
    (radius_texture_path, e.g. "Rmax_Rsun") plus a fixed margin so the
    arrow's base sits just above the photosphere rather than intersecting
    it, same z_margin idiom as create_star_label. Both are absolute-
    position (Translation) quantities, so base_mesh_radius is folded in
    explicitly, same reasoning as every other Translation-mode function
    in this file.

    Length (Scale-Z): sampled per-frame from omega_texture_path (this
    star's own baked "omega_surf" scalar texture, raw normalized [0,1] to
    ITS OWN max). Two candidate length fractions are computed and switched
    between via "rotationArrowRelativeScale" (a sidebar-toggleable boolean,
    same GeometryNodeSwitch+driver pattern add_geo_nodes_profile's own
    "useRsunRadialCoordinate" toggle uses): RELATIVE (default) uses the
    raw [0,1]-to-its-own-max value directly, so this star's arrow always
    spans its own full visible range; SHARED/PHYSICAL reconstructs
    physical rad/s (* omega_texture_max_value) and renormalizes against
    omega_reference_max (a plain Python float, NOT read from a texture -
    the actual max surface omega across BOTH stars in a binary, or just
    this star's own max for a standalone single star, computed once by the
    caller), so both stars' arrows sit on one shared physical scale,
    directly comparable to each other at the cost of a much-slower star's
    arrow being hard to see (real binaries can differ by many orders of
    magnitude here - e.g. a tidally-locked donor vs. an accretor spun up
    by accreted high-angular-momentum material). This is why the length is
    a direct node LINK (sampled-texture -> Math -> Transform Scale-Z), not
    a driver - drivers cannot sample an animated image texture (same
    reasoning as the mass-transfer stream's opacity, see its docstring),
    and unlike that stream's opacity (which has to reach a separate
    MATERIAL node tree via a stored attribute), the arrow's length only
    needs to reach a GEOMETRY NODES Transform input in the SAME node
    group, so no stored-attribute detour is needed at all - a plain link
    suffices.

    Thickness (Scale-X/Scale-Y): a fixed fraction of base_mesh_radius
    (thickness_frac), independent of the per-frame length - a driven
    CONSTANT (not sampled), same pattern as add_geo_nodes_l1_marker's
    marker_scale_node.

    arrow_scale_source_obj (the shared "Binary"/star-pie-root empty): if
    given, both length_at_reference_max and thickness_frac get an
    additional rotationArrowScale driver variable multiplied in on top of
    binaryScale (same combined two-variable-driver shape as
    add_geo_nodes_l1_marker's lPointMarkerScale) - lets one sidebar slider
    resize the whole arrow (thickness AND its omega-driven length ceiling
    together), independent of the rest of the system. thickness_frac ALSO
    gets a second, independent "rotationArrowThickness" driver variable
    (Ben: "make the arrow fatter/wider besides scale it") - a separate
    slider that widens/narrows the arrow's girth on its own, without
    affecting length or the overall rotationArrowScale.'''
    node_group_name = "NodeGroup"
    node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')

    mod_name = "mod_RotationArrow"
    geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    geom_mod.node_group = node_group

    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-1400, 0)
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (1000, 0)

    # Shared pixel-centered frame->Vector.X, reused for every scalar sample
    # below (same convention as add_geo_nodes_l1_marker/mass_transfer_stream).
    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1400, -200)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1200, -200)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files
    node_group.links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])
    frame_vec = scale_frame_vector_node.outputs[0]

    # --- X: orbital offset (0 if standalone, no distance texture) ---
    x_socket = None
    if distance_texture_path is not None:
        dist_raw = _sample_scalar_texture(node_group, frame_vec, distance_texture_path, -900, 300)
        x_math = node_group.nodes.new('ShaderNodeMath')
        x_math.operation = 'MULTIPLY'
        x_math.location = (-700, 300)
        x_math.inputs[1].default_value = distance_sign * distance_texture_max_value * base_mesh_radius
        if binary_scale_source_obj is not None:
            add_binary_scale_driver(x_math.inputs[1], distance_texture_max_value * base_mesh_radius, \
                                     binary_scale_source_obj, sign=distance_sign)
        node_group.links.new(dist_raw, x_math.inputs[0])
        x_socket = x_math.outputs[0]

    # --- Z: current stellar radius + fixed margin above the surface ---
    radius_raw = _sample_scalar_texture(node_group, frame_vec, radius_texture_path, -900, 0)
    radius_math = node_group.nodes.new('ShaderNodeMath')
    radius_math.operation = 'MULTIPLY'
    radius_math.location = (-700, 0)
    radius_math.inputs[1].default_value = radius_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(radius_math.inputs[1], radius_texture_max_value * base_mesh_radius, \
                                 binary_scale_source_obj)
    node_group.links.new(radius_raw, radius_math.inputs[0])

    z_margin_math = node_group.nodes.new('ShaderNodeMath')
    z_margin_math.operation = 'MULTIPLY'
    z_margin_math.location = (-700, -150)
    # No field input - inputs[0] stays 1.0, so the output is just inputs[1]
    # (possibly driver-overridden), a flat constant added on top of the
    # per-frame-varying radius - same trick create_star_label's own
    # z_margin_math uses.
    z_margin_math.inputs[0].default_value = 1.0
    z_margin_math.inputs[1].default_value = base_mesh_radius * z_margin
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(z_margin_math.inputs[1], base_mesh_radius * z_margin, binary_scale_source_obj)

    z_total = node_group.nodes.new('ShaderNodeMath')
    z_total.operation = 'ADD'
    z_total.location = (-500, -75)
    node_group.links.new(radius_math.outputs[0], z_total.inputs[0])
    node_group.links.new(z_margin_math.outputs[0], z_total.inputs[1])

    translation_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    translation_combine.location = (-300, 200)
    if x_socket is not None:
        node_group.links.new(x_socket, translation_combine.inputs[0])
    node_group.links.new(z_total.outputs[0], translation_combine.inputs[2])

    # --- Scale-Z: this star's own surface omega, sampled per-frame. Two
    # candidate length fractions, switched by "rotationArrowRelativeScale"
    # (Ben: two stars in a real binary can differ by many orders of
    # magnitude - e.g. a tidally-locked donor vs. an accretor spun way up by
    # accreted high-angular-momentum material - so a single shared physical
    # scale can leave the slower star's arrow permanently near-invisible.
    # Made a toggle rather than picking one, same GeometryNodeSwitch+driver
    # pattern add_geo_nodes_profile already uses for
    # "useRsunRadialCoordinate" - see that function):
    #   RELATIVE (True, default): omega_raw itself - already normalized to
    #     THIS star's own [min,max] by save_to_texture's plain max-
    #     normalization, so this star's arrow always spans its own full
    #     visible range regardless of its absolute magnitude.
    #   SHARED/PHYSICAL (False): omega_raw reconstructed to physical rad/s
    #     (* omega_texture_max_value) then renormalized against
    #     omega_reference_max (the larger of the two stars' own max, a
    #     plain Python float the caller computes once from both stars'
    #     raw arrays - NOT a texture) - so arrow length is on one shared,
    #     physically meaningful scale, directly comparable between the two
    #     stars at any moment (at the cost of the slower star's arrow being
    #     hard to see when the two stars' rates differ hugely).
    omega_raw = _sample_scalar_texture(node_group, frame_vec, omega_texture_path, -900, -400)

    omega_phys_math = node_group.nodes.new('ShaderNodeMath')
    omega_phys_math.operation = 'MULTIPLY'
    omega_phys_math.location = (-700, -450)
    omega_phys_math.inputs[1].default_value = omega_texture_max_value
    node_group.links.new(omega_raw, omega_phys_math.inputs[0])

    omega_norm_math = node_group.nodes.new('ShaderNodeMath')
    omega_norm_math.operation = 'DIVIDE'
    omega_norm_math.use_clamp = True
    omega_norm_math.location = (-500, -450)
    omega_norm_math.inputs[1].default_value = omega_reference_max if omega_reference_max else 1.0
    node_group.links.new(omega_phys_math.outputs[0], omega_norm_math.inputs[0])

    length_switch_node = node_group.nodes.new("GeometryNodeSwitch")
    length_switch_node.input_type = 'FLOAT'
    length_switch_node.location = (-300, -400)
    if arrow_scale_source_obj is not None:
        dr_switch = length_switch_node.inputs['Switch'].driver_add("default_value").driver
        var_mode = dr_switch.variables.new()
        var_mode.name = "mode"
        var_mode.targets[0].id_type = 'OBJECT'
        var_mode.targets[0].id = arrow_scale_source_obj
        var_mode.targets[0].data_path = "rotationArrowRelativeScale"
        dr_switch.expression = "mode"
    # True -> relative (this star's own [0,1] range), False -> shared/physical
    node_group.links.new(omega_raw, length_switch_node.inputs['True'])
    node_group.links.new(omega_norm_math.outputs[0], length_switch_node.inputs['False'])

    arrow_len_math = node_group.nodes.new('ShaderNodeMath')
    arrow_len_math.operation = 'MULTIPLY'
    arrow_len_math.location = (-100, -400)
    arrow_len_math.inputs[1].default_value = base_mesh_radius * length_at_reference_max
    if arrow_scale_source_obj is not None and binary_scale_source_obj is not None:
        dr = arrow_len_math.inputs[1].driver_add("default_value").driver
        var_arrow = dr.variables.new()
        var_arrow.name = "arrow_scale"
        var_arrow.targets[0].id = arrow_scale_source_obj
        var_arrow.targets[0].data_path = "rotationArrowScale"
        var_scale = dr.variables.new()
        var_scale.name = "scale"
        var_scale.targets[0].id = binary_scale_source_obj
        var_scale.targets[0].data_path = "binaryScale"
        dr.expression = f"{base_mesh_radius * length_at_reference_max} * arrow_scale * scale"
    elif binary_scale_source_obj is not None:
        add_binary_scale_driver(arrow_len_math.inputs[1], base_mesh_radius * length_at_reference_max, \
                                 binary_scale_source_obj)
    node_group.links.new(length_switch_node.outputs[0], arrow_len_math.inputs[0])

    # --- Scale-X/Scale-Y: fixed thickness, same combined-driver shape as
    # length above, PLUS an independent "rotationArrowThickness" multiplier
    # (Ben: "make the arrow fatter/wider besides scale it") - so thickness
    # can be adjusted on its own without changing how long the arrow gets,
    # on top of (not instead of) rotationArrowScale/binaryScale, which still
    # resize the arrow as a whole (thickness AND length ceiling together).
    scale_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    scale_combine.location = (-100, -100)
    for i in (0, 1):
        scale_combine.inputs[i].default_value = base_mesh_radius * thickness_frac
        if arrow_scale_source_obj is not None and binary_scale_source_obj is not None:
            dr2 = scale_combine.inputs[i].driver_add("default_value").driver
            var_arrow2 = dr2.variables.new()
            var_arrow2.name = "arrow_scale"
            var_arrow2.targets[0].id = arrow_scale_source_obj
            var_arrow2.targets[0].data_path = "rotationArrowScale"
            var_thick = dr2.variables.new()
            var_thick.name = "thickness"
            var_thick.targets[0].id = arrow_scale_source_obj
            var_thick.targets[0].data_path = "rotationArrowThickness"
            var_scale2 = dr2.variables.new()
            var_scale2.name = "scale"
            var_scale2.targets[0].id = binary_scale_source_obj
            var_scale2.targets[0].data_path = "binaryScale"
            dr2.expression = f"{base_mesh_radius * thickness_frac} * arrow_scale * thickness * scale"
        elif binary_scale_source_obj is not None:
            add_binary_scale_driver(scale_combine.inputs[i], base_mesh_radius * thickness_frac, binary_scale_source_obj)
    node_group.links.new(arrow_len_math.outputs[0], scale_combine.inputs[2])

    transform_node = node_group.nodes.new('GeometryNodeTransform')
    transform_node.location = (200, 0)
    node_group.links.new(input_node.outputs[0], transform_node.inputs[0])
    node_group.links.new(translation_combine.outputs[0], transform_node.inputs['Translation'])
    node_group.links.new(scale_combine.outputs[0], transform_node.inputs['Scale'])
    node_group.links.new(transform_node.outputs[0], output_node.inputs[0])

def create_material_rotation_arrow(name, color=(1.0, 0.5, 0.85, 1.0), strength=3.0):
    '''Simple fixed-color emissive material, same construction as the L1/L2/L3
    marker materials (a plain, un-animated color - the arrow's LENGTH already
    carries all the per-frame information, no need to also color-code it).'''
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    emission = mat.node_tree.nodes.new("ShaderNodeEmission")
    emission.inputs[0].default_value = color
    emission.inputs[1].default_value = strength
    output = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
    mat.node_tree.links.new(emission.outputs[0], output.inputs[0])
    return mat

# ######################################################
# Prototype: the full Roche potential "landscape" (height-field surface)
# ######################################################
def add_geo_nodes_potential_surface(obj, height_texture_path, height_texture_max_value, \
                    x_range, y_range, n_x, n_y, \
                    separation_texture_path, separation_texture_max_value, \
                    r1_texture_path=None, r1_texture_max_value=1.0, \
                    nr_of_files=498, height_scale=0.3, z_offset=2.0, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0):
    '''Prototype (Ben: "reproduce the 3d plotted full roche potential in
    Blender", "clamp the peaks so they are not the most extreme points
    anymore" -> gravitational softening, see roche_lobe.py): deforms the
    flat grid from tulips3dGeometrySimple.make_roche_potential_surface_mesh
    into a height-field surface plot of the whole Roche potential, sampling
    a baked (theta x phi)-style image SEQUENCE (one EXR per frame, see
    DataPrepTulips3D.roche_lobe.roche_potential_surface_grid /
    save_to_texture's "rochelobe_potential" baking) for the per-vertex
    height, exactly like add_geo_nodes_profile's Roche-lobe-curve shape mode
    - but simpler: since this mesh is a plain open grid (not a closed loop
    with a ribbon offset baked into its rest position), each vertex's grid
    (u,v) is derived directly from its own rest X/Y position via linear
    remapping - no stored PathTheta/PathSide-style attributes needed at all.

    x_range/y_range/n_x/n_y must match what
    roche_potential_surface_grid/make_roche_potential_surface_mesh were
    built with, so the mesh and texture line up.

    X/Y are scaled by the CURRENT separation (re-using the "binary_separation"
    texture already baked via the generic data_t path - no new texture
    needed for this part) so the whole landscape's footprint grows/shrinks
    with the system, same as everything else. height_scale is a purely
    visual multiplier (Phi has no physical "Rsun-like" unit to convert to) -
    a tunable knob, not read from any physical calibration. z_offset lifts
    the whole surface above the actual star system (in Blender units, before
    binaryScale scaling) so it reads as a separate floating landscape
    rather than being spatially confused with the real 3D star positions -
    matching how the reference image stacks the 3D surface above its 2D
    contour-plot floor rather than overlapping them.

    r1_texture_path/r1_texture_max_value (Ben: "I want it to be perfectly
    laid over the two stars" - the surface previously used its OWN roche
    coordinate frame, star 1 at x=0/star 2 at x=1*separation, uncentered -
    but the actual star objects sit CM-centered, star 1 at -r1, star 2 at
    +r2 (add_geo_nodes_profile's distance_sign convention). Since
    r1 == x_com*separation exactly (r1 is star 1's physical distance to the
    CM, and x_com=q/(1+q) is precisely that same fraction of the separation
    in dimensionless roche units - verified numerically against real MESA
    data), subtracting r1(t) (scaled the same way as the XY footprint) from
    the scaled X coordinate re-centers the whole landscape on the CM,
    landing star 1/star 2's own peaks exactly on the real star positions. If
    not given, falls back to the old uncentered behavior (for callers not
    yet passing it).'''
    img_height = load_texture(height_texture_path)
    img_height.source = 'SEQUENCE'
    img_height.colorspace_settings.name = 'Non-Color'
    img_sep = load_texture(separation_texture_path)
    img_r1 = load_texture(r1_texture_path) if r1_texture_path is not None else None

    node_group_name = "NodeGroup"
    node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')

    mod_name = "mod_PotentialSurface"
    geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    geom_mod.node_group = node_group

    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-200, 0)
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (1600, 0)

    # --- Derive this vertex's (u, v) grid coordinate directly from its rest
    # X/Y position (no stored attributes needed - a plain open grid, unlike
    # the Roche lobe tube's ribbon-offset rest position). Pixel-centered,
    # same reasoning as everywhere else that samples a baked (i,j) grid.
    pos_node = node_group.nodes.new('GeometryNodeInputPosition')
    pos_node.location = (-1400, -300)
    sep_pos = node_group.nodes.new('ShaderNodeSeparateXYZ')
    sep_pos.location = (-1200, -300)

    x_frac = node_group.nodes.new('ShaderNodeMath')
    x_frac.operation = 'MULTIPLY_ADD'
    x_frac.location = (-1000, -200)
    x_frac.inputs[1].default_value = 1. / (x_range[1] - x_range[0])
    x_frac.inputs[2].default_value = -x_range[0] / (x_range[1] - x_range[0])

    y_frac = node_group.nodes.new('ShaderNodeMath')
    y_frac.operation = 'MULTIPLY_ADD'
    y_frac.location = (-1000, -400)
    y_frac.inputs[1].default_value = 1. / (y_range[1] - y_range[0])
    y_frac.inputs[2].default_value = -y_range[0] / (y_range[1] - y_range[0])

    u_col = node_group.nodes.new('ShaderNodeMath')
    u_col.operation = 'MULTIPLY_ADD'
    u_col.location = (-800, -200)
    u_col.inputs[1].default_value = float(n_x - 1)
    u_col.inputs[2].default_value = 0.5

    u_final = node_group.nodes.new('ShaderNodeMath')
    u_final.operation = 'DIVIDE'
    u_final.location = (-600, -200)
    u_final.inputs[1].default_value = float(n_x)

    # V row axis runs opposite to the row index used to build it - same
    # empirically-confirmed flip as the Roche lobe shape/curve texture.
    v_flip = node_group.nodes.new('ShaderNodeMath')
    v_flip.operation = 'SUBTRACT'
    v_flip.location = (-800, -400)
    v_flip.inputs[0].default_value = 1.0

    v_row = node_group.nodes.new('ShaderNodeMath')
    v_row.operation = 'MULTIPLY_ADD'
    v_row.location = (-600, -400)
    v_row.inputs[1].default_value = float(n_y - 1)
    v_row.inputs[2].default_value = 0.5

    v_final = node_group.nodes.new('ShaderNodeMath')
    v_final.operation = 'DIVIDE'
    v_final.location = (-400, -400)
    v_final.inputs[1].default_value = float(n_y)

    uv_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    uv_combine.location = (-200, -300)

    # --- Sample the baked per-frame height grid ---
    height_image_input = node_group.nodes.new('GeometryNodeInputImage')
    height_image_input.image = img_height
    height_image_input.location = (-400, -600)

    height_tex_node = node_group.nodes.new('GeometryNodeImageTexture')
    height_tex_node.location = (0, -500)
    height_tex_node.extension = 'EXTEND'
    height_tex_node.interpolation = 'Linear'
    if binary_scale_source_obj is not None:
        _add_time_index_driver(height_tex_node.inputs['Frame'], "default_value", binary_scale_source_obj, expression='time_index')

    height_sep_color = node_group.nodes.new('FunctionNodeSeparateColor')
    height_sep_color.location = (200, -500)

    # Reconstruct the real (dimensionless, negative) Phi value, then invert
    # sign and apply a purely-visual height scale.
    height_unnorm = node_group.nodes.new('ShaderNodeMath')
    height_unnorm.operation = 'MULTIPLY'
    height_unnorm.location = (400, -500)
    height_unnorm.inputs[1].default_value = height_texture_max_value

    height_scaled = node_group.nodes.new('ShaderNodeMath')
    height_scaled.operation = 'MULTIPLY'
    height_scaled.location = (600, -500)
    # NO sign flip - height = +Phi directly (Ben, after seeing the first
    # prototype: "why hills and not valleys? [reference image] clearly
    # shows valleys" - correct: Phi is negative everywhere and plunges
    # toward -infinity right at each star (a deep well) as well as far from
    # the system (the centrifugal term), with a less-negative "plateau" in
    # between where L4/L5 sit - plotting -Phi (my original, WRONG choice)
    # inverts this into two tall peaks with a valley in between, which is
    # backwards and hides exactly the "L1 is a saddle/pass connecting two
    # wells" intuition the surface is meant to convey). Also multiplied by
    # base_mesh_radius (Phi itself has no inherent Blender-unit scale, but
    # the XY footprint below IS scaled by separation*base_mesh_radius,
    # potentially thousands of units - without this, the height would be
    # comparatively minuscule and the surface would look nearly flat).
    height_scaled.inputs[1].default_value = height_scale * base_mesh_radius
    if binary_scale_source_obj is not None:
        # Also binaryScale-driven, same as xy_scale_math/z_offset_math below -
        # otherwise dragging the shared binaryScale slider would rescale the
        # footprint and z-offset but leave the height fixed, breaking the
        # landscape's proportions.
        add_binary_scale_driver(height_scaled.inputs[1], height_scale * base_mesh_radius, binary_scale_source_obj)

    # --- X/Y footprint scaled by the current separation (re-using the
    # already-baked binary_separation texture - the same single-packed-
    # texture convention add_geo_nodes_profile's distance handling uses,
    # with the more precise pixel-centered frame->U mapping the L1 marker
    # introduced, since this is new/isolated code with no shared convention
    # to preserve). ---
    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1400, -900)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1200, -900)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files

    sep_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
    sep_texture_node.location = (-800, -900)
    sep_texture_node.extension = 'EXTEND'
    sep_image_input = node_group.nodes.new("GeometryNodeInputImage")
    sep_image_input.image = img_sep
    sep_image_input.location = (-1000, -900)

    sep_sep_xyz = node_group.nodes.new("ShaderNodeSeparateXYZ")
    sep_sep_xyz.location = (-600, -900)

    xy_scale_math = node_group.nodes.new("ShaderNodeMath")
    xy_scale_math.operation = "MULTIPLY"
    xy_scale_math.location = (-400, -900)
    xy_scale_math.inputs[1].default_value = separation_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(xy_scale_math.inputs[1], separation_texture_max_value * base_mesh_radius, binary_scale_source_obj)

    xy_scale_vec = node_group.nodes.new('ShaderNodeVectorMath')
    xy_scale_vec.operation = 'SCALE'
    xy_scale_vec.location = (-200, -900)

    # Fixed Z-offset lifting the whole surface above the real star system -
    # also binaryScale-driven so it stays proportionally placed as the
    # system is rescaled.
    # No field input at all - inputs[0] stays at its default 1.0, so the
    # output is exactly inputs[1]'s (possibly driver-overridden) value, a
    # plain constant unrelated to the per-vertex height.
    z_offset_math = node_group.nodes.new('ShaderNodeMath')
    z_offset_math.operation = 'MULTIPLY'
    z_offset_math.location = (600, -900)
    z_offset_math.inputs[0].default_value = 1.0
    z_offset_math.inputs[1].default_value = base_mesh_radius * z_offset
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(z_offset_math.inputs[1], base_mesh_radius * z_offset, binary_scale_source_obj)

    xyz_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    xyz_combine.location = (800, -700)

    # Re-center the footprint on the CM (Ben: "lay it perfectly over the two
    # stars"): the grid's own coordinate frame has star 1 at x=0/star 2 at
    # x=1*separation, but the actual star objects sit CM-centered (star 1 at
    # -r1, star 2 at +r2). r1 == x_com*separation exactly (verified against
    # real MESA data), so subtracting r1(t)'s own scaled value from the
    # already-separation-scaled X re-centers it, landing both peaks exactly
    # on the real stars. Reuses the same frame-sampling vector as the
    # separation texture (same single-packed-across-frames convention).
    if img_r1 is not None:
        r1_image_input = node_group.nodes.new("GeometryNodeInputImage")
        r1_image_input.image = img_r1
        r1_image_input.location = (-1000, -1100)

        r1_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
        r1_texture_node.location = (-800, -1100)
        r1_texture_node.extension = 'EXTEND'

        r1_sep_xyz = node_group.nodes.new("ShaderNodeSeparateXYZ")
        r1_sep_xyz.location = (-600, -1100)

        r1_scale_math = node_group.nodes.new("ShaderNodeMath")
        r1_scale_math.operation = "MULTIPLY"
        r1_scale_math.location = (-400, -1100)
        r1_scale_math.inputs[1].default_value = r1_texture_max_value * base_mesh_radius
        if binary_scale_source_obj is not None:
            add_binary_scale_driver(r1_scale_math.inputs[1], r1_texture_max_value * base_mesh_radius, binary_scale_source_obj)

        xy_sep_xyz = node_group.nodes.new("ShaderNodeSeparateXYZ")
        xy_sep_xyz.location = (-200, -1000)

        x_shifted = node_group.nodes.new("ShaderNodeMath")
        x_shifted.operation = 'SUBTRACT'
        x_shifted.location = (0, -1000)

        xy_shifted_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
        xy_shifted_combine.location = (200, -1000)

    final_pos = node_group.nodes.new('ShaderNodeVectorMath')
    final_pos.operation = 'ADD'
    final_pos.location = (1000, -400)

    set_position = node_group.nodes.new('GeometryNodeSetPosition')
    set_position.location = (1300, 0)

    links = node_group.links
    links.new(pos_node.outputs[0], sep_pos.inputs[0])
    links.new(sep_pos.outputs['X'], x_frac.inputs[0])
    links.new(x_frac.outputs[0], u_col.inputs[0])
    links.new(u_col.outputs[0], u_final.inputs[0])

    links.new(sep_pos.outputs['Y'], y_frac.inputs[0])
    links.new(y_frac.outputs[0], v_flip.inputs[1])
    links.new(v_flip.outputs[0], v_row.inputs[0])
    links.new(v_row.outputs[0], v_final.inputs[0])

    links.new(u_final.outputs[0], uv_combine.inputs[0])
    links.new(v_final.outputs[0], uv_combine.inputs[1])

    links.new(height_image_input.outputs[0], height_tex_node.inputs['Image'])
    links.new(uv_combine.outputs[0], height_tex_node.inputs['Vector'])
    links.new(height_tex_node.outputs['Color'], height_sep_color.inputs[0])
    links.new(height_sep_color.outputs['Red'], height_unnorm.inputs[0])
    links.new(height_unnorm.outputs[0], height_scaled.inputs[0])

    links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])
    links.new(scale_frame_vector_node.outputs[0], sep_texture_node.inputs[1])
    links.new(sep_image_input.outputs[0], sep_texture_node.inputs[0])
    links.new(sep_texture_node.outputs[0], sep_sep_xyz.inputs[0])
    links.new(sep_sep_xyz.outputs[0], xy_scale_math.inputs[0])
    links.new(xy_scale_math.outputs[0], xy_scale_vec.inputs[3])
    links.new(pos_node.outputs[0], xy_scale_vec.inputs[0])

    if img_r1 is not None:
        links.new(r1_image_input.outputs[0], r1_texture_node.inputs['Image'])
        links.new(scale_frame_vector_node.outputs[0], r1_texture_node.inputs['Vector'])
        links.new(r1_texture_node.outputs['Color'], r1_sep_xyz.inputs[0])
        links.new(r1_sep_xyz.outputs['X'], r1_scale_math.inputs[0])

        links.new(xy_scale_vec.outputs[0], xy_sep_xyz.inputs[0])
        links.new(xy_sep_xyz.outputs['X'], x_shifted.inputs[0])
        links.new(r1_scale_math.outputs[0], x_shifted.inputs[1])
        links.new(x_shifted.outputs[0], xy_shifted_combine.inputs[0])
        links.new(xy_sep_xyz.outputs['Y'], xy_shifted_combine.inputs[1])
        links.new(xy_sep_xyz.outputs['Z'], xy_shifted_combine.inputs[2])

        links.new(xy_shifted_combine.outputs[0], final_pos.inputs[0])
    else:
        links.new(xy_scale_vec.outputs[0], final_pos.inputs[0])
    links.new(xyz_combine.outputs[0], final_pos.inputs[1])
    links.new(height_scaled.outputs[0], xyz_combine.inputs[2])

    links.new(input_node.outputs[0], set_position.inputs[0])
    links.new(final_pos.outputs[0], set_position.inputs['Position'])
    links.new(set_position.outputs[0], output_node.inputs[0])

    # z_offset is added as a constant lift on top of everything (separate
    # Transform, simplest way to add a flat constant not tied to any field).
    lift_transform = node_group.nodes.new('GeometryNodeTransform')
    lift_transform.location = (1450, 0)
    lift_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    lift_combine.location = (1300, -200)
    links.new(z_offset_math.outputs[0], lift_combine.inputs[2])
    links.new(lift_combine.outputs[0], lift_transform.inputs['Translation'])
    # Re-route output through the lift transform
    for link in list(output_node.inputs[0].links):
        node_group.links.remove(link)
    links.new(set_position.outputs[0], lift_transform.inputs[0])
    links.new(lift_transform.outputs[0], output_node.inputs[0])


def add_geo_nodes_z_lift(obj, height_texture_path, height_texture_max_value, \
                    nr_of_files=498, height_scale=0.3, z_offset=2.0, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0):
    '''Rigidly translates the WHOLE mesh in Z by
    height = Phi*height_scale*base_mesh_radius + z_offset*base_mesh_radius
    (binaryScale-driven throughout if binary_scale_source_obj is given) -
    the exact same height/z_offset formula add_geo_nodes_potential_surface
    uses for its per-vertex height field, but applied here as a single flat
    shift to a mesh that's already correctly shaped/positioned in XY (e.g. a
    duplicate of the Roche-lobe curve). Used to project the already-correct
    Roche-lobe boundary - which is by definition the equipotential through
    L1 - onto the potential landscape at its own elevation for that
    potential value (Ben: "draw the equipotential that goes through the L1
    point in the grid"), without touching the original 3D tube's position at
    all: stack this as an EXTRA modifier on a separate duplicate object, not
    on the original Roche-lobe tube.

    height_texture_path here is expected to be a single-packed-across-frames
    scalar texture of Phi AT L1 (one value per frame, not a full grid -
    every point on the Roche-lobe boundary sits at exactly this one
    potential value by construction), baked the same way as
    binary_separation - not the (n_y,n_x) height_texture_path used by
    add_geo_nodes_potential_surface.'''
    img_height = load_texture(height_texture_path)

    node_group_name = "NodeGroup"
    node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')

    mod_name = "mod_ZLift"
    geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    geom_mod.node_group = node_group

    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-1000, 0)
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (600, 0)

    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1000, -400)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-800, -400)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files

    height_image_input = node_group.nodes.new("GeometryNodeInputImage")
    height_image_input.image = img_height
    height_image_input.location = (-800, -600)

    height_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
    height_texture_node.location = (-600, -400)
    height_texture_node.extension = 'EXTEND'

    height_sep_xyz = node_group.nodes.new("ShaderNodeSeparateXYZ")
    height_sep_xyz.location = (-400, -400)

    height_unnorm = node_group.nodes.new('ShaderNodeMath')
    height_unnorm.operation = 'MULTIPLY'
    height_unnorm.location = (-200, -400)
    height_unnorm.inputs[1].default_value = height_texture_max_value

    height_scaled = node_group.nodes.new('ShaderNodeMath')
    height_scaled.operation = 'MULTIPLY'
    height_scaled.location = (0, -400)
    # NO sign flip - height = +Phi directly, matching
    # add_geo_nodes_potential_surface's height_scaled exactly (must use the
    # identical convention or this ring would land at the wrong elevation
    # relative to the surface it's meant to sit flush on).
    height_scaled.inputs[1].default_value = height_scale * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(height_scaled.inputs[1], height_scale * base_mesh_radius, binary_scale_source_obj)

    z_offset_math = node_group.nodes.new('ShaderNodeMath')
    z_offset_math.operation = 'MULTIPLY'
    z_offset_math.location = (0, -600)
    z_offset_math.inputs[0].default_value = 1.0
    z_offset_math.inputs[1].default_value = base_mesh_radius * z_offset
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(z_offset_math.inputs[1], base_mesh_radius * z_offset, binary_scale_source_obj)

    total_lift = node_group.nodes.new('ShaderNodeMath')
    total_lift.operation = 'ADD'
    total_lift.location = (200, -500)

    lift_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    lift_combine.location = (400, -300)

    lift_transform = node_group.nodes.new('GeometryNodeTransform')
    lift_transform.location = (400, 0)

    links = node_group.links
    links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])
    links.new(height_image_input.outputs[0], height_texture_node.inputs['Image'])
    links.new(scale_frame_vector_node.outputs[0], height_texture_node.inputs['Vector'])
    links.new(height_texture_node.outputs['Color'], height_sep_xyz.inputs[0])
    links.new(height_sep_xyz.outputs['X'], height_unnorm.inputs[0])
    links.new(height_unnorm.outputs[0], height_scaled.inputs[0])

    links.new(height_scaled.outputs[0], total_lift.inputs[0])
    links.new(z_offset_math.outputs[0], total_lift.inputs[1])
    links.new(total_lift.outputs[0], lift_combine.inputs[2])
    links.new(lift_combine.outputs[0], lift_transform.inputs['Translation'])

    links.new(input_node.outputs[0], lift_transform.inputs[0])
    links.new(lift_transform.outputs[0], output_node.inputs[0])


def add_geo_nodes_equipotential_ring(obj, ring_texture_path, ring_x_max_value, ring_y_max_value, n_theta, \
                    height_texture_path, height_texture_max_value, \
                    r1_texture_path, r1_texture_max_value, \
                    nr_of_files=498, height_scale=0.3, z_offset=2.0, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0):
    '''Deforms make_equipotential_ring_mesh's bare closed loop into the L2 or
    L3 "outer" equipotential ring (see
    DataPrepTulips3D.roche_lobe.equipotential_boundary_xy) - a closed contour
    around BOTH stars, drawn at its own (softened) potential's elevation on
    the landscape, same spirit as add_geo_nodes_z_lift's L1 ring but for a
    shape that has no pre-existing correctly-positioned object to duplicate
    (L2/L3 don't have their own tube objects) and isn't a simple radius-from-
    one-star function of angle (so it can't reuse add_geo_nodes_profile's
    shape-texture mode either) - built from scratch here instead.

    Each vertex gets its OWN (x,y) directly from the baked ring texture,
    indexed by the vertex's own Index (0..n_theta-1, via
    GeometryNodeInputIndex) rather than anything derived from rest position
    or a stored attribute - simplest option available since there's no
    "theta from a fixed center" to derive it from anyway (see
    equipotential_boundary_xy's docstring: the shape isn't star-shaped from
    any single center for realistic mass ratios). ring_texture_path is a 2-
    channel (R=x, G=y) SEQUENCE (one baked frame per image, like
    height_texture_path in add_geo_nodes_potential_surface), already
    separation-scaled AND in physical Rsun units by the DataPrepTulips3D
    side (baked as ring_l2/l3 * sep[:,None,None]) - unlike the main
    surface's rest-position-derived XY, so this does NOT re-sample/re-scale
    by a separation texture at all, just converts Rsun -> Blender units via
    base_mesh_radius after the r1 shift below.

    r1_texture_path re-centers on the CM exactly like
    add_geo_nodes_potential_surface's own r1 shift (same reasoning: the
    baked ring's own (x,y) frame has star 1 at the origin, but the actual
    star objects are CM-centered) - subtracted in Rsun, before the
    Rsun->Blender-units conversion.

    height_texture_path/height_texture_max_value should be the matching
    phi_l2_softened or phi_l3_softened scalar texture (one value per frame,
    like phi_l1_softened) - same height/z_offset formula as
    add_geo_nodes_z_lift, just computed from scratch here rather than
    stacked as a separate rigid-lift modifier, since this function already
    builds the XY position from nothing (no pre-existing shape to lift).'''
    img_ring = load_texture(ring_texture_path)
    img_ring.source = 'SEQUENCE'
    img_ring.colorspace_settings.name = 'Non-Color'
    img_height = load_texture(height_texture_path)
    img_r1 = load_texture(r1_texture_path)

    node_group_name = "NodeGroup"
    node_group = bpy.data.node_groups.new(name=node_group_name, type='GeometryNodeTree')

    mod_name = "mod_EquipotentialRing"
    geom_mod = obj.modifiers.new(name=mod_name, type='NODES')
    geom_mod.node_group = node_group

    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    input_node = node_group.nodes.new('NodeGroupInput')
    input_node.location = (-1600, 0)
    output_node = node_group.nodes.new('NodeGroupOutput')
    output_node.location = (1400, 0)

    # --- Per-vertex (x,y) from the ring texture, indexed by the vertex's
    # own Index (pixel-centered: (index+0.5)/n_theta) ---
    index_node = node_group.nodes.new('GeometryNodeInputIndex')
    index_node.location = (-1600, -400)

    u_col = node_group.nodes.new('ShaderNodeMath')
    u_col.operation = 'ADD'
    u_col.location = (-1400, -400)
    u_col.inputs[1].default_value = 0.5

    u_final = node_group.nodes.new('ShaderNodeMath')
    u_final.operation = 'DIVIDE'
    u_final.location = (-1200, -400)
    u_final.inputs[1].default_value = float(n_theta)

    uv_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    uv_combine.location = (-1000, -400)
    uv_combine.inputs[1].default_value = 0.5  # V doesn't matter for a 1-row image; frame handled via the Frame socket below

    ring_image_input = node_group.nodes.new('GeometryNodeInputImage')
    ring_image_input.image = img_ring
    ring_image_input.location = (-1000, -600)

    ring_tex_node = node_group.nodes.new('GeometryNodeImageTexture')
    ring_tex_node.location = (-800, -500)
    ring_tex_node.extension = 'EXTEND'
    ring_tex_node.interpolation = 'Linear'
    if binary_scale_source_obj is not None:
        _add_time_index_driver(ring_tex_node.inputs['Frame'], "default_value", binary_scale_source_obj, expression='time_index')

    ring_sep_color = node_group.nodes.new('FunctionNodeSeparateColor')
    ring_sep_color.location = (-600, -500)

    x_unnorm = node_group.nodes.new('ShaderNodeMath')
    x_unnorm.operation = 'MULTIPLY'
    x_unnorm.location = (-400, -450)
    x_unnorm.inputs[1].default_value = ring_x_max_value

    y_unnorm = node_group.nodes.new('ShaderNodeMath')
    y_unnorm.operation = 'MULTIPLY'
    y_unnorm.location = (-400, -600)
    y_unnorm.inputs[1].default_value = ring_y_max_value

    # --- r1(t) shift (Rsun), same single-packed-across-frames convention
    # and CM-recentering reasoning as add_geo_nodes_potential_surface ---
    frame_input_vector_node = node_group.nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1600, -900)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = node_group.nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1400, -900)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files

    r1_image_input = node_group.nodes.new("GeometryNodeInputImage")
    r1_image_input.image = img_r1
    r1_image_input.location = (-1200, -1000)

    r1_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
    r1_texture_node.location = (-1000, -900)
    r1_texture_node.extension = 'EXTEND'

    r1_sep_xyz = node_group.nodes.new("ShaderNodeSeparateXYZ")
    r1_sep_xyz.location = (-800, -900)

    r1_scale_math = node_group.nodes.new("ShaderNodeMath")
    r1_scale_math.operation = "MULTIPLY"
    r1_scale_math.location = (-600, -900)
    r1_scale_math.inputs[1].default_value = r1_texture_max_value  # already Rsun, no base_mesh_radius here - applied once, below, to the whole XY result

    x_shifted = node_group.nodes.new('ShaderNodeMath')
    x_shifted.operation = 'SUBTRACT'
    x_shifted.location = (-200, -450)

    # --- Rsun -> Blender units (binaryScale-driven), then combine with Z ---
    xy_units_math = node_group.nodes.new('ShaderNodeMath')
    xy_units_math.operation = 'MULTIPLY'
    xy_units_math.location = (0, -450)
    xy_units_math.inputs[1].default_value = base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(xy_units_math.inputs[1], base_mesh_radius, binary_scale_source_obj)

    y_units_math = node_group.nodes.new('ShaderNodeMath')
    y_units_math.operation = 'MULTIPLY'
    y_units_math.location = (0, -600)
    y_units_math.inputs[1].default_value = base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(y_units_math.inputs[1], base_mesh_radius, binary_scale_source_obj)

    # --- Height (constant per frame - the whole point of an equipotential -
    # same formula as add_geo_nodes_z_lift/add_geo_nodes_potential_surface) ---
    height_image_input = node_group.nodes.new("GeometryNodeInputImage")
    height_image_input.image = img_height
    height_image_input.location = (-1200, -1300)

    height_texture_node = node_group.nodes.new("GeometryNodeImageTexture")
    height_texture_node.location = (-1000, -1300)
    height_texture_node.extension = 'EXTEND'

    height_sep_xyz = node_group.nodes.new("ShaderNodeSeparateXYZ")
    height_sep_xyz.location = (-800, -1300)

    height_unnorm = node_group.nodes.new('ShaderNodeMath')
    height_unnorm.operation = 'MULTIPLY'
    height_unnorm.location = (-600, -1300)
    height_unnorm.inputs[1].default_value = height_texture_max_value

    height_scaled = node_group.nodes.new('ShaderNodeMath')
    height_scaled.operation = 'MULTIPLY'
    height_scaled.location = (-400, -1300)
    height_scaled.inputs[1].default_value = height_scale * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(height_scaled.inputs[1], height_scale * base_mesh_radius, binary_scale_source_obj)

    z_offset_math = node_group.nodes.new('ShaderNodeMath')
    z_offset_math.operation = 'MULTIPLY'
    z_offset_math.location = (-400, -1450)
    z_offset_math.inputs[0].default_value = 1.0
    z_offset_math.inputs[1].default_value = base_mesh_radius * z_offset
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(z_offset_math.inputs[1], base_mesh_radius * z_offset, binary_scale_source_obj)

    total_z = node_group.nodes.new('ShaderNodeMath')
    total_z.operation = 'ADD'
    total_z.location = (-200, -1350)

    final_combine = node_group.nodes.new('ShaderNodeCombineXYZ')
    final_combine.location = (200, -600)

    set_position = node_group.nodes.new('GeometryNodeSetPosition')
    set_position.location = (500, 0)

    links = node_group.links
    links.new(index_node.outputs[0], u_col.inputs[0])
    links.new(u_col.outputs[0], u_final.inputs[0])
    links.new(u_final.outputs[0], uv_combine.inputs[0])

    links.new(ring_image_input.outputs[0], ring_tex_node.inputs['Image'])
    links.new(uv_combine.outputs[0], ring_tex_node.inputs['Vector'])
    links.new(ring_tex_node.outputs['Color'], ring_sep_color.inputs[0])
    links.new(ring_sep_color.outputs['Red'], x_unnorm.inputs[0])
    links.new(ring_sep_color.outputs['Green'], y_unnorm.inputs[0])

    links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])
    links.new(scale_frame_vector_node.outputs[0], r1_texture_node.inputs[1])
    links.new(r1_image_input.outputs[0], r1_texture_node.inputs[0])
    links.new(r1_texture_node.outputs[0], r1_sep_xyz.inputs[0])
    links.new(r1_sep_xyz.outputs['X'], r1_scale_math.inputs[0])

    links.new(x_unnorm.outputs[0], x_shifted.inputs[0])
    links.new(r1_scale_math.outputs[0], x_shifted.inputs[1])

    links.new(x_shifted.outputs[0], xy_units_math.inputs[0])
    links.new(y_unnorm.outputs[0], y_units_math.inputs[0])

    links.new(height_image_input.outputs[0], height_texture_node.inputs['Image'])
    links.new(scale_frame_vector_node.outputs[0], height_texture_node.inputs['Vector'])
    links.new(height_texture_node.outputs['Color'], height_sep_xyz.inputs[0])
    links.new(height_sep_xyz.outputs['X'], height_unnorm.inputs[0])
    links.new(height_unnorm.outputs[0], height_scaled.inputs[0])
    links.new(height_scaled.outputs[0], total_z.inputs[0])
    links.new(z_offset_math.outputs[0], total_z.inputs[1])

    links.new(xy_units_math.outputs[0], final_combine.inputs[0])
    links.new(y_units_math.outputs[0], final_combine.inputs[1])
    links.new(total_z.outputs[0], final_combine.inputs[2])

    links.new(input_node.outputs[0], set_position.inputs[0])
    links.new(final_combine.outputs[0], set_position.inputs['Position'])
    links.new(set_position.outputs[0], output_node.inputs[0])


def add_wireframe_modifier(ob, thickness=1.0, binary_scale_source_obj=None, base_thickness=1.0, \
                    material_offset=0, use_replace_source_obj=None, use_replace_prop_name=None):
    '''Adds a Wireframe modifier (converts the mesh's edges into actual thin
    tube geometry) after the geometry-nodes modifier already on ob, so it
    picks up the height-displaced shape rather than the flat rest grid. This
    is real renderable geometry (works in both viewport and final render,
    regardless of viewport shading mode) - not a shader-only wireframe look.
    thickness is in absolute Blender units; if binary_scale_source_obj is
    given, thickness instead tracks base_thickness*binaryScale via a driver
    (same pattern as add_binary_scale_driver), so the wire stays visually
    proportional as the whole system is scaled.

    material_offset: Blender's own Wireframe-modifier property for exactly
    this situation - shifts which material SLOT the newly-generated wire
    geometry uses (index = original face's material index + this offset),
    independent of whatever material the original faces themselves keep
    using. Pass 1 (with a second material slot appended to ob) to give the
    wire overlay a distinct look from the original surface.

    use_replace_source_obj/use_replace_prop_name (Ben: "show also the
    wireframe over the solid color" - i.e. toggle whether the wire tubes
    REPLACE the original faces (True, "wireframe" look) or are ADDED
    alongside them (False, "solid + wire overlay" look), rather than
    toggling the whole modifier on/off): if given, use_replace itself gets
    a live driver reading use_replace_source_obj.<use_replace_prop_name>
    (a BoolProperty, True=replace/wireframe-only) - the modifier itself
    stays permanently enabled either way.'''
    mod = ob.modifiers.new(name="mod_Wireframe", type='WIREFRAME')
    mod.thickness = thickness
    mod.material_offset = material_offset
    mod.use_replace = True  # default (no driver): replace - matches the original wireframe-only look
    if binary_scale_source_obj is not None:
        fcurve = mod.driver_add("thickness")
        dr = fcurve.driver
        var = dr.variables.new()
        var.name = "binaryScale"
        var.targets[0].id = binary_scale_source_obj
        var.targets[0].data_path = "binaryScale"
        dr.expression = f"{base_thickness} * binaryScale"
    if use_replace_source_obj is not None and use_replace_prop_name is not None:
        dr2 = mod.driver_add("use_replace").driver
        var2 = dr2.variables.new()
        var2.name = "wireframe"
        var2.targets[0].id_type = 'OBJECT'
        var2.targets[0].id = use_replace_source_obj
        var2.targets[0].data_path = use_replace_prop_name
        dr2.expression = "wireframe"
    return mod


def add_skin_modifier(ob, radius=0.15, binary_scale_source_obj=None, base_thickness=None, \
                       thickness_source_obj=None, base_mesh_radius=1.0):
    '''Adds a Skin modifier - unlike add_wireframe_modifier, this works on a
    mesh with LOOSE edges and no faces at all (verified: Blender's Wireframe
    modifier silently produces EMPTY geometry on an edge-only mesh - it only
    wireframes the edges of existing faces, not bare edges - while Skin
    correctly turns any edge skeleton, loose or not, into a tube). Used for
    the L2/L3 equipotential rings (make_equipotential_ring_mesh builds a
    bare closed loop of edges, no faces, since there's no natural "face" to
    wireframe there unlike the potential surface's quad grid).

    If thickness_source_obj is given (the shared "Binary" empty), EVERY
    skin vertex's radius (both of its two components) gets a driver reading
    base_mesh_radius * thickness_source_obj.rochelobeThickness *
    binary_scale_source_obj.binaryScale - matching
    add_geo_nodes_profile's shape_tube_radius exactly, so the same
    Object.rochelobeThickness sidebar slider that already resizes the two
    L1 tubes now also resizes the L2/L3 rings (Ben: "Thickness feature of
    the roche lobes only works on the two L1 curves, not the other
    equipotentials"). Falls back to the older fixed-base_thickness*scale
    behavior if thickness_source_obj is None (kept for robustness, not
    currently exercised - every call site now passes it). Skin modifier
    stores radius per-vertex in a custom mesh data layer rather than a
    single modifier input socket, so unlike add_wireframe_modifier's
    one-driver-on-the-modifier shortcut, this needs one pair of drivers per
    vertex.'''
    mod = ob.modifiers.new(name="mod_Skin", type='SKIN')
    if ob.data.skin_vertices:
        for skin_vert in ob.data.skin_vertices[0].data:
            skin_vert.radius = (radius, radius)
            if binary_scale_source_obj is not None:
                for axis in (0, 1):
                    dr = skin_vert.driver_add("radius", axis).driver
                    var_scale = dr.variables.new()
                    var_scale.name = "scale"
                    var_scale.targets[0].id = binary_scale_source_obj
                    var_scale.targets[0].data_path = "binaryScale"
                    if thickness_source_obj is not None:
                        var_thick = dr.variables.new()
                        var_thick.name = "thickness"
                        var_thick.targets[0].id = thickness_source_obj
                        var_thick.targets[0].data_path = "rochelobeThickness"
                        dr.expression = f"{base_mesh_radius} * thickness * scale"
                    else:
                        dr.expression = f"{base_thickness} * scale"
    return mod


def create_material_wireframe(name, color=(0.3, 0.7, 1.0, 1.0), strength=2.0, transparency=0.0):
    '''Simple flat/bright emission material for wireframe-rendered prototype
    geometry (e.g. the Roche potential surface) - no vertex-color/texture
    input needed, since the shape itself (not a data overlay) is the point.

    transparency (0.0, the default - matches every original call site
    unchanged): a plain Emission shader, fully opaque. >0.0 additionally
    mixes in a Transparent BSDF at that FIXED Fac (e.g. for a solid,
    semi-transparent surface look - see the potential surface's own solid-
    mode material, material_offset'd against a separate opaque wireframe-
    look material slot for the overlay - add_wireframe_modifier).'''
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    links = mat.node_tree.links

    node_emission = nodes.new(type='ShaderNodeEmission')
    node_emission.inputs[0].default_value = color
    node_emission.inputs[1].default_value = strength
    node_emission.location = -200, 0

    if transparency > 0.0:
        mat.blend_method = 'BLEND'
        mat.show_transparent_back = False
        node_trans = nodes.new(type='ShaderNodeBsdfTransparent')
        node_trans.location = -200, -150
        node_mix = nodes.new(type='ShaderNodeMixShader')
        node_mix.location = 100, 0
        node_mix.inputs[0].default_value = transparency
        links.new(node_emission.outputs[0], node_mix.inputs[1])
        links.new(node_trans.outputs[0], node_mix.inputs[2])
        shader_output = node_mix.outputs[0]
    else:
        shader_output = node_emission.outputs[0]

    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    node_output.location = 350, 0

    links.new(shader_output, node_output.inputs[0])
    return mat

# ######################################################
# Materials/Shader to add profiles to the sides of pies
# ######################################################
def create_material_profile(name, profile_color_attr_name="ProfileColorAttribute"):
    '''Creates a material that colors the pie sides from a pre-baked
    per-vertex color attribute. Works for the regular data_t_r profile
    labels (like en, logT, etc) as well as the chemical profiles.

    The actual per-radius image sampling (previously done here directly, via
    a ShaderNodeTexImage relying on Blender's native image-SEQUENCE auto-
    stepping tied to scene.frame_current) now happens in geometry nodes
    instead (see add_geo_nodes_profile's profile_color_texture_path/
    profile_color_attr_name) - ImageUser.frame_current has no drivable
    "which frame" field at all (confirmed empirically: a driver on it is
    simply never evaluated for a material node), so it could not be made to
    follow the new Object.timeIndex property the way every other frame-
    driven node in this addon now does (Ben: "all nodes that are now
    directly driven by frame number, instead link to an input in the
    sidebar"). GeometryNodeImageTexture's own 'Frame' input socket *is*
    drivable, so the sampling moved there; this material just reads back
    the result.'''
    mat = bpy.data.materials.new(name)
    mat.blend_method = 'BLEND' # Alpha Blend, Render polygon transparent, depending on alpha channel of the texture.
    mat.use_nodes = True
    mat.show_transparent_back = False
    nodes = mat.node_tree.nodes

    # clear all nodes to start clean
    nodes.clear()

    node_attr = nodes.new(type='ShaderNodeAttribute')
    node_attr.name = "Profile Color Attribute"
    node_attr.attribute_name = profile_color_attr_name
    node_attr.location = -300, 150

    # Emission Shader
    node_emission = nodes.new(type='ShaderNodeEmission')#ShaderNodeBsdfDiffuse')
    node_emission.inputs[1].default_value = 0.5
    node_emission.location = -100, 150

    # Output
    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    node_output.location = 200, 150

    links = mat.node_tree.links
    links.new(node_attr.outputs[0], node_emission.inputs[0])
    links.new(node_emission.outputs[0], node_output.inputs[0])
    return mat

# ######################################################
# Update the geometry-nodes profile-color image used to color a pie side
# (previously a material update - see create_material_profile's docstring
# for why the actual image now lives in geometry nodes instead)
# ######################################################
def update_geo_nodes_profile_color(obj, data_texture_path):
    '''Swaps which baked image sequence add_geo_nodes_profile's profile-color
    chain samples from (e.g. when the sidebar's profile-label dropdown
    changes from "chem" to "logT"), by finding the "Profile Color Image"
    GeometryNodeInputImage node inside obj's Nodes modifier and reloading it
    with a new image. Returns True on success, False if the node/file wasn't
    found (mirrors the old update_material_profile's return convention).'''
    if not os.path.isfile(data_texture_path):
        return False
    for mod in obj.modifiers:
        if mod.type == 'NODES' and mod.node_group is not None:
            node = mod.node_group.nodes.get("Profile Color Image")
            if node is not None:
                img = load_texture(data_texture_path)
                img.source = 'SEQUENCE'
                node.image = img
                return True
    return False
# ######################################################
# Create material/shader for the outside shell of a pie
# ######################################################
def create_material_pie_shell(name, color_attr_name="TeffAttribute", transparency=0.0, add_surface_detail=False, \
                    emission_strength_source_obj=None, time_index_source_obj=None, surface_texture_path=None, \
                    teff_toggle_source_obj=None):
    '''add_surface_detail=True builds the full "dynamic star surface" shader
    network via _build_star_surface_shader_network instead of the generic
    Emission+Transparent+Mix path below - see that function's docstring.
    Meant for star surfaces (color_attr_name="TeffAttribute"), not the Roche
    lobes (transparency-based Mdot shells) - pass False there; the surface
    network doesn't support the transparency slider (it isn't needed for
    opaque star surfaces, which is the only place add_surface_detail=True is
    ever used).

    emission_strength_source_obj (only meaningful when add_surface_detail=True):
    an object carrying a "starEmissionStrength" custom property (the shared
    "Binary" empty, for the two binary stars) - if given, the network's
    Emission node's Strength gets a driver reading it live, same
    one-shared-slider-for-both-stars pattern as binaryScale. If None (the
    single-star profile pie's own call site), the Emission node just keeps
    its static default.

    surface_texture_path (only meaningful when add_surface_detail=True):
    optional path to a real image (e.g. a sun photo) to use as the surface
    detail pattern INSTEAD OF the default procedural noise/Voronoi network
    - see _build_star_surface_shader_network's own handling. None/empty
    (the default) keeps the existing purely-procedural look untouched -
    Ben: "Dont remove what is [o]n the stars now, only use it if the
    texture is not given."

    teff_toggle_source_obj (only meaningful when add_surface_detail=True):
    an object carrying a "useTeffColoring" BoolProperty - see
    _build_star_surface_shader_network's own handling for the full
    on/off behavior.'''
    mat = bpy.data.materials.new(name)
    mat.blend_method = 'BLEND' # Alpha Blend, Render polygon transparent, depending on alpha channel of the texture.
    mat.use_nodes = True
    mat.show_transparent_back = False
    nodes = mat.node_tree.nodes

    # clear all nodes to start clean
    nodes.clear()

    node_ver_col = nodes.new(type="ShaderNodeVertexColor")
    node_ver_col.location = -900, 150
    node_ver_col.layer_name = color_attr_name

    links = mat.node_tree.links

    if add_surface_detail:
        _build_star_surface_shader_network(mat, node_ver_col.outputs[0], \
                    emission_strength_source_obj=emission_strength_source_obj, \
                    time_index_source_obj=time_index_source_obj, \
                    surface_texture_path=surface_texture_path, \
                    teff_toggle_source_obj=teff_toggle_source_obj)
        return mat

    # Emission Shader
    node_emission = nodes.new(type='ShaderNodeEmission')#ShaderNodeBsdfDiffuse')
    node_emission.inputs[1].default_value = 0.5
    node_emission.location = -100, 150

    node_trans = nodes.new(type='ShaderNodeBsdfTransparent')#ShaderNodeBsdfDiffuse')
    node_trans.inputs[1].default_value = 0.5
    node_trans.location = -100, -50

    node_mix = nodes.new(type='ShaderNodeMixShader')#ShaderNodeBsdfDiffuse')
    node_mix.inputs[0].default_value = transparency
    node_mix.location = 200, 150

    # Output
    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    node_output.location = 400, 150

    link_vertexcol_emm = links.new(node_ver_col.outputs[0], node_emission.inputs[0])
    link_emm_out = links.new(node_emission.outputs[0], node_mix.inputs[1])
    link_trans_out = links.new(node_trans.outputs[0], node_mix.inputs[2])
    link_mix_out = links.new(node_mix.outputs[0], node_output.inputs[0])

    return mat

def _add_time_index_driver(rna_struct, data_path, source_obj, index=None, expression='time_index'):
    '''Adds a driver on rna_struct.<data_path> (or a specific vector/color
    component if index is given) reading source_obj.timeIndex - the shared,
    user-animatable "Time Index" property (see Object.timeIndex's own
    registration in __init__.py) - as the variable "time_index". Replaces
    what used to be a direct link to the scene's own frame number
    (Ben: "all nodes that are now directly driven by frame number, instead
    link to an input in the sidebar" - so the user can keyframe playback
    independently of the scene frame, for both the star pies and the binary).
    Factors out the boilerplate behind that pattern, used throughout this
    file for anything needing a custom (scaled/offset) expression rather than
    a direct 1:1 time_index link. rna_struct is typically a node input
    socket (data_path="default_value") or a node itself for a plain
    property like FunctionNodeInputVector's "vector" (data_path="vector").'''
    fcurve = rna_struct.driver_add(data_path, index) if index is not None else rna_struct.driver_add(data_path)
    dr = fcurve.driver
    var = dr.variables.new()
    var.name = "time_index"
    var.targets[0].id_type = 'OBJECT'
    var.targets[0].id = source_obj
    var.targets[0].data_path = "timeIndex"
    dr.expression = expression
    return dr

def _build_procedural_star_surface_mask(nodes, links, time_index_source_obj=None):
    '''Builds the default (no real image given) grayscale detail mask for
    _build_star_surface_shader_network: a noise+Voronoi cellular structure,
    ported unchanged from Ben's hand-built example file (see that
    function's docstring for the full history) - factored out into its own
    function so surface_texture_path's image-based alternative can cleanly
    substitute for it without duplicating the rest of the shader network.
    Returns the Color output socket to feed into the shared downstream
    Teff-tinting chain (brightness_ramp onward).'''
    # Turbulent noise mask - Scale itself (not a W/4D dimension) drifts slowly
    # over time, per the example, giving a slow "zooming" evolution rather
    # than the pattern translating through space.
    noise = nodes.new(type='ShaderNodeTexNoise')
    noise.location = -900, 400
    noise.noise_dimensions = '3D'
    noise.noise_type = 'FBM'
    noise.normalize = True
    noise.inputs['Detail'].default_value = 5.0
    noise.inputs['Roughness'].default_value = 0.7
    noise.inputs['Lacunarity'].default_value = 2.0
    noise.inputs['Distortion'].default_value = 2.4
    if time_index_source_obj is not None:
        _add_time_index_driver(noise.inputs['Scale'], "default_value", time_index_source_obj, expression='time_index/300 + 5')

    noise_ramp = nodes.new(type='ShaderNodeValToRGB')
    noise_ramp.location = -680, 400
    noise_ramp.color_ramp.elements[0].position = 0.261
    noise_ramp.color_ramp.elements[0].color = (0.036, 0.036, 0.036, 1.0)
    noise_ramp.color_ramp.elements[1].position = 1.0
    noise_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(noise.outputs['Factor'], noise_ramp.inputs['Fac'])

    # Voronoi cell mask - F1 Distance is ~0 at each cell's own center, rising
    # toward the boundary with its neighbours; the 3-stop ramp below maps
    # that into dark cell centers / bright cell walls (cracked-plasma look -
    # bright veins between darker plates), the opposite polarity of a
    # granulation look but exactly how the example was tuned.
    voronoi = nodes.new(type='ShaderNodeTexVoronoi')
    voronoi.location = -900, 100
    voronoi.voronoi_dimensions = '3D'
    voronoi.feature = 'F1'
    voronoi.distance = 'EUCLIDEAN'
    voronoi.normalize = False
    voronoi.inputs['Scale'].default_value = 3.0
    voronoi.inputs['Detail'].default_value = 0.1
    voronoi.inputs['Roughness'].default_value = 1.0
    voronoi.inputs['Lacunarity'].default_value = 3.0
    if 'Smoothness' in voronoi.inputs:  # only present for the SMOOTH_F1 feature; harmless no-op for F1
        voronoi.inputs['Smoothness'].default_value = 1.0
    if 'Exponent' in voronoi.inputs:  # only present for the MINKOWSKI distance metric; harmless no-op for EUCLIDEAN
        voronoi.inputs['Exponent'].default_value = 0.5
    voronoi.inputs['Randomness'].default_value = 0.596

    voronoi_ramp = nodes.new(type='ShaderNodeValToRGB')
    voronoi_ramp.location = -680, 120
    voronoi_ramp.color_ramp.elements[0].position = 0.0
    voronoi_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    el = voronoi_ramp.color_ramp.elements.new(0.639)
    el.color = (0.527, 0.527, 0.527, 1.0)
    voronoi_ramp.color_ramp.elements[2].position = 0.986
    voronoi_ramp.color_ramp.elements[2].color = (1.0, 1.0, 1.0, 1.0)
    links.new(voronoi.outputs['Distance'], voronoi_ramp.inputs['Fac'])

    # Combine the two masks (color burn - darkens/adds contrast where the
    # voronoi mask is dark, rather than a plain average).
    combined_mask = nodes.new(type='ShaderNodeMixRGB')
    combined_mask.location = -380, 350
    combined_mask.blend_type = 'BURN'
    combined_mask.use_clamp = True
    combined_mask.inputs['Fac'].default_value = 0.5
    links.new(noise_ramp.outputs['Color'], combined_mask.inputs['Color1'])
    links.new(voronoi_ramp.outputs['Color'], combined_mask.inputs['Color2'])

    return combined_mask.outputs['Color']


def _build_star_surface_shader_network(mat, teff_color_socket, emission_strength_source_obj=None, \
                    time_index_source_obj=None, surface_texture_path=None, teff_toggle_source_obj=None):
    '''Builds the full star-surface shader (all the way to Material Output),
    ported from Ben's hand-built example file
    (examples/example_style_outside sphere_of_star.blend, material
    "outer_shell_mat") - a noise+Voronoi cellular structure combined with a
    fresnel-driven blend between a textured Principled BSDF and a flat "glow"
    Emission layer. The example wired all of this up against a throwaway
    random per-vertex test attribute ("test_surface_colors", generated by a
    disposable geometry-nodes random-value node just for previewing the
    look) - this is a straight structural port with every place that example
    used that placeholder attribute now reading teff_color_socket
    (TeffAttribute) instead, so the same look responds to the real per-frame
    MESA Teff data. Every noise/Voronoi parameter, both contrast ramps, the
    burn/linear-light combines and the fresnel/mix-shader blend are kept
    exactly as authored there.

    Unlike the old _add_surface_flare_detail (which returned a Color socket
    for the caller to feed into its own Emission node), this function owns
    the whole shader tree itself - the example's design fundamentally mixes
    two whole shaders (Principled BSDF and Emission) via a Mix Shader, not
    just a color, so it wires directly to Material Output and returns
    nothing; create_material_pie_shell returns right after calling this.

    surface_texture_path (Ben: "add a texture to the outside of the
    stars, which is then altered to reflect the Teff color that is used
    now as well"): if given AND it loads successfully, a real image (e.g.
    a sun photo) SUBSTITUTES for the procedural noise+Voronoi mask below
    as the source of combined_mask_output - sampled via the sphere's own
    default UV unwrap (bpy.ops.mesh.primitive_uv_sphere_add already
    generates one, so no extra unwrapping work is needed) and reduced to
    grayscale luminance (ShaderNodeRGBToBW), so it feeds the EXACT SAME
    downstream Teff-tinting chain (brightness_ramp -> multiply by Teff ->
    saturate -> Principled/glow blend/emission-strength) the procedural
    mask normally would - not an extra layer stacked on top of it. Left
    None/empty (the default) or if the image fails to load, the existing
    purely-procedural network is built exactly as before - Ben: "Dont
    remove what is [o]n the stars now, only use it if the texture is not
    given."

    teff_toggle_source_obj (Ben: "add a toggle... that toggles the Teff
    coloring on and off. When it is on it should be like it is now, when
    it is off it should use the texture colors (if the texture is given,
    with no texture, make the star orange when the toggle is off)"): an
    object carrying a "useTeffColoring" BoolProperty (the shared "Binary"
    empty) - if given, a MixRGB switches teff_color_socket itself (so
    EVERY downstream use of it - the brightness-map tint AND the flat glow
    layer - picks up the swap for free, no other code below needs to
    change) between the real Teff color (Fac=1, "on", today's behavior)
    and an "off" source: the SAME raw image's own sampled color (not the
    grayscale-luminance version used for the mask - so the image's actual
    hues show through) if surface_texture_path gave one, otherwise a flat
    fixed orange constant. Live-driven (unlike surface_texture_path, which
    is baked into the node tree once) so the sidebar toggle updates
    immediately without rebuilding the material.'''
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    surface_img = load_texture(surface_texture_path) if surface_texture_path else None

    if surface_img is not None:
        # --- User-provided image texture, standing in for the procedural
        # mask below (see docstring) ---
        tex_coord = nodes.new(type='ShaderNodeTexCoord')
        tex_coord.location = -900, 250
        image_tex = nodes.new(type='ShaderNodeTexImage')
        image_tex.location = -680, 250
        image_tex.image = surface_img
        links.new(tex_coord.outputs['UV'], image_tex.inputs['Vector'])

        rgb_to_bw = nodes.new(type='ShaderNodeRGBToBW')
        rgb_to_bw.location = -460, 250
        links.new(image_tex.outputs['Color'], rgb_to_bw.inputs['Color'])

        combined_mask_output = rgb_to_bw.outputs['Val']
    else:
        combined_mask_output = _build_procedural_star_surface_mask(nodes, links, time_index_source_obj)

    # --- Teff-coloring on/off toggle (see docstring) - switches
    # teff_color_socket itself, so every downstream use of it below picks
    # up the swap automatically without further changes. ---
    color_toggle = nodes.new(type='ShaderNodeMixRGB')
    color_toggle.location = -460, -450
    color_toggle.blend_type = 'MIX'
    color_toggle.inputs['Fac'].default_value = 1.0  # default (no driver): Teff on, today's behavior
    if surface_img is not None:
        links.new(image_tex.outputs['Color'], color_toggle.inputs['Color1'])
    else:
        color_toggle.inputs['Color1'].default_value = (1.0, 0.4, 0.05, 1.0)  # flat orange fallback
    links.new(teff_color_socket, color_toggle.inputs['Color2'])
    if teff_toggle_source_obj is not None:
        dr = color_toggle.inputs['Fac'].driver_add("default_value").driver
        var = dr.variables.new()
        var.name = "use_teff"
        var.targets[0].id_type = 'OBJECT'
        var.targets[0].id = teff_toggle_source_obj
        var.targets[0].data_path = "useTeffColoring"
        dr.expression = "use_teff"
    teff_color_socket = color_toggle.outputs['Color']

    # --- Turn the combined grayscale mask into a Teff-colored brightness map ---
    # The example fed this mask into a hardcoded dark-red -> red -> orange
    # ColorRamp for its color, independent of any real star data. Swapped
    # here for a neutral (grayscale) brightness curve at the same 3 stops,
    # multiplied against the real Teff color instead - same dark-center/
    # bright-edge contrast shape, but the hue now comes from teff_color_socket.
    # Kept inside a moderate multiplier range (not pushed higher) per the
    # AgX lesson from the previous iteration: Blender's default view
    # transform desaturates anything pushed too far past scene-referred ~1-2
    # back toward neutral grey/white, regardless of the underlying hue.
    # Range kept tighter than the first attempt (0.3-1.2, not 0.15-1.6): a
    # single, near-uniform per-frame Teff color multiplied by a mask that
    # swings all the way from near-black to a blown-out-bright peak reads as
    # black-and-white to the eye - very dark and very bright multiplications
    # of *any* hue both look achromatic (near-zero light has no visible color,
    # and overexposed/clipped light reads as white), so the actual colored
    # band gets squeezed into a thin slice of the visible range. Staying
    # inside a narrower band keeps most of the visible surface at a
    # brightness where the Teff hue actually survives.
    brightness_ramp = nodes.new(type='ShaderNodeValToRGB')
    brightness_ramp.location = -100, -250
    brightness_ramp.color_ramp.elements[0].position = 0.0
    brightness_ramp.color_ramp.elements[0].color = (0.3, 0.3, 0.3, 1.0)
    el = brightness_ramp.color_ramp.elements.new(0.148)
    el.color = (0.65, 0.65, 0.65, 1.0)
    brightness_ramp.color_ramp.elements[2].position = 0.839
    brightness_ramp.color_ramp.elements[2].color = (1.2, 1.2, 1.2, 1.0)
    links.new(combined_mask_output, brightness_ramp.inputs['Fac'])

    teff_surface_color = nodes.new(type='ShaderNodeMixRGB')
    teff_surface_color.location = 150, -180
    teff_surface_color.blend_type = 'MULTIPLY'
    teff_surface_color.inputs['Fac'].default_value = 1.0
    links.new(teff_color_socket, teff_surface_color.inputs['Color1'])
    links.new(brightness_ramp.outputs['Color'], teff_surface_color.inputs['Color2'])

    # Saturation boost: a flat multiply against a near-uniform per-frame Teff
    # color (unlike the random test-per-vertex color the example was designed
    # against, which had built-in color variety of its own) still measured as
    # quite low-saturation on average once rendered (~0.29 mean HSV
    # saturation sampled across the isolated test render) - enough that Ben
    # saw it as "only black and white". Push saturation up to compensate;
    # hue/value untouched.
    teff_saturated = nodes.new(type='ShaderNodeHueSaturation')
    teff_saturated.location = 250, -180
    teff_saturated.inputs['Saturation'].default_value = 2.0
    links.new(teff_surface_color.outputs['Color'], teff_saturated.inputs['Color'])

    # Emission strength also driven by the mask (brighter cell walls glow
    # more). Multiplier brought down from the example's 4.2 to 1.8 - pushed
    # this high, the brightest cell walls clip to pure white in the render
    # regardless of the (now-saturated) input color, which was contributing
    # to the "black and white" look as much as the dark end was.
    emission_strength = nodes.new(type='ShaderNodeMath')
    emission_strength.location = -100, 150
    emission_strength.operation = 'MULTIPLY'
    emission_strength.inputs[1].default_value = 1.8
    links.new(combined_mask_output, emission_strength.inputs[0])

    # --- Textured surface shader ---
    principled = nodes.new(type='ShaderNodeBsdfPrincipled')
    principled.location = 450, 550
    principled.inputs['Roughness'].default_value = 0.5
    links.new(teff_saturated.outputs['Color'], principled.inputs['Base Color'])
    links.new(teff_saturated.outputs['Color'], principled.inputs['Emission Color'])
    links.new(emission_strength.outputs['Value'], principled.inputs['Emission Strength'])

    # --- Flat "ambient glow" shader, colored by Teff directly (unmodulated
    # brightness-wise, but still saturation-boosted for the same reason as
    # the textured layer above - blackbody-derived Teff colors are often
    # fairly pale/near-white to begin with). Strength brought down from the
    # example's 8.4 to 2.2 - at 8.4 this layer alone renders as blown-out
    # white almost everywhere the Mix Shader factor favors it (i.e. most
    # grazing/limb areas), which was a big part of why the star's rim read as
    # colorless.
    glow_saturated = nodes.new(type='ShaderNodeHueSaturation')
    glow_saturated.location = 350, 100
    glow_saturated.inputs['Saturation'].default_value = 2.0
    links.new(teff_color_socket, glow_saturated.inputs['Color'])

    glow_emission = nodes.new(type='ShaderNodeEmission')
    glow_emission.location = 550, 100
    # Default raised to 90 per Ben's request (was 2.2, tuned down from the
    # example's 8.4 for a subtler limb-glow look - 90 is a deliberate,
    # much brighter departure from that, not a refinement of it). Also
    # exposed as "starEmissionStrength" - one shared slider driving both
    # stars, same pattern as binaryScale, shown right below it in the
    # sidebar - see the property's own driver below.
    glow_emission.inputs['Strength'].default_value = 90.0
    links.new(glow_saturated.outputs['Color'], glow_emission.inputs['Color'])
    if emission_strength_source_obj is not None:
        dr = glow_emission.inputs['Strength'].driver_add("default_value").driver
        var = dr.variables.new()
        var.name = "strength"
        var.targets[0].id_type = 'OBJECT'
        var.targets[0].id = emission_strength_source_obj
        var.targets[0].data_path = "starEmissionStrength"
        dr.expression = "strength"

    # --- Fresnel-driven blend between the two: mostly the textured Principled
    # surface face-on, more of the flat glow bleeding through at grazing
    # angles/bright mask regions (limb-brightening effect). ---
    facing = nodes.new(type='ShaderNodeLayerWeight')
    facing.location = -100, 950
    facing.inputs['Blend'].default_value = 0.5

    facing_ramp = nodes.new(type='ShaderNodeValToRGB')
    facing_ramp.location = 100, 980
    facing_ramp.color_ramp.elements[0].position = 0.202
    facing_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    el = facing_ramp.color_ramp.elements.new(0.5)
    el.color = (0.234, 0.234, 0.234, 1.0)
    facing_ramp.color_ramp.elements[2].position = 0.866
    facing_ramp.color_ramp.elements[2].color = (1.0, 1.0, 1.0, 1.0)
    links.new(facing.outputs['Facing'], facing_ramp.inputs['Fac'])

    blend_factor = nodes.new(type='ShaderNodeMixRGB')
    blend_factor.location = 450, 960
    blend_factor.blend_type = 'LINEAR_LIGHT'
    blend_factor.use_clamp = True
    blend_factor.inputs['Fac'].default_value = 0.6725
    links.new(facing_ramp.outputs['Color'], blend_factor.inputs['Color1'])
    links.new(combined_mask_output, blend_factor.inputs['Color2'])

    mix_shader = nodes.new(type='ShaderNodeMixShader')
    mix_shader.location = 900, 550
    links.new(blend_factor.outputs['Color'], mix_shader.inputs[0])  # Factor
    links.new(principled.outputs['BSDF'], mix_shader.inputs[1])
    links.new(glow_emission.outputs['Emission'], mix_shader.inputs[2])

    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    node_output.location = 1150, 550
    links.new(mix_shader.outputs['Shader'], node_output.inputs['Surface'])


# ######################################################
# ######################################################
# ON-SCREEN DATA DISPLAY (3D viewport + render)
# ######################################################
# ######################################################

# Object.binaryScale's registered default in __init__.py (0.1 -> 0.01,
# 2026-08-17 - keep this in sync whenever that default changes). The
# location/size passed into create_frame_index_display are assumed
# calibrated for this scale; drivers scale them proportionally from here.
DEFAULT_BINARY_SCALE = 0.01

# ######################################################
# A small flat text object showing live, geometry-nodes-driven values (frame
# number plus optionally more info lines below it), updating in both the
# viewport and renders with no Python frame-change handler needed - same
# "drive it from a node" philosophy as the rest of this addon. A Track To
# constraint keeps it facing the camera.
# ######################################################
def create_frame_index_display(name, camera_obj=None, location=(0, 0, 0), size=2.0, decimals=0,
                                binary_scale_source_obj=None, extra_lines=None, nr_of_files=498):
    '''Creates a text object that always shows the current Time Index (plus
    optionally more info lines below it), and always faces camera_obj (or the
    scene's active camera if none given). Returns the created object.

    extra_lines: optional list of dicts, one per additional line of info shown
    below the Time Index, each sampled with the same time-index-driven UV as
    that line itself:
      {"label": str, "texture_path": str, "texture_max_value": float,
       "decimals": int (optional, default 2), "suffix": str (optional, default "")}

    binary_scale_source_obj: if given (the shared "Binary" empty, or the
    star-pie's own root empty for a single-star display), the display's
    position and text size get drivers reading its binaryScale property,
    scaled proportionally from the location/size passed in here (assumed
    calibrated for binaryScale == DEFAULT_BINARY_SCALE) - so the whole display
    grows/shrinks and moves with the rest of the system instead of staying
    fixed regardless of the "Scale Binary" setting. This same object is also
    where the displayed Time Index and the extra_lines' sampling both read
    their timeIndex from - see _add_time_index_driver.

    nr_of_files must match the actual t_resolution the extra_lines' textures
    were baked at (previously hardcoded to 499, silently wrong for any
    dataset baked at a different resolution - the same class of bug as
    add_geo_nodes_profile's own nr_of_files, see [[tulips3d-binary-bugs]]).'''
    extra_lines = extra_lines or []

    mesh = bpy.data.meshes.new(name + "_mesh")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = location

    if binary_scale_source_obj is not None:
        for axis in (0, 1, 2):
            if location[axis] == 0:
                continue
            dr = obj.driver_add("location", axis).driver
            var = dr.variables.new()
            var.name = "scale"
            var.targets[0].id_type = 'OBJECT'
            var.targets[0].id = binary_scale_source_obj
            var.targets[0].data_path = "binaryScale"
            dr.expression = f"{location[axis] / DEFAULT_BINARY_SCALE} * scale"

    node_group = bpy.data.node_groups.new(name=name + "_NodeGroup", type='GeometryNodeTree')
    mod = obj.modifiers.new(name="mod_TextDisplay", type='NODES')
    mod.node_group = node_group

    if hasattr(node_group.interface, 'clear'):
        node_group.interface.clear()
    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    nodes = node_group.nodes
    links = node_group.links

    output_node = nodes.new('NodeGroupOutput')
    output_node.location = (2000, 0)

    # The displayed Time Index itself - a plain Value node driven straight
    # from binary_scale_source_obj.timeIndex (GeometryNodeInputSceneTime,
    # used here previously, has no equivalent for a custom property - this
    # is the same _add_time_index_driver as everywhere else, just with a
    # trivial 1:1 expression instead of a scaled/offset one).
    time_index_value_node = nodes.new('ShaderNodeValue')
    time_index_value_node.location = (-2000, 200)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(time_index_value_node.outputs[0], "default_value", binary_scale_source_obj)

    # Pixel-centered time-index->UV for sampling extra_lines' textures - same
    # convention as everywhere else in this file.
    frame_input_vector_node = nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-2000, -200)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1800, -200)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files
    links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])

    y = 0
    line_string_sockets = [
        _build_info_line(node_group, time_index_value_node.outputs[0], "Time index: ", "", decimals, x=-1600, y=y)
    ]

    # Extra lines: each sampled from its own texture, same frame-driven UV
    for line in extra_lines:
        y -= 300
        img = load_texture(line["texture_path"])
        image_node = nodes.new("GeometryNodeInputImage")
        image_node.location = (-1800, y)
        image_node.image = img

        texture_node = nodes.new("GeometryNodeImageTexture")
        texture_node.location = (-1600, y)
        links.new(scale_frame_vector_node.outputs[0], texture_node.inputs[1])
        links.new(image_node.outputs[0], texture_node.inputs[0])

        sep_node = nodes.new("ShaderNodeSeparateXYZ")
        sep_node.location = (-1400, y)
        links.new(texture_node.outputs[0], sep_node.inputs[0])

        scale_math_node = nodes.new("ShaderNodeMath")
        scale_math_node.operation = "MULTIPLY"
        scale_math_node.location = (-1200, y)
        scale_math_node.inputs[1].default_value = line["texture_max_value"]
        links.new(sep_node.outputs[0], scale_math_node.inputs[0])

        line_string_sockets.append(_build_info_line(
            node_group, scale_math_node.outputs[0], line["label"], line.get("suffix", ""),
            line.get("decimals", 2), x=-1000, y=y))

    # Join every line together with a newline delimiter into one multi-line string
    join_all_node = nodes.new("GeometryNodeStringJoin")
    join_all_node.location = (-400, 0)
    join_all_node.inputs['Delimiter'].default_value = "\n"
    # Multi-input sockets insert each new link at the front, reversing order -
    # connect in reverse so the result reads in the order lines were built.
    for s in reversed(line_string_sockets):
        links.new(s, join_all_node.inputs['Strings'])

    string_to_curves_node = nodes.new('GeometryNodeStringToCurves')
    string_to_curves_node.location = (-200, 0)
    string_to_curves_node.inputs['Size'].default_value = size
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(string_to_curves_node.inputs['Size'], size / DEFAULT_BINARY_SCALE, binary_scale_source_obj)
    try:
        string_to_curves_node.inputs['Align X'].default_value = 'CENTER'
        string_to_curves_node.inputs['Align Y'].default_value = 'MIDDLE'
    except (KeyError, TypeError):
        # Older/newer Blender may expose these as node properties instead of
        # sockets - not essential, just cosmetic centering.
        pass
    links.new(join_all_node.outputs['String'], string_to_curves_node.inputs['String'])

    realize_node = nodes.new('GeometryNodeRealizeInstances')
    realize_node.location = (0, 0)
    links.new(string_to_curves_node.outputs['Curve Instances'], realize_node.inputs['Geometry'])

    fill_curve_node = nodes.new('GeometryNodeFillCurve')
    fill_curve_node.location = (200, 0)
    links.new(realize_node.outputs['Geometry'], fill_curve_node.inputs['Curve'])

    set_material_node = nodes.new('GeometryNodeSetMaterial')
    set_material_node.location = (400, 0)
    set_material_node.inputs['Material'].default_value = create_text_display_material(name + "_mat")
    links.new(fill_curve_node.outputs['Mesh'], set_material_node.inputs['Geometry'])
    links.new(set_material_node.outputs['Geometry'], output_node.inputs[0])

    # Always face the camera: geometry nodes handles WHAT is shown (the text),
    # a constraint handles the ORIENTATION - simpler than computing a look-at
    # rotation by hand in nodes.
    cam = camera_obj or bpy.context.scene.camera
    if cam:
        track = obj.constraints.new(type='TRACK_TO')
        track.target = cam
        track.track_axis = 'TRACK_Z'
        track.up_axis = 'UP_Y'

    return obj

def _build_info_line(node_group, value_socket, label, suffix, decimals, x, y):
    '''Builds "label + formatted_value + suffix" as a single joined string for
    one line of create_frame_index_display, returning the resulting String
    output socket. value_socket must be a VALUE (float) type node output.'''
    nodes = node_group.nodes
    links = node_group.links

    value_to_string_node = nodes.new('FunctionNodeValueToString')
    value_to_string_node.location = (x, y)
    value_to_string_node.inputs['Decimals'].default_value = decimals
    links.new(value_socket, value_to_string_node.inputs['Value'])

    label_node = nodes.new('FunctionNodeInputString')
    label_node.location = (x, y - 60)
    label_node.string = label

    suffix_node = nodes.new('FunctionNodeInputString')
    suffix_node.location = (x, y - 120)
    suffix_node.string = suffix

    join_node = nodes.new('GeometryNodeStringJoin')
    join_node.location = (x + 200, y)
    join_node.inputs['Delimiter'].default_value = ""
    # Multi-input sockets insert each new link at the front, reversing order -
    # connect in reverse (suffix, value, label) so the result reads label+value+suffix.
    links.new(suffix_node.outputs['String'], join_node.inputs['Strings'])
    links.new(value_to_string_node.outputs['String'], join_node.inputs['Strings'])
    links.new(label_node.outputs['String'], join_node.inputs['Strings'])

    return join_node.outputs['String']

def create_text_display_material(name):
    '''Simple white emission material so the text reads clearly regardless of
    scene lighting - matches the unlit-emission look already used for the
    star/Roche-lobe shells.'''
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()

    node_emission = nodes.new(type='ShaderNodeEmission')
    node_emission.inputs['Color'].default_value = (1.0, 1.0, 1.0, 1.0)
    node_emission.inputs['Strength'].default_value = 1.0

    node_output = nodes.new(type='ShaderNodeOutputMaterial')

    mat.node_tree.links.new(node_emission.outputs[0], node_output.inputs[0])
    return mat


# ######################################################
# A small fixed text label ("M1"/"M2") that stays directly above its star:
# X tracks the star's own orbital offset (same r1/r2 + distance_sign
# convention as add_geo_nodes_profile), Z tracks a fixed margin ABOVE the
# star's CURRENT radius (so it doesn't sink into/float away from the
# surface as the star grows or shrinks), and its apparent size stays
# constant relative to the system via the same binaryScale-driver pattern
# as everything else. Unlike create_frame_index_display, orientation is a
# fixed, non-camera-tracking rotation (Ben: "make the M1 and M2 text face
# the y direction") baked directly into the same Transform node used for
# position/scale - no constraint needed since it never changes.
# ######################################################
def create_star_label(name, text, radius_texture_path, radius_texture_max_value, \
                    distance_texture_path, distance_texture_max_value, distance_sign, \
                    nr_of_files=498, text_size=1.0, text_scale=0.3, z_margin=0.3, x_offset=0.0, \
                    binary_scale_source_obj=None, base_mesh_radius=1.0):
    img_radius = load_texture(radius_texture_path)
    img_dist = load_texture(distance_texture_path)

    mesh = bpy.data.meshes.new(name + "_mesh")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    node_group = bpy.data.node_groups.new(name=name + "_NodeGroup", type='GeometryNodeTree')
    mod = obj.modifiers.new(name="mod_StarLabel", type='NODES')
    mod.node_group = node_group

    if hasattr(node_group.interface, 'clear'):
        node_group.interface.clear()
    node_group.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    node_group.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    nodes = node_group.nodes
    links = node_group.links

    input_node = nodes.new('NodeGroupInput')
    input_node.location = (1400, 0)
    output_node = nodes.new('NodeGroupOutput')
    output_node.location = (2000, 0)

    # --- The text itself: a fixed string, same StringToCurves->Realize->
    # FillCurve->SetMaterial backbone as create_frame_index_display, just
    # with no per-frame value to join in. Size kept at a neutral local
    # constant (1.0) - the binaryScale-driven uniform Scale on the Transform
    # node below is what actually sets the apparent world size, so there's
    # only one place controlling that, matching add_geo_nodes_l1_marker's
    # marker_scale pattern rather than create_frame_index_display's own
    # (divide-by-DEFAULT_BINARY_SCALE) convention. ---
    label_node = nodes.new('FunctionNodeInputString')
    label_node.location = (-2000, 0)
    label_node.string = text

    string_to_curves_node = nodes.new('GeometryNodeStringToCurves')
    string_to_curves_node.location = (-1800, 0)
    string_to_curves_node.inputs['Size'].default_value = text_size
    try:
        string_to_curves_node.inputs['Align X'].default_value = 'CENTER'
        string_to_curves_node.inputs['Align Y'].default_value = 'MIDDLE'
    except (KeyError, TypeError):
        pass
    links.new(label_node.outputs['String'], string_to_curves_node.inputs['String'])

    realize_node = nodes.new('GeometryNodeRealizeInstances')
    realize_node.location = (-1600, 0)
    links.new(string_to_curves_node.outputs['Curve Instances'], realize_node.inputs['Geometry'])

    fill_curve_node = nodes.new('GeometryNodeFillCurve')
    fill_curve_node.location = (-1400, 0)
    links.new(realize_node.outputs['Geometry'], fill_curve_node.inputs['Curve'])

    set_material_node = nodes.new('GeometryNodeSetMaterial')
    set_material_node.location = (-1200, 0)
    set_material_node.inputs['Material'].default_value = create_text_display_material(name + "_mat")
    links.new(fill_curve_node.outputs['Mesh'], set_material_node.inputs['Geometry'])

    # --- Shared pixel-centered frame->U sampling vector (same convention as
    # add_geo_nodes_l1_marker, reused for BOTH the radius and distance
    # textures below - both are single-packed-across-frames scalar
    # textures using the identical convention). ---
    frame_input_vector_node = nodes.new("FunctionNodeInputVector")
    frame_input_vector_node.location = (-1400, -400)
    if binary_scale_source_obj is not None:
        _add_time_index_driver(frame_input_vector_node, "vector", binary_scale_source_obj, index=0, expression='time_index + 0.5')

    scale_frame_vector_node = nodes.new("ShaderNodeVectorMath")
    scale_frame_vector_node.operation = "SCALE"
    scale_frame_vector_node.location = (-1200, -400)
    scale_frame_vector_node.inputs[3].default_value = 1. / nr_of_files

    # --- Distance (X offset) - the star's own orbital position ---
    dist_image_input = nodes.new("GeometryNodeInputImage")
    dist_image_input.image = img_dist
    dist_image_input.location = (-1000, -300)

    dist_texture_node = nodes.new("GeometryNodeImageTexture")
    dist_texture_node.location = (-800, -300)
    dist_texture_node.extension = 'EXTEND'

    sep_dist = nodes.new("ShaderNodeSeparateXYZ")
    sep_dist.location = (-600, -300)

    scale_dist_math = nodes.new("ShaderNodeMath")
    scale_dist_math.operation = "MULTIPLY"
    scale_dist_math.location = (-400, -300)
    scale_dist_math.inputs[1].default_value = distance_sign * distance_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(scale_dist_math.inputs[1], distance_texture_max_value * base_mesh_radius, \
                    binary_scale_source_obj, sign=distance_sign)

    # A small, fixed sideways nudge on top of the star's own X position
    # (Ben: "shift the M1 and M2 labels slightly to the right such that
    # they do not overlap with the rotation vector of each star" - the
    # rotation arrow sits directly above the star at its own exact X, same
    # as this label's own default position, hence the overlap). Same flat
    # "MULTIPLY-by-1" constant trick as z_margin_math below, always a
    # positive world-space +X push regardless of distance_sign (both M1
    # and M2 shift the same physical direction, matching "to the right"
    # read literally rather than "away from center").
    x_offset_math = nodes.new('ShaderNodeMath')
    x_offset_math.operation = 'MULTIPLY'
    x_offset_math.location = (-400, -200)
    x_offset_math.inputs[0].default_value = 1.0
    x_offset_math.inputs[1].default_value = base_mesh_radius * x_offset
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(x_offset_math.inputs[1], base_mesh_radius * x_offset, binary_scale_source_obj)

    x_total = nodes.new('ShaderNodeMath')
    x_total.operation = 'ADD'
    x_total.location = (-200, -250)

    # --- Radius (Z height above the star's CURRENT surface) + fixed margin ---
    radius_image_input = nodes.new("GeometryNodeInputImage")
    radius_image_input.image = img_radius
    radius_image_input.location = (-1000, -550)

    radius_texture_node = nodes.new("GeometryNodeImageTexture")
    radius_texture_node.location = (-800, -550)
    radius_texture_node.extension = 'EXTEND'

    sep_radius = nodes.new("ShaderNodeSeparateXYZ")
    sep_radius.location = (-600, -550)

    scale_radius_math = nodes.new("ShaderNodeMath")
    scale_radius_math.operation = "MULTIPLY"
    scale_radius_math.location = (-400, -550)
    scale_radius_math.inputs[1].default_value = radius_texture_max_value * base_mesh_radius
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(scale_radius_math.inputs[1], radius_texture_max_value * base_mesh_radius, binary_scale_source_obj)

    z_margin_math = nodes.new('ShaderNodeMath')
    z_margin_math.operation = 'MULTIPLY'
    z_margin_math.location = (-400, -700)
    # No field input at all - inputs[0] stays at its default 1.0, so the
    # output is exactly inputs[1]'s (possibly driver-overridden) value, a
    # plain constant added on top of the (per-frame-varying) radius below -
    # same "flat lift via a dummy MULTIPLY-by-1" trick as add_geo_nodes_z_lift.
    z_margin_math.inputs[0].default_value = 1.0
    z_margin_math.inputs[1].default_value = base_mesh_radius * z_margin
    if binary_scale_source_obj is not None:
        add_binary_scale_driver(z_margin_math.inputs[1], base_mesh_radius * z_margin, binary_scale_source_obj)

    z_total = nodes.new('ShaderNodeMath')
    z_total.operation = 'ADD'
    z_total.location = (-200, -500)

    # --- Uniform text scale, binaryScale-driven (the ONE place controlling
    # apparent world size - see the comment on string_to_curves_node above).
    # Also combined with "starLabelScale" (a second, independent multiplier
    # living on the same shared empty, user-adjustable in the sidebar - Ben:
    # "add a setting ... to scale the size of the M1 and M2 markers") - same
    # two-variable-driver pattern as rochelobeThickness (a per-object slider
    # combined with the shared binaryScale), just with BOTH variables here
    # read from the same binary_scale_source_obj instead of one from obj. ---
    text_scale_node = nodes.new('ShaderNodeCombineXYZ')
    text_scale_node.location = (0, -900)
    for i in range(3):
        text_scale_node.inputs[i].default_value = base_mesh_radius * text_scale
        if binary_scale_source_obj is not None:
            dr = text_scale_node.inputs[i].driver_add("default_value").driver
            var_scale = dr.variables.new()
            var_scale.name = "scale"
            var_scale.targets[0].id_type = 'OBJECT'
            var_scale.targets[0].id = binary_scale_source_obj
            var_scale.targets[0].data_path = "binaryScale"
            var_label_scale = dr.variables.new()
            var_label_scale.name = "label_scale"
            var_label_scale.targets[0].id_type = 'OBJECT'
            var_label_scale.targets[0].id = binary_scale_source_obj
            var_label_scale.targets[0].data_path = "starLabelScale"
            dr.expression = f"{base_mesh_radius * text_scale} * label_scale * scale"

    combine_translation = nodes.new('ShaderNodeCombineXYZ')
    combine_translation.location = (0, -400)

    transform_node = nodes.new('GeometryNodeTransform')
    transform_node.location = (1600, 0)
    # Fixed, non-driven rotation ("face the y direction") - a plain constant,
    # never changes per-frame or with binaryScale, so no driver needed:
    # rotating +90 deg about X turns the text's default front-facing normal
    # (+Z, lying flat) to face -Y instead - readable from the -Y-looking-
    # toward-+Y camera framing used throughout this project's test scripts.
    transform_node.inputs['Rotation'].default_value = (math.radians(90.0), 0.0, 0.0)

    links.new(frame_input_vector_node.outputs[0], scale_frame_vector_node.inputs[0])

    links.new(scale_frame_vector_node.outputs[0], dist_texture_node.inputs[1])
    links.new(dist_image_input.outputs[0], dist_texture_node.inputs[0])
    links.new(dist_texture_node.outputs[0], sep_dist.inputs[0])
    links.new(sep_dist.outputs[0], scale_dist_math.inputs[0])

    links.new(scale_frame_vector_node.outputs[0], radius_texture_node.inputs[1])
    links.new(radius_image_input.outputs[0], radius_texture_node.inputs[0])
    links.new(radius_texture_node.outputs[0], sep_radius.inputs[0])
    links.new(sep_radius.outputs[0], scale_radius_math.inputs[0])

    links.new(scale_radius_math.outputs[0], z_total.inputs[0])
    links.new(z_margin_math.outputs[0], z_total.inputs[1])

    links.new(scale_dist_math.outputs[0], x_total.inputs[0])
    links.new(x_offset_math.outputs[0], x_total.inputs[1])
    links.new(x_total.outputs[0], combine_translation.inputs[0])
    links.new(z_total.outputs[0], combine_translation.inputs[2])

    links.new(combine_translation.outputs[0], transform_node.inputs['Translation'])
    links.new(text_scale_node.outputs[0], transform_node.inputs['Scale'])
    links.new(set_material_node.outputs['Geometry'], transform_node.inputs['Geometry'])
    links.new(transform_node.outputs['Geometry'], output_node.inputs[0])

    return obj


# ######################################################
# ######################################################
# HELPER FUNCTIONS
# ######################################################
# ######################################################

# ######################################################
# Loading a texture into an image
# ######################################################
def load_texture(texture_path):
    '''Loads a texture into an image. If an image datablock with this exact
    path is already loaded in the current .blend file, FORCES A RELOAD from
    disk rather than silently reusing whatever pixel data it already has in
    memory - this matters a lot for a long-lived/reused .blend file (as
    opposed to a fresh session): during active development the underlying
    baked file on disk gets regenerated repeatedly (different resolution,
    different physics fixes, etc.) while keeping the SAME filename, and
    without this reload Blender would keep serving up whatever STALE pixel
    data it happened to cache the first time that path was ever loaded in
    this particular .blend file - producing exactly the kind of
    "geometry looks corrupted, but only in this old file, never in a fresh
    one" symptom that cost a lot of back-and-forth to track down (Ben's
    "example_style_outside sphere_of_star.blend" template, reused across
    many sessions spanning multiple Roche-lobe-potential-surface baking
    iterations - the zigzag/tangled Roche-lobe artifact was months-old,
    pre-fix R1/n_theta=24-era pixel data being fed into the CURRENT,
    correct geometry-nodes driver formulas).'''

    if texture_path:
        if texture_path in bpy.data.images:
            img = bpy.data.images[texture_path]
            img.reload()
            print("✓ Image reloaded (was already cached in this .blend) ", img)
        else:
            try:
                img = bpy.data.images.load(texture_path)
                # img.colorspace_settings.name = 'Non-Color'
                if hasattr(img, 'use_float'):
                    img.use_float = True
                print("✓ Image loaded ", img)
            except Exception as e:
                print(f"Warning: Could not load image: {e}")
                img = None
                return img
    return img