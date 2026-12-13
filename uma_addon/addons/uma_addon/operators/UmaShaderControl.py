"""One control for every uma's shading: the values are the character's own, and her copies read them.

Why it exists
-------------
The Uma Shader ignores scene lighting: its brightness comes from the `* Intensity` inputs of the `Uma Shader`
node group, and `Shading` makes **one material copy per shader-able slot** (docs/RIGIFY_CHAINS_HANDOFF.md 9as.2).
So a scene with four characters and eight copies each has thirty-two places where "Diffuse Intensity" lives, and
matching them by hand is what this replaces.

How it works
------------
Every setting is a driver on the socket of every copy, reading **that character's own value**:

    nodes["Group"].inputs[i].default_value   <-   ["uma_shader_x"] on her root empty

* the values are ID properties on the character's **own root empty** (the empty mmd_tools makes for the model,
  named after it), so three characters on three shaders are three independent looks in one file and moving one
  character's slider moves nothing else;
* each driver is `AVERAGE` over **one** variable, which Blender evaluates without a Python call per frame;
* the `Uma Sun [DO NOT DELETE]` empty carries **no values**: it is the shader's light direction and nothing else. A
  file saved while it still carried them is cleaned up by `hook`, because nothing reads them.

Measured, not assumed (`shader_driver_eval_check.py`, `shader_control_check.py`, `shader_colour_driver_check.py`):

* a driver on a shader group's input socket follows the property it points at - 0.5 -> 0.5, 2.0 -> 2.0;
* **a colour socket takes four drivers, one per channel.** `driver_add` on the 4-float path returns four curves,
  and a single driver whose variable is the whole array reads `[0, 0, 0, 0]` - so colours are driven channel by
  channel and there is no cheaper route;
* the count follows the shader's table: **257 drivers over the 8 copies of a shaded 1001 under
  `umashader-0.2.6`, 332 over the 23 copies of a file that also carries the eye graph.** The expression this
  replaced cost a Python call per setting per copy per frame; `AVERAGE` over one variable costs none;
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
#: `"derived"` when the rows came from the groups the copies wear, `"stated"` when they are the manifest's own rows.
TABLE_MODE = "stated"
#: What the derivation said about itself. An empty table here is a panel to explain, not a panel to draw.
TABLE_PROBLEMS = []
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


def stated_rows(manifest):
    """The manifest's own rows, leaving out the ones that cannot be a control.

    An override row may carry nothing but the socket it addresses and the property name it keeps, taking its kind and
    default from the interface - which is only there when there is something to derive from. With no library in the
    scene there is not, and a row the panel would raise on is left out instead of drawn.
    """
    return tuple(row for row in (manifest or {}).get("settings") or ()
                 if isinstance(row, dict) and row.get("kind") and "default" in row)


def table_for(manifest, roles=None):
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
    * `group_hints`: the node-group names this shader's copies wear, from `shader_group_names` - the one place the
      `Uma Shader` fallback lives. An eye copy wears no group this shader names, so group-input rows do not reach it
      and its controls are the rows that name a node inside it. **Not optional**: a table that resolved the hints as
      `or ()` left every group-input row with no node to drive while `Umashader` still found the group.
    * `library_materials` and `collection_hint`: the shader library's own materials and the collection its helper
      objects live in. `Shading` appends an "Icosphere of Materials" collection whose sphere carries the library's
      master materials as slots - a mesh with a material that has a `Uma Shader` group node, i.e. exactly what a
      character looks like from the outside. It is not one: it has no textures, no root empty of its own and nothing
      to override, and counting it as a character gave it a set of drivers and made it the seed for the global look
      (measured: 288 drivers where 252 were expected, and the global seeded from the master material's own
      defaults).
    * `mode`, `problems` and `report`: `"derived"` when the rows were built from the interfaces in `roles`, `"stated"`
      when the manifest's own `settings` are the table. `problems` is what the derivation says about a table it could
      not build: those rows are still dropped, and the panel draws the sentences rather than a page of sliders that
      drive nothing.
    """
    manifest = manifest or {}
    problems, report = [], {}
    if roles is None:
        settings, mode = stated_rows(manifest), "stated"
    else:
        derived, report = ShaderManifest.derive_table(manifest, roles)
        problems = ShaderManifest.derivation_problems(manifest, roles, derived, report)
        # The rows that did derive are kept even when the derivation has something to report: they are what works, and
        # what is missing is named in `problems`. There is no longer a whole table in the file to fall back to - the
        # manifest states overrides - so swapping to it would trade a panel with a red line for a blank one.
        settings, mode = tuple(derived), "derived"
    materials = manifest.get("role_materials") or {}
    # Not settings: a menu's value is not animatable and no ID property can hold a choice, so these are drawn from the
    # copies instead (`_draw_choices`). Derived in the same table so the two halves cannot disagree about which menu
    # sockets a character's copies offer.
    choices = ShaderManifest.derive_choices(manifest, roles) if roles is not None else []
    return {
        "id": manifest.get("id") or "",
        "settings": settings,
        "choices": tuple(choices),
        "by_key": {row["key"]: row for row in settings},
        # a row either names a socket on the copy's shader group (`input`) or a node *inside* the copy (`target`), so
        # this index is built from the rows that do have an `input` rather than from all of them
        "by_input": {row["input"]: row for row in settings if row.get("input")},
        "keys": tuple(row["key"] for row in settings),
        "sections": tuple(dict.fromkeys(row["section"] for row in settings)),
        "numeric": tuple(row["key"] for row in settings if row.get("kind") == "number"),
        "colours": tuple(row["key"] for row in settings if row.get("kind") == "colour"),
        "sun": manifest.get("sun") or "Uma Sun",
        # Resolved by the one function that owns the rule, not by `or ()`: a manifest that omits `group_hints` used to
        # leave this empty here while `Umashader` fell back to `Uma Shader`, so every group-input setting lost its driver
        # and nothing said so - the properties stayed plain numbers and the panel wrote values no node read.
        "group_hints": shader_group_names(manifest),
        "library_materials": tuple(materials.values()),
        "collection_hint": manifest.get("collection") or "",
        "mode": mode,
        "problems": problems,
        "report": report,
    }


#: The table one (shader, set of role interfaces) resolved to, so a redraw derives nothing and two draws of one
#: character hand out the same rows and the same order.
_TABLES = {}


