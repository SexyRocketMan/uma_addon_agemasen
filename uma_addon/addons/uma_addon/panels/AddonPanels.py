import bpy
from ..config import __addon_name__
from ..operators.AddonOperators import *
from ..operators.Controller import GenerateIK, BakeFKtoIK, ToggleTwistConstraints, MMRRig
# these live in their own files so they can be removed on their own; without them the panel still draws
try:
    from ..operators.CollapseRig import CollapseRig
except ImportError:
    CollapseRig = None
try:
    # the module as well as the class: the master bone's name is `NUMBERS.SKIRT_MASTER_NAME`, module level
    from ..operators import SkirtMasterPlain as SkirtMasterPlainModule
    from ..operators.SkirtMasterPlain import SkirtMasterPlain
except ImportError:
    SkirtMasterPlain = SkirtMasterPlainModule = None
try:
    from ..operators.RigifyChains import RigifyChains, RigifyChainRules
except ImportError:
    RigifyChains = RigifyChainRules = None
try:
    from ..operators.UmaShaderControl import draw_shading_control
except ImportError:
    draw_shading_control = None
try:
    from ..operators.FaceNormals import FaceNormalsApply, FaceNormalsReveal, FaceNormalsRemove
    face_normals_module = True
except ImportError:
    FaceNormalsApply = FaceNormalsRemove = FaceNormalsReveal = None
    face_normals_module = None
try:
    from ..operators.FaceRig import FaceRigBuild, FaceRigRemove, status as face_rig_status
    face_rig_module = True
except ImportError:
    FaceRigBuild = FaceRigRemove = face_rig_status = None
    face_rig_module = None
try:
    from ..operators.ModelInfo import draw as model_info_draw
except ImportError:
    model_info_draw = None
try:
    from ..operators import MorphFamilies
except ImportError:
    MorphFamilies = None
from ..operators.Umashader import *
from ..operators.EarConvert import *
from ..operators.Motion import *
from ..operators.AnmiCopy import *

from ....common.i18n.i18n import i18n
from ....common.types.framework import reg_order
from ..utils import compat
from ..utils.Config_handling import get_panel_name
from ..image.ImageManager import get_image_id

class BasePanel(object):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = get_panel_name()

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return True

@reg_order(0)
class ModelProcessPanel(BasePanel, bpy.types.Panel):
    bl_label = "Processing Model"
    bl_idname = "SCENE_PT_umaaddonpanel1"

    def draw(self, context: bpy.types.Context):
        layout = self.layout
        scene_props = context.scene.uma_scene
        prefs = context.preferences.addons[__addon_name__].preferences
        obj_props = getattr(context.active_object, "uma_object", None)
        row = layout.row()
        row.operator(SetBoneCollections.bl_idname)
        row.operator(RefineBoneStructure.bl_idname)
        row = layout.row(align=True)
        row.prop(scene_props, "del_handle", toggle=True, translate=False)
        row.prop(scene_props, "del_face", toggle=True, translate=False)
        row.prop(scene_props, "del_others", toggle=True, translate=False)
        row.operator(SimplifyArmature.bl_idname)

        layout.operator(FixMini.bl_idname, icon="SHADERFX")

        layout.label(text="Use shape keys to drive ear bones")
        split = layout.split(factor=0.7, align=True)
        split.prop_search(scene_props, "ear_target", prefs, "ear_targets")
        split.operator(EarConvert.bl_idname, icon="DRIVER")

class UMA_UL_Action(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index, flt_flag):
        row = layout.row(align=True)
        fav_icon = 'FUND' if item.is_favorite else 'NONE'
        row.prop(item, "display_name", text="", icon=fav_icon, emboss=False)

class UMA_UL_Mappings(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index, flt_flag):
        # 无效时警告
        layout.alert = not item.is_valid()
        row  = layout.row(align=True)

        def mapping():
            source_arm = context.scene.uma_scene.action_source
            if source_arm:
                row.prop_search(item, 'target', source_arm.data, 'bones', text='', translate=False, icon='BONE_DATA')
                row.label(icon='FORWARD')
                row.label(text=item.owner, translate=False, icon='BONE_DATA' if context.scene.uma_scene.action_target.data.bones.get(item.owner) else 'CANCEL')
            else:
                row.label(text=' ', icon='CANCEL')
                row.label(icon='FORWARD')
                row.label(text=item.owner, translate=False, icon='BONE_DATA' if context.scene.uma_scene.action_target.data.bones.get(item.owner) else 'CANCEL')
        def rotation():
            row.prop(item, 'has_rotoffs', icon='CON_ROTLIKE', icon_only=True)
            layout.label(text=item.owner, translate=False)
            if item.has_rotoffs:
                layout.prop(item, 'offset', text='')
        def location():
            row.prop(item, 'has_loccopy', icon='CON_LOCLIKE', icon_only=True)
            layout.label(text=item.owner, translate=False)
            if item.has_loccopy:
                layout.row().prop(item, 'loc_axis', text='', toggle=True)

        draw = {0: mapping, 1: rotation, 2: location}
        draw[context.scene.uma_scene.editing_type]()

