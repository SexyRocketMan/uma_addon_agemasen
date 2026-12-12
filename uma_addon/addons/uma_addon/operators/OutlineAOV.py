"""The outline pass as a render pass, with one click.

An outline is easy to look at in the viewport and awkward to *measure*: a comparison needs the shell alone, with the
character's own surfaces out of the way. The way in is an **AOV** - the material writes a value into a named pass:

    Geometry.Backfacing -> Invert Color -> AOV Output "outline"      (on every shell material)

`Geometry.Backfacing` is 1 on the side of a shell that faces away from the camera, which for a flipped hull is the side
that is seen; the invert turns that into "ink where the shell is drawn". The pass is registered on the view layer as a
colour AOV named `outline`.

**The compositor is deliberately not touched.** How the pass is used - through a mix, a file output, a comparison, an
external image tool - is the file author's decision, and a scene that already has a compositor keeps it exactly as it
was. This operator writes the pass and stops.

The shell materials are switched to **Dithered** first: a blended material is composited by the renderer in a later
pass, and its pass is then written with the wrong coverage.
"""
import re

import bpy

from ..utils import audit

#: The AOV's name. It is the string the compositor reads and the string the render scripts in the exporter repository
#: look for, so it is a contract rather than a preference.
AOV_NAME = "outline"
#: Every node this operator creates carries this prefix, so a re-run can find its own work and nothing else's.
NODE_PREFIX = "UMA_Outline AOV"
#: The name the shipped library gives the material its shell draws with. A shader names its own, so this is the
#: fallback for a scene with no manifest in reach, not the rule: `master_names` reads every installed shader's
#: `[outline] material` through its `role_materials`. Measured: a character shaded with the third-party library draws
#: its shell with `rating:shader outlines`, and a test on this name alone found no shell at all, so the operator
#: refused to run on exactly the file it was pointed at.
SHELL_MATERIAL = "Uma Outline Material"
#: What the group and the modifier are called when no manifest is readable, for the same reason.
DEFAULT_OUTLINE_GROUP = "Uma Outline v2"
DEFAULT_OUTLINE_MODIFIER = "Uma Outlines"


def outlines_named():
    """`[(group, modifier, material)]` for every installed shader's `[outline]` block.

    Read from the manifests, so a shader dropped into `operators/shaders/` brings its own shell material and its own
    group name and nothing here has to know about it.
    """
    fallback = [(DEFAULT_OUTLINE_GROUP, DEFAULT_OUTLINE_MODIFIER, SHELL_MATERIAL)]
    try:
        from . import ShaderManifest
        manifests = ShaderManifest.available() or {}
    except Exception:                                            # noqa: BLE001 - the shipped default still works
        return fallback
    found = []
    for manifest in manifests.values():
        outline = (manifest or {}).get("outline") or {}
        group = outline.get("group")
        if not group:
            continue
        role = outline.get("material") or ""
        found.append((group, outline.get("modifier") or "",
                      (manifest.get("role_materials") or {}).get(role) or ""))
    return found or fallback


def master_names():
    """The stem of every outline material the installed shaders draw their shell with."""
    names = {SHELL_MATERIAL}
    for _group, _modifier, material in outlines_named():
        if material:
            names.add(material)
    return names


def stem(name):
    """A material's name without Blender's `.NNN` duplicate suffix and without a `[<mask> ch2 <threshold>]` tag."""
    return re.sub(r"\.\d{3}$", "", (name or "").split(" [", 1)[0])


def is_shell_name(name):
    """True for a shell material, its duplicate copies and its per-mask cutout copies; False for a group name."""
    return stem(name) in master_names()


def _stored_input(modifier, identifier):
    """The value a geometry-nodes modifier keeps for one interface socket, on 4.2 through 5.3.

    Blender 5.2 moved those inputs from ID properties on the modifier to `modifier.properties.inputs[identifier]`,
    and the ID-property path raises `TypeError` there rather than answering. A socket with no stored value yet
    answers None: the modifier keeps only what has been set on it.
    """
    inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
    if inputs is not None and identifier in inputs.keys():
        try:
            return inputs[identifier]["value"]
        except KeyError:
            return None
    try:
        return modifier[identifier]
    except (KeyError, TypeError):
        return None


def _group_materials(tree, depth=0, limit=4, found=None):
    """The materials the `Set Material` nodes inside a tree hold, following nested groups to ``limit``."""
    found = [] if found is None else found
    if tree is None or depth > limit:
        return found
    for node in tree.nodes:
        if node.type == 'SET_MATERIAL':
            socket = node.inputs.get("Material")
            material = getattr(socket, "default_value", None) if socket is not None else None
            if isinstance(material, bpy.types.Material):
                found.append(material)
        elif node.type == 'GROUP' and node.node_tree is not None:
            _group_materials(node.node_tree, depth + 1, limit, found)
    return found


def worn_shells(context=None):
    """The materials the shells in this scene draw with, from the outline modifiers themselves.

    A modifier is one of this add-on's outline shells when its node group is named like a manifest's `[outline] group`
    (`Uma Outline v2`, or a `[cutout]` copy of it) or when it carries the manifest's `outline modifier` name. What that
    shell draws with is then on its own material socket, and in the `Set Material` node inside the group - the second
    is the one a shell with no cut uses, and it is set even when no material slot holds it.
    """
    targets = outlines_named()
    objects = context.scene.objects if context is not None else bpy.data.objects
    found = []
    for obj in objects:
        if obj.type != 'MESH':
            continue
        for modifier in obj.modifiers:
            if modifier.type != 'NODES' or modifier.node_group is None:
                continue
            group = modifier.node_group.name
            if not any(group.startswith(entry[0]) or (entry[1] and modifier.name == entry[1])
                       for entry in targets):
                continue
            for item in modifier.node_group.interface.items_tree:
                if getattr(item, "item_type", "") != 'SOCKET' or item.in_out != 'INPUT':
                    continue
                if getattr(item, "socket_type", "") != 'NodeSocketMaterial':
                    continue
                material = _stored_input(modifier, item.identifier)
                if isinstance(material, bpy.types.Material):
                    found.append(material)
            found.extend(_group_materials(modifier.node_group))
    return found


