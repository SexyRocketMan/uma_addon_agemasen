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
import re
from ..config import __addon_name__

from ..utils.Utils import find_file_by_keywords
from ..utils import audit
from . import ShaderManifest
from . import ModelInfo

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

    # These two are used unconditionally by the shading run itself (`is_decal`, the `[stock]` naming pass), and the
    # block above missed them, so a run without that module raised `NameError` instead of shading - the one thing the
    # comment here promises it will still do. Identity functions: without the module there are no role suffixes.
    def base_material_name(name):
        return str(name or "")

    def role_suffix(name):
        return ""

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


def modifier_input_value(modifier, name, default=None):
    """Read one input of a geometry nodes modifier, the other direction of `set_modifier_input`."""
    group = getattr(modifier, "node_group", None)
    if group is None:
        return default
    item = next((entry for entry in getattr(getattr(group, "interface", None), "items_tree", [])
                 if entry.item_type == 'SOCKET' and entry.in_out == 'INPUT' and entry.name == name), None)
    if item is None:
        return default
    for key in _outline_socket_candidates(modifier, name, item.identifier):
        inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
        if inputs is None or key not in inputs.keys():
            continue
        entry = inputs[key]
        try:
            return entry["value"]
        except (TypeError, KeyError):
            return getattr(entry, "value", default)
    return default


def static_mechanisms(group):
    """Whether this group builds the cutout and the exported set *itself*, as the library now does.

    The library's `Uma Outlines` carries both mechanisms behind four interface switches, so nothing has to be injected
    into a per-character copy: everything that varies per model is a modifier value or a mesh attribute. A library
    older than that answers False here and the injection below still runs, which is what keeps both routes working
    while a file catches up.
    """
    if group is None:
        return False
    for item in getattr(getattr(group, "interface", None), "items_tree", []):
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == CUTOUT_SWITCH:
            return True
    return False


def set_static_switches(modifier, cut, blended, direction, width):
    """Point the library's own switches at what this mesh carries. Returns how many sockets were set.

    A mesh that never had the attribute must not be *cut* by a node that reads it: `uma_shell_slot` missing reads 0,
    which is a real slot, and `UMA_OutlineWidth` missing reads 0, which the drop gate treats as "no shell here". So
    the switches follow the data rather than defaulting on.
    """
    wanted = {"Cut Shell At Material Cutouts": cut,
              "No Shell On Transparent Materials": blended,
              "Use Exported Outline Normals": direction,
              "Use Exported Width": width}
    group = getattr(modifier, "node_group", None)
    if group is None:
        return 0
    set_count = 0
    for item in getattr(getattr(group, "interface", None), "items_tree", []):
        if item.item_type != 'SOCKET' or item.in_out != 'INPUT' or item.name not in wanted:
            continue
        if set_modifier_input(modifier, item.name, item.identifier, bool(wanted[item.name])):
            set_count += 1
    return set_count


def group_has_input(group, name):
    """Whether a node group offers an input socket with this name.

    The two shipped shells differ in what they expose - the rebuilt `Uma Outline v2` has no `Camera` and no
    `Depth Offset`, because both only ever fed a view-ray term the project sets to zero - so a step whose socket the
    group does not offer is a step with nothing to do, not a failure to report.
    """
    for item in getattr(getattr(group, "interface", None), "items_tree", []):
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name:
            return True
    return False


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
    for rule in manifest.get("bodyparts") or []:
        if any(needle in lowered for needle in rule.get("name_contains") or []):
            return rule
    return None


#: The material fields that decide **how** a copy is drawn rather than what it looks like. They belong to the material
#: being replaced, never to the shader: a copy is `library master.copy()`, so without carrying them every shaded slot
#: takes the master's single answer - one material's worth of opaque, blended or culled - for itself. Measured on a
#: shaded 1001 before this existed: 3 slots came out `BLENDED -> DITHERED` (`BLEND -> HASHED`), 8 lost backface culling
#: and 19 lost `show_transparent_back`; a blended material shaded by this run renders alpha-hashed instead of blended,
#: which is what a pair of glasses needs it not to do, and nothing raised.
PRESENTATION_FIELDS = ("blend_method", "surface_render_method", "use_backface_culling", "show_transparent_back")


def presentation_of(material):
    """How `material` is drawn, read before the copy that replaces it goes in.

    The pmx edge weight rides along: it is the material's own outline width, and a copy taken from the library master
    would otherwise take the master's default of 1.0 (see `MMD_EDGE_WEIGHT`).
    """
    values = {field: getattr(material, field, None) for field in PRESENTATION_FIELDS if hasattr(material, field)}
    mmd = getattr(material, "mmd_material", None)
    if mmd is not None:
        try:
            values[MMD_EDGE_WEIGHT] = float(mmd.edge_weight)
        except (AttributeError, TypeError, ValueError):
            pass
    return values


def carry_presentation(material, values):
    """Put `values` back onto a copy. A field this Blender does not have, or an enum it rejects, is skipped."""
    carried = 0
    for field, value in (values or {}).items():
        if field == MMD_EDGE_WEIGHT:
            carried += _carry_edge_weight(material, value)
            continue
        if value is None or not hasattr(material, field):
            continue
        try:
            setattr(material, field, value)
            carried += 1
        except (TypeError, ValueError):
            pass
    return carried


#: `mmd_tools`' per-material outline width - the pmx edge weight, which is what the game's `Outline` pass uses as
#: `_OutlineWidth`. It belongs to the material being replaced, not to the shader library master, and a
#: `library master.copy()` does **not** carry it: measured on a shaded 1030, every slot came out at the default
#: `1.0` where the pmx said 0.325 for the body, 1.0 for the eyebrows and **0.0** for cheeks, emoji eyes and tears. The
#: consequence is not cosmetic - the outline width is `edge weight x vertex colour red`, so losing the weights gives
#: every part the eyebrows' width and paints a line on parts the game leaves bare.
MMD_EDGE_WEIGHT = "mmd_edge_weight"


def _carry_edge_weight(material, value):
    """Copy the pmx edge weight onto a shaded material, if this material has an `mmd_material` to put it on."""
    mmd = getattr(material, "mmd_material", None)
    if mmd is None or value is None:
        return 0
    try:
        mmd.edge_weight = float(value)
        return 1
    except (AttributeError, TypeError, ValueError):
        return 0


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


def image_node(nodes, name):
    """The node a manifest calls `name`, tolerating Blender's `.###` suffix.

    Blender renames a node that collides with one already in the tree, and appending a library material next to an
    existing one is enough to do it: Spork's `Uma Decal` arrived with `Decal Map.001`, so a recipe naming `Decal Map`
    found nothing and its decals were silently left with mmd_tools' lit material. The suffix is the library's accident,
    not the manifest's, so it is matched rather than reported.
    """
    if not name:
        return None
    found = nodes.get(name)
    if found is not None:
        return found
    for node in nodes:
        head, _sep, tail = str(node.name).rpartition(".")
        if head == name and tail.isdigit() and len(tail) == 3:
            return node
    return None


def bind_texture(nodes, rule, tex_dir, tex_diff, source_path, part_id):
    """Put one texture where the manifest says it goes, and return whether a node was given an image.

    `rule` is one entry of a recipe: a node name, and either `"source": true` (the image the material already
    had) or a two-entry `replace` applied to that image's filename - `"diff"` -> `"ctrl"` and the like - plus
    the colour space it wants. `keywords` adds the folder search upstream did when the substituted name was not
    there (`find_file_by_keywords(tex_dir, [part, "ctrl"])`), and `optional` is for the eye highlights, which
    upstream skipped in silence where the part textures print the name they looked for.
    """
    node = image_node(nodes, rule.get("node"))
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
    # Solid view's "Texture" colour draws whichever image node is *active* in the material, and nothing here used to
    # say which one that was: measured on a shaded 1001, 0 of 88 copies had an image node active - the active node was
    # the material output, a decal tint or a frame - so solid view showed whatever Blender fell back to. The recipe's
    # `source` row is the model's own map (`Diffuse Map`, `Iris Map`, `Decal Map`), which is the one to show.
    if rule.get("source"):
        nodes.active = node
    return True


def shipped_texture(manifest, key):
    """The path of a texture the add-on ships, from the manifest's `shipped_textures` block.

    Resolved against the manifests' own folder, not the folder the manifest sits in: a texture the add-on ships belongs
    to the add-on, while the manifest that names it may be one directory down (`<id>/manifest.toml`). Deriving the base
    from `dirname(path_for(id))` worked only while every manifest was a file at the top, and would have returned
    `shaders/<id>/shipped_textures/blush.png` - `None`, silently, since a missing shipped texture is not an error.
    """
    relative = (manifest.get("shipped_textures") or {}).get(key)
    if not relative:
        return None
    path = os.path.join(ShaderManifest.DIRECTORY, relative)
    return path if os.path.exists(path) else None


# --- one material for several slots that are genuinely the same -------------------------------------------
#
# The copy loop above makes one material per pmx slot, which is upstream's design and is why a character with 33 slots
# ends up with 33 surface materials. Some of those slots repeat: `mtl_chr_tear000` and its `.001`/`.002`/`.003` are the
# same stock tear sheet four times over, and the body's `_Alpha0`/`_Alpha1` pair draws one mask at one threshold. Those
# copies draw identical pixels, so they can be one material with the faces pointing at it.
#
# What must **not** merge is the point of `material_identity` below: two materials with the same node graph can still be
# different materials, and the axes are measured rather than assumed (`Tools/probe_shared_materials.py` in the exporter
# repository). The three that bite:
#
# * **`Alpha` in the name** is the viewer's own marker for an alpha-shaded part *and* the rule that excludes a face
#   from the outline shell. Merging an `Alpha*` slot into a plain one would move both.
# * **the shell's own copies** are per-mask (`Uma Outline Material.001 [tex_bdy1038_26_base.png ch2]`): identical graphs
#   that must stay apart, which is why the identity carries the role and the shell prefix keeps them out of the pass.
# * **the render method** is carried from the model rather than the library master, and it is not uniform across twins -
#   measured on Curren Chan 1038/26, `mtl_bdy1038_26_Alpha0` is `DITHERED` while its `.001` twin is `BLENDED`. Merging
#   those two would change what the shell does with a blended slot.
#
#: The scene switch, read where the others are read. Named as a constant because the panel row, the read here and the
#: gate all have to agree on it.
SHARE_SWITCH = "share_identical_materials"

#: The shell material's prefix: its copies are never a sharing candidate.
SHELL_MATERIAL_PREFIX = "Uma Outline Material"
#: The role a shell material plays. `Shading` writes it onto the copy it makes, so the outline's own controls are
#: derived from *her* material instead of from the library's master - which is the difference between a row that drives
#: something and a row that holds the shader's default.
SHELL_ROLE = "outline"

#: Node properties that are **not** sockets but do change the picture, so they belong in the identity - see the note
#: where they are read. Missing attributes compare as "" rather than being skipped, so a node type that grows one of
#: these cannot silently compare equal to a copy made before it existed.
NODE_IDENTITY_PROPERTIES = ("operation", "blend_type", "extension", "interpolation", "projection",
                            "use_transparent_shadow", "use_alpha", "filter_type")


def material_identity(material):
    """A tuple that two materially identical copies share and two different ones do not.

    Node **names** are normalised to `.NNN`-stripped forms: Blender numbers them per file (`Image Texture`,
    `Image Texture.001`), which says nothing about the look and everything about which file a copy was made in. Links
    and driver data paths are resolved through the same normalisation, so a graph and its copy produce one tuple.

    Everything that can make two copies draw or behave differently is in here: the node types, their input values and
    images with their colour spaces, the wiring, the four presentation fields, the pmx edge weight, the exporter's
    cutout tokens, the role this run gave the copy, and the drivers already on it (a file shaded by an older build has
    per-copy drivers, and merging those away would drop somebody's setting rather than a copy).
    """
    tree = getattr(material, "node_tree", None)
    name = getattr(material, "name", "")
    axes = (# the shell's exclusion rule lower-cases the name (`transparent_material`), so this does too: a slot called
            # `_alpha0` would otherwise not be protected by the axis the docs credit as its safety
            ("alpha" in name.lower()),
            name.startswith(SHELL_MATERIAL_PREFIX),
            _bracket_of(name),
            _role_of(material),
            _cutout_tokens(material),
            _edge_weight(material),
            _drivers_of(material))
    if tree is None:
        return ("no node tree",) + axes

    def bare(value):
        head, dot, tail = value.rpartition(".")
        return head if dot and tail.isdigit() else value

    nodes = []
    for node in tree.nodes:
        # Everything is rendered to a **string**: a socket's `default_value` is a float on one node and a 4-vector on
        # the next, and sorting tuples that mix the two raises `TypeError: '<' not supported between 'float' and
        # 'tuple'`.
        values = []
        for socket in node.inputs:
            if not hasattr(socket, "default_value"):
                continue
            value = socket.default_value
            if isinstance(value, str):
                # A menu socket's default is the chosen item's name. It is part of the look, so it enters the identity
                # - prefixed, so text can never collide with the rendering of a number that happens to read the same,
                # and never through `float()`, which raises `ValueError` on it.
                values.append("text:" + value)
                continue
            try:
                values.append(",".join("%.6f" % float(item) for item in value))
            except TypeError:
                values.append("%.6f" % float(value))
        image = getattr(node, "image", None)
        colours = getattr(image, "colorspace_settings", None) if image is not None else None
        # Node **properties beyond the sockets**, because the graph alone is blind to them and every one of these
        # changes the picture: two otherwise identical graphs differing only in `Math.operation`
        # (ADD against MULTIPLY), `TexImage.extension` (CLIP against REPEAT - which something in this add-on sets per
        # material), `use_transparent_shadow` (the decals' "no shadow" flag), `Mix.blend_type` and `diffuse_color`
        # comparing equal. A merge is only safe when the two copies draw the same pixels.
        properties = tuple(str(getattr(node, name, "")) for name in NODE_IDENTITY_PROPERTIES)
        nodes.append((node.bl_idname, bare(node.name),
                      image.name if image is not None else "",
                      colours.name if colours is not None else "",
                      tuple(values), properties))
    links = sorted((bare(link.from_node.name), link.from_socket.name,
                    bare(link.to_node.name), link.to_socket.name) for link in tree.links)
    return (tuple(sorted(nodes)), tuple(links),
            str(getattr(material, "surface_render_method", getattr(material, "blend_method", ""))),
            bool(getattr(material, "use_backface_culling", False)),
            bool(getattr(material, "show_transparent_back", False)),
            # the viewport/solid colour is not the render, but it is what a user picks a material *by* in a list after
            # a merge, so two copies that differ there are not interchangeable from the user's side either
            tuple(round(float(channel), 4) for channel in getattr(material, "diffuse_color", ()))) + axes


def _is_blended(material):
    """Whether this material is composited rather than drawn - the parts whose draw *order* is part of the picture.

    Read off Blender's own surface method rather than the `Alpha` name marker: the marker is the shell's exclusion rule
    and stays in the identity, while this is only about compositing, and a material can be blended without the word.
    """
    return str(getattr(material, "surface_render_method", getattr(material, "blend_method", ""))).upper() in (
        'BLENDED', 'BLEND', 'HASHED')


def _bracket_of(name):
    """The whole `[...]` a copy's name ends in, which is the copy's own identity on the slot list.

    An axis of its own, and the reason is a measurement: the role *tag* (`uma_shader_role`) is not enough, because
    the shell's cutout copies carry none - they fall back to one role between them, and the four per-mask copies would
    merge into one, collapsing the cut the whole outline depends on (`Tools/probe_share_idempotency.py`: 23 slots ->
    20, with `Uma Outline Material.001 [chr1038_26_hair]` merging into `[bdy1038_26]`). A different bracket is a
    different material, whatever the tags say.
    """
    text = str(name or "").rstrip()
    if " [" in text and text.endswith("]"):
        return text[:-1].rsplit(" [", 1)[1]
    return ""


def _role_of(material):
    """The role this run wrote on the copy (`[bdy]`, `[decal]`, ...), or what its name says when the tag is missing."""
    return str(material.get(ShaderManifest.ROLE_PROPERTY) or role_suffix(material.name).strip(" []"))


def _cutout_tokens(material):
    """The exporter's per-material tokens off `mmd_material.comment`, or "" when the material carries none.

    `scroll=` and `blend=` are here beside the three cutout tokens because they are the same kind of thing: tokens that
    turn into nodes on *this* material and on no other. The step that does that (`setup_advanced_morphs`) only runs
    when the `advanced_morphs` switch is on, so without them in the identity two copies that differ only in a
    `blend=multiply` would merge on a file shaded with that switch off - and then the step would wire the survivor's
    token onto faces that had a different one.
    """
    mmd = getattr(material, "mmd_material", None)
    comment = getattr(mmd, "comment", "") if mmd is not None else ""
    tokens = [token for token in str(comment or "").replace("\n", " ").split()
              if token.split("=")[0] in ("cutoff_type", "cutoff", "triple", "scroll", "blend")]
    return " ".join(sorted(tokens))


def _edge_weight(material):
    """The pmx edge weight rounded to what `carry_presentation` writes, or None when there is no `mmd_material`."""
    mmd = getattr(material, "mmd_material", None)
    try:
        return round(float(mmd.edge_weight), 6) if mmd is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


def _drivers_of(material):
    """Every driver on the material or its node tree, by data path, so per-copy drivers keep their copy."""
    found = []
    owners = [material, getattr(material, "node_tree", None)]
    for owner in owners:
        animation = getattr(owner, "animation_data", None)
        if animation is None:
            continue
        for driver in animation.drivers:
            expression = getattr(getattr(driver, "driver", None), "expression", "")
            found.append((driver.data_path, expression))
    return tuple(sorted(found))


