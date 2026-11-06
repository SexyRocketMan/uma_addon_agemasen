# The Shading operator, as upstream ships it, with three things added. One is unavoidable: the write of the
# outline modifier's "Depth Offset" at the end, where upstream does `geom_mod["Input_15"] = 0.1` - an ID
# property on the modifier, which Blender 5.2 no longer uses for node-group modifier inputs (4.2 through 5.1
# still do). `set_modifier_input()` picks the route the running Blender has and reports instead of raising
# when neither works. Another is optional: it runs only when the scene's "Contain the outline" checkbox in
# the UMA panel is ticked, and `contain_outline()` below is the whole of it.
#
# The third is that none of the names this operator used to carry in the code are here any more: the shader
# file, the collection to append, the part substrings, the two shader materials, the texture node names and
# filename substitutions, the per-part toggles and the outline's own names all come from the manifest of the
# shader being applied (`operators/shaders/<id>.json`, read by `operators/ShaderManifest.py`). Applying a
# second shader is then that file, not an edit here. The behaviour is meant to be *identical* to the shipped
# 2.18.0 one and is measured to be so (`docs/SHADER_INTERFACE.md` section 4, step 1, `shader_apply_fingerprint.py`);
# the three deliberate differences are that a missing manifest is reported instead of raising, that an image
# node with no image is reported instead of failing on `img_node.image.filepath`, and that a shader group
# without a toggle socket is left alone instead of raising a KeyError.

import bpy
import os
from ..config import __addon_name__

from ..utils.Utils import find_file_by_keywords
from ..utils import audit
from . import ShaderManifest

# The central shading control (one place to set the look, per-character overrides) lives in its own file so it can
# be removed on its own; the panel still draws and Shading still runs without it. Same for the face-normal step.
try:
    from .UmaShaderControl import hook as hook_shader_control
    from .UmaShaderControl import character_objects, verify as verify_shader_control, TAG as SHADER_CONTROL_TAG
except ImportError:  # pragma: no cover - only when that file is deleted
    hook_shader_control = None
    character_objects = None
    verify_shader_control = None
    SHADER_CONTROL_TAG = "look-0"

try:
    from .FaceNormals import apply_face_normals
except ImportError:  # pragma: no cover - only when that file is deleted
    apply_face_normals = None

# The facial extra morphs (operators/MorphDrivers.py). The parts they drive are deploy shape keys now, so a
# shading pass does not build anything for them - what it does need from that module is which materials belong
# to those parts, because a decal must not be shaded like a body surface.
try:
    from .MorphDrivers import (SPIN_PROPERTY, base_material_name, build_spin, decal_materials, report_export,
                          role_suffix, setup_advanced_morphs)
except ImportError:  # pragma: no cover - only when that file is deleted
    SPIN_PROPERTY = "Spin"
    build_spin = None
    decal_materials = None
    report_export = None
    setup_advanced_morphs = None

# The world-light patch and the sun aiming (operators/WorldLight.py). Optional in the same way the control is: the
# add-on still shades if the file is gone, it just leaves upstream's world-light option as it ships.
try:
    from . import WorldLight
except ImportError:  # pragma: no cover - only when that file is deleted
    WorldLight = None

try:
    from . import Progress
except ImportError:  # pragma: no cover - only when that file is deleted
    Progress = None


def _steps(title):
    """A `Progress.Steps` for a run, or None when the module is not there.

    A one-line shim so every call below can be `if steps: steps.mark(...)` rather than a `hasattr` dance: the step
    timings are a *report*, and nothing in a shading run may depend on them. The run is registered with
    `Progress.begin`, and `execute`'s `finally` closes any bar an early return left open.
    """
    return Progress.begin(title) if Progress is not None else None

#: The tag the world-light patch prints under, so a report says which part of a run it came from.
WORLD_LIGHT_TAG = "world-light-1"


def set_modifier_input(modifier, name, identifier, value):
    """Set one input of a geometry nodes modifier on Blender 4.2 through 5.2.

    Up to 5.1 a node group modifier keeps its inputs as ID properties on the modifier itself, keyed by the
    node group interface's socket identifier - ``modifier["Input_15"] = 0.1``. Blender 5.2 moved them to
    ``modifier.properties.inputs[identifier]``, and the old path raises there
    ("bpy_struct[key] = val: id properties not supported for this type").

    Returns False and says so rather than raising, so a modifier whose group does not offer the socket
    cannot take the operator down.
    """
    inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
    if inputs is not None:
        for key in _outline_socket_candidates(modifier, name, identifier):
            if key in inputs.keys():
                entry = inputs[key]
                try:
                    entry["value"] = value
                    return True
                except (TypeError, KeyError):
                    pass
                for attribute in ("value", "default_value"):
                    if hasattr(entry, attribute):
                        setattr(entry, attribute, value)
                        return True

    try:
        if identifier in modifier:
            modifier[identifier] = value
            return True
    except TypeError:
        pass

    print(f"[uma_addon] could not set '{name}' ({identifier}) on the '{modifier.name}' modifier")
    return False


def _outline_socket_candidates(modifier, name, identifier):
    """The identifier to look up, plus the socket's current one if the interface has renamed it."""
    candidates = [identifier]
    group = getattr(modifier, "node_group", None)
    interface = getattr(group, "interface", None)
    for item in getattr(interface, "items_tree", None) or []:
        if getattr(item, "item_type", "") == "SOCKET" and item.in_out == 'INPUT' and item.name == name:
            candidates.insert(0, item.identifier)
    return candidates


# --- the shader manifest -------------------------------------------------------------------------------
#
# The shader being applied is the *scene's* choice (`scene.uma_scene.shader`, chosen in the shading panel), so it
# is read per run inside `execute` - `ShaderManifest.active(context)` - rather than bound to a module constant here.
# A stale constant is the trap this file does not want: the run would shade with one shader while the panel showed
# another's settings. `execute` reports the problems rather than raising when the manifest is unreadable.


def part_rule(manifest, material_name):
    """The part a material belongs to: the manifest's rules in order, first substring that matches wins.

    This is the if/elif chain upstream wrote, as data - `'bdy' in name or 'body' in name` first, `'eye'` last -
    and a material matching none of them is skipped, exactly as before. The rule's `id` is also what the texture
    keyword search is given (`find_file_by_keywords(tex_dir, [part_type, "ctrl"])`).
    """
    lowered = material_name.lower()
    for rule in manifest.get("parts") or []:
        if any(needle in lowered for needle in rule.get("match") or []):
            return rule
    return None


def set_group_input(nodes, spec):
    """Set one input on every group node whose node tree name contains `spec["group"]`.

    Upstream reached straight into `n.inputs["Emmission Toggle"]` for the emission texture and
    `n.inputs["Toggle If Face [0=Off,1=On]"]` for faces, which raises a KeyError on a material whose group does
    not offer that socket. The socket is looked up instead, so an option a shader does not have is simply not
    set - which is what makes a shader file swapable without touching this file.
    """
    changed = 0
    for node in nodes:
        if node.type != 'GROUP' or node.node_tree is None:
            continue
        if spec.get("group") and spec["group"] not in node.node_tree.name:
            continue
        socket = node.inputs.get(spec.get("input"))
        if socket is None:
            continue
        socket.default_value = spec["value"]
        changed += 1
    return changed


def bind_texture(nodes, rule, tex_dir, tex_diff, source_path, part_id):
    """Put one texture where the manifest says it goes, and return whether a node was given an image.

    `rule` is one entry of a recipe: a node name, and either `"source": true` (the image the material already
    had) or a two-entry `replace` applied to that image's filename - `"diff"` -> `"ctrl"` and the like - plus
    the colour space it wants. `keywords` adds the folder search upstream did when the substituted name was not
    there (`find_file_by_keywords(tex_dir, [part, "ctrl"])`), and `optional` is for the eye highlights, which
    upstream skipped in silence where the part textures print the name they looked for.
    """
    node = nodes.get(rule.get("node"))
    if node is None:
        return False
    if rule.get("source"):
        path = source_path
    else:
        find, replace = rule["replace"]
        path = os.path.join(tex_dir, tex_diff.replace(find, replace))
        if not os.path.exists(path) and rule.get("keywords"):
            path = find_file_by_keywords(tex_dir, [part_id] + list(rule["keywords"]))
        if not path or not os.path.exists(path):
            if not rule.get("optional"):
                print(f"{os.path.join(tex_dir, tex_diff.replace(find, replace))} not found")
            return False

    node.image = bpy.data.images.load(path, check_existing=True)
    if node.image is not None and rule.get("colorspace"):
        node.image.colorspace_settings.name = rule["colorspace"]
    for spec in rule.get("set_inputs") or []:
        set_group_input(nodes, spec)
    return True


def shipped_texture(manifest, key):
    """The path of a texture the add-on ships, from the manifest's `shipped_textures` block."""
    relative = (manifest.get("shipped_textures") or {}).get(key)
    if not relative:
        return None
    base = os.path.dirname(ShaderManifest.path_for(manifest["id"]))
    path = os.path.join(base, relative)
    return path if os.path.exists(path) else None


def apply_decal_material(manifest, masters, decal_names, meshes):
    """Give every decal slot the library's unlit material, bound to that slot's own map.

    A decal is not a body surface - it is an overlay with its own texture, which is why the shading loop skips it (a
    part shader on it wraps it in the outline and paints it with the character's skin). But leaving it to mmd_tools'
    material is not neutral either: that material lights from the *scene's* lights while everything around it lights
    from the `Uma Sun` empty, so a decal is always a different brightness from the face it sits on. The play is the
    library's `Uma Decal` - map x tint into an Emission, alpha-blended, no lighting at all, which is also what the
    game does.

    **Not** a copy of the shader's `default` material: the eyes and brows taught that lesson the hard way, and a decal
    with a `Uma Shader` group on it is the "extra pair of eyes" bug with a new cause.

    Idempotent: a slot already wearing this shader's decal copy is left alone, so a second Shading run does not stack
    copies. The copy keeps the decal's name and its `mmd_material.comment` - the comment is what the tear scroll and
    the spin find their grid and their material by, and those steps run *after* this one.
    """
    report = {"materials": 0, "bound": 0, "notes": []}
    master = (masters or {}).get("decal")
    if master is None:
        return report
    recipes = manifest.get("textures") or {}
    recipe = recipes.get("decal") or recipes.get("default") or []

    def is_decal(name):
        # through the ` [role]` suffix this add-on adds, so a copy answers the same question its stock name did
        bare = base_material_name(name)
        return any(bare == entry or bare.startswith(entry + ".") for entry in decal_names)

    for mesh in meshes:
        for slot in mesh.material_slots:
            old = slot.material
            if old is None or old.node_tree is None or not is_decal(old.name):
                continue
            if (old.get(ShaderManifest.ROLE_PROPERTY) == "decal"
                    and old.get(ShaderManifest.SOURCE_PROPERTY) == manifest["id"]):
                continue
            source = next((node for node in old.node_tree.nodes
                           if node.type == 'TEX_IMAGE' and node.image), None)
            if source is None:
                report["notes"].append("%s: no map to bind, so it keeps the material it has" % old.name)
                continue
            image_path = bpy.path.abspath(source.image.filepath)
            tex_dir = os.path.dirname(image_path)
            tex_diff = os.path.basename(image_path)
            name = old.name
            users = old.users
            comment = getattr(getattr(old, "mmd_material", None), "comment", "") or ""
            # a multiply decal keeps its colour only in the map's own values, so an alpha-blended layer needs a map
            # that carries the transparency: the add-on ships one, drawn against the same UV layout, and it goes in
            # place of the game's white-background sheet. Every other decal keeps its own texture.
            if "blend=multiply" in comment:
                blush = shipped_texture(manifest, "blush")
                if blush is not None:
                    image_path = blush
                    report["notes"].append("%s: the shipped blush stands in for the game's multiply map" % old.name)
            new = master.copy()
            slot.material = new
            if users <= 1:
                bpy.data.materials.remove(old)
            # the same bracket every other copy gets, so a decal is as findable in the list as a face is - the
            # lookups that match a material to a pmx name go through `base_material_name`, which sees past it
            new.name = base_material_name(name) + " [decal]"
            new[ShaderManifest.SOURCE_PROPERTY] = manifest["id"]
            new[ShaderManifest.ROLE_PROPERTY] = "decal"
            try:
                new.mmd_material.comment = comment
            except AttributeError:
                pass
            for rule in recipe:
                if bind_texture(new.node_tree.nodes, rule, tex_dir, tex_diff, image_path, "decal"):
                    report["bound"] += 1
            report["materials"] += 1
    return report