def _fingerprint(roles):
    """A signature of one set of role interfaces: their order, names, types, defaults and fed sockets."""
    return tuple((role, tuple((name, socket.get("type"), repr(socket.get("default")))
                              for name, socket in interface.items()), tuple(sorted(fed)))
                 for role, interface, fed in roles)


def cached_table(manifest, roles):
    """`table_for`, memoised by what the interfaces say - so a library edit re-derives and a redraw does not.

    `roles=None` is "there was nothing to derive from" and `roles=[]` is "what was offered offered no group". They are
    different tables - one of them is a fault to report - so they do not share an entry.
    """
    key = ((manifest or {}).get("id") or "", None if roles is None else _fingerprint(roles))
    table = _TABLES.get(key)
    if table is None:
        table = _TABLES[key] = table_for(manifest, roles)
    return table


def shader_group_names(manifest=None):
    """The node-group names a shaded material can wear: `group_hints`, then a part's own `group`, then `Uma Shader`.

    The fallback is not decoration - `Umashader.shader_group_names` has always had it and this module used to not, so a
    manifest naming no hints drove nothing while the shading run itself still found the group. One rule, in the module
    both halves already import, is what stops the two from disagreeing again.
    """
    hints = [hint for hint in ((manifest or {}).get("shader_group") or []) if hint]
    if hints:
        return tuple(hints)
    for part in (manifest or {}).get("bodyparts") or []:
        if part.get("group"):
            return (part["group"],)
    return ("Uma Shader",)


