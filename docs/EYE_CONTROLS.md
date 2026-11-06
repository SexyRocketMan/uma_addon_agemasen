# The eye controls: why one eye bone moved the other eye

Reported by a user of 2.35.19 on a model of Aston Machan: after *Refine Structure*, rotating one eye
bone deformed part of the **other** eye. Not reproducible on models exported here.

This is what it was, how it was measured, what changed, and why it can look like it comes and goes.

## When it arrived

The defect is as old as the eye controls themselves — there was never a working version of this
feature:

| | |
|---|---|
| introduced | upstream commit `d96d97b`, **2026-02-21**, manifest version **2.6.0** (`AddonOperators.fix_eye_shapekeys`, and in the same snapshot `symmetry_snap` + `shape_key_mirror`) |
| changed since | nothing in the mechanics until 2.35.20 — the fork only replaced the four *literal* morph names with `naming.find` (2026-09-21, so modes 0/1/2 all resolve) |
| shipped to users in | every release from then on, upstream 2.6.0 through this fork's 2.35.19 |

So an answer to "when did this start" is: with the first build that had bone-driven eye controls. What
changed in October–November is not the code but the *models* reaching it — models exported here are
exactly symmetric, models from other packs are not.

## Why it can seem to disappear

The outcome is a pure function of the eye geometry: which vertices have an exact mirror twin decides
which ones the old mirror left behind. No randomness is involved, so **the same `.pmx` with the same
add-on version always gives the same result** — if a report goes away on a retry, something about the
input changed, not the bug. There are two ways that happens:

* **A different export of the same character.** Ours are exactly symmetric (46/46 vertices to
  0.000000 m); the reported file was 34/46. Re-import an export made here and the symptom vanishes
  for that model. It comes back on the next model from elsewhere.
* **The knife edge.** `symmetry_snap` moved the eye toward symmetry before the mirror ran. A model
  that is only *slightly* asymmetric can land on either side of "every vertex paired" depending on
  millimetre-level differences between two exports of it — measured on an eye with no exact twins at
  all, the snap reached only 36/46, so for a gentler asymmetry it plausibly reaches 46/46.

To tell which case a report is, `Tools/pmx_inspect.py eyes <file.pmx>` in UmaViewer-PMX-Export-Patch
answers it without Blender: it reads the `Eye_L`/`Eye_R` weights out of the `.pmx` and prints how many
vertices have an exact twin (exit 1 when some do not). `Tools/verify_eye_structure.py` says the same
after an import, as its first section.

## Where the eyes come from

`AddonOperators.fix_eye_shapekeys` turns the game's four eye range morphs into eight bone-driven
shape keys:

| source morph (game) | key | driven by | and its mirror | driven by |
|---|---|---|---|---|
| `Eye_XRange_R` | `Eye_R(R)` | `Eye_R` ROT_Z | `Eye_L(L)` | `Eye_L` ROT_Z × −1 |
| `Eye_XRange_L` | `Eye_L(R)` | `Eye_L` ROT_Z | `Eye_R(L)` | `Eye_R` ROT_Z × −1 |
| `Eye_YRange_R` | `Eye_R(D)` | `Eye_R` ROT_X | `Eye_L(D)` | `Eye_L` ROT_X × −1 |
| `Eye_YRange_L` | `Eye_L(U)` | `Eye_L` ROT_X | `Eye_R(U)` | `Eye_R` ROT_X × −1 |

A source morph moves **one** eye (23 vertices on a character). The mirrored key is supposed to move
the *other* one, because a single bone's ±rotation needs both directions. Only the *direction* is
mirrored:

```
deltas on the source eye  ->  mirrored:  (-dx, dy, dz)   applied to the other eye's vertices
```

and the vertex it is applied to is found by position: the source eye's vertices are mirrored across
`x = 0` and each is matched to the vertex standing at that mirrored position.

