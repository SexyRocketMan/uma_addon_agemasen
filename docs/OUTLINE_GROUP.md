# The `Uma Outlines` geometry group, node by node

`docs/OUTLINES.md` describes this group as one chain - `Named Attribute ("UV3") → the green channel → a view ray →
an offset` - and for a long time that reading was enough, because the only thing the add-on did with it was swap a
direction. It is not what the group is. The node tree the modifier actually runs has **82 nodes and 98 links** (92
and 108 once the add-on has wired its two mechanisms in), it sums **two** offset terms rather than one, and every
input it exposes is inert. This document is the census, the attribution that follows from it, and the two defects
that reading it made visible.

The one stage this census does not look at is the output - `Geometry to Instance` into `Join Geometry` - and that is
where Blender 5.3 crashes when Edit Mode is entered with a UV editor open: the result carries instances, the edit cage
is derived from the evaluated geometry set, and it comes back null. `docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md` has
the bisection, the one-node fix, and the guard Blender itself needs.

Everything here is measured on `1030_00_with_outline_normals.pmx` (Rice Shower, costume 00, 12,103 vertices, one
shaded mesh) and is re-runnable - see *Reproducing this* at the end for the exact commands. The raw reports are
committed beside it in the viewer checkout under `docs/evidence/`.

## The interface, and what each input really does

Fourteen sockets, and the interesting column is the last one - what changing the input does to the shell's
displacement (`|d|` per vertex, measured):

| socket | identifier | type | default | effect when changed |
|---|---|---|---|---|
| Geometry | `Input_0` | Geometry | - | the model, and the shell is built from it |
| Thickness | `Input_11` | Float | 0.35 | **nothing measured**: 0.35, 2.0 and 6.0 all gave mean \|d\| 0.002710, max 0.003434, identical to five decimals |
| Camera | `Input_13` | Object | None | **nothing measured** in the shading path - the group has it wired, but see *the view-ray term*, below, for where it lands |
| Depth Offset | `Input_15` | Float | 1.0 | **nothing measured**: 0.0 and 1.0 identical |
| Outline Material | `Input_18` | Material | `Uma Outline Material.002` | changes the shell's paint, not its shape |
| Enable Distance Scaling | `Input_14` | Bool | False | nothing measured |
| Enable Distance Clamp | `Input_19` | Bool | False | nothing measured |
| Min / Max Distance Size | `Input_20` / `Input_21` | Float | 0.0 / 10.0 | nothing measured |
| Only Depth Offset | `Input_22` | Bool | False | gates the merge and the normal term's ×1/×0; **no effect on \|d\|** with the camera set |
| Face | `Input_24` | Object | None | a second geometry joined into the shell's source |
| Value | `Input_26` | Bool | False | nothing measured |

The add-on adds two of its own, both booleans defaulting to 1 so a file can be handed on with either half off:
`Cut Shell At Material Cutouts` (`Socket_0`) and `Use Exported Outline Normals` (`Socket_1`).

**Why the inputs are inert** is the finding, not a curiosity: they all feed the *direction* term, and the direction
term is a fraction of the shell's movement (below). A dial that turns 3% of a displacement looks broken because it
is.

## The two terms

The offset is `Vector Math.008` (an **ADD**), and its two inputs are:

```
                           +-- Vector Math.009  (x NOT Only Depth Offset)
                           |     <- Vector Math.001  (direction x Value x width-chain)
  Set Position.001.Offset -+           <- Vector Math.002  <- UMA_OutlineNormals Switch
                           |                             |     False = Normal, True = the exported set
                           |                             +---  <- Value   (a constant)
                           |           <- Combine XYZ  ((c, c, c) from the colour/width chain)
                           |
                           +-- Vector Math.005  (x (g, g, g))
                                 <- Vector Math.007  (NORMALIZE)
                                 |     <- Vector Math.004  (Position - Object Info(Camera).Location)
                                 +---  <- Combine XYZ.001  ((d, d, d) from Depth Offset / 10 x 0.5
                                                            and Named Attribute("UMA_OutlineWidth").Green)
```

So: **term A** is a direction times a width; **term B** is the *unit view ray* times a scalar built from the width
attribute's green channel and `Depth Offset`. The group adds them and moves every vertex through the shell branch
by that sum. `Flip Faces`, `Set Material` and the cutout's `Set Material Index` all sit downstream of it.