from ..operators.Properties import fill_all_actions, get_action


def ensure_action_list(scene_props, context):
    """Build the action list the first time the panel is drawn, once per scene.

    The list is otherwise only written when a dropdown *changes* (`update_action_category`,
    `update_level1/2/3`) or when a favourite is toggled, so a scene nobody had touched showed an empty list under
    a perfectly good default - the second half of the reported *"I've never managed to get the ear/tail actions
    presets working"*.

    It also fills the library itself when it is empty: `prefs.all_actions` is read by a **startup timer**, and a
    session where that has not run (a fresh profile, `--factory-startup`, a background run, or a user who pressed
    *Clear Data*) otherwise has nothing to list under any filter. Both fills happen once - the flag is what keeps
    them out of every redraw.

    A module-level function so a probe can call exactly what `draw` calls; the panel is not drawable headlessly.
    """
    if scene_props.action_list_filled:
        return False
    prefs = context.preferences.addons[__addon_name__].preferences
    if len(prefs.all_actions) < 1:
        added = fill_all_actions(prefs)
        print("[uma_addon] action library was empty; read %d name(s) from Umashaders.blend" % added)
    get_action(scene_props, context)
    scene_props.action_list_filled = True
    return True


def action_list_hint(scene_props):
    """Why the action list is empty, in one sentence, or None when it is not empty.

    A module-level function because the panel is not drawable headlessly, and this is the part of the panel worth
    asserting on: an empty list that says nothing is what made the ear/tail actions look broken. The two cases are
    different and deserve different words - `Favorite` with nothing favourited is a normal first state, while "no
    actions match" means the level choice is wrong.
    """
    if scene_props.filtered_actions:
        return None
    if action_list_failed():
        return "The action library could not be read - see the console"
    if action_list_pending():
        return "Reading the action library..."
    if scene_props.action_category == "ear" and scene_props.level1 == "Favorite":
        return "No favourites yet - pick a level above, then the heart marks one"
    return "No actions match %s / %s" % (scene_props.action_category, scene_props.level1)


# --- the deferred action-list fill ---------------------------------------------------------------------------
#
# Building the list means clearing and re-adding `scene_props.filtered_actions` and setting `action_index` - ID
# writes. Blender 5.x refuses those **while a panel is being drawn**:
#
#     AttributeError: Writing to ID classes in this context is not allowed: Scene, Scene data-block,
#     error setting UmaScene.<UNKNOWN>
#
# It was done inline in `draw` as the fallback for a scene nobody had touched, which is exactly the reported
# "the action list never arrives" plus a traceback out of `SCENE_PT_umaaddonpanel3.draw`. The fill is therefore
# requested from `draw` and performed by a one-shot timer, which runs outside the draw.
_FILL_STATE = {"pending": False, "failures": 0}
_FILL_MAX_FAILURES = 3


def _fill_action_list():
    """The timer: build the list now that no panel is being drawn, then let the panels redraw."""
    _FILL_STATE["pending"] = False
    try:
        scene_props = bpy.context.scene.uma_scene
        ensure_action_list(scene_props, bpy.context)
    except Exception as error:  # noqa: BLE001 - a timer must not raise, and the panel must not die with it
        _FILL_STATE["failures"] += 1
        print("[uma_addon] could not build the action list (%s: %s) - attempt %d of %d"
              % (type(error).__name__, error, _FILL_STATE["failures"], _FILL_MAX_FAILURES))
        return None
    _tag_panels_redraw()
    return None


def request_action_list():
    """Queue the fill, at most once, and stop asking after a few failures. Writes nothing itself."""
    if _FILL_STATE["pending"] or _FILL_STATE["failures"] >= _FILL_MAX_FAILURES:
        return False
    _FILL_STATE["pending"] = True
    bpy.app.timers.register(_fill_action_list, first_interval=0.0)
    return True


