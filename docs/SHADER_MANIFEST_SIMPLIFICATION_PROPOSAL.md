# The shader manifests: what the code reads, what the two files share, and a split interface

**Landed.** The schema in §5 is now the shipped format: `operators/shaders/uma-shader.interface.json` holds what the two
manifests state identically, each shader names it with `extends`, and the prose is in `docs/SHADER_UMASHADER_0_2_6.md`
and `docs/SHADER_SPORK_1_0.md`. The census below is the state *before* the split and is kept as the record of what it
was measured against; the files are now **3,027 + 8,104 + 5,064 bytes over 47 + 83 + 58 lines**, against 39,114 bytes
over 982 lines. `Tools/split_shader_manifests.py` in the exporter repository is the conversion (it refuses to run on an
already-split pair), and `Tools/verify_shader_manifest_expansion.py` is the proof: each shader expands through the real
loader to the file it replaced, `notes` and `settings[].min` set aside.

Two things the split needed that this page's cost table did not list: a part rule with no `material` means the `default`
role - `validate` refused it and the expander now fills it in - and a settings row's range fields fall back to what the
control applies, for a row that states its own `default`.

Two shader manifests ship: `operators/shaders/umashader-0.2.6.json` (id `umashader-0.2.6`, name `Looper`, 19,925
bytes) and `operators/shaders/spork-1.0.json` (id `spork-1.0`, name `Spork`, 19,189 bytes). Together 39,114 bytes and
982 lines, for 2 shaders and 39 settings rows.

This page states what is in them, what the code actually reads out of them, how much of each file is prose, where the
two shaders genuinely differ, and a schema that splits the shared interface from the per-shader remainder. The proposed
schema was built from the two shipped files by a conversion script and expanded back; the expansion reproduces both
manifests with **0 differences** outside the two fields nothing reads (§5.6).

Numbers, and where they come from:

| quantity | how it was measured |
|---|---|
| bytes / chars / lines | `os.path.getsize`, `len(text)`, count of `\n`. Both files are CRLF: bytes = chars + lines |
| prose sizes | `len(manifest["notes"])`, `sum(len(row.get("description","")))` |
| "data only" | the manifest re-serialised with `json.dumps(indent=2, ensure_ascii=False)` after deleting those keys |
| proposed sizes | the same dump of the proposed files, which are written LF and one rule per line |
| which fields the code reads | `grep` over `operators/*.py` for `manifest.get(` / `manifest["` (90 sites), then read each site |
| round-trip | expand(interface, shader) compared field by field against the shipped file, and run through `ShaderManifest.validate` |

## 1. The two files, key by key

Both are one JSON object. The key order differs (`spork-1.0.json` puts `shipped_textures` second, before
`source_image_nodes`), which no reader notices: every consumer reads by key.

| key | umashader-0.2.6 | spork-1.0 | identical? | why |
|---|---|---|---|---|
| `id` | `umashader-0.2.6` | `spork-1.0` | no | identity |
| `name` | `Looper` | `Spork` | no | identity, shown in the chooser |
| `notes` | 5,089 chars | 8,806 chars | no | changelog prose for one library |
| `blend` | `Umashaders-0.2.6.blend` | `SporkShaders.blend` | no | the file the shader is drawn from |
| `collection` | `Icosphere of Materials Collection` | same | **byte-identical** | both libraries name their carrier collection the same |
| `materials` | 5 roles | 7 roles | no | different library materials |
| `source_image_nodes` | 5 spellings | 4 | no | Spork's list omits `Decal Map` |
| `parts` | 6 rules | 7 rules | no | Spork adds `eye_inner`; `face` maps to a different role |
| `textures` | 4 recipes | 6 recipes | no | different node names and a different rule count per recipe |
| `part_inputs` | 1 rule | absent | no | Spork's face is a second group, not a toggle on the first |
| `outline` | 500 chars, 24 lines | same | **byte-identical** | the shell is the add-on's own, and both manifests take it from `Umashaders.blend` |
| `sun` | `Uma Sun [DO NOT DELETE]` | same | **byte-identical** | one empty per library, same name |
| `group_hints` | `["Uma Shader", "Uma Eyes"]` | `["Simple Diff + Shaded", "Simple Diff + Shaded FACE"]` | no | the shader group's own name |
| `settings` | 27 rows, 9,643 chars | 12 rows, 5,638 chars | no | the shader's own socket names |
| `shipped_textures` | `{"blush": …}` | same | **byte-identical** | the decal stand-in map, one drawing |

Four of fourteen values are byte-identical. Of the ten that differ, `group_hints`, `materials` and the 20 vs 5 group
settings rows are per-shader *by nature*; `blend` and `id`/`name` are identity; `notes` is prose. The real
divergence (§4) is narrower than the file size suggests.

Recipes that are byte-identical between the two files: `brows` (83 chars), `eye` (518), `decal` (81). Recipes that
differ: `default` (Looper 5 rules / 742 chars, Spork 3 rules / 348 chars — Spork's three are Looper's first, third and
fourth rules, verbatim). Recipes only one file has: Looper none, Spork `face` (196) and `eye_inner` (196).

Part rules that are byte-identical: `bdy`, `hair`, `brows`, `tail`, `eye` (363 chars of Looper's 549 and Spork's 665).

## 2. What the code reads

Three modules read fields out of a manifest: `ShaderManifest.py` (load/validate/list), `Umashader.py` (apply) and
`UmaShaderControl.py` (the settings table and its drivers). Three more - `Motion.py`, `Properties.py`,
`AddonOperators.py` - use only `ShaderManifest.blend_path`, for the action libraries and one fixed file name.

