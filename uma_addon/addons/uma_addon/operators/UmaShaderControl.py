"""One control for every uma's shading: global settings on the sun empty, per-uma overrides on each root empty.

Why it exists
-------------
The Uma Shader ignores scene lighting: its brightness comes from the `* Intensity` inputs of the `Uma Shader`
node group, and `Shading` makes **one material copy per shader-able slot** (docs/RIGIFY_CHAINS_HANDOFF.md 9as.2).
So a scene with four characters and eight copies each has thirty-two places where "Diffuse Intensity" lives, and
matching them by hand is what this replaces.

How it works
------------
Every setting is a driver on the socket of every copy, resolving **override -> global**:

    nodes["Group"].inputs[i].default_value   <-   local if local >= 0 else glob

* the **global** value is an ID property on the `Uma Sun [DO NOT DELETE]` empty the shader library brings in;
* the **override** is the same property on the character's own root empty (the empty mmd_tools makes for the
  model, named after it), and `-1` means *inherit the global*. A sentinel rather than a switch per character,
  because it lets one character differ in one setting and follow in the rest.

Measured, not assumed (`shader_driver_eval_check.py`, `shader_control_check.py`, `shader_colour_driver_check.py`):

* a driver on a shader group's input socket follows the property it points at - 0.5 -> 0.5, 2.0 -> 2.0;
* so does the `local if local >= 0 else glob` expression, in both directions (inherit 0.7, override 1.4, and the
  global moving under an override leaves it at 1.4);
* **a colour socket takes four drivers, one per channel.** `driver_add` on the 4-float path returns four curves,
  and a single driver whose variable is the whole array reads `[0, 0, 0, 0]` - so colours are driven channel by
  channel and there is no cheaper route;
* a full set is 36 drivers per copy (12 numeric + 6 colours x 4), 252 on a seven-copy model, created in 0.039 s,
  and a frame change costs 0.0008 s with them against 0.0005 s without. It is cheap enough that there is no
  reason to make it an option;
* `id_properties_ui` gives a plain ID property a minimum, a soft range, a description and, for the colours, the
  `COLOR` subtype - so the values read as sliders and swatches in Blender's own Custom Properties panel too.

What is *not* controlled, on purpose: the five texture inputs and the two per-part toggles (`Toggle If Face`,
`Emmission Toggle`). Those say *what a part is*, and `Shading` sets them per material.

Where the settings come from
----------------------------
The list of settings is **the shader's own interface**, so it is not in this file any more: it is the `settings`
table of the shader's manifest (`operators/shaders/<id>.json`, read by `operators/ShaderManifest.py`), which also
names the sun empty and the groups a shader material is recognised by. `TAG` names the version of this file, so a
report can be told apart from one a stale copy produced. Everything *else* here - the drivers, the override
sentinel, the verification, the reorder - is name-driven and did not change.

A note on the earlier "drivers do not work here" measurement
------------------------------------------------------------
`shader_driver_check.py` and `shader_socket_driver_check.py` found every route invalid, including a driver on a
plain Material custom property. That was the harness, not Blender: a Python write to a custom property does not
tag the datablock, so the dependency graph never re-evaluated the drivers and each kept whatever value it had the
first time. `shader_driver_eval_check.py` shows all five routes working once the source is tagged. The same trap
is why `_settle()` below tags before it verifies, and why `verify()` exists at all.
"""

import bpy
from bpy.props import BoolProperty, IntProperty, StringProperty
from bpy.types import Menu, Operator

from . import ShaderManifest

# The world-light patch and the sun aiming (operators/WorldLight.py). Optional in the same way the control is: the
# panel and the drivers still work without it, they just cannot soften the world-light option or aim the sun.
try:
    from . import WorldLight
except ImportError:  # pragma: no cover - only when that file is deleted
    WorldLight = None

#: The tag reported by the operators and printed when drivers are hooked up, so a report can be told apart from
#: one produced by a stale copy of this file (the same convention RigifyChains uses with its build tag). `look-2`
#: stopped this file owning the settings table, `look-3` made the table follow the shader the *scene* chooses, and
#: `look-4` made each material copy remember its own shader, so a scene can wear two at once. **`look-5` is the
#: 2.26 line**: a copy's own `group_hints` decide which group node is its shader (`shader_nodes` used to ask the
#: *scene's*, so a character wearing a shader whose group is named differently was invisible to the control), the
#: outline's material follows `outline.blend` like its group always did, and `Shading` guarantees the mode it found
#: - so a panel or a run that still says `look-4` is running the code from before any of that.
TAG = "look-5"

# --- the shader's own names, from its manifest ----------------------------------------------------------
#
# `SUN_NAME`, `GROUP_HINTS`, `LIBRARY_MATERIALS` and the settings table were literals in this file. The table is not
# really *our* data: it is the shader's interface - its socket names, in its order, with the defaults and ranges the
# panel shows - so a shader with one socket more than ours meant editing this file as well. It comes from
# `operators/shaders/<id>.json` (`operators/ShaderManifest.py`), and since a scene can now choose its shader the
# names below are **rebound** rather than constants: `use_table(context)` points them at one shader's manifest and
# is called at every entry point (see its own docstring for why that is the design and what it costs).

MANIFEST = None
MANIFEST_PROBLEMS = []
TABLE_ID = ""
SETTINGS = ()
SETTING_BY_KEY = {}
SETTING_BY_INPUT = {}
KEYS = ()
SECTION_ORDER = ()
NUMERIC_KEYS = ()
COLOUR_KEYS = ()
SUN_NAME = "Uma Sun"
GROUP_HINTS = ()
LIBRARY_MATERIALS = ()
LIBRARY_COLLECTION_HINT = ""

#: The value that means "inherit the global setting". Anything below zero is inherit.
INHERIT = -1.0


def table_for(manifest):
    """Everything the rest of this file reads out of one manifest, in one place.

    * `settings`, `by_key` and `by_input`: the table itself. `key` is the ID property name on the sun and root
      empties (so a driver's data path is `'["uma_shader_x"]'`), `input` is the socket on the shader group, and the
      two are deliberately similar rather than identical: the socket names are upstream's and must match it exactly,
      the property names are ours and must stay stable, since they are written into drivers that live in the .blend.
      `section` is the shader's own grouping - it follows its interface order exactly, so a row is where the shader
      puts it, and this order is also the order the properties are created in, which is the order Blender's Custom
      Properties list shows them in (measured: an ID property group keeps its insertion order, and `hook()`
      re-orders a file saved by an earlier build).
    * `keys`/`sections`/`numeric`/`colours`: the derived views the panel and the operators use.
    * `sun`: the empty the shader library brings in, and the object the global settings live on.
    * `group_hints`: a group node whose node tree name contains one of these is a shader the control drives. The eye
      half is defensive: measured, the shipped `Uma Eyes` material carries **no group node at all** (18 nodes of
      Mix, Math and Image Texture), so an eye copy is not driven by this control and never will be - its look is its
      own emission setup. The hint stays for files that do have such a group, and the control is driven by the
      socket names a group actually offers rather than by which group it is.
    * `library_materials` and `collection_hint`: the shader library's own materials and the collection its helper
      objects live in. `Shading` appends an "Icosphere of Materials" collection whose sphere carries the library's
      master materials as slots - a mesh with a material that has a `Uma Shader` group node, i.e. exactly what a
      character looks like from the outside. It is not one: it has no textures, no root empty of its own and nothing
      to override, and counting it as a character gave it a set of drivers and made it the seed for the global look
      (measured: 288 drivers where 252 were expected, and the global seeded from the master material's own
      defaults).
    """
    manifest = manifest or {}
    settings = tuple(manifest.get("settings") or ())
    materials = manifest.get("materials") or {}
    return {
        "id": manifest.get("id") or "",
        "settings": settings,
        "by_key": {row["key"]: row for row in settings},
        # a row either names a socket on the copy's shader group (`input`) or a node *inside* the copy (`target`), so
        # this index is built from the rows that do have an `input` rather than from all of them
        "by_input": {row["input"]: row for row in settings if row.get("input")},
        "keys": tuple(row["key"] for row in settings),
        "sections": tuple(dict.fromkeys(row["section"] for row in settings)),
        "numeric": tuple(row["key"] for row in settings if row.get("kind") == "number"),
        "colours": tuple(row["key"] for row in settings if row.get("kind") == "colour"),
        "sun": manifest.get("sun") or "Uma Sun",
        "group_hints": tuple(manifest.get("group_hints") or ()),
        "library_materials": tuple(materials.values()),
        "collection_hint": manifest.get("collection") or "",
    }


def use_table(context=None, manifest=None):
    """Point every name above at one shader's table, and return `(manifest, problems)`.

    The names are module globals because about twenty functions read them, and a scene can choose its shader, so
    they are *rebound* at the entry points instead of being constants of the default shader. The rule that makes
    that safe: **every public entry point starts with this call** - `hook`, `verify`, `bake`, `status`,
    `draw_shading_control`, `sun_object` (which is asked which sun a scene's settings live on, i.e. which shader the
    scene chose) and the operators that call them. A stale table would be silent rather than loud, which is why the
    id is kept in `TABLE_ID`, reported by `describe()`, and written onto the sun by `hook()` so the panel can say
    when the drivers in a file were made for a different shader than the one now selected.

    `manifest` points the table at one shader explicitly instead of asking the scene, which is what a *material
    copy* needs: every copy remembers the shader it was made from, so `hook`, `verify` and `bake` switch the table
    per copy - one scene can wear two shaders, each with its own table and its own host empty.
    """
    global MANIFEST, MANIFEST_PROBLEMS, TABLE_ID
    global SETTINGS, SETTING_BY_KEY, SETTING_BY_INPUT, KEYS, SECTION_ORDER, NUMERIC_KEYS, COLOUR_KEYS
    global SUN_NAME, GROUP_HINTS, LIBRARY_MATERIALS, LIBRARY_COLLECTION_HINT
    if manifest is None:
        MANIFEST, MANIFEST_PROBLEMS = ShaderManifest.active(context)
    else:
        MANIFEST = manifest
        MANIFEST_PROBLEMS = ShaderManifest.load((manifest or {}).get("id"))[1]
    table = table_for(MANIFEST)
    TABLE_ID = table["id"]
    SETTINGS = table["settings"]
    SETTING_BY_KEY = table["by_key"]
    SETTING_BY_INPUT = table["by_input"]
    KEYS = table["keys"]
    SECTION_ORDER = table["sections"]
    NUMERIC_KEYS = table["numeric"]
    COLOUR_KEYS = table["colours"]
    SUN_NAME = table["sun"]
    GROUP_HINTS = table["group_hints"]
    LIBRARY_MATERIALS = table["library_materials"]
    LIBRARY_COLLECTION_HINT = table["collection_hint"]
    return MANIFEST, MANIFEST_PROBLEMS


def describe():
    """One line naming the shader a run used, for a report: an id and how many settings it drives."""
    return "%s (%d setting(s))" % (TABLE_ID or "no manifest", len(SETTINGS))


# The default shader's table, so the names exist for everything defined below (a default argument like
# `keys=KEYS` is bound when the function is defined, which is why those two take `None` and read the global).
use_table()


def section_keys(section):
    """The settings in one section, in the shader's order."""
    return tuple(setting["key"] for setting in SETTINGS if setting["section"] == section)


# --- what is in the scene ------------------------------------------------------------------------------

