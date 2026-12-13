"""One manifest per shader: every name the shading code used to hardcode, in one JSON file.

The shading half of this add-on was written against exactly one shader library, so its names were in the code:
the file `Umashaders.blend` (`Umashader.py:221`), the collection to append (`:231`), the five material-name
substrings that say what a part is (`:258-263`), the two shader materials (`:280`), the five texture node names and
the filename substitutions (`:300-366`), the two per-part toggles (`:363-371`), the outline group, modifier and
socket names (`:186-194`, `:374-389`), and - on the other half - the 18-row settings table with the shader's own
socket names in the shader's own order (`UmaShaderControl.py:77-146`). A second shader meant editing the code in
nine places, and a shader whose interface has one more socket than ours meant editing the settings table.

So a shader is now **a `.blend` plus a manifest**, and the code asks the manifest for every one of those names:

    operators/shaders/<id>.json      the data
    operators/Umashader.py           `Shading`: append, part, material, textures, outline
    operators/UmaShaderControl.py    the settings table, the sun, the group hints

The JSON is data only - no expressions, no callables, no file references beyond the `.blend` beside it - so a
shader can be added by writing one, and `shader_manifest_check.py` compares a manifest against the behaviour of
the code it came from.

Nothing in here raises. `load()` returns `(manifest, problems)`: a manifest that cannot be read gives
`(None, [reason])`, and one that is readable but incomplete gives the manifest plus what is wrong with it, so the
caller can report a missing socket name instead of dying at import time - the same "report, do not raise" rule the
rest of this add-on follows (`set_modifier_input`, `hook`, the face-normal step). The panel and the operator both
keep working with a shader that is only half described: the parts of the look that are named still apply.
"""
import json
import os
import re

#: Where the manifests live, beside the `.blend` files they describe (`"blend"` is resolved against this folder).
DIRECTORY = os.path.join(os.path.dirname(__file__), "shaders")

#: The shader `Shading` uses when a scene has not chosen one, and the shader a scene that names one which is not
#: installed falls back to.
#:
#: **Since 2.25.0 this is upstream's 0.2.6.** Our own 0.2.4 is no longer shipped: it was a verified subset of 0.2.6
#: everywhere but the outline, and the outline is ours for every shader now that a manifest can name another library
#: (`outline.blend`, 2.24.0). Its manifest is not lost - it is the *second* shader the two-shader probes install for
#: the length of a run, which is what keeps the discriminating test alive: 216 nodes against 225, 18 settings against
#: 20, and two libraries in one scene. The file lives in `UmaViewer-DevTools/fixtures/`.
DEFAULT_ID = "umashader-0.2.6"

#: The file a shader's own directory holds. `manifest.toml` beside the `.blend` it describes is the layout a user
#: copies: the id is the directory and the library is the one `.blend` in it, so neither has to be written down and then
#: kept in step with a file name.
MANIFEST_NAME = "manifest.toml"

#: What a manifest was called before it had a directory of its own, and what a folder still part-way through the move
#: holds. Kept readable for one release so a shader already in somebody's folder does not stop loading.
LEGACY_SUFFIX = ".json"
#: What a flat manifest is written in now: the shared half is a file, not a directory.
TOML_SUFFIX = ".toml"

#: The file that is a **base**, not a shader: the shared half the others inherit through `extends`. It is named here
#: because it is the one entry in the folder that has to be skipped, and skipping it by `looks_like_a_manifest` would
#: stop working the day a base grew the fields that test asks for.
BASE_ID = "uma-shader.interface"


def shader_ids(directory=None):
    """Every shader the folder holds, by id, in name order.

    A shader is a directory holding `manifest.toml`, or - until the folder is fully migrated - a flat `<id>.json`. The
    base is skipped by name, so enumeration does not depend on which fields a manifest states.
    """
    folder = directory or DIRECTORY
    found = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return found
    for name in names:
        if name.endswith(".json"):
            if name != BASE_ID + ".json":
                found.append(name[:-len(".json")])
        elif os.path.isfile(os.path.join(folder, name, "manifest.toml")):
            found.append(name)
    return found


#: The ID property that records which shader a datablock belongs to: the library collection the append step created,
#: and the sun empty whose settings were made for one shader. One name, one meaning - "this came from / belongs to
#: <manifest id>" - and it is what makes two shaders in one scene tell each other apart, since both files name their
#: collection and their sun the same.
SOURCE_PROPERTY = "uma_shader_source"

#: The ID property that records which *role* of its shader a material copy was made for (`default`, `eye`, `brows`,
#: `outline`). `Shading` knows the role while it copies and nothing else needs to: a settings row that addresses a
#: node inside a material has to say which copies it is about (the eye's `CrySwitch` exists nowhere else), and the
#: name `Shading` gives the copy - `<model> [<part>]` - is a *part*, not a role, and is a name a user may edit. Read
#: through `UmaShaderControl.material_role`, which falls back to that suffix for copies made before this existed.
ROLE_PROPERTY = "uma_shader_role"

#: Fields a manifest must have as text, a list, and a table of recipes: `parts`/`textures`/`outline` for
#: `Shading`, `settings`/`sun`/`group_hints` for the control. `settings` may be empty (a shader with nothing to
#: tune), so it is checked per row rather than required to be non-empty.
REQUIRED_TEXT = ("id", "name", "blend", "collection", "sun")
REQUIRED_LIST = ("bodyparts", "maps")
REQUIRED_DICT = ()

#: The classes of model a shader can be built for, and what a manifest that says nothing is taken to support.
#:
#: **Absent means `("full-size",)`**, which is what this add-on was written against: a manifest that forgets the field must
#: not enable a mini, because a mini's export carries none of the maps the shader reads (`_ctrl`, `_base`, `_shad_c`,
#: `_emi`) - the run produces nonsense rather than failing, so nothing about it announces itself.
SUPPORTS_FIELD = "uma_types"
SUPPORTS = ("full-size", "mini")
DEFAULT_SUPPORTS = ("full-size",)

_LOADED = {}


def path_for(manifest_id):
    """The file a manifest id names: `<id>/manifest.toml` in a directory, else `<id>.toml`, else the legacy `<id>.json`.

    A shader with its own directory is found there, and the shared half - `uma-shader.interface`, which is a file rather
    than a directory because it is not a shader - is found as a flat `.toml` beside them. A flat `.json` is still read
    for one release, because that is what the shaders were before they moved into directories. When nothing exists the
    legacy path is returned, because that is the one a reader of the message can act on.
    """
    in_directory = os.path.join(DIRECTORY, manifest_id, MANIFEST_NAME)
    if os.path.exists(in_directory):
        return in_directory
    flat_toml = os.path.join(DIRECTORY, "%s%s" % (manifest_id, TOML_SUFFIX))
    if os.path.exists(flat_toml):
        return flat_toml
    return os.path.join(DIRECTORY, "%s%s" % (manifest_id, LEGACY_SUFFIX))