| field | read at | used for |
|---|---|---|
| `id` | `Umashader.py:362, 674, 702, 2623-2643`; `UmaShaderControl.py:136, 263` | the `uma_shader_source` tag on every datablock a run creates, so two shaders in one scene stay apart |
| `name` | `ShaderManifest.py:243-246`; `UmaShaderControl.py:1023-1920` | panel heading, chooser label, chooser tooltip |
| `blend` | `Umashader.py:2862, 3273`; `ShaderManifest.py:246` | `blend_path`, file to append from |
| `collection` | `Umashader.py:2618, 2639, 2653` | which appended collection is this shader's library |
| `materials` | `Umashader.py:2571, 2653, 2979-2987, 3063`; `UmaShaderControl.py:148, 264` | role → library material name; a copy is `master.copy()` of it |
| `parts` | `Umashader.py:228-231` (`part_rule`), `3044` (recipe lookup), `3028-3040` (the ` [part]` suffix and the role tag); `ShaderManifest.py:116-128` | which part a pmx material is; first substring wins |
| `textures` | `Umashader.py:3044-3046` (`bind_texture`), `660-661` (decals), `1196-1201` (`base_map_node_name`) | one image per node: `source` / `replace` / `keywords` / `optional` / `colorspace` / `set_inputs` |
| `source_image_nodes` | `Umashader.py:2897, 2963-2964` | an accept-list of node spellings on the *old* material, to derive the texture path |
| `part_inputs` | `Umashader.py:3049-3051` | a socket value a part needs (`Toggle If Face`), via `set_group_input` |
| `outline` | `Umashader.py:1856-1877, 1900-1920, 1054-1114, 2480` | group/modifier/material names, `blend`, three socket names **with their identifiers**, `source_attribute`, `width_attribute`, `width` |
| `sun` | `UmaShaderControl.py:146, 317` | the object the *global* settings live on, found inside the shader's own collection |
| `group_hints` | `Umashader.py:1152-1158`; `UmaShaderControl.py:147, 394-399` | which group nodes count as this shader (exact match plus a `.NNN` suffix) |
| `settings` | `UmaShaderControl.py:133-149` and everything downstream | the panel rows, the ID properties, the drivers |
| `shipped_textures` | `Umashader.py:359-364` | path of the blush map, resolved beside the manifest |
| `supports` | `ShaderManifest.supports`; `Umashader.unsupported_class` and `ApplyShader.poll` | which classes of model this shader can shade (`["big"]`, `["mini"]`, both), **absent meaning `["big"]`** so a manifest that omits it cannot enable a mini. Added after this census; see `docs/MINI_UMA.md` |

A settings row is read for exactly these sub-fields:

| sub-field | read at | used for |
|---|---|---|
| `key` | `UmaShaderControl.py:138, 142-145, 530-549, 1063-1130, 1486-1712` | the ID-property name, i.e. the driver data path `'["uma_shader_x"]'` |
| `input` | `:141, 774, 855, 872, 910` | socket on the copy's shader group |
| `material` + `target` | `:851-867, 878-880` | a node *inside* a role's copy (`Cry Switch`, `NoiseGenerator`, …) |
| `section` | `:143, 204` | panel grouping and page order |
| `kind` | `:567, 598, 609` | number vs colour property, and which sentinel "inherit" is |
| `default` | `:533, 600, 1486-1572` | the value created on the sun, and the panel's "differs from default" mark |
| `max`, `soft_min`, `soft_max` | `:614-615` | the property's UI range |
| `description` | `:604, 608` | the property's tooltip — **a read field, not prose** |
| `name` | `:774` | panel label when it differs from `input` (`Crying`, `Tremble rate`) |

### Fields nothing reads

* **`notes`** — 5,089 + 8,806 = 13,895 characters, 36.4% of the two files. No `manifest["notes"]`, `.get("notes")` or
  `notes` reference exists in `ShaderManifest.py`, `Umashader.py` or `UmaShaderControl.py`; the only `notes` in those
  modules belong to unrelated report dicts (`FaceNormals.py:1012`, `FaceRig.py:384`). It is referenced by no gate
  either: `Tools/verify_shader_library.py` reads `settings`, `materials`, `textures`, `source_image_nodes` only.
* **`settings[].min`** — present on 17 of Looper's rows and 8 of Spork's, 451 characters. `ensure_properties` writes
  `min=INHERIT` unconditionally (`UmaShaderControl.py:614`); the row's own `min` is never read anywhere in either
  repository (`grep -n 'get("min"\|\["min"\]'` finds only `FaceRig.py:458`, which reads a different table).
  The value in every row is 0.0 or -3.0 and has no effect.
* `settings[].name` is optional: the label falls back to `input` and then `key` (`UmaShaderControl.py:774`).

So of 14 top-level keys, 13 are read; of the 13 fields a settings row can carry, 12 are read and `min` is not;
`notes` is read by nothing. A fifteenth key, `supports`, was added after this census and is read by
`ShaderManifest.supports`.

## 3. Prose and data

| | umashader-0.2.6 | spork-1.0 | both |
|---|---|---|---|
| file, chars | 19,345 | 18,787 | 38,132 |
| file, lines | 580 | 402 | 982 |
| `notes` | 5,089 (26.3%) | 8,806 (46.9%) | 13,895 (36.4%) |
| `settings[].description` | 2,411 over 27 rows (12.5%) | 2,002 over 12 rows (10.7%) | 4,413 (11.6%) |
| prose, both fields | 7,500 (38.8%) | 10,808 (57.5%) | 18,308 (48.0%) |
| data only, re-serialised | 11,154 | 7,659 | 18,813 |
| `settings` block | 9,643 (49.8%) | 5,638 (30.0%) | — |
| `settings` lines | 371 of 580 (64.0%) | 188 of 402 (46.8%) | — |

