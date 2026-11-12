"""Face normals that survive morphs: a static copy of the face, and a data transfer from it.

The problem, measured by this project's own research (`docs/MORPH_ARTEFACT.md`): a facial morph deforms the face, so
its *shading normals* move with it - the p90 of the angle between a vertex's normal and its neighbours' goes from
**12° to 18-20°** under a morph - and a toon shader turns that into a visible defect. The mitigation is to stop the
face's normal field from following the morph: keep a **static copy** of the face and transfer its **custom split
normals** onto the real face every evaluation.

The recipe is the user's own, from their manual setup, and is implemented as described rather than reinvented:

1. a **copy of the face object** in the scene;
2. it **follows the head bone**, so it turns with the head - which is what makes the transferred normals keep facing
   the right way when the character looks around. Since 2.33.12 that is a **bone parent** rather than the
   `COPY_ROTATION` constraint the recipe called for: a constraint on an object turns it about that object's own
   origin (the model's feet) and its `LOCAL` spaces read the bone's axes into the object's, so the copy swung around
   the body and turned about the wrong axes. `follow_head` has the reasoning and the measurements;
3. a **Data Transfer modifier** on the real face, `CUSTOM_NORMAL` as loop data, mapping **`TOPOLOGY`** (corner for
   corner, which is exact here because the copy is the same mesh), placed **below the armature modifier and above the
   outline shell** by `transfer_index`. It sat at the very top of the stack until 2.35.39, which turned the head's
   rotation twice on every posed bone - `transfer_index` has the measurements;
4. the copy is **hidden**, and the modifier is left **live** rather than applied.

Steps 2 and 3 are **one decision written in two places**: the donor follows the head *because* the transfer runs
below the armature, and a static donor is only right above it. Moving either half alone re-creates the 2.35.39
defect - a face whose shading normals lag its geometry the moment the character is posed, which reads as inverted
shading once the turn is large enough, and disappears when the transfer is switched off.

Measured off the 5.2 RNA rather than assumed (`face_normals_rna_check.py`):

| what the recipe needs | what 5.2 says |
|---|---|
| `data_types_loops` | reported as an enum (`CUSTOM_NORMAL / COLOR_CORNER / UV`), but **assigning a string raises** - the runtime wants a set: `{'CUSTOM_NORMAL'}` |
| `loop_mapping` | `'TOPOLOGY'` is a real value, and the first one |
| `use_loop_data` | **False by default** - must be set, or the modifier does nothing |
| `use_object_transform` | True by default, so the transfer is in world space - which is why the copy's rotation matters |
| `vertex_group` | exists, so the transfer can be **limited to a region** |
| the head bone | is literally `Head` (`Neck`'s child, 79 children of its own) |

That last row is the one that widens the feature: the user's pipeline has the face as its own object, but a plain
mmd_tools import is **one mesh** holding body, face, brows, hair and tail together. Transferring from a copy of the
whole mesh would freeze the *body's* normals too, which would break its shading as the rig deforms it. So the step
finds the face either way:

* **a separate face object** exists (name or materials say `face`/`mayu`) - transfer to it, whole object, exactly as
  the recipe does;
* **the face is a material in a shared mesh** - separate those polygons into their own object first
  (`face_normals_split`, on by default) and transfer to that, which is the shape Spork's own file has. This is not
  only tidier: the transfer's cost is set by the size of the mesh it writes to, and measured on a 12,450-vertex
  model the separated face costs **+1.4 ms** per evaluation against **+12.5 ms** for the whole mesh. Limiting the
  whole-mesh transfer with a vertex group - the previous approach, still the fallback when the separation fails -
  saves 0.9 ms of that, because the group changes which corners are written and not the per-corner work.

A separated piece keeps the whole shape-key list, which is why the step also prunes the keys that cannot move each
piece (`face_normals_prune_morphs`, on by default): the reported *"two sets of identical morphs appearing in the
viewer"* is a split mesh listing every morph twice.
"""

import bpy

# `numpy` for the bulk shape-key comparison (Blender ships it; the `array` fallback is for a stripped build). It is
# the difference between a 3.8 s `Shading` run and a fraction of a second - see `shape_key_effect`.
try:
    import numpy
except ImportError:  # pragma: no cover - every Blender build ships numpy
    numpy = None
from array import array

# The step timings come from the running `Shading` operation, when there is one (`Progress.current()`): this step is
# 94-96% of that run's time, so its own breakdown is the interesting one. Imported defensively - a face-normal run
# must work with that file deleted.
try:
    from . import Progress
except ImportError:  # pragma: no cover - only when that file is deleted
    Progress = None

from bpy.types import Operator

from ..utils import naming
from ..utils import audit

#: The tag reported by the operators and printed when the step runs, so a report can be told from a stale build.
TAG = "face-normals-4"

#: Names the copy and the modifier get, and the custom property that marks the copy as ours.
COPY_SUFFIX = "_normals_static"

#: The collection the static copy lives in - hidden by default, one click from visible in the Outliner.
COPY_COLLECTION_NAME = "UMA Face Normals"
MODIFIER_NAME = "UMA Face Normals"
COPY_MARKER = "uma_face_normals_copy"
FACE_GROUP_NAME = "UMA_Face"

#: What a separated face object is called, and the marker that says the step made it.
FACE_SUFFIX = "_face"
SPLIT_MARKER = "uma_face_normals_split"

#:  Material name fragments that mean "this is the face" - the same vocabulary `Shading` uses to pick materials.
FACE_HINTS = ("face", "mayu")

#: **The eyes travel with the face** (2.33.13). They are their own material (`..._eye`) and their own geometry, sitting
#: on the body, and every blink morph moves the *lid* (a `face` polygon) and the *eyeball* (an `eye` one) - so
#: separating only the face material cut those morphs in two, leaving the same key on both objects with half the
#: geometry on each. Measured over six models with the pieces' own polygons: 18-42 keys straddled the split, every one
#: of them an `Eye_*` blink (`Eye_CloseA/B/C`, `Eye_HalfA/B/C`, `Eye_EyeHideA/B`, `Eye_DereA/B`); with the eye material
#: included, **0** straddle on all six.
#:
#: The hint is `"eye"` alone because that is the shader's own rule - `{"id": "eye", "match": ["eye"], "material":
#: "eye"}` in the shader manifest - so a material is an eye to the separation and to the shading, or to neither.
#: Inventing a wider list here (`瞳`, `iris`, `pupil`) would separate materials the shader would still shade as the
#: default, which is the one combination nobody wants.
EYE_HINTS = ("eye",)

#: The mouth/lip geometries that the same argument applies to, kept out on purpose: a mouth morph moves lip polygons
#: (`Mouth`), which are already `face`-material polygons on every model measured, so there is nothing to add here. If a
#: model turns up whose lips are their own material and whose mouth morphs straddle, this is where it would go.
MOUTH_HINTS = ()

#: Bones that can be the head, in order. Measured on a real skeleton: the bone is `Head` (a child of `Neck`), with
#: `Head_attach`, `Head_height`, `Head_shade_start` and `Head_Handle` as decoys that also match "head".
HEAD_BONE_NAMES = ("Head", "head", "Bip01_Head", "頭", "Head_00")


def is_face_material(material):
    """Is this material part of the face? The shader operator's own naming vocabulary."""
    if material is None:
        return False
    name = material.name.lower()
    return any(hint in name for hint in FACE_HINTS)


def is_face_piece_material(material):
    """Is this material part of the object the face becomes - the face **and the eyes** (2.33.13)?

    Used by the separation and by the vertex group that stands in for it when the separation is off or fails; *not*
    by `face_polygon_count`, which decides whether an object is a face target and keeps its old, narrower meaning.
    """
    if material is None:
        return False
    name = material.name.lower()
    return (any(hint in name for hint in FACE_HINTS) or any(hint in name for hint in EYE_HINTS)
            or any(hint in name for hint in MOUTH_HINTS))


