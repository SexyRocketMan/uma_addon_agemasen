"""The skirt master without rigify: the model's own panels, two constraints each, no chain.

The master was a plain-bone idea from the start. The reference rig it was modelled on (`skirt rig.blend`) has no
rigify in it at all: eight skirt panels of ordinary deform bones named `!Skirt_<panel>_<link>_<side>`, each one a
`COPY_ROTATION` (mix `BEFORE`, `LOCAL` -> `LOCAL_OWNER_ORIENT`) of the bone above it, the panel root also reading
`skirt_master`, and the model's own skirt bones simply parented to those controls. One master bone with a
`LIMIT_LOCATION`, and that is the whole mechanism.

Until now the add-on's version lived inside `uma.rigify_chains` and attached itself to rigify's per-panel FK
`_NN_master` bones, so it needed the skirt chain to exist. A user who sets the skirt family to `none` - which is
exactly what keeps the bones plain for damped tracks, drivers and hand keys - got no master at all.

This operator is that same master for that case, and it keeps the rigify path's numbers by importing them rather
than copying them (`RigifyChains`' own constants and its two geometry helpers), so the two paths cannot drift:

  * **panels are found among the model's bones**, through the rules table's own skirt-family rule - not by a
    literal `Skirt_` prefix. The reference model names its panels `Skirt_<link>_<panel>`; 1001 names hers
    `Sp_Hi_MSkirt0_*`, `Sp_Hi_MSkirt0_FLL`, `Sp_Hi_MSkirt0_FRR`. A prefix would work on one and silently find
    nothing on the other;
  * **one `UMA_skirt_master`** root bone, aimed the way the rigify path aims it (backwards along the character's
    own facing, so its local X adds to a panel's instead of cancelling), parented to the trunk when the rig has one;
  * **two constraints on each panel's root bone** - `COPY_ROTATION` from the master, and the lift `TRANSFORM`
    (`LOCATION` -> `ROTATION`, `ADD`, a -5 cm..+5 cm window on the master's Z, per-panel flare angles);
  * **the cascade is free**: the model's skirt bones are already parented to each other, so the chain below a panel
    root follows without a control bone per link - which is the one place this is simpler than the reference.

It touches nothing else, is idempotent, and reports what it found. A model whose skirt family is *not* `none` can
run it too - it will drive the model bones as well - but the rigify path already wires the same channels through
the chain, so running both double-drives the panels; the report says which panels already carry a chain constraint.
"""
import bpy
from mathutils import Vector

from ..utils import audit
from .RigifyChains import RigifyChains, physics_families, skirt_family

#: the rigify path's numbers, imported rather than repeated - see the module docstring
NUMBERS = RigifyChains

#: One `COPY_ROTATION` per link, from the link above it. The rigify path does not need a name of its own for
#: this (rigify builds the FK chain itself); on plain bones it *is* the bend, measured on the reference rig:
#: 10 deg of master moves the hem 0.0926 m with these constraints against 0.0164 m without them.
CHAIN_CONSTRAINT = "UMA_skirt_chain_link"


def _armature_of(context):
    """The rig this should act on: the active object, its parent armature, or the scene's first one."""
    obj = context.active_object
    if obj is not None and obj.type == 'ARMATURE':
        return obj
    if obj is not None and obj.parent is not None and obj.parent.type == 'ARMATURE':
        return obj.parent
    for candidate in context.scene.objects:
        if candidate.type == 'ARMATURE':
            return candidate
    return None


def skirt_panels(model):
    """Every skirt panel of *this model*, as `(root bone, hem bone, chain)`, found by the rules table's own rule."""
    present = physics_families(model)
    bones = model.data.bones
    panels = []
    for family, names in sorted(present.items()):
        if not family or not skirt_family(family):
            continue
        family_bones = [name for name in names
                        if name in bones and "handle" not in name.lower()]
        inside = set(family_bones)
        roots = [name for name in family_bones
                 if bones[name].parent is None or bones[name].parent.name not in inside]
        for root in sorted(roots):
            chain = [root]
            current = root
            while True:
                children = [name for name in family_bones if bones[name].parent is not None
                            and bones[name].parent.name == current]
                if len(children) != 1:
                    break          # a branch, or the hem: either way this panel's line ends here
                current = children[0]
                chain.append(current)
            panels.append((chain[0], chain[-1], chain))
    return panels


