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


def build(context):
    """Create the control bones and wire the map. Returns a report; changes nothing it cannot finish.

    Idempotent by construction: existing controls of ours are moved back into place, and our drivers are removed and
    rewritten, so pressing the button twice is the same as pressing it once.
    """
    report = {"tag": TAG, "controls": [], "drivers": 0, "missing": [], "notes": [], "mmr": None}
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
    panel, bones = mmr_panel()
    if panel is not None:
        report["mmr"] = panel.name
        report["notes"].append("%s is in the file, so the mouth stays MMR's (%s)" % (panel.name, ", ".join(bones[:4])))
    return report


def remove(context):
    """Take the drivers and the control bones out again, leaving everything else alone."""
    armature, meshes = character(context)
    if armature is None:
        return {"removed_drivers": 0, "removed_bones": 0}
    removed = 0
    for mesh, _block, curve in our_drivers(armature, meshes):
        mesh.data.shape_keys.animation_data.drivers.remove(curve)
        removed += 1
    bones = our_bones(armature)
    if bones:
        context.view_layer.objects.active = armature
        bpy.ops.object.mode_set(mode='EDIT')
        for name in bones:
            edit_bone = armature.data.edit_bones.get(name)
            if edit_bone is not None:
                armature.data.edit_bones.remove(edit_bone)
        bpy.ops.object.mode_set(mode='OBJECT')
    return {"removed_drivers": removed, "removed_bones": len(bones)}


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
