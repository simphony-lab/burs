"""Automatic checks of the motion, without rendering: python check.py s3
Jerks and teleports of heads and hands, people inside each other, heads in the lens, hands that miss their target."""
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import film as F  # noqa: E402


def runs(ix):
    out = []
    for i in ix:
        if out and i - out[-1][1] <= 3:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def main(scene):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    F.food.reset()
    st = F.Film(scene)
    F.BUILD[scene](st)
    st.cams.sort(key=lambda c: c.t0)
    st.solve()
    n = st.n
    keep = np.zeros(n, bool)
    for a, b in st.plan.kept():
        keep[a - 1:b] = True
    inner = keep.copy()                                  # both neighbours are shown as well
    inner[1:-1] = keep[1:-1] & keep[:-2] & keep[2:]
    inner[[0, -1]] = False
    gone = {q.name: getattr(q, "gone", None) for q in st.actors.values()}
    vis = {k: (np.ones(n, bool) if g is None else np.arange(n) < g * 24) for k, g in gone.items()}
    for a in st.actors.values():
        ok = inner & vis[a.name]
        for bn, vmax, amax in (("Head", 0.13, 0.055), ("L Hand", 0.24, 0.13), ("R Hand", 0.24, 0.13), ("Pelvis", 0.11, 0.045)):
            p = a.P[bn] if bn in a.P else a.pel
            v = np.zeros(n)
            v[1:] = np.linalg.norm(np.diff(p, axis=0), axis=1)
            ac = np.zeros(n)
            ac[1:-1] = np.linalg.norm(p[2:] - 2 * p[1:-1] + p[:-2], axis=1)
            for i, j in runs(np.nonzero(((v > vmax) | (ac > amax)) & ok)[0]):
                print(f"JERK {a.name:8s} {bn:7s} t={i / 24:.2f}-{j / 24:.2f} v={v[i:j + 1].max() * 24:.1f} m/s a={ac[i:j + 1].max() * 100:.0f} cm")
        for m in a.miss:
            i = int(m[0] * 24)
            if i < n and keep[i] and m[2] > 0.06:
                print("MISS", a.name, *m)
    A = list(st.actors.values())
    for i, a in enumerate(A):
        for b in A[i + 1:]:
            d = np.linalg.norm(a.pel[:, :2] - b.pel[:, :2], axis=1)
            both = keep & vis[a.name] & vis[b.name]
            for x, y in runs(np.nonzero((d < 0.30) & both)[0]):
                print(f"CLASH {a.name} {b.name} t={x / 24:.2f}-{y / 24:.2f} d={d[x:y + 1].min():.2f}")
    for c in st.cams:
        pos, q, lens, dist = c.solve(n)
        i0, i1 = int(c.t0 * 24), min(n - 1, int(c.t1 * 24))
        for a in A:
            d = np.linalg.norm(a.PG["Head"] - pos, axis=1)
            w = np.zeros(n, bool)
            w[i0:i1] = True
            for x, y in runs(np.nonzero((d < 0.45) & w & keep & vis[a.name])[0]):
                print(f"LENS {c.sid} {a.name} t={x / 24:.2f}-{y / 24:.2f} d={d[x:y + 1].min():.2f}")
        v = np.linalg.norm(np.diff(pos[i0:i1 + 1], axis=0), axis=1) * 24
        k = keep[i0:i1]
        if len(v) and (v * k).max() > 2.2:
            j = int((v * k).argmax())
            print(f"FAST CAMERA {c.sid} t={(i0 + j) / 24:.2f} {v[j]:.1f} m/s")
        for tb in np.arange(c.t0, c.t1, 1 / 24)[:1]:
            pass
    print("DONE", scene, n, "frames", len(A), "people")


if __name__ == "__main__":
    main(sys.argv[1])
