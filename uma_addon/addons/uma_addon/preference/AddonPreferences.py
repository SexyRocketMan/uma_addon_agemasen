import bpy
import os
from bpy.props import StringProperty, IntProperty, BoolProperty, CollectionProperty
from bpy.types import AddonPreferences
from ..config import __addon_name__
from ..operators.Properties import EarTargets, AllActions
from ..utils.Config_handling import get_config_parameter, set_config_parameter, get_panel_name
from ..panels.AddonPanels import (ModelProcessPanel, ControllerPanel, PhysicsandActionsPanel,
                                  ShadingLookPanel)

# The uninstall button. Blender draws one in this list only for a *legacy* add-on
# (`bl_pkg/bl_extension_ui.py:242-247`) - an extension package's own uninstall lives in the Get Extensions page's
# dropdown - so a user who installed this as an extension finds none here, which is the report this answers.
# Imported in a guard: a panel must still draw if this module is somehow missing.
try:
    from ..operators.AddonUninstall import UninstallAddon, install_info, describe
except ImportError:                                                        # pragma: no cover - defensive
    UninstallAddon = None
    install_info = None
    describe = None

#: Every panel whose sidebar category the `panel_name` preference rewrites. The list has to be complete: a panel
#: missing from it keeps the old category until Blender restarts, which is how "Shading - All Umas" was left
#: behind in a renamed sidebar (found by the feature inventory, fixed here - it is a top-level panel, so unlike a
#: child panel its category is its own).
UI_PANELS = [ModelProcessPanel, ControllerPanel, PhysicsandActionsPanel, ShadingLookPanel]

#: The third-party shaders this add-on ships: whose work it is, under which terms, and where to find the author.
#: `THIRD_PARTY.md` carries the whole table including the vendored rig; this is the part a user is looking at when they
#: open the add-on's info, because three of the shaders are somebody else's work and nothing in the Shading panel says
#: so. RatingShader is listed as modified because it is: CC BY-SA 4.0 requires an adaptation to say that it is one.
SHIPPED_SHADERS = (
    ("Looper (Umashaders 0.2.6)", "LooperHonstropy", "GPL-3.0", "https://x.com/honstropy"),
    ("Spork's shader", "HoldsUpSpork", "CC BY-SA 4.0", "https://x.com/HoldsUpSpork3D"),
    ("RatingShader 1.2.0 (modified)", "rating:sensitive", "CC BY-SA 4.0", "https://x.com/rs_lewd"),
)


def draw_shader_credits(layout):
    """Whose shaders these are, under which terms, and the one that ships modified."""
    box = layout.box()
    box.label(text="Shaders shipped with this add-on", icon='SHADERFX')
    for label, author, licence, link in SHIPPED_SHADERS:
        row = box.row(align=True)
        row.label(text="%s - %s" % (label, author))
        row.label(text=licence)
        row.operator("wm.url_open", text="open", icon='URL').url = link
    box.label(text="RatingShader ships modified: the author's library with their scene removed.")
    box.label(text="THIRD_PARTY.md carries the whole table, and every modification.")


