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


def _roots(roots=None):
    """The umas to read: the ones given, or every root empty in the file."""
    if roots is not None:
        return list(roots)
    return [obj for obj in bpy.data.objects if getattr(obj, "mmd_type", "") == "ROOT"]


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


def build_spin(roots=None):
    """Make the `@_@` decal turn, the way the game does it: its texture is turned, the quad is not.

    mmd_tools *imports* the exporter's UV morphs (`mmd_root.uv_morphs`, and the View/Apply UV Morph buttons can
    bake one into the mesh), but Blender cannot animate a UV layer - a shape key moves vertices, not texture
    coordinates - so the spin has to live in the material: a Vector Rotate node between the UV and the texture,
    centred on the middle of the decal's UV square, driven by two properties on the character's root empty -
    `Spin_Speed` (turns per second, 0 stops it) and `Spin` (a manual offset in turns) - so it turns on its own
    as the timeline plays and needs no setup from the user.

    Idempotent: a second run reuses the node and replaces the driver rather than stacking a second turn on top.
    """
    report = {"tag": TAG, "materials": 0, "drivers": 0, "notes": []}
    for root in _roots(roots):
        materials = [m for m in bpy.data.materials
                     if m.name == SPIN_MATERIAL or m.name.startswith(SPIN_MATERIAL + ".")]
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
    report = {"tag": TAG, "spin": build_spin(roots), "tear_scroll": build_tear_scroll(roots), "decal_materials": 0}
    for root in _roots(roots):
        names = decal_materials([root])
        materials = [m for m in bpy.data.materials if any(
            m.name == name or m.name.startswith(name + ".") for name in names)]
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


def build_tear_scroll(roots=None):
    """Roll the tear sprite sheets the way the game does: the texture moves a sheet frame at a time.

    The pmx carries the roll as UV morphs (`_scrN`), which Blender cannot play, so the material gets a Mapping
    node whose location steps over the sheet instead: `k = floor(frame * Tear_Scroll)` picks the sheet frame,
    the column moves x by one cell and the row moves y by one row - a grid step, not a smooth slide, because a
    smooth slide would show the seams between frames.

    Only materials whose comment carries the grid are touched; the static tear decal has no grid and stays put.
    """
    report = {"tag": TAG, "materials": 0, "drivers": 0, "notes": []}
    for root in _roots(roots):
        materials = []
        for material, comment in _material_comments().items():
            grid = _grid_from_comment(comment)
            if grid is not None:
                materials.append((material, grid))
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


#: The properties the teary-eye highlights are driven by, on the character's root empty. `Hi_Show` is the
#: opacity of the highlight layer, `Hi_Swirl` how fast it swings round the eye (turns per second) and `Hi_Jitter`
#: how far it trembles on top of that.
HIGHLIGHT_SHOW_PROPERTY = "Hi_Show"
HIGHLIGHT_SWIRL_PROPERTY = "Hi_Swirl"
HIGHLIGHT_JITTER_PROPERTY = "Hi_Jitter"

#: The eye shader samples its highlight maps at this multiple of the eye UV (`UmaShaderEye.shader`: altUv).
HIGHLIGHT_UV_SCALE = (4.0, 2.0)

#: Name of the layer's material. Deliberately not one the shader manifest matches (`bdy`, `hair`, `face`,
#: `mayu`, `tail`, `eye`), so a Shading run leaves it alone and a re-shade keeps the highlights.
HIGHLIGHT_MATERIAL = "uma_Highlight"

#: How far the duplicated eye faces are pushed along their normals, so the layer sits on the eye instead of in it.
HIGHLIGHT_LIFT = 0.01


def _eye_layer(mesh_obj):
    """The mesh's eye material slot and the `eyehi` images beside its diffuse, or (None, [])."""
    import os

    mesh = mesh_obj.data
    for index, slot in enumerate(mesh.materials):
        if slot is None or slot.node_tree is None:
            continue
        diffuse = None
        for node in slot.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image and "eye0" in node.image.name:
                diffuse = node.image
                break
        if diffuse is None:
            continue
        folder = os.path.dirname(bpy.path.abspath(diffuse.filepath)) if diffuse.filepath else ""
        stem = diffuse.name.split("_eye0")[0]
        images = []
        for number in (0, 1, 2):
            name = "%s_eyehi%02d" % (stem, number)
            path = os.path.join(folder, name + ".png") if folder else ""
            if not path or not os.path.exists(path):
                continue
            images.append(bpy.data.images.get(name) or bpy.data.images.load(path))
        return index, images
    return None, []