def library_collection(context=None, shader_id=None):
    """The library collection of one shader, when the scene holds it.

    Both shader files name their collection the same ("Icosphere of Materials Collection"), so a scene that shaded
    with one shader and then with another holds two of them, each with its own sphere and its own `Uma Sun`. The tag
    `Shading` writes with the append (`ShaderManifest.SOURCE_PROPERTY`) is what tells them apart; a collection with
    no tag is from a build before that property existed, which could only have been the default shader's. `shader_id`
    defaults to the shader the table is currently pointed at.
    """
    hint = LIBRARY_COLLECTION_HINT or "Icosphere"
    wanted = shader_id or TABLE_ID or ShaderManifest.DEFAULT_ID
    for collection in bpy.data.collections:
        if hint in collection.name and collection.get(ShaderManifest.SOURCE_PROPERTY) == wanted:
            return collection
    if wanted == TABLE_ID or shader_id is None:
        return next((collection for collection in bpy.data.collections if hint in collection.name), None)
    return None


def _find_sun(collection=None):
    """The sun empty, from a given collection first, then by name, then by prefix.

    The name carries a suffix a user could have edited, and a renamed object is still the sun.
    """
    if collection is not None:
        sun = next((obj for obj in collection.all_objects
                    if obj.type == 'EMPTY' and obj.name.startswith("Uma Sun")), None)
        if sun is not None:
            return sun
    sun = bpy.data.objects.get(SUN_NAME)
    if sun is None:
        sun = next((obj for obj in bpy.data.objects
                    if obj.type == 'EMPTY' and obj.name.startswith("Uma Sun")), None)
    return sun


def sun_object(context=None):
    """The empty the global settings live on: the shader library's own sun, or None if shading has not run.

    Asking for the sun is asking *which shader this scene is set to* - each library brings its own - so this is also
    where the table is pointed at that shader's manifest (`use_table`), which makes the panel, the hook-up and the
    verification all agree with the scene's choice. A *character* can wear a different shader from the scene's
    choice, and then her driver reads *her* shader's sun instead: see `shader_host` and `shader_of`.
    """
    use_table(context)
    return _find_sun(library_collection(context))


def master_material(manifest, role, context=None):
    """One shader's own master material from its library collection, or None when that library is not in the scene.

    The sphere the library collection carries holds them as slots, and a second library's arrive renamed
    (`Uma Shader.001`), so the match allows Blender's numeric suffix.
    """
    collection = library_collection(context, (manifest or {}).get("id"))
    name = ((manifest or {}).get("materials") or {}).get(role)
    if collection is None or not name:
        return None
    for obj in collection.all_objects:
        for slot in obj.material_slots:
            material = slot.material
            if material is not None and (material.name == name or material.name.startswith(name + ".")):
                return material
    return None


def _group_tree(material):
    """The shader group a material drives, as the node group datablock itself - one per library."""
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return None
    node = next((entry for entry in tree.nodes
                 if entry.bl_idname == "ShaderNodeGroup" and entry.node_tree is not None), None)
    return node.node_tree if node is not None else None


def shader_of(material, context=None):
    """Which shader a material copy was made from - so a character can wear a different one from the scene's choice.

    Two ways of knowing, in order. The tag `Shading` writes onto every copy is the direct answer. A copy made before
    that tag existed has none, and is matched by the *node group datablock* it drives: node groups are shared, not
    copied, so a material copied from one library still points at that library's own `Uma Shader` group, which is
    what `master_material` looks up per shader. With neither answer, the scene's own choice stands - which is what
    the control did before a material could be asked at all.
    """
    if material is None:
        return MANIFEST
    shaders = ShaderManifest.available()
    source = material.get(ShaderManifest.SOURCE_PROPERTY)
    if source and source in shaders:
        return shaders[source]
    tree = _group_tree(material)
    if tree is not None:
        for manifest in shaders.values():
            master = master_material(manifest, "default", context)
            if master is not None and _group_tree(master) is tree:
                return manifest
    return MANIFEST


#: Shader ids already told about a library with no host of its own, so it is said once.
_REPORTED_MISSING_HOSTS = set()


def shader_host(context, manifest):
    """The empty one shader's *global* values live on: the sun inside that shader's own library collection.

    Every library brings one, and a driver variable can only read an Object, so the sun is where a shader's global
    values have to live. With one shader in a scene this is the sun `sun_object()` finds; with two it is what keeps
    their values apart - a 0.2.4-shaded character and a 0.2.6-shaded one can then hold different values for the same
    setting, which is impossible when everything is driven from the selected shader's sun.
    """
    host = _find_sun(library_collection(context, (manifest or {}).get("id")))
    if host is not None:
        return host
    # Borrowing another shader's host is not a fallback worth having in silence: the values then live on an object
    # that belongs to a different library, they are edited by whichever panel is looking at that sun, and a file that
    # has not got the other library at all resolves every setting to its default. Said once per shader.
    name = (manifest or {}).get("id") or "?"
    if name not in _REPORTED_MISSING_HOSTS:
        _REPORTED_MISSING_HOSTS.add(name)
        named = (manifest or {}).get("sun") or SUN_NAME
        borrowed = _find_sun()
        print("[uma_addon] %s names no %r in its own library, so its global values have no home of their own%s"
              % (name, named,
                 "; the scene's %r is standing in" % borrowed.name if borrowed is not None
                 else "; every setting of it resolves to its manifest default"))
    return _find_sun()


def shaders_in_use(context, materials=None):
    """`{shader id: manifest}` for the shaders the scene's material copies were actually made from, in order.

    The scene's own choice first, then the rest by id, which is the order the panel draws its blocks in. Built from
    the copies rather than from the folder, so a shader nobody is wearing takes no panel space (the user's choice),
    and a copy from an older build still resolves through `shader_of`'s fallback.
    """
    if materials is None:
        materials = []
        for _root, _objects, copies in all_characters(context):
            materials.extend(copies)
    found = {}
    for material in materials:
        manifest = shader_of(material, context)
        found[(manifest or {}).get("id") or ""] = manifest
    chosen = (MANIFEST or {}).get("id") or ""
    order = ([chosen] if chosen in found else []) + sorted(key for key in found if key != chosen)
    if not order:
        order = [chosen]
    return {key: found.get(key, MANIFEST) for key in order}


def root_object(obj):
    """The object that stands for one character: the top of `obj`'s parent chain, or `obj` itself.

    mmd_tools imports a model as a root empty (named after the model) with the armature and the mesh under it,
    which is the host the per-uma overrides want - one per character, and the same one for every part of it.
    """
    if obj is None:
        return None
    top = obj
    seen = set()
    while top.parent is not None and top.parent.name not in seen:
        seen.add(top.name)
        top = top.parent
    return top


def _hint_matches(tree_name, hints):
    """Whether a group's node tree is a shader this control drives: named exactly, or named with a Blender suffix.

    **Not a substring**, which is what it was until 2.34, and Spork's file is the reason: it carries both
    `Simple Diff + Shaded` and `Simple Diff + Shaded FACE`, and a substring test made the FACE variant match the
    plain hint. Since 2.35.18 the FACE variant *is* a shader this control drives - it is the face role's master - so
    the spork manifest declares it as a second hint, **exactly**. That keeps the two questions apart: which names
    count is the manifest's declaration, and matching one of them is exact - a list of hints never picks up a
    neighbour by prefix, which is what made the earlier substring test dangerous (a material wearing only the FACE
    variant would have counted as a copy of a different shader, quietly: it offers `Shadow Softness` and
    `Emission Strength` too).

    The `.001` suffix stays allowed: appending a second library renames a node group exactly the way it renames a
    material (`Uma Shader.001`), and that rename is the one case the substring test was covering.
    """
    for hint in hints:
        if tree_name == hint or tree_name.startswith(hint + "."):
            return True
    return False


def shader_nodes(material):
    """Every group node in `material` that is a uma shader - the one *its own* shader's manifest names.

    The hints come from the manifest the copy was made from, not from the scene's currently selected shader. That
    distinction is the whole of this function's history: both libraries this add-on shipped until 2.26.0 name their
    group `Uma Shader`, so asking the *selected* shader's hints happened to work - and hid the bug until a second
    shader whose group is named differently arrived (Spork's is `Simple Diff + Shaded`). With the selected shader's
    hints, a character wearing the other one was **invisible to the control**: no panel rows, no drivers, and `hook`
    walked straight past her. The copy's tag is what answers it (`Shading` writes `SOURCE_PROPERTY` on every copy;
    that is also `shader_of`'s first answer), and a copy from before the tag existed falls back to the current
    table's hints, which is what it had before.
    """
    if material is None or material.node_tree is None:
        return []
    hints = GROUP_HINTS
    source = material.get(ShaderManifest.SOURCE_PROPERTY)
    if source:
        manifest, _problems = ShaderManifest.load(source)
        if manifest is not None and manifest.get("group_hints"):
            hints = tuple(manifest["group_hints"])
    return [node for node in material.node_tree.nodes
            if node.type == 'GROUP' and node.node_tree is not None
            and _hint_matches(node.node_tree.name, hints)]


def is_library_object(obj):
    """True for the shader library's own helper objects (the icosphere), which are not characters."""
    if obj is None:
        return True
    return any(LIBRARY_COLLECTION_HINT in collection.name for collection in obj.users_collection)


def is_library_material(material):
    """True for the library's master materials - the ones `Shading` copies *from*, not the copies."""
    return material is None or material.name in LIBRARY_MATERIALS


def character_materials(objects):
    """The materials a set of objects uses that carry a shader - eyes included, they are copies too.

    A copy qualifies by having a shader *group* node (what every table row used to address) **or** by being a copy
    `Shading` made, which the tag says. The eyes are why the second half exists: `Uma Eyes` carries no `Uma Shader`
    group at all - it is an Emission graph with its own noise and threshold subgroups - so before 2.34 it was not a
    "shader material" here and no row could ever have reached it. Rows that name a node inside a copy (`CrySwitch`,
    the tremble inputs, the two colours) are exactly what made that visible; a copy nobody can drive is invisible to
    the whole control - no drivers, no verification, no panel row, and a `status()` that says "baked".
    """
    found = []
    for obj in objects:
        if obj is None or is_library_object(obj) or not hasattr(obj, "material_slots"):
            continue
        for slot in obj.material_slots:
            material = slot.material
            if material is None or is_library_material(material) or material in found:
                continue
            if shader_nodes(material) or material.get(ShaderManifest.SOURCE_PROPERTY):
                found.append(material)
    return found


def character_objects(context):
    """The objects of the selected character - every mesh sharing the active object's root empty."""
    active = context.active_object
    if active is None:
        return None, []
    root = root_object(active)
    if root is None:
        return None, []
    objects = [obj for obj in context.scene.objects
               if root_object(obj) is root and obj.type == 'MESH' and not is_library_object(obj)]
    if not objects and active.type == 'MESH':
        objects = [active]
    return root, objects


def all_characters(context):
    """Every (root, meshes, materials) triple in the scene that carries a shader.

    **All** of a character's meshes, not the first one the scene yields. A `Shading` run separates the face into its
    own object, so after one pass a character has two meshes and the pieces carry different material slots: with one
    mesh per root, the separated face's materials were never hooked, never verified, never baked and not counted by
    the panel - the face kept a stale copy of the look while the body moved on.
    """
    by_root = {}
    for obj in context.scene.objects:
        if obj.type != 'MESH' or is_library_object(obj):
            continue
        root = root_object(obj)
        if root is None:
            continue
        by_root.setdefault(root, []).append(obj)
    found = []
    for root, meshes in by_root.items():
        materials = character_materials(meshes)
        if materials:
            found.append((root, meshes, materials))
    return found


