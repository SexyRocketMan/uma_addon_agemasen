# The 2.40 fork: what their line carries, and how to take it

Two archives arrived from the add-on's original author, built from a line that started at **2.20.0** and edited
from there. They are not this repository's line, and this repository's line is not theirs: neither tree contains
the other, and both shipped a `2.40.1` and a `2.40.2`. This page is the comparison and the plan for taking the
parts that are worth taking. It is a record of a measurement, not a merge base.

| | |
|---|---|
| their 2.40.1 | `C:\Users\user\Documents\misc\user_report\uma_addon-2.40.1.zip`, 7,089,196 B, `75A12A204C75…6A82` |
| their 2.40.2 | `C:\Users\user\Documents\misc\user_report\uma_addon-2_40_2.zip`, 7,106,942 B, `60339EAF203E…247E` |
| compared against | this repository at `109c11d` (manifest 2.40.2), `blender_manifest.toml` version `2.40.2` in both |

## What actually differs

Only eight Python files differ, and one of the eight is byte-identical in everything but its version tuple:

| file | this repo | theirs |
|---|---|---|
| `operators/AddonOperators.py` | 1004 lines | **1255** |
| `operators/Controller.py` | 1612 | **1919** |
| `operators/Umashader.py` | 2971 | **3005** |
| `operators/UmaShaderControl.py` | 1673 | **1623** |
| `panels/AddonPanels.py` | 562 | **625** |
| `__init__.py` | 111 | 112 (version tuple) |
| `i18n/dictionary.py`, `image/ImageManager.py` | — | +1 line each (the new operator's label, the new icon) |

Everything else that differs is data or provenance:

| | |
|---|---|
| only theirs | `operators/shaders/Uma_Utils.blend` (603 KB, one group: `MiniUma Face Selector`, **37 nodes**), `image/CBCtrl icon` |
| only ours | nothing that is *tracked*: the extra files on disk are `__pycache__/`, `*.blend1` and `*.bak`, which `.gitignore` covers and the build staging strips, so neither archive carries them |
| `blender_manifest.toml` | ours 484 B, theirs 472 B: the difference is the comment recording why the floor is 5.2. Keep ours |
| `operators/shaders/*.json` | 2 bytes each: our `spork-1.0.json` names `Uma Outline v2`, theirs names `Uma Outlines` in **both** manifests |
| `Umashaders.blend` | ours 5,558,864 B (carries `Uma Outline v2` and its three sub-groups), theirs 5,509,011 B |

Grepping each tree for the other's identifiers settles the question of containment:

| identifier | theirs | ours |
|---|---|---|
| `Uma Outline v2` | 0 | 3 |
| `seed_for_operators` (the 5.3 panel-write fix) | 0 | 3 |
| `face0_verts_to_delete`, `FIXMINI_MOUTH_RESIDUE_SHARE` | 0 | 2 each |
| `FIXMINI_DEL_UVS` | 2 | 0 |
| `MiniUma Face Selector`, `Uma_Utils`, `Smooth Outline Tips` | 2 / 2 / 3 | 0 |

So their tree predates every change this repository made after the shared ancestor, and this repository carries
none of theirs. `MorphFamilies` and `model_info` match, which dates the split at or before those two landing.

## What they added

### 2.40.1 — the deletion by u/v, and the face selector

* **`fixmini` deletes by u/v instead of by vertex index.** `FIXMINI_DEL_UVS` is fifty `(u, v)` pairs.
  **It is the identical table this repository derived independently** — `FIXMINI_EYE_RING_UVS`, same fifty
  pairs, same order, checked by parsing both files. Two lines measured the same atlas and wrote down the same
  numbers. The difference that matters is what surrounds the table: theirs deletes the rings a u/v match finds
  and nothing else, where this repository also removes **mouth residue** by island majority
  (`FIXMINI_MOUTH_RESIDUE_SHARE`), which is the layout-B case (a 38-vertex piece of the mouth written inside
  `face0`). **Keep ours; theirs is the subset.**
* **`addfaceselector`** appends the `MiniUma Face Selector` group into every `face0` material and drives
  `mmd_base_tex`'s Vector from it. That group is the 37-node UV-atlas classifier this repository's
  `docs/archive/HANDOFF_OUTLINE_V2_AND_MINI_UMA.md` recorded as coming from
  `github.com/SexyRocketMan/BlenderUmaUtils` — and **neither tree's `THIRD_PARTY.md` mentions it** (the two
  files are byte-identical, 1,186 B). It ships as `Uma_Utils.blend`.
