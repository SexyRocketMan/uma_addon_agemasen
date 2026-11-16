"""Add a mask cutout to the shipped `Uma Outlines` group.

    blender --background --factory-startup --python .tools/add_outline_cutout.py -- [--library <blend>]

The shell is geometry: it is a displaced copy of the mesh, so a hole the material cuts is a hole the shell
still covers. The game has no such problem - its outline is a second pass in the same shader and re-runs the
same `discard` (see `docs/OUTLINES.md`). This puts the same decision into the shell as a *geometry* deletion,
so the mask is evaluated per texel on the near and the far side of the shell alike, and the outline material
stays a single shared datablock.

Writes `uma_addon/addons/uma_addon/operators/shaders/Umashaders-0.2.6.blend` in place, with Blender 5.2 (the
library is stamped 5.2; older Blenders cannot read it). Idempotent: everything it creates is removed first, so
re-running it on an already-patched library lands on the same graph.

The mechanism it adds, and the two routes that do not work - both measured, both silent when they fail:

* `UMA Outline Cutout` takes the image, the channel (0-3), a threshold and an `Enabled` switch, and answers
  "is this face over a hole". `Enabled` defaults to false, so a mask that nobody configured cuts nothing.
* An image cannot be set on the modifier: `modifier.properties.inputs[identifier]` is an `IDPropertyGroup`,
  and `entry["value"] = image` reports success while binding nothing.
* Nor on the copy's `Mask` interface default: a modifier stores a value for every input it has, `None` for an
  image, and that `None` shadows the group default. Setting it on the `UMA Outline Cutout` *instance* inside a
  per-mask copy is what works, which is what `Tools/verify_outline_cutout.py` in the viewer checkout does.
"""
import os
import sys

import bpy

LIBRARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "uma_addon", "addons", "uma_addon",
                       "operators", "shaders", "Umashaders-0.2.6.blend")
if "--library" in sys.argv:
    LIBRARY = sys.argv[sys.argv.index("--library") + 1]
CUTOUT = "UMA Outline Cutout"
MARK = "UMA_Cutout"
#: The face attribute the shading step writes to say "this face may be cut". One shell, one mask per character,
#: so the scope has to live in the mesh rather than in the modifier: see the note where the cut is wired in.
CUTOUT_ATTRIBUTE = "uma_cutout"

bpy.ops.wm.open_mainfile(filepath=LIBRARY)
outline = bpy.data.node_groups["Uma Outlines"]


def new_node(tree, idnames):
    """Create the first of ``idnames`` this Blender knows; geometry trees do not take every shader node."""
    for idname in idnames:
        try:
            return tree.nodes.new(idname)
        except RuntimeError:
            continue
    sys.exit("none of %s is available here" % (idnames,))


# --- 1. unhook a previous run, then rebuild the cutout group --------------------------------------------
# The group cannot be deleted while the shell graph still holds an instance of it, so the nodes come out first.
outline = bpy.data.node_groups["Uma Outlines"]
flip = outline.nodes["Flip Faces"]
join = outline.nodes["Join Geometry"]
taken = None
for socket in join.inputs:
    if any(link.from_node.name == "Geometry to Instance" for link in socket.links):
        taken = socket                       # the multi-input socket: surface branch and shell branch both
        break
if taken is None:
    taken = join.inputs[0]
for link in list(taken.links):
    if link.from_node == flip or link.from_node.name.startswith(MARK):
        outline.links.remove(link)
for node in [n for n in outline.nodes if n.name.startswith(MARK)]:
    outline.nodes.remove(node)

if CUTOUT in bpy.data.node_groups:
    old = bpy.data.node_groups[CUTOUT]
    if old.users:
        sys.exit("refusing: %s still has %d users" % (CUTOUT, old.users))
    bpy.data.node_groups.remove(old)

cut = bpy.data.node_groups.new(CUTOUT, 'GeometryNodeTree')
socks = cut.interface
socks.new_socket("Mask", in_out='INPUT', socket_type='NodeSocketImage')
s = socks.new_socket("Channel", in_out='INPUT', socket_type='NodeSocketInt')
s.default_value, s.min_value, s.max_value = 2, 0, 3          # 2 = blue, the channel the article calls Cutoff
s = socks.new_socket("Threshold", in_out='INPUT', socket_type='NodeSocketFloat')
s.default_value, s.min_value, s.max_value = 0.5, 0.0, 1.0
s = socks.new_socket("Enabled", in_out='INPUT', socket_type='NodeSocketBool')
s.default_value = False                                       # an unconfigured mask must cut nothing
socks.new_socket("Selection", in_out='OUTPUT', socket_type='NodeSocketBool')

gi = cut.nodes.new("NodeGroupInput")
go = cut.nodes.new("NodeGroupOutput")

uv = cut.nodes.new("GeometryNodeInputNamedAttribute")
uv.data_type = 'FLOAT_VECTOR'
uv.inputs["Name"].default_value = "UVMap"

img = cut.nodes.new("GeometryNodeImageTexture")
img.interpolation = 'Closest'                                 # the mask is a decision, not a gradient
sep = new_node(cut, ("FunctionNodeSeparateColor", "ShaderNodeSeparateColor"))
idx = cut.nodes.new("GeometryNodeIndexSwitch")
idx.data_type = 'FLOAT'
while len(idx.index_switch_items) < 4:
    idx.index_switch_items.new()
cmp = cut.nodes.new("FunctionNodeCompare")
cmp.data_type, cmp.operation = 'FLOAT', 'LESS_THAN'
and_ = cut.nodes.new("FunctionNodeBooleanMath")
and_.operation = 'AND'

