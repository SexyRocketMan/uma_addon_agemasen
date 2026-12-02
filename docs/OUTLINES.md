# Uma Outlines: why the model looked inside out, and what the addon does about it

## The symptom

With the `Uma Outlines` geometry-nodes modifier applied, a model exported by the Agemasen fork rendered
inside out: the shading landed on the faces pointing away from the camera and the whole surface came out
washed out white. Without the modifier it looked right, which is why an earlier build of this fork switched
outlines off and removed them. Restoring the modifier is the default again.

The modifier itself was never the problem.

## What the node group actually does

> **Corrected, and worth reading before this section:** the chain below is one *term* of the group, not the group.
> The tree the modifier runs has **82 nodes and 98 links**, it **adds two offset terms** together, and every input it
> exposes is inert - measured, `Thickness` 0.35 / 2.0 / 6.0 and `Depth Offset` 0 / 1 all leave the shell's
> displacement identical to five decimals. The term below is 22% of the shell's movement; the other 78% is a
> translation along the view ray, which is why the outline looked like a shadow and only worked from one camera.
> `docs/OUTLINE_GROUP.md` is the node-by-node census, the attribution that came out of cutting its links, and the
> replacement the add-on now wires in. What follows here is still accurate about the term it describes, and about
> why the export had nothing better to give it.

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

**And the other half of that question is settled too: no outline pass can read one.** The probe above asks what the
mesh holds; the shader says what could be read from it, and the character shaders ship as compiled programs with
their input signatures intact (the source is stripped, the bytecode is not - `Tools/census_outline_data.py` in the
viewer checkout reads them). Measured over the whole shader bundle (499 shaders, 5,535 programs, 0 failures) and
over 1,041 character bundles (4,104 meshes, 0 failures):

| question | answer |
|---|---|
| what are the passes of `Gallop/3D/Chara/Toon/TSER`? | eight: `Toon`, **`Outline`**, `ShadowCaster`, `SimpleMirrorCaster`, and four projector passes. `Outline` is `cull = 1` (**front** - an inverted hull), `zTest = Equal` with a `(1, -1)` depth offset, which is the game's own version of what `Uma Outlines` fakes with geometry |
| do any shaders read a spare UV in a vertex stage? | **yes - 115 of 499 (23%), and none of them is an outline.** 74 reach `TEXCOORD1`, 41 `TEXCOORD2`, 6 `TEXCOORD3`, none further; no vertex stage anywhere declares `COLOR1`/`NORMAL1`/`TANGENT1`. The readers are effects, backgrounds, live-stage, UI, TMP, URP - and, among characters, the **eye** shaders (`ToonEye` family reads `TEXCOORD1`/`2`) and the `NolineToon`/`DitherNolineToon` `…B`/`…AB` variants (which by name are the *no line* ones) |
| what do the shaders that **have** an `Outline` pass read? | **42 shaders have one** (`Outline`, or `MiniCharaBodyOutline`), covering every Toon family. Every one declares `POSITION0`, `TEXCOORD0`, `COLOR0` and - the finding - **`TANGENT0`**, where the `Toon` pass beside them declares `NORMAL0`. **Not one declares a spare UV** |
| is that `TANGENT0` a tangent? | **no - it is the second normal set.** Measured per vertex from the game's own vertex buffer: `dot(normal, tangent)` has a median of **1.000** on `M_Body` (68.7% within 18° of the normal), **0.964** on `M_Hair`, **0.848** on `M_Face`, with `|xyz| = 1.000` and `w = 1.0`. A tangent basis is *perpendicular*; this is a direction that mostly agrees with the normal and is adjusted where the silhouette needs it. The `Outline` stage reads it, binds **no texture and no sampler** (three constant buffers only), and takes its width from `_OutlineWidth` / `_GlobalOutlineWidth` |
| what does a character mesh carry? | position `float32x3`, normal `float32x3`, **tangent `float32x4` (the outline normal set)**, colour `unorm8x4`, `uv0`/`uv1`/`uv2` `float32x2` (9 layouts over 4,104 meshes; `M_Face` has all three, `M_Body` usually `uv0`+`uv2`, heads usually `uv0` only). Nothing above `uv2` holds data: the only such channel anywhere is `uv3` on 7 `*_Billboard` meshes, constant `(1.0, 1.0)` on every vertex, byte-verified |
| does the material carry an outline map? | no. `mtl_bdy1030_00` binds `_MainTex`, `_ToonMap`, `_TripleMaskMap`, `_EnvMap`, `_OptionMaskMap` and leaves `_DirtTex`/`_EmissiveTex`/`_MaskColorTex` empty; its outline settings are floats - **`_OutlineWidth = 0.325`**, `_Cutoff = 0.5`, `_CutoffType = 3` - and no outline-direction texture among them |

**So the outline normal set does exist in the shipped data - in the `tangent` stream - and this export throws it away.**
PMX has no tangent channel, and `ModelExporter` writes three spare UVs (`mesh.uv2`, `mesh.uv3`, the vertex colour) and
never reads `mesh.tangents`; `UMA_MESH_PROBE` only ever *counted* them (`tangents n=...`), which is why years of
probing the UV channels came back empty. Every layer of the stack confirms the same slot from a different side:

* the shader: the `Outline` pass reads `TANGENT0` where the `Toon` pass reads `NORMAL0`;
* the mesh: that channel is a normal set, not a tangent (the dot products above);
* **Cygames - and the two games this rests on, which are not the same game.** The 2021 Umamusume talk (Cygames Tech
  Conference, 「ウマ娘 プリティーダービー 3DCGキャラクター事例」) says the base model keeps the shading normals and the
  outline model's *adjusted* normals are moved into the base model's **UV set**; no 2021 account in any language says
  `tangent` (`UVset` appears once in each of the three; `tangent` zero times). The step that ends in the tangent channel
  is documented by Cygames in detail, but in the **Unite Tokyo 2018 deck, which is about an earlier title**: UVs are not
  skinned so a UV channel cannot carry a normal at runtime, the tangent *is* skinned so it can, so the normal is
  authored into UV2/UV3 of a companion FBX and moved into `tangent` at import. "Umamusume carries its outline normals
  in the tangent channel" is therefore an **inference** - and what actually settles it for us is the measurement above,
  on the shipped mesh, not the talk;
* the rendering stack: PMX predates tangents, so a pipeline that has to hand a character to Blender needs somewhere to
  put them - a spare UV channel is the only place a pmx has.

The sourcing behind that is archived rather than remembered: `docs/CYGAMES_OUTLINE_SOURCES.md` says what each source
states, which part of the claim it supports, and which parts are inference, while `docs/references/` holds byte-exact
copies with hashes in its `manifest.json` so a future session can check it offline. It also records the negatives
honestly - there is **no public deck for the 2021 talk** (a checked negative), and the only statement that Umamusume's
own assets carry the set in `tangent` comes from community reverse engineering - which is why the measurement above
matters more than the citation.

