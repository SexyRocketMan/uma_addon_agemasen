# Blender 5.3 crashes entering Edit Mode on a model with the outline group

A shaded character with an `Uma Outlines` modifier on it **hard-crashes Blender 5.3** when Edit Mode is entered while
a UV editor is open: `EXCEPTION_ACCESS_VIOLATION` reading `0x7A0`. It is reproducible, it is not the model, and it is
**not** the outline normal set in `UV4` - that was the first suspicion and it is ruled out below with a bisection.
5.2 LTS and 4.5 are fine on the same file, so this is a 5.3 regression that the outline group exposes.

Two fixes exist. The one that works today is one node in the group (`Realize Instances` before the group output,
verified on the user's file); the one that lets the group keep its instances is a guard in Blender itself, which is
not shipped.

**What ships today: neither.** `realize_outline_instances` was in `wire_outline_shell` for one build and is off again
(`Umashader.REALIZE_OUTLINE_INSTANCES = False`): realizing makes the shell real geometry on every redraw, so every user
pays frame rate to prevent a crash that needs 5.3 *and* a UV editor open. A file that needs the guard is repaired with
`Tools/fix_outline_realize_instances.py` in the viewer repository. See *What is open*.

## The crash

```
EXCEPTION_ACCESS_VIOLATION (read)  address 0x7A0   blender.exe+0x23801AF   (5.3.0, 02f0899d78e3)

mesh_render_data_create
mesh_buffer_cache_create_requested
DRW_mesh_batch_cache_create_requested
drw_batch_cache_generate_requested
DRWContext::sync -> DRWContext::engines_init_and_sync -> DRW_draw_view
image_main_region_draw            <- the UV editor, which is why the UV editor has to be open
```

The faulting instruction is `mov rcx, [rcx+0x7a0]` with `rcx == 0` (`test bl, bl` right before it is `is_editmode`),
which maps to `source/blender/draw/intern/draw_cache_extract_mesh_render_data.cc:430` in `v5.3.0`:

```cpp
const Mesh *eval_cage = DRW_object_get_editmesh_cage_for_drawing(object);
mr.mesh      = (do_final) ? &mesh : eval_cage;                              /* nullptr when do_final is false */
mr.edit_data = is_editmode ? mr.mesh->runtime->edit_data.get() : nullptr;   /* dereference */
```

`DRW_object_get_editmesh_cage_for_drawing()` may legitimately return null, and the one caller that knows this
(`draw_cache_impl_mesh.cc:1250`, `if (eval_cage && eval_cage != &mesh)`) guards it - this one does not. The UV
editor's cage buffer set is the only caller with `do_final = false` (`draw_cache_impl_mesh.cc:1679`), so the UV
editor is the only place the null reaches.

Why 5.3 and not 5.2: the edit cage stopped being a plain pointer. 5.2 holds `obedit->runtime->editmesh_eval_cage`
(a `Mesh *`, always assigned); 5.3 derives it from the evaluated geometry set (`MeshEditHints::mesh_cage`), so it is
**null whenever that geometry has no mesh component**. That is the whole regression, and it is still true on
`main` (`mr.bmesh_wrapper_data = is_editmode ? mr.mesh->runtime->…` has the same unguarded `mr.mesh`).

## What in the group does it

The group ends `Geometry to Instance -> Join Geometry`, i.e. the modifier's result carries **instances**. A geometry
set that reaches the cage resolver with no mesh component gives no cage.

Bisection on the reported file (`bueno.blend`, object `hishi_akebono_ボーノ_アラモーダ_mesh.002`), each variant
applied in-session and then a UV editor + `Tab`; the same 45 s window for every run:

| variant | result |
|---|---|
| as shipped | **CRASH** |
| the `Uma Outlines` modifier removed, or muted (`show_viewport = False`) | OK |
| armature modifier removed instead (group still live) | **CRASH** |
| 4th UV layer deleted | **CRASH** |
| five of the six UV layers deleted | **CRASH** |
| `custom_normal` attribute removed | **CRASH** |
| `UMA_OutlineWidth` attribute removed | **CRASH** |
| `Geometry to Instance` removed, geometry fed straight through | OK |
| `Delete Geometry` nodes removed | OK |
| `Join Geometry` nodes removed | OK |
| `Object Info`, `Viewer`, `Merge by Distance` or `Named Attribute` removed | **CRASH** |
| **`Realize Instances` inserted before the group output** | **OK** |
| `Realize Instances` inserted after each `Join Geometry` | OK |

Minimal, asset-free version (the viewer checkout's `Tools/probe_outline_editmode_crash.py`): a grid, an `Armature`
modifier, and a geometry-nodes modifier whose output is only `Geometry to Instance`. Instances-only crashes; **mesh
joined with instances does not**; a plain pass-through does not. So the trigger is a modifier result that carries
instances with no mesh component, which is one of the states the shipped group can be in.

## Why it is not `UV4`

`UV4`/`_UV4` is where the exported outline normal set rides (`OUTLINES.md`), and the file was handed over as "the
viewer fork started writing custom normals into `UV4` last update". It is not that. Every check below is a variant
in the table above - the crash survives deleting the layer entirely - and the layer's contents on this file do not
look like a normal set either:

| layer | index | content |
|---|---|---|
| `UVMap` | 0 | the real UV map, 0..1 |
| `UV1` | 1 | constant `(0, 1)` |
| `UV2` | 2 | constant `(0, 1)` or `(0, 0)`, per mesh |
| `UV3` | 3 | only `0.0` / `1.0` (per-corner flag pattern, `(1,0),(1,0),(0,0)…`) |
| `_UV2` | 4 | varying signed `u ∈ [-1.37 … 0.30]`, `v` constant `1.0` |
| `_UV3` | 5 | constant `(1, 0)` |

No NaNs or infinities anywhere. This file's fourth slot is the flag-shaped one and carries **no** normal set (the
add-on says so itself - `carries no UV4, so the outline keeps the mesh's own normals`), and `|r| ≤ 0.4` against the
geometry loop normals for every layer, which is not a normal encoding.

## The two fixes

**1. In the group (works today, verified).** `Realize Instances` before the group output gives the cage a real mesh
again. The viewer checkout's `Tools/fix_outline_realize_instances.py` inserts it in every `Uma Outlines*` group of a
file and saves a copy; on the reported file the repaired copy enters Edit Mode normally while the original still
crashes. The cost is that the shell becomes real geometry instead of an instance, so a comparison render
(`Tools/compare_outline_renders.py`) belongs with it before this ships in a release. The same insert is the shape of
the add-on fix: do it once, after the shell is wired, in `wire_outline_shell()`/`outline_template()` rather than in
the library the group is appended from, so it is idempotent and every model inherits it.

**2. In Blender (the actual bug).** One line, against `blender-v5.3-release`; `git apply --check` clean on `02f0899`:

```diff
diff --git a/source/blender/draw/intern/draw_cache_extract_mesh_render_data.cc b/source/blender/draw/intern/draw_cache_extract_mesh_render_data.cc
--- a/source/blender/draw/intern/draw_cache_extract_mesh_render_data.cc
+++ b/source/blender/draw/intern/draw_cache_extract_mesh_render_data.cc
@@ -427,7 +427,11 @@ MeshRenderData mesh_render_data_create(Object &object,
     mr.bm = const_cast<BMesh *>(BKE_editmesh_bmesh_get(orig_mesh));
     mr.edit_bmesh = edit_mesh;
-    mr.mesh = (do_final) ? &mesh : eval_cage;
+    /* The cage is optional: it is derived from the evaluated geometry set, so it is missing
+     * when that geometry has no mesh component, e.g. when a geometry-nodes modifier outputs
+     * instances only. The UV editor path uses `do_final == false`, so without this fallback
+     * `mr.mesh` is null and the `runtime` access below dereferences it. */
+    mr.mesh = (do_final || eval_cage == nullptr) ? &mesh : eval_cage;
     mr.edit_data = is_editmode ? mr.mesh->runtime->edit_data.get() : nullptr;
```

Until either lands, turning outlines off is the user-facing workaround (confirmed on the reported case).

## What is open

1. **Decide the route**: `Realize Instances` in the group (ships in the add-on, loses the instance) or wait for the
   Blender guard (keeps the instance, needs a 5.3.1). Nothing is landed in either repository.
2. **If the group route**: insert the node after the shell is wired, in the add-on, and re-check the outline
   picture against the 3.6-dev.3 baseline with `Tools/compare_outline_renders.py`. The three `Uma Outlines*` groups
   in one file all need it - a per-character copy is what a model actually carries.
3. **A gate**: there is none. `Tools/probe_outline_editmode_crash.py` crashes the process it runs in, so it cannot
   be a `verify_*` gate as written. What would work is a headless check that reads a saved file and asks whether
   any modifier's evaluated geometry carries instances without a mesh component (no GUI, no crash), plus a red run
   against the pre-fix group to prove it can fail.
4. **Report upstream**: a report on the Blender tracker with the minimal script above, the stack, and the "5.2 fine
   / 5.3 crashes" note. The 5.2-vs-5.3 difference (`runtime->editmesh_eval_cage` vs `MeshEditHints::mesh_cage`) is
   the argument.

## Reproducing this

The crash is a draw-time crash, so this one **cannot** use `--background` like the other probes; it opens a window,
and on a crash Blender either exits `11` after writing `<file>.crash.txt` to `%LOCALAPPDATA%\Temp` or sits on the
crash dialog with that file already written. Both probes below live in the viewer checkout; run them from its root.

```powershell
# minimal: no assets needed; crashes on 5.3, prints NO CRASH on 5.2/4.5
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" `
    --python Tools\probe_outline_editmode_crash.py

# on a real file: fix a copy, then enter edit mode on it
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b <file>.blend `
    --python Tools\fix_outline_realize_instances.py
```

A crash on a user's machine leaves a dialog open; kill `blender.exe` after collecting the log.
