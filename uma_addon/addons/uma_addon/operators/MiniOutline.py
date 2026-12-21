"""The chibi outline shell built from per-vertex directions, rather than `Solidify` pushing along vertex normals.

    from . import MiniOutline
    MiniOutline.write_directions(obj)                      # the two attributes the group reads
    MiniOutline.add_nodes(obj, MiniOutline.outline_group(material), thickness)

**Why this exists next to the `Solidify` shell.** `Solidify` offsets every vertex along its own normal, which is wrong
twice on a chibi. A pmx stores one vertex per (position, normal, uv), so a hair tip is several vertices at one point and
the line forks into one prong per vertex - that is what the weld in `AddonOperators` answers. And a **thin sheet** - a
ribbon, a lace strip - has its front and back faces a fraction of a millimetre apart with opposed normals, where any
merge that is wide enough to close a hair tip also joins the sheet's two sides into one surface and the shell bridges
across it.

This module solves the direction instead of the topology: a vertex's direction is the **area-weighted sum of its
adjacent face normals**, so on a doubled sheet the two sides cancel, and a direction that cancels is replaced by
"outward from the centre of my cluster of coincident vertices" - which points each side away from the sheet. The width
is per vertex too, read from `UV3` (the game's own outline width, which a chibi export carries) with a floor so no part
goes lineless.

The pieces, in the order a caller uses them:

| function | what it does |
|---|---|
| `write_directions(obj)` | writes `mini_outline_dir` (`FLOAT_VECTOR`, point) and `mini_outline_width` (`FLOAT`, point) |
| `outline_group(material)` | the `Mini Outline Shell Dir` geometry group: flip, push by `direction x width x Thickness`, paint, join |
| `thickness_group` / `shell_only_group` | per-thickness copies, the second without the original geometry (the sealed face uses it) |
| `add_nodes(obj, group, thickness)` | a `NODES` modifier named `Mini Outline` on that copy |
| `bake_shell(obj, material, thickness)` | the same shell as real geometry, for a mesh the group cannot serve |

Everything here was ported from the patched add-on a tester sent (`uma_addon-2.40.3`, `operators/AddonOperators.py`),
where it is the *primary* route and `Solidify` the fallback. The names follow this repository's `FIXMINI_*` convention;
the arithmetic is theirs.
"""
import bmesh
import bpy
from mathutils import Vector
from mathutils import kdtree as mathutils_kdtree

from .AddonOperators import FIXMINI_OUTLINE_MODIFIER, FIXMINI_OUTLINE_THICKNESS

#: The group, the two attributes it reads, and the direction solver's own constants.
FIXMINI_OUTLINE_GROUP = "Mini Outline Shell Dir"
FIXMINI_DIRECTION_ATTRIBUTE = "mini_outline_dir"
FIXMINI_WIDTH_ATTRIBUTE = "mini_outline_width"
#: Vertices within this distance are the same point: a pmx splits one point into several for its normals and uvs.
FIXMINI_CLUSTER_DISTANCE = 1e-5
#: A summed direction shorter than this share of the summed area has cancelled - the sheet case - and falls back.
FIXMINI_CANCEL_RATIO = 0.35
#: No vertex's line may go below this share of the widest, and the width is smoothed this many times across clusters.
FIXMINI_WIDTH_FLOOR = 0.3
FIXMINI_WIDTH_SMOOTH = 2


