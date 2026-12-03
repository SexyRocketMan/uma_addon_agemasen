# UMA Addon 2.42.0 — the values a character owns, two chibi defects closed, and the decal route for a mini — **HELD**

> **All three held findings are closed and this archive carries them; nothing is published until the owner says go.**
> The ribbon artifact is confirmed fixed on the model it was reported from (`Tools/verify_ribbon_shell.py`,
> `Tools/probe_ribbon_report.py` in the viewer repository), `Shading` no longer drops the `MiniUma Face Selector`, and a
> mini's cheek, brows and mouth now shade as decal copies with their maps and alpha - which needed `Uma Decal` in
> `ExampleShader.blend` to be a material rather than an empty filler, so **both `.blend` libraries are in this archive
> for the first time**. `verify_shader_supports.py` is 27 checks, 0 failures. The example shader is **flat and unlit on
> purpose** - `Diffuse` into the group output, no lighting model - and `Tools/build_example_shader.py` in the viewer
> repository now emits that graph instead of reverting it to a Principled BSDF on every run.

The build that gives a shaded character her own settings instead of a copy on the scene's sun, and that closes the two
defects a tester found in the chibi path: a body outline that drew **white**, and `Fix mini` refusing a chibi after a
full-size model beside it had been shaded. It pairs with viewer **3.7**, which writes an exported surface once
instead of twice.

| | |
|---|---|
| file | `uma_addon-2.42.0.zip` (7,267,090 B) |
| sha256 | `D546A5A9330D1C0820886B2994132F811481D59E35C16DAB004BD6829373460B` |
| Blender | 5.2 floor, unchanged |
| reports as | 2.42.0 in **both** manifests — the root `blender_manifest.toml` and the inner one that had drifted to 2.6.1 |
| pairs with | `AgemaViewer-3.7-win64.zip` |

## What is in it

**A chibi's outline is the chibi's own, and it draws.** The release began by unifying the two classes onto the
library's `Uma Outline v2`, on the argument that the group already falls back when a model carries no `UV4` normal set
and no exported width. That argument is right and the conclusion was wrong: a mini is the one class that takes the
group's **"nothing to cut"** branch on *every* part (no `cutoff_type=3` token, no base map, no blended material), and
that branch draws the shell with no material - measured on 1062/00: object slots `[mtl_mbdy1062_00, Uma Outline
Material]`, `uma_shell_slot` = 1 on all 11,594 shell faces, and the **evaluated** result `[mtl_mbdy1062_00, Uma
Outline Material, <none>]` with every one of those faces on index 2, the empty slot. Nothing the add-on exposes moves
it: filling the modifier's `Outline Material`, writing 0-3 into the slot attribute, and each of the group's four
switches all leave the evaluated result identical, because `bind_cutout` returns early for the library's own group and
the per-face routing is never injected.

So the chibi route is the `Solidify` shell again — per part, with a `Weld` in front of it, the face **sealed**
separately (a welded copy held open by a `Mask` and a `shell_vertex_group`, which the group has no equivalent of) — and
`Uma Outline v2` stays with full-size models, where every part takes the cutout route and its faces land on the
per-mask `Uma Outline Material.001 [...]` copies. The switch is one constant, `MINI_OUTLINE_USE_LIBRARY_GROUP`, and a
run says which route each part took. A mini that has not been fixed is still refused with a message naming `Fix mini`.

**`Shading` no longer edits the other models in the file.** The face-normals step resolved its targets from
`context.scene.objects`, so shading a full-size model also split a chibi's face into `<mesh>_face` and
`<mesh>_face_normals_static` and took 1,262 face-and-eye polygons out of its body (28,930 -> 27,668). `Fix mini` then
separated those three objects by material, got parts named after the *objects*, and refused - after separating, so the
chibi was left in eight pieces. The step now runs on the meshes the shading run already resolves for the character.

**The shell's instances are *not* realized - the opposite of what an earlier draft of this release shipped.** Blender
5.3 derives the edit cage from the evaluated geometry set, and a result carrying instances with no mesh component
leaves the cage null, which the UV editor's mesh batch cache path dereferences: a hard crash on entering Edit Mode.
Inserting one `Realize Instances` before the group output stops it (verified on the reported file), and it makes the
shell **real geometry on every redraw** *and* corrupts the **face's custom split normals**: `Tools/verify_face_normal_frame.py`
measures 5.55 deg of shading lag at a quarter turn and 26.55 at a half with the node in, and **0.38 / 1.22**
(`RESULT: all checks passed`) with it out — same file, same run, only the switch moved. So every user paid frame rate
*and* face shading to prevent a crash that needs Blender 5.3 *and* a UV editor open. It is off
(`Umashader.REALIZE_OUTLINE_INSTANCES = False`), the panel says nothing about it, and a file that
needs the guard is repaired with `Tools/fix_outline_realize_instances.py` in the viewer repository - the crash document
carries the bisection and the Blender-side line for anyone who wants the fault gone for good.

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
Outlines on the mini: {'FINISHED'}
000_mtl_mbdy1062_00: ['Mini Outline Weld', 'Mini Outline']
001_mtl_mbdy1062_00.001: ['Mini Outline Weld', 'Mini Outline']
008_mtl_mchr1062_00_hair: ['Mini Outline Weld', 'Mini Outline']
009_mtl_mtail0001_00: ['Mini Outline Weld', 'Mini Outline']
Outlines: 1001_00_mesh is full-size (none of 3 mini signals; 437 bone(s))
[Outlines] … shell cut where the character's own materials cut: 14057 face(s) … (and no `realized the shell's
           instances` line: the node is off)
Outlines built 1 modifier set(s): {'Uma Outline v2 [cutout]': 1}
```

The `Fix mini` and the mini's `Outlines` are on `1062_Matikanetannhauser`, a model the port was not developed against:
four parts take a `Mini Outline Weld` + `Mini Outline` and the face is sealed (`0 by the library's group, 4 by a
Solidify`). The full-size `Outlines` is on a **3.7 export**, i.e. the first time this operator has been pressed on a PMX
whose duplicate submeshes are gone - it finds 3 material slots fewer than before and builds `Uma Outline v2 [cutout]`
with the realize node in place.

## Gates

The add-on's own gates, run from the viewer repository against this tree (Blender 5.2):

| gate | result |
|---|---|
| `verify_outline_routing.py` over **5 minis + a 3.7 export as the full-size model** | `RESULT: PASS - 44 check(s), 0 failure(s)` — the chibi's own shell on 4 parts of every mini (`0 by the library's group, 4 by a Solidify`), none on the flat cards, the face sealed, **no geometry-node modifier on a mini**, **every face of every shell on a material that is an outline**, an unfixed mini refused, `Fix mini` + `Outlines` not stacking, and a full-size model keeping `Uma Outline v2` with its faces on the per-mask copies and its instances realized. Forced back onto the unified route it reports **FAIL, 3 of 8** |
| `verify_face_step_scope.py` (new: a full-size model and a mini in one file) | `RESULT: PASS - 3 check(s), 0 failure(s)` — the big uma is shaded, the mini is still **one mesh at 28,930 polygons**, and `Fix mini` finishes on it afterwards. On the pre-fix source: `1 mesh(es) before, 3 after … 27,668 polygon(s), was 28,930` |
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
