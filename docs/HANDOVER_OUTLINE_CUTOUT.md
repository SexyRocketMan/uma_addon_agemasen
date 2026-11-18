# The outline cutout: how it ended

Rice Shower's dress hem is a cutout and the outline shell drew across it. This page was the handover for that
work; **it is finished, measured and confirmed on the real character** - the outlines now respect the transparent
sections - so what is here is the record - the mechanism and its numbers live in
[`OUTLINES.md`](OUTLINES.md), and the gate that holds it is `Tools/verify_outline_cutout.py` in the viewer
checkout.

## The goal, unchanged

`mtl_bdy1030_00` carries `_CutoffType = 3` (`DiscardSrcTexB`) with `_Cutoff = 0.5`, and the mask is the **blue
channel of `tex_bdy1030_00_base`** - the scalloped lace trim and hem. The shell `Uma Outlines` builds is
geometry, so it drew straight across those texels and the hem came out filled with the outline's colour. The game
has no such problem because its outline is a **second pass in the same shader** and re-runs the same `discard`.

`~/Desktop/transparent_uma_test` still holds both cases: **Rice Shower (`1030_00`)** is this cutout, and
**Ikuno Dictus (`1063_00`)** is her *glasses* - a **blended** part, where the shell is seen *through* the lens
rather than cut away. That second one is a different mechanism and is still not built.

## What was settled, and what the experiment answered

The cut lives in a **material**, not in the geometry (the geometry version needs shell faces smaller than the
lace and was reverted in `a746c5b`). The shipped `Uma Outline Material` already carries the pipe - a node group
cannot hold an image, so its author left the transparency source as a UV channel - and the shading step feeds
that socket instead, for **no library change at all**.

The one experiment this page used to ask for was run, and it needed a second pass to get right. It asked whether
the shell's alpha responds at all, because every earlier reading came back 1.00 at every threshold. Three
answers:

* **The material responds, and `Factor = 1` is the transparent half.** A constant pinned on the group's
  `Mix Shader.Factor` draws 82.13% of a plane at `0.0`, 79.32% (alpha 0.415) at `0.5`, and **0.00%** at `1.0` -
  in `Umashaders.blend` *and* `Umashaders-0.2.6.blend`. The earlier page had the sign of this backwards.
* **The reason the old numbers were 1.00 everywhere was the fixture, not the material.** `Uma Outline Material`
  culls backfaces and `Uma Outlines` ends in `Flip Faces`, so on a **flat plane every face points away from the
  camera and the shell draws nothing**: 0.00% of the frame, at every threshold. What a hole in a real character
  exposes is the shell's **far** side, and only a closed shape has one.
* **The shell wears the *other* library.** Both manifests name `outline.blend` as `Umashaders.blend`, whose
  `Uma Outline Material` wears a different `Umaviewer Outline material` - `Attribute('UV3') → Separate Color →
  Green → Mix Shader.Factor`, not the `Math`/`Transparency Threshold` chain this page used to describe, which
  belongs to `Umashaders-0.2.6.blend`. That chain never runs on a shaded character. The factor socket is the one
  place both graphs meet, which is where the cut goes:
  `MAXIMUM(shipped, LESS_THAN(blue, 0.5) * uma_cutout)`.

Two more findings that only showed up once the fixture was right:

* `links.new` into `Join Geometry` **adds** a link rather than replacing it, so the `Set Material Index` node
  joins the shell twice - once styled, once raw - and the raw duplicate draws over every hole. The frame read
  82.13% with the mask wired and with it cut off alike until the old link was removed.
* `Uma Outline Material`'s shipped factor in `Umashaders.blend` reads `UV3`'s **green**, and `UV3` holds the
  vertex colour - so the shell is already transparent over 78% of the mesh, and the cut is correspondingly
  small: 72 pixels of the hem band change on the real character. That term meaning what it should is a separate
  change.

Numbers, on the mask that matters: the factor capped by the cut takes a plane from 82.13% to **79.17%** (all-black
0.00%, all-white 82.13%, unmarked 82.13%); a plane's rendered alpha matches `blue >= 0.5` on **99.3%** of its
pixels; behind the real modifier on a closed shape the mean alpha is **46.46** with the faces unmarked and
**44.4-45.1** with the mask wired (1.3-2.4 points across runs, the uncut frame steady). On the imported character, **5.5%** of the dress's own corner UVs
sit on a texel below 0.5 - and 4.8% of the hair's would have, if the cut were not scoped to the faces carrying the
body map.

## Routes measured dead - do not repeat these

The full table is in [`OUTLINES.md`](OUTLINES.md). The short version:

* **Nothing measured before the fixture was fixed means anything.** The flat plane, the `1.00` at every
  threshold, and the "the shell covers 82.13% either way" readings are all one symptom: a fixture that was not
  drawing the shell. Keep the closed shape.
* `modifier.properties.inputs[identifier]["value"] = <datablock>` - reports success and binds **nothing**
  (the entry is an `IDPropertyGroup`). This kills every attempt to set the mask, the camera or the material from
  Python on the modifier.
