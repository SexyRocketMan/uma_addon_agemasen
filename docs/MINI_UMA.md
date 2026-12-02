# Mini uma: what "Fix mini" does, and what identifies the vertices it deletes

`uma.fixmini` — **Fix mini umamusume model**, the row under *Processing Model* — turns a mini's exported face into
the face the game shows: a skin disc with the eye, mouth and brow objects laid over it. This is the operator's steps,
what a mini export looks like inside, and the one thing that used to decide its outcome by accident.

## The face a mini exports

A mini's head is three parts: the character's hair, its body, and one **shared** face prefab (`pfb_mchr0001_00_face0`)
that every mini in the game wears. The exported pmx carries them as six materials:

| material | vertices | islands | what it draws |
|---|---|---|---|
| `mtl_mchr0001_00_face0` | 532 | 384 / 145 / 3 | the face: a skin disc, a jaw shell, a three-vertex strip |
| `mtl_mchr0001_00_eye` | 120 | 60 / 60 | the two eyes, one island each |
| `mtl_mchr0001_00_mouth` | 150 | 100 / 50 | the mouth's outer ring and its inner part |
| `mtl_mchr0001_00_mayu_l` / `_mayu_r` | 38 each | 38 | one brow each |
| `mtl_mchr0001_00_cheek` | 88 | 44 / 44 | the blush sheets |

`tex_mchr0001_00_face0_<skin>_diff.png` is a flat pink disc — **the face material has no drawn features at all.** The
visible face is the other five materials, and the game animates those (`mchr{id}_00_eye`, `_mouth`, `_mayu`).

The face disc is not featureless geometry, though. Inside the 384-vertex island sit **two rings of 25 vertices each**,
one per eye, at x ±0.5 to ±2.05 and y 4.4 to 5.7 in the exported model's units — the geometry that a full-size uma
would use to build eyelids. On a mini they sit *underneath* the eye objects, so left alone they show through as a
second, untextured eye. That is what "Fix mini" removes.

## The steps

1. `bpy.ops.mmd_tools.separate_by_materials()` — one object per material, then everything deselected. **The selection is
   scoped to this model first**, and it is only the body that is handed to the operator: a file can hold several minis,
   and every operator called here works on whatever is selected.
2. `fixblush` — the `_cheek` object's map becomes its own alpha (a multiply node, tint `(1, 0.799, 0.597)`).
3. `fixnormal` — the mouth is split into loose parts and **one of the two pieces is deleted**; the eyes are joined into
   the face object; the eye rings are deleted from the face; the remaining mouth piece is joined into the face; the
   result is welded at `0.0001`, its normals made outward and smoothed.
4. `fixuv` — the mouth material's UVs are moved into the face atlas (`v += 0.885`, `u = (u - 0.804) * 1.8`), so the
   mouth samples the skin disc instead of the mouth map.
5. `separate_by_materials()` on the face `fixnormal` joined, with that object active — the eyes come back out as
   objects of their own, which step 6 needs. **Not the whole model**: this operator works on the active object, so a
   selection of every part leaves the eyes inside the face and the split below with nothing to split.
6. `spliteyes` — each `_eye` object is cut at its own mid-`x` into `_L` and `_R`, the right half's materials
   copied so the two sides can be painted apart. An object already ending `_L` / `_R` is skipped.
7. `addfaceselector` — the atlas classifier goes into every face material of **this** model, one `Type` each; a
   material that already carries one is refreshed rather than given a second.
8. the root empty is stamped `uma_mini_fixed`, so a second run is refused before anything is separated or joined.

**The outline is not one of these steps.** It belongs to `Outlines` - see *Which button builds the outline* below -
and a run leaves no shell and no sealed face copy behind.

Steps 7 and 8 replace the honest bug in step 3 below.

## The chibi outline

A mini gets a shell **of its own**, not the shader library's geometry group: its parts are small, the shell has to be
editable per part, and a mini export carries no `UMA_OutlineWidth` for the library group to read.

**Three routes, tried in this order, and a run says which one each part took** (`mini outline: N part(s) shelled - A by
the direction group, B baked, C by a Solidify…`):

