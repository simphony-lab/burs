"""Real two-person motion from the CMU Graphics Lab Motion Capture Database (free for any use), BVH conversion by
B. Hahne -> the same parent-relative 24 fps format as the Rocketbox clips, plus root path and heading, so both people of a
pair keep their true distance.

    python pack_cmu.py <dir with *.bvh>      writes assets/cmu.npz"""
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import motion as M  # noqa: E402

# clip name -> (file, first second, last second); None = everything
CLIPS = {
    "pull_a1": "18_03", "pull_b1": "19_03", "pull_a2": "18_04", "pull_b2": "19_04",
    "elbow_a1": "18_05", "elbow_b1": "19_05", "elbow_a2": "18_06", "elbow_b2": "19_06",
    "quarrel_a1": "18_10", "quarrel_b1": "19_10", "quarrel_a2": "18_11", "quarrel_b2": "19_11",
    "stare_a": "22_18", "stare_b": "23_18", "stare2_a": "22_19", "stare2_b": "23_19", "pound_a": "22_21", "pound_b": "23_21",
    "stand1": "13_01", "stand2": "13_02", "stand3": "13_03", "stand4": "13_05", "stand5": "14_27", "stand6": "14_31", "stand7": "14_32",
    "sitdown1": "75_17", "openbox": "62_19",
}
MAP = {"Pelvis": "Hips", "Spine": "LowerBack", "Spine1": "Spine", "Spine2": "Spine1", "Neck": "Neck1", "Head": "Head"}
for s, S in (("L", "Left"), ("R", "Right")):
    MAP.update({f"{s} Clavicle": f"{S}Shoulder", f"{s} UpperArm": f"{S}Arm", f"{s} Forearm": f"{S}ForeArm", f"{s} Hand": f"{S}Hand",
                f"{s} Thigh": f"{S}UpLeg", f"{s} Calf": f"{S}Leg", f"{s} Foot": f"{S}Foot", f"{s} Toe0": f"{S}ToeBase"})
C = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0.0]])       # BVH (Y up, facing +Z) -> ours (Z up, facing -Y)


def read(path):
    L = open(path).read().split("\n")
    names, par, off, ch = [], [], [], []
    st, i = [], 0
    while not L[i].startswith("MOTION"):
        w = L[i].split()
        if w and w[0] in ("ROOT", "JOINT"):
            names.append(w[1]); par.append(st[-1] if st else -1); off.append(None); ch.append([])
            cur = len(names) - 1
        elif w and w[0] == "End":
            cur = -2
        elif w and w[0] == "{":
            st.append(cur)
        elif w and w[0] == "}":
            st.pop()
        elif w and w[0] == "OFFSET" and st[-1] >= 0:
            off[st[-1]] = [float(x) for x in w[1:]]
        elif w and w[0] == "CHANNELS":
            ch[st[-1]] = w[2:]
        i += 1
    n = int(L[i + 1].split()[1])
    dt = float(L[i + 2].split()[2])
    D = np.array([[float(x) for x in l.split()] for l in L[i + 3:i + 3 + n]])
    return names, par, np.array(off), ch, dt, D


def rot(ax, a):
    a = np.radians(a)
    c, s, o, z = np.cos(a), np.sin(a), np.ones_like(a), np.zeros_like(a)
    m = {"X": [[o, z, z], [z, c, -s], [z, s, c]], "Y": [[c, z, s], [z, o, z], [-s, z, c]], "Z": [[c, -s, z], [s, c, z], [z, z, o]]}[ax]
    return np.moveaxis(np.array(m), -1, 0)


def globals_(names, par, off, ch, D):
    G, P, k = {}, {}, 0
    for j, nm in enumerate(names):
        R = np.repeat(np.eye(3)[None], len(D), 0)
        t = np.repeat(off[j][None], len(D), 0)
        for c in ch[j]:
            v = D[:, k]
            k += 1
            if c.endswith("position"):
                t = t.copy()
                t[:, "XYZ".index(c[0])] = v
            else:
                R = np.einsum("fij,fjk->fik", R, rot(c[0], v))
        if par[j] < 0:
            G[nm], P[nm] = R, t
        else:
            p = names[par[j]]
            G[nm] = np.einsum("fij,fjk->fik", G[p], R)
            P[nm] = P[p] + np.einsum("fij,fj->fi", G[p], t)
    return G, P