def armature_of(obj):
    """The armature that deforms this object, if any."""
    for modifier in obj.modifiers:
        if modifier.type == 'ARMATURE' and modifier.object is not None:
            return modifier.object
    parent = obj.parent
    while parent is not None:
        if parent.type == 'ARMATURE':
            return parent
        parent = parent.parent
    return next((candidate for candidate in bpy.data.objects if candidate.type == 'ARMATURE'), None)


def head_bone(armature):
    """The head bone of a skeleton: by name first, then the parent of the eyes, then the deepest single chain."""
    if armature is None:
        return None
    for name in HEAD_BONE_NAMES:
        bone = armature.data.bones.get(name)
        if bone is not None:
            return bone
    # the eyes hang off the head, and every uma skeleton has them
    for candidate in armature.data.bones:
        if "eye" in candidate.name.lower() and candidate.parent is not None:
            return candidate.parent
    return None


def face_group_for(mesh_obj, key=FACE_GROUP_NAME):
    """A vertex group holding the face materials' vertices, created or refreshed, or None when there is no face.

    This is the *fallback* way to keep the transfer off the body: it is what the step used before it learned to
    separate the face, and it is still what runs when the separation is switched off or fails. It only limits which
    corners are written - it does not make the transfer any cheaper, which is measured in
    `face_normals_cost_check.py`: on a 12,450-vertex body the group saves 0.9 ms of a 12.5 ms cost.
    """
    vertices = face_vertices(mesh_obj)
    if not vertices:
        return None
    group = mesh_obj.vertex_groups.get(key) or mesh_obj.vertex_groups.new(name=key)
    group.remove(range(len(mesh_obj.data.vertices)))
    group.add(sorted(vertices), 1.0, 'REPLACE')
    return group


def face_vertices(mesh_obj):
    """The vertices of the polygons that *use* a face-piece material (the face and the eyes), or an empty set.

    By polygon, not by material slot, and that is not a detail: separating copies **every** material slot onto both
    pieces, so a slot-based test says the body is still full of face materials after its face polygons have left.
    That is how a separated body would keep getting its own (pointless) transfer with an empty vertex group.

    Widened to the eyes in 2.33.13, together with the separation itself: a blink moves lid *and* eyeball, so the
    group has to cover both or the fallback path keeps half a morph on the body.
    """
    indices = {index for index, slot in enumerate(mesh_obj.material_slots)
               if is_face_piece_material(slot.material)}
    if not indices:
        return set()
    vertices = set()
    for polygon in mesh_obj.data.polygons:
        if polygon.material_index in indices:
            vertices.update(polygon.vertices)
    return vertices


def face_polygon_count(mesh_obj):
    """How many of this object's polygons belong to a face material."""
    indices = {index for index, slot in enumerate(mesh_obj.material_slots)
               if is_face_material(slot.material)}
    if not indices:
        return 0
    return sum(1 for polygon in mesh_obj.data.polygons if polygon.material_index in indices)


def is_whole_face(mesh_obj):
    """Is this object the face and nothing but the face - by the polygons it actually has, not by its slots."""
    total = len(mesh_obj.data.polygons)
    if not total:
        return False
    if "face" in mesh_obj.name.lower() or "mayu" in mesh_obj.name.lower():
        return True
    return face_polygon_count(mesh_obj) == total


def restore_mode(context, obj, mode):
    """Put an object back in the mode it was in, for a step that had to switch. Best effort, never raising.

    Only ever needed on a *failure* path: a step that switches to Edit Mode and back leaves the user where they
    were, but one that raises in between would leave them in Edit Mode while the run carries on and reports success.
    """
    try:
        if obj is not None and obj.mode != mode:
            with context.temp_override(object=obj, active_object=obj, selected_objects=[obj],
                                       selected_editable_objects=[obj]):
                bpy.ops.object.mode_set(mode=mode)
        return obj is not None and obj.mode == mode
    except Exception:  # noqa: BLE001 - a courtesy to the user, not part of the result
        return False


def split_face_into_object(context, mesh_obj, trace=None):
    """Separate the face's polygons into their own object and return it (or None, with the reason).

    This is Spork's shape, and it is the whole point of the option: his static copy feeds a face *object*, so the
    transfer only ever touches the face's corners. On this fork's own pipeline the same model is usually one mesh,
    so the face has to be separated first - with Blender's own operator, chosen deliberately over hand-building a
    mesh: it is exactly what a user doing this by hand gets, which means the vertex groups, the shape keys, the
    material slots, the parenting and the armature modifier come across the way Blender makes them rather than the
    way this add-on guesses.

    What is *not* left as Blender makes it: the new object is named (`.001` is not an answer), it is marked as ours,
    and its shape keys are pruned by `prune_dead_shape_keys` unless that is switched off.

    **The failure path restores the mode, and that is not a nicety.** `mesh.separate` raises
    `RuntimeError: Error: Nothing selected` when nothing is selected - which is the case whenever the face has no
    polygons left to separate, e.g. the face is already its own object and `Shading` is run again - and it raises
    *after* the switch to Edit Mode. Measured before the fix: the shading run finished, reported "Uma shader
    applied", and left the user in `EDIT_MESH` with no hint why; the only sign was a line in the console
    (`shader_side_effects_check.py` reproduces it). So the mode is remembered and put back on every exit.
    """
    before = {obj.name for obj in context.scene.objects}
    # the selection is remembered: separating leaves the new piece selected, and `ApplyShader`'s poll wants exactly
    # one selected object - so a run that ended with two would leave the panel's next operator refusing to run
    # (measured: `bpy.ops.uma.apply_shader.poll() failed, context is incorrect` in face_normals_check.py)
    selection = [obj for obj in context.selected_objects]
    active = context.view_layer.objects.active if getattr(context, "view_layer", None) is not None else None
    mode_before = getattr(mesh_obj, "mode", "OBJECT")
    try:
        # **The object is really selected, not only overridden.** `temp_override` is supposed to be enough and reads
        # as enough, but with two characters in one scene the second one's split failed with `Error: Nothing selected`
        # and the step carried on to build a donor out of the *whole* mesh (measured: reproducing it with the same
        # model imported twice gave three donors for two characters, one of them
        # `..._mesh.001_normals_static`, 27358 polygons). `mesh.separate` works on the edit-mode selection, and the
        # edit-mode selection follows the *object* selection the view layer actually has.
        try:
            for other in context.view_layer.objects:
                other.select_set(other is mesh_obj)
            context.view_layer.objects.active = mesh_obj
        except Exception:  # noqa: BLE001 - a view layer that will not take a selection is not a reason to give up
            pass
        with context.temp_override(object=mesh_obj, active_object=mesh_obj, selected_objects=[mesh_obj],
                                   selected_editable_objects=[mesh_obj]):
            bpy.ops.object.mode_set(mode='EDIT')
            # the selection *mode* matters as much as the flags: in vertex mode a polygon's `select` flag alone does
            # not put its vertices in the edit-mode selection, and `separate` then finds nothing to take
            bpy.ops.mesh.select_mode(type='FACE')
            bpy.ops.mesh.select_all(action='DESELECT')
            bpy.ops.object.mode_set(mode='OBJECT')
            # the piece is the face **and the eyes**: separating the face alone left every blink morph straddling the
            # two objects, because a lid is a `face` polygon and its eyeball is an `eye` one (see `EYE_HINTS`)
            indices = {index for index, slot in enumerate(mesh_obj.material_slots)
                       if is_face_piece_material(slot.material)}
            for polygon in mesh_obj.data.polygons:
                polygon.select = polygon.material_index in indices
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.separate(type='SELECTED')
            bpy.ops.object.mode_set(mode='OBJECT')
    except Exception as error:  # noqa: BLE001 - the caller falls back to the vertex-group transfer
        back = restore_mode(context, mesh_obj, mode_before)
        if trace is not None:
            trace.info("could not separate the face of %r (%s: %s); the transfer stays on the whole mesh, limited "
                       "by a vertex group%s"
                       % (mesh_obj.name, type(error).__name__, error,
                          "" if back else "; and the mode could not be put back either"))
        return None

    new = [obj for obj in context.scene.objects if obj.name not in before]
    if len(new) != 1:
        if trace is not None:
            trace.info("separating %r produced %d object(s), expected 1" % (mesh_obj.name, len(new)))
        return None
    piece = new[0]
    try:
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in selection:
            obj.select_set(True)
        if active is not None:
            context.view_layer.objects.active = active
    except Exception:  # noqa: BLE001 - the selection is a courtesy, not part of the result
        pass
    piece.name = unique_name(mesh_obj.name + FACE_SUFFIX)
    if piece.data is not None:
        piece.data.name = piece.name
    piece[SPLIT_MARKER] = True
    piece["uma_face_normals_split_of"] = mesh_obj.name
    mesh_obj["uma_face_normals_split_into"] = piece.name
    if trace is not None:
        trace.info("separated the face of %r into %r: %d polygon(s), %d vertex/vertices, %d vertex group(s), "
                   "parent %s, collections %s"
                   % (mesh_obj.name, piece.name, len(piece.data.polygons), len(piece.data.vertices),
                      len(piece.vertex_groups), getattr(piece.parent, "name", None),
                      [collection.name for collection in piece.users_collection]))
    return piece