def blend_path(name):
    """The `.blend` a manifest's `blend` (or its outline's `blend`) names, resolved beside the manifests.

    A manifest describes one file's insides - material names, node names, socket names - and is unreadable without
    it, so the two live in the same folder (`directories.DIRECTORY`). They did not always: the manifests sat in
    `shaders/` while the libraries sat one level up, resolved with `os.path.dirname(__file__)`, which is how a
    manifest and the file it describes could be moved independently. **Every** reader of a library goes through
    here - `Shading` for both the shading and the outline file, and the action library in `Motion`/`Properties` -
    so a library file has one address in the code and one place to look when a path is wrong.
    """
    return os.path.join(DIRECTORY, name)


def supports(manifest):
    """The classes of model `manifest` declares it can shade, as tokens from `SUPPORTS`.

    A manifest that says nothing supports `DEFAULT_SUPPORTS`; one that names a token this add-on does not know
    supports nothing at all, so a typo locks a shade out loudly instead of quietly enabling a class it cannot draw.
    """
    declared = (manifest or {}).get(SUPPORTS_FIELD)
    if declared is None:
        return DEFAULT_SUPPORTS
    if not isinstance(declared, list):
        return ()
    return tuple(class_name for class_name in SUPPORTS
                 if class_name in [str(value).lower() for value in declared])


def _read(path):
    """`(manifest, problems)` from a manifest file, decoded by suffix: `tomllib` for TOML, `json` otherwise.

    TOML is read with the standard library rather than by shipping a parser: a manifest is a file people edit by hand,
    and the format therefore has to be one Blender's own Python can read. `tomllib` arrived in 3.11 and Blender 4.2
    ships 3.11, so this costs the add-on no dependency and no vendored code.
    """
    kind = "TOML" if path.endswith(".toml") else "JSON"
    try:
        if kind == "TOML":
            import tomllib
            with open(path, "rb") as handle:
                return tomllib.load(handle), []
        with open(path, encoding="utf-8") as handle:
            return json.load(handle), []
    except FileNotFoundError:
        return None, ["no manifest at %s" % path]
    except OSError as error:
        return None, ["could not read %s (%s)" % (path, error)]
    except ValueError as error:
        # `tomllib.TOMLDecodeError` is a `ValueError`, so one clause covers both formats; the message names which.
        return None, ["%s is not valid %s (%s)" % (path, kind, error)]


def stated(manifest_id):
    """`(manifest, problems)` for the file as its author wrote it: unexpanded, undecorated, and format-aware.

    For a reader that has to compare what the file *says* with what the loader makes of it - a gate asking whether a
    shader really declares what the expansion claims, or a report naming a manifest's own declaration. `_read` is the
    decoder; this is its public face, so nothing outside here has to know which suffix a manifest has.
    """
    return _read(path_for(manifest_id))


def _derive(manifest, manifest_id, path):
    """`(manifest, problems)` with what the folder already knows filled in: `id`, and `blend`.

    A manifest in its own directory does not restate its id, and does not name the library beside it: the directory is
    the id, and the single `.blend` in it is the library. Both are injected *as if stated*, so every reader downstream
    - and `validate`, and the chooser's filter - keeps seeing the flat object it already understands.

    `blend` is injected as `<id>/<file>` rather than a bare name, so `blend_path` resolves it the way it resolves the
    shared libraries that stay in the flat folder (`Umashaders.blend`, `Uma_Utils.blend`) - one address for a library,
    whether it belongs to a shader or to the folder.

    A legacy flat manifest is left alone: its folder holds every shader's library and the shared ones too, so there is
    nothing to derive and a guess would pick somebody else's blend.
    """
    problems = []
    if not isinstance(manifest, dict):
        return manifest, problems
    if os.path.basename(path) != MANIFEST_NAME:
        return manifest, problems
    if not isinstance(manifest.get("id"), str) or not manifest["id"]:
        manifest["id"] = manifest_id
    if not isinstance(manifest.get("blend"), str) or not manifest["blend"]:
        folder = os.path.dirname(path)
        libraries = sorted(name for name in os.listdir(folder) if name.lower().endswith(".blend"))
        if len(libraries) == 1:
            manifest["blend"] = "%s/%s" % (manifest_id, libraries[0])
        elif not libraries:
            problems.append("%s names no 'blend' and there is no .blend beside it" % path)
        else:
            problems.append("%s names no 'blend' and %d .blend files sit beside it (%s) - name the one this shader "
                            "draws from" % (path, len(libraries), ", ".join(libraries)))
    return manifest, problems


#: Every key a manifest may state at the top level. A key outside this set is reported rather than ignored, because the
#: mistake is easy to make and silent: in TOML a bare `key = value` written *after* `[materials]` belongs to that table,
#: so a shader that meant to say `settings = false` ends up with `materials.settings` and inherits the rows instead.
KNOWN_KEYS = ("extends", "id", "name", "uma_types", "blend", "property_prefix", "shader_group", "role_groups", "role_materials", "bodyparts",
              "bodypart_sockets", "maps", "settings", "model_map_nodes", "collection", "sun", "shipped_textures",
              "outline", "notes")


def unknown_keys(manifest):
    """`[problems]` for what this add-on will not read: unknown top-level keys, and role entries that are not names.

    Checked on the file as written rather than on the expansion, because the expansion is built from the keys that were
    understood - anything else has already been dropped by then.
    """
    problems = []
    if not isinstance(manifest, dict):
        return problems
    for key in sorted(manifest):
        if key not in KNOWN_KEYS:
            problems.append("'%s' is not a key this add-on reads" % key)
    materials = manifest.get("role_materials")
    if isinstance(materials, dict):
        for role in sorted(materials):
            # `None` is how a child removes a role the interface declared (`expand` pops it), so a name or nothing.
            if materials[role] is not None and not isinstance(materials[role], str):
                problems.append("materials.%s holds %s where a material name belongs - a key written after a "
                                "[materials] table lands inside it instead of beside it"
                                % (role, type(materials[role]).__name__))
    return problems