def use_table(context=None, manifest=None, materials=None):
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

    `materials` is the copies the table is derived from, so a character's panel is built from the groups **she**
    wears. Without them the library's own masters stand in - what any copy of this shader will offer - and with
    neither in the scene the manifest's own rows are the table, which is what every build before the derivation did.
    """
    global MANIFEST, MANIFEST_PROBLEMS, TABLE_ID, TABLE_MODE, TABLE_PROBLEMS
    global SETTINGS, SETTING_BY_KEY, SETTING_BY_INPUT, KEYS, SECTION_ORDER, NUMERIC_KEYS, COLOUR_KEYS, CHOICES
    global SUN_NAME, GROUP_HINTS, LIBRARY_MATERIALS, LIBRARY_COLLECTION_HINT
    if manifest is None:
        MANIFEST, MANIFEST_PROBLEMS = ShaderManifest.active(context)
    else:
        MANIFEST = manifest
        MANIFEST_PROBLEMS = ShaderManifest.load((manifest or {}).get("id"))[1]
    # A shader whose library was saved by a newer Blender is missing from the chooser on purpose, and the panel says so
    # rather than leaving a list that is quietly one shorter than the folder.
    MANIFEST_PROBLEMS = list(MANIFEST_PROBLEMS) + [reason for _id, _name, reason in ShaderManifest.unavailable()]
    # `None` is "nothing offered itself to derive from" - the import-time call, a scene the library has not reached
    # yet, or a character whose copies were made for another shader - which is the manifest's own table and not a
    # fault. An empty list is a derivation that ran and found no group, and `table_for` reports that one.
    if materials:
        mine = [material for material in materials if ShaderManifest.belongs_to(material, MANIFEST)]
        roles = roles_for(mine, MANIFEST) if mine else None
    elif context is not None:
        roles = master_roles(context, MANIFEST)
    else:
        roles = None
    table = cached_table(MANIFEST, roles)
    TABLE_ID = table["id"]
    TABLE_MODE = table["mode"]
    TABLE_PROBLEMS = list(table["problems"])
    SETTINGS = table["settings"]
    SETTING_BY_KEY = table["by_key"]
    SETTING_BY_INPUT = table["by_input"]
    KEYS = table["keys"]
    SECTION_ORDER = table["sections"]
    NUMERIC_KEYS = table["numeric"]
    COLOUR_KEYS = table["colours"]
    CHOICES = table["choices"]
    SUN_NAME = table["sun"]
    GROUP_HINTS = table["group_hints"]
    LIBRARY_MATERIALS = table["library_materials"]
    LIBRARY_COLLECTION_HINT = table["collection_hint"]
    return MANIFEST, MANIFEST_PROBLEMS


def describe():
    """One line naming the shader a run used and where its rows came from, for a report."""
    return "%s (%d setting(s), %s)" % (TABLE_ID or "no manifest", len(SETTINGS), TABLE_MODE)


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
    name = ((manifest or {}).get("role_materials") or {}).get(role)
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
    """The sun inside one shader's own library collection: the empty its light *direction* comes from.

    Every library brings one. With one shader in a scene this is the sun `sun_object()` finds; with two it is the
    one that belongs to the shader being aimed, rather than whichever sun the scene happens to hold. It carries no
    settings - the values are the characters' own - so this is asked for aiming and for reporting, not for data.
    """
    host = _find_sun(library_collection(context, (manifest or {}).get("id")))
    if host is not None:
        return host
    # Aiming one shader's light with another shader's sun is not a fallback worth having in silence: the direction
    # then comes from an object that belongs to a different library. Said once per shader.
    name = (manifest or {}).get("id") or "?"
    if name not in _REPORTED_MISSING_HOSTS:
        _REPORTED_MISSING_HOSTS.add(name)
        named = (manifest or {}).get("sun") or SUN_NAME
        borrowed = _find_sun()
        print("[uma_addon] %s names no %r in its own library%s"
              % (name, named,
                 "; the scene's %r is standing in" % borrowed.name if borrowed is not None
                 else ", so its light has no direction to aim"))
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
    source = material.get(ShaderManifest.SOURCE_PROPERTY)
    manifest = MANIFEST
    if source:
        manifest, _problems = ShaderManifest.load(source)
    # **One rule, both paths.** The derivation (`roles_for`) and the drivers (`hook`) have to agree about which graph a
    # copy's role wears, or the panel draws a row that no driver ever reaches: measured on Looper's shell material,
    # whose role wears `Umaviewer Outline material` - a name no manifest lists - where the rows derived from the copy
    # and this function answered with nothing, so `hook` walked straight past it.
    return shader_groups_of(material, manifest, role=material_role(material))


#: Groups this add-on injects into a material for its own reasons and that are **not** a shader. `Fix mini` appends
#: `MiniUma Face Selector` inside each face material and its two sockets are read from the **data panel** (Object Data >
#: Mini Uma Face); deriving rows from it put them in the shading panel as settings that drive nothing. Named here rather
#: than filtered by shape because the add-on is the only thing that knows which groups it built.
NOT_A_SHADER_GROUP = ("MiniUma Face Selector",)


def shader_groups_of(material, manifest=None, role=None):
    """Every node this material wears as `manifest`'s shader for `role`, in the order the manifest declares them.

    A role may wear more than one graph - the eye's cry controls on one group and its highlight colours on another - so
    this is the list form of `shader_group_of`. Resolved from the manifest under examination rather than from the copy's
    tag, because a library **master** carries no `uma_shader_source`: asking `shader_nodes` about one answers for
    whichever shader the scene has active, and a table derived from the wrong library is every row wrong at once with
    nothing raised. A node matching no declared name is skipped rather than guessed at.
    """
    if material is None or getattr(material, "node_tree", None) is None:
        return []
    manifest = MANIFEST if manifest is None else manifest
    role = (material_role(material) if role is None else role) or "default"
    names = ShaderManifest.groups_by_role(manifest).get(role) or shader_group_names(manifest)
    found = []
    for name in names:
        for node in material.node_tree.nodes:
            if node.type == 'GROUP' and node.node_tree is not None and _hint_matches(node.node_tree.name, (name,)):
                if node not in found:
                    found.append(node)
    if not found and role != "default" and (manifest.get("role_materials") or {}).get(role):
        # The role has its own master material and the manifest's group list does not name that master's graph - a
        # third-party shell is exactly this case (`Uma Outline Material` wears `Umaviewer Outline material`, which no
        # manifest lists). Derive from what the master itself wears, so a role needs no manifest line for the graph the
        # author never wrote down. Only for a role the manifest gives a master: otherwise a helper group would become
        # a page of controls for the default role. And never a group this add-on injected for its own purposes - the
        # chibi classifier is read from the data panel, and taking it here put its two sockets in the shading panel.
        found = [node for node in material.node_tree.nodes
                 if node.type == 'GROUP' and node.node_tree is not None
                 and not node.node_tree.name.startswith(NOT_A_SHADER_GROUP)]
    return found


def shader_group_of(material, manifest=None, role=None):
    """The node this material wears as `manifest`'s shader: its role's own `groups` entry first, then its hints.

    The first of `shader_groups_of` - the group that owns the role's name - for the callers that need one node: what a
    copy is tagged with, and which tree to draw. A role wearing several groups has its controls derived from all of
    them.
    """
    found = shader_groups_of(material, manifest, role=role)
    return found[0] if found else None


def interface_of(node):
    """`{socket name: {type, default, min, max, description, panel}}` for one group node's inputs, in their order.

    Everything is copied out as a plain Python value: an interface item's `default_value` is a **live RNA array**, so a
    table that keeps one holds a reference into the node tree, and anything that compares or writes out a colour default
    gets an object where four numbers belong.
    """
    found = {}
    for item in node.node_tree.interface.items_tree:
        if getattr(item, "item_type", "SOCKET") != 'SOCKET' or getattr(item, "in_out", None) != 'INPUT':
            continue
        default = getattr(item, "default_value", None)
        if isinstance(default, str):
            # A menu socket's default is its chosen item's *name* and a string socket's is its text. Iterating one
            # yields characters: `float('L')` raises `ValueError`, and an empty default silently gives `()` - neither
            # is the value, and one of them took the whole panel down. Neither type is a knob (`SOCKET_KINDS`), so text
            # is copied out as text.
            pass
        else:
            try:
                default = tuple(float(component) for component in default)
            except (TypeError, ValueError):
                # No default value may take the panel down: this read is the first thing every derivation does, and a
                # raise here reached `draw_shading_control` and `hook()` with nothing between them and the UI.
                pass
        found[item.name] = {"type": getattr(item, "socket_type", "?"),
                            "default": default,
                            "min": getattr(item, "min_value", None),
                            "max": getattr(item, "max_value", None),
                            "description": getattr(item, "description", "") or "",
                            "panel": getattr(getattr(item, "parent", None), "name", "") or ""}
    return found


def fed_sockets(node):
    """The sockets this material wires something into: data flowing in, which no interface row can make a knob."""
    return {socket.name for socket in node.inputs if socket.is_linked}


def _role_order(role):
    """`default` first, then by name - the order rows are taken in, and so the order collisions are decided in."""
    return (role != "default", role)


def roles_for(materials, manifest=None):
    """`[(role, interface, fed)]` for the roles these material copies play, one entry per role.

    The role comes from the copy's own tag, which `Shading` writes. Read from the first copy that wears the shader's
    group: a copy is the master's node tree, so two copies of one role offer one interface. A role with no group node -
    the eye and the decal, whose controls live *inside* them - has nothing to derive from, and its rows stay the
    manifest's own.

    **A copy of another shader is skipped.** Both shipped libraries carry a group called `Eye Controls`, so a group
    *name* alone lets a copy of Spork answer for Looper: asked for Looper's table, a character wearing Spork resolved
    the eye and decal roles from Spork's groups and reported Looper's own rows as missing from them. The tag is what
    says whose copy it is, and it is written for exactly this reason.
    """
    mine = [material for material in materials or [] if ShaderManifest.belongs_to(material, manifest)]
    return _roles_from([(material_role(material) or "default", material) for material in mine], manifest)


def _roles_from(role_materials, manifest=None):
    """`roles_for`'s body, over `(role, material)` pairs - the role stated rather than read, as masters need."""
    found = {}
    for role, material in role_materials or []:
        if role in found:
            continue
        nodes = shader_groups_of(material, manifest, role=role)
        if not nodes:
            continue
        # Several groups on one role are one interface: first name wins, and a socket only counts as fed when every
        # group offering it wires something into it, so a control the free group offers is not lost to a link elsewhere.
        found[role] = ShaderManifest.merge_interfaces(
            [(interface_of(node), fed_sockets(node)) for node in nodes])
    return [(role,) + found[role] for role in sorted(found, key=_role_order)]