def unique_name(wanted):
    """`wanted`, or `wanted.001` and up, so a second run cannot silently join two different objects."""
    if wanted not in bpy.data.objects:
        return wanted
    index = 1
    while "%s.%03d" % (wanted, index) in bpy.data.objects:
        index += 1
    return "%s.%03d" % (wanted, index)


def shape_key_effect(obj, key, basis):
    """How many vertices this shape key moves on this object, and by how much at most (metres).

    `ShapeKeyPoint.co` is the vertex's **absolute** position for that key, not an offset, so the offset is against
    the `Basis` key. Reading `co` as the offset makes every key look like it moves every vertex, which is how the
    first version of the analysis behind this function convinced itself that no key could ever be pruned.

    **Why it is written in bulk, measured.** Reading `co` one point at a time in Python is 164 keys x ~8 000 points
    x 3 components of attribute lookups on the reference model, and it cost **3.84 s** - 82% of an entire `Shading`
    run, and the largest single cost anywhere in this add-on (`docs/PERFORMANCE.md`, `step_timing_check.py`). Both
    coordinate arrays are now read in one C call each (`foreach_get`) and compared with numpy, which Blender ships;
    the arithmetic is the same, and `step_timing_check.py` checks the two agree key by key on a real model rather
    than trusting that.
    """
    points = len(key.data)
    if points == 0 or len(basis.data) != points:
        return 0, 0.0
    if numpy is not None:
        current = numpy.empty(points * 3, dtype=numpy.float32)
        rest = numpy.empty(points * 3, dtype=numpy.float32)
    else:  # pragma: no cover - Blender ships numpy; the fallback is for a stripped build
        current = array("f", [0.0]) * (points * 3)
        rest = array("f", [0.0]) * (points * 3)
    key.data.foreach_get("co", current)
    basis.data.foreach_get("co", rest)
    if numpy is not None:
        delta = numpy.abs(current - rest).reshape(-1, 3).sum(axis=1)
        moved = int(numpy.count_nonzero(delta > 1e-9))
        return moved, (float(delta.max()) if moved else 0.0)
    moved, biggest = 0, 0.0
    for index in range(0, len(current), 3):
        offset = abs(current[index] - rest[index]) + abs(current[index + 1] - rest[index + 1]) \
            + abs(current[index + 2] - rest[index + 2])
        if offset > 1e-9:
            moved += 1
            biggest = max(biggest, offset)
    return moved, biggest


def dead_shape_keys(obj):
    """The names of this object's shape keys that cannot move it: every offset they store is zero here.

    `Basis` is never one of them, and a key that moves *nothing* anywhere is still a name the model has - so the
    caller decides what to do with those.
    """
    keys = getattr(obj.data, "shape_keys", None)
    if keys is None or len(keys.key_blocks) < 2:
        return []
    basis = keys.key_blocks.get("Basis") or keys.key_blocks[0]
    dead = []
    for key in list(keys.key_blocks):
        if key == basis or key.name == "Basis":
            continue
        moved, _biggest = shape_key_effect(obj, key, basis)
        if moved == 0:
            dead.append(key.name)
    return dead


def remove_shape_keys(obj, names, trace=None):
    """Remove these keys from this object, and return how many went."""
    keys = getattr(obj.data, "shape_keys", None)
    if keys is None or not names:
        return 0
    wanted = set(names)
    removed = 0
    for key in list(keys.key_blocks):
        if key.name in wanted and key.name != "Basis":
            # `Object.shape_key_remove` rather than poking the key collection: it is the documented call and it
            # takes the key's driver channel with it
            obj.shape_key_remove(key)
            removed += 1
    if trace is not None and removed:
        trace.info("removed %d shape key(s) from %r that cannot move it (%s%s)"
                   % (removed, obj.name, ", ".join(sorted(wanted)[:5]), ", ..." if len(wanted) > 5 else ""))
    return removed


def prune_split_morphs(body, piece, trace=None):
    """Prune the morphs each piece cannot use, without losing a morph *name* the model has.

    A separated piece keeps the whole shape-key list, so a viewer listing the scene's morphs shows each one twice -
    the reported *"two sets of identical morphs appearing in the viewer"*. The rule:

    * the **face** drops every key that cannot move it (they belong to the body, which keeps them);
    * the **body** drops every key that cannot move it **and** can still move the face - so a key that moves nothing
      anywhere stays on the body once, and no name disappears from the model.

    The keys in the second half of that second bullet - inert on both pieces - are named in the trace, because they are
    the ones a user finds later and asks about: *"it seems some morphs are still on the body mesh - `Eye_Pupil*`,
    `Eye_LidHide*` - ... they don't make any visible changes after the face is separated."* They are empty in the model
    file (see `face_key_ownership_check.py`), so no build of this step can give them an effect; the trace line says so
    with the names, and the count is in the report as `keys_dead_on_both_pieces_left_on_the_body`.

    Measured on a 12,450-vertex model: the face drops 36 keys and the body 114, leaving 157 + 79 = 236 entries
    where a naive split would list 386, with the same 193 names present as before. This step is **82% of a `Shading`
    run** (3.8s of 4.6s on the reference model), so its two halves are timed apart: deciding which keys are dead
    (a walk over every key's influence) and removing them (one call per key, each of which re-evaluates the mesh).
    """
    steps = Progress.current() if Progress is not None else None
    if steps:
        with steps.phase("the face step: work out which morphs are dead"):
            dead_body = set(dead_shape_keys(body))
            dead_face = set(dead_shape_keys(piece))
    else:
        dead_body = set(dead_shape_keys(body))
        dead_face = set(dead_shape_keys(piece))
    if steps:
        with steps.phase("the face step: remove the dead morphs (%d + %d)"
                         % (len(dead_face), len(dead_body - dead_face))):
            removed_face = remove_shape_keys(piece, dead_face, trace)
            removed_body = remove_shape_keys(body, dead_body - dead_face, trace)
    else:
        removed_face = remove_shape_keys(piece, dead_face, trace)
        removed_body = remove_shape_keys(body, dead_body - dead_face, trace)

    # The keys neither object can move. They are the model's own empty morphs - it is the model file that has to answer
    # for them, not the split - and they are left on the body so the model keeps its morph list. Named here because
    # "there are morphs on the body that do nothing" is a report this step will otherwise always have to answer with a
    # probe: measured on the reference, the upstream reference, Maruzensky, `1001_30`, `1014_00` and `1130_00`, every
    # one of them was already inert on a pristine import, with `clean_model` on and off (4-9 names per model: the
    # `Eye_Pupil*` and `Eye_LidHideB` families, plus `Brow_Offset_L_L` on `1014_00`).
    both = sorted(dead_body & dead_face)
    if both and trace is not None:
        trace.info("%d morph name(s) move no vertex of either piece and stay on %r: %s%s. They move no vertex in "
                   "the model file either, so the split cannot have taken their effect away"
                   % (len(both), body.name, ", ".join(both[:6]), ", ..." if len(both) > 6 else ""))
    return {"face_keys_removed": removed_face, "face_keys_left": len(piece.data.shape_keys.key_blocks)
            if piece.data.shape_keys else 0,
            "body_keys_removed": removed_body, "body_keys_left": len(body.data.shape_keys.key_blocks)
            if body.data.shape_keys else 0,
            "keys_dead_on_both_pieces_left_on_the_body": len(both),
            "keys_dead_on_both_names": both}


