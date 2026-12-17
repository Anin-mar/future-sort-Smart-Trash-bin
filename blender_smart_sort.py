import bpy
import json
import math
import os
from mathutils import Vector

# ============================================================
# FUTURESORT | Premium Smart Waste Sorting Station
# Blender 4.x / 5.x
# ============================================================

# -------------------------- CONFIG ---------------------------
blend_dir = bpy.path.abspath("//")
json_path = os.path.join(blend_dir, "sort_plan.json") if blend_dir else ""

SAMPLE_PLAN = [
    {"item": "banana_peel_01.jpg", "label": "organic", "confidence": 0.96, "bin": "LEFT"},
    {"item": "plastic_bottle_02.jpg", "label": "non_organic", "confidence": 0.91, "bin": "RIGHT"},
    {"item": "greasy_box_03.jpg", "label": "contaminated", "confidence": 0.58, "bin": "REJECT"},
    {"item": "apple_core_04.jpg", "label": "organic", "confidence": 0.94, "bin": "LEFT"},
    {"item": "soda_can_05.jpg", "label": "non_organic", "confidence": 0.89, "bin": "RIGHT"},
]

if json_path and os.path.exists(json_path):
    with open(json_path, "r", encoding="utf-8") as f:
        sort_plan = json.load(f)
    print(f"Loaded {len(sort_plan)} items from {json_path}")
else:
    sort_plan = SAMPLE_PLAN
    print("sort_plan.json not found — running with SAMPLE_PLAN data.")

FRAMES_PER_ITEM = 40
DROP_START_Z = 2.80
SCAN_Z = 1.72
BIN_BOTTOM_Z = 0.42

# ----------------------- COLOR PALETTE -----------------------
COLORS = {
    "body": (0.025, 0.045, 0.065, 1),
    "body_light": (0.075, 0.11, 0.14, 1),
    "ceramic": (0.72, 0.82, 0.84, 1),
    "glass": (0.18, 0.34, 0.38, 1),
    "metal": (0.32, 0.43, 0.48, 1),
    "cyan": (0.05, 0.88, 1.0, 1),
    "organic": (0.18, 0.88, 0.43, 1),
    "non_organic": (0.12, 0.48, 1.0, 1),
    "contaminated": (1.0, 0.19, 0.16, 1),
}

# ---------------------- GENERAL HELPERS ----------------------
def material(name, color, metallic=0.0, roughness=0.35,
             emission=0.0, alpha=1.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = color
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")

    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Alpha"].default_value = alpha

        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = color
            bsdf.inputs["Emission Strength"].default_value = emission
        elif "Emission" in bsdf.inputs:
            bsdf.inputs["Emission"].default_value = color
            bsdf.inputs["Emission Strength"].default_value = emission

    if alpha < 1:
        try:
            mat.surface_render_method = 'DITHERED'
        except Exception:
            try:
                mat.blend_method = 'BLEND'
            except Exception:
                pass

    return mat


def bevel(obj, width=0.06, segments=4):
    mod = obj.modifiers.new("Precision_Rounded_Edges", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.profile = 0.5

    obj.modifiers.new("Weighted_Surface_Normals", "WEIGHTED_NORMAL")
    return obj


def cube(name, location, scale, mat, radius=0.05):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale

    bpy.ops.object.transform_apply(
        location=False,
        rotation=False,
        scale=True
    )

    if mat:
        obj.data.materials.append(mat)

    if radius:
        bevel(obj, min(radius, min(scale) * 0.45), 5)

    return obj


def cylinder(name, location, radius, depth, mat, vertices=48,
             rotation=(0, 0, 0), bevel_width=0.025):

    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=depth,
        location=location,
        rotation=rotation
    )

    obj = bpy.context.object
    obj.name = name

    if mat:
        obj.data.materials.append(mat)

    if bevel_width:
        bevel(obj, bevel_width, 3)

    for poly in obj.data.polygons:
        poly.use_smooth = True

    return obj


def uv_sphere(name, location, scale, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=32,
        ring_count=20,
        radius=1,
        location=location
    )

    obj = bpy.context.object
    obj.name = name
    obj.scale = scale

    if mat:
        obj.data.materials.append(mat)

    for poly in obj.data.polygons:
        poly.use_smooth = True

    return obj


def text_object(name, body, location, size, mat,
                rotation=(math.radians(90), 0, 0)):

    curve = bpy.data.curves.new(name, type="FONT")
    curve.body = body
    curve.size = size
    curve.extrude = 0.0015
    curve.bevel_depth = 0.0008

    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)

    obj.location = location
    obj.rotation_euler = rotation
    obj.data.materials.append(mat)

    return obj


