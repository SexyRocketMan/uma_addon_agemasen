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
    root follows without a control bone per link - which is the one place this is simpler than the reference;
  * **the ring is cut into sectors** (`UMA_skirt_quad_F/R/B/L`, 2, 4 or 8 of them): each panel root copies its own
    sector's rotation as well as the master's, so the front of the skirt can lift for a sitting pose while the back
    stays down. The sector is decided by the panel root's rest azimuth around the hips, so it is stable across runs.

It touches nothing else, is idempotent, and reports what it found. A model whose skirt family is *not* `none` can
run it too - it will drive the model bones as well - but the rigify path already wires the same channels through
the chain, so running both double-drives the panels; the report says which panels already carry a chain constraint.
"""
import math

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

def _drive_level(constraint, arm, depth, over=0.0):
    """`influence = clamp((top + step * depth) * gain - over, 0, 1)` - the bend's *shape* control.

    `depth` is baked into the expression as a number (a driver cannot ask a constraint how deep it sits), so the
    expression stays readable in the N-panel: `(top + step * -2)`. `top` and `step` are properties on the master
    bone, `gain` is its own scale, and `over` is how much of the total this slot does not carry - 1 for the second
    copy slot that picks up where the first one clamps (an influence cannot exceed 1).
    """
    constraint.driver_remove("influence")
    driver = constraint.driver_add("influence").driver
    driver.type = 'SCRIPTED'
    master_path = 'pose.bones["%s"]' % NUMBERS.SKIRT_MASTER_NAME
    readings = [("gain", arm, GAIN_PATH % NUMBERS.SKIRT_MASTER_NAME)]
    if arm.pose.bones.get(NUMBERS.SKIRT_MASTER_NAME) is not None:
        # the shape settings ride the master bone: the armature is an ID the driver actually re-reads
        readings = ([("top", arm, '%s["%s"]' % (master_path, TOP_PROP)),
                     ("step", arm, '%s["%s"]' % (master_path, STEP_PROP))] + readings)
    for name, id_object, data_path in readings:
        variable = driver.variables.new()
        variable.name = name
        variable.type = 'SINGLE_PROP'
        variable.targets[0].id = id_object
        variable.targets[0].data_path = data_path
    if len(driver.variables) == 3:
        over_text = " - %g" % round(float(over), 4) if over else ""
        driver.expression = "min(max((top + step * %g) * gain%s, 0.0), 1.0)" % (depth, over_text)
    else:
        # an armature without a master bone has nothing to read the shape from: fall back to the flat gain,
        # which is the 2.35.30 behaviour
        driver.expression = "min(max(gain, 0.0), 1.0)"
    return driver


def _remove(holder, name):
    existing = holder.constraints.get(name)
    if existing is not None:
        holder.constraints.remove(existing)


#: Retired in 2.35.30: the multiplier is the master's own **scale**, which is the gesture an animator already
#: uses to make a control do more. A property was a second control for the same thing.
AMOUNT_PROP = None
#: The path the gain drivers read: the master's X scale (S scales all three axes, so one is enough).
GAIN_PATH = 'pose.bones["%s"].scale[0]'
#: The shape settings, on the **master bone** beside its scale, rotation and travel: how much of the master the top
#: of a chain takes, and how that changes per link. They ride the bone rather than the scene because a driver has to
#: read an ID the dependency graph watches - a property nested in a scene `PropertyGroup` is not one (measured: the
#: driver kept the 0.25 it was created with while the property read 0.75). Bone properties also key per frame, which
#: is what a curl control wants; `Skirt_Amount` was a bone property for the same reason.
TOP_PROP = "UMA_skirt_top"
STEP_PROP = "UMA_skirt_step"
TOP_DESCRIPTION = ("How much of the master the first link of a chain takes. The shape of the curl is this value "
                   "and the step below it, per link - the half a single multiplier cannot say")
STEP_DESCRIPTION = ("Added to the influence of every link below the first, once per link down the chain. Negative "
                    "loosens the hem, positive stiffens it; each link is clamped to 0..1")
#: Retired in 2.35.29: a property driving this bone's vertical travel made the bone un-posable, and a control
#: nobody can drag cannot be verified either. The bone is the control now; `Skirt_Amount` is still a property.
OFFSET_PROP = None
AMOUNT_DESCRIPTION = ("(retired) the multiplier is the master's scale: 1 = as wired, 0 = the master does "
                      "nothing, 2 = twice the transfer")
OFFSET_DESCRIPTION = ("(retired) the constant flare is the `%s` bone's vertical travel, dragged by hand or "
                      "keyed, and it adds on top of whatever the master does")

#: The bone the Offset channel reads: a child of the master, so a constant flare adds to the master's own rotation
#: instead of replacing it. Its Z location carries the value, because that is what a `TRANSFORM` can read.
#: **Retired in 2.35.32**: a second control for the rest shape, and the report was that it reads as redundant -
#: the master's own Z travel moves the panels and its scale scales them. None turns its creation, its channel and
#: its checks off; a re-run still removes an offset bone an earlier build left in the rig.
OFFSET_BONE = None
OFFSET_CONSTRAINT = "UMA_skirt_master_offset"

#: The second copy slot that carries the part of `Skirt_Amount` above 1 (an influence cannot exceed 1).
EXTRA_CONSTRAINT = "UMA_skirt_master_extra"
#: The same second slot for the **lift** channel: the gain has to scale the flare as well as the transfer, and
#: an influence cannot exceed 1 either.
LIFT_EXTRA_CONSTRAINT = "UMA_skirt_master_lift_extra"
OFFSET_DEGREES = 45.0

#: The quadrant controls: the ring of panels cut into sectors, one bone per sector. The master says "curl the skirt";
#: a sector says "curl this part of it more", which is what a sitting pose needs and no master setting can express.
QUADRANT_CONSTRAINT = "UMA_skirt_quadrant_link"
QUADRANT_PREFIX = "UMA_skirt_quad_"
QUADRANT_PROP = "skirt_quadrants"
#: Sector names, front first and going round to the character's right. A count the table does not have is numbered
#: from the front instead, so `skirt_quadrants` can be any even count without a naming hole.
QUADRANT_LABELS = {2: ("F", "B"), 4: ("F", "R", "B", "L"), 8: ("F", "FR", "R", "BR", "B", "BL", "L", "FL")}
#: How far out from the hips centre the control ring sits, and how long each control is. Outward, so the sector a
#: bone stands for is readable at a glance in the viewport.
QUADRANT_RING_M = 0.06
QUADRANT_LENGTH_M = 0.10


def quadrant_labels(count):
    """The bone names for a ring cut into `count` sectors, front first."""
    count = int(count or 0)
    if count <= 0:
        return ()
    return QUADRANT_LABELS.get(count) or tuple("Q%d" % index for index in range(count))


def panel_azimuths(model, panels, centre, forward):
    """Each panel root's rest azimuth around the hips: degrees, 0 = straight ahead, positive = the character's right.

    Measured from the rest pose, so a panel keeps its sector no matter how the animator poses the rig later. The
    1001 model's ten panels land at 0, +-38.6, +-70.7, +-100, +-138.7 and 180 degrees, which is why four sectors of
    90 degrees split it 3/2/2/3 front/right/back/left.
    """
    right = forward.cross(Vector((0.0, 0.0, 1.0)))
    if right.length < 1e-6:
        right = Vector((1.0, 0.0, 0.0))
    right.normalize()
    flat_forward = Vector((forward.x, forward.y, 0.0)).normalized()
    azimuths = {}
    for root, _hem, _chain in panels:
        delta = model.data.bones[root].head_local - centre
        azimuths[root] = math.degrees(math.atan2(delta.dot(right), delta.dot(flat_forward)))
    return azimuths


def quadrant_of(azimuth, count):
    """The index of the sector an azimuth falls in - half-up, so a panel exactly between two sectors goes right."""
    step = 360.0 / float(count)
    return int(math.floor(azimuth / step + 0.5)) % int(count)


def _declare(master_pose, name, value, minimum, maximum, description):
    """A custom property with the ranges and the sentence the N-panel shows."""
    master_pose[name] = float(value)
    try:
        master_pose.id_properties_ui(name).update(min=minimum, max=maximum, soft_min=minimum,
                                                  soft_max=maximum, description=description)
    except (AttributeError, TypeError):        # an older Blender: the value still works, only the UI hints are lost
        pass


#: Retired in 2.35.37: `_drive_influence` drove every slot from one flat `gain`, so a chain bent as one rigid
#: fan - the root and the hem took the same share of the master. `_drive_level` replaced it: the scale still says
#: *how much*, and `top`/`step` say *where*, which is the half a single multiplier cannot express.


def _retired_drive_offset(offset_pose, arm):
    """Kept for reference only: the offset bone is a control now, so nothing may drive its travel."""
    """Drive the offset bone's vertical travel from `Skirt_Offset`, so that +/-45 deg fills the lift window."""
    offset_pose.driver_remove("location", 2)
    driver = offset_pose.driver_add("location", 2).driver
    driver.type = 'SCRIPTED'
    variable = driver.variables.new()
    variable.name = "offset"
    variable.type = 'SINGLE_PROP'
    variable.targets[0].id = arm
    variable.targets[0].data_path = 'pose.bones["%s"]["%s"]' % (NUMBERS.SKIRT_MASTER_NAME, OFFSET_PROP)
    driver.expression = "offset / %.1f * %.4f" % (OFFSET_DEGREES, NUMBERS.SKIRT_LIFT_WINDOW_M)
    return driver