### What the two sets look like, now that they can be looked at

Three measurements over the shipped meshes, and then what they do to a rendered outline. `Tools/inspect_outline_normals.py`
in the viewer checkout does both halves - `--check` for the numbers, `--render <dir>` to export the geometry and draw
the panels below - and it `--selftest`s its own assertions against synthetic data whose answers are known.

| mesh | median angle to the shading normal | within 5° | beyond 45° | near-perpendicular |
|---|---|---|---|---|
| `M_Body` (1030) | 0.0° | 64.2% | 22.1% | 6.0% |
| `M_Body` (1001) | 9.4° | - | 31.5% | 6.7% |
| `M_Hair` | 15.5° | 32.0% | 12.2% | 3.3% |
| `M_Face` | 32.1° | 6.2% | 32.5% | 8.9% |
| `M_Cheek`, `M_Mayu` | 0.0° | 100% | 0.0% | 0.0% |

Identical over flat surfaces, and a real tangent basis is 100% perpendicular - so the channel is a *second normal
set*, and the places it departs are the ones that need it: the angle map puts the divergence on the scalloped hem,
the ruffle edges, the fingers and the shoulders, and on the hair along the strand edges and tips (「髪の束など面が急激
に切り替わる部分」, as the talk puts it). `M_Cheek` and `M_Mayu` carry a plain copy, which is right: a part with no
outline to adjust has nothing to adjust.

![the body, coloured by the angle between the shading normals and the outline set](images/outline_normals_body_angle.png)

![the hair, the same way: blue on the strands, red along the edges and tips](images/outline_normals_hair_angle.png)

Push an inverted shell along each set - cull-front, as the `Outline` pass is - and the difference is the point of the
whole exercise. Along the shading normals the shell tears through the surface inside the silhouette (blotches over the
skirt, shoulders, legs and feet) and the rim is uneven; along the outline set it sits outside the surface and the rim
reads as a line:

| along the shading normals | along the outline normals |
|---|---|
| ![shell pushed along the shading normals](images/outline_shell_pushed_along_shading_normals.png) | ![shell pushed along the outline normals](images/outline_shell_pushed_along_outline_normals.png) |

Those panels are deliberately crude: bind pose, no skinning, no `(1, -1)` depth offset, one flat thickness. They are a
qualitative comparison, not a match of the game's line - but they answer the question this page could not answer before,
which is whether the authored set is worth carrying.
That is the reverse of what this page said before, so it is worth stating plainly: **the fix is the exporter's after
all, and the payload is the tangent.** The group needs a direction it can push along; the body's `uv2`/`uv3` are
essentially empty, so there is room to carry one.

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
and therefore its clip and its blend, offset along the *outline normal set* the game keeps in the `tangent` channel, width from the material's `_OutlineWidth`
(`v.color.r`, the packing `vertex_colour_blue()` documents) times the part's `edge_weight`. Then a hole in the
material is a hole in the outline by construction, and no width setting has to be guessed per part. The
exporter's share of that is the clip data itself (`_Cutoff`, `_CutoffType`, and which map and channel), which
is not written today.

## The shipped group's own transparency pipe, and where the cut landed

**Status: the cut lives in the material, and that is measured to work (2.37.0).** The geometry version came
first and was reverted (`a746c5b`): it deleted shell *faces*, which needs a face small enough to sit inside a
hole, and on `1030_00`'s hem the scalloped lace is an order of magnitude finer than the triangles (the whole hem
band is a handful of long triangles), while subdividing the shell is not wanted - these models are deliberately
low-poly. A material test runs per fragment over the *same* UVs the surface uses, so the hole lands in exactly
the texels the surface's own shader discards, whatever the polygon count. The library is back to upstream's 64
nodes and **no library change is needed**. What it measures, and the traps that had to be walked out of first,
are below; the session that finished it, dead ends and all, is
[`HANDOVER_OUTLINE_CUTOUT.md`](HANDOVER_OUTLINE_CUTOUT.md).

**What the shipped material already provides, and which file it is.** Two libraries ship side by side and they
carry *different* transparency graphs, so which one the shell wears matters:

* **`Umashaders.blend`** - the action library, and `outline.blend` in **both** manifests (`umashader-0.2.6.json`
  and `spork-1.0.json`). This is what the shell actually wears:
  `Attribute('UV3') → Separate Color → Green → Mix Shader.Factor`, tint on `inputs[1]`, Transparent BSDF on
  `inputs[2]`.
* **`Umashaders-0.2.6.blend`** - the shader library. Its group computes
  `UV Map → Separate XYZ.X → Math (SUBTRACT, 1 - u) → Math.001 (GREATER_THAN, "Transparency Threshold")` and
  feeds the same `Mix Shader.Factor`.

Both end in the same place with the same polarity: **`Factor = 1` is the Transparent BSDF, `0` is drawn.** So the
cut goes one level above either graph, on that one socket, and reproduces the game's discard with no library
change:

```
Mix Shader.Factor ◀── MAXIMUM ──┬── whatever the material already put there
                                └── MULTIPLY ◀── LESS_THAN(mask.blue, 0.5)
                                          ◀── Attribute('uma_cutout')
```

`LESS_THAN` is the `discard` itself, `MULTIPLY` is the per-face scope - an unmarked face forces 0 and never
reaches the factor, whatever the map says at its UVs - and `MAXIMUM` means the cut can only ever make the shell
*more* transparent, never change what it does over opaque texels.

**Where it stands: measured.** Six measurements on 5.2, each of which the earlier session got nothing usable from:

| step | measurement |
|---|---|
| the factor socket, a constant pinned on it (both libraries) | `0.0` draws 82.13% of a plane, `0.5` draws 79.32% with alpha 0.415, `1.0` draws **0.00%** - so 1 is transparent, in `Umashaders.blend` and `Umashaders-0.2.6.blend` alike |
| the cut, in isolation, on the same plane | with the mask wired the plane's coverage goes 82.13% -> **79.17%**, all-black at 0.00%, all-white back at 82.13% |
| the mask at the character's own UVs | a plane's rendered alpha matches `blue >= 0.5` on **99.3%** of its pixels; a hole reads alpha 0.000 (`uv 0.610, 0.399`, blue 0.000) and the bodice 1.000 (`uv 0.605, 0.515`, blue 1.000) |
| the scoping | with `uma_cutout` = 0 the same plane draws **82.13%** - an unmarked face is never cut |
| behind the real `Uma Outlines` modifier, on a closed shape | mean alpha 46.46 with the faces unmarked and 44.4-45.1 with the mask wired - a 1.3-2.4 point drop on a half-marked fixture, the uncut frame steady every run |
| a whole Shading run on the imported character | 17,506 face(s) marked, slot 27, and 72 pixels of the hem band change when the mark is wiped - small because the shipped factor already hides the shell over 78% of the mesh (the `UV3` green term below) |

**Two traps are the whole reason the earlier numbers were unusable, and neither is visible in the node graph:**

