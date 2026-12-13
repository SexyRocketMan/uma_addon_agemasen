# Blender add-on 2.43.1

- Added Sensitive's shader (@rekyuu)
- Outline controls exposed in the Unified Shader Control panel
- USC adjusted to support menu types

---

The release record.

| | |
|---|---|
| release | <https://github.com/SexyRocketMan/uma_addon_agemasen/releases/tag/v2.43.1> |
| archive | `BuildDev/uma_addon-2.43.1.zip` in the viewer repository (7,544,394 B) |
| sha256 | `BEFE008101ED35B45E9663974E69E2CD8CF93ECCBDF8E02909888188AEE7BFF3` |
| version | 2.43.1, in both `blender_manifest.toml` files; `maintainer` is RemoveChestnut alone, `website` the repository above, `blender_version_min` 5.2.0 in both |
| built from | commit `1471af3`, staged with `git archive HEAD` so nothing uncommitted is inside; that tree carries the README rewrite made on the web |
| validated | `blender --factory-startup --command extension validate BuildDev\uma_addon-2.43.1.zip` -> `Success parsing TOML` |

**Built with:**

```powershell
git -C ../uma_addon_agemasen archive HEAD | tar -x -C BuildDev\stage-addon-2.43.1
# drop docs/ and every __pycache__, then
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --factory-startup `
    --command extension build --source-dir BuildDev\stage-addon-2.43.1 --output-dir BuildDev
```

**Install test, from empty profiles** (`BLENDER_USER_EXTENSIONS` and `BLENDER_USER_CONFIG` at fresh folders, the
extension folder being the unzipped archive and nothing else):

```
Blender 5.3.0                          Blender 5.2.0 LTS
ENABLED True                           ENABLED True
VERSION 2.43.1                         VERSION 2.43.1
UMA_OPERATORS 64                       UMA_OPERATORS 64
SHADERS example-1.0, rating-1.2.0,     SHADERS example-1.0, spork-1.0,
        spork-1.0, umashader-0.2.6             umashader-0.2.6
MANIFEST_PROBLEMS []                   MANIFEST_PROBLEMS []
```

**`rating-1.2.0` is withheld on 5.2, on purpose.** Its library is authored in Blender 5.3, and an older Blender loads its
light-evaluation nodes as undefined - sixteen of them, eight in the shader's own group - so it would draw without its
lighting while every count still looked right. The manifest states `requires_blender = "5.3"`, the chooser leaves it out
on anything older, and the panel says which shader is missing and why. The other three libraries are 5.2.44 and need
nothing declared.

**Gates, all green** (`blender --background --factory-startup --python …`, Blender 5.3 unless stated):

| gate | result |
|---|---|
| `Tools/verify_shader_versions.py -- --selftest` | 3 checks, **on 5.3 and on 5.2**; red on an undeclared library |
| `Tools/verify_helper_groups.py -- --selftest` | 4 checks: a chibi's face classifier is not a shading control |
| `Tools/verify_multichar.py -- BuildDev/fixtures/1001_00.pmx --selftest` | 12 checks: two characters, one shader switch and back, both copy operators |
| `Tools/verify_colour_rows.py -- BuildDev/fixtures/1001_00.pmx --selftest` | 4 checks: an existing colour row is repaired |
| `Tools/verify_menu_choices.py -- BuildDev/fixtures/1001_00.pmx --selftest` | 6 checks: 7 choices, one row each, every copy written |
| `Tools/verify_menu_socket_panel.py -- --selftest` | 9 checks |
| `Tools/verify_outline_controls.py -- … rating-1.2.0 --selftest` | 5 checks |
| `Tools/verify_outline_controls.py -- … umashader-0.2.6 --selftest` | 5 checks, Looper's two driven |
| `Tools/verify_outline_aov.py -- <out.txt> BuildDev/fixtures/1001_00.pmx` | 15 checks, two shader arms |
| `Tools/verify_outline_cutout.py`, `Tools/verify_outline_direction.py` | 17 and 11 checks |
| `Tools/verify_shader_roles.py` | 11 checks |
| `Tools/verify_setting_derivation.py --interfaces <dump>` | 99 checks, 0 failures |
| `Tools/check_comment_style.py` | 10 errors repo-wide, all older than this work |

**Not run, and why:** `Tools/verify_static_outline_group.py` has no bare run - it needs three Blender processes, a
`--compare`, and a `--blueprint <shaded.blend>` this tree does not carry.

**What a tester should look at**, by name:

1. `Shading` then `Hook up` on a full-size uma with `rating-1.2.0`: 26 materials, every slot's map bound, and **Choices**
   rows for `Gloss Type`, `Highlights Type` and the four `Color Source` sockets, drawn as buttons. Press one - every part
   changes together. The outline material's own `Color Source` appears too, once `Outlines` has run.
2. `Outlines`, then select the **uma** and nothing else: `Outline Color` and `Strength` should be rows under her values,
   as a colour picker rather than four numbers, and setting the colour red changes her line, not another character's.
3. Shade her with a **different** `Shader` from the dropdown and back: no "she also wears other shader(s)", and every
   row returns - including Looper's two decal rows.
4. On a **chibi** after `Fix mini` and `Shading`: no `Face Index` or `Type` rows in the shading panel; they belong to
   Object Data > Mini Uma Face.
5. On **Blender 5.2**: `rating:shader` is not in the `Shader` dropdown, and the panel says why.
6. Preferences > Add-ons > UMA Addon: the `Shaders shipped with this add-on` box names Looper, Spork and RatingShader
   with licences and links.
