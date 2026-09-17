import bpy
import bmesh
import numpy as np
import math
import sys
from time import time


def delete_existing_object(ob_name):
    '''If an object named ob_name already exists, deletes it and purges any
    now-unused mesh/material/texture/image data-blocks it leaves behind. Call
    this before creating a same-named object, so re-running a creation operator
    (e.g. after pointing the addon at a different resolution/dataset) replaces
    the old object instead of leaving it behind as a stale duplicate under a
    Blender-auto-suffixed name (ob_name.001, .002, ...) - which is exactly what
    used to happen for spheres (make_sphere/make_outside_star_pie), unlike the
    pie-side meshes which already had this check.

    Deletes via the pure data-API bpy.data.objects.remove(), NOT
    bpy.ops.object.delete() (found via code review, not a user report): the
    operator silently returns {'CANCELLED'} - and leaves the object
    undeleted - for any object with hide_viewport=True, since
    Object.select_set(True) is itself a silent no-op on a hidden object
    (confirmed directly: ob.select_get() stays False right after calling
    it), leaving context.selected_objects empty for the operator to act on.
    This is now a real, reachable case: several objects this addon creates
    (the Roche potential surface, Roche lobe droplets, equipotential rings)
    have their own hide_viewport driven by a visibility-toggle property
    that now defaults to OFF (see
    [[tulips3d-roche-visibility-defaults-off]]) - rebuilding a binary a
    second time in the same session used to silently leave every one of
    those behind as a permanent, never-visible-again orphan. The data-API
    call has no dependency on selection, visibility, or the current mode at
    all, so it can't fail this way.'''
    if ob_name in bpy.data.objects:
        print("Deleting old object")
        bpy.data.objects.remove(bpy.data.objects[ob_name], do_unlink=True)

        for block in bpy.data.meshes:
            if block.users == 0:
                bpy.data.meshes.remove(block)
        for block in bpy.data.curves:
            if block.users == 0:
                bpy.data.curves.remove(block)
        for block in bpy.data.materials:
            if block.users == 0:
                bpy.data.materials.remove(block)
        for block in bpy.data.textures:
            if block.users == 0:
                bpy.data.textures.remove(block)
        for block in bpy.data.images:
            if block.users == 0:
                bpy.data.images.remove(block)


def make_star_and_rochelobe(ob_name, R, nr_R, nr_Th, \
                            phi_start = 0.0, phi_step=30.0, verbose_timing=False,\
                            rochelobe_x_sign=1.0, rochelobe_n_theta=24, rochelobe_n_phi=24):
    '''Make the geometry for a full star and its rochelobe. rochelobe_x_sign
    (see make_roche_lobe_curve) must be +1.0 for star 1, -1.0 for star 2 -
    getting this wrong points the Roche lobe's teardrop tip away from the
    companion instead of toward it.

    rochelobe_n_theta/rochelobe_n_phi MUST match the actual resolution the
    Roche-lobe shape texture was baked at (the dir_structure entry's
    "n_theta"/"n_phi", NOT a hardcoded guess) - a mismatch here was a real
    bug (Ben: "the two parts of the L1 equipotential do not always
    connect"): the two stars' tube tips are each positioned via a live,
    per-frame tangent-frame computation in geometry nodes that looks up
    NEIGHBOURING path points by index, using shape_n_theta/shape_n_phi
    (passed to add_geo_nodes_profile, read from the actual baked data) to
    figure out how many path points exist and where the loop wraps. If the
    MESH itself was built with a different (stale, hardcoded-default)
    n_theta - as it always was, since make_star_and_rochelobe never took an
    n_theta param and __init__.py's mesh-building always ran before the
    baked resolution was even read from the pickle - that neighbour lookup
    silently used the WRONG path length, most visibly wrong right at the
    ends of the path (the theta=0 tip, exactly at the L1 point each
    star's lobe is supposed to touch) - producing a visible gap instead of
    the two tips meeting exactly, especially unavoidable once the baked
    resolution (128, up from an original 24) diverged so far from the
    mesh's stale hardcoded 24.'''

    print("** Making the roche lobe")
    star_sphere = make_sphere(ob_name+"_star_sph", R)
    star_sphere.select_set(True)
    star_sphere["pie_type"] = "star_sph"
    # Ben: "add Shade Smooth to the star(s)" - on the base mesh, not via
    # bpy.ops.object.shade_smooth() (an operator with its own
    # context/selection poll dependency, the exact class of bug already
    # hit and fixed for the mass-transfer particle system - see
    # [[tulips3d-mass-transfer-particle-autosetup]]). mesh.shade_smooth()
    # is a pure data-API call with no such dependency, and setting it
    # here (on the pre-modifier base mesh) is enough - verified directly
    # that a plain Geometry Nodes Transform (this star's own modifier
    # only scales/positions it) preserves the base mesh's own per-face
    # use_smooth flag through to the evaluated/rendered result.
    star_sphere.data.shade_smooth()

    print("** Making the roche lobe")
    RL_sphere = make_roche_lobe_curve(ob_name+"_rochelobe_sph", n_theta=rochelobe_n_theta, \
                                       n_phi=rochelobe_n_phi, x_sign=rochelobe_x_sign)
    RL_sphere.select_set(True)
    RL_sphere["pie_type"] = "rochelobe_sph"

    return star_sphere, RL_sphere


