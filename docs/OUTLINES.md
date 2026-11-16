# Uma Outlines: why the model looked inside out, and what the addon does about it

## The symptom

With the `Uma Outlines` geometry-nodes modifier applied, a model exported by the Agemasen fork rendered
inside out: the shading landed on the faces pointing away from the camera and the whole surface came out
washed out white. Without the modifier it looked right, which is why an earlier build of this fork switched
outlines off and removed them. Restoring the modifier is the default again.

The modifier itself was never the problem.

## What the node group actually does

Read out of the shipped `Umashaders.blend` (71 nodes):

```
Named Attribute ("UV3", FLOAT_VECTOR)
  -> Separate Color.001.Green
     -> Math.006            (multiply)
     -> Combine XYZ.001     (g, g, g)
     -> Vector Math.005     (normalize(Position - Camera.Location) * g)
        -> Vector Math.008  (add)
           -> Set Position.001.Offset
              -> Set Material   (Outline Material)
              -> Flip Faces     (inverted shell)
                 -> Join Geometry (with the original mesh)
```

So the shell is expanded along the **view direction**, scaled by the *green* channel of a per-corner
float-vector attribute named `UV3`. That attribute is meant to be the **outline normal set**: the game generates the
outline by expanding an inverted model along normals, and because normals tuned for the outline spoil the
shading, the adjusted normals are moved into a spare UV set of the base model so each pass has the normals it
wants (Cygames' character talk, quoted in `docs/GAME_SHADING_RESEARCH.md` §3).

**That set is not in any export this project produces, and never was.** The third spare UV of a pmx written by
UmaViewer - the original one and this fork, whose exporter is identical in this respect - holds the **vertex
colour**, packed `(r, g, b, a)`; `additional_uv[2].z` is the colour's blue, verified vertex by vertex against the
game's own arrays (119 of 120 distinct tuples agree, `GAME_DATA_VS_VIEWER.md` §8). Measured on a real export
(Rice Shower, 1030), no UV layer is *signed*: `UVMap` 0…1, `UV1`/`UV2` 18.7% non-zero with y in 0…1, `UV3` (the
colour) 22.4% - where an outline normal set is a direction, centred on 0 and non-zero nearly everywhere. So the
group reads a colour mask as if it were a normal set, its green is mostly zero, and the shell expands only where
that mask happens to be bright; over the rest it lands on the surface and the model renders as its own backfaces -
the inside-out look, with `Outline Material` unset on top of it so the shell draws the character's own shading
rather than a dark line.

**Measured, not assumed: the game's mesh has no such channel either.** `UMA_MESH_PROBE=1` (a probe in the exporter,
`ModelExporter.ProbeMeshChannels`) dumps every `mesh.uvN` the exporter reads. On character 1030 (Rice Shower), all
five renderers - `M_Body` 7009 vertices, `M_Face`, `M_Hair`, `M_Mayu`, `M_Tail` - carry **`uv`, `uv2`, `uv3` and
nothing above `uv3`**: `uv4`…`uv8` are absent on every one. What the two spare sets hold is not a normal set either:
`M_Body`'s `uv2` is 0.0% non-zero with x in 0…0.25 and `uv3` is identically zero, `M_Face`'s two are 3.0% non-zero
with values under 0.02, the rest have no spare set at all. So there is nothing to export: the outline normal set is
not in the shipped runtime mesh, and no exporter change can conjure it.

**What the data does say, and it is enough to do the outline properly**: every material carries its own outline
width, in the pmx edge (`MMDMaterial.edge_weight`) and again in the material comment (`outline_width=`):

| material | edge weight | `outline_width=` |
|---|---|---|
| body, face, hair, tail | 0.325 | 0.325 |
| eyebrows | **1.0** | 1 (three times the body) |
| eye | 0.4 | (no token) |
| cheek, manga decals, tears | **0.0** | (none) |