def clear_generated_objects():
    for obj in list(bpy.data.objects):
        if obj.name.startswith("FS_"):
            bpy.data.objects.remove(obj, do_unlink=True)


def set_linear_interpolation(obj, data_path_filter="location"):
    if not obj.animation_data or not obj.animation_data.action:
        return

    action = obj.animation_data.action
    fcurves = getattr(action, "fcurves", None)

    if fcurves is None and hasattr(action, "layers"):
        fcurves = [
            fc for layer in action.layers
            for strip in layer.strips
            for bag in getattr(strip, "channelbags", [])
            for fc in bag.fcurves
        ]

    for fc in (fcurves or []):
        if fc.data_path == data_path_filter:
            for kp in fc.keyframe_points:
                kp.interpolation = 'BEZIER'
                kp.handle_left_type = 'AUTO_CLAMPED'
                kp.handle_right_type = 'AUTO_CLAMPED'


def animate_visibility(obj, start, end):
    targets = [obj] + list(obj.children_recursive)

    for target in targets:
        target.hide_viewport = True
        target.hide_render = True

        target.keyframe_insert(
            data_path="hide_viewport",
            frame=start - 1
        )
        target.keyframe_insert(
            data_path="hide_render",
            frame=start - 1
        )

        target.hide_viewport = False
        target.hide_render = False

        target.keyframe_insert(
            data_path="hide_viewport",
            frame=start
        )
        target.keyframe_insert(
            data_path="hide_render",
            frame=start
        )

        target.hide_viewport = True
        target.hide_render = True

        target.keyframe_insert(
            data_path="hide_viewport",
            frame=end
        )
        target.keyframe_insert(
            data_path="hide_render",
            frame=end
        )


# ---------------------- WASTE ITEM MODELS --------------------

def make_banana(name, loc, mat):
    curve = bpy.data.curves.new(name + "_Curve", "CURVE")
    curve.dimensions = '3D'
    curve.resolution_u = 24
    curve.bevel_depth = 0.075
    curve.bevel_resolution = 5

    spline = curve.splines.new('BEZIER')
    spline.bezier_points.add(3)

    points = [
        (-0.16, 0, 0.12),
        (-0.10, 0, -0.03),
        (0.10, 0, -0.05),
        (0.17, 0, 0.13)
    ]

    for bp, co in zip(spline.bezier_points, points):
        bp.co = co
        bp.handle_left_type = 'AUTO'
        bp.handle_right_type = 'AUTO'

    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)

    obj.location = loc
    obj.data.materials.append(mat)

    return obj


def make_bottle(name, loc, body_mat, cap_mat):
    body = uv_sphere(
        name + "_BottleBody",
        loc,
        (0.105, 0.105, 0.22),
        body_mat
    )

    neck = cylinder(
        name + "_Neck",
        (loc[0], loc[1], loc[2] + 0.205),
        0.055,
        0.10,
        body_mat,
        bevel_width=0.012
    )

    cap = cylinder(
        name + "_Cap",
        (loc[0], loc[1], loc[2] + 0.265),
        0.060,
        0.045,
        cap_mat,
        bevel_width=0.008
    )

    shoulder = uv_sphere(
        name + "_Shoulder",
        (loc[0], loc[1], loc[2] + 0.13),
        (0.105, 0.105, 0.09),
        body_mat
    )

    return [body, neck, cap, shoulder]