def share_identical_materials(meshes, include_blended=False):
    """Point the slots whose materials are identical at one of them, and drop the rest. Returns a report dict.

    Two passes over each mesh **data** block: group the slots by `material_identity`, then remap the polygons of every
    duplicate slot onto the survivor and pop the duplicate slots. The survivor is always the **lowest** slot index, so
    popping the higher ones never shifts it, and the polygons are remapped before the pop for the same reason.

    Data blocks, not objects: the face step's split piece and its static copy carry the same slot list as the body, so
    each block is remapped on its own and a material is removed only when no block and no user is left holding it.

    A block with an **object-linked** slot is skipped and says so: those slots do not live in `data.materials`, so a pop
    by data index would remove the wrong material. Nothing about that case is exercised by a pmx import, and guessing is
    worse than reporting.

    Idempotent: a second run finds one material per group and changes nothing.
    """
    report = {"slots_before": 0, "slots_after": 0, "merged": 0, "removed": 0, "faces_moved": 0,
              "shell_slots_repointed": 0, "notes": []}
    blocks, linked = [], []
    for mesh in meshes:
        if mesh is None or mesh.type != 'MESH':
            continue
        data = mesh.data
        if any(getattr(slot, "link", 'DATA') == 'OBJECT' for slot in mesh.material_slots):
            if data not in [entry for entry in linked]:
                linked.append(data)
            continue
        if data not in blocks:
            blocks.append(data)
    for data in linked:
        report["notes"].append("%s: an object-linked material slot, so its slots are left alone" % data.name)
    for data in blocks:
        report["slots_before"] += len(data.materials)
        materials = list(data.materials)
        groups = {}
        for index, material in enumerate(materials):
            if material is None:
                continue
            # **Blended materials are not shared by default, and that is a measurement.** An alpha-blended material is
            # composited in its own pass, so two blended materials that draw in a particular order do not draw the same
            # pixels once they are one material - measured on Curren Chan 1038/26: merging the `_Alpha*` sheets moved
            # 786 of 262,144 pixels (worst channel 0.098) on the dress and waist sheets, with the surface *identity*
            # unchanged and the shell untouched. So the default shares only what is provably the same picture, and the
            # blended half is opt-in (`uma_scene.share_blended_materials`).
            if not include_blended and _is_blended(material):
                continue
            groups.setdefault(material_identity(material), []).append(index)
        remap, doomed = {}, []
        for indices in groups.values():
            if len(indices) < 2:
                continue
            survivor = indices[0]
            for index in indices[1:]:
                remap[index] = survivor
                doomed.append(materials[index])
        if not remap:
            report["slots_after"] += len(data.materials)
            continue
        # Every slot index moves, not just the merged ones: a pop shifts everything above it down. The shell reads its
        # material from a **face attribute of slot indices** (`write_shell_slots`), so the same mapping has to be
        # applied there or a shell built before this merge keeps pointing past the end of the list. Measured before the
        # fix, on the ordinary upgrade path (shell built with the switch off, then a `Shading` run with it on): 24,873
        # of 24,873 shell faces read an index >= the 23 slots that were left, with a maximum of 37 - the per-material
        # cut silently gone, and `Shading` alone never rewrites the attribute.
        dropped = sorted(remap)
        moved_down = {index: index - sum(1 for gone in dropped if gone < index) for index in range(len(materials))}
        index_map = {index: moved_down[remap[index]] if index in remap else moved_down[index]
                     for index in range(len(materials))}
        indices = [0] * len(data.polygons)
        data.polygons.foreach_get("material_index", indices)
        moved = sum(1 for index in indices if index in remap)
        if moved:
            # Only the merged slots are written: **Blender's own pop shifts every index above a removed slot down**
            # (measured: `materials.pop(0)` on a three-slot mesh moved a face from 2 to 1). Writing the shifted value
            # here too shifts twice - measured as 2,661 faces on the wrong material, which moved the face-split
            # boundary (28,391 body faces became 25,730) and turned the sharing gate red.
            data.polygons.foreach_set("material_index", [remap.get(index, index) for index in indices])
            data.update()
        attribute = data.attributes.get(SHELL_SLOT_ATTRIBUTE)
        if attribute is not None and len(attribute.data):
            values = [entry.value for entry in attribute.data]
            repaired = [index_map.get(value, value) if value >= 0 else value for value in values]
            if repaired != values:
                attribute.data.foreach_set("value", repaired)
                report["shell_slots_repointed"] += sum(1 for old, new in zip(values, repaired) if old != new)
        for index in reversed(dropped):
            data.materials.pop(index=index)
        report["faces_moved"] += moved
        report["merged"] += len(remap)
        for material in doomed:
            if material is None or material.users or material.use_fake_user:
                continue
            bpy.data.materials.remove(material)
            report["removed"] += 1
        report["slots_after"] += len(data.materials)
    for data in linked:
        report["slots_after"] += len(data.materials)
    if report["merged"] and report["removed"] < report["merged"]:
        report["notes"].append("%d merged slot(s) but only %d material(s) removed: the rest still have another user or "
                               "a fake user" % (report["merged"], report["removed"]))
    return report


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
    recipes = ShaderManifest.maps_by_part(manifest)
    recipe = recipes.get("decal") or recipes.get("default") or []
    # A master that cannot be drawn is worse than the material it would replace: every copy comes out as a lit,
    # untextured sheet lying over the art it was meant to show, and nothing raises because the copy was made. A library
    # that carries the role's *name* but not its nodes is exactly that - the example's filler materials were empty. So
    # the recipe's node has to exist before anything is replaced, and a library missing it keeps what it has.
    if master.node_tree is None or not any(image_node(master.node_tree.nodes, rule.get("node"))
                                          for rule in recipe if rule.get("node")):
        report["notes"].append("%s: no decal master this library can draw (%s has no %s node), so its decals keep "
                               "the materials they have" % (
                                   manifest["id"], master.name,
                                   " / ".join(sorted({rule.get("node") for rule in recipe if rule.get("node")}))))
        return report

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


# --- what the rain and dirt feature left behind ---------------------------------------------------------
#
# Up to 2.35.42 a Shading run also wired two optional looks: the rain maps (`wet=` tokens) and the dirt overlay
# (`dirt=`). Both are gone as of 2.36.0 - the libraries no longer carry their maths, the manifests no longer have
# their rows, and the passes are deleted. `Tools/strip_shader_weather.py` in the exporter repository carries the
# measurement and the reason: the feature put its maths *in the library*, and because the master material is copied
# per material slot, that was 22 extra nodes in every copy of every shaded model - for two texture sets most exports
# do not have (`PmxTextureVariants` is off by default since 3.6-dev.2).
#
# What is left is in files shaded by an older build. A re-run has to repair those rather than accumulate on them,
# which is the same rule the rest of this file follows.

#: Node names an earlier build put in a material copy: the rain pairs beside each map, the dirt image, and the
#: fallback groups' own node names.
OLD_WEATHER_NODES = ("UMA Wet ", "UMA Dirt ", "Wet Diffuse Map", "Wet Shaded Map", "Wet Base Map", "Wet Ctrl Map",
                     "Dry/Wet", "Dirt Map")

#: The per-material fallback groups those builds built when a library had no wet sockets of its own.
OLD_WEATHER_GROUPS = ("UMA Dirt", "UMA Wet")
OLD_WEATHER_GROUP_PREFIXES = ("Dry/Wet ",)

#: The three knobs the manifests used to carry - globals on the sun, overrides on each character root.
OLD_WEATHER_PROPERTIES = ("uma_shader_wet", "uma_shader_dirt", "uma_shader_dirt_colour")


def _uppermost_parent(obj):
    """The object a part belongs to when the character resolution could not name it: the top of its parent chain."""
    while obj is not None and obj.parent is not None:
        obj = obj.parent
    return obj


def _drop_old_weather_from(material):
    """Remove the rain/dirt nodes an earlier build left in one material copy. Returns how many went."""
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return 0
    removed = 0
    for node in [n for n in tree.nodes if n.name.startswith(OLD_WEATHER_NODES)]:
        tree.nodes.remove(node)
        removed += 1
    # a fallback group node whose *name* the pattern above did not catch is still a group of the feature's making
    for node in [n for n in tree.nodes
                 if n.type == 'GROUP' and n.node_tree is not None
                 and (n.node_tree.name in OLD_WEATHER_GROUPS
                      or n.node_tree.name.startswith(OLD_WEATHER_GROUP_PREFIXES))]:
        tree.nodes.remove(node)
        removed += 1
    return removed


def _drop_old_weather_properties(holder):
    """Forget the three knobs an earlier build wrote on `holder`. Returns how many it had."""
    if holder is None:
        return 0
    gone = 0
    for key in OLD_WEATHER_PROPERTIES:
        if key in holder.keys():
            del holder[key]
            gone += 1
    return gone


def drop_old_weather(meshes, root):
    """Repair a file shaded by an earlier build: the wiring in every copy, its groups, and the knobs on the root.

    Nothing here names a node the current libraries or manifests use, so a file that never saw the feature is left
    alone. The counts are returned (and reported by the caller) rather than dropped silently, because a repair
    nobody can see is indistinguishable from a repair that never happened.
    """
    report = {"nodes": 0, "groups": 0, "properties": 0}
    for mesh in meshes or []:
        for slot in getattr(mesh, "material_slots", []):
            if slot.material is not None:
                report["nodes"] += _drop_old_weather_from(slot.material)
    # the fallback groups are released only once no copy holds them any more
    for group in [g for g in bpy.data.node_groups
                  if g.name in OLD_WEATHER_GROUPS or g.name.startswith(OLD_WEATHER_GROUP_PREFIXES)]:
        if group.users == 0:
            bpy.data.node_groups.remove(group)
            report["groups"] += 1
    for holder in (root, bpy.data.objects.get("Uma Sun")):
        report["properties"] += _drop_old_weather_properties(holder)
    return report


#: Names the nodes the shell's cutout owns inside the outline group; they read a *corner attribute*, not an
#: outline width, so `point_outline_group_at` has to leave them alone.
CUTOUT_MARK = "UMA_Cutout"
#: The corner attribute those nodes read. The shading step writes 1 on the faces whose material carries the mask.
CUTOUT_ATTRIBUTE = "uma_cutout"
#: The shell's own material - the one whose transparency group gets the mask fed into it.
CUTOUT_MATERIAL = "Uma Outline Material"
#: Which channel of the mask the game discards on, and at what threshold - the *defaults*, for a file that does not
#: say. `_CutoffType` / `_Cutoff` are per material and the exporter carries them as the `cutoff_type=` / `cutoff=`
#: tokens beside `triple=`, so a real export overrides both: measured on Curren Chan 1038 costume 26, the body cuts
#: at 0.5 and its `Alpha0`/`Alpha1` sheets at 0.2, on two different maps. Blue at 0.5 is what 1030_00's dress
#: measures and what the viewer's own shader hardcodes. Below the threshold is a hole, so the material's factor is
#: forced to 1 (transparent) there - `transparency_factor` has the measurement that says 1 is transparent in both
#: shipped libraries.
CUTOUT_CHANNEL = 2
CUTOUT_THRESHOLD = 0.5
#: The FACE-domain INT attribute the shell reads its material **slot** from, one entry per face: the plain shell
#: material's slot where the face is not cut, the face's own cutout material where it is. This is what lets one
#: outline group copy carry every mask in a character - the alternative, one copy per mask, could only ever be
#: pointed at one slot at a time, so a character was cut by one material's mask or by none.
SHELL_SLOT_ATTRIBUTE = "uma_shell_slot"
#: What that attribute says for a face whose material is **transparent**: give it no shell at all. The group copy
#: deletes those faces before anything is built from them, so the value has to be one no material slot can be - `-1`.
NO_SHELL_SLOT = -1
#: The switch that names that mechanism on the modifier panel, so a model can be handed on with it off.
NO_SHELL_SWITCH = "No Shell On Transparent Materials"
#: The phrase this whole mechanism is labelled with inside a saved file. Two things carry it: a **frame** around
#: the nodes in each tree it touches (visible the moment anyone opens that tree) and an ID property on the
#: datablocks (survives a re-layout, and is findable from Python). Search a `.blend` for it - or grep this
#: checkout for it - and `docs/OUTLINES.md` says what it means, what it measured, and which gate catches it.
CUTOUT_NOTE = "outline transparent section fix"
CUTOUT_NOTE_PROPERTY = "uma_note"
#: Where an exported outline normal set lands in Blender. A pmx carries up to four spare UVs and mmd_tools splits
#: each into two 2-component layers - measured on a real export, whose three appear as `UV1`/`UV2`/`UV3` plus
#: `_UV2`/`_UV3` - so the fourth is `UV4` (x, y) and `_UV4` (whose x holds z). The set is a direction, so it is
#: written without the `1 - y` flip the texture coordinates get.
OUTLINE_NORMAL_LAYER = "UV4"
OUTLINE_NORMAL_LAYER_ZW = "_UV4"
#: What this second mechanism is labelled with, so it is as findable as the cutout. Separate from `CUTOUT_NOTE`
#: because either can be looked for on its own.
OUTLINE_NOTE = "outline normal set (exported tangent)"
#: The nodes it builds inside the group copy.
OUTLINE_MARK = "UMA_OutlineNormals"
#: The two switches the group copy carries as its own interface, so either mechanism can be turned off from the
#: modifier panel: a fallback for a user, and the A/B that a before/after comparison needs. Both default to 1 (on),
#: and 0 restores exactly what the shipped group did - so a model can be handed on with either half disabled.
OUTLINE_SWITCH = "Use Exported Outline Normals"
CUTOUT_SWITCH = "Cut Shell At Material Cutouts"
#: How far the shell moves per unit of width: `offset = width x Thickness x this`. `Thickness` is the library's own
#: dial and stays the number the modifier panel shows; this is the constant that converts it to scene units.
OUTLINE_OFFSET_SCALE = 0.03
#: The default the shell's `Thickness` input is given, in place of the library's 0.35 - roughly a third of the line
#: width, which is where the game's own outline sits.
OUTLINE_THICKNESS = 0.1
#: The default depth offset, in place of the library's 1.0. `Depth Offset` scales the library's **view-ray** term, which
#: is 78% of the shell's movement and has nothing to do with the outline's direction; at 0 the shell is pushed along
#: the direction alone, which is the look both mechanisms want.
OUTLINE_DEPTH_OFFSET = 0.0


def set_group_default(group, name, value):
    """Set one of a group's own input defaults, so the modifier panel shows it. Returns whether it was found."""
    for item in getattr(getattr(group, "interface", None), "items_tree", []):
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name:
            item.default_value = value
            return True
    return False


def cutout_note(tree, nodes, what):
    """Label ``nodes`` with `CUTOUT_NOTE` in ``tree``: a frame around them, and the phrase on nothing else.

    Frames are the part a person actually sees - they sit in the tree with a title - and this is deliberately the
    same phrase as the property, so "what is this node doing here" has one answer however it is asked.
    """
    frame = tree.nodes.get(CUTOUT_MARK + " Note")
    if frame is None or frame.type != 'FRAME':
        frame = tree.nodes.new("NodeFrame")
        frame.name = CUTOUT_MARK + " Note"
        frame.label = "%s - %s" % (CUTOUT_NOTE, what)
        frame.label_size = 24
        frame.shrink = True
        other = [node for node in tree.nodes if node.name != frame.name]
        if other:
            frame.location = (min(node.location.x for node in other) - 40.0,
                              min(node.location.y for node in other) - 320.0)
    for node in nodes:
        node.parent = frame
    return frame


def note_datablock(holder, what):
    """Put `CUTOUT_NOTE` on a material or a node group, so it is findable without opening the editor."""
    if holder is not None:
        holder[CUTOUT_NOTE_PROPERTY] = "%s - %s" % (CUTOUT_NOTE, what)


def below_tree(tree, nodes):
    """Lay ``nodes`` out in a row under the existing graph, so the note does not land on top of the library's work."""
    existing = [node for node in tree.nodes if node not in nodes]
    x = min((node.location.x for node in existing), default=0.0)
    y = min((node.location.y for node in existing), default=0.0) - 340.0
    for offset, node in enumerate(nodes):
        node.location = (x + offset * 190.0, y)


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


def ensure_private_group(modifier, group, manifest):
    """The group this modifier may edit: a copy of its own, never the shader library's shared one.

    `bind_cutout` makes that copy when it succeeds - it is named `<base> [cutout]` and the modifier is pointed
    at it. But it returns early when there is nothing to cut (no material that says where it cuts, no `Flip Faces`
    feeding a `Join Geometry`), and then the modifier still points at the **library's own** group. `contain_outline`
    runs after it and calls `point_outline_group_at`, which rewrites attribute nodes *in place* - so one character's
    containment step edited the group every other character in the file shares, while `docs/OUTLINES.md` promised it
    "only ever acts on a copy". Measured on a two-character fixture: with the cutout bailing, both shells ended up
    reading the width attribute from one run over one of them.

    A group whose name carries ` [` is already a private copy and is returned unchanged; anything that is not the
    manifest's outline group is someone else's and is also left alone.
    """
    if group is None:
        return None
    if " [" in group.name:
        return group
    # Not "is this the manifest's own group name" - a group tagged with our id is ours whatever it is called, because a
    # manifest can name one group while a file carries another (the two shipped shells are both in the library, and the
    # name a manifest points at moves when the shell is rebuilt). Measured the hard way: comparing the *name* left the
    # other one editable, and one character's containment step rewrote the group the whole file shares.
    tagged = group.get(ShaderManifest.SOURCE_PROPERTY)
    if tagged and tagged != (manifest or {}).get("id"):
        return group
    copy = group.copy()
    copy.name = "%s [uncut]" % group.name
    copy[ShaderManifest.SOURCE_PROPERTY] = (manifest or {}).get("id", "")
    modifier.node_group = copy
    print(f"[uma_addon] the shell has nothing to cut, so its group was copied before the width was written "
          f"({copy.name!r}); the library's own {group.name!r} is left alone for every other character")
    return copy


