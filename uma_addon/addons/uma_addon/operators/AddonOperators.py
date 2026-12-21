import bpy
import mathutils
import math
import os
import bmesh
from mathutils import Vector
from mathutils import kdtree as mathutils_kdtree

from ..config import __addon_name__

from ..utils import naming
from ..utils import audit

from ..utils.Utils import assign_bone_to_collection
from ..utils import compat

class SetBoneCollections(bpy.types.Operator):
    '''Layer the umamusume skeleton'''
    bl_idname = "uma.set_bone_collections"
    bl_label = "Set Bone Collections"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        # 检查当前上下文是否有选中的对象，并且该对象是骨架类型
        return context.active_object and context.active_object.type == 'ARMATURE'

    def execute(self, context: bpy.types.Context):

        obj = context.active_object
        current_mode = obj.mode
        if current_mode == 'EDIT':
            bpy.ops.object.mode_set(mode='OBJECT')

        # 创建名为"Root"的骨骼集合
        bones_name = {"Position"}
        root_count = 0
        for n in bones_name:
            if assign_bone_to_collection(obj, n,'Root'):
                root_count += 1
        # 设置集合为不可见
        obj.data.collections.get('Root').is_visible = False

        # 创建名为"Body"的骨骼集合
        bones_name = {"Eye_L", "Eye_R", "Head", "Neck", "Chest", "Spine", "Waist", "UpBody_Ctrl", "Hip"}
        body_count = 0
        for n in bones_name:
            if assign_bone_to_collection(obj, n,'Body'):
                body_count += 1

        # 创建名为"Arm"的骨骼集合
        bones_name = {"Shoulder_L", "Shoulder_R", "Arm_L", "Arm_R", "ShoulderRoll_L", "ShoulderRoll_R", "ArmRoll_L", "ArmRoll_R", "Elbow_L", "Elbow_R", "Wrist_L", "Wrist_R", "Hand_Attach_L", "Hand_Attach_R"}
        arm_count = 0
        for n in bones_name:
            if assign_bone_to_collection(obj, n,'Arm'):
                arm_count += 1

        # 创建名为"Leg"的骨骼集合
        bones_name = {"Thigh_L", "Thigh_R", "Knee_L", "Knee_R", "Ankle_L", "Ankle_R", "Ankle_offset_L", "Ankle_offset_R", "Toe_L", "Toe_R", "Toe_offset_L", "Toe_offset_R"}
        leg_count = 0
        for n in bones_name:
            if assign_bone_to_collection(obj, n,'Leg'):
                leg_count += 1

        # 创建名为"Finger"的骨骼集合
        bones_name = {"Thumb_01_L", "Thumb_02_L", "Thumb_03_L", "Index_01_L", "Index_02_L", "Index_03_L", "Middle_01_L", "Middle_02_L", "Middle_03_L", "Ring_01_L", "Ring_02_L", "Ring_03_L", "Pinky_01_L", "Pinky_02_L", "Pinky_03_L", "Thumb_01_R", "Thumb_02_R", "Thumb_03_R", "Index_01_R", "Index_02_R", "Index_03_R", "Middle_01_R", "Middle_02_R", "Middle_03_R", "Ring_01_R", "Ring_02_R", "Ring_03_R", "Pinky_01_R", "Pinky_02_R", "Pinky_03_R"}
        finger_count = 0
        for n in bones_name:
            if assign_bone_to_collection(obj, n,'Finger'):
             finger_count += 1

        # 创建名为"Hair"的骨骼集合
        data = obj.data
        collection = data.collections.get("Hair")
        if not collection:
            collection = data.collections.new("Hair")
        # 设置集合为不可见
        collection.is_visible = False  
        # 查找所有名称中含"Tali"且不以"Handle"结尾的骨骼
        bones = [bone for bone in data.bones if "Hair" in bone.name and not bone.name.endswith("Handle")]
        hair_count = len(bones)
        for bone in bones:
            collection.assign(bone)

        # 创建名为"Tail"的骨骼集合
        collection = data.collections.get("Tail")
        if not collection:
            collection = data.collections.new("Tail")
        # 设置集合为不可见
        collection.is_visible = False  
        # 查找所有名称中含"Tali"且不以"Handle"结尾的骨骼
        bones = [bone for bone in data.bones if "Tail" in bone.name and not bone.name.endswith("Handle")]
        tail_count = len(bones)
        for bone in bones:
            collection.assign(bone)

        # 创建名为"Ear"的骨骼集合
        collection = data.collections.get("Ear")
        if not collection:
            collection = data.collections.new("Ear")
        # 设置集合为不可见
        collection.is_visible = False  
        # 查找所有名称中含"Ear"且不以"Handle"结尾和"Sp_"开头的骨骼
        bones = [bone for bone in data.bones if "Ear" in bone.name and not bone.name.endswith("Handle") and not bone.name.startswith("Sp_")]
        ear_count = len(bones)
        for bone in bones:
            collection.assign(bone)

        # 创建名为"Phys"的骨骼集合
        collection = data.collections.get("Phys")
        if not collection:
            collection = data.collections.new("Phys")
        # 设置集合为不可见
        collection.is_visible = False  
        # 查找所有名称中含"Sp_"且不以"Handle"结尾不以"Sp_He_Hair"和"Sp_Hi_Tail"和"Sp_He_Ear"开头的骨骼
        bones = [bone for bone in data.bones if "Sp_" in bone.name and not bone.name.endswith("Handle") and not bone.name.startswith("Sp_He_Hair") and not bone.name.startswith("Sp_Hi_Tail") and not bone.name.startswith("Sp_He_Ear")]
        phys_count = len(bones)
        for bone in bones:
            collection.assign(bone)

        # 创建名为"Handle"的骨骼集合
        collection = data.collections.get("Handle")
        if not collection:
            collection = data.collections.new("Handle")        
        # 设置集合为不可见
        collection.is_visible = False        
        # 查找所有名称以"Handle"结尾的骨骼
        bones = [bone for bone in data.bones if bone.name.endswith("Handle")]
        handle_count = len(bones)   
        # 所有匹配的骨骼，添加到集合
        for bone in bones:
             collection.assign(bone)
        
        # 创建名为"Face"的骨骼集合
        collection = data.collections.get("Face")
        if not collection:
            collection = data.collections.new("Face")        
        # 设置集合为不可见
        collection.is_visible = False        
        # 添加所有名称以"Eye"开头的骨骼，但排除Eye_L和Eye_R
        bones = [bone for bone in data.bones if bone.name.startswith("Eye") and bone.name not in {"Eye_L", "Eye_R"}]
        face_count = len(bones)   
        for bone in bones:
             collection.assign(bone)
        # 添加所有名称以"Mouth"开头的骨骼
        bones = [bone for bone in data.bones if bone.name.startswith("Mouth")]
        face_count += len(bones) 
        for bone in bones:
             collection.assign(bone)
        # 添加所有名称以"Cheek"开头的骨骼
        bones = [bone for bone in data.bones if bone.name.startswith("Cheek")]
        face_count += len(bones) 
        for bone in bones:
             collection.assign(bone)
        # 添加所有名称以"Tooth"开头的骨骼
        bones = [bone for bone in data.bones if bone.name.startswith("Tooth")]
        face_count += len(bones)
        for bone in bones:
             collection.assign(bone)
        # 添加所有名称以"Tongue"开头的骨骼
        bones = [bone for bone in data.bones if bone.name.startswith("Tongue")]
        face_count += len(bones)
        for bone in bones:
             collection.assign(bone)
        # 添加名称为Chin, Nose, M_Line00"的骨骼
        bones_name = {"Chin", "Nose", "M_Line00"}
        bones = [bone for bone in data.bones if bone.name in bones_name]
        face_count += len(bones)
        for bone in bones:
             collection.assign(bone)
        # 添加名称为M_Cheek, M_Eye, M_Mayu_L, M_Mayu_R, M_Mouth的骨骼
        bones_name = {"M_Cheek", "M_Eye", "M_Mayu_L", "M_Mayu_R", "M_Mouth"}
        bones = [bone for bone in data.bones if bone.name in bones_name]
        face_count += len(bones)        
        for bone in bones:
            collection.assign(bone)

        # 创建名为"Others"的骨骼集合
        collection = data.collections.get("Others")
        if not collection:
            collection = data.collections.new("Others")        
        # 设置集合为不可见
        collection.is_visible = False        
        # 添加名称为Wrist_L_Pole, Wrist_R_Pole, Wrist_L_Target, Wrist_R_Target的骨骼
        bones_name = {"Wrist_L_Pole", "Wrist_R_Pole", "Wrist_L_Target", "Wrist_R_Target"}
        bones = [bone for bone in data.bones if bone.name in bones_name]
        others_count = len(bones)
        for bone in bones:
             collection.assign(bone)
        # 添加所有名称以"Head"开头的骨骼，但排除Head
        bones = [bone for bone in data.bones if bone.name.startswith("Head") and bone.name != "Head" and bone.name != "Head_Handle"]
        others_count += len(bones)
        for bone in bones:
             collection.assign(bone)
        # 添加所有名称以"Sp_He_Ear"开头的骨骼
        bones = [bone for bone in data.bones if bone.name.startswith("Sp_He_Ear") and not bone.name.endswith("Handle")]
        others_count += len(bones)
        for bone in bones:
             collection.assign(bone)

        # 找出所有未被任何集合包含的骨骼
        bones = []
        for bone in data.bones:
            assigned = False
            for coll in data.collections:
                if bone.name in coll.bones:
                    assigned = True
                    break
            if not assigned:
                bones.append(bone.name)

        unassigned_count = len(bones)

        if unassigned_count != 0:
            # 创建名为"Unassigned"的骨骼集合
            collection = data.collections.get("Unassigned")
            if not collection:
                collection = data.collections.new("Unassigned")        
            # 移动未分层的骨骼
            for bone in bones:
                collection.assign(data.bones[bone])

        bpy.ops.armature.collection_remove_unused()

        if current_mode == 'EDIT':
            bpy.ops.object.mode_set(mode='EDIT')

        match root_count + handle_count + face_count + others_count + hair_count + ear_count + phys_count + unassigned_count:
            case 0:
                self.report({'INFO'}, "No bones are hidden; No bones are unassigned")
            case 1:
                match unassigned_count:
                    case 0:
                        self.report({'INFO'}, "1 bone is hidden; No bones are unassigned")
                    case 1:
                        self.report({'INFO'}, "1 bone is hidden and unassigned")
            case _:
                match unassigned_count:
                    case 0:
                        self.report({'INFO'}, f"{root_count + handle_count + face_count + others_count + hair_count + ear_count + phys_count + unassigned_count} bones are hidden")
                    case 1:
                        self.report({'INFO'}, f"{root_count + handle_count + face_count + others_count + hair_count + ear_count + phys_count + unassigned_count} bones are hidden; 1 bone is unassigned")
                    case _:
                        self.report({'INFO'}, f"{root_count + handle_count + face_count + others_count + hair_count + ear_count + phys_count + unassigned_count} bones are hidden; {unassigned_count} bones are unassigned")
        return {'FINISHED'}