def make_can(name, loc, body_mat, metal_mat):
    body = cylinder(
        name + "_CanBody",
        loc,
        0.115,
        0.31,
        body_mat,
        bevel_width=0.018
    )

    top = cylinder(
        name + "_CanTop",
        (loc[0], loc[1], loc[2] + 0.16),
        0.105,
        0.018,
        metal_mat,
        bevel_width=0.006
    )

    bottom = cylinder(
        name + "_CanBase",
        (loc[0], loc[1], loc[2] - 0.16),
        0.105,
        0.018,
        metal_mat,
        bevel_width=0.006
    )

    return [body, top, bottom]


def make_carton(name, loc, mat):
    box = cube(
        name + "_Carton",
        loc,
        (0.27, 0.23, 0.25),
        mat,
        0.025
    )

    top = cube(
        name + "_FoldedTop",
        (loc[0], loc[1], loc[2] + 0.13),
        (0.25, 0.22, 0.035),
        mat,
        0.012
    )

    return [box, top]


def create_waste_item(index, entry, materials):
    label = entry.get("label", "contaminated")
    name = f"FS_Trash_{index:02d}_{label}"

    loc = (0, 0, DROP_START_Z)

    if label == "organic":

        if index % 2 == 0:
            objs = [
                make_banana(
                    name,
                    loc,
                    materials["organic"]
                )
            ]

        else:
            apple = uv_sphere(
                name + "_AppleCore",
                loc,
                (0.15, 0.15, 0.17),
                materials["organic"]
            )

            stem = cylinder(
                name + "_Stem",
                (0, 0, DROP_START_Z + 0.17),
                0.018,
                0.07,
                materials["dark"],
                vertices=16,
                bevel_width=0.006
            )

            objs = [apple, stem]

    elif label == "non_organic":
        if index % 2 == 0:
            objs = make_bottle(
                name,
                loc,
                materials["plastic"],
                materials["dark"]
            )
        else:
            objs = make_can(
                name,
                loc,
                materials["blue"],
                materials["metal"]
            )

    else:
        objs = make_carton(
            name,
            loc,
            materials.get("reject") or materials.get("red") or materials.get("contaminated") or materials["dark"]
        )

    if not isinstance(objs, list):
        objs = [objs]

    root = bpy.data.objects.new(name + "_ROOT", None)
    bpy.context.collection.objects.link(root)
    root.location = loc

    for obj in objs:
        world = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world

    return root


# ----------------------- SMART BIN MODEL ---------------------