cut.links.new(gi.outputs["Mask"], img.inputs["Image"])
cut.links.new(uv.outputs["Attribute"], img.inputs["Vector"])
cut.links.new(img.outputs["Color"], sep.inputs["Color"])
# `Index Switch`'s first socket is `Index`, so its items are named "0".."3" - indexing by position puts the
# channels one socket off (measured: Alpha ended up unlinked and every texel compared against the wrong one).
for channel, socket in (("Red", "0"), ("Green", "1"), ("Blue", "2"), ("Alpha", "3")):
    cut.links.new(sep.outputs[channel] if channel != "Alpha" else img.outputs["Alpha"], idx.inputs[socket])
cut.links.new(gi.outputs["Channel"], idx.inputs["Index"])
cut.links.new(idx.outputs["Output"], cmp.inputs["A"])
cut.links.new(gi.outputs["Threshold"], cmp.inputs["B"])
cut.links.new(cmp.outputs["Result"], and_.inputs[0])
cut.links.new(gi.outputs["Enabled"], and_.inputs[1])
cut.links.new(and_.outputs[0], go.inputs["Selection"])

# --- 2. wire it into the shell -------------------------------------------------------------------------
# `Join Geometry` is a *multi-input* socket in 5.2: the surface branch and the shell branch are two links on
# one socket, and `inputs["Geometry"]` is that socket. A new link does not replace the surface (measured: it
# joins it), so the shell only has to be re-hooked from `Flip Faces` to the delete, on the socket it came from.
have = [i.name for i in outline.interface.items_tree if i.item_type == 'SOCKET' and i.in_out == 'INPUT']
if "Mask" not in have:
    outline.interface.new_socket("Mask", in_out='INPUT', socket_type='NodeSocketImage')
if "Mask Channel" not in have:
    s = outline.interface.new_socket("Mask Channel", in_out='INPUT', socket_type='NodeSocketInt')
    s.default_value, s.min_value, s.max_value = 2, 0, 3
if "Mask Threshold" not in have:
    s = outline.interface.new_socket("Mask Threshold", in_out='INPUT', socket_type='NodeSocketFloat')
    s.default_value, s.min_value, s.max_value = 0.5, 0.0, 1.0
if "Mask Cutout" not in have:
    s = outline.interface.new_socket("Mask Cutout", in_out='INPUT', socket_type='NodeSocketBool')
    s.default_value = False

group = outline.nodes.new("GeometryNodeGroup")
group.node_tree = cut
group.name, group.label = MARK + " Mask", "cut the shell where the surface is cut out"
delete = outline.nodes.new("GeometryNodeDeleteGeometry")
delete.name, delete.domain = MARK + " Delete", 'FACE'

gin = None
for n in outline.nodes:
    if n.type == 'GROUP_INPUT' and any(o.name == "Mask" for o in n.outputs):
        gin = n
        break
assert gin is not None, "no group input node carries the Mask socket"
for src, dst in (("Mask", "Mask"), ("Mask Channel", "Channel"),
                 ("Mask Threshold", "Threshold"), ("Mask Cutout", "Enabled")):
    outline.links.new(gin.outputs[src], group.inputs[dst])

outline.links.new(flip.outputs["Mesh"], delete.inputs["Geometry"])
outline.links.new(delete.outputs["Geometry"], taken)

# The ship-time character is *one* mesh with body, face, hair and tail on it, so it has one shell and one
# modifier - and therefore one mask. A body mask sampled at the hair's UVs would cut holes in the hair, so the
# cut is scoped per face: the shading step marks the faces whose material carries that same mask with
# `uma_cutout` = 1, and everything else is never cut whatever the mask says at its UVs.
marked = outline.nodes.new("GeometryNodeInputNamedAttribute")
marked.name, marked.label = MARK + " Marked", "only the faces the shading step marked"
marked.data_type = 'FLOAT'
marked.inputs["Name"].default_value = CUTOUT_ATTRIBUTE
is_marked = outline.nodes.new("FunctionNodeCompare")
is_marked.name = MARK + " Marked Is Set"
is_marked.data_type, is_marked.operation = 'FLOAT', 'GREATER_THAN'
is_marked.inputs["B"].default_value = 0.5
both = outline.nodes.new("FunctionNodeBooleanMath")
both.name = MARK + " Selection"
both.operation = 'AND'
outline.links.new(marked.outputs["Attribute"], is_marked.inputs["A"])
outline.links.new(group.outputs["Selection"], both.inputs[0])
outline.links.new(is_marked.outputs["Result"], both.inputs[1])
outline.links.new(both.outputs[0], delete.inputs["Selection"])

group.location = (flip.location.x - 60, flip.location.y - 300)
delete.location = (flip.location.x + 220, flip.location.y)
marked.location = (flip.location.x - 60, flip.location.y - 520)
is_marked.location = (flip.location.x + 160, flip.location.y - 520)
both.location = (flip.location.x + 380, flip.location.y - 380)

bpy.ops.wm.save_mainfile(filepath=LIBRARY)
print("saved", LIBRARY)
print("outline inputs:", [i.name for i in outline.interface.items_tree
                          if i.item_type == 'SOCKET' and i.in_out == 'INPUT'])
print("join socket:", [(socket.name, [link.from_node.name for link in socket.links])
                       for socket in join.inputs])
print("cutout inputs:", [i.name for i in cut.interface.items_tree
                         if i.item_type == 'SOCKET' and i.in_out == 'INPUT'])

