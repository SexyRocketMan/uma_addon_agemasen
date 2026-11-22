"""The facial morphs a pmx cannot carry: show/hide bindings today, material drivers next.

Why it exists
-------------
A umamusume face carries five morphs that are not shape keys: the cheek blush, the face shadow, the eye
manga, the static tears and the tear system. In the game each one is a `BindProperty` of a `FacialOtherMorph`
driven by a *locator transform* - `Cheek_Ctrl`, `Shade_Ctrl`, `Manga_Ctrl`, `Tear{n}_Ctrl` - and a pmx has
no field for any of it. The UmaViewer fork's exporter therefore writes them down instead
(`docs/PMX_EXTENSIONS.md` in that repository, which defines what is written; `docs/PMX_METADATA_CONTRACT.md`
here defines what may be relied on, including the metadata format version rule and what to do when the
texture folder did not travel with the model):

* the model comment, `mmd_root.comment_e_text`, an `object morphs:` line for the binds that show and hide
  objects, as `name:bind type:locator part:objects` separated by `;`
* each material's comment, `material.mmd_material.comment`, a `morph=` token for the binds that touch a
  material, as `name:bind type:part:property`

Nothing else reads either line. A model without them, or an add-on without this file, simply has a face whose
blush and tears sit wherever they were exported.

What this does
--------------
The parts these tokens name are *deploy vertex morphs* in the export now: the exporter rests every decal
collapsed onto a point inside the head - zero-area triangles, invisible - and one vertex morph per part puts
it back (`Blush`, the eight eye manga, `Tear_L`, `Tear_R`). So visibility needs no driver at all:
an MMD shape key shows the decal, and this module no longer drives `hide_viewport` or material alpha.

What is left to do here is the half a vertex morph cannot hold - nothing today, and what it *can* still do is
tell the Shading operator which materials belong to those decal parts, so a pass leaves them alone
(`decal_materials`): shading one wraps it in the character's outline and paints a decal with a body-part
shader, which is what made the eye manga come out looking like extra eyes.

Measured, not assumed
---------------------
`report_export` is the check, not a claim: it reads the tokens back out of the model and counts the deploy
morphs the imported mesh actually has, so a file whose parts did not survive the round trip says so.
"""

import re

import bpy
from ..utils import audit

TAG = "morph-1"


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
        objects = []
        for entry in (fields[3].split(",") if len(fields) > 3 else []):
            entry = entry.strip()
            if not entry:
                continue
            object_name, _, materials = entry.partition(">")
            objects.append({"name": object_name.strip(),
                            "materials": [part for part in materials.split("+") if part]})
        if not name or not kind or not part:
            continue
        binds.append({"morph": name, "type": kind, "part": part, "objects": objects})
    return binds


def _armature_of(root):
    """The armature under a root empty, or the root's own if it is one."""
    if root.type == "ARMATURE":
        return root
    for child in root.children_recursive:
        if child.type == "ARMATURE":
            return child
    return None


def _roots(roots=None):
    """The umas to read: the ones given, or every root empty in the file."""
    if roots is not None:
        return list(roots)
    return [obj for obj in bpy.data.objects if getattr(obj, "mmd_type", "") == "ROOT"]


def _character_materials(root):
    """The materials this character's own meshes use - the scope every driver build has to work in.

    Every builder used to take `bpy.data.materials` whole and then point its drivers at the root it was currently
    iterating (`variable.targets[0].id = root`). In a file with two characters both passes matched both characters'
    materials - they are named the same, and `mmd_tools` only disambiguates with a `.001` suffix - so the *last*
    root iterated ended up owning every decal driver in the file, and the first character's decals followed the
    second character's sliders. A driver has exactly one target, so the honest answer is a per-character scope:
    this character's meshes, and a material is claimed by the first character that uses it (the caller reports it
    when a later one needs it too).
    """
    found = []
    seen = set()
    for obj in root.children_recursive:
        slots = getattr(obj, "material_slots", None)
        if not slots:
            continue
        for slot in slots:
            material = slot.material
            if material is None or material in seen:
                continue
            seen.add(material)
            found.append(material)
    return found


def _claim(candidates, claimed):
    """Drop the materials another character already hooked, and claim the rest."""
    if claimed is None:
        return list(candidates)
    fresh = [material for material in candidates if material not in claimed]
    claimed.update(fresh)
    return fresh


def _material_comments():
    """Every material's comment, by material, for the `morph=` and `blend=` tokens."""
    found = {}
    for material in bpy.data.materials:
        props = getattr(material, "mmd_material", None)
        comment = getattr(props, "comment", "") or ""
        if comment:
            found[material] = comment
    return found


