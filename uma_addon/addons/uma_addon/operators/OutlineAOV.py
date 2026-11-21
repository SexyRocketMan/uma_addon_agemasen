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
import bpy

from ..utils import audit

#: The AOV's name. It is the string the compositor reads and the string the render scripts in the exporter repository
#: look for, so it is a contract rather than a preference.
AOV_NAME = "outline"
#: Every node this operator creates carries this prefix, so a re-run can find its own work and nothing else's.
NODE_PREFIX = "UMA_Outline AOV"
#: The materials that draw a shell. The library ships `Uma Outline Material`, and the cutout copies are named
#: `Uma Outline Material [<mask> ch<channel> <threshold>]`, so the prefix covers both.
SHELL_MATERIAL = "Uma Outline Material"


def shell_materials(context=None):
    """The materials the outline shell is drawn with: every `Uma Outline Material*` in the file.

    Name-based on purpose. The alternative - walk the outline modifiers and their meshes' slots - misses the material
    the group's `Set Material` node carries, which is the one a shell with no cut uses, and that is precisely the file
    someone sets the pass up in.
    """
    found = [material for material in bpy.data.materials if material.name.startswith(SHELL_MATERIAL)]
    if context is not None:
        worn = set()
        for obj in context.scene.objects:
            if obj.type != 'MESH':
                continue
            for slot in obj.material_slots:
                if slot.material is not None and slot.material.name.startswith(SHELL_MATERIAL):
                    worn.add(slot.material.name)
        if worn:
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
    """Write the outline **AOV** on every shell material, and leave the compositor alone.

    An outline is easy to look at and awkward to measure: the comparison work needs the shell on its own, and the way
    in is a named render pass - `Geometry.Backfacing -> Invert -> AOV Output("outline")` on each shell material, with
    the pass registered on the view layer. That is the whole of it. How the pass is *used* - into a mix, a file output,
    a comparison, an external image tool - is the author's decision, so no compositor node is created here; a scene
    that already has one keeps it untouched.

    The shell materials are switched to **Dithered** first, because a blended material is composited by the renderer in
    a second pass and its pass is then written with the wrong coverage.

    Idempotent: a second press finds what the first made and re-points it, and it never touches a node it did not
    create (everything it makes is named with `NODE_PREFIX`).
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
            audit.warn("Outlines", "no %r material in this file: run Outlines first, then this" % SHELL_MATERIAL)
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
                               "(Geometry.Backfacing -> Invert -> AOV Output)"
                   % (changed, len(materials), len(wired), AOV_NAME))
        if not wired:
            audit.warn("Outlines", "no shell material could take the AOV node - is it a node material?")
            return {'CANCELLED'}
        self.report({'INFO'}, "outline AOV '%s' wired on %d material(s); the compositor is yours to build"
                    % (AOV_NAME, len(wired)))
        return {'FINISHED'}