def build_smart_bin_rig():

    mat_body = material(
        "FS_Mat_Obsidian",
        COLORS["body"],
        0.78,
        0.24
    )

    mat_body_light = material(
        "FS_Mat_Graphite",
        COLORS["body_light"],
        0.65,
        0.28
    )

    mat_ceramic = material(
        "FS_Mat_PearlCeramic",
        COLORS["ceramic"],
        0.28,
        0.22
    )

    mat_glass = material(
        "FS_Mat_SmokedGlass",
        COLORS["glass"],
        0.45,
        0.12,
        alpha=0.28
    )

    mat_metal = material(
        "FS_Mat_BrushedTitanium",
        COLORS["metal"],
        0.88,
        0.22
    )

    mat_led = material(
        "FS_Mat_CyanLight",
        COLORS["cyan"],
        0.15,
        0.2,
        emission=5.0
    )

    mat_org = material(
        "FS_Mat_OrganicGreen",
        COLORS["organic"],
        0.25,
        0.28
    )

    mat_blue = material(
        "FS_Mat_RecycleBlue",
        COLORS["non_organic"],
        0.45,
        0.22
    )

    mat_rej = material(
        "FS_Mat_RejectCoral",
        COLORS["contaminated"],
        0.2,
        0.3
    )

    mat_plastic = material(
        "FS_Mat_TranslucentBluePlastic",
        (0.12, 0.55, 0.72, 1),
        0.12,
        0.18
    )

    mat_white = material(
        "FS_Mat_LabelWhite",
        (0.88, 0.96, 1, 1),
        0.1,
        0.25,
        emission=0.25
    )

    mat_dark = mat_body

    # Floating base

    cube(
        "FS_Base_Plinth",
        (0, 0, 0.12),
        (2.55, 1.55, 0.24),
        mat_body,
        0.12
    )

    for x in (-0.92, 0.92):
        for y in (-0.52, 0.52):
            cylinder(
                "FS_Foot",
                (x, y, 0.025),
                0.10,
                0.12,
                mat_metal,
                bevel_width=0.025
            )

    # Three sorting chambers

    chamber_specs = [
        ("ORGANIC", -0.72, mat_org),
        ("REJECT", 0.0, mat_rej),
        ("RECYCLING", 0.72, mat_blue),
    ]

    for label, x, accent in chamber_specs:

        cube(
            f"FS_Chamber_{label}",
            (x, 0.02, 0.78),
            (0.66, 1.12, 1.12),
            mat_body_light,
            0.075
        )

        cube(
            f"FS_ChamberWindow_{label}",
            (x, -0.552, 0.80),
            (0.54, 0.025, 0.83),
            mat_glass,
            0.045
        )

        cube(
            f"FS_ChamberAccent_{label}",
            (x, -0.575, 1.20),
            (0.48, 0.018, 0.035),
            accent,
            0.012
        )

        text_object(
            f"FS_Label_{label}",
            label,
            (x - 0.23, -0.594, 0.47),
            0.105,
            mat_white
        )

        uv_sphere(
            f"FS_Indicator_{label}",
            (x + 0.22, -0.60, 0.47),
            (0.025, 0.012, 0.025),
            accent
        )

    # Structural frame

    for x in (-1.12, 1.12):

        cube(
            "FS_SidePillar",
            (x, 0.0, 1.30),
            (0.16, 1.38, 2.25),
            mat_body,
            0.07
        )

        cube(
            "FS_SideInlay",
            (x, -0.075, 1.34),
            (0.025, 0.95, 1.65),
            mat_ceramic,
            0.01
        )

    cube(
        "FS_BackPanel",
        (0, 0.62, 1.25),
        (2.18, 0.14, 2.10),
        mat_body,
        0.07
    )

    # Top intake deck

    cube(
        "FS_TopDeck",
        (0, 0, 2.40),
        (2.48, 1.52, 0.20),
        mat_body,
        0.10
    )

    cube(
        "FS_IntakeBezel",
        (0, -0.02, 2.515),
        (1.12, 0.92, 0.045),
        mat_metal,
        0.09
    )

    cube(
        "FS_IntakeOpening",
        (0, -0.02, 2.542),
        (0.91, 0.72, 0.025),
        mat_body,
        0.07
    )

    # Cyan intake lighting

    for loc, scale in [
        ((0, -0.405, 2.56), (0.98, 0.025, 0.018)),
        ((0, 0.365, 2.56), (0.98, 0.025, 0.018)),
        ((-0.49, -0.02, 2.56), (0.025, 0.77, 0.018)),
        ((0.49, -0.02, 2.56), (0.025, 0.77, 0.018)),
    ]:

        cube(
            "FS_IntakeLight",
            loc,
            scale,
            mat_led,
            0.01
        )

    # Digital display

    cube(
        "FS_DisplayFrame",
        (0, -0.79, 2.17),
        (0.78, 0.055, 0.27),
        mat_metal,
        0.055
    )

    cube(
        "FS_DisplayGlass",
        (0, -0.825, 2.17),
        (0.68, 0.018, 0.18),
        mat_body,
        0.025
    )

    text_object(
        "FS_DisplayTitle",
        "FUTURESORT",
        (-0.29, -0.84, 2.205),
        0.085,
        mat_led
    )

    text_object(
        "FS_DisplaySub",
        "AI  /  SMART SEPARATION",
        (-0.29, -0.84, 2.12),
        0.035,
        mat_white
    )

    # Motorized tilt flap

    flap = cube(
        "FS_MotorizedTiltFlap",
        (0, 0, SCAN_Z),
        (0.92, 1.12, 0.075),
        mat_metal,
        0.035
    )

    axle = cylinder(
        "FS_MotorAxle",
        (0, 0, SCAN_Z),
        0.045,
        1.48,
        mat_body,
        rotation=(math.radians(90), 0, 0),
        bevel_width=0.012
    )

    for y in (-0.70, 0.70):

        cylinder(
            "FS_AxleBearing",
            (0, y, SCAN_Z),
            0.09,
            0.09,
            mat_led,
            rotation=(math.radians(90), 0, 0),
            bevel_width=0.012
        )

    # Sensor module

    cube(
        "FS_SensorHousing",
        (0, -0.47, 1.98),
        (0.48, 0.18, 0.12),
        mat_body_light,
        0.045
    )

    for x in (-0.13, 0, 0.13):

        uv_sphere(
            "FS_SensorLens",
            (x, -0.57, 1.98),
            (0.035, 0.018, 0.035),
            mat_led
        )

    return flap, mat_led, {
        "organic": mat_org,
        "non_organic": mat_blue,
        "contaminated": mat_rej,
        "plastic": mat_plastic,
        "blue": mat_blue,
        "metal": mat_metal,
        "dark": mat_dark,
    }


