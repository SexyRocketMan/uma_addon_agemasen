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
            names.add(material.name)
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
        materials = _claim([m for m in _character_materials(root)
                            if m.name == SPIN_MATERIAL or m.name.startswith(SPIN_MATERIAL + ".")], claimed)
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
    report = {"tag": TAG, "spin": None, "tear_scroll": None, "highlights": None, "decal_materials": 0}
    # one claim set for the whole setup: a material can only follow one character, so the first character that
    # uses it hooks it and a later one that shares it is left alone (rather than silently stealing the driver,
    # which is what taking `bpy.data.materials` per character used to do)
    claimed = set()
    report["spin"] = build_spin(roots, claimed=claimed)
    report["tear_scroll"] = build_tear_scroll(roots, claimed=claimed)
    report["highlights"] = build_highlights(roots, claimed=claimed)
    for root in _roots(roots):
        names = decal_materials([root])
        scoped = set(_character_materials(root))
        materials = [m for m in bpy.data.materials
                     if m in scoped and any(m.name == name or m.name.startswith(name + ".") for name in names)]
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
            spinning = material.name == SPIN_MATERIAL or material.name.startswith(SPIN_MATERIAL + ".")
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
            # The highlights' *size* is the threshold, not their UV: the game cuts them at `_Limit` (and scales
            # them by each layer's intensity), so lowering the threshold grows them. The threshold nodes are the
            # GREATER_THAN nodes fed by a highlight map - `Hi_Limit` sets the level and `Hi_Throb` wobbles it, so
            # the shape can breathe while the eye stays teary.
            for node in tree.nodes:
                if node.type != "MATH" or node.operation != "GREATER_THAN":
                    continue
                source = node.inputs[0].links[0].from_node if node.inputs[0].links else None
                if source is None or source.type != "TEX_IMAGE" or source.image is None:
                    continue
                if "eyehi" not in source.image.name.lower():
                    continue
                for socket_index in (1, 2):
                    if socket_index >= len(node.inputs):
                        continue
                    path = 'nodes["%s"].inputs[%d].default_value' % (node.name, socket_index)
                    if tree.animation_data is not None:
                        for curve in [c for c in tree.animation_data.drivers if c.data_path == path]:
                            tree.animation_data.drivers.remove(curve)
                    driver = node.inputs[socket_index].driver_add("default_value").driver
                    driver.type = "SCRIPTED"
                    driver.expression = "limit + throb * sin(frame * rate)"
                    for name, prop in (("limit", HIGHLIGHT_LIMIT_PROPERTY),
                                       ("throb", HIGHLIGHT_THROB_PROPERTY),
                                       ("rate", HIGHLIGHT_JITTER_RATE_PROPERTY)):
                        variable = driver.variables.new()
                        variable.name = name
                        variable.type = "SINGLE_PROP"
                        variable.targets[0].id_type = "OBJECT"
                        variable.targets[0].id = root
                        variable.targets[0].data_path = '["%s"]' % prop
                    report["drivers"] += 1
            report["materials"] += 1
        root.update_tag()
        if armature := _armature_of(root):
            armature.update_tag()
        bpy.context.view_layer.update()
    return report


#: The highlight motion, as properties on the character's root empty - the same route every other advanced
#: morph's knobs take. `Hi_Swirl` is a steady turn (radians per second), `Hi_Jitter` a tremble (radians) and
#: `Hi_Jitter_Rate` how fast that tremble runs (radians per frame at its own scale).
HIGHLIGHT_SWIRL_PROPERTY = "Hi_Swirl"
HIGHLIGHT_JITTER_PROPERTY = "Hi_Jitter"
HIGHLIGHT_JITTER_RATE_PROPERTY = "Hi_Jitter_Rate"

#: The threshold the highlight maps are cut at - the game's `_Limit`. Lower makes the highlights bigger, which is
#: what "teary eyed" looks like; `_High_Throb` wobbles it so the shape breathes.
HIGHLIGHT_LIMIT_PROPERTY = "Hi_Limit"
HIGHLIGHT_THROB_PROPERTY = "Hi_Throb"


