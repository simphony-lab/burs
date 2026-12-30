"""Repairs finished pieces without rendering them as a whole: new lips (only pieces from before the new dub) and hats of the right size.
In the first pieces a hat could be 3 % too large; which hats are is found by comparing the old frames with both sizes.
The scene is built once. After its own piece the program goes on with other pieces of the same scene that nobody has repaired yet
(data/repairs.json, fixed/) and pushes them itself, for about 17 minutes.

    python fix.py <pieces folder> <out folder> s4_00095_00125 <new lips 0|1> [only]"""
import json
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import film as F  # noqa: E402
import patch as T  # noqa: E402
import people as P  # noqa: E402
import render as R  # noqa: E402

W, H = T.W, T.H


def open_scene(scene):
    """F.build without the baking, and with both sizes of every hat."""
    P.BOTH = True
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 24
    F.food.reset()
    st = F.Film(scene)
    F.BUILD[scene](st)
    st.cams.sort(key=lambda c: c.t0)
    st.solve()
    st.base = (set(bpy.data.actions), set(bpy.data.objects), {k: [b.value for b in k.key_blocks] for k in bpy.data.shape_keys})
    R.setup(scene, (W, H), R.SPP)
    r = bpy.context.scene.render
    r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGB"
    r.use_border, r.use_crop_to_border = True, False
    return st


def bake(st, a, b):
    """The keys of the piece before go away completely, so nothing of it can hold on."""
    acts, obs, keys = st.base
    for x in [x for x in bpy.data.objects if x not in obs]:
        bpy.data.objects.remove(x, do_unlink=True)
    for x in [x for x in bpy.data.actions if x not in acts]:
        bpy.data.actions.remove(x)
    for k, v in keys.items():
        for q, w in zip(k.key_blocks, v):
            if q.value != w:
                q.value = w
    st.finish(a, b)
    for x in st.actors.values():                     # the animated hat has keys for its visibility, here the visibility is ours
        for o in getattr(x.p, "big", []) + getattr(x.p, "small", []):
            ad = o.animation_data
            for ly in ad.action.layers if ad and ad.action else ():
                for sp in ly.strips:
                    for cb in sp.channelbags:
                        for fc in [fc for fc in cb.fcurves if fc.data_path == "hide_render"]:
                            cb.fcurves.remove(fc)
            o.hide_render = o in x.p.big