#: The bracket roles this add-on puts on a material so its purpose is visible in a list of thirty stock names:
#: `... [face]`, `... [bdy]`, `... [decal]`. A *copy* is named that way by `Shading`, and every lookup that matches a
#: material to the pmx's own name has to see through it - the decal set, the `@_@` spin's material, the tear sheets.
#: Only these words count, so a model material whose own name ends in `[something]` is left alone.
ROLE_SUFFIXES = ("bdy", "body", "hair", "brows", "face", "tail", "eye", "eye_inner", "decal", "stock", "outline")


def base_material_name(name):
    """`name` without a trailing ` [role]` this add-on added, so a copy answers the questions its stock name did."""
    name = name or ""
    if not name.endswith("]"):
        return name
    head, _sep, bracket = name.rpartition(" [")
    if bracket[:-1] in ROLE_SUFFIXES:
        return head
    return name


def is_spin_material(name):
    """True for the `@_@` material - both eyes, one of which `mmd_tools` leaves with a `.001` on the end."""
    bare = base_material_name(name)
    return bare == SPIN_MATERIAL or bare.startswith(SPIN_MATERIAL + ".")


def role_suffix(name):
    """The ` [role]` this add-on put on `name`, or `""`."""
    if not (name or "").endswith("]"):
        return ""
    head, sep, bracket = name.rpartition(" [")
    if head and bracket[:-1] in ROLE_SUFFIXES:
        return sep + bracket
    return ""


def decal_materials(roots=None):
    """The materials of the parts the extra morphs drive - the ones a shading pass has to leave alone.

    Read from the tokens, not from a name pattern: `object morphs:` names the materials of every object a bind
    shows and hides (the eye manga, the static tears), and `blend=multiply` marks the cheek, whose map the game
    multiplies in. Each of these is a decal the model shows by deploying it with a vertex morph, so it is an
    overlay with its own texture, not a body surface: shading one wraps it in the outline and paints it with a
    part shader.

    Names come back as the prefix mmd_tools leaves them under - it appends `.001` to the second copy of a
    material it already knows, and the eye manga are exactly that pair - so callers match with
    `material_name == name or material_name.startswith(name + ".")`.
    """
    names = set()
    for root in _roots(roots):
        for bind in parse_object_morphs(_comment(getattr(root, "mmd_root", None))):
            for entry in bind.get("objects", []):
                names.update(entry.get("materials", []))
    for material, comment in _material_comments().items():
        # A decal material is one the game paints as an overlay. Two tokens say so: `blend=multiply` is the
        # cheek, and `scroll=<cols>x<rows>` is an animated tear's sprite sheet - a scrolling sheet is a decal
        # like any other, and it needs the same draw settings (blended, no shadow, *no backface culling*: the
        # right-eye instances are mirrored, which reverses their winding, and a culled backface makes the whole
        # tear invisible in a rendered view while it still shows in the solid viewport).
        #
        # A material with a `morph=` token is *not* necessarily one - the face carries the Shade_Ctrl token and
        # is the material shading has to work on - so that token alone says nothing about how to draw it.
        if "blend=multiply" in comment or "scroll=" in comment:
            # The **bare** name, because that is the form every consumer compares against: they strip the ` [role]`
            # suffix off the *candidate* only (`is_decal` in Umashader, the matching below), so a set holding the
            # bracketed name matched nothing on the second run. Measured end to end: run 1 renamed the cheek to
            # `mtl_chr1038_26_cheek [decal]`; run 2's set then held that *bracketed* name, `is_decal` said no, no part
            # rule matches `mtl_chr1038_26_cheek`, and the `[stock]` pass renamed a decal to `... [stock]`.
            names.add(base_material_name(material.name))
    return names


#: The material of the dizzy eye manga - index 0 of the four, the `@_@` face. Only its texture turns; the rest
#: of the manga are still pictures.
SPIN_MATERIAL = "mtl_eff_chr_emo_eye_000"

#: The two properties the turn is driven by, on the character's root empty. `Spin_Speed` is the rate in turns per
#: second (0 stops it, which is why it is the switch) and `Spin` is a manual offset in turns, for posing a still
#: frame at a chosen angle. One pair for both eyes, because the game spins them together.
SPIN_SPEED_PROPERTY = "Spin_Speed"
SPIN_OFFSET_PROPERTY = "Spin"
SPIN_PROPERTY = SPIN_SPEED_PROPERTY

#: The centre of the decal's UV space. The exported quad's UVs are the full 0..1 square, so the spirals' centre
#: is the middle of that square - turning around the origin instead is what put the pivot in a corner.
SPIN_CENTER = (0.5, 0.5, 0.0)

#: vmd/mmd are 30 fps and Blender's frame number is scene-defined; the angle is per *second* so the rate is what
#: the user asked for whatever the scene's frame rate is. 2*pi / 24 turns one full circle per 24 frames.
SPIN_ANGLE_PER_TURN = 6.283185307179586
SPIN_FRAMES_PER_SECOND = 24.0


