"""Writes data/events.json for the sound mix: every footstep near the camera, hand-off, pat, chair, door... with its
time, distance from the live camera and side of the frame. Taken from the solved animation, so sound and picture agree.

    python events.py [scene ...]"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import film as F  # noqa: E402
import motion as M  # noqa: E402

OUT = os.path.join(os.path.dirname(HERE), "data", "events_{}.json")
log = []


def wrap(name, kind, pick):
    old = getattr(F.Film, name)

    def fn(self, *a, **k):
        log.append((kind, *pick(*a, **k)))
        return old(self, *a, **k)
    setattr(F.Film, name, fn)


wrap("handoff", "money", lambda giver, receiver, t, gs, rs, prop="notes", **k: (t, giver, prop))
wrap("pat", "pat", lambda who, whom, t0, t1, side, n=3: (t0, whom, n))
wrap("fix_hat", "hat", lambda who, t, dur=1.7: (t, who, dur))


def run(scene):
    log.clear()
    st = F.build(scene, 1, 2)
    n, fps = st.n, F.FPS
    pos, fwd, right = np.zeros((n, 3)), np.zeros((n, 3)), np.zeros((n, 3))
    for c in st.cams:
        p, q, _, _ = c.solve(n)
        i0, i1 = max(0, int(round(c.t0 * fps))), min(n, int(round(c.t1 * fps)))
        pos[i0:i1] = p[i0:i1]
        fwd[i0:i1] = M.qrot(q[i0:i1], np.array([0, 0, -1.0]))
        right[i0:i1] = M.qrot(q[i0:i1], np.array([1.0, 0, 0]))

    def where(p, i):
        i = int(np.clip(i, 0, n - 1))
        d = np.asarray(p) - pos[i]
        r = float(np.linalg.norm(d)) + 1e-6
        return round(r, 2), round(float(d @ right[i]) / r, 2), round(float(d @ fwd[i]) / r, 2)
    ev, lines = [], {}
    for name, a in st.actors.items():
        for s in "LR":
            f = a.P[f"{s} Foot"]
            v = np.linalg.norm(np.gradient(f[:, :2], axis=0), axis=1) * fps
            v = np.convolve(v, np.ones(3) / 3, "same")
            moving = v > 0.9
            for i in range(2, n - 1):
                if moving[i - 2] and not moving[i] and moving[max(0, i - 9):i - 1].sum() >= 4 and not any(
                        e[0] == "step" and e[2] == name and e[3] == s and abs(e[1] - i / fps) < 0.35 for e in ev[-6:]):
                    ev.append(("step", round((i - 1) / fps, 3), name, s, *where(f[i], i), bool(a.main)))
        for env, _, t0 in a.lips:
            lines.setdefault(name, []).append([round(t0, 3), *where(a.eye()[int(t0 * fps)], t0 * fps)])
    acts = []
    for kind, t, who, extra in log:
        acts.append([kind, round(t, 3), who, extra, *where(st.actors[who].eye()[min(n - 1, int(t * fps))], t * fps)])
    json.dump(dict(n=n, steps=[e[1:] for e in ev], acts=acts, lines=lines), open(OUT.format(scene), "w"), ensure_ascii=False)
    print("EV", scene, "steps", len(ev), "near", sum(1 for e in ev if e[4] < 6), "acts", len(acts), flush=True)


for s in sys.argv[1:] or ["s1", "s2", "s3", "s4", "s5"]:
    run(s)
