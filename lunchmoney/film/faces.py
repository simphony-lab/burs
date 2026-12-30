"""Where the faces of the people who talk are in the picture: data/faces_<scene>.json = {frame: [[x0, y0, x1, y1], ...]} in parts of the
frame (y from the top). Used by patch.py after a new dub: only these places have to be rendered again.
data/hats_<scene>.json = {frame: {name: box}}: every hat that is not tiny in the picture.

    python faces.py s1 [s2 ...]"""
import json
import os
import sys

os.environ["LITE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy  # noqa: E402
import numpy as np  # noqa: E402

import film as F  # noqa: E402
import motion as M  # noqa: E402

FPS, ASP = 24, 1280 / 720
F.LITE = True


def run(scene):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 24
    F.food.reset()
    st = F.Film(scene)
    F.BUILD[scene](st)
    st.cams.sort(key=lambda c: c.t0)
    st.solve()
    n = st.n
    shown = {f for a, b in st.plan.kept() for f in range(a, b + 1)}
    cams = {}
    out, lines = {}, []
    for name, a in st.actors.items():
        eye = a.eye()
        for (env, al, t0), (env0, al0, t00) in zip(a.lips, a.talk):
            lo = min(t0 + al[0][1], t00) - 0.25
            hi = max(t0 + al[-1][2], t00 + len(env0) / FPS) + 0.30
            k = 0
            for i in range(max(0, int(lo * FPS)), min(n - 1, int(hi * FPS) + 1) + 1):
                if i + 1 not in shown:
                    continue
                c = st.shot_of(i / FPS)
                if c.sid not in cams:
                    cams[c.sid] = c.solve(n)
                pos, q, lens, _ = cams[c.sid]
                fw = M.qrot(a.W["Head"][i:i + 1], a.rest["Head"].T @ np.array([0, -1.0, 0]))[0]
                up = M.qrot(a.W["Head"][i:i + 1], a.rest["Head"].T @ np.array([0, 0, 1.0]))[0]
                m = eye[i] - up * 0.035 - fw * 0.02                   # middle of the face
                d = m - pos[i]
                qi = q[i] * np.array([1, -1, -1, -1])
                v = M.qrot(qi[None], d)[0]
                z = -v[2]
                if z < 0.15 or float(fw @ -d) / np.linalg.norm(d) < -0.45:
                    continue                                          # behind the camera or seen from the back
                s = lens[i] / 36 / z
                x, y, r = 0.5 + v[0] * s, 0.5 - v[1] * s * ASP, 0.150 * s
                b = [x - r, y - r * ASP, x + r, y + r * ASP]
                if b[2] < 0.005 or b[0] > 0.995 or b[3] < 0.005 or b[1] > 0.995 or r * 1280 < 7:
                    continue
                out.setdefault(i + 1, []).append([round(float(np.clip(w, 0, 1)), 4) for w in b])
                k += 1
            lines.append((round(t0, 2), name, k))
    json.dump(out, open(os.path.join(os.path.dirname(HERE), "data", f"faces_{scene}.json"), "w"))
    hats = {}
    C = np.array([(x, y, z) for x in (-0.14, 0.14) for y in (-0.19, 0.17) for z in (-0.03, 0.19)])       # visor, back of the head, rim, top of the hat, from the eyes
    who = []
    for name, a in st.actors.items():
        if not any(o.name.split(".")[0].endswith(("_cap", "_hatbase", "_beanie")) for o in a.p.parts):
            continue
        eye, k, gone = a.eye(), 0, getattr(a, "gone", None)
        for f in sorted(shown):
            i = f - 1
            if gone is not None and i / FPS > gone:
                continue
            c = st.shot_of(i / FPS)
            if c.sid not in cams:
                cams[c.sid] = c.solve(n)
            pos, q, lens, _ = cams[c.sid]
            pts = eye[i] + M.qrot(np.repeat(a.W["Head"][i:i + 1], 8, 0), C @ a.rest["Head"]) * a.s
            v = M.qrot(np.repeat((q[i] * np.array([1, -1, -1, -1]))[None], 8, 0), pts - pos[i])
            z = -v[:, 2]
            if z.max() < 0.1 or 1280 * lens[i] / 36 / max(z.mean(), 0.1) < 100:
                continue
            z = np.maximum(z, 0.06)
            x, y = 0.5 + v[:, 0] * lens[i] / 36 / z, 0.5 - v[:, 1] * lens[i] / 36 / z * ASP
            mx = 0.13 * (x.max() - x.min()) + 3 / 1280
            b = [x.min() - mx, y.min() - mx * ASP, x.max() + mx, y.max() + mx * ASP]
            if b[2] < 0.004 or b[0] > 0.996 or b[3] < 0.004 or b[1] > 0.996:
                continue
            hats.setdefault(f, {})[name] = [round(float(np.clip(w, 0, 1)), 4) for w in b]
            k += 1
        who.append((name, k))
    json.dump(hats, open(os.path.join(os.path.dirname(HERE), "data", f"hats_{scene}.json"), "w"))
    print("HATS", scene, len(hats), "frames, area %.3f" % float(np.mean([sum((b[2] - b[0]) * (b[3] - b[1]) for b in v.values()) for v in hats.values()])), who, flush=True)


for s in sys.argv[1:]:
    run(s)