def point_outline_group_at(group, attribute_name, depth=0, limit=4):
    """Point the attribute-reading nodes inside the outline group at ``attribute_name``.

    Ours are left alone, and that is the whole point of the name test: `contain_outline` runs **after**
    `point_outline_at_normals` in the shading operator, so without skipping `OUTLINE_MARK` this function retargets
    the *direction* nodes from `UV4` to the width attribute on every run. The result was measured, not guessed: the
    shell's offset came out `(+0.00, +0.00, +1.00)` for 5016 of 5433 displaced vertices - because
    `UMA_OutlineWidth` holds `(0, width, 0)` and the add-on's mapping `(-x, -z, y)` of that is exactly `+Z` - while
    its magnitude was right (|d| / width = 0.01027 against the constant 0.01050). A direction silently replaced by a
    width is the most expensive shape of defect there is.
    """
    changed = 0
    for node in group.nodes:
        if node.name.startswith(CUTOUT_MARK) or node.name.startswith(OUTLINE_MARK):
            continue                      # ours: the cutout's own attribute, and the exported normal set
        if node.type == "INPUT_ATTRIBUTE":
            name_socket = node.inputs.get("Name")
            if name_socket is not None and name_socket.default_value != attribute_name:
                name_socket.default_value = attribute_name
                changed += 1
        elif node.type == "GROUP" and node.node_tree is not None and depth < limit:
            changed += point_outline_group_at(node.node_tree, attribute_name, depth + 1, limit)
    return changed


def exported_outline_width(mesh_obj):
    """The per-corner outline width the game computes: the material's edge weight x the vertex colour's red.

    Measured out of the shipped Outline pass - `docs/OUTLINES.md` has the disassembly - the width is
    `_GlobalOutlineWidth * _OutlineWidth * COLOR0.x * 0.0028`, scaled by a camera term. `_OutlineWidth` is the
    per-material number every pmx already carries as its **edge weight** (0.325 body, 1.0 eyebrows, **0.0** cheeks,
    emoji eyes and tears) and `COLOR0.x` is the **vertex colour's red**, packed into the export's `UV3` (whose x is
    red; only y gets the importer's flip). So the width is per material *and* per vertex, and a 0 weight means that
    part draws no shell at all - which is the game's own answer to "should this part have an outline", and what a
    neutral 0.25 overrides.

    Returns `(widths, report)` with one width per loop, or `(None, reason)` when the data is not there; the caller
    keeps its old behaviour in that case so a model without the colour slot still gets an outline.
    """
    if mesh_obj is None or mesh_obj.type != 'MESH':
        return None, "not a mesh"
    mesh = mesh_obj.data
    colour = mesh.uv_layers.get("UV3")
    if colour is None or len(colour.data) == 0:
        return None, "no UV3 to read the vertex colour's red from"
    weights = {}
    for index, material in enumerate(mesh.materials):
        mmd = getattr(material, "mmd_material", None) if material is not None else None
        try:
            weights[index] = float(mmd.edge_weight)
        except (AttributeError, TypeError, ValueError):
            weights[index] = None
    if not any(weight is not None for weight in weights.values()):
        return None, "no material carries an edge weight"
    red = [uv.uv[0] for uv in colour.data]
    widths = [0.0] * len(mesh.loops)
    peak_by_material = {}
    for polygon in mesh.polygons:
        weight = weights.get(polygon.material_index)
        if weight is None:
            weight = 0.0
        for loop in polygon.loop_indices:
            value = weight * red[loop]
            widths[loop] = value
            peak_by_material[polygon.material_index] = max(
                peak_by_material.get(polygon.material_index, 0.0), value)
    kept = sum(1 for value in widths if value > 1e-6)
    peak = max(widths) if widths else 0.0
    widest = max(peak_by_material.items(), key=lambda item: item[1]) if peak_by_material else None
    report = ("outline width = edge weight x colour red: %d of %d corners keep a line, peak %.4f%s"
              % (kept, len(widths), peak,
                 "" if widest is None else ", widest %r at %.4f"
                 % (mesh.materials[widest[0]].name if mesh.materials[widest[0]] else widest[0], widest[1])))
    return widths, report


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
    if spec and group is not None and not group_has_input(group, spec.get("name", "")):
        spec = {}                                  # this shell has no camera term to point anywhere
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
        # Both branches below retarget attribute nodes *in place*, so this modifier has to own its group first: when
        # the cutout bailed there is no copy and the modifier still points at the library's shared `Uma Outlines`.
        # Two characters, one of them un-cut: the width write for one edited the group the other one uses.
        group = ensure_private_group(modifier, group, manifest) or group
        # the game's own width, if this model carries the two inputs it needs: the material's edge weight and the
        # vertex colour's red. Falls back to the old behaviour below when it does not.
        measured, why = exported_outline_width(mesh_obj)
        if measured is not None:
            attribute = mesh_obj.data.attributes.get(width_attribute)
            if attribute is None:
                attribute = mesh_obj.data.attributes.new(width_attribute, 'FLOAT_VECTOR', 'CORNER')
            attribute.data.foreach_set(
                "vector", [value for height in measured for value in (0.0, height, 0.0)])
            mesh_obj.data.update()
            point_outline_group_at(group, width_attribute)
            print(f"[uma_addon] {why}")
            coverage = None
        else:
            coverage = outline_width_coverage(mesh_obj, source_attribute)
            print(f"[uma_addon] {mesh_obj.name}: {why}, so the width is the neutral one")
        if measured is None and coverage is not None and coverage >= 0.25:
            point_outline_group_at(group, source_attribute)
            print(f"[uma_addon] {source_attribute} carries a usable outline width "
                  f"({coverage:.0%} of the mesh), left as it is")
        elif measured is None:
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
    template = (masters or {}).get(outline.get("material"))
    material = template
    if template is not None:
        # Hers, not the library's copy: this step runs *after* the cutout and on every containment run, so writing the
        # master here undid the per-character copy the shell had just been given - measured on 1001/00, where her copy
        # sat in slot 26 and the modifier still answered `rating:shader outlines`, which is one outline colour for
        # every character in the file. `character_shell_material` is idempotent per owner, so a re-run reuses hers.
        from . import UmaShaderControl                     # local: that module imports this one back
        root = UmaShaderControl.root_object(mesh_obj)
        material = character_shell_material(template, (manifest or {}).get("id"),
                                            root.name if root is not None else mesh_obj.name) or template
    material_input = inputs.get("material") or {}
    if material is not None and material_input:
        operator.report({'INFO'}, "outline camera, width and material set")
        if set_modifier_input(modifier, material_input["name"], material_input["identifier"], material):
            print(f"[uma_addon] outline shell uses {material.name!r}")
    else:
        print(f"[uma_addon] the library has no {outline.get('material')!r} material, so the shell keeps the "
              "character's own material")


# --- the shell's cutout ----------------------------------------------------------------------------------
#
# The shell is geometry, so a hole the *material* cuts is a hole the shell draws over: Rice Shower's dress hem
# is a `_CutoffType 3` discard on the `*_base` map's blue channel (the scalloped lace, measured in
# docs/OUTLINES.md), and it came out filled with the outline's colour. The game has no such problem - its
# outline is a second pass in the same shader and runs the same `discard` - so the shell is now cut per texel
# with the same mask. What this section does is give the group its mask and say which faces may use it.
#
#: The face attribute `UMA Outline Cutout`'s partner test reads; the group is inert without it.
def shader_group_names(manifest):
    """The node-group names a shaded material can wear, for this manifest: its **`group_hints`**, exactly.

    Neither shipped manifest puts a `group` on a *part* recipe - every part is `{id, match, material}` - so the old
    function here, which looked for `part["group"]`, always fell through to the literal `"Uma Shader"`. That was
    invisible with the 0.2.6 library, whose group happens to be `Uma Shader`, and silently wrong with Spork's, whose
    group is `Simple Diff + Shaded`: `part_base_image` matched nothing, `cutout_mask_for` returned no mask, and
    `apply_cutout` returned **before** `bind_cutout` - so the cutout *and the whole exported-normal offset* did not
    apply at all, while the one console line complained about a missing base map and said nothing about normals.

    `group_hints` is the manifest's own declaration of which names count, which is also what the shading control
    drives (`UmaShaderControl.shader_nodes`). The match itself stays exact with a `.NNN` allowance, for the reason
    recorded there: Spork ships both `Simple Diff + Shaded` and `Simple Diff + Shaded FACE`, and a substring test
    made one match the other.
    """
    hints = [hint for hint in ((manifest or {}).get("shader_group") or []) if hint]
    if hints:
        return tuple(hints)
    for part in (manifest or {}).get("bodyparts") or []:
        if part.get("group"):
            return (part["group"],)
    # One resolver, shared with the shading control: the two used to fall back differently, and the control - which
    # decides whether a setting has a node to drive at all - fell back to nothing.
    from .UmaShaderControl import shader_group_names as control_group_names
    return control_group_names(manifest)


def shader_group_name(manifest):
    """The first of `shader_group_names` - kept for callers that want one name, such as a log line."""
    return shader_group_names(manifest)[0]


def _image_behind(socket, hops=4):
    """The image feeding a socket, walking back through the reroutes and mixes a recipe may have put there."""
    while socket is not None and socket.is_linked and hops:
        node = socket.links[0].from_node
        if node.type == 'TEX_IMAGE':
            return node.image
        if node.type in ('REROUTE', 'SEPARATE_COLOR', 'SEPRGB', 'MIX_RGB', 'MIX'):
            socket = node.inputs[0]
        else:
            return None
        hops -= 1
    return None


#: The socket names the shipped shader groups use for the `*_base` (triple mask) map, for a material whose manifest
#: does not say. The recipes name a *material node* instead (see `base_map_node_name`), which is the primary route;
#: these are the fallback for a file shaded before those nodes were named.
BASE_SOCKET_CANDIDATES = ("Base Texture", "Base", "Base Map")


def base_map_node_name(manifest):
    """The material node holding the game's `*_base` map, from the manifest's own texture recipe.

    Both shipped manifests describe it the same way - `{"node": "Base Map", "replace": ["diff", "base"]}` under the
    `default` role - so the base map is a **node on the shaded material**, not an input of the shader group. That
    distinction is the second half of this fix: `part_base_image` used to ask the *group* for a socket called
    `Base Texture`, which the uma group has and Spork's does not (its inputs are `Diffuse`, `Shaded`, `Base`, …). With
    the wrong socket, every slot resolved to no image, `cutout_mask_for` returned no mask, and `apply_cutout` returned
    before `bind_cutout` - so the cutout *and the whole exported-normal offset* did not apply.
    """
    for recipes in ShaderManifest.maps_by_part(manifest or {}).values():
        for recipe in recipes or []:
            node = recipe.get("node")
            if node and "base" in (recipe.get("replace") or []):
                return node
    return "Base Map"


def part_base_image(material, group_names, base_node="Base Map"):
    """The `*_base` map a shaded material carries - `_TripleMaskMap`, whose blue channel is the cutoff.

    Two routes, in order: the material node the manifest names (both libraries create one by that name), then the shader
    group's own input by any of `BASE_SOCKET_CANDIDATES`. `group_names` is a name or a collection of them
    (`shader_group_names`), because one shader can wear more than one group - Spork's file has `Simple Diff + Shaded`
    for the body and `Simple Diff + Shaded FACE` for the face.
    """
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return None
    direct = tree.nodes.get(base_node) if base_node else None
    if direct is not None and direct.type == 'TEX_IMAGE' and direct.image is not None:
        return direct.image
    names = (group_names,) if isinstance(group_names, str) else tuple(group_names or ())
    if not names:
        return None
    # the matching rule is shared with the shading control rather than restated: exact, with Blender's `.001` suffix
    # allowed, because a substring test cannot keep Spork's FACE variant apart from its plain group
    from .UmaShaderControl import _hint_matches
    for node in tree.nodes:
        if node.type != 'GROUP' or node.node_tree is None or not _hint_matches(node.node_tree.name, names):
            continue
        for socket_name in BASE_SOCKET_CANDIDATES:
            socket = node.inputs.get(socket_name)
            if socket is None:
                continue
            image = _image_behind(socket)
            if image is not None:
                return image
    return None


def transparent_material(material):
    """Whether this material is *blended* rather than cut - the parts an outline hull has no business being built for.

    One signal, and it is the viewer's own: `UmaContainerCharacter` swaps any material whose name contains `Alpha` to
    `AlphaShader` (or `BodyAlphaShader`), because the game draws those parts with alpha blending instead of a cutout -
    so `mtl_chr1038_26_hair_Alpha0` and `mtl_bdy1038_26_Alpha1` are the viewer's own marking of "this one blends".

    Blender's own answer was tried first and is **wrong** here: a shaded material whose surface is `BLENDED` catches
    **27 of Curren Chan's 33 slots** - the eyebrows, every decal, the emoji eyes and the tears - because the shading
    carries the pmx material's blend method across and a cutout-textured part is blended too. The game outlines those
    parts (the ones it does not, like the cheeks and the tears, it gives edge weight 0, which the width attribute
    already drops). So the name is the signal, and the measurement is why.

    Reported as the reason a shell may be missing a part: Curren Chan's lace veil (`_Alpha0`/`_Alpha1`) is what this
    was written for - a hull built over a blended ornament draws *inside* it and reads as a fill.
    """
    if material is None:
        return False
    name = (base_material_name or (lambda value: value))(material.name).lower()
    return "alpha" in name


def excluded_faces(mesh_obj):
    """`{material slot: True}` for the slots whose shell faces are deleted rather than given a material."""
    excluded = {}
    if mesh_obj is None or mesh_obj.type != 'MESH':
        return excluded
    for index, slot in enumerate(mesh_obj.material_slots):
        if transparent_material(slot.material):
            excluded[index] = True
    return excluded


def image_named(name):
    """The image a pmx texture name refers to, by the forms Blender may have stored it under.

    `triple=tex_chr1038_26_hair_base` is a *file* name: mmd_tools imports it with its extension
    (`tex_chr1038_26_hair_base.png`), a hand import may keep the bare stem, a `.blend` may have been given a name of
    its own, and Blender appends `.001` when the same texture is loaded twice. So the comparison is on the stem,
    case-insensitively, and misses return None rather than a guess.
    """
    if not name:
        return None
    wanted = {name.lower(), os.path.splitext(os.path.basename(name))[0].lower()}
    for image in bpy.data.images:
        if image.name.lower() in wanted:
            return image
        if _image_stem(image.name) in wanted:
            return image
    return None


def _image_stem(name):
    """An image's name without its extension and without Blender's `.NNN` duplicate suffix."""
    stem = os.path.splitext(name or "")[0].lower()
    return re.sub(r"\.\d{3}$", "", stem)


def material_named_image(material):
    """The `*_base` map whose name is the material's own - the route that needs no shading of ours at all.

    The pmx names its masks for the part they describe while the material names the part too: `mtl_chr1038_26_hair`
    and its `_Alpha0`/`_Alpha1` sheets all cut with `tex_chr1038_26_hair_base`. Swapping the `mtl_` prefix for `tex_`
    and asking for `<stem>_base` finds it in a file shaded by *anything*, which is what makes the shell's cut
    independent of the shader a user happens to wear.
    """
    if material is None:
        return None
    name = (base_material_name or (lambda value: value))(material.name)
    for tail in ("_Alpha0", "_Alpha1", "_Alpha2", "_Alpha3"):
        if name.endswith(tail):
            name = name[:-len(tail)]
            break
    stem = name.lower()
    wanted = {stem + "_base"}
    if stem.startswith("mtl_"):
        wanted.add("tex_" + stem[len("mtl_"):] + "_base")
    for image in bpy.data.images:
        if _image_stem(image.name) in wanted:
            return image
    return None


def texture_folder():
    """The directory this model's textures came from, read off any image an import left a path on.

    Meant for the case the masks actually land in: `mmd_tools` imports a material's *diffuse* map and its toon ramp,
    but nothing else - the `*_base` map is named only by our comment token and by no pmx texture slot - so on an
    unshaded character the mask is not in the file at all, only on disk beside the model. Measured on Curren Chan
    1038 costume 26 straight after `mmd_tools.import_model`: 15 images, not one of them a `*_base`, while
    `tex_bdy1038_26_base.png` sat in the `Texture2D/` folder the diffuse maps came from.
    """
    folders = []
    for image in bpy.data.images:
        if image.type != 'IMAGE' or not image.filepath:
            continue
        path = bpy.path.abspath(image.filepath)
        if not path or not os.path.exists(path):
            continue
        folder = os.path.dirname(path)
        if folder and folder not in folders:
            folders.append(folder)
    if not folders:
        return ""
    for folder in folders:
        if os.path.basename(folder).lower().startswith("texture"):
            return folder
    return folders[0]


def image_from_texture_folder(name):
    """Load `name` out of `texture_folder()`, as a **Non-Color** map, or None when the file is not there.

    Non-Color because the mask is data, not colour: our own shading binds `_TripleMaskMap` as `Non-Color` (the
    manifest's `base` recipe says so), and a mask loaded as sRGB would put every threshold on gamma-decoded values -
    a cut that fires where the exporter never said it should. Loaded with `check_existing`, so a file another
    material already brought in is shared rather than duplicated.
    """
    folder = texture_folder()
    stem = os.path.splitext(os.path.basename(name or ""))[0]
    if not folder or not stem:
        return None
    for extension in (".png", ".PNG", ".tga", ".TGA", ".bmp", ".jpg"):
        path = os.path.join(folder, stem + extension)
        if not os.path.exists(path):
            continue
        try:
            image = bpy.data.images.load(path, check_existing=True)
        except RuntimeError:
            continue
        if image.source == 'FILE' and image.colorspace_settings.name != 'Non-Color':
            image.colorspace_settings.name = 'Non-Color'
        return image
    return None


