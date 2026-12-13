# Third-party code in this add-on

This add-on is GPL-3.0-or-later (`LICENSE` beside this file).

| what                                                                      | author              | licence      | link                                      |
|---------------------------------------------------------------------------|---------------------|--------------|-------------------------------------------|
| MikuMikuRig - the rig pipeline, the metarig template and the rig settings | 小峰峰哥 / XiaoFFGe | GPL-3.0      | <https://github.com/XiaoFFGe/MikuMikuRig> |
| Looper (`Umashaders` 0.2.6)                                               | LooperHonstropy     | GPL-3.0      | <https://x.com/honstropy>                 |
| `Spork's shader`                                                          | HoldsUpSpork        | CC BY-SA 4.0 | <https://x.com/HoldsUpSpork3D>            |
| `RatingShader`                                                            | rating:sensitive    | CC BY-SA 4.0 | <https://x.com/rs_lewd>                   |

**Modified**: MikuMikuRig is vendored, not bundled whole. `operators/MMR_Rig.blend` is their file unchanged;
`operators/RigOptions.py` carries their setting names and defaults on this add-on's own properties; and
`operators/Controller.py` is a long-standing fork of their `operators/RIG.py`.

`RatingShader` 1.2.0 is also modified: `operators/shaders/rating-1.2.0/RatingShader.blend` is the author's library with
their two characters, the environment, the 51 images and the HDRI removed, and its `manifest.toml` is theirs plus one
`role_groups` line naming the eye graph. CC BY-SA 4.0 (Section 3(a)(1)(B)) requires an adaptation to say that it is
one, which is what this paragraph does.