# --- optional: the rain maps ---------------------------------------------------------------------------
#
# The two looks are dialled through the shading control's settings rows (`uma_shader_wet`, `uma_shader_dirt`,
# `uma_shader_dirt_colour`), which address the knob nodes below by name - so this pass creates no properties of its
# own and needs nothing from the shared `Uma Shader` group. With the control switched off there is no knob at all
# and both looks stay at 0, which is the same as not having exported the maps.
#
#: Marks the nodes this pass creates, so a second Shading run finds them instead of adding another pair.
WET_NODE_PREFIX = "UMA Wet "

#: Marks the dirt image node the pass makes when a library has no `Dirt Map` socket of its own.
DIRT_NODE_PREFIX = "UMA Dirt "

#: The tint dirt multiplies into the colour (the fallback group's default; the shipped library carries its own
#: `Dirt Tint` socket). It means "how dark dirt is": white is no dirt at all, black is a blackout.
DIRT_COLOUR = (0.72, 0.66, 0.60, 1.0)

#: The knobs are the *inputs of the two shared weather groups*: a row in the manifest addresses
#: `{"node": "UMA Wet", "socket": "Amount"}` (and `UMA Dirt` with `Amount` / `Tint`), for `"material": "default"`,
#: which is the role the body, face, hair and tail copies carry. Node names are scoped to their own material, so
#: the same name in every copy is not a collision - and because the maths is one shared group, those two nodes are
#: all a copy carries.
#: `UMA Wet Amount` is *current* (the one knob every wet group node in a material takes its Amount from), so it is
#: deliberately not in this list.
STALE_WEATHER_NODES = ("UMA Wet Mix ", "UMA Dirt Mix ", "UMA Dirt Channels ", "UMA Dirt Coverage ",
                       "UMA Dirt Union ", "UMA Dirt Strength ", "UMA Dirt Amount", "UMA Dirt Tint",
                       "UMA Dirt Map ", "UMA Wet Map ", "UMA Wet tex", "UMA Wet Amount")

#: The `Value` node every wet group node of one material takes its Amount from - the rain maps replace *different*
#: dry maps, so each gets its own group node, and this is the one node the settings row has to address.
WET_AMOUNT_NODE = "UMA Wet Amount"

#: The sockets a shader library may expose for the two weather looks, and the contract behind them.
#:
#: **Blender 5.2 groups cannot take an image input** - `NodeTreeInterface.new_socket` accepts Float, Int, Bool,
#: Vector, Color, Menu, Shader, Bundle and Closure, and nothing else (measured: `socket_type="NodeSocketImage"`
#: raises `enum "NodeSocketImage" not found`). So a library cannot sample a texture a pass hands it; what it can
#: take is a **sampled colour**, one Color input per map, and the pass owns the image node that feeds it. That is
#: the shape below: the strength and the tint are settings rows (panel + `Uma Sun`), the maps are Color inputs fed
#: by one image node each, and the mixing lives in the library where the author can match the shader.
#:
#: Names are matched by what the map *is*, because the rain set replaces four different maps and a library wants
#: them apart: the dry map's suffix picks the socket (`_diff` -> `Wet Diff`, and so on). A library that would
#: rather have one socket for all of them can name it `Wet Map`. When no map socket matches, the pass falls back to
#: injecting its own node chain, so every library keeps working - including the ones shipped today.
WET_STRENGTH_SOCKET = "Wet"

#: Which socket a rain map belongs on, by the suffix of the dry map it replaces. The first spelling that exists on
#: the group wins, and `Wet Map` is the catch-all for a library that would rather have one socket than four.
#:
#: The master's own inputs are `Diffuse Texture`, `Shaded Texture`, `Base Texture` and `Ctrl Texture`, so the
#: `Wet <same words>` spellings come first: a library author adds `Wet Diffuse Texture` beside `Diffuse Texture` and
#: nothing has to be renamed.
WET_SOCKETS_BY_SUFFIX = {
    "_diff": ("Wet Diffuse Texture", "Wet Diffuse", "Wet Diff", "Wet Map"),
    "_base": ("Wet Base Texture", "Wet Base", "Wet Map"),
    "_shad_c": ("Wet Shaded Texture", "Wet Shaded", "Wet Shad C", "Wet ShadC", "Wet Map"),
    "_ctrl": ("Wet Ctrl Texture", "Wet Ctrl", "Wet Map"),
}

WET_SOCKETS = (WET_STRENGTH_SOCKET,) + tuple(
    name for names in WET_SOCKETS_BY_SUFFIX.values() for name in names if name != "Wet Map") + ("Wet Map",)

#: The `(socket, dry suffix)` pairs the fallback walks: every named wet socket, and the dry map it stands in for.
WET_SOCKET_SUFFIXES = tuple(
    (name, suffix) for suffix, names in WET_SOCKETS_BY_SUFFIX.items() for name in names if name != "Wet Map")

DIRT_STRENGTH_SOCKET = "Dirt"
DIRT_COLOUR_SOCKET = "Dirt Colour"
DIRT_MAP_SOCKET = "Dirt Map"
DIRT_SOCKETS = (DIRT_STRENGTH_SOCKET, DIRT_COLOUR_SOCKET, DIRT_MAP_SOCKET)


def _uppermost_parent(obj):
    """The object a part belongs to, when the character resolution could not name it: the top of its parent chain.

    The property the rain maps are driven by lives on that object (MorphDrivers puts its own on the same one),
    so this only has to be the same answer, not a clever one.
    """
    while obj is not None and obj.parent is not None:
        obj = obj.parent
    return obj


def _drop_stale_weather(material):
    """Remove the per-material chains an earlier build injected, so a re-run repairs a scene instead of stacking.

    Up to 2.35.5 the mixes and their knobs were built out of separate nodes in every copy. They are one shared group
    node now, and leaving the old ones behind would double the look (and leave the old knobs wired to nothing).
    """
    removed = 0
    for node in [node for node in material.node_tree.nodes
                 if node.name.startswith(STALE_WEATHER_NODES)]:
        material.node_tree.nodes.remove(node)
        removed += 1
    return removed


def _group_with_sockets(material, wanted):
    """Every group node of a copy whose tree offers all of `wanted` as inputs, in tree order."""
    found = []
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return found
    for node in tree.nodes:
        if node.type != 'GROUP' or node.node_tree is None:
            continue
        names = {socket.name for socket in node.inputs}
        if all(name in names for name in wanted):
            found.append(node)
    return found


def wet_stems(comment):
    """The dry maps a material's `wet=` tokens replace, as file stems.

    The exporter names the rain map after the dry one it replaces (`tex_bdy1001_00_diff` ->
    `..._diff_wet`), so the pairing needs no table: strip the suffix and that is the map to mix against.
    """
    stems = []
    for token in (comment or "").split():
        if not token.startswith("wet="):
            continue
        for name in token[len("wet="):].split(","):
            name = name.strip()
            if name.endswith("_wet") and name not in stems:
                stems.append(name)
    return stems


def bind_wet_maps(meshes, root):
    """Give a material's maps their rain twin, mixed in by `root["Wet"]`.

    The exporter writes the game's rain set beside the dry maps and names them per material with a `wet=`
    token, because a pmx material has one texture slot. Here each named file is loaded as a second image and
    mixed over the map it replaces, with one driver per map reading a single property on the character - so
    the look is a value the user can dial or animate, in Blender, without re-exporting.

    Read from the tokens rather than guessed from names: a map is only replaced when the comment says a wet
    file exists for it, and a token whose dry map is not bound on this material is reported rather than
    silently skipped (the tail's `area` map is one: the manifest binds diff/ctrl/shad_c/base/emi, so an area
    wet map has nothing to mix against).

    Idempotent: the nodes are named by the map they replace, so a second run adopts them instead of stacking.
    """
    report = {"materials": 0, "bound": 0, "missing": [], "notes": [], "filled": 0, "repaired": 0,
              "mirrored": 0}
    for mesh in meshes:
        for slot in mesh.material_slots:
            material = slot.material
            if material is None or material.node_tree is None:
                continue
            report["repaired"] += _drop_stale_weather(material)
            comment = getattr(getattr(material, "mmd_material", None), "comment", "") or ""
            stems = wet_stems(comment)
            if not stems:
                # no rain tokens at all: still make the sockets safe (see _fill_wet_sockets_with_dry), which is
                # the case of every export made without the variants *and* of every material with no twin
                report["filled"] += _fill_wet_sockets_with_dry(material)
                continue
            report["materials"] += 1
            wired = _bind_wet_sockets(material, stems)
            report["filled"] += _fill_wet_sockets_with_dry(material)
            if wired:
                # the library mixes them itself: one image node per map, feeding its own Colour sockets, and the
                # strength comes from the settings row rather than from a property of ours
                report["bound"] += wired
                report["sockets"] = report.get("sockets", 0) + 1
                continue
            bound_kinds = set()
            for stem in stems:
                bound_kinds.add(_wet_kind(stem[:-len("_wet")]))
                outcome = _bind_one_wet(material, stem, root)
                if outcome is True:
                    report["bound"] += 1
                elif outcome is not None:
                    report["missing"].append("%s: %s" % (material.name, outcome))
            # a map with no twin: give its wet slot the same file, so the pair is a no-op at any value
            for kind in ("diff", "shad_c", "base", "ctrl"):
                if kind in bound_kinds:
                    continue
                if _mirror_wet_slot(material, kind):
                    report["mirrored"] = report.get("mirrored", 0) + 1
    return report


def _map_socket(group, candidates):
    """The first of `candidates` the group offers as an input, or None."""
    names = {socket.name for socket in group.inputs}
    for name in candidates:
        if name in names:
            return group.inputs[name]
    return None