* A node frame and two text datablocks (`UMA_NOISER_EGG_KO` / `_EN`, a two-line signature) are written into
  the same material by `add_easter_egg`, called from inside `addfaceselector`.

### 2.40.2

| what | mechanism |
|---|---|
| **`spliteyes`** | cuts each `_eye` object at the mid-`x` of its own faces into `_L` / `_R`, copying the materials per side (`…_R`, and the original renamed `…_L`). Reported as `Fix mini: split N eye materials into L/R` |
| **chibi-only outline** | a `Solidify` per part — `Mini Outline`, flipped normals, `material_offset`, `thickness = 0.0025 / object scale`, `thickness_clamp 1.0`, an emission material `Mini Outline Material` at `(0.159, 0.0513, 0.0262)` — on every mesh except `_eye`, `_mayu`, `_cheek`, `_normals_static`. Width is `0.004 × model height` (measured `0.00461` on the mini it ran on) |
| **the weld** | a `Weld` (`Mini Outline Weld`, 0.0005, `mode='ALL'`) inserted **before** the Solidify, with the reason written down: a pmx stores one vertex per (position, normal, uv), so a hair tip is several vertices at one point, Solidify pushes each along its own normal, and the line forks into one prong per vertex at the tip |
| **the sealed face outline** | `sealfaceoutline` duplicates `_face0` + `_mouth`, joins them, welds at 1e-4, gives every slot the outline material, and leaves `Armature -> Solidify -> Mask(shell vertex group)` as live modifiers so the face's shell can be dialled to zero in the modifier tab |
| **`MMRRigChibi`** | a chibi rig path: fit the metarig to chibi proportions, snap chain-connected bones onto their parent's tail, retry rigify generation when it refuses a chain connection, align finger rolls, drop the middle/pinky controls (`CHIBI_FINGER_JOINT 0.9`), hide the eye controls, raise the head control above the neck (`CHIBI_HEAD_RAISE 0.25`) |
| **`Smooth Outline Tips`** | in the shading path, gated to chibis by `is_chibi_mesh()` (a mesh wearing a `Mini Outline`): a `Blur Attribute` over mesh neighbours on *both* the width and the direction, `width = max(width, blur(width))` and `direction = normalize(direction + blur(direction))`, behind a `Smooth Outline Tips` switch and a `Tip Smoothing Steps` count (default 4). The zero-width drop gate keeps reading the **raw** width. Idempotent: a group already carrying `UMA_TipFix` nodes is left alone. Its own comment calls it **2.40.3** |
| **three panels** | `UMA_PT_mini_face_material` (Material tab) and `UMA_PT_mini_face_data` (Object Data tab) draw the group's **unlinked input sockets** generically; `UMA_PT_mini_outline_modifier` edits the outline material's emission colour and solid-view colour, `poll`-ed on the modifier being present |

## The state-in-the-file question

Their face selector's state is not an add-on setting: it is the **unlinked input sockets of a node group living
on the material**, and the panels are generic drawers over whatever sockets exist. Measured end to end on
`1002_Silence Suzuka.pmx` (their `fixmini`, then saves and reloads), against this add-on's own registered
properties (`scene.uma_scene.shader`, `object.uma_object.ik_generated`) in the same file:

| | socket state, theirs | registered property, ours |
|---|---|---|
| load with the add-on absent | intact | intact |
| load, **save**, reload — all without the add-on | intact | intact (`shader == 'spork-1.0'`, `ik_generated == True`) |
| readable with the add-on absent | **yes**: the names and types are the group's interface, which is in the file | **no**: `hasattr` is False and `keys()` lists nothing, so it is invisible and uneditable |
| scope | per material, so two characters differ | per scene, or per object/bone where this add-on uses those groups |

Both survive an uninstall. The difference is **legibility**, and it is the reason to adopt the pattern: their
value is self-describing in the `.blend` and ours is a Python type that has to exist for the value to mean
anything. The pattern also brings two things this add-on's panels have failed at three times (see
`../docs/REGRESSIONS.md` in the viewer checkout): a panel drawn from the data cannot disagree with the data, and
`poll` on "the data is here" means the panel never appears where it has nothing to show.