def action_list_pending():
    """Whether a fill is queued - readable by a probe without a UI."""
    return bool(_FILL_STATE["pending"])


def action_list_failed():
    """Whether the fill has been given up on, so `action_list_hint` can say so instead of staying silent."""
    return _FILL_STATE["failures"] >= _FILL_MAX_FAILURES


def _tag_panels_redraw():
    """Redraw the 3D views, guarded: a timer can run with no window at all (a background session)."""
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    except Exception:  # noqa: BLE001 - a missing window is not a reason to fail the fill
        pass


@reg_order(1)
class PhysicsandActionsPanel(BasePanel, bpy.types.Panel):
    bl_label = "Physics & Action"
    bl_idname = "SCENE_PT_umaaddonpanel3"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context: bpy.types.Context):
        layout = self.layout
        scene_props = context.scene.uma_scene
        obj_props = getattr(context.active_object, "uma_object", None)
        
        layout.label(text="Physics", icon="PHYSICS")
        row = layout.row(align=True)
        # if obj_props and :
        row.prop(context.scene.damped_track, "ear_enable", toggle=True, text="Ear")
        row.prop(context.scene.damped_track, "bust_enable", toggle=True, text="Bust")
        row.prop(context.scene.damped_track, "tail_enable", toggle=True, text="Tail", text_ctxt="UMA")

        row = layout.row()
        row.alignment = 'LEFT' 
        if scene_props.is_uma_acton:
            row.operator(UmaActionMode.bl_idname, icon="ANIM", emboss=False)
            cat = scene_props.action_category
            if cat == "tail":
                row = layout.row(align=True)
                row.prop(scene_props, "action_category", text_ctxt="UMA")
            elif cat == "ear":
                row = layout.row(align=True)
                row.prop(scene_props, "action_category")
                row.prop(scene_props, "level1")
                if scene_props.level2 != "None":
                    row.prop(scene_props, "level2")
                    if scene_props.level3 != "None":
                        row.prop(scene_props, "level3")

            def selected_action():
                count = len(scene_props.filtered_actions)
                if not count:
                    return None
                index = min(max(scene_props.action_index, 0), count - 1)
                return scene_props.filtered_actions[index]

            current = selected_action()
            fav_icon = 'FUND' if (current is not None and current.is_favorite) else 'HEART'
            if not scene_props.action_list_filled:
                request_action_list()
            row = layout.row()
            col = row.column(align=True)
            box = col.box()
            box_row = box.row()
            if cat == 'ear':
                box_row.operator(ApplyKeyAction.bl_idname)
            elif cat == 'tail':
                box_row.operator(ApplyAction.bl_idname)
            box_row.enabled = bool(scene_props.filtered_actions)
            col.template_list(
                "UMA_UL_Action", "", 
                scene_props, "filtered_actions", 
                scene_props, "action_index", 
                type=compat.TEMPLATE_LIST_GRID, 
                columns=4, rows=14
            )
            hint = action_list_hint(scene_props)
            if hint:
                col.label(text=hint, icon='INFO')
            heart_row = box_row.row()
            heart_row.enabled = bool(scene_props.filtered_actions)
            heart_row.operator(ToggleFavorite.bl_idname, text="", icon=fav_icon)
        else:
            row.operator(AnyActionMode.bl_idname, icon="ANIM", emboss=False)
            row = layout.row(align=True)
            row.prop(scene_props, 'action_source', text='', icon='ARMATURE_DATA', translate=False)
            row.label(icon='FORWARD')
            row.prop(scene_props, 'action_target', text='', icon='ARMATURE_DATA', translate=False)

            row = layout.row()
            left = row.column(align=True)
            box = left.box()
            box_row = box.row()

            # 编辑模式切换
            box_row.operator(SelectEditType.bl_idname, text='Map', icon='PRESET', emboss=True, depress=scene_props.editing_type==0).selected_type = 0
            box_row.operator(SelectEditType.bl_idname, text='Rot', icon='CON_ROTLIKE', emboss=True, depress=scene_props.editing_type==1).selected_type = 1
            box_row.operator(SelectEditType.bl_idname, text='Pos', icon='CON_LOCLIKE', emboss=True, depress=scene_props.editing_type==2).selected_type = 2
            box_row.separator()
            if scene_props.editing_type==2:
                box_row.operator(BonePositionToZero.bl_idname)
            box_row.operator(Umapping.bl_idname, icon_value=get_image_id("umapping"), text='')

            # 映射列表
            if scene_props.action_target:
                arm = scene_props.action_target.data.uma_armature
                left.template_list(
                    'UMA_UL_Mappings', '', 
                    arm, 'mappings', 
                    arm, 'active_mapping',
                    rows=14
                )
            else:
                left.template_list(
                    'UMA_UL_Mappings', '', 
                    scene_props, 'dummy_coll', 
                    scene_props, 'dummy_idx',
                    rows=14
                )

            row = layout.row()
            pre_icon = 'HIDE_OFF' if scene_props.preview else 'HIDE_ON'
            row.operator(TogglePreview.bl_idname, icon=pre_icon, depress=scene_props.preview)
            row.operator(BakeAnm.bl_idname, icon='NLA')

