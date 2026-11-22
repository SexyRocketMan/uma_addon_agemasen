"""What a character carries that decides how it shades and outlines, in one place.

A thin or missing outline is usually a fact about the model - no exported outline normal set, no vertex colour to read
the width from - rather than a defect in the shell. This reads those facts off the scene with the same functions the
outline step uses, so the panel cannot disagree with the run.
"""
import os

import bpy

from . import ShaderManifest
from .Umashader import (OUTLINE_THICKNESS, SHELL_SLOT_ATTRIBUTE, exported_outline_normals,
                        exported_outline_width, outline_direction_absence, outline_width_coverage)

#: Blender's own colour-slot count. The vertex colour the game's width comes from is packed into `UV3`.
COLOUR_LAYER = "UV3"


def addon_version():
    """The add-on's manifest version and edition, or "unknown" outside a registered install."""
    try:
        from .. import AGEMASEN_EDITION, _manifest_version
        return "%s, %s" % (_manifest_version(), AGEMASEN_EDITION.split(" (")[0])
    except Exception:                                            # noqa: BLE001 - a label, never a failure
        return "unknown"


def character(context):
    """The character's root and its meshes, widest first, resolved the way the shading run resolves them."""
    try:
        from .UmaShaderControl import character_objects
        root, found = character_objects(context)
    except Exception:                                            # noqa: BLE001 - this only feeds labels
        root, found = None, []
    meshes = [obj for obj in found if obj is not None and obj.type == 'MESH']
    if not meshes:
        active = getattr(context, "active_object", None)
        meshes = [active] if active is not None and active.type == 'MESH' else []
    return root, sorted(meshes, key=lambda obj: -len(obj.data.polygons))


def _textures():
    """`(present, missing)` for the file-backed images in the scene."""
    images = [image for image in bpy.data.images if image.source == 'FILE' and image.filepath]
    missing = [image.name for image in images
               if not os.path.exists(bpy.path.abspath(image.filepath))]
    return len(images) - len(missing), missing


def _morphs(root, meshes):
    """Vertex morphs on the model's root and shape keys in the scene."""
    morphs = 0
    mmd_root = getattr(root, "mmd_root", None)
    if mmd_root is not None:
        try:
            morphs = len(mmd_root.vertex_morphs)
        except (AttributeError, TypeError):
            morphs = 0
    keys = 0
    for obj in meshes:
        shape_keys = getattr(obj.data, "shape_keys", None)
        if shape_keys is not None:
            keys += max(0, len(shape_keys.key_blocks) - 1)
    return morphs, keys


def _width_route(body):
    """Which width the shell gets, and why - the line the outline step would follow for this mesh."""
    if body is None:
        return "no mesh", True
    widths, report = exported_outline_width(body)
    if widths is not None:
        return report, False
    coverage = outline_width_coverage(body, COLOUR_LAYER)
    if coverage is not None and coverage >= 0.25:
        return ("%s; %s carries a usable width (%.0f%% of the mesh)" % (report, COLOUR_LAYER, coverage * 100), False)
    return "%s; neutral width %.2f" % (report, 0.25), True


def facts(context=None):
    """`[(label, value, is_warning)]` for the scene's character."""
    context = context or bpy.context
    rows = [("Add-on", addon_version(), False)]
    manifest, problems = ShaderManifest.active(context)
    if manifest is None:
        rows.append(("Shader", "; ".join(problems or ["no manifest"]), True))
    else:
        blend = ShaderManifest.blend_path(manifest["blend"])
        outline = manifest.get("outline") or {}
        library = ShaderManifest.blend_path(outline["blend"]) if outline.get("blend") else ""
        absent = [path for path in (blend, library) if path and not os.path.exists(path)]
        rows.append(("Shader", "%s, %d material role(s)" % (manifest["id"],
                                                           len(manifest.get("materials") or {})), False))
        if absent:
            rows.append(("Shader library", "missing %s" % ", ".join(os.path.basename(p) for p in absent), True))

    root, meshes = character(context)
    body = meshes[0] if meshes else None
    if root is not None:
        rows.append(("Character", "%s, %d mesh(es)" % (root.name, len(meshes)), False))
    elif body is None:
        rows.append(("Character", "no mesh selected and none found", True))
    if body is not None:
        layers = [layer.name for layer in body.data.uv_layers]
        rows.append(("Mesh", "%s, %d face(s), %d slot(s), UV %s"
                     % (body.name, len(body.data.polygons), len(body.data.materials),
                        ", ".join(layers) or "none"), False))
        rows.append(("Outline normals", "exported set present" if exported_outline_normals(body)
                     else (outline_direction_absence(body) or "absent"), not exported_outline_normals(body)))
        route, warn = _width_route(body)
        rows.append(("Outline width", route, warn))
        outline = (manifest or {}).get("outline") or {}
        modifier = body.modifiers.get(outline.get("modifier") or "") if outline.get("modifier") else None
        attribute = body.data.attributes.get(SHELL_SLOT_ATTRIBUTE)
        if modifier is None:
            rows.append(("Shell", "not built", False))
        else:
            group = modifier.node_group
            shelled = without = masks = 0
            if attribute is not None:
                values = [entry.value for entry in attribute.data]
                shelled = sum(1 for value in values if value >= 0)
                without = len(values) - shelled
                # the masks are the shell slots that are not the plain shell material's own slot
                plain = next((index for index, material in enumerate(body.data.materials)
                              if material is not None and material.name.startswith("Uma Outline Material")), None)
                masks = len({value for value in values if value >= 0 and value != plain})
            rows.append(("Shell", "%s, %d face(s) shelled (%d without), %d mask(s), thickness %.2f"
                         % (group.name if group is not None else "no group", shelled, without, masks,
                            OUTLINE_THICKNESS), False))

    morphs, keys = _morphs(root, meshes)
    rows.append(("Morphs", "%d vertex morph(s) on the model, %d shape key(s) in the scene" % (morphs, keys), False))
    present, missing = _textures()
    rows.append(("Textures", "%d loaded, %d missing file(s)" % (present, len(missing)), bool(missing)))
    if missing:
        rows.append(("Missing", ", ".join(sorted(missing)[:6]) + (" ..." if len(missing) > 6 else ""), True))
    return rows


def report_text(context=None):
    """The same facts as plain text, for a bug report or a comparison run."""
    lines = []
    for label, value, warning in facts(context):
        lines.append("%s%s: %s" % ("! " if warning else "", label, value))
    return "\n".join(lines)


class UMASHADER_OT_model_info_report(bpy.types.Operator):
    """Copy the model report to the clipboard and the console."""

    bl_idname = "uma.model_info_report"
    bl_label = "Copy model report"
    bl_options = {'REGISTER'}

    def execute(self, context):
        text = report_text(context)
        for line in text.splitlines():
            print("[uma_addon] %s" % line)
        try:
            context.window_manager.clipboard = text
        except AttributeError:
            self.report({'WARNING'}, "no clipboard; the report is in the console")
            return {'CANCELLED'}
        self.report({'INFO'}, "model report copied (%d lines)" % len(text.splitlines()))
        return {'FINISHED'}


def draw(layout, context=None):
    """The Model info box: one row per fact, warnings marked."""
    box = layout.box()
    header = box.row(align=True)
    header.label(text="Model info", icon='INFO')
    header.operator(UMASHADER_OT_model_info_report.bl_idname, text="", icon='COPYDOWN')
    for label, value, warning in facts(context):
        row = box.row(align=True)
        row.alert = warning
        row.label(text="%s: %s" % (label, value))