class SimplifyArmature(bpy.types.Operator):
    '''Delete selected collections and bones in it'''
    bl_idname = "uma.simplify_armature"
    bl_label = "Del"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        uma_scene = context.scene.uma_scene
        return context.active_object and context.active_object.type == 'ARMATURE' and uma_scene.del_handle | uma_scene.del_face | uma_scene.del_others

    def transfer_weights_to_head(self, armature_obj, bone_names_to_remove):       
        # 获取所有使用当前骨架的网格对象
        mesh_objs = []
        for obj in bpy.context.scene.objects:
            if obj.type == 'MESH':
                for mod in obj.modifiers:
                    if mod.type == 'ARMATURE' and mod.object == armature_obj:
                        mesh_objs.append(obj)
                        break
        
        for obj in mesh_objs:
            # 确保网格对象有顶点组
            if not obj.vertex_groups:
                continue
            
            # 获取或创建Head顶点组
            head_vg = obj.vertex_groups.get("Head")
            if not head_vg:
                head_vg = obj.vertex_groups.new(name="Head")
            
            # 遍历所有顶点
            for vertex in obj.data.vertices:
                total_weight = 0.0
                
                # 计算要删除骨骼的权重总和
                for group in vertex.groups:
                    vg = obj.vertex_groups[group.group]
                    if vg.name in bone_names_to_remove:
                        total_weight += group.weight * obj.vertex_groups[vg.name].weight(vertex.index)
                
                # 如果有权重要转移
                if total_weight > 0:
                    # 获取当前Head权重
                    current_head_weight = 0.0
                    for group in vertex.groups:
                        if obj.vertex_groups[group.group].name == "Head":
                            current_head_weight = group.weight
                            break
                    
                    # 计算新权重（不超过1.0）
                    new_weight = min(current_head_weight + total_weight, 1.0)
                    head_vg.add([vertex.index], new_weight, 'REPLACE')
            
            # 移除要删除骨骼的顶点组
            for bone_name in bone_names_to_remove:
                vg = obj.vertex_groups.get(bone_name)
                if vg:
                    obj.vertex_groups.remove(vg)

    def execute(self, context: bpy.types.Context):
        
        arm_obj = context.active_object
        data = arm_obj.data
        current_mode = arm_obj.mode
        count = 0
        uma_scene = context.scene.uma_scene

        if uma_scene.del_handle:
            # 删除名为"Handle"的骨骼集合中的所有骨骼
            if current_mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            collection_to_remove = data.collections.get("Handle")
            if collection_to_remove:
                bone_names_to_remove = [bone.name for bone in collection_to_remove.bones]
                bpy.ops.object.mode_set(mode='EDIT')
                edit_bones = data.edit_bones
                for bone_name in bone_names_to_remove:
                    bone = edit_bones.get(bone_name)
                    if bone:
                        bone.parent = None
                        for child in bone.children_recursive:
                            child.parent = None
                        edit_bones.remove(bone)
                        count += 1
                data.collections.remove(collection_to_remove)

        if uma_scene.del_face:
            # 删除名为"Face"的骨骼集合中的所有骨骼
            bpy.ops.object.mode_set(mode='OBJECT')
            collection_to_remove = data.collections.get("Face")
            if collection_to_remove:
                bone_names_to_remove = [bone.name for bone in collection_to_remove.bones]
                
                # 在删除骨骼前转移权重到Head
                self.transfer_weights_to_head(arm_obj, bone_names_to_remove)
                
                # 删除骨骼
                bpy.ops.object.mode_set(mode='EDIT')
                edit_bones = data.edit_bones
                for bone_name in bone_names_to_remove:
                    bone = edit_bones.get(bone_name)
                    if bone:
                        bone.parent = None
                        for child in bone.children_recursive:
                            child.parent = None
                        edit_bones.remove(bone)
                        count += 1
                data.collections.remove(collection_to_remove)

        if uma_scene.del_others:
            # 删除名为"Others"的骨骼集合中的所有骨骼
            bpy.ops.object.mode_set(mode='OBJECT')
            collection_to_remove = data.collections.get("Others")
            if collection_to_remove:
                bone_names_to_remove = [bone.name for bone in collection_to_remove.bones]
                bpy.ops.object.mode_set(mode='EDIT')
                edit_bones = data.edit_bones
                # 在删除骨骼前，如果被删除的骨骼有子骨骼，则将子骨骼的父骨骼设为Head
                # 查找Head骨骼作为新的父骨骼
                head_bone = edit_bones.get("Head")
                for bone_name in bone_names_to_remove:
                    bone = edit_bones.get(bone_name)
                    if bone:
                        # 如果存在Head骨骼且当前骨骼有子骨骼
                        if head_bone and bone.children:
                            for child in bone.children:
                                # 将子骨骼重新父级到Head骨骼
                                child.parent = head_bone
                        bone.parent = None
                        for child in bone.children_recursive:
                            child.parent = None
                        edit_bones.remove(bone)
                        count += 1
                data.collections.remove(collection_to_remove)

        # 恢复原始模式
        bpy.ops.object.mode_set(mode=current_mode)

        match count:
            case 0:
                self.report({'INFO'}, "No bone deleted")
            case 1:
                self.report({'INFO'}, "1 bone is deleted")
            case _:
                self.report({'INFO'}, f"{count} bones are deleted")
        return {'FINISHED'}

def gaze_direction(arm_obj):
    """Which way the model is looking, in armature space.

    Taken from the feet - the toe sits in front of the ankle on every humanoid rig - so it does not depend on
    which way the exporter happened to aim the eye bones. Falls back to the armature's own -Y, which is the
    direction mmd_tools leaves a model facing.
    """
    for side in ("L", "R"):
        toe = arm_obj.data.bones.get("Toe_" + side)
        ankle = arm_obj.data.bones.get("Ankle_" + side)
        if toe is None or ankle is None:
            continue
        direction = toe.head_local - ankle.head_local
        direction.z = 0.0
        if direction.length > 1e-5:
            return direction.normalized()
    return Vector((0.0, -1.0, 0.0))


def up_direction(arm_obj):
    """Up, in armature space: the head bone points out of the neck, so its own axis is up."""
    head = arm_obj.data.bones.get("Head")
    if head is not None:
        direction = head.tail_local - head.head_local
        if direction.length > 1e-5:
            return direction.normalized()
    return Vector((0.0, 0.0, 1.0))


def eye_symmetry(eye_obj):
    """`(paired, total, worst)` - how many of the eye's vertices have an exact mirror twin, in metres.

    The four control keys are built by pairing one eye's vertices with the other's, so this is the number that
    decides whether a model *could* ever have shown the pre-2.35.20 defect (where a vertex with no exact twin was
    left carrying the source eye's motion). It is logged as information, not as a failure: an asymmetric eye is a
    property of the model, and 2.35.20+ mirrors it correctly either way.
    """
    from mathutils import kdtree

    left, right = eye_sides(eye_obj)
    points = [eye_obj.data.vertices[i].co.copy() for i in sorted(left | right)]
    if not points:
        return 0, 0, 0.0
    tree = kdtree.KDTree(len(points))
    for index, point in enumerate(points):
        tree.insert(point, index)
    tree.balance()
    distances = [tree.find(Vector((-p.x, p.y, p.z)))[2] for p in points]
    paired = sum(1 for d in distances if d < 1e-4)
    return paired, len(points), max(distances)

def _group_vertices(obj, name):
    """The vertex indices a vertex group holds, or an empty set when the group is absent."""
    group = obj.vertex_groups.get(name)
    if group is None:
        return set()
    index = group.index
    return {v.index for v in obj.data.vertices
            if any(g.group == index and g.weight > 1e-6 for g in v.groups)}


def eye_sides(eye_obj):
    """Which vertices belong to which eye, read off the two vertex groups.

    The eye mesh is separated out of the body *by* those groups, so on the separated object they
    are the exact answer; the sign of x is only the fallback for an object that lost them.
    """
    left = _group_vertices(eye_obj, "Eye_L")
    right = _group_vertices(eye_obj, "Eye_R")
    if not left or not right:
        left = {v.index for v in eye_obj.data.vertices if v.co.x > 0}
        right = {v.index for v in eye_obj.data.vertices if v.co.x < 0}
    return left, right


def _part_frame(points):
    """Centre and radius of a part, so two congruent parts can be compared on their own terms."""
    centre = sum(points, Vector()) / len(points)
    radius = max((p - centre).length for p in points)
    return centre, (radius if radius > 1e-9 else 1.0)


def _mirror_pairs(mesh, sources, targets):
    """Pair every source vertex with the target vertex it mirrors, nearest first.

    `bpy.ops.object.shape_key_mirror` wants an exact mirrored twin for every vertex and silently
    skips the ones it cannot pair - and a skipped vertex keeps the *source* eye's motion, so the
    key ends up moving the wrong eye. Measured on the model this was reported on: 6 of 23 vertices
    per eye have no exact twin (the nearest partner is 2.1-4.2 mm away), which put six vertices of
    the other eye into each of the four mirrored keys, and rotating one eye bone then dragged that
    part of the face.

    Each part is therefore centred and scaled on its own before the comparison, which also covers
    the eye bones not being mirrored (this model's are 6.7 mm apart in |x|), and the assignment is
    one to one, so no source vertex is left behind.
    """
    if not sources or not targets:
        return []
    source_centre, source_radius = _part_frame([mesh.vertices[i].co for i in sources])
    target_centre, target_radius = _part_frame([mesh.vertices[i].co for i in targets])
    target_points = []
    for t in targets:
        p = (mesh.vertices[t].co - target_centre) / target_radius
        target_points.append((p, t))
    scored = []
    for s in sources:
        p = (mesh.vertices[s].co - source_centre) / source_radius
        mirrored = Vector((-p.x, p.y, p.z))
        for point, t in target_points:
            scored.append(((mirrored - point).length_squared, s, t))
    scored.sort(key=lambda row: row[0])
    used_sources, used_targets, pairs = set(), set(), []
    for _, s, t in scored:
        if s in used_sources or t in used_targets:
            continue
        used_sources.add(s)
        used_targets.add(t)
        pairs.append((s, t))
    return pairs