@reg_order(2)
class ControllerPanel(BasePanel, bpy.types.Panel):
    bl_label = "Controller"
    bl_idname = "SCENE_PT_umaaddonpanel4"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context: bpy.types.Context):
        layout = self.layout
        obj_props = getattr(context.active_object, "uma_object", False)
        layout.operator(MMRRig.bl_idname, icon_value=get_image_id("ctrl"))
        if RigifyChains is not None:
            layout.operator(RigifyChains.bl_idname, icon='MOD_ARMATURE')
            if RigifyChainRules is not None:
                layout.operator(RigifyChainRules.bl_idname, icon='PRESET')
        if obj_props:
            layout.operator(ToggleTwistConstraints.bl_idname, text="Auto Twist", depress=obj_props.auto_twist_bones)
        else:
            layout.operator(ToggleTwistConstraints.bl_idname, text="Auto Twist")
        layout.operator(GenerateIK.bl_idname, icon='BONE_DATA')
        layout.operator(BakeFKtoIK.bl_idname, icon='SNAP_ON')
        if SkirtMasterPlain is not None:
            # The skirt master without rigify, for the rigs that keep their skirt family plain - the chain
            # path below needs rigify bones the damped-track users deliberately do not have. The hinge count is
            # a scene setting drawn beside the button, because it is geometry: changing it means reshaping the
            # panels before anything is wired.
            row = layout.row(align=True)
            row.operator(SkirtMasterPlain.bl_idname, icon='CON_TRACKTO')
            # `ControllerPanel.draw` has no `scene_props` local of its own - it reads `obj_props` - so this
            # panel resolves the scene group here rather than borrowing a name that is not in scope
            row.prop(getattr(context.scene, "uma_scene", None), "skirt_links", text="links")
            # the shape of the curl: one weight at the top of a chain and one step per link below it. Both live on
            # the master bone, so they exist only once the operator has run - the row says so until then.
            shape = layout.row(align=True)
            master_pose = _uma_skirt_master(context)
            if master_pose is None:
                shape.label(text="top / step: run the skirt master first")
            else:
                shape.prop(master_pose, '["%s"]' % SkirtMasterPlainModule.TOP_PROP, text="top")
                shape.prop(master_pose, '["%s"]' % SkirtMasterPlainModule.STEP_PROP, text="step")
        if CollapseRig is not None:
            layout.operator(CollapseRig.bl_idname, icon='ARMATURE_DATA')


def _uma_root_of(context):
    """The character this panel acts on: the top of the parent chain of anything selected.

    This borrows the robust resolution the shader-control panel uses (`operators/UmaShaderControl.py`,
    `root_object` and `panel_character`): mmd_tools imports a model as a root empty with the armature and the
    meshes under it, so selecting *any* of those has to resolve to the same character. Keying off the active
    object alone is what made the Morphs panel say "select a uma" while the user had her mesh selected - Blender
    keeps an active object after a deselect, and an active object is not necessarily a selected one.
    """

    def top_of(obj):
        top = obj
        seen = set()
        while top is not None and top.parent is not None and top.name not in seen:
            seen.add(top.name)
            top = top.parent
        return top

    selected = [obj for obj in getattr(context, "selected_objects", []) if obj is not None]
    view_layer = getattr(context, "view_layer", None)
    active = getattr(getattr(view_layer, "objects", None), "active", None)
    if active is None:
        active = getattr(context, "active_object", None)
    ordered = ([active] if active is not None and active not in selected else []) + selected
    for obj in ordered:
        root = top_of(obj)
        if _is_uma_root(root):
            return root
    roots = [obj for obj in context.scene.objects if _is_uma_root(obj)]
    return roots[0] if len(roots) == 1 else None


