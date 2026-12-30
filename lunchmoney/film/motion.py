"""Animation engine: mocap clips (Rocketbox, MIT) blended with procedural root motion, gaze, two-bone arm IK, finger
curls, visemes and blinks. Everything is computed in numpy for the whole scene, then only the needed frame range is baked,
so every render process gets identical motion."""
import math
import os
import random

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from people import ASSETS, seed_of

FPS = 24.0
_Z = np.load(os.path.join(ASSETS, "clips.npz"))
_ZC = np.load(os.path.join(ASSETS, "cmu.npz"))      # real two-person motion, see pack_cmu.py
_CMU = {k.split("|")[0] for k in _ZC.files}
BODY = [str(b) for b in _Z["bones"]]
BI = {b: i for i, b in enumerate(BODY)}
_clips = {}


def clip(name):
    if name not in _clips:
        Z = _ZC if name in _CMU else _Z
        q = Z[name + "|q"].astype(np.float64)
        q /= np.linalg.norm(q, axis=2, keepdims=True)
        _clips[name] = (q, Z[name + "|x"].astype(np.float64))
    return _clips[name]


def clip_yaw(name):
    return _ZC[name + "|y"].astype(np.float64)


# ============================================================================ quaternion arrays (w, x, y, z)

def qmul(a, b):
    w1, x1, y1, z1 = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    w2, x2, y2, z2 = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    w = w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2
    o = np.empty(w.shape + (4,))
    o[..., 0] = w
    o[..., 1] = w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2
    o[..., 2] = w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2
    o[..., 3] = w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2
    return o


def qinv(a):
    return a * np.array([1, -1, -1, -1.0])


def qrot(q, v):
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    v = np.asarray(v)
    a, b, c = v[..., 0], v[..., 1], v[..., 2]
    tx, ty, tz = 2 * (y * c - z * b), 2 * (z * a - x * c), 2 * (x * b - y * a)
    r = np.empty(np.broadcast_shapes(q.shape[:-1], v.shape[:-1]) + (3,))
    r[..., 0] = a + w * tx + y * tz - z * ty
    r[..., 1] = b + w * ty + z * tx - x * tz
    r[..., 2] = c + w * tz + x * ty - y * tx
    return r


def qaxis(axis, ang):
    ang = np.asarray(ang, np.float64)
    ax = np.broadcast_to(np.asarray(axis, np.float64), ang.shape + (3,))
    return np.concatenate([np.cos(ang / 2)[..., None], ax * np.sin(ang / 2)[..., None]], -1)


def nlerp(a, b, w):
    w = np.asarray(w, np.float64)
    while w.ndim < a.ndim:
        w = w[..., None]
    s = np.where((a * b).sum(-1, keepdims=True) < 0, -1.0, 1.0)
    q = a * (1 - w) + b * s * w
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def m2q(M):
    """(F,3,3) -> quaternions."""
    M = np.asarray(M)
    t = np.trace(M, axis1=-2, axis2=-1)
    w = np.sqrt(np.maximum(0, 1 + t)) / 2
    x = np.sqrt(np.maximum(0, 1 + M[..., 0, 0] - M[..., 1, 1] - M[..., 2, 2])) / 2
    y = np.sqrt(np.maximum(0, 1 - M[..., 0, 0] + M[..., 1, 1] - M[..., 2, 2])) / 2
    z = np.sqrt(np.maximum(0, 1 - M[..., 0, 0] - M[..., 1, 1] + M[..., 2, 2])) / 2
    x = np.copysign(x, M[..., 2, 1] - M[..., 1, 2])
    y = np.copysign(y, M[..., 0, 2] - M[..., 2, 0])
    z = np.copysign(z, M[..., 1, 0] - M[..., 0, 1])
    q = np.stack([w, x, y, z], -1)
    return q / (np.linalg.norm(q, axis=-1, keepdims=True) + 1e-12)


def norm(v):
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-9)


def frame3(a, n):
    """Orthonormal frames (columns a, n', b) from a direction and an approximate normal."""
    a = norm(a)
    n = norm(n - (n * a).sum(-1, keepdims=True) * a)
    return np.stack([a, n, np.cross(a, n)], -1)


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def keypath(keys, tt, n, sl=None):
    """Smooth path through (time, point) keys; a point may also be a whole (n, 3) track (then it is followed between keys)."""
    kt = np.array([k[0] for k in keys], np.float64)
    m = len(tt)
    K = []
    for k in keys:
        v = np.asarray(k[1], np.float64)
        K.append(np.repeat(v[None], m, 0) if v.ndim == 1 else (v[sl] if sl is not None else v))
    if len(K) == 1:
        return K[0].copy()
    j = np.clip(np.searchsorted(kt, tt, side="right") - 1, 0, len(kt) - 2)
    u = smooth((tt - kt[j]) / np.maximum(1e-6, kt[j + 1] - kt[j]))[:, None]
    K = np.stack(K)
    i = np.arange(m)
    return K[j, i] * (1 - u) + K[j + 1, i] * u


def spring(x, w, x0=None):
    """Critically damped follow (frame-rate exact), x: (F,) or (F,k)."""
    x = np.asarray(x, np.float64)
    y = np.empty_like(x)
    p = x[0].copy() if x0 is None else x0
    v = np.zeros_like(x[0])
    dt = 1 / FPS
    e = math.exp(-w * dt)
    for i in range(len(x)):
        d = p - x[i]
        tmp = (v + w * d) * dt
        v = (v - w * tmp) * e
        p = x[i] + (d + tmp) * e
        y[i] = p
    return y


def turnto(x, w, vmax, x0=None):
    """Follow a heading like a person turns: soft start, limited speed, soft stop."""
    y = np.empty_like(np.asarray(x, np.float64))
    p = float(x[0] if x0 is None else x0)
    v, dt = 0.0, 1 / FPS
    for i in range(len(x)):
        a = w * w * (x[i] - p) - 2 * w * v
        a = max(-900.0, min(900.0, a))
        v = max(-vmax, min(vmax, v + a * dt))
        p += v * dt
        y[i] = p
    return y


def qbetween(a, b):
    """Smallest rotations taking directions a to b, (F,3)."""
    a, b = norm(a), norm(b)
    q = np.concatenate([1 + (a * b).sum(1, keepdims=True), np.cross(a, b)], 1)
    return q / (np.linalg.norm(q, axis=1, keepdims=True) + 1e-12)


def yaw_of(d):
    """Heading (deg) of a direction; forward = (sin y, -cos y)."""
    return math.degrees(math.atan2(d[0], -d[1]))


def fwd(yaw):
    a = np.radians(yaw)
    return np.stack([np.sin(a), -np.cos(a)], -1)


# ============================================================================ actor

IDLES = ["idle_neutral_03", "idle_neutral_04", "idle_neutral_05", "idle_neutral_07", "idle_neutral_08", "idle_waiting_01",
         "idle_waiting_02", "gestic_listen_neutral_01", "gestic_listen_neutral_02", "gestic_listen_neutral_03",
         "gestic_listen_relaxed_01"]
TALKS = ["gestic_talk_cool", "gestic_talk_neutral_01", "gestic_talk_neutral_02", "gestic_talk_neutral_03",
         "gestic_talk_relaxed_01", "gestic_talk_relaxed_02"]
SITS = ["sit_table_idle_neutral_01", "sit_table_idle_neutral_02", "sit_table_idle_relaxed_01", "sit_table_idle_waiting_01",
        "sit_table_idle_nervous_01", "sit_table_gestic_thoughtful"]
UPPER = {"Spine", "Spine1", "Spine2", "Neck", "Head"} | {b for b in BODY if any(k in b for k in ("Clav", "Arm", "arm", "Hand",
                                                                                               "Finger"))}
ARMS = {b for b in BODY if any(k in b for k in ("Clav", "Arm", "arm", "Hand", "Finger"))}


SIDE = {s: [b for b in BODY if b in ARMS and b.startswith(s + " ") and "Clav" not in b] for s in "LR"}


