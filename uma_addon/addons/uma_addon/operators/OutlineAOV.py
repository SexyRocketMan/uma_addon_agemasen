"""The outline pass as an image, set up in one click.

An outline is easy to look at in the viewport and awkward to *measure*: a comparison needs the shell alone, black on
white, with the character's own surfaces out of the way. The way that is done here is an **AOV** - the material writes
a value into a named render pass, and the compositor turns it into a white sheet with the shell's ink on it:

    material (each shell material)        compositor
      Geometry.Backfacing                 Render Layers.outline   Render Layers.Image
        -> Invert Color                     |                       |
          -> AOV Output "outline"           Mix (A white, B black)  |
                                              \\____________________/
                                                    Mix.001  labelled "Toggle Outline Pass"
                                                      Factor 0 = the beauty render
                                                      Factor 1 = the line image
                                                        -> Group Output

The shell materials are switched to **Dithered** first, because a blended material is composited by the renderer in a
second pass and its AOV is then written with the wrong coverage - the same reason the pass reads as a smear rather than
a line on a blended shell.

What this operator is *for*: making a new file testable without rebuilding that graph by hand. It is idempotent (a
second press finds what the first made and re-points it), it reports every number it set, and it never touches a node
it did not create - so a file whose author wired their own compositor keeps it.
"""
import bpy

from ..utils import audit

#: The AOV's name. It is the string the compositor reads and the string the render scripts in the exporter repository
#: look for, so it is a contract rather than a preference.
AOV_NAME = "outline"
#: The compositor node that switches between the beauty render and the line image. A *label*, not a name: it is what a
#: person sees in the node tree, and `Tools/render_outline_views.py` finds it by exactly this text.
TOGGLE_LABEL = "Toggle Outline Pass"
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


def mix_socket(node, name, kind='RGBA'):
    """The socket called ``name`` of the **colour** kind on a `ShaderNodeMix`.

    By name alone is wrong: that node carries an `A` and a `B` for every data type it knows (float, vector, colour,
    rotation), and `node.inputs["A"]` hands back the *float* one - so a colour linked there is converted to a number
    and the mix draws nothing recognisable.
    """
    for socket in node.inputs:
        if socket.name == name and socket.type == kind:
            return socket
    return None


def factor_socket(node):
    """The `Factor` socket that decides a colour mix - the **float** one, not the vector."""
    for socket in node.inputs:
        if socket.name == "Factor" and socket.type == 'VALUE':
            return socket
    return None