Two rules keep it safe, and they are why this is not a wholesale switch:

* **A socket name is a schema.** Rebuilding a group with renamed sockets silently resets every stored value.
  `Uma Outlines` → `Uma Outline v2` renamed and dropped sockets wholesale; had the four switches lived that way
  instead of on the modifier, every user's setting would have gone. Configuration that must survive a rebuild
  belongs in a registered property group.
* **Sockets take no callbacks.** `BoneMapping.update_target` rewrites constraints when a value changes; a socket
  value changes nothing but itself. Values that *do* something on assignment stay in property groups.

Neither of their panels validates anything, and their `Type [Eyes-1, Mouth-2, Eyebrows-3]` is an int whose
schema is entirely in its own name — which is legible, and is also the whole mechanism.

## The plan

**Numbering comes first.** Their `2.40.1` and `2.40.2` are in users' hands; ours were built today and have not
been handed out. The next build from this repository takes **2.41.0**, so no report can mean two different
add-ons at one number, and the extension system sees an update rather than a reinstall of "the same" version.
Keep the extension `id` (`uma_addon`) and name: it *is* the same add-on, and changing the id orphans installs.

**Then attribution - settled, it is not a third party.** `Uma_Utils.blend` and its `MiniUma Face Selector` are
the repository owner's own work (`github.com/SexyRocketMan`), so there is nothing to attribute and nothing
blocking. It now ships as `operators/shaders/Uma_Utils.blend` and the selector is ported; the fork's archive
carried it with no entry anywhere, which is what made it look like someone else's.

**Then port, topic by topic, each with its own commit and its own gate.** Not a `git merge`: their files share no
history with this repository, so a three-way merge would present as whole-file rewrites.

1. **`Smooth Outline Tips` into `Uma Outline v2 | Offset`.** The defect they found is this repository's too -
   our hull is a displaced duplicate of the same split-vertex geometry. Port the blur, switch and step count;
   the shell must be **unchanged with the switch off** (`Tools/diff_outline_renders.py`, which is an exact
   comparison) and measurably closed at the tips with it on, on 1038/26 and on a mini.
2. **The weld before the shell.** Same defect, same place. A `Merge by Distance` ahead of the hull is a two-node
   change; A/B it the same way, and re-check the Blender 5.3 Edit Mode note (`docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md`)
   since it depends on the group's instance shape.
3. ~~**The chibi feature set** — `spliteyes`, the Solidify outline with its weld, the sealed face outline and the
   face selector — as one topic, **around** this repository's deletion planner rather than instead of it.~~
   **Done in 2.41.0.** Their operator structure's missing refusal on a model with no `_face0` was kept, the
   selector's library ships with the add-on now that it is confirmed as this repository's own work, and
   `Tools/verify_mini_uma.py` grew four checks for the new steps and runs them over 12 minis: 98 checks, 0 failures.
4. **The socket-drawn panel**: the *pattern* is in, for the face selector - two panels that list the group's own
   unlinked sockets and `poll` on the group being present. Moving **the outline group's switches** onto it was
   deliberately not done: a socket name is a schema, and the rebuild from `Uma Outlines` to `Uma Outline v2`
   renamed sockets, so a user's switch would have been reset by our own release. Configuration that has to survive
   a rebuild stays on the modifier. This is the pattern that retires the defect class in
   `REGRESSIONS.md`; it wants the two rules above written into it, not just copied.

**The chibi rig path, in three parts.** Their `MMRRigChibi` is not a second implementation: it is a twenty-line
wrapper (`chibi = True; execute = MMRRig.execute`) around the same operator body, with nine helpers called behind
eight `if self.chibi:` sites. Three of those helpers are what `uma.mmr_rig` needed, and they are now in place
without a flag, because they are fixes to any rig whose metarig is imperfect rather than chibi behaviour:

| fix | what it does | measured |
|---|---|---|
| `snap_chain_bones` | moves a chain-connected bone's head onto its parent's tail before generating | 0 bones on a full-size rig, so nothing moves there - and **0 on the minis too**: the bone rigify refuses there already sits on its parent's tail, so the retry below is what carries them |
| `generate_rigify` | on a chain refusal, drops that connection and generates again, up to four times; anything else is raised | fired once on **every** mini tested, naming `spine.004`; never on a full-size model |
| `deform_parent_bone` | hangs a bone off the nearest deform bone when rigify made none by that name, instead of raising `KeyError` inside the binding loop | seven bones on every mini: rigify makes no `DEF-spine.003`, nor the third joints of the thumb, index and ring fingers on either side, so `ORG-spine.003_parent` hangs from `DEF-spine.002` and the six finger parents from their `.02`. None on the full-size rig |