def _wet_socket_for(group, wet_stem):
    """The socket a rain map belongs on: named after the dry map it replaces, or the library's one shared one."""
    dry_stem = wet_stem[:-len("_wet")] if wet_stem.endswith("_wet") else wet_stem
    for suffix, candidates in WET_SOCKETS_BY_SUFFIX.items():
        if dry_stem.endswith(suffix):
            return _map_socket(group, candidates)
    return _map_socket(group, ("Wet Map",))


def _texture_for(material, stem, label="Wet"):
    """An image node in the copy that samples `stem`.png with the map's own UV, or None if the file is not there.

    `label` is only the node's name, so a material's node list says whether a map is the rain side (`UMA Wet Map ...`)
    or the dirt one (`UMA Dirt Map ...`) without opening anything.
    """
    source = next((node for node in material.node_tree.nodes
                   if node.type == 'TEX_IMAGE' and node.image), None)
    if source is None:
        return None
    tree = material.node_tree
    name = "UMA %s Map %s" % (label, stem)
    existing = tree.nodes.get(name)
    path = os.path.join(os.path.dirname(bpy.path.abspath(source.image.filepath)), stem + ".png")
    if existing is not None:
        return existing
    if not os.path.exists(path):
        return None
    image = tree.nodes.new('ShaderNodeTexImage')
    image.name = image.label = name
    image.image = bpy.data.images.load(path, check_existing=True)
    image.interpolation = source.interpolation
    image.image.colorspace_settings.name = source.image.colorspace_settings.name
    uv = next((link for link in tree.links
               if link.to_node == source and link.to_socket.name == "Vector"), None)
    if uv is not None:
        tree.links.new(uv.from_socket, image.inputs["Vector"])
    return image


def _wet_socket_plan(material, stems):
    """`[(stem, socket)]` for every rain map, or None when any one of them has nowhere to go.

    The rain set replaces four different maps. A library that offers four sockets gets all four; one that offers a
    single shared `Wet Map` socket can only take the first, and rather than link one map and silently drop three -
    which would be a half-applied look nobody asked for - the whole material falls back to the injected chain.
    """
    if not stems:
        return None
    groups = [node for node in material.node_tree.nodes
              if node.type == 'GROUP' and node.node_tree is not None
              and _map_socket(node, (WET_STRENGTH_SOCKET,)) is not None]
    if not groups:
        return None
    # sockets are deduped by their data path, not by identity: Blender hands out a fresh wrapper for the same
    # socket on every attribute access, so `socket is entry[1]` is always False and four maps would pile onto one
    # input (measured - the last link wins and the other three vanish).
    plan = []
    taken = set()
    for stem in stems:
        placed = None
        for group in groups:
            socket = _wet_socket_for(group, stem)
            if socket is None:
                continue
            path = socket.path_from_id()
            if socket.is_linked or path in taken:
                continue
            placed = (stem, socket)
            taken.add(path)
            break
        if placed is None:
            return None
        plan.append(placed)
    return plan


def _dry_texture(material, suffix):
    """The copy's image node for a dry map with this suffix (`_diff`, `_shad_c`, ...), or None."""
    for node in material.node_tree.nodes:
        if node.type != 'TEX_IMAGE' or node.image is None:
            continue
        stem = os.path.splitext(os.path.basename(node.image.filepath))[0]
        if stem.endswith(suffix) and not stem.endswith("_wet"):
            return node
    return None


def _fill_wet_sockets_with_dry(material):
    """Point every wet socket that has no rain map at the dry map it stands in for.

    This is what makes a *global* `Wet` safe. The rain set is partial by nature - measured on 1001, 8 of 34 maps
    have a twin, so a body has four, a face two and the brows one - and a model exported without the variants has
    none at all. An unlinked colour socket keeps whatever default the library gave it, so the moment somebody
    turned `Wet` up on the Uma Sun every material without a twin would mix a wrong colour in. Feeding the dry map
    instead means "wet equals dry", i.e. raising `Wet` there changes nothing.

    Returns how many sockets were filled, for the report.
    """
    filled = 0
    for node in material.node_tree.nodes:
        if node.type != 'GROUP' or node.node_tree is None:
            continue
        for socket_name, suffix in WET_SOCKET_SUFFIXES:
            socket = _map_socket(node, (socket_name,))
            if socket is None or socket.is_linked:
                continue
            dry = _dry_texture(material, suffix)
            if dry is None:
                continue
            material.node_tree.links.new(dry.outputs["Color"], socket)
            filled += 1
    return filled


def _bind_wet_sockets(material, stems):
    """Feed the library's own rain sockets: how many maps were wired, or 0 when the material needs injection."""
    plan = _wet_socket_plan(material, stems)
    if not plan:
        return 0
    wired = 0
    for stem, socket in plan:
        image = _texture_for(material, stem)
        if image is None:
            return 0
        material.node_tree.links.new(image.outputs["Color"], socket)
        wired += 1
    return wired


#: The node-group datablocks this pass keeps the weather maths in. They live in the *file*, not in the shipped
#: library: created on demand, shared by every copy that needs them, and named by the add-on so a second run finds
#: them instead of making another. That is what keeps a copy down to a group node and its image nodes instead of a
#: chain per material, without editing a library graph that every other author would then have to understand.
WET_GROUP = "Dry/Wet"
DIRT_GROUP = "UMA Dirt"

#: The shipped library's side of the dirt overlay: the pass hands it the packed mask and the settings rows drive
#: the amount and the tint. These are the sockets `Umashaders-0.2.6.blend` now carries.
DIRT_GROUP_SOCKET = "Dirt Map"
DIRT_AMOUNT_SOCKET = "Dirt"
DIRT_TINT_SOCKET = "Dirt Tint"


def _colour_socket(node, name):
    for socket in node.inputs:
        if socket.name == name and socket.type == 'RGBA':
            return socket
    raise KeyError("%s has no colour input %r" % (node.name, name))


def _map_socket(node, candidates):
    """The first of `candidates` the node offers as a colour input, or None."""
    for name in candidates:
        for socket in node.inputs:
            if socket.name == name:
                return socket
    return None


def weather_group(kind):
    """The copy-side dirt group, for a library that has no dirt sockets of its own (spork-1.0 today).

    The shipped `umashader-0.2.6` carries the maths itself, so this only runs where the group has no `Dirt Map`
    input; it keeps a second library working instead of silently shading without dirt.
    """
    group = bpy.data.node_groups.get(DIRT_GROUP)
    if group is not None:
        return group
    group = bpy.data.node_groups.new(DIRT_GROUP, 'ShaderNodeTree')
    for name, socket_type, default in (("Colour", 'NodeSocketColor', (0.0, 0.0, 0.0, 1.0)),
                                       ("Map", 'NodeSocketColor', (0.0, 0.0, 0.0, 1.0)),
                                       ("Amount", 'NodeSocketFloat', 0.0),
                                       ("Tint", 'NodeSocketColor', DIRT_COLOUR)):
        socket = group.interface.new_socket(name=name, in_out='INPUT', socket_type=socket_type)
        socket.default_value = default
    group.interface.new_socket(name="Color", in_out='OUTPUT', socket_type='NodeSocketColor')
    group_input = group.nodes.new('NodeGroupInput')
    group_input.location = (-600.0, 0.0)
    group_output = group.nodes.new('NodeGroupOutput')
    group_output.location = (600.0, 0.0)

    split = group.nodes.new('ShaderNodeSeparateColor')
    split.location = (-400.0, -200.0)
    group.links.new(group_input.outputs["Map"], split.inputs["Color"])
    max_rg = group.nodes.new('ShaderNodeMath')
    max_rg.operation = 'MAXIMUM'
    max_rg.location = (-200.0, -200.0)
    group.links.new(split.outputs["Red"], max_rg.inputs[0])
    group.links.new(split.outputs["Green"], max_rg.inputs[1])
    max_rgb = group.nodes.new('ShaderNodeMath')
    max_rgb.operation = 'MAXIMUM'
    max_rgb.location = (0.0, -200.0)
    group.links.new(max_rg.outputs["Value"], max_rgb.inputs[0])
    group.links.new(split.outputs["Blue"], max_rgb.inputs[1])
    amount = group.nodes.new('ShaderNodeMath')
    amount.operation = 'MULTIPLY'
    amount.use_clamp = True
    amount.location = (200.0, -200.0)
    group.links.new(max_rgb.outputs["Value"], amount.inputs[0])
    group.links.new(group_input.outputs["Amount"], amount.inputs[1])

    mix = group.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    mix.location = (400.0, 0.0)
    colours = [socket for socket in mix.inputs if socket.type == 'RGBA']
    group.links.new(group_input.outputs["Colour"], colours[0])
    group.links.new(group_input.outputs["Tint"], colours[1])
    factor = next(socket for socket in mix.inputs if socket.name == "Factor" and socket.type == 'VALUE')
    group.links.new(amount.outputs["Value"], factor)
    result = next(socket for socket in mix.outputs if socket.type == 'RGBA')
    group.links.new(result, group_output.inputs["Color"])
    return group


def _weather_node(material, group, node_name, unique=False):
    """A group node for the copy-side fallback."""
    node = material.node_tree.nodes.new('ShaderNodeGroup')
    node.name = node.label = node_name
    node.node_tree = group
    node.location = (-600.0, 0.0)
    return node


def _feed(material, node, socket_name, source_socket):
    socket = _colour_socket(node, socket_name)
    for link in list(socket.links):
        material.node_tree.links.remove(link)
    material.node_tree.links.new(source_socket, socket)


def _take_over(material, node, from_node):
    result = next(socket for socket in node.outputs if socket.type == 'RGBA')
    for link in list(material.node_tree.links):
        if link.from_node != from_node or link.from_socket.name != "Color":
            continue
        if link.to_node == node:
            continue
        target = link.to_socket
        material.node_tree.links.remove(link)
        material.node_tree.links.new(result, target)


def _wet_kind(dry_stem):
    """Which map a `wet=` twin stands in for, as the suffix the copy wires it to."""
    for suffix in ("diff", "base", "shad_c", "ctrl", "area"):
        if dry_stem.endswith("_" + suffix):
            return suffix
    return dry_stem.rsplit("_", 1)[-1]


def _wet_group_name(material):
    """The per-material `Dry/Wet` datablock. Per material because the image textures live *inside* it."""
    return "Dry/Wet %s" % material.name


