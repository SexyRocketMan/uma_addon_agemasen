# The cheek blush: what the game does, what we do, and what a fix has to solve

Handoff for anyone picking up the blush. See also [`DECAL_BLENDING.md`](DECAL_BLENDING.md), which compares Unity's blend functions with
Blender's, collects every solution that has been tried (including the ones that failed), and specifies the
compositor route that is the only exact one.


## Decision: a hand-made blush texture ships with the add-on

Settled with the community after the analysis below: rather than require a compositor setup, the add-on
**ships a hand-authored blush map** and draws the cheek with it. Nothing about the game's blend has to be
reproduced, because the map carries its own transparency - it is an ordinary alpha-blended decal, which is the
one thing Blender does well.

Why it wins:

* **cheap and robust** - no view layers, no separated object, no scene-level compositor tree, no dependence on
  how the user renders; it works in Material Preview, the viewport and F12 alike;
* it is an *asset*, so it can be improved without touching code, and artists can iterate on it directly;
* it removes the resolution ceiling as a side effect: the game's map is 128x128 (`cheek0`) or 256x256
  (`cheek1`), and a hand-made map only has to share the **UV layout**, not the resolution.

What it means for implementation, when it lands: the decal material binds the shipped image instead of the
exported `tex_chr1001_00_cheek0.png`, and the `blend=multiply` token stays as the explanation of *why* (so a
consumer that does have a composer could still do it exactly). The hand-made map must be painted in the cheek
map's UV space, or it will not line up with the face.

The compositor route is kept in `DECAL_BLENDING.md` as the reference for **why** the game cannot be reproduced
by blending alone - not as a plan.

Handoff for anyone picking up the blush. See also [`DECAL_BLENDING.md`](DECAL_BLENDING.md), which compares Unity's blend functions with
Blender's, collects every solution that has been tried (including the ones that failed), and specifies the
compositor route that is the only exact one. Written after two attempts were reverted, so it records the failures
as carefully as the facts: the point is to stop the next person repeating them.

## What the game does

The cheek is a **decal part** (`M_Cheek`) drawn by a shader the viewer maps to `MultiplyCheek`
(`UmaContainerCharacter.cs:962`). Two consequences that matter:

* its map is a **multiply** overlay - white where the face shows through, and only *drops the green and blue
  channels* where the blush is. It has no alpha. The whole picture is a small channel drop, not a painted
  colour;
* it is **not one map**. `_CheekRate` on that material is fed by up to three textures, one per axis of the
  `Cheek_Ctrl` locator (`FaceDrivenKeyTarget.InitializeExtra`, `FaceDrivenKeyTarget.cs:209-256`):

  | locator axis | texture | on character 1001 costume 00 |
  |---|---|---|
  | `ScaX` | `cheek0` | shipped |
  | `ScaY` | `cheek1` | shipped |
  | `ScaZ` | `cheek2` | not shipped |

So "the blush" is a *strength* the game picks, not a single picture.

## The two maps, measured

Exported from character 1001 costume 00 (`Texture2D/` beside the pmx), measured in Blender:

| map | resolution | strongest drop | share of texels with any blush | mean drop where it blushes |
|---|---|---|---|---|
| `tex_chr1001_00_cheek0.png` | 128 x 128 | **5.1%** | 11.4% | 3.0% |
| `tex_chr1001_00_cheek1.png` | 256 x 256 | **16.1%** | 17.6% | 5.7% |

**They are not "low quality" and "HD".** `cheek1` has four times the texels *and* a three times stronger drop:
it is the strong blush, `cheek0` is the faint one. That difference is the most useful lead in this document -
see "leads" below.

## Mini uma versus big uma

| | mini | big |
|---|---|---|
| how many maps | **one** - `MiniHeadTextures.Load(t => t.name.Contains("cheek"))`, `UmaContainerCharacter.cs:876-880` | up to **three**, swapped by the `Cheek_Ctrl` locator axes |
| what drives it | nothing; it is simply the map | `_CheekRate` fed per axis, so the game can choose a strength |
| how "Fix mini umamusume model" fixes it | `AddonOperators.FixMini.fixblush` (`AddonOperators.py:700-747`): finds the `_cheek` object, takes `materials[0]`, and **edits mmd_tools' own material** - a `MULTIPLY` Mix node (factor 1, second colour `(1, 0.799, 0.597)`, clamped) with the map as `Color1`, plus a colour ramp of the map's own value (white at 0.85, black at 1.0) into the shader's `Base Alpha`; the multiply result goes to `Base Tex` | n/a |