def mirror_eye_key(eye_obj, key, basis, left_verts, right_verts):
    """Rewrite `key` as the mirror image of the deformation it holds, and say what it did.

    Returns `(pairs, moved, unpaired)`: the paired vertices, how many vertices the source key
    moved, and how many of those have no partner on the other eye. A model whose two eyes do not
    hold the same vertex count loses the motion of the leftovers - which is what the caller
    reports - rather than applying it to the wrong side.
    """
    mesh = eye_obj.data
    data, base = key.data, basis.data
    moved = {}
    for i in range(len(mesh.vertices)):
        delta = data[i].co - base[i].co
        if delta.length > 1e-9:
            moved[i] = delta
    left_side = [i for i in moved if i in left_verts]
    right_side = [i for i in moved if i in right_verts]
    for i in moved:
        if i in left_verts or i in right_verts:
            continue
        (left_side if mesh.vertices[i].co.x > 0 else right_side).append(i)
    pairs = []
    if left_side and right_side:
        # A morph that moves both eyes: each side mirrors onto the other.
        pairs += _mirror_pairs(mesh, left_side, right_side)
        pairs += _mirror_pairs(mesh, right_side, left_side)
    elif left_side:
        pairs += _mirror_pairs(mesh, left_side, sorted(right_verts))
    elif right_side:
        pairs += _mirror_pairs(mesh, right_side, sorted(left_verts))
    for i in range(len(mesh.vertices)):
        data[i].co = base[i].co
    for source, target in pairs:
        delta = moved[source]
        data[target].co = base[target].co + Vector((-delta.x, delta.y, delta.z))
    return pairs, len(moved), len(moved) - len(pairs)


class RefineBoneStructure(bpy.types.Operator):
    '''Refine the bone structure of the umamusume skeleton'''
    bl_idname = "uma.refine_bone_structure"
    bl_label = "Refine Structure"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return context.active_object and context.active_object.type == 'ARMATURE'

    def execute(self, context: bpy.types.Context):

        arm_obj = context.active_object
        self.shape_key_host = None
        # Not a rollback step: this operator is explicitly not reversible (see `Controller.py`'s own note),
        # so it opens a step to hold the checks and the timing, and says so rather than pretending to undo.
        audit_step = audit.begin("Refine Structure", target=arm_obj)
        original_mode = arm_obj.mode
        ebs = arm_obj.data.edit_bones
        # 检测是否存在眼部骨骼
        if arm_obj.data.bones.get('Eye_L') and arm_obj.data.bones.get('Eye_R') :
            if self.fix_eye_shapekeys(context, arm_obj):
                # 调整骨骼变换
                bpy.ops.object.mode_set(mode='EDIT')
                # Point the eye bones out of the face, whatever direction the imported model gave them. The
                # drivers below read the bone's ROT_X (gaze up and down) and ROT_Z (gaze left and right), which
                # only means what they should when the bone's own Y axis looks out of the face and its Z axis
                # points down - the frame the old code produced by rotating the imported bone (which used to
                # point up) 90 degrees about X. Re-aiming the bone with align_roll(up) instead gives the Z axis
                # pointing up, which inverts both the up/down and the left/right sense, so the roll is aligned
                # to -up and checked: +30 degrees about X moves the gaze down and raises the (D) key, +30 about
                # Z moves it to the character's right and raises the (R) key.
                gaze = gaze_direction(arm_obj)
                down = -up_direction(arm_obj)
                for name in ['Eye_L', 'Eye_R']:
                    eb = ebs.get(name)
                    if eb:
                        length = eb.length * 0.4
                        eb.tail = eb.head + gaze * length
                        eb.align_roll(down)

            # 设置驱动器
            drivers = [
                ("Eye_L(L)", "Eye_L", 'ROT_Z', -1), 
                ("Eye_L(R)", "Eye_L", 'ROT_Z',  1), 
                ("Eye_L(U)", "Eye_L", 'ROT_X', -1), 
                ("Eye_L(D)", "Eye_L", 'ROT_X',  1), 
                ("Eye_R(L)", "Eye_R", 'ROT_Z', -1), 
                ("Eye_R(R)", "Eye_R", 'ROT_Z',  1), 
                ("Eye_R(U)", "Eye_R", 'ROT_X', -1), 
                ("Eye_R(D)", "Eye_R", 'ROT_X',  1), 
            ]

            # The host is the mesh `fix_eye_shapekeys` just rebuilt the keys on. It used to be
            # read as `arm_obj.children[0]`, which is whatever object happens to sit first under
            # the armature - an outline mesh, a second part, or nothing with shape keys at all,
            # and then this raised AttributeError after the eye groups were already merged away.
            host = getattr(self, "shape_key_host", None)
            if host is None or host.data.shape_keys is None:
                host = next((child for child in arm_obj.children
                             if child.type == 'MESH' and child.data.shape_keys), None)
            kb_data = host.data.shape_keys.key_blocks if host is not None else None

            for sk_name, bone_name, axis, direction in drivers:
                # 检查形态键是否存在
                if kb_data is None or sk_name not in kb_data:
                    continue
                
                shape_key = kb_data[sk_name]
                # 移除驱动器
                shape_key.driver_remove("value")
                # 添加驱动器
                drv = shape_key.driver_add("value").driver
                drv.type = 'SCRIPTED'
                # 创建骨骼旋转的变量 
                var = drv.variables.new()
                var.type = 'TRANSFORMS'
                target = var.targets[0]
                target.id = arm_obj
                target.bone_target = bone_name
                target.transform_type = axis
                target.transform_space = 'LOCAL_SPACE'
                # 驱动器表达式
                drv.expression = f"{var.name} * {direction}  * 1.5"

        # 连接骨骼
        connect_bones = ['Head', 'Neck', 'Chest', 'Spine', 'Elbow_L', 'Elbow_R', 'Knee_L', 'Knee_R', 'Index_02_L', 'Index_03_L', 'Middle_02_L', 'Middle_03_L', 'Pinky_02_L', 'Pinky_03_L', 'Ring_02_L', 'Ring_03_L', 'Thumb_02_L', 'Thumb_03_L', 'Index_02_R', 'Index_03_R', 'Middle_02_R', 'Middle_03_R', 'Pinky_02_R', 'Pinky_03_R', 'Ring_02_R', 'Ring_03_R', 'Thumb_02_R', 'Thumb_03_R']
        for b in connect_bones:
            if b in ebs:
                ebs[b].use_connect = True

        # 隐藏骨骼
        bpy.ops.object.mode_set(mode='POSE')
        hidden_bones = ['Ankle_offset_L', 'Toe_offset_L', 'Ankle_offset_R', 'Toe_offset_R', 'Hand_Attach_L', 'Hand_Attach_R', 'UpBody_Ctrl']
        for b in hidden_bones:
            pb = arm_obj.pose.bones.get(b)
            if pb:
                compat.pose_bone_hide(pb, True)

        if arm_obj.mode != original_mode:
            bpy.ops.object.mode_set(mode=original_mode)

        audit.end(audit_step)
        self.report({'INFO'}, "Refine the skeleton successfully")
        return {'FINISHED'}

    def fix_eye_shapekeys(self, context, armature_obj):

        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.select_all(action='DESELECT')

        mesh_counter = 0
        for obj in context.scene.objects:
            if obj.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == armature_obj for m in obj.modifiers):
                mesh_obj = obj
                mesh_counter += 1
            if mesh_counter == 2:
                print("Fix eye shapekeys failed. Multiple meshes use this armature")
                return False
        if mesh_counter == 0:
            print("Fix eye shapekeys failed. No mesh found using this armature")
            return False
        
        vgroup_names = ['Eye_L', 'Eye_R']
        missing_groups = [v for v in vgroup_names if v not in mesh_obj.vertex_groups]
        if missing_groups:
            # Either the model was imported without the eye bones' weights, or this operator already ran on
            # it - in the second case the weights were merged into Head by the run that built the controls,
            # so there is nothing left to do here.
            print(f"Fix eye shapekeys skipped: no {', '.join(missing_groups)} vertex group on "
                  f"'{mesh_obj.name}'. This is expected when the model has already been refined.")
            return False

        # (group, tag, side, index) of the eye range morphs -> the driver keys installed below.
        # Asked for by meaning rather than by literal name so every UmaViewer naming spelling
        # resolves: unified "Eye_XRange_R", tagged "Eye_20_R(XRange)[M_Face]", short "Eye_20_R".
        # The index is only needed for the two older spellings.
        key_names = [
            (("Eye", "XRange", "R", 20), "Eye_R(R)", "Eye_L(L)"),
            (("Eye", "XRange", "L", 20), "Eye_L(R)", "Eye_R(L)"),
            (("Eye", "YRange", "R", 21), "Eye_R(D)", "Eye_L(D)"),
            (("Eye", "YRange", "L", 21), "Eye_L(U)", "Eye_R(U)"),
        ]

        # Resolve them *before* touching anything. The eye controls are what moves the eyes once this
        # operator has merged the Eye_L/Eye_R weights into Head, so building them half way - or not at all -
        # while still deleting those weights is the one outcome that leaves the eyes completely dead: the
        # bones rotate and nothing follows. Anything less than all four morphs therefore keeps the model
        # as it is and says so, instead of destroying the eye deformation.
        source_keys = mesh_obj.data.shape_keys.key_blocks if mesh_obj.data.shape_keys else None
        resolved, missing = [], []
        for (group, tag, side, index), sor, mir in key_names:
            ori = naming.find(source_keys, group, tag, side, index=index, mesh="M_Face") if source_keys else None
            if ori:
                resolved.append((ori, sor, mir))
            else:
                missing.append(f"{group} {tag} {side}".strip())
        if missing:
            message = (f"Eye controls not built, eye bones left as they are: "
                       f"{len(missing)} of {len(key_names)} eye range morphs not found "
                       f"({', '.join(missing)}). Expected names are like Eye_XRange_R / Eye_20_R(XRange)"
                       f"[M_Face] / Eye_20_R - see docs/MORPH_NAMES.md. Import the model with its morphs, "
                       f"and re-export it with a morph naming mode this addon knows.")
            print(message)
            self.report({'WARNING'}, "Eye controls not built: eye range morphs not found "
                                     "(eyes keep working through the Eye_L/Eye_R bones)")
            return False

        # 激活网格
        context.view_layer.objects.active = mesh_obj
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='DESELECT')
        # 选中顶点组
        for name in vgroup_names:
            bpy.ops.object.vertex_group_set_active(group=name)
            bpy.ops.object.vertex_group_select()

        # 分离选中项
        bpy.ops.mesh.separate(type='SELECTED')
        # 将分离出来的网格对象设为活动
        bpy.ops.object.mode_set(mode='OBJECT')
        eye_mesh_obj = context.selected_objects[0]
        context.view_layer.objects.active = eye_mesh_obj
        
        # No `mesh.symmetry_snap()` any more. It was there to make the eye symmetric enough for
        # `shape_key_mirror` to find every vertex a twin - and it did that by *moving vertices*,
        # so on a model whose eyes are not symmetric it deformed the eye it was preparing.
        # `mirror_eye_key` pairs the two eyes without needing them to be symmetric.

        # 形态键
        bpy.ops.object.mode_set(mode='OBJECT')
        kb_data = eye_mesh_obj.data.shape_keys.key_blocks
        left_verts, right_verts = eye_sides(eye_mesh_obj)
        # Recorded, not enforced: the mirror below pairs these vertices, and a model whose eyes are not
        # exact mirror twins is the only kind that ever showed the pre-2.35.20 defect. A user's log now
        # answers "could this model have done that" without a second tool.
        paired, total, worst = eye_symmetry(eye_mesh_obj)
        if total:
            audit.log("Refine Structure", "eye symmetry: %d of %d vertices have an exact mirror twin%s",
                      paired, total,
                      "" if paired == total else
                      " - the other %d are up to %.2f mm off, so a pre-2.35.20 build would have put "
                      "their motion on the wrong eye" % (total - paired, worst * 1000.0))

        # 设置所有形态键的值为 0
        for key_block in kb_data:
            key_block.value = 0.0

        # (group, tag, side, index) of the eye range morphs -> the driver keys installed below.
        # Asked for by meaning rather than by literal name so every UmaViewer naming spelling
        # resolves: unified "Eye_XRange_R", tagged "Eye_20_R(XRange)[M_Face]", short "Eye_20_R".
        # The index is only needed for the two older spellings.
        used_keys = []
        unpaired_notes = []
        for ori, sor, mir in resolved:
            used_keys.append(ori)
            # 设定源形态键为 1
            kb_data[ori].value = 1
            # 选中源形态键
            eye_mesh_obj.active_shape_key_index = kb_data.keys().index(ori)
            # 复制形态键
            bpy.ops.object.shape_key_add(from_mix=True)
            # 获取新生成的形态键
            new_key = kb_data[-1]
            kb_data[ori].value = 0
            # 镜像形态键
            #
            # Not `bpy.ops.object.shape_key_mirror()`: it needs an exact mirrored twin for
            # every vertex and skips the ones it cannot pair, leaving the *source* eye's
            # motion in a key that is supposed to move the other eye. `mirror_eye_key` pairs
            # every vertex, so a mirrored key can only move the opposite eye. Same four
            # morphs, measured: 0 vertices on the wrong side on a symmetric model against
            # 6 per key on the model this was reported on.
            pairs, moved_count, unpaired = mirror_eye_key(eye_mesh_obj, new_key, kb_data[0],
                                                         left_verts, right_verts)
            if unpaired:
                unpaired_notes.append(f"{mir} ({unpaired} of {moved_count})")
            new_key.value = 0
            # 重命名
            kb_data[ori].name = sor
            new_key.name = mir

        if unpaired_notes:
            self.report({'WARNING'}, "Eye controls: the two eyes do not hold the same "
                                     "vertex count, so some vertices stay still rather "
                                     "than move the other eye ("
                                     + ", ".join(unpaired_notes) + ")")

        mesh_obj.select_set(True)
        context.view_layer.objects.active = mesh_obj
        bpy.ops.object.join()

        # 删除形态键
        kb_data = mesh_obj.data.shape_keys.key_blocks
        for name in used_keys:
            if kb_data.get(name):
                mesh_obj.shape_key_remove(kb_data.get(name))
        if kb_data.get('Basis.001'):
                mesh_obj.shape_key_remove(kb_data.get('Basis.001'))

        # 删除顶点组
        #
        # Safe to do now and only now: every control above was built, so the eyes keep moving through the
        # shape keys their drivers install. Anything that returns earlier leaves these groups alone.
        for eye_bone in vgroup_names:
            if eye_bone in mesh_obj.vertex_groups and "Head" in mesh_obj.vertex_groups:
                # 使用修改器合并权重
                mod = mesh_obj.modifiers.new(name="TMP", type='VERTEX_WEIGHT_MIX')
                mod.vertex_group_a = "Head"
                mod.vertex_group_b = eye_bone
                mod.mix_mode = 'ADD'
                mod.mix_set = 'ALL'
                # 将修改器移动到顶部
                with context.temp_override(object=mesh_obj, active_object=mesh_obj):
                    bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
                # 应用修改器
                with context.temp_override(object=mesh_obj, active_object=mesh_obj):
                    bpy.ops.object.modifier_apply(modifier=mod.name)
                # 删除顶点组
                mesh_obj.vertex_groups.remove(mesh_obj.vertex_groups[eye_bone])

        self.report({'INFO'}, f"Eye controls built: {len(used_keys) * 2} shape keys from "
                              f"{len(used_keys)} eye range morphs; the Eye_L/Eye_R bones now drive them")
        print(f"Fix eye shapekeys: built {len(used_keys) * 2} control keys from "
              f"{', '.join(used_keys)}; Eye_L/Eye_R weights merged into Head")

        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.object.mode_set(mode='OBJECT')
        context.view_layer.objects.active = armature_obj
        self.shape_key_host = mesh_obj
        return True
   