def make_star_pie(ob_name, R, nr_R, nr_Th, texture_path, \
                    phi_start = 0.0, phi_step=30.0, verbose_timing=False):
    '''Make the geometry for a pie cut from the star'''

    print("MAKE STAR!!!!!")

    print("** Making an empty to parent to, name=", ob_name)
    bpy.ops.object.empty_add(type="PLAIN_AXES")
    empty = bpy.context.active_object
    empty.name = ob_name
    empty["pie_type"] = "empty"

    print("** Making bool cut!", phi_start, phi_step)
    bool_cut = make_star_pie_for_boolean(ob_name+"bool_cut", R, nr_R, \
                                        nr_Th, -0, -phi_step,)
    #nr_Th, -phi_start, -phi_step,)
    bool_cut["pie_type"] = "bool_cut"

    print("** Making the outer sphere")
    sphere = make_outside_star_pie(ob_name+"_outer_sph", R, bool_cut, texture_path, nr_R=nr_R)
    sphere.select_set(True)
    sphere["pie_type"] = "outer_sph"
    # Ben: "add Shade Smooth to the star(s)" - see make_star_and_rochelobe's
    # own comment for why mesh.shade_smooth() (pure data-API) instead of
    # bpy.ops.object.shade_smooth(). Only the outer_sph (the actual star
    # sphere) gets this - the "pie" wedge sides are a deliberate cutaway
    # diagram of internal structure, not meant to look like a smooth
    # sphere.
    sphere.data.shade_smooth()

    print("** Making side 1!")
    pie1 = make_pie_side(ob_name+"_pie1", R, nr_R, nr_Th, verbose_timing=verbose_timing)
    pie1.rotation_euler[2] = 0#phi_start
    pie1["pie_type"] = "pie"

    print("** Making side 2")
    pie2 = make_pie_side(ob_name+"_pie2", R, nr_R, nr_Th, verbose_timing=verbose_timing)
    pie2.rotation_euler[2] = 0 + phi_step #phi_start + phi_step
    pie2["pie_type"] = "pie"

    empty.select_set(True)
    bool_cut.select_set(True)
    pie1.select_set(True)
    pie2.select_set(True)
    sphere.select_set(True)
    # RL_sphere.select_set(True)
    bpy.context.view_layer.objects.active = empty
    bpy.ops.object.parent_set(type='OBJECT', keep_transform=False)
    bpy.ops.object.select_all(action='DESELECT')

    empty.rotation_euler[2] = phi_start

    # Set bool obj to invisible
    bool_cut.hide_viewport = True
    # 2. Hide in Render (The camera icon in the Outliner)
    bool_cut.hide_render = True
    # Optional: Also hide selection in viewport (greyed out)
    bool_cut.hide_select = True 

    return empty

# ######################################################
#
# ######################################################
def make_pie_side(ob_name, R, nr_R, nr_Th, verbose_timing=False):
    '''Make the geometry for one side of the pie cut'''

    mesh_name = "mesh_"+ob_name
    material_name="mat_"+ob_name

    R_mesh = R
    # nr_R = settings.mesh_r_nr_steps #50.
    R_step = R_mesh/nr_R
    R = np.arange(0., R_mesh, R_step) # Excludes R_mesh

    Th_max = np.pi
    # nr_Th = settings.mesh_th_nr_steps #10
    Th_step = Th_max/nr_Th
    Th = np.arange(0., Th_max+Th_step, Th_step) # Includes Th_max
    # Th = np.array([0+i/100*np.pi for i in range(101)])

    # MAKE THE MESH AND VERTS
    if verbose_timing: _ = time()
    verts, edges_radial, edges_th = [], [], []
    vert_col_radial_index, vert_col_th_index = [], []
    vert_index = 0
    vPh = 0.0

    for iTh, vTh in enumerate(Th):
        for iR, vR in enumerate(R):
            x = vR*np.sin(vTh)*np.sin(vPh)
            y = vR*np.sin(vTh)*np.cos(vPh)
            z = vR*np.cos(vTh)
            verts.append((x, y, z))
            # Save the radial index which we need later
            # to set the vertex colors
            vert_col_radial_index.append(iR)
            vert_col_th_index.append(iTh)

            if iR != 0 and iR != len(R):
                edges_radial.append( ( vert_index - 1, vert_index ) )
            if iTh != 0:
                edges_th.append( ( vert_index , vert_index - len(R)) )
            if iTh == len(Th):
                edges_th.append( ( vert_index , vert_index - len(R)) )
            vert_index +=1

    if verbose_timing: print("Timing, make pie, verts: ", time()-_)
    
    if ob_name in bpy.data.objects: # Object exists
        print("Deleting old object")
        bpy.ops.object.select_all(action='DESELECT')
        bpy.data.objects[ob_name].select_set(True)
        bpy.ops.object.delete()
            
        for block in bpy.data.meshes:
            if block.users == 0:
                bpy.data.meshes.remove(block)

        for block in bpy.data.materials:
            if block.users == 0:
                bpy.data.materials.remove(block)

        for block in bpy.data.textures:
            if block.users == 0:
                bpy.data.textures.remove(block)

        for block in bpy.data.images:
            if block.users == 0:
                bpy.data.images.remove(block)
     
    mesh = bpy.data.meshes.new(mesh_name)
    ob = bpy.data.objects.new(ob_name, mesh)

    # Add the verts to the mesh. [] and [] are
    # empty lists saying that we do not have 
    # edges and faces.
    if verbose_timing: _ = time()
    mesh.from_pydata(verts, edges_radial+edges_th, [])
    if verbose_timing: print("Timing, pie, from_pydata", time()-_)

    # Display name and update the mesh
    ob.show_name = False

    mesh.update()
    # Link the object to the collection to see
    # it in the 'Outliner'
    bpy.context.collection.objects.link(ob)

    # Fill_holes:
    if verbose_timing: _ = time()
    bpy.data.objects[ob_name].select_set(True) 
    bpy.context.view_layer.objects.active = bpy.data.objects[ob_name]
    # Go to edit mode
    bpy.ops.object.editmode_toggle()
    # Fill holes to generate faces
    bpy.ops.mesh.select_all(action='SELECT')
    #bpy.ops.mesh.edge_face_add()

    bpy.ops.mesh.fill_holes()
    #bpy.ops.object.mesh.fill_grid(span=1)
    #bpy.ops.object.mesh.fill()

    remove_doubles = True # This will mess up my link to the colors for the vert col.
    if remove_doubles:
        bpy.ops.mesh.remove_doubles()
    
    bpy.ops.object.editmode_toggle()
    if verbose_timing: print("Timing, pie, filling holes etc", time()-_)

    return ob