def validate(manifest):
    """Everything wrong with a readable manifest, as short sentences. Empty means it is complete."""
    problems = []
    for field in REQUIRED_TEXT:
        if not isinstance(manifest.get(field), str) or not manifest[field]:
            problems.append("'%s' is missing or empty" % field)
    for field in REQUIRED_LIST:
        if not isinstance(manifest.get(field), list):
            problems.append("'%s' is missing" % field)
    for field in REQUIRED_DICT:
        if not isinstance(manifest.get(field), dict):
            problems.append("'%s' is missing" % field)
        elif not manifest[field]:
            problems.append("'%s' is empty" % field)

    materials = manifest.get("role_materials")
    if not isinstance(materials, dict) or not materials.get("default"):
        problems.append("'role_materials' has no 'default' entry")
        materials = materials if isinstance(materials, dict) else {}

    parts = manifest.get("bodyparts") if isinstance(manifest.get("bodyparts"), list) else []
    # A settings row that names no `target` is a socket on the shader's group node, and finding that node needs a group
    # name. With none declared, every such row is created as a property and driven by nothing: the panel moves and the
    # material does not follow, with no message anywhere. Measured, by deleting the key from a manifest: 86 drivers on a
    # character became 332 when it came back, and the 246 that reappeared were all on body parts.
    group_rows = [row for row in (manifest.get("settings") or [])
                  if isinstance(row, dict) and not row.get("target")]
    declares_group = bool(manifest.get("shader_group")) or any(
        isinstance(rule, dict) and rule.get("group") for rule in parts)
    if group_rows and not declares_group:
        problems.append("%d setting(s) address the shader's own group node, but the manifest names no 'shader_group' - "
                        "nothing would drive them, and the properties would read as plain numbers"
                        % len(group_rows))

    # A per-role group exists because the eye and decal materials are separate graphs: their controls are promoted onto a
    # group of their own. A role that `materials` does not declare can never be matched - the lookup is by the copy's
    # role tag - so a typo would put the controls back to driving nothing, silently.
    per_role = manifest.get("role_groups")
    if per_role is not None:
        if not isinstance(per_role, dict):
            problems.append("'role_groups' is not a table of role -> node group name")
        else:
            declared = manifest.get("role_materials") if isinstance(manifest.get("role_materials"), dict) else {}
            for role, names in sorted(per_role.items()):
                if role not in declared:
                    problems.append("'role_groups' names the role %r, which 'role_materials' does not declare" % role)
                if not groups_by_role({"role_groups": {role: names}}):
                    problems.append("'groups.%s' is not a node group name, or a list of them" % role)
    for rule in parts:
        if not isinstance(rule, dict):
            problems.append("a 'bodyparts' entry is not an object: %r" % (rule,))
            continue
        where = "part %r" % rule.get("id")
        if not rule.get("id"):
            problems.append("%s has no 'id' - the part is what a texture keyword is searched with" % where)
        if not isinstance(rule.get("name_contains"), list) or not rule["name_contains"]:
            problems.append("%s has no 'name_contains' substrings" % where)
        if rule.get("role") not in materials:
            # The value is a **role**, not a material name - the apply step reads `role = rule.get("role")` and
            # looks the role up in `materials`. The natural mistake is to write the material's own name here, so the
            # sentence says which of the two it wanted instead of accusing the library of missing a material it has.
            problems.append("%s wears the role %r, which 'role_materials' does not declare (the roles are %s) - name the "
                            "role, not the material inside the library"
                            % (where, rule.get("role"), ", ".join(sorted(materials)) or "none"))

    recipes = maps_by_part(manifest)
    if recipes and "default" not in recipes:
        problems.append("'maps' has no rule with no 'part' (the fallback every bodypart without one of its own takes)")
    # A rule says which bodypart it is for, in the block itself: `[[maps]] part = "eye"`. The mistake this catches is
    # naming a **role** there - the two vocabularies shadow each other, and a rule filed under a role no bodypart is
    # called is never read. An inherited rule for a role this shader has no bodypart for is not that mistake and stays
    # quiet: the shared half necessarily offers more rules than any one shader uses.
    part_ids = {rule.get("id") for rule in parts if isinstance(rule, dict)}
    worn_roles = {(rule.get("role") or "default") for rule in parts if isinstance(rule, dict)}
    for recipe, rules in recipes.items():
        if recipe not in part_ids and recipe not in ("default", "decal") and recipe in worn_roles:
            problems.append("a 'maps' rule names the part %r, which is the *role* a bodypart wears and not the bodypart "
                            "itself - no bodypart has that id, so the rule is never read" % recipe)
        if not isinstance(rules, list):
            problems.append("the %r map rules are not a list" % recipe)
            continue
        for rule in rules:
            if not isinstance(rule, dict) or not rule.get("node"):
                problems.append("a %r map rule has no 'node' name" % recipe)
            elif not rule.get("source") and not (isinstance(rule.get("replace"), list)
                                                 and len(rule["replace"]) == 2):
                problems.append("the %r rule for %r has neither 'source' nor a 2-entry 'replace'"
                                % (recipe, rule["node"]))
            # Blender raises on a colour space name it does not know, and the apply step assigns it to a live image
            # datablock: the raise lands mid-run with the earlier slots already shaded, as a traceback rather than a
            # red line here. Two names cover every shipped rule; anything else is a typo until proven otherwise.
            space = rule.get("colorspace") if isinstance(rule, dict) else None
            if space is not None and space not in ("sRGB", "Non-Color"):
                problems.append("the %r rule for %r asks for the colour space %r; the ones the libraries use are 'sRGB' "
                                "and 'Non-Color'" % (recipe, (rule or {}).get("node"), space))

    for rule in manifest.get("bodypart_sockets") if isinstance(manifest.get("bodypart_sockets"), list) else []:
        if not isinstance(rule, dict) or not rule.get("input") or "value" not in rule:
            problems.append("a 'bodypart_sockets' rule (%r) has no 'input' or no 'value'" % (rule,))
            continue
        if not any(part.get("id") == rule.get("bodypart") for part in parts):
            problems.append("'bodypart_sockets' names the part %r, which 'bodyparts' does not declare" % rule.get("bodypart"))

    outline = manifest.get("outline")
    if outline is not None and (not isinstance(outline, dict) or not isinstance(outline.get("inputs"), dict)):
        problems.append("'outline' has no 'inputs' table (the socket names and their identifiers)")
    elif isinstance(outline, dict) and "blend" in outline and not (isinstance(outline.get("blend"), str)
                                                                 and outline["blend"]):
        # `outline.blend` is optional and means "take the outline group out of this other library" (2.24.0). A
        # non-text value there would be silently ignored by the apply step, so it is a problem rather than a shrug.
        problems.append("'outline.blend' is present but not a file name")

    if SUPPORTS_FIELD in manifest:
        declared = manifest.get(SUPPORTS_FIELD)
        if not isinstance(declared, list):
            problems.append("'%s' is not a list of model classes" % SUPPORTS_FIELD)
        else:
            unknown = [value for value in declared if str(value).lower() not in SUPPORTS]
            if unknown:
                problems.append("'%s' names %s, and the classes are %s" % (SUPPORTS_FIELD, unknown, list(SUPPORTS)))
            elif not declared:
                problems.append("'%s' is empty, so this shader would shade no model at all" % SUPPORTS_FIELD)

    seen = set()
    for row in manifest.get("settings") if isinstance(manifest.get("settings"), list) else []:
        if not isinstance(row, dict):
            problems.append("a settings row is not an object: %r" % (row,))
            continue
        key = row.get("key")
        target = row.get("target")
        if not key or not (row.get("input") or target):
            problems.append("a settings row has no 'key' and no way to address its value ('input' for a socket on "
                            "the shader group, 'target' for a node inside the material): %r" % row)
            continue
        if key in seen:
            problems.append("the settings key %r appears twice" % key)
        seen.add(key)
        # A row that names a socket is a *restatement*: the group's interface carries that socket's kind, default,
        # range and tooltip, and the derivation fills them in, so a row that only renames the property - or corrects
        # one field - is complete without them. A row that drives a node *inside* a material is not: no interface
        # describes that node, so nothing else can supply what it leaves out.
        if target is not None:
            if row.get("kind") not in ("number", "colour"):
                problems.append("the settings row %r has the kind %r, not 'number' or 'colour'"
                                % (key, row.get("kind")))
            if "default" not in row:
                problems.append("the settings row %r has no 'default'" % key)
        if target is not None:
            if not isinstance(target, dict):
                problems.append("the settings row %r has a 'target' that is not an object" % key)
            elif not target.get("socket") or not (target.get("node") or target.get("group")):
                problems.append("the settings row %r names a target without a 'socket', or with neither 'node' nor "
                                "'group'" % key)
        role = row.get("role")
        if role is not None and isinstance(materials, dict) and role not in materials:
            problems.append("the settings row %r names the role %r, which 'role_materials' does not declare"
                            % (key, role))
    return problems