class Actor:
    def __init__(self, stage, person, pos, yaw=0.0, base=None, off=None):
        self.st = stage
        self.p = person
        self.name = person.name
        self.r = random.Random(seed_of(person.name))
        self.pos0 = np.array(pos[:2], np.float64)
        self.z0 = pos[2] if len(pos) > 2 else 0.0
        self.yaw0 = yaw
        self.root_ev = []
        self.base_ev = [(-10.0, base or self.r.choice(IDLES), self.r.uniform(0, 20) if off is None else off, 0.5)]
        self.over = []
        self.looks = []
        self.reaches = []
        self.leans = []
        self.nods = []
        self.lips, self.talk = [], []
        self.exprs = []
        self.curls = []
        self.head_gain = 0.85
        self.walk_clip = self.r.choice(["walk_neutral_01", "walk_neutral_02", "walk_neutral_03", "walk_cool_01"])
        self.zoff = []
        self.mocaps = []
        self.twists = []
        self.jolts = []
        self.shapes = []
        self.hposes = []
        self._hands = {}
        self.legs_off = []
        self.pel_fn = None
        self.sitting = self.sitting0 = (base or "").startswith("sit_")
        self.miss = []
        b = person.arm.data.bones
        self.rest = {k: np.array(b[k].matrix_local.to_3x3()) for k in BODY + ["LEye", "REye"]}
        self.par = {k: (b[k].parent.name if b[k].parent else None) for k in BODY + ["LEye", "REye"]}
        self.off = {}
        for k in BODY + ["LEye", "REye"]:
            pr = self.par[k]
            if pr is None:
                self.off[k] = np.array(b[k].head_local)
            else:
                self.off[k] = self.rest[pr].T @ (np.array(b[k].head_local) - np.array(b[pr].head_local))
        self.leg = b["Pelvis"].head_local.z / 0.895
        self.s = person.scale

    # ---------------------------------------------------------------- intents (times in seconds)
    def walk(self, t0, t1, *pts, face=None, clip=None):
        """Walk through the points between t0 and t1; then face a target (actor name / point / yaw)."""
        self.root_ev.append(("walk", t0, t1, [np.array(p[:2], np.float64) for p in pts], face, clip))
        return self

    def turn(self, t, target, w=7.0):
        self.root_ev.append(("turn", t, target))
        return self

    def jump(self, t, pos, yaw):
        self.root_ev.append(("jump", t, np.array(pos[:2], np.float64), yaw))

    def slide(self, t0, t1, pos):
        """Moved by somebody else (pushed): no steps."""
        self.root_ev.append(("slide", t0, t1, np.array(pos[:2], np.float64)))

    def base(self, t, clip, off=None, fade=0.6):
        self.base_ev.append((t, clip, self.r.uniform(0, 12) if off is None else off, fade))
        return self

    def play(self, t0, t1, clip, off=0.0, mask=UPPER, w=1.0, fade=0.35, speed=1.0):
        self.over.append((t0, t1, clip, off, mask, w, fade, speed))
        return self

    def look(self, t, target, gain=None):
        self.looks.append((t, target, gain))
        return self

    def mocap(self, t0, t1, name, off=0.0, theta=0.0, trans=(0, 0), speed=1.0, fade=0.45, sc=1.0, mask=None):
        """Whole-body take with its own path on the floor: world = Rz(theta) * clip * sc + trans. After t1 the actor stays there."""
        self.mocaps.append((t0, t1, name, off, theta, np.array(trans[:2], np.float64), speed, fade, sc, mask))
        self.root_ev.append(("mocap", t0, t1, len(self.mocaps) - 1))
        return self

    def mocap_at(self, t0, t1, name, off, pos, yaw, **kw):
        """The same, placed so that at clip time `off` the body stands at pos with heading yaw."""
        i = int(off * FPS)
        th = yaw - clip_yaw(name)[i]
        sc = kw.get("sc", 1.0)
        c = clip(name)[1][i, :2] * sc
        a = math.radians(th)
        r = np.array([c[0] * math.cos(a) - c[1] * math.sin(a), c[0] * math.sin(a) + c[1] * math.cos(a)])
        return self.mocap(t0, t1, name, off, th, np.asarray(pos[:2], np.float64) - r, **kw)

    def twist(self, t0, t1, deg, fade=0.5):
        """Shoulders turn against the hips (positive = to the actor's left)."""
        self.twists.append((t0, t1, deg, fade))

    def jolt(self, t, pitch=0.0, side=0.0, twist=0.0, dur=0.6, n=1.0):
        """A push or a pat goes through the body and dies away."""
        self.jolts.append((t, pitch, side, twist, dur, n))

    def hand(self, sd):
        if sd not in self._hands:
            import hands
            self._hands[sd] = hands.Hand(self, sd)
        return self._hands[sd]

    def pose(self, side, t0, t1, name, fade=0.22):
        """Computed finger pose: pinch, fan, wallet, open, cup, fist, cig (hands.py)."""
        self.hposes.append((side, t0, t1, name, fade))

    def shape(self, side, t0, t1, fingers, fade=0.25):
        """Curl of thumb, index, middle, ring, little finger (0 straight .. 1 fist)."""
        self.shapes.append((side, t0, t1, np.array(fingers, np.float64), fade))

    def nod(self, t, amp=7.0, n=1):
        self.nods.append((t, amp, n))

    def lean(self, t0, t1, pitch=0.0, side=0.0, fade=0.5):
        self.leans.append((t0, t1, pitch, side, fade))

    def reach(self, side, t0, t1, keys, palm=None, fingers=None, curl=0.15, elbow=(0.45, -0.45, -0.75), fade=(0.4, 0.45), w=1.0):
        """World-space wrist path. keys: list[(t, point)] or function(solver) -> list or a whole (n, 3) path, so that a hand
        can stay on something that moves. palm / fingers: world directions (vectors, (n, 3) arrays or functions)."""
        self.reaches.append(dict(side=side, t0=t0, t1=t1, keys=keys, palm=palm, fingers=fingers, curl=curl, elbow=elbow,
                                 fade=fade, w=w))

    def hold(self, side, t0, t1, kind, fade=(0.5, 0.5)):
        self.reaches.append(dict(side=side, t0=t0, t1=t1, hold=kind, fade=fade, curl=0.35, palm=None, fingers=None,
                                 elbow=(0.85, 0.30, -0.45) if kind.startswith("cross") else (0.7, -0.75, 0.1), w=1.0))

    def curl(self, side, t0, t1, amt, fade=0.2):
        self.curls.append((side, t0, t1, amt, fade))

    def expr(self, t0, t1, fade=0.3, **kw):
        self.exprs.append((t0, t1, kw, fade))

    # ---------------------------------------------------------------- root
    def _target_xy(self, tg, i):
        if isinstance(tg, str):
            return self.st.actors[tg].root[i]
        return np.array(tg[:2], np.float64)

    def solve_root_pos(self, n):
        t = np.arange(n) / FPS
        pos = np.repeat(self.pos0[None], n, 0)
        self.t = t
        self.walk_iv = []
        cur = self.pos0.copy()
        ev = sorted(self.root_ev, key=lambda e: e[1])
        self.fix = np.zeros((n, 2))        # a new path may start a little away from where the body is: glide there, never jump
        for e in ev:
            before = pos.copy()
            if e[0] == "walk":
                _, t0, t1, pts, face, ck = e
                P = np.array([cur] + pts)
                # rounded corners: dense resample + gaussian smoothing
                seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
                L = seg.sum()
                s = np.linspace(0, L, 200)
                cs = np.concatenate([[0], np.cumsum(seg)])
                D = np.stack([np.interp(s, cs, P[:, k]) for k in (0, 1)], 1)
                if len(pts) > 1:
                    k = np.exp(-0.5 * (np.arange(-20, 21) / 8) ** 2)
                    k /= k.sum()
                    pad = np.concatenate([np.repeat(D[:1], 20, 0), D, np.repeat(D[-1:], 20, 0)])
                    D = np.stack([np.convolve(pad[:, j], k, "valid") for j in (0, 1)], 1)
                T = t1 - t0
                a = min(0.45, T * 0.25)
                v = L / (T - a)
                tt = np.clip(t - t0, 0, T)
                dist = np.where(tt < a, 0.5 * v / a * tt ** 2, np.where(tt > T - a, L - 0.5 * v / a * (T - tt) ** 2,
                                                                         v * (tt - a / 2)))
                m = t >= t0
                pos[m] = np.stack([np.interp(dist[m], s, D[:, k]) for k in (0, 1)], 1)
                cur = P[-1].copy()
                self.walk_iv.append((t0, t1, face, ck))
            elif e[0] == "slide":
                _, t0, t1, p1 = e
                u = np.clip((t - t0) / (t1 - t0), 0, 1)
                u = 1 - (1 - u) ** 2
                m = t >= t0
                pos[m] = cur + (p1 - cur) * u[m][:, None]
                cur = p1.copy()
            elif e[0] == "track":
                _, t0, t1, keys, face, yaws = e
                p = keypath(keys, t, n)
                w = smooth((t - t0) / 0.35)[:, None]
                m = t >= t0
                pos[m] = (before * (1 - w) + p * w)[m]
                cur = keys[-1][1].copy()
            elif e[0] == "mocap":
                _, t0, t1, k = e
                _, _, name, off, th, tr, spd, fade, sc, _ = self.mocaps[k]
                x = clip(name)[1]
                u = np.clip((np.clip(t, t0, t1) - t0) * spd + off, 0, (len(x) - 1.001) / FPS) * FPS
                i = u.astype(int)
                p = (x[i, :2] * (1 - (u - i)[:, None]) + x[np.minimum(i + 1, len(x) - 1), :2] * (u - i)[:, None]) * sc
                a = math.radians(th)
                p = np.stack([p[:, 0] * math.cos(a) - p[:, 1] * math.sin(a), p[:, 0] * math.sin(a) + p[:, 1] * math.cos(a)], 1) + tr
                w = smooth((t - t0) / fade)[:, None]
                m = t >= t0
                pos[m] = (before * (1 - w) + p * w)[m]
                cur = p[-1].copy()
            elif e[0] == "jump":
                pos[t >= e[1]] = e[2]
                cur = e[2].copy()
            i0 = int(np.searchsorted(t, e[1]))
            if e[0] in ("walk", "slide") and 0 < i0 < n and not os.environ.get("LM_NOFIX"):
                d = before[i0] - pos[i0]
                if 0.008 < np.linalg.norm(d) < 0.6:
                    self.fix += d * (1 - smooth((t - t[i0] + 1 / FPS) / 1.0))[:, None] * (t >= t[i0] - 1e-9)[:, None]
        self.root = pos

    def solve_yaw(self, n):
        t = self.t
        vel = np.gradient(self.root, axis=0) * FPS
        sp = np.linalg.norm(vel, axis=1)
        raw = np.full(n, float(self.yaw0))
        events = []
        jumps = []
        for e in self.root_ev:
            if e[0] == "walk":
                events.append((e[1], "walk", e))
            elif e[0] == "turn":
                events.append((e[1], "turn", e))
            elif e[0] == "track":
                events.append((e[1], "track", e))
            elif e[0] == "jump":
                jumps.append((e[1], e[3]))
                events.append((e[1], "jump", e))
        cur = float(self.yaw0)

        def near(y):
            return cur + (y - cur + 180) % 360 - 180
        for t0, kind, e in sorted(events, key=lambda x: x[0]):
            i0 = min(n - 1, max(0, int(t0 * FPS)))
            if kind == "walk":
                t1 = e[2]
                i1 = min(n, int(t1 * FPS) + 1)
                last = cur
                for i in range(max(0, i0 - 4), i1):
                    j = min(max(i, i0 + 2), max(i0 + 2, i1 - 3))
                    j = min(j, n - 1)
                    if sp[j] > 0.12:
                        y = yaw_of(vel[j])
                        cur = last + (y - last + 180) % 360 - 180
                        last = cur
                    raw[i] = last
                cur = last
                if e[4] is not None:
                    cur = near(self._yaw_to(e[4], min(n - 1, i1)))
                raw[max(0, i1 - 5):] = cur
            elif kind == "track":
                if e[5]:
                    for ty, vy in e[5]:
                        cur = near(float(vy))
                        raw[min(n - 1, int(ty * FPS)):] = cur
                elif e[4] is not None:
                    i1 = min(n, int(e[2] * FPS) + 1)
                    for i in range(i0, i1, 3):
                        cur = near(self._yaw_to(e[4], i))
                        raw[i:] = cur
            elif kind == "turn":
                cur = near(self._yaw_to(e[2], i0))
                raw[i0:] = cur
            else:
                cur = e[3]
                raw[i0:] = cur
        self.yaw_raw = raw
        y = turnto(raw, 6.5, 215.0)
        for tj, yj in jumps:
            i = int(tj * FPS)
            if i < n:
                y[i:] = turnto(raw[i:], 6.5, 215.0, yj)
        for (t0, t1, name, off, th, _, spd, fade, _, _) in self.mocaps:
            yc = clip_yaw(name)
            u = np.clip((np.clip(t, t0, t1) - t0) * spd + off, 0, (len(yc) - 1.001) / FPS) * FPS
            i = u.astype(int)
            v = yc[i] * (1 - (u - i)) + yc[np.minimum(i + 1, len(yc) - 1)] * (u - i) + th
            i0, i1 = min(n - 1, max(0, int(t0 * FPS))), min(n - 1, int(t1 * FPS))
            v += 360 * round((y[i0] - v[i0]) / 360)
            w = smooth((t - t0) / fade)
            w[t > t1] = 1
            nxt = [e[0] for e in events if e[0] > t1 + 1e-6]
            # after the take the body stays as it ended until the next intent
            tail = turnto(np.where(t >= (min(nxt) if nxt else 1e9), y, v[i1])[i1:], 6.5, 215.0, v[i1])
            y = y * (1 - w) + v * w
            y[i1:] = v[i1] + ((tail - v[i1] + 180) % 360 - 180 if not nxt else tail - v[i1])
        self.yaw = y
        # walk weight + phase
        w = np.zeros(n)
        for t0, t1, _, _ in self.walk_iv:
            w = np.maximum(w, smooth((t - t0 + 0.05) / 0.35) * smooth((t1 - t + 0.10) / 0.40))
        self.w_walk = w
        ck = self.walk_iv[0][3] if self.walk_iv and self.walk_iv[0][3] else self.walk_clip
        self.ck = ck
        q, x = clip(ck)
        stride = abs(x[-1, 1] - x[0, 1]) * self.leg * self.s
        adv = sp / stride / FPS
        self.phase = self.r.random() + np.cumsum(adv)

    def _yaw_to(self, tg, i):
        if isinstance(tg, (int, float)):
            return float(tg)
        d = self._target_xy(tg, i) - self.root[i]
        return yaw_of(d)

    # ---------------------------------------------------------------- base pose
    @staticmethod
    def sample(name, idx, loop=True, blend=8):
        q, x = clip(name)
        L = len(q) - 1
        if loop:
            u = np.mod(idx, L)
        else:
            u = np.clip(idx, 0, L)
        i = np.minimum(u.astype(int), L - 1)
        f = u - i
        Q = nlerp(q[i], q[i + 1], f)
        X = x[i] * (1 - f[:, None]) + x[i + 1] * f[:, None]
        if loop and L > 3 * blend:
            w = smooth((u - (L - blend)) / blend)
            m = w > 0
            if m.any():
                j = (u[m] - (L - blend)) * 0.0
                Q[m] = nlerp(Q[m], q[j.astype(int)], w[m])
                X[m] = X[m] * (1 - w[m][:, None]) + x[0] * w[m][:, None]
        return Q, X

    def solve_base(self, n):
        t = self.t
        Q = X = None
        for k, (ts, name, off, fade) in enumerate(sorted(self.base_ev, key=lambda e: e[0])):
            q, x = self.sample(name, (np.maximum(0, t - max(ts, 0) + (0 if ts < 0 else 0)) + off) * FPS)
            x0 = clip(name)[1][0]
            x = x - np.array([x0[0], x0[1], 0])
            if Q is None:
                Q, X = q, x
            else:
                w = smooth((t - ts) / fade)
                Q = nlerp(Q, q, w)
                X = X * (1 - w[:, None]) + x * w[:, None]
        # walking
        w = self.w_walk
        if w.max() > 0:
            wq, wx = clip(self.ck)
            L = len(wq) - 1
            q, x = self.sample(self.ck, np.mod(self.phase, 1.0) * L, loop=False)
            u = np.mod(self.phase, 1.0)
            x = x - (wx[0] * (1 - u[:, None]) + wx[-1] * u[:, None]) + np.array([0, 0, 1]) * (
                wx[0, 2] * (1 - u) + wx[-1, 2] * u)[:, None]
            Q = nlerp(Q, q, w)
            X = X * (1 - w[:, None]) + x * w[:, None]
        for t0, t1, name, off, mask, ww, fade, speed in self.over:
            q, _ = self.sample(name, (np.maximum(0, t - t0) * speed + off) * FPS)
            wv = smooth((t - t0) / fade) * smooth((t1 - t) / fade) * ww
            for b in mask:
                j = BI[b]
                Q[:, j] = nlerp(Q[:, j], q[:, j], wv)
        self.w_moc = np.zeros(n)
        for t0, t1, name, off, th, tr, spd, fade, sc, mask in self.mocaps:
            q, x = self.sample(name, (np.clip(t, t0, t1) - t0) * spd * FPS + off * FPS, loop=False)
            wv = smooth((t - t0) / fade) * smooth((t1 + 0.55 - t) / 0.55)
            for b, j in BI.items():
                if "Finger" in b or (mask is not None and b not in mask):
                    continue
                Q[:, j] = nlerp(Q[:, j], q[:, j], wv)
            if mask is None or "Pelvis" in mask:
                X = X * (1 - wv[:, None]) + np.stack([0 * wv, 0 * wv, x[:, 2]], 1) * wv[:, None]
            self.w_moc = np.maximum(self.w_moc, wv)
        self.L = {b: Q[:, i].copy() for b, i in BI.items()}
        for b in ("LEye", "REye"):
            pr = self.par[b]
            self.L[b] = np.repeat(m2q((self.rest[pr].T @ self.rest[b])[None]), n, 0)
        # pelvis orientation is stored in world space (facing -Y): add the heading
        qy = qaxis((0, 0, 1), np.radians(self.yaw))
        self.L["Pelvis"] = qmul(qy, self.L["Pelvis"])
        off = np.concatenate([X[:, :2], np.zeros((n, 1))], 1) * self.leg * self.s
        xy = qrot(qy, off)[:, :2]
        z = X[:, 2] * self.leg * self.s + self.z0
        for t0, t1, dz, fade in self.zoff:
            z = z + dz * smooth((t - t0) / fade) * smooth((t1 - t) / fade)
        self.pel = np.concatenate([self.root + self.fix + xy, z[:, None]], 1)
        if self.pel_fn is not None:
            self.fk()
            self.pel = self.pel_fn(self)

    # ---------------------------------------------------------------- feet stay where they are put; turns are made of steps
    def solve_legs(self, n):
        t = self.t
        low = self.pel[:, 2] / (self.leg * self.s)
        w = (1 - smooth(self.w_walk * 1.35)) * (1 - self.w_moc) * smooth((low - 0.72) / 0.10)
        for t0, t1 in self.legs_off:
            w = w * (1 - smooth((t - t0) / 0.3) * smooth((t1 - t) / 0.3))
        if self.sitting0 and self.z0 > 0.005:       # small people on a normal chair: the feet still reach the floor
            self.fk()
            ws = 1 - smooth((low - 0.72) / 0.10)
            for s in "LR":
                self._leg(s, self.P[f"{s} Foot"].copy(), 0 * w, -self.z0 * ws, np.ones(n))
            self.fk()
        if w.max() < 0.02:
            return
        self.fk()
        on = w > 0.02
        ST = max(4, int(0.36 * FPS))
        foot, yw, lift = {}, {}, {}
        st = {}
        yaw = self.yaw
        for s in "LR":
            foot[s] = self.P[f"{s} Foot"].copy()
            yw[s] = yaw.copy()
            lift[s] = np.zeros(n)
        D = {s: self.P[f"{s} Foot"] for s in "LR"}
        busy = {"L": -99, "R": -99}
        for i in range(n):
            if not on[i]:
                st = {}
                continue
            if not st:
                st = {s: [D[s][i].copy(), yaw[i], None] for s in "LR"}
                busy = {"L": -99, "R": -99}
            for s in "LR":
                p, a, mv = st[s]
                if mv is not None:
                    k0, p0, a0, p1, a1, h = mv
                    u = (i - k0) / ST
                    if u >= 1:
                        st[s] = [p1, a1, None]
                        busy[s] = i
                    else:
                        v = smooth(np.float64(u))
                        foot[s][i, :2] = p0[:2] * (1 - v) + p1[:2] * v
                        yw[s][i] = a0 * (1 - v) + a1 * v
                        lift[s][i] = h * math.sin(math.pi * u) ** 0.8
                        continue
                p, a, mv = st[s]
                foot[s][i, :2], yw[s][i] = p[:2], a
            err = {s: (np.linalg.norm(D[s][i, :2] - st[s][0][:2]) / 0.085, abs(yaw[i] - st[s][1]) / 21.0) for s in "LR"}
            if st["L"][2] is None and st["R"][2] is None:
                s = max("LR", key=lambda q: max(err[q]))
                if max(err[s]) > 1 and i - busy["L"] >= 1 and i - busy["R"] >= 1:
                    j = min(n - 1, i + ST)
                    j2 = min(n - 1, i + ST + 3)
                    p1 = D[s][j2].copy()
                    h = 0.035 + 0.05 * min(1.0, np.linalg.norm(p1[:2] - st[s][0][:2]) / 0.3)
                    st[s][2] = (i, st[s][0], st[s][1], p1, yaw[j2] * 0.8 + yaw[j] * 0.2, h)
        for s in "LR":
            self._leg(s, foot[s], yw[s] - yaw, lift[s], w)
        self.fk()

    def _leg(self, s, T, dyaw, lift, w):
        th, ca, fo = f"{s} Thigh", f"{s} Calf", f"{s} Foot"
        S, K0, A0 = self.P[th], self.P[ca], self.P[fo]
        T = T.copy()
        T[:, 2] = A0[:, 2] + lift
        T = A0 * (1 - w[:, None]) + T * w[:, None]
        l1, l2 = np.linalg.norm(self.off[ca]) * self.s, np.linalg.norm(self.off[fo]) * self.s
        d = T - S
        D = np.linalg.norm(d, axis=1)
        D2 = np.clip(D, 0.3, (l1 + l2) * 0.995)
        dn = d / (D[:, None] + 1e-9)
        a = np.arccos(np.clip((l1 ** 2 + D2 ** 2 - l2 ** 2) / (2 * l1 * D2), -1, 1))
        f = np.concatenate([fwd(self.yaw + dyaw * 0.5), np.zeros((len(d), 1))], 1)
        pole = (K0 - (S + A0) / 2) * 1.0 + f * 0.10
        pp = norm(pole - (pole * dn).sum(1, keepdims=True) * dn)
        E = S + dn * (np.cos(a) * l1)[:, None] + pp * (np.sin(a) * l1)[:, None]
        H = S + dn * D2[:, None]
        # minimal extra rotation of each bone from where the clip has it
        Wf = qmul(qaxis((0, 0, 1), np.radians(dyaw) * w), self.W[fo])
        W1 = qmul(qbetween(K0 - S, E - S), self.W[th])
        kn = E + qrot(W1, self.off[ca] * 0)      # the new knee
        W2 = qmul(qbetween(A0 - K0, H - kn), self.W[ca])
        pr = self.W[self.par[th]]
        self.L[th] = qmul(qinv(pr), W1)
        self.L[ca] = qmul(qinv(W1), W2)
        self.L[fo] = qmul(qinv(W2), Wf)

    # ---------------------------------------------------------------- forward kinematics (world, metres)
    def fk(self, only=None):
        W, P = {}, {}
        for b in BODY + ["LEye", "REye"]:
            pr = self.par[b]
            if pr is None:
                W[b] = self.L[b]
                P[b] = self.pel
            else:
                W[b] = qmul(W[pr], self.L[b])
                P[b] = P[pr] + qrot(W[pr], self.off[b] * self.s)
        self.W, self.P = W, P

    def fk_side(self, s):
        """Only one arm has moved."""
        for b in SIDE[s]:
            pr = self.par[b]
            self.W[b] = qmul(self.W[pr], self.L[b])
            self.P[b] = self.P[pr] + qrot(self.W[pr], self.off[b] * self.s)

    def eye(self):
        return (self.P["LEye"] + self.P["REye"]) / 2

    def premul(self, b, D):
        """Rotate bone b by the world rotation D (children follow)."""
        pr = self.par[b]
        if pr is None:
            self.L[b] = qmul(D, self.L[b])
            return
        self.fk_chain(b)
        W = qmul(D, self.W[b])
        self.L[b] = qmul(qinv(self.W[pr]), W)

    def fk_chain(self, b):
        chain = []
        x = b
        while x is not None:
            chain.append(x)
            x = self.par[x]
        for x in reversed(chain):
            pr = self.par[x]
            if pr is None:
                self.W[x], self.P[x] = self.L[x], self.pel
            else:
                self.W[x] = qmul(self.W[pr], self.L[x])
                self.P[x] = self.P[pr] + qrot(self.W[pr], self.off[x] * self.s)

    # ---------------------------------------------------------------- leans, gaze
    def solve_lean(self, n):
        t = self.t
        k = int(0.20 * FPS)
        lead = np.concatenate([self.yaw[k:], np.repeat(self.yaw[-1:], k)]) - self.yaw
        twi = np.clip(lead * 0.6, -26, 26) * (1 - self.w_moc)
        for t0, t1, deg, fade in self.twists:
            twi = twi + deg * smooth((t - t0) / fade) * smooth((t1 - t) / fade)
        jp, js = np.zeros(n), np.zeros(n)
        for tj, p, s_, tw_, dur, nn in self.jolts:
            u = (t - tj) / dur
            e = np.where((u > 0) & (u < 1.6), np.exp(-3.2 * np.clip(u, 0, 2)) * np.sin(np.pi * nn * 1.25 * np.clip(u, 0, 2)) * 1.7, 0) * smooth((1.6 - u) / 0.4)
            jp, js, twi = jp + p * e, js + s_ * e, twi + tw_ * e
        if self.leans or self.jolts or np.abs(twi).max() > 0.2:
            pit = jp.copy()
            sid = js.copy()
            for t0, t1, p, s, fade in self.leans:
                w = smooth((t - t0) / fade) * smooth((t1 - t) / fade)
                pit += p * w
                sid += s * w
            f = np.concatenate([fwd(self.yaw), np.zeros((n, 1))], 1)
            lat = np.cross(np.array([0, 0, 1.0]), f)
            for b, k in (("Spine", 0.4), ("Spine1", 0.35), ("Spine2", 0.25)):
                D = qmul(qaxis((0, 0, 1), np.radians(twi * k)), qmul(self._axis(lat, np.radians(pit * k)), self._axis(f, np.radians(sid * k))))
                self.premul(b, D)
            self.fk()

    @staticmethod
    def _axis(ax, ang):
        return np.concatenate([np.cos(ang / 2)[:, None], ax * np.sin(ang / 2)[:, None]], 1)

    def solve_gaze(self, n):
        t = self.t
        hd = self.eye()
        fl = self.rest["Head"].T @ np.array([0, -1.0, 0])
        f = qrot(self.W["Head"], fl)
        cy = np.degrees(np.arctan2(f[:, 0], -f[:, 1]))
        cp = np.degrees(np.arcsin(np.clip(f[:, 2], -1, 1)))
        rel_c = (cy - self.yaw + 180) % 360 - 180
        ty, tp, wg = rel_c.copy(), cp.copy(), np.zeros(n)
        gain = np.full(n, self.head_gain)
        ls = sorted(self.looks, key=lambda e: e[0])
        far = np.zeros(n)
        for k, (t0, tg, g) in enumerate(ls):
            t1 = ls[k + 1][0] if k + 1 < len(ls) else 1e9
            m = (t >= t0) & (t < t1)
            if not m.any():
                continue
            if tg is None:
                wg[m] = 0
                continue
            if isinstance(tg, str):
                T = self.st.actors[tg].eye0
            elif isinstance(tg, tuple) and len(tg) and isinstance(tg[0], str):
                T = self.st.actors[tg[0]].P0[tg[1]]     # (actor, bone)
            else:
                T = np.repeat(np.array(tg, np.float64)[None], n, 0)
            d = T[m] - hd[m]
            y = np.degrees(np.arctan2(d[:, 0], -d[:, 1]))
            ry = (y - self.yaw[m] + 180) % 360 - 180
            ty[m] = np.clip(ry, -78, 78)
            tp[m] = np.clip(np.degrees(np.arctan2(d[:, 2], np.hypot(d[:, 0], d[:, 1]))), -42, 32)
            wg[m] = 1
            if g is not None:
                gain[m] = g
        # head follows with inertia, eyes arrive first
        w = spring(wg, 9.0)
        # mocap head motion is kept as a small residual
        slow = spring(np.stack([rel_c, cp], 1), 1.2)
        resid_y, resid_p = rel_c - slow[:, 0], cp - slow[:, 1]
        gy = spring(np.where(wg > 0, ty * gain, rel_c), 8.0)
        gp = spring(np.where(wg > 0, tp * 0.85 - 2.0, cp), 8.0)
        for tn, amp, cnt in self.nods:
            u = (t - tn) / (0.42 * cnt)
            gp = gp - amp * np.where((u > 0) & (u < 1), np.sin(np.pi * cnt * u) ** 2 * (1 - 0.3 * u), 0)
        fy = rel_c * (1 - w) + (gy + 0.35 * resid_y) * w
        fp = cp * (1 - w) + (gp + 0.35 * resid_p) * w
        dy, dp = fy - rel_c, fp - cp
        up = np.array([0, 0, 1.0])
        for b, k in (("Spine2", 0.16), ("Neck", 0.12), ("Head", 0.72)):
            hy = np.radians(self.yaw + (rel_c + dy * 0.5))
            lat = np.stack([np.cos(hy), np.sin(hy), np.zeros(n)], 1)
            kp = {"Spine2": 0.05, "Neck": 0.15, "Head": 0.8}[b]
            # positive pitch = up: rotate about -lat (forward -Y, lateral +X)
            D = qmul(qaxis(up, np.radians(dy * k)), self._axis(-lat, np.radians(-dp * kp) * -1))
            self.premul(b, D)
        self.fk()
        # eyes
        f = qrot(self.W["Head"], fl)
        hy_ = np.degrees(np.arctan2(f[:, 0], -f[:, 1]))
        hp_ = np.degrees(np.arcsin(np.clip(f[:, 2], -1, 1)))
        ey = np.where(wg > 0, ((ty + self.yaw - hy_ + 180) % 360 - 180), 0)
        ep = np.where(wg > 0, tp - hp_, 0)
        # micro saccades
        r = random.Random(seed_of(self.name + "eye"))
        sx, sy = np.zeros(n), np.zeros(n)
        i = 0
        while i < n:
            j = i + int(r.uniform(9, 46))
            sx[i:j], sy[i:j] = r.gauss(0, 2.2), r.gauss(0, 1.2)
            i = j
        ey = np.clip(ey + sx, -30, 30)
        ep = np.clip(ep + sy, -16, 14)
        # nearly instant, over one or two frames
        k = np.array([0.25, 0.5, 0.25])
        ey, ep = (np.convolve(np.pad(v, 1, mode="edge"), k, "valid") for v in (ey, ep))
        hq = self.W["Head"]
        upv = qrot(hq, self.rest["Head"].T @ up)
        latv = qrot(hq, self.rest["Head"].T @ np.array([1.0, 0, 0]))
        for b in ("LEye", "REye"):
            D = qmul(self._axis(upv, np.radians(ey)), self._axis(-latv, np.radians(ep)))
            W = qmul(D, self.W[b])
            self.L[b] = qmul(qinv(hq), W)
        self.fk()

    # ---------------------------------------------------------------- arms
    HOLD = {  # offsets in the pelvis heading frame: right(+)/left mirrored, forward, up from the pelvis; palm, fingers
        "pocket": ((0.225, 0.045, -0.015), (-0.9, 0.1, 0.1), (-0.15, 0.55, -0.85), 0.5),
        "jacket": ((0.165, 0.15, 0.085), (-0.5, -0.8, 0.0), (-0.75, 0.45, -0.35), 0.45),
        "belt": ((0.19, 0.12, 0.03), (-0.4, -0.8, -0.3), (-0.5, 0.3, -0.8), 0.6),
        "behind": ((0.05, -0.20, 0.0), (0.1, -0.9, 0.2), (-0.9, 0.0, -0.4), 0.4),
        "cross_top": ((-0.12, 0.235, 0.335), (0.0, -1.0, 0.0), (-0.9, 0.15, 0.35), 0.25),
        "cross_bot": ((-0.10, 0.20, 0.275), (0.2, -0.9, -0.3), (-0.95, -0.1, 0.1), 0.35),
        "chest": ((0.05, 0.30, 0.27), (-0.4, -0.7, 0.5), (-0.6, 0.6, 0.4), 0.55),
        "table": ((0.16, 0.33, 0.20), (0.0, 0.0, -1.0), (-0.35, 0.95, 0.0), 0.25),
        "lap": ((0.10, 0.26, 0.10), (0.0, 0.0, -1.0), (-0.3, 0.95, -0.1), 0.3),
    }

    def solve_arms(self, n):
        t = self.t
        rs = sorted(self.reaches, key=lambda r: r["t0"])
        dirty = None
        curl = {s: np.zeros(n) for s in "LR"}
        for r in rs:
            s = r["side"]
            sg = 1.0 if s == "L" else -1.0   # +X is the actor's left at yaw 0
            i0, i1 = max(0, int((r["t0"]) * FPS) - 1), min(n, int(r["t1"] * FPS) + 2)
            if i1 - i0 < 2:
                continue
            sl = slice(i0, i1)
            tt = t[sl]
            m = i1 - i0
            fi, fo = r["fade"]
            w = smooth((tt - r["t0"]) / fi) * smooth((r["t1"] - tt) / fo) * r["w"]
            if dirty is None:
                self.fk()
            elif dirty:
                self.fk_side(dirty)
            dirty = s
            F3 = np.concatenate([fwd(self.yaw), np.zeros((n, 1))], 1)[sl]
            Lat = np.cross(np.array([0, 0, 1.0]), F3)      # actor's left
            Up = np.repeat(np.array([[0, 0, 1.0]]), m, 0)

            def body(v):
                return Lat * (v[0] * sg) + F3 * v[1] + Up * v[2]
            if "hold" in r:
                (ox, oy, oz), pm, fg, cu = self.HOLD[r["hold"]]
                T = self.P["Pelvis"][sl] + (Lat * (ox * sg) + F3 * oy + Up * oz) * self.s
                palm, fing = body(pm), body(fg)
            else:
                keys = r["keys"](self) if callable(r["keys"]) else r["keys"]
                track = isinstance(keys, np.ndarray) and keys.shape == (n, 3)
                if track:
                    T = keys[sl].copy()
                else:
                    kt = np.array([k[0] for k in keys], np.float64)
                    T = keypath(keys, tt, n, sl)
                cu = r["curl"]
                S0 = self.P[f"{s} UpperArm"][sl]
                d = norm(T - S0)
                pm = r["palm"](self) if callable(r["palm"]) else r["palm"]
                fg = r["fingers"](self) if callable(r["fingers"]) else r["fingers"]

                def full(v, dflt):
                    if v is None:
                        return dflt
                    v = np.asarray(v, np.float64)
                    return v[sl] if v.ndim == 2 else np.repeat(v[None], m, 0)
                palm, fing = full(pm, body((-0.75, -0.1, -0.35))), full(fg, d)
            H = self._ik(s, sl, T, w, palm, fing, body(r["elbow"]))
            gap = np.where(w > 0.95, np.linalg.norm(H - T, axis=1), 0)
            if gap.max() > 0.035:
                g = int(gap.argmax())
                self.miss.append((round(float(tt[g]), 2), s, round(float(gap.max()), 3), r.get("hold") or ""))
            cv = np.zeros(n)
            cv[sl] = w * cu
            curl[s] = np.maximum(curl[s], cv)
        for s, t0, t1, amt, fade in self.curls:
            w = smooth((t - t0) / fade) * smooth((t1 - t) / fade)
            curl[s] = curl[s] * (1 - w) + amt * w
        for s in "LR":
            c5 = np.repeat(curl[s][:, None], 5, 1)
            for sd, t0, t1, f5, fade in self.shapes:
                if sd == s:
                    w = (smooth((t - t0) / fade) * smooth((t1 - t) / fade))[:, None]
                    c5 = c5 * (1 - w) + f5[None] * w
            curl[s] = c5
        self.curl_v = curl
        for s in "LR":
            self._curl(s, curl[s])
        for sd, t0, t1, name, fade in sorted(self.hposes, key=lambda e: e[1]):
            w = smooth((t - t0) / fade) * smooth((t1 - t) / fade)
            for b, q in self.hand(sd).solve(name)[0].items():
                self.L[b] = nlerp(self.L[b], np.repeat(q, n, 0), w)
        self.fk()
        self.solve_table(n)

    def solve_table(self, n):
        """Hands never sink into a table top: they are lifted onto it."""
        tb = getattr(self, "own_tables", None) or getattr(self.st, "tables", None)
        if tb is None or not len(tb):
            return
        c = self.root.mean(0)
        near = [q for q in tb if q[0] - 0.95 < self.root[:, 0].max() and q[1] + 0.95 > self.root[:, 0].min() and
                q[2] - 0.95 < self.root[:, 1].max() and q[3] + 0.95 > self.root[:, 1].min()]
        for s in "LR":
            up = np.zeros(n)
            hand = self.P[f"{s} Hand"]
            fin = self.P[f"{s} Finger2"]
            tip = fin + (fin - hand) * 0.75
            for x0, x1, y0, y1, z in near:
                for p, th in ((hand, 0.030), (fin, 0.022), (tip, 0.014), (self.P[f"{s} Forearm"] * 0.35 + hand * 0.65, 0.036)):
                    ins = (p[:, 0] > x0 - 0.015) & (p[:, 0] < x1 + 0.015) & (p[:, 1] > y0 - 0.015) & (p[:, 1] < y1 + 0.015) & (p[:, 2] > z - 0.13)
                    up = np.maximum(up, np.where(ins, np.clip(z + th - p[:, 2], 0, 0.16), 0))
            if up.max() < 0.002:
                continue
            k = np.exp(-0.5 * (np.arange(-4, 5) / 1.8) ** 2)
            pad = np.pad(up, 4, mode="edge")
            mx = np.max(np.stack([pad[i:i + n] for i in range(9)]), 0)
            up = np.maximum(up, np.convolve(np.pad(mx, 4, mode="edge"), k / k.sum(), "valid"))
            sl = slice(0, n)
            T = hand + np.stack([0 * up, 0 * up, up], 1)
            Wh = self.W[f"{s} Hand"].copy()
            pole = self.P[f"{s} Forearm"] - (self.P[f"{s} UpperArm"] + hand) / 2 + np.array([0, 0, 0.02])
            self._ik(s, sl, T, np.where(up > 1e-4, 1.0, 0.0), None, None, pole, Wh)
        self.fk()

    def _ik(self, s, sl, T, w, palm, fing, pole, hand_q=None):
        ua, fa, ha = f"{s} UpperArm", f"{s} Forearm", f"{s} Hand"
        R = self.rest
        S = self.P[ua][sl]
        l1 = np.linalg.norm(self.off[fa]) * self.s
        l2 = np.linalg.norm(self.off[ha]) * self.s
        d = T - S
        D = np.linalg.norm(d, axis=1)
        dmax = (l1 + l2) * 0.985
        D2 = np.clip(D, abs(l1 - l2) + 0.02, dmax)
        dn = d / (D[:, None] + 1e-9)
        a = np.arccos(np.clip((l1 ** 2 + D2 ** 2 - l2 ** 2) / (2 * l1 * D2), -1, 1))
        pp = pole - (pole * dn).sum(1, keepdims=True) * dn
        pp = norm(pp)
        E = S + dn * (np.cos(a) * l1)[:, None] + pp * (np.sin(a) * l1)[:, None]
        H = S + dn * D2[:, None]
        u1, u2 = norm(E - S), norm(H - E)
        hinge = norm(np.cross(u1, u2))
        # rest directions
        r_u = norm(R[ua] @ self.off[fa])
        r_f = norm(R[fa] @ self.off[ha])
        r_h = norm(np.cross(r_u, r_f))
        F0u, F0f = frame3(r_u[None], r_h[None])[0], frame3(r_f[None], r_h[None])[0]
        Wu = np.einsum("fij,jk->fik", frame3(u1, hinge), F0u.T @ R[ua])
        Wf = np.einsum("fij,jk->fik", frame3(u2, hinge), F0f.T @ R[fa])
        # hand
        fd = norm(R[ha] @ self.off[f"{s} Finger2"])
        side = R[ha] @ (self.off[f"{s} Finger1"] - self.off[f"{s} Finger4"])   # towards the index finger
        sg = 1.0 if s == "L" else -1.0
        pn = norm(np.cross(side, fd)) * sg      # palm normal in the rest pose
        if pn[2] > 0:
            pn = -pn
        self.palm_rest = pn
        qu, qf = m2q(Wu), m2q(Wf)
        if hand_q is not None:
            qh = hand_q[sl]
        else:
            # a wrist bends only so far: the fingers are brought back towards the forearm
            fing = norm(fing)
            ang = np.arccos(np.clip((fing * u2).sum(1), -1, 1))
            lim = np.radians(52)
            k = np.clip((ang - lim) / np.maximum(ang, 1e-6), 0, 1) * (ang > lim)
            ax = norm(np.cross(fing, u2) + 1e-9)
            fing = qrot(qaxis(ax, ang * k), fing)
            F0h = frame3(fd[None], pn[None])[0]
            qh = m2q(np.einsum("fij,jk->fik", frame3(fing, palm), F0h.T @ R[ha]))
        # share the wrist twist with the forearm
        neu = qmul(qf, m2q((R[fa].T @ R[ha])[None]))
        dq = qmul(qh, qinv(neu))
        tw = 2 * np.arctan2((dq[:, 1:] * u2).sum(1), dq[:, 0])
        tw = (tw + np.pi) % (2 * np.pi) - np.pi
        if hand_q is None:
            tl = np.clip(tw, np.radians(-105), np.radians(105))      # nor does a forearm turn further than this
            qh = qmul(self._axis(u2, tl - tw), qh)
            tw = tl
        qf = qmul(self._axis(u2, tw * 0.5), qf)
        pc = self.W[self.par[ua]][sl]
        La = qmul(qinv(pc), qu)
        Lf = qmul(qinv(qu), qf)
        Lh = qmul(qinv(qf), qh)
        for b, Lx in ((ua, La), (fa, Lf), (ha, Lh)):
            self.L[b][sl] = nlerp(self.L[b][sl], Lx, w)
        return H

    def _curl(self, s, amt5):
        if amt5.max() <= 0:
            return
        R = self.rest
        for f in range(5):
            amt = amt5[:, f]
            chain = [f"{s} Finger{f}", f"{s} Finger{f}1", f"{s} Finger{f}2"]
            for j, b in enumerate(chain):
                pr = self.par[b]
                fd = R[f"{s} Hand"] @ self.off[f"{s} Finger2"]
                side = R[f"{s} Hand"] @ (self.off[f"{s} Finger1"] - self.off[f"{s} Finger4"])
                ax = norm(side) * (1 if s == "L" else -1)
                # bending towards the palm: rotate finger direction into the palm normal
                pn = norm(np.cross(side, fd)) * (1 if s == "L" else -1)
                if pn[2] > 0:
                    pn = -pn
                ax = norm(np.cross(norm(fd), pn))
                if f == 0:
                    ax = norm(ax * 0.3 + norm(fd) * (0.8 if s == "L" else -0.8) * -1)
                    ang = np.radians((18, 30, 35)[j])
                else:
                    ang = np.radians((62, 78, 55)[j])
                lp = R[pr].T @ ax      # axis in the parent frame
                rest_l = m2q((R[pr].T @ R[b])[None])
                full = qmul(qaxis(lp, np.array([ang]))[0:1], rest_l)
                self.L[b] = nlerp(self.L[b], np.repeat(nlerp(np.repeat(rest_l, len(amt), 0), np.repeat(full, len(amt), 0), amt),
                                                       1, 0), np.minimum(1, amt * 4))

    # ---------------------------------------------------------------- face
    def face_curves(self, n):
        t = self.t
        K = {}

        def add(k, v):
            K[k] = np.maximum(K.get(k, 0), v)
        r = random.Random(seed_of(self.name + "blink"))
        bl = np.zeros(n)
        x = r.uniform(0.3, 3)
        while x < n / FPS:
            i = int(x * FPS)
            for d, v in ((0, 0.55), (1, 1.0), (2, 0.8), (3, 0.3)):
                if i + d < n:
                    bl[i + d] = v
            x += r.choice([r.uniform(0.25, 0.5), r.uniform(1.6, 5.0), r.uniform(1.6, 5.0), r.uniform(2, 6)])
        add("AK_09_EyeBlinkLeft", bl)
        add("AK_10_EyeBlinkRight", bl)
        for env, chars, t0 in self.lips:
            env = np.asarray(env, np.float64)
            m = len(env)
            SUB = 6
            i0 = int(t0 * FPS) - 3
            ts = (np.arange((m + 12) * SUB) / SUB + i0) / FPS - t0 + 0.028      # lips are a little ahead of the sound
            en = np.interp(ts, (np.arange(m) + 0.5) / FPS, env, left=0, right=0)
            en = np.convolve(en, np.ones(7) / 7, "same")
            loud = np.clip(en / (np.percentile(env, 90) + 1e-6), 0, 1.15)
            cur, shut = {}, np.zeros(len(ts))
            for k, (c, a0, a1) in enumerate(chars):
                c = LAT.get(c.lower(), c.lower())
                if c not in VIS:
                    continue
                nx = chars[k + 1][1] if k + 1 < len(chars) else a1 + 0.06
                a1 = min(max(a0 + 0.045, nx), a0 + 0.34)
                vis, wt = VIS[c]
                vow = c in "аяоёуюэеиы"
                if vis in ("AA_VI_01_PP", "AA_VI_02_FF"):
                    y = smooth((ts - a0 + 0.045) / 0.045) * smooth((a1 + 0.03 - ts) / 0.05)
                    shut = np.maximum(shut, y)
                    amp = 1.0
                else:
                    y = smooth((ts - a0 + 0.05) / 0.07) * smooth((a1 + 0.055 - ts) / 0.08)
                    amp = (0.42 + 0.58 * loud) * (1.0 if vow else 0.62) * min(1.0, 0.55 + (a1 - a0) * 4.5)
                cur[vis] = np.maximum(cur.get(vis, 0), y * amp)
            tot = sum(cur.values()) + 1e-9 if cur else np.ones(len(ts))
            jaw = np.zeros(len(ts))
            for vis, y in cur.items():
                closing = vis in ("AA_VI_01_PP", "AA_VI_02_FF")
                y = y if closing else y / np.maximum(1.0, tot) * (1 - 0.92 * shut)
                jaw += y * JAW.get(vis, 0.0)
                Y = y.reshape(-1, SUB)
                v = (Y.max(1) if closing else Y.mean(1)) * 0.74
                out = np.zeros(n)
                j0, j1 = max(0, i0), min(n, i0 + len(v))
                if j1 > j0:
                    out[j0:j1] = v[j0 - i0:j1 - i0]
                add(vis, out)
            v = (jaw * (0.5 + 0.5 * loud) * (1 - shut)).reshape(-1, SUB).mean(1)
            out, y2 = np.zeros(n), np.zeros(n)
            j0, j1 = max(0, i0), min(n, i0 + len(v))
            if j1 > j0:
                out[j0:j1] = v[j0 - i0:j1 - i0]
                add("AK_25_JawOpen", out)
                br = np.clip(spring(loud.reshape(-1, SUB).mean(1), 5.0) - 0.45, 0, 1) * 0.5
                y2[j0:j1] = br[j0 - i0:j1 - i0]
                add("AK_03_BrowInnerUp", y2 * (0.3 + 0.5 * r.random()))
        for t0, t1, kw, fade in self.exprs:
            w = smooth((t - t0) / fade) * smooth((t1 - t) / fade)
            for k, v in kw.items():
                for kk in EXPR.get(k, [k]):
                    add(kk, w * v)
        return K