def material_cutout(material, manifest=None):
    """`(image, channel, threshold, where)` - where this material's own surface is discarded, or None.

    Four routes to the mask, in order of how little they assume about the file:

    1. the export's own `triple=` token, which names the image outright (`_TripleMaskMap` in the game's material);
    2. the shaded material's base-map node or group socket, through the manifest (`part_base_image`);
    3. an image already in the file whose name is the material's own (`material_named_image`);
    4. **the file that token names, loaded from the model's texture folder** (`image_from_texture_folder`).

    Only route 2 needs *our* shading to have been applied, and route 4 needs nothing but the `.pmx` and its textures -
    which is what makes the shell work on a character wearing somebody else's shader. Route 4 is not a nicety:
    measured on an unshaded import, `mmd_tools` brings in 15 images and not one of them is a `*_base` map, so without
    it the cut silently does nothing on exactly the files this is meant to support.

    `cutoff_type` decides **whether** there is a test the shell can copy: 3 is the base map's blue channel below
    `cutoff`, and 1 is the diffuse alpha, which the shell cannot sample for a surface it does not shade, so it is
    skipped rather than guessed at. No token at all is an older export, and it keeps the constant the viewer's own
    shader hardcodes (`clip(base.b - 0.5)` in both its Toon and Outline passes) - the same condition the shader
    needs for that clip to matter, which is a base map being there.

    Measured on Curren Chan 1038 costume 26, straight out of the export: the body 0.5, its `Alpha0`/`Alpha1` sheets
    0.2, the hair 0.5, the face `cutoff_type=1` (so no base cut) and the tail `cutoff=` with no type. Per material,
    which is why one number for the whole character was wrong.
    """
    if material is None:
        return None
    tokens = material_tokens(material)
    kind = (tokens.get("cutoff_type") or "").strip()
    if kind and kind not in ("3", "3.0"):
        return None
    image, where = image_named(tokens.get("triple", "")), "the export's triple= token"
    if image is None and manifest is not None:
        image = part_base_image(material, shader_group_names(manifest), base_map_node_name(manifest))
        where = "the shaded material's base map"
    if image is None:
        image, where = material_named_image(material), "an image named after the material"
    if image is None:
        image, where = image_from_texture_folder(tokens.get("triple", "")), "the model's texture folder"
    if image is None:
        return None
    threshold = CUTOUT_THRESHOLD
    if tokens.get("cutoff"):
        try:
            threshold = float(tokens["cutoff"])
        except ValueError:
            pass
    return image, CUTOUT_CHANNEL, threshold, where


def material_tokens(material):
    """The `key=value` words of a material's own pmx comment, as a dict.

    Read straight off `mmd_material.comment`: `MorphDrivers` parses the same string for a different purpose and is
    optional in this module, while the shell's cut must work whatever else is installed. The first occurrence of a
    key wins, so a file that repeats one is read the way the exporter writes it.
    """
    props = getattr(material, "mmd_material", None)
    comment = (getattr(props, "comment", "") or "") if props is not None else ""
    tokens = {}
    for token in comment.split():
        key, separator, value = token.partition("=")
        if separator and key and key not in tokens:
            tokens[key] = value
    return tokens


def cutout_specs(mesh_obj, manifest=None):
    """`{material slot: (image, channel, threshold, where)}` for every slot whose own material discards texels.

    Per slot, not one mask for the character. The character is one mesh at shading time - body, face, hair and tail
    share it - so one map for all of it, even the one drawing the most faces (the dress), leaves every other slot
    uncut: sampling one material's mask at another's UVs punches holes wherever that map happens to be dark. What
    keeps masks apart is the material each shell face wears, which `mark_cutout_faces` and
    `point_shell_at_attribute` hand on per face.
    """
    if mesh_obj is None or mesh_obj.type != 'MESH':
        return {}
    specs = {}
    for index, slot in enumerate(mesh_obj.material_slots):
        spec = material_cutout(slot.material, manifest)
        if spec is not None:
            specs[index] = spec
    return specs


def mark_cutout_faces(mesh_obj, slots):
    """Write `uma_cutout` = 1 on the **corners** of the faces of the material ``slots``. Returns the face count.

    CORNER, not FACE: a FACE-domain attribute reads as 0 in a shader (measured, `docs/OUTLINES.md`), so the mark
    has to sit on the domain the material samples. The mark is what stops a cutout material from cutting a face it
    has no business cutting; which faces it is *drawn* on at all is decided by the per-face slot, so two materials
    with two masks never see each other's texels.
    """
    mesh = mesh_obj.data
    attribute = mesh.attributes.get(CUTOUT_ATTRIBUTE)
    if attribute is not None and (attribute.data_type != 'FLOAT' or attribute.domain != 'CORNER'):
        mesh.attributes.remove(attribute)
        attribute = None
    if attribute is None:
        attribute = mesh.attributes.new(CUTOUT_ATTRIBUTE, 'FLOAT', 'CORNER')
    marks = [0.0] * len(mesh.loops)
    marked = 0
    for polygon in mesh.polygons:
        if polygon.material_index not in slots:
            continue
        for index in polygon.loop_indices:
            marks[index] = 1.0
        marked += 1
    attribute.data.foreach_set("value", marks)
    return marked


def write_shell_slots(mesh_obj, slots, plain_slot):
    """Write the INT face attribute the shell reads its material slot from: one entry per face.

    Every face gets an entry, including the ones that are not cut: they point at the plain shell material's own
    slot, which is what the group's `Set Material` node gives them anyway, so an uncut face cannot end up wearing
    a cutout by accident. Measured on 5.3 (`Tools/probe_shell_slot_field.py`): `Set Material Index`'s
    `Material Index` takes a **field** even though the socket does not report `is_field`, and a FACE-domain INT
    attribute rides through `Flip Faces` and `Join Geometry` - which is why one group copy can serve every mask.
    """
    mesh = mesh_obj.data
    attribute = mesh.attributes.get(SHELL_SLOT_ATTRIBUTE)
    if attribute is not None and (attribute.data_type != 'INT' or attribute.domain != 'FACE'):
        mesh.attributes.remove(attribute)
        attribute = None
    if attribute is None:
        attribute = mesh.attributes.new(SHELL_SLOT_ATTRIBUTE, 'INT', 'FACE')
    attribute.data.foreach_set(
        "value", [int(slots.get(polygon.material_index, plain_slot)) for polygon in mesh.polygons])
    return len(mesh.polygons)


def transparency_factor(group):
    """The socket that decides how transparent the shell is: `Mix Shader.Factor`, where 1 is transparent.

    Both shipped libraries end their transparency in the same place, with the same polarity - the Mix Shader's
    second `Shader` input is a `Transparent BSDF`, so `Factor = 1` is invisible and `0` is drawn. That is
    measured, not read off the sockets: a constant pinned on the factor draws 82.13% of a plane at `0.0`, 79.32%
    and alpha 0.415 at `0.5`, and **0.00%** at `1.0`, in `Umashaders.blend` and in `Umashaders-0.2.6.blend` alike.
    (`OUTLINES.md` first recorded the reverse for the 0.2.6 file, from a fixture that was drawing the wrong
    thing; the two libraries agree.)

    What *feeds* it differs - the action library reads `Attribute('UV3')`'s green, the shader library computes
    `1 - UV.x > Transparency Threshold` - which is exactly why the cut goes here, one level above both: it only
    ever adds transparency, so it cannot change what the shell does where the surface is not cut.
    """
    for node in group.nodes:
        if node.type != 'MIX_SHADER' or len(node.inputs) < 3:
            continue
        if any(link.from_node.type == 'BSDF_TRANSPARENT' for link in node.inputs[2].links):
            return node
    return None