#: The mini face carries its eyes as two rings of geometry inside the face0 mesh, which the game does not use - the eyes
#: arrive as a separate object - so "Fix mini" deletes them. 25 u/v pairs per eye, in the UV space mmd_tools imports (v
#: flipped against the pmx's own), recorded at four decimals: the asset's own values sit within 4.97e-5 of them on every
#: mini measured, so `FIXMINI_UV_TOLERANCE` carries four times that. Placed by uv rather than by vertex index, which
#: belongs to the file that was written and not to the model - see `docs/MINI_UMA.md`.
FIXMINI_EYE_RING_UVS = [(0.6689, 0.3644), (0.6321, 0.3793), (0.7105, 0.3564), (0.7365, 0.3576), (0.727, 0.5392),
                        (0.673, 0.5431), (0.629, 0.5216), (0.6101, 0.3998), (0.5987, 0.4347), (0.5989, 0.4918),
                        (0.6079, 0.5321), (0.6158, 0.5723), (0.6693, 0.5789), (0.7208, 0.5762), (0.4026, 0.4918),
                        (0.4028, 0.4347), (0.3725, 0.5216), (0.3914, 0.3998), (0.3698, 0.3788), (0.3935, 0.5321),
                        (0.3857, 0.5723), (0.3322, 0.5789), (0.3285, 0.5431), (0.2806, 0.5762), (0.7593, 0.5609),
                        (0.7726, 0.5129), (0.8012, 0.5331), (0.7575, 0.3657), (0.2422, 0.5609), (0.2003, 0.5331),
                        (0.2745, 0.5392), (0.2289, 0.5129), (0.3328, 0.3631), (0.2907, 0.3551), (0.2647, 0.357),
                        (0.2439, 0.3656), (0.2368, 0.34), (0.1962, 0.3813), (0.2049, 0.4332), (0.186, 0.4878),
                        (0.173, 0.5146), (0.1813, 0.4435), (0.1853, 0.4125), (0.7647, 0.34), (0.8053, 0.3813),
                        (0.7966, 0.4332), (0.8162, 0.4125), (0.8155, 0.4878), (0.8201, 0.4435), (0.8285, 0.5146)]

#: How close a corner's uv has to be to one of the ring pairs to count as that ring vertex; see above for the noise floor.
FIXMINI_UV_TOLERANCE = 2e-4

#: Two vertices closer than this are one place. The gap the measurement leaves is enormous: 26 of a 532-vertex face0
#: sit within 1.5e-5 of a mouth vertex and no other face0 vertex is within 5e-2 of one, so this only has to cover float
#: noise - and the merge step at the end of `fixnormal` welds at the same distance.
FIXMINI_POSITION_TOLERANCE = 1e-4

#: The share of a face0 island's vertices that has to sit on the mouth mesh before the island counts as mouth geometry
#: that the export wrote under the face material. Measured on every mini here: the face island itself holds 26 of the
#: 532 vertices on the mouth (5%), while the residue an export puts under face0 covers 26 of its 38 (68%).
FIXMINI_MOUTH_RESIDUE_SHARE = 0.5

#: The four objects "Fix mini" works on, by the substring of the object name that finds them. `_cheek` is not here: a
#: model without one loses only the blush step, which says so on its own.
FIXMINI_PARTS = ("_mouth", "_eye", "_face0")

#: The chibi outline is a `Solidify` shell of its own rather than the shader library's geometry group: a mini's parts
#: are small, the shell has to be per-part editable, and the width follows the model's height instead of the game's
#: per-vertex attribute, which a mini export does not carry. The thickness is in metres and divided by each object's
#: own scale, so every part gets a line of the same width.
FIXMINI_OUTLINE_MODIFIER = "Mini Outline"
FIXMINI_OUTLINE_MATERIAL = "Mini Outline Material"
FIXMINI_OUTLINE_WIDTH = 0.004
FIXMINI_OUTLINE_THICKNESS = 0.0025
FIXMINI_OUTLINE_CLAMP = 0.35
FIXMINI_OUTLINE_COLOR = (0.159, 0.0513, 0.0262, 1.0)

#: Parts that get no shell of their own. The eyes, brows and blush are flat cards laid over the face, so a shell
#: behind them draws a line inside the face; `_normals_static` is the face-normal transfer's own copy of the face.
FIXMINI_OUTLINE_SKIP = ("_eye", "_mayu", "_cheek", "_normals_static")

#: The weld in front of the shell. A pmx stores one vertex per (position, normal, uv), so a hair tip is several
#: vertices at one point and `Solidify` pushes each of them along its own normal - which forks the line into one prong
#: per vertex. Welded first, the tip is one vertex with one normal and the shell closes into a point.
FIXMINI_WELD_MODIFIER = "Mini Outline Weld"
FIXMINI_WELD_DISTANCE = 5e-4
#: What makes an island *thin*: this share of its vertices has an opposed-normal twin within `FIXMINI_WELD_DISTANCE`,
#: which is a sheet with two sides rather than a solid. And the threshold the unsplittable ones get instead.
FIXMINI_WELD_THIN_RATIO = 0.5
FIXMINI_WELD_TINY = 2e-5

#: Where `Solidify` writes its shell, and what the mask keeps. The pair is what lets the face outline's thickness be
#: turned down to nothing in the modifier tab without the original faces coming back with it.
FIXMINI_SHELL_GROUP = "Mini Outline Shell"

#: The face atlas classifier `addfaceselector` appends, and the library it comes from.
FIXMINI_SELECTOR_GROUP = "MiniUma Face Selector"
FIXMINI_SELECTOR_BLEND = "Uma_Utils.blend"