def master_roles(context, manifest=None):
    """`roles_for` over the library's own masters: what any copy of this shader will offer, before one is made.

    `None` when the scene holds no library for this shader - there is nothing to derive from yet, which is the state
    before the first `Shading` run and not a fault. An empty list is a library that offers no group this shader names.
    """
    manifest = MANIFEST if manifest is None else manifest
    collection = library_collection(context, (manifest or {}).get("id"))
    if collection is None:
        # A library appended by something other than `Shading` carries no tag, and `library_collection` answers an
        # untagged collection only for the shader the table is already pointed at - which is the *previous* one here.
        collection = library_collection(context, TABLE_ID)
    if collection is None:
        return None
    from . import Umashader      # local: Umashader imports this module back for the table
    return _roles_from(sorted(Umashader.library_masters(collection, manifest).items()), manifest)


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
    seen_slots = set()
    for obj in objects:
        if obj is None or is_library_object(obj) or not hasattr(obj, "material_slots"):
            continue
        for slot in obj.material_slots:
            material = slot.material
            if material is None or is_library_material(material) or material in found:
                continue
            seen_slots.add(material.name)
            if shader_nodes(material) or material.get(ShaderManifest.SOURCE_PROPERTY):
                found.append(material)
    # ...and the material the outline shells draw with, which is not always in a slot: a shell built with the
    # mechanisms in the library takes it from the modifier's own input. Without this the outline's controls appeared
    # only when something wearing that material happened to be selected, which is not how a user reaches them.
    # A library master is excluded by the `is_library_material` test above, which is what keeps one character's run
    # from driving the material every other character shares - re-running Outlines gives her a copy of her own.
    from . import Umashader                                    # local: that module imports this one back
    for material in Umashader.shell_materials_of(objects):
        if material is None or material in found or is_library_material(material):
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


def resolve_values(root=None):
    """What every setting comes out as on one character: her own value, or the shader's default.

    The drivers read `root["key"]` and nothing else, so this is what the sockets are expected to show. The caller
    points the table at her shader first (`use_table`), because the key list is the shader's. A value still at the
    inherit sentinel reads as the default, which is what a file saved before the values were the character's own
    holds until its next Hook up.
    """
    values = {}
    for setting in SETTINGS:
        key = setting["key"]
        value = read_value(root, key, setting) if root is not None else None
        if value is None or is_inheriting(value, setting):
            value = setting["default"]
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
    """True when a value is the `-1` sentinel a file saved before the values were the character's own can hold.

    Nothing writes it any more, and no driver falls back for it - an `AVERAGE` over one variable is that variable -
    so the sentinel is only ever read here, to be repaired into a real value.
    """
    if value is None:
        return True
    if setting["kind"] == "colour":
        return float(value[0]) < 0.0
    return float(value) < 0.0


def ensure_properties(obj, keys=None, seed=None):
    """Create the settings on `obj` if they are missing, with the UI metadata that makes them usable.

    An ID property is a bare number in Blender's Custom Properties panel until `id_properties_ui` gives it a
    range and a description, and the API needs the property to exist first - hence one function doing both. A new
    property starts at `seed`'s value for it, or at the shader's own default: a character's row is a value, never a
    "follow something else" state.

    `keys=None` rather than `keys=KEYS` on purpose: a default argument is bound when the function is *defined*, so
    a table that a scene can change would be frozen into it.

    `obj=None` is a scene with no such datablock yet - there is nothing to create the settings on, and the caller has
    nothing to do about it either, so this returns an empty list rather than raising (see `reorder_properties`).
    """
    if obj is None:
        return []
    keys = KEYS if keys is None else keys
    created = []
    for key in keys:
        setting = SETTING_BY_KEY[key]
        if key not in obj.keys():
            obj[key] = seed.get(key, setting["default"]) if seed else setting["default"]
            created.append(key)
    for key in keys:
        setting = SETTING_BY_KEY[key]
        update = {"description": setting.get("description", "")}
        if setting["kind"] == "colour":
            # subtype alone leaves a colour property with no range at all, and Blender's picker then cannot
            # clamp its value: give it 0..1 like a colour should have
            update.update(subtype='COLOR', min=0.0, max=1.0, soft_min=0.0, soft_max=1.0)
        else:
            update.update(min=setting.get("min", 0.0), max=setting.get("max", 8.0),
                          soft_min=setting.get("soft_min", 0.0), soft_max=setting.get("soft_max", 2.0))
        if key not in created and _already_described(obj, key, update):
            # nothing this call would write is missing, and the panel calls this on every redraw - a write that cannot
            # change anything is a write worth not making. The test is the *whole* metadata it would write, not the
            # description alone: a property first created by `write_value` carries no description **and no subtype**,
            # so comparing descriptions alone skipped exactly the rows that needed it and left a colour drawing as four
            # numbers (`Outline Color`, whose third-party socket has no description to differ by).
            continue
        try:
            obj.id_properties_ui(key).update(**update)
        except (TypeError, AttributeError, KeyError):
            # a Blender without id_properties_ui keeps working, the properties just draw as plain numbers
            pass
    return created


def _already_described(obj, key, update):
    """True when `update` would change nothing about `key`'s UI metadata."""
    try:
        current = obj.id_properties_ui(key).as_dict()
    except (TypeError, AttributeError, KeyError):
        return False
    for field, value in update.items():
        if field in ("min", "max", "soft_min", "soft_max"):
            other = current.get(field)
            if other is None or abs(float(other) - float(value)) > 1e-6:
                return False
        elif current.get(field) != value:
            return False
    return True


#: (object, keys) pairs whose properties a refused draw asked for and a timer is about to create.
_DEFERRED = set()


def seed_values(root, materials, settings=None):
    """`{key: value}` for the settings whose value on `root` is missing or still the inherit sentinel.

    The value comes from the **copy the character wears**: a copy is made from the library's master, so its own
    socket already carries what that material shows, and reading it is what keeps hooking up a no-op on screen. The
    copies are sorted by name so the choice is deterministic when several carry the same setting, and they are the
    character's *own* copies, so a row that lives inside the eye is seeded from the eye rather than from a body copy
    that has no such socket.
    """
    wanted = {}
    for setting in settings if settings is not None else SETTINGS:
        key = setting["key"]
        current = read_value(root, key, setting)
        if current is not None and not is_inheriting(current, setting):
            continue
        value = None
        for material in sorted(materials or [], key=lambda item: item.name):
            found = setting_targets(material, setting)
            if not found:
                continue
            socket = found[0][1]
            value = (tuple(float(component) for component in socket.default_value)
                     if setting["kind"] == "colour" else float(socket.default_value))
            break
        wanted[key] = setting["default"] if value is None else value
    return wanted


