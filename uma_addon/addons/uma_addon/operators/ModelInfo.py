"""What version made the model, whether it carries the outline normal set, and whether it is a mini.

The panel rows here are cheap enough for a redraw, and `is_mini_model` is what the operators route on: a mini's export
carries neither the maps the shader is built from nor the geometry group a full-size model's outline comes from.
"""
import re

import bpy

#: Where an exported outline normal set lands in Blender (`Umashader.OUTLINE_NORMAL_LAYER`).
OUTLINE_NORMAL_LAYER = "UV4"
_VERSION_LINE = re.compile(r"UmaViewer\s+([^\s,]+)", re.IGNORECASE)
_METADATA_LINE = re.compile(r"metadata format:\s*(\d+)", re.IGNORECASE)
_MORPH_NAMES_LINE = re.compile(r"morph_names\s*=\s*([a-z_]+)", re.IGNORECASE)
#: The exporter's morph naming schemes, as its own tokens and as a name a user recognises.
MORPH_NAMES = {"tagged": "tagged (0)", "short_english": "short english (1)", "unified": "unified (2)"}

#: The bone a mini rig drops. A full-size export carries it; `Waist` and `Hip` are on both, so the absence of this one
#: name is the rig signal.
MINI_ABSENT_BONE = "Spine"

#: The material-name substrings a mini export carries and a full-size one does not: the `mchr` family rather than `chr`,
#: and a `face0` material rather than `face`. Matched case-insensitively.
MINI_MATERIAL_MARKERS = ("mchr", "face0")

#: How the three signals are named in the log line, in the order `mini_signals` reports them.
MINI_SIGNALS = ("no %s bone" % MINI_ABSENT_BONE,
                "%s material" % MINI_MATERIAL_MARKERS[0],
                "%s material" % MINI_MATERIAL_MARKERS[1])

#: The classes of model this add-on tells apart: a full-size character and a mini. A shader manifest's `supports` is
#: written in these two tokens.
MODEL_CLASSES = ("full-size", "mini")


def model_object(context=None):
    """The mesh the rows describe: the active one, else the first selected."""
    context = context or bpy.context
    active = getattr(context, "active_object", None)
    if active is not None and active.type == 'MESH':
        return active
    selected = [obj for obj in getattr(context, "selected_objects", []) if obj.type == 'MESH']
    return selected[0] if selected else None


def model_root(obj):
    """The model's root empty, walking up from a mesh."""
    node = getattr(obj, "parent", None)
    while node is not None:
        if getattr(node, "mmd_type", "") == 'ROOT':
            return node
        node = getattr(node, "parent", None)
    return None


def export_version(root):
    """`(version, metadata, morph_names)` from the model info the export wrote; each is None when unstated.

    `mmd_tools` keeps a pmx's model info in **text datablocks** and stores only their names on the root
    (`comment_text` / `comment_e_text`), so the strings have to be looked up before they can be read.
    """
    mmd_root = getattr(root, "mmd_root", None)
    if mmd_root is None:
        return None, None, None
    parts = []
    for attribute in ("comment_text", "comment_e_text"):
        text = bpy.data.texts.get(str(getattr(mmd_root, attribute, "") or ""))
        if text is not None:
            parts.append(text.as_string())
    body = " ".join(parts)
    version = _VERSION_LINE.search(body)
    metadata = _METADATA_LINE.search(body)
    morphs = _MORPH_NAMES_LINE.search(body)
    return (version.group(1) if version else None,
            metadata.group(1) if metadata else None,
            morphs.group(1).lower() if morphs else None)


def model_meshes(obj):
    """Every mesh of `obj`'s model: the pieces sharing its root empty, or `obj` alone when it has no root.

    Read from the root rather than from the selection, because `Fix mini` separates a model into one object per
    material and a selection is whatever happened to be picked when the operator ran.
    """
    if obj is None or obj.type != 'MESH':
        return []
    root = model_root(obj)
    if root is None:
        return [obj]
    return [other for other in bpy.context.scene.objects
            if other.type == 'MESH' and model_root(other) is root]


def model_armature(meshes):
    """The armature the model's meshes deform to, or None when the model carries none."""
    meshes = list(meshes or [])
    for mesh in meshes:
        for modifier in mesh.modifiers:
            if modifier.type == 'ARMATURE' and modifier.object is not None:
                return modifier.object
    root = model_root(meshes[0]) if meshes else None
    if root is not None:
        for child in root.children_recursive:
            if child.type == 'ARMATURE':
                return child
    return None


def model_materials(meshes):
    """Every material a model's meshes wear, in slot order, without repeats."""
    found = []
    for mesh in meshes or []:
        for slot in mesh.material_slots:
            material = slot.material
            if material is not None and material not in found:
                found.append(material)
    return found


