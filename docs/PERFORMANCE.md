# Where the time goes

Every number here came from a run, not from reading Blender's API. The instrument lives in the **viewer repository**
(`Tools/bench_controller.py`, next to the rest of the tooling) and prints the operator's own phase timings plus an
independent count of `bpy.ops.object.mode_set` calls taken by a proxy underneath the add-on's own.

    blender --background --factory-startup --python Tools/bench_controller.py -- <chibi.pmx> \
        [--big <pmx>] [--second <pmx>] [--runs N] [--batch off] [--label TEXT] [--json OUT]

This page exists because six comments in this add-on cite `docs/PERFORMANCE.md` and it did not; each citation is served
by a section below, and the numbers a citation quotes are marked as **recorded** (the run that landed that change) or
**measured** (this page's run: Blender 5.2.0 LTS, `1062_Matikanetannhauser` a chibi export, one machine, 2026-12-02).

## 3.1 A rig run, in phases

`bpy.ops.uma.rigify_chains` on one chibi, one press, **measured**:

| phase (the operator's own `Progress` steps) | seconds |
|---|---|
| find the model, rules, families and chains | 0.40 |
| **generate the rig (MMR + rigify)** | **7.61** |
| wire the model to the chains | 0.08 |
| collections, UI rows and the style | 0.23 |
| **wall clock, around the operator** | **8.40** |

The run's own line says it exactly: `timings: the MMR call itself 7.6s, of which this operator's metarig work 0.0s`.
Everything expensive is inside one call — MMR's `uma.mmr_rig`, which appends the metarig template and lets rigify
generate. That is why the step bar is nearly useless on this operator: it is one step.

## 3.2 A mode switch costs what the file costs

The same run, **measured**: **558** `mode_set` calls, **6.89 s** inside them — 82% of the 8.40 s. Modes: EDIT 219,
OBJECT 214, POSE 125. So the wait is not arithmetic; it is mode switching, and what a switch costs depends on what the
file holds, because each one flushes the dependency graph:

| file state | cost of one switch | source |
|---|---|---|
| no rig in the file | 7.9 ms | **recorded** (`operators/RigifyCopyBatch.py`) |
| a finished rig in the file | 50-58 ms | **recorded**, same |
| one chibi, no rig (above) | ~12 ms | **measured** |

**Those three are three different files, and §3.3's second-character measurement is a fourth**: one switch on an
armature costs **20.58 ms** with a finished character's rig elsewhere in the file and **3.5-4.0 ms** with that character
parked. The 50-58 ms row was recorded on an earlier machine and model, so the figures are not a ladder - within one
machine the ratio is the number to trust, and on this one the ratio between "another character present" and "not" is
about 5x.

That single fact explains the report "it takes a very long time" better than any other number here: a **second
character generated in the same session** — so the file already contains the first rig — **measured 21.31 s**, with 554
switches inside it costing **19.15 s**, i.e. **34.5 ms** each against 12.2 ms for the same switch on the first
character.

What does *not* matter much, **measured**:

* **another model merely present in the file**: a full-size uma beside the chibi took the run from 8.26 s to **9.16 s**
  (+9%), with the same 558 switches at 12.2 → 13.8 ms each. It is the second *generated* character that hurts, not the
  second imported one;
* **a second press on the same model**: it never gets that far. The operator refuses in **0.08 s** with zero switches —
  `[FAIL] this model can still be rigged - … is already rigged: 93 of its chain bones are released and follow
  RIG-…` and then *"A Full run here would produce a worse rig"*. The path the code comments about (un-hiding the MMD
  armature for a second full run) is only reached by a run on a **different** model in the same session, which is the
  21.31 s row above.

## 3.3 The batcher: what it saves, and what it does not cover

`operators/RigifyCopyBatch.py` replaces rigify's per-bone copying live — `_legacy_copy_bone` switches to object mode and
back for **every** copied bone, because a bone made inside an edit session has no pose data to copy properties onto.
The batcher keeps the edit session open and copies the properties once per session instead.

| scenario | mode switches | seconds in them | wall | source |
|---|---|---|---|---|
| first character, batcher off | 966 | 12.57 | **14.04 s** | **measured** (`--batch off`) |
| first character, batcher on | 558 | 6.82 | **8.26 s** | **measured** |
| **second character, batcher off** | 962 | 42.77 | **45.09 s** | **measured** |
| **second character, batcher on** | 554 | 19.15 | **21.31 s** | **measured** |
| recorded run (earlier machine/model) | — | — | 21.00 -> 14.21 s first, 63.89 -> 36.34 s second | **recorded** |

**1.67x on a first character and 2.12x on a second** — same or better than the 1.48x/1.76x the recorded run claims, at
lower absolutes. The delta is exactly the legacy switches: 966 − 558 = **408** calls, and
`utils/bones.py:244` + `:246 in _legacy_copy_bone` measure **408 calls / 5.96 s** with the batcher off. (The batcher's
own line says "402 mode switch(es) avoided": it charges two per flush, and the three flushes cost none.)

**It is installed.** Asked directly (`Batcher().install()` in a fresh session), today's Blender answers `True` with
`reason 'installed'`, having rewritten `rigify.utils`, `rigify.rigs.experimental.super_chain` and
`rigify.rigs.faces.super_face`. No refusal branch is taken: rigify here is the **0.6.10** bundled with Blender 5.2,
`_legacy_copy_bone` still exists with its two `mode_set` calls, `rigify.utils.copy_bone` is still bound to it, and
`bpy.ops` is still writable. (`copy_bone_simple` has been removed from rigify — the batcher never looks for it.)
So "the fix died" is false: it is running.

**What the 558 residual switches are**, by caller (**measured**, the same run):

| caller | calls | seconds |
|---|---|---|
| rigify `faces/super_face.py:654` `make_constraints` | 172 | 2.20 |
| `operators/Controller.py:1167` `execute` | 31 | 1.75 |
| `operators/Controller.py:1373` `execute` | 31 | 0.99 |
| `operators/Controller.py:1126` `execute` | 31 | 0.37 |
| `operators/Controller.py:1267` `execute` | 31 | 0.20 |
| `operators/Controller.py:1129` `execute` | 31 | 0.19 |
| `operators/Controller.py:336` `align_bones` | 39 | 0.15 |
| everything else (rigify generate/ui, skirt master, …) | ~190 | ~1.0 |

The line numbers are the ones that run saw; `ModeProbe` adds ten lines near the top of `Controller.py`, so the same
switches read ten lines later in a tree that carries the probe. The run below is a *different* path for the same
reason: it presses `uma.mmr_rig` without the Batcher installed, so rigify's 408 legacy copy switches are still in it.

So the same disease survives in two places the batcher does not patch: **rigify's own `super_face.make_constraints`**
(one `mode_set('OBJECT')` per constraint) and **MMR's `Controller.py`**, whose `execute` bodies switch mode around each
of the 31 matched bones. Those two are ~5.7 s of an 8.3 s run — and the `super_face` 172 calls cost 2.20 s whether the
batcher is on or off, so it is not the batcher's business.

**What the switch costs is the flush, not the switch** (**measured**, Blender 5.3, `operators/ModeProbe.py`). A
`mode_set` asking for the mode an object is already in returns in **0.03 ms** in a settled file, and the same call costs
**~10 ms** once a bone or a constraint has been tagged since the previous call: every operator call flushes the
dependency graph, and that evaluation is the seconds. On one full-size press (`uma.mmr_rig` straight from the gate,
where no Batcher is installed): **1136 calls holding 10.4-11.8 s of an 11.0-12.4 s run (95%)**, of which **339 asked
for the mode the object already had** — 171 of 172 at `super_face.make_constraints`, 54 of 54 at the binding loop's
`mode_set('POSE')`, 52 of 52 at the parent pass. A loop that crosses one boundary per bone therefore pays a whole
evaluation per bone, which is the only reason any of this is slow.

The groups of 31 above are that loop: each iteration of the binding loop set the active object, switched to `EDIT`
twice and back to `POSE` — 74 ms of a press per iteration, for work that is three `bone.constraints.new` calls. That
loop and the parent pass after it now share **one edit session each**: the MMD rest data the binding loop reads (head,
tail and roll, which 5.3 only exposes through `edit_bones`) is read once into plain tuples, the bones are made in one
session, the collection assign happens after it, and the parent pass reparents in one. A pose bone's constraints are
editable in `OBJECT` mode, so the binding loop's `mode_set('POSE')` is gone outright. Both loops leave single calls
where they had 54 and 52, and the rig is identical by fingerprint (`Tools/verify_controller.py`, questions 6-8).

**`super_face`'s 172 switches are gone, and what removed them is a filter rather than a deferral** (**measured**,
Blender 5.3, `operators/RigifySwitchBatch.py`). `Rig.make_constraints` opens with `mode_set('OBJECT')` and
`Rig.constraints` calls it once per face constraint - 172 times, 171 of them asking for the mode the object already
holds. A wrapper round that one method puts a filter over `bpy.ops` for the length of the pass and drops a `mode_set`
that asks for the mode the active object is already in. The constraint is still made where it was made, so nothing is
deferred and no separate flush point has to be found.

The filter is a **window** for a reason. `RigifyCopyBatch.Batcher` uses `mode_set` as its only session-boundary signal,
so a filter over the whole press would stop it batching without saying so; the pass opens with the `parent_bones` edit
session still open, so its first call is EDIT -> OBJECT and is not redundant, it passes, and the batcher flushes exactly
where it did before.

| path | fixture | before | after | the site itself |
|---|---|---|---|---|
| `mmr-only` | `1001_00` (full-size) | 875 calls, 8.5 s of a 9.1 s press | **704 calls**, 5.4-6.8 s of 5.9-7.3 s | `super_face.py:654`: 172 calls, **2.04 s** -> **1 call**, 0.014 s |
| `with-batcher` | `1001_Special Week` (chibi) | 382 calls, 3.7 s of a 4.6 s span | **211 calls**, 1.0-1.2 s of 1.7-2.0 s | the same 171 |

Both rigs are the recorded ones (question 8), and that needed a tolerance named in the gate rather than a looser one
applied quietly. **No line of the rig's 3081 hashed facts differs** between the two configurations, but two raw values
do: one bone's **solved** rest basis component moves by 1e-5 (0.0006 of a degree), and one tail coordinate's residual
changes sign below the fifth decimal. That is what `AXIS_DECIMALS` - four decimals, on the solved basis only - is for,
and the case is in the gate's `--selftest` in both directions: the measured 1e-5 pair must read as one orientation and a
thousandth must not. Each configuration repeats byte-identically, so the difference is the filter and not the machine.

`UMA_CONTROLLER_SWITCHES=off` is the same press with the filter out, and it puts the symptom back: **`more boundaries
875 against 704`** - with question 8 still green, so the boundaries and the rig are judged apart and a change that
spends the seconds again cannot hide behind an identical rig.

**The same filter covers rigify's own generator** (**measured**, a second window in the same file). `Generator.generate`
asks for `OBJECT` at eight stages rigify itself drives in object mode - `__run_object_stage` asserts it before running
the stage - and `super_face.Rig.generate` enters `EDIT` six times for a mode it is already in. Those are dropped, and
every real EDIT/OBJECT transition passes untouched, which matters because those transitions are how `RigifyCopyBatch`
knows an edit session has been applied. Both paths, rigs identical by fingerprint:

| path | fixture | before the window | after |
|---|---|---|---|
| `mmr-only` | `1001_00` (full-size) | 529 boundaries, 4.7-6.9 s | **514**, 4.25 s of 4.68 s |
| `with-batcher` | `1001_Special Week` (chibi) | 105 boundaries | **87** |
| `with-batcher` | the same, pressed **second** | 105 boundaries, 2.7 s | **87**, 1.26 s |

The two windows report **186** and **189** switches dropped as redundant on the full-size and chibi presses. A window
this rigify does not have is reported and the others still install, because a filter that only drops calls changing
nothing is slower or faster, never different.

### The second character in the same session

Rigging a second character is the case that feels endless, and **it is not the count of boundaries**: both presses
cross the same number of `mode_set` calls. What changes is what each one costs.

**Measured**, one real `EDIT -> POSE` cycle on the second character's armature, in a file that already holds the
first one: **20.58 ms**, against **3.5-4.0 ms** with the first character's objects out of the way. The cost is one
*connected component* - the mesh, the armature that deforms it, and the generated rig whose controls that armature
copies are evaluated together - so disabling any one of them buys nothing, and disabling all three buys everything:

| disabled for the measurement | one switch |
|---|---|
| nothing | 20.58 ms |
| the first character's armature alone | 20.69 ms |
| its generated rig alone (723 bones) | 21.78 ms |
| its mesh alone | 20.98 ms |
| all 220 of its custom-shape widgets | 19.75 ms |
| **armature + rig + mesh** | **3.95 ms** |
| everything on its side, widgets included | 3.54 ms |
| nothing again, later in the same session | 21.11 ms |

`operators/ParkedCharacters.py` disables exactly that component for the length of a press - every armature but the one
being rigged, and every mesh bound to one - and puts every flag back in a `finally`, so a press that raises cannot
leave a character invisible. An object that was already hidden stays hidden. Widgets are deliberately left out: parking
their 221 objects as well measured **4.08 s** against **3.89 s** without them, so they are not part of what a switch
pays for. `UMA_CONTROLLER_PARK=off` runs the same press with none of it.

**Two chibis in one session** (`1001_Special Week`, then `1002_Silence Suzuka`), with the rig each run built hashed
from every armature in the file - **8151 lines, identical in all four rows below**, so nothing here trades a rig for
seconds:

| | first press | second press |
|---|---|---|
| alignments per bone, nothing parked | 233 calls, 2.73 s | 233 calls, **8.53 s** |
| alignments in one session, nothing parked | 127 calls, 2.52 s | 127 calls, 6.31 s |
| alignments per bone, the other character parked | 233 calls, 2.62 s | 233 calls, 3.89 s |
| **both, which is what ships** | **127 calls, 2.60 s** | **127 calls, 3.73 s** |

The two levers are independent: parking takes 4.64 s off the second press and nothing off the first, the alignment
session takes 2.22 s off the second and 0.21 s off the first. Together the second press goes **8.53 s -> 3.73 s** and is
no longer the slow one.

**The alignment table is one edit session.** `align_bones` entered both armatures and left to POSE on the mmd armature
once per bone - three boundaries per entry, 39 entries in a chibi's press and 62 in the full-size model's - for work
that reads nothing but edit-bone data and `matrix_world`. It is now `align_bone_in_session`, called inside one session
the loop owns; the single-bone `align_bones` survives for the palm table, which interleaves `pose.armature_apply` and so
genuinely needs the round trip. On the full-size model that press goes **704 boundaries to 529** with the rig identical
by fingerprint, and the split also exposed two boundary groups the old shape had hidden inside a mixed site: the palm
table asked the *same* armature for EDIT twice per entry, and asked for POSE again immediately after leaving EDIT for
it. Both are gone, and the gate's decorative-site count drops with them, 15 to 7.

**What is left, and what blocks each** (a static survey of both the add-on and rigify's generator, so these are call
sites rather than guesses, and two of them were then measured rather than assumed):

* **not worth doing, measured**: collapsing the palm table's eight `pose.armature_apply` calls to one. The applies cross
  no `mode_set` at all - 127 calls either way and overlapping wall times - and each one bakes a ~1e-5 roundoff residual
  into the rest pose which rigify cascades to 415 of 1319 bones. It is free to leave alone, so it is left;
* **no effect on a press users run**: the weight-parent fix (`Controller.py` `956`-`982`) is 12 boundaries, but
  `Weight_bone_parent_fix` defaults to off, so a default press never enters it. When it is on, one edit session plus a
  constraint pass is 2 boundaries - the constraint strip works on pose bones, which exist outside Edit Mode;
* **open, with the plan written down**: the twist loops (`Controller.py` `1227`-`1288`, `1363`-`1396`, and the eye loop
  at `1341`-`1360` which is the same shape) are 24 boundaries and could be 2. They need one `rigify` edit pass, an
  applied pass for `collections_all['ORG'].assign()`, and the created `ORG-*_parent` names carried between them; the
  `mmd_arm` half needs no session at all, because `mmd_rest` (`Controller.py` `1145`) already holds the head/tail/roll
  the loop re-enters `EDIT` to read;
* the six `bpy.context.view_layer.update()` calls in the press, which cost what a switch costs and are covered by no
  batcher.

**Which path every number below belongs to.** A press reaches `uma.mmr_rig` two ways, and they are not comparable:

* **`mmr-only`** - `uma.mmr_rig` called on its own, which is what `Tools/verify_controller.py` does by default and what
  the numbers below were recorded on. rigify's 408 legacy copy switches are still in it (`bones.py:244` and `:246`,
  204 calls each).
* **`with-batcher`** - `uma.rigify_chains`, the button a user presses (`--button` in the gate). It installs
  `RigifyCopyBatch.Batcher` before handing over, so those 408 calls are gone from the table and every remaining number
  is smaller. `ModeProbe`'s summary line carries `path=`, and the gate keys its baseline by it, because a baseline from
  one path is neither a floor nor a ceiling for the other.

The same two changes measured on both, back to back on one machine (**measured**; the chibi is
`1001_Special Week.pmx`, which is the chibi of the full-size reference model):

| path | fixture | before | after | what was removed |
|---|---|---|---|---|
| `mmr-only` | `1001_00` (full-size) | 1136 calls, 10.4-11.8 s of a 11.0-12.4 s press | **875 calls**, 8.49 s of 9.05 s | the binding loop's `mode_set('POSE')` (54 calls, all decorative) |
| `with-batcher` | `1001_Special Week` (chibi) | 501 calls, 5.59 s of a 6.32 s span | **382 calls**, 3.71 s of a 4.55 s span | the same, plus one edit session for each of the two parent loops |

Both keep the rig identical by fingerprint, so the seconds are what moved: **−207 boundaries and −0.82 s** on the bare
path, **−119 boundaries and −1.88 s** on the button path, where the same loops are a larger share because the batcher
has already taken rigify's copies out. After them the Controller-side sites are single calls (43-63 ms each). On
`mmr-only` the two largest sites left are rigify's own legacy copy switches - `bones.py:244` and `:246`, 204 calls each -
which are exactly what `RigifyCopyBatch.Batcher` takes out on the button path; with `super_face`'s pass filtered, no
loop is left in either table.

**These walls are upper bounds.** The machine was not idle during the run (~32% CPU with no Blender running, from other
processes), so absolute seconds read high; the comparisons are back-to-back, and the add-on's own `timings:` lines agree
with the Python measurement to 0.15 s, so the ratios are what to trust.

## 3.4 The other costs that have been measured

* **The face-normals step is 94-96% of a `Shading` run** — 4.2 s of 4.4 s on the reference model (**recorded**,
  `operators/FaceNormals.py`, `operators/Progress.py`, `step_timing_check.py`). A shading run's own timings line prints
  each sub-step, so the split is readable per run rather than trusted from here.
* **Binding textures and hooking the drivers** are the two that cost anything in a shading run; the other steps are
  noise (**recorded**, `operators/Umashader.py`).

## 3.5 What this page does not say

* Nothing here is a benchmark of the **MMR call's internals** — it is one call, and only rigify's and MMR's own mode
  switches show up under it.
* The recorded numbers (7.9 ms, 50-58 ms, 21.00 -> 14.21 s, 63.89 -> 36.34 s, 4.2 s of 4.4 s) come from the runs that
  landed those changes, on an earlier reference model. They are quoted from the code that cites them, not re-measured.
* No GPU, viewport or playback figure is here. Frames per second is a different question with a different instrument.