# ######################################################
# Make Sphere for star and roche lobe
# ######################################################
def make_sphere(ob_name, R):
    delete_existing_object(ob_name)

    # 1. Create a UV Sphere
    bpy.ops.mesh.primitive_uv_sphere_add(
        radius=R,
        location=(0, 0, 0),
        segments=32,
        ring_count=16
    )
    sphere = bpy.context.active_object
    sphere.name = ob_name

    # 2. Shade the sphere smooth
    bpy.ops.object.shade_smooth()

    return sphere


# ######################################################
# Make Ring for roche lobe (replaces the transparent sphere)
# ######################################################
def make_ring(ob_name, R, tube_ratio=0.06):
    '''Roche lobe stand-in shape: a solid ring (torus), flat in the object's
    XY plane, major_radius=R (same base radius the sphere used to use, so the
    existing geometry-nodes uniform Scale/Translation pipeline in
    add_geo_nodes_profile needs no changes - it just resizes/repositions
    whatever mesh is here) and a thin tube (minor_radius=R*tube_ratio) so it
    reads as a ring rather than a fat donut. Blender's torus primitive is
    already built flat in XY by default, so from a +/-Z (top-down) view it
    shows as a clean circle - the point of this shape, per Ben: the old
    transparent sphere always looked like a blob/disc from every angle, never
    legible as "the Roche lobe" specifically.'''
    delete_existing_object(ob_name)

    bpy.ops.mesh.primitive_torus_add(
        major_radius=R,
        minor_radius=R * tube_ratio,
        major_segments=48,
        minor_segments=12,
        location=(0, 0, 0)
    )
    ring = bpy.context.active_object
    ring.name = ob_name

    bpy.ops.object.shade_smooth()

    return ring


