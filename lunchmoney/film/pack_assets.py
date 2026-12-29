"""Builds lunchmoney/film/assets from the Microsoft Rocketbox library (MIT): one people.blend with cleaned rigs and
meshes, JPG textures, clips.npz with parent-relative bone rotations of the mocap clips at 24 fps.

    python pack_assets.py <microsoft-rocketbox checkout> people|clips
"""
import glob
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

RB = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets")
os.makedirs(os.path.join(OUT, "tex"), exist_ok=True)

# id -> (path, texture size)
SRC = {
    "m01": ("Adults/Male_Adult_01", 2048), "m02": ("Adults/Male_Adult_02", 2048), "m03": ("Adults/Male_Adult_03", 1024),
    "m04": ("Adults/Male_Adult_04", 2048), "m05": ("Adults/Male_Adult_05", 1024), "m06": ("Adults/Male_Adult_06", 1024),
    "m07": ("Adults/Male_Adult_07", 1024), "m08": ("Adults/Male_Adult_08", 2048), "m09": ("Adults/Male_Adult_09", 1024),
    "m10": ("Adults/Male_Adult_10", 1024), "m11": ("Adults/Male_Adult_11", 2048), "m12": ("Adults/Male_Adult_12", 1024),
    "m13": ("Adults/Male_Adult_13", 1024), "m16": ("Adults/Male_Adult_16", 2048), "m17": ("Adults/Male_Adult_17", 2048),
    "m20": ("Adults/Male_Adult_20", 2048), "b1": ("Professions/Business_Male_01", 1024),
    "b2": ("Professions/Business_Male_02", 1024), "b3": ("Professions/Business_Male_03", 2048),
    "b6": ("Professions/Business_Male_06", 1024), "med": ("Professions/Medical_Male_01", 2048),
    "del": ("Professions/Delivery_Male_01", 1024), "con": ("Professions/Construction_Male_01", 1024),
    "cm1": ("Children/Male_Child_01", 1024), "cf1": ("Children/Female_Child_01", 1024),
    "f01": ("Adults/Female_Adult_01", 1024), "f02": ("Adults/Female_Adult_02", 1024),
    "f03": ("Adults/Female_Adult_03", 1024), "f04": ("Adults/Female_Adult_04", 1024),
}
KEYS = ["AA_VI_01_PP", "AA_VI_02_FF", "AA_VI_04_DD", "AA_VI_05_KK", "AA_VI_06_CH", "AA_VI_07_SS", "AA_VI_08_nn",
        "AA_VI_09_RR", "AA_VI_10_aa", "AA_VI_11_E", "AA_VI_12_I", "AA_VI_13_O", "AA_VI_14_U",
        "AK_01_BrowDownLeft", "AK_02_BrowDownRight", "AK_03_BrowInnerUp", "AK_04_BrowOuterUpLeft",
        "AK_05_BrowOuterUpRight", "AK_09_EyeBlinkLeft", "AK_10_EyeBlinkRight", "AK_19_EyeSquintLeft",
        "AK_20_EyeSquintRight", "AK_21_EyeWideLeft", "AK_22_EyeWideRight", "AK_25_JawOpen", "AK_30_MouthFrownLeft",
        "AK_31_MouthFrownRight", "AK_36_MouthPressLeft", "AK_37_MouthPressRight", "AK_44_MouthSmileLeft",
        "AK_45_MouthSmileRight", "AK_50_NoseSneerLeft", "AK_51_NoseSneerRight"]


def imp(p):
    b = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=p, use_anim="Animations" in p)
    return [o for o in bpy.data.objects if o not in b]


def textures(aid, d, size):
    from PIL import Image
    for f in sorted(glob.glob(f"{d}/Textures/*.tga")):
        kind = "_".join(os.path.basename(f)[:-4].split("_")[-2:])   # head_color, body_normal, opacity_color ...
        im = Image.open(f)
        s = size if "color" in kind else (size if size == 1024 else 2048)
        if "specular" in kind:
            s = 512 if size == 1024 else 1024
        if "opacity" in kind:
            im.convert("RGBA").resize((1024, 1024), Image.LANCZOS).save(f"{OUT}/tex/{aid}_{kind}.png", optimize=True)
            continue
        im = im.convert("L" if "specular" in kind else "RGB")
        if im.size[0] != s:
            im = im.resize((s, s), Image.LANCZOS)
        im.save(f"{OUT}/tex/{aid}_{kind}.jpg", quality=88 if "color" in kind else 86)