def seed_from_copies(root, materials, settings=None):
    """Give a character's rows their values, seeded from her copies. Returns the keys it wrote."""
    values = seed_values(root, materials, settings)
    if not values or root is None:
        return ()
    ensure_properties(root, tuple(values), seed=values)
    for key, value in values.items():
        write_value(root, key, value)
    return tuple(values)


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
        for rule in (MANIFEST or {}).get("bodyparts") or []:
            if rule.get("id") == part:
                return rule.get("role") or ""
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
            if found is None:
                continue
            # An invented control does not override a link: on a copy that wires this socket the link decides the
            # value, so a driver here would be one the panel moves and nothing downstream reads.
            if setting.get("derived") and found[1].is_linked:
                continue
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


def feeds_setting(material, setting):
    """True when this copy wires something into the row's socket, so it is a map's input here and not a knob."""
    if setting.get("target"):
        return False
    for node in shader_nodes(material):
        found = _named_socket(node, setting.get("input") or "")
        if found is not None and found[1].is_linked:
            return True
    return False


def _should_report(setting, material):
    """Whether an empty `setting_targets` is worth telling the user about, or is simply not this copy's business."""
    if setting.get("target"):
        # a targeted row applies to its own role; on that copy, no node found is a real fault
        return (setting.get("material") or "default") == material_role(material)
    # an invented row whose socket this copy feeds is not missing - the copy has a map there, by design
    if setting.get("derived") and feeds_setting(material, setting):
        return False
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
        # By the role, not by the copy's tag: a master carries no `uma_shader_source`, so `shader_nodes` answers it with
        # the default group's hints and reports the eye and decal roles as offering nothing at all - which switches off
        # the missing-socket report for exactly the controls those roles own.
        node = shader_group_of(material, manifest, role=role)
        offered[role] = set() if node is None else {socket.name for socket in node.inputs}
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

    # Every shader's table, so the keys below are each shader's own. The values are the character's: hers are seeded
    # from the copies she wears, which are made from the library's masters and therefore already show what the file
    # is meant to look like - hooking up changes nothing on screen.
    tables = []
    for manifest in shaders_in_use(context, every_material).values():
        use_table(context, manifest=manifest)
        if not SETTINGS:
            report["notes"].append("%s has no settings table, so there is nothing to drive"
                                   % ((manifest or {}).get("name") or (manifest or {}).get("id")))
            continue
        tables.append((manifest, tuple(KEYS)))
    for root, _objects, copies in characters:
        for manifest, _keys in tables:
            group = [copy for copy in copies
                     if (shader_of(copy, context) or {}).get("id") == (manifest or {}).get("id")]
            if not group:
                continue
            # Her own copies: the table is derived from the groups *she* wears, so a shader she does not wear has no
            # table here to derive and no fault to report.
            use_table(context, manifest=manifest, materials=group)
            seed_from_copies(root, group)

    # the property *order* Blender's own list shows: once per root over the union of the keys she wears (calling
    # `reorder_properties` per shader would move each shader's keys into their own order and undo the previous
    # shader's arrangement)
    union = []
    for manifest, keys in tables:
        use_table(context, manifest=manifest)
        union.extend(key for key in keys if key not in union)
    for root, _objects, _copies in characters:
        if reorder_properties(root, keys=tuple(union)):
            report["notes"].append("%s's values were moved into the shader's own order" % root.name)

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
    for root, _objects, copies in characters:
        entry = {"root": root.name, "materials": len(copies), "drivers": 0, "missing": [], "shaders": []}
        for material in copies:
            manifest = shader_of(material, context)
            use_table(context, manifest=manifest, materials=copies)   # her shader, from the groups she wears
            if TABLE_ID not in entry["shaders"]:
                entry["shaders"].append(TABLE_ID)
            report["shaders"][TABLE_ID] = report["shaders"].get(TABLE_ID, 0)
            if TABLE_PROBLEMS:
                # A run that drove the file's own rows because her groups could not answer is a run whose panel and
                # whose drivers come from different places; the report is where that is visible.
                note = "%s: %s" % (TABLE_ID, "; ".join(TABLE_PROBLEMS))
                if note not in report["notes"]:
                    report["notes"].append(note)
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
                        # A colour socket is four scalar curves, so it takes four drivers reading one channel each.
                        # A single driver on the 4-float socket evaluates to [0, 0, 0, 0] - measured - and a scalar
                        # curve handed a 4-float variable reads 0, which is why this is per channel.
                        for component in range(4):
                            per_component = [("local", root, '["%s"][%d]' % (key, component))]
                            curves = _add_driver(tree, path, component, None, per_component)
                            entry["drivers"] += len(curves)
                            report["shaders"][TABLE_ID] = report["shaders"].get(TABLE_ID, 0) + len(curves)
                    else:
                        curves = _add_driver(tree, path, -1, None, variables)
                        entry["drivers"] += len(curves)
                        report["shaders"][TABLE_ID] = report["shaders"].get(TABLE_ID, 0) + len(curves)
            report["copies"] += 1
        report["characters"].append(entry)
        report["drivers"] += entry["drivers"]

    # A file made before the values were the character's own still carries the old global settings on the sun, where
    # nothing reads them any more - measured: 27 of the 27 keys, and no driver variable pointing at the sun. They go,
    # and it is said, because a panel or the Custom Properties list still showing them is what makes somebody believe
    # they matter.
    removed = clear_host_settings(context)
    if removed:
        report["notes"].append("%d setting(s) removed from '%s': nothing reads the sun's values any more"
                               % (removed, SUN_NAME))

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
    ignoring me" rather than an error - so this reads the value back and compares it with the value on the root.

    Resolved **per character and per shader**: each copy is compared against its own shader's table and its own
    character's root, which is the point of `shader_of` - checking it against the scene's choice would report every
    one of a second shader's values as wrong.
    """
    use_table(context)
    if characters is None:
        characters = all_characters(context)

    if settle:
        _settle(context, *[root for root, _objects, _copies in characters])

    wrong = []
    checked = 0
    for root, _objects, copies in characters:
        for material in copies:
            manifest = shader_of(material, context)
            use_table(context, manifest=manifest, materials=copies)
            resolved = resolve_values(root)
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

    Each character is written with *its own* resolved values - the values on her root empty, which are hers - and
    each copy with *its own* shader's values, for the same reason.
    """
    use_table(context)
    if roots is None:
        characters = all_characters(context)
    else:
        characters = [(root, [], character_materials([obj for obj in context.scene.objects
                                                      if root_object(obj) is root and obj.type == 'MESH']))
                      for root in roots]
    written = 0
    materials = []
    for root, _objects, copies in characters:
        materials.extend(copies)
        for material in copies:
            manifest = shader_of(material, context)
            use_table(context, manifest=manifest, materials=copies)   # her copy's own shader, not the scene's choice
            resolved = resolve_values(root)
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
    choices = copy_choice_values(root, targets)
    _settle(context, root, *targets)
    print("[uma_addon] %s: %d value(s) and %d choice value(s) copied from %r to %d character(s) on %s: %s"
          % (TAG, values, choices, root.name, characters, manifest_id,
             ", ".join(sorted(target.name for target in targets))))
    operator.report({'INFO'}, "Copied %d value(s) and %d choice(s) to %d uma(s)"
                    % (values, choices, characters))
    return {'FINISHED'}