def mini_outline_material():
    """The shell's material, created or repaired. It is a flat emission of `FIXMINI_OUTLINE_COLOR` on purpose.

    The line is deliberately not lit: a shaded shell takes the scene's light and reads as a dark band rather than an
    outline on a chibi, whose surfaces are small and mostly facing the key.
    """
    mat = bpy.data.materials.get(FIXMINI_OUTLINE_MATERIAL)
    if mat is None:
        mat = bpy.data.materials.new(FIXMINI_OUTLINE_MATERIAL)
        try:
            mat.use_nodes = True
        except Exception:
            pass
    mat.diffuse_color = FIXMINI_OUTLINE_COLOR
    if mat.node_tree is not None:
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        emission = next((node for node in nodes if node.type == 'EMISSION'), None)
        if emission is None or nodes.get("mini_outline_cull") is None:
            nodes.clear()
            emission = nodes.new('ShaderNodeEmission')
            geometry = nodes.new('ShaderNodeNewGeometry')
            geometry.location = (-400, 320)
            light_path = nodes.new('ShaderNodeLightPath')
            light_path.location = (-400, 650)
            hidden = nodes.new('ShaderNodeMath')
            hidden.operation = 'SUBTRACT'
            hidden.inputs[0].default_value = 1.0
            hidden.location = (-200, 500)
            factor = nodes.new('ShaderNodeMath')
            factor.operation = 'MAXIMUM'
            factor.location = (0, 400)
            transparent = nodes.new('ShaderNodeBsdfTransparent')
            transparent.location = (0, -140)
            mix = nodes.new('ShaderNodeMixShader')
            mix.name = "mini_outline_cull"
            mix.location = (220, 0)
            output = nodes.new('ShaderNodeOutputMaterial')
            output.location = (440, 0)
            links.new(light_path.outputs['Is Camera Ray'], hidden.inputs[1])
            links.new(hidden.outputs[0], factor.inputs[0])
            links.new(geometry.outputs['Backfacing'], factor.inputs[1])
            links.new(factor.outputs[0], mix.inputs[0])
            links.new(emission.outputs['Emission'], mix.inputs[1])
            links.new(transparent.outputs['BSDF'], mix.inputs[2])
            links.new(mix.outputs['Shader'], output.inputs['Surface'])
        emission.inputs['Color'].default_value = FIXMINI_OUTLINE_COLOR
        emission.inputs['Strength'].default_value = 1.0
    mat.use_backface_culling = True
    if hasattr(mat, "use_backface_culling_shadow"):
        mat.use_backface_culling_shadow = True
    return mat


def mini_weld_classes(obj):
    """Split a mesh's vertices into the three weld classes the shell needs: `(first, second, tiny)`.

    One weld over everything is wrong for a **thin sheet**: a ribbon is modelled with its front and back faces a
    fraction of a millimetre apart and their normals *opposed*, so a single merge joins the two sides into one surface
    and the shell drawn from it bridges across the ribbon - the saw-toothed bands reported as "artifacts on ribbons".
    So an island whose vertices mostly have an opposed twin within `FIXMINI_WELD_DISTANCE` is *thin*, and a thin island
    is two-coloured along its opposed pairs and welded **to itself**, one weld per colour. An island that cannot be
    two-coloured (more than two sides at one point, so no colouring is faithful) takes the `tiny` class instead: a
    threshold small enough to merge only exact duplicates, which never bridges a thickness.

    Measured on 1062/00: 10,597 of the body's vertices fall in a thin island, and the two colours come out at 5,008 and
    5,589 with no island in both - which is the pair of sides.
    """
    mesh = obj.data
    verts = mesh.vertices
    count = len(verts)
    if count == 0:
        return [], [], []

    parent = list(range(count))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for edge in mesh.edges:
        a = find(edge.vertices[0])
        b = find(edge.vertices[1])
        if a != b:
            parent[a] = b
    roots = [find(index) for index in range(count)]
    tree = mathutils_kdtree.KDTree(count)
    for vertex in verts:
        tree.insert(vertex.co, vertex.index)
    tree.balance()

    total, hits, links = {}, {}, {}
    for vertex in verts:
        root = roots[vertex.index]
        total[root] = total.get(root, 0) + 1
        opposed = False
        for _, index, _ in tree.find_range(vertex.co, FIXMINI_WELD_DISTANCE):
            if index != vertex.index and verts[index].normal.dot(vertex.normal) < 0.0:
                opposed = True
                links.setdefault(root, set()).add(roots[index])
        if opposed:
            hits[root] = hits.get(root, 0) + 1

    thin = {root for root in total if hits.get(root, 0) / total[root] >= FIXMINI_WELD_THIN_RATIO}
    colour, unsplit = {}, set()
    for start in thin:
        if start in colour or start in unsplit:
            continue
        colour[start] = 0
        component, queue, ok = [start], [start], True
        while queue:
            root = queue.pop()
            for other in links.get(root, ()):
                if other == root or other not in thin:
                    ok = False
                    continue
                if other not in colour:
                    colour[other] = 1 - colour[root]
                    component.append(other)
                    queue.append(other)
                elif colour[other] == colour[root]:
                    ok = False
        if not ok:
            for root in component:
                unsplit.add(root)
                colour.pop(root, None)

    first, second, tiny = [], [], []
    for index in range(count):
        root = roots[index]
        if root not in thin:
            first.append(index)
        elif root in unsplit:
            tiny.append(index)
        elif colour[root] == 0:
            first.append(index)
        else:
            second.append(index)
    return first, second, tiny


def add_mini_weld(obj, outline_modifier):
    """Put the three welds in front of `outline_modifier` on `obj`, one vertex group each: see `mini_weld_classes`.

    A class with no vertices gets no weld at all rather than an empty one, so a part made of one thick island carries
    exactly the weld it needs and the modifier stack says so.
    """
    first, second, tiny = mini_weld_classes(obj)
    specs = (
        (FIXMINI_WELD_MODIFIER, FIXMINI_WELD_DISTANCE, first),
        (FIXMINI_WELD_MODIFIER + " B", FIXMINI_WELD_DISTANCE, second),
        (FIXMINI_WELD_MODIFIER + " C", FIXMINI_WELD_TINY, tiny),
    )
    for name, distance, indices in specs:
        stale_group = obj.vertex_groups.get(name)
        if stale_group is not None:
            obj.vertex_groups.remove(stale_group)
        weld = obj.modifiers.get(name)
        if not indices:
            if weld is not None:
                obj.modifiers.remove(weld)
            continue
        group = obj.vertex_groups.new(name=name)
        group.add(indices, 1.0, 'REPLACE')
        if weld is None:
            weld = obj.modifiers.new(name=name, type='WELD')
        weld.mode = 'ALL'
        weld.merge_threshold = distance
        try:
            weld.loop_merge_type = 'ALL'
        except (AttributeError, TypeError):
            pass
        weld.show_expanded = False
        weld.vertex_group = group.name
        weld.invert_vertex_group = False
        target = list(obj.modifiers).index(outline_modifier)
        current = list(obj.modifiers).index(weld)
        if current > target:
            obj.modifiers.move(current, target)
    return True


def add_solidify_shell(obj, material, scale):
    """Give `obj` a shell material slot for every slot it has, then a `Solidify` that draws the shell with them.

    `material_offset` counts from an object's own slot list, so the shell faces can only be a different material if
    the slots they point at exist: one copy of the shell material per original slot, appended in order.
    """
    mats = obj.data.materials
    count = len(mats)
    while count and mats[count - 1] == material:
        count -= 1
    if count == 0:
        return None
    for _ in range(2 * count - len(mats)):
        mats.append(material)
    solidify = obj.modifiers.get(FIXMINI_OUTLINE_MODIFIER)
    if solidify is not None:
        obj.modifiers.remove(solidify)
    solidify = obj.modifiers.new(name=FIXMINI_OUTLINE_MODIFIER, type='SOLIDIFY')
    solidify.thickness = FIXMINI_OUTLINE_THICKNESS / scale
    solidify.thickness_clamp = FIXMINI_OUTLINE_CLAMP
    solidify.offset = 1.0
    solidify.use_flip_normals = True
    solidify.use_rim = False
    solidify.use_even_offset = False
    solidify.use_quality_normals = True
    solidify.material_offset = count
    return solidify




def face_islands(bm, material_indices):
    """The connected islands among the faces whose material index is in `material_indices`, each as a list of vertices."""
    seen = set()
    islands = []
    for face in bm.faces:
        if face.material_index not in material_indices or face.index in seen:
            continue
        seen.add(face.index)
        stack = [face]
        verts = set()
        while stack:
            current = stack.pop()
            verts.update(current.verts)
            for vert in current.verts:
                for linked in vert.link_faces:
                    if linked.material_index in material_indices and linked.index not in seen:
                        seen.add(linked.index)
                        stack.append(linked)
        islands.append(sorted(verts, key=lambda vert: vert.index))
    return islands


def face0_verts_to_delete(bm, material_indices, mouth_points):
    """The face0 vertices "Fix mini" deletes, as `(eye_ring, mouth_residue)` sets of `BMVert`.

    Both are found from what a vertex *is* - where it sits in the face0 atlas, and whether the island it belongs to is
    the mouth mesh again - because a vertex index is a property of the file rather than of the model. A face0 that
    carries no ring vertex at all is a layout this list does not cover and gets nothing deleted; the caller reports the
    count it got against `len(FIXMINI_EYE_RING_UVS)`, so that case is visible instead of silently destructive.
    """
    eye_ring = set()
    uv_layer = bm.loops.layers.uv.active
    if uv_layer is not None:
        for face in bm.faces:
            if face.material_index not in material_indices:
                continue
            for loop in face.loops:
                uv = loop[uv_layer].uv
                for ring_u, ring_v in FIXMINI_EYE_RING_UVS:
                    if abs(uv[0] - ring_u) <= FIXMINI_UV_TOLERANCE and abs(uv[1] - ring_v) <= FIXMINI_UV_TOLERANCE:
                        eye_ring.add(loop.vert)
                        break

    residue = set()
    if mouth_points:
        tree = mathutils.kdtree.KDTree(len(mouth_points))
        for index, point in enumerate(mouth_points):
            tree.insert(point, index)
        tree.balance()
        for island in face_islands(bm, material_indices):
            if len(island) < 4:
                continue
            on_mouth = sum(1 for vert in island if tree.find(vert.co)[2] <= FIXMINI_POSITION_TOLERANCE)
            if on_mouth >= FIXMINI_MOUTH_RESIDUE_SHARE * len(island):
                residue.update(island)
    return eye_ring, residue