* **What the camera sees is the shell's _far_ side.** `Uma Outline Material` has `use_backface_culling = True`
  and `Uma Outlines` ends in `Flip Faces`, so on a closed surface the near side is culled and a hole in the
  material shows the *inside* of the shell - which is the reported symptom, the hem filled with the outline's
  colour. On a **flat** plane every face points away from the camera, so the shell draws *nothing at all*
  (measured: 0.00% of the frame), and a fixture built on one measures the wrong thing no matter what the
  threshold says. That is what the 1.00-at-every-threshold reading was: not a broken material, a flat fixture.
* **The join socket is multi-input.** `links.new(...)` on `Join Geometry` *adds* a link rather than replacing
  one, so a `Set Material Index` inserted without removing the `Flip Faces` link joins the shell **twice** - once
  styled and once raw - and the unstyled duplicate draws over every hole. The frame then reads 82.13% with the
  mask wired and with it cut off alike. The slot node has to replace that link explicitly.

One more thing the same measurement exposes, and it is **not** this change's business: what feeds the factor in
`Umashaders.blend` is `Attribute('UV3')`'s **green**, and `UV3` in an Agemasen export holds the vertex colour -
the same misread that makes the outline width wrong (above). So the shipped shell is already transparent over
78% of the mesh, and the cut only has something to do over the rest.

**The dead ends, kept so they are not walked again:**

| route | measured result |
|---|---|
| `modifier.properties.inputs[id]["value"] = image` / `= material` | reports success, binds nothing (an `IDPropertyGroup`) |
| the group copy's `Mask` interface default | shadowed by the `None` a modifier stores for every input |
| the group's `Set Material` node | its `Material` input does not resolve in the evaluated result (`to_mesh` reports the slot as `None`, and the shell renders black) - drive the material through the **object's material slot + `Set Material Index`** instead |
| a **new** `Mix Shader` wrapper (Transparent ↔ existing surface) around the material | recorded dead by the earlier session ("drew nothing in every configuration, including `Factor` pinned to 1"); re-measured on a plane against the production material it **does** respond (all-white 82.13%, all-black 0.00%), so what failed there was the fixture or the binding, not the wrapper. Still not the route taken: it wraps a material whose own `Mix Shader` already owns that decision, where capping the factor is one node and leaves the library's graph otherwise untouched |
| a FACE-domain `uma_cutout` attribute read by a shader node | returned 0; the mark is written on the **CORNER** domain instead |
| `links.new` into `Join Geometry` without removing the old link first | joins the shell **twice** - styled and raw - and the unstyled duplicate draws over every hole: 82.13% of the frame with the mask wired and with it cut off alike |
| a **flat** plane as the fixture for anything shell-shaped | the flipped shell's only side faces away from the camera and `Uma Outline Material` culls backfaces, so it draws 0.00% at every threshold - the "alpha 1.00 every time" of the earlier session, which was this and not a broken material |
| `Material.copy()` alone, wiring the nodes into the **shared** `Umaviewer Outline material` | every other material in the library would read the mask too; the group is copied with the material |
| reading the shell's material off the template's `Set Material` **node** | its `Material` socket is linked to the group's interface, so its own default is empty - `apply_cutout` falls back to the interface default, which is where the library keeps `Uma Outline Material` |

## What the shipped binary proves - and where a Blender shell cannot follow

The claim used to end at "the outline reads the tangent channel". It is now settled from the compiled program, all 43
`Outline` passes in the `shader` bundle disassembled (pass → program resolved through each pass's own
`m_PlayerSubPrograms[].m_BlobIndex`, 45/45 entries yielding exactly one DXBC):

* **Direction: the tangent, and nothing else.** Every one of the 43 Outline passes declares `POSITION0`, `TEXCOORD0`,
  **`TANGENT0`**, `COLOR0` and **never `NORMAL0`** - the normal is not merely unused, it is not in the input signature,
  so the vertex shader has no normal to displace along. A dataflow pass over the 45 programs finds `SV_Position`
  dependent on the tangent in **45/45** and on the normal in **0/45**. In `Toon/TSER`'s own Outline program that is
  three `dp3` instructions against `v2` (`dp3 r0.y, r0.xyzx, v2.xyzx` and its two siblings) - and no `rsqrt`, so the
  set's stored length is used as-is.
  *(An earlier reading of ours said the Outline vertex stage declared `NORMAL0` **and** `TANGENT0`. That was a union
  taken across a shader's passes; per pass it is tangent only. The `Toon` pass of the same shader binds `NORMAL0` to
  `v2` - the very register the Outline pass binds `TANGENT0` to - which is how the two got confused.)*
* **Width**, measured off the instructions: `_GlobalOutlineWidth × _OutlineWidth × COLOR0.x × 0.0028`, times a
  projection factor and a camera term `0.5 · _GlobalCameraFov + 0.75`.
* **The cutout is inherited, literally.** The Outline pixel stage runs the same four instructions as the surface's:
  `sample_b` on `_TripleMaskMap` (t1), `lt mask.z, _Cutoff`, `discard_nz`, `sample_b` on `_MainTex` (t0) - same slots,
  same channel, same cutoff, same mip-bias operand. Where a material gives the surface no mask map, the outline pass has
  no discard either: the inheritance is "the same maps the surface got", not an unconditional cut.
* **Corrected: the displacement is in clip space, after the MVP.** `mad o0.xy, r0.xyxx, r0.zzzz, r2.xyxx` adds it to
  the already-projected position, with clip `w` untouched, and a **separate constant** clip-space depth bias
  `(1 - COLOR0.y) · _GlobalCameraFov · _GlobalOutlineOffset · 0.01875` on `o0.z`. (Two `_IN_WATER` keyword variants are
  the exception: they add the offset to the *world* position before the MVP.) So the game's line is thrust along the
  authored normal set and then injected screen-wards, which is why it keeps a screen-ish thickness as the fov changes.

**What that means for this project.** The group we ship offsets in *object* space - `Set Position` on the mesh - so it
can match the game's **direction** and not its screen-space width: geometry nodes have no access to the projection
matrix, so the `0.5 · fov + 0.75` factor and the clip-space injection are out of reach. The direction is the part that
was wrong before (a view ray scaled by an attribute), and it is the part we now get from the exported set. Worth saying
plainly rather than chasing parity: a faithful clone of the last two terms needs a vertex shader, not a node group.

**What is still inference, and what would overturn it.** That the tangent channel is the outline normal set *by design*
- the shader proves it is the displacement direction, and the mesh measurement (median dot 1.000 against the vertex
normal) shows what it holds; neither is a Cygames statement about the slot. Which compiled variant actually runs needs
a material and a keyword state. And the single most productive check left is a runtime one: whether the vertex layout
bound at the actual draw call feeds `TANGENT0` from the tangent stream the mesh asset declares. A frame capture
showing the silhouette following the normal instead would mean the shader is reading a different stream than we think -
three `dp3` instructions and an input signature would have to be wrong, so the draw call is the place to look.
## Where the cut lands on the real character