def find_copy(face_obj):
    """The copy this step made for `face_obj` before, if it is still in the file.

    The marker names the face it was made for, and a **name is not an identity**: rename the face object and the
    marker points at nothing, so the step made a second static copy - and a third after the next rename, every one of
    them hidden in the copy collection. The file grows a copy per rename and nothing removes the old ones.

    So a copy whose marker names an object that no longer exists, and whose topology is still this face's, *is* this
    face's copy: it is re-tagged rather than duplicated. A marker that still resolves to another object is left alone
    - that object is a real, different face (a second character, for one) and its copy is not this one.
    """
    stale = []
    for obj in bpy.data.objects:
        if not obj.get(COPY_MARKER):
            continue
        stored = obj.get("uma_face_normals_for")
        if stored == face_obj.name:
            return obj  # the common case, and the cheap one
        stale.append((obj, stored))
    for obj, stored in stale:
        if stored and bpy.data.objects.get(stored) is not None:
            continue  # its face is still in the file, and it is a different object
        if copy_topology_mismatch(obj, face_obj):
            continue  # stale marker *and* different topology: not this face's copy
        obj["uma_face_normals_for"] = face_obj.name
        return obj
    return bpy.data.objects.get(face_obj.name + COPY_SUFFIX)


def copy_collection(face_obj):
    """The collection the static copy lives in: hidden by default, one click from being visible.

    Its own collection rather than the model's, because that is the toggle a user will look for, and because it
    keeps the copy out of the way of the character's own collection while still being findable in the Outliner.
    """
    collection = bpy.data.collections.get(COPY_COLLECTION_NAME)
    if collection is None:
        collection = bpy.data.collections.new(COPY_COLLECTION_NAME)
        # linked under the scene, and under the character's own collection when it has one, so it stays with the
        # model when the scene is organised
        parent = face_obj.users_collection[0] if face_obj.users_collection else None
        if parent is not None:
            try:
                parent.children.link(collection)
            except RuntimeError:
                bpy.context.scene.collection.children.link(collection)
        else:
            bpy.context.scene.collection.children.link(collection)
    collection.hide_viewport = True
    collection.hide_render = True
    return collection


def follow_head(copy, armature, head):
    """Make the static copy follow the head bone **rigidly**. Returns a short note for the trace.

    Three properties are needed, and the constraint this replaces got one right and two wrong:

    * **the pivot is the head bone's head**, not the object's origin. A `COPY_ROTATION` on an *object* turns it about
      that object's own origin, and the copy's origin sits wherever the face object's does - the model's feet - so
      turning the head swept the copy around the whole body. The user: *"it doesn't rotate in place, but rather on a
      huge sphere"*.
    * **the frame is the bone's own**, so the copy turns the way the head turns. `COPY_ROTATION` with `LOCAL` on both
      sides was picked because it is the only setting that is identity at rest (0.00 deg, measured by
      `face_normals_rest_check.py`, and that identity is what keeps the transferred normals the face's own). But
      `LOCAL` reads the *bone's* axes and writes them into the *object's* axes: same angle, wrong axes. The user:
      *"even with the pivot point fixed, the rotation is not matching"*.
    * **identity at rest**, which is the property the whole feature exists for.

    A bone parent gives all three, because it inherits the bone's transform *as a transform* instead of replacing an
    orientation - and it needs no constraint at all, so there is no space left to get wrong.

    **This half only works with the transfer below the armature** (`transfer_index`). The transfer writes its normals
    in the frame the destination is in when it runs: below the armature that is the posed mesh, so a donor that
    followed the head is exactly right; above it, the armature turns those normals a second time and the face's
    shading lags its geometry by the pose. If the transfer ever has to go back on top, this call has to stop
    following the head - and the other way round.

    **The order of the last two lines is the whole trick**, and this is what `face_normals_rest_check.py` variant 5
    got wrong: assigning `matrix_world` and *then* overwriting `matrix_parent_inverse` moves the copy somewhere else,
    which is why that variant measured the same 72.74 deg as the world-space constraints and why bone parenting was
    written off. Parent fields, then the inverse, then the world matrix.
    """
    # a copy made by an older build still carries the constraint this replaces - remove it either way, so a re-run
    # upgrades the copy in place instead of stacking a parent on top of a constraint
    for constraint in list(copy.constraints):
        if constraint.type == 'COPY_ROTATION':
            copy.constraints.remove(constraint)
    if armature is None or head is None:
        copy.parent = None
        return "no head bone in this rig, so it does not follow one"
    world = copy.matrix_world.copy()
    # `pose.bones[...].matrix` is only as fresh as the last evaluation
    bpy.context.view_layer.update()
    copy.parent = armature
    copy.parent_type = 'BONE'
    copy.parent_bone = head.name
    copy.matrix_parent_inverse = (armature.matrix_world @ armature.pose.bones[head.name].matrix).inverted()
    copy.matrix_world = world
    return "bone-parented to the head bone %s" % head.name


#: The two shape keys the static copy keeps, and follows from the main face (2.34). They move the **eyelid**, and the
#: eyeball that closes with it is part of the face piece since 2.33.13 - so a blink moves lid polygons and eyeball
#: polygons together, and a copy frozen at rest feeds the transfer a lid shape the destination no longer has. Driving
#: these two from the face's own `Key` datablock is what keeps the donor deforming like the surface its normals are
#: transferred onto. Everything else on the copy is still removed: being *static* is the property the feature rests on.
#
# Asked for by **meaning** since 2.35.21: (group, tag, side, index 22) and not a literal name. The pair
# this used to be only matches the unified spelling (`Eye_EyeHideA_L`); a mode 0 export spells the same
# key `Eye_22_L(EyeHideA)[M_Face]` and a mode 1 export `Eye_22_L`, so on those the copy kept **no** key
# at all and this feature silently degraded to the pre-2.34 fully static copy - the blink artefact it
# exists to remove came back, with nothing in the log to say so.
KEPT_COPY_KEY_GROUP = "Eye"
KEPT_COPY_KEY_TAG = "EyeHideA"
KEPT_COPY_KEY_INDEX = 22


def kept_key_names(keys):
    """The names in `keys` that close the eyelid, in whatever spelling this model carries."""
    names = [block.name if hasattr(block, "name") else block for block in keys]
    wanted = set()
    for side in ("L", "R"):
        found = naming.find(names, KEPT_COPY_KEY_GROUP, KEPT_COPY_KEY_TAG, side,
                            KEPT_COPY_KEY_INDEX, mesh="M_Face")
        if found:
            wanted.add(found)
    return wanted


def kept_key_blocks(obj):
    """The shape keys `obj` has whose name is one the copy keeps."""
    keys = getattr(getattr(obj, "data", None), "shape_keys", None)
    if keys is None:
        return []
    wanted = kept_key_names(keys.key_blocks)
    return [block for block in keys.key_blocks if block.name in wanted]


