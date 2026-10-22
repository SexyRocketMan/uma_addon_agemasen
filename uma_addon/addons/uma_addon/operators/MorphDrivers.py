"""The facial morphs a pmx cannot carry: show/hide bindings today, material drivers next.

Why it exists
-------------
A umamusume face carries five morphs that are not shape keys: the cheek blush, the face shadow, the eye
manga, the static tears and the tear system. In the game each one is a `BindProperty` of a `FacialOtherMorph`
driven by a *locator transform* - `Cheek_Ctrl`, `Shade_Ctrl`, `Manga_Ctrl`, `Tear{n}_Ctrl` - and a pmx has
no field for any of it. The UmaViewer fork's exporter therefore writes them down instead
(`docs/PMX_EXTENSIONS.md` in that repository):

* the model comment, `mmd_root.comment_e_text`, an `object morphs:` line for the binds that show and hide
  objects, as `name:bind type:locator part:objects` separated by `;`
* each material's comment, `material.mmd_material.comment`, a `morph=` token for the binds that touch a
  material, as `name:bind type:part:property`

Nothing else reads either line. A model without them, or an add-on without this file, simply has a face whose
blush and tears sit wherever they were exported.

What this does
--------------
`Build Morph Drivers` (`uma.build_morph_drivers`) walks the tokens of every uma in the scene and drives the
visibility ones from the locator's own channel:

    the objects of a bind      hide_viewport *and* hide_render   <-   expression(locator channel)

The channel is the part the token names - `ScaX` is `pose.bones["<locator>"].scale[0]`, `PosY` is
`location[1]` - as a `SINGLE_PROP` variable on the armature, the same route `EarConvert.py` and
`UmaShaderControl._add_driver` take. Both `hide_viewport` and `hide_render` are driven: the first is only the
viewport, and a tear that vanished from the viewport but kept rendering would be worse than no driver at all.

Measured, not assumed
--------------------
The add-on's own `shader_driver_eval_check.py` records the trap this follows: a Python write to a custom
property does not tag the datablock, so the dependency graph never re-evaluates the driver and it keeps
whatever value it had the first time. So the build tags every id it touched and then *verifies* - it moves the
locator and reads the visibility back - instead of trusting that the drivers were added.

What is not driven yet: `Cheek_Ctrl` and `Shade_Ctrl`. Their tokens are read and reported, but they belong to
materials, the uma shader has no input for either, and the face-region port they would drive is documented
rather than implemented (`docs/FACE_PIXEL_PROGRAM.md`). The tear binds are reported and skipped: they drive a
particle system this add-on does not have.
"""

import bpy

TAG = "morph-1"

#: The binds that show and hide objects, and how. `Select` and `EyeSelect` pick an alternative, the rest are a
#: switch. `TearSide`/`TearWeight` are here only to be reported - they belong to the tear system.
VISIBILITY_TYPES = ("Enable", "Select", "EyeSelect")
SKIPPED_TYPES = ("TearSide", "TearWeight", "TearSelect", "TearSpeed")


def _text(block):
    """The body of one of the model's comments.

    mmd_tools keeps a model comment in a Text datablock and leaves its *name* in `mmd_root.comment_e_text`,
    so a plain string is usually a name to look up rather than the comment itself. Both routes are taken,
    and the field may also be the datablock already.
    """
    if block is None:
        return ""
    if hasattr(block, "as_string"):
        return block.as_string()
    found = bpy.data.texts.get(block)
    if found is not None:
        return found.as_string()
    return block


def _comment(props):
    """The model comment text, English first."""
    if props is None:
        return ""
    return _text(getattr(props, "comment_e_text", None)) or _text(getattr(props, "comment_text", None))


def parse_object_morphs(comment):
    """`name:bind type:locator part:objects;...` to a list of dicts, tolerant of anything else in the text.

    The exporter writes one line among the model's description lines, so this finds the label first and then
    reads up to the end of that line. A token it cannot make sense of is skipped, not fatal.
    """
    binds = []
    label = "object morphs:"
    at = comment.find(label)
    if at < 0:
        return binds
    line = comment[at + len(label):].splitlines()[0]
    for chunk in line.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        fields = chunk.split(":")
        if len(fields) < 3:
            continue
        name, kind, part = fields[0].strip(), fields[1].strip(), fields[2].strip()
        objects = [name_ for name_ in (fields[3].split(",") if len(fields) > 3 else []) if name_]
        if not name or not kind or not part:
            continue
        binds.append({"morph": name, "type": kind, "part": part, "objects": objects})
    return binds