def compute_directions(obj):
    """One direction per vertex: the area-weighted normal sum, or outward from the cluster when that cancels.

    Returns `None` for a mesh with no vertices. The fallback is what makes a thin sheet work: its two sides' normals
    sum to nearly nothing, and the remaining vector points away from the centre of the coincident cluster, so each side
    is pushed away from the sheet rather than into it.
    """
    mesh = obj.data
    verts = mesh.vertices
    count = len(verts)
    if count == 0:
        return None

    weighted = [Vector((0.0, 0.0, 0.0)) for _ in range(count)]
    centres = [Vector((0.0, 0.0, 0.0)) for _ in range(count)]
    area = [0.0] * count
    hits = [0] * count
    for polygon in mesh.polygons:
        push = polygon.normal * polygon.area
        for index in polygon.vertices:
            weighted[index] += push
            centres[index] += polygon.center
            area[index] += polygon.area
            hits[index] += 1

    tree = mathutils_kdtree.KDTree(count)
    for vertex in verts:
        tree.insert(vertex.co, vertex.index)
    tree.balance()

    # Each vertex's own surface normal: which side of a sheet it is on.
    own = [(weighted[i] if weighted[i].length > 1e-12 else verts[i].normal).normalized() for i in range(count)]

    result = [None] * count
    for i in range(count):
        if result[i] is not None:
            continue
        members = [index for _, index, _ in tree.find_range(verts[i].co, FIXMINI_CLUSTER_DISTANCE)]
        total = Vector((0.0, 0.0, 0.0))
        centre = Vector((0.0, 0.0, 0.0))
        size = 0.0
        touching = 0
        for m in members:
            total += weighted[m]
            centre += centres[m]
            size += area[m]
            touching += hits[m]
        direction = total.copy()
        if size <= 0.0 or direction.length < FIXMINI_CANCEL_RATIO * size:
            if touching:
                outward = verts[i].co - centre / touching
                if outward.length > 1e-9:
                    direction = outward
        if direction.length < 1e-12:
            direction = verts[i].normal.copy()
        if direction.length < 1e-12:
            direction = Vector((0.0, 0.0, 1.0))
        direction.normalize()
        for m in members:
            # One shared direction must not push a vertex into its own surface: on a doubled sheet (a frill, a skirt
            # layer) that drives one side's shell through the other side and the line colour shows on the cloth.
            if direction.dot(own[m]) > 0.0:
                result[m] = direction
            else:
                result[m] = _side_direction(verts[m].co, m, members, own, weighted, centres, area, hits)
    return result


def _side_direction(co, vertex, members, own, weighted, centres, area, hits):
    """The direction for one side of a sheet: its side's normal, leaning outward in-plane at an open edge."""
    side = [n for n in members if n == vertex or own[n].dot(own[vertex]) > 0.0]
    normal = sum((weighted[n] for n in side), Vector((0.0, 0.0, 0.0)))
    normal = normal.normalized() if normal.length > 1e-12 else own[vertex].copy()
    touching = sum(hits[n] for n in side)
    if touching:
        outward = co - sum((centres[n] for n in side), Vector((0.0, 0.0, 0.0))) / touching
        outward -= normal * outward.dot(normal)
        # An inner vertex sits near the middle of its faces; only a real offset means an edge.
        if outward.length > 0.2 * sum(area[n] for n in side) ** 0.5:
            return (normal + outward.normalized()).normalized()
    return normal


def compute_widths(obj):
    """One width per vertex from `UV3`'s u, normalised to the widest and floored, or all ones without that layer.

    `UV3` is where a chibi export carries the game's per-vertex outline width. The values are clustered and smoothed
    first, because a per-vertex read of a packed channel is noisy at a seam and a line that flickers vertex by vertex
    reads as a texture artefact rather than a line.
    """
    mesh = obj.data
    count = len(mesh.vertices)
    ones = [1.0] * count
    layer = mesh.uv_layers.get("UV3")
    if count == 0 or layer is None or len(layer.data) != len(mesh.loops):
        return ones

    total = [0.0] * count
    hits = [0] * count
    for loop in mesh.loops:
        total[loop.vertex_index] += layer.data[loop.index].uv[0]
        hits[loop.vertex_index] += 1
    values = [total[i] / hits[i] if hits[i] else 0.0 for i in range(count)]
    peak = max(values)
    if peak <= 1e-6:
        return ones
    values = [value / peak for value in values]

    neighbours = [[] for _ in range(count)]
    for edge in mesh.edges:
        a, b = edge.vertices
        neighbours[a].append(b)
        neighbours[b].append(a)
    tree = mathutils_kdtree.KDTree(count)
    for vertex in mesh.vertices:
        tree.insert(vertex.co, vertex.index)
    tree.balance()
    clusters = [[index for _, index, _ in tree.find_range(vertex.co, FIXMINI_CLUSTER_DISTANCE)]
                for vertex in mesh.vertices]

    for _ in range(FIXMINI_WIDTH_SMOOTH):
        merged = [sum(values[m] for m in clusters[i]) / len(clusters[i]) for i in range(count)]
        around = []
        for i in range(count):
            ring = set()
            for m in clusters[i]:
                ring.update(neighbours[m])
            ring.difference_update(clusters[i])
            around.append(sum(merged[n] for n in ring) / len(ring) if ring else merged[i])
        values = [0.5 * merged[i] + 0.5 * around[i] for i in range(count)]
    final = [sum(values[m] for m in clusters[i]) / len(clusters[i]) for i in range(count)]
    return [min(1.0, max(FIXMINI_WIDTH_FLOOR, value)) for value in final]