def _highlight_material(images):
    """The layer's material: the eyehi maps added over the eye, at the game's own UV multiple."""
    material = bpy.data.materials.get(HIGHLIGHT_MATERIAL)
    if material is None:
        material = bpy.data.materials.new(HIGHLIGHT_MATERIAL)
        material.use_nodes = True
    tree = material.node_tree
    if any(node.label == "UMA Highlight" for node in tree.nodes):
        return material
    output = next((node for node in tree.nodes if node.type == "OUTPUT_MATERIAL"), None)
    if output is None:
        output = tree.nodes.new("ShaderNodeOutputMaterial")
    surface = output.inputs["Surface"].links[0].from_socket if output.inputs["Surface"].links else None
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.location = (-900, 0)
    uv.uv_map = "UVMap"
    last_color = None
    for index, image in enumerate(images):
        mapping = tree.nodes.new("ShaderNodeMapping")
        mapping.name = "UMA Highlight %d" % index
        mapping.label = "UMA Highlight"
        mapping.location = (-700, -180 * index)
        mapping.inputs["Scale"].default_value = (HIGHLIGHT_UV_SCALE[0], HIGHLIGHT_UV_SCALE[1], 1.0)
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.name = "UMA Highlight Tex %d" % index
        tex.location = (-450, -180 * index)
        tex.image = image
        tex.extension = "CLIP"
        tree.links.new(uv.outputs["UV"], mapping.inputs["Vector"])
        tree.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
        if last_color is None:
            last_color = tex.outputs["Color"]
        else:
            add = tree.nodes.new("ShaderNodeMix")
            add.data_type = "RGBA"
            add.blend_type = "ADD"
            add.label = "UMA Highlight"
            add.location = (-220, -180 * index)
            tree.links.new(last_color, add.inputs[6])
            tree.links.new(tex.outputs["Color"], add.inputs[7])
            last_color = add.outputs[2]
    if last_color is not None:
        # the layer is a *highlight*, not a second eye: it draws with the highlight maps and no base colour of
        # its own, so the eye underneath is the one that was already shaded. Emission keeps it additive-ish
        # (a highlight is light, not paint) and the map's own alpha is what shapes it.
        principled = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
        if principled is not None:
            for name in ("Base Color",):
                if name in [socket.name for socket in principled.inputs]:
                    principled.inputs[name].default_value = (0.0, 0.0, 0.0, 1.0)
            if "Emission Color" in [socket.name for socket in principled.inputs]:
                tree.links.new(last_color, principled.inputs["Emission Color"])
            if "Emission Strength" in [socket.name for socket in principled.inputs]:
                principled.inputs["Emission Strength"].default_value = 1.0
        last_alpha = None
        for image in images:
            tex = next((node for node in tree.nodes
                        if node.type == "TEX_IMAGE" and node.image == image), None)
            if tex is None:
                continue
            if last_alpha is None:
                last_alpha = tex.outputs["Alpha"]
            else:
                mix = tree.nodes.new("ShaderNodeMix")
                mix.data_type = "RGBA"
                mix.blend_type = "ADD"
                mix.location = (0, -400)
                tree.links.new(last_alpha, mix.inputs[6])
                tree.links.new(tex.outputs["Alpha"], mix.inputs[7])
                last_alpha = mix.outputs[2]
        if principled is not None and last_alpha is not None and "Alpha" in [s.name for s in principled.inputs]:
            tree.links.new(last_alpha, principled.inputs["Alpha"])
    material.blend_method = "BLEND"
    material.surface_render_method = "BLENDED"
    material.use_backface_culling = False
    material.use_transparent_shadow = True
    return material