The recipe is the same idea our exporter's old bake used, done live: **the map's value becomes the alpha**, so
the white "no blush" area is what turns transparent. What differs for a big uma is *which material it lands
in*: in Blender a big uma's cheek is drawn by this add-on's library material (`Uma Decal`: map x tint into an
emission, alpha blended), not by mmd_tools' MMD shader, so `fixblush` cannot be pointed at it unchanged - it
edits node names (`mmd_base`, `mmd_sh`) that a `Uma Decal` material does not have.

## What the exporter writes now

* The game's maps, **exactly as shipped** - no alpha-only bake any more (exporter commit `ee44ea7`). The
  deployed cheek therefore shows the game's white-background map, which is the state we are in.
* `blend=multiply` in the cheek material's comment: "this part is meant to be multiplied, not alpha blended".
* `morph=Cheek_Ctrl:Texture:ScaX:_CheekRate,ScaY:_CheekRate` on that material: the game's axis-to-texture
  binding, and it is the *only* place the cheek0/cheek1 pairing is written down.
* A `Cheek_Blush` deploy vertex morph, which is what shows the part at rest hidden / deployed.

**`cheek0` is the map wired as the material's main texture, and `cheek1` is exported but unused**: nothing in
the add-on implements the `morph=` Texture bind, so the strong blush is in the folder and never shown.

## What the add-on does with it now

Nothing special, on purpose. The cheek gets the library's `Uma Decal` like any other decal: `map x tint` into
an emission, alpha blended, `tint` = white. Because the map has no alpha, the deployed cheek is opaque - a white
sheet with the faint blush in it. That is the current, accepted state.

## The two attempts, and why they failed

Both are in the history with their numbers (addon commits `b8c3740`, `1e81683`; reverted in `5df7da3`,
`0754c2d`). They are worth reading before trying a third.

**Attempt 1 - ramp only** (`alpha = ramp(map value)`, white at 0.85 to black at 1.0). **Result: white.** The
decal material's tint is `(1, 1, 1, 1)`, which is right for its other users (an eye manga or a tear carries its
colour in its map). A multiply map does not: it is white plus a 5% channel drop. `map x white = white`, so the
ramp made a *colourless* haze transparent in the right places.

**Attempt 2 - ramp + the mini-fix rose tint** `(1, 0.799, 0.597)`. **Result: skin coloured.** Two reasons, both
measurable:

* the tint then *is* the colour, and a skin tone is not far from `(1, 0.8, 0.6)` over the cheek area, so at low
  alpha it reads as skin;
* at low alpha is the only place it lands: the ramp put the deepest `cheek0` texel (luminance 0.954) at **0.31
  alpha**. A 5% drop is simply not much to build an opaque blush out of.

Measured result of attempt 2 on the deepest `cheek0` texel: emits `(1.0, 0.752, 0.567)`, and over a
`1.0 / 0.94 / 0.94` skin texel that darkens the face 6.1% in green and 12.1% in blue - green right, blue twice
the game's drop, i.e. too warm.

## Why Unity can do it and Blender cannot (the question worth answering first)

**Unity does it in the shader, against the framebuffer.** ShaderLab lets a shader choose the blend *function*,
not just an alpha: `Blend DstColor Zero` computes `src x dst`, which is a multiply against whatever is already
in the framebuffer. That is what the game's cheek shader does: the asset is literally
`charactermultiplycheek.shader` (`UmaAssetManager.cs`, loaded from the bundle - the literal `Blend` line is
inside the bundle and cannot be read from this repo, so the evidence is the asset's name and the standard
recipe), so the game draws the cheek as a separate mesh after the face and the GPU multiplies them. Nothing needs to know the face's colour; the blending
hardware has it.

**Blender's material system has no blend functions.** Measured on 5.2: `material.blend_method` offers
`OPAQUE / CLIP / HASHED / BLEND`, `material.surface_render_method` offers `DITHERED / BLENDED`, and the only
mixing node is `MixShader`, which mixes a surface *with transparent* - the "over" operator. A Blender surface
shader also cannot read the framebuffer, so "multiply whatever is behind me" is not expressible as a material
at all. (Blender 2.7x had material blend modes including Multiply; 2.8 removed them, and the replacement EEVEE
Next reduced the options further.)

So the three ways to get a multiply in Blender, and what each costs:

| route | exact? | cost |
|---|---|---|
| **compositor**: the decal on its own view layer or pass, then a `Mix` node in `Multiply` mode over the character | yes, per pixel - this is the real equivalent of `Blend DstColor Zero` | it is a render pipeline, not a material: nothing shows in Material Preview, the decal has to be isolated (a view layer, or an object/pass index), and the node tree becomes part of the deliverable |
| **fold it into the face material**: sample the cheek map inside the *face* shader and multiply the albedo | yes | the cheek map and the face atlas are different parameterisations - see below - so this needs the cheek map baked (or projected) into the face's own UV space first |
| **alpha approximation**: emit the map's colour with alpha | **no**, by construction (algebra below) | cheap, and wrong in a way that depends on the skin underneath it |