## Which term does the work: attribution by cutting links

Setting inputs changed nothing, so the links were cut instead - one at a time, each restored afterwards. Measured on
the character with the add-on's own wiring in place but before the offset replacement described below:

| experiment | mean \|d\| | direction coherence | cos to the vertex normal | cos to the view ray |
|---|---|---|---|---|
| as the add-on leaves it | 0.002710 | **0.917** | **-0.003** | **+0.901** |
| cut term B (the view ray) | 0.000596 (**22%**) | 0.999 | +0.087 | -0.038 |
| cut term A (the direction) | 0.002668 (98.5%) | 0.920 | -0.024 | +0.928 |
| zero the width attribute's green | **0.000000** | - | - | - |
| camera 30× further away | 0.002593 | 1.000 | -0.058 | +1.000; **88.4%** of vertices changed by more than 10% of their own displacement |

Read the first row as the answer to "why does it look like a shadow rather than an outline": the shell moves as **one
translation** (coherence 0.917, where 1.0 is a single vector and 0.0 is a set of directions), that vector points along
the **view ray** (+0.901) and not along the surface normals (-0.003). Term B is 78% of the movement; the direction
term contributes 0.0006 units on a 1.65-unit model, i.e. 0.036%, which is why nothing about the direction - not the
exported set, not the mesh normal, not the switch - made a visible difference.

Two more facts fall out of the same table:

* **the width attribute drives everything.** Zeroing its green channel stops the shell dead. That attribute is the
  add-on's own (`contain_outline` writes the game's `edge weight x COLOR0.x` into it, per corner, mean 0.266 on this
  character, 17.9% of corners zero), so the *library's* arithmetic and the *add-on's* width are the same number used
  two different ways;
* **the camera is in the offset**, by construction - `Position - Camera.Location` - which is why the outline only
  looked right through the scene camera and why moving the camera changed 88.4% of the displacements.

## What the group was for

This is a workaround, and the measurements say so plainly: there is no direction anywhere in the shipped tree that
comes from the model. Term B slides the hull along the view ray by a distance taken from a colour channel, which is
what a person does when the data they need - a second normal set - is not in the export. The game does not do this:
its `Outline` pass displaces along the authored normal set and injects the result **in clip space after the MVP**,
with no camera position anywhere in it (`docs/OUTLINES.md` § *What the shipped binary proves*).

So the group's arithmetic was never going to become an outline by tuning. It had to be replaced, which is what the
add-on now does - behind the switch that was already there.

## What replaces it

`replace_outline_offset()` (in `operators/Umashader.py`) points `Set Position` at `direction x width x Thickness`
instead of the sum, and cuts zero-width faces out of the shell:

```
  export = exported set (UV4/_UV4) -> normalized            (the mechanism docs/OUTLINES.md describes)
  width  = Named Attribute("UMA_OutlineWidth").green        (the game's edge weight x COLOR0.x)
  offset = export x (width x Thickness x 0.03)

  Set Position.Geometry <- Delete Geometry(face, width < 1e-6 AND the switch)
  Set Position.Offset   <- Switch(False = the library's sum, True = the offset above)
```

Both halves hang off `Use Exported Outline Normals`, so **with the switch off nothing changed**: the sum keeps its
shipped inputs, the delete evaluates to false, and the displacement is byte-identical (asserted by the gate).

Measured on the same character, before and after:

| | before | after |
|---|---|---|
| direction coherence | 0.934 | **0.081** |
| cos to the exported set | +0.071 | **+0.961** |
| cos to the view ray | +0.036 | +0.045 |
| cos to the vertex normal | +0.096 | +0.860 |
| \|d\| / width | - | **0.01037** against the constant 0.01050 |
| shell vertices moving | 6375 of 6375 | 5433 (the zero-width faces are gone) |
| camera moved 30× | 88.4% of displacements change | **0.000000000** |

The last two rows are the user-visible half: the shell now expands, and it no longer depends on a camera, so the
viewport and a render can agree.

**Why `Thickness` is the width dial.** It has been inert all along (0.35 / 2 / 6 identical), it is already exposed
in the modifier panel, and it now multiplies the game's per-corner width - so the dial that looked like it should do
this actually does. `OUTLINE_OFFSET_SCALE = 0.03` fixes the scale so that a brow (width 1.0) moves 0.0105 units on a
1.65-unit model and the body (0.325) moves 0.0034: the same order as the translation the shipped group produced
(mean 0.0027), so the line's thickness reads the same and only its *direction* changed.