def _texture_vector_inputs(material):
    """The image texture nodes of a material whose sampling the turn has to go through."""
    tree = material.node_tree
    if tree is None:
        return []
    return [node for node in tree.nodes if node.type == "TEX_IMAGE" and node.inputs.get("Vector") is not None]


def build_spin(roots=None, claimed=None):
    """Make the `@_@` decal turn, the way the game does it: its texture is turned, the quad is not.

    Blender cannot animate a UV layer - a shape key moves vertices, not texture coordinates - so a turn cannot be a
    morph (and the exporter used to spend seven uv morphs per eye trying; it stopped writing any uv morphs at all).
    The spin lives in the material instead: a Vector Rotate node between the UV and the texture, centred on the middle
    of the decal's UV square, driven by two properties on the character's root empty - `Spin_Speed` (turns per second,
    0 stops it) and `Spin` (a manual offset in turns) - so it turns on its own as the timeline plays and needs no
    setup from the user.

    Idempotent: a second run reuses the node and replaces the driver rather than stacking a second turn on top.
    """
    report = {"tag": TAG, "materials": 0, "drivers": 0, "notes": []}
    claimed = set() if claimed is None else claimed
    for root in _roots(roots):
        materials = _claim([m for m in _character_materials(root) if is_spin_material(m.name)], claimed)
        if not materials:
            continue
        _ensure_property(root, SPIN_SPEED_PROPERTY, 0.5, 0.0, 20.0,
                         "Turn rate of the @_@ eye manga, in turns per second. 0 holds it still")
        _ensure_property(root, SPIN_OFFSET_PROPERTY, 0.0, 0.0, 1.0,
                         "Manual offset of the @_@ eye manga, in turns on top of the speed")
        for material in materials:
            tree = material.node_tree
            if tree is None:
                report["notes"].append("%s: no node tree" % material.name)
                continue
            rotate = next((node for node in tree.nodes
                           if node.type == "VECTOR_ROTATE" and node.label == "Spin"), None)
            if rotate is None:
                rotate = tree.nodes.new("ShaderNodeVectorRotate")
                rotate.name = "UMA Spin"
                rotate.label = "Spin"
                rotate.rotation_type = "Z_AXIS"
                rotate.location = (-600, 0)
                # the turn goes *through* whatever already feeds the texture (a Shading run leaves the decal on
                # its own MMD shader group, whose Base UV output is the source) rather than replacing it
                for node in _texture_vector_inputs(material):
                    source = node.inputs["Vector"]
                    if source.links:
                        tree.links.new(source.links[0].from_socket, rotate.inputs["Vector"])
                    else:
                        uv = next((n for n in tree.nodes if n.type == "UVMAP"), None)
                        if uv is None:
                            uv = tree.nodes.new("ShaderNodeUVMap")
                            uv.location = (-800, 0)
                            uv.uv_map = "UVMap"
                        tree.links.new(uv.outputs["UV"], rotate.inputs["Vector"])
                    tree.links.new(rotate.outputs["Vector"], source)
            rotate.inputs["Center"].default_value = SPIN_CENTER
            path = 'nodes["%s"].inputs["Angle"].default_value' % rotate.name
            if tree.animation_data is not None:
                for curve in [c for c in tree.animation_data.drivers if c.data_path == path]:
                    tree.animation_data.drivers.remove(curve)
            driver = rotate.inputs["Angle"].driver_add("default_value").driver
            driver.type = "SCRIPTED"
            # a driver expression may not read the scene's fps without auto-run, so the rate is a property and
            # the frames-per-second is a constant: 24 frames per second is what an mmd timeline is
            # angle = turns per second * frames / 24, plus the manual offset: one expression, no auto-run needed
            driver.expression = "frame * var * %.16f + offset * %.16f" % (
                SPIN_ANGLE_PER_TURN / SPIN_FRAMES_PER_SECOND, SPIN_ANGLE_PER_TURN)
            variable = driver.variables.new()
            variable.name = "var"
            variable.type = "SINGLE_PROP"
            variable.targets[0].id_type = "OBJECT"
            variable.targets[0].id = root
            variable.targets[0].data_path = '["%s"]' % SPIN_SPEED_PROPERTY
            offset = driver.variables.new()
            offset.name = "offset"
            offset.type = "SINGLE_PROP"
            offset.targets[0].id_type = "OBJECT"
            offset.targets[0].id = root
            offset.targets[0].data_path = '["%s"]' % SPIN_OFFSET_PROPERTY
            report["materials"] += 1
            report["drivers"] += 1
        root.update_tag()
        if armature := _armature_of(root):
            armature.update_tag()
        bpy.context.view_layer.update()
    return report