| route | what it is | why it is first |
|---|---|---|
| **direction group** (`operators/MiniOutline.py`, a `NODES` modifier named `Mini Outline` on the group `Mini Outline Shell Dir`) | per-vertex direction and width written as mesh attributes; the group flips the faces, offsets by `direction x width x Thickness`, paints the shell and joins it back | it solves the **direction** instead of the topology, which is what a ribbon needs — see below |
| **baked shell** | the same shell as real geometry, a duplicated flipped face set wearing the outline material | for a mesh the group cannot serve, chiefly one that already carries shape keys |
| **`Solidify` + weld** | `Solidify` with `thickness_clamp 0.35` behind three welds | the fallback when neither of the above can run |

**The direction is the ribbon fix.** `Solidify` offsets every vertex along *its own normal*, which is wrong twice on a
chibi. A pmx stores one vertex per (position, normal, uv), so a hair tip is several vertices at one point and the line
forks into one prong per vertex — that is what the weld answers. And a **thin sheet** — a ribbon, a lace strip — has its
front and back faces a fraction of a millimetre apart with *opposed* normals, so any merge wide enough to close a hair
tip also joins the sheet's two sides into one surface and the shell bridges across it. The direction solver sums the
area-weighted face normals around each vertex; on a doubled sheet that sum **cancels**, and a cancelled direction is
replaced by *"outward from the centre of my cluster of coincident vertices"* — each side pushed away from the sheet. The
width is per vertex too, read from `UV3`, where a chibi export carries the game's own outline width, normalised to the
widest and floored at 0.3 of it.

**The two classes were briefly unified, and the unification is withdrawn — do not repeat it without a new
measurement.** The argument for it was that the group already falls back when a model carries no `UV4` and no
exported width, which is true; what it misses is that a mini is the one class that takes the group's *"nothing to
cut"* branch on **every** part (no `cutoff_type=3` token, no base map, no blended material), and that branch draws the
shell with no material at all. Measured on 1062/00: object slots `[mtl_mbdy1062_00, Uma Outline Material]`,
`uma_shell_slot` = 1 on all **11,594** shell faces, and the evaluated result `[mtl_mbdy1062_00, Uma Outline Material,
<none>]` with every one of those faces on index 2 — the empty slot — so the outline drew **white**. Filling the
modifier's `Outline Material` (write verified), writing 0/1/2/3 into the slot attribute, and each of the group's four
switches all leave the evaluated result identical, because `bind_cutout` returns early for the library's own group and
the per-face routing is never injected. A full-size model is unaffected: every part takes the cutout route and its
faces land on the per-mask `Uma Outline Material.001 [...]` copies.

The switch is `MINI_OUTLINE_USE_LIBRARY_GROUP` in `operators/AddonOperators.py` (False), and
`Tools/verify_outline_routing.py` in the viewer repository now asks **which material the shell's faces wear** rather
than whether one is in the slot list - the list-based check called a white outline green.

| | |
|---|---|
| modifier | `Mini Outline`, `material_offset` = the part's own slot count, flipped normals, no rim |
| material | `Mini Outline Material` — flat emission of `(0.159, 0.0513, 0.0262)`, backface culled. Deliberately unlit: a lit shell on a chibi reads as a dark band rather than a line |
| width | `0.004 × the model's height`, reported per run (0.00461 on `1002_Silence Suzuka`) |
| thickness | `0.0025 m ÷ the object's own scale`, so every part gets the same line |
| thickness clamp | `0.35`: `Solidify` will not push the shell further than this share of the local geometry, which is what keeps a thin strip's shell from closing over it |
| no shell on | `_eye`, `_mayu`, `_cheek`, `_normals_static` — flat cards over the face, where a shell draws a line *inside* the face |
| the weld (Solidify route only) | **three welds over three vertex classes**, not one — see below. The direction route needs none |

**On the Solidify fallback, one weld over a whole part is wrong** — the same ribbon problem, answered in topology
instead of by solving the direction. A pmx stores one vertex per
(position, normal, uv), so a hair tip is several vertices at one point and `Solidify` pushes each along its own normal:
the line forks into one prong per vertex, which is why the weld exists at all. But a **thin sheet** — a ribbon, a lace
strip — is modelled with its front and back faces a fraction of a millimetre apart and their normals *opposed*, so a
single merge at `5e-4` joins the two sides into one surface and the shell drawn from it bridges across the sheet. So
`mini_weld_classes` sorts the vertices first:

| class | what it is | weld |
|---|---|---|
| A | every vertex of a **thick** island, plus one colour of a thin one | `Mini Outline Weld`, `5e-4` |
| B | the *other* colour of a thin island | `Mini Outline Weld B`, `5e-4` |
| C | a thin island that cannot be two-coloured (more than two sides meeting at one point) | `Mini Outline Weld C`, `2e-5` — small enough to merge only exact duplicates, never a thickness |

An island is *thin* when at least half its vertices have an opposed-normal twin within `5e-4`. Measured on the five
chibi fixtures: 1062/00's body splits 6,892 / **631** / 2,961 across A / B / C, and every hair part needs all three.

`Tools/verify_outline_routing.py` in the viewer repository (question 1c) asks each route for what **it** needs, and
never asks the other's question:

* a **direction** shell must carry both attributes — `mini_outline_dir` and `mini_outline_width` — because a direction
  shell without a width offsets by nothing;
* a **`Solidify`** shell must carry a weld, and no weld may merge two opposed vertices that still have a *real gap*
  between them (exact duplicates are exempt: they are the same point, and merging those is what the `2e-5` class is
  for). Measured before the direction route existed: **12,287 opposed pairs across the five fixtures, none merged**; a
  single `5e-4` weld has no way to tell those pairs from a hair tip's, which is why it was the wrong instrument rather
  than a wrong threshold.

The face is the exception: a `Solidify` on the face disc draws its line inside the face, so `sealfaceoutline`
makes a welded duplicate of the face and mouth, gives it the shell material, and masks it down to the shell
(`Mini Outline Shell Only`, driven by the vertex group `Solidify` writes). Measured on `1002_Silence Suzuka`:
**5 objects outlined**, one of them the sealed face copy, at width 0.00461.

**The face selector is in.** `addfaceselector` appends the 37-node `MiniUma Face Selector` out of
`operators/shaders/Uma_Utils.blend` - which ships with the add-on, is the repository owner's own library, and is
appended into the file rather than linked so a model keeps working without this add-on - and points each face
material's base texture at it. One `Type` per material says what the part is, measured on `1002_Silence Suzuka`:
`1` on both eyes, `2` on the mouth, `3` on both brows, five materials in all.