def write_directions(obj):
    """Write both attributes the group reads. Returns False only when the mesh has no vertices."""
    directions = compute_directions(obj)
    if directions is None:
        return False
    mesh = obj.data
    flat = []
    for direction in directions:
        flat.extend((direction.x, direction.y, direction.z))
    existing = mesh.attributes.get(FIXMINI_DIRECTION_ATTRIBUTE)
    if existing is not None:
        mesh.attributes.remove(existing)
    attribute = mesh.attributes.new(name=FIXMINI_DIRECTION_ATTRIBUTE, type='FLOAT_VECTOR', domain='POINT')
    attribute.data.foreach_set("vector", flat)

    existing = mesh.attributes.get(FIXMINI_WIDTH_ATTRIBUTE)
    if existing is not None:
        mesh.attributes.remove(existing)
    attribute = mesh.attributes.new(name=FIXMINI_WIDTH_ATTRIBUTE, type='FLOAT', domain='POINT')
    attribute.data.foreach_set("value", compute_widths(obj))
    mesh.update()
    return True


def outline_group(material):
    """The `Mini Outline Shell Dir` group, built once per file and pointed at `material`. Returns the group."""
    group = bpy.data.node_groups.get(FIXMINI_OUTLINE_GROUP)
    if group is not None and group.nodes.get("mini_shell_width") is not None:
        shell_material = group.nodes.get("mini_shell_material")
        if shell_material is not None:
            shell_material.inputs['Material'].default_value = material
        return group
    if group is not None:
        bpy.data.node_groups.remove(group)

    group = bpy.data.node_groups.new(FIXMINI_OUTLINE_GROUP, 'GeometryNodeTree')
    try:
        group.is_modifier = True
    except Exception:                                        # noqa: BLE001 - older Blender has no flag to set
        pass
    interface = group.interface
    interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    thickness = interface.new_socket(name="Thickness", in_out='INPUT', socket_type='NodeSocketFloat')
    thickness.default_value = FIXMINI_OUTLINE_THICKNESS
    thickness.min_value = 0.0

    nodes, links = group.nodes, group.links
    group_in = nodes.new('NodeGroupInput')
    group_out = nodes.new('NodeGroupOutput')

    direction = nodes.new('GeometryNodeInputNamedAttribute')
    direction.data_type = 'FLOAT_VECTOR'
    direction.inputs['Name'].default_value = FIXMINI_DIRECTION_ATTRIBUTE

    width = nodes.new('GeometryNodeInputNamedAttribute')
    width.name = "mini_shell_width"
    width.data_type = 'FLOAT'
    width.inputs['Name'].default_value = FIXMINI_WIDTH_ATTRIBUTE

    scale = nodes.new('ShaderNodeMath')
    scale.operation = 'MULTIPLY'
    links.new(width.outputs['Attribute'], scale.inputs[0])
    links.new(group_in.outputs['Thickness'], scale.inputs[1])

    push = nodes.new('ShaderNodeVectorMath')
    push.operation = 'SCALE'
    links.new(direction.outputs['Attribute'], push.inputs[0])
    links.new(scale.outputs['Value'], push.inputs['Scale'])

    flip = nodes.new('GeometryNodeFlipFaces')
    links.new(group_in.outputs['Geometry'], flip.inputs['Mesh'])
    move = nodes.new('GeometryNodeSetPosition')
    links.new(flip.outputs['Mesh'], move.inputs['Geometry'])
    links.new(push.outputs['Vector'], move.inputs['Offset'])

    shell_material = nodes.new('GeometryNodeSetMaterial')
    shell_material.name = "mini_shell_material"
    shell_material.inputs['Material'].default_value = material
    links.new(move.outputs['Geometry'], shell_material.inputs['Geometry'])

    join = nodes.new('GeometryNodeJoinGeometry')
    join.name = "mini_shell_join"
    links.new(group_in.outputs['Geometry'], join.inputs['Geometry'])
    links.new(shell_material.outputs['Geometry'], join.inputs['Geometry'])
    links.new(join.outputs['Geometry'], group_out.inputs['Geometry'])

    for row, (node, x) in enumerate(((group_in, -800), (direction, -800), (width, -800), (scale, -600),
                                     (flip, -600), (push, -400), (move, -200), (shell_material, 0),
                                     (join, 200), (group_out, 400))):
        node.location = (x, -140 * (row % 4))
    return group