That is the game's own answer to "should this part have an outline": the transparent parts carry **width 0**. This
add-on writes one uniform 0.25 instead, which is why a see-through part still gets a shell, why the eyebrows get the
body's width, and why the whole thing leans on the camera for its size. Reading `edge_weight` per material into the
per-corner width attribute the group already uses - 0 where the material says 0 - reproduces the game's own
decisions from data that is already in every export, with no exporter change at all.

## Was the original add-on more robust? Checked against its own repository

The question this document is answering, and the answer is no - it is **simpler**, and it was run on a Blender where
the group still worked. Checked directly against `XiaoVonline/Blender-Uma-Addon` rather than from memory
(commit `8f526ac`, 2026-02-22, the last one before this fork's own work begins):

**Its whole outline mechanism** - nine lines, and nothing else:

```python
# 为选中模型加上 Uma Outlines 几何节点
if "Uma Outlines" not in obj.modifiers:
    if "Uma Outlines" not in bpy.data.node_groups:
        with bpy.data.libraries.load(blend_file, link=False) as (data_from, data_to):
            if "Uma Outlines" in data_from.node_groups:
                data_to.node_groups.append("Uma Outlines")
    node_group = bpy.data.node_groups.get("Uma Outlines")
    if node_group:
        geom_mod = obj.modifiers.new(name="Uma Outlines", type='NODES')
        geom_mod.node_group = node_group
geom_mod = obj.modifiers.get("Uma Outlines")
if "Input_15" in geom_mod:
    geom_mod["Input_15"] = 0.1
```

**The group is the same file this add-on ships.** Read out of that commit's `Umashaders.blend`: `Uma Outlines` is
**71 nodes / 85 links** with the same twelve interface inputs (`Geometry`, `Thickness`, `Camera`, `Depth Offset`,
`Outline Material`, `Enable Distance Scaling`, `Enable Distance Clamp`, `Min Distance Size`, `Max Distance Size`,
`Only Depth Offset`, `Face`, `Value`) and the same `Named Attribute` reading **`UV3` as `FLOAT_VECTOR`**. Its stamp
is **Blender 3.6.14**. So the "legacy mechanism" is not a different mechanism: it is this graph, plus a modifier, on
Blender 3.6 - where nobody had yet found that the channel behind `UV3` is a colour.

**What is ours, and why**, in the order it happened (all of it in 2026-09-17, the 4.x port):

| commit | what it added | the failure it answered |
|---|---|---|
| `2131221` | node-group modifier inputs written through the new API | Blender 4.0 moved them off the ID property |
| `a8588b0` | the exported uma material settings, not the add-on's defaults | the shader ignored what the exporter wrote |
| `fe7ef63` | the sun the shader reads, **and the camera the outlines need** | the group's direction term measured from the object's origin instead of the view ray |
| `de156fe` | outlines **opt-in**, default off; an existing modifier removed with a message | on 4.2+ the group alone made a freshly shaded model render washed-out white - *with* or without a camera, and with the sun turned 180° - i.e. the group, not the wiring |
| 2.3x | "Contain the outline": camera, a neutral width attribute, the shipped outline material | the group reads a colour mask as a normal set, so it expands over 24% of the mesh and lands on the rest |

So the honest reading: the original add-on did not have a more robust outline; it had **fewer moving parts, the same
graph, and a Blender version the graph was written for**. Everything this fork added is a response to a measured
failure - but every one of those failures is downstream of the same root cause, which is that the `UV3` normal set
**is not in the export**. Fix the export (write the game's spare UV channel as a fourth spare UV and point the group
at it) and the camera, width and material work become optional refinements rather than the thing holding the
outline together.

## What the addon does now

`operators/Umashader.py` is **upstream's operator**, kept as it ships. The owner asked for exactly that after
an earlier rebuild of this tree carried the fork's own shader work (export-comment parameter parsing, the
game-face shading path, a width attribute for the outline and an automatic outline material) - that version
looked different from the original, so it was reverted. Two things are not upstream's: the version-safe write
of the outline modifier's depth offset, and one optional property, both below. Neither changes what the
operator does unless the property is switched on.

