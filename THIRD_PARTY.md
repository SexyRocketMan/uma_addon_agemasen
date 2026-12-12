# Third-party code in this add-on

This add-on is GPL-3.0-or-later (`LICENSE` beside this file).

| what | author | licence | link |
|---|---|---|---|
| MikuMikuRig - the rig pipeline, the metarig template and the rig settings | 小峰峰哥 / XiaoFFGe | GPL-3.0 | <https://github.com/XiaoFFGe/MikuMikuRig> |
| `Umashaders` 0.2.6 - the default shader | Looper | the upstream project's | shipped unmodified; terms in `uma_addon/addons/uma_addon/operators/shaders/umashader-0.2.6.json` |
| Spork's shader - the second shader | Spork | used with his permission, credits to stay in place | terms in `uma_addon/addons/uma_addon/operators/shaders/spork-1.0.json` |
| `RatingShader` 1.2.0 - the third shader | rating:sensitive | **none stated** - no licence accompanies the file | <https://x.com/rs_lewd> |
| `mmd_tools`, `rigify` | their authors / Blender | not bundled - required, unmodified | `rigify` is patched in memory only, for the duration of a rig run (`operators/RigifyCopyBatch.py`) |

**Modified**: MikuMikuRig is vendored, not bundled whole. `operators/MMR_Rig.blend` is their file unchanged;
`operators/RigOptions.py` carries their setting names and defaults on this add-on's own properties; and
`operators/Controller.py` is a long-standing fork of their `operators/RIG.py`. Everything else here is ours.

`RatingShader` 1.2.0 is modified too: `operators/shaders/rating-1.2.0/RatingShader.blend` is the author's library with
their two characters, the environment, the 51 images and the HDRI removed (15,716,144 B -> 229,263 B), and
`manifest.toml` is theirs plus one `role_groups` line naming its eye graph. It ships **without a licence**, which is a
redistribution decision the repository owner took knowingly rather than an oversight - anyone re-shipping this add-on
inherits it, and it is the one entry here with no terms to appeal to.
