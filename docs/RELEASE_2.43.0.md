# Blender add-on 2.43.0

Released 6 December 2026. Pairs with AgemaViewer **3.8**.

| | |
|---|---|
| release | <https://github.com/SexyRocketMan/uma_addon_agemasen/releases/tag/v2.43.0> |
| archive | `BuildDev/uma_addon-2.43.0.zip` in the viewer repository (7,310,488 B) |
| sha256 | `87E8350C3D0800F0D3AF391D23693DFD206CA88D7C0CE08B160E4622BCA3F26B` |
| version | 2.43.0, in both `blender_manifest.toml` files |
| validated | `blender --command extension validate` → `Success parsing TOML` |

## Changes since 2.42.0

* **The settings panel is the shader's interface.** Every row is an input socket of the node group a material wears:
  socket name is the label *and* the Custom Property it saves, interface panel the section, description the tooltip,
  Min/Max the slider range, default what a freshly shaded character starts at. Looper's manifest states no row;
  Spork's states two.
* **A role may wear several groups** — `role_groups = { eye = ["Cry system", "NodeGroup"] }`. The first group wins a
  socket two of them offer, and a socket is data only when every group offering it is linked.
* **The eye and decal controls are sockets on their own groups**: cry, tremble rate, tremble amount, highlight threshold
  and the two highlight colours on the eye's graphs; decal opacity and tint on `Decal Shader`. Their tooltips and shipped
  defaults came with them, and the sockets are named for the properties a saved file holds — `Eye Cry`,
  `Eye Tremble Rate`, `Eye Tremble Amount`, `Eye Color Hi0`, `Eye Color Hi1`.
* **The values are loose Custom Properties** on the character's root empty (`uma_shader_eye_cry`). An `IDPropertyGroup`
  cannot carry tooltips or ranges; a generated `PropertyGroup` reads 0 in a file opened without this add-on.
* **Manifest format**: a shader is a folder under `operators/shaders/` holding one `.blend` and one `manifest.toml`, with
  the id and library read from the folder. Keys are `uma_types`, `property_prefix`, `shader_group`, `role_materials`,
  `role_groups`, `bodyparts` (`name_contains`, `role`), `[[maps]] part = "..."`, `bodypart_sockets`,
  `model_map_nodes`. The viewer repository's `docs/MANIFEST_FORMAT.md` is the contract; no legacy spellings.
* **New validation**: a map rule filed under a role instead of a bodypart; a `colorspace` Blender does not know; a role
  whose declared group no material wears; and the slots no bodypart rule claimed, which the run now names.
* **A decal graph that arrives renamed binds again** — `Uma Decal` came into Spork's library as `Decal Map.001`, and a
  map rule naming `Decal Map` found nothing. Map binding and the decal master's guard both match `.###`.
* **Upstream's outline is kept in the library** as `Uma Outlines (upstream)` plus its material, for comparison.
* **The face-rig row is hidden** behind a preferences switch, "Show work-in-progress rows"; its operators stay
  registered.
* **"Contain the outline" stays**: it points the shell at the camera, writes `UMA_OutlineWidth` and assigns the shell's
  material. `Shading` no longer builds the shell; `Outlines` does.

## Gates

| gate | result |
|---|---|
| `Tools/verify_setting_derivation.py --interfaces` | PASS, 65 checks (28 Looper rows, 14 Spork) |
| `Tools/verify_setting_derivation.py --selftest` | PASS |
| `Tools/verify_face_rig.py` | PASS |
| `Tools/verify_shader_roles.py` | PASS |
| `Tools/verify_shading_settings.py` | PASS, 4 checks |
| `Tools/verify_shader_scope.py` | FAIL, 10 of 33 — unchanged from the pre-rework tree |

## Install test

Built from the committed tree and validated: `Success parsing TOML`, `version = "2.43.0"`; 73 entries carrying the four
`.blend` libraries, all three TOML manifests and the shared interface.

Installing the zip into a clean Blender and pressing Shading, Outlines and Fix mini once from that install had **not**
been done when this release was tagged. `docs/packaging/3.8/TESTING.txt` in the viewer repository is the list.