def copy_choice_values(source_root, targets):
    """Write her menu values onto every `target` character's copies. Returns how many sockets took a value.

    A choice is not an ID property on her root - it cannot be, since a menu's value is a string and no driver can write
    one - so `copy_setting_values` cannot carry it and this is the step that does. It lives here rather than behind a
    button of its own because moving a look from one character to another is this button's job, and a menu is part of
    the look.
    """
    written = 0
    for choice in CHOICES:
        source = next((_choice_socket(material, choice["input"]) for material in
                       sorted(character_materials_at(source_root, bpy.context), key=lambda item: item.name)
                       if _choice_socket(material, choice["input"]) is not None), None)
        if source is None:
            continue
        for target in targets or ():
            written += set_choice(target, character_materials_at(target, bpy.context),
                                  choice["input"], source.default_value)
    return written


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
    """Put one of this character's settings back to the shader's own default"""
    bl_idname = "uma.shader_reset_row"
    bl_label = "Reset this setting to the shader's default"
    bl_options = {'REGISTER', 'UNDO'}

    key: StringProperty(name="Setting")
    shader: StringProperty(name="Shader")

    def execute(self, context):
        _manifest, host = operator_table(context, self.shader)
        setting = SETTING_BY_KEY.get(self.key)
        if setting is None:
            self.report({'ERROR'}, "Unknown shading setting %r" % self.key)
            return {'CANCELLED'}
        root, _objects = character_objects(context)
        if root is None:
            self.report({'ERROR'}, "Select a uma first")
            return {'CANCELLED'}
        write_value(root, self.key, setting["default"])
        _settle(context, host, root)
        self.report({'INFO'}, "%s: %s back to the shader's own default (%s)"
                    % (root.name, setting_label(setting), setting["default"]))
        return {'FINISHED'}