def _highlight_drivers(material, root):
    """Swing the highlight round the eye and tremble on top of it, from the two properties."""
    tree = material.node_tree
    nodes = [node for node in tree.nodes if node.label == "UMA Highlight" and node.type == "MAPPING"]
    for mapping in nodes:
        path = 'nodes["%s"].inputs["Location"].default_value' % mapping.name
        if tree.animation_data is not None:
            for curve in [c for c in tree.animation_data.drivers if c.data_path == path]:
                tree.animation_data.drivers.remove(curve)
        for axis, expression in (
            (0, "sin(frame * var * 0.2617993877991494) * amp + sin(frame * jit * 1.7) * jit * 0.01"),
            (1, "cos(frame * var * 0.2617993877991494) * amp + cos(frame * jit * 2.3) * jit * 0.01"),
        ):
            driver = mapping.inputs["Location"].driver_add("default_value", axis).driver
            driver.type = "SCRIPTED"
            driver.expression = expression
            for name, prop in (("var", HIGHLIGHT_SWIRL_PROPERTY), ("amp", HIGHLIGHT_SWIRL_PROPERTY),
                               ("jit", HIGHLIGHT_JITTER_PROPERTY)):
                variable = driver.variables.new()
                variable.name = name
                variable.type = "SINGLE_PROP"
                variable.targets[0].id_type = "OBJECT"
                variable.targets[0].id = root
                variable.targets[0].data_path = '["%s"]' % prop


def build_highlights(roots=None):
    """The teary-eye highlights: a copy of the eye faces that carries the `eyehi` maps and swings them.

    An imported pmx has no highlight layer at all - an MMD material holds one texture, and the game composites
    three more in its eye shader at `uv * (4, 2)`. So the layer is built here, as its own geometry: the eye
    material's faces are duplicated (which keeps their vertex groups, so the copy is skinned to `Eye_L`/`Eye_R`
    exactly like the eye), pushed a hair along their normals, and given a material named so that no shader
    manifest matches it - a Shading run leaves it alone and it survives a re-shade.

    The swing is a texture offset rather than a rotation: the highlights are a tiled sheet, and a rotation about
    the sheet's centre would drag the sample across the neighbouring cells, while a small offset just moves the
    highlight around its own spot.
    """
    import bmesh

    report = {"tag": TAG, "layers": 0, "images": 0, "notes": []}
    for root in _roots(roots):
        mesh_obj = next((child for child in root.children_recursive if child.type == "MESH"), None)
        if mesh_obj is None:
            continue
        eye_index, images = _eye_layer(mesh_obj)
        if eye_index is None or not images:
            report["notes"].append("%s: no eye layer to build" % root.name)
            continue
        _ensure_property(root, HIGHLIGHT_SHOW_PROPERTY, 1.0, 0.0, 1.0,
                         "Opacity of the teary-eye highlights")
        _ensure_property(root, HIGHLIGHT_SWIRL_PROPERTY, 0.25, 0.0, 4.0,
                         "How far the teary-eye highlights swing round the eye, in UV units")
        _ensure_property(root, HIGHLIGHT_JITTER_PROPERTY, 0.2, 0.0, 10.0,
                         "Tremor of the teary-eye highlights")
        material = _highlight_material(images)
        if material.name not in [slot.name for slot in mesh_obj.data.materials if slot is not None]:
            mesh_obj.data.materials.append(material)
        slot_index = list(mesh_obj.data.materials).index(material)

        # only duplicated once: the layer is identified by its own material slot being used by any face
        if any(poly.material_index == slot_index for poly in mesh_obj.data.polygons):
            report["notes"].append("%s: highlight layer already there" % root.name)
            _highlight_drivers(material, root)
            continue

        mesh = mesh_obj.data
        faces = [poly.index for poly in mesh.polygons if poly.material_index == eye_index]
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        target = [bm.faces[index] for index in faces]
        result = bmesh.ops.duplicate(bm, geom=target)
        lifted = 0
        for geometry in result["geom"]:
            if not isinstance(geometry, bmesh.types.BMVert):
                continue
            geometry.co += geometry.normal * HIGHLIGHT_LIFT
            lifted += 1
        for geometry in result["geom"]:
            if isinstance(geometry, bmesh.types.BMFace):
                geometry.material_index = slot_index
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        _highlight_drivers(material, root)
        report["layers"] += 1
        report["images"] += len(images)
        report["notes"].append("%s: %d eye faces copied to %s" % (root.name, len(faces), material.name))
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
        mesh = None
        for child in root.children_recursive:
            if child.type == "MESH":
                mesh = child
                break
        if mesh is None or mesh.data.shape_keys is None:
            report["notes"].append("%s: no shape keys on the mesh" % root.name)
            continue
        keys = mesh.data.shape_keys.key_blocks
        for name in ("Blush", "Tear_L", "Tear_R"):
            if name in keys:
                report["deploy"].append(name)
        report["deploy"].extend(name for name in keys.keys() if name.startswith("Manga_"))
        if not report["deploy"]:
            report["notes"].append("%s: the mesh carries no deploy morphs" % root.name)
    return report