With those three, `uma.mmr_rig` finishes on a chibi: 723 bones generated on each of the ten minis measured, and
**31 of the chibi's 150-178 mmd bones** carry the copy-transforms that make them follow the controls - the same 31 on
every one of them. A full-size model comes out at 777 bones with 54 of its 437 mmd bones bound. The full-size model is
untouched by all three - no snap, no retry, no fallback - so the same operator now serves both.

`Tools/verify_controller.py` in the viewer repository holds both halves of that: a chibi must finish and take **at
least one** of the three, and a full-size model in the same pass must print **none** of them, because a fallback that
fires on a well-formed rig is a fault being papered over. It reads the operator's own console lines, and judges the rig
by its constraints rather than its bone count - the `KeyError`'s symptom was a complete rig that nothing followed.

**Still unported**: the five *cosmetic* chibi refinements behind their flag - fitting the metarig to chibi
proportions, aligning finger rolls, dropping the middle and pinky controls, hiding the eye controls and lifting the
head control above the neck. They change what the rig looks like and what a user can grab, not whether it builds,
and they want a gate that can see a rig's shape before they land.

**What not to port blind.** The four `.py` files all carry their line's other history, so each port is a
re-implementation against this repository's structure, not a copy. And the easter egg has been stripped from the
baseline this plan works from - see below - so taking `addfaceselector` no longer takes it along.

## The stripped baseline

Their 2.40.2 writes a signature into every material it gives a face selector: two `NodeFrame`s and two text
datablocks per material, one Korean and one English line, placed 900 units left of the selector. Measured on
`1002_Silence Suzuka.pmx`, that is **10 frames across 5 materials** plus `UMA_NOISER_EGG_KO` / `_EN` in the
file's text list. Nothing in it executes; it is a marker that travels inside other people's models, which is
why it is a decision rather than a merge detail.

| | |
|---|---|
| file | `BuildDev/uma_addon-2.40.2-stripped-upstream.zip` in the viewer checkout (git-ignored), 6.77 MB |
| sha256 | `A495312B41EBE41B0F4803461432F077DBE44380C7D1834DD3DD5E9C184C5463` |
| what was removed | `MINI_EASTER_EGG_LINES`, `def add_easter_egg(...)`, and the one call from inside `addfaceselector`. Three edits, nothing else in the file changed |
| builds and runs | `fixmini` on the same mini logs **the same five lines** as theirs, to the same numbers: 50 face0 vertices by UV, 1 eye material split, selector in 5 materials, the sealed face outline, 5 objects outlined at width 0.00461 |
| the difference | **0 egg frames and 0 egg text datablocks**, against 10 and 2 |

It **reports 2.40.2**, because it is their code with three blocks deleted - so it is a local baseline for
porting and comparing, never something to hand out. This repository's next build is 2.41.0.

If a signature of our own is wanted later, `addfaceselector` is where theirs hooked in: it runs after the
selector group is appended and wired, once per material, and its anchor node is the selector. That is a hook
point, not an endorsement of writing into users' materials.

## Reproducing this comparison

```powershell
# their trees, side by side
Expand-Archive uma_addon-2.40.1.zip <a>      # 2.40.1
Expand-Archive uma_addon-2_40_2.zip <b>      # 2.40.2
git diff --no-index <a>/uma_addon/addons/uma_addon <b>/uma_addon/addons/uma_addon     # their own 2.40.2 changes

# against this repository, python only
$theirs = "<b>/uma_addon/addons/uma_addon"; $ours = "uma_addon/addons/uma_addon"
Compare-Object (Get-ChildItem $ours -Recurse -Filter *.py | % FullName) (Get-ChildItem $theirs -Recurse -Filter *.py | % FullName)

# the two node graphs, in a picture
blender -b --factory-startup --python Tools/dump_node_tree.py -- <file.blend> <out.json> --groups "Uma Outline v2"
python Tools/draw_node_tree.py <out.json> <out-prefix>
```