That value is **data in the material**, not a setting of ours: it is the group's own input socket, so it travels
with the file, survives the add-on being removed, and can be driven. Two panels draw it without knowing what it
means (`UMA_PT_mini_face_material` in the material tab, `UMA_PT_mini_face_data` in the object's), listing each
unlinked socket of the group - a socket added to the classifier appears in the UI with no code here - and a third
(`UMA_PT_mini_outline_modifier`) puts the chibi outline's colour on the object that wears one.

Running `Fix mini` on a model that has already been through it is refused with a message saying so, rather
than splitting each eye half again: the parts are separate objects by then, so the names the operator looks
for are gone from the selection while the model still carries the shell.

## What identifies a mini

`ModelInfo.is_mini_model` decides what a model *is*, from three signals that have to **all** fire:

| signal | mini | full-size |
|---|---|---|
| the armature has no `Spine` bone | absent | present (`Waist`, `Hip` and the rest are on both) |
| a material name contains `mchr` | `mtl_mchr0001_00_face0` | `mtl_chr1001_00_face` |
| a material name contains `face0` | `mtl_mchr0001_00_face0` | the face material is `_face` |

Measured with `Tools/verify_mini_detection.py`: **3 of 3 on 10 mini exports, 0 of 3 on 3 full-size models**, and both
answers survive `separate_by_materials`. Bone count and height are printed by that gate as context and are deliberately
**not** signals - minis measure 150-178 bones and 1.12-1.24 tall against 389-455 and 1.57-1.63 - because they are
properties of the exporter's scale rather than of the model.

Three rather than one because each alone is wrong somewhere: a mesh with no armature has no `Spine` bone either, and
the gate's synthetic check wears both material markers with no rig and must read 2 of 3. `chr` - the full-size family -
is a substring of `mchr`, so the markers are matched as written.

`describe_mini` prints the verdict and the signals that fired, and names a model that trips one or two as such rather
than reporting it as full-size: that is a signal that has moved, and the log line is what a report of it arrives with.
The **Model info panel** carries the same answer as a `Type` row - `chibi` or `big uma` - beside a `Model` row naming
the root empty, so the class is visible without a console. Measured: the five rows cost 0.024 ms per redraw on a mini
and 0.041 ms on a full-size model.

## Which button builds the outline

`Outlines` owns the chibi shell: the builder is `outline_mini` in `operators/AddonOperators.py` (the code `Fix mini`
used to call), and `Outlines` decides by class before it reads any manifest - a mini's shell comes from this add-on
rather than from a shader library, so it must not be refused for want of a manifest that says nothing about minis.
`Fix mini` builds no shell at all: its job is the face, and the two buttons are pressed in that order.

| model | what `Outlines` builds |
|---|---|
| full-size | the shader library's geometry group, unchanged (`Uma Outlines` -> `Uma Outline v2`) |
| mini, fixed | `outline_mini`: a `Solidify` + `Weld` per part, the face sealed, no card shelled |
| mini, not fixed yet | **refused**, with a message saying to run `Fix mini` first |

The refusal is the third case because the shell keys off part *names* - `_face0` is the face to seal, and `_eye`,
`_mayu`, `_cheek` are flat cards to skip - and a freshly imported mini is one object wearing every material: nothing
would be sealed and the body's shell would be drawn inside the face. Measured: that refusal adds no modifier at all.

Measured with `Tools/verify_outline_routing.py`: **44 checks, 0 failures** over 5 mini exports and one full-size model
(437 bones, a viewer 3.7 export). Per mini, `Outlines` alone shells 4 parts and seals the face at width
0.00447-0.00474 (`0 by the library's group, 4 by a Solidify`), **every face of every shell wears an outline material**,
the sealed copy's stack comes out `Armature -> Mini Outline -> Mini Outline Shell Only`, `Fix mini` leaves no shell for
it, and a second `Outlines` press refreshes that shell rather than stacking a second one. On the full-size model the
same press builds the library's group, no `Mini Outline` at all, its faces on the per-mask outline copies and its
instances realized before the group output. Forced back onto the unified route the gate reports **3 of 8 checks failed**.

**The trap that run found:** sealing removes the *previous* copy from `bpy.data` before making the new one, which leaves
the caller's list of the model's meshes holding a dead reference - so rebuilding a mini that already carried a shell
raised `ReferenceError: StructRNA of type Object has been removed` part-way through the part list. The parts are now
chosen before the face is sealed, which is what makes a second press safe.

## Several minis in one file

Each run is scoped to the model it was pressed on, in two places that used to be file-wide:

| what | why it leaked | now |
|---|---|---|
| the selection | `separate_by_materials` acts on what is selected, and a selection left over from another mini had this run separate, join and delete *that* model's parts | the model's own meshes are made the whole selection before the first operator, and nothing else is ever selected |
| the materials | `addfaceselector` walked `bpy.data.materials`, and every mini wears the same `_eye` / `_mouth` / `_mayu` names - so fixing one mini gave each *other* mini a second `MiniUma Face Selector` | the model's own slots, and a material that already carries a selector is refreshed in place |

Measured with `Tools/verify_mini_uma.py`'s two-model section, which imports two minis into one file and fixes them one
after the other: each mini ends with **exactly one selector per face material**, the first mini's materials and part
count are unchanged by the second run, and the first run leaves the second mini's face materials without a selector at
all. Before the scoping, that last check reads one selector on the other mini's materials - which the second run then
turns into two.

**The second run was refused by accident before this.** All three parts the operator looks for survive a successful
run, and the eyes become `_eye_L` / `_eye_R`, so the missing-parts test cannot tell a fixed model from a fresh one: the
old code only refused because its selection was narrow enough to make the test fire. The refusal is now the first thing
the operator does, and reads a `uma_mini_fixed` stamp on the root empty - or, for files made before the stamp, the
split eyes or the outline the run used to build.

## Shading a mini: refused by the toon shaders, served by the example

`supports` is a top-level field in each shader manifest - `["big"]`, `["mini"]` or both - **absent meaning `["big"]`**,
so a manifest that forgets the field cannot enable a mini. `Shading`'s `poll` refuses the wrong class with
`poll_message_set`, naming the shader and where a mini's outline and face come from instead; a greyed-out button on its
own is what this replaces. The run makes the same check itself (`unsupported_class`), because a poll is a UI state that
a keymap or a script steps around.

**A shader can serve both classes, and one does.** The condition is not the class but the maps: a shader built around
`_ctrl`, `_base`, `_shad_c` and `_emi` cannot shade a mini, because a mini export is `_diff` and nothing else, and the
failure mode is that shading a mini *does not fail* - `bind_texture` returns False without raising. A shader built
around the diffuse map alone can shade either. `operators/shaders/example-1.0.json` - "Example (diffuse only)", the
worked example a user copies - therefore declares `["big", "mini"]`, and it is the pattern for a mini shader of one's
own. `umashader-0.2.6` and `spork-1.0` still declare `["big"]`, which the gate pins.

Measured with `Tools/verify_shader_supports.py`: each shipped manifest declares its classes and the reader returns
them, `Shading` allows a full-size model everywhere, the two toon shaders refuse a mini with a message naming the
shader, `Outlines` and `Fix mini`, the direction reverses for a planted `["mini"]` manifest (allowed on a mini, refused
on a full-size model), **and the dual example really shades a mini** — the run finishes, 18 slots come out wearing its
copies, and their `Diffuse Map` nodes hold the mini's own `_diff` maps (`tex_mbdy1062_00_diff.png`,
`tex_mchr0001_00_face0_1_diff.png`, `tex_mchr1062_00_eye_diff.png`, …). That last check is the one that makes a
`supports` claim evidence rather than a promise: a run that reports FINISHED while binding no image has shaded
nothing, which is exactly what the example did before `source_image_nodes` was named.

