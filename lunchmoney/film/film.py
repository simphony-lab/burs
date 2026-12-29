"""Staging of the episode "Первая смена" in the new look: who stands where, who looks at whom, hands, money, cameras."""
import json
import math
import os
import random
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import motion as M  # noqa: E402
import people as P  # noqa: E402
import sets as S  # noqa: E402
import plan as PL  # noqa: E402

FPS = 24.0
LINES = PL.LINES
TEXT = json.load(open(os.path.join(os.path.dirname(HERE), "data", "texts.json")))
smooth = M.smooth


def V(*a):
    return np.array(a, np.float64)


# ============================================================================ camera

class Cam:
    """Reportage camera: smooth moves between keys + operator's hands. Key: (t, pos, target, lens) where pos / target are
    points, or (actor, (dx, dy, dz)) = follow the actor's head."""

    def __init__(self, st, sid, t0, t1, keys, shake=1.0, fstop=2.8, focus=None, walk=0.0, seed=0):
        self.st, self.sid, self.t0, self.t1 = st, sid, t0, t1
        self.keys, self.shake, self.fstop, self.focus, self.walk = keys, shake, fstop, focus, walk
        self.seed = P.seed_of(sid) % 1000

    def _pt(self, p, n):
        if isinstance(p[0], str):
            a = self.st.actors[p[0]]
            off = np.array(p[1], np.float64) if len(p) > 1 else np.zeros(3)
            e = a.eye_s
            return e + off
        return np.repeat(np.array(p, np.float64)[None], n, 0)

    def solve(self, n):
        t = np.arange(n) / FPS
        ks = self.keys
        kt = np.array([k[0] for k in ks], np.float64)
        A = [self._pt(k[1], n) for k in ks]
        B = [self._pt(k[2], n) for k in ks]
        Ln = [float(k[3]) for k in ks]
        pos, tgt, lens = A[0].copy(), B[0].copy(), np.full(n, Ln[0])
        for i in range(1, len(ks)):
            u = smooth((t - kt[i - 1]) / max(1e-3, kt[i] - kt[i - 1]))
            m = t >= kt[i - 1]
            pos[m] = (A[i - 1] * (1 - u[:, None]) + A[i] * u[:, None])[m]
            tgt[m] = (B[i - 1] * (1 - u[:, None]) + B[i] * u[:, None])[m]
            lens[m] = (Ln[i - 1] * (1 - u) + Ln[i] * u)[m]
        # operator's hands: slow sway + small tremor
        r = random.Random(self.seed)

        def nz(fs, amps):
            return sum(a * np.sin(2 * np.pi * f * r.uniform(0.85, 1.15) * t + r.uniform(0, 6.28)) for f, a in zip(fs, amps))
        s = self.shake
        F = (0.16, 0.37, 0.83, 1.9, 3.7)
        off = np.stack([nz(F, (0.012, 0.007, 0.003, 0.0010, 0.0003)) for _ in range(3)], 1) * s
        if self.walk:
            ph = 2 * np.pi * 1.75 * t
            off[:, 2] += 0.011 * self.walk * np.sin(ph)
            off[:, 0] += 0.007 * self.walk * np.sin(ph / 2)
        yaw = nz(F, (0.42, 0.30, 0.16, 0.055, 0.018)) * s
        pit = nz(F, (0.32, 0.24, 0.13, 0.05, 0.016)) * s + (0.12 * self.walk * np.sin(2 * np.pi * 1.75 * t + 0.7) if self.walk else 0)
        rol = nz(F[:3], (0.45, 0.25, 0.08)) * s
        pos = pos + off
        d = tgt - pos
        y = np.arctan2(d[:, 0], d[:, 1]) + np.radians(yaw)
        p = np.arctan2(d[:, 2], np.hypot(d[:, 0], d[:, 1])) + np.radians(pit)
        # quaternion: Rz(-y) Rx(90+p) Rz(roll)
        q = M.qmul(M.qmul(M.qaxis((0, 0, 1), -y), M.qaxis((1, 0, 0), np.pi / 2 + p)), M.qaxis((0, 0, 1), np.radians(rol)))
        fo = self._pt(self.focus, n) if self.focus is not None and not callable(self.focus) else tgt
        if isinstance(self.focus, list):
            fo = tgt
        dist = np.linalg.norm(fo - pos, axis=1)
        return pos, q, lens, dist


# ============================================================================ stage with film helpers