def keep_face_keys(copy, face_obj, trace=None):
    """Leave only the eyelid keys on the copy, and drive them from the main face's own shape keys.

    Returns a short note for the trace. `copy.shape_key_clear()` was the whole of this step until 2.34: the copy kept
    no shape key at all, which is right for every key except the two that close the eye over the eyeball.

    **Driven, not copied.** The driver's variable targets the face's `Key` datablock and reads
    `key_blocks["..."].value`, so the copy follows whatever the animator does to the face - a slider, a keyframe, a
    driver of its own. Copying values would have to be redone at every frame and would still be one frame behind.
    (Measured in the earlier session: this mechanism survives `mesh.separate`, which is where the face piece comes
    from.)

    A model without those keys is not an error: the copy goes back to being fully static, which is what it was.
    """
    keys = getattr(getattr(copy, "data", None), "shape_keys", None)
    if keys is None:
        return "no shape keys to keep"
    keep = {block.name for block in kept_key_blocks(copy)}
    audit.check("Normal Transfer", "the donor keeps the eyelid keys", bool(keep),
                ", ".join(sorted(keep)) if keep else
                "no %s.%s morph found in any spelling - the copy stays fully static"
                % (KEPT_COPY_KEY_GROUP, KEPT_COPY_KEY_TAG))
    if not keep:
        copy.shape_key_clear()
        return ("no %s.%s eye morph on the face (looked for the tagged, short and unified spellings),"
                " so the copy stays fully static" % (KEPT_COPY_KEY_GROUP, KEPT_COPY_KEY_TAG))
    for block in list(keys.key_blocks):
        if block.name == "Basis" or block.name in keep:
            continue
        copy.shape_key_remove(block)

    source = getattr(getattr(face_obj, "data", None), "shape_keys", None)
    if source is None:
        copy.shape_key_clear()
        return "the face has no Key datablock to follow, so the copy stays fully static"

    driven = []
    for block in kept_key_blocks(copy):
        block.value = 0.0
        path = 'key_blocks["%s"].value' % block.name
        for curve in [curve for curve in keys.animation_data.drivers if curve.data_path == path] \
                if keys.animation_data is not None else []:
            keys.animation_data.drivers.remove(curve)
        curve = keys.driver_add(path)
        driver = curve.driver
        driver.type = 'SCRIPTED'
        variable = driver.variables.new()
        variable.name = "face"
        variable.type = 'SINGLE_PROP'
        target = variable.targets[0]
        # the target is the face's **Key** datablock, not the face object - and the id type has to be set *before* the
        # id, or the assignment is refused for a Key (measured: assigning it to a variable still typed OBJECT leaves
        # `target.id` None, and a variable with no target evaluates to 0, so the keys silently never followed). A file
        # opened by a Blender that refuses the KEY type falls back to reading through the object.
        target.data_path = path
        try:
            target.id_type = 'KEY'
            target.id = source
        except (TypeError, ValueError):
            pass
        if target.id is None:
            target.id_type = 'OBJECT'
            target.id = face_obj
            target.data_path = 'data.shape_keys.%s' % path
        driver.expression = "face"
        driven.append(block.name)
    if trace is not None:
        trace.info("%r keeps %s, driven from %r's own keys"
                   % (copy.name, ", ".join(driven), face_obj.name))
    return "keeps %s, driven from the face" % ", ".join(driven)


def make_copy(context, face_obj, armature, head, trace=None):
    """The static copy: same mesh, no shape keys, not skinned, turning with the head, hidden."""
    copy = face_obj.copy()
    copy.data = face_obj.data.copy()
    copy.name = face_obj.name + COPY_SUFFIX
    copy.data.name = copy.name
    for collection in face_obj.users_collection:
        collection.objects.link(copy)
    copy[COPY_MARKER] = True
    copy["uma_face_normals_for"] = face_obj.name
    # the copy inherits every custom property of the face, including the markers of the split that made it - which
    # is how a copy came to look like a separated face piece to anything scanning for `SPLIT_MARKER`
    for key in (SPLIT_MARKER, "uma_face_normals_split_of", "uma_face_normals_split_into"):
        if key in copy.keys():
            del copy[key]

    # static with respect to *morphs*, except the two that close the eye: those stay, driven from the face's own keys
    # (see `keep_face_keys`). Every other key goes, so nothing else moves the copy's geometry.
    kept = keep_face_keys(copy, face_obj, trace)
    # **every** modifier goes, not only the armature one. The copy is made *after* `Shading` has put its own
    # `Uma Outlines` geometry-nodes modifier on the face, so a copy that kept it would be the *shelled* mesh - twice
    # the face corners - while the destination at the transfer's position is the plain one. That is the reported
    # error word for word:
    #   ERROR Source and destination meshes do not have the same number of face corners, 'Topology' mapping cannot
    #   be used in this case
    # and it is why the failure only appeared in a shaded scene: on a plain import there is no outline modifier to
    # inherit, and the two sides measure equal (76,584 corners each).
    for modifier in list(copy.modifiers):
        copy.modifiers.remove(modifier)

    # **It follows the head by being bone-parented, not by a constraint** (2.33.12). This is where a
    # `COPY_ROTATION` used to be made, in `LOCAL` spaces on both sides: chosen because that was the only setting that
    # was identity at rest (0.00 deg, measured by `face_normals_rest_check.py`, against 72.74 deg for the world-space
    # variants), and that identity is what keeps the transferred normals the face's own. Two things it cost, both
    # reported by the user afterwards: the pivot was the *object's* origin - the model's feet - so the copy swept
    # around the body instead of turning in place, and `LOCAL` reads the bone's axes into the object's axes, so the
    # rotation came out about the wrong ones. `follow_head` above has the reasoning and the fix.
    follow = follow_head(copy, armature, head)

    # Hidden in the **collection**, not on the object, and this is the second reported bug: neither the object's
    # eye (`hide_set`, a per-view-layer hide that overrides the eye) nor `hide_viewport` (the Outliner's *monitor*
    # icon) is the flag a user reaches for first, and setting either one leaves "I couldn't get it to appear even
    # after enabling viewport visibility" true. The copy goes into its own collection whose viewport and render
    # flags are off, so it is out of the way by default.
    #
    # But finding it again was *also* hard - the user, 2.33.12: *"it's hard to access the static face copy due to how
    # it's hidden - you can't just unhide it using the ui viewport/render visibility... it should be easier to
    # access, since it can be a source of many issues"*. A disabled collection is a monitor-icon in one specific
    # Outliner row, in whatever collection the model happens to live under, so `FaceNormalsReveal` now does it from
    # the Shading panel: one click enables the collection, selects the object and shows it. The default stays hidden
    # - it is a copy nobody wants to see while posing - but it is no longer *lost*.
    collection = copy_collection(face_obj)
    for other in list(copy.users_collection):
        if other is not collection:
            other.objects.unlink(copy)
    if copy.name not in collection.objects:
        collection.objects.link(copy)
    if copy.parent is None and face_obj.parent is not None:
        # keep it in the same place as the object it copies, without inheriting what makes that object move
        copy.matrix_world = face_obj.matrix_world
    if trace is not None:
        trace.info("static copy %r: %s, no armature modifier, %s, hidden (FaceNormalsReveal shows it)"
                   % (copy.name, kept, follow))
    return copy


#: The geometry-nodes modifier `Shading` puts on the face to draw its outline. It **adds a shell**, so it doubles
#: the loop count, which is why the transfer has to stay above it whatever else moves (see `transfer_index`).
OUTLINE_MODIFIER_NAME = "Uma Outlines"