JAW = {"AA_VI_10_aa": 0.26, "AA_VI_13_O": 0.17, "AA_VI_11_E": 0.13, "AA_VI_12_I": 0.05, "AA_VI_14_U": 0.05}

EXPR = {
    "frown": ["AK_01_BrowDownLeft", "AK_02_BrowDownRight"],
    "worry": ["AK_03_BrowInnerUp"],
    "squint": ["AK_19_EyeSquintLeft", "AK_20_EyeSquintRight"],
    "wide": ["AK_21_EyeWideLeft", "AK_22_EyeWideRight"],
    "smile": ["AK_44_MouthSmileLeft", "AK_45_MouthSmileRight"],
    "smirk": ["AK_44_MouthSmileLeft"],
    "sad": ["AK_30_MouthFrownLeft", "AK_31_MouthFrownRight"],
    "press": ["AK_36_MouthPressLeft", "AK_37_MouthPressRight"],
    "sneer": ["AK_50_NoseSneerLeft", "AK_51_NoseSneerRight"],
    "brows": ["AK_04_BrowOuterUpLeft", "AK_05_BrowOuterUpRight"],
}

VIS = {}
for ch, v, w in (("а", "AA_VI_10_aa", 1.3), ("я", "AA_VI_10_aa", 1.3), ("о", "AA_VI_13_O", 1.25), ("ё", "AA_VI_13_O", 1.25),
                 ("у", "AA_VI_14_U", 1.1), ("ю", "AA_VI_14_U", 1.1), ("э", "AA_VI_11_E", 1.1), ("е", "AA_VI_11_E", 1.1),
                 ("и", "AA_VI_12_I", 1.0), ("ы", "AA_VI_12_I", 1.0), ("й", "AA_VI_12_I", 0.5),
                 ("м", "AA_VI_01_PP", 0.8), ("п", "AA_VI_01_PP", 0.8), ("б", "AA_VI_01_PP", 0.8),
                 ("ф", "AA_VI_02_FF", 0.8), ("в", "AA_VI_02_FF", 0.7), ("с", "AA_VI_07_SS", 0.8), ("з", "AA_VI_07_SS", 0.8),
                 ("ц", "AA_VI_07_SS", 0.8), ("ш", "AA_VI_06_CH", 0.9), ("щ", "AA_VI_06_CH", 0.9), ("ж", "AA_VI_06_CH", 0.9),
                 ("ч", "AA_VI_06_CH", 0.8), ("т", "AA_VI_04_DD", 0.6), ("д", "AA_VI_04_DD", 0.6), ("н", "AA_VI_08_nn", 0.6),
                 ("л", "AA_VI_08_nn", 0.6), ("р", "AA_VI_09_RR", 0.7), ("к", "AA_VI_05_KK", 0.6), ("г", "AA_VI_05_KK", 0.6),
                 ("х", "AA_VI_05_KK", 0.6)):
    VIS[ch] = (v, w)