class Film(M.Stage):
    def __init__(self, scene):
        super().__init__(PL.SCENES[scene]())
        self.scene = scene
        self.cu = self.plan.cues
        self.ev = self.plan.ev
        self.cams = []
        self.r = random.Random(P.seed_of(scene))
        self.puffs = []
        self.keyed = []

    def cast(self, name, pos, yaw=0.0, base=None, detail=True, **kw):
        a = self.add(P.make(name, detail=detail), pos, yaw, base=base, **kw)
        a.main = True
        return a

    def extra(self, name, i, pos, yaw=0.0, base=None, detail=False, **over):
        a = self.add(P.make(name, P.EXTRAS[i % len(P.EXTRAS)], detail=detail, **over), pos, yaw, base=base)
        a.main = False
        return a

    # ---------------------------------------------------------------- talk
    def say(self, lid, to=None, listen=(), gesture=0.0, clip=None, off=None, look_t=0.25, side=None, puff=True):
        t0, t1 = self.cu[lid]
        who = LINES[lid]["who"]
        a = self.actors[who]
        a.lips.append((LINES[lid]["env"], M.visemes(TEXT[lid]), t0))
        if to is not None:
            a.look(t0 - look_t, to)
        if gesture:
            c = clip or a.r.choice(M.TALKS)
            mask = M.UPPER - {"Head", "Neck"} if side is None else {b for b in M.ARMS if b.startswith(side)}
            a.play(t0 - 0.25, t1 + 0.45, c, off=a.r.uniform(1.0, 8.0) if off is None else off, mask=mask, w=gesture, fade=0.4)
        a.nod(t0 + 0.12 * (t1 - t0) + 0.1, 3.5)
        if t1 - t0 > 1.6:
            a.nod(t0 + (t1 - t0) * 0.72, 4.5)
        a.expr(t0 - 0.2, t1 + 0.3, frown=0.12 + 0.1 * a.r.random())
        for k, n in enumerate(listen):
            b = self.actors[n]
            if b is not a:
                b.look(t0 + 0.12 + 0.3 * b.r.random(), who)
        return t0, t1

    def hands(self, a, t0, t1, left=None, right=None):
        if left:
            a.hold("L", t0, t1, left)
        if right:
            a.hold("R", t0, t1, right)

    # ---------------------------------------------------------------- hands-on actions
    def side_to(self, a, xy, t):
        i = min(self.n - 1, int(t * FPS))
        d = np.asarray(xy) - a.root[i]
        y = math.radians(a.yaw[i])
        return "L" if d[0] * math.cos(y) + d[1] * math.sin(y) > 0 else "R"

    def handoff(self, giver, receiver, t, gs, rs, prop="notes", keep=1.0, after="pocket", src="lap", z=None, ratio=0.5):
        """Giver's hand brings the money out, the receiver's open palm takes it, both watch it happen."""
        g, r = self.actors[giver], self.actors[receiver]
        i = int(t * FPS)
        key = {}

        def M_(_=None):
            if "m" not in key:
                a, b = g.PG[f"{gs} UpperArm"][i], r.PG[f"{rs} UpperArm"][i]
                m = a * (1 - ratio) + b * ratio
                m[2] = z if z is not None else min(a[2], b[2]) - 0.16
                for s, act in ((a, g), (b, r)):
                    L = (np.linalg.norm(act.off[f"{gs} Forearm"]) + np.linalg.norm(act.off[f"{gs} Hand"])) * act.s * 0.93
                    d = m - s
                    if np.linalg.norm(d) > L:
                        m = s + d / np.linalg.norm(d) * L
                key["m"], key["a"], key["b"] = m, a, b
            return key["m"]

        def chest(act, sd, ii, down=0.30, fw=0.20):
            s = act.PG[f"{sd} UpperArm"][min(self.n - 1, ii)]
            f = M.fwd(act.yaw[min(self.n - 1, ii)])
            return s + V(f[0] * fw, f[1] * fw, -down)

        def gk(_):
            m = M_()
            d = M.norm(key["b"] - key["a"])
            w = m - d * 0.16      # the wrist stays behind the fingers
            p0 = chest(g, gs, i - 14, 0.42 if src == "lap" else 0.36, 0.16)
            return [(t - 0.75, p0), (t - 0.05, w), (t + 0.22, w), (t + 0.8, chest(g, gs, i + 18, 0.38, 0.18))]

        def rk(_):
            m = M_()
            d = M.norm(key["b"] - key["a"])
            w = m + d * 0.13 - V(0, 0, 0.015)
            pre = m + d * 0.24
            c = chest(r, rs, i + 20, 0.27, 0.24)
            return [(t - 0.5, pre), (t, w), (t + 0.22, w), (t + 0.75, c), (t + max(keep, 0.8), c)]
        gd = lambda s: M.norm(r.PG[f"{rs} UpperArm"][i] - g.PG[f"{gs} UpperArm"][i])
        rd = lambda s: -gd(s) + V(0, 0, -0.1)
        g.reach(gs, t - 1.05, t + 0.95, gk, palm=lambda s: V(0, 0, -1.0) + 0.25 * np.cross(gd(s), V(0, 0, 1)), fingers=gd, curl=0.42,
                fade=(0.45, 0.45))
        r.reach(rs, t - 0.75, t + keep + 0.45, rk, palm=lambda s: V(0, 0, 1.0), fingers=rd, curl=0.05, fade=(0.42, 0.5))
        r.curl(rs, t + 0.10, t + keep + 0.4, 0.5, 0.15)
        g.look(t - 0.85, (receiver, f"{rs} Hand"))
        g.look(t + 0.55, receiver)
        r.look(t - 0.55, (giver, f"{gs} Hand"))
        r.look(t + 0.7, giver)
        ob = money(f"m_{giver}_{i}", 5 if prop == "stack" else 3) if prop != "wallet" else wallet(f"w_{i}")
        self.carry(ob, [(t - 0.72, g, gs), (t + 0.12, r, rs)], t + keep + 0.18)
        return self

    def carry(self, ob, owners, t_end):
        def fn(ix):
            n = self.n
            loc, q = np.zeros((n, 3)), np.zeros((n, 4))
            q[:, 0] = 1
            tt = np.arange(n) / FPS
            for k, (t0, a, s) in enumerate(owners):
                m = tt >= t0
                W, Pp = a.W[f"{s} Hand"], a.P[f"{s} Hand"]
                R = a.rest[f"{s} Hand"]
                fd = M.norm(R @ a.off[f"{s} Finger2"])
                side = M.norm(R @ (a.off[f"{s} Finger1"] - a.off[f"{s} Finger4"]))
                pn = np.cross(side, fd)
                pn = pn if pn[2] < 0 else -pn
                g = (a.P[f"{s} Finger1"] + a.P[f"{s} Finger2"]) / 2
                L = lambda v: M.qrot(W, R.T @ np.asarray(v))
                loc[m] = (g + L(fd) * 0.052 + L(pn) * 0.026 + L(side) * 0.012)[m]
                F3 = np.stack([L(fd), L(side), np.cross(L(fd), L(side))], -1)
                q[m] = M.m2q(F3)[m]
            vis = (tt >= owners[0][0]) & (tt <= t_end)
            return loc[ix], q[ix].copy(), vis[ix]
        self.props.append((ob, fn))

    def pat(self, who, whom, t0, t1, side, n=3):
        a, b = self.actors[who], self.actors[whom]
        i = int((t0 + 0.6) * FPS)

        def keys(_):
            me = a.PG[f"{side} UpperArm"][i]
            c = [b.PG[f"{s} UpperArm"][i] for s in "LR"]
            sh = min(c, key=lambda p: np.linalg.norm(p - me))
            d = M.norm((me - sh) * V(1, 1, 0))
            ctr = b.PG["Neck"][i]
            tg = sh + V(0, 0, 0.115) + d * 0.09 + M.norm((sh - ctr) * V(1, 1, 0)) * 0.03
            k = [(t0 + 0.45, tg)]
            t = t0 + 0.55
            for _ in range(n):
                k += [(t + 0.14, tg + V(0, 0, 0.065) + d * 0.02), (t + 0.27, tg)]
                t += 0.42
            k.append((t1 - 0.55, tg))
            fw = M.fwd(a.yaw[min(self.n - 1, int(t1 * FPS))])
            k.append((t1 - 0.05, me + V(fw[0] * 0.24, fw[1] * 0.24, -0.42)))
            return k
        dirn = lambda s: M.norm(M.norm((min([b.PG[f"{q} UpperArm"][i] for q in "LR"], key=lambda p: np.linalg.norm(p - a.PG[f"{side} UpperArm"][i])) -
                                         a.PG[f"{side} UpperArm"][i]) * V(1, 1, 0)) + V(0, 0, -0.15))
        a.reach(side, t0, t1, keys, palm=V(0, 0, -1), fingers=dirn, curl=0.12, fade=(0.45, 0.3), elbow=(0.6, -0.4, -0.6))

    def fix_hat(self, who, t, dur=1.7):
        a = self.actors[who]
        h = a.p.head_frame()
        hb = np.array(a.p.arm.data.bones["Head"].head_local)
        zf = getattr(a.p, "hat_z", h["ey"] + 0.05)
        for s in "LR":
            sg = 1 if s == "L" else -1

            def keys(sv, sg=sg):
                def pt(tt, ex, dz):
                    i = min(self.n - 1, int(tt * FPS))
                    loc = a.rest["Head"].T @ (np.array([sg * (h["rx"] + ex), h["cy"] - 0.035, zf + dz]) - hb) * a.s
                    return a.PG["Head"][i] + M.qrot(a.WG[i:i + 1], loc[None])[0]
                def ch(tt, up):
                    i = min(self.n - 1, int(tt * FPS))
                    s_ = a.PG[f"{'L' if sg > 0 else 'R'} UpperArm"][i]
                    f_ = M.fwd(a.yaw[i])
                    return s_ + V(f_[0] * 0.27, f_[1] * 0.27, up)
                return [(t + 0.05, ch(t, -0.22)), (t + 0.42, pt(t + 0.42, 0.085, -0.095)), (t + 0.55, pt(t + 0.5, 0.062, -0.085)), (t + 0.8, pt(t + 0.8, 0.060, -0.066)),
                        (t + 1.05, pt(t + 1.05, 0.060, -0.100)), (t + 1.25, pt(t + 1.25, 0.064, -0.092)), (t + dur - 0.05, ch(t + dur, -0.30))]
            a.reach(s, t, t + dur, keys, palm=lambda sv, sg=sg: V(-sg * 1.0, 0, 0) @ rotz(a.yaw[int(t * FPS)]).T,
                    fingers=lambda sv, sg=sg: V(-sg * 0.15, -0.35, 0.9) @ rotz(a.yaw[int(t * FPS)]).T, curl=0.3, elbow=(1.0, 0.0, -0.6),
                    fade=(0.25, 0.35))
        a.nod(t + 0.45, 7)

    def steps(self, a, t0, t1):
        pass

    # ---------------------------------------------------------------- cameras
    def cam(self, sid, t0, t1, keys, **kw):
        self.cams.append(Cam(self, sid, t0, t1, keys, **kw))

    def solve(self):
        for a in self.actors.values():
            a.eye_s = None
        super().solve()

    def finish(self, f0, f1):
        n = self.n
        for a in self.actors.values():
            e = a.eye()
            a.eye_s = M.spring(e, 6.0)      # smoothed head for the camera to follow
        co = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        bpy.context.scene.collection.objects.link(co)
        bpy.context.scene.camera = co
        co.data.sensor_width = 36
        co.data.clip_start, co.data.clip_end = 0.03, 400
        co.rotation_mode = "QUATERNION"
        co.data.dof.use_dof = True
        fr = np.arange(f0 - 2, f1 + 3)
        ix = np.clip(fr - 1, 0, n - 1)
        # the baked range belongs to one shot: use the camera that is live in the middle of it
        tm = ((f0 + f1) / 2 - 1) / FPS
        c = next((c for c in self.cams if c.t0 <= tm < c.t1), self.cams[-1])
        self.live = c
        pos, q, lens, dist = c.solve(n)
        for k in range(3):
            M.fc_write(co, "location", k, fr, pos[ix, k])
        q = q[ix]
        for k in range(4):
            M.fc_write(co, "rotation_quaternion", k, fr, q[:, k])
        M.fc_write(co.data, "lens", 0, fr, lens[ix])
        M.fc_write(co.data, "dof.focus_distance", 0, fr, dist[ix])
        co.data.dof.aperture_fstop = c.fstop
        self.cam_pos, self.cam_q = pos, q
        self.co = co
        self.bake(f0, f1)
        if self.scene == "s1":
            self._breath(f0, f1, pos)
            for ob, sp, wx, wy, ph, H in self.set.snowfall():
                t = (fr - 1) / FPS
                M.fc_write(ob, "location", 2, fr, -((t * sp + ph) % H))
                M.fc_write(ob, "location", 0, fr, wx * t * 0 + 0.12 * np.sin(t * 0.7 + ph))
                M.fc_write(ob, "location", 1, fr, 0.10 * np.sin(t * 0.5 + ph * 2))

    def shot_of(self, t):
        for c in self.cams:
            if c.t0 <= t < c.t1:
                return c
        return self.cams[-1]

    # ---------------------------------------------------------------- frost breath
    def _breath(self, f0, f1, cam):
        mat = puff_mat()
        ev = []
        for a in self.actors.values():
            r = random.Random(P.seed_of(a.name + "br"))
            if not a.main:
                continue
            busy = []
            for env, seq, t0 in a.lips:
                d = len(env) / FPS
                t = t0 + 0.12
                while t < t0 + d:
                    ev.append((a, t, 0.75, r.random()))
                    t += r.uniform(0.22, 0.38)
                busy.append((t0 - 0.6, t0 + d + 0.6))
            t = r.uniform(0, 3)
            while t < self.n / FPS:
                if not any(x < t < y for x, y in busy):
                    for k in range(3):
                        ev.append((a, t + k * 0.16, 0.5, r.random()))
                t += r.uniform(2.6, 3.8)
        LIFE = 1.5
        k = 0
        for a, t, amp, rnd in ev:
            fa, fb = t * FPS + 1, (t + LIFE) * FPS + 1
            if fb < f0 - 1 or fa > f1 + 1:
                continue
            ob = mesh_quad(f"puff{k}", mat)
            k += 1
            fr = np.arange(max(f0 - 2, int(fa) - 1), min(f1 + 3, int(fb) + 2))
            i0 = min(self.n - 1, int(t * FPS))
            head = a.eye()[i0]
            fw = M.qrot(a.W["Head"][i0:i0 + 1], a.rest["Head"].T @ np.array([0, -1.0, 0]))[0]
            mouth = head + fw * 0.075 + V(0, 0, -0.075)
            u = np.clip(((fr - 1) / FPS - t) / LIFE, 0, 1)
            p = mouth + np.outer(0.42 * (1 - (1 - u) ** 2.2), fw + V(0, 0, 0.12)) + np.outer(u ** 1.5 * 0.16, V(0.45 * (rnd - 0.3), 0.2, 0.9))
            s = 0.055 + 0.26 * u ** 0.7
            al = amp * np.minimum(1, u * 9) * (1 - u) ** 1.7 * ((u > 0) & (u < 1))
            for j in range(3):
                M.fc_write(ob, "location", j, fr, p[:, j])
                M.fc_write(ob, "scale", j, fr, s)
            M.fc_write(ob, "color", 3, fr, al)
            M.fc_write(ob, "color", 0, fr, np.full(len(fr), rnd))
            c = ob.constraints.new("COPY_ROTATION")
            c.target = self.co


def rotz(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])


def mesh_quad(name, mat):
    ob = P.mesh_obj(name, [(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)], [(0, 1, 2, 3)], [mat],
                    [(0, 0), (1, 0), (1, 1), (0, 1)], smooth=False)
    ob.visible_shadow = False
    ob.visible_diffuse = False
    ob.visible_glossy = False
    return ob