def align(a, b):
    """Smallest rotation taking direction a to b."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(a @ b)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


def rest_pose():
    with bpy.data.libraries.load(os.path.join(HERE, "assets", "people.blend")) as (src, dst):
        dst.objects = ["m02_rig"]
    b = dst.objects[0].data.bones
    R = {k: np.array(b[k].matrix_local.to_3x3()) for k in M.BODY}
    H = {k: np.array(b[k].head_local) for k in M.BODY}
    par = {k: (b[k].parent.name if b[k].parent else None) for k in M.BODY}
    return R, H, par


def main(src):
    R, H, par = rest_pose()
    child = {"Pelvis": "Spine", "Spine": "Spine1", "Spine1": "Spine2", "Spine2": "Neck", "Neck": "Head"}
    for s in "LR":
        child.update({f"{s} Clavicle": f"{s} UpperArm", f"{s} UpperArm": f"{s} Forearm", f"{s} Forearm": f"{s} Hand", f"{s} Hand": f"{s} Finger2",
                      f"{s} Thigh": f"{s} Calf", f"{s} Calf": f"{s} Foot", f"{s} Foot": f"{s} Toe0"})
    out = {}
    for name, f in CLIPS.items():
        names, pr, off, ch, dt, D = read(os.path.join(src, f + ".bvh"))
        G, P = globals_(names, pr, off, ch, D)
        kids = {nm: next((names[j] for j in range(len(names)) if pr[j] == i and np.linalg.norm(off[j]) > 1e-6), None) for i, nm in enumerate(names)}
        T0 = {}
        for b, src_b in MAP.items():       # our bone in the T-pose of the recording
            A = np.eye(3)
            if b in child and any(k in b for k in ("Arm", "arm", "Hand", "Thigh", "Calf")):
                k = {"Hand": "Finger2"}.get(b[2:], None)
                kb = kids.get(src_b)
                if kb is not None:
                    d = C @ (P[kb][0] - P[src_b][0])
                    if "Hand" in b:
                        d = C @ (P[src_b][0] - P[src_b.replace("Hand", "ForeArm")][0])
                    A = align(H[child[b]] - H[b], d)
            T0[b] = A @ R[b]
        fi = np.arange(1, len(D) - 1, (1 / 24.0) / dt)
        ix = np.round(fi).astype(int)
        W = {}
        for b, sb in MAP.items():
            g = np.einsum("fij,jk->fik", G[sb][ix], G[sb][0].T)
            W[b] = np.einsum("ij,fjk->fik", C, np.einsum("fij,jk->fik", g, C.T @ T0[b]))
        # heading of the pelvis (forward = -Y)
        fw = np.einsum("fij,j->fi", W["Pelvis"], R["Pelvis"].T @ np.array([0, -1.0, 0]))
        yaw = np.unwrap(np.arctan2(fw[:, 0], -fw[:, 1]))
        leg = P["Hips"][0][1] - min(P["LeftToeBase"][0][1], P["LeftFoot"][0][1])
        k = (0.895 - 0.03) / leg
        x = P["Hips"][ix] @ C.T * k
        foot = np.minimum(P["LeftToeBase"][ix][:, 1], P["RightToeBase"][ix][:, 1])
        x[:, 2] += 0.03 - np.percentile(foot, 5) * k
        Q = np.zeros((len(ix), len(M.BODY), 4))
        for i, b in enumerate(M.BODY):
            if b in W:
                p = par[b]
                while p is not None and p not in W:
                    p = par[p]
                if p is None:
                    Q[:, i] = M.qmul(M.qaxis((0, 0, 1), -yaw), M.m2q(W[b]))
                else:
                    Q[:, i] = M.m2q(np.einsum("fji,fjk->fik", W[p], W[b]))
            else:
                Q[:, i] = M.m2q((R[par[b]].T @ R[b])[None])
        out[name + "|q"] = Q.astype(np.float32)
        out[name + "|x"] = x.astype(np.float32)
        out[name + "|y"] = np.degrees(yaw).astype(np.float32)
        print(name, f, len(ix) / 24.0, "s", "z", x[:, 2].min().round(2), x[:, 2].max().round(2), flush=True)
    np.savez_compressed(os.path.join(HERE, "assets", "cmu.npz"), **out)
    print(os.path.getsize(os.path.join(HERE, "assets", "cmu.npz")) / 1e6, "MB")


if __name__ == "__main__":
    main(sys.argv[1])