def _expression(kind, index, count):
    """The driver expression for one object of a bind, as a function of the locator value `var`."""
    if kind == "EyeSelect":
        # the game shows object i and i + count/2 for value i - one pair, left and right per eye - but a token
        # lists one entry per variant with the pair's two materials on it, so here the index *is* the variant
        return "abs(var - %d) < 0.5" % index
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
            # a bind whose objects carry materials is driven on the materials (build_material_visibility), which
            # is what an imported pmx actually has; only the binds without any fall through to hiding objects
            if any(entry['materials'] for entry in bind['objects']):
                continue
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
            objects = [bpy.data.objects.get(entry['name']) for entry in bind['objects']]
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

    visible = build_material_visibility(context, roots)
    report['drivers'] += visible['drivers']
    report['objects'] += visible['materials']
    report['notes'].extend(visible['notes'])
    cheek = build_cheek(context, roots)
    report['cheek'] = cheek['cheek']
    report['notes'].extend(cheek['notes'])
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
            objects = [obj for obj in (bpy.data.objects.get(entry['name']) for entry in bind['objects']) if obj]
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


def _add_driver(id_block, path, expression, variables):
    """Add a scripted driver on id_block.path, with one SINGLE_PROP variable per (bone, data path, index).

    Same route and same caveats as UmaShaderControl._add_driver: a Python write does not tag the datablock, so
    the caller tags afterwards and erify reads the value back.
    """
    owner = id_block.id_data if hasattr(id_block, 'id_data') else id_block
    if isinstance(id_block, bpy.types.NodeSocket):
        curve = id_block.driver_add('default_value')
    else:
        curve = id_block.driver_add(path)
    driver = curve.driver
    driver.type = 'SCRIPTED'
    driver.expression = expression
    for name, armature, bone_name, data_path, index in variables:
        variable = driver.variables.get(name) or driver.variables.new()
        variable.name = name
        variable.type = 'SINGLE_PROP'
        target = variable.targets[0]
        target.id_type = 'OBJECT'
        target.id = armature
        target.data_path = 'pose.bones["%s"].%s[%d]' % (bone_name, data_path, index)
    return curve


def _cheek_materials(root):
    """Materials whose comment says they are a multiply decal driven by a cheek locator."""
    found = []
    for mesh in root.children_recursive:
        if mesh.type != 'MESH' or not mesh.data.materials:
            continue
        for slot in mesh.data.materials:
            comment = getattr(getattr(slot, 'mmd_material', None), 'comment', '') or ''
            binds = parse_material_morphs(comment)
            cheek = [b for b in binds if b['morph'].lower().startswith('cheek')]
            if cheek and 'blend=multiply' in comment:
                found.append((slot, cheek[0]))
    return found


def _shader_group(material):
    tree = material.node_tree
    if tree is None:
        return None, None
    for node in tree.nodes:
        if node.type == 'GROUP' and node.node_tree and node.node_tree.name.startswith('MMDShader'):
            return tree, node
    return tree, None


def _drive_socket(socket, expression, variables):
    """Drive one shader input from any number of bone channels, rebuilding rather than stacking.

    A node socket has no animation data of its own - the drivers live on the node *tree* - so the curve for a
    socket is found by its path and removed before a new one is added.
    """
    owner = socket.id_data
    path = socket.path_from_id('default_value')
    if owner is not None and owner.animation_data is not None:
        for curve in list(owner.animation_data.drivers):
            if curve.data_path == path:
                owner.animation_data.drivers.remove(curve)
    _add_driver(socket, 'default_value', expression, variables)