def character_materials_at(root, context):
    """The shader materials of the character whose root empty is `root`."""
    if root is None:
        return []
    meshes = [obj for obj in context.scene.objects
              if obj.type == 'MESH' and root_object(obj) is root and not is_library_object(obj)]
    return character_materials(meshes)


def panel_character(context):
    """Which character the *panel* is showing: one of hers has to be **selected**, not merely active.

    The user's report: *"the selection goes back to global only if a non-uma object is selected - not when nothing
    is selected, in this case it's stuck at the uma controls."* That is exactly what keying the panel off
    `context.active_object` does: Blender keeps the active object when everything is deselected (Deselect All,
    Alt+A, the Object menu), so "nothing selected" still had an active mesh and the panel kept showing her values.

    So the panel reads `context.selected_objects`, with the active object only as a *tiebreak* among the selected
    ones - several characters selected is a real thing in a two-character file, and the one Blender marks active is
    the one the operators act on, so the panel should agree with them. Nothing selected, or nothing of a
    character's selected, means `None` and the panel shows the global values.
    """
    active = getattr(context.view_layer.objects, "active", None) or context.active_object
    selected = [obj for obj in getattr(context, "selected_objects", []) if obj is not None]
    ordered = ([active] if active is not None and active in selected else []) + \
        [obj for obj in selected if obj is not active]
    seen = []
    for obj in ordered:
        root = root_object(obj)
        if root is None or any(root is entry for entry in seen):
            continue
        materials = character_materials_at(root, context)
        if materials:
            return root, materials
        seen.append(root)
    return None, []


def resolve_values(context, root=None, host=None):
    """What every setting currently comes out as: the global value, or `root`'s override when it has one.

    Both are read off the *table's* settings, so with two shaders in a scene this is called once per shader with
    that shader's `host` (its own sun) - the caller switches the table first (`use_table`), and `host` says where
    that shader's globals live. Without a host it is the scene's own, which is what the panel's global block asks
    for.
    """
    if host is None:
        use_table(context)
        host = sun_object(context)
    values = {}
    for setting in SETTINGS:
        key = setting["key"]
        value = read_value(host, key, setting) if host is not None else None
        if value is None:
            value = setting["default"]
        if root is not None:
            override = read_value(root, key, setting)
            if override is not None and not is_inheriting(override, setting):
                value = override
        values[key] = value
    return values


# --- reading and writing the properties -----------------------------------------------------------------

def read_value(obj, key, setting):
    """The property as a plain Python value: a float, or a 4-tuple for a colour. None when it is absent."""
    if obj is None or key not in obj.keys():
        return None
    raw = obj[key]
    if setting["kind"] == "colour":
        try:
            values = [float(component) for component in raw]
        except TypeError:
            return None
        while len(values) < 4:
            values.append(1.0)
        return tuple(values[:4])
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def is_inheriting(value, setting):
    """True when a value means "use the global one" - for a colour, when its first channel does."""
    if value is None:
        return True
    if setting["kind"] == "colour":
        return float(value[0]) < 0.0
    return float(value) < 0.0


def ensure_properties(obj, keys=None, seed=None, inherit=False):
    """Create the settings on `obj` if they are missing, with the UI metadata that makes them usable.

    An ID property is a bare number in Blender's Custom Properties panel until `id_properties_ui` gives it a
    range and a description, and the API needs the property to exist first - hence one function doing both.

    `inherit` is what separates the two hosts: a *global* setting starts at the shader's own default, while a
    character's *override* starts at the sentinel, because "this character follows the global" is the state a
    character is in until somebody says otherwise. Creating overrides at the default instead is a bug worth
    naming, since it looks like nothing is wrong: every character quietly pins itself to 0.2 and the global
    slider appears dead (measured - seven copies stayed at 0.2 with the global at 0.42).

    `keys=None` rather than `keys=KEYS` on purpose: a default argument is bound when the function is *defined*, so
    a table that a scene can change would be frozen into it.

    `obj=None` is a scene with no sun yet - there is nothing to create the settings on, and the caller has nothing
    to do about it either, so this returns an empty list rather than raising (see `reorder_properties`).
    """
    if obj is None:
        return []
    keys = KEYS if keys is None else keys
    created = []
    for key in keys:
        setting = SETTING_BY_KEY[key]
        if key not in obj.keys():
            if inherit:
                obj[key] = INHERIT if setting["kind"] == "number" else (INHERIT,) * 4
            else:
                obj[key] = seed.get(key, setting["default"]) if seed else setting["default"]
            created.append(key)
    for key in keys:
        setting = SETTING_BY_KEY[key]
        if key not in created and describe_property(obj, key) == setting.get("description", ""):
            # already described: the panel calls this on every redraw, and a write that cannot change anything is
            # a write worth not making
            continue
        update = {"description": setting.get("description", "")}
        if setting["kind"] == "colour":
            # subtype alone leaves a colour property with no range at all, and Blender's picker then cannot
            # clamp its value: give it 0..1 like a colour should have
            update.update(subtype='COLOR', min=0.0, max=1.0, soft_min=0.0, soft_max=1.0)
        else:
            update.update(min=INHERIT, max=setting.get("max", 8.0),
                          soft_min=setting.get("soft_min", 0.0), soft_max=setting.get("soft_max", 2.0))
        try:
            obj.id_properties_ui(key).update(**update)
        except (TypeError, AttributeError, KeyError):
            # a Blender without id_properties_ui keeps working, the properties just draw as plain numbers
            pass
    return created


#: (object, keys) pairs whose properties a refused draw asked for and a timer is about to create.
_DEFERRED = set()


def ensure_properties_from_draw(obj, keys=None, inherit=False):
    """`ensure_properties`, from a panel's draw - where Blender 5.3 refuses to write.

    A draw context may not create ID properties ("Writing to ID classes in this context is not allowed"), and this
    used to be called on every redraw to repair a host whose settings were missing. On a file that ran Shading the
    repair had already happened, so nothing was written and nothing raised; on a file where only Outlines had run the
    keys were still missing, so every redraw raised and the panel stopped drawing below that line.

    So the write is attempted and, when the context refuses it, **retried from a timer**, which is not a draw. The
    frame that was refused draws the rows it can (`_draw_global_row` skips a key that is not there yet), and the next
    one has them.
    """
    try:
        return ensure_properties(obj, keys, inherit=inherit)
    except (AttributeError, RuntimeError):
        if obj is not None:
            marker = (obj.as_pointer(), tuple(keys or KEYS), inherit)
            if marker not in _DEFERRED:
                _DEFERRED.add(marker)

                def seed():
                    _DEFERRED.discard(marker)
                    try:
                        ensure_properties(obj, keys, inherit=inherit)
                    except (AttributeError, RuntimeError, ReferenceError):
                        pass
                    return None

                bpy.app.timers.register(seed, first_interval=0.0)
        return []


def seed_for_operators(context):
    """Create the hosts' settings from an operator, so the panel never has to create them from a draw.

    Blender 5.3 refuses a write to an Object's ID properties from a draw callback, and the panel used to repair a host
    whose settings were missing on every redraw - which raised on a file where only `Outlines` had run (the sentence
    "Writing to ID classes in this context is not allowed" repeated per redraw, and every row below it lost). The
    operators call this instead, and the panel's draw keeps a deferred fallback for files that predate it.

    Returns `[(host name, number of settings created)]`.
    """
    seeded = []
    for manifest in shaders_in_use(context).values():
        use_table(context, manifest=manifest)
        host = shader_host(context, manifest)
        if host is None:
            continue
        created = ensure_properties(host, KEYS)
        if created:
            seeded.append((host.name, len(created)))
    return seeded


def describe_property(obj, key):
    """The description this property already carries, or None when it has none (or the API is absent)."""
    try:
        return obj.id_properties_ui(key).as_dict().get("description")
    except (TypeError, AttributeError, KeyError):
        return None


def reorder_properties(obj, keys=None):
    """Put the settings in the shader's own order, which is the order Blender's own list shows them in.

    Measured, because it decides what is possible (`shader_property_shape_check.py`): an ID
    property group keeps its **insertion order** (created z, a, m -> that order; created m, a, z -> that order),
    the only handle Blender gives on a property carries `as_dict/clear/update/update_from` and **no grouping or
    order field at all**, so sections are impossible in that list - but its order is ours to choose. A driver
    addresses its target by *name*, so deleting and re-creating a driven property keeps the driver working
    (measured: a socket read 0.42 before, 0.42 after), which makes re-ordering a file saved by an earlier build a
    safe one-off.

    Returns the keys it moved, or an empty tuple when they were already in order - and `()` for `None`, which is
    the state a scene is in before its first Shading run: the sun these settings live on arrives with the shader
    library, so "there is no host yet" is normal rather than a mistake, and a caller that forgets to check must not
    take the operator down with an `AttributeError` (which is exactly what choosing a shader in a fresh scene did).
    """
    if obj is None:
        return ()
    keys = KEYS if keys is None else keys
    ours = [name for name in obj.keys() if name in SETTING_BY_KEY]
    wanted = [key for key in keys if key in ours]
    if ours == wanted:
        return ()
    values = {key: read_value(obj, key, SETTING_BY_KEY[key]) for key in wanted}
    for key in wanted:
        del obj[key]
    for key in wanted:
        write_value(obj, key, values[key])
    ensure_properties(obj, wanted)
    return tuple(wanted)


def write_value(obj, key, value):
    """Set one setting, in the shape an ID property wants."""
    setting = SETTING_BY_KEY[key]
    if setting["kind"] == "colour":
        if isinstance(value, (int, float)):
            value = (float(value),) * 4
        values = [float(component) for component in value]
        while len(values) < 4:
            values.append(1.0)
        obj[key] = values[:4]
    else:
        obj[key] = float(value)


def seed_global(context, materials, host=None):
    """Give one shader's host its settings, seeded from what the file already shows so hook-up changes nothing.

    Only when they are missing: the globals are one look *per shader*, so a second character shaded with the same
    shader must not redefine them. A character that should differ gets overrides, not a second global. `host` is the
    empty those globals live on - that shader's own sun - and the caller has already pointed the table at that
    shader's manifest.
    """
    host = host if host is not None else sun_object(context)
    if host is None:
        return None, []
    missing = [key for key in KEYS if key not in host.keys()]
    if not missing:
        return host, []
    seed = {}
    # Seeded from the copies themselves, through the same `setting_targets` the drivers use - so a row that names a
    # node inside the eye is seeded from *that node*, not from a group socket that does not exist there. The copies
    # are sorted by name only to make the choice deterministic when several carry the same setting.
    for key in missing:
        setting = SETTING_BY_KEY[key]
        for material in sorted(materials, key=lambda item: item.name):
            found = setting_targets(material, setting)
            if not found:
                continue
            socket = found[0][1]
            if setting["kind"] == "colour":
                seed[key] = tuple(float(component) for component in socket.default_value)
            else:
                seed[key] = float(socket.default_value)
            break
    created = ensure_properties(host, missing, seed or None)
    return host, created


# --- the drivers ---------------------------------------------------------------------------------------

