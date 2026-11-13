"""A face rig for uma models: control bones that drive the game's own facial morphs.

Why this shape
--------------
An uma face has two deformation routes and this module uses the one the game actually animates with. The face is
skinned to the game's own 103 face bones (78 of them carry weight - measured on 1001: `Eye_up_*`, `Eye_bottom_*`,
`Eyebrow_02/03`, `Mouth_up/bottom_*`, `Chin`, `Cheek_L/R`, `Tongue`, `Tooth_*`), and it carries 206 morphs
(Eye 56, Mouth 56, Brow 48, Ear 32, Manga 8, Tear 4, Cheek 1). MMD itself has no face bones at all - a `.pmx` face is
animated by morphs - so **every** MMD face rig in practice is a set of control bones driving those morphs through
drivers. That is also what this add-on already does for the eyes (`AddonOperators.RefineBoneStructure` turns four eye
range morphs into eight bone-driven keys) and what MikuMikuRig does for the mouth (`mmr_Mouth_Rig`, bones `qws_F2`/
`qws_F3`, `TRANSFORMS` variables in `LOCAL_SPACE`). This module generalises that pattern instead of inventing a third
convention.

So the shape is: **control bones parented to `Head`, one driver per (control channel, morph)**, and the map itself is
data (`operators/face_rig.json`) so a gain is a number to edit rather than a code change.

What it deliberately leaves alone
---------------------------------
* **the mouth** - MikuMikuRig ships a mouth panel that drives the five vowels, and Pumpkin Rig runs MMR. Building a
  second set of mouth controls would fight it, so `mmr_panel()` detects it and the run says so.
* **`Eye_XRange` / `Eye_YRange`** - the gaze. `RefineBoneStructure` owns those four morphs: it consumes them into the
  eight bone-driven eye controls. Driving them from here as well would double the motion.
* **the expression tags** (`WaraiA`, `IkariA`, `JitoA`, ...) - those are a taste table, not a constant.

Ownership, so a re-run is safe
------------------------------
A driver is ours when a variable's target **bone name starts with the table's `prefix`**. Nothing else in the file can
match that, so `remove()` and a re-run leave MMR's and the shading control's drivers untouched - a positive rule, not a
guess from an expression.
"""

import json
import math
import os

import bpy
from mathutils import Vector
from bpy.props import BoolProperty

from bpy.types import Operator

from ..utils import audit
from ..utils import naming

#: Names the run reports and the panel shows, so a stale build is visible.
TAG = "face-rig-1"

#: Where the map lives. Data beside the code, the way the shaders keep their manifests.
TABLE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "face_rig.json")

#: The bone a control that drives an eye's lid or pupil is placed on, per side.
SIDES = ("L", "R")

_TABLE = None


def table():
    """The control-to-morph map, read once. `None` when the file is missing or broken."""
    global _TABLE
    if _TABLE is None:
        try:
            with open(TABLE_PATH, encoding="utf-8") as handle:
                _TABLE = json.load(handle)
        except (OSError, ValueError) as error:  # noqa: BLE001 - a broken table must not take the add-on down
            print("[uma_addon] %s: cannot read %s (%s: %s)" % (TAG, TABLE_PATH, type(error).__name__, error))
            _TABLE = {}
    return _TABLE


def prefix():
    return table().get("prefix") or "UMA_face_"


def collection_name():
    return table().get("collection") or "UMA Face"


# --- what is in the scene ---------------------------------------------------------------------------------------

def character(context):
    """`(armature, [meshes with shape keys])` for the selected character, or `(None, [])`.

    Read through the meshes: the armature a face rig belongs to is the one the face is skinned to, which is also what
    `FaceNormals` and the shading control ask. A character with no shape keys has no morphs to drive and is refused
    early rather than half-rigged.
    """
    active = getattr(context, "active_object", None)
    armature = None
    if active is not None:
        if active.type == 'ARMATURE':
            armature = active
        elif active.type == 'MESH':
            armature = next((modifier.object for modifier in active.modifiers
                             if modifier.type == 'ARMATURE' and modifier.object is not None), None)
            if armature is None and active.parent is not None and active.parent.type == 'ARMATURE':
                armature = active.parent
    if armature is None:
        return None, []
    meshes = [obj for obj in bpy.data.objects
              if obj.type == 'MESH' and obj.data.shape_keys is not None
              and any(modifier.type == 'ARMATURE' and modifier.object is armature for modifier in obj.modifiers)]
    return armature, meshes