def _ensure_property(owner, name, default, minimum, maximum, description):
    """A float custom property with the UI bounds set, created once and left alone after that."""
    if name in owner:
        return
    owner[name] = default
    try:
        owner.id_properties_ui(name).update(min=minimum, max=maximum, soft_min=minimum, soft_max=maximum,
                                            description=description)
    except Exception:  # pragma: no cover - older Blender without id_properties_ui
        pass




def setup_advanced_morphs(roots=None):
    """Everything the advanced morphs need that the shader setup does not: the turn, and the decal materials.

    Kept apart from the Shading run so it can be done on its own - a model that is never shaded still gets a
    turning `@_@` - and called from Shading only when the scene's `advanced_morphs` switch is on.
    """
    report = {"tag": TAG, "spin": None, "tear_scroll": None, "decal_materials": 0}
    # one claim set for the whole setup: a material can only follow one character, so the first character that
    # uses it hooks it and a later one that shares it is left alone (rather than silently stealing the driver,
    # which is what taking `bpy.data.materials` per character used to do)
    claimed = set()
    report["spin"] = build_spin(roots, claimed=claimed)
    report["tear_scroll"] = build_tear_scroll(roots, claimed=claimed)
    for root in _roots(roots):
        names = decal_materials([root])
        scoped = set(_character_materials(root))
        # `==` is not enough: mmd_tools leaves the second copy of a material as `<name>.001`, so the right eye's
        # `@_@` material was left out of this loop entirely - it kept the rotate node `build_spin` gave it (that pass
        # matches by prefix) but not the CLIP its turn needs, and the spiral showed its neighbours in the corners.
        # Measured on 1001: `mtl_eff_chr_emo_eye_000` came out CLIP and `mtl_eff_chr_emo_eye_000.001` REPEAT.
        def _is_decal_copy(material):
            for name in names:
                bare = base_material_name(material.name)
                if bare == name or bare.startswith(name + "."):
                    return True
            return False

        materials = [m for m in bpy.data.materials if m in scoped and _is_decal_copy(m)]
        for material in materials:
            material.surface_render_method = "BLENDED"
            material.use_transparent_shadow = True
            material.use_backface_culling = False
            # Two decals want opposite things, and the animation decides which:
            #
            # * the @_@ turn rotates a full-square UV, so its corners leave 0..1 and a repeated map shows its
            #   opposite edge in them (measured) - clipping is right, nothing outside the map exists;
            # * a tear scroll translates by a whole sprite-sheet cell, and wrapping lands exactly on the next
            #   frame - that is what a sprite sheet is, so those maps stay on repeat.
            spinning = is_spin_material(material.name)
            for node in _texture_vector_inputs(material):
                node.extension = "CLIP" if spinning else "REPEAT"
            material.update_tag()
            report["decal_materials"] += 1
    return report


#: The property the tear scroll is driven by: sheet frames per second, 0 stops it. The sheet grid is the
#: material's `scroll=<cols>x<rows>` token, written by the exporter from the tear prefab's asset table.
TEAR_SCROLL_PROPERTY = "Tear_Scroll"


def _grid_from_comment(comment):
    """The `scroll=<cols>x<rows>` token as (cols, rows), or None."""
    for token in (comment or "").split():
        if not token.startswith("scroll="):
            continue
        match = re.match(r"scroll=(\d+)x(\d+)$", token)
        if match:
            return int(match.group(1)), int(match.group(2))
    return None