35.5% of Spork's `settings` characters are its 12 descriptions (2,002 of 5,638). The Looper `settings` block is 9,643
characters over 27 rows, i.e. 357 characters and 13.7 lines per row (371 lines over 27 rows).

**How much of the data is shared boilerplate.** Taking Looper's 11,154 non-prose characters: 599 are the
`collection` / `sun` / `outline` / `shipped_textures` values, byte-identical in both files; 682 are the `brows`,
`eye` and `decal` recipes; 363 are five of the six part rules; ~348 are the three `default` rules Spork also has.
That is ~1,992 characters, **17.9%** of the non-prose data. The settings block is where the volume is (86% of the
non-prose data), and 3,278 of its 9,643 characters (34%) is the 7 rows both shaders share.

The consequence for the design: deduplicating texture inputs alone moves ~1,992 characters of a 19,345-character
file, 17.9% of its non-prose data. The reduction to 92 lines comes from three levers of comparable size:

| step | Looper lines / chars | Spork lines / chars |
|---|---|---|
| as shipped | 580 / 19,345 | 402 / 18,787 |
| `notes` deleted | 580 / 14,240 | 402 / 9,961 |
| one rule per line, `key`/`kind`/`min` scaffolding gone (same data, no interface) | 140 / 10,407 | 90 / 7,410 |
| shared data moved to the interface (§5) | 92 / 5,496 | 62 / 4,571 |

Each figure is the file re-serialised at that step (`json.dumps(indent=2, ensure_ascii=False)`), so a step's saving
includes the punctuation of the keys it removed: deleting `notes` saves its 5,089 characters plus the 16 characters of
its own key line.

## 4. Where the two shaders genuinely differ

The premise behind a single merged interface — that all uma shaders use the same texture inputs — holds for the
*spelling conventions* and fails for *which rules a part gets*. The evidence:

Recipes `brows`, `eye` and `decal` are byte-identical (§1), and the `Base Map` rule is `{"node": "Base Map", "replace":
["diff", "base"], "colorspace": "Non-Color", "keywords": ["base"]}` in both. `source_image_nodes` overlaps:
`mmd_base_tex`, `Image Texture`, `Diffuse Map`, `Iris Map` appear in both; Spork's list is Looper's minus `Decal Map`.
The base-map node name is `Base Map` in both, which is why `base_map_node_name` works for either
(`Umashader.py:1186-1201`).

Against that, the divergences that a merged recipe would break:

| | umashader-0.2.6 | spork-1.0 |
|---|---|---|
| `parts.face.material` | `default` | `face` |
| `parts.eye_inner` | absent | present, matched on `eye inner` / `eye_inner` |
| recipe `default` | 5 rules (adds `Ctrl Map`, `Emi Map`) | 3 rules |
| recipe for part `face` | falls back to `default` → **5 maps** | `face` → **2 maps** |
| recipe `Emi Map` side effect | `set_inputs` drives `Emmission Toggle` on any group named `Uma Shader` | no such node, no such group |
| `part_inputs` | 1: `Toggle If Face` on the `Uma Shader` group | none — the face is a different group with no such socket |
| `group_hints` | `Uma Shader`, `Uma Eyes` | `Simple Diff + Shaded`, `Simple Diff + Shaded FACE` |
| settings group rows | 20 rows over 10 sections; 12 sections in all | 5 rows over 3 sections; **no socket name in common** (`Emission Intensity` vs `Emission Strength`, `Light Threshold` vs `Light Intensity`) |
| `source_image_nodes` | 5 spellings | 4 |

The same part id therefore binds a different set of images under each shader: `face` takes Diffuse + Ctrl + Shaded +
Base + Emi under Looper and Diffuse + Shaded under Spork. A shared `default` recipe would either drop the emission and
control maps from every Looper body or hand Spork's materials two bindings they have no nodes for — and
`bind_texture` returns `False` silently when the node is absent (`Umashader.py:328-330`), printing nothing unless the
rule is non-optional, so the wrong merge is a no-op that looks like success.

Two further facts a merged interface has to survive, both recorded in the files themselves:

* **Node names inside a material are a property of the library, not of the shader.** Spork's eye needed
  `textures.eye` rewritten because his main-eye node was `mmd_base_tex` while Looper's is `Image Texture`
  (`spork-1.0.json`, `notes`: *"textures.eye had to be rewritten, because his recipe's main-eye node was
  mmd_base_tex while ours is Image Texture"*). The recipe is identical today only because the eye material was copied
  into Spork's library unchanged. The next library will not necessarily be.
* **The recipe namespace is two things at once.** `Umashader.py:3044` looks a recipe up by *part id*
  (`recipes.get(part_type)`), and `apply_decal_material` looks one up by *role* (`recipes.get("decal")`,
  `:660-661`). `spork-1.0.json` relies on the part id `face` and the role `face` being the same word. Looking up by
  `part.material` instead — `recipes.get(part["material"]) or recipes.get("default")` — reproduces every binding the
  two shipped manifests make today, verified part by part for all 13 part ids, and leaves one namespace instead of
  two. That change is worth having on its own, before any schema work.

What is genuinely common is the **role vocabulary** (`default`, `brows`, `eye`, `decal`, `outline`), the **outline
block** (the shell is the add-on's, taken from `Umashaders.blend` by both files), the **carrier collection and sun**
names, the **blush map**, the **part rules** for the parts every uma has, and the **7 settings rows** for the eye
graph and the decal material — those two being physically the same materials in both libraries, which is why the rows
are identical on every field except `key` and wording.

## 5. The proposed schema

Three files in `operators/shaders/`:

```
uma-shader.interface.json     the interface: roles, recipes, part rules, outline, sun, the 7 shared rows   64 lines
umashader-0.2.6.json          one shader: blend, materials, group names, 20 settings rows                92 lines
spork-1.0.json                one shader: blend, materials, group names, 7 part rules, 5 rows            62 lines
example-1.0.json              a new shader that fills the interface with its own library                 18 lines
```

JSON rather than TOML: the loader is `json.load` (`ShaderManifest.py:87`) and both gates parse JSON
(`Tools/verify_shader_library.py:270`), so a TOML manifest means a second parser before any of the simplification
arrives. TOML's one advantage here is comments; the interface file carries a `comment` string instead, and per-row
prose lives in the shader's `doc` page.

### 5.1 Merge rules

1. A manifest with no `extends` is used exactly as it is today. The schema is additive: the loader gains a key, the
   files that exist stay valid.
2. `"extends": "uma-shader.interface"` names another manifest in the same folder (the id, no `.json`). The reader
   expands it into one object; everything downstream sees the expanded form it already understands.
3. Key by key:
   * `id`, `name`, `blend`, `group_hints` — per-shader, never inherited.
   * `materials`, `shipped_textures` — the parent's table with the child's entries laid over it; `null` removes a role.
   * `parts`, `source_image_nodes` — replaced wholesale when present. A part list's order is behaviour
     (first substring wins, `Umashader.py:228-231`), so a list is never merged item by item.
   * `textures` — replaced per recipe. A shader that binds different nodes writes the whole recipe; one that binds
     the same nodes writes nothing.
   * `part_inputs` — replaced when present; absent means none.
   * `settings` — the child's sections first, in the order written; the parent's sections after, in the parent's
     order. That ordering reproduces both existing panels exactly: `Eye highlights` and `Decals` are the last two
     sections of both manifests. A child row that matches a parent row (`stem`, or a shared `key`) replaces that
     row field by field and keeps its position — which is how a shader restates a tooltip without restating the row.
4. A settings row:
   * `key` — the ID-property name verbatim, for a row whose name is deliberately shared with other shaders (both
     files already share `uma_shader_decal_opacity` and `uma_shader_decal_tint`, though each shader's globals live
     on its own sun, so a shared name cannot collide across shaders — `ShaderManifest.py:44-47`).
   * `stem` — the name without the shader's `key_prefix`; the property is then `<key_prefix><stem>`. This is what
     keeps `spork_eye_cry` and `uma_shader_eye_cry` from becoming one name: 19 of Looper's 20 group rows and all 5 of
     Spork's derive from their label, and the one that does not (`uma_shader_world_light`) carries
     `stem`, as do the 7 targeted rows, which have no `input` to derive from.
   * neither — `<key_prefix>` + the label, snake-cased lower.
   * `kind` — derived from `default`'s type: a 4-list is a colour, a number is a number. True of all 39 rows.
   * `min` — not part of the format; nothing reads it.
   * `max`, `soft_min`, `soft_max` — default 8.0 / 0.0 / 2.0, which is the fallback `ensure_properties` already
     applies (`UmaShaderControl.py:614-615`). `soft_min` is 0.0 on every row in both files, so it is written only
     where it is not.
   * `section` — from the enclosing block. `name` — only when the panel label differs from `input`.
   * a targeted row — `material` plus `target: {node|group, socket}` exactly as today, plus its `stem`.
5. `comment` (interface) and `doc` (a page under `docs/`) are for a reader; neither is read by code.

### 5.2 The shared interface — `operators/shaders/uma-shader.interface.json`

Every value below is one of the two manifests' own values, unchanged. `parts` is Looper's table with
`"material": "default"` dropped; the recipes are the three shared ones plus the three `default` rules both files
already carry; `settings` is the 7 rows both files already drive; `outline` is byte-identical in both files.

```json
{
  "comment": ["The interface a uma shader implements. A shader file names a blend, its materials and its own settings; every key absent from that file is read from here."],
  "collection": "Icosphere of Materials Collection",
  "materials": {"brows": "Uma Brows", "decal": "Uma Decal", "outline": "Uma Outline Material"},
  "sun": "Uma Sun [DO NOT DELETE]",
  "shipped_textures": {"blush": "shipped_textures/blush.png"},
  "source_image_nodes": ["mmd_base_tex", "Image Texture", "Diffuse Map", "Iris Map", "Decal Map"],
  "parts": [
    {"id": "bdy", "match": ["bdy", "body"]},
    {"id": "hair", "match": ["hair"]},
    {"id": "brows", "match": ["mayu"], "material": "brows"},
    {"id": "face", "match": ["face", "mayu"]},
    {"id": "tail", "match": ["tail"]},
    {"id": "eye", "match": ["eye"], "material": "eye"}
  ],
  "textures": {
    "default": [
      {"node": "Diffuse Map", "source": true, "colorspace": "sRGB"},
      {"node": "Shaded Map", "replace": ["diff", "shad_c"], "colorspace": "sRGB"},
      {"node": "Base Map", "replace": ["diff", "base"], "colorspace": "Non-Color", "keywords": ["base"]}
    ],
    "brows": [{"node": "Diffuse Map", "source": true, "colorspace": "sRGB"}],
    "eye": [
      {"node": "Iris Map", "source": true, "colorspace": "sRGB"},
      {"node": "Highlight Map 0", "replace": ["eye0", "eyehi00"], "colorspace": "Non-Color", "optional": true},
      {"node": "Highlight Map 1", "replace": ["eye0", "eyehi01"], "colorspace": "Non-Color", "optional": true},
      {"node": "Highlight Map 2", "replace": ["eye0", "eyehi02"], "colorspace": "Non-Color", "optional": true}
    ],
    "decal": [{"node": "Decal Map", "source": true, "colorspace": "sRGB"}]
  },
  "settings": [
    {
      "section": "Eye highlights",
      "rows": [
        {"stem": "eye_cry", "material": "eye", "target": {"node": "Cry Switch", "socket": "Value"}, "name": "Crying", "default": 0.0, "max": 1.0, "soft_max": 1.0, "description": "0 rests the eyes dry, 1 is the wet-eye look: the highlights grow and start to wander. This is the library's own `CrySwitch` - the highlight graph reads it by link, so this is the only thing that decides whether the highlights move"},
        {"stem": "eye_tremble_rate", "material": "eye", "target": {"group": "NoiseGenerator", "socket": "TimeScale"}, "name": "Tremble rate", "default": 2.0, "max": 20.0, "soft_max": 8.0, "description": "How fast the highlight angles wander (the library's NoiseGenerator TimeScale). 2 is the shipped value; 0 freezes the wander and leaves only the size change"},
        {"stem": "eye_tremble_amount", "material": "eye", "target": {"group": "NoiseGenerator", "socket": "Gain"}, "name": "Tremble amount", "default": 0.15, "max": 2.0, "soft_max": 0.6, "description": "How far the highlights wander from where they rest (NoiseGenerator Gain). 0 holds them still, 0.15 is the shipped value, and larger values start to slide the highlights off the eye"},
        {"stem": "eye_color_hi0", "material": "eye", "target": {"node": "Highlight Colour 0", "socket": "Color"}, "name": "Highlight colour", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint multiplied into the first highlight layer (the library's `Color` node). White leaves the map alone; a dimmer colour makes that highlight fainter without touching the threshold that gates it"},
        {"stem": "eye_color_hi1", "material": "eye", "target": {"node": "Highlight Colour 1", "socket": "Color"}, "name": "Second highlight colour", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint multiplied into the second highlight layer (`Color.001`), the same way as the first"}
      ]
    },
    {
      "section": "Decals",
      "rows": [
        {"key": "uma_shader_decal_opacity", "material": "decal", "target": {"node": "UMA Decal Opacity", "socket": "Value"}, "name": "Decal opacity", "default": 1.0, "max": 1.0, "soft_max": 1.0, "description": "How strongly every decal is painted - the blush, the eye manga, the tears. It multiplies the map's own alpha, so 1 is the map as drawn and 0 hides them all. One value for all of them"},
        {"key": "uma_shader_decal_tint", "material": "decal", "target": {"node": "UMA Decal Tint", "socket": "Color"}, "name": "Decal tint", "default": [1.0, 1.0, 1.0, 1.0], "description": "Colour multiplied into every decal's map. White leaves the art alone; dimming it pulls the whole set back without touching their alpha"}
      ]
    }
  ],
  "outline": {
    "group": "Uma Outline v2",
    "modifier": "Uma Outlines",
    "material": "outline",
    "blend": "Umashaders.blend",
    "inputs": {
      "depth_offset": {"name": "Depth Offset", "identifier": "Input_15", "value": 0.0},
      "camera": {"name": "Camera", "identifier": "Input_13"},
      "material": {"name": "Outline Material", "identifier": "Input_18"}
    },
    "source_attribute": "UV3",
    "width_attribute": "UMA_OutlineWidth",
    "width": 0.25
  }
}
```

The file is not a manifest and must not be offered as one: it has no `id`, `name` or `blend`, so
`looks_like_a_manifest` returns `False` (`ShaderManifest.py:251-278`, measured) and `available()` skips it. No filter
needs to be added to `available()`.

### 5.3 A new shader — `operators/shaders/example-1.0.json`

A shader whose library provides `Example Shader` (the `default` role) and `Example Eye`, with two settings of its own.
Everything else — parts, recipes, outline, sun, collection, the blush map, the eye and decal rows — is inherited. The
file is 18 lines and 637 characters, contains 2 real decisions, and the property names it creates are
`uma_shader_shadow_softness` and `uma_shader_emission_strength` by derivation. `validate()` returns `[]` for it and
`looks_like_a_manifest` returns `True` once expanded, measured.

```json
{
  "id": "example-1.0",
  "name": "Example",
  "blend": "ExampleShaders.blend",
  "doc": "docs/SHADER_EXAMPLE_1_0.md",
  "extends": "uma-shader.interface",
  "materials": {"default": "Example Shader", "eye": "Example Eye"},
  "group_hints": ["Example Shader"],
  "settings": [
    {
      "section": "Shading",
      "rows": [
        {"input": "Shadow Softness", "default": 0.15, "max": 1.0, "soft_max": 1.0, "description": "How far the lit side fades into the shaded side"},
        {"input": "Emission Strength", "default": 0.0, "max": 8.0, "soft_max": 3.0, "description": "Glow added on top of the shaded look"}
      ]
    }
  ]
}
```

### 5.4 The two shipped shaders under the schema

| | umashader-0.2.6 | spork-1.0 |
|---|---|---|
| lines | 580 → **92** | 402 → **62** |
| characters | 19,345 → **5,496** | 18,787 → **4,571** |
| settings sections written | 10 | 3, plus 2 that only restate a tooltip |
| parts written | none (inherits all 6) | 7 |
| recipes written | `default` (5 rules) | `face`, `eye_inner` |
| interface + shader | 64 + 92 = 156 lines | 64 + 62 = 126 lines |
| both shaders + interface | 982 lines / 38,132 chars → **218 lines / 14,972 chars** (39.3% of the characters) | |

Looper's 92 lines carry 20 settings rows over 10 sections; Spork's 62 carry 5 rows over 3 sections plus 6 rows in
2 further sections that only restate a tooltip. Appendix A and Appendix B are the two files as the conversion script emits them.

Looper's file now names 2 decisions per row (`input`, `default`) plus its range and tooltip, where the shipped file
names 10 fields over 12 lines. The part table, the outline, the collection, the sun and the 7 shared rows are not in
the file at all.

### 5.5 What the change costs in code

| change | where | size |
|---|---|---|
| read `extends`, expand before validating | `ShaderManifest.load`, a new `_expand` beside `validate` | ~30 lines |
| a part rule may omit `material` (`or "default"`) | `Umashader.py:2979` | 1 line |
| `validate` unchanged; `looks_like_a_manifest` unchanged | `ShaderManifest.py:96-190, 251-278` | 0 |
| `table_for` unchanged: the expansion produces today's row shape | `UmaShaderControl.py:106-150` | 0 |
| recipe lookup by role as well as part id (optional, §4) | `Umashader.py:3044` | 1 line |
| the gate must expand before it checks | `Tools/verify_shader_library.py:103-147` (imports `ShaderManifest.load` rather than re-parsing; note the two hardcoded names at `:270`) | ~5 lines |
| `docs/SHADER_UMASHADER_0_2_6.md`, `docs/SHADER_SPORK_1_0.md` | new, hold the 13,895 characters of `notes` and the library sha256/byte-size records the notes carry | — |

Every other consumer reads a field the expanded object has. `grep` over the three modules that read a manifest finds 90
references to one, and every field they name is in the table in §2.

### 5.6 Migration and verification

The order that keeps both files working at every step:

1. Add `extends` and the expander to `ShaderManifest.py`. No manifest uses it yet; nothing else changes. Old files
   stay valid because a manifest without `extends` is itself.
2. Move `notes` to `docs/` and rewrite each file in the one-rule-per-line form. This is the `580 → 140` and
   `402 → 90` step and needs no code.
3. Extract `uma-shader.interface.json` from Looper's file and add `extends` to both. This is the `140 → 92` and
   `90 → 62` step.
4. Teach `Tools/verify_shader_library.py` to expand, and show it failing on the pre-change manifests before it
   passes on the new ones (`AGENTS.md`: a gate that has never gone red is a comment).

Verification already performed on the proposal: the conversion script expands `uma-shader.interface.json` plus each
proposed shader file and compares the result against the shipped manifest field by field.

| check | umashader-0.2.6 | spork-1.0 |
|---|---|---|
| differences after dropping `notes` and each row's `min` | **0** | **0** |
| `ShaderManifest.validate` on the expansion | `[]` | `[]` |
| `ShaderManifest.validate` on the shipped file | `[]` | `[]` |
| `looks_like_a_manifest` on the expansion | `True` | `True` |
| `looks_like_a_manifest` on the interface file | `False` | — |

Nothing the code reads today is lost: the two fields that disappear (`notes`, `settings[].min`) are the two nothing
reads (§2), and both are recorded here so their content is not lost with the files.

## 6. Risks

1. **The premise is false for `face`, `eye_inner` and the `default` recipe** (§4). A single shared recipe binds 5 maps
   where the shader wants 2, or binds nothing at all: `bind_texture` returns `False` silently for a node that is not
   there (`Umashader.py:328-330`), and `optional` rules print nothing. The interface therefore shares the *role
   vocabulary* and the 7 rows, and leaves recipes per shader. Sharing them is a convenience both current libraries
   happen to satisfy; the files themselves record a case where they did not (Spork's eye node was `mmd_base_tex`).
2. **`notes` carries records that no other file has** — the library sha256 and byte size (`9157B21A7F38…`,
   243,002 bytes for `Umashaders-0.2.6.blend`), the reason each option exists, and the list of what was removed. The
   gate's own docstring cites a stale copy of that hash (`Tools/verify_shader_library.py:19`). Moving `notes` out is
   only safe with the text landing in `docs/` in the same commit; a summary in the manifest would be lost the next
   time the file is rewritten.
3. **The gate hardcodes the two file names** (`Tools/verify_shader_library.py:270`) and reads `settings`, `textures`
   and `source_image_nodes` directly. Until it expands `extends`, it reports every node a recipe names as missing.
   It has to change in the same commit as the manifests, and its `--selftest` tamper cases need the new shape.
4. **Property names are driver paths.** `key` becomes an ID property on the sun and a driver data path in the user's
   `.blend` (`UmaShaderControl.py:530-549, 803`). `stem` plus `key_prefix` keeps every existing name
   (`uma_shader_eye_cry`, `spork_eye_cry`), and that is why `stem` exists rather than a plain derivation; a shader
   authored without care would silently rename 5–20 properties and leave the old ones on the sun as dead custom
   properties, which `unhook` would only clean up on a re-run.
5. **A row's `description` is a tooltip, not documentation.** Shortening prose in the rows is a change to what a user
   sees in Blender's Custom Properties panel. Two Looper rows and four Spork rows are over 200 characters, and those
   are the ones worth trimming; the interface owns the 7 rows both shaders share, so trimming one file trims both
   shaders.
6. **Merging rows by name across shaders is only safe because each shader's globals live on its own sun**
   (`UmaShaderControl.shader_host` → `_find_sun` inside the collection tagged `uma_shader_source`,
   `UmaShaderControl.py:309-317`). Both files already share `uma_shader_decal_*` on purpose. If a future shader were
   to share a *keyed* row with a different default, whichever shader hooked first would seed the sun and the second
   would read it — a fault the current two files cannot show, because their 7 shared rows have identical defaults.

## 7. What this proposal does not fix

* The settings rows remain per shader: 20 socket names for Looper and 5 for Spork, with nothing in common. They are
  the shader's interface to a user; only their syntax got shorter (12 lines per row → 1).
* The row syntax is still JSON, so a trailing comma or a stray quote is still an error the loader reports as
  "not valid JSON". A `.json` file cannot carry a comment beside a row; the `description` field and the shader's
  `doc` are where prose belongs.
* There is no editor. Making a row editable outside a text editor is a UI change, not a schema change, and this page
  does not propose one.

---

## Appendix A — `umashader-0.2.6.json` under the proposal (92 lines, 5,496 chars)

The file as the conversion script emits it: 20 rows over 10 sections, one row per line, the section block on three
lines.

```json
{
  "id": "umashader-0.2.6",
  "name": "Looper",
  "blend": "Umashaders-0.2.6.blend",
  "doc": "docs/SHADER_UMASHADER_0_2_6.md",
  "extends": "uma-shader.interface",
  "key_prefix": "uma_shader_",
  "materials": {"default": "Uma Shader", "eye": "Uma Eyes"},
  "group_hints": ["Uma Shader", "Uma Eyes"],
  "textures": {
    "default": [
      {"node": "Diffuse Map", "source": true, "colorspace": "sRGB"},
      {"node": "Ctrl Map", "replace": ["diff", "ctrl"], "colorspace": "Non-Color", "keywords": ["ctrl"]},
      {"node": "Shaded Map", "replace": ["diff", "shad_c"], "colorspace": "sRGB"},
      {"node": "Base Map", "replace": ["diff", "base"], "colorspace": "Non-Color", "keywords": ["base"]},
      {"node": "Emi Map", "replace": ["diff", "emi"], "colorspace": "Non-Color", "set_inputs": [{"group": "Uma Shader", "input": "Emmission Toggle", "value": 1}]}
    ]
  },
  "part_inputs": [{"part": "face", "group": "Uma Shader", "input": "Toggle If Face [0=Off,1=On]", "value": 1}],
  "settings": [
    {
      "section": "World Light",
      "rows": [
        {"stem": "world_light", "input": "Toggle World Light Influence", "default": 0.0, "max": 1.0, "soft_max": 1.0, "description": "Off: the shader's own light direction (the sun empty) decides which side is lit. On: the scene's real lighting does, sampled through a Diffuse BSDF and Shader to RGB - the release note's option for the shader to react to world lighting. 0 is off, 1 is on"}
      ]
    },
    {
      "section": "Light Threshold",
      "rows": [
        {"stem": "light_threshold", "input": "Light Threshold", "default": 0.2, "max": 4.0, "soft_max": 1.0, "description": "How dark a shaded area has to be before it counts as shadow. Lower catches more of the model; higher keeps more of the flat colour"}
      ]
    },
    {
      "section": "Global Color",
      "rows": [
        {"stem": "global_color", "input": "Global Color", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint multiplied over the whole character, over both the lit and the shaded side - the release note's global colour tint"}
      ]
    },
    {
      "section": "Diffuse",
      "rows": [
        {"stem": "diffuse_intensity", "input": "Diffuse Intensity", "default": 1.0, "max": 8.0, "soft_max": 3.0, "description": "Strength of the lit (diffuse) side of the character"},
        {"stem": "diffuse_saturation", "input": "Diffuse Saturation", "default": 1.0, "max": 4.0, "soft_max": 2.0, "description": "Colour saturation of the lit side. 0 is greyscale, 1 is the texture's own colours"},
        {"stem": "diffuse_color", "input": "Diffuse Color", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint of the lit side, multiplied over the texture"}
      ]
    },
    {
      "section": "Shaded",
      "rows": [
        {"stem": "shaded_intensity", "input": "Shaded Intensity", "default": 1.0, "max": 8.0, "soft_max": 3.0, "description": "Strength of the shadowed side"},
        {"stem": "shaded_saturation", "input": "Shaded Saturation", "default": 1.0, "max": 4.0, "soft_max": 2.0, "description": "Colour saturation of the shadowed side"},
        {"stem": "shaded_color", "input": "Shaded Color", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint of the shadowed side, multiplied over the texture"}
      ]
    },
    {
      "section": "Metallic",
      "rows": [
        {"stem": "metallic_intensity", "input": "Metallic Intensity", "default": 1.0, "max": 8.0, "soft_max": 3.0, "description": "Strength of the metallic response"},
        {"stem": "metallic_color", "input": "Metallic Color", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint of the metallic response"}
      ]
    },
    {
      "section": "Highlight",
      "rows": [
        {"stem": "highlight_intensity", "input": "Highlight Intensity", "default": 1.0, "max": 8.0, "soft_max": 3.0, "description": "Strength of the specular highlight"},
        {"stem": "highlight_color", "input": "Highlight Color", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint of the specular highlight"}
      ]
    },
    {
      "section": "Ambient Rimlight",
      "rows": [
        {"stem": "ambient_rimlight_size", "input": "Ambient Rimlight Size", "default": 0.1, "max": 4.0, "soft_max": 1.0, "description": "Width of the ambient rim, the light that wraps the whole silhouette"},
        {"stem": "ambient_rimlight_intensity", "input": "Ambient Rimlight Intensity", "default": 1.0, "max": 8.0, "soft_max": 3.0, "description": "Strength of the ambient rim"},
        {"stem": "ambient_rimlight_color", "input": "Ambient Rimlight Color", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint of the ambient rim"}
      ]
    },
    {
      "section": "Rimlight",
      "rows": [
        {"stem": "rimlight_size", "input": "Rimlight Size", "default": 0.1, "max": 4.0, "soft_max": 1.0, "description": "Width of the directional rim, the edge light on the lit side"},
        {"stem": "rimlight_intensity", "input": "Rimlight Intensity", "default": 1.0, "max": 8.0, "soft_max": 3.0, "description": "Strength of the directional rim"},
        {"stem": "rimlight_color", "input": "Rimlight Color", "default": [1.0, 1.0, 1.0, 1.0], "description": "Tint of the directional rim"}
      ]
    },
    {
      "section": "Emission",
      "rows": [
        {"stem": "emission_intensity", "input": "Emission Intensity", "default": 1.0, "max": 8.0, "soft_max": 3.0, "description": "Strength of the glow on the parts that have an emission texture (the eyes, mostly)"}
      ]
    }
  ]
}
```

## Appendix B — `spork-1.0.json` under the proposal (62 lines, 4,571 chars)

The first three sections are the shader's own; `Eye highlights` and `Decals` only restate a tooltip, taking the
interface's `stem`, key, target and default and replacing the description. That is the field-level merge of §5.1
rule 3, and it is why Spork keeps its own wording without restating 7 rows in full.

```json
{
  "id": "spork-1.0",
  "name": "Spork",
  "blend": "SporkShaders.blend",
  "doc": "docs/SHADER_SPORK_1_0.md",
  "extends": "uma-shader.interface",
  "key_prefix": "spork_",
  "materials": {"default": "Spork Shader", "face": "Spork Shader Face", "eye": "Spork Eye", "eye_inner": "Spork Eye Inner"},
  "group_hints": ["Simple Diff + Shaded", "Simple Diff + Shaded FACE"],
  "parts": [
    {"id": "eye_inner", "match": ["eye inner", "eye_inner"], "material": "eye_inner"},
    {"id": "bdy", "match": ["bdy", "body"], "material": "default"},
    {"id": "hair", "match": ["hair"], "material": "default"},
    {"id": "brows", "match": ["mayu"], "material": "brows"},
    {"id": "face", "match": ["face", "mayu"], "material": "face"},
    {"id": "tail", "match": ["tail"], "material": "default"},
    {"id": "eye", "match": ["eye"], "material": "eye"}
  ],
  "source_image_nodes": ["mmd_base_tex", "Image Texture", "Diffuse Map", "Iris Map"],
  "textures": {
    "face": [{"node": "Diffuse Map", "source": true, "colorspace": "sRGB"}, {"node": "Shaded Map", "replace": ["diff", "shad_c"], "colorspace": "sRGB"}],
    "eye_inner": [{"node": "Diffuse Map", "source": true, "colorspace": "sRGB"}, {"node": "Shaded Map", "replace": ["diff", "shad_c"], "colorspace": "sRGB"}]
  },
  "settings": [
    {
      "section": "Shadow Softness",
      "rows": [
        {"stem": "shadow_softness", "input": "Shadow Softness", "default": 0.15, "max": 1.0, "soft_max": 1.0, "description": "How far the lit side fades into the shaded side. His own default is 0.15; 0 is a hard two-tone split and 1 is the whole band"}
      ]
    },
    {
      "section": "Emission",
      "rows": [
        {"stem": "emission_strength", "input": "Emission Strength", "default": 0.0, "max": 8.0, "soft_max": 3.0, "description": "Glow added on top of the shaded look, off at 0.0 as his own files ship it"}
      ]
    },
    {
      "section": "Light",
      "rows": [
        {"stem": "highlight_color", "input": "Highlight Color", "name": "Highlight colour", "default": [0.6386, 0.4212, 0.4204, 1.0], "description": "The colour of the highlight pass his newer group adds - a second diffuse lit with this instead of the material's own maps, so the lit side picks up a warm edge. His own value is 0.6386, 0.4212, 0.4204; white makes the highlight neutral. It is a small part of the surface by design (measured: a green highlight moved 2.9% of a bust view), and it does nothing on the FACE variant, which has no such socket"},
        {"stem": "light_intensity", "input": "Light Intensity", "name": "Light intensity", "default": 0.0, "max": 1.0, "soft_min": -3.0, "soft_max": 1.0, "description": "Raises or lowers where his group's shadow threshold sits, i.e. how much of the surface counts as lit. His own default is 0; his group clamps it between -3 and 0.99, so a positive value flattens the shadow almost away and a negative one grows it"},
        {"stem": "colored_light", "input": "Colored Light", "name": "Coloured light", "default": 1.0, "max": 1.0, "soft_max": 1.0, "description": "Blends between the lit colour picking up the light's own tint (1, his default) and his curved, uncoloured ramp (0). At 0 the highlight branch is dropped, so a scene lit with a strongly coloured sun reads flatter"}
      ]
    },
    {
      "section": "Eye highlights",
      "rows": [
        {"stem": "eye_cry", "description": "0 rests the eyes dry, 1 is the wet-eye look: the highlights grow and start to wander. The eye is Looper's graph in Spork's library, so this is the same `CrySwitch` the Looper shader's own row drives"},
        {"stem": "eye_tremble_rate", "description": "How fast the highlight angles wander (the shared NoiseGenerator group's TimeScale). 2 is the shipped value; 0 freezes the wander"},
        {"stem": "eye_tremble_amount", "description": "How far the highlights wander from where they rest (NoiseGenerator Gain). 0.15 is the shipped value"},
        {"stem": "eye_color_hi0", "description": "Tint multiplied into the first highlight layer. White leaves the map alone"},
        {"stem": "eye_color_hi1", "description": "Tint multiplied into the second highlight layer"}
      ]
    },
    {
      "section": "Decals",
      "rows": [
        {"key": "uma_shader_decal_opacity", "description": "How strongly every decal is painted - the blush, the eye manga, the tears. It multiplies the map's own alpha, so 1 is the map as drawn and 0 hides them all. One value for all of them; the same row the Looper manifest drives, so a scene wearing both shaders shares it."}
      ]
    }
  ]
}
```