def mmr_panel():
    """MikuMikuRig's mouth panel, when this file has one - `(object, bone names)` or `(None, [])`.

    Its presence is the reason this module has no mouth rows: MMR drives the five vowel morphs from `qws_F2`/`qws_F3`,
    and two sets of mouth controls would both write the same keys.
    """
    for obj in bpy.data.objects:
        if obj.type == 'MESH' and obj.name.lower().startswith("mmr_mouth"):
            bones = [bone.name for bone in obj.data.bones] if obj.data is not None and hasattr(obj.data, "bones") else []
            return obj, bones
    for obj in bpy.data.objects:
        if obj.type == 'ARMATURE' and any(bone.name.startswith("qws_") for bone in obj.data.bones):
            return obj, [bone.name for bone in obj.data.bones if bone.name.startswith("qws_")]
    return None, []


def our_bones(armature):
    """The control bones this module made, sorted - empty when it has not run."""
    head = prefix()
    return sorted(bone.name for bone in armature.data.bones if bone.name.startswith(head))


def is_our_driver(curve, armature=None):
    """Is this driver one this module wrote? True when a variable targets a bone with our prefix."""
    head = prefix()
    for variable in curve.driver.variables:
        for target in variable.targets:
            bone = getattr(target, "bone_target", "") or ""
            if bone.startswith(head):
                if armature is None or target.id is armature:
                    return True
    return False


def our_drivers(armature, meshes):
    """`[(mesh, key_block, curve)]` for every driver of ours on these meshes' shape keys."""
    found = []
    for mesh in meshes:
        keys = mesh.data.shape_keys
        if keys is None or keys.animation_data is None:
            continue
        for curve in keys.animation_data.drivers:
            if is_our_driver(curve, armature):
                name = curve.data_path.split('["')[1].split('"]')[0] if '["' in curve.data_path else ""
                block = keys.key_blocks.get(name)
                if block is not None:
                    found.append((mesh, block, curve))
    return found


def selector_drivers(armature):
    """The drivers on the armature itself: one per selector control, driving its `step` property.

    Kept separate from `our_drivers` because they live on a different datablock and drive a property rather than a
    morph - and because a removal that forgot them would leave a file whose controls look gone and whose selectors
    still write a step nobody reads.
    """
    if armature.animation_data is None:
        return []
    found = []
    for curve in armature.animation_data.drivers:
        if 'pose.bones["' not in curve.data_path:
            continue
        bone = curve.data_path.split('pose.bones["')[1].split('"')[0]
        if bone.startswith(prefix()):
            found.append(curve)
    return found


def status(context):
    """`(control bones, drivers)` for the panel's one line."""
    armature, meshes = character(context)
    if armature is None:
        return 0, 0
    return len(our_bones(armature)), len(our_drivers(armature, meshes))


# --- placing the controls ---------------------------------------------------------------------------------------

def frame(armature):
    """The head's own basis: `(forward, up)`, from the model rather than from a constant.

    `gaze_direction` reads the feet, `up_direction` the head bone - the same helpers `RefineBoneStructure` uses to aim
    the eye bones, so the controls and the eye bones agree about which way the face points. Using them keeps this
    model-independent: no coordinates in this file, only fractions of the Head bone's length.
    """
    from .AddonOperators import gaze_direction, up_direction

    forward = gaze_direction(armature)
    up = up_direction(armature)
    forward = (forward - up * forward.dot(up))
    if forward.length < 1e-6:
        forward = Vector((0.0, -1.0, 0.0))
    return forward.normalized(), up.normalized()


# --- widgets, limits and the family selector -------------------------------------------------------------------