def build_tear_scroll(roots=None, claimed=None):
    """Roll the tear sprite sheets the way the game does: the texture moves a sheet frame at a time.

    The grid an animated tear steps through travels as `scroll=<cols>x<rows>` in its material comment - the pmx
    carries no uv morphs for it (an older export did, which Blender could not play either: a uv morph cannot be
    animated here, a shape key moves vertices and not texture coordinates). So the material gets a Mapping node whose
    location steps over the sheet: `k = floor(frame * Tear_Scroll)` picks the sheet frame, the column moves x by one
    cell and the row moves y by one row - a grid step, not a smooth slide, because a smooth slide would show the
    seams between frames.

    Only materials whose comment carries the grid are touched; the static tear decal has no grid and stays put.
    """
    report = {"tag": TAG, "materials": 0, "drivers": 0, "notes": []}
    claimed = set() if claimed is None else claimed
    for root in _roots(roots):
        scoped = set(_character_materials(root))
        found = [(material, _grid_from_comment(comment))
                 for material, comment in _material_comments().items()
                 if material in scoped]
        found = [(material, grid) for material, grid in found if grid is not None]
        keep = set(_claim([material for material, _grid in found], claimed))
        materials = [(material, grid) for material, grid in found if material in keep]
        if not materials:
            continue
        _ensure_property(root, TEAR_SCROLL_PROPERTY, 1.0, 0.0, 30.0,
                         "Tear scroll rate, in sprite-sheet frames per second. 0 holds the sheet still; 1 is "
                         "the speed the game runs them at")
        for material, (columns, rows) in materials:
            tree = material.node_tree
            if tree is None:
                continue
            mapping = next((node for node in tree.nodes
                            if node.type == "MAPPING" and node.label == "Tear Scroll"), None)
            if mapping is None:
                mapping = tree.nodes.new("ShaderNodeMapping")
                mapping.name = "UMA Tear Scroll"
                mapping.label = "Tear Scroll"
                mapping.location = (-600, -200)
                for node in _texture_vector_inputs(material):
                    source = node.inputs["Vector"]
                    if source.links:
                        tree.links.new(source.links[0].from_socket, mapping.inputs["Vector"])
                    else:
                        uv = next((n for n in tree.nodes if n.type == "UVMAP"), None)
                        if uv is None:
                            uv = tree.nodes.new("ShaderNodeUVMap")
                            uv.location = (-800, -200)
                            uv.uv_map = "UVMap"
                        tree.links.new(uv.outputs["UV"], mapping.inputs["Vector"])
                    tree.links.new(mapping.outputs["Vector"], source)
            path = 'nodes["%s"].inputs["Location"].default_value' % mapping.name
            if tree.animation_data is not None:
                for curve in [c for c in tree.animation_data.drivers if c.data_path == path]:
                    tree.animation_data.drivers.remove(curve)
            for axis, expression in (
                (0, "(floor(frame * var) %% %d) / %.1f" % (columns, columns)),
                (1, "-(floor(floor(frame * var) / %.1f) / %.1f)" % (columns, rows)),
            ):
                driver = mapping.inputs["Location"].driver_add("default_value", axis).driver
                driver.type = "SCRIPTED"
                driver.expression = expression
                variable = driver.variables.new()
                variable.name = "var"
                variable.type = "SINGLE_PROP"
                variable.targets[0].id_type = "OBJECT"
                variable.targets[0].id = root
                variable.targets[0].data_path = '["%s"]' % TEAR_SCROLL_PROPERTY
                report["drivers"] += 1
            report["materials"] += 1
        root.update_tag()
        if armature := _armature_of(root):
            armature.update_tag()
        bpy.context.view_layer.update()
    return report




def _why_no_deploy_morphs(comment):
    """Why a model carries no deploy morphs - three different answers, and only one of them is a problem.

    Measured need (the user's): the old single sentence - "the mesh carries no deploy morphs" - read the same
    for a model exported before the advanced morphs existed and for a current export whose setup did not land.
    Those are opposite situations, so the sentence has to say which one it is:

    * `extra_morphs=off` in the export settings: the parts are *not in the file*, by request. Nothing to do;
    * no export settings line at all: a format-1 export (pre-2.34), written before the line and before the
      morphs. Nothing to do but re-export;
    * `extra_morphs=on`: the export says the morphs are in there, so their absence means this add-on or the
      importer lost them - a real failure, and the sentence says so.
    """
    if not comment:
        return ("no deploy morphs, and no model comment at all: a plain MMD model or a pre-2.34 export, "
                "so there is nothing to expect")
    lines = _model_lines(comment)
    extra = _export_settings(lines.get("export settings")).get("extra_morphs")
    if extra == "off":
        return ("no deploy morphs, because it was exported with extra_morphs=off - the parts are not in this "
                "file by design, so there is nothing to do")
    if extra is None:
        version = lines.get("metadata format") or "1"
        if version.isdigit() and int(version) >= 2:
            return ("no deploy morphs and no `export settings:` line, although the comment claims metadata format "
                    "%s - the exporter writes that line together with the format, so the comment was stripped or "
                    "rewritten, and there is no way to tell a design choice from a failure" % version)
        return ("no deploy morphs and no `export settings:` line (metadata format %s): a pre-2.34 export, which "
                "predates them - re-export to get them" % version)
    return ("NO deploy morphs although the export says extra_morphs=%s: the file was written with them, so this "
            "is a setup or import failure rather than a missing feature" % extra)