def build_material_visibility(context, roots=None):
    """Show and hide the effect parts by their materials, which is what an exported model actually has.

    mmd_tools imports a pmx as one mesh, so an object cannot be hidden per part - but every part keeps its own
    material, and an mmd_tools material has an Alpha input on its MMDShaderDev group. The token names the
    materials (object>materials), so the driver goes there; alpha is what makes a HASHED or BLEND material
    invisible, and it works whatever the geometry's winding is.

    A material is driven by *one* driver that conjoins every bind naming it, because several binds can land on
    the same material - the eye manga have an `Enable` and an `EyeSelect` - and two drivers on one socket would
    simply overwrite each other.
    """
    report = {'tag': TAG, 'drivers': 0, 'materials': 0, 'notes': []}
    for root in (roots if roots is not None else _character_roots(context)):
        armature = _armature_of(root)
        props = getattr(root, 'mmd_root', None)
        if armature is None:
            continue
        wanted = {}
        for bind in parse_object_morphs(_comment(props)):
            kind, locator = bind['type'], bind['morph']
            if kind in SKIPPED_TYPES or kind not in VISIBILITY_TYPES:
                continue
            if locator not in armature.pose.bones:
                report['notes'].append('%s: no "%s" bone, it stays as exported' % (root.name, locator))
                continue
            data_path, index = locator_channel(bind['part'])
            if data_path is None:
                report['notes'].append('%s: locator part "%s" is not one this file knows'
                                       % (root.name, bind['part']))
                continue
            count = len(bind['objects'])
            for position, entry in enumerate(bind['objects']):
                for material_name in entry['materials']:
                    # grouped per *object* as well as per material: two objects can share a material (the two
                    # static tears do), and then either one showing has to show it, not both
                    wanted.setdefault(material_name, {}).setdefault(entry['name'], []).append(
                        (locator, kind, data_path, index, position, count))

        for material_name, per_object in wanted.items():
            groups = []
            variables = []
            for object_name, items in per_object.items():
                terms = []
                for (locator, kind, data_path, index, position, count) in items:
                    name = 'var%d' % len(variables)
                    variables.append((name, armature, locator, data_path, index))
                    if kind == 'Enable':
                        terms.append('(%s > 0.5)' % name)
                    else:
                        terms.append('(abs(%s - %d) < 0.5)' % (name, position))
                if terms:
                    # every bind on one object has to agree - the eye manga need Enable *and* the right variant
                    groups.append('(' + ' * '.join(terms) + ')')
            # ...while the objects themselves are alternatives: either tear showing shows the shared material
            expression = 'max(%s)' % ', '.join(groups) if groups else '1.0'

            # Blender renames the second copy of a material it already knows (...001), and the model has exactly
            # that for the pair of eyes, so a prefix match finds both
            for material in bpy.data.materials:
                if material.name != material_name and not material.name.startswith(material_name + '.'):
                    continue
                tree = material.node_tree
                group = None
                if tree is not None:
                    group = next((node for node in tree.nodes
                                  if node.type == 'GROUP' and node.node_tree
                                  and node.node_tree.name.startswith('MMDShader')), None)
                if group is None or group.inputs.get('Alpha') is None:
                    report['notes'].append('%s: no MMDShaderDev alpha input, left alone' % material.name)
                    continue
                _drive_socket(group.inputs['Alpha'], expression, variables)
                material.blend_method = 'HASHED'
                material.use_backface_culling = False
                material.update_tag()
                report['drivers'] += len(variables)
                report['materials'] += 1
        armature.update_tag()
        bpy.context.view_layer.update()
    return report