#: Widget objects live in `WGTS_<rig>`, the collection name rigify and MikuMikuRig both use, and are named the way
#: rigify names them - so a face rig built here looks like the rest of the rig rather than like an add-on's own idea.
WIDGET_COLLECTION = "WGTS_"
WIDGET_PREFIX = "WGT-UMA_face_"


def widget_collection(armature):
    """`WGTS_<rig>`, created on demand and kept out of renders.

    The objects in it are hidden per view layer (the Outliner's eye), which is how rigify hides its own widgets: a
    bone's custom shape is drawn from the object regardless, so hiding it is what keeps the origin clean without
    losing the shapes.
    """
    name = WIDGET_COLLECTION + armature.name
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        armature.users_collection[0].children.link(collection) if armature.users_collection \
            else bpy.context.scene.collection.children.link(collection)
    collection.hide_render = True
    return collection


def _mesh_from_points(name, points, closed=True):
    """A wire mesh through `points` - a widget is a silhouette, so edges are all it needs."""
    mesh = bpy.data.meshes.new(name)
    edges = [(index, index + 1) for index in range(len(points) - 1)]
    if closed:
        edges.append((len(points) - 1, 0))
    mesh.from_pydata([tuple(point) for point in points], edges, [])
    mesh.update()
    return mesh


def _widget(armature, control, kind, size):
    """One widget object per control, reused on every run.

    `dial` is a circle with a notch, for a control that *selects* - the notch makes "which step am I on" readable at a
    glance. `diamond` is for a control that *drives an amount*. Both are drawn in the bone's own XZ plane, so a control
    bone pointing out of the face shows them face-on to the animator.
    """
    collection = widget_collection(armature)
    short = control[len(prefix()):] if control.startswith(prefix()) else control
    name = WIDGET_PREFIX + short
    existing = bpy.data.objects.get(name)
    if existing is not None and existing.data is not None and len(existing.data.vertices) > 2:
        if existing.name not in collection.objects:
            collection.objects.link(existing)
        return existing
    if existing is not None:
        bpy.data.objects.remove(existing, do_unlink=True)
    if kind == "dial":
        steps = 24
        import math as _math
        points = [(size * _math.cos(2 * _math.pi * i / steps), 0.0, size * _math.sin(2 * _math.pi * i / steps))
                  for i in range(steps)]
        # the notch: a radial tick out of the circle at 12 o'clock
        points.append((0.0, 0.0, size * 1.45))
        points.append((0.0, 0.0, size * 0.75))
        closed = False
    else:
        points = [(size, 0.0, 0.0), (0.0, 0.0, size * 0.45), (-size, 0.0, 0.0), (0.0, 0.0, -size * 0.45)]
        closed = True
    mesh = _mesh_from_points("WMESH-" + short, points, closed=closed)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.hide_render = True
    for layer_collection in _layer_collections(bpy.context.view_layer.layer_collection):
        if layer_collection.collection == collection:
            layer_collection.exclude = True
    return obj


def _layer_collections(node):
    yield node
    for child in node.children:
        yield from _layer_collections(child)


def shape_a_control(armature, control, kind="diamond", size=0.004):
    """Give a pose bone its widget, sized in metres and independent of the bone's length."""
    widget = _widget(armature, control, kind, size)
    pose_bone = armature.pose.bones.get(control)
    if pose_bone is None:
        return None
    pose_bone.custom_shape = widget
    pose_bone.use_custom_shape_bone_size = False
    return widget