def shell_materials(context=None):
    """The materials the outline shell is drawn with: what the shells wear first, then what the manifests name.

    A name test alone is wrong in both directions. It missed a third-party shader entirely - its shell material is
    `rating:shader outlines`, so a prefix test on the shipped name found nothing and the operator refused to run - and
    it cannot tell a material a shell draws with from one that merely shares a prefix. The modifiers are read first
    because they say what is *actually* drawn; the manifest names are the second route, for a file whose modifier was
    renamed or whose shell material has no slot yet.
    """
    found, seen = [], set()

    def take(material):
        if material is not None and material.node_tree is not None and material.name not in seen:
            seen.add(material.name)
            found.append(material)

    for material in worn_shells(context):
        take(material)
    names = master_names()
    for material in bpy.data.materials:
        if stem(material.name) in names:
            take(material)
    if context is not None and found:
        worn = {material.name for material in worn_shells(context)}
        found.sort(key=lambda material: (material.name not in worn, material.name))
    return found


def dithered(material):
    """Put a shell material on the **Dithered** surface method. Returns `(before, after)` as strings."""
    before = str(getattr(material, "surface_render_method", getattr(material, "blend_method", "")))
    if hasattr(material, "surface_render_method"):
        material.surface_render_method = 'DITHERED'
    if hasattr(material, "blend_method"):
        # the legacy field, still what 4.x files carry; setting both keeps a downgraded file consistent
        try:
            material.blend_method = 'DITHERED'
        except TypeError:                                    # pragma: no cover - pre-4.2 spelling
            pass
    after = str(getattr(material, "surface_render_method", getattr(material, "blend_method", "")))
    return before, after


def aov_output_node(material):
    """Wire `Geometry.Backfacing -> Invert -> AOV Output("outline")` into a material. Returns the output node."""
    tree = material.node_tree
    if tree is None:
        return None
    output = tree.nodes.get(NODE_PREFIX + " Output")
    geometry = tree.nodes.get(NODE_PREFIX + " Backfacing")
    invert = tree.nodes.get(NODE_PREFIX + " Invert")
    if output is None:
        output = tree.nodes.new("ShaderNodeOutputAOV")
        output.name = NODE_PREFIX + " Output"
        output.label = "%s: the shell as ink" % AOV_NAME
        output.aov_name = AOV_NAME
    if geometry is None:
        geometry = tree.nodes.new("ShaderNodeNewGeometry")
        geometry.name = NODE_PREFIX + " Backfacing"
        geometry.label = "1 on the side the shell is seen from"
    if invert is None:
        invert = tree.nodes.new("ShaderNodeInvert")
        invert.name = NODE_PREFIX + " Invert"
        invert.label = "ink where the shell is drawn"
    # re-point every run, so a node moved by hand is put back rather than trusted
    for link in list(invert.inputs["Color"].links):
        tree.links.remove(link)
    for link in list(output.inputs["Color"].links):
        tree.links.remove(link)
    tree.links.new(geometry.outputs["Backfacing"], invert.inputs["Color"])
    tree.links.new(invert.outputs["Color"], output.inputs["Color"])
    geometry.location = (-600.0, -400.0)
    invert.location = (-380.0, -400.0)
    output.location = (-160.0, -400.0)
    return output


def register_aov(view_layer):
    """Make sure the view layer carries the `outline` colour AOV. Returns `(created, name)`."""
    for entry in view_layer.aovs:
        if entry.name == AOV_NAME:
            return False, entry.name
    entry = view_layer.aovs.add()
    entry.name = AOV_NAME
    entry.type = 'COLOR'
    return True, entry.name


class SetupOutlineAOV(bpy.types.Operator):
    """Write the outline pass on every shell material - ink where the shell is drawn - and register it on the view
    layer as the AOV `outline`.

    The shell materials are switched to Dithered first, which the pass needs for the right coverage; the compositor is
    left alone, so how the pass is used is yours to build.
    """

    bl_idname = "uma.setup_outline_aov"
    bl_label = "Outline AOV"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return context.scene is not None

    def execute(self, context: bpy.types.Context):
        view_layer = context.view_layer
        materials = shell_materials(context)
        if not materials:
            audit.warn("Outlines", "no shell material in this file (looked for %s): run Outlines first, then this"
                       % ", ".join(sorted(repr(name) for name in master_names())))
            return {'CANCELLED'}

        created, name = register_aov(view_layer)
        audit.note("Outlines", "%s the view layer's %r AOV (view layer %r)"
                   % ("added" if created else "found", name, view_layer.name))

        changed, wired = 0, []
        for material in materials:
            before, after = dithered(material)
            if before != after:
                changed += 1
            if aov_output_node(material) is None:
                continue
            wired.append(material.name)
        audit.note("Outlines", "%d of %d shell material(s) switched to DITHERED; %d write the %r pass "
                               "(Geometry.Backfacing -> Invert -> AOV Output): %s"
                   % (changed, len(materials), len(wired), AOV_NAME, ", ".join(wired[:4])))
        if not wired:
            audit.warn("Outlines", "no shell material could take the AOV node - is it a node material?")
            return {'CANCELLED'}
        self.report({'INFO'}, "outline AOV '%s' wired on %d material(s); the compositor is yours to build"
                    % (AOV_NAME, len(wired)))
        return {'FINISHED'}