def _wet_group(material, kind):
    """The material's `Dry/Wet` group, created on first use and extended one map at a time.

    One input per dry map (`Dry <kind>`) plus `Mix`, one output per kind: the copy wires each dry map in, the group
    mixes its rain twin over it with the `Mix` value, and the mixed colour goes back out to whatever consumed the dry
    map. The wet image texture, its node and its mix live *inside* the datablock - sound only because the datablock
    belongs to this one material.
    """
    name = _wet_group_name(material)
    group = bpy.data.node_groups.get(name)
    if group is None:
        group = bpy.data.node_groups.new(name, 'ShaderNodeTree')
        group_input = group.nodes.new('NodeGroupInput')
        group_input.location = (-800.0, 0.0)
        group_output = group.nodes.new('NodeGroupOutput')
        group_output.location = (600.0, 0.0)
        group["uma_weather"] = "dry-wet"

    inputs = {item.name for item in group.interface.items_tree if getattr(item, "in_out", None) == 'INPUT'}
    outputs = {item.name for item in group.interface.items_tree if getattr(item, "in_out", None) != 'INPUT'}
    if "Dry " + kind not in inputs:
        group.interface.new_socket(name="Dry " + kind, in_out='INPUT', socket_type='NodeSocketColor')
    if kind not in outputs:
        group.interface.new_socket(name=kind, in_out='OUTPUT', socket_type='NodeSocketColor')
    if "Mix" not in inputs:
        group.interface.new_socket(name="Mix", in_out='INPUT', socket_type='NodeSocketFloat')
    return group


def _wet_group_node(material):
    """The copy's single `Dry/Wet` node, rebuilt if it still points at an older datablock."""
    tree = material.node_tree
    expected = _wet_group_name(material)
    node = tree.nodes.get("Dry/Wet")
    if node is not None:
        if node.node_tree is not None and node.node_tree.name == expected:
            return node
        tree.nodes.remove(node)
    node = tree.nodes.new('ShaderNodeGroup')
    node.name = node.label = "Dry/Wet"
    node.node_tree = _wet_group(material, "diff")
    node.location = (-1100.0, 0.0)
    return node


def _wet_map(material, kind, wet_stem, wet_path):
    """Put one rain map inside the material's group. True when it was added now."""
    group = _wet_group(material, kind)
    marker = "UMA Wet " + wet_stem
    if group.nodes.get(marker) is not None:
        return False
    group_input = next(node for node in group.nodes if node.type == 'GROUP_INPUT')
    group_output = next(node for node in group.nodes if node.type == 'GROUP_OUTPUT')

    row = len([node for node in group.nodes if node.type == 'TEX_IMAGE'])
    image = group.nodes.new('ShaderNodeTexImage')
    image.name = image.label = marker
    image.image = bpy.data.images.load(wet_path, check_existing=True)
    image.location = (-500.0, -260.0 - 180.0 * row)

    mix = group.nodes.new('ShaderNodeMix')
    mix.name = mix.label = "Mix " + kind
    mix.data_type = 'RGBA'
    mix.blend_type = 'MIX'
    mix.location = (-180.0, -260.0 - 180.0 * row)
    colours = [socket for socket in mix.inputs if socket.type == 'RGBA']
    group.links.new(group_input.outputs["Dry " + kind], colours[0])
    group.links.new(image.outputs["Color"], colours[1])
    factor = next(socket for socket in mix.inputs if socket.name == "Factor" and socket.type == 'VALUE')
    group.links.new(group_input.outputs["Mix"], factor)
    result = next(socket for socket in mix.outputs if socket.type == 'RGBA')
    group.links.new(result, group_output.inputs[kind])
    return True


def _mirror_wet_slot(material, kind):
    """Point a map's wet slot at its own dry file, for a material that has no rain twin for it.

    At any `Dry/Wet` value the pair then mixes the map with itself, so the look is the dry map and nothing has to be
    rewired, deleted or left dangling - the graph reads the same on every material, which is what the first attempt
    (relinking the dry map past the pair) did not. The cost is a second sample of the *same* image datablock, which
    the measurement of all four pairs put inside the noise of a render.
    """
    tree = material.node_tree
    dry = next((node for node in tree.nodes
                if node.type == 'TEX_IMAGE' and node.image is not None
                and _wet_kind(os.path.splitext(os.path.basename(node.image.filepath))[0]) == kind), None)
    if dry is None:
        return False
    slot = _wet_slot_for(material, dry)
    # the slot being *empty* is the case this exists for, so it is not a reason to stop
    if slot is None or slot.name == dry.name:
        return False
    if slot.image is None or slot.image.name != dry.image.name:
        slot.image = dry.image
        slot.interpolation = dry.interpolation
    return True


def _wire_wet_into_copy(material, dry_node, kind):
    """Feed the copy's dry map in, and route its consumers to the group's mixed output."""
    node = _wet_group_node(material)
    tree = material.node_tree
    socket = _colour_socket(node, "Dry " + kind)
    for link in list(socket.links):
        tree.links.remove(link)
    tree.links.new(dry_node.outputs["Color"], socket)
    result = next(item for item in node.outputs if item.name == kind)
    for link in list(tree.links):
        if link.from_node != dry_node or link.from_socket.name != "Color":
            continue
        if link.to_node == node:
            continue
        target = link.to_socket
        tree.links.remove(link)
        tree.links.new(result, target)


def _wet_slot_for(material, dry_node):
    """The empty image node paired with this dry map by the master material's own wet mixes, or None.

    `Umashaders-0.2.6.blend`'s master material carries, for each map it hands the group, a Mix whose other side is a
    second Image Texture left unbound - and every copy inherits the pair. So the pass fills an *image* and builds no
    nodes at all: measured on 1001, four pairs (diffuse, shaded, base, ctrl), all fed by one `Dry/Wet` value node.
    """
    tree = material.node_tree
    for link in list(dry_node.outputs["Color"].links):
        mix = link.to_node
        if mix.bl_idname != 'ShaderNodeMix' or getattr(mix, "data_type", "") != 'RGBA':
            continue
        for socket in [item for item in mix.inputs if item.type == 'RGBA']:
            if not socket.is_linked:
                continue
            source = socket.links[0].from_node
            # compared by *name*, not `is`: Blender hands out a fresh wrapper for the same node on every attribute
            # access, so `source is dry_node` is always False and the dry node itself came back as its own wet slot
            # (measured: the wet files landed on the dry texture nodes and the four wet slots stayed empty).
            if source.name == dry_node.name:
                continue
            if source.type == 'TEX_IMAGE':
                return source
    return None


def _bind_one_wet(material, wet_stem, root):
    """One map's rain twin, inside the material's own `Dry/Wet` group. True when newly wired, None when already."""
    dry_stem = wet_stem[:-len("_wet")]
    tree = material.node_tree
    dry = next((node for node in tree.nodes
                if node.type == 'TEX_IMAGE' and node.image
                and os.path.splitext(os.path.basename(node.image.filepath))[0] == dry_stem), None)
    if dry is None:
        return "%s is not bound on this material" % dry_stem

    path = os.path.join(os.path.dirname(bpy.path.abspath(dry.image.filepath)), wet_stem + ".png")
    if not os.path.exists(path):
        return "%s is named by the token but not beside the model" % (wet_stem + ".png")

    slot = _wet_slot_for(material, dry)
    if slot is not None:
        image = bpy.data.images.load(path, check_existing=True)
        if slot.image is None or slot.image.name != image.name:
            slot.image = image
            slot.image.colorspace_settings.name = dry.image.colorspace_settings.name
            slot.interpolation = dry.interpolation
        return True

    # a library without the pairs (spork-1.0 today, and the brows material here) gets the per-material group
    kind = _wet_kind(dry_stem)
    added = _wet_map(material, kind, wet_stem, path)
    _wire_wet_into_copy(material, dry, kind)
    return True if added else None


def dirt_stems(comment):
    """The dirt overlay files a material's `dirt=` tokens name."""
    stems = []
    for token in (comment or "").split():
        if not token.startswith("dirt="):
            continue
        for name in token[len("dirt="):].split(","):
            name = name.strip()
            if name and name not in stems:
                stems.append(name)
    return stems


#: The map a material's dirt overlay goes over: its base colour one. A `dirt=` token names one file per material
#: rather than one per map, so there is no stem to pair with and the overlay is material-wide.
DIRT_TARGET_SUFFIXES = ("_diff",)


def _dirt_target(material):
    """The image node the dirt overlay mixes over: the material's base colour map, or its first bound map."""
    images = [node for node in material.node_tree.nodes if node.type == 'TEX_IMAGE' and node.image]
    for suffix in DIRT_TARGET_SUFFIXES:
        for node in images:
            if os.path.splitext(os.path.basename(node.image.filepath))[0].endswith(suffix):
                return node
    return images[0] if images else None


def bind_dirt_maps(meshes, root):
    """Mix each material's dirt overlay over its dry map, driven by `root["Dirt"]`.

    The exporter writes the game's dirt maps beside the dry ones and names them per material with a `dirt=`
    token. Measured, they are **masks rather than overlays**: 256x256 on the body and 128x128 on the face, more
    than 98% of their pixels below 0.5, bright only where the character is dirty. And they are **channel packed**:
    R, G and B are three independent masks, not a colour - on the body all three are used (R/G/B mean 0.085 /
    0.079 / 0.081, pairwise correlation within 0.01 of zero, 26% of pixels structurally different), while the
    face's blue channel is *empty* (min 0, max 0) and its marks live in R and G. Alpha is 1 everywhere.

    That is why the three channels are combined with `max`, not with a luminance weighting: a pure red mark
    contributes 0.21 of its strength through luminance and dilutes a face map whose marks are red and green,
    while `max` takes the union of coverage, which is what "dirty where any layer says so" means:

        colour_out = colour_dry * lerp(1, Dirt tint, max(dirt.r, dirt.g, dirt.b) * Dirt)

    Which channel is what the game loads it for is **not known**: the shader's interface says the map arrives
    through `_DirtTex` and is weighted by a per-material `_DirtRate` *Vector4*, a per-material `_DirtScale`
    scalar (1.0 on body and hair, 0.3 on the face) and the globals `_DirtRate` (three floats), `_GlobalDirtColor`,
    `_GlobalDirtToonColor` and `_GlobalDirtRimSpecularColor` - and `Gallop.CharaShaderEffectData` declares an
    effect index `DATA_SET_DIRT` whose application is not in the decompile. So the maths here is this add-on's,
    the map is the game's.

    That is a look this add-on chose, not one copied from the game: the shader's own rule would come from
    `_GlobalDirtColor` and `_DirtRate`, which the viewer never drives (see DIRT_COLOUR). Both halves are exposed,
    so the look is a value rather than a bake - `Dirt` dials the strength, the colour node is editable in the
    material.

    Idempotent: the nodes are named after the material, so a second run adopts them instead of adding another
    overlay on top.
    """
    report = {"materials": 0, "bound": 0, "missing": [], "notes": [], "repaired": 0}
    for mesh in meshes:
        for slot in mesh.material_slots:
            material = slot.material
            if material is None or material.node_tree is None:
                continue
            report["repaired"] += _drop_stale_weather(material)
            comment = getattr(getattr(material, "mmd_material", None), "comment", "") or ""
            stems = dirt_stems(comment)
            if not stems:
                continue
            report["materials"] += 1
            # one path only: `_bind_one_dirt` fills the master material's `Dirt Map` node when the library has one,
            # hands the mask to a library that has the sockets but no node, and builds the copy-side chain for a
            # library with neither. The older `_bind_dirt_socket` ran first here and left a second image node behind
            # ("UMA Dirt Map <stem>" beside the master's), which is the mess this replaces.
            outcome = _bind_one_dirt(material, stems[0], root)
            if outcome is True:
                report["bound"] += 1
            elif outcome == "library":
                report["bound"] += 1
                report["library"] = report.get("library", 0) + 1
            elif outcome is not None:
                report["missing"].append("%s: %s" % (material.name, outcome))
    return report