def people():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    from concurrent.futures import ThreadPoolExecutor
    ex = ThreadPoolExecutor(4)
    jobs = []
    for aid, (p, size) in SRC.items():
        d = f"{RB}/Assets/Avatars/{p}"
        n = p.split("/")[-1]
        if not os.path.exists(f"{d}/Export/{n}_facial.fbx"):
            print("missing", aid, p)
            continue
        jobs.append(ex.submit(textures, aid, d, size))
        obs = imp(f"{d}/Export/{n}_facial.fbx")
        arm = [o for o in obs if o.type == "ARMATURE"][0]
        meshes = [o for o in obs if o.type == "MESH"]
        for o in obs:
            if o.type == "MESH":
                mw = o.matrix_world.copy()
                o.parent = None
                o.matrix_world = mw
        if arm.animation_data:
            arm.animation_data_clear()
        for o in obs:
            o.select_set(False)
        for o in [arm] + meshes:
            if o.animation_data:
                o.animation_data_clear()
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        me = meshes[0]
        assert len(meshes) == 1, [m.name for m in meshes]
        kb = me.data.shape_keys.key_blocks
        for k in list(kb)[1:]:
            if k.name not in KEYS:
                me.shape_key_remove(k)
        # bones: strip "Bip01 " / "Bip02 " prefixes (vertex groups follow)
        for b in arm.data.bones:
            nn = b.name.split(" ", 1)[-1] if " " in b.name else b.name
            if b.name != nn:
                old = b.name
                b.name = nn
                if old in me.vertex_groups:
                    me.vertex_groups[old].name = nn
        for i, m in enumerate(me.data.materials):
            kd = "head" if "head" in m.name else "body" if "body" in m.name else "opacity"
            nm = bpy.data.materials.get(kd) or bpy.data.materials.new(kd)
            me.data.materials[i] = nm
        me.name = me.data.name = f"{aid}_mesh"
        arm.name = arm.data.name = f"{aid}_rig"
        for m in me.modifiers:
            if m.type == "ARMATURE":
                m.object = arm
        for o in obs:
            if o not in (arm, me):
                bpy.data.objects.remove(o)
        co = np.array([v.co[:] for v in me.data.vertices])
        print(aid, len(co), "h", round(co[:, 2].max(), 3), "head", round(arm.data.bones["Head"].head_local.z, 3),
              [m.name for m in me.data.materials], flush=True)
    for j in jobs:
        j.result()
    for im in list(bpy.data.images):
        bpy.data.images.remove(im)
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    bpy.ops.outliner.orphans_purge(do_recursive=True) if False else None
    keep = {o for o in bpy.data.objects}
    bpy.data.libraries.write(f"{OUT}/people.blend", keep, compress=True)
    print("saved", os.path.getsize(f"{OUT}/people.blend") / 1e6, "MB")


BODY = ["Pelvis", "Spine", "Spine1", "Spine2", "Neck", "Head"] + \
       [f"{s} {b}" for s in "LR" for b in ("Clavicle", "UpperArm", "Forearm", "Hand", "Finger0", "Finger01", "Finger02",
                                           "Finger1", "Finger11", "Finger12", "Finger2", "Finger21", "Finger22",
                                           "Finger3", "Finger31", "Finger32", "Finger4", "Finger41", "Finger42",
                                           "Thigh", "Calf", "Foot", "Toe0")]


def clips():
    out = {}
    fs = sorted(glob.glob(f"{RB}/Assets/Animations/all_animations_max_motextr_static/m_*.fbx")) + \
        sorted(glob.glob(f"{RB}/Assets/Animations/all_animations_max_motextr_xy/m_walk*.fbx"))
    skip = ("dancing", "newspaper", "headphones", "umbrella", "take_picture", "trolley", "claphands", "cheer", "funny",
            "drunk", "m_run")
    for p in fs:
        name = os.path.basename(p).split(".")[0][2:]
        if any(s in p for s in skip):
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        obs = imp(p)
        arm = [o for o in obs if o.type == "ARMATURE"][0]
        a, b = arm.animation_data.action.frame_range
        n30 = int(b - a) + 1
        n24 = max(2, int((n30 - 1) / 30 * 24) + 1)
        sc = bpy.context.scene
        Q = np.zeros((n24, len(BODY), 4), np.float32)
        X = np.zeros((n24, 3), np.float32)
        for i in range(n24):
            t = a + i / 24 * 30
            sc.frame_set(int(t), subframe=t - int(t))
            mw = arm.matrix_world
            wr = mw.to_3x3().normalized()
            pb = arm.pose.bones
            for j, bn in enumerate(BODY):
                x = pb["Bip01 " + bn]
                m = x.matrix.to_3x3().normalized()
                if x.parent is None:
                    q = (wr @ m).to_quaternion()
                    X[i] = mw @ x.head
                else:
                    q = (x.parent.matrix.to_3x3().normalized().inverted() @ m).to_quaternion()
                if i and Quaternion(Q[i - 1, j]).dot(q) < 0:
                    q.negate()
                Q[i, j] = q
        out[name + "|q"] = Q.astype(np.float16)
        out[name + "|x"] = X
        print(name, n24, X[0].round(3), X[-1].round(3), flush=True)
    out["bones"] = np.array(BODY)
    np.savez_compressed(f"{OUT}/clips.npz", **out)
    print(os.path.getsize(f"{OUT}/clips.npz") / 1e6, "MB")


{"people": people, "clips": clips}[sys.argv[2]]()