def parse_material_morphs(comment):
    """`morph=name:kind:part:property[,part:property...]` to a list of dicts, or [] when there is none.

    The parts and their properties alternate after the first two fields and are separated by commas
    (`Cheek_Ctrl:Texture:ScaX:_CheekRate,ScaY:_CheekRate`), so the tail has to be split on the commas first -
    splitting the whole token on colons turns a two-bind morph into fields that are not pairs.
    """
    binds = []
    if not comment:
        return binds
    at = comment.find("morph=")
    if at < 0:
        return binds
    token = comment[at + len("morph="):].split()
    token = token[0] if token else ""
    for chunk in token.split(";"):
        fields = chunk.split(":")
        if len(fields) < 3:
            continue
        name, kind = fields[0].strip(), fields[1].strip()
        pairs = []
        for pair in ":".join(fields[2:]).split(","):
            parts = pair.split(":")
            if len(parts) == 2:
                    pairs.append((parts[0].strip(), parts[1].strip()))
        if name and kind and pairs:
            binds.append({"morph": name, "type": kind, "pairs": pairs})
    return binds


def locator_channel(part):
    """A locator part to (data path on the armature, array index)."""
    axis = {"X": 0, "Y": 1, "Z": 2}.get(part[-1:].upper())
    if axis is None:
        return None, 0
    if part.startswith("Sca"):
        return "scale", axis
    if part.startswith("Pos"):
        return "location", axis
    return None, 0


def _character_roots(context):
    """Every uma in the scene: mmd_tools marks the root empty with `mmd_type` ROOT."""
    roots = []
    for obj in bpy.data.objects:
        if getattr(obj, "mmd_type", "") == "ROOT":
            roots.append(obj)
    if not roots:
        active = context.active_object
        for candidate in [getattr(active, "parent", None)]:
            if candidate is not None and getattr(candidate, "mmd_type", "") == "ROOT":
                roots.append(candidate)
    return roots


def _armature_of(root):
    """The armature under a root empty, or the root's own if it is one."""
    if root.type == "ARMATURE":
        return root
    for child in root.children_recursive:
        if child.type == "ARMATURE":
            return child
    return None


def _expression(kind, index, count):
    """The driver expression for one object of a bind, as a function of the locator value `var`."""
    if kind == "EyeSelect":
        # the game shows object i and i + count/2 for value i: one pair, left and right
        half = count // 2 if count % 2 == 0 else count
        variant = index if index < half else index - half
        return "abs(var - %d) < 0.5" % variant
    if kind == "Select":
        return "abs(var - %d) < 0.5" % index
    return "var > 0.5"


def _drive(obj, expression, armature, bone_name, data_path, index):
    """Drive an object's viewport and render visibility from one channel of a bone, idempotently."""
    made = 0
    for prop in ("hide_viewport", "hide_render"):
        # rebuild rather than stack: a second run must leave one driver per property, not two
        current = obj.animation_data.drivers.find(prop) if obj.animation_data else None
        if current is not None:
            obj.driver_remove(prop)
        driver = obj.driver_add(prop).driver
        driver.type = "SCRIPTED"
        driver.expression = expression
        variable = driver.variables.new()
        variable.name = "var"
        variable.type = "SINGLE_PROP"
        target = variable.targets[0]
        target.id_type = "OBJECT"
        target.id = armature
        path = 'pose.bones["%s"].%s' % (bone_name, data_path)
        target.data_path = "%s[%d]" % (path, index)
        made += 1
    return made