def load(manifest_id=None):
    """`(manifest, problems)` for one id, read once and **expanded**. `None` only when the JSON cannot be read at all.

    A manifest that names an `extends` parent is merged with it here, so every reader downstream - `Umashader`,
    `UmaShaderControl`, the gates - sees one flat object and needs no knowledge of the schema: the expansion is what
    they already understand.
    """
    manifest_id = manifest_id or DEFAULT_ID
    if manifest_id in _LOADED:
        return _LOADED[manifest_id]
    manifest, problems = _read(path_for(manifest_id))
    manifest, derived_problems = _derive(manifest, manifest_id, path_for(manifest_id))
    problems = list(problems) + list(derived_problems)
    if manifest is not None and not isinstance(manifest, dict):
        manifest, problems = None, ["%s does not hold an object" % path_for(manifest_id)]
    if manifest is not None:
        stated = manifest
        expanded, expansion_problems = expand(manifest, (manifest_id,))
        manifest = expanded
        problems = list(expansion_problems) + unknown_keys(stated) + (
            validate(manifest) if manifest is not None else [])
    _LOADED[manifest_id] = (manifest, problems)
    return manifest, problems


#: The field that names the interface a manifest inherits from: the id of another manifest in this folder.
EXTENDS_FIELD = "extends"

#: Keys a shader states for itself and never inherits: they name the shader, its file, or the namespace its settings
#: properties live in.
OWN_KEYS = ("id", "name", "blend", "shader_group", "uma_types", "property_prefix")

#: Keys merged entry by entry rather than replaced. A missing entry in the child keeps the parent's; a `null` in the
#: child removes the role.
LAID_OVER_KEYS = ("role_materials", "shipped_textures")

#: Keys replaced per recipe: a shader that binds different nodes writes the whole recipe, one that binds the same
#: nodes writes nothing and keeps the parent's.
PER_RECIPE_KEYS = ("maps",)

#: What a settings row's range fields fall back to when it does not state them - the same numbers
#: `UmaShaderControl.ensure_properties` applies when a row leaves them out. Applied to number rows only: a colour row
#: has no range at all, in either shipped file.
ROW_DEFAULTS = (("max", 8.0), ("soft_min", 0.0), ("soft_max", 2.0))


def snake(label):
    """`"Shaded Color"` -> `"shaded_color"` - a row's `stem` when it states neither a key nor a stem."""
    cleaned = re.sub(r"[^0-9a-zA-Z]+", "_", str(label or "")).strip("_").lower()
    return cleaned


def rows_from_settings(value):
    """A settings table as a flat list of rows, each carrying its `section`.

    Two shapes are accepted: today's flat list, where every row names its own `section`, and the block form the split
    uses - `{"Eye highlights": [rows]}` - where the section is the key the rows sit under. A row that names its own
    section keeps it, so a hand-written file can mix the two without a surprise.
    """
    if isinstance(value, dict):
        rows = []
        for section, block in value.items():
            for row in block or []:
                entry = dict(row)
                entry.setdefault("section", section)
                rows.append(entry)
        return rows
    return list(value or [])


def normalise_row(row, key_prefix=""):
    """One settings row with the fields a reader needs filled in from the row's own words.

    `key` is the ID-property name. A row may state it verbatim - the two decal rows are shared by both shipped shaders
    under one name - or leave it to `stem`, which the shader's `key_prefix` completes: that is what keeps
    `spork_eye_cry` and `uma_shader_eye_cry` two properties while the interface writes the row once. `kind` follows
    `default`'s type, and a number row's range falls back to what the control applies anyway.
    """
    row = dict(row)
    if not row.get("key"):
        stem = row.get("stem") or snake(row.get("name") or row.get("input"))
        if stem:
            row["key"] = "%s%s" % (key_prefix, stem)
    # Only a row that states its own `default` is a whole row. A restatement - `{stem, description}` - carries no
    # `default` on purpose, and filling a range into it would overwrite the range of the row it is restating.
    if "default" in row:
        if not row.get("kind"):
            row["kind"] = "colour" if isinstance(row["default"], list) else "number"
        if row.get("kind") == "number":
            for field, fallback in ROW_DEFAULTS:
                row.setdefault(field, fallback)
    # The two schema fields have done their work: `stem` named the row and `key_prefix` completed it. What is left is
    # the row a reader knows, so an expansion of a split manifest is the same object as the file it replaced.
    row.pop("stem", None)
    return row


def _sections(rows):
    """The section names in the order they first appear."""
    found = []
    for row in rows:
        if row.get("section") not in found:
            found.append(row.get("section"))
    return found


#: The socket types a panel can drive, and the `kind` of control each becomes. A type that is not here is not a control:
#: a vector is usually data flowing between nodes, and a shader socket cannot be reduced to a slider.
SOCKET_KINDS = {"NodeSocketFloat": "number", "NodeSocketInt": "number", "NodeSocketBool": "toggle",
                "NodeSocketColor": "colour"}

#: The socket types that are a **choice** rather than a control. A menu's default is the chosen item's name, so it is a
#: `str`: no ID property can hold one, and `driver_add`/`keyframe_insert` on a menu socket both raise
#: `TypeError: ... not animatable`, so no driver can write one. They are drawn from the copies instead - see
#: `derive_choices`, which keeps them out of the table on purpose.
CHOICE_KINDS = {"NodeSocketMenu": "choice"}


