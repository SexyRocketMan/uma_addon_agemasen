import bpy
import os
from bpy.props import CollectionProperty, PointerProperty

from .config import __addon_name__
from .i18n.dictionary import dictionary
from ...common.class_loader import auto_load
from ...common.class_loader.auto_load import add_properties, remove_properties
from ...common.i18n.dictionary import common_dictionary
from ...common.i18n.i18n import load_dictionary

from .panels.Menus import View3dObject_menu, View3dEdit_menu, View3dPose_menu, Outliner_menu
from .operators.Physics import DampedTrackProperties
from .operators.Properties import UmaScene, UmaObject, UmaArmature
from .operators.RigOptions import BoneOptions, RigOptions, WeightBoneParentItem
from .image.ImageManager import load_image, clear_image

bl_info = {
    "name": "UMA Addon",
    "blender": (4, 2, 0),
    "tracker_url": "https://www.bilibili.com/opus/1101994702993883141",
}

# Marker for the Agemasen edition of this addon (the fork that goes with
# https://github.com/SexyRocketMan/UmaViewer-PMX-Export-Patch). Bump it whenever the fork's changes land,
# so the build Blender actually loaded can be identified.
AGEMASEN_EDITION = "agemasen edition (one-control shading, face normals for morphs)"

_addon_properties = {
    bpy.types.Scene: {
        "damped_track": PointerProperty(type=DampedTrackProperties),
        "uma_scene": PointerProperty(type=UmaScene),
    },
    bpy.types.Object: {
        "uma_object": PointerProperty(type=UmaObject),
        # The controller generator's settings, under our own names: MMR claims `object.mmr` itself, and two add-ons
        # may not claim the same property on a Blender type, so the two can be installed side by side.
        "uma_mmr": PointerProperty(type=RigOptions),
        "uma_weight_bone_parent_fix": CollectionProperty(type=WeightBoneParentItem),
    },
    bpy.types.PoseBone: {
        # MMR's per-bone group, which the controller step reads for its constraint switches.
        "uma_bone": PointerProperty(type=BoneOptions),
    },
    bpy.types.Armature: {
        "uma_armature": PointerProperty(type=UmaArmature, override={'LIBRARY_OVERRIDABLE'}),
    },
}

def fill_data_on_start():
    prefs = bpy.context.preferences.addons[__addon_name__].preferences

    # the action library: one reader, in Properties, because the panel needs the same fill when this timer has not
    # run (a fresh profile, a background session, or a user who pressed Clear Data - all measured)
    from .operators.Properties import fill_all_actions
    fill_all_actions(prefs)

def register():
    # Register classes
    auto_load.init()
    auto_load.register()
    add_properties(_addon_properties)

    # Internationalization
    load_dictionary(dictionary)
    bpy.app.translations.register(__addon_name__, common_dictionary)

    bpy.types.VIEW3D_MT_object_context_menu.append(View3dObject_menu)
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.append(View3dEdit_menu)
    bpy.types.VIEW3D_MT_pose_context_menu.append(View3dPose_menu)
    bpy.types.OUTLINER_MT_object.append(Outliner_menu)

    bpy.app.timers.register(fill_data_on_start, first_interval=0.1)
    load_image()
    print("{} is installed.".format(__addon_name__))
    # Say which build this is: the Agemasen fork gets installed through several paths (an extension, a
    # scratch extension root, a legacy addons folder), and "which one is Blender running" is otherwise
    # impossible to answer from inside Blender. The **version** is in here because "did my changes reach the copy
    # Blender is running" is the first question of every bug report: a running Blender keeps the old module in
    # `sys.modules`, so enabling the add-on again is not enough and the version printed here is the one that is
    # actually loaded. The shader half has its own marker in the same spirit - `UmaShaderControl.TAG`, shown in the
    # Shading panel and in every hook-up report (`look-5` is the 2.26 line).
    print("{} {} {} loaded from {}".format(
        __addon_name__, _manifest_version(), AGEMASEN_EDITION,
        os.path.dirname(os.path.abspath(__file__))))


def _manifest_version():
    """The extension's own `version`, read from `blender_manifest.toml`; `"?"` when there is no manifest.

    Deliberately a two-line parse rather than `tomllib`: this file has to import on every install shape, including a
    legacy `scripts/addons` folder that has no manifest beside it, and a banner must never be the thing that fails.
    """
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    try:
        with open(os.path.join(root, "blender_manifest.toml"), encoding="utf-8") as handle:
            for line in handle:
                if line.strip().startswith("version"):
                    return line.split("=", 1)[1].strip().strip('"\'')
    except (OSError, IndexError):
        pass
    return "?"

def unregister():
    bpy.types.VIEW3D_MT_object_context_menu.remove(View3dObject_menu)
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.remove(View3dEdit_menu)
    bpy.types.VIEW3D_MT_pose_context_menu.remove(View3dPose_menu)
    bpy.types.OUTLINER_MT_object.remove(Outliner_menu)

    clear_image()

    # Internationalization
    bpy.app.translations.unregister(__addon_name__)
    # unRegister classes
    auto_load.unregister()
    remove_properties(_addon_properties)

    print("{} is uninstalled.".format(__addon_name__))