def limit_axis(armature, control, axis, low, high, rotation=False):
    """Clamp one channel of a control, so a mis-drag cannot drive past the end of a morph or of a family.

    The same idiom the skirt master uses (`LIMIT_LOCATION UMA_skirt_master_travel`, Z in -5 mm .. +5 cm with X/Y
    locked): a constraint rather than a driver-side clamp, because it is visible in the N-panel and the animator can
    see where the wall is. `rotation=True` limits rotation about `axis` instead.

    **One constraint per channel**, named for it. The first version of this reused a single `UMA_face_limit` and
    replaced it when the second channel asked for a different type - so a selector ended up with a rotation limit and
    no travel limit at all, which is the kind of thing that looks fine until someone drags the control too far.
    """
    pose_bone = armature.pose.bones.get(control)
    if pose_bone is None:
        return None
    index = "XYZ".index(axis.upper()) if axis.upper() in "XYZ" else 2
    kind = 'LIMIT_ROTATION' if rotation else 'LIMIT_LOCATION'
    name = "UMA_face_limit_" + ("rot_" if rotation else "loc_") + axis.upper()
    constraint = pose_bone.constraints.get(name)
    if constraint is None:
        constraint = pose_bone.constraints.new(kind)
        constraint.name = name
    constraint.owner_space = 'LOCAL'
    if kind == 'LIMIT_ROTATION':
        for suffix in "xyz":
            setattr(constraint, "use_limit_" + suffix, suffix == "xyz"[index])
        setattr(constraint, "min_" + "xyz"[index], low)
        setattr(constraint, "max_" + "xyz"[index], high)
        constraint.use_transform_limit = True
    else:
        for suffix in "xyz":
            within = suffix == "xyz"[index]
            setattr(constraint, "use_min_" + suffix, within)
            setattr(constraint, "use_max_" + suffix, within)
        setattr(constraint, "min_" + "xyz"[index], low)
        setattr(constraint, "max_" + "xyz"[index], high)
        constraint.use_transform_limit = True
    return constraint


def selector_property(armature, control, count, label="step"):
    """The integer a selector control picks with: readable in the N-panel, driven by the rotation, and clamped.

    A property rather than a raw rotation reading, for two reasons: the morph drivers then read a small integer
    (`var * gain * (1 if step == 2 else 0)`, measured valid), and the animator can also *choose* a step from the
    Custom Properties list instead of counting notches on a bone.
    """
    pose_bone = armature.pose.bones.get(control)
    if pose_bone is None:
        return None
    key = "step"
    if key not in pose_bone.keys():
        pose_bone[key] = 0
    try:
        pose_bone.id_properties_ui(key).update(min=0, max=max(0, count - 1),
                                               description="%s: which morph in this family is active" % label)
    except (AttributeError, TypeError, KeyError):
        pass
    return key


def drive_selector(armature, control, channel, count, step_degrees):
    """Drive `pose.bones[control]["step"]` from the control's own stepped rotation.

    `round(sel / <one step in radians>)` is the discretisation: at the rest angle it reads 0, at one step 1, and so on.
    Measured valid in 5.2 along with the `(1 if step == i else 0)` form the morph drivers use.
    """
    import math as _math

    pose_bone = armature.pose.bones.get(control)
    if pose_bone is None:
        return None
    path = 'pose.bones["%s"]["step"]' % control
    armature.driver_remove(path)
    curve = armature.driver_add(path)
    driver = curve.driver
    driver.type = 'SCRIPTED'
    variable = driver.variables.new()
    variable.name = "sel"
    variable.type = 'TRANSFORMS'
    target = variable.targets[0]
    target.id = armature
    target.bone_target = control
    target.transform_type = channel
    target.transform_space = 'LOCAL_SPACE'
    step = max(1e-6, _math.radians(float(step_degrees)))
    driver.expression = "round(sel / %.6f)" % step
    return curve