def puff_mat():
    m = bpy.data.materials.new("puff")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    L = nt.links.new
    out, mix, tr, em = N("ShaderNodeOutputMaterial"), N("ShaderNodeMixShader"), N("ShaderNodeBsdfTransparent"), N("ShaderNodeEmission")
    em.inputs[0].default_value = (0.86, 0.90, 1.0, 1)
    em.inputs[1].default_value = 0.85
    tc, oi = N("ShaderNodeTexCoord"), N("ShaderNodeObjectInfo")
    vm = N("ShaderNodeVectorMath")
    vm.operation = "SUBTRACT"
    vm.inputs[1].default_value = (0.5, 0.5, 0)
    L(tc.outputs["UV"], vm.inputs[0])
    ln = N("ShaderNodeVectorMath")
    ln.operation = "LENGTH"
    L(vm.outputs[0], ln.inputs[0])
    mr = N("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHERSTEP"
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.0, 0.5
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1.0, 0.0
    L(ln.outputs["Value"], mr.inputs[0])
    nz = N("ShaderNodeTexNoise")
    nz.noise_dimensions = "4D"
    nz.inputs["Scale"].default_value = 3.2
    nz.inputs["Detail"].default_value = 4.0
    L(tc.outputs["UV"], nz.inputs["Vector"])
    sep = N("ShaderNodeSeparateColor")
    L(oi.outputs["Color"], sep.inputs[0])
    mw = N("ShaderNodeMath")
    mw.operation = "MULTIPLY"
    mw.inputs[1].default_value = 40.0
    L(sep.outputs[0], mw.inputs[0])
    L(mw.outputs[0], nz.inputs["W"])
    r2 = N("ShaderNodeMapRange")
    r2.inputs["From Min"].default_value, r2.inputs["From Max"].default_value = 0.35, 0.75
    L(nz.outputs[0], r2.inputs[0])
    a = N("ShaderNodeMath")
    a.operation = "MULTIPLY"
    L(mr.outputs[0], a.inputs[0])
    L(r2.outputs[0], a.inputs[1])
    b = N("ShaderNodeMath")
    b.operation = "MULTIPLY"
    L(a.outputs[0], b.inputs[0])
    L(oi.outputs["Alpha"], b.inputs[1])
    L(b.outputs[0], mix.inputs[0])
    L(tr.outputs[0], mix.inputs[1])
    L(em.outputs[0], mix.inputs[2])
    L(mix.outputs[0], out.inputs[0])
    return m


def money(name, n=3):
    """A few slightly bent banknotes (long side across the fingers)."""
    mt = bpy.data.materials.get("note") or note_mat()
    r = random.Random(P.seed_of(name))
    v, f, uv = [], [], []
    for k in range(n):
        a = math.radians((k - n / 2) * 7 + r.uniform(-3, 3))
        c, s = math.cos(a), math.sin(a)
        b = len(v)
        for i in range(7):
            for j in range(2):
                x, y = (i / 6 - 0.30) * 0.15, (j - 0.5) * 0.065
                z = 0.0018 * k + 0.010 * math.sin(i / 6 * 2.6 + k) - 0.02 * max(0, i / 6 - 0.45) ** 1.5
                v.append((x * c - y * s, x * s + y * c, z))
                uv.append((i / 6, j))
        for i in range(6):
            f.append((b + i * 2, b + i * 2 + 2, b + i * 2 + 3, b + i * 2 + 1))
    return P.mesh_obj(name, v, f, [mt], uv)


def note_mat():
    M_ = P.Mat("note")
    tc = M_.node("ShaderNodeTexCoord")
    nz = M_.node("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 9.0
    nz.inputs["Detail"].default_value = 8.0
    M_.link(tc.outputs["UV"], nz.inputs["Vector"])
    rp = M_.node("ShaderNodeValToRGB")
    e = rp.color_ramp.elements
    e[0].position, e[1].position = 0.35, 0.7
    e[0].color, e[1].color = (0.16, 0.27, 0.22, 1), (0.62, 0.66, 0.52, 1)
    M_.link(nz.outputs[0], rp.inputs[0])
    M_.link(rp.outputs[0], M_.b.inputs["Base Color"])
    M_.set(rough=0.7, spec=0.2)
    return M_.m


def wallet(name):
    mt = bpy.data.materials.get("walletm") or S.plain("walletm", (0.20, 0.11, 0.07), 0.45, bump=0.4, scale=200)
    b = S.Batch(name)
    b.box(-0.03, 0.07, -0.055, 0.055, -0.008, 0.008, mt)
    return b.done(bevel=0.004)


SPOT = {"bob": (1.22, 0.0), "artem": (1.02, 0.92), "karim": (1.02, -0.92)}


def at_table(T, who, side=1):
    dx, dy = SPOT[who]
    return (T[0] + side * dx, T[1] + dy)


# ============================================================================ scene 1: the yard

def s1(st):
    st.set = S.Yard()
    cu, ev = st.cu, st.ev
    john = st.cast("john", (-4.95, 10.75), 60, base="idle_waiting_01")
    bob = st.cast("bob", (-3.95, 9.95), 60, base="idle_neutral_03")
    maxim = st.cast("maxim", (-2.65, 10.6), -80, base="gestic_listen_neutral_03")
    karim = st.cast("karim", (-4.80, 8.55), 130, base="idle_neutral_07")
    artem = st.cast("artem", (-3.45, 8.35), 170, base="idle_waiting_02")
    f0 = st.cast("friend0", (-2.15, 11.45), -60, base="gestic_listen_relaxed_01")
    f1 = st.cast("friend1", (-1.85, 9.75), -100, base="idle_neutral_08")
    for a, tg in ((john, "bob"), (bob, "maxim"), (maxim, "bob"), (karim, "bob"), (artem, "bob"), (f0, "bob"), (f1, "bob")):
        a.turn(0, tg)
        a.look(0, tg)
    st.hands(john, -1, cu["s1_07"][0] - 1.0, "jacket", "jacket")
    st.hands(karim, -1, 60, "jacket", None)
    st.hands(f1, -1, 60, "jacket", "jacket")
    st.hands(artem, -1, cu["s1_12"][0], "pocket", "pocket")
    # life behind: pull-ups, talk by the bars, somebody walks by the fence
    g1 = st.extra("gym1", 6, (0.40, 19.30), 180, base="idle_neutral_04", hat=P.beanie((0.25, 0.12, 0.1)))
    g2 = st.extra("gym2", 1, (1.9, 18.0), 20, base="gestic_talk_neutral_02")
    g3 = st.extra("gym3", 12, (2.6, 18.9), -80, base="gestic_listen_neutral_01")
    w1 = st.extra("pass1", 10, (4.9, 27.0), 0)
    w1.walk(0.0, 32.0, (4.6, -10.0))
    w2 = st.extra("pass2", 12, (5.7, -9.0), 180, hat=P.beanie((0.10, 0.11, 0.14)))
    w2.walk(6.0, 42.0, (5.4, 34.0))
    w3 = st.extra("pass3", 3, (3.4, 33.0), 0)
    w3.walk(20.0, 49.0, (3.0, 2.0))
    g2.look(0, "gym1")
    g3.look(0, "gym2")
    # pull-ups: hands on the bar, body goes up and down
    bar = st.set.bar
    for s, dy in (("L", 0.24), ("R", -0.24)):
        g1.reach(s, -5, 60, [(0, (bar.x, bar.y + dy * -1, bar.z - 0.02))], palm=V(1.0, 0, 0), fingers=V(0.2, 0, 1.0), curl=0.9, elbow=(0.8, -0.7, 0.4))
    g1.root_ev.append(("turn", 0, 90.0))
    t = 0.8
    while t < 46:
        g1.zoff.append((t, t + 1.5, 0.46, 0.6))
        t += 2.0 + (0.9 if int(t) % 5 == 0 else 0)
    g1.zoff.append((-5, 60, 0.13, 0.1))
    crowd = ["john", "maxim", "friend0", "friend1", "karim", "artem"]
    st.say("s1_01", "john", crowd, gesture=0.75, clip="gestic_talk_neutral_01", off=2.0)
    bob.turn(cu["s1_01"][0] + 0.9, "john")
    st.say("s1_02", "bob", ["bob", "maxim"])
    st.say("s1_03", "john", ["karim", "artem", "maxim"], gesture=0.85, clip="gestic_talk_relaxed_01", off=3.0)
    bob.look(cu["s1_03"][0] + 0.7, "karim")
    bob.look(cu["s1_03"][0] + 1.6, "john")
    st.say("s1_04", "bob", ["bob"], gesture=0.0)
    john.play(cu["s1_04"][0] + 0.2, cu["s1_04"][1] + 0.5, "gestic_shrug_02", 0.3, mask=M.UPPER - M.ARMS, w=0.8)
    st.say("s1_05", "john", ["maxim", "friend0"], gesture=0.9, clip="gestic_talk_cool", off=4.0)
    bob.look(cu["s1_05"][0] + 2.0, "maxim")
    bob.look(cu["s1_05"][0] + 3.6, "john")
    st.say("s1_06", "bob", ["bob", "john", "friend0", "friend1"], gesture=0.8, clip="gestic_talk_relaxed_02", off=2.0)
    maxim.expr(cu["s1_06"][0], cu["s1_06"][1] + 0.8, smile=0.35)
    # John steps in: "Я не тебе вопрос задавал"
    t0, t1 = st.say("s1_07", "maxim", ["maxim", "bob", "friend0", "friend1", "karim", "artem"])
    john.walk(t0 - 0.85, t0 + 0.35, (-4.0, 11.0), face="maxim")
    john.lean(t0 - 0.2, t1 + 1.6, 6)
    john.expr(t0 - 0.6, t1 + 1.8, frown=0.8, squint=0.35, sneer=0.25)
    maxim.expr(t0 + 0.5, t1 + 5, worry=0.7, wide=0.3)
    maxim.walk(t0 + 0.6, t1 + 0.5, (-2.45, 10.65), face="john")
    # Bob turns to John, pats his shoulder and calms him down
    b0, b1 = st.say("s1_08", "john", ["john", "maxim", "karim", "artem"])
    bob.walk(b0 - 0.75, b0 + 0.15, (-3.63, 10.46), face="john")
    bob.turn(b0 + 0.2, "john")
    st.pat("bob", "john", b0 + 0.05, b1 + 0.35, "R", 3)
    john.turn(b0 + 0.55, "bob")
    john.look(b0 + 0.5, "bob")
    john.look(b0 + 2.2, "maxim")
    john.look(b0 + 3.0, "bob")
    st.say("s1_09", "bob", ["bob"])
    john.expr(cu["s1_09"][0] - 0.4, cu["s1_09"][1] + 0.4, press=0.5)
    st.hands(john, cu["s1_09"][0] + 0.2, 60, "jacket", "jacket")
    m0, m1 = st.say("s1_10", "maxim", ["maxim", "john", "friend0"], gesture=0.85, clip="gestic_talk_neutral_02", off=6.0)
    bob.turn(m0 - 0.45, "maxim")
    john.turn(m0 + 0.6, "maxim")
    bob.look(m0 + 2.3, "john")
    bob.look(m0 + 3.1, "maxim")
    st.say("s1_11", "bob", ["bob"])
    maxim.nod(cu["s1_11"][0] - 0.1, 9)
    th = ev["hat"]
    bob.look(th - 0.1, (-3.0, 5.0, 1.5))
    bob.turn(th - 0.35, (-3.0, 6.0))
    st.fix_hat("bob", th + 0.1, 1.75)
    st.say("s1_12", "bob", ["bob", "artem"], gesture=0.0)
    karim.play(cu["s1_12"][0] - 0.2, cu["s1_12"][1] + 0.5, "gestic_talk_relaxed_01", 5.0, mask={b for b in M.ARMS if b.startswith("R")}, w=0.8)
    st.say("s1_13", "karim", ["karim", "artem"])
    bob.turn(cu["s1_13"][0] - 0.2, "karim")
    tl = ev["leave"]
    bob.walk(tl, tl + 12.5, (-3.2, 6.8), (-3.1, -6.0), clip="walk_cool_01")
    karim.walk(tl + 0.25, tl + 12.6, (-4.1, 6.6), (-4.0, -5.7))
    artem.walk(tl + 0.1, tl + 12.4, (-2.35, 6.4), (-2.25, -6.2))
    st.say("s1_14", "bob", ["bob", "karim"])
    st.say("s1_15", "artem", [])
    bob.look(cu["s1_15"][1] + 0.5, None)
    artem.look(cu["s1_15"][1] + 0.7, None)
    john.look(tl + 0.4, "bob")
    maxim.look(tl + 0.7, "bob")
    john.look(tl + 4.0, "maxim")
    maxim.look(tl + 4.5, "john")
    john.turn(tl + 3.8, "maxim")
    # cameras
    c = cu
    a1 = c["s1_01"][1] + 0.12
    st.cam("1A", 0, a1, [(0, (0.75, 4.3, 1.72), (-2.6, 12.0, 1.62), 24), (a1, (-1.15, 6.55, 1.64), (-3.55, 10.5, 1.54), 27)], walk=0.8, fstop=4.0)
    a2 = c["s1_04"][1] + 0.12
    st.cam("1A2", a1, a2, [(a1, (-3.25, 12.15, 1.62), (-4.30, 10.20, 1.56), 29), (a2, (-3.45, 11.95, 1.62), (-4.35, 10.25, 1.57), 32)], focus=("bob", (0, 0, 0)))
    cut = c["s1_05"][0] + 3.45
    a3 = c["s1_05"][1] + 0.18
    st.cam("1A3", a2, cut, [(a2, (-5.45, 9.45, 1.60), (-4.25, 10.45, 1.57), 29), (cut, (-5.35, 9.35, 1.60), (-4.15, 10.35, 1.57), 32)], focus=("bob", (0, 0, 0)))
    st.cam("1A4", cut, a3, [(cut, (-4.75, 11.65, 1.58), (-3.15, 10.2, 1.52), 28), (a3, (-4.65, 11.55, 1.58), (-3.15, 10.25, 1.52), 30)])
    b_ = c["s1_07"][0] - 0.75
    e1 = c["s1_07"][1] + 0.55
    st.cam("1B", a3, e1, [(a3, (-3.30, 9.15, 1.60), ("maxim", (-0.1, 0, -0.08)), 38), (b_, (-3.25, 9.2, 1.60), ("maxim", (-0.1, 0, -0.08)), 40),
                          (b_ + 0.34, (-3.12, 9.45, 1.60), ("john", (0.05, 0, -0.06)), 36), (e1, (-3.02, 9.6, 1.60), ("john", (0.1, 0, -0.06)), 40)], shake=1.35)
    e2 = c["s1_09"][1] + 0.3
    st.cam("1C", e1, e2, [(e1, (-5.40, 9.55, 1.62), (-3.80, 10.70, 1.57), 31), (b0 + 2.4, (-5.30, 9.50, 1.61), (-3.80, 10.68, 1.57), 34),
                          (e2, (-5.15, 9.55, 1.60), ("john", (0.12, -0.1, -0.05)), 38)], shake=1.2, focus=("john", (0, 0, 0)))
    d1 = c["s1_11"][1] + 0.12
    st.cam("1D", e2, d1, [(e2, (-1.62, 10.10, 1.62), ("bob", (0.05, 0.22, -0.08)), 33), (d1, (-1.70, 10.05, 1.62), ("bob", (0.05, 0.20, -0.08)), 36)], focus=("bob", (0, 0, 0)))
    d2 = th + 2.05
    st.cam("1D2", d1, d2, [(d1, (-3.05, 7.95, 1.52), ("bob", (0, 0, -0.02)), 38), (d2, (-3.10, 8.10, 1.52), ("bob", (0, 0, -0.02)), 41)])
    e3 = c["s1_13"][1] + 0.1
    st.cam("1E", d2, e3, [(d2, (-3.95, 6.95, 1.62), (-3.98, 9.40, 1.55), 27), (e3, (-3.92, 7.05, 1.62), (-3.95, 9.40, 1.55), 29)], focus=("karim", (0, 0, 0)), fstop=3.5)
    st.cam("1E2", e3, st.plan.length, [(e3, (-2.7, 3.6, 1.60), (-3.3, 8.6, 1.50), 28), (e3 + 5.2, (-2.4, -1.9, 1.60), (-3.2, 4.2, 1.48), 28),
                                       (st.plan.length, (-1.9, -3.2, 1.60), (-3.6, 9.5, 1.40), 30)], walk=0.9, focus=("bob", (0, 0, 0)), fstop=3.5)


# ============================================================================ corridor crowd

def corridor_life(st, spec):
    """spec: list of (kind, args...)"""
    out = []
    for k, s in enumerate(spec):
        kind = s[0]
        if kind == "walk":
            _, i, p0, p1, t0, sp = s
            a = st.extra(f"cw{k}", i, p0, M.yaw_of(np.array(p1) - np.array(p0)))
            a.walk(t0, t0 + float(np.linalg.norm(np.array(p1) - np.array(p0))) / sp, p1)
        else:
            _, i, p, yaw, clip = s
            a = st.extra(f"cs{k}", i, p, yaw, base=clip)
            if "phone" in clip:
                phone(st, a)
        out.append(a)
    return out


def phone(st, a, side="R"):
    mt = bpy.data.materials.get("phonem") or S.plain("phonem", (0.03, 0.03, 0.035), 0.15, spec=0.5)
    b = S.Batch(f"ph_{a.name}")
    b.box(-0.045, 0.085, -0.035, 0.035, -0.012, -0.003, mt)
    st.carry(b.done(bevel=0.003), [(-1, a, side)], 1e6)


def s2(st):
    st.set = K = S.Corridor(focus=(2.0, 11.0), sun_e=3.0)
    cu, ev = st.cu, st.ev
    te = ev["enter"]
    K.open_doors([(0, 0), (te - 0.55, 0), (te + 0.05, 82), (te + 2.6, 84), (te + 3.6, 0)])
    bob = st.cast("bob", (0.0, -3.4), 180)
    karim = st.cast("karim", (-0.48, -4.3), 180)
    artem = st.cast("artem", (0.50, -4.6), 180)
    stop = cu["s2_03"][1] + 0.1
    bob.walk(te - 1.2, stop, (0.05, 7.6), face=170.0, clip="walk_cool_01")
    karim.walk(te - 1.15, stop + 0.1, (-0.50, -0.6), (-0.72, 7.15), face=165.0)
    artem.walk(te - 1.05, stop + 0.25, (0.45, -0.6), (0.80, 7.0), face=190.0)
    corridor_life(st, [
        ("walk", 1, (-0.9, 9.0), (-0.7, 26.0), 0.0, 1.15), ("walk", 2, (0.9, 21.0), (1.22, 12.3), 1.0, 1.1), ("walk", 13, (1.1, 21.6), (1.30, 13.3), 1.05, 1.1),
        ("walk", 4, (-1.0, 26.0), (-1.15, 4.0), 2.5, 1.2), ("walk", 9, (0.2, 30.0), (0.4, 12.0), 0.0, 1.1),
        ("walk", 10, (-1.05, 4.2), (-0.6, 9.0), 0.0, 1.05),
        ("stand", 3, (1.30, 10.6), -100, "cell_phone_textmessage"), ("stand", 5, (-1.35, 9.9), 150, "gestic_talk_excited_01"),
        ("stand", 7, (-1.2, 11.1), 20, "gestic_listen_excited_01"), ("stand", 14, (1.32, 14.3), -80, "idle_waiting_01"),
        ("stand", 11, (0.85, 14.9), 160, "gestic_talk_neutral_02"), ("stand", 0, (-1.3, 16.9), 60, "idle_look_around_03"),
        ("stand", 15, (-1.3, 21.8), 100, "gestic_listen_neutral_02"), ("stand", 8, (-0.6, 22.2), -90, "gestic_talk_neutral_03")])
    for n in ("cs7", "cs8", "cs6"):
        st.actors[n].look(te + 1.4, "bob")
        st.actors[n].look(te + 5.5, None)
    st.actors["cs7"].look(0, "cs8")
    st.actors["cs8"].look(0, "cs7")
    st.actors["cs10"].look(0, "cs9")
    st.actors["cs9"].look(0, "cs10")
    st.say("s2_01", (0.2, 14.0, 1.4), ["bob", "karim"], gesture=0.75, clip="gestic_presentation_left_01", off=3.0, side="L")
    st.say("s2_02", "bob", ["bob", "artem"])
    st.say("s2_03", "karim", ["karim", "artem"])
    tl = ev["look"]
    for a, p in ((bob, (-0.4, 16, 1.4)), (karim, (0.9, 13, 1.3)), (artem, (-1.0, 12, 1.4))):
        a.look(tl - 0.1, p)
    st.hands(bob, stop - 0.2, ev["go"] + 0.2, "pocket", "pocket")
    st.hands(karim, stop - 0.1, 60, "jacket", None)
    st.say("s2_04", "artem", ["karim", "artem"], gesture=0.0)
    bob.look(cu["s2_04"][0] + 0.7, "karim")
    st.say("s2_05", "bob")
    artem.nod(cu["s2_05"][0], 8)
    tg = ev["go"]
    bob.walk(tg, tg + 6.0, (0.0, 14.5))
    karim.walk(tg + 0.3, tg + 6.2, (-0.75, 13.7))
    artem.walk(tg + 0.4, tg + 6.3, (0.75, 13.6))
    for a in (bob, karim, artem):
        a.look(tg + 0.3, None)
    L = st.plan.length
    c1 = te + 1.75
    st.cam("2A", 0, c1, [(0, (0.95, 8.6, 1.55), (0.0, 0.2, 1.42), 28), (c1, (0.85, 7.6, 1.56), (0.0, 0.2, 1.45), 30)], fstop=4.0, focus=(0, 0.2, 1.5))
    c2 = cu["s2_03"][0] + 0.75
    st.cam("2B", c1, c2, [(c1, (0.42, 5.9, 1.60), ("bob", (0.02, 0, -0.10)), 28), (c2, (0.60, 10.2, 1.60), ("bob", (0.0, 0, -0.10)), 30)], walk=1.0,
           focus=("bob", (0, 0, 0)), shake=1.2)
    c3 = cu["s2_04"][0] - 0.2
    st.cam("2C", c2, c3, [(c2, (-1.35, 4.9, 1.74), (0.25, 12.0, 1.42), 27), (c3, (-1.32, 5.1, 1.74), (0.25, 12.0, 1.42), 29)], fstop=4.0, focus=(0.4, 11.0, 1.4))
    st.cam("2D", c3, L, [(c3, (1.25, 8.75, 1.58), ("bob", (-0.05, 0, -0.08)), 33), (tg + 0.4, (1.25, 8.85, 1.58), ("bob", (-0.05, 0, -0.08)), 34),
                         (L, (1.22, 8.6, 1.58), (-0.1, 13.0, 1.45), 28)], focus=("bob", (0, 0, 0)))


# ============================================================================ canteen

def seat_kid(st, K, ti, k, i, name=None, base=None, detail=False, **over):
    (x, y), yaw = K.seat(ti, k)
    n = name or f"t{ti}k{k}"
    a = st.extra(n, i, (x, y), yaw, base=base or M.SITS[(ti * 4 + k * 5 + i) % len(M.SITS)], detail=detail, **over)
    a.seat = (ti, k)
    a.busy = []
    return a


def eat(st, a, t0, t1):
    """Fork / spoon to the mouth now and then."""
    r = random.Random(P.seed_of(a.name + "eat"))
    t = t0 + r.uniform(0.2, 3.0)
    yaw = math.radians(a.yaw0)
    f = V(math.sin(yaw), -math.cos(yaw), 0)
    lat = V(math.cos(yaw), math.sin(yaw), 0)      # the actor's left
    base = V(a.pos0[0], a.pos0[1], 0)
    while t < t1 - 2.2:
        if not any(x - 1.6 < t < y + 0.6 for x, y in a.busy):
            pl = base + f * 0.36 - lat * 0.13 + V(0, 0, 0.84)
            a.reach("R", t, t + 2.15, lambda sv, t=t, pl=pl: [(t + 0.4, pl), (t + 0.75, pl + V(0, 0, 0.01)),
                                                              (t + 1.2, sv.PG["Head"][min(st.n - 1, int((t + 1.2) * FPS))] + f * 0.215 - lat * 0.075 + V(0, 0, -0.03)),
                                                              (t + 1.45, sv.PG["Head"][min(st.n - 1, int((t + 1.4) * FPS))] + f * 0.215 - lat * 0.075 + V(0, 0, -0.03)),
                                                              (t + 1.95, pl)],
                    palm=tuple(-f * 0.2 + V(0, 0, -0.5) + lat * 0.8), fingers=tuple(lat * 0.75 + f * 0.3 + V(0, 0, 0.12)), curl=0.75, fade=(0.4, 0.4))
            a.lean(t + 0.5, t + 1.9, 9, 0, 0.45)
            t += r.uniform(3.2, 6.5)
        else:
            t += 0.7


def neighbours(st, names, r=None):
    """Kids at a table look at each other / at their plates."""
    for n in names:
        a = st.actors[n]
        q = random.Random(P.seed_of(n + "lk"))
        t = -0.5
        yaw = math.radians(a.yaw0)
        f = V(math.sin(yaw), -math.cos(yaw), 0)
        plate = tuple(V(a.pos0[0], a.pos0[1], 0) + f * 0.42 + V(0, 0, 0.78))
        while t < st.n / FPS:
            a.look(t, q.choice([x for x in names if x != n] + [plate, plate]))
            t += q.uniform(1.6, 4.0)


def look_at(st, names, target, t, spread=0.7):
    for n in names:
        a = st.actors[n]
        a.looks = [l for l in a.looks if l[0] < t]
        a.look(t + a.r.uniform(0, spread), target)


def pay(st, near, far, coll, t, nearside, collside, farside, passside):
    """Far kid passes his money to the near one, the near kid gives everything to the collector."""
    for n, a, b in ((far, t - 1.2, t + 1.3), (near, t - 1.2, t + 2.6)):
        st.actors[n].busy.append((a, b))
    st.handoff(far, near, t, farside, passside, keep=0.35, z=0.98)
    st.handoff(near, coll, t + 1.15, nearside, collside, prop="stack", keep=1.0)


def fill_canteen(st, K, tables, skip=()):
    seeds = {0: (0, 1, 2, 3), 1: (4, 5, 6, 8), 2: (7, 9, 10, 11), 3: (13, 14, 15, 0), 4: (3, 8, 5, 12), 5: (1, 2, 11, 14), 6: (6, 9, 4, 13), 7: (15, 7, 10, 2)}
    out = []
    for ti, ks in tables.items():
        names = []
        for k in ks:
            if (ti, k) in skip:
                continue
            a = seat_kid(st, K, ti, k, seeds[ti][k])
            names.append(a.name)
        if len(names) > 1:
            neighbours(st, names)
        out += names
    return out


def s3(st):
    st.set = K = S.Canteen()
    cu, ev = st.cu, st.ev
    T = K.TABLES
    kid1 = seat_kid(st, K, 0, 3, 0, "kid1", detail=True)
    kid2 = seat_kid(st, K, 0, 1, 3, "kid2", detail=True)
    a0 = seat_kid(st, K, 0, 2, 2, "t0a", detail=True)
    a1 = seat_kid(st, K, 0, 0, 14, "t0b", detail=True)
    kid3 = seat_kid(st, K, 1, 0, 4, "kid3", detail=True)
    b1 = seat_kid(st, K, 1, 2, 5, "t1a", detail=True)
    b2 = seat_kid(st, K, 1, 1, 6, "t1b", detail=True)
    kid4 = seat_kid(st, K, 2, 3, 8, "kid4", detail=True)
    kid5 = seat_kid(st, K, 2, 2, 11, "kid5", detail=True)
    c1 = seat_kid(st, K, 2, 1, 9, "t2a", detail=True)
    c2 = seat_kid(st, K, 2, 0, 10, "t2b", detail=True)
    t0, t1, t2 = ["kid1", "kid2", "t0a", "t0b"], ["kid3", "t1a", "t1b"], ["kid4", "kid5", "t2a", "t2b"]
    for g in (t0, t1, t2):
        neighbours(st, g)
    bg = fill_canteen(st, K, {3: (0, 1, 3), 4: (0, 2, 3), 5: (1, 2), 6: (0, 3)})
    q1 = st.extra("queue1", 12, (-0.6, 13.15), 175, base="idle_waiting_01")
    q2 = st.extra("queue2", 13, (0.35, 13.1), 190, base="idle_neutral_06")
    w = st.extra("tray", 15, (4.0, 12.8), -90)
    w.walk(4.0, 14.0, (3.6, 9.4), (4.6, 3.6))
    bob = st.cast("bob", (0.2, -1.6), 180)
    artem = st.cast("artem", (0.7, -2.4), 180)
    karim = st.cast("karim", (-0.35, -2.5), 180)
    # table 1 (east end)
    for n, a, d in (("bob", bob, 0.0), ("artem", artem, 0.15), ("karim", karim, 0.1)):
        p = at_table(T[0], n)
        a.walk(-1.6 + d, 2.1 + d, (0.0 + (0.4 if n == "artem" else -0.2 if n == "karim" else 0), 1.0), p, face=(T[0][0], T[0][1]))
    look_at(st, t0, "bob", 0.7)
    st.hands(bob, 1.9, ev["pay1"] + 1.0, "pocket", None)
    s = lambda *a, **k: st.say(*a, **k)
    s("s3_01", "kid2", t0, gesture=0.7, clip="gestic_talk_relaxed_02", off=1.0, side="R")
    s("s3_02", "bob", [])
    kid1.expr(cu["s3_02"][0] - 0.5, cu["s3_05"][1], worry=0.6)
    s("s3_03", "kid1", t0, gesture=0.8, clip="gestic_talk_neutral_01", off=5.0, side="R")
    bob.look(cu["s3_03"][0] + 1.0, "kid2")
    s("s3_04", "bob")
    kid2.look(cu["s3_04"][1] + 0.1, "kid1")
    kid2.expr(cu["s3_04"][0] - 0.3, cu["s3_05"][1], worry=0.7)
    s("s3_05", "kid2", t0)
    bob.look(cu["s3_05"][0] + 1.0, "kid1")
    tp = ev["pay1"]
    for n, e in zip(t0, (4.6, 4.6, 3, 3)):
        st.actors[n].busy.append((cu["s3_01"][0] - 1, tp + e))
    # near kids: kid1 (north side, faces south) -> Artem; kid2 (south side) -> Karim
    pay(st, "kid1", "t0a", "artem", tp + 0.75, "L", "R", "L", "R")
    pay(st, "kid2", "t0b", "karim", tp + 1.1, "R", "L", "R", "L")
    karim.walk(tp + 3.35, tp + 3.9, (T[0][0] + 1.30, T[0][1] + 0.28), face="artem")
    bob.walk(tp + 3.1, tp + 3.8, (T[0][0] + 1.75, T[0][1] - 0.35), face="artem")
    st.handoff("karim", "artem", tp + 4.25, "L", "R", prop="stack", keep=2.3)
    tc = cu["s3_06"][0]
    artem.look(tp + 4.5, ("artem", "R Hand"))
    artem.reach("L", tp + 4.6, tc + 0.5, lambda sv: [(tp + 5.0 + 0.16 * k, sv.PG["R UpperArm"][int(tp * FPS)] + np.append(M.fwd(sv.yaw[int(tp * FPS)]) * 0.33, -0.25 + 0.015 * (k % 2))
                                                      ) for k in range(6)], palm=V(0, 0, -1), curl=0.4)
    s("s3_06", "bob", ["bob", "karim"])
    s("s3_07", "kid1", t0)
    bob.turn(cu["s3_07"][0] - 0.3, "kid1")
    # table 2 (west end)
    tw = ev["walk2"]
    for n, a, d in (("bob", bob, 0.0), ("artem", artem, 0.35), ("karim", karim, 0.15)):
        a.walk(tw + d, tw + 2.5 + d * 0.4, at_table(T[1], n, -1), face=(T[1][0], T[1][1]))
        a.look(tw + d, None)
    look_at(st, t0, "bob", tw - 0.1)
    neighbours_after(st, t0, tw + 3.0)
    look_at(st, t1, "bob", tw + 0.8)
    s("s3_08", "t1a", t1, gesture=0.7, clip="gestic_talk_relaxed_01", off=2.0, side="R")
    s("s3_09", "bob")
    kid3.expr(cu["s3_08"][1], cu["s3_12"][0], worry=0.6)
    s("s3_10", "kid3", t1, gesture=0.75, clip="gestic_talk_neutral_03", off=4.0, side="L")
    tp2 = ev["pay2"]
    for n in t1:
        st.actors[n].busy.append((cu["s3_08"][0] - 1, tp2 + 3.2))
    st.handoff("t1b", "kid3", tp2 + 0.05, "L", "R", keep=0.3, z=0.98)
    st.handoff("kid3", "karim", tp2 + 1.05, "L", "R", prop="stack", keep=0.9)
    st.handoff("t1a", "artem", tp2 + 0.75, "R", "L", keep=0.9)
    s("s3_11", "bob", ["bob"])
    s("s3_12", "artem", ["artem", "karim"])
    # table 3 (east end)
    tw = ev["walk3"]
    for n, a, d in (("bob", bob, 0.1), ("artem", artem, 0.0), ("karim", karim, 0.3)):
        a.walk(tw + d, tw + 2.55 + d * 0.4, at_table(T[2], n), face=(T[2][0], T[2][1]))
        a.look(tw + d, None)
    neighbours_after(st, t1, tw + 2.0)
    look_at(st, t2, "bob", tw + 0.5)
    th = ev["hide"]
    ky = math.radians(kid4.yaw0)
    lap = V(kid4.pos0[0], kid4.pos0[1], 0) + V(math.sin(ky), -math.cos(ky), 0) * 0.20 + V(0, 0, 0.60)
    tp3 = ev["pay3"]
    kid4.busy.append((th - 3, tp3 + 4))
    for sd, dx in (("L", 0.05), ("R", -0.05)):
        kid4.reach(sd, th - 0.1, tp3 - 0.1, [(th + 0.3, lap + V(dx, 0, 0)), (th + 0.9, lap + V(dx, 0.03, -0.03)), (tp3 - 0.4, lap + V(dx, 0, 0))], palm=V(0, 0, 1), curl=0.6)
    kid4.lean(th - 0.1, tp3 - 0.2, 14, 0)
    kid4.look(th - 0.1, tuple(lap))
    s("s3_13", "kid4", t2, gesture=0.85, clip="gestic_presentation_right_01", off=3.0, side="R")
    artem.lean(cu["s3_13"][0] - 0.2, cu["s3_14"][1] + 0.4, 10)
    kid4.look(cu["s3_13"][0] + 0.35, "artem")
    kid4.expr(cu["s3_13"][0], tp3 + 3, worry=0.9, wide=0.35)
    s("s3_14", "artem")
    kid4.look(cu["s3_14"][1] + 0.3, tuple(lap))
    s("s3_15", "kid4", t2, gesture=0.8, clip="gestic_talk_cool", off=6.0, side="R")
    bob.lean(cu["s3_15"][0], cu["s3_15"][1] + 0.4, 6)
    kid4.look(cu["s3_15"][0] + 0.5, "bob")
    st.handoff("kid4", "artem", tp3 + 0.95, "L", "R", keep=1.2)
    s("s3_16", "kid4", t2)
    # they turn to go; kid5 whispers, Artem hears it
    for n, a, y in (("bob", bob, 40.0), ("karim", karim, 60.0), ("artem", artem, 80.0)):
        a.turn(cu["s3_16"][1] - 0.1, 90.0 + y * 0.4)
        a.look(cu["s3_16"][1], None)
    w0, w1 = s("s3_17", "t2b", ["t2b", "kid4"])
    kid5.lean(w0 - 0.1, w1 + 0.1, 12, 0)
    kid5.busy.append((w0 - 2, cu["s3_20"][1] + 1))
    s("s3_18", "kid5", t2)
    artem.turn(cu["s3_18"][0] - 0.45, "kid5")
    artem.lean(cu["s3_18"][0], cu["s3_19"][1] + 0.2, 8)
    artem.expr(cu["s3_18"][0] - 0.2, cu["s3_20"][1], frown=0.7, squint=0.3)
    kid5.look(cu["s3_18"][0] + 0.15, "artem")
    kid5.expr(cu["s3_18"][0], cu["s3_20"][1] + 1, worry=0.9, wide=0.4)
    s("s3_19", "artem")
    s("s3_20", "kid5", t2)
    bob.turn(cu["s3_20"][0] - 0.4, "kid5")
    tw = ev["walk4"]
    bob.walk(tw, tw + 7.5, (-0.6, 7.8), (-0.4, 12.4), clip="walk_cool_01")
    artem.walk(tw + 0.1, tw + 7.6, (0.05, 8.2), (0.35, 11.9))
    karim.walk(tw + 0.2, tw + 7.7, (-1.1, 7.8), (-1.15, 11.7))
    s("s3_21", "bob", ["bob"], gesture=0.7, clip="gestic_talk_neutral_01", off=7.0, side="L")
    s("s3_22", "karim", ["bob"], gesture=0.7, clip="gestic_talk_relaxed_01", off=8.0, side="R")
    s("s3_23", "artem", ["artem", "karim"])
    look_at(st, t2, "bob", tw + 0.2)
    look_at(st, [n for n in bg if n.startswith(("t3", "t4"))], "bob", tw + 0.8, 1.5)
    for a in list(st.actors.values()):
        if hasattr(a, "seat"):
            eat(st, a, 0, st.n / FPS)
    # cameras
    c = cu
    L = st.plan.length
    x, y = T[0]
    k1 = c["s3_01"][0] - 0.35
    st.cam("3A", 0, k1, [(0, (-1.0, 5.3, 1.60), (0.0, 0.8, 1.45), 27), (k1, (-2.6, 5.35, 1.55), (-1.5, 2.9, 1.40), 28)], walk=0.7, fstop=3.5, focus=("bob", (0, 0, 0)))
    k2 = c["s3_03"][1] + 0.12
    st.cam("3A2", k1, k2, [(k1, (x - 1.95, y - 1.05, 1.34), (x + 1.1, y + 0.05, 1.42), 26), (k2, (x - 1.85, y - 1.0, 1.32), (x + 1.0, y + 0.05, 1.40), 29)])
    k3 = c["s3_05"][1] + 0.1
    st.cam("3A3", k2, c["s3_04"][1] + 0.1, [(k2, (x + 1.46, y + 0.62, 1.60), ("kid2", (0.03, 0, -0.06)), 34), (c["s3_04"][1] + 0.1, (x + 1.42, y + 0.60, 1.58), ("kid2", (0.03, 0, -0.06)), 37)],
           focus=("kid2", (0, 0, 0)))
    k3a = c["s3_04"][1] + 0.1
    st.cam("3A3b", k3a, k3, [(k3a, (x - 0.12, y + 1.38, 1.55), (x + 1.0, y - 0.05, 1.42), 29),
                           (k3, (x - 0.08, y + 1.36, 1.55), (x + 0.95, y - 0.05, 1.36), 31)], focus=("bob", (0, 0, 0)))
    k4 = tp + 3.2
    st.cam("3A4", k3, k4, [(k3, (x - 0.55, y - 1.75, 1.45), (x + 0.65, y + 0.0, 1.02), 30), (k4, (x - 0.35, y - 1.75, 1.42), (x + 0.75, y + 0.1, 1.02), 32)],
           focus=(x + 0.6, y, 1.0))
    k5 = c["s3_07"][1] + 0.25
    st.cam("3A5", k4, k5, [(k4, (x - 0.05, y + 1.35, 1.42), (x + 1.25, y + 0.45, 1.30), 30), (c["s3_06"][0], (x - 0.05, y + 1.3, 1.45), ("artem", (0, 0, -0.10)), 34),
                           (c["s3_07"][0] - 0.1, (x - 0.1, y + 1.2, 1.45), ("bob", (0, 0, -0.10)), 34), (k5, (x - 0.1, y + 1.2, 1.45), ("bob", (0, 0, -0.10)), 34)])
    x, y = T[1]
    k6 = c["s3_08"][0] - 0.3
    st.cam("3B", k5, k6, [(k5, (0.9, 2.2, 1.60), (-1.2, 3.6, 1.48), 26), (k6, (1.7, 2.7, 1.55), (0.3, 4.3, 1.45), 28)], walk=0.9, focus=("bob", (0, 0, 0)), fstop=3.5)
    k7 = tp2 - 0.05
    st.cam("3B2", k6, k7, [(k6, (x + 1.75, y - 1.15, 1.32), (x - 1.0, y + 0.1, 1.40), 27), (k7, (x + 1.65, y - 1.1, 1.30), (x - 0.95, y + 0.05, 1.38), 30)])
    k8 = c["s3_12"][1] + 0.15
    st.cam("3B3", k7, k8, [(k7, (x + 0.55, y + 1.7, 1.45), (x - 0.65, y - 0.05, 1.02), 30), (tp2 + 1.6, (x + 0.5, y + 1.65, 1.45), (x - 0.7, y - 0.05, 1.05), 31),
                           (c["s3_11"][0] + 0.1, (x + 0.35, y + 1.55, 1.50), (x - 1.15, y + 0.35, 1.52), 31), (k8, (x + 0.3, y + 1.5, 1.50), (x - 1.15, y + 0.3, 1.52), 32)])
    x, y = T[2]
    k9 = c["s3_13"][0] - 0.12
    st.cam("3C", k8, k9, [(k8, (x - 1.55, y - 0.75, 1.24), ("kid4", (0.1, 0, -0.18)), 33), (k9, (x - 1.5, y - 0.8, 1.26), (x + 0.7, y + 0.3, 1.25), 28)], focus=("kid4", (0, 0, 0)))
    k10 = c["s3_14"][1] + 0.25
    st.cam("3C2", k9, k10, [(k9, (x - 0.85, y - 1.15, 1.30), ("artem", (-0.1, 0, -0.10)), 30), (c["s3_13"][1] + 0.05, (x - 0.8, y - 1.15, 1.30), ("artem", (-0.1, 0, -0.10)), 32),
                            (c["s3_14"][0] + 0.1, (x - 0.7, y - 1.15, 1.30), ("kid4", (0.0, 0, -0.06)), 38), (k10, (x - 0.65, y - 1.15, 1.30), ("kid4", (0.0, 0, -0.06)), 40)], shake=1.2)
    k11 = c["s3_15"][1] + 0.15
    st.cam("3C3", k10, k11, [(k10, (x - 0.55, y + 1.45, 1.40), ("bob", (0, 0, -0.08)), 31), (k11, (x - 0.45, y + 1.4, 1.40), ("bob", (0, 0, -0.08)), 35)])
    k12 = c["s3_16"][1] + 0.2
    st.cam("3C4", k11, k12, [(k11, (x + 0.2, y - 1.55, 1.42), (x + 0.75, y + 0.45, 1.10), 31), (k12, (x + 0.1, y - 1.5, 1.42), (x + 0.75, y + 0.3, 1.22), 30)])
    k13 = c["s3_17"][1] + 0.05
    st.cam("3D", k12, k13, [(k12, (x - 1.75, y - 0.25, 1.18), ("kid5", (0.25, 0, -0.08)), 32), (k13, (x - 1.7, y - 0.2, 1.18), ("kid5", (0.25, 0, -0.08)), 34)], focus=("kid5", (0, 0, 0)))
    k14 = c["s3_20"][1] + 0.3
    st.cam("3D2", k13, k14, [(k13, (x - 1.35, y - 0.95, 1.28), (x + 0.8, y + 0.65, 1.42), 28), (c["s3_19"][0] - 0.05, (x - 1.3, y - 0.95, 1.28), (x + 0.6, y + 0.6, 1.40), 29),
                             (c["s3_20"][0], (x - 1.25, y - 0.95, 1.28), (x + 1.05, y + 0.3, 1.48), 30), (k14, (x - 1.2, y - 0.95, 1.28), (x + 1.05, y + 0.3, 1.48), 31)], shake=1.2)
    st.cam("3E", k14, L, [(k14, (-0.55, 9.3, 1.60), ("bob", (0.1, 0, -0.10)), 28), (L, (-0.25, 13.6, 1.62), ("bob", (0.05, 0, -0.10)), 30)], walk=1.0, focus=("bob", (0, 0, 0)), shake=1.1)


def neighbours_after(st, names, t):
    for n in names:
        a = st.actors[n]
        q = random.Random(P.seed_of(n + "lk2"))
        yaw = math.radians(a.yaw0)
        f = V(math.sin(yaw), -math.cos(yaw), 0)
        plate = tuple(V(a.pos0[0], a.pos0[1], 0) + f * 0.42 + V(0, 0, 0.78))
        tt = t + q.uniform(0, 0.8)
        while tt < st.n / FPS:
            a.look(tt, q.choice([x for x in names if x != n] + [plate, plate]))
            tt += q.uniform(1.6, 4.0)


# ============================================================================ scene 4: the locker

def s4(st):
    st.set = K = S.Corridor()
    cu, ev = st.cu, st.ev
    s = st.say
    hoodie = st.cast("hoodie", (-0.98, 17.25), 90, base="idle_nervous_01", off=1.0)
    artem = st.cast("artem", (-0.02, 17.55), -80, base="idle_neutral_07")
    karim = st.cast("karim", (-0.12, 16.45), -120, base="idle_waiting_02")
    bob = st.cast("bob", (0.4, 26.5), 0)
    o1 = st.extra("wall1", 1, (-1.02, 18.35), 60, base="gestic_listen_nervous_01", detail=True)
    o2 = st.extra("wall2", 6, (-0.98, 16.15), 110, base="idle_neutral_04", detail=True)
    o3 = st.extra("wall3", 9, (-0.95, 19.1), 40, base="gestic_listen_neutral_01", detail=True)
    al = ["hoodie", "wall1", "wall2", "wall3", "karim", "artem"]
    for a, t_ in ((hoodie, "artem"), (artem, "hoodie"), (karim, "hoodie"), (o1, "artem"), (o2, "karim"), (o3, "artem")):
        a.turn(0, t_)
        a.look(0, t_)
    corridor_life(st, [
        ("walk", 2, (0.9, 33.0), (0.974, 21.5), 0.0, 1.15), ("walk", 13, (1.25, 33.8), (1.071, 22.6), 0.1, 1.15),
        ("walk", 4, (0.6, 4.0), (0.3, 8.4), 9.0, 1.2), ("walk", 0, (1.0, 38.0), (0.8, 21.0), 14.0, 1.1), ("walk", 10, (0.3, 42.0), (1.1, 20.0), 27.0, 1.2),
        ("stand", 3, (1.30, 24.3), -100, "cell_phone_textmessage"), ("stand", 7, (-1.2, 25.3), 60, "gestic_talk_excited_01"),
        ("stand", 8, (-0.45, 25.6), -90, "gestic_listen_excited_01"), ("stand", 11, (1.3, 10.4), -90, "idle_waiting_01"),
        ("stand", 14, (0.8, 10.0), 90, "gestic_talk_neutral_03"), ("stand", 15, (-1.2, 30.5), 80, "gestic_listen_neutral_02"),
        ("stand", 5, (-0.5, 30.9), -70, "gestic_talk_neutral_02")])
    hoodie.expr(0, 60, worry=0.25)
    s("s4_01", "hoodie", al, gesture=0.9, clip="gestic_talk_excited_01", off=3.0)
    s("s4_02", "artem", al)
    hoodie.expr(cu["s4_02"][0], cu["s4_03"][0], frown=0.5, press=0.2)
    tb = ev["bob_in"]
    s("s4_03", "bob", ["bob"])
    karim.turn(cu["s4_03"][0] - 0.2, "bob")
    bob.walk(tb - 5.0, tb + 2.35, (0.35, 21.0), (0.30, 18.35), face="hoodie", clip="walk_cool_01")
    st.hands(bob, tb + 2.2, cu["s4_12"][1], "pocket", "pocket")
    look_at(st, al[1:4], "bob", tb + 0.2)
    karim.turn(tb + 1.8, "hoodie")
    karim.look(tb + 1.8, "hoodie")
    st.hands(karim, tb + 1.2, ev["take"] - 0.5, "jacket", "jacket")
    st.hands(artem, tb + 0.8, cu["s4_10"][0] - 0.5, "cross_top", "cross_bot")
    s("s4_04", "hoodie", al)
    hoodie.turn(cu["s4_04"][0] - 0.3, "bob")
    s("s4_05", "bob")
    s("s4_06", "hoodie", al)
    bob.look(cu["s4_06"][0] + 1.9, "wall1")
    bob.look(cu["s4_06"][0] + 2.7, "hoodie")
    s("s4_07", "bob", al)
    s("s4_08", "hoodie", al)
    bob.lean(cu["s4_08"][0], cu["s4_09"][0] + 0.3, 5)
    s("s4_09", "bob", al)
    hoodie.expr(cu["s4_09"][0], cu["s4_13"][1], frown=0.6)
    t0, t1 = s("s4_10", "hoodie", ["hoodie"], gesture=0.9, clip="gestic_talk_excited_01", off=9.0)
    artem.walk(t0 - 0.1, t0 + 0.6, (-0.32, 17.45), face="hoodie")
    artem.lean(t0, t1 + 0.4, 9)
    artem.expr(t0 - 0.2, t1 + 1.0, frown=0.9, sneer=0.4)
    hoodie.lean(t0 + 0.2, t1 + 0.6, -6)
    # Bob's hand stops Artem
    s("s4_11", "artem", ["artem"])
    b0 = cu["s4_11"][0]
    bob.reach("R", b0 - 0.35, b0 + 1.6, lambda sv: [(b0 + 0.1, artem.PG["L UpperArm"][int(b0 * FPS)] + V(0.05, 0.10, -0.02)), (b0 + 1.0, artem.PG["L UpperArm"][int(b0 * FPS)] + V(0.09, 0.10, -0.02))],
              palm=V(-0.6, -0.8, 0), curl=0.15)
    artem.look(b0 + 0.2, "bob")
    artem.walk(cu["s4_11"][1] + 0.05, cu["s4_11"][1] + 0.75, (-0.05, 17.5), face="hoodie")
    s("s4_12", "bob", al, gesture=0.95, clip="gestic_talk_excited_01", off=14.0)
    hoodie.expr(cu["s4_12"][0] - 0.1, cu["s4_13"][0], frown=0.9, wide=0.4)
    for n, a in st.actors.items():
        if n.startswith(("cs", "cw")):
            a.look(cu["s4_12"][0] + 0.3 + a.r.uniform(0, 0.8), "hoodie")
    # "Разберитесь с ситуацией."
    s("s4_13", "karim", ["karim", "artem"])
    bob.look(cu["s4_13"][0] + 0.75, "artem")
    tk = ev["take"]
    li = 2
    lc = K.locker_center(li)
    lx, ly = K.lx, lc.y
    K.swing(li, [(0, 0), (tk + 1.55, 0), (tk + 1.95, 112), (tk + 4.95, 112), (tk + 5.18, 0), (tk + 5.24, 5), (tk + 5.34, 0)])
    # they grab his arms and walk him backwards to the locker
    front = lx + 0.42
    hoodie.walk(tk + 0.35, tk + 2.05, (-0.75, 15.6), (front, ly), face=90.0)
    artem.walk(tk - 0.05, tk + 2.15, (-0.22, 16.7), (0.0, 15.2), (-0.40, ly - 0.02), face="hoodie")
    karim.walk(tk - 0.15, tk + 1.75, (-0.30, 15.2), (-0.50, ly - 0.56), face="hoodie")
    i_ = lambda t: min(st.n - 1, int(t * FPS))
    for who, sd, hs in (("artem", "R", "L"), ("karim", "L", "R")):
        st.actors[who].reach(sd, tk + 0.0, tk + 2.25, lambda sv, hs=hs: [(tk + 0.3 + 0.12 * k, hoodie.PG[f"{hs} UpperArm"][i_(tk + 0.3 + 0.12 * k)] * 0.45 +
                                                                          hoodie.PG[f"{hs} Forearm"][i_(tk + 0.3 + 0.12 * k)] * 0.55) for k in range(15)], curl=0.7, fade=(0.3, 0.25))
    hoodie.expr(tk, 60, worry=1.0, wide=0.6)
    hoodie.look(tk + 0.2, "karim")
    hoodie.look(tk + 1.2, "artem")
    hoodie.play(tk + 0.3, tk + 2.6, "gestic_listen_nervous_01", 4.0, mask=M.UPPER - {"Head"}, w=0.7)
    # the shove
    ts = tk + 2.40
    for who, sds in (("artem", "LR"), ("karim", "R")):
        a = st.actors[who]
        a.lean(ts - 0.1, ts + 0.75, 17, 0, 0.18)
        for sd in sds:
            def keys(sv, sd=sd, who=who):
                out = []
                for k in range(7):
                    t = ts - 0.05 + 0.09 * k
                    c = hoodie.PG["Spine2"][i_(t)] + V(0.17, -0.09 if who == "karim" else (0.08 if sd == "R" else -0.03), 0.03)
                    out.append((t, c))
                return out
            a.reach(sd, ts - 0.35, ts + 0.85, keys, palm=V(-1, 0, 0), fingers=V(-0.25, 0, 0.95), curl=0.05, fade=(0.28, 0.35), elbow=(0.7, -0.7, 0))
    hoodie.slide(ts + 0.10, ts + 0.42, (lc.x + 0.03, ly))
    hoodie.turn(ts, 90.0)
    hoodie.lean(ts + 0.05, ts + 0.9, -11, 5, 0.15)
    for sd, d in (("L", 0.16), ("R", -0.16)):
        hoodie.reach(sd, ts + 0.15, ts + 1.2, [(ts + 0.4, V(lx - 0.05, ly + d, 1.12)), (ts + 0.9, V(lx - 0.07, ly + d * 0.9, 1.15))], palm=V(1, 0, 0), fingers=V(0.2, 0, 1), curl=0.1, fade=(0.2, 0.3))
    # the wallet
    st.handoff("hoodie", "artem", tk + 4.05, "L", "R", prop="wallet", keep=2.0, ratio=0.35, z=1.08)
    artem.look(tk + 4.4, ("artem", "R Hand"))
    karim.reach("L", tk + 4.35, tk + 5.6, lambda sv: [(tk + 4.7, V(lx + 0.36, ly - 0.52, 1.25)), (tk + 5.0, V(lx + 0.30, ly - 0.22, 1.25)), (tk + 5.2, V(lx + 0.10, ly + 0.02, 1.28))],
                palm=V(-1, 0.3, 0), fingers=V(-0.3, 0.2, 0.9), curl=0.05, fade=(0.3, 0.35))
    karim.lean(tk + 4.8, tk + 5.45, 10, 0, 0.2)
    look_at(st, al[1:4], "hoodie", tk + 0.3, 0.6)
    for n in al[1:4]:
        a = st.actors[n]
        a.expr(tk + 0.5, 60, worry=0.8, wide=0.3)
        a.turn(tk + 0.8 + a.r.uniform(0, 0.5), "hoodie")
        a.look(tk + 5.3, "bob")
        a.look(tk + 6.3, (-0.5, 17.4, 0.4))
    bob.look(tk + 0.4, "hoodie")
    bob.turn(tk + 0.4, (-0.9, 14.6))
    bob.look(tk + 3.1, "wall1")
    bob.look(tk + 4.3, "hoodie")
    st.hands(bob, tk + 0.2, 60, "pocket", "pocket")
    # back to Bob
    tb2 = ev["back"]
    karim.walk(tb2 - 0.1, tb2 + 2.2, (0.25, 15.6), (-0.28, 17.42), face="bob")
    artem.walk(tb2 + 0.1, tb2 + 2.3, (0.65, 15.6), (0.35, 17.05), face="bob")
    artem.look(tb2 + 0.4, "bob")
    st.hands(karim, tb2 + 2.2, 60, "jacket", None)
    s("s4_14", "bob", ["bob"])
    s("s4_15", "karim", ["karim"])
    s("s4_16", "bob", ["artem", "bob"])
    s("s4_17", "bob", ["bob", "karim"], gesture=0.8, clip="gestic_talk_cool", off=11.0)
    artem.expr(cu["s4_17"][0] - 0.3, 60, smirk=0.6)
    c, L = cu, st.plan.length
    k1 = c["s4_02"][1] + 0.1
    st.cam("4A", 0, k1, [(0, (0.85, 14.1, 1.58), (-0.55, 17.4, 1.45), 27), (k1, (0.72, 14.7, 1.56), (-0.6, 17.3, 1.45), 31)], fstop=3.2)
    k2 = c["s4_04"][0] - 0.15
    st.cam("4A2", k1, k2, [(k1, (0.95, 15.15, 1.60), (-0.05, 17.6, 1.52), 29), (c["s4_03"][1] + 0.2, (1.0, 15.3, 1.60), ("bob", (-0.35, 0, -0.12)), 30),
                           (k2, (1.05, 15.6, 1.60), ("bob", (-0.30, 0, -0.10)), 32)], focus=("bob", (0, 0, 0)))
    k3 = c["s4_05"][1] + 0.12
    st.cam("4A3", k2, k3, [(k2, (0.46, 16.92, 1.60), ("hoodie", (0, 0, -0.06)), 35), (k3, (0.36, 16.96, 1.60), ("hoodie", (0, 0, -0.06)), 37)], shake=1.1)
    k4 = c["s4_06"][1] + 0.12
    st.cam("4A4", k3, k4, [(k3, (-1.05, 16.45, 1.50), ("bob", (0, 0, -0.08)), 33), (k4, (-1.0, 16.6, 1.50), ("bob", (0, 0, -0.07)), 38)], shake=1.1)
    k5 = c["s4_09"][1] + 0.1
    st.cam("4A5", k4, k5, [(k4, (1.05, 16.35, 1.56), ("hoodie", (0.05, 0.1, -0.06)), 34), (c["s4_08"][0] - 0.05, (1.05, 16.4, 1.56), (-0.35, 17.6, 1.50), 30),
                           (c["s4_09"][0] - 0.1, (1.0, 16.45, 1.56), ("hoodie", (0.02, 0, -0.05)), 38), (k5, (0.95, 16.5, 1.56), ("hoodie", (0.02, 0, -0.05)), 42)], shake=1.15)
    k6 = c["s4_11"][1] + 0.1
    st.cam("4B", k5, k6, [(k5, (0.75, 15.75, 1.58), (-0.45, 17.4, 1.50), 30), (k6, (0.80, 15.7, 1.58), (-0.3, 17.6, 1.52), 31)], shake=1.5)
    k7 = c["s4_12"][1] + 0.2
    st.cam("4B2", k6, k7, [(k6, (0.40, 16.72, 1.58), ("hoodie", (0, 0, -0.08)), 32), (k7, (0.12, 16.92, 1.60), ("hoodie", (0, 0, -0.05)), 36)], shake=1.7)
    k8 = tk + 0.35
    st.cam("4C", k7, k8, [(k7, (-0.75, 16.75, 1.46), ("bob", (0, 0, -0.06)), 38), (k8, (-0.72, 16.8, 1.46), ("bob", (0, 0, -0.06)), 40)])
    k9 = tk + 2.12
    st.cam("4C2", k8, k9, [(k8, (0.95, 19.35, 1.62), (-0.5, 16.2, 1.35), 27), (k9, (0.92, 18.9, 1.62), (-0.85, 14.6, 1.30), 28)], focus=("hoodie", (0, 0, 0)), shake=1.5, fstop=3.5)
    k10 = tk + 3.35
    st.cam("4C3", k9, k10, [(k9, (0.72, 15.95, 1.55), (-0.95, 14.45, 1.34), 27), (ts + 0.35, (0.60, 15.80, 1.52), (-1.15, 14.42, 1.32), 29), (k10, (0.45, 15.65, 1.50), (-1.2, 14.40, 1.30), 31)],
           shake=2.2, focus=("hoodie", (0, 0, 0)))
    k11 = tk + 4.80
    st.cam("4C4", k10, k11, [(k10, (0.10, 15.55, 1.50), (-0.92, 14.36, 1.20), 31), (k11, (0.0, 15.45, 1.48), (-0.85, 14.34, 1.16), 33)], shake=1.3, focus=("hoodie", (0, 0, -0.2)))
    k12 = tb2 + 0.75
    st.cam("4C5", k11, k12, [(k11, (1.0, 19.25, 1.60), (-0.35, 15.3, 1.38), 26), (k12, (1.0, 19.15, 1.60), (-0.3, 15.4, 1.40), 27)], shake=1.2, focus=(-0.9, 14.6, 1.4), fstop=3.5)
    st.cam("4D", k12, L, [(k12, (1.45, 18.75, 1.60), (0.1, 16.9, 1.45), 26), (tb2 + 2.4, (1.48, 18.0, 1.60), (0.05, 17.80, 1.53), 25), (L, (1.45, 17.85, 1.60), (0.05, 17.78, 1.54), 27)],
           focus=("karim", (0, 0, 0)), fstop=3.5)


# ============================================================================ scene 5: everybody understood

def s5(st):
    st.set = K = S.Canteen()
    cu, ev = st.cu, st.ev
    T = K.TABLES
    s = st.say
    kid6 = seat_kid(st, K, 3, 0, 11, "kid6", detail=True)
    kid7 = seat_kid(st, K, 3, 1, 0, "kid7", detail=True)
    x3 = seat_kid(st, K, 3, 2, 5, "t3a", detail=True)
    neighbours(st, ["kid6", "kid7", "t3a"])
    t5 = ["p0", "p1", "p2", "p3"]
    for k, i in zip(range(4), (3, 6, 4, 8)):
        seat_kid(st, K, 5, k, i, t5[k], detail=True)
    neighbours(st, t5)
    bg = fill_canteen(st, K, {0: (0, 1, 2, 3), 1: (1, 2, 3), 2: (0, 1, 3), 4: (1, 2, 3)})
    q1 = st.extra("queue1", 13, (0.6, 13.1), 185, base="idle_waiting_01")
    bob = st.cast("bob", (0.0, 1.4), 180)
    karim = st.cast("karim", (-0.7, 0.7), 180)
    artem = st.cast("artem", (0.6, 0.6), 180)
    ta = ev["arrive"]
    for n, a, d, ox in (("bob", bob, 0.0, -0.25), ("artem", artem, 0.55, 0.40), ("karim", karim, 0.35, -0.95)):
        a.walk(0.2 + d, ta + 0.9 + d, (ox, 4.0), (ox, 8.6), at_table(T[5], n, -1), face=(T[5][0], T[5][1]), clip="walk_cool_01" if n == "bob" else None)
    t0, t1 = s("s5_01", "kid7", [])
    kid6.lean(t0 - 0.2, cu["s5_03"][1] + 0.2, 6, 9)
    kid7.lean(t0, cu["s5_03"][1], 5, -8)
    for a in (kid6, kid7):
        a.busy.append((0, cu["s5_03"][1] + 1))
    kid7.look(t0 + 0.7, "bob")
    s("s5_02", "kid6")
    s("s5_03", "kid7")
    kid6.look(cu["s5_03"][0] + 1.5, "bob")
    look_at(st, [n for n in bg if n.startswith(("t0", "t1", "t2"))], "bob", 0.8, 1.4)
    neighbours_after(st, [n for n in bg if n.startswith(("t0", "t1", "t2"))], 5.5)
    look_at(st, ["t4k1", "t4k2", "t4k3"], "bob", 5.0, 1.5)
    # they pay without a word
    look_at(st, t5, "bob", ta - 0.4)
    s("s5_04", "p0", t5)
    st.hands(bob, ta + 1.0, ev["bell"], "pocket", "pocket")
    tp = ev["pay"]
    for n in t5:
        st.actors[n].busy.append((ta - 1, tp + 6))
        st.actors[n].expr(ta, tp + 5, worry=0.55)
    pay(st, "p0", "p1", "karim", tp + 0.15, "L", "R", "L", "R")
    pay(st, "p2", "p3", "artem", tp + 0.45, "R", "L", "R", "L")
    s("s5_05", "bob", ["bob"])
    s("s5_06", "bob", ["bob", "karim"], gesture=0.85, clip="gestic_talk_cool", off=20.0, side="R")
    artem.expr(cu["s5_06"][0], cu["s5_07"][0], smirk=0.5)
    s("s5_07", "artem", ["artem", "karim"])
    bob.look(cu["s5_07"][0] + 1.3, (-2.0, 6.0, 1.2))
    # bell: everybody gets up and leaves
    tb = ev["bell"]
    r = random.Random(5)
    left = [n for n in list(st.actors) if hasattr(st.actors[n], "seat")]
    for k, n in enumerate(left):
        a = st.actors[n]
        ti, q = a.seat
        a.busy.append((tb - 0.5, 60))
        ts = tb + 0.35 + r.uniform(0, 1.7)
        side = -1 if q < 2 else 1
        a.base(ts, a.r.choice(["idle_neutral_03", "idle_neutral_05"]), fade=0.75)
        a.lean(ts, ts + 0.8, 24, 0, 0.35)
        x, y = a.pos0
        a.slide(ts, ts + 0.7, (x, y + side * 0.16))
        gx = 0.0 + r.uniform(-0.5, 0.5)
        lane = T[ti][1] + side * 1.32
        t2 = ts + 0.85
        path = [(x + (0.9 if x < 0 else -0.9), lane), (gx, lane - 1.2), (gx * 0.7, -2.6)]
        d = sum(np.linalg.norm(np.subtract(p, q_)) for p, q_ in zip([(x, y)] + path[:-1], path))
        a.walk(t2, t2 + d / r.uniform(1.15, 1.45), *path)
        a.looks = [l for l in a.looks if l[0] < tb + 0.2]
        a.look(tb + 0.2, None)
    s("s5_08", "artem", ["artem", "karim"])
    s("s5_09", "bob", ["bob"])
    s("s5_10", "karim", ["karim"])
    te = ev["exit"]
    bob.walk(te, te + 10.5, (0.1, 9.6), (0.15, -1.5), clip="walk_cool_01")
    karim.walk(te + 0.2, te + 10.6, (-0.75, 9.2), (-0.6, -1.4))
    artem.walk(te + 0.35, te + 10.8, (0.75, 9.4), (0.7, -1.3))
    for a in (bob, karim, artem):
        a.look(te + 0.5, None)
    for n in left:
        eat(st, st.actors[n], 0, tb - 0.5)
    c, L = cu, st.plan.length
    x, y = T[3]
    k1 = c["s5_01"][0] - 0.25
    st.cam("5A", 0, k1, [(0, (3.30, 6.3, 1.40), (-0.1, 1.6, 1.38), 28), (k1, (3.10, 6.75, 1.32), (-0.1, 4.2, 1.35), 30)], focus=("bob", (0, 0, 0)), fstop=3.2)
    k2 = c["s5_03"][1] + 0.35
    st.cam("5A2", k1, k2, [(k1, (x + 0.05, y + 1.30, 1.18), (x - 0.02, y - 0.42, 1.13), 33), (k2, (x + 0.0, y + 1.22, 1.17), (x - 0.05, y - 0.42, 1.13), 36)], focus=("kid6", (0.2, 0, 0)))
    x, y = T[5]
    k3 = c["s5_04"][0] - 0.2
    st.cam("5B", k2, k3, [(k2, (1.0, 13.0, 1.55), (-0.6, 8.4, 1.45), 27), (k3, (1.7, 12.95, 1.50), (0.9, 10.9, 1.40), 27)], walk=0.7, focus=("bob", (0, 0, 0)), fstop=3.5)
    k4 = tp - 0.05
    st.cam("5B2", k3, k4, [(k3, (x + 1.85, y - 1.0, 1.32), (x - 1.0, y + 0.1, 1.42), 27), (k4, (x + 1.75, y - 0.95, 1.32), (x - 1.0, y + 0.1, 1.42), 29)])
    k5 = c["s5_05"][0] - 0.05
    st.cam("5B3", k4, k5, [(k4, (x + 0.45, y + 1.65, 1.42), (x - 0.65, y - 0.1, 1.02), 30), (k5, (x + 0.3, y + 1.6, 1.42), (x - 0.75, y - 0.05, 1.06), 31)])
    k6 = c["s5_06"][1] + 0.12
    st.cam("5B4", k5, k6, [(k5, (x - 0.15, y - 1.75, 1.50), (x - 1.15, y + 0.25, 1.52), 31), (k6, (x - 0.15, y - 1.65, 1.50), (x - 1.2, y + 0.3, 1.53), 34)])
    k7 = tb + 0.25
    st.cam("5B5", k6, k7, [(k6, (x + 0.30, y + 0.95, 1.46), ("bob", (0, 0, -0.08)), 35), (k7, (x + 0.2, y + 0.9, 1.46), ("bob", (0, 0, -0.08)), 39)])
    k8 = c["s5_08"][0] - 0.25
    st.cam("5C", k7, k8, [(k7, (-4.6, 12.9, 1.70), (0.5, 6.5, 1.15), 24), (k8, (-4.45, 12.8, 1.70), (0.5, 6.4, 1.15), 25)], fstop=4.0, focus=(0, 8, 1.2))
    k9 = te + 0.15
    st.cam("5C2", k8, k9, [(k8, (2.50, 11.45, 1.60), (0.95, 10.85, 1.54), 27), (k9, (2.40, 11.40, 1.60), (0.95, 10.90, 1.54), 30)], focus=("bob", (0, 0, 0)))
    st.cam("5C3", k9, L, [(k9, (0.9, 13.0, 1.64), (0.15, 8.0, 1.35), 26), (L, (0.7, 11.6, 1.62), (0.05, 2.0, 1.30), 28)], fstop=4.0, focus=("bob", (0, 0, 0)), walk=0.4)


BUILD = {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5}


def shots(scene):
    """Shot list without building any geometry is not possible (cameras depend on staging), so it is cached in shots.json."""
    return json.load(open(os.path.join(HERE, "shots.json")))[scene]


def build(scene, f0, f1):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 24
    st = Film(scene)
    BUILD[scene](st)
    st.cams.sort(key=lambda c: c.t0)
    st.solve()
    st.finish(f0, f1)
    return st
