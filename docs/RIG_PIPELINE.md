# The rig pipeline, as the code actually has it

A condensed map of what `uma.mmr_rig` and `uma.rigify_chains` do, what they depend on, and what could be split out.
It comes from a read-only audit of the add-on at 2.35.22; the full report (every stage, with `file:line` and the
quoted line) is the source for everything here. Version markers in the code: `RIG_VERSION "v8"`
(`RigifyChains.py:118`), `BUILD_TAG "chains-86"` (`:121`), rules/options tags `rig-options-1`, `morph-1`.

## Three things to know before planning anything

1. **`SkirtReshape.py` is not the skirt master.** It subdivides skirt *panel* bones and rewrites the model's own
   vertex weights (`:269`, `:311`). The master is `_add_skirt_master` (`RigifyChains.py:3895-4133`), bone
   `UMA_skirt_master`, and both are checkboxes on `uma.rigify_chains` (`Skirt_Master :2795`, `Skirt_Reshape :2806`).
2. **`Physics.py` holds no operator.** It is the `PropertyGroup` whose get/set add and remove `DAMPED_TRACK`
   constraints (`:10-57`), drawn as rows in the Physics & Action panel (`AddonPanels.py:228-230`). It is the
   plain-bone feature itself.
3. **There is no facial-control rig and no rule table.** `MorphDrivers.py` builds material-node drivers
   (`build_spin :263`, `build_tear_scroll :421`) and reports; its own docstring says *"material drivers next"* (`:1`),
   *"nothing today"* (`:28-29`), and `PENDING_TOKENS = ()` (`:584`). The only morph→bone table that exists is the
   four eye control keys in `AddonOperators.py:594-603`.

## The two pipelines

| | what it is |
|---|---|
| `uma.mmr_rig` (`Controller.py:32-1499`) | 23 stages M0–M22. Stage 0 is `refine_bone_structure()` (`:51`), documented **irreversible** (`:41-42`). Appends MMR's metarig (`:55-68`), fits it (`:558-894`), `rigify_generate()` (`:1009`), makes `<ORG-x>_parent` bones (`:1047`, `:1129`), writes the whole body wiring as three constraints per bone (`:1266-1313`), builds `torso_root` (`:1342-1415`), and **deletes the metarig at the end** (`:1474-1482`). No "already rigged" guard. |
| `uma.rigify_chains` (`RigifyChains.py:2643`) | 24 stages C0–C23 with its own 5-step plan (`:5127-5131`). FULL **calls `uma.mmr_rig`** (`:5387`), inserts chains from inside a wrapped `rigify.generate_rig` (`:5374/5383` → `_add_chains_to_metarig :3405`), wires the model to them (`:5497`), then the skirt master (`:5516`), collections/UI rows (`:5523`), display style (`:5636`). |

The panels draw them as peers and put the physics toggles on a panel *above* the rig — which reads as "set physics,
then rig", the opposite of what the code needs.

## The chain problem, and what "raw bones" costs

A chain puts `COPY_ROTATION UMA_chain_link` on the model bone with `mix_mode='REPLACE'` (`:4343-4354`; spline
chains use `COPY_TRANSFORMS POSE/POSE` `:4334-4340`). **REPLACE discards the bone's own rotation**, which is what a
damped track, an `EarConvert` driver (`EarConvert.py:178-195`) or a hand key would need to act on; `world` mode
additionally releases the MMD parent (`_release_wired_bones :3730`, called `:4191-4196`). The ears and the tail —
exactly `Physics.py`'s targets — are chains by default, and the ears are pinned by
`"fixed_families": {"Ear": "spines.basic_tail"}` (`:845`, overridable at `:1759`).