# ######################################################
# Make a physically-shaped Roche lobe mesh (equipotential surface)
# ######################################################
def make_roche_potential_surface_mesh(ob_name, x_range, y_range, n_x=48, n_y=48):
    '''Prototype: builds a flat rectangular grid mesh for the full Roche
    potential "landscape" - a literal height-field surface plot of the
    potential itself (Ben's reference: a 3D wireframe mountain-with-a-saddle
    plot, as opposed to make_roche_lobe_curve's single equipotential
    contour). Rest position is exactly (x, y, 0) in dimensionless
    (separation-unit) coordinates, x in x_range and y in y_range - the SAME
    domain DataPrepTulips3D.roche_lobe.roche_potential_surface_grid was
    evaluated over, so the mesh and the baked height texture line up
    directly. Unlike make_roche_lobe_curve's tube (which needs stored
    PathTheta/PathSide/etc. attributes because its rest position gets a
    small ribbon offset baked in), this is a plain open grid with no such
    offset - add_geo_nodes_potential_surface can derive each vertex's grid
    (u,v) directly from its rest X/Y position via simple linear remapping,
    no stored attributes needed at all.

    Not closed/wrapped in either direction (a simple bounded grid, unlike
    the Roche lobe curve's closed loop) - built with n_x*n_y vertices,
    (n_x-1)*(n_y-1) quad faces.'''
    delete_existing_object(ob_name)

    xs = [x_range[0] + (x_range[1]-x_range[0]) * i / (n_x - 1) for i in range(n_x)]
    ys = [y_range[0] + (y_range[1]-y_range[0]) * j / (n_y - 1) for j in range(n_y)]

    verts = []
    for y in ys:
        for x in xs:
            verts.append((x, y, 0.0))

    def vidx(i, j):
        return j * n_x + i

    faces = []
    for j in range(n_y - 1):
        for i in range(n_x - 1):
            faces.append((vidx(i, j), vidx(i+1, j), vidx(i+1, j+1), vidx(i, j+1)))

    mesh = bpy.data.meshes.new(ob_name + "_mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()

    bpy.ops.object.select_all(action='DESELECT')
    ob = bpy.data.objects.new(ob_name, mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)

    bpy.ops.object.shade_smooth()

    return ob


def make_equipotential_ring_mesh(ob_name, n_theta=48):
    '''Builds a plain closed loop of n_theta vertices (edges only, no
    faces) for the L2/L3 "outer" equipotential rings (see
    DataPrepTulips3D.roche_lobe.equipotential_boundary_xy). Rest position
    doesn't matter (all vertices start at the origin) - unlike
    make_roche_potential_surface_mesh (which derives each vertex's texture
    coordinate from its own rest X/Y position) or make_roche_lobe_curve
    (which needs a stored PathTheta attribute), this ring's actual (x,y)
    shape is baked directly per point per frame (the merged L2/L3 shape
    isn't a simple radius-from-a-fixed-center function of angle, so there's
    no "theta" to encode in the rest position at all) - each vertex instead
    just needs to know its own INDEX (0..n_theta-1) to look up its (x,y) in
    the baked texture, which geometry nodes' built-in Index field already
    provides for free.

    A Wireframe modifier (add_wireframe_modifier) turns these bare edges
    into actual renderable tube geometry, same as the potential surface.'''
    delete_existing_object(ob_name)

    verts = [(0., 0., 0.) for _ in range(n_theta)]
    edges = [(i, (i+1) % n_theta) for i in range(n_theta)]

    mesh = bpy.data.meshes.new(ob_name + "_mesh")
    mesh.from_pydata(verts, edges, [])
    mesh.update()

    bpy.ops.object.select_all(action='DESELECT')
    ob = bpy.data.objects.new(ob_name, mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)

    return ob


def make_particle_pool_mesh(ob_name, n_particles):
    '''Bare point cloud (n_particles vertices, no edges/faces) for the
    mass-transfer-stream particle pool (see
    DataPrepTulips3D.mass_transfer_particles.bake_particle_pool). Same
    "rest position doesn't matter, each vertex just needs its own INDEX"
    pattern as make_equipotential_ring_mesh - here the index picks which
    COLUMN of the baked (n_particles, n_local_steps+1, 4) trajectory image
    this point samples (add_geo_nodes_particle_pool), not a ring angle.
    add_geo_nodes_particle_pool itself instances a small sphere on each
    point (via Instance on Points) and deletes points that are currently
    dead (captured/escaped) or beyond the live mdot-scaled visible count -
    so this bare mesh is never rendered directly.'''
    delete_existing_object(ob_name)

    verts = [(0., 0., 0.) for _ in range(n_particles)]

    mesh = bpy.data.meshes.new(ob_name + "_mesh")
    mesh.from_pydata(verts, [], [])
    mesh.update()

    bpy.ops.object.select_all(action='DESELECT')
    ob = bpy.data.objects.new(ob_name, mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)

    return ob


def make_donor_accretor_line(ob_name):
    '''A real Blender Curve object with a genuine 2-point BEZIER spline -
    Ben: "add ... a BezierCurve that is straight and has one endpoint
    fixed on star1 and the other endpoint on star2 ... I want a bezier
    curve, because I want to make it into a Force Field using Curve
    Guide. That is not possible like this because the line is generated
    by geometry nodes and has no vertices that make the start and end
    point of the Curve Guide" - Curve Guide (like Follow Path and other
    curve-consuming physics/constraints) reads the curve object's own
    BASE spline/point data directly, never a Geometry Nodes modifier's
    evaluated output - so (unlike every other object in this addon) this
    one is positioned via ordinary property DRIVERS directly on
    point.co/handle_left/handle_right instead, added separately by
    generate_nodes.add_donor_accretor_line_drivers - this function only
    builds the REST shape those drivers will immediately override.

    Both points get handle_left_type/handle_right_type='FREE' (fully
    manual) - Blender's other handle types (AUTO/VECTOR/ALIGNED) try to
    auto-recompute handle positions from neighbouring geometry, which is
    only guaranteed to happen through certain interactive edit-mode
    operators, NOT automatically on every depsgraph evaluation just
    because a driver changed point.co - FREE guarantees Blender never
    overrides whatever handle positions the drivers compute. Rest
    positions ((-1,0,0)/(1,0,0), handles collapsed onto their own point)
    are placeholders only, immediately overridden once
    add_donor_accretor_line_drivers's own drivers evaluate.'''
    delete_existing_object(ob_name)

    curve_data = bpy.data.curves.new(ob_name + "_curve", type='CURVE')
    curve_data.dimensions = '3D'
    # Ben, after the first driver fix: "when I make it into a force field
    # and a curve guide, the min distance does not work and particles do
    # not follow the curve." Root-caused via direct headless comparison
    # against a hand-built replica curve: `use_path` defaults to False on
    # a freshly-created Curve datablock, and a GUIDE force field's push
    # DIRECTION is only correct (donor->accretor, along the curve) when
    # `use_path=True` - verified directly (isolated Newtonian-particle
    # sim, same curve data, only this flag flipped): with it False the
    # particle accelerates in the WRONG (-X, away from the accretor)
    # direction; with it True the same particle correctly progresses
    # toward the accretor every frame. This has nothing to do with
    # "Follow Path" curve animation (this object is never used that way)
    # - it's simply a real prerequisite for Curve Guide's own path-
    # sampling to behave correctly, undocumented in the UI.
    curve_data.use_path = True

    spline = curve_data.splines.new('BEZIER')
    spline.bezier_points.add(1)  # splines.new already gives 1 point -> 2 total

    for i, x in enumerate((-1.0, 1.0)):
        p = spline.bezier_points[i]
        p.handle_left_type = 'FREE'
        p.handle_right_type = 'FREE'
        p.co = (x, 0.0, 0.0)
        p.handle_left = (x, 0.0, 0.0)
        p.handle_right = (x, 0.0, 0.0)

    bpy.ops.object.select_all(action='DESELECT')
    ob = bpy.data.objects.new(ob_name, curve_data)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)

    return ob