def transfer_index(face_obj):
    """Where the transfer belongs in the stack, and why - `(index, reason)`.

    **Below the armature, and above the outline shell.** Both halves are load-bearing and they pull in opposite
    directions, which is why this is one function and not a constant.

    *Below the armature*, because the transfer runs in world space (`use_object_transform=True`) and writes custom
    normals **in whatever frame the destination is in when it runs**. Above the armature the destination is the
    *rest* mesh, and the armature then carries the written normals through the skin deformation along with the
    geometry. The donor is bone-parented to `Head` (`follow_head`), so its world geometry is already turned by the
    head - and the transfer folds that turn in. The head's rotation then lands on the normals twice: once from the
    transfer, once from the armature. At rest that is identity and invisible; on **any** posed bone the face's
    shading normals lag behind its geometry. Measured on 1001, turning the character 180 degrees on its root bone:

    | transfer | donor | geometry turned | shading normals turned |
    |---|---|---|---|
    | above the armature | follows `Head` | 142.87 deg | **45.85 deg** |
    | below the armature | follows `Head` | 140.31 deg | 141.84 deg |
    | above the armature | static | 142.73 deg | 143.30 deg |

    The first row is the reported defect: a face whose terminator sits on the wrong side as soon as the character
    is turned - and it looks *fixed* when the transfer is switched off, because the face then uses its own normals,
    which ride the skin exactly once. The rule that follows: **the donor follows the head only while the transfer
    is below the armature**, and a static donor is only right above it. `follow_head` is the other half of that
    pairing; change one and the other has to change with it.

    *Above the outline modifier*, because `TOPOLOGY` mapping maps corner for corner and the shell doubles the
    destination's loops. A transfer below it sees twice the loops the copy has - the reported *"data transfer
    modifier reports an error with mismatched topology after I change the value of the morph"*. Measured on a plain
    import: 76,584 loops on both sides when it is above, and today 6,030 on the reference 1001 face.

    A mesh with no armature modifier, or one whose outline sits *above* the armature, keeps the old top-of-the-stack
    position: topology has to win, because a transfer that cannot pair is worth nothing at all.
    """
    # **The transfer itself is left out of the count.** It occupies a slot in the stack, so reading armature and
    # outline indices straight off `face_obj.modifiers` puts it one place too low whenever it currently sits above
    # them - which is exactly the file a migration is asked to repair. The gate caught it: `DATA_TRANSFER, ARMATURE,
    # NODES` came out of a re-run as `ARMATURE, NODES, DATA_TRANSFER`, one place below the shell the transfer has to
    # stay above.
    others = [modifier for modifier in face_obj.modifiers if modifier.name != MODIFIER_NAME]
    armatures = [index for index, modifier in enumerate(others) if modifier.type == 'ARMATURE']
    outline = next((index for index, modifier in enumerate(others)
                    if modifier.name == OUTLINE_MODIFIER_NAME), None)
    if not armatures:
        return 0, "no armature modifier on this mesh, so the transfer goes first"
    target = max(armatures) + 1
    if outline is not None and target > outline:
        return outline, ("%r sits above the armature modifier, so the transfer stays above it: pairing corners "
                         "matters more than the frame, but the shading will lag the pose until the armature is "
                         "moved above the outline" % OUTLINE_MODIFIER_NAME)
    return target, "below the armature modifier, above the outline shell"


def make_modifier(face_obj, copy, group=None, context=None):
    """The transfer: corner custom normals, topology mapping, from the copy, placed by `transfer_index`.

    `context` is accepted for the callers' sake and no longer needed: the move is a data operation, and doing it
    without the operator is also what lets a re-run repair a file whose stack an older build wrote.
    """
    modifier = face_obj.modifiers.get(MODIFIER_NAME)
    if modifier is None:
        modifier = face_obj.modifiers.new(MODIFIER_NAME, 'DATA_TRANSFER')
    modifier.use_loop_data = True
    modifier.data_types_loops = {'CUSTOM_NORMAL'}
    modifier.loop_mapping = 'TOPOLOGY'
    modifier.mix_mode = 'REPLACE'
    modifier.mix_factor = 1.0
    modifier.use_max_distance = False
    modifier.use_object_transform = True
    # `vertex_group` is what lets a shared mesh keep its body normals: measured to exist on 5.2, and empty means
    # the whole object
    modifier.vertex_group = group.name if group is not None else ""
    modifier.invert_vertex_group = False

    # **The source comes off before the move and goes back on after it.** A modifier is evaluated wherever it sits,
    # so one that is moved with a live source is evaluated once in the old place - below the outline shell, on twice
    # the corners - and prints `ERROR Source and destination meshes do not have the same number of face corners`
    # even though the move then makes the file correct. With no source it does nothing, so the move is silent.
    # `modifiers.move` is a data operation, so this no longer needs the operator and a context override - which is
    # also what lets a re-run migrate a file shaded by an older build without the panel being open.
    wanted, reason = transfer_index(face_obj)
    current = face_obj.modifiers.find(MODIFIER_NAME)
    if current != wanted:
        modifier.object = None
        face_obj.modifiers.move(current, wanted)
    modifier.object = copy
    # a modifier is not an ID datablock, so the reason cannot ride on it as a custom property; `reason` goes into the
    # run report instead (see `apply_face_normals`)
    if reason and context is not None:
        audit.log(TAG, "%s: the transfer sits at index %d - %s" % (face_obj.name, wanted, reason))
    return modifier


def copy_topology_mismatch(copy, face_obj):
    """Why the existing copy can no longer feed a `TOPOLOGY` transfer, or `""` when it still can.

    `TOPOLOGY` mapping needs the same topology on both sides, and a mesh is edited all the time: separating a
    material slot, joining another object into it, deleting faces, running a decimate. The step used to reuse the
    copy's mesh data as it was, so a copy made *before* such an edit stayed on the old topology for ever and the
    transfer kept writing wrong normals - and pressing **Apply face normals** again did not repair it, because the
    copy was simply "reused". Measured (`shader_black_check.py`): separating one material slot took the destination
    from 76,584 corners to 75,420 while the copy stayed at 76,584, which is the reported
    *"Source and destination meshes do not have the same number of face corners"* and, for a toon shader, a face
    whose shading no longer means anything.
    """
    if copy.data is None:
        return "the copy has no mesh"
    if len(copy.data.vertices) != len(face_obj.data.vertices):
        return "%d copy vertices against %d on the face" % (len(copy.data.vertices),
                                                            len(face_obj.data.vertices))
    if len(copy.data.loops) != len(face_obj.data.loops):
        return "%d copy corners against %d on the face" % (len(copy.data.loops), len(face_obj.data.loops))
    # the copy keeps the eyelid keys on purpose (see `keep_face_keys`), so only keys beyond those two mean the mesh
    # has been replaced under it - the keys do not change topology, which is what this function is about
    keys = getattr(copy.data, "shape_keys", None)
    if keys is not None:
        allowed = {"basis"} | {name.lower() for name in kept_key_names(keys.key_blocks)}
        unexpected = [block.name for block in keys.key_blocks if block.name.lower() not in allowed]
        if unexpected:
            return "the copy has shape keys again (%s)" % ", ".join(unexpected[:3])
    return ""


def refresh_copy_data(copy, face_obj):
    """Give the copy the face's *current* mesh and keep everything else about it: constraint, collection, name.

    The same three things `make_copy` does to a new copy - fresh data, no shape keys, no modifiers - applied to an
    existing one, so a re-run after a topology edit repairs the transfer instead of leaving it broken.
    """
    copy.data = face_obj.data.copy()
    copy.data.name = copy.name
    # the same keep-and-drive as a fresh copy: the refresh brings the face's *whole* key set back, and a copy running
    # around with all of them is exactly the "not static any more" state this feature must never be in
    keep_face_keys(copy, face_obj)
    for modifier in list(copy.modifiers):
        copy.modifiers.remove(modifier)
    return copy


def faces_in(context, objects=None):
    """The objects this step should act on, with the reason each was chosen.

    The test is the polygons the object actually has, not its material slots: separating a mesh copies **every**
    slot onto both pieces, so a slot-based test keeps calling the body a face object long after its face polygons
    have left, and the body then gets a transfer with an empty vertex group - cost with no effect.
    """
    if objects is None:
        objects = [obj for obj in context.scene.objects if obj.type == 'MESH']
    found = []
    for obj in objects:
        # the static copy is ours and is not a target; the *separated face* is a target like any other - it is
        # excluded from being split again by `is_whole_face`, not by its marker, so that a second run still sets its
        # transfer up
        if obj.get(COPY_MARKER):
            continue
        polygons = len(obj.data.polygons)
        face_polygons = face_polygon_count(obj)
        named_face = "face" in obj.name.lower() or "mayu" in obj.name.lower()
        if named_face:
            found.append((obj, "its name says face"))
        elif polygons and face_polygons == polygons:
            found.append((obj, "every polygon of it uses a face material"))
        elif face_polygons:
            # the count is the face material's alone (this decides whether the object *is* a face target, and that
            # meaning has not changed); say how much the *piece* will take, eyes included, because that is what the
            # run then reports and the two numbers differ by the eye material - measured 1946 against 1994 on the
            # reference model, and a reader comparing them would otherwise think something was lost
            piece_polygons = sum(1 for polygon in obj.data.polygons
                                 if polygon.material_index < len(obj.material_slots)
                                 and is_face_piece_material(obj.material_slots[polygon.material_index].material))
            found.append((obj, "%d of its %d polygon(s) use a face material, %d with the eyes"
                          % (face_polygons, polygons, piece_polygons)))
    return found