# ------------------------- ANIMATION -------------------------
def set_linear_interpolation(obj, data_path_filter=None):
    if not obj.animation_data or not obj.animation_data.action:
        return

    action = obj.animation_data.action
    for fc in getattr(action, "fcurves", []):
        if data_path_filter is None or fc.data_path == data_path_filter:
            for kp in fc.keyframe_points:
                kp.interpolation = 'LINEAR'
                
         # Motorized flap animation
        flap.rotation_mode = 'XYZ'

        flap.rotation_euler = (0, 0, 0)
        flap.keyframe_insert(data_path="rotation_euler", frame=start)
        flap.keyframe_insert(data_path="rotation_euler", frame=tilt - 2)

        # Open the flap for the selected compartment.
        angle = flap_angles[bin_dir]
        flap.rotation_euler = (0, angle, 0)
        flap.keyframe_insert(data_path="rotation_euler", frame=tilt + 4)
        flap.keyframe_insert(data_path="rotation_euler", frame=end - 2)

        # Return the flap to its neutral position.
        flap.rotation_euler = (0, 0, 0)
        flap.keyframe_insert(data_path="rotation_euler", frame=end + 2)

        set_linear_interpolation(flap, "rotation_euler")
def animate_smart_bin(flap, led_material, materials):

    flap_angles = {
        "LEFT": math.radians(-38),
        "RIGHT": math.radians(38),
        "REJECT": math.radians(88),
    }

    target_x_map = {
        "LEFT": -0.72,
        "RIGHT": 0.72,
        "REJECT": 0.0
    }

    led_colors = {
        "organic": COLORS["organic"],
        "non_organic": COLORS["non_organic"],
        "contaminated": COLORS["contaminated"],
    }

    led_bsdf = led_material.node_tree.nodes.get("Principled BSDF")

    for idx, entry in enumerate(sort_plan):

        label = entry.get("label", "contaminated")
        bin_dir = entry.get("bin", "REJECT")

        if bin_dir not in flap_angles:
            bin_dir = "REJECT"

        start = 1 + idx * FRAMES_PER_ITEM
        scan = start + int(FRAMES_PER_ITEM * 0.35)
        tilt = start + int(FRAMES_PER_ITEM * 0.55)
        end = start + FRAMES_PER_ITEM

        root = create_waste_item(idx, entry, materials)

        animate_visibility(root, start, end + 1)

        # Waste item movement

        root.location = (0, 0, 0)
        root.keyframe_insert(
            data_path="location",
            frame=start
        )

        root.location = (
            0,
            0,
            SCAN_Z + 0.20 - DROP_START_Z
        )

        root.keyframe_insert(
            data_path="location",
            frame=scan
        )

        root.keyframe_insert(
            data_path="location",
            frame=tilt
        )

        root.location = (
            target_x_map[bin_dir],
            0,
            BIN_BOTTOM_Z + 0.35 - DROP_START_Z
        )

        root.keyframe_insert(
            data_path="location",
            frame=end
        )

        set_linear_interpolation(root, "location")

        # Motorized flap animation

        flap.rotation_euler = (0, 0, 0)

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=start
        )

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=tilt - 2
        )

        flap.rotation_euler = (
            0,
            flap_angles[bin_dir],
            0
        )

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=tilt + 4
        )

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=end - 2
        )

        flap.rotation_euler = (0, 0, 0)

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=end + 2
        )

        # LED color animation

        if led_bsdf and "Emission Color" in led_bsdf.inputs:

            color_input = led_bsdf.inputs["Emission Color"]
            base_input = led_bsdf.inputs["Base Color"]

            neutral = COLORS["cyan"]
            chosen = led_colors.get(
                label,
                COLORS["contaminated"]
            )

            for frame, color in (
                (start, neutral),
                (tilt, chosen),
                (end, chosen)
            ):

                color_input.default_value = color
                base_input.default_value = color

                color_input.keyframe_insert(
                    data_path="default_value",
                    frame=frame
                )

                base_input.keyframe_insert(
                    data_path="default_value",
                    frame=frame
                )

    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = (
        1 + len(sort_plan) * FRAMES_PER_ITEM + 10
    )

    scene.frame_set(1)


