# Blender add-on 2.43.1

What is in this build since 2.43.0, then the record.

## A third shader ships, and it is not ours

`rating-1.2.0`, the author's own library lifted out of their scene: 15,716,144 B -> 229,263 B, with their two
characters, the environment, the 51 images and the HDRI left behind, and their manifest kept as they wrote it plus one
`role_groups` line naming its eye graph - without which the eye role resolved to no group and its six controls were
missing from the panel. `Shading` then `Hook up` on 1001/00 gives 26 materials, every slot's map bound, and 205 drivers
against Looper's 302.

## Its menu sockets are reachable

A menu's default is the chosen item's name, so it is a string: no ID property can hold a choice, and both
`driver_add` and `keyframe_insert` on a menu socket raise. The seven menu sockets the third-party shader carries were
therefore skipped and drawn by nothing. They are now **choices**, one row each, drawn the way the shader's own menu
draws them - the item names as buttons, read from the `Menu Switch` the socket feeds - and pressing one writes **every
copy she wears**, so the unified panel keeps its promise of one place for every slot. The rows sit in the interface
panel their siblings do, and the `Copy settings` buttons carry the values between characters. Measured on 1001/00:
**7 choices**, 6 of 6 copies written by one press, none of them in the driven table's 26 rows.

## The outline's own controls are a character's

A shell material carries its own controls - `Outline Color` and `Strength` here, `Outline Intensity` and `Outline Tint`
on Looper's - and none of them reached a user. The shell was drawn with the **library master**, which every character in
a file shares, so the panel's two rows resolved to the shader's defaults and held nothing. Each character now gets her
own copy, tagged with the `outline` role, so the rows derive from what she wears and the drivers reach it. Measured on
two characters in one scene: two shell materials and two different outlines, on both shaders.

Getting there took a second defect on Looper: `hook` found the graph to drive by a different rule than the panel used to
derive the rows, and Looper's shell wears a group (`Umaviewer Outline material`) that no manifest lists. Her root got
both keys and the table derived both rows while the material had **0 drivers**. The two paths now share one rule, and
Looper's shell reads **5 drivers** - outline intensity and the tint's four channels.

## Two fixes behind those

- **A menu socket took the whole settings panel down.** Reading a menu socket's default as a number raised
  `ValueError: could not convert string to float: 'L'` out of the first line of both the panel draw and `Hook up`.
- **The outline AOV pass works on any shader.** It found its shell material by name prefix, and a shader names its own;
  on a `rating:shader` character it found nothing and refused to run.

## Re-shading into another shader

A run visits only the parts its own manifest has a rule for, so re-shading a character with a different shader used to
leave the rest wearing the previous one: measured on 1001/00, **15 Looper copies** survived a `rating:shader` run, the
panel said *"she also wears 1 other shader(s)"* and, after a few runs, drew almost no rows at all. It also let a `Copy
settings` operation cross shaders, because a two-shader character answers `shader_of` with the wrong one.

A run now takes those copies over: each is re-made from **its own role's** master in the new shader's library (the
default where that shader has no such role), the role tag is kept so a later run of the original shader recognises it,
and one replacement is shared by every slot that shared the original. Measured: one shader's tag at every step, 36
materials stable across repeated runs, and Looper's **28** rows intact after a round trip - which they were not when the
leftovers were simply demoted to `default` (`rating-1.2.0` states no `decal` role, and Looper's two decal rows went for
good).

## A colour that drew as four numbers

`ensure_properties` skipped its metadata write whenever a property's description already matched, which is exactly the
case that needed it: a property created by a write has no description **and no `COLOR` subtype**, so an existing colour
row drew as four number boxes rather than a picker. The skip now compares the whole metadata it would write, so such a
property is repaired on the next draw. A fresh run was always correct, which is why the code read fine - the reported
`Outline Color` is the property in a saved file.

## Licensing

Both `blender_manifest.toml` files now declare `SPDX:CC-BY-SA-4.0` beside the GPL, because Looper's and Spork's
libraries and `RatingShader` are all third-party and two of them are CC BY-SA. `THIRD_PARTY.md` carries the table and
the modification notices, and the add-on's own **Preferences** now draws the same credits - author, licence and a link
each - so a user sees whose work is inside without leaving Blender.

---

The release record.

| | |
|---|---|
| release | <https://github.com/SexyRocketMan/uma_addon_agemasen/releases/tag/v2.43.1> |
| archive | `BuildDev/uma_addon-2.43.1.zip` in the viewer repository (7,545,926 B) |
| sha256 | `8A56405B225A4E6F1564AA152162454BE747B4513D117F2AD8BA9C1DD4E4428D` |
| version | 2.43.1, in both `blender_manifest.toml` files; `maintainer` is RemoveChestnut alone, `website` the repository above |
| built from | commit `9d8d184`, staged with `git archive HEAD` so nothing uncommitted is inside |
| validated | `blender --factory-startup --command extension validate BuildDev\uma_addon-2.43.1.zip` -> `Success parsing TOML` |

**Built with:**

