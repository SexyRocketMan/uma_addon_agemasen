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
