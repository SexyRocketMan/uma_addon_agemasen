# Morph (shape key) names

UmaViewer can spell a morph three ways, and this addon does not care which one a model uses. Operators ask
for a morph by *meaning* - group, action tag and side - and `uma_addon/addons/uma_addon/utils/naming.py`
resolves whichever spelling the mesh actually carries.

| spelling | example | who writes it |
|---|---|---|
| `tagged` | `EyeBrow_1_R(WaraiA)[M_Face]` | stock UmaViewer, and the Agemasen fork in mode 0 |
| `short` | `EyeBrow_1_R` | Agemasen fork modes 1 and 2, older forks |
| `unified` | `Brow_WaraiA_R` | Agemasen fork mode 3, the default there |

`unified` exists because a vmd morph name field holds only 15 bytes of shift-jis: the `tagged` spelling can
never be used to drive an exported model, and the `short` spelling says nothing about what the morph does.
The unified spelling is `<group token>_<romaji tag>[_<side>]`, with `EyelidHideA/B` abbreviated to
`LidHideA/B` so the longest tags still fit.

## Asking for a morph

```python
from ..utils import naming

# the name of the key describing (group, tag, side), or None
name = naming.find(shape_keys, "Eye", "XRange", "R", index=20, mesh="M_Face")

# both sides at once: (left, right), either of which may be None
left, right = naming.pairs(shape_keys, "EyeBrow", "WaraiA", index=1, mesh="M_Face")

# the name a *new* key should get, following whatever the mesh already uses
name = naming.target_name(shape_keys, "Ear", tag, side, index=i, mesh="M_Hair")
```

Every lookup tries the unified spelling first, then the tagged one, then the short one, and finally falls back
to scanning the mesh: any key that parses to the same group/tag/side is accepted, whatever its spelling. The
`index` and `mesh` arguments are only needed for the two older spellings, which carry them.

`naming.convention(shape_keys)` reports which spelling a mesh mostly uses (`"unified"`, `"tagged"`,
`"short"`, or `None`), and `naming.parse(name)` splits any of the three into
`{"group", "index", "side", "tag", "spelling"}`.

## Overrides

An optional `naming_overrides.json` next to this addon can force a spelling or rename a tag, for a model whose
names do not fit the grammar:

```json
{
  "convention": "unified",
  "tags": { "EyelidHideA": "LidHideA", "SomeNewTag": "Short" }
}
```

A broken override file is ignored with a message rather than breaking the addon.

## Where it is used

* `operators/AddonOperators.py` - the eye range morphs, when it builds the eye controls, and the eye-control
  guard that refuses to delete the `Eye_L` / `Eye_R` vertex groups unless all four morphs resolved.
* `operators/AddonOperators2.py` - `CombineShapekeys`, which pairs the left and right keys of an eyebrow, eye
  or ear morph.
* `operators/EarConvert.py` - creating the missing ear keys and finding them again for the drivers.

## What the panel shows

The Morphs panel lists one **family** at a time - the text before a morph's first underscore, so `Brow_WaraiA_R` is a
Brow morph and `Eye_2_L` an Eye one, identically under all three spellings - and two things about how the rows read:

* **inside a family tab the prefix is dropped**: `Eye_2_L` reads `2_L`, because every row there begins with it. The
  **All** tab keeps it, because that is what tells the families apart when they are listed together.
* a **search box** filters the rows by name, matching either the row's own text or the name the export wrote, so
  `CloseA` finds a tagged `Eye_2_L(CloseA)[M_Face]` and `@_@` finds the manga keys whatever they are spelled. A query
  that matches nothing says so rather than leaving an empty box.

Both are display only: the shape keys are untouched, and the filter is not stored on the model.

**Only keyframed** is the third row of that box: it lists only the morphs that something actually animates - a
keyframe or a **driver** on the key's own value. Both count, and both are read: most of a character's morphs are driven
rather than keyed, so a keyframe-only test would list almost nothing. A morph is animated when its shape keys'
animation data carries an fcurve whose data path is `key_blocks["<name>"].value` - from the active action, from an NLA
strip, or from the drivers.

That read has one trap worth knowing about: **from Blender 4.4 an action is slotted**, and a keyframed model's fcurves
live in `action.layers[].strips[].channelbags[]` while `action.fcurves` comes back **empty**. A check that only reads
`action.fcurves` therefore reports a fully keyframed character as having no keyframes at all - silently, since the panel
would just draw nothing. `MorphFamilies.animation_fcurves` reads both spellings, so the same code works on 4.2 (plain
actions) and on 4.5/5.x (slotted ones).

**Cost, measured** with `Tools/probe_morph_panel_cost.py` on 1001 (205 keys over 7 families): the label and filter pass
is **81 us per redraw** with an empty query and 103 us with a query matching everything, against the **142 us** the
grouping it sits on already cost per redraw. The friendly-spelling table is a dict rather than a scan per row for that
reason: as a scan it measured at the whole cost of the feature (173 us), and the dict brought it down. The
keyframed-only switch costs **0.6 us** on an export that carries no animation and **242 us** when all 205 keys are
keyed, and it is only read while the switch is on - so a panel nobody has switched is unchanged.