Measured on the imported PMX (`rice_shower_ローゼスドリーム`, 24,110 faces, 27 material slots) by sampling
`tex_bdy1030_00_base`'s blue channel at the mesh's **own** loop UVs:

| material | faces | corners sitting on a texel below 0.5 |
|---|---|---|
| `mtl_bdy1030_00` (and its `.001` duplicate) | 8753 each | **5.5%** (mean blue 0.950) - the hem and the lace trim |
| `mtl_chr1030_00_hair` | 3320 | 4.8% - cut by **its own** map, not the body's |
| `mtl_chr1030_00_face` | 40 + 2092 | 0.0% / 2.5% - `cutoff_type=1` on this character, so not cut at all |
| `mtl_chr1030_00_tear` | 16 | 12.5% - a *blended* part, a different mechanism (below) |
| the whole mesh | 24,110 | 4.9% |

Reading the body map at the hair's UVs punches through 4.8% of the hair, and nothing about the map says it is being
misapplied - which is why the cut has to be scoped to the material the face belongs to. It became two mechanisms for
that reason, and the order matters: `uma_cutout` marks the **corners** of faces whose material cuts at all, so an
unmarked face forces 0 through the `MULTIPLY` and is never cut whatever the map says; and each face's shell carries
the **slot of its own material's** cutout (`uma_shell_slot`), so two materials with two masks never read each other's
texels.

### What the operator does with it

`apply_cutout()` in `operators/Umashader.py`, called once per object right after the outline modifier exists and
**before** the containment pass:

1. **Which mask, and at what threshold - per material.** `cutout_specs()` walks the object's slots and
   `material_cutout()` answers for each one. The numbers are the export's, not ours: the `cutoff_type=` and
   `cutoff=` tokens beside `triple=` say which test the game runs and at what value, and `triple=` names the mask
   file. Measured on Curren Chan 1038 costume 26: body `0.5`, its `Alpha0`/`Alpha1` sheets `0.2`, hair `0.5`, tail
   `cutoff=` with no type, face `cutoff_type=1`. A file with no tokens keeps the constant the viewer's own shader
   hardcodes (blue, 0.5), which is what the previous version assumed for every material.
2. **Which faces.** `mark_cutout_faces()` writes `uma_cutout` = 1 on the **corners** of the faces whose material
   cuts (a FACE-domain attribute reads 0 in a shader, measured), and `write_shell_slots()` writes one INT entry per
   face naming the shell material that face should wear - the plain shell's slot where it is not cut.
