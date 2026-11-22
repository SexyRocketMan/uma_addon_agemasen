"""What version made the model, and whether it carries the outline normal set.

Two rows, both cheap enough for a panel redraw: the version line an export writes into its own model info, and whether
the outline normal layer is present.
"""
import re

import bpy

#: Where an exported outline normal set lands in Blender (`Umashader.OUTLINE_NORMAL_LAYER`).
OUTLINE_NORMAL_LAYER = "UV4"
_VERSION_LINE = re.compile(r"UmaViewer\s+([^\s,]+)", re.IGNORECASE)
_METADATA_LINE = re.compile(r"metadata format:\s*(\d+)", re.IGNORECASE)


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
    """`(version, metadata)` from the model info the export wrote, or `(None, None)` when it carries no version line.

    `mmd_tools` keeps a pmx's model info in **text datablocks** and stores only their names on the root
    (`comment_text` / `comment_e_text`), so the strings have to be looked up before they can be read.
    """
    mmd_root = getattr(root, "mmd_root", None)
    if mmd_root is None:
        return None, None
    parts = []
    for attribute in ("comment_text", "comment_e_text"):
        text = bpy.data.texts.get(str(getattr(mmd_root, attribute, "") or ""))
        if text is not None:
            parts.append(text.as_string())
    body = " ".join(parts)
    version = _VERSION_LINE.search(body)
    metadata = _METADATA_LINE.search(body)
    return (version.group(1) if version else None, metadata.group(1) if metadata else None)


def facts(context=None):
    """`[(label, value, is_warning)]` - two rows, both cheap enough to run on every redraw."""
    context = context or bpy.context
    obj = model_object(context)
    if obj is None:
        return [("Umaviewer", "no mesh selected", True)]
    version, metadata = export_version(model_root(obj))
    if version is None:
        viewer, warn = "no version line in the model info", True
    else:
        viewer = "%s, metadata %s" % (version, metadata) if metadata else "%s, no metadata" % version
        warn = metadata is None
    layer_present = OUTLINE_NORMAL_LAYER in [item.name for item in obj.data.uv_layers]
    layers = "%s absent" % OUTLINE_NORMAL_LAYER if not layer_present else "%s present" % OUTLINE_NORMAL_LAYER
    return [("Umaviewer", viewer, warn), ("Outline normals", layers, not layer_present)]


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