**What the example does not do on a mini, observed and not yet explained:** its **cheek decal renders as a white
patch**. The cheek material is a slot no part rule matches, so it keeps mmd_tools' own `mmd_shader` while everything
around it wears the example's group; the picture shows the blush sheet opaque where an unshaded import shows a soft
blush. **That mechanism is now measured** — see *Shading a mini does not take its face controller away* below, where
the same finding covers the mouth and the brows and the rule that was tried for them.

## Shading a mini does not take its face controller away

`Fix mini` appends `MiniUma Face Selector` **inside** each face material, and a `Shading` pass replaces those materials
with copies of the shader library's master (`uma_shader.copy()`) — so the classifier leaves with the material it lived
in and the eyes, mouth and brows go back to sampling the skin disc. Nothing raises: the parts are still separate and the
seams simply move.

The run therefore has a step of its own, `AddonOperators.restore_face_selector`, reported as `the mini face selector`.
It is a different wiring from `addfaceselector`'s — a shaded material has no `mmd_tex_uv` to hang the classifier off and
its map nodes take the default UV, so a `UV Map` node is added for the mesh's first layer and the classifier sits
between it and every image node in the material. Measured on 1062/00: `restored on 5 shaded material(s)`, and
`Tools/verify_shader_supports.py` question 6b runs `Fix mini` *then* `Shading` and requires the selector on the shaded
face materials.

**What is not shaded, and must not be by a part rule.** A mini's `_mouth`, `_mayu` and `_cheek` carry no part rule, so
the run leaves them on mmd's shader. Rules for them were tried and **withdrawn**: those materials are *alpha overlay
sheets*, and a shader without the decal treatment paints their transparent areas — measured on 1062/00, adding the
rules put **2,717 near-black pixels** over the right brow where there were none. A big uma's equivalents avoid this by
being **decals** (an unlit copy that keeps the alpha), and that is the route a mini's sheets need; the example manifest
has no `decal` role yet, which is the piece still missing.

Two lighting paths are involved and that matters when reading a picture: a shaded material lights from the `Uma Sun`
**empty** the shader's library brings, while a stock material lights from the *scene's* own lights. A file where the two
differ shows the unshaded sheets as a brightness patch, and a probe scene with no `Uma Sun` at all (the example library
ships none, and the run says `no 'Uma Sun [DO NOT DELETE]' empty in the scene, so Shading has not run here`) maximises
it. The 2,717-pixel measurement above is not that: it is the same scene, the same lights, with only the part rules
changed.

## The gate