def build_highlights(roots=None, claimed=None):
    """Drive the highlight rotation the shader libraries carry, from the character's own properties.

    The eye masters in both shader libraries have a rotate-about-the-centre node per highlight map (`UMA Hi N`,
    the game's own maths - see docs/UMA_EYE_SHADER.md in the exporter repository), but they carry no drivers, so
    on their own the highlights sit still. This is the motion, and it is deliberately *not* hardcoded in the
    library: three properties on the root empty shape it, so a shot can hold the highlights still, tremble them,
    or turn them at any rate without re-editing a shader.

    A steady turn plus a tremble, not one expression: the first pass swept all three layers round together,
    which is a spin, not the wet-eye tremor the game shows.
    """
    report = {"tag": TAG, "materials": 0, "drivers": 0, "notes": []}
    claimed = set() if claimed is None else claimed
    for root in _roots(roots):
        scoped = _character_materials(root)
        candidates = []
        for material in scoped:
            tree = material.node_tree
            if tree is None:
                continue
            nodes = [node for node in tree.nodes
                     if node.type == "VECTOR_ROTATE" and node.label and node.label.startswith("UMA Hi")]
            if nodes:
                candidates.append((material, nodes))
        keep = set(_claim([material for material, _nodes in candidates], claimed))
        materials = [(material, nodes) for material, nodes in candidates if material in keep]
        if not materials:
            report["notes"].append("%s: no UMA Hi nodes - run Shading with a patched library" % root.name)
            continue
        _ensure_property(root, HIGHLIGHT_SWIRL_PROPERTY, 0.0, -6.0, 6.0,
                         "Steady turn of the eye highlights, in radians per second. 0 holds them still")
        _ensure_property(root, HIGHLIGHT_JITTER_PROPERTY, 0.03, 0.0, 0.6,
                         "Tremble of the eye highlights, in radians")
        _ensure_property(root, HIGHLIGHT_JITTER_RATE_PROPERTY, 0.5, 0.0, 3.0,
                         "How fast the eye highlights tremble (radians per frame, scaled)")
        _ensure_property(root, HIGHLIGHT_LIMIT_PROPERTY, 0.5, 0.0, 1.0,
                         "Threshold the highlights are cut at - lower is bigger. 0.5 is the eye's normal state")
        _ensure_property(root, HIGHLIGHT_THROB_PROPERTY, 0.0, 0.0, 0.3,
                         "Wobble of that threshold, so the highlight breathes")
        for material, nodes in materials:
            tree = material.node_tree
            for index, rotate in enumerate(nodes):
                # each layer gets its own phase, so the three highlights never tremble in lockstep
                phase = index * 2.1
                path = 'nodes["%s"].inputs["Angle"].default_value' % rotate.name
                if tree.animation_data is not None:
                    for curve in [c for c in tree.animation_data.drivers if c.data_path == path]:
                        tree.animation_data.drivers.remove(curve)
                driver = rotate.inputs["Angle"].driver_add("default_value").driver
                driver.type = "SCRIPTED"
                driver.expression = (
                    "swirl * frame / 24.0 + jitter * sin(frame * rate + %.2f) + jitter * 0.35 * sin(frame * rate * 2.7 + %.2f)" % (phase, phase))
                for name, prop in (("swirl", HIGHLIGHT_SWIRL_PROPERTY),
                                   ("jitter", HIGHLIGHT_JITTER_PROPERTY),
                                   ("rate", HIGHLIGHT_JITTER_RATE_PROPERTY)):
                    variable = driver.variables.new()
                    variable.name = name
                    variable.type = "SINGLE_PROP"
                    variable.targets[0].id_type = "OBJECT"
                    variable.targets[0].id = root
                    variable.targets[0].data_path = '["%s"]' % prop
                report["drivers"] += 1
            report["materials"] += 1
        root.update_tag()
        if armature := _armature_of(root):
            armature.update_tag()
        bpy.context.view_layer.update()
    return report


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
            report["notes"].append("%s: the mesh carries no deploy morphs" % root.name)
    return report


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
        spin = advanced.get("spin", {})
        report = report_export()
        text = "%s: %d part bind(s), deploy morphs: %s" % (
            TAG, report["parts"], ", ".join(report["deploy"]) or "none")
        if spin["drivers"]:
            text += "; @_@ turns from '%s' on the root" % SPIN_PROPERTY
        if report["notes"]:
            self.report({'WARNING'}, "%s - %s" % (text, "; ".join(report["notes"])))
            return {'CANCELLED'}
        self.report({'INFO'}, text)
        return {'FINISHED'}
