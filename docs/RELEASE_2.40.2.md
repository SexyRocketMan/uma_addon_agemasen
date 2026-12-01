# UMA Addon 2.40.2 — Spork gets the rebuilt outline group, and the group is arranged

A patch on 2.40.1 with two changes, both of them about the same group: the **Spork** shader now shades with
`Uma Outline v2` like Looper does, and the four v2 trees in the shipped library have been laid out with Node
Arrange instead of sitting where the build script left them.

| | |
|---|---|
| file | `uma_addon-2.40.2.zip` (6.7 MB, 7,026,228 bytes) |
| sha256 | `F598D760AC8E7E5F82B0DFB36061E2C1CDCADFD30EA17D3ACC5CB51EECF9D78A` |
| Blender | 5.2 floor, unchanged |
| reports as | 2.40.2, **63** `uma.*` operators |

## What was wrong

The two manifests both take their shell out of `Umashaders.blend`, and their `outline` blocks were identical
except for one string: Looper's named `Uma Outline v2` and **Spork's still named `Uma Outlines`**, the 65-node
group v2 replaced. So a scene set to Spork got the old shell, and the only place that showed was the modifier's
group name — `Uma Outlines [cutout]` against `Uma Outline v2 [cutout]` — which nothing printed.

Measured before the change, one model, the shader read back through the add-on's own resolver:

| shader | shell it wore |
|---|---|
| `umashader-0.2.6` (Looper) | `Uma Outline v2 [cutout]` |
| `spork-1.0` (Spork) | **`Uma Outlines [cutout]`** |

and after it, both read `Uma Outline v2 [cutout]`. The *picture* is unchanged by that switch, which is the
point: with Spork's manifest pointing at the old group and then at v2, three framings on 1038/26 differ in
**0 of 1,048,576 pixels**, against a control rendered with the shell muted that differs by **21,282** — so the
shell is in both pictures and occupies the same pixels.

## The arrangement

`Uma Outline v2` and its three sub-groups were built by a script and never laid out: nodes were clear of each
other and every link pointed right, so the tidiness check passed (0 overlaps, 0 links backwards) while the trees
were a pile. The check cannot see the difference, and it is worth knowing that it cannot.

What found it was the picture - `Tools/dump_node_tree.py` + `Tools/draw_node_tree.py` in the viewer checkout -
and what fixed it was Node Arrange over the four trees. Recorded before and after:

| | before | after |
|---|---|---|
| nodes moved | — | **43 of 43** |
| links | 58 | **58**, the same ones, socket for socket |
| node set and types | — | identical |
| render of the shaded character | — | **0 differing pixels** at three framings |

So the tidy is cosmetic, which is what a layout change has to be. The library's SHA256 moved from
`363586B2…8476` to `65866C16…C264`, and `build_static_outline_group.py --selftest` still reports the old family
unchanged (`65 nodes, 86 links, 17 sockets`, signature `cadd522ba93b214c` both runs).

## How it was built and tested

```powershell
# stage the extension root without docs/, .git, *.blend1 / *.blend.bak and __pycache__, then
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir <staged> --output-dir <BuildDev>
```

Install-tested from the archive in an empty profile (`BLENDER_USER_RESOURCES` pointed at a fresh folder, only
mmd_tools beside it), once per shader, each run importing the same export and reading back what the modifier
wears:

```
RESULT version (2, 40, 2) | shader 'umashader-0.2.6' (Looper) | shade {'FINISHED'} | shell ['Uma Outline v2 [cutout]'] | problems 0
RESULT version (2, 40, 2) | shader 'spork-1.0' (Spork)     | shade {'FINISHED'} | shell ['Uma Outline v2 [cutout]'] | problems 0
```

The archive's `Umashaders.blend` hashes to the working tree's (`65866C16…C264`), so the arranged library is what
ships rather than whatever was on disk during the build.

Gates re-run after the change, from the viewer checkout under Blender 5.2:

| gate | result |
|---|---|
| `verify_shader_library.py` | `RESULT: PASS - 6 check(s), 0 failure(s)` |
| `verify_outline_library.py` | `RESULT: PASS - 4 check(s), 0 failure(s)` |
| `verify_shared_materials.py` | `RESULT: PASS - 8 check(s), 0 failure(s)` |
| `build_static_outline_group.py --selftest` | signature `cadd522ba93b214c` twice, 65 nodes / 86 links / 17 sockets |

## What to test, by name

1. **Set the shader to Spork and shade a character.** The outline's modifier should be named
   `Uma Outline v2 [cutout]` and the picture should look exactly as it did under Spork before this build — the
   shell is the same one, measured to the pixel. What changes is *which group you are editing* when you open the
   modifier.
2. **Set it back to Looper.** Same group name, same picture.
3. **Open the modifier's group** in the node editor: the four v2 trees are laid out in columns now.

## Known, unchanged

Everything in `docs/RELEASE_2.40.1.md` under *Known*, including the parked bib colour, the `Fix mini` layout-B
question and the Blender 5.3 Edit Mode crash.