def build(context):
    report = {"tag": TAG, "controls": [], "families": [], "drivers": 0, "missing": [], "notes": [], "mmr": None}
    plan = table()
    if not plan:
        report["notes"].append("no readable table at %s" % TABLE_PATH)
        return report

    armature, meshes = character(context)
    if armature is None:
        report["notes"].append("select a uma's armature or mesh first")
        return report
    if not meshes:
        report["notes"].append("%s has no skinned mesh with shape keys, so there are no morphs to drive"
                               % armature.name)
        return report
    if armature.data.bones.get("Head") is None:
        report["notes"].append("%s has no Head bone" % armature.name)
        return report

    forward, up = frame(armature)
    head_bone = armature.data.bones["Head"]
    unit = head_bone.length or 0.1

    # --- the controls
    context.view_layer.objects.active = armature
    for obj in [item for item in context.selected_objects if item is not armature]:
        obj.select_set(False)
    armature.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    edit_bones = armature.data.edit_bones
    collection = armature.data.collections.get(collection_name())
    if collection is None:
        collection = armature.data.collections.new(collection_name())
    for control in plan.get("controls") or ():
        name = prefix() + control["name"]
        anchor = armature.data.bones.get(control.get("anchor") or "Eye_L")
        if anchor is None:
            report["missing"].append("%s (no %r bone to place it on)" % (name, control.get("anchor")))
            continue
        offset = control.get("offset") or [0.0, 0.0, 0.0]
        head = anchor.head_local + forward * (offset[0] * unit) + up * (offset[1] * unit)
        tail = head + forward * (float(control.get("length", 0.4)) * unit)
        bone = edit_bones.get(name) or edit_bones.new(name)
        bone.head = head
        bone.tail = tail
        bone.parent = edit_bones.get("Head")
        bone.use_connect = False
        bone.use_deform = False
        # the bone points out of the face, so its local Z is up and its local X is sideways - which is what makes
        # `LOC_Z` mean "raise" in the table rather than "some axis"
        bone.align_roll(up)
        collection.assign(bone)
        report["controls"].append(name)
    bpy.ops.object.mode_set(mode='OBJECT')
    collection.is_visible = True

    # a widget on every control, so the face rig is distinguishable from the skeleton at a glance: a diamond for a
    # bone that drives one amount, a dial with a notch (below) for one that selects between morphs
    for name in list(report["controls"]):
        shape_a_control(armature, name, kind="diamond", size=0.0035)

    # --- the family controls: one bone per family, a stepped rotation to pick the morph, a location to drive it
    for family in plan.get("families") or ():
        base = family["control"]
        group = family.get("group")
        steps = family.get("steps") or ()
        selection = family.get("selector") or {}
        influence = family.get("influence") or {}
        if not steps or not group:
            report["missing"].append("%s (a family needs a group and at least one step)" % base)
            continue
        channel = selection.get("channel", "ROT_Z")
        degrees = float(selection.get("step_degrees", 15.0))
        span = math.radians(degrees) * max(1, len(steps) - 1)
        i_channel = influence.get("channel", "LOC_Z")
        low = float(influence.get("min", -0.05))
        high = float(influence.get("max", 0.05))
        gain = float(influence.get("gain", 20.0))
        axes = {"LOC_X": "X", "LOC_Y": "Y", "LOC_Z": "Z",
                "ROT_X": "X", "ROT_Y": "Y", "ROT_Z": "Z"}

        context.view_layer.objects.active = armature
        bpy.ops.object.mode_set(mode='EDIT')
        edit_bones = armature.data.edit_bones
        for side in family.get("sides") or ("L", "R"):
            name = prefix() + base + "_" + side
            anchor = armature.data.bones.get((family.get("anchor") or "Eye_%s") % side)
            if anchor is None:
                report["missing"].append("%s (no anchor bone for side %s)" % (name, side))
                continue
            offset = family.get("offset") or [0.0, 0.0, 0.0]
            head = anchor.head_local + forward * (offset[0] * unit) + up * (offset[1] * unit)
            tail = head + forward * (float(family.get("length", 0.35)) * unit)
            bone = edit_bones.get(name) or edit_bones.new(name)
            bone.head = head
            bone.tail = tail
            bone.parent = edit_bones.get("Head")
            bone.use_connect = False
            bone.use_deform = False
            bone.align_roll(up)
            collection.assign(bone)
            report["controls"].append(name)
        bpy.ops.object.mode_set(mode='OBJECT')
        collection.is_visible = True

        for side in family.get("sides") or ("L", "R"):
            name = prefix() + base + "_" + side
            if armature.data.bones.get(name) is None:
                continue
            shape_a_control(armature, name, kind="dial", size=0.0045)
            limit_axis(armature, name, axes.get(i_channel, "Z"), low, high)
            limit_axis(armature, name, axes.get(channel, "Z"), 0.0, span, rotation=True)
            selector_property(armature, name, len(steps), label=base)
            drive_selector(armature, name, channel, len(steps), degrees)
            report["families"].append(name)

    # --- the drivers
    removed = 0
    for mesh, _block, curve in our_drivers(armature, meshes):
        mesh.data.shape_keys.animation_data.drivers.remove(curve)
        removed += 1
    if removed:
        report["notes"].append("removed %d driver(s) from an earlier run" % removed)

    written = 0
    for row in plan.get("drivers") or ():
        control = prefix() + row["control"]
        if armature.data.bones.get(control) is None:
            report["missing"].append("%s (control bone not built)" % control)
            continue
        morph = row.get("morph") or {}
        wanted, host = None, None
        for mesh in meshes:
            found = naming.find(mesh.data.shape_keys.key_blocks, morph.get("group"), morph.get("tag"),
                                morph.get("side"), morph.get("index"), morph.get("mesh"))
            if found is not None:
                wanted, host = found, mesh
                break
        if wanted is None:
            report["missing"].append("%s %s %s morph" % (morph.get("group"), morph.get("side") or "",
                                                         morph.get("tag")))
            continue
        block = host.data.shape_keys.key_blocks[wanted]
        block.driver_remove("value")
        driver = block.driver_add("value").driver
        driver.type = 'SCRIPTED'
        variable = driver.variables.new()
        variable.name = "var"
        variable.type = 'TRANSFORMS'
        target = variable.targets[0]
        target.id = armature
        target.bone_target = control
        target.transform_type = row["transform"]
        target.transform_space = 'LOCAL_SPACE'
        driver.expression = row["expression"]
        written += 1
    report["drivers"] = written

    # --- one driver per (family, side, step): the influence, gated by the selector
    #
    # **This is what makes the family exclusive.** Two expression morphs of the same family played together do not
    # blend, they fight - the eyelid torn between two poses, the brow folded twice. So a step's driver is
    # `influence * gain * (1 if step == i else 0)`: exactly one of them can be non-zero at a time, because the property
    # holds exactly one integer. Measured valid in 5.2 (see `drive_selector`).
    for family in plan.get("families") or ():
        group = family.get("group")
        steps = family.get("steps") or ()
        influence = family.get("influence") or {}
        channel = influence.get("channel", "LOC_Z")
        gain = float(influence.get("gain", 20.0))
        for side in family.get("sides") or ("L", "R"):
            control = prefix() + family["control"] + "_" + side
            if armature.data.bones.get(control) is None:
                continue
            for index, tag in enumerate(steps):
                wanted, host = None, None
                for mesh in meshes:
                    found = naming.find(mesh.data.shape_keys.key_blocks, group, tag, side, None, None)
                    if found is not None:
                        wanted, host = found, mesh
                        break
                if wanted is None:
                    report["missing"].append("%s %s %s morph" % (group, side, tag))
                    continue
                block = host.data.shape_keys.key_blocks[wanted]
                block.driver_remove("value")
                driver = block.driver_add("value").driver
                driver.type = 'SCRIPTED'
                influence_variable = driver.variables.new()
                influence_variable.name = "var"
                influence_variable.type = 'TRANSFORMS'
                target = influence_variable.targets[0]
                target.id = armature
                target.bone_target = control
                target.transform_type = channel
                target.transform_space = 'LOCAL_SPACE'
                selector = driver.variables.new()
                selector.name = "step"
                selector.type = 'SINGLE_PROP'
                selector_target = selector.targets[0]
                selector_target.id_type = 'OBJECT'
                selector_target.id = armature
                selector_target.data_path = 'pose.bones["%s"]["step"]' % control
                driver.expression = "var * %.3f * (1 if step == %d else 0)" % (gain, index)
                written += 1
                report.setdefault("step_drivers", []).append((control, index, wanted))
    report["drivers"] = written
    panel, bones = mmr_panel()
    if panel is not None:
        report["mmr"] = panel.name
        report["notes"].append("%s is in the file, so the mouth stays MMR's (%s)" % (panel.name, ", ".join(bones[:4])))
    return report


