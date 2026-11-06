# Can the shading steps be run in any order?

Short answer: **no, and they should not be made to** — but the coupling is far narrower than the module
count suggests. `Shading` (`uma.apply_shader`) is already the run-all button: it performs the shader
library, material copies, texture binding, decals, rain/dirt maps, advanced morphs, the outline shell, the
driver hook-up and the face-normal transfer in one pass, in an order it enforces itself. The user-facing
buttons are refinements *around* that, not alternatives to it.

Investigated by reading the four modules and the panels; every claim below is from the code (`file:line`),
and the "needs a run" list at the end is what could not be settled without Blender.

## The three orderings that break, and how quietly

| ordering | what happens | how loud |
|---|---|---|
| **Refine Structure after the face split** | `fix_eye_shapekeys` needs exactly *one* mesh whose modifiers bind the armature (`AddonOperators.py:636-646`); the face split makes a second object, so the operator returns early, the eight eye control keys are never built, and the driver loop skips each name (`:591-592`). `execute` still reports *"Refine the skeleton successfully"* (`:628`). | **silent** — one printed line |
| **Advanced morphs before Shading** | `apply_decal_material` replaces the decal slot and deletes the old datablock (`Umashader.py:270-273`), which is exactly where the spin/scroll nodes and drivers live (`MorphDrivers.py:292,454`), so the @_@ turn and the tear scroll stop moving. The requirement is documented twice in the code (`Umashader.py:228-229`, `:1623-1624`). | **silent** unless Shading's `advanced_morphs` switch repairs it (on by default, `Properties.py:379-384`) |
| **Bake before another Shading run** | Shading re-hooks the rows (`Umashader.py:1764,1771-1772`), so the baked values go back to being driven. | **silent**, the panel just looks un-baked again |

Everything else fails loudly or is order-free:

- **Hook before Shading** says so (`UmaShaderControl.py:1330`: run Shading on a character first).
- **Shading from Edit Mode** is refused with a reason (`Umashader.py:1398-1403`), as are a missing manifest,
  library or collection (`:1429-1440,1466-1468`).
- **Face normals, Hook and Advanced morphs** have no datablocks in common and are mutually order-free in any
  combination; each is idempotent on a re-run through an explicit reuse path (`Shading` via the
  `uma_shader_source` tag `:1577-1580`, FaceNormals via `find_copy` `FaceNormals.py:476-502`, hook via
  `unhook` before adding `UmaShaderControl.py:1013`, morphs via node-name reuse
  `MorphDrivers.py:289-291,451-452`).

## What is deliberately outside the run-all

`Refine Structure` is a *Processing Model* row (`AddonPanels.py:56`), before shading, and `bake` is the last
thing after it (`UmaShaderControl.py:1769-1770`). Neither is part of `Shading`, on purpose.

Also worth knowing: `uma.build_morph_drivers` ("Set Up Advanced Morphs") is **drawn by no panel** — it is
registered, reachable from F3, and its only guaranteed entry point is Shading's `advanced_morphs` switch.

## Recommended order

```
import  ->  Refine Structure  ->  Shading  ->  (Shading Control: hook)  ->  (bake, last)
                                         \->  face normals (any time after Shading)
```

The minimum chain that must stay ordered, whatever else becomes free:

1. import → Refine Structure
2. **Refine Structure → the face split** (the silent one; worth a guard)
3. Shading → advanced morphs (the silent one; worth a guard)
4. Shading → hook
5. bake strictly last

## If arbitrary ordering is still wanted

The honest version of "any order" is not reordering the steps but **guarding the three edges**, in the same
spirit as the existing refusals:

1. `RefineBoneStructure` should refuse (not silently skip) when more than one mesh binds the armature, and
   say "the face was already separated — undo it or re-import before refining".
2. `setup_advanced_morphs` should refuse when the decal datablocks are already the shader's copies, and say
   "run Shading again, which re-wires the decals".
3. `bake` should mark the materials/hook state so a following `Shading` run warns that it un-bakes.

Each is a `check` in the run report's vocabulary: a step that cannot do its job says so.

## Needs a run (not guessed)

1. Whether `mesh.separate` puts the ARMATURE **modifier** on the face piece — the constraint above rests on
   Refine's modifier-only test (`AddonOperators.py:638`); if the piece only inherits a parent link, Refine
   would still work after a split.
2. Whether `bpy.data.materials.remove` frees a decal datablock that has a second user (the `users <= 1`
   guard, `Umashader.py:272`) — on a two-character file a shared decal copy would survive.
3. Whether `object.join()` (`AddonOperators.py:765`) reorders vertices; `copy_topology_mismatch` compares
   counts only (`FaceNormals.py:779-783`), so a reorder would not be caught on the unsplit fallback path.
4. Whether a `WARNING` followed by an `INFO` in one `execute` stays visible in the status bar — Refine's
   quiet paths rely on it.