def short_mask_name(image):
    """A mask's name as short as it can be while two masks still read apart: `tex_bdy1038_26_base.png` -> `bdy1038_26`.

    The cutout materials are copies of the shell's material, one per (mask, threshold), and their names are what a user
    scans in a list of forty: `Uma Outline Material.001 [tex_bdy1038_26_base.png ch2 <0.20]` says the same thing as
    `Uma Outline Material.001 [bdy1038_26 <0.20]` while wrapping over two lines in the outliner. The prefix and the
    `.NNN` Blender appends are kept - they are how a copy is told from the library's own material - and the *image* is
    still what the node reads, so nothing depends on the short form.
    """
    stem = os.path.splitext(image.name)[0]
    for prefix in ("tex_", "mtl_"):
        if stem.startswith(prefix):
            stem = stem[len(prefix):]
            break
    for suffix in ("_base", "_ctrl"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
    return stem or image.name


def shell_materials_of(objects):
    """The materials these objects' outline shells draw with - the modifier's input and the group's `Set Material`.

    The shell's material is **not always in a slot**. A shell built with the mechanisms in the library takes its
    material from the modifier's own `Outline Material` input, and the group's `Set Material` node holds the one a shell
    with no cut uses; either can be the material that ends up on screen. A panel that read only material slots could
    not derive the outline's own controls for such a character - which is the report "the outline controls only appear
    when an object with the outline material is selected".
    """
    found = []
    for obj in objects or ():
        if obj is None or getattr(obj, "type", "") != 'MESH':
            continue
        for modifier in obj.modifiers:
            if modifier.type != 'NODES' or modifier.node_group is None:
                continue
            group = modifier.node_group
            if not any(getattr(item, "item_type", "") == 'SOCKET' and getattr(item, "in_out", "") == 'INPUT'
                       and item.name == "Outline Material" for item in group.interface.items_tree):
                continue
            material = modifier_input_value(modifier, "Outline Material")
            if isinstance(material, bpy.types.Material) and material not in found:
                found.append(material)
            for node in group.nodes:
                if node.type != 'SET_MATERIAL':
                    continue
                socket = node.inputs.get("Material")
                value = getattr(socket, "default_value", None)
                if isinstance(value, bpy.types.Material) and value not in found:
                    found.append(value)
    return found


def takeover_master(masters):
    """The material a copy left by another shader is re-made from - `None` turns the takeover off entirely.

    A named function rather than an inline `masters.get("default")` so a gate can disable the sweep and prove the check
    guarding it can fail; nothing in the run passes anything but the real library's masters.
    """
    return (masters or {}).get("default")


def character_shell_material(template, manifest_id, owner=""):
    """A copy of the shell's material for one character, so the outline's controls are hers rather than the library's.

    A shell that keeps the library master shares that material with every other character in the file: one
    `Outline Color` for all of them, and no material of hers for the panel to derive the two rows from - they resolved
    to the shader's defaults and held nothing (measured on `rating-1.2.0`: the master untagged, `users` 6, **0
    drivers**). The cutout copies are already per character; this is the "no cut" case, which keeps no copy at all.

    Reused by tag rather than by name, and the tag carries **whose** copy it is: matching on the shader alone gave the
    second character the first one's material, which is the sharing this exists to end.
    """
    if template is None:
        return None
    if (template.get(ShaderManifest.SOURCE_PROPERTY) == manifest_id
            and template.get(ShaderManifest.ROLE_PROPERTY) == SHELL_ROLE
            and template.get("uma_shell_owner") == owner):
        return template                     # already hers: a re-run must not copy the copy
    for material in bpy.data.materials:
        if (material.get(ShaderManifest.SOURCE_PROPERTY) == manifest_id
                and material.get(ShaderManifest.ROLE_PROPERTY) == SHELL_ROLE
                and material.get("uma_shell_owner") == owner):
            return material
    copy = template.copy()
    copy.name = "%s [%s]" % (template.name.split(" [")[0], SHELL_ROLE)
    copy[ShaderManifest.SOURCE_PROPERTY] = manifest_id
    copy[ShaderManifest.ROLE_PROPERTY] = SHELL_ROLE
    copy["uma_shell_owner"] = owner
    return copy


def set_modifier_material(modifier, material):
    """Point the shell's `Set Material` at `material` through the modifier's own input, when the group offers one."""
    group = getattr(modifier, "node_group", None)
    if group is None or material is None:
        return False
    for item in group.interface.items_tree:
        if (getattr(item, "item_type", "") == 'SOCKET' and getattr(item, "in_out", "") == 'INPUT'
                and item.name == "Outline Material"):
            return set_modifier_input(modifier, item.name, item.identifier, material)
    return False


def outline_cutout_material(template, image, manifest_id, channel=CUTOUT_CHANNEL, threshold=CUTOUT_THRESHOLD):
    """A copy of the shell's material that draws nothing where the mask says the surface is cut away.

    **The cut has to live in the material, not in the geometry.** Deleting shell faces needs a face small enough to
    sit inside a hole: on Rice Shower's hem the scalloped lace is an order of magnitude finer than the mesh's
    triangles, and the model is deliberately low-poly (`docs/OUTLINES.md` has the screenshot). A material test runs
    per fragment over the *same* UVs the surface uses - the shell shares its vertices - so the hole lands exactly
    where the surface's own `discard` puts it, whatever the polygon count.

    What gets drawn at all is the shell's **far** side: `Uma Outline Material` culls backfaces and `Uma Outlines`
    flips the shell, so the near side is culled and what a hole in the surface shows is the inside of the shell.
    That is the reported symptom - the hem filled with the outline's colour - and it is also why the cut applies
    to exactly the faces a hole exposes. A *flat* fixture cannot see any of this: a plane has one side, the flip
    points it away from the camera, and the shell draws nothing at all.

    The feed is `MAXIMUM(shipped factor, LESS_THAN(channel, cutoff) * uma_cutout)`: an unmarked face forces 0 and
    keeps whatever the material already decided, a marked face over a hole is forced fully transparent, and a
    marked face over opaque texels is left alone. On the mask that matters the plane's coverage goes 82.13% ->
    79.17% and an unmarked face stays at 82.13%.

    `channel` and `threshold` are the *material's own* numbers, from its `cutoff_type=` / `cutoff=` tokens - one
    material's cut is not another's. Two copies are reused by name, so the name carries them: the default case keeps
    the plain `[<mask>]` form an older file already has, and anything else says which test it is.
    """
    if template is None or image is None:
        return None
    base = template.name.split(" [")[0]
    if channel == CUTOUT_CHANNEL and threshold == CUTOUT_THRESHOLD:
        name = "%s [%s]" % (base, short_mask_name(image))
    else:
        name = "%s [%s <%.2f]" % (base, short_mask_name(image), threshold)
    for material in bpy.data.materials:
        if material.name == name and material.get(ShaderManifest.SOURCE_PROPERTY) == manifest_id:
            return material
    copy = template.copy()
    copy.name = name
    copy[ShaderManifest.SOURCE_PROPERTY] = manifest_id
    copy[ShaderManifest.ROLE_PROPERTY] = SHELL_ROLE
    tree = copy.node_tree
    if tree is None:
        return None
    group_node = next((node for node in tree.nodes
                       if node.type == 'GROUP' and node.node_tree is not None
                       and transparency_factor(node.node_tree) is not None), None)
    if group_node is None:
        print(f"[uma_addon] {template.name!r} has no transparent half to feed, so the shell is not cut where "
              f"the material cuts")
        return None

    # the group is shared by every material the library ships, so the wiring goes into a copy of it
    inner = group_node.node_tree.copy()
    inner.name = "%s [%s ch%d]" % (group_node.node_tree.name, image.name, channel)
    group_node.node_tree = inner
    mix = transparency_factor(inner)
    factor = mix.inputs[0]
    shipped = factor.links[0].from_socket if factor.is_linked else None
    for link in list(factor.links):
        inner.links.remove(link)

    hole = inner.nodes.new("ShaderNodeMath")
    hole.name, hole.label = "UMA_Cutout Hole", "1 where the surface discards this texel"
    hole.operation = 'LESS_THAN'
    hole.inputs[1].default_value = threshold
    source = inner.nodes.new("ShaderNodeTexImage")
    source.name, source.label = "UMA_Cutout Mask", "the material's own cutoff map"
    source.image = image
    separate = inner.nodes.new("ShaderNodeSeparateColor")
    separate.name = "UMA_Cutout Channel"
    separate.label = "channel %d below %.2f" % (channel, threshold)
    separate_channel = ("Red", "Green", "Blue", "Alpha")[max(0, min(3, channel))]
    inner.links.new(source.outputs["Color"], separate.inputs["Color"])
    inner.links.new(separate.outputs[separate_channel], hole.inputs[0])

    marked = inner.nodes.new("ShaderNodeAttribute")
    marked.name, marked.label = "UMA_Cutout Marked", "only the faces that carry this mask"
    marked.attribute_type, marked.attribute_name = 'GEOMETRY', CUTOUT_ATTRIBUTE
    force = inner.nodes.new("ShaderNodeMath")
    force.name, force.label = "UMA_Cutout Force", "a hole on a face this mask may cut"
    force.operation = 'MULTIPLY'
    inner.links.new(hole.outputs[0], force.inputs[0])
    inner.links.new(marked.outputs["Fac"], force.inputs[1])

    keep = inner.nodes.new("ShaderNodeMath")
    keep.name, keep.label = "UMA_Cutout Factor", "the shell's own alpha, and never less transparent"
    keep.operation = 'MAXIMUM'
    inner.links.new(force.outputs[0], keep.inputs[0])
    if shipped is not None:
        inner.links.new(shipped, keep.inputs[1])
    else:
        keep.inputs[1].default_value = factor.default_value
    inner.links.new(keep.outputs[0], factor)
    wired = [source, separate, hole, marked, force, keep]
    below_tree(inner, wired)
    cutout_note(inner, wired, "the shell is transparent where this mask is a hole")
    note_datablock(inner, "the shell's mask, hole test and factor cap live here")
    note_datablock(copy, "the shell's material: alpha follows the mask below")
    return copy


def switch_input(group, name, description):
    """A 0/1 socket on the group _copy_: the modifier panel then offers the switch under that name.

    This is what lets a mechanism built into a copy be turned off from inside the file - no re-export, no re-shading.
    Returns the socket a link can be made to, which is the matching **output of a Group Input node** (every one of them
    exposes the whole interface), not the interface entry itself: that is a description, and linking to it raises.
    """
    for item in group.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name:
            break
    else:
        item = group.interface.new_socket(name, in_out='INPUT', socket_type='NodeSocketBool')
        item.description = description
        item.default_value = True
    group_input = next((node for node in group.nodes if node.type == 'GROUP_INPUT'), None)
    if group_input is None or name not in group_input.outputs:
        return None
    return group_input.outputs[name]


def switch_on(modifier, group, name, value=True):
    """Give ``modifier`` the value for a switch ``group`` carries, after forcing it to re-read the interface.

    Two things had to be measured here. A socket added to a group that a modifier already uses does **not** reach the
    modifier's own inputs - it keeps the numbers it had, so the modifier has to be re-pointed at the group before the
    value can be set. And the value then has to go through `set_modifier_input`, the same route `Depth Offset` uses.
    Returns True when the modifier ends up carrying ``value``.
    """
    for item in group.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name:
            identifier = item.identifier
            break
    else:
        return False
    if modifier.node_group != group:
        modifier.node_group = group
    # re-pointing rebuilds the modifier's input list from the current interface, which is what carries the new socket
    modifier.node_group = None
    modifier.node_group = group
    if not set_modifier_input(modifier, name, identifier, value):
        return False
    inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
    try:
        return bool(inputs[identifier]["value"]) == bool(value)
    except (TypeError, KeyError, AttributeError):
        return False


def exported_outline_normals(mesh_obj):
    """Whether this mesh carries an exported outline normal set, and what it looks like. Returns a dict or None.

    The test is content, not just the layer name, because the wrong layer must not be mistaken for it: a direction
    set is **signed** and **unit length**, where the vertex colour pack that already lives in `UV3` is neither (every
    component in 0..1). Measured on the game's own data, the set is unit on 100% of the body's and hair's vertices
    and 97.0% of the face's, and roughly a third of it points away from the shading normal - `docs/OUTLINES.md` has
    the numbers. A layer that fails this test leaves the outline exactly as it is today.
    """
    if mesh_obj is None or mesh_obj.type != 'MESH':
        return None
    mesh = mesh_obj.data
    xy = mesh.uv_layers.get(OUTLINE_NORMAL_LAYER)
    if xy is None:
        return None
    zw = mesh.uv_layers.get(OUTLINE_NORMAL_LAYER_ZW)
    sample = min(len(xy.data), 2000)
    if sample == 0:
        return None
    unit = 0
    signed = 0
    for index in range(sample):
        x, y = xy.data[index].uv
        z = zw.data[index].uv[0] if zw is not None and index < len(zw.data) else 0.0
        length = (x * x + y * y + z * z) ** 0.5
        if abs(length - 1.0) <= 0.05:
            unit += 1
        if x < -1e-4 or y < -1e-4 or z < -1e-4:
            signed += 1
    return {
        "unit": unit / sample,
        "signed": signed / sample,
        "layers": [layer.name for layer in mesh.uv_layers if layer.name in (OUTLINE_NORMAL_LAYER, OUTLINE_NORMAL_LAYER_ZW)],
        "sample": sample,
    }


def note_text(text, what):
    """The same labelling `cutout_note`/`note_datablock` do, under a second phrase."""
    return "%s - %s" % (text, what)


def outline_direction_absence(mesh_obj):
    """The line a run should print when a mesh carries no exported outline normal set. Returns a string, or None.

    The fallback here is invisible by design - the shell keeps the mesh's own normals and looks entirely
    plausible - so the one thing that must not happen is that a user cannot tell *whether* their model carried
    the set. It is a separate function from the print so a gate can assert the wording without capturing stdout
    (`Tools/verify_outline_direction.py`).
    """
    if mesh_obj is None or mesh_obj.type != 'MESH':
        return None
    if exported_outline_normals(mesh_obj) is not None:
        return None
    return ("%s carries no %s, so the outline keeps the mesh's own normals; an export with the outline normal set on "
            "(--outline-normals, or the Model tab's row) writes the game's set into a fourth spare "
            "UV - see docs/OUTLINES.md" % (mesh_obj.name, OUTLINE_NORMAL_LAYER))


def outline_switches_of(mesh_obj):
    """The outline switches a mesh's own shell actually offers - `None` when the mesh has no shell at all.

    The two switches are **not** rows in the shipped library group: the add-on adds each one to the per-mesh *copy*, and
    only when the mechanism behind it can apply. `Use Exported Outline Normals` needs the fourth spare UV, so a model
    exported without `--outline-normals` simply has one row fewer in the modifier panel, with nothing said anywhere -
    measured on `curren_chan` (exported at `extraUV=3`): the shell exists, `Cut Shell At Material Cutouts` is there, and
    the normals switch is absent. `Cut Shell At Material Cutouts` in turn needs a shaded base map to cut against.
    Reported as a set so a caller can ask "is this switch offered" without caring which one it asked for.
    """
    if mesh_obj is None or getattr(mesh_obj, "type", None) != 'MESH':
        return None
    modifier = next((item for item in mesh_obj.modifiers
                     if item.type == 'NODES' and item.node_group is not None
                     and item.node_group.name.startswith("Uma Outlines")), None)
    if modifier is None or modifier.node_group is None:
        return None
    return {item.name for item in modifier.node_group.interface.items_tree
            if item.item_type == 'SOCKET' and item.in_out == 'INPUT'}


def outline_modifiers():
    """Every outline shell in the file: ours by the tag on its **node group**, plus anything wearing a group of that name.

    The tag lives on the node group, not on the modifier - measured: `modifier.get(...)` raises
    `TypeError: this type doesn't support IDProperties`, and an exception raised inside the viewport callback is
    swallowed, so a tag hung on the modifier leaves the toggle doing nothing at all. The name covers a file shaded
    before the tag existed, the same distinction `ensure_library` makes for the library collection.
    """
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        # A shader's *library* carries a demo object wearing the same group; it is hidden from renders and is not a
        # character's shell, so the toggle must not count it (measured: counting it reports 2 modifiers on a
        # scene with one character). A library collection is the one tagged with the manifest id.
        if any(collection.get(ShaderManifest.SOURCE_PROPERTY) for collection in obj.users_collection):
            continue
        for modifier in obj.modifiers:
            if modifier.type != 'NODES' or modifier.node_group is None:
                continue
            group = modifier.node_group
            if group.get(ShaderManifest.SOURCE_PROPERTY) or group.name.startswith("Uma Outlines"):
                yield modifier


def set_outline_viewport(visible):
    """Show or hide every shell in the **viewport**. Renders are untouched - `show_render` is not changed.

    This is the cheap half of the outline's cost, and it was measured rather than assumed: on the inspection file a
    *posed* frame (where the armature moves, so the shell is re-evaluated) takes **4.6 ms with the shell off and
    10.2 ms with it on - +121%**, while a static frame shows no measurable cost and a 540x540 EEVEE render only +10%
    (`docs/REMAINING_WORK.md` section 12). So playback is where the money is, and `show_viewport = False` is what stops
    the node stack being evaluated at all while leaving every render exactly as it was.
    """
    count = 0
    for modifier in outline_modifiers():
        modifier.show_viewport = bool(visible)
        count += 1
    return count


def shell_objects(context, objects):
    """The meshes a shell belongs on: the ones given, plus the rest of the character's parts, minus the transfer donors.

    The face step separates the face and eyes into their own object, so a shell built on the body alone leaves the face
    without one - and the face material carries a real edge weight (0.325 on 1038/26, the brows 1.0), so the game
    outlines it. The static copy (`_normals_static`) is a donor for the face's normal transfer and must not render.
    """
    found = [obj for obj in objects if obj is not None and obj.type == 'MESH']
    if character_objects is not None:
        try:
            _root, parts = character_objects(context)
        except Exception:                                        # noqa: BLE001 - a shell is still worth building
            parts = []
        for part in parts or []:
            if part is not None and part.type == 'MESH' and part not in found:
                found.append(part)
    return [obj for obj in found if not obj.name.endswith(STATIC_COPY_SUFFIX)]


#: `FaceNormals.COPY_SUFFIX`, the hidden donor the face's normal transfer reads.
STATIC_COPY_SUFFIX = "_normals_static"


def wire_outline_shell(operator, obj, blend_file, manifest, masters, steps=None, contain=False):
    """Give ``obj`` its outline shell: the modifier, its node group, its material, the cutout and the offset wiring.

    This used to live inline in `ApplyShader._apply`, which meant the shell was built as a *side effect of shading* -
    so the only way to get just the shading was to disable or delete the outlines, and every outline defect landed
    inside the operator that shades, the one thing that must not break (`docs/REMAINING_WORK.md` section 12 records the
    decision and the 2.38.0 review that supplied the evidence). It is now one function with two callers:
    `ApplyOutlines` owns it, and the panel's combined button runs both operators in order.

    `contain` is the scene's "Contain the outline" switch (camera, width attribute and material). It matters beyond
    those three steps: the width **attribute** is only written when it is on, so the cutout is told whether to expect it
    (`contain_width`) - with the switch off the offset takes a neutral width instead of reading an attribute nobody
    wrote, which used to mean zero displacement *and* every face deleted by the drop gate.

    Returns a one-line report of what it wired, or None when the manifest describes no shell at all.
    """
    if obj is None or obj.type != 'MESH':
        return None
    outline = manifest.get("outline") or {}
    modifier_name = outline.get("modifier")
    group_name = outline.get("group")
    if not (modifier_name and group_name):
        return None

    # Which file the group comes from is the manifest's business, not the shader's: `outline.blend` may name another
    # library, and it exists for a measured reason - our own group is 71 nodes with `Only Depth Offset` and `Value`,
    # upstream's 0.2.6 ships a 64-node one with neither, so a 0.2.6-shaded character quietly got upstream's shell while
    # our code wrote at socket names that were not there. `adopt=False` because a named file is authoritative: an
    # untagged group of the same name is not the one the manifest asked for.
    outline_blend = ShaderManifest.blend_path(outline["blend"]) if outline.get("blend") else ""
    outline_masters = dict(masters or {})
    outline_group = None
    if outline_blend:
        # Group *and* material in one append: the group drags its own material along, so asking for them separately
        # appended a second copy of a material the same file had already provided (`ensure_outline_library` carries
        # the measurement and why the two copies were not interchangeable with the shader's own library).
        outline_group, outline_material = ensure_outline_library(
            outline_blend, group_name,
            (manifest.get("role_materials") or {}).get(outline["material"]) if outline.get("material") else "",
            manifest["id"])
        if outline_material is not None and outline.get("material"):
            outline_masters[outline["material"]] = outline_material
        elif outline.get("material"):
            audit.warn("Outlines", "%s has no %r material, so the shell keeps the one this shader's own library "
                                   "carries" % (outline["blend"], outline.get("material")))

    reports = []
    if modifier_name not in obj.modifiers:
        node_group = outline_group if outline_blend else \
            ensure_node_group(blend_file, group_name, manifest["id"], adopt=True)
        if node_group:
            geom_mod = obj.modifiers.new(name=modifier_name, type='NODES')
            geom_mod.node_group = node_group
        elif outline_blend:
            audit.warn("Outlines", "%s has no %r node group, so %s gets no outline shell; the manifest's "
                                   "'outline.blend' names it" % (outline["blend"], group_name, obj.name))

    geom_mod = obj.modifiers.get(modifier_name)
    if geom_mod is None:
        return None

    # the depth offset the manifests carry (0.0), written per modifier so every model gets it
    depth = (outline.get("inputs") or {}).get("depth_offset") or {}
    if depth and geom_mod.node_group is not None and not group_has_input(geom_mod.node_group, depth["name"]):
        depth = {}
    if depth:
        set_modifier_input(geom_mod, depth["name"], depth["identifier"], depth["value"])

    # The cutout runs first: it swaps the shell's material for a per-mask copy whose alpha follows the material's own
    # cutoff channel and threshold, points each shell face at its own material through a face attribute, and the
    # containment pass then repoints the group's attribute nodes, which this leaves alone.
    cutout_report = apply_cutout(operator, geom_mod, obj, manifest, group_name,
                                 outline_masters.get(outline.get("material")), contain_width=contain)
    if cutout_report:
        audit.note("Outlines", cutout_report)
        if steps:
            steps.note(cutout_report)
        reports.append(cutout_report)
    # **After** the cutout, because that is what puts a copy of the group on the modifier; before it the modifier still
    # points at the library's own group, whose interface is shared by every character in the file and is not this run's
    # to edit. Setting it here is what makes the panel show the offset the run uses.
    if geom_mod.node_group is not None and " [" in geom_mod.node_group.name:
        set_group_default(geom_mod.node_group, "Depth Offset", OUTLINE_DEPTH_OFFSET)
    if REALIZE_OUTLINE_INSTANCES:
        realized = realize_outline_instances(geom_mod)
        if realized:
            reports.append(realized)
    if contain:
        contain_report = contain_outline(operator, geom_mod, obj, blend_file, manifest, outline_masters)
        if contain_report:
            reports.append(contain_report)
    if steps:
        steps.mark("the outline shell")
    return "; ".join(reports) if reports else "shell: %r on %s" % (modifier_name, obj.name)


#: Whether the shell's instances are realized before the group output. **Off**: realizing turns the shell into real
#: geometry on every frame of every viewport redraw, and it costs more than the Edit Mode crash it prevents, which only
#: fires on Blender 5.3 with a UV editor open. `realize_outline_instances` and
#: `docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md` carry what it buys and what it costs; a file that needs the guard can be
#: repaired with `Tools/fix_outline_realize_instances.py` in the viewer repository.
REALIZE_OUTLINE_INSTANCES = False

#: The part names a mini's overlay sheets are made of: the cheek blush, the two brows and the mouth. They are overlays,
#: not body surfaces - each one is a copy of the face carrying a single feature, drawn over the skin with its
#: transparency in the map's alpha - so they take the decal route. Only the cheek announces itself (`blend=multiply`);
#: a mini's brows and mouth carry no token at all, which is why the list is a name test rather than a read of their
#: comments, and why it applies to a mini only: `Fix mini` is what gives those parts their names.
MINI_OVERLAY_TOKENS = ("_cheek", "_mayu", "_mouth")


def realize_outline_instances(modifier):
    """Put a `Realize Instances` node in front of the group's output, so Edit Mode does not crash Blender 5.3.

    The shell leaves the group as an *instance* joined to the mesh, and 5.3 derives the Edit Mode cage from the
    evaluated geometry set: a set carrying instances with no mesh component leaves the cage null, and the UV editor's
    batch-cache path dereferences it (`EXCEPTION_ACCESS_VIOLATION` reading 0x7A0, `mesh_render_data_create`).
    Realizing before the output hands the cage a mesh again - verified on a reported file, where the repaired copy
    enters Edit Mode while the original still crashes.

    Only ever done on **this object's copy** of the group: the modifier still points at the library's own group until
    the cutout copies it, and that group is shared by every character in the file. Idempotent, because a re-run wires
    the same node rather than stacking a second one.

    The cost is the instance: the shell's geometry is real from here on, which is what
    `docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md` records and why the comparison render belongs with it.
    """
    group = getattr(modifier, "node_group", None)
    if group is None or " [" not in group.name:            # the library's own group, not this object's copy
        return None
    output = next((node for node in group.nodes if node.bl_idname == 'NodeGroupOutput'), None)
    if output is None or not output.inputs[0].is_linked:
        return None
    source = output.inputs[0].links[0].from_socket
    if source.node.bl_idname == 'GeometryNodeRealizeInstances':
        return None                                       # already realized by an earlier run
    realize = next((node for node in group.nodes if node.bl_idname == 'GeometryNodeRealizeInstances'), None)
    if realize is None:
        realize = group.nodes.new('GeometryNodeRealizeInstances')
        realize.location = (output.location.x - 200, output.location.y - 220)
        realize.label = "Realized for 5.3 Edit Mode"
    for link in list(realize.inputs[0].links):
        group.links.remove(link)
    for link in list(output.inputs[0].links):
        group.links.remove(link)
    group.links.new(source, realize.inputs[0])
    group.links.new(realize.outputs[0], output.inputs[0])
    return "realized the shell's instances before the output"


def point_outline_at_normals(group, mesh_obj, width_attribute=""):
    """Feed the exported outline normal set into the group's *normal* term. Returns a one-line report, or None.

    The shell's displacement in the shipped group is

        Offset = (Normal * width, gated by `Only Depth Offset`) + (normalize(Position - Camera) * width)

    so the authored direction belongs in the first term and nothing else has to move: exactly one link changes, from
    the mesh's `Normal` to the exported set. Everything else - the width, the view-ray term, the group itself - is
    left alone, which is what makes this reversible: with the layer absent, or the content not a direction set, this
    function does nothing at all and the outline is byte-for-byte what it was.

    It only ever acts on a **group copy** (`bind_cutout` already makes one per character), never on the library's
    own `Uma Outlines`.
    """
    if group is None or mesh_obj is None:
        return None
    if group.name == "Uma Outlines":
        print("[uma_addon] refusing to repoint the outline direction on the library group itself; "
              "a copy is needed, which the cutout makes")
        return None
    found = exported_outline_normals(mesh_obj)
    if found is None:
        return None
    if found["unit"] < 0.9 or found["signed"] < 0.01:
        print(f"[uma_addon] {OUTLINE_NORMAL_LAYER} is present but does not look like a direction set "
              f"({found['unit']:.0%} unit, {found['signed']:.0%} signed of {found['sample']} corners); "
              f"the outline keeps its own normals")
        return None
    # A copy that already carries the direction chain: a file shaded by 2.37.0 - which wired the direction but *not*
    # the offset replacement, that is 2.38.0's - or simply a second Shading run. The guard here used to look for
    # `OUTLINE_MARK + " Direction"`, a name this function never creates (the chain is XY / Z / Separate / Vector /
    # Normalised / Switch / …), so it never fired. The repoint search below then found no `INPUT_NORMAL` link to
    # repoint - the shipped normal is fed by the switch by that point - printed "no normal term to repoint … the
    # exported outline normals are not used" and returned *before* `replace_outline_offset`, which is called from here
    # and nowhere else. So a 2.37 -> 2.38 upgrade kept the view-ray hull this release exists to remove, and blamed the
    # model for it. Test for the switch, and let the offset half run: its own guard makes a third run a no-op.
    wired_switch = group.nodes.get(OUTLINE_MARK + " Switch")
    wired_direction = group.nodes.get(OUTLINE_MARK + " Normalised")
    if wired_switch is not None and wired_direction is not None:
        report = ("outline direction already taken from %s (%0.0f%% unit, %0.0f%% signed of %d corners)"
                  % (OUTLINE_NORMAL_LAYER, 100.0 * found["unit"], 100.0 * found["signed"], found["sample"]))
        switch_socket = switch_input(group, OUTLINE_SWITCH, "1 = push the shell along the exported outline normals")
        if switch_socket is not None:
            offset_report = replace_outline_offset(group, switch_socket, wired_direction.outputs["Vector"],
                                                  width_attribute)
            if offset_report:
                print(f"[uma_addon] {offset_report}")
                report = report + "; " + offset_report
        return report

    # the term that multiplies a direction by the width: an INPUT_NORMAL node feeding a vector multiply
    push = None
    for node in group.nodes:
        if node.type != 'VECT_MATH' or node.operation != 'MULTIPLY':
            continue
        if any(link.from_node.type == 'INPUT_NORMAL' for link in node.inputs[0].links):
            push = node
            break
    if push is None:
        print("[uma_addon] this outline group has no normal term to repoint, so the exported outline normals are "
              "not used")
        return None
    # keep the shipped direction: the switch blends back to it, so turning the switch off is the library's behaviour
    shipped_normal = push.inputs[0].links[0].from_socket
    for link in list(push.inputs[0].links):
        group.links.remove(link)

    # A UV layer reads as a vector through the named-attribute node - measured: `UV4` comes back as (x, y, 0), so `z`
    # has to come from the `_UV4` half, whose `x` holds it. (`ShaderNodeUVMap` is a shader node and cannot be added
    # to a geometry tree at all.)
    flat = group.nodes.new("GeometryNodeInputNamedAttribute")
    flat.name, flat.label = OUTLINE_MARK + " XY", "%s: x, y" % OUTLINE_NORMAL_LAYER
    flat.data_type = 'FLOAT_VECTOR'
    flat.inputs["Name"].default_value = OUTLINE_NORMAL_LAYER
    depth = group.nodes.new("GeometryNodeInputNamedAttribute")
    depth.name, depth.label = OUTLINE_MARK + " Z", "%s: x holds z" % OUTLINE_NORMAL_LAYER_ZW
    depth.data_type = 'FLOAT_VECTOR'
    depth.inputs["Name"].default_value = OUTLINE_NORMAL_LAYER_ZW
    separate = group.nodes.new("ShaderNodeSeparateXYZ")
    separate.name = OUTLINE_MARK + " Separate"
    group.links.new(depth.outputs["Attribute"], separate.inputs["Vector"])
    joined = group.nodes.new("ShaderNodeCombineXYZ")
    joined.name, joined.label = OUTLINE_MARK + " Vector", "the set, back as one direction"
    separate_xy = group.nodes.new("ShaderNodeSeparateXYZ")
    separate_xy.name = OUTLINE_MARK + " Separate XY"
    group.links.new(flat.outputs["Attribute"], separate_xy.inputs["Vector"])
    # The pmx stores a direction in MMD's axes, and the importer bakes the MMD -> Blender conversion into the
    # *geometry* only: a UV layer arrives untouched. Measured on a real round trip, the mapping that puts the set back
    # onto the mesh's own normals is (x, y, z) -> (-x, -z, y) - median angle 7.4 degrees, against 56, 97 and 173 for
    # the candidates that leave an axis alone or mirror the wrong one.
    negate_x = group.nodes.new("ShaderNodeMath")
    negate_x.name, negate_x.label = OUTLINE_MARK + " Negate X", "MMD x -> Blender -x"
    negate_x.operation = 'MULTIPLY'
    negate_x.inputs[1].default_value = -1.0
    group.links.new(separate_xy.outputs["X"], negate_x.inputs[0])
    negate_z = group.nodes.new("ShaderNodeMath")
    negate_z.name, negate_z.label = OUTLINE_MARK + " Negate Z", "MMD z -> Blender -y"
    negate_z.operation = 'MULTIPLY'
    negate_z.inputs[1].default_value = -1.0
    group.links.new(separate.outputs["X"], negate_z.inputs[0])
    group.links.new(negate_x.outputs[0], joined.inputs["X"])
    group.links.new(negate_z.outputs[0], joined.inputs["Y"])
    group.links.new(separate_xy.outputs["Y"], joined.inputs["Z"])
    normalised = group.nodes.new("ShaderNodeVectorMath")
    normalised.name, normalised.label = OUTLINE_MARK + " Normalised", "a direction, whatever the export's rounding"
    normalised.operation = 'NORMALIZE'
    group.links.new(joined.outputs["Vector"], normalised.inputs[0])

    # The switch, as `exported * switch + shipped * (1 - switch)` in plain vector math. A `GeometryNodeSwitch` fed by
    # this float socket was measured to ignore the value; a scale of 0 cannot be ignored. The socket is a 0/1 interface
    # input on the *copy*, which is what makes it a control in the modifier panel rather than a hidden constant.
    switch_socket = switch_input(group, OUTLINE_SWITCH,
                                 "1 = push the shell along the exported outline normals, 0 = along the mesh's own "
                                 "(what the shipped group does)")
    if switch_socket is None:
        print(f"[uma_addon] could not add the {OUTLINE_SWITCH!r} socket, so the exported normals cannot be switched "
              f"off and are not used")
        return None
    switch = group.nodes.new("GeometryNodeSwitch")
    switch.name, switch.label = OUTLINE_MARK + " Switch", "exported set or the mesh's own normals"
    switch.input_type = 'VECTOR'
    group.links.new(switch_socket, switch.inputs["Switch"])
    group.links.new(shipped_normal, switch.inputs["False"])
    group.links.new(normalised.outputs["Vector"], switch.inputs["True"])
    group.links.new(switch.outputs[0], push.inputs[0])

    wired = [flat, depth, separate, separate_xy, negate_x, negate_z, joined, normalised, switch]
    below_tree(group, wired)
    cutout_note(group, wired, OUTLINE_NOTE)
    note_datablock(group, note_text(OUTLINE_NOTE, "the shell is pushed along the exported set, not the mesh normal"))
    report = ("outline direction now %s (%0.0f%% unit, %0.0f%% signed of %d corners), width unchanged"
              % (OUTLINE_NORMAL_LAYER, 100.0 * found["unit"], 100.0 * found["signed"], found["sample"]))
    offset_report = replace_outline_offset(group, switch_socket, normalised.outputs["Vector"], width_attribute)
    if offset_report:
        print(f"[uma_addon] {offset_report}")
        report = report + "; " + offset_report
    return report


def replace_outline_offset(group, switch_socket, direction, width_attribute):
    """Make the shell's offset `direction x width x Thickness`, instead of the shipped sum of two terms.

    Measured, and this is the whole reason the function exists: with the exported set already wired into the
    direction term, the shell still moved as **one translation along the view ray** - direction coherence 0.917,
    mean cosine to the view ray +0.901, to the vertex normal **-0.003**, mean 0.0027 units. Cutting the links into
    the `Set Position` sum attributed it: the view-ray term was **78%** of the shell's movement and the direction
    term 22% (0.0006 units), and setting every input the modifier exposes changed nothing at all (`Thickness` 0.35,
    2.0 and 6.0 identical to five decimals; `Depth Offset` 0 and 1 likewise). So the library's arithmetic is a
    workaround for *not having* a direction - it slides the hull along the view ray and reads its scale from an
    attribute - and it cannot be dialled into an outline. This replaces it, behind the switch that already exists.

    Two consequences worth naming:

    * the view-ray term is gone, so the shell no longer depends on a camera: measured on the fixture, moving the
      camera 30x further away changed **88.4%** of the shell's displacements by more than 10% before this and
      changes nothing after it. That is what lets the viewport agree with a render;
    * faces whose every corner has zero width are **dropped** from the shell. The game does not need that - its
      outline is the same mesh with `zTest Equal`, so a zero-width vertex is simply hidden - but a real hull keeps
      those faces on the surface, where they draw dark and stretch towards their moved neighbours. Measured on
      1030: 17.9% of corners carry width 0 (cheeks, emoji eyes, tears) and 14.8% of shell vertices did not move.

    With the switch off nothing here has any effect: the sum keeps its shipped inputs and the delete evaluates to
    false, so the group is what it was.
    """
    set_position = None
    shipped_offset = None
    for link in group.links:
        if link.to_node.type == 'SET_POSITION' and link.to_socket.name == "Offset":
            set_position = link.to_node
            shipped_offset = link.from_socket
            break
    if set_position is None or shipped_offset is None:
        print("[uma_addon] the outline group has no Set Position to point, so the shell keeps the library's offset")
        return None
    if group.nodes.get(OUTLINE_MARK + " Offset Switch") is not None:
        return ("the shell's offset is already the exported set x width (a second Shading run finds it wired)")

    # the width the game itself uses, per corner, from the attribute `contain_outline` writes
    if width_attribute:
        attribute = group.nodes.new("GeometryNodeInputNamedAttribute")
        attribute.name, attribute.label = OUTLINE_MARK + " Width", "%s: green holds the width" % width_attribute
        attribute.data_type = 'FLOAT_VECTOR'
        attribute.inputs["Name"].default_value = width_attribute
        separate_width = group.nodes.new("ShaderNodeSeparateXYZ")
        separate_width.name = OUTLINE_MARK + " Width Separate"
        group.links.new(attribute.outputs["Attribute"], separate_width.inputs["Vector"])
        width_socket = separate_width.outputs["Y"]
    else:
        # no width attribute on this model: a line of the neutral width is what it used to get, so keep that
        constant_width = group.nodes.new("ShaderNodeValue")
        constant_width.name, constant_width.label = OUTLINE_MARK + " Width", "no width attribute: a neutral 1.0"
        constant_width.outputs[0].default_value = 1.0
        width_socket = constant_width.outputs[0]

    # `Thickness` is the library's own dial and has been inert all along: give it the job it looks like it has
    thickness_input = group.nodes.new("NodeGroupInput")
    thickness_input.name = OUTLINE_MARK + " Thickness"
    thickness = thickness_input.outputs.get("Thickness")
    if thickness is None:
        print("[uma_addon] the group has no 'Thickness' input, so the shell's width is the width attribute alone")
        thickness_socket = None
    else:
        # The group is a private copy by the time this runs, so this is the shell's own default and not the library's.
        set_group_default(group, "Thickness", OUTLINE_THICKNESS)
        thickness_socket = thickness

    scale = group.nodes.new("ShaderNodeMath")
    scale.name = OUTLINE_MARK + " Offset Scale"
    scale.operation = 'MULTIPLY'
    if thickness_socket is not None:
        group.links.new(width_socket, scale.inputs[0])
        group.links.new(thickness_socket, scale.inputs[1])
    else:
        group.links.new(width_socket, scale.inputs[0])
        scale.inputs[1].default_value = 1.0
    distance = group.nodes.new("ShaderNodeMath")
    distance.name, distance.label = OUTLINE_MARK + " Offset Distance", "width x Thickness x %g" % OUTLINE_OFFSET_SCALE
    distance.operation = 'MULTIPLY'
    group.links.new(scale.outputs[0], distance.inputs[0])
    distance.inputs[1].default_value = OUTLINE_OFFSET_SCALE

    offset = group.nodes.new("ShaderNodeVectorMath")
    offset.name, offset.label = OUTLINE_MARK + " Offset", "the exported set, scaled by the game's width"
    offset.operation = 'MULTIPLY'
    group.links.new(direction, offset.inputs[0])
    group.links.new(distance.outputs[0], offset.inputs[1])

    switch = group.nodes.new("GeometryNodeSwitch")
    switch.name, switch.label = OUTLINE_MARK + " Offset Switch", "the whole offset: ours, or the library's sum"
    switch.input_type = 'VECTOR'
    group.links.new(switch_socket, switch.inputs["Switch"])
    group.links.new(shipped_offset, switch.inputs["False"])
    group.links.new(offset.outputs["Vector"], switch.inputs["True"])
    for link in list(set_position.inputs["Offset"].links):
        group.links.remove(link)
    group.links.new(switch.outputs[0], set_position.inputs["Offset"])

    # zero-width faces out of the shell: they belong on the surface, and on a hull they show there
    dropped = 0
    geometry_links = list(set_position.inputs["Geometry"].links)
    if geometry_links:
        source = geometry_links[0].from_socket
        for link in geometry_links:
            group.links.remove(link)
        delete = group.nodes.new("GeometryNodeDeleteGeometry")
        delete.name, delete.label = OUTLINE_MARK + " Drop Empty", "faces with no width are not part of a shell"
        delete.domain = 'FACE'
        delete.mode = 'ALL'
        group.links.new(source, delete.inputs["Geometry"])
        compare = group.nodes.new("ShaderNodeMath")
        compare.name = OUTLINE_MARK + " No Width"
        compare.operation = 'LESS_THAN'
        group.links.new(width_socket, compare.inputs[0])
        compare.inputs[1].default_value = 1e-6
        both = group.nodes.new("FunctionNodeBooleanMath")
        both.name, both.label = OUTLINE_MARK + " Drop Gate", "only while the exported set is in use"
        both.operation = 'AND'
        group.links.new(compare.outputs[0], both.inputs[0])
        group.links.new(switch_socket, both.inputs[1])
        group.links.new(both.outputs[0], delete.inputs["Selection"])
        group.links.new(delete.outputs[0], set_position.inputs["Geometry"])
        dropped = 1

    wired = [thickness_input, scale, distance, offset, switch]
    if dropped:
        wired += [compare, both, delete]
    below_tree(group, wired)
    cutout_note(group, wired, OUTLINE_NOTE)
    return ("shell offset = exported set x width x thickness (%.2g), the library's view-ray term dropped%s"
            % (OUTLINE_OFFSET_SCALE, "; zero-width faces are cut out of the shell" if dropped else ""))


def shell_slot(mesh_obj, material):
    """The material slot index ``material`` occupies on ``mesh_obj``, appending it if it is not there yet.

    The shell's material cannot ride on the modifier (`properties.inputs[...]` is an `IDPropertyGroup`, and
    writing a datablock there reports success while binding nothing) and the group's own `Set Material` node does
    not resolve its material in the evaluated result (`to_mesh` reports the slot as `None` and the shell renders
    black). The route that works is the object's own slot plus a `Set Material Index` node in the group copy, so
    the material is put on the mesh and its index handed on.
    """
    for index, slot in enumerate(mesh_obj.material_slots):
        if slot.material == material:
            return index
    mesh_obj.data.materials.append(material)
    return len(mesh_obj.data.materials) - 1


def point_shell_at_attribute(group, attribute_name):
    """Make the shell's faces read their material slot per face from ``attribute_name``. Returns the node, or None.

    The node goes between `Flip Faces` and the `Join Geometry` that puts the shell back with the model. That
    socket is a **multi-input** one, so `links.new` adds a second shell instead of replacing the first - measured,
    the shell then appears twice, once through this node and once raw, and the unstyled copy draws over the cut
    (the frame's coverage came back identical with the mask wired and with it cut off, 82.13% either way).

    The index is a **field**, fed by an `Input Named Attribute` node, rather than one constant per group copy. That
    is what makes one copy enough for a whole character, and it was measured before it was built
    (`Tools/probe_shell_slot_field.py`, Blender 5.3): the socket does not report `is_field`, but linking an INT
    `Attribute` node to it evaluates per face, and the attribute rides through `Flip Faces` and a multi-input
    `Join Geometry` unchanged.

    `Selection` carries the cutout's own switch: at 0 the node leaves every face on `Set Material`'s material, which
    is the shipped behaviour, so the cut can be turned off inside the same file.
    """
    insert = group.nodes.get(CUTOUT_MARK + " Slot")
    if insert is None:
        flip = next((node for node in group.nodes if node.type == 'FLIP_FACES'), None)
        if flip is None:
            return None
        for join in [node for node in group.nodes if node.type == 'JOIN_GEOMETRY']:
            for socket in join.inputs:
                from_flip = [link for link in socket.links if link.from_node.name == flip.name]
                if not from_flip:
                    continue
                insert = group.nodes.new("GeometryNodeSetMaterialIndex")
                insert.name = CUTOUT_MARK + " Slot"
                insert.label = "outline transparent section fix: the shell's slot"
                group.links.new(flip.outputs[0], insert.inputs["Geometry"])
                for link in from_flip:
                    group.links.remove(link)
                group.links.new(insert.outputs[0], socket)
                cutout_socket = switch_input(group, CUTOUT_SWITCH,
                                             "1 = cut the shell where the character's own material cuts it, 0 = do "
                                             "not (what the shipped group does)")
                if cutout_socket is not None:
                    group.links.new(cutout_socket, insert.inputs["Selection"])
                else:
                    insert.inputs["Selection"].default_value = True    # no socket: the cut stays on
                insert.location = (flip.location.x + 200.0, flip.location.y - 220.0)
                break
            if insert is not None:
                break
        if insert is None:
            return None

    source = group.nodes.get(CUTOUT_MARK + " Slots")
    if source is None:
        source = group.nodes.new("GeometryNodeInputNamedAttribute")
        source.name = CUTOUT_MARK + " Slots"
        source.label = "outline transparent section fix: the face's own shell slot"
        source.data_type = 'INT'
    source.inputs["Name"].default_value = attribute_name
    index_socket = insert.inputs["Material Index"]
    for link in list(index_socket.links):
        group.links.remove(link)
    group.links.new(source.outputs["Attribute"], index_socket)
    cutout_note(group, [insert], "the shell's faces are pointed at the cutout material's slot")
    cutout_note(group, [source], "which slot is read here")
    point_shell_without_transparent_faces(group, attribute_name, source)
    note_datablock(group, "the shell's material slot is read per face here, not set by Set Material")
    return insert


def point_shell_without_transparent_faces(group, attribute_name, source):
    """Delete the shell faces whose material is blended, before anything is built from them. Returns the node.

    A hull over a *blended* part is not a line: the part lets you see through it and the hull is what you see, so an
    ornament arrives full of the outline's colour. Curren Chan's lace veil is exactly that (`_Alpha0`/`_Alpha1`, the
    materials the viewer itself swaps to an alpha shader), reported as "the veil is still filled in by the outline".
    A cutout material cannot fix it - the surface is not *cut*, it is see-through - so those faces leave the shell
    entirely, which is what "no outline on a transparent material" means.

    The value comes from the same attribute the slot does: `NO_SHELL_SLOT` (-1) cannot be a real slot index, so one
    integer carries both answers and there is nothing extra to keep in step. The step goes in **before** `Flip
    Faces`, on the geometry the shell is built from, and its `Selection` is gated by its own switch so a model can be
    handed on with the shipped behaviour instead.
    """
    delete = group.nodes.get(CUTOUT_MARK + " NoShell")
    flip = next((node for node in group.nodes if node.type == 'FLIP_FACES'), None)
    if delete is None:
        if flip is None:
            return None
        # `Flip Faces`' geometry input is called `Mesh`, not `Geometry` - asking for the latter raises
        # `KeyError: 'bpy_prop_collection[key]: key "Geometry" not found'` on every shell
        incoming = [link for link in flip.inputs[0].links]
        if not incoming:
            return None
        delete = group.nodes.new("GeometryNodeDeleteGeometry")
        delete.name = CUTOUT_MARK + " NoShell"
        delete.label = "outline transparent section fix: no shell on a blended material"
        delete.domain = 'FACE'
        group.links.new(incoming[0].from_socket, delete.inputs["Geometry"])
        group.links.new(delete.outputs[0], flip.inputs[0])
        switch = switch_input(group, NO_SHELL_SWITCH,
                              "1 = leave a blended material (a veil, a sheet) out of the shell, 0 = build a hull "
                              "over it as the shipped group does")
        if switch is not None:
            group.links.new(switch, delete.inputs["Selection"])
        else:
            delete.inputs["Selection"].default_value = True
        delete.location = (flip.location.x - 400.0, flip.location.y)
    compare = group.nodes.get(CUTOUT_MARK + " NoShell Test")
    if compare is None:
        compare = group.nodes.new("FunctionNodeCompare")
        compare.name = CUTOUT_MARK + " NoShell Test"
        compare.label = "-1 means this face's material is transparent"
        compare.data_type = 'INT'
        compare.operation = 'EQUAL'
        compare.inputs["B"].default_value = NO_SHELL_SLOT
        compare.location = (flip.location.x - 600.0, flip.location.y - 60.0)
    for link in list(compare.inputs["A"].links):
        group.links.remove(link)
    group.links.new(source.outputs["Attribute"], compare.inputs["A"])

    # the switch is applied to the *answer*, not to the attribute: -1 x 0 and 5 x 0 are both 0, so scaling the value
    # before the test would delete nothing and the switch would look broken
    gate = group.nodes.get(CUTOUT_MARK + " NoShell Switch")
    if gate is None:
        gate = group.nodes.new("ShaderNodeMath")
        gate.name = CUTOUT_MARK + " NoShell Switch"
        gate.label = "the switch: 0 puts every face back in the shell"
        gate.operation = 'MULTIPLY'
        group_in = next((node for node in group.nodes if node.type == 'GROUP_INPUT'), None)
        switch_item = next((item for item in group.interface.items_tree
                            if item.item_type == 'SOCKET' and item.in_out == 'INPUT'
                            and item.name == NO_SHELL_SWITCH), None)
        if switch_item is not None and group_in is not None:
            group.links.new(group_in.outputs[switch_item.name], gate.inputs[1])
        else:
            gate.inputs[1].default_value = 1.0
        gate.location = (flip.location.x - 380.0, flip.location.y - 60.0)
    for link in list(gate.inputs[0].links):
        group.links.remove(link)
    group.links.new(compare.outputs[0], gate.inputs[0])
    for link in list(delete.inputs["Selection"].links):
        group.links.remove(link)
    group.links.new(gate.outputs[0], delete.inputs["Selection"])
    cutout_note(group, [delete, compare, gate], "a blended material gets no shell at all")
    return delete


def bind_cutout(modifier, template, attribute_name, manifest_id, mesh_obj=None, width_attribute=""):
    """Point ``modifier`` at a copy of ``template`` whose shell reads its slot from ``attribute_name``.

    **One copy per character**, not one per mask: the slot is a field read off a face attribute, so the same copy
    serves every mask and every material, and the object's slot list is the only thing that differs between two
    characters in one scene - which is exactly why the material is reached through that list. The copy is reused by
    name, so a second Shading run does not stack copies or nest their names (measured: taking the modifier's current
    group as the template nested the name one level per run, `Uma Outlines [map] [map] [map]`).
    """
    if template is None or not attribute_name:
        return None
    if static_mechanisms(template):
        # The library builds both mechanisms itself, so nothing is injected - but the modifier still gets its own
        # **copy**, because `contain_outline` retargets every attribute-reading node in the group it is handed and
        # pointing that at the library's own group changes what every other character in the scene draws (a defect
        # this repository has had once already, with the injected wiring). The copy is the whole cost now.
        base = template.name.split(" [")[0]
        name = "%s [cutout]" % base
        copy = None
        for group in bpy.data.node_groups:
            if group.name == name and group.get(ShaderManifest.SOURCE_PROPERTY) == manifest_id:
                copy = group
                break
        if copy is None:
            copy = template.copy()
            copy.name = name
            copy[ShaderManifest.SOURCE_PROPERTY] = manifest_id
        modifier.node_group = copy
        print("%s: the library builds both mechanisms, so the group is copied and nothing is injected" % name)
        return copy
    base = template.name.split(" [")[0]
    name = "%s [cutout]" % base
    copy = None
    for group in bpy.data.node_groups:
        if group.name == name and group.get(ShaderManifest.SOURCE_PROPERTY) == manifest_id:
            copy = group
            break
    if copy is None:
        copy = template.copy()
        copy.name = name
        copy[ShaderManifest.SOURCE_PROPERTY] = manifest_id
    if point_shell_at_attribute(copy, attribute_name) is None:
        print(f"[uma_addon] {base!r} has no Flip Faces feeding a Join Geometry, so there is no shell to point at "
              f"a material slot and the shell is not cut")
        return None
    # the exported outline normal set, if this mesh carries one: a one-link change on the copy, nothing on the
    # library, and nothing at all when the layer is absent or does not measure as a direction set
    direction = point_outline_at_normals(copy, mesh_obj, width_attribute)
    if direction:
        print(f"[uma_addon] {direction}")
        note_datablock(copy, note_text(OUTLINE_NOTE, direction))
    modifier.node_group = copy
    return copy


def is_cutout_copy(name):
    """Whether *name* is one of the per-mask shell material copies.

    Matched with the numeric suffix **optional**, because that is what the copies are actually called: the shell's
    material is `Uma Outline Material.001` in any shaded file, so `outline_cutout_material` builds its copies as
    `Uma Outline Material.001 [bdy1038_26 <0.20]`. The old test here was `name.startswith(CUTOUT_MATERIAL + " [")`,
    which is `"Uma Outline Material ["` - a name no copy has - so `prune_cutout_copies` never removed one of them and a
    changed mask or threshold left the abandoned copies (and their slots) on the mesh for good.
    """
    return re.match(re.escape(CUTOUT_MATERIAL) + r"(\.\d+)? \[", str(name or "")) is not None


def prune_cutout_copies(template_name):
    """Drop per-mask copies nothing points at any more, so re-shading a character does not leave them behind."""
    removed = 0
    for group in [group for group in bpy.data.node_groups if group.name.startswith(template_name + " [")]:
        if group.users == 0:
            bpy.data.node_groups.remove(group)
            removed += 1
    for material in [material for material in bpy.data.materials if is_cutout_copy(material.name)]:
        if material.users == 0:
            bpy.data.materials.remove(material)
            removed += 1
    return removed


def outline_template(manifest, group_name, modifier):
    """The library's own outline group, never a per-mask copy of it.

    A second Shading run finds the modifier already pointing at `Uma Outlines [<map>]`; copying *that* produced
    `Uma Outlines [<map>] [<map>]` and then one more nest per run (measured), so the template is looked up by the
    manifest's own name and its tag, and the modifier's group is only a fallback for a group nobody tagged.
    """
    for group in bpy.data.node_groups:
        if group.name == group_name and group.get(ShaderManifest.SOURCE_PROPERTY) == manifest.get("id"):
            return group
    current = getattr(modifier, "node_group", None)
    if current is not None and " [" not in current.name:
        return current
    return None


def apply_cutout(operator, modifier, mesh_obj, manifest, group_name, outline_material=None, contain_width=True):
    """Cut the shell where the character's own material cuts. Returns a one-line report, or None."""
    if modifier is None or mesh_obj is None or mesh_obj.type != 'MESH':
        return None
    # Said once per run, before anything else can return early: a model exported without the fourth spare UV gets
    # the plain shell, and without this line nothing distinguishes "this file has no set" from "the switch is off".
    absent = outline_direction_absence(mesh_obj)
    if absent:
        audit.note("Outlines", absent)
    pruned = prune_cutout_copies(group_name)
    if pruned:
        print(f"[uma_addon] {pruned} stale cutout cop(ies) removed")
    template = outline_template(manifest, group_name, modifier)
    if template is None:
        return None
    specs = cutout_specs(mesh_obj, manifest)
    # The attribute the shell's width is read from, as the manifest names it - written by `contain_outline`, which only
    # runs when the scene's containment switch is on. Wiring the offset to an attribute nobody writes makes it read
    # (0,0,0): zero displacement *and*, because the drop gate deletes faces below 1e-6, no shell at all - silently,
    # since nothing raises. With containment off, ask for the neutral width instead (the line the model used to get).
    width_attribute = ((manifest.get("outline") or {}).get("width_attribute") or "") if contain_width else ""
    excluded = excluded_faces(mesh_obj)
    shell = outline_material
    if shell is None and static_mechanisms(template):
        # With the mechanisms in the library the group's `Set Material` is fed by the modifier's own `Outline
        # Material` value, so *that* is the material the shell draws with - the per-character copy the containment
        # step made. The node's default is the library's own `Uma Outline Material`, and pointing the shell's faces at
        # a slot wearing it is what put 709 of 709 faces of the face piece on the wrong material.
        shell = modifier_input_value(modifier, "Outline Material")
    if shell is None:
        for node in template.nodes:
            if node.type == 'SET_MATERIAL' and node.inputs["Material"].default_value is not None:
                shell = node.inputs["Material"].default_value
                break
    if shell is None:
        # the group's own interface default, which is where the library keeps the shell's material - the
        # `Set Material` node's socket is linked to it, so its own default is empty
        for item in template.interface.items_tree:
            if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Outline Material":
                shell = getattr(item, "default_value", None)
                break

    if not specs and not excluded:
        # Nothing to cut, but the shell still has to be *drawn* with its own material: the group's `Set Material` does
        # not resolve one in the evaluated result, so the route is the object's own slot and a per-face index - the
        # same one a cut model takes. Measured without it: every face of the shell evaluated to `None` and the
        # outline drew white, which is the state a chibi's export arrives in (no cutoff token, no blended material).
        print(f"[uma_addon] {mesh_obj.name} has no material that says where its surface is cut (no `cutoff_type=3` "
              f"token, no base map on any slot, and no image named after a material) and no blended material either, "
              f"so nothing is cut - the shell takes the plain material")
        if shell is None:
            return None
        # Hers, not the library's: a shared master is one outline colour for every character in the file, and no
        # material of hers for the panel to derive the outline's own two rows from. Scoped to the character, so her
        # body and her face piece share one shell rather than making one each.
        from . import UmaShaderControl                       # local: that module imports this one back
        character_root = UmaShaderControl.root_object(mesh_obj)
        mine = character_shell_material(shell, manifest["id"],
                                        character_root.name if character_root is not None else mesh_obj.name)
        mine = mine or shell
        plain = shell_slot(mesh_obj, mine)
        write_shell_slots(mesh_obj, {}, plain)
        if bind_cutout(modifier, template, SHELL_SLOT_ATTRIBUTE, manifest["id"], mesh_obj, "") is None:
            return None
        # **After** `bind_cutout`, and through a handle re-read from the object: that call repoints the modifier at a
        # `[cutout]` copy of the group, so both the group and the modifier's input storage are new, and a value written
        # through the old handle reads back as the library's default again. Measured: written before, the modifier still
        # answered `rating:shader outlines` while her own copy sat in slot 26.
        fresh = mesh_obj.modifiers.get(modifier.name) or modifier
        set_modifier_material(fresh, mine)
        return "shell material: %s, and no face cut" % mine.name

    # one cutout material per distinct (mask, channel, threshold); several slots sharing a mask share the copy, and
    # each face is pointed at the copy its own material's numbers built
    built, faces_of = {}, {}
    for index, (image, channel, threshold, where) in sorted(specs.items()):
        key = (image.name, channel, round(threshold, 4))
        if key not in built:
            material = outline_cutout_material(shell, image, manifest["id"], channel, threshold)
            if material is None:
                return None
            built[key] = (material, shell_slot(mesh_obj, material))
        faces_of[index] = built[key][1]
    # a blended material gets no shell at all - the attribute's sentinel, which the group copy deletes on
    for index in excluded:
        faces_of[index] = NO_SHELL_SLOT
    plain_slot = shell_slot(mesh_obj, shell)
    marked = mark_cutout_faces(mesh_obj, {index: slot for index, slot in faces_of.items()
                                          if slot != NO_SHELL_SLOT})
    write_shell_slots(mesh_obj, faces_of, plain_slot)
    if bind_cutout(modifier, template, SHELL_SLOT_ATTRIBUTE, manifest["id"], mesh_obj, width_attribute) is None:
        return None
    # With the mechanisms in the library the modifier points at it, and what this model carries is said by the four
    # switches. The width is asked of the *model* rather than the mesh's attribute list: `contain_outline` writes that
    # attribute after this runs, so reading the attribute list here answers "no width" and the shell comes out wider
    # than it should (measured: 8,536 shell vertices against 6,827).
    width_ready = exported_outline_width(mesh_obj)[0] is not None if width_attribute else False
    switched = set_static_switches(modifier,
                                   cut=bool(specs),
                                   blended=bool(excluded),
                                   direction=not absent,
                                   width=bool(width_attribute) and width_ready)
    spent = {}
    for image, channel, threshold, where in specs.values():
        spent[(image.name, channel, threshold)] = spent.get((image.name, channel, threshold), 0) + 1
    described = ", ".join("%s ch%d<%.2f on %d slot(s)" % (image_name, channel, threshold, count)
                          for (image_name, channel, threshold), count in sorted(spent.items()))
    left_out = ("%d blended slot(s) left out of the shell (%s)"
                % (len(excluded), ", ".join(sorted(mesh_obj.material_slots[index].material.name
                                                   for index in excluded
                                                   if mesh_obj.material_slots[index].material is not None)))
                if excluded else "")
    if not described:
        return "shell built with no cut: %s" % left_out
    return ("shell cut where the character's own materials cut: %d face(s) marked on the corner domain and pointed "
            "at their own slot; %s%s"
            % (marked, described, "; " + left_out if left_out else ""))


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
    names = manifest.get("role_materials") or {}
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
    if len(masters) < len(manifest.get("role_materials") or {}):
        notes.append("%r carries %d of the %d materials the manifest names (%s); the sphere is what holds them, so "
                     "a scene whose sphere was deleted shades from what is left"
                     % (collection.name, len(masters), len(manifest.get("role_materials") or {}),
                        ", ".join(sorted(masters))))
    return collection, masters, notes


def ensure_outline_library(blend_file, group_name, material_name, manifest_id):
    """The outline file's shell group *and* the material it paints with, out of **one** append.

    `outline.blend` names the file a manifest's shell comes out of, and since 2.25.0 that is both halves of it: the
    node group *and* the material it paints with. Until then only the group came from that file and the material
    came from the shader's own `blend` - so a manifest naming our outline file still produced upstream's line look,
    measured in `shader_outline_material_check.py`.

    Both halves used to be asked for in two calls (`ensure_node_group`, then a separate `ensure_material`), and an
    append brings dependencies with it: asking for the group `Uma Outlines` drags its own `Uma Outline Material`
    along, so the second call appended a *duplicate* of a material the first had already provided - one copy on the
    shell, one on nothing (measured: `Tools/probe_append_side_effects.py` in the exporter repository, and
    `Tools/probe_outline_material_producer.py` shows the orphan reading `slots=NONE - on no object`). One block
    brings **one** material where two blocks bring two, measured on the same file: `+1 material, +2 node group(s)`.
    Measured end to end on Curren Chan 1038 costume 26: **47 materials before, 46 after**, with the cut still
    marking 24,203 faces and the shell on the same material name.

    The tag is what makes the lookup idempotent: the two libraries name their outline material the same, so asking by
    name would hand back whichever was there first (`library_masters` says the same about the master materials), and
    Blender renames a colliding append to `Uma Outline Material.001`, which is why the search accepts the numeric
    suffix. A file shaded before this existed keeps the two copies it already has: both are found by tag, nothing is
    appended, and the orphan is left alone rather than guessed at.
    """
    def tagged(collection, name):
        for candidate in collection:
            if candidate.get(ShaderManifest.SOURCE_PROPERTY) != manifest_id:
                continue
            if candidate.name == name or candidate.name.startswith(name + "."):
                return candidate
        return None

    group = tagged(bpy.data.node_groups, group_name)
    material = tagged(bpy.data.materials, material_name) if material_name else None
    if group is not None and (material is not None or not material_name):
        return group, material

    before_groups, before_materials = set(bpy.data.node_groups), set(bpy.data.materials)
    with bpy.data.libraries.load(blend_file, link=False) as (data_from, data_to):
        if group is None and group_name in data_from.node_groups:
            data_to.node_groups.append(group_name)
        if material is None and material_name and material_name in data_from.materials:
            data_to.materials.append(material_name)
    for fresh_group in bpy.data.node_groups:
        if fresh_group not in before_groups:
            fresh_group[ShaderManifest.SOURCE_PROPERTY] = manifest_id
    for fresh_material in bpy.data.materials:
        if fresh_material not in before_materials:
            fresh_material[ShaderManifest.SOURCE_PROPERTY] = manifest_id

    if group is None:
        arriving = [item for item in bpy.data.node_groups if item not in before_groups]
        exact = [item for item in arriving if item.name == group_name]
        suffixed = [item for item in arriving if item.name.startswith(group_name + ".")]
        group = (exact or suffixed or arriving or [None])[0]
    if material is None and material_name:
        arriving = [item for item in bpy.data.materials if item not in before_materials]
        exact = [item for item in arriving if item.name == material_name]
        suffixed = [item for item in arriving if item.name.startswith(material_name + ".")]
        material = (exact or suffixed or [None])[0]
    return group, material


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


def unsupported_class(manifest, context):
    """`(model class, classes the manifest supports)` when this shader cannot shade this model, else `None`.

    A manifest declares what it was built for (`uma_types`, absent meaning `("full-size",)`), and the classes are not
    interchangeable: a mini's export carries `_diff` textures and none of the `_ctrl`/`_base`/`_shad_c`/`_emi` maps the
    shader reads, so the run does not fail - it produces nonsense. Both the button's `poll` and the run itself ask here,
    because a poll a keymap or a script can step around is not the whole answer.
    """
    model = ModelInfo.model_class(context)
    declared = ShaderManifest.supports(manifest)
    if model in declared:
        return None
    return model, declared


def unsupported_message(manifest, model, declared):
    """What to say when a shader meets the wrong class of model: two sentences, no measurements."""
    name = (manifest or {}).get("id") or "this shader"
    supported = " and ".join(declared) if declared else "no"
    if model == "mini":
        return ("%s shades %s models, and this is a mini: a mini's export has none of the maps the shader is built "
                "from, so shading it produces nonsense rather than failing. Its line comes from Outlines, and Fix mini "
                "gives it its face" % (name, supported))
    return ("%s shades %s models only, and this is a full-size one. Choose a shader that supports it in the Shading "
            "panel" % (name, supported))


class ApplyShader(bpy.types.Operator):
    '''Apply uma shader to the model'''
    bl_idname = "uma.apply_shader"
    bl_label = "Shading"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        if not (context.active_object and context.active_object.type == 'MESH'
                and len(context.selected_objects) == 1):
            return False
        manifest, _problems = ShaderManifest.active(context)
        refused = unsupported_class(manifest, context)
        if refused is not None:
            # A greyed-out button says nothing about why, and this refusal is a fact about the model rather than a
            # state the user can leave; the message is what makes it actionable.
            cls.poll_message_set(unsupported_message(manifest, *refused))
            return False
        return True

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
        # The same refusal the button's poll makes, reached by a keymap, a script or a re-run of a macro: a poll is a
        # UI state, and the run is what must not happen.
        refused = unsupported_class(manifest, context)
        if refused is not None:
            audit.check("Shading", "the shader supports this model's class", False,
                        "%s against %s" % (refused[0], list(refused[1])))
            self.report({'ERROR'}, unsupported_message(manifest, *refused))
            return {'CANCELLED'}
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
        source_nodes = manifest.get("model_map_nodes") or []
        recipes = ShaderManifest.maps_by_part(manifest)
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
        # A mini's cheek, brows and mouth are the same kind of overlay as the decals above, and only one of them says
        # so: the cheek carries `blend=multiply`, while the brows and mouth carry no token at all and so reached
        # neither route - they kept mmd's material while the face around them was shaded. They are named here because a
        # mini's parts are the fixed set `Fix mini` names, and because a *part rule* for them was measured as the wrong
        # instrument: it routes them to a body shader, which drops the sheet's alpha and paints the area it should
        # leave clear (2,717 near-black pixels over the right brow of 1062/00).
        if ModelInfo.model_class(context) == "mini":
            before = len(decal)
            for mesh in character_meshes:
                for slot in mesh.material_slots:
                    if slot.material is None:
                        continue
                    bare = base_material_name(slot.material.name)
                    if any(token in bare.lower() for token in MINI_OVERLAY_TOKENS):
                        decal.add(bare)
            if len(decal) > before:
                steps and steps.note("a mini's %d overlay sheet(s) treated as decals" % (len(decal) - before))
        # A slot is shaded only when a `parts` rule claims it, which is upstream's if/elif chain kept as data. What that
        # chain did in silence - leave the slot exactly as the model shipped it - is collected here instead, because a
        # part that looks untouched is otherwise indistinguishable from a shader that did nothing.
        touched, unmatched_parts = [], []
        for mesh in character_meshes:
            for slot in mesh.material_slots:
                material = slot.material
                if material is None or is_decal(material.name):
                    continue
                if part_rule(manifest, material.name) is None:
                    unmatched_parts.append(material.name)
                    continue
                touched.append((mesh, slot))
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
                role = rule.get("role")
                uma_shader = masters.get(role)
                if uma_shader is None:
                    problem = ("%s: the %s library carries no %r material (%s); that slot is left as it was"
                               % (old_mat.name, manifest["blend"], role,
                                  (manifest.get("role_materials") or {}).get(role)))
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
                # How this material is drawn - blended or dithered, culled or not - read *before* the copy replaces it,
                # because the copy comes from the library master and would bring the master's answer instead. See
                # PRESENTATION_FIELDS: this is the difference between a pair of glasses and an alpha-hashed pair.
                old_presentation = presentation_of(old_mat)
                reused = old_mat.get(ShaderManifest.SOURCE_PROPERTY) == manifest["id"]
                if reused:
                    # Nothing to carry: this material is a copy this add-on made on an earlier run, so the fields it
                    # has now are the ones that run left - there is no original left to read them from. Files shaded
                    # before 2.36.1 keep whatever that run gave them until the model is re-imported.
                    new_mat = old_mat
                else:
                    new_mat = uma_shader.copy()
                    carry_presentation(new_mat, old_presentation)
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
                for spec in manifest.get("bodypart_sockets") or []:
                    if spec.get("bodypart") == part_type:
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
                                    (manifest.get("role_materials") or {}).get("decal"), decal_report["bound"]))
        for note in decal_report["notes"]:
            print(f"[uma_addon] {note}")

        # The mini's own face step. A Shading pass replaces each face material with a copy of the library master, and
        # the `MiniUma Face Selector` classifier `Fix mini` appends lives *inside* that material - so the classifier
        # left with it and the eyes, mouth and brows sampled the skin disc again. Re-added onto the copies, which is a
        # different wiring from `addfaceselector`'s (see `restore_face_selector`).
        if ModelInfo.model_class(context) == "mini":
            from . import AddonOperators as mini_operators
            try:
                wired = mini_operators.restore_face_selector(character_meshes)
            except Exception as error:                        # noqa: BLE001 - never take the run down over this
                wired = 0
                print(f"[uma_addon] the mini face selector could not be restored ({error})")
            if wired:
                steps and steps.note("mini face selector: restored on %d shaded material(s)" % wired)
                print(f"[uma_addon] mini face selector: restored on {wired} shaded material(s)")
            else:
                steps and steps.note("mini face selector: no shaded face material needed one")
            if steps:
                steps.mark("the mini face selector")

        # Rain and dirt are gone from the libraries and the manifests as of 2.36.0 (see OLD_WEATHER_NODES above),
        # but a file shaded by an earlier build still carries what those passes built. Every run repairs it.
        old_weather = drop_old_weather(character_meshes, character_root or _uppermost_parent(obj))
        if old_weather["nodes"] or old_weather["groups"] or old_weather["properties"]:
            steps and steps.note("rain/dirt wiring from an earlier build removed: %d node(s), %d group(s), "
                                 "%d knob(s)" % (old_weather["nodes"], old_weather["groups"],
                                                 old_weather["properties"]))

        # **A copy made for another shader is still hers, and this run has to take it over.** A run visits only the
        # parts its own manifest has a rule for, so re-shading a character with a different shader left the rest
        # wearing the previous one: measured on 1001/00, a `rating:shader` run after a Looper one left **15** Looper
        # copies in slots, and the panel reported "she also wears 1 other shader(s)" while deriving its rows from a
        # material set spanning both. A character wears one shader, so a leftover takes this run's default look. Its
        # presentation and its pmx comment come across first, because the copy is made from the library master.
        converted = 0
        default_master = takeover_master(masters)
        if default_master is not None:
            # One replacement per *original*, so slots that shared a material still share one - a copy per slot took
            # this character from 36 materials to 66 on the first attempt.
            replacements = {}
            for mesh in character_meshes:
                for slot in mesh.material_slots:
                    material = slot.material
                    if material is None or material is default_master:
                        continue
                    source = material.get(ShaderManifest.SOURCE_PROPERTY)
                    if source is None or source == manifest["id"]:
                        continue              # not ours, or already this run's - nothing to take over
                    if material.name in replacements:
                        slot.material = replacements[material.name]
                        continue
                    # **The role it played, not `default`.** Demoting every leftover to the default look lost the role,
                    # and the next run of the *other* shader then had no eye or decal copy to address - measured, Looper
                    # went from 28 rows to 26 after one rating run and stayed there.
                    old_role = material.get(ShaderManifest.ROLE_PROPERTY) or "default"
                    template = masters.get(old_role) or default_master
                    old_presentation = presentation_of(material)
                    old_comment = getattr(getattr(material, "mmd_material", None), "comment", "") or ""
                    old_users = material.users
                    old_name = material.name
                    replacement = template.copy()
                    carry_presentation(replacement, old_presentation)
                    replacement[ShaderManifest.SOURCE_PROPERTY] = manifest["id"]
                    # The role goes on **as it was**, even when this shader has no master for it: `rating-1.2.0`
                    # states no `decal` role, and demoting those copies to `default` lost the identity for good - the
                    # next Looper run had nothing to recognise, and Looper went from 28 rows to 26 permanently
                    # (measured: `uma_shader_decal_opacity` and `uma_shader_decal_tint` never came back).
                    replacement[ShaderManifest.ROLE_PROPERTY] = old_role
                    replacement.name = base_material_name(old_name)
                    if old_comment:
                        try:
                            replacement.mmd_material.comment = old_comment
                        except AttributeError:
                            pass
                    slot.material = replacement
                    replacements[material.name] = replacement
                    if old_users <= 1:
                        bpy.data.materials.remove(material)
                    converted += 1
        if converted:
            steps and steps.note("%d material copy(ies) left by another shader re-shaded into %s"
                                 % (converted, manifest["id"]))

        # **Every** material says what it is, not only the ones this run shapes. A part carries its part id
        # (`[face]`, `[hair]`), a decal carries `[decal]`, and anything the manifest has no rule for - the sub-parts
        # of a decal, a material on a part this add-on does not shade - carries `[stock]`. Without this, a list of
        # thirty stock names left the decals and the untouched ones indistinguishable from the shaded ones, which is
        # what makes such a list unnavigable.
        # Idempotent: our own suffix is stripped before it is added, so a third run cannot read `mtl_x [stock] [stock]`.
        renamed = 0
        for mesh in character_meshes:
            for slot in mesh.material_slots:
                material = slot.material
                if material is None or is_decal(material.name):
                    continue
                # The shell's own material is a slot on this mesh too (`shell_slot` appends it), and no part rule
                # matches it - so without this it became `Uma Outline Material.001 [stock]` on the next Shading run
                # (measured). That breaks the name the outline docs and the library gate assume, and it puts a bracket
                # on the one material whose bracket is supposed to mean "this mask": the cutout copies carry their
                # mask there, and `material_identity` reads that bracket as an axis.
                if material.name.startswith(SHELL_MATERIAL_PREFIX) or is_cutout_copy(material.name):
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

        # The outline shell used to be built right here, as a side effect of shading. It is `uma.apply_outlines` now
        # (see `wire_outline_shell`): shading touches materials only, and the panel's combined button runs the two in
        # order for anyone who wants one click.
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

        # Slots whose materials came out **identical** now share one of them. The copy loop above makes one material
        # per pmx slot, and a character whose slots repeat pads the file with copies that draw the same pixels
        # (measured on Curren Chan 1038/26: 44 materials over 38 slots are 29 signatures, so 15 could go).
        #
        # It runs **last**, and that is a measurement rather than a preference: placed just after the `[stock]`
        # naming and *before* the advanced-morph step, which blends the decal materials and gives them no shadow,
        # copies declined for a differing presentation become identical two statements later, and a second Shading
        # run then merges three more (29 materials -> 26, 23 slots -> 20). A
        # re-run over a saved file is the normal way this add-on is used, so the pass has to see the state the file
        # ends up in. Drivers are part of the identity for the same reason: a per-copy driver keeps its copy.
        share = bool(getattr(getattr(context.scene, "uma_scene", None), SHARE_SWITCH, True))
        if share:
            include_blended = bool(getattr(getattr(context.scene, "uma_scene", None),
                                           "share_blended_materials", False))
            share_report = share_identical_materials(character_meshes, include_blended=include_blended)
            for note in share_report["notes"]:
                print(f"[uma_addon] {note}")
            if share_report["merged"]:
                line = ("%d slot(s) shared one material: %d -> %d on the slot lists, %d material(s) removed, "
                        "%d face(s) repointed" % (share_report["merged"], share_report["slots_before"],
                                                  share_report["slots_after"], share_report["removed"],
                                                  share_report["faces_moved"]))
                print(f"[uma_addon] {line}")
                steps and steps.note(line)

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


        # Scoped to this character's meshes: `apply_face_normals(context)` resolves its targets from the whole
        # scene, which split another model's face and left a chibi with no `_face0` name for `Fix mini` to find.
        if bool(getattr(getattr(context.scene, "uma_scene", None), "face_normals", False)) \
                and apply_face_normals is not None:
            try:
                face_report = apply_face_normals(context, character_meshes)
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

        # Slots no part rule claimed are not a fault - a model carries materials a shader has nothing to say about, and
        # Looper leaving the tears alone is normal - so this is a note rather than a warning: the list is what to compare
        # `match` against when a part looks untouched.
        if unmatched_parts:
            steps and steps.note("%d slot(s) matched no 'bodyparts' rule and were left as they were: %s"
                                 % (len(unmatched_parts), ", ".join(sorted(set(unmatched_parts))[:8])))
            print("[uma_addon] shading: %d slot(s) matched no 'bodyparts' rule - %s"
                  % (len(unmatched_parts), ", ".join(sorted(set(unmatched_parts))[:8])))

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