def setting_label(setting):
    """What a row is called in the panel: its own `name`, or the socket name for the rows that predate the field."""
    return setting.get("name") or setting.get("input") or setting.get("key") or "?"


def material_role(material):
    """Which of its shader's roles a copy was made for - `default`, `eye`, `brows`, `outline`.

    A row that names a node inside a material has to say *which* copies it is about: the eye's `CrySwitch` exists in
    the eye copy and nowhere else, and a control that reported it missing on every body material would be reporting
    its own design as a fault. `Shading` writes the role onto each copy it makes (2.34). A copy from before that tag
    is named `<model> [<part>]`, and the manifest maps a part to the role that owns it, so the old files answer too.
    """
    if material is None:
        return ""
    role = material.get(ShaderManifest.ROLE_PROPERTY)
    if role:
        return role
    name = material.name
    if "[" in name and name.endswith("]"):
        part = name[name.rindex("[") + 1:-1]
        for rule in (MANIFEST or {}).get("parts") or []:
            if rule.get("id") == part:
                return rule.get("material") or ""
    # no suffix and no tag: a copy whose part is unknown can only be answered with its own shader's roles, and there
    # is exactly one role that applies to *everything* - `default`.
    return "default"


def _socket_path(node, direction, index):
    """The driver data path of one socket, in the form a driver on a node tree wants."""
    return 'nodes["%s"].%s[%d].default_value' % (node.name, direction, index)


def _named_socket(node, socket_name):
    """`(path, socket)` for one named socket of one node, inputs first and then outputs.

    Outputs are not an afterthought: a `Value` or an `RGB` node computes nothing, so the value a user sets on it *is*
    its output's `default_value`, and that is where the library's `CrySwitch` and its two highlight colours live. A
    control that only knew about inputs would have no way to write to them.
    """
    for direction in ("inputs", "outputs"):
        for index, socket in enumerate(getattr(node, direction)):
            if socket.name == socket_name:
                return _socket_path(node, direction, index), socket
    return None


def _target_nodes(material, target):
    """The nodes one row's `target` names: by node name, or every group node carrying a named node tree.

    Both forms exist because both are needed. `{"node": "Value"}` is exact but is only stable for nodes the library
    author names deliberately; the eye's noise and threshold nodes are called `Group`, `Group.001`, `Group.002`,
    which is positional and would break the first time somebody adds a node above them. So a row may instead name
    the *node tree* - `{"group": "NoiseGenerator"}` - which is what the group's author named.
    """
    tree = getattr(material, "node_tree", None)
    if tree is None or not target:
        return []
    if target.get("group"):
        wanted = target["group"]
        return [node for node in tree.nodes
                if node.type == 'GROUP' and node.node_tree is not None and node.node_tree.name == wanted]
    node = tree.nodes.get(target.get("node") or "")
    return [node] if node is not None else []


def setting_targets(material, setting):
    """`[(data path, socket)]` for one row on one copy - empty when the row does not apply to that copy.

    The one place that knows where a setting's value *is*, so `hook`, `verify`, `bake` and `_own_driver_paths` agree
    by construction instead of each parsing the row again. Two shapes of row, one entry point:

    * `{"input": "<socket>"}` - a socket on the copy's shader group, which is every row this table had before 2.34.
      A copy can hold more than one shader group node, so this yields one target per node that offers the socket.
    * `{"material": "<role>", "target": {...}}` - a node inside the copy. It applies to copies of that role only: the
      eye's knobs have nothing to say about a body material, and pretending otherwise would report the design as a
      missing setting on every slot of every character.
    """
    target = setting.get("target")
    if not target:
        paths = []
        for node in shader_nodes(material):
            found = _named_socket(node, setting.get("input") or "")
            if found is not None:
                paths.append(found)
        return paths
    wanted_role = setting.get("material")
    if wanted_role and material_role(material) != wanted_role:
        return []
    paths = []
    for node in _target_nodes(material, target):
        found = _named_socket(node, target.get("socket") or "")
        if found is not None:
            paths.append(found)
    return paths


def _sockets_for(node, setting):
    """The value targets of this setting on one group node - kept for callers that already have the node."""
    found = _named_socket(node, setting.get("input") or "")
    return [found] if found is not None else []


def _should_report(setting, material):
    """Whether an empty `setting_targets` is worth telling the user about, or is simply not this copy's business."""
    if setting.get("target"):
        # a targeted row applies to its own role; on that copy, no node found is a real fault
        return (setting.get("material") or "default") == material_role(material)
    # a group row applies to copies that carry a shader group at all - a copy like the eyes has none
    return bool(shader_nodes(material))


def master_sockets(context, shader_id, manifest=None):
    """`{role: {socket names}}` offered by the masters the shader's own library carries.

    A copy is only *expected* to have a row's socket when its role's master has it. Spork's `face` role wears
    `Simple Diff + Shaded FACE`, which deliberately has no `Highlight Color`, so a `Highlight Color` row must not be
    reported missing on a face copy - while a body copy whose master *does* offer it and whose own group does not is
    a real fault worth a note. Asking the library in the scene keeps this true for any future shader that gives one
    role a smaller group, without a hard-coded list of which roles get which socket.
    """
    manifest = manifest or MANIFEST or {}
    collection = library_collection(context, shader_id)
    if collection is None:
        return {}
    from . import Umashader      # local: Umashader imports this module back for the table
    offered = {}
    for role, material in Umashader.library_masters(collection, manifest).items():
        names = set()
        for node in shader_nodes(material):
            names.update(socket.name for socket in node.inputs)
        offered[role] = names
    return offered


def _role_wants_socket(setting, material, offered):
    """Whether this copy's role is meant to offer the row's socket: decided by the role's master, not by the copy."""
    socket = setting.get("input")
    if setting.get("target") or not socket:
        return True
    names = (offered or {}).get(material_role(material))
    return True if names is None else socket in names


#: The expressions this control writes, and the only thing a driver of its own is recognised by.
#:
#: Ownership used to be "the driver's data path is one the current manifest describes", which holds only
#: while the manifest still names the same nodes. Measured on a re-authored library: renaming one node a row
#: addresses dropped the owned count from 414 to 413, `status()` undercounted by one, and `unhook()` left the
#: orphan on the material so the next `hook()` put a second driver beside it. Recording the written paths is
#: no help - Blender renames a driver's path *with* the node (measured), so the record goes stale while the
#: driver does not. The expression and its variable names do not move.
_OUR_EXPRESSIONS = ("local if local >= 0 else glob", "local if flag >= 0 else glob")


def _is_our_driver(curve):
    """Is this curve one this control wrote? Signature only, so a renamed node or a new build cannot hide it.

    Two shapes, because the control writes two. The per-character values are a straight copy - `AVERAGE` over one
    property - and what predates them is a scripted expression over `local` and `glob`. Asking only for the scripted
    shape recognises none of the copies a current build writes: a shaded character carried 257 such curves and this
    answered 0, so `status()` counted nothing and the panel called a driven character baked.
    """
    driver = getattr(curve, "driver", None)
    if driver is None:
        return False
    if driver.type == 'AVERAGE':
        return _is_local_copy(driver)
    if driver.type != 'SCRIPTED' or driver.expression not in _OUR_EXPRESSIONS:
        return False
    names = {variable.name for variable in driver.variables}
    return {"local", "glob"} <= names


def _is_local_copy(driver):
    """An `AVERAGE` of exactly one `local` variable reading a custom property of the driven object."""
    if len(driver.variables) != 1:
        return False
    variable = driver.variables[0]
    if variable.name != "local" or variable.type != 'SINGLE_PROP' or not variable.targets:
        return False
    return (variable.targets[0].data_path or "").startswith('["')


def _own_driver_paths(material):
    """The driver paths this control owns, so it can clear and re-create them without touching anything else."""
    paths = set()
    for setting in SETTINGS:
        for path, _socket in setting_targets(material, setting):
            paths.add(path)
    return paths


def unhook(materials):
    """Remove this control's drivers, leaving any other animation on those node trees alone."""
    removed = 0
    for material in materials:
        tree = material.node_tree
        if tree is None or tree.animation_data is None:
            continue
        owned = _own_driver_paths(material)
        doomed = [curve for curve in tree.animation_data.drivers
                  if curve.data_path in owned or _is_our_driver(curve)]
        for curve in doomed:
            tree.animation_data.drivers.remove(curve)
            removed += 1
    return removed


def _add_driver(tree, path, index, expression, targets):
    """Add one driver, with one `SINGLE_PROP` variable per (name, id, data path) in `targets`.

    `driver_add` returns a *list* when the path names a whole array, which is how a colour socket answers: it
    makes four curves at once. Those four drivers all see the same variable, and a scalar curve handed a 4-float
    variable evaluates to zero, so colours are driven channel by channel with a scalar data path instead.
    """
    added = tree.driver_add(path, index)
    curves = added if isinstance(added, list) else [added]
    for curve in curves:
        driver = curve.driver
        if expression is None and len(targets) == 1:
            # A copy: `AVERAGE` of one variable **is** that variable, so there is no expression to evaluate. This is
            # the cheapest driver Blender has, and it is why the control no longer costs a Python call per setting per
            # copy per frame - the old `local if local >= 0 else glob` was a scripted expression over two properties.
            driver.type = 'AVERAGE'
        else:
            driver.type = 'SCRIPTED'
        for name, id_object, data_path in targets:
            variable = driver.variables.new()
            variable.name = name
            variable.type = 'SINGLE_PROP'
            variable.targets[0].id = id_object
            variable.targets[0].data_path = data_path
        if expression is not None:
            driver.expression = expression
    return curves



def seed_from_host(context, root, host, settings=None):
    """Write the values `host` yields onto `root`, where the root is still inheriting them.

    The drivers read `root["key"]` and fall back to the host when the property is the inherit sentinel, which makes a
    character's appearance depend on a datablock in *another* library: appended into a file that has not got that
    library, every value falls back to the manifest default and the character quietly changes. So the run stamps what
    it resolved onto the root. The host stays the file-wide seed - a row put back to inherit follows it again - and an
    override the user set is left alone.

    Returns how many properties were written.
    """
    written = 0
    for setting in settings if settings is not None else SETTINGS:
        key = setting["key"]
        current = read_value(root, key, setting)
        if current is not None and not is_inheriting(current, setting):
            continue                                # the user's own value, not ours to overwrite
        value = read_value(host, key, setting) if host is not None else None
        if value is None:
            value = setting["default"]
        try:
            if setting["kind"] == "colour":
                root[key] = tuple(value) if isinstance(value, (list, tuple)) else (float(value),) * 4
            else:
                root[key] = float(value)
            written += 1
        except (TypeError, AttributeError):
            continue
    return written


