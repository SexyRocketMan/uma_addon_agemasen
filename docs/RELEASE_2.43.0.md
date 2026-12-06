# Blender add-on 2.43.0

I haven't done releases here in a while, so I'll note down all the major changes I remember since last one:
- Added a unified shader control panel (so you don't have to change the values in each slot). It stores the shader values on the uma root empty as plain custom properties, and those are wired via drivers to each shader copy.
- Shading setup reworked:
-- Shaders are shipped as a directory - library file and a toml manifest. This should make adding user shaders actually viable.
-- Looper's shader updated to 0.26 (@looperhonstropy)
-- Added Sporks shader (@HoldsUpSpork)
-- Added a simple unlit shader (example for users adding their own shaders)
-- Added an automatic face normal transfer from a static donor as an optional step during the shading setup
- MMR dropped as a dependency
- Added a pregnancy toggle
- Added an optional advanced morphs setup step to the shading setup - uv animations mostly
- Added a morph control panel that allows you to select a subset using the morph prefix (Eye_, Mouth_), search the list and display only keyframed/driven morphs
- Uma Outlines reworked to support transparency on the shell using the same texture channel as the shaders. The new version uses the outline normals by default (UV4). The outlines setup writes attrubutes for the geonode setup, keep that in mind
- Shading and outlines setup decoupled 
- Diffuse texture is now set as the active one so you can use solidview with textures enabled - make sure to enable backface culling so the outlines don't block the real geometry
- Controller generation should work with chibis now

---

The release record.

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
