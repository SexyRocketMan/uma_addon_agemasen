# Do the shading couplings survive a version change, a new library, or a reinstall?

The user-facing worry: a `.blend` shaded with one build of the add-on, opened with another. What follows is
measured, not assumed — a real 1001 shaded in Blender 5.2 with the shipped `umashader-0.2.6`, then put through a
reinstall and through a re-authored library.

## What the coupling actually is

| piece | where it lives | survives what |
|---|---|---|
| the **values** (per-character overrides and the globals) | custom properties on the character's root empty and on the sun empty, keyed by the setting's `key` | anything — they are plain data in the `.blend` |
| the **drivers** | animation data on each copy's node tree | anything — plain data |
| the **mapping** setting → socket path | recomputed from the current manifest by `setting_targets()` | **nothing**: it is a function of the manifest and of the node names in the library |
| which materials are copies | `uma_shader_role` / `uma_shader_source` on the material | the tags, if a version does not rename them |

So the values and the drivers are safe by construction. The coupling that can break is the third one: the link
between a setting's key and the socket it drives.

## Measured: a reinstall is safe

Disabling and enabling the add-on with a shaded, hooked character loaded:

```
drivers on the copies: 424 -> 424        (nothing lost)
status() after the reinstall: ('driven', 414)
```

Nothing needs to be redone: the panel recomputes its table from the manifest and finds the same drivers, because
the manifest is the same. A reinstall is not a version change.

## Measured: a re-authored library orphans drivers

Renaming one node a row addresses — what 2.35.10 ("descriptive node names") did to the shipped libraries, and
2.35.11 did again for dirt — stands in for an older/newer build whose library names its nodes differently:

| | before the fix | after the fix |
|---|---|---|
| drivers on the copies | 424 | 424 |
| the control still owns (by manifest) | **413** (one lost) | 413 |
| `status()` reports | `driven, 413` | `driven, 414` |
| `unhook()` removes | 413 — **the orphan stays** | 414 — nothing left but the 10 decal drivers |
| `hook()` again | 423 owned + **1 stale** | 413 owned, no stale |

The stale driver is the real damage: it sits on a socket the panel no longer manages, `status()` undercounts, and
every re-hook adds another one. A file that has crossed two library renames can carry a dozen of them.

Recording the written paths does **not** fix it: Blender renames a driver's data path *with* the node (measured),
so the record goes stale exactly when it is needed. What survives is the driver's own shape — this control writes
exactly two expressions, with variables named `local`/`glob` (and `flag` for colours):

```python
_OUR_EXPRESSIONS = ("local if local >= 0 else glob", "local if flag >= 0 else glob")
```

`_is_our_driver()` recognises a curve by that signature, and `status()`, `unhook()` and therefore `bake()` count
and remove on it as well as on the manifest's paths. A driver written by any build, from any library, is
recognised, cleaned up and re-written. It cannot collide with hand-authored animation: the expressions and the
variable names are this control's own.

## What is still not covered

1. **A renamed setting key.** The values are keyed by `key` in the manifest (`uma_shader_eye_cry` and friends). A
   build that renames one silently stops seeing the old value — the row shows its default and the user's setting
   is ignored, with nothing in the log. The metadata compat report already warns about unknown `pmx` tokens; the
   scene's `uma_*` properties deserve the same treatment (log "N settings this add-on does not know").
2. **A renamed role or source tag** (`uma_shader_role`, `uma_shader_source`). The copies would stop being found,
   and `Shading` would make a second set beside the first. Worth a check in `Shading`: "materials tagged as copies
   that this manifest does not describe".
3. **A shader id that disappears.** A copy keeps `uma_shader_source = "spork-1.0"`; if a build drops that manifest,
   `shader_of()` has nothing to resolve and the copy is driven by the scene's table instead of its own. The
   `report_compat` machinery is the right place to say so.

All three are *log* work, not new mechanisms — the same trade as the run report.