class ApplyOutlines(bpy.types.Operator):
    """Build or update the outline shell on the selected model: a displaced, flipped copy of the mesh, drawn with the
    outline's own materials.

    A mini gets a `Solidify` shell of its own instead, built per part: its export carries no `UMA_OutlineWidth` and no
    `UV4` normal set for the geometry group to read. The cutout finds the model's own cut holes by sampling the
    *shaded* material's base map, so shade first; a re-run adopts a shell that is already there and re-wires what is
    missing.
    """

    bl_idname = "uma.apply_outlines"
    bl_label = "Outlines"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return context.active_object is not None and context.active_object.type == 'MESH'

    def build_mini(self, context):
        """The chibi half: `Fix mini`'s own shell builder, so both routes produce the same object."""
        from . import AddonOperators as mini
        meshes = ModelInfo.model_meshes(ModelInfo.model_object(context))
        missing = mini.mini_parts_missing(meshes)
        if missing:
            self.report({'ERROR'}, "This mini is one object wearing every material, so nothing is named %s: the "
                                   "shell would be drawn inside its own face. Run \"Fix mini umamusume model\" "
                                   "first, then this" % ", ".join(missing))
            return {'CANCELLED'}
        outlined, sealed = mini.outline_mini(context, meshes, self)
        if not outlined:
            self.report({'WARNING'}, "no part of the mini took a shell, see the console")
            return {'CANCELLED'}
        audit.log("Outlines", "mini: %d part(s), face sealed %s", outlined, sealed)
        self.report({'INFO'}, "Chibi outline built on %d part(s)%s"
                    % (outlined - (1 if sealed else 0), ", with the face sealed" if sealed else ""))
        return {'FINISHED'}

    def execute(self, context: bpy.types.Context):
        # The class is decided and logged before the manifest is read: a mini's shell comes from this add-on rather
        # than from a shader library, so it must not be refused for want of a manifest that says nothing about it.
        print("[uma_addon] outlines: %s" % ModelInfo.describe_mini(context))
        if ModelInfo.is_mini_model(context):
            return self.build_mini(context)

        manifest, problems = ShaderManifest.active(context)
        if manifest is None:
            self.report({'ERROR'}, "no shader manifest: %s" % "; ".join(problems or ["unknown reason"]))
            return {'CANCELLED'}
        blend_file = ShaderManifest.blend_path(manifest["blend"])
        if not os.path.exists(blend_file):
            self.report({'ERROR'}, f"{blend_file} not found")
            return {'CANCELLED'}

        # The scene's own switch, for the same reason the shading run used to read it: an operator property has nowhere
        # to be seen until the operator has run, and this is a scene-level choice about the file, not a per-press one.
        contain = bool(getattr(getattr(context.scene, "uma_scene", None), "fix_outlines", False))
        collection, masters, notes = ensure_library(manifest, blend_file, context)
        for note in notes or []:
            print(f"[uma_addon] {note}")

        objects = shell_objects(context, [obj for obj in context.selected_objects if obj.type == 'MESH']
                                or [context.active_object])
        if len(objects) > 1:
            print("[uma_addon] the shell goes on %d piece(s): %s"
                  % (len(objects), ", ".join(obj.name for obj in objects)))
        steps = _steps("Outlines")
        if steps:
            steps.plan(("read the outline library", 1.0),
                       ("the outline shell", 1.0),
                       ("the cutout, width and material", 1.0))
        done = []
        for obj in objects:
            report = wire_outline_shell(self, obj, blend_file, manifest, masters or {}, steps=steps, contain=contain)
            if report:
                done.append(report)
        if steps:
            steps.finish()
        if not done:
            self.report({'WARNING'}, "%s names no outline shell, so there was nothing to build" % manifest.get("id"))
            return {'CANCELLED'}
        for line in done:
            print(f"[uma_addon] {line}")
        # A file saved with the viewport shell switched off has to keep it off when the shell is rebuilt: the property
        # is the user's choice about *this scene*, and a rebuild used to be able to quietly bring the cost back.
        scene_props = getattr(context.scene, "uma_scene", None)
        if scene_props is not None:
            visible = bool(getattr(scene_props, "outline_in_viewport", True))
            print("[uma_addon] outline shell in the viewport: %s (%d modifier(s))"
                  % ("on" if visible else "off", set_outline_viewport(visible)))
        # A file that ran only `Outlines` has no character rows yet, and the panel seeds them from its own draw
        # (`UmaShaderControl.seed_character_rows`), so there is nothing to create from here - the settings live on
        # each character's root empty now, not on the shader's sun.
        audit.log("Outlines", "%d object(s): %s", len(done), " | ".join(done)[:400])
        self.report({'INFO'}, "Outline shell built on %d object(s)" % len(done))
        return {'FINISHED'}


class ApplyShadingWithOutlines(bpy.types.Operator):
    """Shade the selected model, then build its outline shell.

    The order is forced - the cutout samples the shaded material's base map - and either half stays available on its
    own as `Shading` or `Outlines`.
    """

    bl_idname = "uma.apply_shading_with_outlines"
    bl_label = "Shading + Outlines"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return ApplyShader.poll(context)

    def execute(self, context: bpy.types.Context):
        shading = bpy.ops.uma.apply_shader()
        if 'FINISHED' not in shading:
            return shading or {'CANCELLED'}
        return bpy.ops.uma.apply_outlines()