def maps_by_part(manifest):
    """`{bodypart id: [rule, ...]}` from the flat `maps` list, in the order the file states them.

    A rule says which bodypart it is for in the block itself (`[[maps]] part = "eye"`), and a rule with no `part` is
    the fallback every bodypart without one of its own takes. That is one vocabulary instead of a table key that had to
    be a part id while the guide called it a role: the mistake a keyed table invited is no longer expressible.
    """
    found = {}
    for rule in (manifest or {}).get("maps") or []:
        if not isinstance(rule, dict):
            continue
        found.setdefault(rule.get("part") or "default", []).append(rule)
    return found


def groups_by_role(manifest):
    """`{role: (group name, ...)}` - one group per role, or several, in the order the manifest lists them.

    A role may wear more than one graph: the eye's cry/tremble controls sit on one group and its highlight colours on
    another, so `groups = { eye = ["Cry system", "NodeGroup"] }`. The order is the panel's order and decides which group
    supplies a socket two of them offer.
    """
    found = {}
    for role, names in ((manifest or {}).get("role_groups") or {}).items():
        if isinstance(names, str):
            names = [names]
        if isinstance(names, (list, tuple)):
            cleaned = tuple(name for name in names if isinstance(name, str) and name)
            if cleaned:
                found[role] = cleaned
    return found


def merge_interfaces(parts):
    """`(interface, fed)` for one role that wears several groups - `parts` is `[(interface, fed), ...]` in order.

    The first group's entry for a socket name wins, because a key is one control, and the declared order says which
    graph owns the name. **A socket is fed only when every group offering it wires something into it**: the eye's
    `Highlight threshold` is a link on one group and a free socket on the other, and taking the union of the fed sets
    would drop the control the free one offers. One group left free is one place a driver can go.
    """
    merged, order, linked = {}, [], {}
    for interface, fed in parts or ():
        names = set(fed or ())
        for name, socket in (interface or {}).items():
            linked.setdefault(name, []).append(name in names)
            if name not in merged:
                merged[name] = socket
                order.append(name)
    return ({name: merged[name] for name in order},
            {name for name, values in linked.items() if all(values)})


def derive_settings(roles, stated=(), prefix="", ignored=(), default_section=""):
    """`(rows, report)` - the settings a shader's own groups describe, as rows a panel already understands.

    `roles` is `[(role, interface, fed)]`: `interface` maps a socket name to what the group's interface says about it
    (`type`, `default`, `min`, `max`, `description`, `panel`), in the interface's own order, and `fed` is the set of
    socket names the material wires something into.

    **A socket the material feeds is data flowing in, not a knob.** That single test is what keeps map inputs out of the
    panel without a list naming any of them, which is why it is the rule rather than a name filter: every map input in
    every shipped library is connected, so nothing has to be maintained as libraries change.

    Three further rules, each from measuring the shipped shaders:

    * a control is one **key**, not one socket. The same socket in two roles' groups would otherwise appear twice in the
      panel, so the first role wins and the collision is reported - two rows with one name is a panel a user cannot read;
    * `stated` rows win field by field, and one may **force** a socket the material feeds, or name a socket that is not
      on any interface at all;
    * `ignored` holds a socket back, and reports both what it matched and what it did not: an ignore list that has
      stopped matching is a control silently reappearing.

    A stated row carrying a `target` drives a node *inside* the material rather than the group, which no interface can
    describe; it is passed through untouched. `report` says how many rows came from each path so a caller can log it
    rather than believe it.
    """
    report = {"controls": 0, "from_sockets": 0, "from_stated": 0, "passed_through": 0, "forced": 0,
              "ignored_hit": [], "ignored_missing": [], "collisions": [], "overrides_unmatched": []}
    ignored = set(ignored or ())
    rows, by_key, interfaces = [], {}, {}
    for role, interface, fed in roles:
        for name, socket in (interface or {}).items():
            interfaces.setdefault(name, (role, socket))
            if name in ignored:
                report["ignored_hit"].append("%s (%s)" % (name, role))
                continue
            if socket.get("type") not in SOCKET_KINDS:
                continue
            if name in (fed or ()):
                continue                      # the material feeds it: this is a map, not a knob
            key = "%s%s" % (prefix, snake(name))
            if key in by_key:
                report["collisions"].append("%s is on %s and %s" % (key, by_key[key][0], role))
                continue
            row = _derived_row(name, socket, key, default_section)
            row["derived"] = True             # a control invented from an interface, not one the file asked for
            by_key[key] = (role, name)
            rows.append(row)

    for stated_row in stated or ():
        if not isinstance(stated_row, dict):
            continue
        row = normalise_row(stated_row, prefix)
        if row.get("target"):
            rows.append(row)
            report["passed_through"] += 1
            continue
        match = next((item for item in rows if _same_control(item, row)), None)
        if match is not None:
            match.update({field: value for field, value in row.items() if field not in ("key", "input")})
            if row.get("key"):
                match["key"] = row["key"]
            # The file asked for this control, so it keeps the file's authority - a stated row may force a socket the
            # material feeds, which an invented one may not.
            match.pop("derived", None)
            report["from_stated"] += 1
            continue
        name = row.get("input") or ""
        if name in interfaces:
            # Named a socket that exists but was held back - fed, ignored or an unsupported type. The file overrules:
            # a stated row is a decision, while the filter above is a default.
            role, socket = interfaces[name]
            key = row.get("key") or "%s%s" % (prefix, snake(name))
            if key in by_key:
                match = next((item for item in rows if item.get("key") == key), None)
                if match is not None:
                    match.update(row)
                    report["from_stated"] += 1
                    continue
            rows.append(dict(_derived_row(name, socket, key, default_section), **row))
            by_key[key] = (role, name)
            report["forced"] += 1
            continue
        # A row that named no socket. A *whole* row - one carrying its own kind and default - is kept and reported:
        # the file is a decision, and one day a socket may appear for it. A restatement that named nothing has no
        # control to be: drawn, it is a slider on a property no node reads, which is the failure this module reports
        # rather than hides.
        if row.get("kind") and "default" in row:
            rows.append(row)
        report["overrides_unmatched"].append(row.get("key") or name or "?")

    for name in sorted(ignored):
        if not any(name in (interface or {}) for _role, interface, _fed in roles):
            report["ignored_missing"].append(name)
    report["controls"] = len(rows)
    report["from_sockets"] = len(rows) - report["from_stated"] - report["passed_through"] - report["forced"]
    return rows, report


def key_prefix(manifest):
    """The prefix this shader's property names are built with, as its file states it - `""` when it states none.

    `expand` drops the field once it has completed the rows' keys, so the manifest a reader is handed no longer
    carries it, and the deriver has to build a key for a socket no row mentions.
    """
    stated_manifest, _problems = stated((manifest or {}).get("id") or "")
    prefix = (stated_manifest if isinstance(stated_manifest, dict) else {}).get("property_prefix")
    return prefix if isinstance(prefix, str) else ""


