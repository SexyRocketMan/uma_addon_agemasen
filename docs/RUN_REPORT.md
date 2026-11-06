# The run report: what a user sends back when something goes wrong

Every step of the shading side now writes timestamped lines with a tag, records a verdict per check, and
leaves a text file beside the `.blend`. The file is the thing to ask for in a bug report: it holds the
lines, the per-step summary, and a failure's traceback.

## The console

```
16:27:36.266 [Refine Structure] starting on '1001_mode0_arm'
16:27:36.424 [Refine Structure] eye symmetry: 46 of 46 vertices have an exact mirror twin
16:27:36.708 [Refine Structure] finished in 0.44 s
16:27:36.710 [Normal Transfer] starting on '1001_mode0_mesh'
16:27:37.9xx [Normal Transfer] check PASS  the donor keeps the eyelid keys - Eye_22_L(EyeHideA)[M_Face], ...
16:27:37.9xx [Normal Transfer] check PASS  a donor and a transfer on every face - 1001_mode0_mesh_face (ok)
```

`[Tag]` is the step — `Shading`, `Normal Transfer`, `Refine Structure`, `Advanced morphs`, `Report` — so a
pasted console names the system that logged each line instead of showing a dozen anonymous `print`s.
`check PASS/FAIL` lines mean what they say, and a check that fails is counted against its step.

## The file

`<blend>_uma_run.txt`, written next to the file when `Shading`, the face-normals button or the advanced-
morphs button finishes (and, importantly, **also when it fails**):

```
UMA add-on run report
  add-on   2.35.21
  blender  5.2.0 LTS
  file     C:\...\machan.blend
  started  2026-11-06 16:27:36
  model    aston_machan_school_long_sleeves_mesh

  ok       Refine Structure                                  0.44 s
  ok       Normal Transfer  3/3 checks                       1.37 s
           note: 8 morph name(s) move no vertex of ...

  verdict: 2 step(s), 0 failed, 0 with failed checks

log:
  ...
```

`utils/audit.py` is the whole implementation; `audit.log(tag, ...)`, `audit.check(tag, label, ok, detail)`,
`audit.warn`, `audit.note` are what a step writes with, and `audit.write_report()` is what puts the file
beside the `.blend` (or at a path you pass it).

## What a rollback does, and does not

A step that raises is unwound by **removing the datablocks it created** — objects, meshes, materials, node
groups, collections, images, actions, armatures — and the report says how many of each went back. On a
frame it also pushes an undo step, so an interactive `Ctrl+Z` reverts the in-place edits too; when it could
not push one, the report says that instead of pretending.

What it cannot do: revert edits to datablocks that already existed (a material's node tree, an object's
modifiers). Those are what the undo step is for. The report always distinguishes "removed N datablocks"
from "N materials keep their new nodes".

`Refine Structure` is deliberately **not** a rollback step — the operator is not reversible by design (it
deletes the four source morphs and merges the eye weights into `Head`), so it opens a step for its checks
and timing and says nothing about undoing.

## What is checked, today

| step | checks |
|---|---|
| `Shading` | a shader manifest was found, and the run finished |
| `Normal Transfer` | a face to transfer onto was found; a donor and a transfer on every face; **the donor keeps the eyelid keys**, in whichever morph spelling the model uses |
| `Refine Structure` | eye symmetry — how many of the eye's vertices have an exact mirror twin, and how far off the rest are (the number that decides whether a pre-2.35.20 build could have mixed the eyes up) |
| `Advanced morphs` | the model's metadata format is one this add-on understands |

Adding a check to a step is one line inside it: `check("the label a user can act on", ok, "the number")`.