def hook(context, roots=None, materials=None):
    """Put the drivers on every copy of every character, resolving override -> global.

    **Per shader**: each copy remembers which shader it was made from (`shader_of`), so it is driven from *its own*
    shader's settings table and from *its own* shader's sun (`shader_host`) rather than from the scene's choice. That
    is what lets a 0.2.6-shaded character and a shader-B-shaded one sit in the same scene with different values for
    the same key - and it is why the table (`use_table`) is switched inside the material loop.

    Returns a report dictionary: how many drivers were made, per character and per shader, and anything that had to
    be said - a material shared by two characters, a copy whose shader group lacks a setting, or a driver that did
    not take.
    """
    use_table(context)
    report = {"tag": TAG, "drivers": 0, "copies": 0, "characters": [], "notes": [], "verified": None, "shaders": {}}
    if sun_object(context) is None:
        report["notes"].append("no '%s' empty in the scene, so Shading has not run here" % SUN_NAME)
        return report
    if MANIFEST is None:
        report["notes"].append("no readable shader manifest (%s), so there are no settings to drive"
                               % "; ".join(MANIFEST_PROBLEMS))

    if roots is None or materials is None:
        characters = all_characters(context)
    else:
        characters = [(root, [], character_materials(materials)) for root in roots]
    if not characters:
        report["notes"].append("no character in the scene carries a uma shader")
        return report

    every_material = []
    for root, _objects, copies in characters:
        every_material.extend(copies)

    # one host per shader actually worn in this scene, and the tables those hosts belong to
    hosts = {}
    for manifest in shaders_in_use(context, every_material).values():
        use_table(context, manifest=manifest)
        if not SETTINGS:
            report["notes"].append("%s has no settings table, so there is nothing to drive"
                                   % ((manifest or {}).get("name") or (manifest or {}).get("id")))
            continue
        host = shader_host(context, manifest)
        if host is None:
            report["notes"].append("%s: no sun empty in the scene for it, so its settings have no home"
                                   % ((manifest or {}).get("name") or (manifest or {}).get("id")))
            continue
        hosts[(manifest or {}).get("id")] = host

    # her overrides, one set of keys per shader she wears; and each shader's globals seeded from the copies that
    # already show a value, so hooking up changes nothing on screen. Grouped **per shader**, because the table (and
    # `seed_global`'s reading of it) is the shader's own - and seeded from every copy of that shader at once, since a
    # row that lives in the eye can only be seeded from the eye (2.34).
    for root, _objects, copies in characters:
        by_shader = {}
        for material in copies:
            manifest = shader_of(material, context)
            if hosts.get((manifest or {}).get("id")) is None:
                continue
            by_shader.setdefault((manifest or {}).get("id"), [manifest, []])[1].append(material)
        for shader_id, (manifest, group) in by_shader.items():
            use_table(context, manifest=manifest)
            ensure_properties(root, KEYS, inherit=True)
            seed_global(context, group, host=hosts.get(shader_id))

    # the property *order* Blender's own list shows: per host for its own table, and once per root over the union of
    # the keys she wears (calling `reorder_properties` per shader would move each shader's keys into their own order
    # and undo the previous shader's arrangement)
    for manifest in shaders_in_use(context, every_material).values():
        use_table(context, manifest=manifest)
        host = hosts.get((manifest or {}).get("id"))
        if host is not None and reorder_properties(host):
            report["notes"].append("%s's settings were moved into %s's order"
                                   % (host.name, TABLE_ID))
    union = []
    for manifest in shaders_in_use(context, every_material).values():
        use_table(context, manifest=manifest)
        union.extend(key for key in KEYS if key not in union)
    for root, _objects, _copies in characters:
        if reorder_properties(root, keys=tuple(union)):
            report["notes"].append("%s's overrides were moved into the shaders' own order" % root.name)

    # a material used by two characters can only follow one of them
    users = {}
    for root, _objects, copies in characters:
        for material in copies:
            users.setdefault(material.name, []).append(root.name)
    for name, owners in users.items():
        if len(set(owners)) > 1:
            report["notes"].append("%s is used by more than one character (%s), so it takes the first one's "
                                   "overrides" % (name, ", ".join(sorted(set(owners)))))

    offered_by_role = {}
    seeded = set()
    for root, _objects, copies in characters:
        entry = {"root": root.name, "materials": len(copies), "drivers": 0, "missing": [], "shaders": []}
        for material in copies:
            manifest = shader_of(material, context)
            use_table(context, manifest=manifest)          # this copy's own table, and nothing else's
            host = hosts.get(TABLE_ID)
            if host is None:
                # No host is no longer a reason to skip the slot: the values are the character's own, and a character
                # with none of them takes the shader's defaults. The note stays, because a shader whose library names
                # a host it has not got is still worth saying.
                entry["missing"].append("%s / every setting (no host to seed from)" % material.name)
            if (root.name, TABLE_ID) not in seeded:
                seeded.add((root.name, TABLE_ID))
                written = seed_from_host(context, root, host)
                if written:
                    entry["seeded"] = entry.get("seeded", 0) + written
            if TABLE_ID not in entry["shaders"]:
                entry["shaders"].append(TABLE_ID)
            report["shaders"][TABLE_ID] = report["shaders"].get(TABLE_ID, 0)
            tree = material.node_tree
            if tree is None:
                entry["missing"].append("%s / every setting (no node tree)" % material.name)
                continue
            unhook([material])          # idempotent: hooking twice leaves one driver per setting, not two
            offered = offered_by_role.get(TABLE_ID)
            if offered is None:
                # what each role's *master* offers, asked once per shader: the "missing" report has to know that a
                # role can legitimately have a smaller group than another (Spork's face, with no Highlight Color)
                offered = offered_by_role[TABLE_ID] = master_sockets(context, TABLE_ID, manifest)
            for setting in SETTINGS:
                key = setting["key"]
                targets = setting_targets(material, setting)
                if not targets:
                    if _should_report(setting, material) and _role_wants_socket(setting, material, offered):
                        entry["missing"].append("%s / %s (%s)"
                                                % (material.name, setting_label(setting), TABLE_ID))
                    continue
                for path, _socket in targets:
                    # The character's own value, and nothing else: there is no file-wide fallback to invalidate, so
                    # editing one character's row re-evaluates that character's copies and not the whole file's.
                    variables = [("local", root, '["%s"]' % key)]
                    if setting["kind"] == "colour":
                        # **one decision for all four channels**, not one per channel. The sentinel is written
                        # into every component, so a colour edited half-way through a picker used to resolve
                        # channel by channel - some from the override, some from the global - and produced a
                        # hybrid colour (measured: "changing the dirt intensity jumps to fried white", and the
                        # value slider of the picker appearing dead because the channels it had not touched kept
                        # inheriting). `flag` is channel 0, so the whole colour follows the override as soon as
                        # the property stops being the sentinel, and the global otherwise.
                        for component in range(4):
                            per_component = [("local", root, '["%s"][%d]' % (key, component))]
                            curves = _add_driver(tree, path, component, None, per_component)
                            entry["drivers"] += len(curves)
                            report["shaders"][TABLE_ID] = report["shaders"].get(TABLE_ID, 0) + len(curves)
                    else:
                        curves = _add_driver(tree, path, -1, None, variables)
                        entry["drivers"] += len(curves)
                        report["shaders"][TABLE_ID] = report["shaders"].get(TABLE_ID, 0) + len(curves)
            # which shader made the settings on this host, so the panel can say when they belong to another one
            try:
                host[ShaderManifest.SOURCE_PROPERTY] = TABLE_ID
            except (TypeError, AttributeError):
                pass
            report["copies"] += 1
        report["characters"].append(entry)
        report["drivers"] += entry["drivers"]

    report["verified"] = verify(context, characters)
    report["shader"] = TABLE_ID
    return report


def _settle(context, *objects):
    """Make the dependency graph evaluate the drivers, so a socket can be read back.

    The tag is the whole trick: writing an ID property from Python does not tag its datablock, so without this
    the drivers are never re-evaluated and every one of them keeps the value it had when it was created. This is
    the mistake that made the first two probes report that drivers do not work at all.

    `update_tag()` and `view_layer.update()` are **not** enough on their own, and that was measured the hard way:
    with them alone a material's node tree keeps its old socket values (a global of 0.42 left all seven copies
    reading 0.2), while writing an override on a root *empty* appeared to work, which is what made it look like a
    seeding problem rather than a missing evaluation. A frame change is what re-evaluates animation on data that
    is not part of the view layer's object graph, so that is what this does - at the current frame, so nothing
    moves.
    """
    for obj in objects:
        if obj is not None:
            obj.update_tag()
    scene = getattr(context, "scene", None)
    try:
        if scene is not None:
            scene.frame_set(scene.frame_current)
        context.view_layer.update()
    except (AttributeError, RuntimeError):
        pass


def verify(context, characters=None, settle=True):
    """Check that every driven socket really follows the properties, and say where it does not.

    A driver that fails to evaluate leaves the socket at whatever it was, which looks like "the control is
    ignoring me" rather than an error - so this reads the value back and compares it with the resolved one.

    Resolved **per character and per shader**: a character with an override is supposed to differ from the global,
    and comparing every character's copies against the global reported seven failures on a two-character file whose
    control was doing exactly what it had been asked to do. A copy wearing a second shader is compared against
    *that* shader's table and *that* shader's sun, which is the point of `shader_of` - checking it against the
    scene's choice would report every one of its values as wrong.
    """
    use_table(context)
    if characters is None:
        characters = all_characters(context)

    every_material = []
    for _root, _objects, copies in characters:
        every_material.extend(copies)
    hosts = {}
    for manifest in shaders_in_use(context, every_material).values():
        use_table(context, manifest=manifest)
        host = shader_host(context, manifest)
        hosts[(manifest or {}).get("id")] = host
    use_table(context)
    if settle:
        _settle(context, *[host for host in hosts.values() if host is not None],
                *[root for root, _objects, _copies in characters])

    wrong = []
    checked = 0
    for root, _objects, copies in characters:
        for material in copies:
            manifest = shader_of(material, context)
            use_table(context, manifest=manifest)
            host = hosts.get(TABLE_ID)
            resolved = resolve_values(context, root, host=host)
            for setting in SETTINGS:
                expected = resolved[setting["key"]]
                for _path, socket in setting_targets(material, setting):
                    checked += 1
                    if setting["kind"] == "colour":
                        actual = tuple(float(component) for component in socket.default_value)
                        if any(abs(a - b) > 1e-4 for a, b in zip(actual, expected)):
                            wrong.append({"material": material.name, "setting": setting_label(setting),
                                          "shader": TABLE_ID,
                                          "expected": list(expected), "actual": list(actual)})
                    else:
                        actual = float(socket.default_value)
                        if abs(actual - float(expected)) > 1e-4:
                            wrong.append({"material": material.name, "setting": setting_label(setting),
                                          "shader": TABLE_ID,
                                          "expected": expected, "actual": actual})
    return {"checked": checked, "wrong": wrong[:20], "wrong_count": len(wrong)}


def bake(context, roots=None):
    """Write the resolved values into the copies and take the drivers out.

    What a character needs before it is exported or handed to somebody who will not have the sun empty: the
    values stop following anything, and every socket becomes editable by hand again.

    Each character is written with *its own* resolved values, overrides included - baking the global into a
    character that had an override would quietly throw that character's look away, which is the one thing a bake
    must not do - and each copy with *its own* shader's values, for the same reason.
    """
    use_table(context)
    if roots is None:
        characters = all_characters(context)
    else:
        characters = [(root, [], character_materials([obj for obj in context.scene.objects
                                                      if root_object(obj) is root and obj.type == 'MESH']))
                      for root in roots]
    every_material = []
    for _root, _objects, copies in characters:
        every_material.extend(copies)
    hosts = {}
    for manifest in shaders_in_use(context, every_material).values():
        use_table(context, manifest=manifest)
        hosts[(manifest or {}).get("id")] = shader_host(context, manifest)
    written = 0
    materials = []
    for root, _objects, copies in characters:
        materials.extend(copies)
        for material in copies:
            manifest = shader_of(material, context)
            use_table(context, manifest=manifest)               # her copy's own shader, not the scene's choice
            host = hosts.get(TABLE_ID)
            resolved = resolve_values(context, root, host=host)
            for setting in SETTINGS:
                value = resolved[setting["key"]]
                for _path, socket in setting_targets(material, setting):
                    if setting["kind"] == "colour":
                        socket.default_value = tuple(value)
                    else:
                        socket.default_value = float(value)
                    written += 1
    removed = unhook(materials)
    return {"written": written, "drivers_removed": removed, "materials": len(materials), "tag": TAG}