def _is_uma_root(obj):
    """Whether an object can stand for a character: an mmd root empty, or anything shape keys hang under."""
    if obj is None:
        return False
    if getattr(obj, "mmd_type", "") == "ROOT" or getattr(obj, "mmd_root", None) is not None:
        return True
    return any(child.type == "MESH" and getattr(child.data, "shape_keys", None) is not None
               for child in obj.children_recursive)


def _uma_skirt_master(context):
    """The skirt master bone of the character this panel is looking at, or None - it exists only after the build."""
    if SkirtMasterPlainModule is None:
        return None
    root = _uma_root_of(context)
    candidates = ([root] if root is not None else []) + (list(root.children_recursive) if root is not None else [])
    for obj in candidates:
        if obj is not None and obj.type == "ARMATURE":
            bone = obj.pose.bones.get(SkirtMasterPlainModule.NUMBERS.SKIRT_MASTER_NAME)
            if bone is not None:
                return bone
    return None


def _morph_label(name, family=None):
    """The label a morph row shows: the friendly spelling where one is known, else the key's own name.

    Inside a family tab the family prefix is redundant - every row there begins with it - so it is stripped; the All
    tab lists the families side by side and keeps it, because that is what tells them apart.

    The friendly spelling comes from a dict rather than a scan of `MORPH_LABELS`: this runs once per key per redraw
    (205 of them on 1001) and the scan measured at the whole cost of the search box.
    """
    label = MORPH_LABEL_BY_NAME.get(name, name)
    if family and family != "All" and label.startswith(family + "_"):
        label = label[len(family) + 1:]
    return label


#: Friendly labels for the deploy keys, whose raw names carry the exporter's spelling rather than what they do. Matched
#: against every spelling a naming scheme may have written.
MORPH_LABELS = (
    (("Cheek_Blush", "Blush"), "Blush"),
    (("Manga_Spin_L", "@_@_L"), "@_@ left"), (("Manga_Spin_R", "@_@_R"), "@_@ right"),
    (("Manga_Star_L", "✦_✦_L"), "✦_✦ left"), (("Manga_Star_R", "✦_✦_R"), "✦_✦ right"),
    (("Manga_Shut_L", ">_<_L"), ">_< left"), (("Manga_Shut_R", ">_<_R"), ">_< right"),
    (("Manga_Wide_L", "o_o_L"), "o_o left"), (("Manga_Wide_R", "o_o_R"), "o_o right"),
    (("Tear_Static_L", "Tear_L"), "Static tears left"), (("Tear_Static_R", "Tear_R"), "Static tears right"),
)

#: The same table, keyed by spelling: the panel asks this once per key per redraw.
MORPH_LABEL_BY_NAME = {spelling: label for spellings, label in MORPH_LABELS for spelling in spellings}