def _drop_old_dirt_group(material):
    """Remove the copy-side dirt group an earlier build put in, once the library does the work itself."""
    for node in [node for node in material.node_tree.nodes
                 if node.type == 'GROUP' and node.node_tree is not None
                 and node.node_tree.name == DIRT_GROUP]:
        material.node_tree.nodes.remove(node)


def _bind_one_dirt(material, dirt_stem, root):
    """One material's dirt overlay, applied by the shared `UMA Dirt` group. True when wired, None when already."""
    tree = material.node_tree
    target = _dirt_target(material)
    if target is None:
        return "no bound map to mix the dirt over"
    if tree.nodes.get("UMA Dirt") is not None:
        return None

    path = os.path.join(os.path.dirname(bpy.path.abspath(target.image.filepath)), dirt_stem + ".png")
    if not os.path.exists(path):
        return "%s is named by the token but not beside the model" % (dirt_stem + ".png")

    # the master material carries the `Dirt Map` image node already, wired to the group's socket, so the run only
    # fills it and builds nothing in the copy. A library without one gets the copy-side chain below.
    slot = tree.nodes.get('Dirt Map')
    if slot is not None and slot.type == 'TEX_IMAGE':
        image = bpy.data.images.load(path, check_existing=True)
        if slot.image is None or slot.image.name != image.name:
            slot.image = image
            slot.image.colorspace_settings.name = 'Non-Color'
        _drop_old_dirt_group(material)
        return 'library'

    dirt = tree.nodes.new('ShaderNodeTexImage')
    dirt.name = dirt.label = DIRT_NODE_PREFIX + dirt_stem
    dirt.image = bpy.data.images.load(path, check_existing=True)
    # a mask, not a colour: nothing here should be decoded through the sRGB curve
    dirt.image.colorspace_settings.name = "Non-Color"
    uv = next((link for link in tree.links
               if link.to_node == target and link.to_socket.name == "Vector"), None)
    if uv is not None:
        tree.links.new(uv.from_socket, dirt.inputs["Vector"])

    # The shipped library carries the dirt maths itself, on both colour chains and after its inputs - which is
    # what makes dirt visible on the shaded side too, and what stops the rain maps from overriding it. Hand it the
    # mask and stop there; a library without those sockets gets the copy-side chain below.
    library = [node for node in tree.nodes
               if node.type == 'GROUP' and node.node_tree is not None
               and _map_socket(node, (DIRT_AMOUNT_SOCKET,)) is not None
               and _map_socket(node, (DIRT_GROUP_SOCKET,)) is not None]
    if library:
        for node in library:
            socket = _map_socket(node, (DIRT_GROUP_SOCKET,))
            for link in list(socket.links):
                tree.links.remove(link)
            tree.links.new(dirt.outputs["Color"], socket)
        _drop_old_dirt_group(material)
        return "library"

    weather = _weather_node(material, weather_group("dirt"), "UMA Dirt")
    _feed(material, weather, "Colour", target.outputs["Color"])
    _feed(material, weather, "Map", dirt.outputs["Color"])
    _take_over(material, weather, target)
    return True


def outline_width_coverage(mesh_obj, attribute_name):
    """Share of the mesh whose green channel of ``attribute_name`` is non-zero, or None when it is absent."""
    mesh = mesh_obj.data
    layer = mesh.uv_layers.get(attribute_name)
    if layer is not None:
        data, accessor, components = layer.data, "uv", 2
    else:
        attribute = mesh.attributes.get(attribute_name)
        if attribute is None:
            return None
        kind = attribute.data_type
        if "COLOR" in kind:
            data, accessor, components = attribute.data, "color", 4
        elif kind == "FLOAT2":
            data, accessor, components = attribute.data, "vector", 2
        else:
            data, accessor, components = attribute.data, "vector", 3

    values = [0.0] * (len(data) * components)
    try:
        data.foreach_get(accessor, values)
    except (AttributeError, TypeError, RuntimeError):
        return None
    channel = values[1::components]
    if not channel:
        return None
    return sum(1 for value in channel if abs(value) > 1e-6) / len(channel)


def point_outline_group_at(group, attribute_name, depth=0, limit=4):
    """Point the attribute-reading nodes inside the outline group at ``attribute_name``."""
    changed = 0
    for node in group.nodes:
        if node.type == "INPUT_ATTRIBUTE":
            name_socket = node.inputs.get("Name")
            if name_socket is not None and name_socket.default_value != attribute_name:
                name_socket.default_value = attribute_name
                changed += 1
        elif node.type == "GROUP" and node.node_tree is not None and depth < limit:
            changed += point_outline_group_at(node.node_tree, attribute_name, depth + 1, limit)
    return changed


def contain_outline(operator, modifier, mesh_obj, blend_file, manifest, masters=None):
    """The optional containment described above: camera, width, material. Reports what it did.

    Every name it writes through comes from `manifest["outline"]` - the socket names with the legacy identifiers
    Blender 4.2-5.1 needs, the two attributes, and the outline material, which comes from `masters` (this shader's
    own copy of the library) rather than from `bpy.data.materials` by name, since two shaders in one scene have two
    materials called `Uma Outline Material`.
    """
    outline = (manifest or {}).get("outline") or {}
    inputs = outline.get("inputs") or {}
    group = getattr(modifier, "node_group", None)

    # 1. the camera the right_offset term measures from
    camera = bpy.context.scene.camera
    spec = inputs.get("camera") or {}
    if camera is not None:
        if spec and set_modifier_input(modifier, spec["name"], spec["identifier"], camera):
            print(f"[uma_addon] outline camera set to {camera.name!r}: without it the outline offsets away "
                  f"from the model's own origin instead of along the view ray, which is what makes it huge")
    else:
        print("[uma_addon] no scene camera, so the outline keeps offsetting from the model's origin - "
              "set a camera and run Shading again for a sane outline size")

    # 2. a width the group can actually use
    source_attribute = outline.get("source_attribute") or ""
    width_attribute = outline.get("width_attribute") or ""
    width = outline.get("width", 0.0)
    if group is not None and source_attribute and width_attribute:
        coverage = outline_width_coverage(mesh_obj, source_attribute)
        if coverage is not None and coverage >= 0.25:
            point_outline_group_at(group, source_attribute)
            print(f"[uma_addon] {source_attribute} carries a usable outline width "
                  f"({coverage:.0%} of the mesh), left as it is")
        else:
            attribute = mesh_obj.data.attributes.get(width_attribute)
            if attribute is None:
                attribute = mesh_obj.data.attributes.new(width_attribute, 'FLOAT_VECTOR', 'CORNER')
            attribute.data.foreach_set("vector", [0.0, width, 0.0] * len(mesh_obj.data.loops))
            mesh_obj.data.update()
            point_outline_group_at(group, width_attribute)
            if coverage is None:
                print(f"[uma_addon] {mesh_obj.name} has no {source_attribute} outline normal set; gave the "
                      f"shell a neutral width of {width} instead")
            else:
                print(f"[uma_addon] {source_attribute}'s green channel is zero over {(1 - coverage):.0%} of "
                      f"{mesh_obj.name} (an Agemasen export packs the vertex colour there, not an outline "
                      f"normal set); gave the shell a neutral width of {width} and left "
                      f"{source_attribute} alone")

    # 3. the shell's own material, so it reads as a line rather than the character's shading flipped
    material = (masters or {}).get(outline.get("material"))
    material_input = inputs.get("material") or {}
    if material is not None and material_input:
        operator.report({'INFO'}, "outline camera, width and material set")
        if set_modifier_input(modifier, material_input["name"], material_input["identifier"], material):
            print(f"[uma_addon] outline shell uses {material.name!r}")
    else:
        print(f"[uma_addon] the library has no {outline.get('material')!r} material, so the shell keeps the "
              "character's own material")


# --- the library in the scene --------------------------------------------------------------------------
#
# A scene can hold two shaders at once, and the reason it needs care is that both files name everything the same:
# the collection, the sphere, the sun empty, the master materials, the outline node group. So "is the library in
# the scene?" cannot be answered by name - it would reuse the first library's `Uma Shader` for the second shader,
# and the copy would look right while shading with the old group. What answers it is the tag
# `ShaderManifest.SOURCE_PROPERTY`, written on everything an append brings in, which is also what lets
# `UmaShaderControl.sun_object` pick the sun of the shader the *scene* has selected.

def library_masters(collection, manifest):
    """`{role: material}` for the copy of the library that came with *this* collection.

    The sphere in the library collection carries the master materials as slots (measured: four, the three the
    manifest names plus a placeholder), so they are looked up *there* rather than with `bpy.data.materials.get`,
    which would hand back the first library's material whose name matches - Blender renames the second library's to
    `Uma Shader.001`, and that suffix is the only thing that tells the two apart by name.
    """
    names = manifest.get("materials") or {}
    found = {}
    for obj in collection.all_objects:
        for slot in obj.material_slots:
            material = slot.material
            if material is None:
                continue
            for role, name in names.items():
                if role in found or not name:
                    continue
                if material.name == name or material.name.startswith(name + "."):
                    found[role] = material
    return found


def hide_library_carriers(collection):
    """Keep a library's carrier objects out of renders. Returns how many were changed.

    A library is a collection holding a sphere whose material *slots* are the master materials, plus the sun empty
    the settings live on. The sphere is a **carrier**, not scenery: it arrives on every append, and upstream's ball
    also carries a `Uma Outlines` geometry-nodes modifier so you can look at it to see the shell - their file ships
    it render-visible, which means a 0.36 m ball two metres from the character turns up in renders (measured:
    `shader_side_effects_check.py`). The preview is worth having in the *viewport*, so only the render flag is
    touched here; a library that wants its helpers out of the viewport as well hides its own collection, which
    Spork's does.

    Applied to a library that is already in the scene as well, so a file shaded before this existed is put right on
    its next `Shading` run instead of needing the library re-appended - and a user who wants the ball in a render can
    still untick it by hand, which is why nothing here is asserted about it.
    """
    changed = 0
    for obj in collection.all_objects:
        if obj.type == 'MESH' and not obj.hide_render:
            obj.hide_render = True
            changed += 1
    return changed


