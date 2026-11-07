# The skirt master: what the controls are, and what they cannot be

Two paths build it, and they write the same two channels onto different bones:

| path | bone set it dresses | operator |
| --- | --- | --- |
| rigify | the rig's own skirt FK chain (`_NN_master` bones) | `uma.rigify_chains` (`Skirt_Master`), `RigifyChains.py:_add_skirt_master` |
| plain | the model's skirt panel bones, untouched by rigify | `uma.skirt_master_plain`, `SkirtMasterPlain.py` |

The plain path exists because the damped-track users keep their skirt family plain on purpose — the chain path
discovers panels by `collection == "skirt"` and needs rigify bones they do not have.

## What is wired (plain path)

On every panel root (`Sp_Hi_MSkirt0_B_00` and friends):

* `COPY_ROTATION UMA_skirt_master_link` — the master's rotation, `LOCAL → LOCAL_OWNER_ORIENT`, mix `BEFORE`.
* `TRANSFORM UMA_skirt_master_lift` — the master's Z travel mapped to the panel's own flare axis, `mix_mode_rot=ADD`.
* `UMA_skirt_master_extra` / `UMA_skirt_master_lift_extra` — a second copy of each channel for the part of the gain
  above 1, because a constraint influence cannot exceed 1.

On every link below a root: `COPY_ROTATION UMA_skirt_chain_link` from the link above it, so the bend is a sum down
the chain rather than one bone turning.

On the master itself: `LIMIT_LOCATION UMA_skirt_master_travel` with Z in −5 mm … +5 cm, and X/Y locked. The window is
asymmetric on purpose — the reference rig (`C:\Users\user\Downloads\skirt rig.blend`) clamps the same way, and the
lock is what stops the master sliding sideways when the animator meant to lift it.

## The three controls

| control | where | what it says |
| --- | --- | --- |
| rotate / lift the master | the bone | the gesture: this much curl |
| `scale` | the bone | how much of the master each link takes (the gain) |
| `UMA_skirt_top`, `UMA_skirt_step` | custom properties on the master bone | **where** along the chain the curl goes |

`top` is the influence of a chain's root; `step` is added once per link below it. Per link:

```
influence = clamp((top + step * depth) * gain - over, 0, 1)      over = 1 for the above-1 slot, else 0
```

The depth is baked into the driver expression as a number, because a driver cannot ask a constraint how deep it sits.
That is what makes the expression readable in the N-panel: `min(max((top + step * 2) * gain, 0.0), 1.0)`.

A flat chain (`step = 0`) bends as a fan — the hem takes as much of the master as the waist, so the skirt swings but
does not curl. A negative step is the curl: the waist turns the most, each link below it less.

### Measured (daiwa, `Links=6`, master turned 10°)

| setting | influence per link, root first | hem travel |
| --- | --- | --- |
| `top 1.00 step  0.00` | 1.00, 1.00, 1.00, 1.00, 1.00, 1.00 | 66.2 mm |
| `top 1.00 step −0.15` | 1.00, 0.85, 0.70, 0.55, 0.40, 0.25 | 45.5 mm |
| `top 1.00 step −0.30` | 1.00, 0.70, 0.40, 0.10, 0.00, 0.00 | 35.5 mm |
| `top 0.50 step  0.00` | 0.50 everywhere | 16.7 mm |
| `top 0.75`, `scale 2` | 1.50 at the root, 1.00 below it | 95.0 mm |

The last row is the known limit of the gain: the above-1 slot exists only on the panel **root**, so `scale > 1` makes
the root bend harder than the links under it. The shape channel does not have this problem — it is clamped to 1 per
link, which is all a chain of copies can carry. Growing the above-1 slot to every link is the price of a coherent
gain above 1 (one more `COPY_ROTATION` and driver per link); nothing asks for it yet, so it is written down instead.

## The sectors

The master says "curl the skirt". A sitting pose wants the front up and the back down, which is not a master setting
but a second control — so the ring is cut into sectors and each sector gets its own bone under the master:

| `Skirt quadrants` | bones | sectors |
| --- | --- | --- |
| 0 | none | the master alone |
| 2 | `UMA_skirt_quad_F`, `UMA_skirt_quad_B` | front, back |
| 4 | `UMA_skirt_quad_F`, `UMA_skirt_quad_R`, `UMA_skirt_quad_B`, `UMA_skirt_quad_L` | 90° each |
| 8 | `…F`, `…FR`, `…R`, `…BR`, `…B`, `…BL`, `…L`, `…FL` | 45° each |