def _copy_driver_count(material):
    """How many of this material copy's drivers are this control's - by signature, not by path lookup.

    **This is what the panel asks on every redraw**, so it is the one place in this module where the cheap answer
    wins. It used to build `_own_driver_paths(material)` first - `setting_targets()` for all 30 settings, each
    resolving node paths inside the copy - and then test every driver against that set. Measured on 1001 with 23
    copies (427 drivers): `status()` cost **7.4 ms per redraw**, which a slider drag pays on the UI thread before
    Blender draws anything. The signature check alone is the same question: `_is_our_driver` reads the expression and
    the variable names, and `_OUR_EXPRESSIONS` holds every expression this control has ever written, so a driver that
    passes it is ours and a renamed node cannot hide one (`docs/COUPLING_AND_VERSIONS.md`). Same answer, 0.6 ms.
    """
    tree = getattr(material, "node_tree", None)
    if tree is None or tree.animation_data is None:
        return 0
    return sum(1 for curve in tree.animation_data.drivers if _is_our_driver(curve))


def status(context):
    """Which mode the selected character is in: `driven`, `baked`, or `none` when no shader copy has drivers.

    **No table is needed, and that is the second half of the speed-up.** The count is by signature
    (`_copy_driver_count`), so which shader a copy wears cannot change it - the expression and the variable names are
    this control's own. It used to resolve the copy's manifest per material (`shader_of`) and point the table at it,
    which was only needed to answer the question by socket names; measured, that was 2.85 ms of the 2.85 ms left
    after the first fix, because `shader_of` asks `ShaderManifest.available()` every time. Dropping it takes `status()`
    from **7.49 ms to 1.06 ms** per redraw on 1001's 23 copies, with the same answer (`driven, 414`).
    """
    _root, objects = character_objects(context)
    materials = character_materials(objects)
    if not materials:
        return "none", 0
    driven = sum(_copy_driver_count(material) for material in materials)
    if driven:
        return "driven", driven
    return "baked", 0


# --- operators -----------------------------------------------------------------------------------------

class ShaderControlChoose(Operator):
    """Point this scene at one of the shipped shaders"""
    bl_idname = "uma.shader_choose"
    bl_label = "Shader"
    bl_description = ("Which shader library this scene shades with; its settings become the panel's rows. This applies "
                      "to the next Shading run - materials already copied keep the shader they were made from")
    bl_options = {'REGISTER', 'UNDO'}

    shader: StringProperty(name="Shader", description="The id of the manifest to use, from operators/shaders/")

    def execute(self, context):
        scene_props = getattr(context.scene, "uma_scene", None)
        if scene_props is None:
            self.report({'ERROR'}, "this scene has no uma add-on properties, so it cannot choose a shader")
            return {'CANCELLED'}
        manifest, problems = ShaderManifest.load(self.shader)
        if manifest is None:
            self.report({'ERROR'}, "no usable shader manifest for %s: %s"
                        % (self.shader, "; ".join(problems or ["unknown reason"])))
            return {'CANCELLED'}

        previous = getattr(scene_props, "shader", "") or ShaderManifest.DEFAULT_ID
        scene_props.shader = self.shader
        use_table(context)

        # Choosing a shader in a scene that has not been shaded yet is the *normal* order (open a file, pick the
        # shader, then shade), and there is no sun to reorder then: the sun arrives with the library `Shading`
        # appends. Asking `reorder_properties` for it anyway was the bug the user hit -
        # `AttributeError: 'NoneType' object has no attribute 'keys'` - and the `was is None` test below it could
        # never fire, because this function returns `()` or a tuple of keys and never None.
        sun = sun_object(context)
        moved = reorder_properties(sun) if sun is not None else ()

        self.report({'INFO'}, "%s: %d setting(s). Shading applies it to the next character you shade; 'Hook up' "
                              "re-writes the drivers from its table" % (describe(), len(SETTINGS)))
        if previous != TABLE_ID:
            print("[uma_addon] %s: shading is now %s (was %s); rows and drivers follow it from here, and the "
                  "collection and sun of the other shader stay in the scene" % (TAG, TABLE_ID, previous))
        if sun is None:
            print("[uma_addon] %s: no '%s' empty in this scene yet - Shading brings the library, and the sun with "
                  "it" % (TAG, SUN_NAME))
        elif moved:
            print("[uma_addon] %s: the sun's settings were moved into %s's order" % (TAG, TABLE_ID))
        return {'FINISHED'}


class ShaderControlMenu(Menu):
    """The chooser's list: one entry per readable manifest, built from the folder rather than hardcoded."""
    bl_idname = "UMA_MT_shader_choose"
    bl_label = "Shader"

    def draw(self, context):
        layout = self.layout
        current = ShaderManifest.chosen_id(context)
        entries = ShaderManifest.items()
        if not entries:
            layout.label(text="no shader manifests found", icon='ERROR')
            return
        for manifest_id, name, tooltip in entries:
            row = layout.row(align=True)
            entry = row.operator(ShaderControlChoose.bl_idname, text=name,
                                 icon='CHECKMARK' if manifest_id == current else 'NONE')
            entry.shader = manifest_id
            if manifest_id == current:
                row.label(text="in use")
        layout.separator()
        layout.label(text="%d shader(s) in operators/shaders/" % len(entries), icon='INFO')


class ShaderControlAimSun(Operator):
    """Turn the Uma Sun empty onto the scene's brightest lamp, once, by hand"""
    bl_idname = "uma.shader_aim_sun"
    bl_label = "Aim the sun at the key light"
    bl_description = ("Point the Uma Sun empty the way the scene's own key light points, which is where the shader "
                      "takes its shading direction from. The alternative is aligning it by hand")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.scene is not None

    def execute(self, context):
        if WorldLight is None:
            self.report({'ERROR'}, "operators/WorldLight.py is missing, so there is nothing to aim with")
            return {'CANCELLED'}
        manifest, host = operator_table(context)
        report = WorldLight.aim_at_key_light(context, host)
        if not report.get("aimed"):
            self.report({'ERROR'}, "not aimed: %s" % report.get("reason"))
            return {'CANCELLED'}
        _settle(context, host)
        if report.get("changed"):
            self.report({'INFO'}, "%s is now turned onto %s" % (host.name, report.get("light")))
        else:
            self.report({'INFO'}, "%s was already aimed at %s" % (host.name, report.get("light")))
        return {'FINISHED'}


class ShaderControlHook(Operator):
    """Connect the shader settings of every uma to the sun empty and to each character's own overrides"""
    bl_idname = "uma.shader_hook"
    bl_label = "Hook up the shading control"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sun = sun_object(context)
        if sun is None:
            self.report({'ERROR'}, "No '%s' empty in this scene: run Shading on a character first" % SUN_NAME)
            return {'CANCELLED'}
        report = hook(context)
        if not report["copies"]:
            self.report({'ERROR'}, "No character in this scene carries a uma shader (%s)"
                        % (report["notes"][0] if report["notes"] else "nothing to hook up"))
            return {'CANCELLED'}
        verification = report["verified"] or {}
        if verification.get("wrong_count"):
            first = verification["wrong"][0]
            self.report({'WARNING'}, "%s [%s]: %s did not follow the control (%s instead of %s, %d driver(s) "
                        "made)" % (TAG, first["material"], first["setting"], first["actual"],
                                   first["expected"], report["drivers"]))
        else:
            self.report({'INFO'}, "%s: %d driver(s) over %d cop(y/ies), %d value(s) checked and all follow"
                        % (TAG, report["drivers"], report["copies"], verification.get("checked", 0)))
        for note in report["notes"]:
            print("[uma_addon] %s: %s" % (TAG, note))
        return {'FINISHED'}


class ShaderControlBake(Operator):
    """Write the current shading into the materials and remove the drivers, for export or for handing on. The
    sliders do nothing until Hook up is run again"""
    bl_idname = "uma.shader_bake"
    bl_label = "Bake into materials"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        result = bake(context)
        if not result["written"]:
            self.report({'ERROR'}, "Nothing to bake: no character here carries a uma shader")
            return {'CANCELLED'}
        self.report({'INFO'}, "%s: %d value(s) written into %d material(s), %d driver(s) removed - the sliders "
                    "do nothing until Hook up is run again" % (TAG, result["written"], result["materials"],
                                                               result["drivers_removed"]))
        return {'FINISHED'}


class ShaderControlOverride(Operator):
    """Follow the global value for this setting, or give this character its own"""
    bl_idname = "uma.shader_override"
    bl_label = "Override this setting for this character"
    bl_options = {'REGISTER', 'UNDO'}

    key: StringProperty(name="Setting")
    #: The shader of the block the button was drawn in - the padlock exists once per shader's block, and it has to
    #: act on *that* shader's settings and *that* shader's host empty (see `operator_table`).
    shader: StringProperty(name="Shader")

    @classmethod
    def poll(cls, context):
        return context.active_object is not None

    def execute(self, context):
        _manifest, host = operator_table(context, self.shader)
        setting = SETTING_BY_KEY.get(self.key)
        if setting is None:
            self.report({'ERROR'}, "Unknown shading setting %r" % self.key)
            return {'CANCELLED'}
        root, _objects = character_objects(context)
        if root is None:
            self.report({'ERROR'}, "No character selected")
            return {'CANCELLED'}
        ensure_properties(root, (self.key,), inherit=True)
        current = read_value(root, self.key, setting)
        if is_inheriting(current, setting):
            # start the override from what the character shows now, so switching it on changes nothing
            global_value = read_value(host, self.key, setting) or setting["default"]
            write_value(root, self.key, global_value)
            self.report({'INFO'}, "%s now overrides %s (at %s)" % (root.name, setting_label(setting), global_value))
        else:
            write_value(root, self.key, INHERIT if setting["kind"] == "number" else (INHERIT,) * 4)
            self.report({'INFO'}, "%s follows the global %s again" % (root.name, setting_label(setting)))
        _settle(context, host, root)
        return {'FINISHED'}


class ShaderControlOverrideAll(Operator):
    """Give this uma her own values, seeded from the global's so nothing changes on screen, or put her back on the
    global.

    The one switch for the common case; the per-row padlocks remain for a single setting that has to differ.
    """
    bl_idname = "uma.shader_override_all"
    bl_label = "This uma has her own values"
    bl_options = {'REGISTER', 'UNDO'}

    on: BoolProperty(name="Own values", default=True)
    shader: StringProperty(name="Shader")

    @classmethod
    def poll(cls, context):
        return context.active_object is not None

    def execute(self, context):
        _manifest, sun = operator_table(context, self.shader)
        root, _objects = character_objects(context)
        if root is None or sun is None:
            self.report({'ERROR'}, "Select a uma first (her root empty, mesh or armature)")
            return {'CANCELLED'}
        ensure_properties(root, KEYS, inherit=True)
        changed = 0
        for key in KEYS:
            setting = SETTING_BY_KEY[key]
            current = read_value(root, key, setting)
            if self.on:
                if is_inheriting(current, setting):
                    value = read_value(sun, key, setting)
                    write_value(root, key, value if value is not None else setting["default"])
                    changed += 1
            elif not is_inheriting(current, setting):
                write_value(root, key, INHERIT if setting["kind"] == "number" else (INHERIT,) * 4)
                changed += 1
        _settle(context, sun, root)
        if self.on:
            self.report({'INFO'}, "%s now holds the global values as her own (%d setting(s))" % (root.name, changed))
        else:
            self.report({'INFO'}, "%s follows the global everywhere again (%d override(s) removed)"
                        % (root.name, changed))
        return {'FINISHED'}