LAT = {"l": "л", "u": "а", "n": "н", "c": "", "h": "ч", "m": "м", "o": "а", "e": "", "y": "и"}


def visemes(text):
    import re
    text = re.sub(r"\[[^\]]*\]", "", text).replace("+", "").lower()
    out = []
    for c in text:
        c = LAT.get(c, c)
        if c in VIS:
            out.append(VIS[c])
        elif c in ".,!?…—":
            out.append((None, 1.2))
        elif c == " ":
            out.append((None, 0.15))
    return out or [("AA_VI_10_aa", 1)]


# ============================================================================ stage

def fc_write(owner, path, idx, frames, vals, group=None, constant=False):
    ad = owner.animation_data or owner.animation_data_create()
    if ad.action is None:
        ad.action = bpy.data.actions.new(owner.name + "_act")
    fc = ad.action.fcurve_ensure_for_datablock(owner, path, index=idx)
    kp = fc.keyframe_points
    kp.add(len(frames))
    co = np.empty(len(frames) * 2, np.float32)
    co[0::2] = frames
    co[1::2] = vals
    kp.foreach_set("co", co)
    kp.foreach_set("interpolation", np.full(len(frames), 0 if constant else 1, np.int32))
    fc.update()


class Stage:
    def __init__(self, plan):
        self.plan = plan
        self.n = plan.frames + 1
        self.actors = {}
        self.props = []
        self.post = []

    def add(self, person, pos, yaw=0.0, **kw):
        a = Actor(self, person, pos, yaw, **kw)
        self.actors[a.name] = a
        return a

    def solve(self):
        n = self.n
        A = list(self.actors.values())
        for a in A:
            a.solve_root_pos(n)
        if getattr(self, "movers", None):
            self.crowd_avoid(self.movers)
        for a in A:
            a.solve_yaw(n)
            a.solve_base(n)
            a.fk()
            a.solve_lean(n)
            a.solve_legs(n)
            a.eye0 = a.eye()
            a.P0 = dict(a.P)
        base = {a.name: {k: v.copy() for k, v in a.L.items()} for a in A}
        for a in A:
            a.P0, a.PG, a.WG = dict(a.P), dict(a.P), a.W["Head"].copy()
        A = sorted(A, key=lambda a: getattr(a, "prio", 0))      # who is held comes before who holds
        for k in range(2):      # the second pass lets people look at real hand positions
            self.solve_id = k
            for a in A:
                if k:
                    a.L = {b: v.copy() for b, v in base[a.name].items()}
                    a.fk()
                a.solve_gaze(n)
            for a in A:
                a.PG = dict(a.P)      # after gaze, before arms: shoulders for the hand-offs
                a.WG = a.W["Head"].copy()
            for a in A:
                a.solve_arms(n)
            for a in A:
                a.P0 = dict(a.P)
                a.eye0 = a.eye()
        for f in self.post:
            f(self)

    def bake(self, f0, f1):
        """Write keyframes for frames f0..f1 (1-based scene frames; frame f shows time (f-1)/24)."""
        fr = np.arange(max(1, f0 - 2), min(self.n, f1 + 2) + 1)
        ix = fr - 1
        for a in self.actors.values():
            arm = a.p.arm
            s = a.s
            for b in BODY + ["LEye", "REye"]:
                pr = a.par[b]
                rl = a.rest[b] if pr is None else a.rest[pr].T @ a.rest[b]
                q = qmul(qinv(m2q(rl[None])), a.L[b][ix])
                sg = np.where((q[1:] * q[:-1]).sum(1) < 0, -1.0, 1.0)
                q[1:] *= np.cumprod(sg)[:, None]
                for k in range(4):
                    fc_write(arm, f'pose.bones["{b}"].rotation_quaternion', k, fr, q[:, k])
            d = a.pel[ix] / s - a.off["Pelvis"]
            if getattr(a, "gone", None) is not None:         # behind a closed door: out of the way
                d[ix >= a.gone * FPS, 2] -= 6.0
            loc = d @ a.rest["Pelvis"]
            for k in range(3):
                fc_write(arm, 'pose.bones["Pelvis"].location', k, fr, loc[:, k])
            K = a.face_curves(self.n)
            sk = a.p.head.data.shape_keys
            if sk:
                have = {k.name for k in sk.key_blocks}
                for k, v in K.items():
                    if k in have and v[ix].max() > 0.003:
                        fc_write(sk, f'key_blocks["{k}"].value', 0, fr, v[ix])
        for ob, fn in self.props:
            loc, quat, vis = fn(ix)
            ob.rotation_mode = "QUATERNION"
            sg = np.where((quat[1:] * quat[:-1]).sum(1) < 0, -1.0, 1.0)
            quat[1:] *= np.cumprod(sg)[:, None]
            for k in range(3):
                fc_write(ob, "location", k, fr, loc[:, k])
            for k in range(4):
                fc_write(ob, "rotation_quaternion", k, fr, quat[:, k])
            fc_write(ob, "hide_render", 0, fr, np.where(vis, 0.0, 1.0), constant=True)