def warn_dead_key_drivers(pieces, trace=None):
    """Say so if a piece came out of the separation with a shape-key driver that no longer resolves.

    A driver on a shape key can be left pointing at a datablock the split replaced - the new object gets a **copy**
    of the Key - and a dead driver is silent in the worst way: the key stays at whatever value the copy had, so a
    driven morph simply stops following on one piece of the model.

    Measured on Blender 5.2, `bpy.ops.mesh.separate` carries the driver data across correctly, *including* a driver
    whose variable reads its own Key - so nothing is repaired here. A repair was written and taken back out for being
    complexity aimed at a failure this version does not have. The cheap half is kept: if a Blender leaves one dead,
    the run says which key on which piece instead of freezing at zero.
    """
    dead = []
    for piece in pieces:
        key = getattr(getattr(piece, "data", None), "shape_keys", None)
        animation = getattr(key, "animation_data", None)
        if animation is None:
            continue
        for curve in animation.drivers:
            if not curve.driver.is_valid:
                dead.append("%s: %s" % (piece.name, curve.data_path))
    if dead and trace is not None:
        trace.warn("%d shape-key driver(s) no longer resolve after the separation - those morphs stay where the "
                   "copy left them: %s" % (len(dead), ", ".join(dead[:6])))
    return len(dead)



def split_off_face(context, face_obj, trace=None):
    """Separate `face_obj`'s face polygons into their own object and prune both pieces' dead morphs.

    Both halves used to be options (`face_normals_split`, `face_normals_prune_morphs`) and both are always on now
    (2.23.1): the separation is what makes the transfer cost the *face's* corners rather than the whole body's, and the
    pruning is what stops a viewer listing every morph twice, so neither was a choice worth offering.

    The two are timed separately when a `Shading` run is going on, and the split is worth having: together they are
    ~92% of that run's whole cost (4.0s of 4.4s), and `step_timing_check.py` reads which half. `bpy.ops.mesh.separate`
    duplicates every shape key of the source mesh into the new object before either side is pruned, so the two are
    expected to be of the same order - the measurement says which, and the answer is in `docs/PERFORMANCE.md`.
    """
    steps = Progress.current() if Progress is not None else None
    if steps:
        with steps.phase("the face step: separate (the operator, with every morph)"):
            piece = split_face_into_object(context, face_obj, trace)
    else:
        piece = split_face_into_object(context, face_obj, trace)
    if piece is None:
        return None, "the face could not be separated"
    # checked before the pruning, because pruning deletes keys - and their drivers - from the side that loses them
    dead_drivers = warn_dead_key_drivers([face_obj, piece], trace)
    if steps:
        with steps.phase("the face step: prune the dead morphs"):
            morphs = prune_split_morphs(face_obj, piece, trace)
    else:
        morphs = prune_split_morphs(face_obj, piece, trace)
    if isinstance(morphs, dict):
        morphs["key_drivers_dead"] = dead_drivers
    return piece, morphs


def apply_face_normals(context, objects=None, trace=None):
    """Run the whole step, idempotently. Returns a report dict.

    Timed from the inside when a shading run is going on (`Progress.current()`), because this step is **94-96% of a
    `Shading` run's time** - 4.2s of 4.4s on the reference model, measured by `step_timing_check.py` - and "the face
    step is slow" is only actionable once it says *which* part: the separation (an operator call on the whole face),
    the static copy (a full mesh copy plus every shape key), or the transfer modifier. A standalone call - the panel's
    own `Apply face normals` button - gets None and simply records nothing.
    """
    report = {"tag": TAG, "targets": [], "notes": []}
    steps = Progress.current() if Progress is not None else None

    def phase(label):
        return steps.phase(label) if steps else _null_phase()

    for face_obj, why in faces_in(context, objects):
        entry = {"object": face_obj.name, "why": why}
        if not is_whole_face(face_obj):
            # Spork's shape: the face becomes its own object, so the transfer only ever touches the face's corners.
            # Measured (+12.5 ms against +1.4 ms per evaluation) - see `split_face_into_object`.
            with phase("the face step: separate the face and prune its morphs"):
                piece, note = split_off_face(context, face_obj, trace)
            entry["split"] = note if piece is None else {
                "into": piece.name, "polygons": len(piece.data.polygons),
                "vertices": len(piece.data.vertices),
                "parent": getattr(piece.parent, "name", None),
                "parent_type": piece.parent_type,
                "collections": [collection.name for collection in piece.users_collection],
                "vertex_groups": len(piece.vertex_groups),
                "morphs": note,
            }
            if piece is None:
                # **No donor from an unsplit mesh.** The step used to carry on with the whole body and make a copy
                # of it, which is a donor whose topology is the whole character's: the transfer then fails with
                # "Source and destination meshes do not have the same number of face corners", and the donor
                # collection gains an object that looks like a face copy and is not one (the user's report: three
                # donors for two characters, one of them `..._mesh.001_normals_static`). Saying so and leaving that
                # character's transfer alone is the honest outcome - the next run retries the split.
                report["notes"].append("%s: %s, so it keeps no face transfer this run" % (face_obj.name, note))
                entry["skipped"] = note
                report["targets"].append(entry)
                continue
            else:
                # The names neither piece can move, said out loud where a shading run reports: they are left on the
                # body so the model keeps its morph list, and they are empty in the model file itself, so the user
                # finding them later ("those don't make any visible changes") gets the answer from the run rather
                # than from a probe. `Shading` prints every note as `[uma_addon] <tag>: ...`.
                dead = (note or {}).get("keys_dead_on_both_names") or []
                if dead:
                    report["notes"].append(
                        "%d morph name(s) move no vertex of %r or of %r and stay on the body: %s%s. They move no "
                        "vertex in the model file either, so separating the face cannot have taken an effect away "
                        "from them" % (len(dead), piece.name, piece.get("uma_face_normals_split_of") or face_obj.name,
                                       ", ".join(dead[:6]), ", ..." if len(dead) > 6 else ""))
                face_obj = piece
                entry["object"] = piece.name
        armature = armature_of(face_obj)
        head = head_bone(armature)
        entry["armature"] = armature.name if armature else None
        entry["head"] = head.name if head else None
        if armature is None or head is None:
            entry["skipped"] = "no armature or no head bone to follow"
            report["notes"].append("%s: %s" % (face_obj.name, entry["skipped"]))
            report["targets"].append(entry)
            continue
        # is the face the whole object, or one material among several?
        whole_object = is_whole_face(face_obj)
        group = None if whole_object else face_group_for(face_obj)
        if not whole_object and group is None:
            entry["skipped"] = "no face material found on it"
            report["targets"].append(entry)
            continue
        entry["limited_to_group"] = None if group is None else group.name
        with phase("the face step: the static copy"):
            copy = find_copy(face_obj)
            if copy is None:
                copy = make_copy(context, face_obj, armature, head, trace)
                entry["copy"] = "created"
            else:
                # reuse it, but not blindly: if the face's topology has changed since the copy was made (a separated
                # slot, a join, deleted faces), the copy's mesh is refreshed from the face so the transfer maps again
                mismatch = copy_topology_mismatch(copy, face_obj)
                if mismatch:
                    refresh_copy_data(copy, face_obj)
                    entry["copy"] = "reused, mesh refreshed (%s)" % mismatch
                    report["notes"].append("%s: the copy's mesh was refreshed (%s)" % (face_obj.name, mismatch))
                    if trace is not None:
                        trace.info("refreshed the static copy of %r: %s" % (face_obj.name, mismatch))
                else:
                    entry["copy"] = "reused"
                # ...and how it follows the head is re-applied every run, because a copy made by an older build
                # follows it through a constraint 2.33.12 replaced. This also repairs a copy whose parent was lost.
                follow_head(copy, armature, head)
        with phase("the face step: the transfer modifier"):
            modifier = make_modifier(face_obj, copy, group, context)
        entry["modifier"] = modifier.name
        entry["settings"] = {"object": copy.name, "use_loop_data": modifier.use_loop_data,
                             "data_types_loops": modifier.data_types_loops,
                             "loop_mapping": modifier.loop_mapping,
                             "vertex_group": modifier.vertex_group}
        # The two halves of the recipe have to agree: the donor follows `Head` only while the transfer runs below
        # the armature. A file can end up otherwise by hand, by an older build, or by a stack the plan had to leave
        # alone (`transfer_index` says which), and the symptom is a face whose shading lags the pose - which looks
        # like inverted shading and is reported as such. So the run says which order it left behind.
        order = [other.type for other in face_obj.modifiers]
        entry["order"] = order
        below = face_obj.modifiers.find(modifier.name) > max(
            [index for index, other in enumerate(face_obj.modifiers) if other.type == 'ARMATURE'] or [-1])
        audit.check("Normal Transfer", "the transfer sits below the armature", below,
                    "stack %s, at index %d of %d"
                    % (", ".join(order), face_obj.modifiers.find(modifier.name), len(face_obj.modifiers)))
        report["targets"].append(entry)
    return report