Any other even count is numbered from the front (`Q0`, `Q1`, …) instead of named. The count is a scene setting drawn
beside the hinge count; the operator's own `Quadrants` property defaults to `-1`, which means "whatever the scene
says", so `Quadrants=0` from a script really turns them off.

Each panel root gets a fourth copy slot, `UMA_skirt_quadrant_link`, reading **its own** sector bone
(`COPY_ROTATION`, `LOCAL` → `LOCAL_OWNER_ORIENT`, mix `BEFORE`). Nothing drives it: at rest the sector bone is at
rest, so an untouched ring changes nothing, and the sector's own rotation *is* the setting — the influence stays 1.

Which sector a panel belongs to is decided by the panel root's **rest azimuth** around the hips, measured against the
character's own facing, so it survives any pose and any re-run. On the 1001 model the ten panels sit at 0, ±38.6,
±70.7, ±100, ±138.7 and 180 degrees, and four sectors of 90 degrees split them 3/2/2/3:

```
front  Sp_Hi_MSkirt0_F, _FL, _FR
right  Sp_Hi_MSkirt0_R, _FRR
back   Sp_Hi_MSkirt0_B, _BL, _BR
left   Sp_Hi_MSkirt0_L, _FLL
```

A sector the new count does not have is removed on the next run, so going from eight to four leaves no dead controls
in the viewport — and `Skirt quadrants = 0` removes them all, which the run report checks.

### Measured (daiwa, one hinge per panel, 10° on one control)

| what turned | its own panels | every other panel |
| --- | --- | --- |
| `UMA_skirt_quad_F` | 147.4, 147.4, 146.1 mm | 0.00 mm |

That 147 mm is not amplification. Turning the panel's own root bone 10° moves the same hem 148.5 mm, so the sector
hands its panels exactly the angle it is given; the hem simply swings further about the panel's local X than it does
about the master's Z. The sectors also compose with the master rather than replacing it:

| pose | front panel | back panel |
| --- | --- | --- |
| master 10° | 27.3 mm | 38.2 mm |
| master 10° + front sector 10° | 118.6 mm | 38.2 mm |

## Why the shape settings ride the bone, not the scene

A driver variable that reads `scene.uma_scene.<prop>` **never sees a new value**: it keeps whatever the property held
when the driver was created. Measured on a minimal case — a cube's `COPY_ROTATION` influence driven by
`scene.uma_scene.skirt_influence_top`:

```
influence=0.2500 (property now 0.25)
influence=0.2500 (property now 0.75)      <- set the property
influence=0.2500 (property now 0.75)      <- and moved the object
influence=0.2500 (property now 0.75)      <- and frame_set(1)
```

`scene.path_resolve("uma_scene.skirt_influence_top")` reads 0.75 throughout, so the value is there: the problem is
that a property nested in a `PropertyGroup` does not tag the scene ID the way a plain property on an ID does, so the
evaluated scene copy the driver reads is never refreshed. The armature's own properties do tag correctly — the same
driver reading `pose.bones["UMA_skirt_master"]["UMA_skirt_top"]` follows every change. Bone properties also key per
frame, which is what a curl control wants.

The hinge count (`skirt_links`) stays on the scene: it is geometry, read once when the operator runs, never driven.

## Retired

* **The offset bone** (2.35.32). A constant flare on its own channel. It read as redundant: the master's Z travel
  already flares the panels and its scale scales them. `OFFSET_BONE = None` turns the creation, the channel and its
  checks off; a re-run still removes an offset bone an earlier build left behind.
* **`Skirt_Amount` as a property** (2.35.30). The multiplier is the master's scale — the gesture an animator already
  uses to make a control do more. A property was a second control for the same thing.
* **`_drive_influence`** (2.35.37). One flat gain for every slot. `_drive_level` replaced it when the shape controls
  arrived; the gain is still the multiplier, but it now multiplies a per-link weight instead of the whole chain.

## Checking it

`Tools/verify_skirt_controls.py` in the viewer repo measures all of this on the hem's world position, on what each
link is allowed to take and on which panels a sector is allowed to move, and exits non-zero on a failure:

```
blender -b --factory-startup -P Tools/verify_skirt_controls.py -- <model.pmx> <out.txt>
```