def ensure_library(manifest, blend_file, context):
    """Make sure this scene holds *this* shader's library. Returns `(collection, {role: material}, notes)`.

    Three cases, and the third is the one that matters: the library for this shader is already here (tagged with its
    id, so two shaders can be in one scene); a library is here with no tag at all, which can only be a file shaded
    before the tag existed - and then only the *default* shader's library could have been appended, so it is adopted
    and tagged; or nothing matches, and the file's own collection is appended, which Blender renames to
    "... Collection.001" when the other shader's is already there.
    """
    wanted = manifest["collection"]
    for collection in bpy.data.collections:
        if wanted not in collection.name:
            continue
        source = collection.get(ShaderManifest.SOURCE_PROPERTY)
        if source == manifest["id"]:
            hide_library_carriers(collection)
            return collection, library_masters(collection, manifest), []
        if source is None and manifest["id"] == ShaderManifest.DEFAULT_ID:
            collection[ShaderManifest.SOURCE_PROPERTY] = manifest["id"]
            hide_library_carriers(collection)
            return collection, library_masters(collection, manifest), \
                ["adopted the untagged %r as %s's library" % (collection.name, manifest["id"])]

    before = set(bpy.data.collections)
    file_collection = None
    with bpy.data.libraries.load(blend_file, link=False) as (data_from, data_to):
        file_collection = next((name for name in data_from.collections if wanted in name), None)
        if file_collection is not None:
            data_to.collections.append(file_collection)
    if file_collection is None:
        return None, {}, ["%s has no collection matching %r" % (manifest["blend"], wanted)]

    fresh = [collection for collection in bpy.data.collections if collection not in before]
    for collection in fresh:
        collection[ShaderManifest.SOURCE_PROPERTY] = manifest["id"]
        hide_library_carriers(collection)
    collection = fresh[0] if fresh else None
    if collection is None:
        return None, {}, ["%s was appended but is not in bpy.data.collections" % file_collection]
    if collection.name not in context.scene.collection.children:
        context.scene.collection.children.link(collection)

    masters = library_masters(collection, manifest)
    notes = []
    if len(masters) < len(manifest.get("materials") or {}):
        notes.append("%r carries %d of the %d materials the manifest names (%s); the sphere is what holds them, so "
                     "a scene whose sphere was deleted shades from what is left"
                     % (collection.name, len(masters), len(manifest.get("materials") or {}),
                        ", ".join(sorted(masters))))
    return collection, masters, notes


def ensure_material(blend_file, material_name, manifest_id):
    """A material out of a named library, tagged so the *same* one is found on the next run.

    The outline is the reason this exists. `outline.blend` names the file a manifest's shell comes out of, and since
    2.25.0 that is both halves of it: the node group (through `ensure_node_group`) *and* the material it paints with.
    Until then only the group came from that file and the material came from the shader's own `blend` - so a manifest
    naming our outline file still produced upstream's line look, measured in `shader_outline_material_check.py`.

    The tag is what makes it idempotent: the two libraries name their outline material the same, so asking by name
    would hand back whichever was there first (`library_masters` says the same about the master materials, and
    `ensure_node_group` about the groups). Blender renames the second append to `Uma Outline Material.001`, which is
    why the lookup accepts the numeric suffix rather than the bare name.
    """
    for material in bpy.data.materials:
        if material.get(ShaderManifest.SOURCE_PROPERTY) != manifest_id:
            continue
        if material.name == material_name or material.name.startswith(material_name + "."):
            return material
    if not material_name:
        return None
    before = set(bpy.data.materials)
    with bpy.data.libraries.load(blend_file, link=False) as (data_from, data_to):
        if material_name not in data_from.materials:
            return None
        data_to.materials.append(material_name)
    fresh = [material for material in bpy.data.materials if material not in before]
    for material in fresh:
        material[ShaderManifest.SOURCE_PROPERTY] = manifest_id
    return fresh[0] if fresh else None


def ensure_node_group(blend_file, group_name, manifest_id, adopt=True):
    """The shader file's own copy of a node group, tagged like the collection, or None when the file has none.

    Both shaders name their outline group `Uma Outlines`, so the same by-name trap applies: a mesh shaded with one
    shader and a mesh shaded with the other would otherwise be given the same group. The tag is what separates them,
    and a group that is already there with no tag is adopted when it is the default shader asking.

    `adopt=False` turns that adoption off, which is what a manifest naming `outline.blend` needs: there the group is
    supposed to come from *that* file, so an untagged group of the same name - upstream's 64-node shell, appended by
    a build from before the tags existed - must not be mistaken for ours and re-tagged as if it were.
    """
    for group in bpy.data.node_groups:
        if group.name == group_name and group.get(ShaderManifest.SOURCE_PROPERTY) == manifest_id:
            return group
    if adopt and manifest_id == ShaderManifest.DEFAULT_ID:
        untagged = [group for group in bpy.data.node_groups
                    if group.name == group_name and not group.get(ShaderManifest.SOURCE_PROPERTY)]
        if untagged:
            untagged[0][ShaderManifest.SOURCE_PROPERTY] = manifest_id
            return untagged[0]

    before = set(bpy.data.node_groups)
    with bpy.data.libraries.load(blend_file, link=False) as (data_from, data_to):
        if group_name not in data_from.node_groups:
            return None
        data_to.node_groups.append(group_name)
    fresh = [group for group in bpy.data.node_groups if group not in before]
    for group in fresh:
        group[ShaderManifest.SOURCE_PROPERTY] = manifest_id
    return fresh[0] if fresh else None


#: `context.mode` names a mode per data type ('EDIT_MESH'), where `bpy.ops.object.mode_set` wants the generic one
#: ('EDIT'). Only the ones a run can *find* itself in are listed; anything else falls back to OBJECT.
_MODE_SET_NAME = {"EDIT_MESH": "EDIT", "EDIT_ARMATURE": "EDIT", "EDIT_CURVE": "EDIT", "EDIT_SURFACE": "EDIT",
                  "EDIT_META": "EDIT", "EDIT_LATTICE": "EDIT", "EDIT_TEXT": "EDIT", "POSE": "POSE",
                  "OBJECT": "OBJECT"}


def leave_mode_as_found(context, mode):
    """Put the file back in the mode the run found it in. Returns whether it had to change anything.

    A **guarantee at the top level** rather than a third place to fix: every step that switches modes is supposed to
    switch back (`FaceNormals.split_face_into_object` does, including on its failure path), and this exists because
    the user's report was "running Looper's shader takes the user into edit mode" long after that was fixed - so the
    operator no longer trusts the steps inside it to get this right. Whatever happens in a run, the mode is the one
    it started with when the run ends, and when that took fixing the console says so by name.

    Nothing is silenced: a step that leaks a mode still prints its own line, and this one says which mode it had to
    put back - which is what makes the next report of this answerable instead of a guess.
    """
    if context.mode == mode:
        return False
    wanted = _MODE_SET_NAME.get(mode, "OBJECT")
    try:
        bpy.ops.object.mode_set(mode=wanted)
    except Exception as error:  # noqa: BLE001 - a courtesy to the user, never part of the result
        print("[uma_addon] could not put the mode back to %s (%s: %s)" % (mode, type(error).__name__, error))
        return False
    if context.mode != mode:
        print("[uma_addon] a run that started in %s has ended in %s" % (mode, context.mode))
    else:
        print("[uma_addon] put the mode back to %s, which a step inside the run had changed" % mode)
    return True