```powershell
git -C ../uma_addon_agemasen archive HEAD | tar -x -C BuildDev\stage-addon-2.43.1
# drop docs/ and every __pycache__, then
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --factory-startup `
    --command extension build --source-dir BuildDev\stage-addon-2.43.1 --output-dir BuildDev
```

**Install test, from an empty profile** (`BLENDER_USER_EXTENSIONS` and `BLENDER_USER_CONFIG` pointed at fresh folders,
the extension folder being the unzipped archive and nothing else):

```
ENABLED True
VERSION 2.43.1
UMA_OPERATORS 64
PREFS AddonPreferences draw
SHADERS ['example-1.0', 'rating-1.2.0', 'spork-1.0', 'umashader-0.2.6']
MANIFEST_PROBLEMS []
```

**Gates, all green** (`blender --background --factory-startup --python …`, Blender 5.3):

| gate | result |
|---|---|
| `Tools/verify_outline_aov.py -- --selftest` | 7 checks |
| `Tools/verify_outline_aov.py -- <out.txt> BuildDev/fixtures/1001_00.pmx` | 15 checks, both shader arms |
| `Tools/verify_menu_socket_panel.py -- --selftest` | 9 checks, and all four questions red against the 2.43.0 logic |
| `Tools/verify_helper_groups.py -- --selftest` | 4 checks: a chibi's face classifier is not a shading control, and the data panel still reads it; red on the first two when the exclusion is emptied |
| `Tools/verify_multichar.py -- BuildDev/fixtures/1001_00.pmx --selftest` | 12 checks: two characters on one shader, one switched to another and back, both `Copy settings` operators; red on the stray copies and a cross-shader copy without the takeover |
| `Tools/verify_colour_rows.py -- BuildDev/fixtures/1001_00.pmx --selftest` | 4 checks; red on the description-only policy, drawing the colour as four numbers |
| `Tools/verify_menu_choices.py -- BuildDev/fixtures/1001_00.pmx --selftest` | 6 checks: two copies hold `Sharp` and `Smooth` through a run, and `Match every copy` joins them; first and third red with no choices derived |
| `Tools/verify_outline_controls.py -- BuildDev/fixtures/1001_00.pmx rating-1.2.0 --selftest` | 5 checks; all three shell questions red on the shared-master route |
| `Tools/verify_outline_controls.py -- BuildDev/fixtures/1001_00.pmx umashader-0.2.6 --selftest` | the same, on Looper: `uma_shader_outline_intensity` and `uma_shader_outline_tint` of 30 rows |
| `Tools/verify_setting_derivation.py --selftest` | all rules held |
| `Tools/verify_setting_derivation.py --interfaces <dump>` | 99 checks, 0 failures |
| `Tools/verify_shader_roles.py` | 11 checks |
| `Tools/verify_outline_cutout.py` | 17 checks |
| `Tools/verify_outline_direction.py` | 11 checks |
| `Tools/check_comment_style.py` | 10 errors repo-wide, all older than this work; 0 on the files this release changed |

**Not run, and why:** `Tools/verify_static_outline_group.py` has no bare run - it needs three Blender processes, a
`--compare`, and a `--blueprint <shaded.blend>` this tree does not carry. Its procedure is in
`docs/STATIC_OUTLINE_GROUP.md` in the viewer repository.

**What a tester should look at**, by name:

1. `Shading`, then `Hook up`, on a full-size uma with `rating-1.2.0` chosen in the `Shader` dropdown. The panel should
   list **Choices** rows among her values - `Lighting Color Source`, `Gloss Type`, `Gloss Color Source`,
   `Highlights Type`, `Highlights Color Source`, `Rimlight Color Source` - each drawn as a row of buttons like the
   shader's own menu, sitting in its own group (`Color Source` under `Lighting`, and so on). Press one and **every
   part** should change together.
2. The same character after `Outlines`: `Outline Color` and `Strength` should be rows under her values **with the uma
   selected and nothing else** - the panel reads the shell material from her outline modifiers, so no extra object
   wearing that material is needed - and setting `Outline Color` red should change **her** line and not a second
   character's standing beside her.
3. `Looper` in the `Shader` dropdown, shaded again: `Outline Intensity` and `Outline Tint` should appear where they
   were absent before.
4. Preferences -> Add-ons -> UMA Addon (Agemasen edition): a **Shaders shipped with this add-on** box naming Looper,
   Spork and RatingShader, each with a licence and an `open` button.
4. `Outlines`, then shade the same uma with a **different** `Shader` from the dropdown and press `Shading` again: the
   panel should stop saying "she also wears 1 other shader(s)", her row count should look like the new shader's, and
   switching back should restore every row - including Looper's two decal ones.
5. Pick `Outline Color` on a `rating:shader` character saved by an earlier build: it should be a colour swatch now, not
   four number boxes.
6. On a **chibi** (after `Fix mini` and `Shading`): the shading panel should carry no `Face Index` or `Type` rows - those
   belong to Object Data > Mini Uma Face, which should still draw them.