That is `bpy.ops.object.shape_key_mirror()`, and that is the bug: **it wants an exact mirrored twin
for every vertex and silently skips the ones it cannot pair.** A skipped vertex keeps the *source*
eye's delta, so the mirrored key moves a piece of the source eye — the reported symptom, and the
reason it is invisible on a symmetric model and reproducible on a model whose eyes are not.

## Second defect: the step before the mirror moved the eye

The operator ran `bpy.ops.mesh.symmetry_snap()` on the separated eye mesh first (中文注释「吸附到对称结构」),
for one reason: `shape_key_mirror` needed the two eyes to be symmetric *enough* for every vertex to
have a twin. It achieves that by **moving vertices**, so on a model that is not symmetric it edits the
model's eye geometry:

| on an eye with no exact twins (the reported model's shape) | |
|---|---|
| vertices moved by `symmetry_snap` | **46 of 46** |
| displacement | median **1.59 mm**, max **3.99 mm** |
| symmetry it achieved | 0/46 exact twins → **36/46** (not even complete) |

That is the "deformed eyes" half of the report: the eye is nudged for a mirror that then still fails.
The step is gone — `mirror_eye_key` does not need the eyes to be symmetric.

## The three morph naming modes

The four source morphs are not looked up by a literal name: `naming.find(...)` is asked for
`("Eye", "XRange", "R", index=20)` and tries the unified spelling, then the tagged one, then the short
one, then any key that parses to the same group/tag/side. So all three modes are meant to reach it,
and this is measured rather than assumed — 1001 exported once per mode (`--morph-name-mode 0|1|2`) and
run through `Tools/verify_eye_structure.py`:

| mode | spelling in the `.pmx` | morphs | eye controls |
|---|---|---|---|
| 0 tagged | `Eye_20_R(XRange)[M_Face]` | **253** | all eight keys, one eye each, exact mirrors |
| 1 short | `Eye_20_R` | 205 | same |
| 2 unified | `Eye_XRange_R` | 205 | same |

The index in the lookup is what makes mode 1 work at all: its short spelling carries no tag, so
`Eye_20_R` (XRange) and `Eye_21_R` (YRange) differ only by that number.

Mode 0 writing 48 more morphs is the mesh tag doing its job: the game's eyebrow morphs exist on the
face mesh *and* on the eyebrow mesh, and the tagged spelling records which (`[M_Face]`, `[M_Mayu]`),
so the file holds two keys per brow morph. Modes 1 and 2 drop the mesh part of the name, so they
collapse to one key per brow morph. Both are usable, they are just not the same file.

## Measured, on the reported file

The 46 eye vertices of the saved `.blend` (all eight keys' moved vertices):

| | vertices | notes |
|---|---|---|
| exact mirror pairs across `x = 0` | 17 of 23 per eye | the eye must have `x>0` pair at `-x` |
| unpaired | 6 per eye | nearest candidate is 2.1–4.2 mm away, so no exact twin exists |

and the keys that came out of it:

| key | vertices moved | own eye | **wrong eye** |
|---|---|---|---|
| `Eye_R(R)`, `Eye_L(R)`, `Eye_R(D)`, `Eye_L(U)` (sources) | 23 | 23 | 0 |
| `Eye_L(L)`, `Eye_R(L)`, `Eye_L(D)`, `Eye_R(U)` (mirrored) | 23 | 17 | **6** |

Six of twenty-three vertices of the wrong eye per mirrored key, each carrying the *source* eye's
delta (~9 mm) — a visible chunk of the other eye dragging along.

Reproduced from the file's own geometry alone: rebuilding those 46 vertices as a bare mesh and
running `shape_key_mirror` on one source deformation gives 17 mirrored, 6 left behind (the
`Tools/verify_eye_structure.py` gate asserts exactly this, on a synthetic non-symmetric eye, so the
defect stays documented).

**Where the asymmetry comes from is not settled, and it does not need to be.** A model exported
here is exactly symmetric (46/46 vertices pair to 0.000000 m on 1001 and on Aston Machan costume 00,
so *Refine Structure* is clean and cannot be reproduced on them), while the reported file is not:
12 707 vertices and 413 bones against our 14 381 and 430, i.e. a different export of the character.
Any model whose eye meshes are not vertex-identical — another exporter or viewer version, a pack
built elsewhere, an eye edited by hand — carries the defect.

## The fix

`mirror_eye_key()` replaces the operator call. It pairs **every** vertex instead of looking for an
exact twin:

* the two eyes are known exactly, from the `Eye_L`/`Eye_R` vertex groups the separated eye mesh
  still carries (the x sign is only a fallback);
* both eye parts are centred and scaled on their own before they are compared, so a model whose eye
  bones are not mirrored either (this one's are 6.7 mm apart in `|x|`) still pairs sensibly;
* the assignment is one to one and greedy on distance, so it never leaves a source vertex behind and
  it can never write a vertex of the source eye;
* the new key is built explicitly — zero everywhere except the paired vertices — so a stale delta
  cannot survive the mirror;
* when the two eyes do not hold the same vertex count, the leftovers are *reported* (a warning, and a
  console line) rather than moved on the wrong side.

Measured with the fix:

| | before | after |
|---|---|---|
| wrong-eye vertices per mirrored key, reported model | 6 of 23 | **0** |
| vertices paired, reported model | 17 of 23 | **23 of 23** |
| 1001 / Aston Machan costume 00 (symmetric) | clean | **byte-identical output** (fingerprint of all eight keys, before and after) |
| an import reshaped to have **no** exact eye twin at all (0/46) | 6 per key, plus 46 eye vertices moved up to 4 mm by the snap | **all eight keys one eye, each mirrored key exactly its source's mirrored deformations** |

Also hardened: `execute` read the shape-key host as `arm_obj.children[0]`. Whatever object sits first
under the armature is used — an outline mesh, a second part, or nothing with shape keys — and that
raised `AttributeError` *after* the eye vertex groups had already been merged into `Head`. It now uses
the mesh `fix_eye_shapekeys` worked on, falls back to the first child that has shape keys, and skips
the driver pass (instead of raising) when there is none.

## Repairing a file that was already refined

The eye vertex groups are gone in such a file, so nothing can be re-split — but the four source keys
are intact and the vertices they move *are* the two eyes. `Tools/fix_eye_mirror.py` in
UmaViewer-PMX-Export-Patch rebuilds the four mirrored keys from them with the same function:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup `
  -P Tools/fix_eye_mirror.py -- "Machan broke.blend" "Machan fixed.blend"
```

On the reported file: all four rebuilt 23 of 23, and the eight keys then read 23/0 own-side/wrong-side.
Re-running it on its own output changes nothing (all four "already moves the other eye alone"), so it
is safe to hand to users who have a broken file.

One thing it does *not* do: undo the geometry `symmetry_snap` moved (median 1.6 mm on an asymmetric
eye). Nothing records what the vertices were before, so a file refined by an older build keeps that
nudge; only a re-import and re-refine restores the eye exactly.

## The gate

`Tools/verify_eye_structure.py` (same repository) imports a `.pmx`, runs *Refine Structure*, and checks
six things — the eight keys exist and the four source morphs were consumed, every key moves one eye
only, each mirrored key carries exactly the mirrored deformation *multiset* of its source (so a
non-symmetric model still passes: only the sides and the deformation set are claimed), the `Eye_L`/
`Eye_R` groups are gone with their weights in `Head`, the eight drivers read their own bone's
ROT_X/ROT_Z in local space, and the mirror step pairs every vertex of a deliberately asymmetric eye
where `shape_key_mirror` leaves 18 of 21 behind. Run it after touching `fix_eye_shapekeys`:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup `
  -P Tools/verify_eye_structure.py -- out.txt model.pmx
```

Passes on 1001 and on Aston Machan costume 00 (exit 0).