`Tools/verify_mini_uma.py` in the viewer repository asks five questions per model, and the last one asks four
things about the steps above:

1. the eye split left two objects, one named `_L` and one `_R`, and no material is worn by both;
2. every material that was given a selector says what it is - `1` eye, `2` mouth, `3` brows - exactly once;
3. **nothing the run left carries an outline** - no `Mini Outline` modifier and no sealed face copy, because that is
   `Outlines`' work and this gate is what keeps the two apart;
4. a second `Fix mini` over the result is refused rather than attempted.

Two further checks per line come from the two-model section (*Several minis in one file*), which imports two minis into
one file and fixes them one after the other. Measured over 10 mini exports plus one full-size model: **89 checks, 0
failures**. `--selftest` feeds every judgement a case it has to reject, so a gate that stopped noticing one of them
goes red without a model.

## What broke: the rings were found by vertex index

Until 2.40.1 the rings were deleted as a list of fifty indices:

```python
verts_to_del = [67, 68, 77, 78, 79, 80, ... 380, 382]
for index in verts_to_del:
    if index < len(mesh.verts):
        mesh.verts[index].select = True
```

A vertex index is a property of the **file**, not of the model. Those fifty indices are a transcription of the rings as
one particular export wrote them, and a second export of the same character orders the same geometry differently.
Measured here, with the ring places and the file unchanged and only the vertex order shuffled
(`Tools/probe_mini_uma.py --permute`): the index list lands on **5 of the 50** ring vertices, so the run deletes **45
vertices that are not rings** and leaves **45 rings in place**. That is the reported pair of symptoms - eyes covered by
the geometry that was supposed to go, and untextured geometry deleted out of the cheeks and chin.

Which is why the deletion is now placed by **what a vertex is**:

* the **eye rings**, by their u/v pairs in the face0 atlas (`FIXMINI_EYE_RING_UVS`, 25 per eye, in the space
  mmd_tools imports — `v` flipped against the pmx's own). The pairs are recorded at four decimals and the asset's own
  values sit within **4.97e-5** of them, so `FIXMINI_UV_TOLERANCE = 2e-4` carries four times the rounding.
* **mouth residue** — a piece of the mouth's geometry that an export wrote under the `face0` material. Found as a
  *loose island* of the face0 material whose vertices mostly sit on the mouth mesh
  (`FIXMINI_MOUTH_RESIDUE_SHARE = 0.5`), because that is what such a piece is: the same surface, twice, under two
  materials.

Both counts are printed, and a run that finds fewer than fifty ring vertices says so instead of deleting what it found:

```
Fix mini: deleted 50 eye-ring vertices of 50 named and 0 mouth-residue vertices from 1 face material(s)
```

## The two layouts, and what was measured here

The report this comes from (`user_report/fixmini_bug_report_EN_RU.txt`) describes two face0 layouts in the wild:

| | face0 vertices | face0 islands | mouth vertices | mouth islands |
|---|---|---|---|---|
| A | 532 | 384 / 145 / 3 | 150 | 100 / 50 |
| B | 570 | 384 / 145 / **38** / 3 | 118 | 68 / 50 |

Layout B carries an extra 38-vertex island **inside the face0 material**, overlapping 26 of the mouth's vertices. The
pre-fix index list is a transcription of layout A, so on a layout-B file it points 38 vertices off for everything after
the extra island and deletes the wrong geometry. The mouth-residue rule above is what removes that island; the user's
own patch did it with a uv rectangle (`u 0.46-0.545`, `v 0.17-0.25`), which selects 0 vertices on a layout-A face — the
atlas has nothing there — and is right about the piece but wrong about why.

**Layout B could not be reproduced on this machine.** 15 mini exports were collected and every one is layout A:

| where | exporter | count |
|---|---|---|
| `Desktop\chibis`, `smol_rulership`, `transparent_uma_test`, `umapyoi_pack`, `testing_agemasen`, `racist_pack`, `air_groove…`, `ナイスネイチャ…`, `Advanced_morphs_update_exports`, `machans_final_sunrise` | UmaViewer **2.1.33** (upstream), **3.5**, **3.6-dev.3** | 13 |
| `Documents\shared_projects` | UmaViewer 3.6-dev.3 | 2 |

Three viewer generations, one layout. And the shared face prefab, exported on its own as a prop
(`--prop 3d/chara/mini/head/mchr0001_00/pfb_mchr0001_00_face0`) by **two** builds that can run headless — UmaViewer
3.5 hotfix and AgemaViewer 3.6-dev.4 — comes out at 532 vertices / 384-145-3 both times, as it does under eight exporter
option combinations (`--morph-name-mode 0/1`, `--no-extra-morphs`, `--texture-variants`, `--no-outline-normals`,
`--plain-materials`, `--a-pose`, default). So the axis is not the viewer version and not an export option available
here. The report's open question stands, narrowed: it is the **game data version** the export was made from (a
different `pfb_mchr0001_00_face0`, in the same shape a costume variant would take), or a pipeline that is not this
viewer at all. Whichever it is, the residue rule does not depend on the answer, because it identifies the piece by
being mouth geometry rather than by where an export happened to put it.

