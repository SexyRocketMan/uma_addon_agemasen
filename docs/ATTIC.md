# The attic

Features that were removed from the add-on and where they still live. One section per removal.

## Face rig and the Pumpkin Rig toolchain

Removed in the branch `shading/outline-cutout-wip`, on the user's decision that both are deprecated: the
fork is kept for its shading, outlines and face normals, and the rigging surface is not maintained here.
The deletion landed in commit `5aaf2c5`.

Everything below is recoverable from commit `1af203b558bf64c53b17bebca666c7f62042f147` — the last commit
that carried them, and `5aaf2c5`'s parent:

    git checkout 1af203b558bf64c53b17bebca666c7f62042f147 -- uma_addon/addons/uma_addon/operators/FaceRig.py

### Deleted files

| file | what it was |
|---|---|
| `operators/FaceRig.py`, `operators/face_rig.json` | control bones driving the model's facial morphs (`uma.face_rig_build`, `uma.face_rig_remove`); the JSON is the channel-to-morph map |
| `operators/RigifyChains.py` | `uma.rigify_chains` (Pumpkin Rig Setup), the rules table, its presets, styles and trace operators |
| `operators/CollapseRig.py` | `uma.collapse_rig` |
| `operators/SkirtMasterPlain.py`, `operators/SkirtReshape.py` | `uma.skirt_master_plain` and the skirt hinge reshaping it calls |
| `operators/EarConvert.py`, `operators/MonoBehaviour.tar.xz` | `uma.ear_convert` and the bone-angle table it read |
| `operators/RigStyles.py`, `operators/RigifyCopyBatch.py` | rig display styles and the operator batching, imported only by `RigifyChains.py` |

### Kept: the controller

`operators/Controller.py`, `operators/RigOptions.py` and `operators/MMR_Rig.blend` stay. The Controller panel is
not a Pumpkin Rig feature: MMR's controller generation, Auto Twist, Generate IK and Bake FK to IK are separate
operators, and only the chain/skirt/collapse rows in that panel belonged to the removed toolchain. The panel is
back with those four rows and none of the removed ones, and the property groups `object.uma_mmr`,
`object.uma_weight_bone_parent_fix` and `PoseBone.uma_bone` stay with it.

### Deleted surface in files that stay

* `panels/AddonPanels.py`: the face-rig row of the shading switches, and inside the `Controller` panel the
  Pumpkin Rig chain, rules, skirt-master and collapse rows; the ear-convert row left the processing panel.
* `preference/AddonPreferences.py`: the `ear_targets` collection (the ear-convert picker's list).

### Left behind on purpose

`operators/Properties.py` still declares `UmaScene.ear_target`, `UmaScene.skirt_links` and
`UmaObject.auto_twist_bones`, and `EarTargets` still exists as a property group. They are inert without the
operators above; `auto_twist_bones` is still read by the Controller panel's Auto Twist row.

The viewer repo's `Tools/verify_face_rig.py`, `verify_skirt_master_plain.py`, `verify_skirt_controls.py`,
`verify_skirt_links_ui.py` and `verify_rig_plain_bones.py` exercise the removed operators and no longer have
anything to run against.