@reg_order(4)
class MorphPanel(BasePanel, bpy.types.Panel):
    """The character's morphs, one family at a time, and the two clocks that drive the animated decals.

    A shaded character carries around two hundred morph keys across a handful of families, so the panel lists one
    family at a time behind a dropdown: the family is the text before a morph's first underscore (`Brow_WaraiA_R` is a
    Brow morph), which holds across all three naming schemes. The animated parts are not shape keys - the @_@ turn and
    the tear sheets are texture motion in the material, driven by properties on the root empty
    (`operators/MorphDrivers.py`) - so their clocks stay beside the keys.
    """

    bl_label = "Morphs"
    bl_idname = "SCENE_PT_umaaddonpanel_morphs"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context: bpy.types.Context):
        layout = self.layout
        root = _uma_root_of(context)
        if root is None:
            layout.label(text="Select a uma to see its morphs", icon='INFO')
            return
        scene_props = getattr(context.scene, "uma_scene", None)

        # The rows below need the deploy keys and the two clocks, and **nothing drew the operator that
        # makes them**: `uma.build_morph_drivers` was reachable only from F3, while this panel's own error
        # text said "run Set Up Advanced Morphs". The button now lives where the rows are.
        layout.operator("uma.build_morph_drivers", icon='SHAPEKEY_DATA')

        box = layout.box()
        box.label(text="Animated decals", icon='PLAY')
        for prop, label in (("Spin_Speed", "Spin of @_@ (turns/s)"),
                            ("Spin", "Spin offset (turns)"),
                            ("Tear_Scroll", "Tear sheet (frames/s)")):
            if prop in root:
                box.prop(root, '["%s"]' % prop, text=label)
            else:
                box.label(text="%s: run Set Up Advanced Morphs" % label, icon='ERROR')

        _root, meshes = MorphFamilies.character(context)
        if not meshes:
            layout.box().label(text="No morphs on this model", icon='INFO')
            return
        families = list(MorphFamilies.groups(meshes))
        if scene_props is None or not families:
            layout.box().label(text="No morphs on this model", icon='INFO')
            return

        box = layout.box()
        box.label(text="Morphs", icon='SHAPEKEY_DATA')
        box.prop(scene_props, "morph_family")
        chosen = scene_props.morph_family
        if chosen not in families and chosen != "All":
            # the dropdown remembers a family from the previous character; fall back to All rather than drawing nothing
            chosen = "All"
        box.prop(scene_props, "morph_search", icon='VIEWZOOM')
        box.prop(scene_props, "morph_keyframed_only")
        query = (getattr(scene_props, "morph_search", "") or "").strip().lower()
        only_keyframed = bool(getattr(scene_props, "morph_keyframed_only", False))
        # Only read when the switch is on: building the set of animated morphs is real work (89 us over 205 keys) and
        # the common case is a panel with the box clear.
        animated = MorphFamilies.keyframed(meshes) if only_keyframed else {}
        listed = [(family, entries) for family, entries in MorphFamilies.groups(meshes).items()
                  if chosen == "All" or family == chosen]
        total = 0
        for family, entries in listed:
            visible = []
            for mesh, block in entries:
                if only_keyframed and block.name not in animated.get(mesh, ()):
                    continue
                # The prefix is redundant only *inside* a family tab: `All` lists the families side by side, and there
                # it is what tells them apart.
                label = _morph_label(block.name, None if chosen == "All" else family)
                if query:
                    # Both spellings are searched - the row shows one, the other is what an export may have written -
                    # and the common case (a key with no friendly spelling) costs one `lower()` rather than two.
                    hay = block.name.lower()
                    if label != block.name:
                        hay = "%s %s" % (hay, label.lower())
                    if query not in hay:
                        continue
                visible.append((block, label))
            if chosen == "All" and visible:
                box.label(text=family)
            column = box.column(align=True)
            for block, label in visible:
                column.prop(block, "value", text=label, slider=True)
                total += 1
        if not total:
            if query and only_keyframed:
                box.label(text="No keyframed morph here matches %r" % scene_props.morph_search, icon='INFO')
            elif query:
                box.label(text="No morph here matches %r" % scene_props.morph_search, icon='INFO')
            elif only_keyframed:
                box.label(text="No morph on this character is keyframed or driven", icon='INFO')
            else:
                box.label(text="This family has no morphs", icon='INFO')

def _show_work_in_progress(context=None):
    """The preferences' switch for rows that are not ready for users - off unless someone turns it on.

    Hidden rather than deleted: the operators stay registered, so a developer still reaches them from the search menu,
    and the row comes back with one checkbox. Guarded, because a panel has to draw even if the preferences are not
    where they should be.
    """
    try:
        preferences = (context or bpy.context).preferences.addons[__addon_name__].preferences
    except (AttributeError, KeyError, TypeError):
        return False
    return bool(getattr(preferences, "debug", False))


