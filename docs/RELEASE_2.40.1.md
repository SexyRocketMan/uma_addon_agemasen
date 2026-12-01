# UMA Addon 2.40.1 — the Fix mini deletion, and the library `Uma Outline v2` ships

A patch release with three changes in it, none of which 2.40.0 carries: the `Fix mini` operator no longer
decides which vertices to delete by a hardcoded index list, the shipped library builds the outline
mechanisms itself with `Uma Outline v2` as the group the manifest names, and the Shading panel no longer
writes ID properties from its draw.

| | |
|---|---|
| file | `uma_addon-2.40.1.zip` (6.7 MB, 7,026,155 bytes) |
| sha256 | `0F9008BE2602DD22F5766D84E056CAA89694B51AF35E9682FE77E7F4454E2231` |
| Blender | 5.2 floor, unchanged: the shipped libraries are saved by 5.2.44 |
| reports as | 2.40.1 (`bl_info` version `(2, 40, 1)`), **63** `uma.*` operators |

## What is in it

* **`Fix mini` finds the eye rings by their place in the face0 atlas and the mouth residue by its island**,
  instead of fifty hardcoded vertex indices. An index belongs to the file rather than to the model: on a
  re-ordered export the old list landed on 5 of the 50 rings, deleting 45 vertices that were not rings and
  leaving 45 rings over the eyes. Measured with the viewer repository's `Tools/verify_mini_uma.py`: 62
  checks green over 15 mini exports, and against the pre-fix source all 62 red. `docs/MINI_UMA.md` has the
  layouts, the fleet and the fragility list.
* **The shipped `Umashaders.blend` builds both outline mechanisms**, and the manifest's `outline.group`
  names `Uma Outline v2` — 9 nodes and 8 sockets where the census of the old group read 65 and 17. It is
  the same shell: identical evaluated vertex positions and per-face materials on two exports from different
  ends of the range, and **0 differing pixels** in a three-framing render against the 65-node group it
  replaced (viewer repository, `docs/STATIC_OUTLINE_GROUP.md`).
* **The Shading panel seeds its settings from the operators rather than writing them while drawing** —
  Blender 5.3 refuses the write, and a panel that repairs itself mid-draw is a panel that raises.

## How it was built and tested

```powershell
# stage the extension root without docs/, .git, *.blend1 / *.blend.bak and __pycache__, then
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir <staged> --output-dir <BuildDev>
```

The staged root was 68 files / 7.7 MB, and the archive carries the extension entry, `blender_manifest.toml`,
the licence, the README, `THIRD_PARTY.md` and the three shader libraries. `docs/` is left out on purpose.

`blender --command extension validate uma_addon-2.40.1.zip` → `Success parsing TOML`.

**Install-tested from the archive, not the working tree**, in an empty profile: `BLENDER_USER_RESOURCES`
pointed at a fresh folder whose `extensions/user_default/uma_addon` is the unzipped archive, with only
`mmd_tools` beside it. The layout matters and cost a run to find — under `BLENDER_USER_RESOURCES` the
extensions live at `<resources>/extensions/<repo>`, with **no Blender-version directory** in between.

```
REPORTS version (2, 40, 1), floor (5, 2, 0)
OPERATORS 63 uma.*
IMPORTED 1 mesh(es): ['1038_26_mesh']
Uma Outline v2 [cutout]: the library builds both mechanisms, so the group is copied and nothing is injected
SHADE on '1038_26_mesh' -> {'FINISHED'}
SHELL wears 'Uma Outline v2 [cutout]'
MATERIALS 46, of them copies tagged 37
```

Which is the point of the test: the **archive** shades a real export, resolves `Uma Outline v2` out of the
library it carries, and binds the cutout. A first attempt shaded the startup `Cube` instead and reported
`Uma Outline v2 [uncut]` — the cube is not a uma, the log says so ("Cube has no material that says where its
surface is cut"), and `[uncut]` is what a shell looks like when there is nothing to cut. Worth knowing
before reading that tag as a defect.

Gates run for this build, from the viewer repository under Blender 5.2 (each with `--selftest`, which is
the synthetic half — the model- and fixture-backed halves are below):

| gate | result |
|---|---|
| `verify_shader_library.py` | `RESULT: PASS - 6 check(s), 0 failure(s)` |
| `verify_outline_library.py` | `RESULT: PASS - 4 check(s), 0 failure(s)` — the group it resolves is `Uma Outline v2` |
| `verify_shared_materials.py` | `RESULT: PASS - 8 check(s), 0 failure(s)` |
| `verify_mini_uma.py` | 14 judgements, each rejecting the case it was given |

**Not run for this build**, because each needs a model fixture this pass did not set up:
`verify_outline_cutout`, `verify_outline_aov`, `verify_outline_direction`, `verify_outline_width`,
`verify_face_rig`, `verify_skirt_master_plain`, `verify_rig_plain_bones`, `verify_physics_panel`,
`verify_export_matrix`. They passed on 2.40.0 and nothing in this release touches their subjects except
the library group swap, which is the A/B above — but they are unrun, and this line is here so the next
reader knows which half of the list is a claim.

## What to test, by name

1. **`Fix mini` on a mini export** — any model with a `_face0` part. The eyes should open, the cheeks and
   chin should still be there, and the console should print
   `Fix mini: deleted 50 eye-ring vertices of 50 named and 0 mouth-residue vertices from 1 face material(s)`.
   A count below 50 is a layout the ring table does not cover and it says so instead of deleting.
2. **`Shading + Outlines` on a character** — the outline should look exactly as it did in 2.40.0, because
   it is the same shell measured two ways. If it looks different, that is the bug this release is sure
   about.
3. **Blender 5.3, the Shading panel** — it should draw without an ID-property error, twice in a row.

## Known, unchanged from 2.40.0

* The face reads lighter in Blender than in the viewer on the `Alpha*` parts (the lace veil): the surface
  tone, not the outline.
* A model exported without `--outline-normals` gets a thinner outline that breaks at hard edges. The panel
  says so; re-export fixes it.
* A second face0 layout (570 vertices, an extra 38-vertex island inside the `face0` material) is described
  in the bug report and was not reproduced here; the residue rule handles it by construction, and
  `docs/MINI_UMA.md` says what is measured and what is not.
* `Blender 5.3` crashes on Edit Mode with the outline group on a shaded character. Not this add-on's bug
  and not fixed here: `docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md` has the bisection, the one-node repair
  the viewer's `Tools/fix_outline_realize_instances.py` applies, and the guard Blender itself needs.