* the `Uma Outlines` modifier is added unconditionally, exactly as upstream adds it;
* the only input it writes is `Depth Offset` (`Input_15`, 0.1). Upstream does `geom_mod["Input_15"] = 0.1`,
  which is an ID property on the modifier; Blender 5.2 no longer stores node-group modifier inputs there, so
  that one write goes through `set_modifier_input()`, which uses `modifier.properties.inputs` on 5.2 and the
  ID property on 4.2 through 5.1. Verified: 0.1 lands on both routes;
* by default it sets nothing else, which is upstream's behaviour and what the measurements below describe.

### The "Contain the outline" setting

The Processing Model panel has a **"Contain the outline"** checkbox, **on by default**, and Shading reads it
when it runs. It is a scene setting rather than a property of the operator on purpose: an operator property
has nowhere to appear until the operator has run at least once (F9, Adjust Last Operation), so the first
version of this toggle existed but could not be found in the UI.

Unticked, Shading is upstream's behaviour exactly. Ticked, it does three things and prints each one:

1. **Points the outline at the scene camera** (`Camera`, the socket next to `Depth Offset`). The group's
   direction term is `normalize(Position - Object Info.Location)`, and that `Object Info` node is wired to
   the camera input. Left unset, geometry nodes falls back to the object itself, so the term measures from the
   model's own origin instead of from the camera - a radial offset rather than a view-ray one. Setting the
   camera field in the modifier by hand does the same thing; this does it for you. (Measured: the shell's
   bounding box barely changes either way - 0.08% of the model's height with the toggle off, 0.16% with it on
   - so this is about *where* the shell sits and what it covers, not about it being geometrically larger.)
2. **Gives the shell a width channel it can use.** When `UV3`'s green channel is zero over most of the mesh
   (the packing above), a neutral width of 0.25 is written to `UMA_OutlineWidth` and the group's
   `Named Attribute` node is pointed at it, leaving `UV3` alone. When the export *does* carry a usable set,
   the group is pointed back at `UV3` and nothing is written.
3. **Gives the shell the shipped `Uma Outline Material`**, so a shell that ends up on the model reads as a
   line rather than as the character's shading flipped.

It is a containment, not a correction: it stops the outline from covering the model, but it does not produce
the game's outline, which needs the real normal set at export.

## What the export decides

`.tools/inspect_exports.py <dir or pmx...>` reports this for any export, which is how the table below was
taken from eleven models in `Desktop\testing_agemasen`:

| export | extra UV layers | `UV3` green non-zero | morphs | material comments |
|---|---|---|---|---|
| `1001_Special Week` | `UVMap, UV1, UV2, UV3, _UV3` | 24% | 192, unified | none |
| `special_week_*` v2, v4 | same | 24% | 192, unified | 8 of 8, `uma1 toon_step=…` |
| `special_week_*` v5 - v9 | `UVMap, UV1, UV2, UV3, _UV2, _UV3` | 24% | 192, unified | 8 of 8, `uma1 toon_step=…` |
| `special_week_*` v3 | `UVMap, UV1, UV2, UV3, _UV3` | 24% | 196, unified | none |
| `matikanefukukitaru_…` (older) | `UVMap, UV1, UV2, UV3, _UV2, _UV3` | **0%** | none | 10 of 10, `uma1 outline_width=2 outline=…` |

Three things follow.

* **`UV3` is not an outline normal set in these exports.** Its green channel - the one the Uma Outlines group
  scales its direction offset by - is non-zero on only 24% of corners (mean 0.075), and it looks the same in
  every one of the eleven, so the export iterations did not change it. A stock UmaViewer export puts the real
  outline normal set there. This is the mechanism behind the outline behaving differently with these models,
  and it is why the containment toggle exists.