def _draw_shading_switches(layout, scene_props, context=None):
    """The scene's look switches, drawn under the shader chooser rather than at the bottom of the panel.

    They are scene settings for the shading run, not per-shader values, so they stay plain rows rather than moving
    into `UmaShaderControl`'s own block; the panel hands this function to that draw.

    `context` is passed by that draw and defaults to `bpy.context` here, because the face-rig row below needs it to ask
    how many controls a character has, and a row that reads the name without it raises `NameError` on every redraw -
    which `Tools/verify_face_rig.py`'s panel smoke test catches.

    **One row is deliberately not here.** The face rig is work in progress, so it is drawn only when this add-on's
    preferences say to show such rows.

    "Contain the outline" stays, and it is load-bearing: it is what points the shell at the scene camera, writes the
    model's own per-vertex width and gives the shell its material (`Umashader.contain_outline`). Off is a usable
    state - a shell that keeps whatever the library's group was set to - not a broken one, so it is a switch a user
    can mean.
    """
    context = context or bpy.context
    layout.prop(scene_props, "fix_outlines")
    layout.prop(scene_props, "shader_control")
    layout.prop(scene_props, "advanced_morphs", text="Advanced morphs setup")
    layout.prop(scene_props, "share_identical_materials", text="Share identical materials")
    # Only meaningful under the row above, so it is drawn indented beneath it rather than as a sibling choice.
    indented = layout.column(align=True)
    indented.active = bool(getattr(scene_props, "share_identical_materials", False))
    indented.prop(scene_props, "share_blended_materials")
    row = layout.row(align=True)
    row.prop(scene_props, "face_normals")
    if face_normals_module is not None:
        row.operator(FaceNormalsApply.bl_idname, text="", icon='DRIVER')
        # The copy is what decides face shading and it lives in a hidden collection, which was the user's
        # complaint ("it's hard to access the static face copy... it should be easier to access, since it can be
        # a source of many issues"). One click here, instead of hunting for a monitor icon in the Outliner.
        row.operator(FaceNormalsReveal.bl_idname, text="", icon='HIDE_OFF')
        row.operator(FaceNormalsRemove.bl_idname, text="", icon='TRASH')
    # --- the face rig: control bones that drive the model's own facial morphs (operators/FaceRig.py). One row with
    # its own count, because "how many controls and drivers does she have" is what a user asks before touching a rig
    # they did not make. Work in progress, so it is behind the preferences' switch for such rows - the operators stay
    # registered either way, which is how it is still reachable from the search menu.
    if face_rig_module is not None and _show_work_in_progress(context):
        box = layout.row(align=True)
        box.label(text="Face rig", icon='OUTLINER_OB_ARMATURE')
        controls, drivers = face_rig_status(context) if face_rig_status is not None else (0, 0)
        if controls:
            box.label(text="%d control(s), %d driver(s)" % (controls, drivers))
        box.operator(FaceRigBuild.bl_idname, text="", icon='ARMATURE_DATA')
        box.operator(FaceRigRemove.bl_idname, text="", icon='TRASH')
    # a joke row that stays, and is one-way: Blender has no latching property, so the row itself is the latch - while
    # it is off it is a checkbox, and once it is on there is nothing to click.
    if scene_props.pregnancy_toggle:
        layout.row(align=True).label(text="You have to take responibility", icon='CHECKMARK')
    else:
        layout.prop(scene_props, "pregnancy_toggle") # DO NOT REMOVE


@reg_order(3)
class ShadingLookPanel(BasePanel, bpy.types.Panel):
    """One place to set the look of every uma in the scene, with per-character overrides.

    Open by default, unlike the panels above: the values live on objects as custom properties, and Blender's own
    Custom Properties list can neither be grouped nor ordered to match the shader (measured - the only handle,
    `IDPropertyUIManager`, carries `as_dict/clear/update/update_from` and nothing else, and the list is sorted,
    which is why the user's properties never appeared in the shader's order there). This panel is where both the
    order and the grouping come from, so it should be the first thing a user sees rather than something to find.
    """
    bl_label = "Shading - All Umas"
    bl_idname = "SCENE_PT_umaaddonpanel5"

    def draw(self, context: bpy.types.Context):
        layout = self.layout
        scene_props = context.scene.uma_scene
        # Shading and the outline shell are two operators (2.39): the shell is geometry - a displaced, flipped copy of
        # the mesh - and the shading is its materials, so either can be used alone. Until this split the only way to get
        # just the shading was to disable or delete the outlines, and every outline defect landed inside the operator
        # that shades (docs/REMAINING_WORK.md section 12). `Shading + Outlines` is the one-click path; its order is
        # forced, because the cutout samples the *shaded* material's base map to find the character's own cut holes.
        row = layout.row(align=True)
        row.operator(ApplyShader.bl_idname, icon="SHADING_RENDERED")
        row.operator(ApplyOutlines.bl_idname, icon="MOD_SOLIDIFY")
        layout.operator(ApplyShadingWithOutlines.bl_idname, icon="SHADERFX")
        if model_info_draw is not None:
            model_info_draw(layout, context)
        # The shell as an image: a named AOV on every shell material, dithered, and a compositor switch between the
        # beauty render and the line pass. It is here because the alternative is rebuilding that graph by hand in
        # every test file, which is what the comparison work kept doing.
        aov = getattr(bpy.ops.uma, "setup_outline_aov", None)
        if aov is not None:
            layout.operator("uma.setup_outline_aov", icon="NODE_COMPOSITING")
        # Next to the button that builds it, because it is the shell's own switch: viewport only, renders unaffected.
        layout.prop(scene_props, "outline_in_viewport")
        # Say out loud when a model cannot use the outline normals rather than leaving a row off the modifier: the switch
        # is only added to the copy when the mesh carries the fourth spare UV, and a panel that silently shows one row
        # fewer reads as "the feature was not updated", not as "this file has no set" (reported exactly that way).
        absent = [obj.name for obj in context.selected_objects
                  if obj.type == 'MESH'
                  and (outline_switches_of(obj) or set())
                  and OUTLINE_SWITCH not in (outline_switches_of(obj) or set())]
        if absent:
            box = layout.box()
            box.alert = True
            box.label(text="No outline normal set on this model", icon='INFO')
            box.label(text="the shell keeps the mesh's own normals; re-export with")
            box.label(text="the outline normal set on: Model tab, or --outline-normals")
        if draw_shading_control is None:
            # Without the module there is no chooser and no value table, but the switches are still this panel's:
            # draw them rather than returning past them (that early `return` was the user's own edit and it cost the
            # three rows below it whenever the file was missing).
            layout.label(text="UmaShaderControl.py is missing", icon='ERROR')
            _draw_shading_switches(layout, scene_props)
            return
        # The switches go *inside* that draw, directly under the shader chooser - see its `switches` argument.
        draw_shading_control(layout, context, switches=lambda lay: _draw_shading_switches(lay, scene_props))