def per_part_sockets(manifest):
    """The group sockets a manifest sets itself: every `bodypart_sockets` and map-rule `set_inputs` name.

    A socket set per part is not a per-character knob - `Toggle If Face [0=Off,1=On]` is 1 on the face and 0 on the
    body, and one value on the root empty drives both copies to the same number. Computed rather than listed, so a
    rule that stops setting a socket stops holding it back in the same edit.
    """
    names = set()
    for rule in (manifest or {}).get("bodypart_sockets") or []:
        if isinstance(rule, dict) and rule.get("input"):
            names.add(rule["input"])
    for rules in maps_by_part(manifest).values():
        for rule in rules or []:
            for entry in (rule or {}).get("set_inputs") or []:
                if isinstance(entry, dict) and entry.get("input"):
                    names.add(entry["input"])
    return names


def belongs_to(material, manifest=None):
    """Whether a material copy was made from this shader: its tag names this shader's id, or it has no tag at all.

    A copy from before `Shading` wrote the tag belongs to whatever asks, which is what keeps a file saved by an older
    build working. Everything else is decided by the tag - a group *name* cannot decide it, because both shipped
    libraries carry an `Eye Controls` and a `Decal Controls`, so a copy of one answers for the other.
    """
    if material is None:
        return False
    source = material.get(SOURCE_PROPERTY)
    return not source or source == (manifest or {}).get("id")


def derive_table(manifest, roles):
    """`(rows, report)` - a shader's panel for one character, from the groups her copies wear.

    The single entry point, because three of the arguments are the manifest's own and each is a trap when left out:
    the `key_prefix` the expansion dropped, the sockets it sets per part (not knobs), and its name as the section for
    a socket that sits in no panel.
    """
    manifest = manifest or {}
    return derive_settings(roles, stated=manifest.get("settings") or [], prefix=key_prefix(manifest),
                           ignored=per_part_sockets(manifest),
                           default_section=manifest.get("name") or manifest.get("id") or "")


def derive_choices(manifest, roles):
    """`[{key, input, name, kind, section, default}]` - the menu sockets these role interfaces offer.

    Kept out of `derive_table` deliberately, because a choice is not a setting. An ID property is a number, a string, a
    bool or an array of those - never a choice - and a menu socket is not animatable, so a row in the table would be a
    control whose property could not be written and whose driver could not be made. The panel draws these from the
    copies instead, one dropdown each, which is where the value actually lives.
    """
    manifest = manifest or {}
    ignored = set(per_part_sockets(manifest))
    prefix = key_prefix(manifest)
    default_section = manifest.get("name") or manifest.get("id") or ""
    found, seen = [], set()
    for _role, interface, fed in roles or ():
        for name, socket in (interface or {}).items():
            kind = CHOICE_KINDS.get(socket.get("type"))
            if kind is None or name in ignored or name in (fed or ()) or name in seen:
                continue
            seen.add(name)
            row = {"key": "%s%s" % (prefix, snake(name)), "input": name, "name": name, "kind": kind,
                   "section": socket.get("panel") or default_section, "default": socket.get("default")}
            if socket.get("description"):
                row["description"] = socket["description"]
            found.append(row)
    return found


def derivation_problems(manifest, roles, rows, report):
    """What a derived table says about itself when it cannot be believed - empty when it can.

    A table derived from nothing is a page of sliders no node reads, which is the same silent shape as a manifest
    with no `group_hints`. The caller falls back to the file's own rows on any of these, and shows them. With no role
    to derive from that is one fault and not three: the rest are symptoms of the same absent group.
    """
    manifest = manifest or {}
    report = report or {}
    if not roles:
        return ["no shader group node on the copies this table was derived from, so it is the manifest's own"]
    socket_rows = [row for row in manifest.get("settings") or []
                   if isinstance(row, dict) and row.get("input") and not row.get("target")]
    problems = []
    if socket_rows and not rows:
        problems.append("%d setting(s) are stated and the derivation found no socket - the group these copies wear is "
                        "not the one the manifest names" % len(socket_rows))
    if report.get("overrides_unmatched"):
        problems.append("%d stated setting(s) name a socket no group offers: %s"
                        % (len(report["overrides_unmatched"]), ", ".join(report["overrides_unmatched"][:6])))
    if report.get("ignored_missing"):
        problems.append("offered by no group, though the manifest sets it per part: %s - the rule has stopped matching"
                        % ", ".join(sorted(report["ignored_missing"])))
    # A role the manifest maps to a group of its own is a claim about the library: if no material of that role wears
    # the group, walking to the sockets gets nothing and the panel quietly loses every control the role should add.
    # An empty interface is not a worn group: a role the reader could not resolve comes back with no sockets, and
    # counting that as worn is how this check passed while seven controls were missing from the panel.
    worn = {role for role, interface, _fed in roles or () if interface}
    for role, names in (sorted(groups_by_role(manifest).items()) if rows else ()):
        if role not in worn:
            problems.append("'role_groups' gives the %s role the group %s, and no %s material wears it - that role's "
                            "controls are missing from the panel"
                            % (role, " or ".join(repr(name) for name in names), role))
    return problems


#: What Blender reports for a float socket whose range was never set. It is not a range: a property given it draws a
#: slider spanning the whole float type, which is a control a user cannot hit a value on.
FLOAT_FLOOR = -3.4028234663852886e+38


def _derived_row(name, socket, key, default_section):
    """One control built from what a group's interface says about `name`."""
    row = {"key": key, "input": name, "kind": SOCKET_KINDS.get(socket.get("type"), "number"),
           "name": name, "default": socket.get("default"),
           "section": socket.get("panel") or default_section}
    if row["default"] is None:
        row["default"] = 0.0 if row["kind"] == "number" else ([1.0, 1.0, 1.0, 1.0] if row["kind"] == "colour"
                                                             else False)
    if socket.get("description"):
        row["description"] = socket["description"]
    for field in ("min", "max"):
        value = socket.get(field)
        # `abs` because the ceiling is the mirror of the floor: an interface that set neither reports the full float
        # type range, and `ensure_properties` writes it straight into the property's slider.
        if isinstance(value, (int, float)) and abs(value) < abs(FLOAT_FLOOR) * 0.99:
            row[field] = value
    return row


def _same_control(row, other):
    """True when a stated row is about the control a derived row already is: same key, or same socket name."""
    if row.get("key") and other.get("key") and row["key"] == other["key"]:
        return True
    return bool(row.get("input")) and row.get("input") == other.get("input")


def _identical_row(left, right):
    """True when two settings rows are the same row: the same `stem`, or else the same `key`."""
    if left.get("stem") and right.get("stem"):
        return left["stem"] == right["stem"]
    return bool(left.get("key")) and left.get("key") == right.get("key")