def build_cheek(context, roots=None):
    """The cheek blush: a multiply decal whose rate and map are driven by Cheek_Ctrl's scale.

    The game multiplies the decal into the face; a Blender material cannot multiply across two materials, so the
    decal is made *transparent where its map is white* and opaque where the blush is - which is the same picture -
    and the resulting alpha is scaled by the value the game calls _CheekRate.
    """
    report = {'tag': TAG, 'cheek': 0, 'notes': [], 'materials': []}
    for root in (roots if roots is not None else _character_roots(context)):
        armature = _armature_of(root)
        if armature is None:
            continue
        for material, bind in _cheek_materials(root):
            locator = bind['morph']
            if locator not in armature.pose.bones:
                report['notes'].append('%s: no "%s" bone, so %s stays as exported'
                                       % (root.name, locator, material.name))
                continue
            pairs = dict(bind['pairs'])
            if 'ScaX' not in pairs:
                report['notes'].append('%s: %s binds no ScaX, nothing to drive' % (material.name, locator))
                continue
            tree, group = _shader_group(material)
            if tree is None or group is None:
                report['notes'].append('%s: no MMDShaderDev group, left alone' % material.name)
                continue

            # drop what an earlier run made, so a rebuild does not stack nodes
            for node in [n for n in tree.nodes if n.name.startswith('Morph')]:
                tree.nodes.remove(node)
            base = next((n for n in tree.nodes if n.type == 'TEX_IMAGE' and getattr(n, 'image', None)), None)
            if base is None:
                report['notes'].append('%s: no base texture node, left alone' % material.name)
                continue

            # the second map: the texture the other bind names, next to the first
            second = next((n for n in tree.nodes if n.type == 'TEX_IMAGE' and n != base), None)
            if second is None:
                image_path = bpy.path.abspath(base.image.filepath)
                sibling = image_path.replace('cheek0', 'cheek1')
                if sibling != image_path:
                    try:
                        image = bpy.data.images.load(sibling, check_existing=True)
                    except RuntimeError:
                        image = base.image
                    second = tree.nodes.new('ShaderNodeTexImage')
                    second.name = 'MorphTex1'
                    second.label = 'cheek1'
                    second.image = image
                    second.location = (base.location.x, base.location.y - 320)

            mix = tree.nodes.new('ShaderNodeMix')
            mix.name = 'MorphMix'
            mix.label = 'cheek map'
            mix.data_type = 'RGBA'
            mix.location = (base.location.x + 260, base.location.y)
            # a mix node carries one socket set per data type; the colour pair is the two RGBA sockets named A/B
            slots = [socket for socket in mix.inputs if socket.name in ('A', 'B') and socket.type == 'RGBA']
            if len(slots) != 2:
                report['notes'].append('%s: the mix node has no colour pair, left alone' % material.name)
                for node in [n for n in tree.nodes if n.name.startswith('Morph')]:
                    tree.nodes.remove(node)
                continue
            slot_a, slot_b = slots
            tree.links.new(base.outputs['Color'], slot_a)
            if second is not None:
                tree.links.new(second.outputs['Color'], slot_b)

            # white in the map means "no blush": alpha = 1 - luminance
            lum = tree.nodes.new('ShaderNodeRGBToBW')
            lum.name = 'MorphLum'
            lum.location = (mix.location.x + 200, mix.location.y - 100)
            tree.links.new(mix.outputs[0], lum.inputs[0])
            invert = tree.nodes.new('ShaderNodeMath')
            invert.name = 'MorphInvert'
            invert.operation = 'SUBTRACT'
            invert.inputs[0].default_value = 1.0
            invert.location = (lum.location.x + 180, lum.location.y - 100)
            tree.links.new(lum.outputs[0], invert.inputs[1])
            rate = tree.nodes.new('ShaderNodeMath')
            rate.name = 'MorphRate'
            rate.operation = 'MULTIPLY'
            rate.location = (invert.location.x + 180, invert.location.y - 100)
            tree.links.new(invert.outputs[0], rate.inputs[0])

            # plug into the shader group: the mixed map as the base texture, the scaled alpha as the alpha
            tree.links.new(mix.outputs[0], group.inputs['Base Tex'])
            for socket_name in ('Alpha', 'Base Alpha'):
                socket = group.inputs.get(socket_name)
                if socket is None:
                    continue
                for link in list(socket.links):
                    tree.links.remove(link)
                tree.links.new(rate.outputs[0], socket)

            data_path, index = locator_channel(bind['pairs'][0][0])
            _add_driver(mix.inputs['Factor'], 'default_value', 'var_y > var_x', [
                ('var_x', armature, locator, 'scale', 0),
                ('var_y', armature, locator, 'scale', 1),
            ])
            _add_driver(rate.inputs[1], 'default_value', 'max(var_x, var_y)', [
                ('var_x', armature, locator, 'scale', 0),
                ('var_y', armature, locator, 'scale', 1),
            ])

            material.blend_method = 'HASHED'
            material.use_backface_culling = False
            material.update_tag()
            armature.update_tag()
            bpy.context.view_layer.update()
            report['cheek'] += 1
            report['materials'].append(material.name)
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