* **The shader parameters ride in the per-material PMX comments**, not in the model comment:
  `uma1 toon_step=0.4 toon_feather=0.001 specular=1,0.905,0.59,1 env_rate=0.4 rim_step=0.15 …`, and
  `outline_width=` in the older model. Upstream's Shading operator ignores those comments entirely; the fork's
  earlier shader read them to apply the game's own settings (including `outline_width` as the outline
  thickness). That work is reverted, so today the comments are informational only.
* **Two of the eleven carry no comments at all** (`1001_Special Week`, v3 - and v3 is a re-export of a model
  the add-on had already processed, to judge by its `Eye_R(R)` control morphs). Anything that reads those
  comments would silently do nothing on them.

So yes: these exports do change how the shader and the outlines behave, through the extra UV channels and the
material comments. The exporter is where that gets decided - writing the real outline normal set into that
channel is still the fix for a proper outline (see `docs/GAME_SHADING_RESEARCH.md` §3).

## Comparing the versions

`.tools/compare-outlines.ps1` renders the same model with and without that toggle on every installed Blender
and assembles the panels into one labelled strip per mode. Each panel has its Blender version and mode burned
into the picture, so the strip explains itself.

```powershell
pwsh -File .tools/compare-outlines.ps1 -Model "C:\path\to\model.pmx"
```

It builds the package from the tree, gives every Blender a scratch profile with the package and mmd_tools
staged, renders, and prints the same numbers quoted here. `-Resolution`, `-Samples`, `-Yaw` (turn the model
to see the silhouette), `-ExtraBlenders` (a portable copy) and `-SkipContained` are available. The two pieces
can also be run on their own: `.tools/render_outline_compare.py` renders one panel, and
`.tools/build_comparison_strip.py` lays panels side by side.

Everything under `.tools/` is excluded from the built package automatically - Blender's `extension build`
skips dot-prefixed files and directories, which is also how `.git` stays out. (`paths_exclude_patterns` in a
`[build]` manifest section is not honoured by 5.2; tested.)

Typical output on `1002_00.pmx`, 400 px, 25 degrees off the front:

| Blender | upstream | contained |
|---|---|---|
| 4.2.23 | 9.2% of the frame covered by the shell | 0.03% |
| 4.5.14 | 9.2% | 0.03% |
| 5.2.0 | 0.0% | 0.03% |

The contained mode lands in the same place on all three; upstream does not - on 5.2 the shell ends up
somewhere it is not visible at all, while on 4.2/4.5 it covers the model. That difference between versions
is worth knowing before reading anything into one machine's render.

## Measurements on an Agemasen export (1002_00.pmx, 1.65 units tall)

Read from the evaluated geometry and from rendered frames, not from the node graph. These describe what
upstream's own code produces on an Agemasen export, which is why the earlier rebuild tried to change it:

| state | shell displacement | share of frame in the dark outline material |
|---|---|---|
| Outlines off | - | 0.00% (mean luminance 0.593) |
| Outlines on, export's `UV3` | 0.0013 (0.08% of height) | 7.9% - 10% |

`UV3` on that model: 76% of corners have a zero green channel, and its x channel tracks the vertex colour's
red (the packing `vertex_colour_blue()` documents). So the width the group reads is mostly zero, the shell
never leaves the surface, and what the frame shows is the shell's own material lying on the model - which is
what "the model renders inside out / washed out" looked like. Giving the shell a neutral width and its own
material removed that (0.00% coverage), but it also changed how the shading looks overall, so it is not in
this build.

For the record, a width does not by itself draw an outline either: the group's other expansion term pushes
along the view ray *away* from the camera, and its own switches do not help on this export - `Only Depth
Offset = true` deletes the shell outright, and `Enable Distance Scaling` only makes the covering worse (9.4%).

## Why the shell fills a transparent section

Reported symptom: a character whose clothes or model use transparency has those sections **filled with the
outline's colour**. The cause is that the shell is geometry. It is built from the mesh and knows nothing about
what the material draws, so a hole the material cuts is a hole the shell still covers.