def remove(context):
    """Take the drivers, the control bones and the widgets out again, leaving everything else alone."""
    armature, meshes = character(context)
    if armature is None:
        return {"removed_drivers": 0, "removed_bones": 0, "removed_widgets": 0}
    removed = 0
    for mesh, _block, curve in our_drivers(armature, meshes):
        mesh.data.shape_keys.animation_data.drivers.remove(curve)
        removed += 1
    # the selector property's own driver lives on the armature, not on a shape key, so it is not in `our_drivers`
    for curve in selector_drivers(armature):
        armature.animation_data.drivers.remove(curve)
        removed += 1
    bones = our_bones(armature)
    widgets = 0
    for name in bones:
        short = name[len(prefix()):] if name.startswith(prefix()) else name
        widget = bpy.data.objects.get(WIDGET_PREFIX + short)
        if widget is not None:
            mesh = widget.data
            bpy.data.objects.remove(widget, do_unlink=True)
            if mesh is not None and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
            widgets += 1
    if bones:
        context.view_layer.objects.active = armature
        bpy.ops.object.mode_set(mode='EDIT')
        for name in bones:
            edit_bone = armature.data.edit_bones.get(name)
            if edit_bone is not None:
                armature.data.edit_bones.remove(edit_bone)
        bpy.ops.object.mode_set(mode='OBJECT')
    return {"removed_drivers": removed, "removed_bones": len(bones), "removed_widgets": widgets}


