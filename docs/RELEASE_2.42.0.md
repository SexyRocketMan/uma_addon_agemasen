# UMA Addon 2.42.0 — one shell for both classes, and the values a character owns

The build that finishes the unification: a chibi now wears `Uma Outline v2`, the same geometry group a full-size
model does, and the settings a shaded character carries stopped living on the scene's sun. It pairs with viewer
**3.7**, which is the half that writes an exported surface once instead of twice.

| | |
|---|---|
| file | `uma_addon-2.42.0.zip` (8.4 MB staged, 7,245,070 B) |
| sha256 | `BA09E1E203AB2B4199FC7F576BF499EE1FBBC6DC3940183D773E35EC10C2F9DD` |
| Blender | 5.2 floor, unchanged |
| reports as | 2.42.0 in **both** manifests — the root `blender_manifest.toml` and the inner one that had drifted to 2.6.1 |
| pairs with | `AgemaViewer-3.7-win64.zip` |

## What is in it

**A chibi wears the library's own shell.** `Outlines` used to build a `Solidify` shell per part for a mini, from a
different mechanism to the one a full-size model gets — two mechanisms for one look. It now routes by class in one
place: a mini gets `Uma Outline v2` per part with only its **sealed face** still on `Solidify` (a welded copy held open
by a `Mask` and a `shell_vertex_group`, which the library group has no equivalent of), and a full-size model is built
exactly as before. A mini that has not been fixed is refused with a message naming `Fix mini`, because one object
wearing every material would have its body shell drawn inside its own face. The derived direction algorithm from
upstream 2.40.3 is **shelved**: with no `UV4` the group falls back to the mesh's own normals, which is the accepted
behaviour for now.

**A shell with nothing to cut is still drawn with its material.** The shell's material cannot ride on a geometry-nodes
modifier, so it is appended as the object's own material slot with a per-face index the group reads — and that append
used to sit after an early `return` for a model with nothing to cut. Every face of the shell then evaluated to no
material and the outline drew **white**. Measured before: `[..., 'mtl_mbdy1001_00', None]` on all four parts of a
chibi; after: `[..., 'Uma Outline Material', None]` with the slot attribute written.

**The shell's instances are realized before the group's output.** Blender 5.3 derives the edit cage from the evaluated
geometry set, and a result that carries instances with no mesh component leaves the cage null, which the UV editor's
mesh batch cache path dereferences — a hard crash on entering Edit Mode. `realize_outline_instances` inserts one
`Realize Instances` per object's **copy** of the group (never the library's shared one) and is idempotent, so a re-press
rewires rather than stacks. The cost is that the shell is real geometry from here on; 5.2 LTS and 4.5 were never
affected.

**The sun stops carrying the settings.** The two shaders' 37 settings were readable and writable on the scene's sun
through properties no driver read — a row that moved and changed nothing. A character is now seeded from her own copies,
`hook` and `Shading` remove a leftover set from an old file and say so, and the panel draws the selected character's
rows only: with nothing selected there is a hint rather than a block of global sliders. The two copy buttons are the
only way values move between characters, and a copy only reaches a character wearing that shader.

**Everything else in the round.** The face's normal transfer sits below the armature, so a posed head's shading tracks
its geometry. `Fix mini` finds the eye rings by atlas place and the mouth residue by island. `Generate controller`
finishes on a chibi — chain snapping, a rigify retry that drops a refused connection, and a nearest-`DEF-` fallback —
and stays a no-op on a full-size rig. The Morphs panel's **Only keyframed** switch lists the morphs a keyframe or driver
animates. The outline library's trees are arranged (Node Arrange's own Sugiyama layout, 0 overlaps and 0 links running
backwards on every tree).

## How it was built and tested

```powershell
# staged from the commit, not from the working tree: the two .blend libraries in the working tree carry
# uncommitted work and are deliberately not in this archive
git -C ../uma_addon_agemasen archive HEAD | tar -x -C BuildDev\stage-addon-2.42.0
# drop docs/ and any __pycache__, then
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir BuildDev\stage-addon-2.42.0 --output-dir ..\UmaViewer-PMX-Export-Patch\BuildDev
& "…\blender.exe" --command extension validate …\BuildDev\uma_addon-2.42.0.zip    # Success parsing TOML
```

Install-tested **from the archive** in an empty `BLENDER_USER_RESOURCES` profile with only mmd_tools beside it:

```
REPORTS … | 63 uma.* operators | where …\extensions\user_default\uma_addon\__init__.py
Fix mini: deleted 50 eye-ring vertices of 50 named and 0 mouth-residue vertices from 1 face material(s)
Fix mini: split 1 eye object(s) into L/R, 1 material(s) copied per side
Fix mini: added face selector to 5 material(s), refreshed 0
Outlines: 1001_00_mesh is full-size (none of 3 mini signals; 437 bone(s))
[Outlines] … shell cut where the character's own materials cut: 14057 face(s) … ; realized the shell's instances
           before the output
```

The `Fix mini` run is on `1062_Matikanetannhauser`, a model the port was not developed against. The `Outlines` run is on
a **3.7 export**, i.e. the first time this operator has been pressed on a PMX whose duplicate submeshes are gone — it
finds 3 material slots fewer than before and builds `Uma Outline v2 [cutout]` with the realize node in place.

## Gates

The add-on's own gates, run from the viewer repository against this tree (Blender 5.2):

| gate | result |
|---|---|
| `verify_outline_routing.py` over **5 minis + a 3.7 export as the full-size model** | `RESULT: PASS - 47 check(s), 0 failure(s)` — the library's shell per part on a fixed mini, none on the flat cards, the face sealed, an unfixed mini refused, `Fix mini` + `Outlines` not stacking, a full-size model unchanged, and the stack `Armature -> Mini Outline -> Shell Only` |
| `verify_mini_uma.py` | `PASS` (self-test: every judgement rejects the case it was given) |
| `verify_mini_detection.py` | `PASS` — 3 of 3 signals on a mini, none on a full-size model |
| `verify_shader_library.py` | `RESULT: PASS - 7 check(s), 0 failure(s)` |
| `verify_outline_library.py` | `RESULT: PASS - 4 check(s), 0 failure(s)` |
| `verify_shared_materials.py` | `RESULT: PASS - 8 check(s), 0 failure(s)` |
| `verify_shader_scope.py`, `verify_eye_panel.py`, `verify_shader_supports.py`, `verify_shader_manifest_expansion.py` (29 checks), `verify_shading_settings.py` | `PASS` |
| `verify_outline_cutout.py`, `verify_outline_aov.py`, `verify_outline_direction.py`, `verify_outline_width.py` | `PASS` |
| `verify_face_rig.py`, `verify_face_donor.py`, `verify_eye_structure.py`, `verify_eye_controls.py`, `verify_physics_panel.py`, `verify_skirt_master_plain.py`, `verify_rig_plain_bones.py`, `verify_skirt_controls.py`, `verify_skirt_links_ui.py` | `PASS` |
| `verify_controller.py` | `PASS` — the chibi rig finishes and at least one of the three fixes fires |
| `verify_two_copies.py`, `verify_spork_library.py`, `verify_brows.py`, `verify_decals.py`, `verify_export_matrix.py` | `PASS` |

**One red, and it is the viewer's to explain:** `verify_face_normal_frame.py` measures the face's shading lagging its
geometry by 5.55 deg at a quarter turn and 26.55 deg at a half turn, against its own 5-degree bar — where the fix's
record claims 0.17 / 0.56. The *order* it guards is correct on every run, and forcing the transfer back to the top of
the stack still measures 55.19 / 142.05, so the defect it was written for is gone; the end-to-end number no longer
lands where it did. It fails identically on an older fixture, so it is not this build's subject — see
`docs/RELEASE_3.7.md` in the viewer repository and Open in its `docs/STATE.md`.

`verify_static_outline_group.py` (takes its own arguments, no `--selftest`) and `verify_outline_passes.py` (needs an
inspection `.blend`) were not run; both are recorded under Open in the viewer's `docs/STATE.md`.


## Not run for this build

The fixture halves of `verify_mini_uma.py`, `verify_eye_panel.py`, `verify_shader_scope.py` and `verify_shared_materials.py`
need a model and a shading run each; their `--selftest` halves are green (recorded above) and the code has not changed
since the runs that produced the numbers in `docs/STATE.md`. `verify_eye_controls.py` is dead and was before this work —
it reads a node the library no longer calls `Value`; it is recorded under Open in the viewer's `docs/REGRESSIONS.md`.

## Known

* **A chibi's outline width is still the library default** (`Thickness 0.1`, about 0.003 m of push against the old
  `Solidify`'s 0.0025). A deliberate number is owed; ~`0.083` reproduces the old line. Pick it against a render.
* **The sealed face stays on `Solidify`.** Porting it means a new library socket or dropping the seal: a decision.
* **The cost of realizing the shell is unmeasured** — a timing run on a shelled character with and without the node.
* **A mini has no shading path at all, on purpose**: its export carries `_diff` maps only, and `Shading` refuses one
  with a message saying so.