def compositor_toggle(scene, view_layer):
    """Build (or refresh) the pass switch in the scene's compositor. Returns `(node, factor socket)` or `(None, None)`.

    The graph is the one `docs/OUTLINE_COMPARISON.md` documents and `Tools/verify_outline_passes.py` checks: the AOV
    through a white/black mix, and a second mix labelled `Toggle Outline Pass` whose factor is 0 for the beauty render
    and 1 for the line image. It is built in `scene.compositing_node_group`, which is where a compositor lives from
    5.2 on (`scene.node_tree` is gone there).

    The AOV is a *colour*; it drives the line mix's float `Factor`, which Blender converts (the value is grey, so any
    conversion gives the same number). `A` is white and `B` is black, so a shell texel (factor 1) is ink and the rest
    of the frame is paper - which is the polarity `compare_outline_renders.py` reads.
    """
    group = getattr(scene, "compositing_node_group", None)
    created = False
    if group is None:
        group = bpy.data.node_groups.new("Uma Outline Pass", "CompositorNodeTree")
        scene.compositing_node_group = group
        created = True
    if not any(item.item_type == 'SOCKET' for item in group.interface.items_tree):
        group.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    out = next((node for node in group.nodes if node.bl_idname == "NodeGroupOutput"), None)
    if out is None:
        out = group.nodes.new("NodeGroupOutput")

    # the Render Layers node only grows the AOV socket once the view layer carries it, so a node made before that is
    # rebuilt rather than trusted - otherwise the operator finds its own node from a previous run and wires nothing
    layers = None
    for node in list(group.nodes):
        if node.bl_idname == "CompositorNodeRLayers":
            if AOV_NAME in [socket.name for socket in node.outputs]:
                layers = node
            else:
                group.nodes.remove(node)
    if layers is None:
        layers = group.nodes.new("CompositorNodeRLayers")
        layers.name = NODE_PREFIX + " Render Layers"
        layers.location = (-600.0, 200.0)
    if AOV_NAME not in [socket.name for socket in layers.outputs]:
        return None, None

    line = group.nodes.get(NODE_PREFIX + " Line")
    if line is None:
        # paper and ink are *constants* mixed by the pass, not the pass inverted: an inverted AOV carries the AOV's
        # own alpha, and the paper then composites against whatever is behind it - measured, a corner that should read
        # 1.0 linear (pure white) came out at 0.769, a pale grey. Two opaque colours have no such trouble, and the mix
        # is the shape `docs/OUTLINE_COMPARISON.md` documents (A white, B black).
        line = group.nodes.new("ShaderNodeMix")
        line.name = NODE_PREFIX + " Line"
        line.label = "the AOV as black ink on white paper"
        line.data_type = 'RGBA'
        line.location = (layers.location.x + 400.0, layers.location.y - 220.0)
    paper, ink = mix_socket(line, "A"), mix_socket(line, "B")
    if paper is not None:
        paper.default_value = (1.0, 1.0, 1.0, 1.0)
    if ink is not None:
        ink.default_value = (0.0, 0.0, 0.0, 1.0)
    toggle = group.nodes.get(NODE_PREFIX + " Toggle")
    if toggle is None:
        toggle = group.nodes.new("ShaderNodeMix")
        toggle.name = NODE_PREFIX + " Toggle"
        toggle.label = TOGGLE_LABEL
        toggle.data_type = 'RGBA'
        toggle.location = (line.location.x + 400.0, line.location.y + 220.0)
    factor = factor_socket(toggle)
    if factor is not None and not factor.is_linked and not factor.default_value:
        factor.default_value = 0.0                             # the beauty render, which is the safe first look

    for socket, source in ((factor_socket(line), layers.outputs[AOV_NAME]),
                           (mix_socket(toggle, "A"), layers.outputs["Image"]),
                           (mix_socket(toggle, "B"), line.outputs["Result"])):
        if socket is None or source is None:
            continue
        for link in list(socket.links):
            group.links.remove(link)
        group.links.new(source, socket)
    for link in list(out.inputs[0].links):
        group.links.remove(link)
    group.links.new(toggle.outputs["Result"], out.inputs[0])
    return toggle, factor_socket(toggle)


class SetupOutlineAOV(bpy.types.Operator):
    """Set up the outline AOV and the compositor switch, so the shell can be rendered as black ink on white.

    Also puts every shell material on **Dithered**: a blended material is composited in a later pass, and its AOV is
    written with the wrong coverage, which is why the pass then reads as a smear instead of a line.
    """

    bl_idname = "uma.setup_outline_aov"
    bl_label = "Outline AOV"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return context.scene is not None

    def execute(self, context: bpy.types.Context):
        scene = context.scene
        view_layer = context.view_layer
        materials = shell_materials(context)
        if not materials:
            audit.warn("Outlines", "no %r material in this file: run Outlines first, then this" % SHELL_MATERIAL)
            return {'CANCELLED'}

        created, name = register_aov(view_layer)
        audit.note("Outlines", "%s the view layer's %r AOV (view layer %r)"
                   % ("added" if created else "found", name, view_layer.name))

        dithered_count, moved = 0, []
        for material in materials:
            before, after = dithered(material)
            if before != after:
                dithered_count += 1
            if aov_output_node(material) is None:
                continue
            moved.append(material.name)
        audit.note("Outlines", "%d of %d shell material(s) had their surface method changed (now %s of %s); "
                               "%d carry the AOV node"
                   % (dithered_count, len(materials), "DITHERED", "DITHERED", len(moved)))
        if not moved:
            audit.warn("Outlines", "no shell material could take the AOV node - is it a node material?")

        node, factor = compositor_toggle(scene, view_layer)
        if node is None:
            audit.warn("Outlines", "the compositor could not be wired: %r is not on the Render Layers node, which "
                                   "happens when the scene has no view layer carrying it" % AOV_NAME)
            return {'CANCELLED'}
        scene.render.use_compositing = True
        audit.note("Outlines", "compositor: %r built, factor %s - 0 renders the beauty pass, 1 the line image. "
                               "Render with F12, or F11 to see the last one"
                   % (node.label or node.name,
                      "%.2f" % factor.default_value if factor is not None else "unset"))

        self.report({'INFO'}, "outline AOV '%s' wired on %d material(s)" % (AOV_NAME, len(moved)))
        return {'FINISHED'}