class AddonPreferences(AddonPreferences):
    # this must match the add-on name (the folder name of the unzipped file)
    bl_idname = __addon_name__

    # https://docs.blender.org/api/current/bpy.props.html
    # The name can't be dynamically translated during blender programming running as they are defined
    # when the class is registered, i.e. we need to restart blender for the property name to be correctly translated.

    def update_panel_name(self, context):
        try:
            for c in UI_PANELS:
                bpy.utils.unregister_class(c)
                c.bl_category = self.panel_name
        except:
            pass

        set_config_parameter("Addon Settings", "panel_name", self.panel_name)

        for c in UI_PANELS:
            bpy.utils.register_class(c)

    panel_name: StringProperty(name="", default=get_panel_name(), update=update_panel_name)
    #: Draws the rows that are not ready for users - the face rig today. Off by default. The operators behind those rows
    #: stay registered either way, so this is a hint to the panel rather than a capability.
    debug: BoolProperty(
        name="Show work-in-progress rows",
        default=False,
        description="Draw controls that are still being built, the face rig among them. The operators stay reachable "
                    "from the search menu whether this is on or not")
    ear_targets: CollectionProperty(type=EarTargets)
    all_actions: CollectionProperty(type=AllActions)

    def draw(self, context: bpy.types.Context):
        """绘制偏好设置界面"""
        layout = self.layout

        layout.prop(self, "panel_name")
        layout.prop(self, "debug")

        row = layout.row()
        row.operator(RefreshData.bl_idname, icon="FILE_REFRESH")
        row.operator(ClearData.bl_idname, icon="TRASH")

        # Which copy is running, and how to get rid of it. The path is worth showing for the same reason
        # `__init__.py` prints it at load: this add-on gets installed through several paths, and "which one is
        # Blender using" is otherwise unanswerable from inside Blender. Guarded, because a panel that raises is
        # truncated by Blender and takes the rest of this box with it.
        box = layout.box()
        try:
            info = install_info(context) if install_info is not None else None
        except Exception as exc:                                            # noqa: BLE001 - report, never raise
            box.label(text="Install information failed: %s" % exc, icon='ERROR')
            info = None
        if info is not None:
            box.label(text="Running from:", icon='INFO')
            box.label(text=info["path"] or "folder not found", translate=False)
            box.label(text="Installed as %s" % describe(info), translate=False)
            if info["is_git"]:
                box.label(text="This folder is a git checkout - check it in before uninstalling", icon='INFO')
            if info["others"]:
                box.label(text="%d other copy/copies of this add-on are installed" % len(info["others"]),
                          icon='ERROR')
        if UninstallAddon is not None:
            box.operator(UninstallAddon.bl_idname, icon="TRASH")
        else:
            box.label(text="AddonUninstall.py is missing - uninstall from Preferences instead", icon='ERROR')

        # Whose shaders ship inside this add-on. Here rather than in the Shading panel: it is not a setting, and that
        # panel is the most expensive draw in the add-on.
        try:
            draw_shader_credits(layout)
        except Exception as exc:                                            # noqa: BLE001 - report, never raise
            layout.label(text="Shader credits failed: %s" % exc, icon='ERROR')

class RefreshData(bpy.types.Operator):
    """Refresh addon data"""
    bl_idname = "uma.refresh_data"
    bl_label = "Refresh Data"
    bl_options = {'REGISTER'}

    def execute(self, context):

        prefs = context.preferences.addons[__addon_name__].preferences
        prefs.debug = False   

        # 刷新时保存收藏和昵称
        # 记录当前已经收藏的名字
        # favorites = {item.name for item in prop if item.is_favorite}
        # prop.clear()
        # for n in action_names:
        #     item = prop.add()
        #     item.name = n
        #     if n in favorites:
        #         item.is_favorite = True

        self.report({'INFO'}, "Refresh addon data successfully")
        return {'FINISHED'}

class ClearData(bpy.types.Operator):
    """Clear addon data"""
    bl_idname = "uma.clear_data"
    bl_label = "Clear Data"
    bl_options = {'REGISTER'}

    def execute(self, context):

        prefs = context.preferences.addons[__addon_name__].preferences
        prefs.panel_name = "UMA"
        prefs.debug = False   
        if prefs.ear_targets:
            prefs.ear_targets.clear()
        if prefs.all_actions:
            prefs.all_actions.clear()     
        try:
            bpy.ops.wm.save_userpref()
        except Exception as e:
            self.report({'WARNING'}, str(e))
        scene_props = context.scene.uma_scene
        scene_props.filtered_actions.clear()
        scene_props.action_index = 0

        self.report({'INFO'}, "Clear addon data successfully")
        return {'FINISHED'}