class _null_phase:
    """`with phase(...)` when there is no run to record into - a no-op that still reads like the timed version."""

    def __enter__(self):
        return None

    def __exit__(self, kind, value, tb):
        return False


# --- operators -----------------------------------------------------------------------------------------

class FaceNormalsApply(Operator):
    """Set up the static face copy and its normal transfer on every face in the scene"""
    bl_idname = "uma.face_normals_apply"
    bl_label = "Set up face normal transfer"
    bl_description = ("Keeps a static copy of the face, turning with the head, and transfers its custom split "
                      "normals onto the face so morphs stop changing the shading. Shading does this for you when "
                      "the option is on; this button is for doing it again by hand")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        with audit.step("Normal Transfer", target=context.active_object) as audit_step:
            report = apply_face_normals(context)
            for note in report["notes"]:
                audit_step.note(note)
            audit_step.check("a face to transfer onto was found", bool(report["targets"]),
                             "; ".join(entry["object"] for entry in report["targets"]) or "none")
            done = [entry for entry in report["targets"] if not entry.get("skipped")]
            audit_step.check("a donor and a transfer on every face", bool(done),
                             ", ".join("%s (%s)" % (entry["object"], entry.get("skipped", "ok"))
                                      for entry in report["targets"]))

        # Written after the step closes, so the report records what the step decided rather than
        # "still running" - a failed run is the one that has to be explainable.
        audit.write_report()
        if not report["targets"]:
            self.report({'ERROR'}, "No face found: no object named face/mayu and no face material on any mesh")
            return {'CANCELLED'}
        if not done:
            self.report({'WARNING'}, "Nothing to transfer: %s" % "; ".join(
                entry.get("skipped", "") for entry in report["targets"]))
            return {'CANCELLED'}
        self.report({'INFO'}, "%s: %s" % (TAG, "; ".join(
            "%s %s a copy, transfer on %s%s" % (entry["object"], entry["copy"], entry["modifier"],
                                                "" if not entry.get("limited_to_group")
                                                else " limited to %s" % entry["limited_to_group"])
            for entry in done)))
        for note in report["notes"]:
            print("[uma_addon] %s: %s" % (TAG, note))
        return {'FINISHED'}


def layer_collection(context, name):
    """The view layer's own entry for a collection, which is where `exclude`/`hide_viewport` actually live.

    `collection.hide_viewport` is the *data* flag (the monitor icon); a collection can also be excluded from a view
    layer, and a collection that is excluded has no eye to click at all. Both have to be cleared for the collection's
    contents to appear, and a user hunting for the copy hits whichever one is in the way.
    """
    def walk(layer):
        if layer.collection.name == name:
            return layer
        for child in layer.children:
            found = walk(child)
            if found is not None:
                return found
        return None
    return walk(context.view_layer.layer_collection)


class FaceNormalsReveal(Operator):
    """Show, select and frame the static face copy - the thing that decides face shading and is easy to lose"""
    bl_idname = "uma.face_normals_reveal"
    bl_label = "Find the static face copy"
    bl_description = ("Reveal the static face copy: enable the collection it is hidden in, select it, and show it in "
                      "the viewport. Run it again to hide it back the way it was. The copy is what the transfer reads "
                      "its normals from, so it is the first thing to look at when face shading is wrong")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        copies = [obj for obj in bpy.data.objects if obj.get(COPY_MARKER)]
        if not copies:
            self.report({'WARNING'}, "%s: there is no static copy in this file - set the transfer up first" % TAG)
            return {'CANCELLED'}
        collection = bpy.data.collections.get(COPY_COLLECTION_NAME)
        # the collection's own state is the toggle: showing it again is a second click on the same button
        hidden = collection is not None and collection.hide_viewport
        if collection is not None:
            collection.hide_viewport = not hidden
            layer = layer_collection(context, collection.name)
            if layer is not None:
                layer.exclude = False
                layer.hide_viewport = False
        if hidden:
            for obj in copies:
                obj.hide_set(False)
                obj.hide_viewport = False
                obj.hide_render = True
            for obj in context.scene.objects:
                obj.select_set(False)
            copies[0].select_set(True)
            context.view_layer.objects.active = copies[0]
            self.report({'INFO'}, "%s: showing %s (%d cop%s) - press it again to hide it"
                        % (TAG, copies[0].name, len(copies), "y" if len(copies) == 1 else "ies"))
        else:
            for obj in copies:
                obj.select_set(False)
            self.report({'INFO'}, "%s: hid %d cop%s again" % (TAG, len(copies), "y" if len(copies) == 1 else "ies"))
        return {'FINISHED'}


class FaceNormalsRemove(Operator):
    """Take the copies and the transfer out again"""
    bl_idname = "uma.face_normals_remove"
    bl_label = "Remove face normal transfer"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        removed = {"modifiers": 0, "copies": 0, "groups": 0}
        for obj in list(bpy.data.objects):
            modifier = obj.modifiers.get(MODIFIER_NAME) if obj.type == 'MESH' else None
            if modifier is not None:
                obj.modifiers.remove(modifier)
                removed["modifiers"] += 1
            if obj.get(COPY_MARKER):
                bpy.data.objects.remove(obj, do_unlink=True)
                removed["copies"] += 1
        for mesh_obj in [obj for obj in bpy.data.objects if obj.type == 'MESH']:
            group = mesh_obj.vertex_groups.get(FACE_GROUP_NAME)
            if group is not None and mesh_obj.modifiers.get(MODIFIER_NAME) is None:
                mesh_obj.vertex_groups.remove(group)
                removed["groups"] += 1
        # A separated face is **left** where it is. Joining it back would silently change what the user's export
        # sees, and it is one keystroke away - so it is reported rather than done.
        split = [obj.name for obj in bpy.data.objects if obj.get(SPLIT_MARKER)]
        note = ("; %d face object(s) the step separated are left in place (%s) - select the body and the face and "
                "press Ctrl+J to make one mesh again" % (len(split), ", ".join(split[:3]))) if split else ""
        self.report({'INFO'}, "%s: removed %d transfer(s), %d copy/copies, %d group(s)%s"
                    % (TAG, removed["modifiers"], removed["copies"], removed["groups"], note))
        return {'FINISHED'}
