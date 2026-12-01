# UMA Addon 2.41.0 — the chibi set, the rebuilt outline group, and Spork on it

The first build from this repository's line to carry everything the two 2.40.2 builds disagreed about, and the
number that stops a report from meaning two add-ons: the original author's line shipped its own `2.40.1` and
`2.40.2` with different code, so this one moves to `2.41.0`.

| | |
|---|---|
| file | `uma_addon-2.41.0.zip` (8.3 MB staged, 7,139,541 B) |
| sha256 | `9D719EB2E78F69AE1D3F7349FEB4673D198BA033EEC9752A2F22AEB2E32AFA75` |
| Blender | 5.2 floor, unchanged |
| reports as | 2.41.0, **63** `uma.*`, and three `UMA_PT_mini_*` panels |

## What is in it

**`Fix mini` does five things, not two.** The deletion of the eye rings stays ours - by atlas place, and with the
mouth residue found by island, which the other line's u/v-only rule has no answer for. Around it, four steps come
from that line:

| step | what it does |
|---|---|
| `spliteyes` | each `_eye` object cut at its own mid-`x` into `_L` / `_R`, a material copied per side so one eye can be painted without the other |
| `addfaceselector` | the 37-node `MiniUma Face Selector` appended into every face material from `Uma_Utils.blend`, which now ships with the add-on |
| `sealfaceoutline` | a joined, welded copy of `_face0` + `_mouth` wearing only the shell material, `Armature -> Solidify -> Mask` live so the line follows the pose and its thickness dials to zero |
| `addoutline` | a `Solidify` shell on every other part, each with a **`Weld` in front of it** - a pmx stores one vertex per (position, normal, uv), so a tip forks into one prong per vertex unless it is welded first |

**Panels that draw data instead of owning it.** `UMA_PT_mini_face_material` and `UMA_PT_mini_face_data` list the
**unlinked input sockets** of whichever face-selector group a material carries, so a socket added to the classifier
appears in the UI with no code here, and a panel cannot disagree with a value it did not store. `poll` is "this
material carries the group", so neither appears where it has nothing to say. `UMA_PT_mini_outline_modifier` puts the
chibi outline's colour on the object wearing one.

**The outline group.** `Uma Outline v2` is what both manifests name - Looper and Spork - and the old 65-node
`Uma Outlines` stays in the library as the one-string-per-manifest fallback. Measured identical to it in geometry,
per-face material and rendered pixels: 0 differing at three framings on 1038/26, against a control that differs by
24,365.

**Also**: the Shading panel no longer writes ID properties from its draw (Blender 5.3 refuses it, the operators seed
them instead), and the library's outline trees are arranged.

## How it was built and tested

```powershell
# stage the extension root without docs/, .git, *.blend1 / *.blend.bak and __pycache__, then
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir <staged> --output-dir <BuildDev>
```

`--command extension validate` → `Success parsing TOML`. Install-tested **from the archive** in an empty
`BLENDER_USER_RESOURCES` profile with only mmd_tools beside it:

```
REPORTS (2, 41, 0) | 63 uma.* operators | mini panels ['UMA_PT_mini_face_data', 'UMA_PT_mini_face_material', 'UMA_PT_mini_outline_modifier']
Fix mini: deleted 50 eye-ring vertices of 50 named and 0 mouth-residue vertices from 1 face material(s)
Fix mini: split 1 eye object(s) into L/R, 1 material(s) copied per side
Fix mini: added face selector to 5 material(s)
Fix mini: sealed face outline object 005_mtl_mchr0001_00_face0_outline
Fix mini: added outline to 5 object(s) (width 0.00474)
```

That run is on a model the port was not developed against (`1062_Matikanetannhauser`, a different costume from the
one every number above came from), which is the point of doing the install test on a second file.

Gates for this build:

| gate | result |
|---|---|
| `verify_mini_uma.py`, 12 minis + a non-mini guard | **RESULT: PASS - 98 check(s), 0 failure(s)** - 98 of 98, four of them new |
| `verify_shader_library.py` | `RESULT: PASS - 6 check(s), 0 failure(s)` |
| `verify_outline_library.py` | `RESULT: PASS - 4 check(s), 0 failure(s)` |
| `verify_shared_materials.py` | `RESULT: PASS - 8 check(s), 0 failure(s)` |
| `build_static_outline_group.py --selftest` | signature `cadd522ba93b214c` twice, 65 nodes / 86 links / 17 sockets |
| `diff_outline_renders.py` | `Uma Outline v2` against the 65-node group: 0 differing pixels at three framings, control 24,365 |

**Not run**: `verify_outline_cutout`, `verify_outline_aov`, `verify_outline_direction`, `verify_outline_width`,
`verify_face_rig`, `verify_skirt_master_plain`, `verify_rig_plain_bones`, `verify_physics_panel`,
`verify_export_matrix`. They passed on 2.40.0, and nothing here touches their subjects except the library group
swap, which the A/B above covers - but they are unrun, and this line is here so the next reader knows which half of
the list is a claim.

## What to test, by name

1. **`Fix mini` on a mini** - the eyes should open, the cheeks and chin stay, the eyes should now be two objects with
   their own materials, and the chibi should come out with a dark outline on the body, hair and tail and none on the
   eyes, brows or blush. The console prints five lines; the fifth carries the width.
2. **The face panels** - select an eye object: Material tab and the object's Data tab should both show a *Mini Uma
   Face* panel with `Face Index` and `Type` rows. The eyes read `1`, the mouth `2`, the brows `3`.
3. **The outline's colour** - with an outlined part selected, the Modifiers tab carries *Mini Outline Color*.
4. **`Shading + Outlines` on a character, under both shaders** - the outline should look as it did, and the
   modifier's group should read `Uma Outline v2 [cutout]` under Looper *and* Spork.
5. **`Fix mini` twice** - the second run should refuse and say the model has already been fixed, rather than
   splitting each eye half again.

## Known

* The chibi outline is a `Solidify` shell, not the shader library's group: it does not follow the exported outline
  normal set, and its width is a fraction of the model's height rather than the game's per-vertex attribute.
* The face selector's value is a node socket, so a rebuilt classifier with renamed sockets would reset it. That is
  written down as the reason the outline's own switches stay on the modifier.
* Everything in `docs/RELEASE_2.40.1.md` under *Known* still holds: the parked race-bib colour, the layout-B
  question, and the Blender 5.3 Edit Mode crash (which `docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md` covers, with a
  one-node repair in the viewer checkout).
* **The chibi rig path** (`MMRRigChibi` and its `chibi_*` helpers) is not in this release. It is the one part of the
  other line's 2.40.2 still unported; `docs/UPSTREAM_FORK_2.40.md` has it as its own topic.
