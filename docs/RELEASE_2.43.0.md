# Blender add-on 2.43.0

Released 6 December 2026 with AgemaViewer **3.8**, published as
<https://github.com/SexyRocketMan/uma_addon_agemasen/releases/tag/v2.43.0> (the viewer is at
<https://github.com/SexyRocketMan/UmaViewer-PMX-Export-Patch/releases/tag/v3.8>). This is the release where the shading system was rebuilt: the
settings panel is derived from each character's own node groups, and a shader's manifest is a small TOML file in its own
folder.

| | |
|---|---|
| file | `BuildDev/uma_addon-2.43.0.zip` in the viewer repository (7,310,488 B) |
| sha256 | `87E8350C3D0800F0D3AF391D23693DFD206CA88D7C0CE08B160E4622BCA3F26B` |
| version | 2.43.0, in both `blender_manifest.toml` files |
| validated | `blender --command extension validate` → `Success parsing TOML` |
| change list | below |

## What changed

**The panel is the shader's interface.** Every settings row is now an input socket of the node group a material wears:
the socket's name is the row's label *and* the Custom Property it saves, the interface panel it sits in is the section,
its description is the tooltip, its Min/Max the slider's range, and its default what a freshly shaded character starts
at. Looper's manifest states **no row at all**; Spork's states two, the decal names it shares with Looper.

**The values are still plain Custom Properties** on the character's own root empty (`uma_shader_eye_cry`). A container
was built and reverted: an `IDPropertyGroup` cannot carry tooltips or ranges, and a generated `PropertyGroup` reads **0**
in a file opened without this add-on. Loose properties are the only shape that survives both.

**A role may wear several groups.** `role_groups = { eye = ["Cry system", "NodeGroup"] }`: the eye's cry and tremble
controls are on the first graph and its two highlight colours on the second. The two rules that make one interface out of
them are that the first group wins a shared socket, and a socket counts as data only when **every** group offering it is
wired — otherwise `Highlight threshold`, a link on one graph and a free socket on the other, would have dropped out of
the panel.

**The eye and decal controls moved onto groups of their own**, from rows that targeted nodes inside the material: cry,
tremble rate, tremble amount, the highlight threshold and the two highlight colours on the eye's graphs, decal opacity
and tint on `Decal Shader`. Their tooltips and shipped defaults went with them (a promoted socket otherwise starts at the
group's own `0`), and the sockets are named for the properties a saved file already holds — `Eye Cry`,
`Eye Tremble Rate`, `Eye Tremble Amount`, `Eye Color Hi0`, `Eye Color Hi1` — so no saved value is lost.

**Manifests are one vocabulary**: `uma_types`, `property_prefix`, `shader_group`, `role_materials`, `role_groups`,
`bodyparts` with `name_contains`/`role`, `[[maps]] part = "..."`, `bodypart_sockets`, `model_map_nodes`. The map rules
state their bodypart in the block, so the old trap — a table key that had to be a part id while the guide called it a
role — cannot be expressed. `docs/MANIFEST_FORMAT.md` is the contract; the three shipped manifests are the examples.

**New validation, each from a failure this cycle found**: a map rule filed under a role; a colour space Blender does not
know (it used to raise out of `bind_texture` mid-run, after earlier slots were re-materialised); a role whose declared
group no material wears; and the slots no bodypart rule claimed, which the run now names.

**A decal graph that arrives renamed still binds.** Spork's `Uma Decal` came into its library with `Decal Map.001`
(Blender uniquifies on append), so a map rule naming `Decal Map` found nothing and every decal kept mmd_tools' lit
material — silently. Map binding and the decal master's guard both match `.###` now; Spork went from 0 decal copies to 15.

**The original outline is kept in the library** as `Uma Outlines (upstream)` plus its material, so the shipped line can be
compared against the graph it replaced. `Tools/compare_upstream_outline.py` in the viewer repository renders one model
through both and reports what each covers.

## Gates

| gate | result |
|---|---|
| `Tools/verify_setting_derivation.py --interfaces` | **PASS - 65 checks**, 28 Looper rows and 14 Spork rows unchanged key for key |
| `Tools/verify_setting_derivation.py --selftest` | all rules held, including the multi-group merge on a sabotaged copy |
| `Tools/verify_shader_roles.py` | **PASS** |
| `Tools/verify_shading_settings.py` | **PASS - 4 checks** |
| `Tools/verify_shader_scope.py` | **FAIL - 10 of 33**, identical on the pre-rework tree: the decal's own `UMA Spin`/`UMA Tear Scroll` animations counted as setting drivers, and `spork_base` reaching no copy |

## Install test

Done here: the archive was built from the committed tree (`git archive HEAD`, 73 entries, four `.blend` files including
the reference outline, all three TOML manifests and the shared interface), validated with
`blender --command extension validate` (`Success parsing TOML`, `version = "2.43.0"`), and its contents read back out of
the finished zip.

**Not done here, and owed before publishing**: installing the zip into a clean Blender and pressing Shading, Outlines and
Fix mini once from that install. `docs/packaging/3.8/TESTING.txt` in the viewer repository is the list - 15 steps, in the
order that makes a failure informative - and it exists so that install pass is a checklist rather than an opinion.