class ShaderControlResetSection(Operator):
    """Put one group of this character's settings back to the shader's own defaults"""
    bl_idname = "uma.shader_reset_section"
    bl_label = "Reset this group to the shader's defaults"
    bl_options = {'REGISTER', 'UNDO'}

    section: StringProperty(name="Group")
    shader: StringProperty(name="Shader")

    def execute(self, context):
        _manifest, host = operator_table(context, self.shader)
        keys = section_keys(self.section)
        if not keys:
            self.report({'ERROR'}, "Unknown shading group %r" % self.section)
            return {'CANCELLED'}
        root, _objects = character_objects(context)
        if root is None:
            self.report({'ERROR'}, "Select a uma first")
            return {'CANCELLED'}
        for key in keys:
            write_value(root, key, SETTING_BY_KEY[key]["default"])
        _settle(context, host, root)
        self.report({'INFO'}, "%s: %d setting(s) in %s back to the shader's own defaults"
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

def _differs(value, reference, setting):
    """Does a value differ from a reference one, with a tolerance that suits a slider?"""
    if value is None or reference is None:
        return False
    if setting["kind"] == "colour":
        return any(abs(float(a) - float(b)) > 1e-6 for a, b in zip(value, reference))
    return abs(float(value) - float(reference)) > 1e-6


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


def seed_character_rows(root, materials):
    """Give a character's rows real values, from a draw - where Blender 5.3 refuses to write.

    A row is `layout.prop(root, '["key"]')`, so a key that is missing cannot be drawn at all, and a key still holding
    the inherit sentinel draws as `-1` and drives `-1` into the socket: a current build's drivers read the property
    and nothing else, so there is no fallback left to make the sentinel mean anything. Both are repaired here, and a
    refused write is retried from a timer - a draw may not create ID properties, and a timer is not a draw.

    The values come from the copies she wears (see `seed_values`), so a character whose rows are created here looks
    like the material the run made for her.
    """
    if root is None:
        return 0
    wanted = seed_values(root, materials)
    if not wanted:
        return 0
    try:
        ensure_properties(root, tuple(wanted), seed=wanted)
        for key, value in wanted.items():
            write_value(root, key, value)
        return len(wanted)
    except (AttributeError, RuntimeError):
        marker = (root.as_pointer(), tuple(sorted(wanted)))
        if marker not in _DEFERRED:
            _DEFERRED.add(marker)

            def seed():
                _DEFERRED.discard(marker)
                for key, value in wanted.items():
                    try:
                        write_value(root, key, value)
                    except (TypeError, AttributeError, RuntimeError, ReferenceError):
                        pass
                return None

            bpy.app.timers.register(seed, first_interval=0.0)
        return 0


def clear_host_settings(context):
    """Take the shader's settings off every sun in the scene, and say how many were removed.

    A file made before the values were the character's own still carries them there, and nothing reads them: the
    drivers read the character's root empty and have no second variable to fall back to. Left in place they are a
    panel-shaped lie - the numbers are editable and moving one changes nothing - so Hook up and Shading drop them.
    """
    removed = 0
    for obj in context.scene.objects:
        if obj.type != 'EMPTY' or SUN_NAME not in obj.name:
            continue
        for key in [name for name in obj.keys() if name in SETTING_BY_KEY]:
            try:
                del obj[key]
                removed += 1
            except (TypeError, AttributeError, KeyError):
                continue
    return removed


def _draw_section_header(layout, scene_props, section, index, shader_id):
    """The group's header: the fold toggle, and a reset of the whole group. Returns whether it is folded."""
    mask = _section_mask(scene_props, shader_id, False)
    collapsed = bool(mask & (1 << index))
    header = layout.row(align=True)
    toggle = header.operator(ShaderControlSection.bl_idname, text=section, emboss=False,
                             icon='TRIA_RIGHT' if collapsed else 'TRIA_DOWN')
    toggle.index = index
    toggle.all_uma = False
    toggle.shader = shader_id or ""
    reset = header.operator(ShaderControlResetSection.bl_idname, text="", icon='LOOP_BACK')
    reset.section = section
    reset.shader = shader_id or ""
    return collapsed


def _draw_character_row(layout, root, key, shader_id=""):
    """One row: the setting's own name, its value on this character, and a reset to the shader's default.

    The reset appears only when the value is not already the shader's own, so the common state is a name and a
    slider rather than a row of buttons that would do nothing.
    """
    setting = SETTING_BY_KEY[key]
    if key not in root.keys():
        # the seeding has not run yet: skip the row rather than ask Blender to draw a property that is not there
        # (a missing ID property is not a value, it is a TypeError from `prop`)
        return
    row = layout.row(align=True)
    row.prop(root, '["%s"]' % key, text=setting_label(setting), slider=setting["kind"] == "number")
    if _differs(read_value(root, key, setting), setting["default"], setting):
        reset = row.operator(ShaderControlResetRow.bl_idname, text="", icon='LOOP_BACK')
        reset.key = key
        reset.shader = shader_id


def _choice_socket(material, name):
    """The unlinked menu input named `name` on a group node inside `material`, or None.

    A choice's value lives on the copy - the group node's own input socket carries it - which is what makes a menu
    settable per character at all, and why this reads the material rather than the root empty.
    """
    if material is None or material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        if node.type != 'GROUP' or node.node_tree is None:
            continue
        socket = node.inputs.get(name)
        if socket is None or socket.is_linked or not hasattr(socket, "default_value"):
            continue
        # Only a choice kind. A name that later collides with a string or a vector socket must not be drawn as a menu,
        # and `derive_choices` is what decides that a socket is a choice - this only refuses to contradict it.
        if getattr(socket, "bl_idname", "") not in ShaderManifest.CHOICE_KINDS:
            continue
        return socket
    return None


def _choice_items(material, name):
    """The item names a menu socket offers, read from the `Menu Switch` it feeds.

    5.3 exposes no item collection on a menu socket's own RNA - `default_value` and nothing else - so the labels come
    from the node that consumes the socket: `Group Input.<name> -> Menu Switch`, whose `enum_items` is readable. An
    empty list is a menu built from Python, which carries no items; the row then draws nothing rather than guessing.
    """
    tree = getattr(material, "node_tree", None)
    for node in (tree.nodes if tree is not None else ()):
        if node.type != 'GROUP' or node.node_tree is None or node.inputs.get(name) is None:
            continue
        for group_input in node.node_tree.nodes:
            if group_input.type != 'GROUP_INPUT':
                continue
            socket = group_input.outputs.get(name)
            if socket is None:
                continue
            for link in socket.links:
                items = getattr(link.to_node, "enum_items", None)
                if items:
                    return [entry.name for entry in items]
    return []


def set_choice(root, materials, name, value):
    """Set one menu socket on every copy of this character that offers it, and say how many took the value.

    A menu cannot be a property on her root and no driver can write one, so the value lives on each copy's socket and
    "one setting, every slot" has to be written copy by copy. That is the whole of this function: the row is one
    control, so setting it is one action over her copies rather than a per-slot edit.
    """
    changed = 0
    for material in materials or ():
        socket = _choice_socket(material, name)
        if socket is None or socket.default_value == value:
            continue
        try:
            socket.default_value = value
            changed += 1
        except (TypeError, ValueError):
            continue                     # an item list that does not contain it: leave that copy alone
    return changed


def _draw_choices(layout, materials, section=None, sections=None):
    """One row per menu socket, drawn as the shader's own menu draws it: the item names, as buttons.

    The unified control's promise is one place to set every slot, and a choice keeps it the same way a number does -
    one row, one value, every copy written (`set_choice`). A row per copy would have been the shape nobody asked for:
    measured on a shaded 1001/00, one graph on nine materials holds the menu on six of them, so per-copy would be six
    rows saying the same thing.

    The buttons rather than a dropdown because that is how the group draws the same socket (`menu_expanded`), and
    because a menu socket's RNA carries no item list a `prop` could build a dropdown from - the labels come from the
    `Menu Switch` (`_choice_items`), so they are the shader's own words.

    `section`/`sections` place the rows where the shader groups them: a menu socket sits in the interface panel its
    siblings do, so `Color Source` follows the lighting numbers rather than trailing every setting in the panel.
    """
    rows = []
    for choice in CHOICES:
        if sections is not None:
            if choice.get("section") not in sections:
                continue
        elif section is not None and choice.get("section") != section:
            continue
        holders = [socket for socket in (_choice_socket(material, choice["input"]) for material in
                                         sorted(materials or (), key=lambda item: item.name))
                   if socket is not None]
        if not holders:
            continue
        items = _choice_items(_first_holder_material(materials, choice["input"]), choice["input"])
        if not items:
            continue
        rows.append((choice, holders, items))
    if not rows:
        return
    column = layout.column(align=True)
    for choice, holders, items in rows:
        row = column.row(align=True)
        row.label(text=choice["name"])
        current = holders[0].default_value
        for item in items:
            button = row.operator(ShaderControlChoice.bl_idname, text=item, depress=(item == current))
            button.socket = choice["input"]
            button.value = item


def _first_holder_material(materials, name):
    """The copy whose group supplies a menu's item list - any copy that offers the socket will do."""
    for material in sorted(materials or (), key=lambda item: item.name):
        if _choice_socket(material, name) is not None:
            return material
    return None


class ShaderControlChoice(bpy.types.Operator):
    """Set one shader choice on every copy of this character - the menu socket's own value, into each copy."""
    bl_idname = "uma.shader_choice"
    bl_label = "Set a shader choice"
    bl_options = {'REGISTER', 'UNDO'}

    socket: bpy.props.StringProperty(name="Socket")
    value: bpy.props.StringProperty(name="Value")

    def execute(self, context):
        use_table(context)
        character, materials = panel_character(context)
        if character is None or not materials:
            self.report({'WARNING'}, "select a uma first: a choice is set on her copies")
            return {'CANCELLED'}
        changed = set_choice(character, materials, self.socket, self.value)
        if not changed:
            self.report({'INFO'}, "%s is already %r on every copy" % (self.socket, self.value))
            return {'FINISHED'}
        self.report({'INFO'}, "%s set to %r on %d copy(ies)" % (self.socket, self.value, changed))
        return {'FINISHED'}


def adopt_choices(root, materials):
    """Set every one of her menu sockets from her first copy - what a "copy settings" carries.

    A choice cannot be driven, so it cannot be a property on her root; copying her look to another character therefore
    has to carry the menu values explicitly, and this is that step. It is not a button of its own: the panel draws one
    row per choice, so a user sets it there, and the `Copy settings` operators are where a look moves.
    """
    changed = 0
    for choice in CHOICES:
        holders = [socket for socket in (_choice_socket(material, choice["input"]) for material in
                                         sorted(materials or (), key=lambda item: item.name))
                   if socket is not None]
        if len(holders) < 2:
            continue
        changed += set_choice(root, materials, choice["input"], holders[0].default_value)
    return changed


def _draw_character_block(layout, root, scene_props, manifest=None, materials=None):
    """One character's own values for her own shader, grouped the way that shader groups them."""
    shader_id = (manifest or {}).get("id") or TABLE_ID
    for index, section in enumerate(SECTION_ORDER):
        if _draw_section_header(layout, scene_props, section, index, shader_id):
            continue
        for key in section_keys(section):
            _draw_character_row(layout, root, key, shader_id)
        # her menu sockets in the same section, after its numbers - which is where the group puts them
        _draw_choices(layout, materials, section=section)
    # ...and a choice whose interface panel the settings table does not have at all - the outline material's, whose
    # group is not the body's - at the end rather than nowhere
    leftover = [row.get("section") for row in CHOICES if row.get("section") not in SECTION_ORDER]
    if leftover:
        _draw_choices(layout, materials, sections=set(leftover))


def draw_shading_control(layout, context, switches=None):
    """The panel: which shader the scene uses, its switches and buttons, then the selected uma's own values.

    The values are the character's, so the panel shows **hers and only hers**: every row is
    `layout.prop(root, '["key"]')` on the root empty of the uma whose object is selected, which is the datablock her
    copies' drivers read. With nothing selected there is nothing to show - a row for another datablock's values is a
    row she cannot use - so the panel says how to get one. The two copy buttons are the only way values move between
    characters.

    `switches` is what the Shading panel draws directly under the chooser: the scene's own look switches (outlines,
    driver control, face normals, the joke toggle). They are the *scene's*, so this module does not know them; the
    panel passes a callable. Drawn here rather than after this function returns, because "under the selector" is
    above the aim/hook buttons and above every value row. A probe that measures this function's rows passes nothing
    and measures the rows it always has.
    """
    use_table(context)                      # the scene's shader: the chooser row and the mode line are about it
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
    # run" was a scene setting nobody used, so it is gone and the aim happens when a user asks for it.
    if WorldLight is not None and scene_props is not None:
        layout.operator(ShaderControlAimSun.bl_idname, text="Aim the Uma Sun at the key light", icon='TRACKER')

    row = layout.row(align=True)
    row.operator(ShaderControlHook.bl_idname, icon='DRIVER')
    row.operator(ShaderControlBake.bl_idname, icon='FREEZE')
    if mode == "driven":
        layout.label(text="Driven by her own values (%d driver(s))" % drivers, icon='CHECKMARK')
    elif mode == "baked":
        layout.label(text="Baked into the materials - the sliders do nothing until Hook up is run again",
                     icon='ERROR')
    else:
        layout.label(text="No uma shader here yet: run Shading on a character", icon='INFO')

    if scene_props is None:
        return

    # Which character the panel is showing: `panel_character` reads the *selection*, so deselecting everything shows
    # no values at all even though Blender keeps an active object (the user's report, and the reason `panel_character`
    # exists).
    character, materials = panel_character(context)
    if character is None or not materials:
        hint = layout.box()
        # a better sentence than "select a uma" when the active object *is* a uma with no shader yet
        active_root, active_objects = character_objects(context)
        if active_root is not None and active_objects and not character_materials(active_objects):
            hint.label(text="%s has no uma shader yet - run Shading on her" % active_root.name, icon='INFO')
        else:
            hint.label(text="Select a uma (her root empty, mesh or armature) for her own values", icon='INFO')
        return

    # her own copy decides which shader this block is about - not the scene's choice, which may be another one
    manifest = shader_of(sorted(materials, key=lambda item: item.name)[0], context)
    use_table(context, manifest=manifest, materials=materials)
    box = layout.box()
    box.label(text="Shading for %s - %s" % (character.name, (manifest or {}).get("name") or TABLE_ID),
              icon='OBJECT_DATA')
    if len(materials) != 1:
        box.label(text="%d shader material(s) in this character" % len(materials))
    in_use = shaders_in_use(context, materials)
    if len(in_use) > 1:
        box.label(text="She also wears %d other shader(s); select her other copy to set those"
                  % (len(in_use) - 1), icon='INFO')
    _draw_source_note(box, materials, manifest)
    for problem in TABLE_PROBLEMS:
        box.label(text=problem, icon='ERROR')
    if not SETTINGS:
        box.label(text="%s has no settings to edit" % TABLE_ID, icon='INFO')
        return
    seed_character_rows(character, materials)
    _draw_character_block(box, character, scene_props, manifest, materials)
    buttons = layout.row(align=True)
    buttons.operator(UmaShaderCopyToAll.bl_idname, icon='DUPLICATE')
    buttons.operator(UmaShaderCopyToSelected.bl_idname, icon='RESTRICT_SELECT_OFF')


def _draw_source_note(layout, materials, manifest):
    """Say which shader a copy was made from, when it is not the one the block is about."""
    shader_id = (manifest or {}).get("id")
    made_for = next((material.get(ShaderManifest.SOURCE_PROPERTY) for material in materials or []
                     if material.get(ShaderManifest.SOURCE_PROPERTY)), None)
    if made_for and shader_id and made_for != shader_id:
        layout.label(text="Her copies were made for %s - Hook up to move them to %s" % (made_for, shader_id),
                     icon='INFO')