def merge_settings(parent_rows, child_rows):
    """The two lists as one panel, in the order the shipped files already have.

    The child's sections come first, in the order it wrote them; the parent's follow, in the parent's order. Inside a
    section the child's rows keep their order and a parent row the child restates is replaced **field by field in
    place**, which is how a shader corrects one tooltip without restating the row or moving it down the panel.
    """
    child_sections = _sections(child_rows)
    parent_sections = [section for section in _sections(parent_rows) if section not in child_sections]
    merged = []
    for section in child_sections + parent_sections:
        rows = [dict(row) for row in child_rows if row.get("section") == section]
        for parent_row in (row for row in parent_rows if row.get("section") == section):
            match = next((row for row in rows if _identical_row(row, parent_row)), None)
            if match is None:
                rows.append(dict(parent_row))
            else:
                restated = dict(parent_row)
                restated.update(match)
                rows[rows.index(match)] = restated
        merged.extend(rows)
    return merged


def expand(manifest, seen=()):
    """`(expanded, problems)` - `manifest` with everything it inherits from its `extends` parent folded in.

    The schema is additive: a manifest with no `EXTENDS_FIELD` comes back as itself, so every file that exists today
    loads exactly as it did. A loop, a parent that cannot be read and a parent that is not an object are **reported**
    rather than raised, like everything else in this module - the caller gets what could be built and a sentence saying
    what could not.
    """
    parent_id = manifest.get(EXTENDS_FIELD) if isinstance(manifest, dict) else None
    if not parent_id:
        return dict(manifest), []
    if parent_id in seen:
        return None, ["'%s' loops: %s" % (EXTENDS_FIELD, " -> ".join(list(seen) + [parent_id]))]
    parent, problems = _read(path_for(parent_id))
    if parent is None:
        return None, ["'%s' names %r, and %s" % (EXTENDS_FIELD, parent_id, "; ".join(problems))]
    if not isinstance(parent, dict):
        return None, ["'%s' names %r, and that file does not hold a JSON object" % (EXTENDS_FIELD, parent_id)]
    parent, inherited = expand(parent, tuple(seen) + (parent_id,))
    problems = list(problems) + list(inherited)
    if parent is None:
        return None, problems

    merged = dict(parent)
    merged.pop(EXTENDS_FIELD, None)
    # Settings are resolved before the loop and outside it: a shader that states none still *inherits* the
    # interface's rows, and those have to be flattened out of their section blocks and given their property names,
    # which is what reading the child's keys alone would miss.
    prefix = manifest.get("property_prefix") or ""
    parent_rows = [normalise_row(row, prefix) for row in rows_from_settings(parent.get("settings"))]
    child_rows = [normalise_row(row, prefix) for row in rows_from_settings(manifest.get("settings"))]
    stated_settings = "settings" in manifest
    for key, value in manifest.items():
        if key in (EXTENDS_FIELD, "settings"):
            continue
        if key in OWN_KEYS:
            merged[key] = value
        elif key in LAID_OVER_KEYS:
            table = dict(parent.get(key) or {})
            for entry, name in (value or {}).items():
                if name is None:
                    table.pop(entry, None)
                else:
                    table[entry] = name
            merged[key] = table
        elif key in PER_RECIPE_KEYS:
            # `maps` is one flat list of rules, each naming the bodypart it is for. The child's rules come first and
            # the parent's follow for every bodypart the child did not write a rule for: a shader that restates the
            # body's maps does not lose the shared half's eye rules, and a bodypart the child does cover is its own.
            child_parts = {(rule.get("part") or "default") for rule in (value or []) if isinstance(rule, dict)}
            merged[key] = [rule for rule in (value or []) if isinstance(rule, dict)] + \
                          [rule for rule in (parent.get(key) or [])
                           if isinstance(rule, dict) and (rule.get("part") or "default") not in child_parts]
        else:
            # `bodyparts`, `model_map_nodes`, `bodypart_sockets` and anything added later: the child's list or table is
            # behaviour of its own - a part list is ordered, first substring wins - so it is taken whole.
            merged[key] = value
    if manifest.get("settings") is False or (stated_settings and manifest.get("settings") is None):
        # `"settings": null` is how a shader with none of the interface's materials declines its rows: a shader that
        # binds one image has no `Cry Switch` to drive, and inheriting seven rows that address nodes it has not got
        # would put seven dead controls in its panel. TOML cannot spell `null`, so `settings = false` says the same
        # thing there - and *absence* still means inherit, which is the meaning a converted file relies on.
        merged["settings"] = []
    elif parent_rows or child_rows:
        merged["settings"] = merge_settings(parent_rows, child_rows)
    # A part rule that names no material means the `default` role: the interface writes the shared table once without
    # repeating it on every row, and `validate` would otherwise refuse the expansion for naming `None`.
    if isinstance(merged.get("bodyparts"), list):
        merged["bodyparts"] = [dict(rule, role=rule.get("role", "default")) if isinstance(rule, dict) else rule
                           for rule in merged["bodyparts"]]
    # `property_prefix` named the namespace the rows' keys were completed from; the expansion is the flat object a reader
    # knows, so it does not carry the field that built it.
    merged.pop("property_prefix", None)
    return merged, problems


def chosen_id(context=None):
    """The id a scene is set to, or the default when it has not chosen. Read even when it is not installed."""
    scene = getattr(context, "scene", None)
    chosen = getattr(getattr(scene, "uma_scene", None), "shader", "") or ""
    return chosen or DEFAULT_ID


def active(context=None):
    """The manifest of the shader this scene shades with, with its problems.

    The choice is a scene property (`scene.uma_scene.shader`, empty meaning this add-on's default), because a scene
    handed to somebody else should carry the shader it was shaded with - and because the settings table below it is
    the shader's own interface, not ours. A scene that asks for a shader which is not installed (the file was
    removed, or the manifest with it) falls back to the default **and says so** rather than shading with nothing.
    """
    chosen = chosen_id(context)
    if chosen == DEFAULT_ID:
        return load(DEFAULT_ID)
    manifest, problems = load(chosen)
    if manifest is not None:
        return manifest, problems
    fallback, fallback_problems = load(DEFAULT_ID)
    return fallback, list(problems) + ["shading with %s instead" % DEFAULT_ID] + list(fallback_problems)


def items():
    """`(id, name, tooltip)` for every readable manifest, the default first - what a chooser lists.

    Built from the folder rather than from a hardcoded list, which is the whole point of a manifest: dropping a
    shader in makes it selectable, and removing one takes it out of the list without leaving a dead entry behind.
    """
    found = available()
    order = ([DEFAULT_ID] if DEFAULT_ID in found else []) + sorted(key for key in found if key != DEFAULT_ID)
    entries = []
    for manifest_id in order:
        manifest = found[manifest_id]
        entries.append((manifest_id, manifest.get("name") or manifest_id,
                        "%s: %d setting(s), for %s model(s), shaded from %s"
                        % (manifest.get("name") or manifest_id, len(manifest.get("settings") or []),
                           " and ".join(supports(manifest)) or "no", manifest.get("blend") or "?")))
    return entries



