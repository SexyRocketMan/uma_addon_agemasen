# Setting up the outlines without the add-on

The outline is one geometry-nodes group and one material. This is how to wire them by hand, on any `.pmx` you have
already imported and shaded - no add-on, no scripting.

The library `Uma Outlines` carries both mechanisms itself, behind four switches, so a file shaded by the add-on and a
file wired by hand run the same nodes; the add-on's contribution is the data (the attributes, the material slots and
the switch values), not the graph. `docs/STATIC_OUTLINE_GROUP.md` in the exporter checkout has the measurements.

## What you need

| piece | where |
|---|---|
| the group `Uma Outlines` | `operators/shaders/Umashaders.blend` - *File ▸ Append ▸ (that file) ▸ NodeTree ▸ Uma Outlines*, which brings its three sub-groups (`Uma Outline \| Cutout`, `Uma Outline \| Exported Offset`, and the `Direction` / `Width` groups inside the second) |
| the shell's material `Uma Outline Material` | the same file, *Material* |
| a mesh with materials | your imported character; the group reads each material's own texture, so the model's textures should sit beside the `.pmx` |

## The five minutes

1. Select the character mesh and add **Geometry Nodes** (`Add Modifier ▸ Generate ▸ Geometry Nodes`).
2. In the modifier, put **`Uma Outlines`** in the node-group field.
3. Set the modifier's inputs:
   - **Camera** - the scene camera. Without it the shell offsets away from the model's origin and comes out huge.
   - **Outline Material** - `Uma Outline Material`. The shell is drawn with this one material; the per-mask copies the
     cut needs are made from it in step 4.
   - **Thickness** - `0.1` to start.
   - **Depth Offset** - `0` to start. It scales the library's view-ray term, which has nothing to do with the
     outline's direction.
4. The four switches, all **off** until you turn them on, and each one only does something if the mesh carries the
   data it reads (step 5):

   | switch | on means | reads |
   |---|---|---|
   | `Cut Shell At Material Cutouts` | the shell gets a material per face and is cut where that material's own mask is a hole | `uma_shell_slot` |
   | `No Shell On Transparent Materials` | a blended part (a veil, a sheet) gets no shell at all instead of a hull you can see through | `uma_shell_slot` = -1 on those faces |
   | `Use Exported Outline Normals` | the shell is pushed along the game's own outline normal set instead of the mesh's normals | `UV4` + `_UV4` |
   | `Use Exported Width` | the line width is the game's own per-corner width instead of the modifier's constant | `UMA_OutlineWidth` |

   With all four off you get the straightforward outline: a hull, pushed along the mesh normals, no cut. That is the
   look upstream's library gives and it is a fine place to start - turn a switch on when the data below is there.

5. **The data, if you want the game's look.** These are mesh attributes the exporter's own pipeline writes; without the
   add-on you write them yourself (`Object Data ▸ Attributes`, or a Python line each):

   | attribute | domain / type | what a value means |
   |---|---|---|
   | `uma_shell_slot` | FACE, INT | the object's **material slot** the shell should wear on that face - the plain shell's slot, or the slot of a per-mask copy of `Uma Outline Material`; `-1` means "no shell here" |
   | `uma_cutout` | CORNER, FLOAT | `1` on the faces whose material may cut the shell; `0` elsewhere. It stops one material's mask cutting another material's faces |
   | `UMA_OutlineWidth` | CORNER, FLOAT_VECTOR | the line width per corner in **green**; use `(0, w, 0)` |

   The cut itself lives in the material, not in the geometry: for each mask you make one copy of
   `Uma Outline Material` whose transparency is forced on where the mask says the surface is a hole, and put that copy
   in the object's slot list. `docs/OUTLINES.md` has the arithmetic and why it is a material test rather than deleted
   faces.

## What it looks like

The group, with the two mechanisms as sub-groups (69 nodes at the top level, the other 90-odd inside them):

![the whole group](images/outline_group_static_top.png)

The exported normal set, which is the half that reads `UV4`/`_UV4` and the width attribute:

![the exported offset stage](images/outline_group_exported_offset.png)

The cutout half, which reads `uma_shell_slot` and both switches:

![the cutout stage](images/outline_group_cutout.png)

## When it does nothing

- **No shell at all**: no Camera, or `Thickness` at 0, or (with `Use Exported Width` on) a mesh whose
  `UMA_OutlineWidth` is absent - it then reads 0 everywhere and the group drops every face.
- **A line with no cut**: `Cut Shell At Material Cutouts` on but no `uma_shell_slot`, which reads as slot 0 - every
  shell face then wears slot 0's material.
- **A hull filling a see-through part**: `No Shell On Transparent Materials` off, or the blended faces not marked `-1`.
- **A thin line that breaks at hard edges**: the model was exported without the outline normal set, so
  `Use Exported Outline Normals` has nothing to read. Re-export with it on; there is no way to add it afterwards.