def build(context, roots=None):
    """Walk every uma's comment tokens and put the visibility drivers on. Returns a report."""
    report = {"tag": TAG, "drivers": 0, "objects": 0, "characters": [], "notes": [], "skipped": []}
    for root in (roots if roots is not None else _character_roots(context)):
        entry = {"root": root.name, "drivers": 0, "morphs": []}
        report["characters"].append(entry)

        props = getattr(root, "mmd_root", None)
        comment = _comment(props)
        binds = parse_object_morphs(comment)
        if not binds:
            report["notes"].append("%s: no 'object morphs:' in the model comment" % root.name)
            continue

        armature = _armature_of(root)
        if armature is None:
            report["notes"].append("%s: no armature, so no locator to read" % root.name)
            continue

        # the material-bound ones are read as well, so the report says what this model carries even though
        # the shader side is not built: no uma shader has an input for the cheek rate or the face shadow
        for mesh in root.children_recursive:
            if mesh.type != 'MESH' or not mesh.data.materials:
                continue
            for slot in mesh.data.materials:
                material_binds = parse_material_morphs(
                    getattr(getattr(slot, 'mmd_material', None), 'comment', ''))
                for bind in material_binds:
                    entry['morphs'].append('%s(%s, not driven yet)' % (bind['morph'], bind['type']))

        for bind in binds:
            kind = bind["type"]
            if kind in SKIPPED_TYPES:
                report["skipped"].append("%s (%s)" % (bind["morph"], kind))
                continue
            if kind not in VISIBILITY_TYPES:
                report["notes"].append("%s: %s bind is not one this file knows" % (root.name, kind))
                continue
            bone_name = bind["morph"]
            if bone_name not in armature.pose.bones:
                # an export taken with the extra morphs off has no locator bones: nothing to drive from
                report["notes"].append("%s: no '%s' bone, so %s stays as exported"
                                       % (root.name, bone_name, bind["morph"]))
                continue
            data_path, index = locator_channel(bind["part"])
            if data_path is None:
                report["notes"].append("%s: locator part '%s' is not one this file knows"
                                       % (root.name, bind["part"]))
                continue
            objects = [bpy.data.objects.get(name) for name in bind["objects"]]
            objects = [obj for obj in objects if obj is not None]
            if not objects:
                report["notes"].append("%s: %s names no object that is in the file"
                                       % (root.name, bind["morph"]))
                continue
            for position, obj in enumerate(objects):
                count = len(objects)
                made = _drive(obj, _expression(kind, position, count), armature, bone_name, data_path, index)
                entry["drivers"] += made
                report["drivers"] += made
                report["objects"] += 1
            entry["morphs"].append("%s(%s -> %d object(s))" % (bind["morph"], kind, len(objects)))

        # the trap the add-on's own checks record: a python write does not tag, and an untagged id keeps
        # whatever value its drivers had first. Tag everything the drivers read or write, then settle.
        armature.update_tag()
        for obj in bpy.data.objects:
            obj.update_tag()
        bpy.context.view_layer.update()

    return report


def verify(context, roots=None):
    """Move each Enable locator between 0 and 1 and read the objects' visibility back.

    Only Enable binds are checked, because that one's expected state is unambiguous: hidden at or below 0.5,
    shown above it. Select and EyeSelect pick an alternative by index, where the expected state depends on the
    token, and a wrong reading there is better found by looking at the scene.
    """
    results = {'checked': 0, 'wrong': [], 'notes': []}
    for root in (roots if roots is not None else _character_roots(context)):
        props = getattr(root, 'mmd_root', None)
        comment = _comment(props)
        armature = _armature_of(root)
        if armature is None:
            continue
        for bind in parse_object_morphs(comment):
            if bind['type'] != 'Enable' or bind['morph'] not in armature.pose.bones:
                continue
            data_path, index = locator_channel(bind['part'])
            if data_path is None:
                continue
            bone = armature.pose.bones[bind['morph']]
            objects = [obj for obj in (bpy.data.objects.get(name) for name in bind['objects']) if obj]
            if not objects:
                continue
            for value in (0.0, 1.0):
                getattr(bone, data_path)[index] = value
                armature.update_tag()
                for obj in objects:
                    obj.update_tag()
                bpy.context.view_layer.update()
                expected_hidden = value <= 0.5
                results['checked'] += 1
                for obj in objects:
                    actual = bool(obj.hide_viewport)
                    if actual != expected_hidden:
                        results['wrong'].append({'object': obj.name, 'locator': bind['morph'],
                                                 'value': value, 'reads': actual,
                                                 'expected': expected_hidden})
            getattr(bone, data_path)[index] = 1.0
    return results


class UMA_OT_build_morph_drivers(bpy.types.Operator):
    """Drive the eyes' manga, the static tears and the other show/hide morphs from their locators"""

    bl_idname = "uma.build_morph_drivers"
    bl_label = "Build Morph Drivers"
    bl_description = ("Read the 'object morphs:' line the exporter writes into the model comment and drive "
                      "each object's viewport and render visibility from its locator bone")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        report = build(context)
        if not report["drivers"]:
            self.report({'WARNING'}, "%s: %d driver(s) - %s" % (
                TAG, report["drivers"], "; ".join(report["notes"]) or "nothing to drive"))
            return {'CANCELLED'}
        verification = verify(context)
        text = "%s: %d driver(s) on %d object(s)" % (TAG, report["drivers"], report["objects"])
        if verification["wrong"]:
            first = verification["wrong"][0]
            self.report({'WARNING'}, "%s, but %s reads %s at %s (wanted %s)"
                        % (text, first["object"], first["reads"], first["value"], first["expected"]))
        else:
            self.report({'INFO'}, text)
        if report["skipped"]:
            self.report({'INFO'}, "left alone (no particle system here): %s" % ", ".join(report["skipped"]))
        return {'FINISHED'}