The game does not have this problem because its outline is not separate geometry - it is a **second pass in
the same shader** (`VIEWER_SHADING.md`, `SHADING_HISTORY.md`): `Cull Front`, `v.vertex.xyz += v.normal *
outlineVar`, width from `v.color.r`. That pass samples the same textures and runs the same `discard`, so a
texel the material hides is a texel the outline hides too. A per-material outline width cannot reproduce this
at any setting: a width is one number per material, a mask is one value per texel.

### What the mask is, measured on `1030_00` (Rice Shower)

| step | value |
|---|---|
| material | `mtl_bdy1030_00`, shader `Gallop/3D/Chara/Toon/TSER` |
| clip | `_Cutoff = 0.5000`, `_CutoffType = 3.0000` |
| `_CutoffType` names (`Assets/Scripts/umamusume/Gallop/RenderPipeline/Enums.cs`) | `1 UnSupportButDraw`, `2 DiscardSrcTexA`, `3 DiscardSrcTexB`, `4 AlphaBlend`, `5 AlphaBlendSrcTexR` |
| which channel | the design article names control map #1 as Shadow (R), Specular (G), **Cutoff (B)**, and `*_base` is the texture bound to `_TripleMaskMap` |
| measured | `tex_bdy1030_00_base` blue: mean 0.96, **4% of texels below 0.5** - and the 0.5 mask of that channel is the dress's scalloped lace trim and hem, nothing else |
| where it takes effect | shipped `Uma Shader`: `Base Texture → Separate Color.Blue → POWER → Mix.005 → Mix Shader.Factor` against a `Transparent BSDF`. mmd_tools' own material never reads `base`, which is why the holes only appear once Shading has run |

So the transparent sections are a **cutout on the mask map's blue channel, at 0.5**. The exporter carries
neither `_Cutoff` nor `_CutoffType` into the material comment today, so a port cannot know the threshold or
the channel from the file; the shipped group happens to read the blue channel, which is the right one.

The blended case is the other half of the same enum: `AlphaBlendSrcTexR` takes the alpha from a **channel** of
a map rather than from the alpha channel. There the shell is not hidden by a hole but **seen through** the
part, and the outline has to inherit the same alpha. Ikuno Dictus' glasses are the case to measure; her
export's only textures with alpha below 0.5 are the eye manga and the tears, so the glasses must be one of the
channel-driven types.

### What follows for the outline

The outline has to be drawn by the character's **own material** - a back-face shell that keeps the material
and therefore its clip and its blend, offset along the mesh normal, width from the vertex colour's red
(`v.color.r`, the packing `vertex_colour_blue()` documents) times the part's `edge_weight`. Then a hole in the
material is a hole in the outline by construction, and no width setting has to be guessed per part. The
exporter's share of that is the clip data itself (`_Cutoff`, `_CutoffType`, and which map and channel), which
is not written today.

## The shipped group's own transparency pipe, and where the cut landed

**Status: the geometry cutout was built, measured unusable and reverted (a746c5b).** It deleted shell *faces*,
which needs a face small enough to sit inside a hole; on `1030_00`'s hem the scalloped lace is an order of
magnitude finer than the triangles (the whole hem band is a handful of long triangles), and subdividing the
shell is not wanted - these models are deliberately low-poly. Error message and screenshot in the report, and
the library is back to upstream's 64 nodes. **State of the work, and the one experiment left:**
[`HANDOVER_OUTLINE_CUTOUT.md`](HANDOVER_OUTLINE_CUTOUT.md).

**What the shipped material already provides.** `Uma Outline Material` wears `Umaviewer Outline material`,
whose nodes are:

```
UV Map → Separate XYZ.X ──▶ Math (SUBTRACT, 1.0 − u) ──▶ Math.001 (GREATER_THAN, "Transparency Threshold")
                                                            │
                          Emission(Outline Tint) ──▶ Mix Shader(input 1)   Mix Shader(input 2) ◀── Transparent BSDF
                                                            └──▶ Mix Shader.Factor
```

