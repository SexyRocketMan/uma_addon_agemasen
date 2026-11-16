# Handover: cutting the outline shell where the character's material cuts

Where the "the transparent sections fill with the outline's colour" fix stands, what is proven, and the one
experiment left. The mechanism and every measurement behind it are in [`OUTLINES.md`](OUTLINES.md); this page is
the state of the work.

## The goal

Rice Shower's dress hem is a cutout: `mtl_bdy1030_00` carries `_CutoffType = 3` (`DiscardSrcTexB`) with
`_Cutoff = 0.5`, and the mask is the **blue channel of `tex_bdy1030_00_base`** - 3.6% of its texels sit below
0.5 and that 0.5-mask is exactly the scalloped lace trim and hem. The outline shell `Uma Outlines` builds is
geometry, so it draws straight across those texels and the hem comes out filled with the outline's colour.

The game does not have this problem because its outline is a **second pass in the same shader** and re-runs the
same `discard`. Blender cannot do that, so the shell has to be told the same thing some other way.

There are two models in `~/Desktop/transparent_uma_test`, and they test different things:

* **Rice Shower (`1030_00`)** - the dress hem. This is the cutout case.
* **Ikuno Dictus (`1063_00`)** - her glasses. That is a *blended* part, where the shell is **seen through** the
  lens rather than cut away; it is a different mechanism (the shell must inherit the alpha, or be left out) and
  is **not** what this work is about.

## What is settled

**The cut has to live in a material, not in the geometry.** Shell faces are far too big: on `1030_00` the whole
hem band is a handful of long triangles while the lace is an order of magnitude finer (edit-mode screenshot in
the report of the session that dropped it), and subdividing the shell is not acceptable - these models are
deliberately low-poly. A material test runs per fragment over the **same UVs the surface uses**, so the hole
lands in exactly the texels the surface's own shader discards, whatever the polygon count.

**The shipped material already has the pipe.** `Uma Outline Material` wears the group
`Umaviewer Outline material`, which is:

```
UV Map → Separate XYZ.X ──▶ Math (SUBTRACT: 1.0 − u) ──▶ Math.001 (GREATER_THAN, "Transparency Threshold")
                                                              │
             Emission(Outline Tint) ──▶ Mix Shader(input 1)   │   Mix Shader(input 2) ◀── Transparent BSDF
                                                              └──▶ Mix Shader.Factor
```

* `Factor = 1` means **transparent**; it is reached when `1 − value > Transparency Threshold`.
* The author left the transparency **source** as a UV channel (`u`), because a node group cannot hold an image.
  That is the socket to feed a mask into - and it means **no library change at all is needed**.

The wiring that follows from it, already written into `operators/Umashader.py`:

```
ImageView(mask, the part's *_base) → Separate Color.Blue ─┐
                                                          MAXIMUM ──▶ Math.inputs[1]   (NOT inputs[0]: that is the 1.0)
Attribute('uma_cutout', CORNER) → 1 − mark ───────────────┘
```

with `Transparency Threshold = 0.5`, and `Color Toggle` left at 1. `MAXIMUM` is what keeps the per-face scope:
a face whose material does not carry this mask reads 1.0, i.e. fully drawn, whatever the map says at its UVs.
That matters because the character is **one mesh** at shading time (body, face, hair, tail), so there is one
shell, one modifier and therefore **one mask** - sampling a body mask at the hair's UVs would punch holes in
the hair.

## What is written and what is not proven

`operators/Umashader.py` (**unverified**; committed on branch `shading/outline-cutout-wip` rather than on `shading/remove-wet-dirt`, so the shipping branch stays clean):

| function | does |
|---|---|
| `part_base_image()` / `_image_behind()` | follows a shaded material's `Uma Shader` group back from `Base Texture` to its image |
| `cutout_mask_for()` | the mask = the `*_base` map of the slot drawing the most faces; also returns `{slot: image}` |
| `mark_cutout_faces()` | writes `uma_cutout` = 1 on the faces whose material carries that image, **on the CORNER domain** |
| `outline_cutout_material()` | copies the shell's material, copies the transparency group, feeds the pipe, sets the threshold |
| `bind_cutout()` | points the modifier at a per-mask copy of `Uma Outlines` (reused by name) |
| `apply_cutout()` | the above, called from the outline block before the containment pass |

The operator's report line is correct:

```
[uma_addon] shell drawn where tex_bdy1030_00_base.png is opaque: 545 face(s) marked, channel 2 above 0.50
```

**Not proven: that the shell's alpha responds.** The pixel probe returned **alpha 1.00 at thresholds 0.0, 0.5 and
1.1** - including 0.0, where the whole shell should be transparent. So the fixture is drawing something that is
not the shell, and every number taken through it (whole-frame coverage, and the two known-UV pixels alike) is
suspect. Do not tune the wiring further until that is fixed.

## The one experiment to run next

Prove the **material alone**, with no geometry nodes in the way:

1. Fresh file, one plane with a UV map covering 0..1, no `Uma Outlines` modifier at all.
2. Append `Uma Outline Material` from
   `uma_addon/addons/uma_addon/operators/shaders/Umashaders-0.2.6.blend`, assign it to the plane.