def thickness_group(group, thickness):
    """A copy of the group with `Thickness` baked in. One copy per thickness, reused by name."""
    key = "%s %.7f" % (FIXMINI_OUTLINE_GROUP, thickness)
    existing = bpy.data.node_groups.get(key)
    if existing is not None and existing.nodes.get("mini_shell_width") is not None:
        shell_material = group.nodes.get("mini_shell_material")
        target = existing.nodes.get("mini_shell_material")
        if shell_material is not None and target is not None:
            target.inputs['Material'].default_value = shell_material.inputs['Material'].default_value
        return existing
    if existing is not None:
        bpy.data.node_groups.remove(existing)
    copy = group.copy()
    copy.name = key
    for item in copy.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Thickness":
            item.default_value = thickness
    return copy


def shell_only_group(group, thickness):
    """A copy that outputs the shell alone - the original geometry is not joined back in.

    The sealed face is that: a welded copy of the face and mouth whose *surface* must not be drawn, only the line it
    casts at its own silhouette.
    """
    key = "%s Only %.7f" % (FIXMINI_OUTLINE_GROUP, thickness)
    existing = bpy.data.node_groups.get(key)
    if existing is not None and existing.nodes.get("mini_shell_width") is not None:
        shell_material = group.nodes.get("mini_shell_material")
        target = existing.nodes.get("mini_shell_material")
        if shell_material is not None and target is not None:
            target.inputs['Material'].default_value = shell_material.inputs['Material'].default_value
        return existing
    if existing is not None:
        bpy.data.node_groups.remove(existing)
    copy = thickness_group(group, thickness).copy()
    copy.name = key
    join = copy.nodes.get("mini_shell_join")
    for link in list(copy.links):
        if link.to_node == join and link.from_node.bl_idname == 'NodeGroupInput':
            copy.links.remove(link)
    return copy


def add_nodes(obj, group, thickness):
    """Put the shell on `obj` as a `NODES` modifier named `Mini Outline`. Replaces an existing one."""
    stale = obj.modifiers.get(FIXMINI_OUTLINE_MODIFIER)
    if stale is not None:
        obj.modifiers.remove(stale)
    modifier = obj.modifiers.new(name=FIXMINI_OUTLINE_MODIFIER, type='NODES')
    modifier.node_group = thickness_group(group, thickness)
    return modifier


def bake_shell(obj, material, thickness):
    """The same shell as real geometry: a duplicated, flipped, pushed-back face set wearing `material`.

    For a mesh the group cannot serve - one that already carries shape keys, where a geometry-nodes result cannot be
    written back. Returns False when it declines, so the caller can fall through to `Solidify`.
    """
    mesh = obj.data
    if mesh.shape_keys is not None or len(mesh.polygons) == 0:
        return False
    for slot_index, existing in enumerate(mesh.materials):
        if existing == material:
            for polygon in mesh.polygons:
                if polygon.material_index == slot_index:
                    return False                            # the shell material is already drawn by this mesh

    directions = compute_directions(obj)
    if directions is None:
        return False
    widths = compute_widths(obj)
    mesh.materials.append(material)
    slot = len(mesh.materials) - 1
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        copied = bmesh.ops.duplicate(bm, geom=list(bm.faces))
        for old_vertex, new_vertex in copied['vert_map'].items():
            new_vertex.co = old_vertex.co + directions[old_vertex.index] * (
                thickness * widths[old_vertex.index])
        new_faces = [face for face in copied['geom'] if isinstance(face, bmesh.types.BMFace)]
        bmesh.ops.reverse_faces(bm, faces=new_faces)
        for face in new_faces:
            face.material_index = slot
            face.smooth = False
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    return True