def mini_signals(meshes=None, armature=None):
    """Which of the three mini signals a model trips, as the tokens `MINI_SIGNALS` names.

    A mini trips all three and a full-size model none. They are three because any one alone is wrong somewhere: a rig
    with no armature at all has no `Spine` bone either, and `chr` - the full-size family - is a substring of `mchr`.
    """
    meshes = list(meshes or [])
    if armature is None:
        armature = model_armature(meshes)
    fired = []
    # A lookup rather than a set of every bone name: this runs on every redraw of the panel, and a full-size rig is
    # 437 names to build a set from where one `get` answers the question.
    if armature is not None and armature.data.bones.get(MINI_ABSENT_BONE) is None:
        fired.append(MINI_SIGNALS[0])
    names = [material.name.lower() for material in model_materials(meshes)]
    for marker, token in zip(MINI_MATERIAL_MARKERS, MINI_SIGNALS[1:]):
        if any(marker in name for name in names):
            fired.append(token)
    return fired


def is_mini_model(context=None):
    """True when the selected model trips every mini signal - the three together, never two of them."""
    context = context or bpy.context
    meshes = model_meshes(model_object(context))
    return bool(meshes) and len(mini_signals(meshes)) == len(MINI_SIGNALS)


def model_class(context=None):
    """`"mini"` or `"full-size"` - the token a shader manifest's `uma_types` is written in.

    Two classes and not a boolean, because a manifest declares a list: a shader written for one class can say so, and
    one that some day suits both names both.
    """
    return MODEL_CLASSES[1] if is_mini_model(context) else MODEL_CLASSES[0]


def describe_mini(context=None):
    """One line for the console: the verdict, and which of the three signals said so.

    A model that trips one or two is named as such rather than quietly reported as full-size, because that is a signal
    that has moved under the detection and not a model the routing has no opinion about.
    """
    context = context or bpy.context
    obj = model_object(context)
    meshes = model_meshes(obj)
    if not meshes:
        return "no mesh selected, so nothing to detect"
    armature = model_armature(meshes)
    fired = mini_signals(meshes, armature)
    where = obj.name if obj is not None else "the model"
    rig = "%d bone(s)" % len(armature.data.bones) if armature is not None else "no armature"
    if len(fired) == len(MINI_SIGNALS):
        return "%s is a mini (%s; %s, %d material(s))" % (where, ", ".join(fired), rig,
                                                          len(model_materials(meshes)))
    if fired:
        missing = [token for token in MINI_SIGNALS if token not in fired]
        return ("%s trips %d of %d mini signals (%s) and not %s - it is treated as full-size"
                % (where, len(fired), len(MINI_SIGNALS), ", ".join(fired), ", ".join(missing)))
    return "%s is full-size (none of %d mini signals; %s)" % (where, len(MINI_SIGNALS), rig)


def facts(context=None):
    """`[(label, value, is_warning)]` - the rows the Model info box draws, all cheap enough to run on every redraw."""
    context = context or bpy.context
    obj = model_object(context)
    if obj is None:
        return [("Umaviewer", "no mesh selected", True)]
    root = model_root(obj)
    name = (root.name if root is not None else obj.name)
    version, metadata, morphs = export_version(root)
    if version is None:
        viewer, warn = "no version line in the model info", True
    else:
        viewer = "%s, metadata %s" % (version, metadata) if metadata else "%s, no metadata" % version
        warn = metadata is None
    layer_present = OUTLINE_NORMAL_LAYER in [item.name for item in obj.data.uv_layers]
    layers = "%s present" % OUTLINE_NORMAL_LAYER if layer_present else "%s absent" % OUTLINE_NORMAL_LAYER
    naming = MORPH_NAMES.get(morphs, morphs) if morphs else "unstated (older export)"
    return [("Model", name, False),
            ("Type", "chibi" if is_mini_model(context) else "big uma", False),
            ("Umaviewer", viewer, warn),
            ("Outline normals", layers, not layer_present),
            ("Morph names", naming, not morphs)]


def report_text(context=None):
    """The same rows as plain text."""
    return "\n".join("%s%s: %s" % ("! " if warning else "", label, value)
                     for label, value, warning in facts(context))


class UMASHADER_OT_model_info_report(bpy.types.Operator):
    """Copy the model info to the clipboard."""

    bl_idname = "uma.model_info_report"
    bl_label = "Copy model info"
    bl_options = {'REGISTER'}

    def execute(self, context):
        text = report_text(context)
        print("[uma_addon] model info:\n%s" % text)
        try:
            context.window_manager.clipboard = text
        except AttributeError:
            self.report({'WARNING'}, "no clipboard; the report is in the console")
            return {'CANCELLED'}
        self.report({'INFO'}, "model info copied")
        return {'FINISHED'}


def draw(layout, context=None):
    """The Model info box."""
    box = layout.box()
    header = box.row(align=True)
    header.label(text="Model info", icon='INFO')
    header.operator(UMASHADER_OT_model_info_report.bl_idname, text="", icon='COPYDOWN')
    for label, value, warning in facts(context):
        row = box.row(align=True)
        row.alert = warning
        row.label(text="%s: %s" % (label, value))