def report_export(roots=None):
    """What the export's extra morphs actually turned into, read back from the imported model.

    Counts the tokens and the deploy shape keys the mesh has, so a file whose parts did not survive the round
    trip is visible in the report instead of being discovered in a render.
    """
    report = {"tag": TAG, "morphs": 0, "parts": 0, "deploy": [], "notes": []}
    for root in _roots(roots):
        comment = _comment(getattr(root, "mmd_root", None))
        for bind in parse_object_morphs(comment):
            report["morphs"] += 1
            report["parts"] += len(bind.get("objects", []))
        # both spellings: `<feature>_<what it does>_<side>` is the current exporter, the emoticons and `Tear_L`
        # are what models exported before 2.34 carry, and those are still in people's projects
        meshes = [child for child in root.children_recursive
                  if child.type == "MESH" and child.data.shape_keys is not None]
        if not meshes:
            report["notes"].append("%s: no mesh with shape keys" % root.name)
            continue
        # every mesh, not the first: a Shading run separates the face, and the deploy keys are split between the
        # two pieces - the tear cards stay on the body while the eye manga move to the face
        for mesh in meshes:
            keys = mesh.data.shape_keys.key_blocks
            for name in ("Cheek_Blush", "Blush", "Tear_Static_L", "Tear_Static_R", "Tear_L", "Tear_R"):
                if name in keys and name not in report["deploy"]:
                    report["deploy"].append(name)
            for name in keys.keys():
                if name.startswith(("Manga_", "@_@", "✦_✦", ">_<", "o_o", "Tear_Stream_", "Tear_Pool_",
                                    "TearDrop")) and name not in report["deploy"]:
                    report["deploy"].append(name)
        if not report["deploy"]:
            report["notes"].append("%s: %s" % (root.name, _why_no_deploy_morphs(comment)))
    return report


#: The metadata format this add-on understands. A file that claims more was written by a newer exporter -
#: everything below still runs, and the report names what it could not account for instead of guessing.
#: See docs/PMX_METADATA_CONTRACT.md: a *missing* version line means version 1, never an error.
KNOWN_METADATA_VERSION = 2

#: The material tokens this version acts on: `blend=` through `decal_materials` and `scroll=` through
#: `parse_scroll`. Everything else in the lists below is reported, not used.
DRIVEN_TOKENS = ("blend=", "scroll=")

#: Written by the exporter, documented, and deliberately *not* driven any more: the parts are deploy shape
#: keys now, so a `morph=` token describes something a vertex morph already does.
RECOGNISED_TOKENS = ("morph=",)

#: Newer than this reader, or driven by something outside this add-on: recognised by name so the report can say
#: "this export carries them and this add-on does nothing with them", which is a different sentence from "unknown".
#:
#: `wet=`/`dirt=` were driven here up to 2.35.42 - the Shading run mixed the exported rain set over each map and
#: multiplied the dirt masks in. Both came back out in 2.36.0 (the maths lived in the shaded library, so it cost 22
#: nodes in every material copy of every model, and the exporter writes those sets only when asked). The files are
#: still a legitimate export; a rig that wants them can wire them itself.
PENDING_TOKENS = ("wet=", "dirt=")


def _model_lines(comment):
    """The `key: value` lines of a model comment, by key. The first occurrence wins."""
    lines = {}
    for line in comment.splitlines():
        at = line.find(":")
        if at > 0:
            lines.setdefault(line[:at].strip(), line[at + 1:].strip())
    return lines


def _export_settings(line):
    """`k=v k=v` from the `export settings:` line, or {} when the export predates the line."""
    settings = {}
    for token in (line or "").split():
        if "=" in token:
            key, _, value = token.partition("=")
            settings[key] = value
    return settings


def _material_token_split(comment):
    """One material comment, split into (shader settings ignored, tokens this add-on knows).

    A material comment starts with `uma1` and a run of `key=value` shader settings the exporter writes for a
    reader that knows what they are. This add-on does not consume them - the shader library is chosen by
    material role and its own manifests - so they are *counted*, not listed, and the documented tokens that
    follow them are the ones the report accounts for. Anything after them that starts with `key=` and is not
    one of those is unknown, which is how a newer exporter's token shows up.
    """
    ignored, recognised, seen_token = 0, [], False
    for token in (comment or "").split():
        if token == "uma1":
            continue
        if token.startswith(DRIVEN_TOKENS + RECOGNISED_TOKENS + PENDING_TOKENS):
            seen_token = True
            recognised.append(token)
        elif not seen_token:
            ignored += 1
        else:
            recognised.append(token)
    return ignored, recognised


def _morph_bind_properties(comment):
    """The material properties a `morph=` token names: `name:type:part:property[,part:property…][;…]`.

    The first two fields are the morph and the bind type; everything after them is `part:property` pairs, and
    only the first pair is separated from the header by a colon - the rest are comma separated. Splitting on
    `:` first (which this did, and a check against a real token caught) destroys that and yields no property
    names at all.
    """
    properties = []
    for token in (comment or "").split():
        if not token.startswith("morph="):
            continue
        for bind in token[len("morph="):].split(";"):
            _, _, rest = bind.partition(":")          # drop the morph name
            _, _, rest = rest.partition(":")          # drop the bind type
            for pair in rest.split(","):
                _, _, prop = pair.partition(":")
                prop = prop.strip()
                if prop and prop not in properties:
                    properties.append(prop)
    return properties