class ApplyShader(bpy.types.Operator):
    '''Apply uma shader to the model'''
    bl_idname = "uma.apply_shader"
    bl_label = "Shading"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return context.active_object and context.active_object.type == 'MESH' and len(context.selected_objects) == 1

    def execute(self, context: bpy.types.Context):
        """One `Shading` pass, which leaves the mode exactly as it found it.

        The mode a run ends in is the one thing a user notices when it goes wrong, and no step inside the run is
        trusted to get it right: what is guaranteed here is the *outcome*.

        A run that starts in Edit Mode is refused rather than attempted. Standard Blender behaviour for that is a
        `poll` that fails, but a panel button that greys out says nothing to the user, so this says why - and the
        refusal is not fussiness: measured, a run from Edit Mode gets as far as writing the outline's width attribute
        on the *edit* mesh, where that attribute has no elements yet
        (`TypeError: foreach_set(..) sequence length mismatch given 239832, needed 0` out of `contain_outline`), and
        the shading is left half applied.
        """
        mode = context.mode
        if mode != "OBJECT":
            self.report({'ERROR'}, "%s needs Object Mode (%s is in %s): press Tab to leave it, then run it again"
                        % (self.bl_label,
                           context.active_object.name if context.active_object is not None else "the active object",
                           mode))
            return {'CANCELLED'}
        try:
            # The whole run is one audit step: it creates materials, copies and drivers, so a failure half way
            # through can be rolled back to what was there before instead of leaving a partly shaded model.
            with audit.step("Shading", target=context.active_object) as audit_step:
                result = self._apply(context)
                audit_step.check("the shading run finished", result == {'FINISHED'}, str(result))
            return result
        finally:
            leave_mode_as_found(context, mode)
            # The run's steps are closed here rather than at the end of `_apply`, because `_apply` has five early
            # `CANCELLED` returns (a missing manifest, a missing library, a part with no image to derive from) and a
            # progress bar left open covers the status bar for the rest of the session.
            if Progress is not None:
                Progress.finish_running()
            # Written even when the run failed: a failed run is the one that has to be explainable.
            audit.write_report()

    def _apply(self, context: bpy.types.Context):
        obj = context.active_object

        # The outline containment is a scene setting, drawn under the Shading button in the UMA panel, and it
        # is read here rather than kept as a property of this operator: an operator property has nowhere to
        # appear until the operator has run at least once (F9, Adjust Last Operation), which is exactly how
        # the first version of this toggle ended up invisible in the UI.
        fix_outlines = bool(getattr(getattr(context.scene, "uma_scene", None), "fix_outlines", False))
        
        # The shader this run applies, and everything it is made of - the .blend, the collection to append, the
        # part rules, the materials, the texture recipes, the per-part toggles and the outline. The *scene* decides
        # which shader that is (`scene.uma_scene.shader`, chosen in the shading panel), so the context goes in. A
        # manifest that is missing cannot be worked around, so it cancels; one that is readable but incomplete is
        # reported and the run carries on, applying every part of the look that *was* described.
        manifest, problems = ShaderManifest.active(context)
        if manifest is None:
            audit.check("Shading", "a shader manifest was found", False,
                        "; ".join(problems or ["unknown reason"]))
            self.report({'ERROR'}, "no shader manifest: %s" % "; ".join(problems or ["unknown reason"]))
            return {'CANCELLED'}
        audit.log("Shading", "shader %r, library %r", manifest.get("id"), manifest.get("blend"))
        for problem in problems:
            audit.warn("Shading", "the manifest of %s: %s" % (manifest.get('id'), problem))
            print(f"[uma_addon] the manifest of {manifest.get('id')}: {problem}")

        # 定位 manifest 指定的 shader 库文件
        blend_file = ShaderManifest.blend_path(manifest["blend"])

        if not os.path.exists(blend_file):
            self.report({'ERROR'}, f"{blend_file} not found")
            return {'CANCELLED'}

        # A shading run's own accounting: the four things it does, in the order it does them, each timed, and the
        # status bar saying which one is running (the user's ask - *"separate them into logical steps and log time...
        # so the user knows that it's working, and not just frozen"*). The weights are relative costs measured in
        # `docs/PERFORMANCE.md`: binding textures and hooking the drivers are the two that cost anything, and the
        # driver hook-up is by far the largest - one driver per setting per copy.
        steps = _steps("Shading")
        if steps:
            # The order the run actually does them in, with relative costs from `docs/PERFORMANCE.md`: the driver
            # hook-up is the largest by a long way (one driver per setting per copy - 287 on a seven-copy model),
            # and the texture binding is the second (an image load per rule per material).
            steps.plan(("read the shader's library", 2.0),
                       ("copy materials and bind textures", 4.0),
                       ("the outline shell", 1.0),
                       ("hook up the drivers", 8.0),
                       ("the face-normal transfer", 3.0))

        # 追加 Icosphere of Materials Collection
        if steps:
            with steps.phase("read the shader's library"):
                library, masters, problems_here = ensure_library(manifest, blend_file, context)
        else:
            library, masters, problems_here = ensure_library(manifest, blend_file, context)
        for problem in problems_here:
            print(f"[uma_addon] {problem}")
        if library is None:
            self.report({'ERROR'}, "%s not found in %s" % (manifest["collection"], manifest["blend"]))
            return {'CANCELLED'}

        # 遍历选中模型的材质槽
        source_nodes = manifest.get("source_image_nodes") or []
        recipes = manifest.get("textures") or {}
        # Only the slots this run will actually touch are counted, so the status line's "3 of 7" is true rather than
        # a number that includes slots the manifest skips.
        # The slots this run will touch: a material the manifest has a rule for *and* that is not a decal part
        # of the face rig. A decal (the cheek blush, the eye manga, the static tears) is an overlay with its own
        # texture, shown by deploying it with a vertex morph - shading one would wrap it in the character's
        # outline and paint it with a body-part shader, which is how `mtl_eff_chr_emo_eye_*` came to look like
        # an extra pair of eyes. The names come from the exporter's own tokens, not from a guess at the pattern.
        decal = decal_materials() if decal_materials is not None else set()

        def is_decal(name):
            bare = base_material_name(name)
            return any(bare == entry or bare.startswith(entry + ".") for entry in decal)

        # Every mesh of the character, not just the active one. A Shading run separates the face into its own
        # object (operators/FaceNormals.py), so from the second run on a character has two meshes carrying different
        # material slots - and this loop only ever re-materialled `context.active_object`. Running Shading again on
        # the body therefore left the face piece wearing the previous shader: one character in two looks at once,
        # which is the "half shaded" report. `character_objects` is the shader control's own resolution, so both
        # features agree on what "the character" is.
        character_meshes = []
        character_root = None
        if character_objects is not None:
            try:
                character_root, found = character_objects(context)
                character_meshes = [mesh for mesh in found if mesh is not None]
            except Exception:  # noqa: BLE001 - never take the shading run down over this
                character_meshes = []
        if not character_meshes:
            character_meshes = [obj]
        touched = [(mesh, slot) for mesh in character_meshes for slot in mesh.material_slots
                   if slot.material is not None and part_rule(manifest, slot.material.name) is not None
                   and not is_decal(slot.material.name)]
        if decal:
            steps and steps.note("leaving %d decal material(s) alone" % len(decal))
        # The advanced morphs are a step of their own (operators/MorphDrivers.py) rather than part of the shader
        # setup - the decal materials' blend and shadow behaviour and the @_@ turn do not need a shader at all.
        # The switch under the shader chooser runs it as part of a Shading pass, which is what most users want.
        #
        # It runs *after* the materials are copied, not before: the advanced-morph step drives the `UMA Hi N` rotate
        # nodes the shader library brings, and on a model that has not been shaded yet those nodes do not exist, so
        # a first run created the `Hi_*` properties and then found no node to drive - the highlights only worked
        # after a second Shading pass. The decal list above is computed first and stays first, because it decides
        # which slots this loop must not touch.
        advanced = bool(getattr(getattr(context.scene, "uma_scene", None), "advanced_morphs", True))
        if steps:
            steps.status("copy materials and bind textures (0 of %d)" % len(touched))
        # per-slot problems that used to abort the run; they skip the slot and are summarised at the end
        problems_seen = []
        for index, (mesh, slot) in enumerate(touched, start=1):
            old_mat = slot.material
            if not old_mat:
                continue
            # 判断部位类型
            rule = part_rule(manifest, old_mat.name)
            if rule is None:
                continue
            part_type = rule["id"]
            if steps:
                steps.note("copy materials and bind textures (%d of %d): %s" % (index, len(touched), old_mat.name))
            
            # 推导 Texture2D 贴图名
            if old_mat.node_tree:
                # 寻找原有材质里的图像节点来推导: one of the manifest's source node names, with an image if
                # there is one (a node carrying no image has no path to derive anything from)
                img_node = next((n for n in old_mat.node_tree.nodes if n.name in source_nodes and n.image), None) \
                    or next((n for n in old_mat.node_tree.nodes if n.name in source_nodes), None)
                if img_node is None or img_node.image is None:
                    # skip *this slot* and carry on: a `return` here aborted the whole run mid-loop, leaving the
                    # slots before it already re-materialed and the ones after it untouched - a half-shaded
                    # character with no way to tell which half. The rest of the character is still shadeable.
                    problem = ("%s: no source image node to derive the texture path from; that material is left "
                               "as it was" % old_mat.name)
                    problems_seen.append(problem)
                    self.report({'WARNING'}, problem)
                    continue
                img_path = bpy.path.abspath(img_node.image.filepath)
                tex_dir = os.path.dirname(img_path)
                tex_diff = os.path.basename(img_path)

                # 找到该部位对应的 shader 材质：from *this* shader's library copy, not by name
                role = rule.get("material")
                uma_shader = masters.get(role)
                if uma_shader is None:
                    problem = ("%s: the %s library carries no %r material (%s); that slot is left as it was"
                               % (old_mat.name, manifest["blend"], role,
                                  (manifest.get("materials") or {}).get(role)))
                    problems_seen.append(problem)
                    self.report({'WARNING'}, problem)
                    continue

                # 对材质进行深拷贝并替换
                #
                # Reuse before copying. A slot that is already wearing *this* shader's copy needs nothing done to it
                # but the texture binding below, and copying again is what made the names climb: the new copy was
                # named after the old one while the old one still existed, so Blender handed it the next free suffix
                # and a model shaded three times ended up with `.002`/`.003` (measured,
                # `material_copies_check.py`). Re-running Shading is now idempotent: same material object, same name,
                # no orphans. The tag is `uma_shader_source`, set below and on every copy this add-on makes.
                old_mat_name = old_mat.name
                # The pmx comment has to survive the copy: it is what every token reader looks at - the rain
                # maps' wet=, the tear scroll's scroll=, the advanced morphs' morph= - and a shaded copy
                # that drops it blinds all of them (measured: the rain pass found no material carrying wet=).
                # Read before the copy because the old material is removed below when it had no other user.
                old_comment = getattr(getattr(old_mat, "mmd_material", None), "comment", "") or ""
                reused = old_mat.get(ShaderManifest.SOURCE_PROPERTY) == manifest["id"]
                if reused:
                    new_mat = old_mat
                else:
                    new_mat = uma_shader.copy()
                    if old_mat.users <= 1:
                        bpy.data.materials.remove(old_mat)
                    # 记录这份拷贝来自哪个 shader：a scene can wear two shaders, and the control has to know which
                    # one each copy belongs to - its settings table and the sun its globals live on both follow from
                    # this (`UmaShaderControl.shader_of`). Without the tag a copy can only be guessed at from the node
                    # group it drives, which is the fallback for files shaded before the tag existed.
                    new_mat[ShaderManifest.SOURCE_PROPERTY] = manifest["id"]
                    slot.material = new_mat
                # which *role* of its shader this copy is: a settings row may address a node inside a specific
                # material (the eye's `CrySwitch`), and this is how the control tells that copy from a body's. Written
                # on the reuse path as well, so a copy shaded before the tag existed picks it up on its next run
                # instead of having to be re-shaded from scratch.
                new_mat[ShaderManifest.ROLE_PROPERTY] = role
                if old_comment:
                    try:
                        new_mat.mmd_material.comment = old_comment
                    except AttributeError:
                        pass
                # A name that says what the material is for: the model's own name plus the part this run matched it
                # as (`bdy`, `hair`, `face`, ...). Derived rather than allocated, so it stops moving - and stripped
                # of a suffix this same run already added, or a third Shading run would read `mtl_x [hair] [hair]`.
                # Only *our* suffix is stripped: a model material legitimately ending in `[something]` keeps it.
                suffix = " [%s]" % part_type
                base = old_mat_name[:-len(suffix)] if old_mat_name.endswith(suffix) else old_mat_name
                new_mat.name = base + suffix
                nodes = new_mat.node_tree.nodes

                # 贴图：该部位自己的配方，没有就用手册里的 default
                recipe = recipes.get(part_type) or recipes.get("default") or []
                for texture_rule in recipe:
                    bind_texture(nodes, texture_rule, tex_dir, tex_diff, img_path, part_type)

                # 部位自己的开关（脸部的 Toggle If Face，等等）
                for spec in manifest.get("part_inputs") or []:
                    if spec.get("part") == part_type:
                        set_group_input(nodes, spec)
        if steps:
            steps.mark("copy materials and bind textures")

        # The decals get their own material rather than a copy of a body part's: unlit, because their lighting model
        # is mmd_tools' (the scene's lights) while everything around them lights from the `Uma Sun` empty. This runs
        # before the advanced morphs on purpose - the spin and the tear scroll put their own nodes on these very
        # materials, so the copies have to exist first.
        decal_report = apply_decal_material(manifest, masters, decal, character_meshes)
        if decal_report["materials"]:
            steps and steps.note("decal materials: %d unlit %r copy(ies), %d map(s) bound"
                                 % (decal_report["materials"],
                                    (manifest.get("materials") or {}).get("decal"), decal_report["bound"]))
        for note in decal_report["notes"]:
            print(f"[uma_addon] {note}")

        # The rain maps, after the decal copies exist so every material has its nodes. Driven by one property
        # per character (see bind_wet_maps), and gated on the tokens: no wet= means nothing to bind.
        wet_root = character_root or _uppermost_parent(obj)
        wet_report = bind_wet_maps(character_meshes, wet_root) if wet_root is not None else \
            {"materials": 0, "bound": 0, "missing": [], "notes": []}
        if wet_report["bound"]:
            # the property is created at 0 and nothing says so: a run that ends with the maps bound and the
            # model looking exactly as before reads as "it did not work" (measured - that is how the user read
            # it) unless the note says where the knob is and that it starts at the clean end
            if wet_report.get("sockets"):
                steps and steps.note("rain maps: %d bound on the shader's own Wet Map socket - the Wet setting "
                                     "drives them (panel, or the Uma Sun for every uma)"
                                     % wet_report["bound"])
            else:
                steps and steps.note("rain maps: %d bound across %d material(s) - the Wet property on %s starts at "
                                     "0, raise it for the rain look"
                                     % (wet_report["bound"], wet_report["materials"],
                                        wet_root.name if wet_root is not None else "the character root"))
        for note in wet_report["missing"]:
            print(f"[uma_addon] wet map not bound: {note}")

        # The dirt overlay, in the same shape: one property per character, one overlay per material that names a
        # map. It *mixes toward* a colour rather than swapping a map, because the dirt maps are masks (measured,
        # see bind_dirt_maps) - a multiply would blacken the model instead of dirtying it.
        dirt_report = bind_dirt_maps(character_meshes, wet_root) if wet_root is not None else \
            {"materials": 0, "bound": 0, "missing": [], "notes": []}
        if dirt_report["bound"]:
            if dirt_report.get("sockets"):
                steps and steps.note("dirt maps: %d bound on the shader's own Dirt Map socket - the Dirt setting "
                                     "drives them (panel, or the Uma Sun for every uma)"
                                     % dirt_report["bound"])
            else:
                steps and steps.note("dirt maps: %d overlay(s) across %d material(s) - the Dirt property on %s "
                                     "starts at 0, raise it for the dirty look"
                                     % (dirt_report["bound"], dirt_report["materials"],
                                        wet_root.name if wet_root is not None else "the character root"))
        for note in dirt_report["missing"]:
            print(f"[uma_addon] dirt map not bound: {note}")

        # **Every** material says what it is, not only the ones this run shapes. A part carries its part id
        # (`[face]`, `[hair]`), a decal carries `[decal]`, and anything the manifest has no rule for - the sub-parts
        # of a decal, a material on a part this add-on does not shade - carries `[stock]`. Without this, a list of
        # thirty stock names left the decals and the untouched ones indistinguishable from the shaded ones (the user's
        # ask: *"Could we give all the materials proper names? The stock ones are hard to navigate"*).
        # Idempotent: our own suffix is stripped before it is added, so a third run cannot read `mtl_x [stock] [stock]`.
        renamed = 0
        for mesh in character_meshes:
            for slot in mesh.material_slots:
                material = slot.material
                if material is None or is_decal(material.name):
                    continue
                if role_suffix(material.name) == " [stock]":
                    continue
                bare = base_material_name(material.name)
                if part_rule(manifest, bare) is not None:
                    continue
                material.name = bare + " [stock]"
                renamed += 1
        if renamed:
            steps and steps.note("%d untouched material(s) named [stock]" % renamed)

        # now the shader materials exist, so the advanced-morph drivers can be hooked against them
        if advanced and setup_advanced_morphs is not None:
            advanced_report = setup_advanced_morphs()
            if steps:
                if advanced_report.get("decal_materials"):
                    steps.note("advanced morphs: %d decal material(s) blended, no shadow"
                               % advanced_report["decal_materials"])
                if advanced_report.get("spin", {}).get("drivers"):
                    steps.note("advanced morphs: the @_@ eye manga turns")
                if advanced_report.get("highlights", {}).get("drivers"):
                    steps.note("advanced morphs: the eye highlights are driven")

        # 为选中模型加上 shader 手册里说的那个 outline 几何节点
        #
        # Which file that group comes from is the manifest's business, not the shader's: `outline.blend` names
        # another library to take it out of, and it exists for one measured reason. Our own outline group is 71
        # nodes and carries `Only Depth Offset` and `Value`; upstream's 0.2.6 ships a 64-node one with neither, so a
        # character shaded with 0.2.6 quietly got upstream's shell while our code wrote at socket names that were not
        # there (it reports instead of raising, so nothing looked broken). Naming `Umashaders.blend` here gives every
        # shader our outline - and that file ships anyway, being the action library. `adopt=False` because the file
        # is authoritative: an untagged group of the same name is NOT the one this manifest asked for.
        #
        # The shell is two haloes of the same decision, and since 2.25.0 the material follows the group: the modifier
        # is ours *and* it paints with the material from that same file. Before that the material came from the
        # shader's own library, so a manifest naming our outline file still drew upstream's line - measured, and the
        # whole of `docs/OUTLINES.md`'s subject matter. `outline_masters` is the library's own `{role: material}`
        # with that one role replaced.
        outline = manifest.get("outline") or {}
        modifier_name = outline.get("modifier")
        group_name = outline.get("group")
        outline_blend = ShaderManifest.blend_path(outline["blend"]) if outline.get("blend") else ""
        outline_masters = masters
        if outline_blend and outline.get("material"):
            outline_material = ensure_material(outline_blend,
                                               (manifest.get("materials") or {}).get(outline["material"]),
                                               manifest["id"])
            if outline_material is not None:
                outline_masters = dict(masters)
                outline_masters[outline["material"]] = outline_material
            else:
                print(f"[uma_addon] {outline['blend']} has no {outline.get('material')!r} material, so the shell "
                      "keeps the one this shader's own library carries")
        if outline and modifier_name and group_name:
            if modifier_name not in obj.modifiers:
                node_group = ensure_node_group(outline_blend or blend_file, group_name, manifest["id"],
                                               adopt=not outline_blend)
                if node_group:
                    geom_mod = obj.modifiers.new(name=modifier_name, type='NODES')
                    geom_mod.node_group = node_group
                elif outline_blend:
                    print(f"[uma_addon] {outline['blend']} has no {group_name!r} node group, so {obj.name} gets no "
                          f"outline shell; the manifest's 'outline.blend' names it")

            geom_mod = obj.modifiers.get(modifier_name)
            if geom_mod is not None:
                # was: geom_mod["Input_15"] = 0.1
                depth = (outline.get("inputs") or {}).get("depth_offset") or {}
                if depth:
                    set_modifier_input(geom_mod, depth["name"], depth["identifier"], depth["value"])
                if fix_outlines:
                    contain_outline(self, geom_mod, obj, blend_file, manifest, outline_masters)
        if steps:
            steps.mark("the outline shell")

        # The central shading control: one property per setting on the sun empty, one override per character on
        # its root empty, and a driver per setting per copy resolving override -> global. Hooked up here so a
        # freshly shaded character is connected without a second click; switchable in the UMA panel, because a
        # scene that is exported or handed on wants the values baked into the materials instead (see
        # docs/SHADER_LOOK.md). This reads the scene setting rather than operator input for the same reason
        # `fix_outlines` does: an operator property has nowhere to be seen until the operator has run.
        control = bool(getattr(getattr(context.scene, "uma_scene", None), "shader_control", True))
        if report_export is not None:
            # nothing to build for the extra morphs any more - the parts are deploy shape keys, which MMD
            # shows on its own - but a file whose parts did not survive the round trip is worth saying out loud
            morph_report = report_export()
            if morph_report.get("notes"):
                self.report({'WARNING'}, "%s: %s" % (morph_report.get("tag"), "; ".join(morph_report["notes"])))
        if control and hook_shader_control is not None:
            report = hook_shader_control(context)
            verification = report.get("verified") or {}
            if verification.get("wrong_count"):
                first = verification["wrong"][0]
                self.report({'WARNING'}, "%s: %d driver(s) made, but %s / %s still reads %s instead of %s"
                            % (SHADER_CONTROL_TAG, report.get("drivers", 0), first["material"],
                               first["setting"], first["actual"], first["expected"]))
            else:
                print("[uma_addon] %s: %d driver(s) over %d cop(y/ies), %d value(s) verified"
                      % (SHADER_CONTROL_TAG, report.get("drivers", 0), report.get("copies", 0),
                         verification.get("checked", 0)))
            for note in report.get("notes", []):
                print("[uma_addon] %s: %s" % (SHADER_CONTROL_TAG, note))
        if steps:
            steps.mark("hook up the drivers")

        # The world-light option is left exactly as upstream ships it. 2.23.0 patched it - the sample through a soft
        # band instead of a hard threshold, and the sun taken out of the world branch - and 2.23.1 took that back out:
        # the shading was still not good enough to prefer over upstream's (docs/WORLD_LIGHT_INFLUENCE.md sections
        # 8-10), and the user's call is to hand testers the shader exactly as Looper wrote it, so their feedback is
        # about *his* shader rather than our fork of it. What is left is the aiming, which touches no shader datablock.
        scene = getattr(context.scene, "uma_scene", None)

        # The Shading run no longer aims the sun: the scene setting that made it do so was removed in 2.31.0 (the
        # user: *"it's not used by anyone"*), and the button in the shading panel does it on demand
        # (`operators/WorldLight.py` is untouched - `aim_at_key_light()` is what both the button and this comment
        # refer to).


        # The face normals step (see operators/FaceNormals.py): a hidden static copy of the face plus a data
        # transfer of its custom split normals, so a facial morph does not drag the face's shading normals
        # with it. On by default and switchable in the panel - the manual setup it automates is the usual
        # one - and it must never take the shading run down with it, so anything it raises is reported and
        # the run carries on.
        if bool(getattr(getattr(context.scene, "uma_scene", None), "face_normals", False)) \
                and apply_face_normals is not None:
            try:
                face_report = apply_face_normals(context)
                done = [entry for entry in face_report["targets"] if not entry.get("skipped")]
                for entry in done:
                    print("[uma_addon] %s: %s %s a static copy, transfer on %s%s"
                          % (face_report["tag"], entry["object"], entry["copy"], entry["modifier"],
                             "" if not entry.get("limited_to_group")
                             else " limited to %s" % entry["limited_to_group"]))
                for note in face_report["notes"]:
                    print("[uma_addon] %s: %s" % (face_report["tag"], note))
                if not done:
                    print("[uma_addon] %s: no face found, so no normal transfer was set up"
                          % face_report["tag"])
            except Exception as error:  # noqa: BLE001 - never take the shading run down
                print("[uma_addon] face normal transfer failed (%s: %s); the shading is applied without "
                      "it" % (type(error).__name__, error))
        if steps:
            # The bar is closed by `execute`'s `finally` (`Progress.finish_running`), so this last step is only the
            # timing - the `timings:` line is printed when the run is closed, on every path out.
            steps.mark("the face-normal transfer")

        # Slots that were skipped rather than aborting the run, said once at the end where they cannot be missed.
        if problems_seen:
            self.report({'WARNING'}, "%d material slot(s) were left as they were: %s"
                        % (len(problems_seen), "; ".join(problems_seen)))
            for problem in problems_seen:
                print("[uma_addon] shading: %s" % problem)

        # The shader control's own verification, re-run after the face step. The control resolves a value as
        # `local if local >= 0 else glob`, so a variable that no longer resolves - a root empty replaced by the
        # separation, a property deleted - evaluates to 0.0 and `0 >= 0` holds, which drives the socket to *zero*
        # silently. `hook()` verifies what it just made, but nothing looked again after the later steps had moved
        # objects around, and "all the shader drivers are 0" is exactly how that is reported by a user.
        if verify_shader_control is not None:
            try:
                after = verify_shader_control(context)
                wrong = after.get("wrong_count", 0)
                if wrong:
                    first = after.get("wrong", [{}])[0]
                    self.report({'WARNING'}, "%s: %d of %d shader setting(s) no longer resolve after the run "
                                "(%s / %s reads %s, expected %s) - run the shader control's Verify"
                                % (SHADER_CONTROL_TAG, wrong, after.get("checked", 0),
                                   first.get("material"), first.get("setting"),
                                   first.get("actual"), first.get("expected")))
                else:
                    print("[uma_addon] %s: %d setting(s) still resolve after the run"
                          % (SHADER_CONTROL_TAG, after.get("checked", 0)))
            except Exception as error:  # noqa: BLE001 - reporting must never take the run down
                print("[uma_addon] %s: post-run verification failed (%s: %s)"
                      % (SHADER_CONTROL_TAG, type(error).__name__, error))
        self.report({'INFO'}, "Uma shader applied")
        return {'FINISHED'}