def main(st, src, dst, name, lips):
    t = time.time()
    os.makedirs(dst, exist_ok=True)
    sc_, a, b = name.split("_")
    a, b = int(a), int(b)
    load = lambda k: json.load(open(os.path.join(os.path.dirname(HERE), "data", f"{k}_{sc_}.json")))
    faces, hats = load("faces") if lips else {}, load("hats")
    out, tmp = os.path.join(dst, name + ".mp4"), os.path.join(dst, name + ".tmp.png")
    im = T.decode(os.path.join(src, name + ".mp4"))
    was = im.copy()
    assert len(im) == b - a + 1, (name, len(im))
    bake(st, a, b)
    sc = bpy.context.scene
    hatted = [x.p for x in st.actors.values() if hasattr(x.p, "big")]
    now_big, made = [None], [0]

    def shot(f, q, big=False):
        r = sc.render
        if now_big[0] != big:
            for p in hatted:
                for o in p.big:
                    o.hide_render = not big
                for o in p.small:
                    o.hide_render = big
            now_big[0] = big
        if sc.frame_current != f:
            sc.frame_set(f)
        made[0] += 1
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = q[0] / W, q[2] / W, 1 - q[3] / H, 1 - q[1] / H
        r.filepath = tmp
        bpy.ops.render.render(write_still=True)
        return np.asarray(Image.open(tmp).convert("RGB"), np.float32)[q[1]:q[3], q[0]:q[2]]

    def shots(f, qs, big=False):
        """Several places of one frame; near ones in one go, starting a render costs more than some extra pixels."""
        left, res = list(range(len(qs))), {}
        while left:
            grp, u = [left.pop(0)], None
            u = list(qs[grp[0]])
            ar = lambda q: (q[2] - q[0]) * (q[3] - q[1])
            for j in list(left):
                v = [min(u[0], qs[j][0]), min(u[1], qs[j][1]), max(u[2], qs[j][2]), max(u[3], qs[j][3])]
                if ar(v) < 1.15 * (ar(u) + ar(qs[j])) + 0.03 * W * H:
                    u = v
                    grp.append(j)
                    left.remove(j)
            g = shot(f, u, big)
            for j in grp:
                q = qs[j]
                res[j] = g[q[1] - u[1]:q[3] - u[1], q[0] - u[0]:q[2] - u[0]]
        return [res[j] for j in range(len(qs))]

    # the piece was rendered by two processes, each with its own luck: look at every hat twice in both halves
    n = b - a + 1
    half = [(a, a + round(n / 2) - 1), (a + round(n / 2), b)]
    probe = {}
    for h, (x, y) in enumerate(half):
        names = sorted({w for f in range(x, y + 1) for w in hats.get(str(f), {})})
        at = [x + (y - x) // 4, x + (3 * (y - x)) // 4]
        for who in names:
            fr = [f for f in range(x, y + 1) if who in hats.get(str(f), {})]
            both = [f for f in at if f in fr] or [fr[len(fr) // 2]]
            for f in both:
                q = T.boxes([hats[str(f)][who]])
                if q:
                    probe.setdefault(f, []).append((h, who, q[0]))
    res = {}
    big = {f: shots(f, [q for _, _, q in v], True) for f, v in sorted(probe.items())}
    for f, v in sorted(probe.items()):
        for (h, who, q), g, s in zip(v, big[f], shots(f, [q for _, _, q in v])):
            o = im[f - a, q[1]:q[3], q[0]:q[2]].astype(np.float32)
            m = np.abs(s - g).max(-1) > 14                             # only where the two sizes differ
            if m.sum() < 12:
                continue
            e = res.setdefault((h, who), [0.0, 0.0, 0])
            e[0] += float(np.abs(s - o).mean(-1)[m].sum())
            e[1] += float(np.abs(g - o).mean(-1)[m].sum())
            e[2] += int(m.sum())
    wrong = {k for k, (s, g, m) in res.items() if g < s}
    said = " ".join(f"{who}{h}:{s / m:.0f}/{g / m:.0f}" for (h, who), (s, g, m) in sorted(res.items()))
    todo, diff = {}, []
    for f in range(a, b + 1):
        h = 0 if f <= half[0][1] else 1
        q = T.boxes(list(faces.get(str(f), [])) + [v for w, v in hats.get(str(f), {}).items() if (h, w) in wrong])
        if q:
            todo[f] = q
    for f, qs in todo.items():
        for q, s in zip(qs, shots(f, qs)):
            o = im[f - a, q[1]:q[3], q[0]:q[2]].astype(np.float32)
            w = T.feather(q)
            diff.append(float(np.abs(s - o)[np.broadcast_to((w < 0.5) & (w > 0), s.shape)].mean()))
            im[f - a, q[1]:q[3], q[0]:q[2]] = np.clip(o * (1 - w) + s * w + 0.5, 0, 255).astype(np.uint8)
    if os.path.exists(tmp):
        os.remove(tmp)
    if todo:
        T.encode(im, out + ".tmp.mp4")
        now, mask = T.decode(out + ".tmp.mp4"), np.ones((len(im), H, W), bool)
        for f, qs in todo.items():
            for q in qs:
                mask[f - a, q[1]:q[3], q[0]:q[2]] = False
        off = (now.astype(np.int16) - was)[mask]                       # outside nothing may have changed
        assert abs(off.mean()) < 0.25 and np.abs(off).mean() < 1.6, (name, off.mean(), np.abs(off).mean())
        os.replace(out + ".tmp.mp4", out)
    return "%s %s frames %d | small/large %s | edge %.1f max %.1f | %d renders %.0f s" % (
        "FIXED" if todo else "FINE", name, len(todo), said, np.mean(diff) if diff else 0, np.max(diff) if diff else 0, made[0], time.time() - t)


def save(name, note, new):
    """Push of a repaired piece; several programs on one machine take turns."""
    import fcntl
    import worker as K
    with open(os.path.join(K.WORK, "push.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        c = name.split("_")
        K.push((c[0], int(c[1]), int(c[2])), "fix", new if note.startswith("FIXED") else K.src_of(name), note)


def others(scene, mine):
    """The next piece of this scene that still waits, as a file on the disk."""
    import worker as K
    K.have()
    left = [(n, v) for n, v in K.broken().items() if n.startswith(scene) and n not in mine]
    if not left:
        return None
    n, v = random.choice(left)
    os.makedirs(os.path.dirname(K.src_of(n)), exist_ok=True)
    with open(K.src_of(n), "wb") as f:
        f.write(subprocess.run(["git", "show", f"FETCH_HEAD:{K.OUT}/{n}.mp4"], cwd=K.REPO, capture_output=True, check=True).stdout)
    return n, v


if __name__ == "__main__":
    t0 = time.time()
    random.seed(os.getpid() * 7919 + int(t0 * 1000))                  # every machine takes the pieces in another order
    src_, dst_, n_, l_ = sys.argv[1:5]
    stage = open_scene(n_[:2])
    print("scene", n_[:2], "%.0f s" % (time.time() - t0), flush=True)
    s_ = main(stage, src_, dst_, n_, l_ == "1")
    print(s_, flush=True)
    if len(sys.argv) < 6:
        save(n_, s_, os.path.join(dst_, n_ + ".mp4"))
        mine_ = {n_}
        while time.time() - t0 < 1020:
            job = others(n_[:2], mine_)
            if not job:
                break
            mine_.add(job[0])
            import worker as K_
            s_ = main(stage, os.path.dirname(K_.src_of(job[0])), dst_, *job)
            print("MORE", s_, flush=True)
            save(job[0], s_, os.path.join(dst_, job[0] + ".mp4"))