class SkirtMasterPlain(bpy.types.Operator):
    """Set up the skirt master on plain bones - no rigify chain needed"""

    bl_idname = "uma.skirt_master_plain"
    bl_label = "Skirt Master (plain bones)"
    bl_description = ("One control bone that turns and lifts every skirt panel, wired onto the model's own bones. "
                      "For a rig whose skirt family is `none` (plain bones, damped tracks, drivers) - the rigify "
                      "path wires the same two channels through its chain instead")
    bl_options = {'REGISTER', 'UNDO'}

    Links: bpy.props.IntProperty(
        name="Links", default=0, min=0, max=12,
        description=("Hinges per skirt panel. 0 keeps the bones the model has; anything else asks the skirt "
                     "reshape for that many first - it subdivides the bones and rewrites the vertex weights, "
                     "and the bend is a sum over the links, so this is what the response is made of"))

    Quadrants: bpy.props.IntProperty(
        name="Quadrants", default=-1, min=-1, max=8,
        description=("Sectors to cut the panel ring into, each with its own control bone under the master, so the "
                     "front can lift without the back. -1 takes the scene's `Skirt quadrants`, 0 turns them off; "
                     "2, 4 and 8 are named F/B, F/R/B/L and F/FR/R/BR/B/BL/L/FL"))

    @classmethod
    def poll(cls, context):
        return _armature_of(context) is not None

    def execute(self, context):
        model = _armature_of(context)
        if model is None:
            self.report({'ERROR'}, "no armature in the scene")
            return {'CANCELLED'}
        # the panel draws the count as a scene setting, so the button can ask for six hinges without the F9
        # redo panel; a script that passes `Links=` still wins
        links = int(self.Links or getattr(getattr(context.scene, "uma_scene", None), "skirt_links", 0) or 0)
        # -1 means "whatever the scene says": the panel draws the count as a scene setting, so the button can ask
        # for four sectors while a script that passes `Quadrants=0` still gets them turned off
        quadrants = int(self.Quadrants)
        if quadrants < 0:
            quadrants = int(getattr(getattr(context.scene, "uma_scene", None), QUADRANT_PROP, 0) or 0)
        if quadrants == 1:
            quadrants = 0       # one sector is the master again - there is nothing for it to add
        if links:
            # **more hinges, before anything is wired**: the chain is what the cascade compounds, so the count
            # belongs to the geometry. `SkirtReshape` does the subdividing *and* the vertex weights, which is the
            # half that cannot be faked by adding bones alone.
            report = _reshape(model, links)
            audit.log("Skirt Master", "links: asked for %d per panel -> %s", links, report)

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
        # **someone else's master**, not ours: a re-run of this operator leaves its own `master_link` on the
        # panels, and counting that warned "driven twice" about a rig this operator had just made
        chained = [root for root, _hem, _chain in panels
                   if any(c.type == 'COPY_ROTATION'
                          and not c.name.startswith("UMA_skirt")
                          and getattr(c, "subtarget", "").endswith("_master")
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
            # the Offset channel's own bone: a child of the master, so a constant flare adds to the master's
            # rotation instead of replacing it, and it takes the master's frame for free
            offset_bone = edit.get("UMA_skirt_offset")
            if not OFFSET_BONE and offset_bone is not None:
                edit.remove(offset_bone)          # a rig from an earlier build keeps no retired control
                offset_bone = None
            if OFFSET_BONE and offset_bone is None:
                offset_bone = edit.new(OFFSET_BONE)
            if offset_bone is not None:
                offset_bone.use_deform = False
            # **below the master, not on top of it**: coincident the two are indistinguishable in the viewport,
            # and moving this bone's rest position does not move the channel (the transform reads its *local*
            # location, which the driver owns)
                offset_bone.head = master.head + Vector((0.0, 0.0, -0.12))
                offset_bone.tail = offset_bone.head + (master.tail - master.head)
                offset_bone.parent = master
                offset_bone.use_connect = False
            # **the sector controls**: one bone per sector, a child of the master, standing in the ring at the
            # sector's own direction. A sector the new count does not have is removed first, so re-running with
            # four after a build of eight leaves no dead controls behind. Their own orientation is cosmetic - a
            # `COPY_ROTATION` maps axes, so any roll turns its panels about their own local axes - but pointing them
            # outward makes the ring readable without hovering.
            wanted = [QUADRANT_PREFIX + label for label in quadrant_labels(quadrants)]
            for bone in [b for b in edit if b.name.startswith(QUADRANT_PREFIX) and b.name not in wanted]:
                edit.remove(bone)
            master = edit.get(NUMBERS.SKIRT_MASTER_NAME)      # removing a bone can invalidate the pointer
            if wanted:
                ring_right = forward.cross(Vector((0.0, 0.0, 1.0)))
                if ring_right.length < 1e-6:
                    ring_right = Vector((1.0, 0.0, 0.0))
                ring_right.normalize()
                ring_forward = Vector((forward.x, forward.y, 0.0)).normalized()
                for index, label in enumerate(quadrant_labels(quadrants)):
                    bone = edit.get(QUADRANT_PREFIX + label)
                    if bone is None:
                        bone = edit.new(QUADRANT_PREFIX + label)
                    bone.use_deform = False
                    azimuth = 2.0 * math.pi * index / float(len(wanted))
                    direction = ring_forward * math.cos(azimuth) + ring_right * math.sin(azimuth)
                    bone.head = centre + direction * QUADRANT_RING_M
                    bone.tail = bone.head + direction * QUADRANT_LENGTH_M
                    bone.align_roll(Vector((0.0, 0.0, 1.0)))
                    bone.parent = master
                    bone.use_connect = False
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

        linked = lifted = chained = offset_channels = extras = followed = 0
        flares = {}
        sectors = {}
        if quadrants:
            azimuths = panel_azimuths(model, panels, centre, forward)
            labels = quadrant_labels(quadrants)
            for root, azimuth in azimuths.items():
                sectors[root] = QUADRANT_PREFIX + labels[quadrant_of(azimuth, quadrants)]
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
            flares[root] = flare
            lift.to_euler_order = 'XYZ'
            lift.mix_mode_rot = 'ADD'
            lift.owner_space = 'LOCAL'
            lift.target_space = 'LOCAL'
            lifted += 1

            # **the lift gets the same above-1 slot as the transfer**, or the gain scales a rotation and leaves
            # the flare untouched - reported as "I was testing the curl by lifting the master, and that is not
            # affected by the master scale"
            _remove(holder, LIFT_EXTRA_CONSTRAINT)
            lift_extra = holder.constraints.new('TRANSFORM')
            lift_extra.name = LIFT_EXTRA_CONSTRAINT
            lift_extra.target = model
            lift_extra.subtarget = NUMBERS.SKIRT_MASTER_NAME
            lift_extra.map_from = 'LOCATION'
            lift_extra.map_to = 'ROTATION'
            for suffix in ("x", "y", "z"):
                setattr(lift_extra, "map_to_%s_from" % suffix, 'Z')
                live = suffix == "z"
                setattr(lift_extra, "from_min_%s" % suffix,
                        -NUMBERS.SKIRT_LIFT_WINDOW_M if live else 0.0)
                setattr(lift_extra, "from_max_%s" % suffix,
                        NUMBERS.SKIRT_LIFT_WINDOW_M if live else 0.0)
            for suffix, angle in zip(("x", "y", "z"), flare):
                setattr(lift_extra, "to_min_%s_rot" % suffix, -angle)
                setattr(lift_extra, "to_max_%s_rot" % suffix, angle)
            lift_extra.to_euler_order = 'XYZ'
            lift_extra.mix_mode_rot = 'ADD'
            lift_extra.owner_space = 'LOCAL'
            lift_extra.target_space = 'LOCAL'
            lift_extra.influence = 0.0

            # **the excess of Amount above 1**: a constraint's influence cannot pass 1, so a second copy slot
            # carries whatever is left over. At Amount 1.0 its influence is 0 and it changes nothing; at 2.0
            # it is a second full copy, which doubles the transfer instead of silently capping it.
            _remove(holder, EXTRA_CONSTRAINT)
            extra = holder.constraints.new('COPY_ROTATION')
            extra.name = EXTRA_CONSTRAINT
            extra.target = model
            extra.subtarget = NUMBERS.SKIRT_MASTER_NAME
            extra.owner_space = 'LOCAL'
            extra.target_space = 'LOCAL_OWNER_ORIENT'
            extra.mix_mode = 'BEFORE'
            extra.influence = 0.0
            extras += 1

            # **its sector**: a fourth copy slot, this time of a control bone the animator poses. Nothing drives it and
            # nothing has to: at rest the sector bone is at rest, so an untouched ring changes nothing, and the
            # influence stays 1 because the sector's own rotation *is* the setting.
            _remove(holder, QUADRANT_CONSTRAINT)
            sector = sectors.get(root)
            if sector:
                follow = holder.constraints.new('COPY_ROTATION')
                follow.name = QUADRANT_CONSTRAINT
                follow.target = model
                follow.subtarget = sector
                follow.owner_space = 'LOCAL'
                follow.target_space = 'LOCAL_OWNER_ORIENT'
                follow.mix_mode = 'BEFORE'
                followed += 1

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

        # **the Offset channel**: a constant flare, independent of where the master is. Same shape as the lift
        # (location -> rotation about each panel's own flare axis), reading the offset bone instead of the
        # master, and that bone's travel is driven by the property - so at Offset 0 it adds nothing.
        for root, _hem, _chain in (panels if OFFSET_BONE else []):
            holder = model.pose.bones.get(root)
            if holder is None or root not in flares:
                continue
            _remove(holder, OFFSET_CONSTRAINT)
            shift = holder.constraints.new('TRANSFORM')
            shift.name = OFFSET_CONSTRAINT
            shift.target = model
            shift.subtarget = OFFSET_BONE
            shift.map_from = 'LOCATION'
            shift.map_to = 'ROTATION'
            for suffix in ("x", "y", "z"):
                setattr(shift, "map_to_%s_from" % suffix, 'Z')
                live = suffix == "z"
                setattr(shift, "from_min_%s" % suffix,
                        -NUMBERS.SKIRT_LIFT_WINDOW_M if live else 0.0)
                setattr(shift, "from_max_%s" % suffix,
                        NUMBERS.SKIRT_LIFT_WINDOW_M if live else 0.0)
            for suffix, angle in zip(("x", "y", "z"), flares[root]):
                setattr(shift, "to_min_%s_rot" % suffix, -angle)
                setattr(shift, "to_max_%s_rot" % suffix, angle)
            shift.to_euler_order = 'XYZ'
            shift.mix_mode_rot = 'ADD'
            shift.owner_space = 'LOCAL'
            shift.target_space = 'LOCAL'
            offset_channels += 1

        master_pose = model.pose.bones.get(NUMBERS.SKIRT_MASTER_NAME)
        if master_pose is not None:
            # **the two controls**, declared on the master so they are animatable from the N-panel
            if AMOUNT_PROP:
                _declare(master_pose, AMOUNT_PROP, 1.0, 0.0, 2.0, AMOUNT_DESCRIPTION)
            # **the shape of the curl**, declared before the driver pass reads them: they say the one thing the
            # master's scale cannot - a chain that bends as hard at the hem as at the waist is a fan, not a curl.
            # A re-run keeps whatever the animator set, so only a missing property gets a default.
            if TOP_PROP not in master_pose.keys():
                _declare(master_pose, TOP_PROP, 1.0, 0.0, 1.0, TOP_DESCRIPTION)
            if STEP_PROP not in master_pose.keys():
                _declare(master_pose, STEP_PROP, 0.0, -0.5, 0.5, STEP_DESCRIPTION)
            if OFFSET_PROP and OFFSET_PROP in master_pose.keys():
                del master_pose[OFFSET_PROP]      # the bone replaced it; a stale property would read as a control
            offset_pose = model.pose.bones.get(OFFSET_BONE) if OFFSET_BONE else None
            if offset_pose is not None:
                # **the bone is the control**, so nothing drives its travel. X and Y stay locked (it is a
                # vertical slider, like the master), Z is free to drag and to key, and a LIMIT_LOCATION clamps
                # it to the window the transform maps - a control whose last centimetre does nothing is worse
                # than one that stops.
                offset_pose.driver_remove("location", 2)
                offset_pose.lock_location = (True, True, False)
                offset_pose.rotation_mode = 'XYZ'
                offset_pose.lock_rotation = (True, True, True)
                stopped = offset_pose.constraints.get(NUMBERS.SKIRT_TRAVEL_CONSTRAINT)
                if stopped is None:
                    stopped = offset_pose.constraints.new('LIMIT_LOCATION')
                    stopped.name = NUMBERS.SKIRT_TRAVEL_CONSTRAINT
                stopped.owner_space = 'LOCAL'
                stopped.use_min_x = stopped.use_max_x = False
                stopped.use_min_y = stopped.use_max_y = False
                stopped.use_min_z = stopped.use_max_z = True
                stopped.min_z = -NUMBERS.SKIRT_LIFT_DOWN_M
                stopped.max_z = NUMBERS.SKIRT_LIFT_UP_M
                stopped.use_transform_limit = True
            # **the shape, per link**: depth 0 is a chain's root, and every link below it is one step further down
            # the chain. `top` and `step` are the master bone's own properties; `gain` is its scale and multiplies
            # the lot, so the controls compose: gain = how much, top/step = where.
            depth_of = {}
            for _root, _hem, chain in panels:
                for depth, name in enumerate(chain):
                    depth_of.setdefault(name, depth)
            shaped = set()
            for pose_bone in model.pose.bones:
                if pose_bone.name == NUMBERS.SKIRT_MASTER_NAME:
                    # the master's own travel limit is not a transfer slot: shaping it would let `top` move the
                    # window the master is allowed to slide in, which is the one thing that must not follow the curl
                    continue
                depth = depth_of.get(pose_bone.name, 0)
                for constraint in pose_bone.constraints:
                    if not constraint.name.startswith("UMA_skirt"):
                        continue
                    if constraint.name == OFFSET_CONSTRAINT:
                        continue          # retired
                    if constraint.type == 'LIMIT_LOCATION':
                        continue          # a stop, not a transfer: it keeps influence 1
                    if constraint.name in (EXTRA_CONSTRAINT, LIFT_EXTRA_CONSTRAINT):
                        # the above-1 slot carries what the first slot clamped away, so it is shaped by the same
                        # curve minus one - otherwise `top` would scale the two slots instead of shaping one
                        _drive_level(constraint, model, depth, over=1.0)
                        shaped.add(depth)
                        continue
                    _drive_level(constraint, model, depth)
                    shaped.add(depth)
            deepest = max([len(chain) for _root, _hem, chain in panels] or [0])
            audit.check("Skirt Master", "the influence is shaped per link",
                        bool(shaped) and shaped == set(range(deepest)),
                        "%d level(s) from the root (%s) - top=%.2f step=%+.2f"
                        % (len(shaped), ", ".join(str(level) for level in sorted(shaped)),
                           master_pose[TOP_PROP], master_pose[STEP_PROP])
                        if master_pose is not None else "no master")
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
        audit.check("Skirt Master", "the gain slot above 1 exists on every panel",
                    extras == len(panels),
                    "%d of %d panels (a model rigged before 2.35.28 has none, so scaling above 1 does "
                    "nothing until the operator is run again)" % (extras, len(panels)))
        if OFFSET_BONE:
            audit.check("Skirt Master", "the offset channel exists on every panel",
                        offset_channels == len(panels), "%d of %d panels" % (offset_channels, len(panels)))
        if OFFSET_BONE:
            audit.check("Skirt Master", "the bias keeps its own influence",
                        all(next((c.influence for c in model.pose.bones[root].constraints
                                  if c.name == OFFSET_CONSTRAINT), 1.0) == 1.0
                            for root, _hem, _chain in panels),
                        "%d offset channel(s) at influence 1" % offset_channels)
        # every variable, not the first one: the shape settings come first in the expression and the gain is the
        # third reading, so "variable 0" answered "does the first reading scale?" and reported 0 drivers
        gain_path = GAIN_PATH % NUMBERS.SKIRT_MASTER_NAME
        gain_drivers = [curve for curve in (model.animation_data.drivers if model.animation_data else [])
                        if any(gain_path in str(variable.targets[0].data_path)
                               for variable in curve.driver.variables if variable.targets)]
        audit.check("Skirt Master", "the gain is the master's scale", bool(gain_drivers),
                    "%d driver(s) read %s" % (len(gain_drivers), GAIN_PATH % NUMBERS.SKIRT_MASTER_NAME))
        # **measured here, on this build**: a 10 deg turn of the master at scale 1 and at scale 2. Equal numbers
        # mean this Blender does not stack the two copy slots, and then the extra slot has to be built a
        # different way; 2x means the rig is fine and the question is how the master is being scaled.
        one, two, lift_one, lift_two = _measure_gain(model, panels)
        if one is not None:
            audit.check("Skirt Master", "the scale doubles the panel's turn",
                        two is not None and two > 1.5 * one,
                        "10 deg at scale 1 -> %.2f deg; the same at scale 2 -> %.2f deg" % (one, two))
            audit.check("Skirt Master", "and doubles the lift",
                        lift_two is not None and lift_two > 1.5 * lift_one,
                        "lifted 5 cm: scale 1 -> %.2f deg, scale 2 -> %.2f deg"
                        % (lift_one, lift_two))
        movable = model.pose.bones.get(OFFSET_BONE) if OFFSET_BONE else None
        if not OFFSET_BONE:
            audit.log("Skirt Master", "note: the offset control is retired (2.35.32) - the master's own Z "
                      "travel and its scale are the controls")
        if OFFSET_BONE:
            audit.check("Skirt Master", "the offset bone can be dragged (Z free, not driven)",
                        movable is not None and not tuple(movable.lock_location)[2],
                        "lock_location=%s" % (str(tuple(movable.lock_location)) if movable else "no bone"))
        if quadrants:
            audit.check("Skirt Master", "the ring is cut into %d sectors" % quadrants,
                        len({bone.name for bone in model.data.bones
                             if bone.name.startswith(QUADRANT_PREFIX)}) == quadrants,
                        ", ".join(sorted(bone.name for bone in model.data.bones
                                         if bone.name.startswith(QUADRANT_PREFIX))))
            in_use = sorted({name.rsplit("_", 1)[-1] for name in sectors.values()})
            audit.check("Skirt Master", "every panel root follows its sector",
                        followed == len(panels) and len(in_use) >= 2,
                        "%d of %d panels over %d sector(s): %s"
                        % (followed, len(panels), len(in_use),
                           ", ".join("%s -> %s" % (root, sectors.get(root)) for root, _h, _c in panels)))
        else:
            remaining = [bone.name for bone in model.data.bones if bone.name.startswith(QUADRANT_PREFIX)]
            audit.check("Skirt Master", "no sector control is left behind when they are off",
                        not remaining, ", ".join(remaining) or "none")
        audit.check("Skirt Master", "no rigify bones were needed", not _rigify_bones(model),
                    ", ".join(_rigify_bones(model)[:4]) or "none in the rig")
        self.report({'INFO'}, "%s: %d panel(s), %d master link(s), %d lift(s), %d chain link(s), "
                    "%d offset channel(s), %d gain slot(s), %d sector(s)%s"
                    % (NUMBERS.SKIRT_MASTER_NAME, len(panels), linked, lifted, chained, offset_channels,
                       extras, quadrants,
                       "" if created else " (master reused)"))
        audit.write_report()
        return {'FINISHED'}


def _reshape(model, links):
    """Ask `SkirtReshape` for `links` hinges per panel, reporting through the run log."""
    class Trail:
        def info(self, text, *args):
            audit.log("Skirt Reshape", text % args if args else text)

        def check(self, label, ok, detail=""):
            audit.check("Skirt Reshape", label, ok, detail)

        def warn(self, text, *args):
            audit.warn("Skirt Reshape", text % args if args else text)

    from .SkirtReshape import reshape_skirt_panels
    shaped = reshape_skirt_panels(model, Trail(), forced=int(links))
    # **the outcome, not the work**: a rig that already has that many links is left alone on purpose, and
    # reading that as a failure ("reshaped 0 panel(s)") reported a correct rig as broken
    counts = sorted({len(chain) for _root, _hem, chain in skirt_panels(model)})
    audit.check("Skirt Reshape", "every panel deforms through %d link(s)" % links, counts == [links],
                "chain lengths %s; reshaped %d panel(s), wrote %d weight(s)"
                % (counts, len(shaped.get("reshaped") or []), shaped.get("writes", 0)))
    return shaped.get("reshaped") or []


def _measure_gain(model, panels):
    """`(rotation at 1x, at 2x, lift at 1x, at 2x)` for the first panel root, restoring the master's pose.

    A constraint influence cannot exceed 1, so the part of the gain above 1 rides on a second copy slot - and whether
    that stack doubles the turn depends on the constraint evaluation the build does. This measures it where the rig
    lives, so "scaling does nothing" becomes a number instead of a report.
    """
    master = model.pose.bones.get(NUMBERS.SKIRT_MASTER_NAME)
    if master is None or not panels:
        return None, None
    root = panels[0][0]
    keep = (tuple(master.rotation_euler), tuple(master.scale), tuple(master.location))
    master.rotation_mode = 'XYZ'
    try:
        def turn(scale):
            master.scale = (scale, scale, scale)
            master.rotation_euler = (0.0, 0.0, 0.0)
            master.location = (0.0, 0.0, 0.0)
            model.update_tag()
            bpy.context.view_layer.update()
            rest = model.pose.bones[root].matrix.to_quaternion()
            master.rotation_euler = (0.0, 0.0, math.radians(10.0))
            model.update_tag()
            bpy.context.view_layer.update()
            return math.degrees(rest.rotation_difference(
                model.pose.bones[root].matrix.to_quaternion()).angle)

        def lift(scale):
            master.scale = (scale, scale, scale)
            master.rotation_euler = (0.0, 0.0, 0.0)
            master.location = (0.0, 0.0, 0.0)
            model.update_tag()
            bpy.context.view_layer.update()
            rest = model.pose.bones[root].matrix.to_quaternion()
            master.location = (0.0, 0.0, NUMBERS.SKIRT_LIFT_UP_M)
            model.update_tag()
            bpy.context.view_layer.update()
            return math.degrees(rest.rotation_difference(
                model.pose.bones[root].matrix.to_quaternion()).angle)
        return turn(1.0), turn(2.0), lift(1.0), lift(2.0)
    finally:
        master.rotation_euler = keep[0]
        master.scale = keep[1]
        master.location = keep[2]
        model.update_tag()
        bpy.context.view_layer.update()

def _rigify_bones(model):
    """Bones that only rigify makes, so a run can state that it added none.

    The `_master` suffix is counted because exactly one bone has it - `UMA_skirt_master` - and the
    rigify path's per-panel master is named by rigify, not by us. Counting every `_master` made this check
    report the operator's own master as a rigify bone.
    """
    marks = ("DEF-", "MCH-", "ORG-")
    ours = {NUMBERS.SKIRT_MASTER_NAME}
    found = []
    for bone in model.data.bones:
        if bone.name in ours:
            continue
        if bone.name.startswith(marks) or bone.name.endswith("_master"):
            found.append(bone.name)
    return found