* The group copy's own socket default for the image - shadowed by the `None` a modifier stores for every input.
* The group's **`Set Material` node does not resolve its material** in the evaluated result: `to_mesh` reports
  that slot as `None` and the shell renders black. Drive the material with the object's slot + `Set Material
  Index` instead.
* A **new** `Mix Shader` wrapper (Transparent <-> the material's own surface) around the whole material drew
  nothing in every configuration, including `Factor` pinned to 1. **This is what `b848793` committed**; it is
  gone. Capping the group's own `Mix Shader.Factor` is a different edit and is what works - and worth knowing:
  re-measured on a plane the wrapper *does* respond (82.13% all-white, 0.00% all-black), so its failure was the
  fixture or the binding, not the graph.
* A **FACE**-domain `uma_cutout` attribute reads as 0 in a shader; write it on **CORNER**.
* `links.new` into `Join Geometry` without removing the `Flip Faces` link first - joins the shell twice.
* The earlier geometry cut (library patch + `UMA Outline Cutout` + `Delete Geometry`) stays reverted in
  `a746c5b`; the shipped library is upstream's 64-node group.

## Repo state

Add-on (`~/Documents/dev/uma_addon_agemasen`), branch `shading/outline-cutout-wip`:

* `operators/Umashader.py` - `transparency_factor()`, `outline_cutout_material()`, `shell_slot()`,
  `point_shell_at_slot()`, `bind_cutout()`, `apply_cutout()`, `mark_cutout_faces()` writing CORNER, and
  `cutout_note()` / `note_datablock()` which put the phrase **`outline transparent section fix`** on the trees
  and datablocks it builds. Find it in a saved file by that phrase: a titled **frame** in
  `Uma Outlines [<map> #<slot>]` (around the slot node) and in the `Umaviewer Outline material` copy inside
  `Uma Outline Material [<map>]` (around the mask, hole test and factor cap), plus the `uma_note` property on
  both datablocks. `docs/OUTLINES.md` has the four-step "what to check if it comes back" list.
* `blender_manifest.toml` says **2.37.0**, which is now the material cutout - the version the geometry route was
  bumped for, carrying the feature that actually ships. No tag is above `v2.33.16`, so nothing was released
  under it.
* `docs/OUTLINES.md` has the mechanism and the measurements; this page is the session record.

Viewer (`~/Documents/dev/UmaViewer-PMX-Export-Patch`), branch `shading/remove-wet-dirt`:

* `Tools/verify_outline_cutout.py` is rewritten around the material measurement: eight checks, green against
  this tree and **seven red against `b848793`** - everything that asks whether the shell is bound, cut and
  labelled. The
  seventh is the instrument, and it still passes there: the old wrapper *does* respond on a plane, so the
  earlier session's "drew nothing in every configuration" was the fixture, not the wrapper. It loads
  `Umashaders.blend`, the file both manifests name as the shell's source. `--selftest` runs the instrument alone.
* `Tools/verify_shader_library.py` still passes 6/6 - the library was not touched.

## Still open, beyond this

* **The exporter does not carry the clip.** `_Cutoff` and `_CutoffType` are in the game's material but not in
  the PMX comment, so the channel (blue) and the threshold (0.5) are constants in the add-on's code
  (`CUTOUT_CHANNEL`, `CUTOUT_THRESHOLD`). Exporting them is a separate, small change on the viewer side.
* **One mask per character.** Hair and face carry their own `*_base` maps and are not cut at all. The widening
  path is an atlas (up to four masks in one image, each face's UVs offset into its own quadrant by material
  index) - the lookup is already per-face via `uma_cutout`, so it has somewhere to hang.
* **Blended parts** (Ikuno's glasses): the shell is seen *through* the lens rather than cut away. Either the
  shell inherits the same alpha or it is left out for that material - a different decision from this one.
* **The outline normal set DOES exist - in the `tangent` channel** (corrected after this page was written; the
  earlier "not in the shipped data" reading was about UV channels and was wrong). The `Outline` pass reads `TANGENT0`
  where the `Toon` pass reads `NORMAL0`, and that channel measures as a normal set (`dot(normal, tangent)` median
  1.000 on the body), not a tangent. PMX has no tangent channel and the exporter never writes it, which is the actual
  gap. `docs/OUTLINES.md` has the evidence and the sources; the earlier bullet follows for the history: every
  character shader's vertex stage reads `POSITION0`, `TEXCOORD0`, `NORMAL0`, `COLOR0` and no spare UV, and no mesh
  has one (`Tools/census_outline_data.py`). The game's outline pushes along the mesh normal with width from the
  vertex colour, and both are already in every export, so the remaining work is `Uma Outlines`' own maths - view
  ray and an attribute instead of normal and colour. `docs/OUTLINES.md` has the table.
* **The shell's own alpha is a misread.** In `Umashaders.blend` the factor is `Attribute('UV3')`'s green, and
  `UV3` holds the vertex colour, so the shell is transparent over 78% of the mesh and the cut only has
  something to do over the rest (72 pixels of the hem on the real character). The width half of the same
  misread is what "Contain the outline" already works around; the alpha half is untouched.
* **A visual pass in the viewport.** Everything above is a fixture, the mesh's own UVs, and a headless Shading
  run. The hem next to the surface's own `discard`, looked at by eye, has still not been seen.

## Verifying anything here

```powershell
# 5.2 headless; the add-on is installed as a junction to this checkout
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --factory-startup `
  --python <script.py> -- <args>

# the gates that exist today
cd ..\UmaViewer-PMX-Export-Patch
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --factory-startup `
  --python Tools\verify_outline_cutout.py --        # PASS 7/7 (--selftest for the instrument alone)
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --factory-startup `
  --python Tools\verify_shader_library.py --        # PASS 6/6
```

The add-on's operators import headless as
`bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader` once
`addon_utils.enable("bl_ext.user_default.uma_addon")` has run - that is how the gate calls `apply_cutout()`
without importing a model.