def seal_mini_face_outline(context, meshes, material):
    """Give the face and mouth one shell of their own, as a welded copy wearing only the shell material.

    The face is a flat disc with a jaw shell behind it, and a `Solidify` on it draws its line *inside* the face -
    so the copy is joined, welded and masked down to the shell, with the armature ahead of the solidify so the
    line follows the pose. Returns the two originals, which must then be left alone.
    """
    faces = [obj for obj in meshes if "_face0" in obj.name.lower() and not obj.name.endswith("_outline")]
    mouths = [obj for obj in meshes if "_mouth" in obj.name.lower() and not obj.name.endswith("_outline")]
    if not faces or not mouths:
        return []
    sources = [faces[0], mouths[0]]
    armature = None
    for modifier in sources[0].modifiers:
        if modifier.type == 'ARMATURE':
            armature = modifier.object
            break
    name = sources[0].name + "_outline"
    previous = bpy.data.objects.get(name)
    if previous is not None:
        bpy.data.objects.remove(previous, do_unlink=True)
    created = []
    try:
        for source in sources:
            duplicate = source.copy()
            duplicate.data = source.data.copy()
            for collection in source.users_collection:
                collection.objects.link(duplicate)
            created.append(duplicate)
            duplicate.shape_key_clear()
            duplicate.modifiers.clear()
        bpy.ops.object.select_all(action='DESELECT')
        for duplicate in created:
            duplicate.select_set(True)
        context.view_layer.objects.active = created[0]
        bpy.ops.object.join()
        obj = context.active_object
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.remove_doubles(threshold=1e-4)
        bpy.ops.object.mode_set(mode='OBJECT')

        mats = obj.data.materials
        for _ in range(len(mats)):
            mats.append(material)
        if armature is not None:
            bone = obj.modifiers.new(name="Armature", type='ARMATURE')
            bone.object = armature
            bone.use_vertex_groups = True
        group = obj.vertex_groups.get(FIXMINI_SHELL_GROUP) or obj.vertex_groups.new(name=FIXMINI_SHELL_GROUP)
        scale = sum(abs(value) for value in obj.matrix_world.to_scale()) / 3.0 or 1.0
        solidify = obj.modifiers.new(name=FIXMINI_OUTLINE_MODIFIER, type='SOLIDIFY')
        solidify.thickness = FIXMINI_OUTLINE_THICKNESS / scale
        solidify.thickness_clamp = FIXMINI_OUTLINE_CLAMP
        solidify.offset = 1.0
        solidify.use_flip_normals = True
        solidify.use_rim = False
        solidify.use_even_offset = False
        solidify.use_quality_normals = True
        solidify.material_offset = len(mats) // 2
        solidify.shell_vertex_group = group.name
        mask = obj.modifiers.new(name="Mini Outline Shell Only", type='MASK')
        mask.mode = 'VERTEX_GROUP'
        mask.vertex_group = group.name
        for source in sources:
            stale = source.modifiers.get(FIXMINI_OUTLINE_MODIFIER)
            if stale is not None:
                source.modifiers.remove(stale)
        obj.name = name
        obj.data.name = name
        print(f"[uma_addon] mini outline: sealed the face copy {name}")
        return sources
    except Exception as error:                        # noqa: BLE001 - a shell is not worth losing the model for
        print(f"[uma_addon] mini outline: the face copy failed and was rolled back: {error}")
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass
        for duplicate in created:
            try:
                bpy.data.objects.remove(duplicate, do_unlink=True)
            except Exception:
                pass
        return []


#: The ID property a fixed model's root carries. `Fix mini` refuses a second run, and the parts being separate objects
#: is the only other evidence of that - the outline used to be the second witness, but it belongs to `Outlines` now, so
#: a mini nobody has outlined yet is still a fixed mini.
MINI_FIXED_PROPERTY = "uma_mini_fixed"


def mini_is_fixed(root, meshes):
    """True when this model has been through `Fix mini`.

    Three witnesses, because the operator cannot be run twice safely and a fixed model still carries every part it
    looks for: the stamp it writes, and - for files made before the stamp - the split eyes it leaves, or the outline
    the same run used to build before that became `Outlines`' work.
    """
    if root is not None and root.get(MINI_FIXED_PROPERTY):
        return True
    for obj in meshes or []:
        if any(modifier.name == FIXMINI_OUTLINE_MODIFIER for modifier in obj.modifiers):
            return True
        name = obj.name
        if "_eye" in name.lower() and name.endswith(("_L", "_R")):
            return True
    return False


def mini_parts_missing(meshes):
    """The parts of `FIXMINI_PARTS` that no object is named after - what `separate_by_materials` creates on a mini.

    A freshly imported mini is one object wearing every material, so its face material sits inside the body mesh and
    no object name carries `_face0`. The chibi shell keys off those names (which part is a flat card to skip, which is
    the face to seal), so a model in that state has not been fixed yet and cannot be outlined correctly.
    """
    return [part for part in FIXMINI_PARTS
            if not any(part in obj.name.lower() for obj in meshes)]


def library_outline_shell(context, targets, operator=None):
    """Give these parts the shader library's own outline shell - `Uma Outline v2`, the one a full-size model wears.

    The wiring is class-agnostic by construction: `wire_outline_shell` derives its four switches from the *model*
    rather than from what kind of umamusume it is, so a mini arrives with no `UV4` (the direction falls back to the
    mesh's own normals) and no exported width (the shell takes the neutral thickness). That is the whole reason a
    chibi can wear the same group as a big uma instead of a `Solidify` of its own.

    Returns `(wired, solid)`: the parts the group took, and the parts a file that names no shell has to fall back on.
    """
    from . import ShaderManifest
    manifest, _problems = ShaderManifest.active(context)
    if manifest is None or not (manifest.get("outline") or {}).get("group"):
        return [], list(targets)
    blend_file = ShaderManifest.blend_path(manifest["blend"])
    if not os.path.exists(blend_file):
        return [], list(targets)
    from . import Umashader
    wired, solid = [], []
    for obj in targets:
        try:
            report = Umashader.wire_outline_shell(operator, obj, blend_file, manifest, {}, contain=False)
        except Exception as problem:                      # noqa: BLE001 - one part must not cost the others a shell
            print("[uma_addon] mini outline: %s took no library shell (%s)" % (obj.name, problem))
            report = None
        if report:
            wired.append(obj)
        else:
            solid.append(obj)
    return wired, solid


#: Whether a chibi's parts wear the shader library's own geometry group instead of the `Solidify` shell below.
#: False, because the group's "nothing to cut" route - which *every* chibi part takes, a mini export carrying no
#: `cutoff_type=3` token and no blended material - evaluated every shell face onto a slot holding no material, so the
#: outline drew white. Measured on 1062/00: object slots `[mtl_mbdy1062_00, Uma Outline Material]`, `uma_shell_slot`
#: 1 on all 11,594 shell faces, and the evaluated result `[mtl_mbdy1062_00, Uma Outline Material, <none>]` with those
#: faces on index 2. Nothing the add-on exposes changes that: filling the modifier's `Outline Material`, writing 0-3
#: into the slot attribute, and each of the group's four switches all leave the evaluated result identical.
#: `docs/MINI_UMA.md` carries the measurement; `Tools/verify_outline_routing.py` the material check it exposed.
MINI_OUTLINE_USE_LIBRARY_GROUP = False


def outline_mini(context, meshes, operator=None):
    """Give every part of a mini the chibi outline, and its face the sealed copy from `seal_mini_face_outline`.

    **The parts wear the chibi's own `Solidify` shell** (`MINI_OUTLINE_USE_LIBRARY_GROUP` says why the library's
    group is not used), with a `Weld` in front of it, and the width follows the model's height. `library_outline_shell`
    is still here for the switch, and a run says which parts took which route.

    The **sealed face** stays on `Solidify` either way: it is a welded face+mouth copy held open by a `Mask` and a
    `shell_vertex_group`, and the node group has no equivalent of either - so the face keeps the mechanism that draws
    its line at the silhouette instead of inside the face.

    The builder is idempotent - it replaces a part's shell, moves its weld back in front of it, and refreshes the
    material - so "Fix mini" and `Outlines` both call it and a second press refreshes rather than stacks.

    Returns `(outlined, sealed)`: how many parts carry a shell, and whether the face copy was made.
    """
    heights = [(obj.matrix_world @ Vector(corner)).z for obj in meshes for corner in obj.bound_box]
    height = (max(heights) - min(heights)) if heights else 0.0
    if height <= 0.0:
        height = max((max(obj.dimensions) for obj in meshes), default=1.0) or 1.0
    width = height * FIXMINI_OUTLINE_WIDTH

    material = mini_outline_material()
    # The parts are chosen before the face is sealed: sealing removes a previous copy from `bpy.data`, which leaves
    # the caller's own reference to it dead, and reading `.name` off that raises `ReferenceError` part-way through.
    targets = [obj for obj in meshes
               if not obj.name.endswith("_outline") and obj.data.materials
               and not any(key in obj.name.lower() for key in FIXMINI_OUTLINE_SKIP)]
    sealed = seal_mini_face_outline(context, meshes, material)
    if sealed:
        targets = [obj for obj in targets if obj not in sealed]
    if not targets and not sealed:
        print("[uma_addon] mini outline: no part to outline")
        return 0, False
    if MINI_OUTLINE_USE_LIBRARY_GROUP:
        wired, solid = library_outline_shell(context, targets, operator)
    else:
        wired, solid = [], list(targets)

    # The direction shell first, then its baked form, then `Solidify` - the order the patched add-on this came from
    # uses, and the reason is in `MiniOutline`'s docstring: a direction that cancels is replaced by "outward from my
    # cluster", which is what keeps a thin sheet's two sides apart, where any weld wide enough to close a hair tip
    # joins them. `Solidify` stays for the parts neither can take.
    from . import MiniOutline
    group, node_error = None, None
    try:
        group = MiniOutline.outline_group(material)
    except Exception as problem:                          # noqa: BLE001 - reported, and the fallbacks still run
        node_error = problem
        print("[uma_addon] mini outline: no direction group this Blender can build (%s)" % problem)
    by_nodes, by_bake = [], []
    still_solid = []
    for obj in solid:
        scale = sum(abs(value) for value in obj.matrix_world.to_scale()) / 3.0 or 1.0
        thickness = FIXMINI_OUTLINE_THICKNESS / scale
        if group is not None:
            try:
                MiniOutline.write_directions(obj)
                MiniOutline.add_nodes(obj, group, thickness)
                by_nodes.append(obj)
                continue
            except Exception as problem:                  # noqa: BLE001 - one part must not cost the others a shell
                print("[uma_addon] mini outline: %s took no direction shell (%s)" % (obj.name, problem))
                failed = obj.modifiers.get(FIXMINI_OUTLINE_MODIFIER)
                if failed is not None:
                    obj.modifiers.remove(failed)
            try:
                if MiniOutline.bake_shell(obj, material, thickness):
                    by_bake.append(obj)
                    continue
            except Exception as problem:                  # noqa: BLE001 - same rule
                print("[uma_addon] mini outline: %s could not bake a shell (%s)" % (obj.name, problem))
        still_solid.append(obj)
    for obj in still_solid:
        scale = sum(abs(value) for value in obj.matrix_world.to_scale()) / 3.0 or 1.0
        solidify = add_solidify_shell(obj, material, scale)
        if solidify is None:
            continue
        add_mini_weld(obj, solidify)
    added = len(wired) + len(by_nodes) + len(by_bake) + sum(
        1 for obj in still_solid if FIXMINI_OUTLINE_MODIFIER in obj.modifiers)
    print("[uma_addon] mini outline: %d part(s) shelled - %d by the direction group, %d baked, %d by a Solidify, "
          "%d by the library's group%s, width %.5f"
          % (added, len(by_nodes), len(by_bake), len(still_solid), len(wired),
             ", the face sealed" if sealed else "", width))
    return added + (1 if sealed else 0), bool(sealed)