# --------------------- PRESENTATION SCENE --------------------

def setup_presentation():

    floor_mat = material(
        "FS_Mat_StudioFloor",
        (0.018, 0.028, 0.042, 1),
        0.25,
        0.42
    )

    cube(
        "FS_StudioFloor",
        (0, 0, -0.12),
        (200, 200, 0.12),
        floor_mat,
        0.0
    )

    # Camera

    bpy.ops.object.camera_add(
        location=(4.8, -7.8, 4.0)
    )

    camera = bpy.context.object
    camera.name = "FS_ProductCamera"

    target = Vector((0, 0, 1.25))
    direction = target - camera.location

    camera.rotation_euler = direction.to_track_quat(
        '-Z',
        'Y'
    ).to_euler()

    camera.data.lens = 52
    bpy.context.scene.camera = camera

    # Studio lighting

    def area_light(name, loc, energy, size, color):

        bpy.ops.object.light_add(
            type='AREA',
            location=loc
        )

        light = bpy.context.object
        light.name = name
        light.data.energy = energy
        light.data.shape = 'DISK'
        light.data.size = size
        light.data.color = color

        direction = Vector((0, 0, 1.1)) - light.location

        light.rotation_euler = direction.to_track_quat(
            '-Z',
            'Y'
        ).to_euler()

    area_light(
        "FS_KeyLight",
        (3.5, -4.5, 6.5),
        850,
        5.0,
        (0.72, 0.88, 1.0)
    )

    area_light(
        "FS_FillLight",
        (-4.0, -2.0, 3.8),
        650,
        4.0,
        (0.28, 0.75, 1.0)
    )

    area_light(
        "FS_RimLight",
        (0.5, 3.0, 5.5),
        1100,
        3.5,
        (0.12, 1.0, 0.82)
    )

    # Render settings

    scene = bpy.context.scene

    scene.render.engine = (
        'BLENDER_EEVEE_NEXT'
        if hasattr(bpy.types, "BLENDER_EEVEE_NEXT")
        else 'BLENDER_EEVEE'
    )

    scene.render.resolution_x = 1400
    scene.render.resolution_y = 1400
    scene.render.resolution_percentage = 100

    scene.render.image_settings.file_format = 'PNG'
    scene.render.film_transparent = False

    scene.world.color = (0.025, 0.035, 0.05)

    try:
        scene.view_settings.view_transform = 'AgX'
    except Exception:
        pass

    scene.render.image_settings.color_mode = 'RGBA'


# --------------------------- RUN ------------------------------

clear_generated_objects()

flap_obj, led_material, mat_dict = build_smart_bin_rig()

animate_smart_bin(
    flap_obj,
    led_material,
    mat_dict)

setup_presentation()

# Select main model

bpy.ops.object.select_all(action='DESELECT')

main = bpy.data.objects.get("FS_Base_Plinth")

if main:
    main.select_set(True)
    bpy.context.view_layer.objects.active = main

# Material preview

for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.shading.type = 'MATERIAL'