So the author left the transparency *source* as a UV channel - a node group cannot hold an image - and the
polarity is: **`Factor` 1 means transparent**, reached when `1 − value > Transparency Threshold`. Feeding that
socket a mask therefore reproduces the game's discard with no library change:

```
ImageView(mask) → Separate Color.Blue ─┐
                                       MAXIMUM ──▶ Math.inputs[1]     (unmarked faces read 1.0, i.e. opaque)
Attribute('uma_cutout') → 1 − mark ────┘
```

with `Transparency Threshold` = 0.5. `MAXIMUM` is the trick that keeps the per-face scoping: a face whose
material does not carry this mask stays fully drawn whatever the map says at its UVs.

**Where it stands: the wiring is written, the measurement is not yet trustworthy.** `outline_cutout_material`
/ `bind_cutout` / `apply_cutout` in `operators/Umashader.py` build the above and bind it, and the operator's
report line is correct (`shell drawn where tex_bdy1030_00_base.png is opaque: 545 face(s) marked, channel 2
above 0.50`), but no probe yet shows the shell's alpha *responding* to the threshold: with the threshold at
0.0 (everything transparent), 0.5 (holes transparent) and 1.1 (nothing transparent) the sampled pixel alpha came
back **1.00 every time**, so the fixture is drawing something that is not the shell - the geometry-nodes shell
and its material assignment cannot be distinguished by a whole-frame coverage number. The next step is a
fixture that assigns the cutout material **directly** to a plain plane (no `Uma Outlines` modifier at all) to
prove the material in isolation, and only then put it back behind the modifier.

**The dead ends, kept so they are not walked again:**

| route | measured result |
|---|---|
| `modifier.properties.inputs[id]["value"] = image` / `= material` | reports success, binds nothing (an `IDPropertyGroup`) |
| the group copy's `Mask` interface default | shadowed by the `None` a modifier stores for every input |
| the group's `Set Material` node | its `Material` input does not resolve in the evaluated result (`to_mesh` reports the slot as `None`, and the shell renders black) - drive the material through the **object's material slot + `Set Material Index`** instead |
| a `Mix Shader` wrapper (Transparent ↔ existing surface) around the material | drew nothing in every configuration, including `Factor` pinned to 1 |
| a FACE-domain `uma_cutout` attribute read by a shader node | returned 0; the mark is written on the **CORNER** domain instead |

## What is still the exporter's job

`Uma Outlines` carries a mask cutout as of the library written by `.tools/add_outline_cutout.py`: a new
`UMA Outline Cutout` group answers "is this face over a hole", and a `Delete Geometry` between `Flip Faces` and
the join removes the shell faces where the answer is yes. Four inputs on `Uma Outlines` drive it - `Mask`,
`Mask Channel` (0-3, default 2 = blue), `Mask Threshold` (default 0.5) and `Mask Cutout` (**default false**, so
a mask nobody configured cuts nothing).

Why geometry rather than a per-material width: the mask is one value per texel and a width is one number per
material, so no width setting can express a hole. Cutting the shell itself also covers the near and the far
side of the shell in one test, and keeps `Uma Outline Material` a single shared datablock.

**It is inert until the shading step binds it.** Setting `Mask Cutout` true without an image cuts the whole
shell away, which is why the flag defaults off. Two routes for the image were measured dead and one works:

| route | result |
|---|---|
| `modifier.properties.inputs[identifier]["value"] = image` | reports success, binds nothing - the entry is an `IDPropertyGroup` |
| the copy's `Mask` interface default | ignored: a modifier stores a value for every input, `None` for an image, and that `None` shadows the group default - the shell was cut away entirely (0.00% of the frame against 82.13%) |
| the `UMA Outline Cutout` **instance** inside a per-mask copy of the group | works, and is what `Tools/verify_outline_cutout.py` does |

### What Shading does with it (2.37.0)

`apply_cutout()` in `operators/Umashader.py`, called once per shaded object right after the outline modifier
exists and **before** the containment pass:

1. **Which mask.** The character is *one mesh* at shading time - body, face, hair and tail share it - so it has
   one shell, one modifier and therefore one mask. The mask is the `*_base` map of the slot drawing the most
   faces: `part_base_image()` follows the material's `Uma Shader` group back from its `Base Texture` input to
   the image node. On a dress character that is the body map, which is the map whose blue channel carries the
   hem's lace.
2. **Which faces.** Sampling the body map at the hair's UVs would cut holes in the hair wherever that map
   happens to be dark, so the scope is a **face attribute**: `uma_cutout` = 1 on the faces whose material
   carries that same image, 0 on everything else. The group ANDs it with the mask test, so an unmarked face is
   never cut whatever the mask says. This is also why it is an attribute and not a per-material decision - the
   size problem a per-material width had is solved by making the decision per texel *and* per face.
3. **The binding.** A copy of the group named `Uma Outlines [<map>]`, reused by name so a second Shading run
   does not stack copies (measured: taking the modifier's current group as the template nested the name one
   level per run, `Uma Outlines [map] [map] [map]`), with the mask set on its cutout instance; `Mask Channel`
   2 and `Mask Threshold` 0.5 are written as modifier values, and `Mask Cutout` is switched on.
4. **The containment pass is told to leave the cutout alone.** `point_outline_group_at()` repoints every
   `INPUT_ATTRIBUTE` node in the group at the outline's width attribute, which would have made the cut read
   `UV3.x`; nodes named `UMA_Cutout*` are skipped, and the cutout runs first so the order cannot matter.

The gate covers both halves: the library checks above plus four wiring checks run against the operator's own
functions - the copy is bound, the mask sits on the instance, only the faces carrying that image are marked,
a second run reuses the copy, and the wired frame measures 80.79% against 82.13% with the cut switched off.

### What it does not fix

* **A second mask per character.** Hair and face carry their own `*_base` maps, and they are not cut; only the
  map drawing the most faces is. An atlas (each face's UVs offset into its own map's quadrant by material
  index) is the way to widen it, and it is not built.
* **Blended parts** (a pair of glasses): the shell is *seen through* the lens rather than cut away, so this
  mechanism does not apply - the outline has to inherit the same alpha instead.
* **A rough edge.** The cut is a geometry deletion at face resolution, so a lace pattern finer than the mesh's
  faces comes out jagged. That is the trade for a real hole rather than a dithered one.

The gate that holds the library half is `Tools/verify_outline_cutout.py` in the viewer checkout: it renders a
plane whose UVs cover the mask with only the shell visible, and asks that the covered area drop by the mask's
share. On `tex_bdy1030_00_base` channel 2 (3.6% of texels below 0.5) the shell's coverage goes 82.13% ->
78.92%, a 3.21 point drop, with 96.1% of the shell kept. Against the pre-change library the same run reports
the missing sockets and fails, so the check can go red. `--selftest` proves the instrument both ways with
synthetic masks - all-white cuts nothing, all-black empties the frame, all-black with the cut off covers it,
and an unmarked face is never cut.

## What is still the exporter's job

A real, visible outline needs the outline normal set in that channel, which is what the game does and what
UmaViewer's own exporter writes: Cygames' talk says the normals adjusted on the outline model are moved into
the base model's UV set, so each pass gets the normals it wants, and the shading normals must stay as they
are. The fix is the one already scoped in `docs/GAME_SHADING_RESEARCH.md`: write that set into the spare
extra UV channel **at export**.

## Checking it

1. Shading a model adds the `Uma Outlines` modifier and writes `Depth Offset` 0.1 into it - through
   `modifier.properties.inputs` on 5.2, through the modifier's ID properties on 4.2 to 5.1. The console says
   `could not set 'Depth Offset' ...` if neither route works, rather than raising.
2. On an Agemasen export the model renders with its flipped shell lying on top of it (about 8% - 10% of the
   frame in the shell's material). That is upstream's behaviour with these exports, left as it is by request.
3. `scene.camera` must be set: the group expands along the view direction, and without a camera it has no
   direction to work with.