class FixMini(bpy.types.Operator):
    '''Fix mini umamusume model'''
    bl_idname = "uma.fixmini"
    bl_label = "Fix mini umamusume model"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return context.active_object and context.active_object.type == 'MESH' and context.active_object.mode == 'OBJECT' and len(context.selected_objects) == 1

    def execute(self, context: bpy.types.Context):
        
        root = self.uppermost(context.active_object)
        # A model that has been through this is refused **before** anything is separated or joined. Every part the
        # test below looks for is still there afterwards - the eyes are `_eye_L` / `_eye_R` and the mouth survives -
        # so that test cannot tell a fixed model from a fresh one.
        if mini_is_fixed(root, self.model_meshes(context, root)):
            self.report({'WARNING'}, "This mini has already been fixed: its parts are separate objects and its eyes "
                                   "are split per side. Import it again to run this from the start")
            return {'CANCELLED'}
        # The selection is scoped to this model before anything acts on one, and it stays that way: a file can hold
        # several minis, and every step below hands a selection to an operator that would work on theirs too.
        self.select_only(context, self.model_meshes(context, root))
        bpy.ops.mmd_tools.separate_by_materials()
        mesh_objs = self.model_meshes(context, root)
        for obj in bpy.data.objects:
            obj.select_set(False)

        missing = [part for part in FIXMINI_PARTS
                   if not any(obj.type == 'MESH' and part in obj.name for obj in mesh_objs)]
        if missing:
            self.report({'ERROR'}, "Not a mini umamusume model: nothing is named %s, so there is no face to fix - "
                                   "this operator expects the parts _mouth, _eye and _face0" % ", ".join(missing))
            return {'CANCELLED'}

        self.fixblush(mesh_objs)
        self.fixnormal(mesh_objs, context)
        self.fixuv(context)
        bpy.ops.object.mode_set(mode='OBJECT')
        # Only the face `fixnormal` joined is separated here, and it is made active first: `separate_by_materials`
        # works on the active object, so selecting the whole model for it leaves the eyes inside the face and the
        # split below with nothing to split.
        if context.active_object is not None:
            self.select_only(context, [context.active_object])
            bpy.ops.mmd_tools.separate_by_materials()
        bpy.ops.object.select_all(action='DESELECT')

        self.spliteyes(context, root)
        if self.addfaceselector(self.model_meshes(context, root)) == 0:
            self.report({'WARNING'}, "The face selector was not added, see the console")

        if root is not None:
            root[MINI_FIXED_PROPERTY] = 1
        self.report({'INFO'}, "Mini umamusume model fixed - press Outlines for its line")
        return {'FINISHED'}

    def fixblush(self, mesh_objs):
        # 查找以_cheek结尾的网格对象
        cheek_obj = None
        for obj in mesh_objs:
            if obj.type == 'MESH' and '_cheek' in obj.name:
                cheek_obj = obj
                break

        if cheek_obj:
            cheek_obj.visible_shadow = False
            # 获取第一个材质
            if cheek_obj.data.materials:
                mat = cheek_obj.data.materials[0]
                nodes = mat.node_tree.nodes

                multiply_node = nodes.new(type='ShaderNodeMixRGB')
                multiply_node.blend_type = 'MULTIPLY'
                multiply_node.inputs['Fac'].default_value = 1.0
                multiply_node.inputs['Color2'].default_value = (1, 0.799104, 0.597202, 1)
                multiply_node.use_clamp = True

                gradient_node = nodes.new(type='ShaderNodeValToRGB')
                gradient_node.color_ramp.elements[0].color = (1, 1, 1, 1)
                gradient_node.color_ramp.elements[0].position = 0.85
                gradient_node.color_ramp.elements[1].color = (0, 0, 0, 1)

                # 查找基础纹理节点
                mmd_base_tex_node = None
                for node in nodes:
                    if 'mmd_base' in node.name:
                        mmd_base_tex_node = node
                        break
                if mmd_base_tex_node:
                    mmd_base_tex_node.image.alpha_mode = 'PREMUL'
                    mat.node_tree.links.new(mmd_base_tex_node.outputs['Color'], multiply_node.inputs['Color1'])
                    mat.node_tree.links.new(mmd_base_tex_node.outputs['Color'], gradient_node.inputs['Fac'])

                # 查找MMD着色器节点
                mmd_shader_node = None
                for node in nodes:
                    if 'mmd_sh' in node.name:
                        mmd_shader_node = node
                        break
                if mmd_base_tex_node:
                    mat.node_tree.links.new(multiply_node.outputs['Color'], mmd_shader_node.inputs['Base Tex'])
                    mat.node_tree.links.new(gradient_node.outputs['Color'], mmd_shader_node.inputs['Base Alpha'])
        else:
            print("ERROR: cheek object not found in mini umamusume model")

    def fixnormal(self, mesh_objs, context):
        # 设置mouth对象为活动项
        mouth_obj= None
        for obj in mesh_objs:
            if obj.type == 'MESH' and '_mouth' in obj.name:
                mouth_obj = obj
                break

        # 进入编辑模式，全选顶点，按松散块分离
        context.view_layer.objects.active = mouth_obj
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.separate(type='LOOSE')

        # 删除: the piece `separate` just made, when there was one - a mouth in a single island makes none, and an
        # empty selection here used to raise IndexError out of the whole operator.
        bpy.ops.object.mode_set(mode='OBJECT')
        if context.selected_objects:
            bpy.data.objects.remove(context.selected_objects[-1], do_unlink=True)
        # The removal can be the mouth object itself, which leaves the caller's list holding a dead reference: every
        # read of it raises `ReferenceError`, so the survivors are what this hands back.
        live = []
        for obj in mesh_objs:
            try:
                obj.name
            except ReferenceError:
                continue
            live.append(obj)
        mesh_objs = live

        # 合并eye和face对象
        for obj in mesh_objs:
            if obj.type == 'MESH' and '_eye' in obj.name:
                obj.select_set(True)
            if obj.type == 'MESH' and '_face0' in obj.name:
                context.view_layer.objects.active = obj
                obj.select_set(True)
        bpy.ops.object.join()
        face_obj = context.active_object

        # 删除顶点
        bpy.ops.object.mode_set(mode="EDIT")
        mesh = bmesh.from_edit_mesh(face_obj.data)
        mesh.verts.ensure_lookup_table()
        face_materials = {index for index, material in enumerate(face_obj.data.materials)
                          if material and "face0" in material.name}
        mouth_to_face = face_obj.matrix_world.inverted() @ mouth_obj.matrix_world
        mouth_points = [mouth_to_face @ vert.co for vert in mouth_obj.data.vertices]
        eye_ring, residue = face0_verts_to_delete(mesh, face_materials, mouth_points)
        bpy.ops.mesh.select_all(action='DESELECT')
        for vert in eye_ring | residue:
            vert.select = True
        mesh.select_flush_mode()
        bmesh.update_edit_mesh(face_obj.data)
        if eye_ring or residue:
            bpy.ops.mesh.delete(type='VERT')
        bpy.ops.object.mode_set(mode='OBJECT')

        print(f"Fix mini: deleted {len(eye_ring)} eye-ring vertices of {len(FIXMINI_EYE_RING_UVS)} named "
              f"and {len(residue)} mouth-residue vertices from {len(face_materials)} face material(s)")
        if len(eye_ring) != len(FIXMINI_EYE_RING_UVS):
            self.report({'WARNING'}, "Mini face: %d of the %d eye-ring vertices found - this face0 is a layout the "
                                     "ring list does not cover, so the eyes are left as the export wrote them"
                                     % (len(eye_ring), len(FIXMINI_EYE_RING_UVS)))

        # 合并mouth和face对象
        mouth_obj.select_set(True)
        bpy.ops.object.join()

        # 按距离合并顶点
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.remove_doubles(threshold=0.0001)

        # 重新计算外侧法向
        bpy.ops.mesh.normals_make_consistent(inside=False)

        # 平滑矢量
        bpy.ops.mesh.smooth_normals()

    def fixuv(self, context):

        face_obj = context.active_object       

        # 查找mouth材质的索引
        mouth_mat_index = None
        for idx, mat in enumerate(face_obj.data.materials):
            if mat and "mouth" in mat.name:
                mouth_mat_index = idx
                break
        
        if mouth_mat_index is None:
            self.report({'ERROR'}, "Mouth material not found")
            return {'CANCELLED'}
        
        bm = bmesh.from_edit_mesh(face_obj.data)
        uv_layer = bm.loops.layers.uv.active
        
        if not uv_layer:
            self.report({'ERROR'}, "No active UV layer found")
            return {'CANCELLED'}

        # 选择指定材质的面
        bpy.ops.mesh.select_all(action='DESELECT')
        for face in bm.faces:
            face.select = (face.material_index == mouth_mat_index)     
        
        # 变换UV
        for face in bm.faces:
            if face.select:
                for loop in face.loops:
                    loop[uv_layer].uv.y += 1.77 / 2
                    loop[uv_layer].uv.x -= 0.804
                    loop[uv_layer].uv.x *= 1.8

        for face in bm.faces:
            face.select = False
        bmesh.update_edit_mesh(face_obj.data)

    @staticmethod
    def uppermost(obj):
        """The top of the object's parent chain, which is where the model's own meshes hang from."""
        while obj is not None and obj.parent is not None:
            obj = obj.parent
        return obj

    @staticmethod
    def select_only(context, objects):
        """Make `objects` the whole selection, with the first of them active - and nothing else in the file.

        The steps below hand a selection to `mmd_tools.separate_by_materials`, and it separates whatever is selected:
        in a file holding two minis, a selection left over from the other one has this run separate, join and delete
        the other model's parts.
        """
        for obj in context.view_layer.objects:
            if obj.select_get():
                obj.select_set(False)
        objects = [obj for obj in objects if obj is not None]
        for obj in objects:
            obj.select_set(True)
        if objects:
            context.view_layer.objects.active = objects[0]
        return objects

    def model_meshes(self, context, root):
        """Every mesh of the model under `root`, or - only when `root` yields none - whatever is selected."""
        found = []

        def add(obj):
            try:
                if obj.type == 'MESH' and obj not in found and getattr(obj, "mmd_type", "NONE") == "NONE":
                    found.append(obj)
            except ReferenceError:
                pass

        def walk(obj):
            add(obj)
            for child in obj.children:
                walk(child)

        try:
            if root is not None:
                walk(root)
        except ReferenceError:
            pass
        if found:
            return found
        for obj in list(context.selected_objects) + [context.active_object]:
            if obj is not None:
                add(obj)
        return found

    def spliteyes(self, context, root):
        """Split each eye object at its own middle into a left and a right, with a material copy per side.

        One eye object per side is what makes a side's texture editable on its own: while both halves share a
        material, every texel painted for the left eye is painted on the right one too. An object already named
        `_L` / `_R` is skipped, because a second run would halve each half again.

        The parts come from the model's own hierarchy, not from the selection: `bpy.ops.object.select_all()`
        defaults to `TOGGLE`, so after the steps before this one the selection is whatever they left, and the
        eye is regularly not in it.
        """
        eyes = [obj for obj in self.model_meshes(context, root)
                if "_eye" in obj.name.lower() and obj.data.materials
                and not obj.name.endswith(("_L", "_R"))]
        copies = {}
        split = 0
        for obj in eyes:
            bpy.ops.object.select_all(action='DESELECT')
            context.view_layer.objects.active = obj
            obj.select_set(True)
            bpy.ops.object.mode_set(mode='EDIT')
            mesh = bmesh.from_edit_mesh(obj.data)
            mesh.faces.ensure_lookup_table()
            centres = [(obj.matrix_world @ face.calc_center_median()).x for face in mesh.faces]
            if len(centres) < 2 or max(centres) - min(centres) < 1e-4:
                bpy.ops.object.mode_set(mode='OBJECT')
                continue
            middle = (max(centres) + min(centres)) / 2.0
            for face, centre in zip(mesh.faces, centres):
                face.select_set(centre > middle)
            mesh.select_flush_mode()
            bmesh.update_edit_mesh(obj.data)
            before = set(bpy.data.objects)
            bpy.ops.mesh.separate(type='SELECTED')
            bpy.ops.object.mode_set(mode='OBJECT')
            created = [item for item in bpy.data.objects if item not in before and item.type == 'MESH']
            if not created:
                continue
            base = obj.name
            obj.name = base + "_L"
            for new in created:
                new.name = base + "_R"
                for index, material in enumerate(new.data.materials):
                    if material is None:
                        continue
                    if material not in copies:
                        copy = material.copy()
                        copy.name = material.name + "_R"
                        copies[material] = copy
                    new.data.materials[index] = copies[material]
            split += 1
        for material in copies:
            if not material.name.endswith("_L"):
                material.name = material.name + "_L"
        bpy.ops.object.select_all(action='DESELECT')
        print(f"Fix mini: split {split} eye object(s) into L/R, {len(copies)} material(s) copied per side")
        return split


    def addfaceselector(self, meshes):
        """Point each of this model's face parts at the atlas classifier, one `Type` per material.

        `Uma_Utils.blend` carries `MiniUma Face Selector`, a 37-node classifier that picks the right region of the
        face atlas from a part's own UVs, so the eyes, mouth and brows sample their own pages instead of the skin
        disc. The group is appended into the file rather than linked: the model has to keep working when the add-on
        does not.

        The materials come from `meshes`, this model's own parts, and not from `bpy.data.materials`: every mini in a
        file wears the same `_eye` / `_mouth` / `_mayu` names, so a file-wide pass gives each *other* mini a second
        selector every time one of them is fixed. A material that already carries one is refreshed in place.
        """
        from . import ShaderManifest

        group_name = "MiniUma Face Selector"
        face_types = (("_eye", 1), ("_mouth", 2), ("_mayu", 3))

        group = bpy.data.node_groups.get(group_name)
        if group is None:
            blend_file = ShaderManifest.blend_path(FIXMINI_SELECTOR_BLEND)
            try:
                with bpy.data.libraries.load(blend_file, link=False) as (data_from, data_to):
                    if group_name in data_from.node_groups:
                        data_to.node_groups = [group_name]
            except Exception as error:                   # noqa: BLE001 - a missing library is reported below
                print(f"Fix mini: could not read {FIXMINI_SELECTOR_BLEND}: {error}")
                return 0
            group = bpy.data.node_groups.get(group_name)
        if group is None:
            print(f"Fix mini: {group_name} is not in {FIXMINI_SELECTOR_BLEND}")
            return 0

        materials = []
        for mesh in meshes:
            for slot in mesh.material_slots:
                if slot.material is not None and slot.material not in materials:
                    materials.append(slot.material)

        added = refreshed = 0
        for material in materials:
            if material.node_tree is None:
                continue
            face_type = next((kind for key, kind in face_types if key in material.name), None)
            if face_type is None:
                continue
            nodes, links = material.node_tree.nodes, material.node_tree.links
            tex_uv = next((node for node in nodes if 'mmd_tex_uv' in node.name), None)
            if tex_uv is None:
                tex_uv = next((node for node in nodes if node.type == 'GROUP' and node.node_tree
                               and 'MMDTexUV' in node.node_tree.name), None)
            base_tex = next((node for node in nodes if 'mmd_base' in node.name), None)
            if base_tex is None:
                base_tex = next((node for node in nodes if node.type == 'TEX_IMAGE'), None)
            if tex_uv is None or base_tex is None:
                print(f"Fix mini: {material.name} has no MMDTexUV or Base Tex node")
                continue
            selector = next((node for node in nodes if node.type == 'GROUP' and node.node_tree is not None
                             and node.node_tree.name.startswith(group_name)), None)
            if selector is None:
                selector = nodes.new('ShaderNodeGroup')
                # The tree first: a group node that has none has no sockets, so a link made before this raises
                # `IndexError: index 0 out of range, size 0`.
                selector.node_tree = group
                selector.location = (base_tex.location.x - 240, base_tex.location.y - 120)
                links.new(tex_uv.outputs['Base UV'], selector.inputs[0])
                links.new(selector.outputs[0], base_tex.inputs['Vector'])
                added += 1
            else:
                selector.node_tree = group
                refreshed += 1
            selector.inputs[1].default_value = 0
            selector.inputs[2].default_value = face_type
        print(f"Fix mini: added face selector to {added} material(s), refreshed {refreshed}")
        return added + refreshed

    def sealfaceoutline(self, context, meshes, material):
        """The sealed face copy, from `seal_mini_face_outline`."""
        return seal_mini_face_outline(context, meshes, material)