print("FUTURESORT premium smart-bin scene created!")
print("Press Spacebar to preview the sorting animation.")
print("Render the scene to see the product presentation.")
def set_linear_interpolation(obj, data_path_filter=None):
    if not obj.animation_data or not obj.animation_data.action:
        return

    action = obj.animation_data.action
    fcurves = getattr(action, "fcurves", None)

    if fcurves is None and hasattr(action, "layers"):
        fcurves = [
            fc for layer in action.layers
            for strip in layer.strips
            for bag in getattr(strip, "channelbags", [])
            for fc in bag.fcurves
        ]

    for fc in (fcurves or []):
        if data_path_filter is None or fc.data_path == data_path_filter:
            for kp in fc.keyframe_points:
                kp.interpolation = 'LINEAR'
def animate_smart_bin(flap, led_material, materials):

    # Original sorting angles
    flap_angles = {
        "LEFT": math.radians(-38),
        "RIGHT": math.radians(38),
        "REJECT": math.radians(88),
    }

    target_x_map = {
        "LEFT": -0.72,
        "RIGHT": 0.72,
        "REJECT": 0.0,
    }

    led_colors = {
        "organic": (0.10, 0.95, 0.35, 1.0),
        "non_organic": (0.15, 0.55, 1.00, 1.0),
        "contaminated": (1.00, 0.15, 0.15, 1.0),
    }

    led_bsdf = led_material.node_tree.nodes.get("Principled BSDF")

    for idx, entry in enumerate(sort_plan):

        label = entry.get("label", "contaminated")
        bin_dir = entry.get("bin", "REJECT")

        if bin_dir not in flap_angles:
            bin_dir = "REJECT"

        # Original timing
        start_frame = 1 + idx * FRAMES_PER_ITEM

        scan_frame = start_frame + int(FRAMES_PER_ITEM * 0.35)

        tilt_frame = start_frame + int(FRAMES_PER_ITEM * 0.55)

        end_frame = start_frame + FRAMES_PER_ITEM

        # Create the modern 3D waste model
        root = create_waste_item(idx, entry, materials)

        # Visibility control for the root and every model component
        targets = [root] + list(root.children_recursive)

        for obj in targets:

            obj.hide_viewport = True
            obj.hide_render = True

            obj.keyframe_insert(
                data_path="hide_viewport",
                frame=max(1, start_frame - 1)
            )

            obj.keyframe_insert(
                data_path="hide_render",
                frame=max(1, start_frame - 1)
            )

            obj.hide_viewport = False
            obj.hide_render = False

            obj.keyframe_insert(
                data_path="hide_viewport",
                frame=start_frame
            )

            obj.keyframe_insert(
                data_path="hide_render",
                frame=start_frame
            )

            obj.hide_viewport = True
            obj.hide_render = True

            obj.keyframe_insert(
                data_path="hide_viewport",
                frame=end_frame + 1
            )

            obj.keyframe_insert(
                data_path="hide_render",
                frame=end_frame + 1
            )

        # ----------------------------------
        # 1. WASTE DROP ANIMATION
        # ----------------------------------

        # Root starts at its original world-space position
        root.location = (0, 0, 0)

        root.keyframe_insert(
            data_path="location",
            frame=start_frame
        )

        # Drop onto sensor tray
        root.location = (
            0,
            0,
            SCAN_Z + 0.16 - DROP_START_Z
        )

        root.keyframe_insert(
            data_path="location",
            frame=scan_frame
        )

        # Hold while scanning
        root.keyframe_insert(
            data_path="location",
            frame=tilt_frame
        )

        # Move toward the correct compartment
        root.location = (
            target_x_map[bin_dir],
            0,
            BIN_BOTTOM_Z + 0.35 - DROP_START_Z
        )

        root.keyframe_insert(
            data_path="location",
            frame=end_frame
        )

        set_linear_interpolation(root, "location")

        # ----------------------------------
        # 2. ORIGINAL MOTOR FLAP ANIMATION
        # ----------------------------------

        # Flat position during scanning
        flap.rotation_euler = (0, 0, 0)

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=start_frame
        )

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=tilt_frame - 2
        )

        # Tilt toward the selected chamber
        flap.rotation_euler = (
            0,
            flap_angles[bin_dir],
            0
        )

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=tilt_frame + 4
        )

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=end_frame - 2
        )

        # Return to neutral position
        flap.rotation_euler = (0, 0, 0)

        flap.keyframe_insert(
            data_path="rotation_euler",
            frame=end_frame + 2
        )

        set_linear_interpolation(flap, "rotation_euler")

        # ----------------------------------
        # 3. CLASSIFICATION LED ANIMATION
        # ----------------------------------

        if led_bsdf and "Emission Color" in led_bsdf.inputs:

            emission = led_bsdf.inputs["Emission Color"]
            base = led_bsdf.inputs["Base Color"]

            # Cyan during scanning
            neutral = (0.1, 0.9, 0.9, 1.0)

            # Category-specific color
            chosen = led_colors.get(
                label,
                led_colors["contaminated"]
            )

            for frame, color in [
                (start_frame, neutral),
                (tilt_frame, chosen),
                (end_frame, chosen)
            ]:

                emission.default_value = color
                base.default_value = color

                emission.keyframe_insert(
                    data_path="default_value",
                    frame=frame
                )

                base.keyframe_insert(
                    data_path="default_value",
                    frame=frame
                )

    # ----------------------------------
    # 4. SCENE TIMELINE
    # ----------------------------------

    scene = bpy.context.scene

    scene.frame_start = 1
    
    scene.frame_end = (
        1 + len(sort_plan) * FRAMES_PER_ITEM + 10
    )

    scene.frame_set(1)
   # --- ANIMATE MIDDLE SENSOR CIRCLE (FS_AxleBearing) ---