def _material_has(material, prop):
    """Whether a material carries `prop`, as a custom property or as a socket on any of its nodes.

    Deliberately shallow: it answers "is this name anywhere on this material", not "will the shader react to
    it". A token from an older export can name a property the shader library has since renamed - Blender then
    creates a *custom* property and nothing happens, which is exactly the silence this report exists to break.
    """
    if prop in material.keys():
        return True
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return False
    for node in tree.nodes:
        if prop in getattr(node, "inputs", {}) or prop in getattr(node, "outputs", {}):
            return True
    return False


def report_compat(roots=None):
    """What an export claims about itself, and what this add-on could actually use.

    Generalises `report_export`'s idea from the advanced morphs to the whole metadata contract: read the
    comment back out of the imported model and compare its claims with the scene, so a mismatch is a sentence
    instead of a silent no-op. Nothing here changes the scene, and nothing fails - a report that finds problems
    is doing its job.

    What it answers, in the order a user hits them:

      * which metadata format wrote this file, and whether that is newer than this add-on knows;
      * the `export settings:` line - the naming mode especially, since it decides whether any morph name this
        add-on looks for exists under the name it expects - and any key it does not recognise;
      * which model lines are present, and what `texture variants:` means here (absent / none / a count);
      * per material, which tokens this version drives, which it recognises without driving, which it knows
        about but does nothing with yet, how many shader settings it ignored, and any token it does not know;
      * the material names the `object morphs:` line points at that the scene does not have;
      * the material properties its `morph=` tokens drive that the material does not carry.

    It cannot check the files on disk: a pmx does not record where it was imported from, so whether the
    `Texture2D/` folder travelled is a question for the export repository's tooling
    (`Tools/probe_texture_usage.py` reports exactly that, token references included).
    """
    report = {"tag": TAG + "-compat", "format": None, "format_line": None, "newer": False,
              "settings": {}, "unknown_settings": [], "lines": [], "materials": 0,
              "driven": [], "recognised": [], "pending": [], "shader_keys": 0, "unknown": [],
              "missing_materials": [], "missing_properties": [], "notes": []}

    known_settings = {"morph_names", "extra_morphs", "texture_variants", "a_pose", "uma_material_fields"}

    for root in _roots(roots):
        comment = _comment(getattr(root, "mmd_root", None))
        if not comment:
            report["notes"].append("%s: no model comment at all - a plain MMD model, or a legacy export" % root.name)
            continue

        lines = _model_lines(comment)
        version_line = lines.get("metadata format")
        report["format_line"] = version_line
        # a missing line is version 1 - a supported input, not an older mistake
        report["format"] = int(version_line) if (version_line or "").isdigit() else 1
        if report["format"] > KNOWN_METADATA_VERSION:
            report["newer"] = True
            report["notes"].append(
                "%s: metadata format %d, this add-on knows %d - it will ignore what it does not recognise"
                % (root.name, report["format"], KNOWN_METADATA_VERSION))

        report["settings"] = _export_settings(lines.get("export settings"))
        report["unknown_settings"] = sorted(key for key in report["settings"] if key not in known_settings)
        if report["settings"].get("morph_names") and report["settings"]["morph_names"] != "unified":
            report["notes"].append(
                "%s: morph names were exported as '%s' - any name this add-on looks for must match that"
                % (root.name, report["settings"]["morph_names"]))
        if report["settings"].get("extra_morphs") == "off":
            report["notes"].append("%s: exported with extra_morphs=off - no deploy morphs or tokens to expect"
                                   % root.name)

        for key, meaning in (("extra morphs", "documentation only"),
                             ("object morphs", "read: %d bind(s)" % len(parse_object_morphs(comment)))):
            if key in lines:
                report["lines"].append("%s: %s" % (key, meaning))
        variants = lines.get("texture variants", "")
        if variants.startswith("none"):
            report["lines"].append("texture variants: requested, this model ships none")
        elif variants:
            report["lines"].append("texture variants: %s (the files are beside the model, named by the wet=/dirt= "
                                   "tokens in each material's comment; this add-on wires neither)" % variants)

        # the materials an `object morphs:` bind points at have to exist in the scene
        materials_in_scene = {material.name for material in bpy.data.materials}
        for bind in parse_object_morphs(comment):
            for name in bind.get("materials", []):
                if name and name not in materials_in_scene and name not in report["missing_materials"]:
                    report["missing_materials"].append(name)

        for material in _character_materials(root):
            report["materials"] += 1
            raw = getattr(getattr(material, "mmd_material", None), "comment", "") or ""
            if not raw:
                continue
            ignored, tokens = _material_token_split(raw)
            report["shader_keys"] += ignored
            for token in tokens:
                if token.startswith(DRIVEN_TOKENS):
                    report["driven"].append(token)
                elif token.startswith(RECOGNISED_TOKENS):
                    report["recognised"].append(token)
                elif token.startswith(PENDING_TOKENS):
                    report["pending"].append(token)
                elif token not in report["unknown"]:
                    report["unknown"].append(token)

            for prop in _morph_bind_properties(raw):
                if not _material_has(material, prop):
                    entry = "%s: %s" % (material.name, prop)
                    if entry not in report["missing_properties"]:
                        report["missing_properties"].append(entry)

    if report["pending"]:
        report["notes"].append("%d token(s) this add-on recognises but does not drive yet, so whatever they name "
                               "is unused" % len(report["pending"]))
    if report["missing_materials"]:
        report["notes"].append("%d material name(s) from `object morphs:` are not in the scene: %s"
                               % (len(report["missing_materials"]), ", ".join(report["missing_materials"][:6])))
    return report