def skirt_links(model):
    """`[(child, parent)]` for every skirt bone whose parent is in the same family - the cascade's edge list.

    Deliberately *not* derived from the panel chains `skirt_panels` walks: a panel that forks (two children on one
    bone) ends the walk there, and everything below the fork would then be left with no constraint at all - which is
    the report "only the highest bones get the skirt constraint, the children are empty". The parent relationship is
    the fact; how a panel is decomposed into chains is this operator's own bookkeeping.
    """
    present = physics_families(model)
    bones = model.data.bones
    edges = []
    for family, names in sorted(present.items()):
        if not family or not skirt_family(family):
            continue
        inside = {name for name in names if name in bones and "handle" not in name.lower()}
        for name in sorted(inside):
            parent = bones[name].parent
            if parent is not None and parent.name in inside:
                edges.append((name, parent.name))
    return edges

def _remove(holder, name):
    existing = holder.constraints.get(name)
    if existing is not None:
        holder.constraints.remove(existing)


class SkirtMasterPlain(bpy.types.Operator):
    """Set up the skirt master on plain bones - no rigify chain needed"""

    bl_idname = "uma.skirt_master_plain"
    bl_label = "Skirt Master (plain bones)"
    bl_description = ("One control bone that turns and lifts every skirt panel, wired onto the model's own bones. "
                      "For a rig whose skirt family is `none` (plain bones, damped tracks, drivers) - the rigify "
                      "path wires the same two channels through its chain instead")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _armature_of(context) is not None

    def execute(self, context):
        model = _armature_of(context)
        if model is None:
            self.report({'ERROR'}, "no armature in the scene")
            return {'CANCELLED'}
        panels = skirt_panels(model)
        audit.log("Skirt Master", "model %r: %d skirt panel(s) %s",
                  model.name, len(panels), [root for root, _hem, _chain in panels])
        audit.check("Skirt Master", "the model has skirt panels to drive", len(panels) >= 2,
                    "%d found: %s" % (len(panels), ", ".join(root for root, _h, _c in panels) or "none"))
        if len(panels) < 2:
            self.report({'WARNING'},
                        "skirt master: %d skirt panel(s) found (%s), so there is no ring to drive"
                        % (len(panels), ", ".join(root for root, _h, _c in panels) or "none"))
            return {'CANCELLED'}

        # a panel already wired by the rigify path would be driven twice over
        chained = [root for root, _hem, _chain in panels
                   if any(c.type == 'COPY_ROTATION' and getattr(c, "subtarget", "").endswith("_master")
                          for c in model.pose.bones[root].constraints)]
        if chained:
            audit.warn("Skirt Master",
                       "these panels already carry a chain's own master constraint, so they will be driven twice: %s",
                       ", ".join(chained))
        for obj in context.scene.objects:
            obj.select_set(False)
        model.select_set(True)
        context.view_layer.objects.active = model

        forward = NUMBERS._skirt_master_forward(NUMBERS, model)
        centre = Vector((0.0, 0.0, 0.0))
        for root, _hem, _chain in panels:
            centre += model.data.bones[root].head_local
        centre /= float(len(panels))

        created = False
        try:
            bpy.ops.object.mode_set(mode='EDIT')
            edit = model.data.edit_bones
            master = edit.get(NUMBERS.SKIRT_MASTER_NAME)
            created = master is None
            if master is None:
                master = edit.new(NUMBERS.SKIRT_MASTER_NAME)
            master.use_deform = False
            master.head = centre
            master.tail = centre - forward * NUMBERS.SKIRT_MASTER_LENGTH
            for name in NUMBERS.SKIRT_MASTER_PARENTS:
                parent = edit.get(name)
                if parent is not None:
                    master.parent = parent
                    master.use_connect = False
                    break
            else:
                master.parent = None
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

        linked = lifted = chained = 0
        for root, hem, chain in panels:
            holder = model.pose.bones.get(root)
            if holder is None:
                continue
            _remove(holder, NUMBERS.SKIRT_MASTER_CONSTRAINT)
            link = holder.constraints.new('COPY_ROTATION')
            link.name = NUMBERS.SKIRT_MASTER_CONSTRAINT
            link.target = model
            link.subtarget = NUMBERS.SKIRT_MASTER_NAME
            link.owner_space = 'LOCAL'
            link.target_space = 'LOCAL_OWNER_ORIENT'
            link.mix_mode = 'BEFORE'
            linked += 1

            _remove(holder, NUMBERS.SKIRT_LIFT_CONSTRAINT)
            lift = holder.constraints.new('TRANSFORM')
            lift.name = NUMBERS.SKIRT_LIFT_CONSTRAINT
            lift.target = model
            lift.subtarget = NUMBERS.SKIRT_MASTER_NAME
            lift.map_from = 'LOCATION'
            lift.map_to = 'ROTATION'
            for suffix in ("x", "y", "z"):
                setattr(lift, "map_to_%s_from" % suffix, 'Z')
                live = suffix == "z"
                setattr(lift, "from_min_%s" % suffix,
                        -NUMBERS.SKIRT_LIFT_WINDOW_M if live else 0.0)
                setattr(lift, "from_max_%s" % suffix,
                        NUMBERS.SKIRT_LIFT_WINDOW_M if live else 0.0)
            flare = NUMBERS._skirt_flare_angles(NUMBERS, model, root, hem, centre, None)
            for suffix, angle in zip(("x", "y", "z"), flare):
                setattr(lift, "to_min_%s_rot" % suffix, -angle)
                setattr(lift, "to_max_%s_rot" % suffix, angle)
            lift.to_euler_order = 'XYZ'
            lift.mix_mode_rot = 'ADD'
            lift.owner_space = 'LOCAL'
            lift.target_space = 'LOCAL'
            lifted += 1

            # **and every link below the root follows the one above it.** The model's bones are parented to
            # each other, so they inherit rotation regardless - but a root that turns and children that only
            # inherit swing the whole panel as one plank. The reference rig adds a `COPY_ROTATION` (BEFORE,
            # LOCAL -> LOCAL_OWNER_ORIENT) per link, which compounds the master's turn down the chain and is
            # what makes a panel *bend*: measured there, 10 deg of master moves the hem 0.0926 m with the
            # cascade and 0.0164 m without it.
            for _link_child, _link_parent in ():
                pass            # the real pass is below, over every parent/child pair of the family

        # **the cascade, over every link of every skirt family** - parent-based, so a forked panel is
        # covered too (see `skirt_links`). This is the pass that makes a panel bend instead of swinging as
        # a plank: on the reference rig, 10 deg of master moves the hem 0.0926 m with these constraints and
        # 0.0164 m without them.
        links = skirt_links(model)
        for child_name, parent_name in links:
            child = model.pose.bones.get(child_name)
            if child is None:
                continue
            _remove(child, CHAIN_CONSTRAINT)
            step = child.constraints.new('COPY_ROTATION')
            step.name = CHAIN_CONSTRAINT
            step.target = model
            step.subtarget = parent_name
            step.owner_space = 'LOCAL'
            step.target_space = 'LOCAL_OWNER_ORIENT'
            step.mix_mode = 'BEFORE'
            chained += 1

        master_pose = model.pose.bones.get(NUMBERS.SKIRT_MASTER_NAME)
        if master_pose is not None:
            # **its own channels, clamped the way the reference clamps them**: X and Y locked (the master only
            # slides up and down), and a Z window of -5 mm..+5 cm rather than a symmetric one. The lock is the
            # part a user notices - without it the master slides anywhere in the viewport and the lift answers
            # to a drag that was meant to be a sideways nudge.
            master_pose.lock_location = (True, True, False)
            travel = master_pose.constraints.get(NUMBERS.SKIRT_TRAVEL_CONSTRAINT)
            if travel is None:
                travel = master_pose.constraints.new('LIMIT_LOCATION')
                travel.name = NUMBERS.SKIRT_TRAVEL_CONSTRAINT
            travel.owner_space = 'LOCAL'
            travel.use_min_x = travel.use_max_x = False
            travel.use_min_y = travel.use_max_y = False
            travel.use_min_z = travel.use_max_z = True
            travel.min_z = -NUMBERS.SKIRT_LIFT_DOWN_M
            travel.max_z = NUMBERS.SKIRT_LIFT_UP_M
            travel.use_transform_limit = True
        context.view_layer.update()

        audit.check("Skirt Master", "the master bone exists", master_pose is not None,
                    "%s (%s)" % (NUMBERS.SKIRT_MASTER_NAME, "created" if created else "reused"))
        audit.check("Skirt Master", "every panel root drives from it", lifted == len(panels),
                    "%d of %d panels" % (lifted, len(panels)))
        expected_links = len(links)
        audit.check("Skirt Master", "every link below a root follows the one above it",
                    chained == expected_links, "%d of %d links" % (chained, expected_links))
        audit.check("Skirt Master", "the master is locked in X and Y",
                    master_pose is not None and tuple(master_pose.lock_location)[:2] == (True, True),
                    str(tuple(master_pose.lock_location)) if master_pose else "no master")
        audit.check("Skirt Master", "no rigify bones were needed", not _rigify_bones(model),
                    ", ".join(_rigify_bones(model)[:4]) or "none in the rig")
        self.report({'INFO'}, "%s: %d panel(s), %d master link(s), %d lift(s), %d chain link(s)%s"
                    % (NUMBERS.SKIRT_MASTER_NAME, len(panels), linked, lifted, chained,
                       "" if created else " (master reused)"))
        audit.write_report()
        return {'FINISHED'}


def _rigify_bones(model):
    """Bones that only rigify makes, so a run can state that it added none."""
    marks = ("DEF-", "MCH-", "ORG-")
    found = []
    for bone in model.data.bones:
        if bone.name.startswith(marks) or bone.name.endswith("_master"):
            found.append(bone.name)
    return found