3. Feed the pipe by hand with a **constant** instead of a mask first: `Math.inputs[1].default_value = 0.25`
   (a stand-in for "hole") and `= 1.0` ("opaque"), with `Transparency Threshold = 0.5`.
4. Render 64x64, `film_transparent = True`, and read the **alpha of the centre pixel**.
   Expect **0.00 for 0.25** and **1.00 for 1.0**. If that holds, the pipe is understood and the material is
   fine; everything else after that is plumbing.
5. Then the mask: `ImageView(tex_bdy1030_00_base)` → `Separate Color.Blue` → `Math.inputs[1]`, and check that a
   pixel whose UV sits on lace reads 0 while one on the bodice reads 1. The mask's own statistics for picking
   sample points: 3.6% of texels below 0.5, blue channel, mean 0.965.
6. Only then bring `Uma Outlines` back: assign the cutout material through the **object's material slot** plus a
   `Set Material Index` node in the group copy (see the dead routes), and re-check the same two UVs.

## Routes already measured dead - do not repeat these

Full table in [`OUTLINES.md`](OUTLINES.md). The short version:

* `modifier.properties.inputs[identifier]["value"] = <datablock>` - reports success and binds **nothing**
  (the entry is an `IDPropertyGroup`). This kills every attempt to set the mask, the camera or the material
  from Python on the modifier.
* The group copy's own socket default for the image - shadowed by the `None` a modifier stores for every input.
* The group's **`Set Material` node does not resolve its material** in the evaluated result: `to_mesh` reports
  that slot as `None` and the shell renders **black**. Nothing done to a material copy can be observed through
  that path. Drive the material with the object's slot + `Set Material Index` instead.
* A `Mix Shader` wrapper (Transparent ↔ the material's own surface) around the whole material drew nothing in
  every configuration, including `Factor` pinned to 1.
* A **FACE**-domain `uma_cutout` attribute reads as 0 in a shader; write it on **CORNER**.
* The earlier geometry cut (library patch + `UMA Outline Cutout` + `Delete Geometry`) is reverted in `a746c5b`;
  the shipped library is upstream's 64-node group again.

## Repo state

Add-on (`~/Documents/dev/uma_addon_agemasen`), branch `shading/remove-wet-dirt`:

| commit | what |
|---|---|
| `10630f5` | the transparent sections are a cutout on the base map's blue channel (the measurement) |
| `5347fc2` | geometry cutout in the library *(superseded)* |
| `978850e` | shading binds the geometry cutout, 2.37.0 *(superseded)* |
| `a746c5b` | **drop the geometry cutout** - library back to upstream |
| `08321e6` | record where the cut actually has to live, and what was measured dead |

* `uma_addon/addons/uma_addon/operators/Umashader.py` - the material route, **uncommitted**; also preserved on
  branch `shading/outline-cutout-wip`.
* `blender_manifest.toml` says **2.37.0**, which was bumped for the superseded geometry cutout. Lower it or keep
  it for this work, but do not ship 2.37.0 reporting a feature it does not have.

Viewer (`~/Documents/dev/UmaViewer-PMX-Export-Patch`), branch `shading/remove-wet-dirt`:

* `Tools/verify_outline_cutout.py` (`f665e73`, `a0bf244`) tests the **geometry** route and is therefore **red**
  against the current add-on tree. It needs rewriting around the material measurement above; its
  `docs/REGRESSIONS.md` row needs the same edit. Treat a red run as expected until then.
* `Tools/verify_shader_library.py` passes 6/6 against the reverted library.

## Still open, beyond the plumbing

* **The exporter does not carry the clip.** `_Cutoff` and `_CutoffType` are in the game's material but not in
  the PMX comment, so the channel (blue) and the threshold (0.5) are constants in the add-on's code
  (`CUTOUT_CHANNEL`, `CUTOUT_THRESHOLD`). Exporting them is a separate, small change on the viewer side.
* **One mask per character.** Hair and face carry their own `*_base` maps and are not cut at all. The widening
  path is an atlas (up to four masks in one image, each face's UVs offset into its own quadrant by material
  index) - the mask lookup is already per-face via `uma_cutout`, so it has somewhere to hang.
* **Blended parts** (Ikuno's glasses): the shell is seen *through* the lens rather than cut away. Either the
  shell inherits the same alpha or it is left out for that material - a different decision from this one.
* **Roughness, if it ever comes back**: a material cut is per fragment, so a texture's own resolution is the
  limit, not the mesh's. That was the whole point of moving off geometry.

## Verifying anything here

```powershell
# 5.2 headless; the add-on is installed as a junction to this checkout
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --factory-startup `
  --python <script.py> -- <args>

# the gates that exist today
cd ..\UmaViewer-PMX-Export-Patch
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --factory-startup `
  --python Tools\verify_shader_library.py --        # PASS 6/6
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --factory-startup `
  --python Tools\verify_outline_cutout.py --        # red: guards the reverted geometry route
```

The add-on's operators import headless as
`bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader` once
`addon_utils.enable("bl_ext.user_default.uma_addon")` has run - that is how a probe can call
`apply_cutout()` without importing a model.