#: Input indices of `MiniUma Face Selector`: the uv to classify, the face index within that region, and which face part
#: it is (1 eye, 2 mouth, 3 brows).
FACE_SELECTOR_INPUTS = (0, 1, 2)
FACE_SELECTOR_TYPES = (("_eye", 1), ("_mouth", 2), ("_mayu", 3))


def face_selector_group():
    """`MiniUma Face Selector` out of `Uma_Utils.blend`, appended into the file - the same group `Fix mini` uses."""
    from . import ShaderManifest

    group = bpy.data.node_groups.get(FIXMINI_SELECTOR_GROUP)
    if group is not None:
        return group
    blend_file = ShaderManifest.blend_path(FIXMINI_SELECTOR_BLEND)
    try:
        with bpy.data.libraries.load(blend_file, link=False) as (data_from, data_to):
            if FIXMINI_SELECTOR_GROUP in data_from.node_groups:
                data_to.node_groups = [FIXMINI_SELECTOR_GROUP]
    except Exception as error:                               # noqa: BLE001 - reported, never raised
        print(f"Fix mini: could not read {FIXMINI_SELECTOR_BLEND}: {error}")
        return None
    return bpy.data.node_groups.get(FIXMINI_SELECTOR_GROUP)


def restore_face_selector(meshes):
    """Put the face-atlas classifier back into a mini's **shaded** face materials, and say how many it wired.

    `Fix mini` appends `MiniUma Face Selector` *inside* each face material, and a `Shading` pass replaces those
    materials with copies of the shader library's master - so the classifier leaves with the material it lived in and
    the eyes, mouth and brows go back to sampling the skin disc. That is the "face controller is wiped by a shading
    pass" report.

    The wiring differs from `addfaceselector`, which is why this is a function of its own: a shaded material has no
    `mmd_tex_uv` to hang the classifier off, and its map nodes take the default UV, so the classifier needs a UV source
    of its own. A `UV Map` node is added for the mesh's first UV layer, the classifier sits between it and every image
    node in the material - the shape mmd's own `mmd_tex_uv` had, one level in.
    """
    group = face_selector_group()
    if group is None:
        return 0

    wired = 0
    seen = set()
    for mesh_obj in meshes:
        uv_name = mesh_obj.data.uv_layers[0].name if mesh_obj.data.uv_layers else ""
        for slot in mesh_obj.material_slots:
            material = slot.material
            if material is None or material in seen or material.node_tree is None:
                continue
            face_type = next((kind for key, kind in FACE_SELECTOR_TYPES if key in material.name), None)
            if face_type is None:
                continue
            seen.add(material)
            nodes, links = material.node_tree.nodes, material.node_tree.links
            images = [node for node in nodes if node.type == 'TEX_IMAGE']
            if not images:
                continue                                    # nothing reads a map, so there is nothing to remap
            selector = next((node for node in nodes if node.type == 'GROUP' and node.node_tree is not None
                             and node.node_tree.name.startswith(FIXMINI_SELECTOR_GROUP)), None)
            uv_node = next((node for node in nodes if node.type == 'UVMAP'), None)
            if uv_node is None:
                uv_node = nodes.new('ShaderNodeUVMap')
                uv_node.uv_map = uv_name
                uv_node.location = (images[0].location.x - 460, images[0].location.y - 200)
            if selector is None:
                selector = nodes.new('ShaderNodeGroup')
                # The tree first: a group node with none has no sockets, and a link made before that raises IndexError.
                selector.node_tree = group
                selector.location = (images[0].location.x - 240, images[0].location.y - 120)
            else:
                selector.node_tree = group
            if not selector.inputs[FACE_SELECTOR_INPUTS[0]].is_linked:
                links.new(uv_node.outputs['UV'], selector.inputs[FACE_SELECTOR_INPUTS[0]])
            selector.inputs[FACE_SELECTOR_INPUTS[1]].default_value = 0
            selector.inputs[FACE_SELECTOR_INPUTS[2]].default_value = face_type
            for image in images:
                # Only the maps this material feeds from the uv: a map wired to something else keeps its own source.
                socket = image.inputs['Vector']
                if socket.is_linked and socket.links[0].from_node is not selector:
                    continue
                for link in list(socket.links):
                    links.remove(link)
                links.new(selector.outputs[0], socket)
            wired += 1
    return wired