**The UV situation, measured on character 1001 costume 00**: mmd_tools imports the model as **one mesh** with
27 material slots and six UV layers, so the cheek decal is not a separate object with its own parameterisation -
it is a set of faces in the same mesh whose `UVMap` coordinates point into the cheek map while the face's point
into the face atlas. That is why an analytic mapping from one to the other failed (about 42 UV units of residual
on a 0..1 map), and why the workable version of "fold it into the face" is a **bake**: render the cheek map from
the decal faces into the face's UV space, then multiply it in the face shader. That was tried before and
shelved as "ugly - a 128x128 multiply sprite magnified to 512x512" - but that verdict was reached while the
*weak* map was the only one in play. `cheek1` is 256x256 with a drop three times stronger (see the table
above), so a re-bake with it is worth re-measuring rather than assuming the old verdict still holds.

## Why this is genuinely hard

Alpha blending computes `out = face x (1 - a) + emit x a`. To reproduce the game we need
`out = face x map`. Substituting: `emit x a = face x map - face x (1 - a)`, so

```
emit = face x (map - 1 + a) / a
```

**The emitted colour depends on the face colour underneath**, which an alpha-blended decal cannot read. Pick
`a = 1 - map` and every emitted channel must be **0** (black) - exact, but alpha is a single float, so all three
channels darken together: the red channel would drop with green and blue, turning the blush grey rather than
pink. There is no alpha-blended colour that reproduces a per-channel multiply; the tinted approximations only
vary in how wrong they are - see the renderer table above for why there is no blend-function shortcut.

## Leads, in the order I would try them

1. **Use `cheek1`, not `cheek0`.** The strong map drops 16.1% instead of 5.1%, so the same luminance ramp lands
   near **0.85 alpha** instead of 0.31 - the tint stops being the whole colour and the map's own shape comes
   through. This costs nothing to try and may be most of the answer. (It also needs the three-map swap to be
   meaningful: see 2.)
2. **Implement the `morph=` Texture bind for the cheek.** The token already names `ScaX -> _CheekRate` and
   `ScaY -> _CheekRate`; a consumer can switch the image on the decal's texture node from a single `Cheek`
   property, which is how the game chooses a strength. That is a small driver job, and it is the only way the
   second map is ever seen.
3. **Darken per channel instead of alpha blending.** Anything that multiplies the *face* - a render layer and a
   compositor multiply, or a shader that reads the face (EEVEE Legacy `Shader to RGB`, render passes) -
   reproduces the game exactly. It costs a render pipeline, which is why it is not the default path for a
   modelling add-on.
4. **Bake the blush into the face texture** - the mathematically clean route, and where this went before: it was
   shelved because the cheek map has its own UV parameterisation, and mapping one onto the face atlas measured
   ~42 UV units of residual on a 0..1 map (see the exporter's `HANDOFF_OPTIONS_AND_RELEASE.md`, "Shelved").
   Anyone reopening this should start by re-measuring that, not by assuming it.

## Where the code is

| what | where |
|---|---|
| the mini fix this document is built around | `uma_addon/addons/uma_addon/operators/AddonOperators.py`, `FixMini.fixblush` (~line 700) |
| the decal material a big uma actually wears | `uma_addon/addons/uma_addon/operators/Umashader.py`, `apply_decal_material`; the library master is `Uma Decal` in `operators/shaders/Umashaders-0.2.6.blend` |
| the game's `_CheekRate` wiring | `UmaViewer-PMX-Export-Patch` `Assets/Scripts/umamusume/Gallop/FaceDrivenKeyTarget.cs:209-256` |
| what the exporter writes and why | that repo, `docs/PMX_EXTENSIONS.md` (`blend=multiply`, `morph=`) and `docs/EXTRA_MORPHS.md` |
| the reverted attempts | addon commits `b8c3740`, `1e81683`; reverts `5df7da3`, `0754c2d` |

## How to look at it

```powershell
# export once (character 1001 costume 00 is the reference), then in Blender:
#   File > Import > MMD model  -> the pmx
#   run the add-on's Shading    -> the cheek becomes "mtl_chr1001_00_cheek [decal]"
#   set the Cheek_Blush shape key to 1   -> the decal is deployed so it can be seen
```
The cheek part is collapsed inside the head at rest (that is what the deploy morph is for), so a screenshot
without setting that key to 1 shows nothing and reads as "the blush is missing".