**What is still out of reach** is unchanged from `docs/OUTLINES.md`: the game's line is injected in clip space and
scaled by `0.5 * _GlobalCameraFov + 0.75`, so its thickness is screen-constant. A node group has no projection
matrix, so a world-space offset gives a thickness that varies with the surface's angle to the viewer.

**v2, and how it was checked.** The two mechanisms now live in the library as sub-groups (`Uma Outline |
Cutout`, `Uma Outline | Exported Offset` and the two they nest), and the group built on them from scratch -
`Uma Outline v2` - is 9 nodes and 8 sockets where this census read 65 and 17. Two A/Bs say it is the same
shell: every evaluated vertex position and every polygon's material index identical, on a fresh `extraUV=4`
export and on an UmaViewer 2.1.33 one; and now the picture as well - **0 differing pixels** at three
framings on 1038/26, against a control that differs by 24,365, so the shell is in both. Both measurements
and the harness live in the viewer checkout: `docs/STATIC_OUTLINE_GROUP.md` and its
`docs/evidence/outline_v2_render_ab.txt`.

## The silent defect this census found

The direction chain was being rewired against the add-on's back, on every run. `contain_outline` runs **after**
`point_outline_at_normals` in the shading operator, and `point_outline_group_at()` points *every* attribute-reading
node in the group at the width attribute - including the direction nodes, which had just been pointed at `UV4`. The
result, measured on the character: the shell moved `(+0.00, +0.00, +1.00)` for **5016 of 5433** displaced vertices,
with the *magnitude* still exactly right (\|d\| / width = 0.01027). `UMA_OutlineWidth` holds `(0, width, 0)`, and the
add-on's mapping `(-x, -z, y)` of that is `+Z`: a direction silently replaced by a width.

It is the most expensive shape of defect this project has - nothing raised, the outline still looked like an
outline, and the only symptom was "it looks a bit odd". Two things now stand between it and a quiet return:

* `point_outline_group_at()` skips anything named `UMA_OutlineNormals*` or `UMA_Cutout*`;
* the gate asserts it: *the containment step leaves the direction nodes alone* (`Tools/verify_outline_direction.py`,
  which reads the nodes' `Name` sockets back after calling the retarget function).

## Reproducing this

All three probes are in the viewer checkout, and each prints the numbers above. They take a pmx, so the model has to
have been exported with `--outline-normals` for the direction half to exist:

```
# the census: interface, nodes, links, and the two displacement statistics
blender --background --factory-startup --python Tools/probe_outline_group.py -- <model.pmx> <out.txt>

# the attribution: mute one node at a time (Blender's mute passes a node's first input through, so read the
# pass-through column as "this node's own arithmetic removed", which is why the cuts in the table above were done
# by removing links instead)
blender --background --factory-startup --python Tools/probe_outline_offset_terms.py -- <model.pmx> <out.txt>

# the field: which direction the shell moves, per vertex, against every candidate we can name
blender --background --factory-startup --python Tools/probe_outline_offset_field.py -- <model.pmx> <out.txt>
```

`Tools/probe_outline_group.py` also walks the branch upstream of `Set Position`, which is how "the offset sits on the
shell copy, not on the model" was established before anything was spliced into it.

## Looking at it

Two renderers in the viewer checkout answer the visual half, because the numbers only convince someone who already
believes them:

* `Tools/render_shell_compare.py <model.pmx> <dir>` paints the shell flat green, makes every other material
  see-through, and renders it with the switch off and on. **Before**, the green hull is the model's own silhouette
  with the eye showing through it - the hull sits *on* the surface, because a view-ray translation of 0.0027 units
  does not expand anything. **After**, the silhouette is uniformly larger, the eye is covered, and `Thickness` 4.0
  inflates it further - something the shipped path cannot do at all, `Thickness` being inert;
* `Tools/render_export_normal_maps.py <model.pmx> <dir>` puts the two normal sets side by side as `n * 0.5 + 0.5`
  RGB plus an angular-difference strip: measured on 1030, 12,103 vertices, the set is usable on **99.4%**, the
  median angle between the two normals is **19.0°**, 48.9% are within 18° and **27.3%** beyond 45° - concentrated
  where the game adjusts a silhouette (hair tips, hands, skirt edges, shoes).