3. **The materials.** `outline_cutout_material()` copies the shell's material, copies the `Umaviewer Outline
   material` group inside it - the group is shared by every material in the library, so the wiring cannot go into
   the original - and caps the group's `Mix Shader.Factor` with
   `MAXIMUM(shipped, LESS_THAN(channel, cutoff) * uma_cutout)`. One copy per distinct mask and threshold, keyed by
   both in its name.
4. **The binding.** `shell_slot()` puts each cutout material on the object's own material list and `bind_cutout()`
   gives the modifier **one** copy of `Uma Outlines`, named `Uma Outlines [cutout]`, whose `Set Material Index`
   node takes its index from an `Input Named Attribute` node reading `uma_shell_slot`. That node **replaces** the
   `Flip Faces` link; leaving it in place joins the shell twice and the unstyled duplicate draws over every hole.
   One copy per character is enough because the index is a field - measured before it was built (Blender 5.3, the
   socket does not report `is_field`, but an INT `Attribute` link evaluates per face and rides through
   `Flip Faces` and a multi-input `Join Geometry`, `Tools/probe_shell_slot_field.py` in the exporter repository).
5. **The containment pass is told to leave the cutout alone.** `point_outline_group_at()` repoints every
   `INPUT_ATTRIBUTE` node in the group at the outline's width attribute, which would have made the cut read the
   width channel; nodes named `UMA_Cutout*` are skipped.

The operator reports it, per mask:

```
shell cut where the character's own materials cut: 27721 face(s) marked on the corner domain and pointed at their
own slot; tex_bdy1038_26_base.png ch2<0.20 on 4 slot(s), tex_bdy1038_26_base.png ch2<0.50 on 2 slot(s),
tex_chr1038_26_hair_base.png ch2<0.50 on 3 slot(s), tex_tail0001_00_0000_base.png ch2<0.50 on 1 slot(s)
```

### The shell does not need our shader

Reported as the thing that would matter as soon as a user stopped wearing the shader this add-on ships: does the
outline still work? The shell itself always did - the modifier, the width attribute (pmx edge weight x vertex colour)
and the exported normal set (a pmx spare UV) are all model data. The **cut** did not: it found its mask through the
shaded material's base-map node. Four routes now, in order of how little they assume, and only the second needs any
shading of ours:

| route | needs |
|---|---|
| the export's `triple=` token, naming an image already in the file | the token |
| the shaded material's base-map node or group socket (`part_base_image`) | our shading |
| an image whose name is the material's own (`material_named_image`) | a naming convention |
| **the file the token names, loaded from the model's texture folder** | the `.pmx` and its textures |

The fourth is not a nicety. Measured straight after `mmd_tools.import_model`: **15 images, not one of them a
`*_base`** - that map is named only in our comment token and by no pmx texture slot, so on an unshaded character it
is not in the file at all, only on disk beside the model, and the cut silently did nothing. It is loaded as
`Non-Color` because it is data (our own shading binds `_TripleMaskMap` that way; an sRGB load would put every
threshold on gamma-decoded values).

Measured end to end, `apply_outlines` alone on an unshaded import (`Tools/probe_outline_selfcontained.py`): the same
**27,721** marked faces and the same four rules as a full `Shading + Outlines` run.

### What it does not fix

* **A mask that is not a mask.** Curren Chan's lace veil (`mtl_chr1038_26_hair_Alpha0/_Alpha1`) is *not* cut by its
  `*_base` map: sampled per texel inside its own UV footprint, the blue channel there is **0.0% below 0.5** (mean
  0.99), so `cutoff_type=3 cutoff=0.5` cannot open it - and the material is the one that makes the ornament read as
  dark lace. The shell now draws the lace pattern where before it was a solid fill, but the surface under it is not
  opaque where the game's is, so the ornament still comes out darker than the viewer. What the game's `Alpha*` shader
  family does that `clip(base.b - 0.5)` does not is the open question, and it is a *shading* question, not an
  outline one.
* **Blended parts** (a pair of glasses): the shell is *seen through* the lens rather than cut away, so this
  mechanism does not apply - the outline has to inherit the same alpha instead.
* **The near side of the shell is culled, not cut.** `Uma Outline Material`'s backface culling is what makes the
  cut visible at all (the far side is what a hole exposes), and it is shipped behaviour. A shell that should
  cover the model rather than read as a line still needs the exporter's clip data and the game's own second
  pass, which is the section below.
* **The shipped factor is itself a misread.** In `Umashaders.blend` what feeds `Mix Shader.Factor` is
  `Attribute('UV3')`'s green, and `UV3` holds the vertex colour - so the shell is transparent over the 78% of the
  mesh whose green is 0. The cut is correct on top of that, but it is also small: 72 pixels of the hem band
  change on the real character. Making that term mean what it should is a separate change from this one.

## How to find this in a file, and what to do if it comes back

**Confirmed on the real character**: with this in place the outlines respect the transparent sections - the hem's
lace is no longer filled with the line's colour.

Everything the fix builds is labelled **`outline transparent section fix`**. Two ways to reach it:

* **In the node editor** - a **frame** with that title sits around the nodes, in both trees it touches: the
  `Uma Outlines [<map> #<slot>]` copy (the `UMA_Cutout Slot` node, between `Flip Faces` and the join) and the
  `Umaviewer Outline material` copy inside `Uma Outline Material [<map>]` (the mask, the channel, the hole test,
  the mark, and the `MAXIMUM` that caps the factor). Frames are titled, so they are the first thing seen when
  either tree is opened.
* **From Python or a search** - the phrase is also an ID property, `uma_note`, on those datablocks:
  `[m.name for m in bpy.data.materials if m.get("uma_note")]` and the same over `bpy.data.node_groups`. It
  survives a re-layout, which a frame does not.

What to check if a transparent section starts filling again, in the order that finds it fastest:

1. **Does the object still have the properties?** No `uma_note` anywhere means Shading did not run the cutout at
   all - look for `shell drawn where <map> is opaque: ...` in the console. A missing line means one of the
   early returns in `apply_cutout()` was hit, and it prints which (`no shaded material with a base map`, `has no
   transparent half to feed`, `has no Flip Faces feeding a Join Geometry`).
2. **Does the frame's node still replace the join link?** Two shells joined (styled and raw) look exactly like
   the old bug and read the same in a render - the `Set Material Index` must *replace* the `Flip Faces` link, not
   add to it.
3. **Is the mark on CORNER?** A FACE-domain `uma_cutout` reads 0 in a shader, so the cut silently does nothing.
4. **Run the gate.** `Tools/verify_outline_cutout.py` in the viewer checkout is the guard: eight checks, and the
   one to trust is `through the modifier the mask's holes are see-through`. It also asserts that the note itself
   is still there, so deleting the label is a red gate rather than a five-minute hunt.

The gate that holds this is `Tools/verify_outline_cutout.py` in the viewer checkout: it asks the **material**
whether its factor responds at all (all-white draws the plane, all-black draws nothing), then calls the shading
step's own `apply_cutout` on a two-slot sphere and measures what the shell draws. On `tex_bdy1030_00_base`
channel 2 (3.6% of its texels below 0.5) that run reports a mean alpha of 44.4-45.1 against 46.46 with the
faces unmarked - a 1.3-2.4 point drop on a half-marked fixture, the spread being the cut frame's own
antialiasing while the uncut frame lands on 46.46 every run, and the bar sits at 0.5 - and it checks the wiring's
own numbers: only the mask's faces are marked and on the CORNER domain, the slot node *replaces* the `Flip Faces`
link, the index is the slot the cutout material actually sits in, a second Shading run reuses the copy, and the
note is in place. It loads `Umashaders.blend`, the file both manifests name as the shell's source. Against the
pre-fix source (`b848793`, the wrapper and the `Set Material` binding) **seven of the eight** go red - the ones
that ask whether the shell is actually bound, cut and labelled; the instrument check on its own still passes,
because the wrapper does respond on a plane, and saying otherwise would be a gate that lies. `--selftest` proves
the instrument on its own with synthetic masks.

## What is still the exporter's job: the tangent, into a spare UV

This page has said three things about this and the last one is the measured one. **The outline normal set exists, in
the mesh's `tangent` stream, and this export drops it.** PMX has no tangent channel; `ModelExporter` fills three spare
UVs (`mesh.uv2`, `mesh.uv3`, the vertex colour) and never touches `mesh.tangents`. So the fix is the one this page
first guessed and then talked itself out of, with one correction: the payload is not a set somebody forgot to export,
it is a set already there under a name that does not say "outline".

What that means concretely, and what is left to decide:

1. **Carry it.** Write `mesh.tangents.xyz` into a spare pmx UV channel - `uv2`/`uv3` are the natural candidates on the
   body, where both are essentially empty zeros today, so nothing that reads them now loses anything. `w` is `1.0`
   on every vertex measured, so three components are enough; pmx carries four floats per additional UV if a fourth is
   ever wanted.
2. **Point the group at it.** `Uma Outlines` currently offsets along `normalize(Position - Camera.Location)` scaled by
   an attribute's green. It should offset along that channel, normalised, scaled by the material's `_OutlineWidth`
   (which the pmx edge already holds as `edge_weight`: 0.325 body, 1.0 eyebrows, 0.0 for the transparent parts).
3. **Keep the view term as a refinement, not the mechanism.** The game's outline vertex stage also reads
   `_GlobalCameraFov`, `unity_MatrixInvV` and `_GlobalOutlineOffset`, so there is a screen-space width term on top of
   the direction. That is where a constant apparent line width comes from - build it after the direction is right,
   not instead of it.

The authority for all of this, since this page used to cite a superseded note: Cygames Tech Conference 2021,
「ウマ娘 プリティーダービー 3DCGキャラクター事例」 (Cygames' programme: https://techcon.cygames.jp/2021/; the fullest
published text is GAME Watch's report, https://game.watch.impress.co.jp/docs/kikaku/1366154.html - 「面を反転し、法線の
方向に膨らませたモデルを生成することで実現している」, and the two-normal-sets passage translated in the notes above),
plus Cygames' own Unite Tokyo 2018 deck for *why the second set rides in `tangent` and not in a UV at runtime*
(https://files.speakerdeck.com/presentations/8877976575cc44059765b24d471aac6e/UniteTokyo2018_Cygames.pdf, p30-32: UVs
are not skinned, so the set is authored in UV2/UV3 and moved into `tangent` at FBX import). That deck is about an
earlier title, not Uma Musume - cite it for the technique, not the game.
## Carrying it out, and using it: the fourth spare UV and one link

The data exists (above); getting it from the game into a shaded model takes two pieces, both of them opt-in and both
of them reversible by *not* doing them.

**The exporter** (`--outline-normals`, `Config.PmxOutlineNormals`, **off by default**). With it off the pmx carries
three spare UVs and is what it always was - measured on character 1030: the same six layers arrive in Blender
(`UVMap, UV1, UV2, UV3, _UV2, _UV3`), and the file is 6,027,802 bytes. With it on, a fourth spare UV carries the
game's outline normal set, 6,221,446 bytes, and Blender shows `UV4`/`_UV4` alongside. Two details that had to be
measured rather than assumed:

* a spare UV is 2-component in Blender, so the direction rides as `UV4 = (x, y)` and `_UV4.x = z`;
* the importer flips the V of **every** spare UV it reads - the first export came back with `UV4.y` in 0..2, i.e.
  `1 - y` - so the direction is written pre-flipped, `(x, 1 - y, z, 0)`, and arrives as itself.

**The add-on** now replaces **the whole offset**, not one link. The shipped group displaces the shell by

    Offset = (direction * width, gated by `Only Depth Offset`) + (normalize(Position - Camera) * width)

and `point_outline_at_normals()` first repoints the first term's direction input at the exported set - which is what
this section used to describe, and was not enough. Measured on the character, that left the shell moving as **one
translation along the view ray** (coherence 0.917, cosine to the view ray +0.901, to the vertex normal -0.003): the
view-ray term is 78% of the movement and the direction term 22%, and every input the modifier exposes is inert
(`Thickness` 0.35 / 2 / 6 identical to five decimals). So `replace_outline_offset()` points `Set Position` at

    Offset = exported set (normalised) * (width * Thickness * 0.03)

with `width` read from `UMA_OutlineWidth` (the game's `edge weight x COLOR0.x`), `Thickness` - inert until now - as
the dial, and the zero-width faces cut out of the shell so it stops hugging the surface where the game draws no
line. `docs/OUTLINE_GROUP.md` has the census, the attribution and the before/after numbers. Three things keep it
safe:

* it only ever acts on a **copy** of the group (the one the cutout already makes), and refuses outright if handed
  the library's own group;
* it acts only when the layer is there *and* measures as a direction set - at least 90% unit length and at least 1%
  of components negative. A colour pack is neither, so `UV3` can never be mistaken for it;
* with no layer, no `UV4`, nothing is written at all: the group is byte-for-byte what it was.

The pmx's axes are not Blender's, and the importer bakes that conversion into the *geometry* only - a UV layer
arrives untouched. Measured on a real round trip, the mapping that puts the set back onto the mesh's own normals is
`(x, y, z) -> (-x, -z, y)`, a median of **7.4°** off them, against 56°, 97° and 173° for the candidates that leave an
axis alone or mirror the wrong one.

Round trip, character 1030, `--outline-normals` on: `UV4`/`_UV4` arrive with **99.7%** of the vectors unit length,
and against the imported mesh's own normals they sit at that 7.4° median - which is the game's own spread (0.0° body,
15.5° hair, 32.1° face) once the parts are merged into one pmx mesh.

`Tools/verify_outline_direction.py` is the gate: **eight** checks, run in Blender. With the set the shell's offset
points along the exported set (mean cosine **1.000**) and is *not* one translation (coherence 0.408, and its length
is exactly `width * Thickness * 0.03`); a colour-shaped layer is refused; without the layer nothing moves and the
library group keeps its own normal input; the `Use Exported Outline Normals` switch hands the library's own
displacement back exactly; **moving the camera 30× away changes the displacement by nothing** (was 88.4% of
vertices); a face with no width is cut out of the shell; a model without the set makes the run say so; and the
containment step is asserted to leave the direction nodes alone - the defect described below.

**The one that got away, and its gate.** Between 2.37.0 and this version the direction chain was being rewired
behind the add-on's back on every run: `contain_outline()` runs after `point_outline_at_normals()` and
`point_outline_group_at()` pointed *every* attribute node at the width attribute, including the direction nodes that
had just been pointed at `UV4`. Measured, the shell then moved `(+0.00, +0.00, +1.00)` for 5016 of 5433 displaced
vertices with its magnitude still exactly right - `UMA_OutlineWidth` holds `(0, width, 0)` and the mapping
`(-x, -z, y)` of that is `+Z`. It raised nothing and still looked like an outline. The name test and the eighth gate
check exist for it; `docs/OUTLINE_GROUP.md` § *The silent defect this census found* has the numbers.

**A model without the set says so.** The fallback is invisible by design - the shell keeps the mesh's own normals and
looks entirely plausible - so a run prints one line, once, before anything else can fail:

    [uma_addon] <mesh> carries no UV4, so the outline keeps the mesh's own normals; an export made with
    -umaOutlineNormals (--outline-normals, or Tools > Uma PMX Export in the editor) writes the game's set into a
    fourth spare UV - see docs/OUTLINES.md

and the line when it *is* taken is the one that was already there, `outline direction now UV4 (100% unit, 88% signed
of 2000 corners), width unchanged`. Measured on both exports of 1030: the file without the layer also shows no
`UMA_OutlineNormals …` node at all, the one with it shows nine. That question - *"can I still export a model with the
outline normals from the editor, or is it CLI-only now?"* - was asked after finding no layer and no word about it
anywhere, which is exactly the hole this line closes.

`--outline-normals` is not CLI-only: it is a field in `Config.json` that the exporter reads, so it is reachable from
the editor too. The editor now has **Tools > Uma PMX Export > Outline normals in a fourth UV**, which writes that
field and the file; a hand-set config exports identically to the flag (measured: byte-identical, `sha256 0E5F04EC…`).

**To go back.** Four mechanisms, four routes, and none of them needs a rebuild - the first two are checkboxes on the
modifier panel, which is what the switches were added for:

| to undo | do this | what you get back |
|---|---|---|
| the exported-set offset | flip **`Use Exported Outline Normals`** off (modifier panel, or the switch input on the group) | the library's own displacement: one direction term off the mesh normal plus the view-ray term, exactly as shipped - asserted identical by the gate |
| the transparent-section cut | flip **`Cut Shell At Material Cutouts`** off | the shell drawn over the holes again, the shipped behaviour |
| the set's presence in the file | export without `--outline-normals`, or delete `UV4`/`_UV4` from the model | six UV layers instead of eight; the add-on finds no layer and does nothing at all, so even the two switches above stop mattering |
| the two mechanisms' nodes entirely | delete the `UMA_OutlineNormals …` / `UMA_Cutout …` nodes and their frame in the group copy | the library's group, as it arrived |

The offset's shape is fixed by two numbers, both in `docs/OUTLINE_GROUP.md` § *What replaces it* rather than repeated
here: **`OUTLINE_OFFSET_SCALE = 0.03`** (the constant in `offset = exported x width x Thickness x 0.03`) and
**`Thickness`**, the modifier's own dial, which was inert in the shipped group and is now the width control - 0.125 is
where the engine-wide coverage match landed, 0.09 where the per-pixel line width did.

## Checking it

1. Shading a model adds the `Uma Outlines` modifier and writes `Depth Offset` 0.1 into it - through
   `modifier.properties.inputs` on 5.2, through the modifier's ID properties on 4.2 to 5.1. The console says
   `could not set 'Depth Offset' ...` if neither route works, rather than raising.
2. On an Agemasen export the model renders with its flipped shell lying on top of it (about 8% - 10% of the
   frame in the shell's material). That is upstream's behaviour with these exports, left as it is by request.
3. `scene.camera` must be set: the group expands along the view direction, and without a camera it has no
   direction to work with.





## The shell is its own operator, and it can be switched out of the viewport

Two changes in 2.39, both about the same thing: the shell used to be a side effect of shading.

**`uma.apply_shader` no longer builds it.** The shell is geometry - a displaced, flipped copy of the mesh driven by a
geometry-nodes group - and the shading is its materials; they were one operator, so the only way to get just the shading
was to disable or delete the outlines, and every outline defect landed inside the operator that shades. There are three
operators now:

| operator | owns |
|---|---|
| `uma.apply_shader` | materials only. No shell, no shell material, no cutout, no width attribute, no direction or offset wiring, and no outline lines in its report |
| `uma.apply_outlines` | the shell: modifier, node group, shell material, cutout mask, width attribute, direction + offset wiring, and its own report. Adopts a shell that is already there, so a second press and a 2.37 -> 2.38 file both work |
| `uma.apply_shading_with_outlines` | the two in that order. The order is not a preference: the cutout finds the character's cut holes by sampling the *shaded* material's base map |

The panel draws `Shading` and `Outlines` on one row with `Shading + Outlines` beneath.

**The two switches are not rows in the shipped library group.** Each one is added to the per-mesh *copy*, and only when
the mechanism behind it can apply: `Use Exported Outline Normals` needs the fourth spare UV, so a model exported without
`--outline-normals` has one row fewer in the modifier panel, and `Cut Shell At Material Cutouts` needs a shaded base map
to cut against. Measured on `curren_chan` (exported at `extraUV=3`, the field in the pmx header): the shell builds, the
cutout runs (23,124 faces marked on `tex_bdy1038_26_base.png`), `Cut Shell At Material Cutouts` is present - and the
normals switch is simply not there. Since an absent row reads as "the add-on was not updated" rather than as "this file
carries no set", the panel now says so when the selected mesh's shell lacks that switch, and names the re-export flag.
The same absence was reported as a bug against the add-on before the panel said it; the console line existed and was
easy to miss (`[Outlines] note: … carries no UV4 …`). The diagnostics that used to be
buried in a shading run's console now go through `audit`, so a model with no fourth spare UV, a shell left uncut, and
the cutout's own line all reach the `<blend>_uma_run.txt` a user sends back.

**`Outline in the viewport` hides the shell without touching renders.** The switch sets `show_viewport` on every
character's shell (`show_render` is left alone, so stills and exports are unchanged). It exists because the cost is
real and it is **per posed frame**, not per render - measured on the inspection file with the character's own two shells:

| | shell in viewport off | on |
|---|---|---|
| posed frame (armature moves, so the shell re-evaluates) | **3.5 ms** | **8.8 ms** (+152%) |
| static frame (nothing invalidates it) | - | no measurable cost |
| EEVEE render, 540x540 | 0.294 s | 0.323 s (+10%) |
| shell geometry | 10,443 v / 21,890 f (the body) | 6,050 v / 14,165 f - **smaller**, the drop gate removes zero-width faces |

So the drop is not geometry volume: it is the node stack being re-evaluated on every depsgraph update. `show_viewport =
False` stops that evaluation entirely, which is why it recovers the whole 5.3 ms, while a render barely notices. A
library's own carrier object is skipped, and a rebuild respects the switch rather than quietly bringing the cost back.
### The shell is not built over a blended material

A cutout material can only fix a *cut* hole. A material the game **blends** - a lace veil, a sheet, a pair of glasses -
is not cut at all: you see through it, and what you see is the hull built over it, which reads as a fill. Reported
exactly that way, twice ("the veil is still filled in by the outline"), after the per-material cut had already fixed
curtains and hems.

So those faces leave the shell. `apply_cutout` writes the attribute's sentinel (`NO_SHELL_SLOT`, -1) for every slot
`transparent_material()` names, and the group copy gets a `Delete Geometry` (FACE) inserted **before** `Flip Faces`,
gated by its own switch `No Shell On Transparent Materials` - one integer carries both answers, so there is nothing
extra to keep in step.

What "transparent" means was measured, not assumed. The viewer's own marker is the material's **name**:
`UmaContainerCharacter` swaps anything whose name contains `Alpha` to `AlphaShader`/`BodyAlphaShader`. Blender's own
answer - a `BLENDED` surface method - was tried first and is wrong here: it catches **27 of Curren Chan's 33 slots**
(the eyebrows, every decal, the emoji eyes, the tears) because the shading carries the pmx blend method across, and the
game *does* outline those parts (the ones it does not, like the cheeks and the tears, it gives edge weight 0, which the
width attribute already drops). With the name rule the same character loses exactly the six `_Alpha*` slots - the veil
and the transparent dress sheets.

Measured on Curren Chan 1038 costume 26, before and after, same camera: the veil goes from a solid dark fill with the
lace pattern faintly showing to the lace itself with its silhouette outlined, which is what the viewer draws.

### The outline pass in one click

`uma.setup_outline_aov` (the **Outline AOV** button, under *Shading + Outlines*) makes a file testable as an image:

1. every `Uma Outline Material*` goes to the **Dithered** surface method - a blended material is composited in a later
   pass and its AOV arrives with the wrong coverage;
2. each one gets `Geometry.Backfacing -> Invert -> AOV Output("outline")`;
3. the view layer registers the `outline` colour AOV, and the operator stops there.

**The compositor is deliberately not touched.** How the pass is used - through a mix, a file output, a comparison, an
external image tool - is the file author's decision, and a scene that already has a compositor keeps it exactly as it
was. The first version of the operator wrote a readout of its own (`Render Layers.outline -> Mix (A white, B black)`
plus a labelled **Toggle Outline Pass** mix), which edited every file it ran on whether or not that file wanted the
readout; it was narrowed, and the gate now asserts the compositor is left alone (`verify_outline_aov.py`, "the operator
leaves the compositor alone").

Three things that cost a round each, for anyone wiring that readout by hand: `ShaderNodeInvert` is refused in a
compositor tree, so the paper is two constant colours on a `ShaderNodeMix` rather than an inverted pass; a `Mix` starts
at 0.5 grey, so a half-wired sheet looks like a broken pass rather than a missing wire; and the Render Layers node only
grows the AOV socket **after** the view layer carries it, so a node built earlier is removed and rebuilt. Measured on
the real character through such a readout: the AOV is 0 where nothing is drawn and 0.77 on the shell, so the line pass
is 99% paper, and the switch moves the frame's mean tone by 0.21.

### The shell's group and its material come out of one append

`wire_outline_shell` needs two things from the `outline.blend` a manifest names - the group `Uma Outlines` **and** the
material it paints with - and it used to ask for them in two calls. An append brings dependencies with it: asking for
the group drags its own `Uma Outline Material` along (measured on the file: `+1 material, +2 node group(s)` in one
block against `+2` and `+3` in two), so the second call appended a **duplicate** of a material the same file had
already provided. The shell used one copy and the other sat on no object at all.

Measured on Curren Chan 1038 costume 26, where the count was first looked at: **47 materials for 33 pmx slots, now 46**
- the duplicate gone, the cut still marking **24,203** faces, and the shell still on `Uma Outline Material.001`. Three
things are worth knowing about that number, because two of them were guessed wrong first:

* The copies are **not** interchangeable, and reading them as "three identical `Uma Outline Material` copies" was the
  wrong diagnosis. The plain one arrives with the collection out of the shader's own library
  (`Umashaders-0.2.6.blend`) and is **upstream's** line look; `.001` comes from `outline.blend`
  (`Umashaders.blend`) and is ours. Reusing the plain copy to save a material would have silently restored the look
  2.25.0 removed - so the fix reuses the copy that arrives *with the group, from the same file*, not whatever the file
  already holds.
* Keying the idempotency on the source `.blend` instead of the manifest id was tried and moved the count not at all.
  The tag was never the problem; the second append was.
* A file shaded before this keeps the two copies it already has: both are found by tag, nothing is appended, and the
  orphan is left alone rather than guessed at - a user may have wired something to it.

`Tools/verify_outline_library.py` in the exporter repository guards it: one append adds exactly one material, the group
brings the material it paints with, both carry the manifest's tag, and a second run appends nothing. Run against the
pre-fix source it reports the two arrivals and fails, which is what makes it a gate rather than a comment.

### One material for the slots that are genuinely the same

The shading step copies one material per pmx slot, and a pmx slot repeats more often than the list suggests:
`mtl_chr_tear000` four times over, the body's `_Alpha0`/`_Alpha1` pair, the face and its `.001`. Those copies draw
identical pixels, so `share_identical_materials` points their slots at **one** of them, repoints the polygons and drops
the rest - behind the scene switch **Share identical materials** (`uma_scene.share_identical_materials`, on by default,
drawn under the shader chooser beside the other look switches).

Measured on Curren Chan 1038 costume 26 in a factory-startup file, `Tools/verify_shared_materials.py`, **default
switches** (sharing on, blended sharing off):

| | switch off | switch on |
|---|---|---|
| materials in the file | 44 | **42** |
| slots on the body | 38 | **36** |
| faces whose material identity changed | - | **0 of 28,391** |
| faces cut into the shell (`uma_shell_slot` >= 0) | 24,873 | **24,873** |
| faces wearing a *different* shell mask | - | **0 of 28,391** |
| pixels differing between the two renders | - | **0 of 262,144** |

The 2 merged are exactly the 2 the gate's *own* implementation of the identity calls identical - the operator is not
allowed to merge more than is provably the same, or less. `Tools/probe_shared_materials.py` counts 46 → 31 on the same
character because it runs in Blender's startup scene, which contributes two materials of its own (`Material`,
`Dots Stroke`); the shapes are the same.

**Blended materials are the reason the number is 2 and not 15, and it is a measurement.** With
`uma_scene.share_blended_materials` on, the pass also merges the `_Alpha*` sheets, the tear families and the emoji eyes
- 15 materials, 38 → 23 slots - and the picture **changes**: 786 of 262,144 pixels, worst channel 0.098, on the dress
and waist sheets. The surface identity and the shell are unchanged; what changes is that materials composited in
separate passes became one. Alpha blending is order-dependent, so a merge cannot preserve it. The first version of the
gate compared *mean* absolute difference over the frame and called that 0.000039 "identical" - a mean over 262,144
pixels cannot see a 0.3% region, which is why the check now counts differing pixels and the render is known to be
bit-deterministic (the same state rendered twice differs in 0 pixels).

What must **not** merge is the whole of `material_identity`, and each axis is there because of a measurement:

* **`alpha` in the name, lower-cased** - the same rule the shell's exclusion uses. It is the viewer's marker for an
  alpha-shaded part *and* the shell's exclusion rule, so merging an `Alpha*` slot into a plain one would move both.
* **the bracket the name ends in** is the copy's own identity on the slot list. This is the axis that was missing first:
  with only the role *tag*, the shell's four per-mask copies (which carry no tag) fell back to one role between them and
  merged into a single material on a second run - `Uma Outline Material.001 [chr1038_26_hair]` into `[bdy1038_26]` -
  which would have collapsed the per-material cut. A different bracket is now a different material
  (`Tools/probe_share_idempotency.py` is the instrument that found it: 23 slots → 20 on a re-shade).
* **the render method and the presentation fields**, which come from the model rather than the library master - but the
  split between twins is **mmd_tools' own**, not the model's: `importer.py`'s `__fixOverlappingFaceMaterials` hashes each
  triangle by rounded position and promotes a material to `BLENDED` when a triangle was already seen under a lower index.
  `mtl_bdy1038_26_Alpha0` reading `DITHERED` beside a `.001` reading `BLENDED` is therefore **not** evidence that the two
  are different surfaces - the PMX carries the two records identically. The rule that does tell them apart is the one in
  the exporter repository's `docs/BODY_MESH_DUPLICATION.md`: same name, every field equal, and an element-wise equal index
  slice. Twins like that are one submesh drawn twice, which is what the body's own pair is.
* **the drivers**, so a per-copy driver keeps its copy instead of being merged away.
* **the node properties a graph alone does not show** - `Math.operation`, `Mix.blend_type`, `TexImage.extension`,
  `use_transparent_shadow` and `diffuse_color` among them. An auditor measured two graphs differing only in those
  comparing equal, three of them axes this add-on's own steps set per material.
* **the exporter's `cutoff_type=` / `cutoff=` / `triple=` tokens** and now `scroll=` / `blend=`, which no node graph
  shows and which decide where the shell cuts and how a decal draws.

The pass runs **last** in a Shading run, after the advanced-morph step and the shader-control hookup, and that is also a
measurement: it first ran just after the `[stock]` naming, before the step that makes the decal materials blended with no
shadow, so copies it had declined to merge became identical two statements later and a **second** Shading run merged
three more (29 → 26 materials). A re-run over a saved file is the normal way this add-on is used, so the pass has to see
the state the file ends up in - and it now is idempotent in both directions.

Two things it must leave alone, both found by review and both now measured by the gate:

* **the shell's attribute.** `uma_shell_slot` is a *face-domain material-slot index*, and popping a slot does not remap
  it (`materials.pop` shifts `polygon.material_index` by itself - measured - but not a custom attribute). So the pass
  remaps the attribute through the full index map, popped slots included. Without it, the ordinary upgrade path (shell
  built with the switch off, then `Shading` with it on) left **24,873 of 24,873** shell faces reading an index past the
  end of the list, silently losing the per-material cut - and `Shading` alone never rewrites the attribute.
* **the shell's own material name.** It is a slot on the body, no part rule matches it, so the `[stock]` naming pass
  renamed it `Uma Outline Material.001 [stock]` on the next run. It, and every per-mask copy, is now skipped there.

The trade is real and it is why there is a switch: two slots are one material, so editing one edits both. Nothing about
the pixels changes for the default set - that is the table's last row.