def characters_on_shader(context, manifest_id, exclude=None):
    """`[root]` for the characters whose copies were made from `manifest_id`, minus `exclude`."""
    found = []
    for root, _objects, copies in all_characters(context):
        if root is exclude:
            continue
        for material in copies:
            manifest = shader_of(material, context)
            if (manifest or {}).get("id") == manifest_id:
                found.append(root)
                break
    return found


def copy_setting_values(source_root, targets):
    """Write every setting `source_root` holds onto each root in `targets`. Returns `(root_count, value_count)`."""
    written = 0
    for target in targets or []:
        for key in KEYS:
            setting = SETTING_BY_KEY[key]
            value = read_value(source_root, key, setting)
            if value is None:
                continue
            try:
                write_value(target, key, value)
                written += 1
            except (TypeError, AttributeError):
                continue
    return len(targets or []), written


def _copy_targets(context, scope):
    """`(source root, [target roots], manifest id)` for one of the two copy scopes, or `(root, None, id)`."""
    root, _objects = character_objects(context)
    if root is None:
        return None, None, None
    catalogs = all_characters(context)
    source_id = None
    for candidate, _meshes, copies in catalogs:
        if candidate is not root:
            continue
        for material in copies:
            manifest = shader_of(material, context)
            if manifest is not None:
                source_id = manifest.get("id")
                break
    if scope == 'all':
        return root, characters_on_shader(context, source_id, exclude=root), source_id
    selected = {root_object(obj) for obj in context.selected_objects if obj is not None}
    selected.discard(root)
    selected.discard(None)
    # Selected *and* on this shader, which is what the button's own description promises. A selected uma wearing
    # another shader is not a target: assigning an ID property creates it, so copying onto her leaves rows for a
    # shader she has no copies of, and the panel then offers settings that nothing of hers draws.
    targets = [candidate for candidate in characters_on_shader(context, source_id, exclude=root)
               if candidate in selected]
    return root, targets, source_id


def _run_copy(operator, context, scope):
    """The body both copy buttons share: this character's values onto the other characters on its shader."""
    root, targets, manifest_id = _copy_targets(context, scope)
    if root is None:
        operator.report({'ERROR'}, "Select a uma first (her root empty, mesh or armature)")
        return {'CANCELLED'}
    if not targets:
        operator.report({'WARNING'}, "No other uma on this shader was found to copy the values to"
                        if scope == 'all' else "No other uma on this shader is selected")
        return {'CANCELLED'}
    # The table is module-global and left wherever the last panel draw or operator pointed it, so pressing either of
    # these after a draw of *another* shader's block would walk that block's key list: a key the source does not hold
    # reads as None and is skipped, so the button copies its shared keys and reports the rest as nothing to do.
    operator_table(context, manifest_id)
    characters, values = copy_setting_values(root, targets)
    _settle(context, root, *targets)
    print("[uma_addon] %s: %d value(s) copied from %r to %d character(s) on %s: %s"
          % (TAG, values, root.name, characters, manifest_id,
             ", ".join(sorted(target.name for target in targets))))
    operator.report({'INFO'}, "Copied %d value(s) to %d uma(s)" % (values, characters))
    return {'FINISHED'}


class UmaShaderCopyToAll(bpy.types.Operator):
    """Give every other character wearing this shader the values this one has."""

    bl_idname = "uma.shader_copy_to_all"
    bl_label = "Copy settings to all umas on this shader"

    def execute(self, context):
        return _run_copy(self, context, 'all')


class UmaShaderCopyToSelected(bpy.types.Operator):
    """Give the selected characters that wear this shader the values this one has."""

    bl_idname = "uma.shader_copy_to_selected"
    bl_label = "Copy settings to selected umas"

    def execute(self, context):
        return _run_copy(self, context, 'selected')



class ShaderControlResetRow(Operator):
    """Put one setting back: to the global's value here, or to the shader's own default globally"""
    bl_idname = "uma.shader_reset_row"
    bl_label = "Reset this setting"
    bl_options = {'REGISTER', 'UNDO'}

    key: StringProperty(name="Setting")
    local: BoolProperty(name="This uma", default=True)
    shader: StringProperty(name="Shader")

    def execute(self, context):
        _manifest, sun = operator_table(context, self.shader)
        setting = SETTING_BY_KEY.get(self.key)
        if setting is None:
            self.report({'ERROR'}, "Unknown shading setting %r" % self.key)
            return {'CANCELLED'}
        if sun is None:
            self.report({'ERROR'}, "No uma shader in this scene yet")
            return {'CANCELLED'}
        if not self.local:
            write_value(sun, self.key, setting["default"])
            _settle(context, sun)
            self.report({'INFO'}, "%s back to the shader's own default (%s)"
                        % (setting_label(setting), setting["default"]))
            return {'FINISHED'}
        root, _objects = character_objects(context)
        if root is None:
            self.report({'ERROR'}, "Select a uma first")
            return {'CANCELLED'}
        ensure_properties(root, (self.key,), inherit=True)
        value = read_value(sun, self.key, setting)
        write_value(root, self.key, value if value is not None else setting["default"])
        _settle(context, sun, root)
        self.report({'INFO'}, "%s: %s is back to the global value" % (root.name, setting_label(setting)))
        return {'FINISHED'}


class ShaderControlResetSection(Operator):
    """Put a whole group back: all of it on the global here, or all of it at the defaults globally"""
    bl_idname = "uma.shader_reset_section"
    bl_label = "Reset this group"
    bl_options = {'REGISTER', 'UNDO'}

    section: StringProperty(name="Group")
    local: BoolProperty(name="This uma", default=True)
    shader: StringProperty(name="Shader")

    def execute(self, context):
        _manifest, sun = operator_table(context, self.shader)
        keys = section_keys(self.section)
        if not keys:
            self.report({'ERROR'}, "Unknown shading group %r" % self.section)
            return {'CANCELLED'}
        if sun is None:
            self.report({'ERROR'}, "No uma shader in this scene yet")
            return {'CANCELLED'}
        if not self.local:
            for key in keys:
                write_value(sun, key, SETTING_BY_KEY[key]["default"])
            _settle(context, sun)
            self.report({'INFO'}, "%d setting(s) in %s back to the shader's own defaults"
                        % (len(keys), self.section))
            return {'FINISHED'}
        root, _objects = character_objects(context)
        if root is None:
            self.report({'ERROR'}, "Select a uma first")
            return {'CANCELLED'}
        ensure_properties(root, keys, inherit=True)
        for key in keys:
            write_value(root, key, INHERIT if SETTING_BY_KEY[key]["kind"] == "number" else (INHERIT,) * 4)
        _settle(context, sun, root)
        self.report({'INFO'}, "%s follows the global again for all %d setting(s) in %s"
                    % (root.name, len(keys), self.section))
        return {'FINISHED'}


class ShaderControlSection(Operator):
    """Show or hide one group of shading settings in the panel"""
    bl_idname = "uma.shader_section"
    bl_label = "Show or hide this group of settings"
    bl_options = {'INTERNAL'}

    index: IntProperty(name="Group", default=0)
    all_uma: BoolProperty(name="All umas", default=True)
    shader: StringProperty(name="Shader")

    def execute(self, context):
        scene_props = getattr(context.scene, "uma_scene", None)
        if scene_props is None:
            return {'CANCELLED'}
        # An empty `shader` means "the scene's choice", which is what a script (or the panel of a build before the
        # per-shader blocks) passes: without that fallback the toggle would store its bit under a shader that no
        # block reads, and folding a group would silently do nothing.
        shader_id = self.shader or TABLE_ID
        # a bitmask *per shader* rather than a dozen booleans: the sections come from the settings table, so the
        # number of them is not a constant this file should have to name twice, and two shaders' blocks fold
        # independently (`_set_section_mask`)
        bit = 1 << max(0, min(int(self.index), 30))
        mask = _section_mask(scene_props, shader_id, self.all_uma) ^ bit
        _set_section_mask(scene_props, shader_id, self.all_uma, mask)
        return {'FINISHED'}


# --- the panel -----------------------------------------------------------------------------------------
#
# The panel is a *view* of the properties, never a second copy of them: every row is `layout.prop(host,
# '["uma_shader_x"]')` on the object the drivers read, so there is nothing to sync and the whole mechanism keeps
# working with the extension switched off. That is also why the grouping and the order live here rather than in the
# data - Blender's own Custom Properties list can neither be grouped nor ordered (it sorts, and the only handle on
# a property offers `as_dict/clear/update/update_from`), so a panel is the only place this can come from.
#
# What the panel shows follows the **selection** (the user's request): with an object of a character's hierarchy
# selected - her root empty, her mesh, her armature - it shows *her* values; otherwise it shows the global ones.
# The two views are never on screen together, and the `This uma` / `Global` row switches between them for the case
# of wanting the global while a character is selected.

def override_count(root):
    """How many of this character's settings are her own rather than following the global."""
    if root is None:
        return 0
    count = 0
    for key in KEYS:
        setting = SETTING_BY_KEY[key]
        if not is_inheriting(read_value(root, key, setting), setting):
            count += 1
    return count


def _differs(value, reference, setting):
    """Does a value differ from a reference one, with a tolerance that suits a slider?"""
    if value is None or reference is None:
        return False
    if setting["kind"] == "colour":
        return any(abs(float(a) - float(b)) > 1e-6 for a, b in zip(value, reference))
    return abs(float(value) - float(reference)) > 1e-6


def _draw_global_row(layout, host, key, shader_id=""):
    """One global row: the setting's own name, its value, and a reset once it is no longer the shader's default."""
    setting = SETTING_BY_KEY[key]
    if key not in host.keys():
        # the deferred seeding has not run yet: skip the row rather than ask Blender to draw a property that is not
        # there (a missing ID property is not a value, it is a TypeError from `prop`)
        return
    row = layout.row(align=True)
    row.prop(host, '["%s"]' % key, text=setting_label(setting), slider=setting["kind"] == "number")
    if _differs(read_value(host, key, setting), setting["default"], setting):
        reset = row.operator(ShaderControlResetRow.bl_idname, text="", icon='LOOP_BACK')
        reset.key = key
        reset.local = False
        reset.shader = shader_id


def _draw_override_row(layout, root, host, key, shader_id=""):
    """One row for the character: the follow/override padlock, the name, the value or `global`, and a reset.

    The reset appears only when an override differs from the global it replaced - "I moved this one and want it
    back" - which keeps the common case (following) to a name and the word `global`.
    """
    setting = SETTING_BY_KEY[key]
    value = read_value(root, key, setting)
    inheriting = is_inheriting(value, setting)
    row = layout.row(align=True)
    operator = row.operator(ShaderControlOverride.bl_idname, text="",
                            icon='LOCKED' if inheriting else 'UNLOCKED', emboss=False)
    operator.key = key
    operator.shader = shader_id
    row.label(text=setting_label(setting))
    if inheriting:
        row.label(text="global")
        return
    row.prop(root, '["%s"]' % key, text="", slider=setting["kind"] == "number")
    if _differs(value, read_value(host, key, setting), setting):
        reset = row.operator(ShaderControlResetRow.bl_idname, text="", icon='LOOP_BACK')
        reset.key = key
        reset.local = True
        reset.shader = shader_id