# --- operators --------------------------------------------------------------------------------------------------

class FaceRigBuild(Operator):
    """Build the uma face rig: control bones that drive the game's facial morphs"""

    bl_idname = "uma.face_rig_build"
    bl_label = "Build face rig"
    bl_description = ("Add control bones for the lids, pupils and brows, parented to Head, and drive the model's own "
                      "facial morphs from them. The map is operators/face_rig.json: the mouth is left to MikuMikuRig "
                      "and the gaze to Refine Structure")
    bl_options = {'REGISTER', 'UNDO'}

    replace: BoolProperty(name="Replace existing controls", default=True,
                          description="Rewrite the drivers of an earlier run instead of leaving them as they are")

    @classmethod
    def poll(cls, context):
        armature, _meshes = character(context)
        return armature is not None

    def execute(self, context):
        armature, _meshes = character(context)
        step = audit.begin("Face Rig", target=armature)
        report = build(context)
        audit.check("Face Rig", "the control bones were built",
                    bool(report["controls"]), "%d bone(s): %s" % (len(report["controls"]),
                                                                  ", ".join(report["controls"][:6])))
        audit.check("Face Rig", "every mapped morph resolved",
                    not [name for name in report["missing"] if "morph" in name],
                    "; ".join(report["missing"][:4]))
        audit.check("Face Rig", "the drivers were written", report["drivers"] > 0, "%d driver(s)" % report["drivers"])
        for note in report["notes"]:
            audit.note("Face Rig", note)
        audit.end(step)
        if not report["controls"]:
            self.report({'ERROR'}, "Face rig: nothing was built (%s)" % "; ".join(report["notes"][:2]))
            return {'CANCELLED'}
        self.report({'INFO'}, "Face rig: %d control(s), %d driver(s)%s"
                    % (len(report["controls"]), report["drivers"],
                       ", mouth left to %s" % report["mmr"] if report["mmr"] else ""))
        return {'FINISHED'}


class FaceRigRemove(Operator):
    """Remove the face rig's control bones and their drivers"""

    bl_idname = "uma.face_rig_remove"
    bl_label = "Remove face rig"
    bl_description = "Delete the control bones this add-on made and the drivers they wrote, leaving every other driver"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        armature, _meshes = character(context)
        return armature is not None and bool(our_bones(armature))

    def execute(self, context):
        result = remove(context)
        self.report({'INFO'}, "Face rig removed: %d bone(s), %d driver(s)"
                    % (result["removed_bones"], result["removed_drivers"]))
        return {'FINISHED'}