**Good news:** a family set to `OFF` (the dropdown's `none`) already skips all three steps
(`resolve_rule_modes :1810-1818`) — the metarig insertion, the link constraint and the parent release. Widgets and
control bones are not the problem: they never exist without a `rigify_type` (`:3569`). The model's own bones are
never deleted or replaced by any of this; `none` only declines to build a control on top of them.

That was a **UX gap**, and it is closed in 2.35.24: a pinned family's row (the ears) was drawn as a locked label,
so `none` could not be chosen for exactly the family a damped track needs. It is a dropdown now, with the pin
named (`pinned: spines.basic_tail` / `overrides the pin`) and the `none` tooltip saying what it is for. Measured
before shipping: the row starts at the pin's own mode, so an untouched dialog changes nothing; with `none` the
first rule deciding `Ear_01_L` is `{type: "", skip: True, setup_off: True}` — the ears really are left plain; with
the pin chosen the run reports `fixed` and types them `spines.basic_tail` as before
(`Tools/verify_rig_plain_bones.py`).

## The skirt master

Creates one non-deform rig bone (`:3971`), `COPY_ROTATION UMA_skirt_master_link` LOCAL→LOCAL_OWNER_ORIENT/BEFORE on
each panel's rigify FK `_NN_master` (`:4042-4048`), `TRANSFORM UMA_skirt_master_lift` LOCATION→ROTATION/ADD with a
per-panel flare axis (`:4075-4097`, `_skirt_flare_angles :3863`), and `LIMIT_LOCATION` +5 cm/−5 mm on the master
(`:4103-4113`). It is **structurally dependent on the skirt chain**: panel discovery needs `collection == "skirt"`
and a COPY_ROTATION with a subtarget on the chain root (`:3937-3950`), and needs ≥2 panels (`:3956`). Exempting the
skirt from chains while keeping a master is new code — both channels written onto the model's own panel bones —
and it loses the per-panel cascade that does the swinging (`:3899-3903`).

So the cheaper direction is the opposite: **keep the skirt chain, make the other families skippable.**

The plain path now exists (`uma.skirt_master_plain`, `operators/SkirtMasterPlain.py`): the same two channels written
onto the model's own panel bones, with a per-link cascade the chain path does not have. The controls, the wiring, the
measured shape of the curl and the dependency-graph rule that keeps the settings on the bone are in
[SKIRT_MASTER.md](SKIRT_MASTER.md).

## Coupling: enforced vs assumed

Enforced: the options are present (`Controller.py:43-49`), rigify is enabled (`:5339`), no leftover
`MMR_Rig_relative` (`:5325`), the insertion really happened (`:5401-5407`, because rigify swallows exceptions), and
the one real re-run guard `_already_wired` (`:5057`, `:5164-5177`).

Assumed — each silently wrong: `mmr_rig` never checks "already rigged", so a second press leaves two rigs;
`_already_wired` keys on `UMA_chain*` constraints, which a plain MMR run never writes, so `rigify_chains` can build
a *second* rig over an MMR-only model; `_add_skirt_master` finds panels by `collection == "skirt"` and fails to a
single trace line (`:3957`).

## Decoupling, lowest risk first

1. **D — facial/advanced morphs.** Already standalone (`MorphDrivers.py:362-364`); it only needed a button, which
   the Morphs panel now draws (2.35.23). The facial-control feature itself is greenfield.
2. **A — the base rig.** Add an "already rigged" guard; make `_already_wired` recognise an MMR-only rig.
3. **C — extract the skirt master.** A pure move (rig-only writes, idempotent), but it needs the skirt chain to
   stay, per the section above.
4. **B — physics chains last.** Highest risk: it owns the plain-bone incompatibility, the parent release, the
   rigify wrapper and the rule semantics, and it *contains* A. It cannot become "insert chains into an existing
   rig" while `mmr_rig` deletes its metarig.

## Options a user cannot reach today

22 `RigOptions` keys and 24 `uma.rigify_chains` properties exist, plus the rules file's own keys
(`parent_fallback`, `connect_chain`, `require_weights`, `release_parents`, `chain_deform`, `chain_link`,
`never_rig`, `fixed_families`, `unmatched_families`, `resample` — `RigifyChains.py:795-873`, and
`skirt_reshape`/`skirt_hinges`/`skirt_hinge_spacing_m`/`skirt_master` are read but not shipped). Missing:
a wiring-only step; a way to keep chains but skip `torso_root` (`Controller.py:1342-1415` is unconditional); a
per-family "plain" in Simple mode; anything for facial controls.

## Needs a run (not settled by reading)

1. Does an appended `DAMPED_TRACK` actually win over the `REPLACE` `UMA_chain_link` on a chained ear/tail bone?
2. Do the Physics toggles now read correctly on every rig shape? (The getter's early return is fixed in 2.35.23
   and `Tools/verify_physics_panel.py` checks it; the *chained* case is covered by item 1.)
3. Does `rigify_chains` really refuse an MMR-only-rigged model, as `_already_wired` implies?
4. Is the chain constraint present on `Ear_01_L` / `Sp_Hi_Tail0_B_00` after a default run?