def _layout_key():
    """Which section list this shader has, as a string a stored fold mask can be checked against.

    A mask is a *bit per section index* (`_draw_section_block`: `mask & (1 << index)`), so it is only meaningful
    against the list it was made on. 2.36.0 removed the `Wet & Dirt` section, which sat before `Decals` in
    `spork-1.0` - every section after it moved down one, and a mask saved before that would fold the block that
    moved into its place (silently, and only for scenes that had folded something). Recording the list with the
    mask turns "the indices moved" from a wrong fold into an unfolded block, once.
    """
    return "|".join(SECTION_ORDER)


def _section_mask(scene_props, shader_id, all_uma):
    """The fold mask for one shader's blocks, or 0 when that shader has never been folded (or the list has moved)."""
    for entry in getattr(scene_props, "shader_sections", []):
        if entry.shader == (shader_id or ""):
            if getattr(entry, "layout", "") != _layout_key():
                return 0
            return int(entry.global_mask if all_uma else entry.uma_mask)
    return 0


def _set_section_mask(scene_props, shader_id, all_uma, mask):
    """Store one shader's fold mask, creating its entry the first time."""
    entry = next((entry for entry in getattr(scene_props, "shader_sections", [])
                  if entry.shader == (shader_id or "")), None)
    if entry is None:
        entry = scene_props.shader_sections.add()
        entry.shader = shader_id or ""
    entry.layout = _layout_key()
    if all_uma:
        entry.global_mask = int(mask)
    else:
        entry.uma_mask = int(mask)


def operator_table(context, shader_id=None):
    """Point the table at the shader an operator acts on, and return `(manifest, host)`.

    Every button the panel draws carries the shader of the block it was drawn in, because with two shaders in one
    scene the same button exists twice and each has to act on its own shader's settings *and* its own host empty -
    `sun_object()` would answer with the scene's choice, which is a different block.
    """
    manifest = None
    if shader_id:
        manifest, _problems = ShaderManifest.load(shader_id)
    if manifest is None:
        manifest, _problems = ShaderManifest.active(context)
    use_table(context, manifest=manifest)
    return manifest, shader_host(context, manifest)


def _draw_section_header(layout, scene_props, section, index, all_uma, shader_id):
    """The group's header: the fold toggle, and a reset for the whole group. Returns whether it is folded."""
    mask = _section_mask(scene_props, shader_id, all_uma)
    collapsed = bool(mask & (1 << index))
    header = layout.row(align=True)
    toggle = header.operator(ShaderControlSection.bl_idname, text=section, emboss=False,
                             icon='TRIA_RIGHT' if collapsed else 'TRIA_DOWN')
    toggle.index = index
    toggle.all_uma = all_uma
    toggle.shader = shader_id or ""
    reset = header.operator(ShaderControlResetSection.bl_idname, text="", icon='LOOP_BACK')
    reset.section = section
    reset.local = not all_uma
    reset.shader = shader_id or ""
    return collapsed


def _draw_global_block(layout, host, scene_props, manifest=None):
    """Every global value of one shader, grouped the way that shader groups them."""
    shader_id = (manifest or {}).get("id") or TABLE_ID
    for index, section in enumerate(SECTION_ORDER):
        if _draw_section_header(layout, scene_props, section, index, True, shader_id):
            continue
        for key in section_keys(section):
            _draw_global_row(layout, host, key, shader_id)


def _draw_local_block(layout, root, host, scene_props, manifest=None):
    """One character's own values for one shader: the master switch, then the same groups - once she has any.

    **Nothing but the switch until she has values of her own** (the user's request). Every setting starts at
    `follows the global`, so a character who has not been given her own values would otherwise draw twelve rows of
    a padlock, a name and the word `global` - a block of controls that cannot do anything, twice over in a two-shader
    scene. The rows appear the moment `This uma has her own values` is switched on (or one row's padlock is clicked
    in a scene where the switch is already on), and they go away again when the last one is put back on the global.
    """
    shader_id = (manifest or {}).get("id") or TABLE_ID
    overrides = override_count(root)
    row = layout.row(align=True)
    switch = row.operator(ShaderControlOverrideAll.bl_idname, text="This uma has her own values",
                          icon='CHECKBOX_HLT' if overrides else 'CHECKBOX_DEHLT', depress=bool(overrides))
    switch.on = not overrides
    switch.shader = shader_id
    if overrides:
        row.label(text="%d of %d set" % (overrides, len(KEYS)))
    else:
        row.label(text="follows the global")
        layout.label(text="Nothing of her own to set: switch this on to give her values", icon='INFO')
        return
    for index, section in enumerate(SECTION_ORDER):
        if _draw_section_header(layout, scene_props, section, index, False, shader_id):
            continue
        for key in section_keys(section):
            _draw_override_row(layout, root, host, key, shader_id)


def draw_shading_control(layout, context, switches=None):
    """The panel: which shader the scene uses, the mode line and its two buttons, then the values.

    The values are drawn **per shader**. With nothing selected, one box per shader a character in this scene is
    actually wearing (`shaders_in_use`), each labelled with its own name, its own settings and its own host - so a
    scene with two shaders gets two independently editable looks rather than one table with rows that do nothing.
    With a character selected, only *her* shader, because a row she cannot use is worse than no row (the user's
    choice, and the reason `shader_of` exists).

    `switches` is what the Shading panel draws directly under the chooser: the scene's own look switches (outlines,
    driver control, face normals, the joke toggle). They are the *scene's*, so this module does not know them; the
    panel passes a callable. Drawn here rather than after this function returns, because "under the selector" is
    above the aim/hook buttons and above every value table. A probe that measures this function's rows passes
    nothing and measures the rows it always has.
    """
    use_table(context)                      # the scene's shader: the chooser row and the mode line are about it
    sun = sun_object(context)
    scene_props = getattr(context.scene, "uma_scene", None)
    mode, drivers = status(context)

    # Which shader this scene shades with - one row, drawn from the manifests that are actually installed, so a
    # shader dropped into `operators/shaders/` appears here without a code change. Shading has to run again for it
    # to affect materials, and Hook up re-writes the drivers from its settings table, so those two sentences are in
    # the tooltip rather than in the panel. The label is the shader's `name` - the author's name for it, "Looper" or
    # "Spork" - because that is how the user asks for one; the version lives in the id and in the menu's tooltip.
    chooser = layout.row(align=True)
    chooser.label(text="Shader")
    if MANIFEST is None:
        chooser.label(text="no readable manifest", icon='ERROR')
    else:
        chooser.menu(ShaderControlMenu.bl_idname, text=MANIFEST.get("name") or TABLE_ID)
    for problem in MANIFEST_PROBLEMS:
        layout.label(text=problem, icon='ERROR')

    # The scene's own switches, immediately under the shader they apply to and above everything that acts on it.
    if switches is not None:
        switches(layout)

    # Where the shader's shading *direction* comes from: the Uma Sun empty and nowhere else, so aiming it at the
    # scene's own key light is what saves aligning it by hand. The button only, since 2.31.0: "aim it on every Shading
    # run" was a scene setting nobody used (the user: *"it's not used by anyone"*), so it is gone and the aim happens
    # when a user asks for it. (2.23.0 also patched the shader's world-light option here; 2.23.1 took that back out -
    # see docs/WORLD_LIGHT_INFLUENCE.md - so what is left touches no shader.)
    if WorldLight is not None and scene_props is not None:
        layout.operator(ShaderControlAimSun.bl_idname, text="Aim the Uma Sun at the key light", icon='TRACKER')

    row = layout.row(align=True)
    row.operator(ShaderControlHook.bl_idname, icon='DRIVER')
    row.operator(ShaderControlBake.bl_idname, icon='FREEZE')
    if mode == "driven":
        layout.label(text="Following the global values (%d driver(s))" % drivers, icon='CHECKMARK')
    elif mode == "baked":
        layout.label(text="Baked into the materials - the sliders do nothing until Hook up is run again",
                     icon='ERROR')
    else:
        layout.label(text="No uma shader here yet: run Shading on a character", icon='INFO')

    if sun is None or scene_props is None:
        return

    # Which character the panel is showing: `panel_character` reads the *selection*, so deselecting everything
    # goes back to the global values even though Blender keeps an active object (the user's report).
    character, materials = panel_character(context)
    in_use = shaders_in_use(context, materials if materials else None)

    if character is not None and materials:
        # her own copy decides which shader this block is about - not the scene's choice, which may be another one
        manifest = shader_of(sorted(materials, key=lambda item: item.name)[0], context)
        use_table(context, manifest=manifest)
        host = shader_host(context, manifest)
        box = layout.box()
        box.label(text="Shading for %s - %s" % (character.name, (manifest or {}).get("name") or TABLE_ID),
                  icon='OBJECT_DATA')
        if len(materials) != 1:
            box.label(text="%d shader material(s) in this character" % len(materials))
        if len(in_use) > 1:
            box.label(text="She also wears %d other shader(s); select her other copy to set those"
                      % (len(in_use) - 1), icon='INFO')
        _draw_host_note(box, host, manifest)
        if host is None:
            box.label(text="No sun empty for %s in this scene" % TABLE_ID, icon='ERROR')
            return
        ensure_properties_from_draw(host, KEYS)
        ensure_properties_from_draw(character, KEYS, inherit=True)
        _draw_local_block(box, character, host, scene_props, manifest)
        return

    drawn = 0
    for shader_id, manifest in in_use.items():
        use_table(context, manifest=manifest)
        host = shader_host(context, manifest)
        box = layout.box()
        box.label(text="%s - %d setting(s)" % ((manifest or {}).get("name") or shader_id, len(SETTINGS)),
                  icon='SHADING_RENDERED')
        _draw_host_note(box, host, manifest)
        if host is None or not SETTINGS:
            continue
        ensure_properties_from_draw(host, KEYS)
        _draw_global_block(box, host, scene_props, manifest)
        drawn += 1

    if not drawn:
        box = layout.box()
        box.label(text="No uma shader here yet: run Shading on a character", icon='INFO')
    hint = layout.box()
    # a better sentence than "select a uma" when the active object *is* a uma with no shader yet
    active_root, active_objects = character_objects(context)
    if active_root is not None and active_objects and not character_materials(active_objects):
        hint.label(text="%s has no uma shader yet - run Shading on her" % active_root.name, icon='INFO')
    else:
        hint.label(text="Select a uma (her root empty, mesh or armature) for her own values", icon='INFO')


def _draw_host_note(layout, host, manifest):
    """Say which shader a host's settings were made for, when it is not the one the block is about."""
    shader_id = (manifest or {}).get("id")
    made_for = host.get(ShaderManifest.SOURCE_PROPERTY) if host is not None else None
    if made_for and shader_id and made_for != shader_id:
        layout.label(text="The drivers on %s were made for %s - Hook up to move them to %s"
                     % (host.name, made_for, shader_id), icon='INFO')
