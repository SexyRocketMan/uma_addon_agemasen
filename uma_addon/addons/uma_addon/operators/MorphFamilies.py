"""Grouping a character's morphs by family, for the Morphs panel's dropdown.

A morph's family is the text before its first `_`: `Brow_WaraiA_R` is a Brow morph, `Eye_2_L` an Eye one. That holds
across all three naming schemes the exporter writes, because the schemes only change what follows the family
(`Eye_2_L` short english, `Eye_2_L(CloseA)[M_Face]` tagged, both still Eye).

Measured on 1001 and on 1038/26: 205 keys over seven families - Eye 56, Mouth 56, Brow 48, Ear 32, Manga 8, Tear 4,
Cheek 1 - identically on both.
"""
import bpy

#: The order the dropdown lists families in: the ones with the most keys first is not useful, a stable order is.
FAMILY_ORDER = ("Eye", "Brow", "Mouth", "Ear", "Manga", "Tear", "Cheek")
#: Where a morph ends up when its name carries no family prefix.
OTHER = "Other"


def family_of(name):
    """The family a morph key belongs to."""
    head = str(name or "").split("_")[0].strip()
    return head or OTHER


def character(context=None):
    """`(root, meshes)` for the character the panel acts on."""
    context = context or bpy.context
    try:
        from .UmaShaderControl import character_objects
        root, found = character_objects(context)
    except Exception:                                            # noqa: BLE001 - the panel must still draw
        root, found = None, []
    meshes = [obj for obj in found or []
              if obj is not None and obj.type == 'MESH'
              and getattr(obj.data, "shape_keys", None) is not None]
    if not meshes:
        active = getattr(context, "active_object", None)
        if active is not None and active.type == 'MESH' and getattr(active.data, "shape_keys", None):
            meshes = [active]
    return root, meshes


def groups(meshes):
    """`{family: [(mesh, key block)]}` over every mesh in `meshes`, in `FAMILY_ORDER` then alphabetically."""
    found = {}
    for mesh in meshes or []:
        shape_keys = getattr(mesh.data, "shape_keys", None)
        if shape_keys is None:
            continue
        for block in shape_keys.key_blocks:
            if block.name == "Basis":
                continue
            found.setdefault(family_of(block.name), []).append((mesh, block))
    ordered = {}
    for family in FAMILY_ORDER:
        if family in found:
            ordered[family] = found.pop(family)
    for family in sorted(found):
        ordered[family] = found[family]
    return ordered


def items(context=None):
    """`[(identifier, label, description)]` for the dropdown: every family the character carries, plus All."""
    _root, meshes = character(context)
    found = groups(meshes)
    if not found:
        return [("All", "All", "No morphs on this character")]
    rows = [("All", "All (%d)" % sum(len(entries) for entries in found.values()),
             "Every morph on the character")]
    for family, entries in found.items():
        rows.append((family, "%s (%d)" % (family, len(entries)),
                     "The %s morphs" % family))
    return rows


#: How a shape key's animated value is addressed: `key_blocks["Eye_CloseA_L"].value`.
_KEY_VALUE_PREFIX = 'key_blocks["'
_KEY_VALUE_SUFFIX = '"].value'


def animation_fcurves(keys):
    """Every fcurve that animates one of `keys`' morph values - keyframes and drivers alike, as a list.

    Actions are read through **both** spellings. From 4.4 a slotted action keeps its fcurves in
    `layers[].strips[].channelbags[]` and `action.fcurves` comes back **empty**, so a plain `action.fcurves` pass
    reports a fully keyframed model as having no keyframes at all - silently, and that answer is what the panel shows.
    NLA strips are read as well: they animate the values exactly as the active action does.

    A list rather than a generator: one RNA read per fcurve is the cost here, and yielding it through five nested
    `getattr`s measured slower than collecting into a list the caller iterates plainly.
    """
    animation = getattr(keys, "animation_data", None)
    if animation is None:
        return []
    actions = []
    active = getattr(animation, "action", None)
    if active is not None:
        actions.append(active)
    for track in getattr(animation, "nla_tracks", []) or []:
        for strip in getattr(track, "strips", []) or []:
            if getattr(strip, "action", None) is not None:
                actions.append(strip.action)
    curves = []
    for action in actions:
        try:
            curves.extend(action.fcurves)
        except (AttributeError, TypeError):
            pass
        for layer in getattr(action, "layers", []) or []:
            for strip in getattr(layer, "strips", []) or []:
                for bag in getattr(strip, "channelbags", []) or []:
                    curves.extend(bag.fcurves)
    curves.extend(getattr(animation, "drivers", []) or [])
    return curves


def keyframed(meshes):
    """`{mesh: {morph name, ...}}` - the morphs carrying a keyframe or a driver on their own value.

    Read from the shape keys' animation data rather than by asking each key block, because a panel redraw asks this
    about every key on the character: 0.6 us when nothing is animated, and 0.24 ms when all 205 keys are
    (`Tools/probe_morph_panel_cost.py`). The panel only calls it while the switch is on.
    """
    prefix, suffix = _KEY_VALUE_PREFIX, _KEY_VALUE_SUFFIX
    found = {}
    for mesh in meshes or []:
        keys = getattr(mesh.data, "shape_keys", None)
        if keys is None:
            continue
        names = set()
        for fcurve in animation_fcurves(keys):
            path = fcurve.data_path
            if path.startswith(prefix) and path.endswith(suffix):
                names.add(path[len(prefix):-len(suffix)])
        if names:
            found[mesh] = names
    return found