# --- the mini face selector, as data rather than as settings ------------------------------------------------
#
# `addfaceselector` puts a `MiniUma Face Selector` group in each face material and sets its `Type` there, so the
# value that says what a part is lives in the material's own node tree - in the file, next to the geometry it
# describes, and readable without this add-on. These panels are a drawer over whatever that group exposes rather
# than a row per setting: a socket added to the group shows up here with no code, and the panel cannot drift out of
# step with the value it draws because the value is the thing it drew.


def _mini_selector_nodes(material):
    """The face-selector group nodes in a material, or nothing when it carries none."""
    if material is None or material.node_tree is None:
        return []
    return [node for node in material.node_tree.nodes
            if node.type == 'GROUP' and node.node_tree is not None
            and node.node_tree.name.startswith(FIXMINI_SELECTOR_GROUP)]


def _draw_mini_selector(layout, material):
    """One row per unlinked input of the selector: what the classifier reads from the material, not from the UVs."""
    for node in _mini_selector_nodes(material):
        column = layout.column(align=True)
        for socket in node.inputs:
            if socket.is_linked or not hasattr(socket, "default_value"):
                continue
            column.prop(socket, "default_value", text=socket.name, translate=False)


class UMA_PT_mini_face_material(bpy.types.Panel):
    bl_label = "Mini Uma Face"
    bl_idname = "UMA_PT_mini_face_material"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"

    @classmethod
    def poll(cls, context):
        return bool(_mini_selector_nodes(getattr(context, "material", None)))

    def draw(self, context):
        _draw_mini_selector(self.layout, context.material)


class UMA_PT_mini_face_data(bpy.types.Panel):
    """The same rows in the object's own tab, one box per face material, for a part whose materials are not in view."""

    bl_label = "Mini Uma Face"
    bl_idname = "UMA_PT_mini_face_data"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "data"

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and obj.type == 'MESH' and any(
            _mini_selector_nodes(slot.material) for slot in obj.material_slots)

    def draw(self, context):
        layout = self.layout
        for slot in context.object.material_slots:
            if not _mini_selector_nodes(slot.material):
                continue
            box = layout.box()
            box.label(text=slot.material.name, icon='MATERIAL')
            _draw_mini_selector(box, slot.material)


class UMA_PT_mini_outline_modifier(bpy.types.Panel):
    """The chibi outline's colour, on the object that wears one.

    The shell's material is shared by every part of every model, so this edits the line's colour everywhere at once;
    it is here rather than in the library because the value a user wants to change while looking at a chibi is this
    one, not the material's socket list.
    """

    bl_label = "Mini Outline Color"
    bl_idname = "UMA_PT_mini_outline_modifier"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "modifier"

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and obj.type == 'MESH' and FIXMINI_OUTLINE_MODIFIER in obj.modifiers

    def draw(self, context):
        layout = self.layout
        material = bpy.data.materials.get(FIXMINI_OUTLINE_MATERIAL)
        if material is None or material.node_tree is None:
            layout.label(text="Outline material not found", icon='ERROR')
            return
        emission = next((node for node in material.node_tree.nodes if node.type == 'EMISSION'), None)
        if emission is not None:
            layout.prop(emission.inputs['Color'], "default_value", text="Color")
        layout.prop(material, "diffuse_color", text="Solid View Color")
