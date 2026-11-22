# UMA Addon (Agemasen edition) 2.40.0

Development build, paired with AgemaViewer **3.6-dev.3**. Not a release.

| | |
|---|---|
| file | `uma_addon-2.40.0.zip` (6.7 MB) |
| sha256 | `14D129E6313746B4A7452D5CCED3169097F28F146155047D2609434096ACEFE2` |
| installs as | `bl_ext.user_default.uma_addon`, `2.40.0` |
| Blender | 5.2 (the floor follows the shipped shader libraries, see the manifest) |
| viewer | 3.6-dev.3 - the Model info panel reads the exporter's metadata, and the outline defaults assume it |

## What changed in 2.40.0

**The Morphs panel lists one morph family at a time.** A shaded character carries around two hundred morph keys over
a handful of families, so the panel now has a family dropdown and shows only the selected family's rows:

| family | keys (1001) |
|---|---|
| Eye | 58 |
| Mouth | 56 |
| Brow | 48 |
| Ear | 32 |
| Manga | 8 |
| Tear | 4 |
| Cheek | 1 |

A morph's family is the text before its first underscore (`Brow_WaraiA_R` is a Brow morph), which holds across all
three naming schemes the exporter writes - the schemes only change what follows the family. `All` lists everything,
grouped by family with a label per group. The deploy keys are reachable through their own families rather than a
fixed list, so the panel no longer has one; the friendly labels for them are kept (`@_@ left`, `Blush`, `Static tears
left`). The two clocks that drive the animated decals (`Spin_Speed`, `Spin`, `Tear_Scroll`) stay where they were -
they are material motion, not shape keys, and that box is their only UI.

Verified from the shipped zip in an empty Blender profile: the add-on enables as 2.40.0, 63 `uma.*` operators
register, the dropdown lists all seven families, `All` draws 207 rows and `Mouth` draws 56, with the three clocks
present in both.

**The tooltips say what the control does, in two sentences.** Fifteen were rewritten and three added; no logic,
default, name or identifier changed. They had collected the development conversation: a posed-frame timing
(4.6 ms with the shell off against 10.2 ms with it on) sat in `Outline in the viewport`, `Outlines` explained what
it was before 2.39 and cited the design note behind the split, and `Outline AOV` argued about why an outline is
awkward to measure. Each now names the gain or the loss and stops. `Aim the sun at the key light` also promised a
checkbox "beside this" that was removed in 2.31.0. The three additions are the previously silent `handle` / `face`
/ `others` toggles. The same pass took the ten comments in `Umashader.py`, two in `UmaShaderControl.py` and one in
`MorphDrivers.py` that said "the first version" or quoted the request behind the code and made each state its
constraint instead; `Tools/check_comment_style.py` goes from 14 narrative errors to 0 on those five files.

The archive was **rebuilt** after the tooltip round: `14D129E6…96ACEFE2` in place of `D397D32D…43653`. The earlier
builds were never handed out, so the version number did not move.

**A model without the outline normal set no longer sends the user to an editor menu.** Both places that say it - the
Shading panel's box and `outline_direction_absence` in the console - named *Tools > Uma PMX Export > Outline normals
in a fourth UV*, which is a Unity **editor** menu and does not exist for anyone running the packaged viewer. They now
name what a user of the viewer has: the Model tab's row, or `--outline-normals`.

## What changed in 2.39.0

* **The outline's depth offset defaults to 0.** `Depth Offset` scales the library's view-ray term, which is 78% of
  the shell's movement and unrelated to the outline's direction. At 0 the shell is pushed along the direction alone,
  with the exported normal set and without it.
* **The outline thickness defaults to 0.1** (the library ships 0.35), set on the per-character group copy so the
  library's own group keeps its own value.
* **The shell reaches the face.** The face-normal step separates the face and eyes into their own object and the shell
  was built on the body alone, so the face had no outline at all - its material carries edge weight 0.325, the brows
  1.0. Both pieces are shelled now; the normal-transfer donor is skipped.
* **A Model info box** under the Shading buttons: the exporter version that made the model, whether the outline normal
  set is present, and the morph naming scheme. A model from an older export shows warning rows.
* **The outline-material duplicate is gone**: the shell's node group and its material come out of one append, so a
  character holds one fewer material (47 -> 46 on 1038/26).
* **Material sharing**, off by default: `Share identical materials` merges slots whose materials are identical, and
  `... including blended ones` extends it to the alpha-blended slots at the cost of 786 pixels of draw-order change.
  Parked until it has been used.
* **`uma_shell_slot` is remapped** when slots are merged, so the per-material cut survives a file shaded before the
  merge, and re-runs no longer rename the shell's own material or a decal.

The rigging surface is unchanged in both builds: the Pumpkin Rig toolchain, the face rig, the skirt masters and the
MMR controller are all present. Their deprecation was scoped, started and reverted - the toolchain carries fixes the
controller depends on, so it is a job of its own.

## How it was built and tested

```powershell
# stage the extension root without docs/ and without *.blend1 / *.blend.bak, then
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir <staged> --output-dir <out>
```

The archive carries the extension entry, `blender_manifest.toml`, the licence, the README and the four shader
libraries (7.4 MB of files). `docs/` is left out on purpose: most of it is a 30 MB reference PDF and measurement
images.

Install-tested in an **empty Blender profile** (`BLENDER_USER_RESOURCES` pointed at a fresh folder, only the
mmd_tools repository beside it): `blender --command extension validate` parses the manifest, the add-on enables
reporting 2.40.0, **63** `uma.*` operators register, five panels draw, `Shading + Outlines` finishes, and the Morphs
panel lists its families as above.

Gates that cover this add-on, run from the viewer repository: `verify_outline_cutout` 10, `verify_outline_aov` 5,
`verify_outline_library` 4, `verify_outline_direction` 11, `verify_outline_width` 6, `verify_shared_materials` 20
against the model, `verify_export_matrix` 7 exports, `verify_face_rig` 77, `verify_skirt_master_plain` 49,
`verify_rig_plain_bones` 6, `verify_physics_panel` 12.

## Known

* The face still reads lighter in Blender than in the viewer on the `Alpha*` parts (the lace veil): the surface tone,
  not the outline.
* A model exported without `--outline-normals` gets a thinner outline that breaks at hard edges. The panel says so;
  re-export fixes it.
* An export older than the metadata work carries no version line, no outline normal set and no material comments. It
  still shades, on fallbacks.
* The Morphs panel's sliders are plain shape-key values: a morph marked as driven (the animated tears) is still
  overwritten by its driver each frame.
