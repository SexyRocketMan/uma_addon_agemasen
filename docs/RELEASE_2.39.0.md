# UMA Addon (Agemasen edition) 2.39.0

Development build, paired with AgemaViewer **3.6-dev.3**. Not a release.

| | |
|---|---|
| file | `uma_addon-2.39.0.zip` (6.4 MB) |
| sha256 | `2C8F4C277E4D8AA9EF5E0F07E510E221498ED522CDC05975EDDD6A3720D95BDC` |
| installs as | `bl_ext.user_default.uma_addon`, `2.39.0` |
| Blender | 5.2 (the floor follows the shipped shader libraries, see the manifest) |
| viewer | 3.6-dev.3 — the Model info panel reads the exporter's metadata, and the outline defaults assume it |

## What changed since 2.38.0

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
  merge.
* **Re-runs stay clean**: the shell's own material and the per-mask copies no longer pick up a `[stock]` suffix, and a
  decal stays labelled `[decal]`.

The rigging surface is unchanged in this build: the Pumpkin Rig toolchain, the face rig, the skirt masters and the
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
reporting 2.39.0, **63** `uma.*` operators register, five panels draw, and `Shading + Outlines` on Curren Chan
1038/26 finishes with 46 materials, the shell on both pieces, the face-normal transfer in place and the Model info
rows readable.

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
