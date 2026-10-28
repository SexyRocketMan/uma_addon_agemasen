# Decals that multiply: how the game draws them, why Blender cannot, and the one route that works

## Status: this is not planned work any more

The community's decision is to **ship a hand-made blush texture with the add-on** instead of requiring a
compositor setup - cheaper, robust, and it works in every view mode. `BLUSH_INVESTIGATION.md` carries the
decision and what it implies. Everything below is kept because it explains *why* blending alone cannot
reproduce the game, which is what any future attempt has to start from - read it as analysis, not as a queue.

The cheek blush is drawn by the game as a **multiply** overlay. Blender's material system has no multiply, so
every approximation we tried failed in a predictable way, and the compositor is the only route that reproduces
the game. This document fixes the findings, the failures, and the design, so the work does not restart from
memory.

## Why it matters

The cheek is a decal part, hidden at rest (collapsed inside the head) and shown by the `Cheek_Blush` deploy
morph. In the game it is a soft blush. In Blender, drawn as the library's `Uma Decal` - map x tint into an
emission, alpha blended - the deployed part shows the game's white-background map as a **white sheet** with a
faint tint in it. That is the whole symptom, and it is not a bug in the import: it is an unsupported blend.

## How Unity does it

ShaderLab lets a shader pick the blend **function**, not just an alpha. `Blend DstColor Zero` computes
`src x dst` - a multiply against whatever is already in the framebuffer - so the cheek is a separate mesh drawn
after the face and the GPU multiplies the two. Nothing in the shader needs to know the face's colour; the
blending hardware has it.

The game has exactly one such decal shader (measured from a material dump of character 1001 costume 00):

| decal material | game shader | kind |
|---|---|---|
| `mtl_chr1001_00_cheek` | `Gallop/3D/Chara/MultiplyCheek` | **multiply** - needs a framebuffer blend |
| `mtl_eff_chr_emo_eye_000` … `_003` | `Cygames/Effect/ZIgnore/TransparentZIgnore` | transparent (alpha), plus no depth test |
| `mtl_chr1001_00_tear`, `mtl_chr_tear000/001` | `Gallop/3D/Chara/UnlitTear` | transparent (alpha), unlit |

So **the cheek is the only decal that needs this work**. The eye manga and the tear cards really are alpha
decals; the add-on's treatment of them is already correct in kind.

(Literal `Blend` lines are not in this repository - the game's shaders live in the asset bundle. The asset name
and the standard recipe are the evidence; the shader-to-viewer mapping is `UmaContainerCharacter.cs:960-990`.)

## Blender's side, measured

On 5.2: `material.blend_method` offers `OPAQUE / CLIP / HASHED / BLEND`, `material.surface_render_method`
offers `DITHERED / BLENDED`, and the only mixing node is `MixShader`, which mixes a surface with a
*transparent* shader - the "over" operator. A surface shader also cannot read the framebuffer. Blender 2.7x had
material blend modes including Multiply; 2.8 removed them. There is therefore **no way to express "multiply
whatever is behind me" as a material**.

The algebra says why an alpha decal cannot fake it. Alpha blending computes `out = face x (1 - a) + emit x a`,
while the game computes `out = face x map`. Solving for an emitted colour:

```
emit = face x (map - 1 + a) / a
```

The emitted colour depends on the **face colour underneath**, which the decal cannot read. Choosing `a = 1 - map`
makes every channel of `emit` zero (black), which is exact - but alpha is one float for three channels, so the
red channel darkens along with green and blue and the blush turns grey instead of pink.

## What has been tried, and what it cost

| attempt | outcome | why |
|---|---|---|
| alpha ramp from the map's own value (the recipe the mini-fix uses) | **white** | the decal material's tint is white and a multiply map carries no colour of its own; `map x white = white` |
| ramp + the mini-fix rose tint `(1, 0.799, 0.597)` | **skin coloured** | the tint becomes the whole colour, and the ramp only reached **0.31 alpha** at `cheek0`'s deepest texel - a 5% drop is not enough to build an opaque blush from |
| bake the map into the face texture | **shelved as "ugly"** | a 128x128 multiply sprite magnified to 512x512 - but that verdict was reached on the *weak* map; `cheek1` is 256x256 with a 16.1% drop against `cheek0`'s 5.1%, so a re-bake is worth re-measuring |
| analytic UV mapping from the cheek map onto the face atlas | **impossible** | the two are different parameterisations; ~42 UV units of residual on a 0..1 map |
| per-channel darkening in the decal | **impossible** | needs as many alphas as channels; see the algebra above |

The two shading attempts are in the history with their numbers (addon commits `b8c3740`, `1e81683`, reverted in
`5df7da3`, `0754c2d`). `docs/BLUSH_INVESTIGATION.md` is the deeper dive on the cheek itself: the maps, the
mini-versus-big difference, and the game's three-map strength swap.

## The compositor route - the only exact one

Blender cannot multiply in a *material*, but it can multiply two **images**, and the compositor has a Mix node
in Multiply mode. That is the exact equivalent of `Blend DstColor Zero`, applied after both are rendered.

What the render has to produce, and why it is exact rather than another approximation:

* the character is rendered **without** the decal (`A`), so `A` already contains the true, shaded face;
* the decal is rendered on its own (`D`) - our `Uma Decal` is an emission, so `D` is the map's own colour;
* the compositor computes `A x lerp(white, D, decal_alpha)`, i.e. multiply by the map **only where the decal is**.
  Inside the decal that is `A x map`, which is the game's own formula.

The decal material needs no change at all for this route - the unmodified `Uma Decal` copy is exactly what the
decal layer wants, because its alpha is 1 inside the geometry and it emits the map's colour.

### What it structurally requires

1. **The decal faces have to be alone in a view layer**, and they are not: mmd_tools imports the model as one
   mesh with 27 material slots. So the cheek faces must be separated into their own object (an edit-mode select
   by material + `separate`), which keeps the shape keys with it. This is the part that changes the file.
2. **Two view layers** - the character layer excluding the decal object, and the decal layer containing only it -
   and the decal layer must render with no lighting contribution beyond its emission (it already is unlit).
3. **A compositor tree** on the scene: two Render Layers nodes, a `Mix (Mix, factor = decal alpha)` between white
   and the decal image, a `Mix (Multiply)` with the character image, into the Composite.

### The 5.2 compositor API, which differs from what most examples show

Worth knowing before writing the pass, because every one of these changed and none fails loudly:

* the compositor is a **node group on the scene**: `scene.compositing_node_group` (a `CompositorNodeTree`
  datablock), not `scene.node_tree`, which no longer exists;
* there is **no `CompositorNodeComposite`** - the output is a `NodeGroupOutput`, and it only has sockets for what
  the tree's **interface** declares, so `tree.interface.new_socket(name="Image", in_out='OUTPUT',
  socket_type='NodeSocketColor')` comes first;
* `CompositorNodeOutputFile` exposes only `format` in 5.2 (no `base_path`, no `file_slots`), and
  `OPEN_EXR_MULTILAYER` is not in the file-format enum - so writing a pass to disk for a test needs a different
  route than the usual recipes.

What this means for the design: none of it changes the plan, but the pass has to be written against the 5.x API
rather than copied from a 4.x example, and it needs a render-based test because the API itself will not
complain.

### Limits worth accepting up front

* The result shows in the **Rendered** viewport and in F12 renders, because both run the compositor - so this
  is not a render-only feature and can be judged while working. Material Preview does not run the
  compositor and still shows the white sheet, which is worth saying in the checkbox's tooltip.
* It is per **scene**, so the tree has to coexist with whatever compositing the user already has.
* Splitting the mesh is a structural change to the imported model; the add-on already does the same for the face
  (`FaceNormals.split_face_into_object`), so there is a precedent and a pattern to copy.
* If a future character ships an *additive* decal, the same tree handles it: the second Mix node's mode is the
  only thing that changes. Today nothing else needs it.

### Why a shader trick cannot avoid the object split

The obvious hope is that a material can route itself to a compositor layer, so the decal never has to become its
own object. Checked, and the hope does not survive contact with what a multiply needs:

* **AOVs** are the closest thing to routing a decal to its own compositor layer, and they **do exist in
  5.2** - an earlier version of this note said otherwise and was wrong. `bpy.types.AOV` and
  `ShaderNodeOutputAOV` exist, the pass list lives on the **view layer** (`view_layer.aovs.add()`; there is no
  `scene.aovs`), and a compositor `Render Layers` node really does expose it: with an AOV named `probe` in the
  scene, the node's outputs measure as `['Image', 'Alpha', 'probe']`. So the pipeline carries it, and a decal
  material can write its own colour into a named pass. What that pass contains is the *decal*, though - never
  the face underneath it - so it still leaves the multiply short one operand (see the paragraph after this
  list).
* **Material Index + `ID Mask`**, or **Cryptomatte (material mode)**, give a matte for the decal material. Also
  only a mask.
* **UV pass + `MapUV`** can sample the cheek map in screen space, which is a real compositor-decal technique and
  would replace the decal's own emission as the source of its colour. Still only the decal side.
* **Holdout** in the decal makes the render transparent there, which destroys the face colour instead of
  preserving it.

The reason none of them helps is not a limitation of any one node: a multiply has **two operands**, and one of
them is the shaded face *without* the decal. In Unity the blend hardware has that operand for free. In a
compositor it has to be rendered, and the only way to render "the character without those faces" is to be able
to exclude them - which a view layer can only do per object. Hence the split: it is not an implementation
shortcut, it is what makes the second operand exist.

(The one alternative is rendering the character twice into two layers with the decal hidden the second time,
which is the same work plus a second render.)

## Recommendation

Implement it as an **optional pass, off by default**, gated like the outline containment already is: a scene
property (`scene.uma_scene.compositor_decals`) surfaced as a checkbox in the UMA panel, read by the Shading
operator. Off by default because it restructures the scene (a separated object, two view layers, a compositor
tree) and only pays off in a render.

Acceptance criteria, so "done" is measurable rather than judged by eye: render the character with
`Cheek_Blush` at 1, with the pass off and on, and compare the cheek region - off, the cheek is uniformly
brighter than the surrounding face (the white sheet); on, it is darker by the map's own drop (5.1% at `cheek0`'s
strongest texel, 16.1% at `cheek1`'s) and, with the strong map wired, visibly a blush. Also: a second Shading run
must not duplicate the view layers or the tree, and the pass off must leave the scene exactly as it was.