**Do not try to widen the version axis by running older builds.** The builds from before this fork's CLI (the July
`Downloads\UmaViewer`, `unity_builds\UmaViewer-3.2`, `uma_build\…1027`) answer no command line at all: `--prop … --out
…` is ignored, the viewer opens its normal window and stays there — the tell is a log that reaches `Initialize engine
version` with no `[UmaHeadlessExport]` line, and three such processes had to be killed by hand. Their version axis can
only be read off files that already exist, which is what the table above does: the exporter is named in each pmx's own
comment (`Generated by UmaViewer <version>`).

## The gate

`Tools/verify_mini_uma.py` in the viewer repository. Four questions per model, and each of them can say no:

1. the add-on's ring table and the probe's are the same fifty pairs;
2. the deletion planned on the shipped mesh is the fifty ring vertices and nothing else;
3. the same fifty vertices *by atlas place* after the vertex order is shuffled;
4. with `bpy.ops.uma.fixmini` run over the shuffled model, the rings are gone and every other face0 vertex is still
   there (positions compared within 1e-4, the operator's own weld distance).

Run over the 15 models plus one full-size model - **62 checks** - all green. Against the pre-fix source all 62 go red;
46 of those are the planner and the ring table not existing, and the ones that matter on their own are the end-to-end
runs, which leave **42 to 47 of the 50 ring vertices in place**: 42 on one model, 45 on four, 46 on four, 47 on six. A model with no `_face0` part (a full-size uma) is refused with a report rather than edited, which is new:
measured on `gold_ship_upgraded.pmx`, the pre-fix operator raised `RuntimeError: ... Context missing active object`
there instead.

The other half of "keep the old behaviour where it was right": the whole fleet was run through the operator before and
after the change and the results compared - objects, material sets, vertex counts and every vertex position to 1e-6.
**14 of 14 comparable models are identical.** (`gold_ship_upgraded.pmx` is the fifteenth file and is not a mini; the
two `special_week_スペシャルドリーマー.pmx` exports - `Desktop\chibis` and `Desktop\machans_final_sunrise` - share a
file name, so the comparison sees them as one.)

`Tools/probe_mini_uma.py` is the measurement instrument behind every number above, and it prints them:

```powershell
python Tools/probe_mini_uma.py D:\exports\chibis              # the fleet table, no Blender
blender --background --factory-startup --python Tools/probe_mini_uma.py -- D:\exports\one.pmx --permute
```

## Still fragile, and why it was left alone

* **Which mouth piece is dropped is not stated.** `fixnormal` separates the mouth into loose parts and deletes
  `bpy.context.selected_objects[-1]`, i.e. whichever object Blender created last. Measured on every mini here: the
  **50**-vertex piece survives and the **100**-vertex one is deleted, which is the intended half — but nothing says so,
  and a mouth whose parts come out in another order would keep the wrong one. On a layout-B file the pair is 68 and 50,
  and the same expression would pick between them by creation order.
* **`fixuv`'s constants** (`v += 0.885`, `u = (u - 0.804) * 1.8`) are placed for the same shared atlas. They are not
  uv-derived, so a different face prefab moves the mouth off the skin disc without a word.
* **`fixblush` edits `materials[0]`** of the `_cheek` object and looks nodes up by the names mmd_tools gives them; a
  model whose cheek carries the shader library's material instead gets a `None` node and an exception, not a report.