def make_roche_lobe_curve(ob_name, n_theta=24, n_phi=24, x_sign=1.0, n_tube_sides=8):
    '''Builds the Roche lobe as a thin closed TUBE tracing just the
    equatorial (Z=0, i.e. orbital-plane) cross-section of the equipotential
    surface - not the full 3D teardrop make_roche_lobe_mesh builds (Ben:
    "only show the rochelobes as a curve in the xy plane and not as full
    droplets"; then: "give the curve of the rochelobe a thickness. Make it
    spherical when you cut orthogonal to the curve"), matching how the
    reference visualizer (github.com/seanseungbeomlee/MESA-Visualizer) plots
    a 2D contour, not a solid 3D shape, but rendered as a proper round tube
    rather than a flat line so it has a genuine circular cross-section.

    The orbital plane cross-section corresponds to phi=0 and phi=pi exactly
    (dz = sin(theta)*sin(phi) = 0 at those two phi values) - i.e. two
    specific COLUMNS of the SAME (theta x phi) texture already baked for
    the full-3D mesh (phi_idx=0 and phi_idx=n_phi//2, requires n_phi even).
    No DataPrepTulips3D changes needed - add_geo_nodes_profile's shape mode
    just samples those two fixed columns instead of deriving phi from
    position.

    x_sign flips the companion-direction (+X) convention for this star:
    roche_lobe_radius_grid always assumes "the companion sits at local
    +X", but in the shared binary frame star 1 sits at -X and star 2 at +X
    (see add_geo_nodes_profile's distance_sign) - so star 1's own lobe
    (whose companion, star 2, really is on the +X side) needs no mirroring
    (x_sign=1.0), while star 2's own lobe (whose companion, star 1, is on
    the -X side) needs its local +X flipped to point at global -X
    (x_sign=-1.0). Getting this backwards points the lobe's teardrop tip
    away from the companion instead of toward it.

    This is a genuine tube (not the flat 2-point ribbon an earlier version
    used): n_tube_sides vertices form a small circle around each of n_path
    ("ring") points along the centerline path. Since the centerline always
    lies in the Z=0 plane (even though its shape deforms per frame as the
    lobe grows/shrinks), the tube's local orientation frame at each ring
    is: tangent (along the path, computed LIVE per frame in geometry nodes
    from the two neighbouring rings' current deformed positions, since the
    tangent direction itself changes as the shape deforms - a fixed
    rest-configuration tangent would visibly skew once animated), an
    in-plane normal (perpendicular to that tangent, still within the Z=0
    plane), and global Z itself (always valid as the second cross-section
    axis, since the tangent is always in-plane by construction). See
    add_geo_nodes_profile's curve-mode deformation for that live tangent
    computation (GeometryNodeSampleIndex to fetch neighbouring rings'
    positions).

    Stores five custom point attributes read by that deformation:
    "RochelobeRestDir" (Vector, the unit XY-plane centerline direction for
    this vertex's ring, Z=0, shared by all n_tube_sides vertices in that
    ring - what the sampled per-frame radius scales), "PathTheta" (float,
    0..pi) and "PathSide" (float, +1 for the phi=0 half of the loop, -1 for
    phi=pi) - select which texture column/row to sample - "PathIndex"
    (float, 0..n_path-1, which ring along the closed loop - used to look up
    neighbouring rings' positions) and "TubeAngle" (float, 0..2pi, this
    vertex's own angular position around its ring's circular
    cross-section).'''
    delete_existing_object(ob_name)

    theta_vals = [math.pi * i / (n_theta - 1) for i in range(n_theta)]

    # Closed loop: theta 0->pi on the phi=0 side (PathSide=+1), then
    # theta pi->0 on the phi=pi side (PathSide=-1) - skipping the two poles
    # on the return trip since they're already included going out (both
    # sides meet at the same physical point there).
    path = []  # each entry: (theta, side)
    for i in range(n_theta):
        path.append((theta_vals[i], 1.0))
    for i in range(n_theta - 2, 0, -1):
        path.append((theta_vals[i], -1.0))
    n_path = len(path)  # 2*n_theta - 2

    verts = []
    rest_dirs = []
    path_thetas = []
    path_sides = []
    path_indices = []
    tube_angles = []
    for path_i, (theta, side) in enumerate(path):
        rest_dir = (x_sign * math.cos(theta), side * math.sin(theta), 0.0)
        for tube_j in range(n_tube_sides):
            angle = 2. * math.pi * tube_j / n_tube_sides
            # Rest-state preview only (geometry nodes overrides this at
            # runtime with a live-computed tangent frame) - just place the
            # tube vertices directly on the centerline here, a degenerate
            # flat starting state.
            verts.append(rest_dir)
            rest_dirs.append(rest_dir)
            path_thetas.append(theta)
            path_sides.append(side)
            path_indices.append(float(path_i))
            tube_angles.append(angle)

    def vidx(path_i, tube_j):
        return (path_i % n_path) * n_tube_sides + (tube_j % n_tube_sides)

    faces = []
    for path_i in range(n_path):
        for tube_j in range(n_tube_sides):
            a = vidx(path_i, tube_j)
            b = vidx(path_i, tube_j + 1)
            c = vidx(path_i + 1, tube_j + 1)
            d = vidx(path_i + 1, tube_j)
            faces.append((a, b, c, d))

    mesh = bpy.data.meshes.new(ob_name + "_mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()

    attr_rest_dir = mesh.attributes.new(name="RochelobeRestDir", type='FLOAT_VECTOR', domain='POINT')
    attr_theta = mesh.attributes.new(name="PathTheta", type='FLOAT', domain='POINT')
    attr_side = mesh.attributes.new(name="PathSide", type='FLOAT', domain='POINT')
    attr_path_index = mesh.attributes.new(name="PathIndex", type='FLOAT', domain='POINT')
    attr_tube_angle = mesh.attributes.new(name="TubeAngle", type='FLOAT', domain='POINT')
    for i in range(len(verts)):
        attr_rest_dir.data[i].vector = rest_dirs[i]
        attr_theta.data[i].value = path_thetas[i]
        attr_side.data[i].value = path_sides[i]
        attr_path_index.data[i].value = path_indices[i]
        attr_tube_angle.data[i].value = tube_angles[i]

    bpy.ops.object.select_all(action='DESELECT')
    ob = bpy.data.objects.new(ob_name, mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)

    bpy.ops.object.shade_smooth()

    return ob


def make_roche_lobe_mesh(ob_name, n_theta=24, n_phi=24):
    '''Builds the base mesh for a *physically-accurate* Roche lobe (replacing
    the make_ring() stand-in): an explicit (theta x phi) vertex grid at rest
    radius 1.0, where each vertex's rest position IS its own direction unit
    vector - theta is the polar angle from the local +X axis (the direction
    toward the companion star) in [0, pi], phi is the azimuthal angle about
    that axis in [0, 2pi). This grid must exactly match the one
    DataPrepTulips3D.roche_lobe.roche_lobe_radius_grid() used to compute the
    baked per-frame radius texture (same n_theta/n_phi, same linspace
    conventions, same +X-is-toward-companion convention) - the geometry
    nodes deformation (add_geo_nodes_rochelobe) re-derives each vertex's own
    (theta, phi) from this rest position via math nodes (arccos/atan2) and
    samples the texture at that same location, then rescales the vertex
    along this same rest direction by the sampled radius. Because rest
    radius is exactly 1.0, "rest direction" and "rest position" are the same
    vector - no separate normalize step is needed downstream.

    Built directly via mesh.from_pydata (not bpy.ops.mesh.primitive_uv_sphere_add)
    so the vertex ordering/topology is fully explicit and provably matches
    the Python-side grid, rather than relying on Blender's own UV-sphere
    vertex ordering convention. theta=0 and theta=pi are pole rings (every
    phi maps to the same physical point, same degenerate-quad-at-the-poles
    handling a standard UV sphere already relies on - Blender renders these
    fine, they just collapse visually into triangles).'''
    delete_existing_object(ob_name)

    theta_vals = [math.pi * i / (n_theta - 1) for i in range(n_theta)]
    phi_vals = [2. * math.pi * j / n_phi for j in range(n_phi)]

    verts = []
    for theta in theta_vals:
        for phi in phi_vals:
            x = math.cos(theta)
            y = math.sin(theta) * math.cos(phi)
            z = math.sin(theta) * math.sin(phi)
            verts.append((x, y, z))

    def vidx(i, j):
        return i * n_phi + (j % n_phi)

    faces = []
    for i in range(n_theta - 1):
        for j in range(n_phi):
            faces.append((vidx(i, j), vidx(i, j+1), vidx(i+1, j+1), vidx(i+1, j)))

    mesh = bpy.data.meshes.new(ob_name + "_mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()

    bpy.ops.object.select_all(action='DESELECT')
    ob = bpy.data.objects.new(ob_name, mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)

    bpy.ops.object.shade_smooth()

    return ob


# ######################################################
# Rotation-rate arrow above a star (Ben: "visualise the rotation of the
# stars by showing the rotation vector above them... make the arrow longer
# if the rotation is faster")
# ######################################################
def make_rotation_arrow_mesh(ob_name, shaft_radius=0.12, head_radius=0.28, \
                            head_length_frac=0.3, n_sides=12):
    '''Builds a REST-shape arrow along the local +Z axis, from z=0 (base,
    positioned at the star's own surface by the geometry-nodes deformation)
    to z=1 (tip) - a plain cylinder shaft (0 to 1-head_length_frac) capped
    by a cone head (1-head_length_frac to 1, tapering to a point). This
    arrow's rest length is exactly 1.0 so a plain Transform Scale-Z
    directly encodes "how fast is this star rotating
    right now" (see generate_nodes.add_geo_nodes_rotation_arrow) - Scale-X/
    Scale-Y instead set a fixed visual thickness, independent of that
    per-frame length.

    The rotation AXIS itself is not something MESA's 1D shellular-rotation
    model tracks in 3D (it assumes rigid rotation about a single symmetry
    axis, not an orientation) - by project convention this axis is taken to
    be the vertical Z axis (perpendicular to the orbital plane, the natural
    choice for a tidally-locked/synchronized binary, where the spin axis
    and orbital axis coincide), matching every other "above the star"
    object here (M1/M2 labels, frame display) already using +Z as "up".'''
    delete_existing_object(ob_name)

    shaft_top = 1.0 - head_length_frac

    verts = []
    # Base ring (z=0) and shaft-top ring (z=shaft_top), both at shaft_radius
    for z in (0.0, shaft_top):
        for j in range(n_sides):
            angle = 2. * math.pi * j / n_sides
            verts.append((shaft_radius * math.cos(angle), shaft_radius * math.sin(angle), z))
    # Head base ring (z=shaft_top), at head_radius - a separate ring at the
    # SAME height as the shaft top, so the shaft-to-head transition is a flat
    # flared step (an arrowhead "shoulder"), not a smooth taper.
    for j in range(n_sides):
        angle = 2. * math.pi * j / n_sides
        verts.append((head_radius * math.cos(angle), head_radius * math.sin(angle), shaft_top))
    # Tip (single vertex, z=1)
    tip_index = len(verts)
    verts.append((0.0, 0.0, 1.0))

    def ring_idx(ring, j):
        return ring * n_sides + (j % n_sides)

    faces = []
    # Shaft wall (ring 0 -> ring 1)
    for j in range(n_sides):
        a, b = ring_idx(0, j), ring_idx(0, j + 1)
        c, d = ring_idx(1, j + 1), ring_idx(1, j)
        faces.append((a, b, c, d))
    # Base cap (ring 0), fan from the center - approximated with a simple
    # n-gon face (Blender ngons render fine for a small regular polygon).
    faces.append(tuple(ring_idx(0, j) for j in reversed(range(n_sides))))
    # Head shoulder (flat annulus between shaft-top ring 1 and head-base ring 2)
    for j in range(n_sides):
        a, b = ring_idx(1, j), ring_idx(1, j + 1)
        c, d = ring_idx(2, j + 1), ring_idx(2, j)
        faces.append((a, b, c, d))
    # Cone (head-base ring 2 -> tip)
    for j in range(n_sides):
        a, b = ring_idx(2, j), ring_idx(2, j + 1)
        faces.append((a, b, tip_index))

    mesh = bpy.data.meshes.new(ob_name + "_mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()

    bpy.ops.object.select_all(action='DESELECT')
    ob = bpy.data.objects.new(ob_name, mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)

    bpy.ops.object.shade_smooth()

    return ob


# ######################################################
# Make star outside
# ######################################################
# Usage:
# make_outside_star_pie("MyStarPie", 1.0, bpy.data.objects["PieShape"], "MyTexture.png")
# Usage Example:
# make_outside_star_pie("MyCutSphere", 1.0, bpy.data.objects["MyPieObject"])
# Usage Example:
# make_outside_star_pie("MyCutSphere", 1.0, bpy.data.objects["MyPieObject"])
def make_outside_star_pie(ob_name, R, pie_for_boolean, \
                        texture_path, material_name="outer_shell_mat", nr_R=40):
    delete_existing_object(ob_name)

    # 1. Create a UV Sphere
    bpy.ops.mesh.primitive_uv_sphere_add(
        radius=R,
        location=(0, 0, 0),
        segments=32,
        ring_count=16
    )
    sphere = bpy.context.active_object
    sphere.name = ob_name

    # 2. Shade the sphere smooth
    bpy.ops.object.shade_smooth()

    # 3. Add a Boolean Modifier
    if pie_for_boolean:
        bool_mod = sphere.modifiers.new(name="Boolean", type='BOOLEAN')
        bool_mod.operation = 'INTERSECT'  # Options: 'INTERSECT', 'UNION', 'DIFFERENCE'
        bool_mod.object = pie_for_boolean
    else:
        print("Warning: Boolean object 'YourBooleanObject' not found!")

    # 4. Add a Texture (using Node-based Material)
    # Create a new material
    if False:
        material = bpy.data.materials.new(name=ob_name+"_mat")
        material.use_nodes = True
        sphere.data.materials.append(material)

        # Get the principled BSDF node
        nodes = material.node_tree.nodes
        links = material.node_tree.links

        # Clear default nodes
        nodes.clear()

        # Create new nodes
        bsdf = nodes.new(type='ShaderNodeBsdfPrincipled')
        output = nodes.new(type='ShaderNodeOutputMaterial')

        # Connect them
        links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])

        # Add a texture (Image Texture example)
        texture_node = nodes.new(type='ShaderNodeTexImage')
        texture_node.image = bpy.data.images.get(texture_path)  # Replace with your image

        # Connect texture to base color
        links.new(texture_node.outputs['Color'], bsdf.inputs['Base Color'])

        # Optional: Add UV mapping for the texture
        uv_map = nodes.new(type='ShaderNodeTexCoord')
        links.new(uv_map.outputs['UV'], texture_node.inputs['Vector'])



    bpy.context.view_layer.objects.active = sphere
    bpy.ops.object.modifier_apply(modifier=bool_mod.name)

    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')

    # pie_for_boolean's own radial mesh only reaches out to R - R/nr_R (its
    # outermost ring; make_star_pie_for_boolean builds it via np.arange(0, R,
    # R/nr_R), which excludes the R endpoint) - not all the way to R itself. A
    # fixed threshold_radius = R*0.985 only keeps any vertices when
    # R - R/nr_R > R*0.985, i.e. nr_R > ~67; at the nr_R=40 this addon's own
    # prepped data uses, the wedge's outermost ring (9.75 at R=10) already falls
    # below 0.985*R (9.85), so *every* vertex from the boolean intersection gets
    # deleted here, leaving an empty, invisible mesh. Scale the margin with the
    # mesh's own radial step instead of a fixed fraction of R, so this works at
    # any nr_R: keep the outermost ring, drop the one before it.
    threshold_radius = R - 1.5 * (R / nr_R)

    # Access the mesh data
    mesh = sphere.data
    # bmesh = None

    bm = bmesh.from_edit_mesh(mesh)
    
    # Iterate through vertices and mark for deletion
    verts_to_delete = []
    for v in bm.verts:
        # Calculate distance from world origin (0,0,0)
        # Note: If sphere moved, use v.co transformed by matrix_world
        dist = math.sqrt(v.co.x**2 + v.co.y**2 + v.co.z**2)
        
        if dist < threshold_radius:
        # if dist != R:
            v.select = True
            verts_to_delete.append(v)
            
    # Delete selected vertices
    if verts_to_delete:
        bmesh.ops.delete(bm, geom=verts_to_delete, context='VERTS')
        bmesh.update_edit_mesh(mesh)
        print(f"Deleted {len(verts_to_delete)} inner vertices.")
    else:
        print("No vertices found within the threshold radius.")

    # Create vertex colors
    bpy.ops.object.mode_set(mode='OBJECT')

    # Applying the boolean modifier leaves a phantom, empty ("None") material
    # slot at index 0 on the result even though neither input object (this
    # sphere or pie_for_boolean) ever had any materials - and every face's
    # material_index still defaults to 0. If left as-is, the caller's later
    # sphere.data.materials.append(...) lands in slot 1, which no face
    # references, so the intended material never actually renders on this
    # object. Clear it so the appended material correctly becomes slot 0.
    sphere.data.materials.clear()

    return sphere

# ######################################################
# Make star pie for boolean cut out
# ######################################################
def make_star_pie_for_boolean(ob_name, R, nr_R, nr_Th, phi_start, phi_end, verbose_timing=False):#, \settings, 
                  # material_name = 'mat_vertex_colors'):
    # ob_name = settings.ob_name
    mesh_name = "mesh_"+ob_name
    material_name="mat_"+ob_name

    R_mesh = R#10.
    R_step = 10./nr_R
    R = np.arange(0., R_mesh, R_step) # Excludes R_mesh

    Th_max = np.pi
    Th_step = Th_max/nr_Th
    Th = np.arange(0., Th_max+Th_step, Th_step) # Includes Th_max

    nrPh = 50
    # pie_fraction = 8
    
    Ph = np.array([phi_start+i/nrPh*phi_end for i in range(nrPh+1)])

    # MAKE THE MESH AND VERTS
    if verbose_timing: _ = time()
    verts, edges_radial, edges_th = [], [], []
    vert_col_radial_index = []
    vert_index = 0
    for iPh, vPh in enumerate(Ph):
        for iTh, vTh in enumerate(Th):
            for iR, vR in enumerate(R):
                if (vPh == Ph[0]) or (vPh == Ph[-1]):
                    x = vR*np.sin(vTh)*np.sin(vPh)
                    y = vR*np.sin(vTh)*np.cos(vPh)
                    z = vR*np.cos(vTh)
                    verts.append((x, y, z))
                    # Save the radial index which we need later
                    # to set the vertex colors
                    vert_col_radial_index.append(iR)

                    if iR != 0 and iR != len(R):
                        edges_radial.append( ( vert_index - 1, vert_index ) )
                    if iTh != 0:
                        edges_th.append( ( vert_index , vert_index - len(R)) )
                    if iTh == len(Th):
                        edges_th.append( ( vert_index , vert_index - len(R)) )
                    vert_index +=1

    for iPh, vPh in enumerate(Ph):
        for iTh, vTh in enumerate(Th):
            vR = R[-1]
            x = vR*np.sin(vTh)*np.sin(vPh)
            y = vR*np.sin(vTh)*np.cos(vPh)
            z = vR*np.cos(vTh)

            verts.append((x, y, z))
            # Save the radial index which we need later
            # to set the vertex colors
            # Since it is on the max radius, set it to the
            # last index
            vert_col_radial_index.append(-1)

            if iTh != len(Th):
                edges_th.append( ( vert_index-1 , vert_index) )
            if iPh != 0:
                edges_th.append( ( vert_index , vert_index - len(Th)) )
            vert_index +=1
            # This way of doing leaves some double vertices at R=max and Ph=max. 
            # But later we remove duplicates after creating edges and faces. This way
            # Blender fixes things.
    if verbose_timing: print("Timing, make pie, verts: ", time()-_)
    
    if ob_name in bpy.data.objects: # Object exists
        print("Deleting old object")
        bpy.ops.object.select_all(action='DESELECT')
        bpy.data.objects[ob_name].select_set(True)
        bpy.ops.object.delete()
            
        for block in bpy.data.meshes:
            if block.users == 0:
                bpy.data.meshes.remove(block)

        for block in bpy.data.materials:
            if block.users == 0:
                bpy.data.materials.remove(block)

        for block in bpy.data.textures:
            if block.users == 0:
                bpy.data.textures.remove(block)

        for block in bpy.data.images:
            if block.users == 0:
                bpy.data.images.remove(block)
     
    mesh = bpy.data.meshes.new(mesh_name)
    ob = bpy.data.objects.new(ob_name, mesh)
    # Add the verts to the mesh. [] and [] are
    # empty lists saying that we do not have 
    # edges and faces.
    if verbose_timing: _ = time()
    mesh.from_pydata(verts, edges_radial+edges_th, [])
    if verbose_timing: print("Timing, pie, from_pydata", time()-_)

    # # Display name and update the mesh
    ob.show_name = False

    mesh.update()
    # Link the object to the collection to see
    # it in the 'Outliner'
    bpy.context.collection.objects.link(ob)

    # Fill_holes:
    if verbose_timing: _ = time()
    bpy.data.objects[ob_name].select_set(True) # Or: bpy.context.view_layer.objects.active = ob
    bpy.context.view_layer.objects.active = bpy.data.objects[ob_name]
    # Go to edit mode
    bpy.ops.object.editmode_toggle()
    # Fill holes to generate faces
    bpy.ops.mesh.select_all(action='SELECT')

    bpy.ops.mesh.fill_holes()

    remove_doubles = True # This will mess up my link to the colors for the vert col.
    if remove_doubles:
        bpy.ops.mesh.remove_doubles()
    
    bpy.ops.object.editmode_toggle()
    if verbose_timing: print("Timing, pie, filling holes etc", time()-_)


    return ob