def looks_like_a_manifest(manifest):
    """True when a readable JSON object has the fields a shader manifest must have.

    `available()` lists what the folder holds, so it has to tell a shader from *any other* JSON that ends up in
    there. The rule used to be "it parsed into an object", and that was wrong the first time something else wrote a
    file into the folder: `shader_manifest_blend_check.py` put its own report beside the manifest it was checking
    (`umashader-0.2.6_blend_check.json`), and the chooser promptly offered it as a shader - `Shading` could be asked
    for it, and its id would have been read from the file name. A shader needs the `.blend` it is drawn from, the
    collection to append and the texture recipes to apply, so a JSON object with none of those is not one; it is
    skipped with no complaint, because a report is not a mistake the user made.

    `active()` deliberately stays tolerant - it is handed an id the user *chose*, and the design is that a manifest
    which is readable but incomplete still applies the parts it names. The folder-level filter below is what keeps a
    file that is not a manifest from being choosable in the first place, which is where the bug actually was.
    """
    if not isinstance(manifest, dict):
        return False
    for field in REQUIRED_TEXT:
        if not isinstance(manifest.get(field), str) or not manifest[field]:
            return False
    for field in REQUIRED_LIST:
        if not isinstance(manifest.get(field), list):
            return False
    for field in REQUIRED_DICT:
        if not isinstance(manifest.get(field), dict) or not manifest[field]:
            return False
    materials = manifest.get("role_materials")
    return isinstance(materials, dict) and bool(materials.get("default"))


#: `available()` cached against the folder's own state, because the panel asks for it on every redraw (through
#: `shader_of` and `shaders_in_use`) and each call is a `listdir` plus a dict build over every manifest. Measured on
#: 1001: `shaders_in_use()` was 1.0 ms per redraw, all of it this.
#:
#: The key is the folder plus **each manifest file's modification time**, which is what the docstring here used to claim
#: while the code keyed on the folder's top-level names alone. That was adequate only while every manifest was a file at
#: the top: once a shader is a directory, adding or editing `<id>/manifest.toml` changes nothing at the top level, so a
#: cached answer would outlive the edit it was made from. `available(refresh=True)` remains for a probe that rewrites a
#: manifest and asks again in the same process.
def running_version():
    """The Blender version this is running in, as a tuple, or `None` outside Blender."""
    try:
        import bpy                                                   # noqa: PLC0415 - only inside Blender
        return tuple(bpy.app.version)
    except ImportError:
        return None


def version_tuple(text):
    """`"5.3"` -> `(5, 3)`. Anything unreadable is `()`, which asks for nothing."""
    parts = []
    for piece in str(text or "").split("."):
        piece = piece.strip()
        if not piece.isdigit():
            break
        parts.append(int(piece))
    return tuple(parts)


def needs_newer_blender(manifest):
    """Why this manifest cannot be used here, or `""` when it can.

    A shader's library is a `.blend`, and one saved by a **newer** Blender opens in an older one with a warning and
    **undefined nodes**: `rating-1.2.0` is authored in 5.3 and loads in 5.2 with sixteen `NodeUndefined` - eight of them
    in the main `rating:shader` group, the light-evaluation ones - so the shader draws without its lighting while every
    count, material and socket still reads correctly. Silence is the expensive kind: the user sees a character shaded
    wrongly and nothing names the cause. The manifest states the version it needs (`requires_blender`), and this is the
    test the chooser and the panel share.
    """
    wanted = version_tuple((manifest or {}).get("requires_blender"))
    if not wanted:
        return ""
    running = running_version()
    if running is None:
        return ""
    if tuple(running[:len(wanted)]) >= wanted:
        return ""
    return ("%s needs Blender %s or newer for its library, and this is %s: it is not offered, because the nodes this "
            "version lacks load as undefined and the shader draws without them"
            % (manifest.get("name") or manifest.get("id"),
               ".".join(str(part) for part in wanted),
               ".".join(str(part) for part in running[:3])))


_AVAILABLE = (None, None)
#: The same stamp, for the manifests this Blender cannot use, and the reason each was left out.
_UNAVAILABLE = (None, {})

#: Library-less directories already reported, so the message below is said once per folder rather than on every redraw.
_REPORTED_DIRECTORIES = set()


def available(refresh=False):
    """Every readable manifest in the folder **this Blender can use**, by id - what a shader chooser will list.

    A manifest whose library was saved by a newer Blender is left out and keeps its reason in `unavailable()`, rather
    than being offered and drawing wrongly.
    """
    global _AVAILABLE, _UNAVAILABLE
    ids = shader_ids()
    stamp_parts = [DIRECTORY]
    for manifest_id in ids:
        path = path_for(manifest_id)
        try:
            stamp_parts.append((path, os.path.getmtime(path)))
        except OSError:
            stamp_parts.append((path, None))
    _report_stray_libraries()
    stamp = tuple(stamp_parts)
    if not refresh and _AVAILABLE[0] == stamp:
        return dict(_AVAILABLE[1])
    found, skipped = {}, {}
    for manifest_id in ids:
        manifest, _problems = load(manifest_id)
        if manifest is not None and looks_like_a_manifest(manifest):
            reason = needs_newer_blender(manifest)
            if reason:
                skipped[manifest.get("id") or manifest_id] = (manifest, reason)
                continue
            found[manifest.get("id") or manifest_id] = manifest
    _AVAILABLE = (stamp, dict(found))
    _UNAVAILABLE = (stamp, dict(skipped))
    return found


def unavailable():
    """`[(id, name, reason)]` for the manifests this Blender cannot use, so the panel can say why they are missing."""
    available()
    return [(manifest_id, (manifest or {}).get("name") or manifest_id, reason)
            for manifest_id, (manifest, reason) in sorted((_UNAVAILABLE[1] or {}).items())]


def _report_stray_libraries(directory=None):
    """Say once about a directory that holds a library but no manifest - the mistake a copied shader folder makes.

    A folder in `shaders/` that is not a shader is normal (`shipped_textures/`, `collection_presets/`), so only the
    shape of a *half-copied* shader is reported: a `.blend` with no `manifest.toml` beside it. Silence there is the
    expensive kind - the shader simply is not in the chooser, and nothing says why.
    """
    folder = directory or DIRECTORY
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        if not os.path.isdir(path) or name in _REPORTED_DIRECTORIES:
            continue
        if os.path.exists(os.path.join(path, MANIFEST_NAME)):
            continue
        try:
            libraries = [item for item in os.listdir(path) if item.lower().endswith(".blend")]
        except OSError:
            continue
        if not libraries:
            continue
        _REPORTED_DIRECTORIES.add(name)
        print("[uma_addon] %s holds %d .blend file(s) and no %s, so no shader is offered for it"
              % (name, len(libraries), MANIFEST_NAME))