sensor_obj = bpy.data.objects.get("FS_AxleBearing")
if sensor_obj:
    s_mat = bpy.data.materials.get("FS_Mat_AxleSensor")
    if not s_mat:
        s_mat = bpy.data.materials.new(name="FS_Mat_AxleSensor")
        s_mat.use_nodes = True
    sensor_obj.data.materials.clear()
    sensor_obj.data.materials.append(s_mat)

    s_bsdf = s_mat.node_tree.nodes.get("Principled BSDF")
    if s_bsdf:
        s_bsdf.inputs["Roughness"].default_value = 0.15
        if "Emission Strength" in s_bsdf.inputs:
            s_bsdf.inputs["Emission Strength"].default_value = 8.0

        s_colors = {
            "organic": (0.10, 0.95, 0.35, 1.0),
            "non_organic": (0.15, 0.55, 1.00, 1.0),
            "contaminated": (1.00, 0.15, 0.15, 1.0),
            "scanning": (0.15, 0.90, 0.95, 1.0),
        }

        # Uses 'sort_plan' (or 'plan' if your script named it that)
        items_list = locals().get("sort_plan") or locals().get("plan") or []
        step = locals().get("FRAMES_PER_ITEM", 40)

        for idx, entry in enumerate(items_list):
            lbl = entry.get("label", "contaminated")
            f_start = 1 + idx * step
            f_decide = f_start + int(step * 0.45)
            f_end = f_start + step

            sc = s_colors["scanning"]
            s_bsdf.inputs["Base Color"].default_value = sc
            s_bsdf.inputs["Base Color"].keyframe_insert(data_path="default_value", frame=f_start)
            if "Emission Color" in s_bsdf.inputs:
                s_bsdf.inputs["Emission Color"].default_value = sc
                s_bsdf.inputs["Emission Color"].keyframe_insert(data_path="default_value", frame=f_start)

            rc = s_colors.get(lbl, s_colors["contaminated"])
            s_bsdf.inputs["Base Color"].default_value = rc
            s_bsdf.inputs["Base Color"].keyframe_insert(data_path="default_value", frame=f_decide)
            s_bsdf.inputs["Base Color"].keyframe_insert(data_path="default_value", frame=f_end - 2)
            if "Emission Color" in s_bsdf.inputs:
                s_bsdf.inputs["Emission Color"].default_value = rc
                s_bsdf.inputs["Emission Color"].keyframe_insert(data_path="default_value", frame=f_decide)
                s_bsdf.inputs["Emission Color"].keyframe_insert(data_path="default_value", frame=f_end - 2)

    