def report_compat_lines(report):
    """One report as printable lines, for the operator and for a session that just wants to read it."""
    lines = ["%s: metadata format %s%s%s" % (
        report["tag"], report["format"],
        " (stated)" if report["format_line"] else " (no version line - read as 1)",
        " - NEWER THAN THIS ADD-ON KNOWS" if report["newer"] else "")]
    settings = report["settings"]
    if settings:
        lines.append("  export settings: %s" % " ".join("%s=%s" % item for item in sorted(settings.items())))
    if report["unknown_settings"]:
        lines.append("  settings this add-on does not know: %s" % ", ".join(report["unknown_settings"]))
    for line in report["lines"]:
        lines.append("  %s" % line)
    lines.append("  materials read: %d | tokens driven: %d | recognised, not driven: %d | pending: %d | "
                 "shader keys ignored: %d | unknown: %d"
                 % (report["materials"], len(report["driven"]), len(report["recognised"]), len(report["pending"]),
                    report["shader_keys"], len(report["unknown"])))
    for token in report["unknown"][:8]:
        lines.append("    unknown token: %s" % token)
    if report["missing_properties"]:
        # Not a warning on purpose: before a Shading run the properties do not exist yet, and an imported
        # material is a plain MMD material. After one, a name that is still missing means the shader library
        # renamed it - Blender then writes a *custom* property and the bind silently does nothing.
        lines.append("  properties a `morph=` token names, not found on the material (%d) - expected before a "
                     "Shading run, a rename after one: %s"
                     % (len(report["missing_properties"]), ", ".join(report["missing_properties"][:6])))
    for note in report["notes"]:
        lines.append("  ! %s" % note)
    return lines


class UMA_OT_build_morph_drivers(bpy.types.Operator):
    """Report what the extra morphs turned into - the parts are deploy shape keys now, so nothing to drive"""

    bl_idname = "uma.build_morph_drivers"
    bl_label = "Set Up Advanced Morphs"
    bl_description = ("Read the 'object morphs:' line the exporter writes into the model comment and report the "
                      "deploy shape keys the mesh carries (Blush, the eye manga, Tear_L, Tear_R) - these "
                      "are plain MMD morphs, no drivers involved")
    bl_options = {'REGISTER'}

    def execute(self, context):
        # the whole advanced-morph step, on its own: it does not need a Shading run to have happened
        advanced = setup_advanced_morphs()
        audit.log("Advanced morphs", "read %r", sorted(advanced))
        spin = advanced.get("spin", {})
        report = report_export()
        text = "%s: %d part bind(s), deploy morphs: %s" % (
            TAG, report["parts"], ", ".join(report["deploy"]) or "none")
        if spin["drivers"]:
            text += "; @_@ turns from '%s' on the root" % SPIN_PROPERTY

        # The same press answers "can this add-on read this file at all", which is the question behind most
        # "my export does not work" reports. The lines go to the console; the operator's message carries the
        # verdict, because a UI line cannot hold a report.
        compat = report_compat()
        audit.check("Advanced morphs", "the model's metadata is readable by this add-on",
                    not compat["newer"], "metadata format %d%s" % (compat["format"],
                    ", newer than this add-on" if compat["newer"] else ""))
        for line in report_compat_lines(compat):
            print(line)
        problems = list(report["notes"]) + list(compat["notes"])
        verdict = "metadata format %d%s" % (compat["format"], ", newer than this add-on" if compat["newer"] else "")

        if compat["unknown"] or compat["unknown_settings"]:
            verdict += ", %d unknown token(s)" % len(compat["unknown"] + compat["unknown_settings"])
        text += "; %s" % verdict

        if problems:
            detail = "; ".join(problems[:3]) + (" (+%d more)" % (len(problems) - 3) if len(problems) > 3 else "")
            self.report({'WARNING'}, "%s - %s" % (text, detail))
            return {'CANCELLED'}
        self.report({'INFO'}, text)
        return {'FINISHED'}
