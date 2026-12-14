# Blender add-on 2.43.2
Rig generation via `Generate controller for umamusume` sped up significantly

---

The release record.

| | |
|---|---|
| release | <https://github.com/SexyRocketMan/uma_addon_agemasen/releases/tag/v2.43.2> |
| archive | `BuildDev/uma_addon-2.43.2.zip` in the viewer repository (7,556,197 B) |
| sha256 | `DF184DE61EBBC87D23FFBEB915E0A1014475C26DDBB92BBE489636EE7F17333E` |
| version | 2.43.2, in both `blender_manifest.toml` files; the four shipped shader libraries are untouched since 2.43.1 |
| built from | commit `d8a5c18` ("2.43.2: the version, in both manifests"), staged with `git archive HEAD` so nothing uncommitted is inside |
| validated | `blender --factory-startup --command extension validate BuildDev\uma_addon-2.43.2.zip` -> `Success parsing TOML` |

**Built with:**

```powershell
git -C ../uma_addon_agemasen archive HEAD | tar -x -C BuildDev\stage-addon-2.43.2
# drop docs/ and every __pycache__, then
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --factory-startup `
    --command extension build --source-dir BuildDev\stage-addon-2.43.2 --output-dir BuildDev
```

**Install test, from empty profiles** (`BLENDER_USER_EXTENSIONS` and `BLENDER_USER_CONFIG` at fresh folders, the
extension folder being the unzipped archive and nothing else; `mmd_tools` copied in beside it only so a press can run):

```
Blender 5.3.0
ENABLED True
VERSION 2.43.2      (the add-on's own load line: "bl_ext.user_default.uma_addon 2.43.2 agemasen edition ... loaded from
                     ...\install-2.43.2\extensions\user_default\uma_addon\...")
UMA_OPERATORS 64
MODULE ParkedCharacters parked-characters-1
MODULE RigifySwitchBatch switch-batch-1
```

**The artifact carries the fix, from a press rather than from reading the tree** (`uma.rigify_chains`, `Step='FULL'`, two
chibis in one session, inside that same fresh profile):

```
[uma_addon] switch-batch-1: 189 mode switch(es) dropped as redundant in 2 window(s), 20 left to switch
[uma_addon] parked-characters-1: nothing parked (nothing else in the file is a character)
PRESS first ['FINISHED']
[uma_addon] switch-batch-1: 189 mode switch(es) dropped as redundant in 2 window(s), 20 left to switch
[uma_addon] parked-characters-1: 3 object(s) of the other character(s) parked for the press
PRESS second ['FINISHED']
```

**Gates, all green** (`blender --background --factory-startup --python …`, Blender 5.3):

| gate | result |
|---|---|
| `Tools/verify_controller.py --selftest` | 44 checks |
| `Tools/verify_controller.py -- BuildDev/fixtures/1001_00.pmx --as-full-size` | 9 checks; 514 boundaries, rig `974bc30e…` |
| `Tools/verify_controller.py -- <chibi> --button --second <chibi>` | 16 checks; 87 boundaries each, rigs `39d92043…` and `0281207e…` |
| `Tools/verify_manifest_guide.py --selftest` | 3 checks |
| `Tools/verify_manifest_directory.py --selftest` | 10 checks |
| `Tools/check_comment_style.py` over the add-on | 29 errors, 61 warnings over 54 files, **all pre-existing**; 0 in the three modules this release added |

**Not run, and why:** every shader, outline, morph, mini and panel gate (`verify_shader_*`, `verify_outline_*`,
`verify_mini_*`, `verify_setting_derivation`, `verify_colour_rows`, `verify_menu_*`, `verify_eye_*`, …). This release
touches no shader library, no manifest format, no panel and no outline: the whole diff is two new operator modules
(`ParkedCharacters.py`, `RigifySwitchBatch.py`), the press itself (`Controller.py`, `ModeProbe.py`), one comment in
`RigifyChains.py`, `docs/PERFORMANCE.md` and the two version lines. `Tools/verify_shader_versions.py` is not on this
branch and is not what changed.

**What a tester should look at**, by name:

1. A **single full-size uma**: press `Generate controller for umamusume`. It should feel roughly a third quicker, and
   the model, rig and controls should be exactly what 2.43.1 produced - check a few controls move as before, and that
   the rig's bone count is unchanged.
2. **Two characters in one file** - the case this release is about. Rig the first, then the second in the same session:
   the second press should no longer crawl, and the **first character must look exactly as it did before** (nothing
   hidden that was visible, nothing shown that was hidden).
3. With the second character rigged, confirm the first rig still drives its own model: select the first uma, pose a
   control, the mesh follows.
4. Preferences > Add-ons > UMA Addon: the panel should report **2.43.2**.
5. `RigifyCopyBatch` still batches: the run's trace should carry `copy-batch-1: … mode switch(es) avoided` on a button
   press, and `switch-batch-1: … dropped as redundant in 2 window(s)` alongside it.
