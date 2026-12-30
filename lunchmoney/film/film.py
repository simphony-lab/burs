"""Staging of the episode "Первая смена", third version: two actions in every shot, long moving takes, jump cuts, contact.
Who stands where, who does what to whom, and the cameras. The hands themselves are in acting.py, the timing in plan.py."""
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
import motion as M  # noqa: E402
import people as P  # noqa: E402
import sets as S  # noqa: E402
import food  # noqa: E402
import plan as PL  # noqa: E402
import acting as A  # noqa: E402
from acting import V, rows, bump, smooth  # noqa: E402

FPS = 24.0
LINES = PL.LINES


# ============================================================================ camera

LITE = os.environ.get("LITE") == "1"          # checks of the main action without the crowd

class Cam:
    """Reportage camera on somebody's shoulder. Key: (t, pos, target, lens); pos / target are points, or (actor, (dx, dy, dz))
    = follow the head of an actor. Between keys the operator walks; `walk` = strength of his steps."""

    def __init__(self, st, sid, t0, t1, keys, shake=1.0, fstop=5.6, focus=None, walk=0.0, ease=True):
        self.st, self.sid, self.t0, self.t1 = st, sid, t0, t1
        self.keys, self.shake, self.fstop, self.focus, self.walk, self.ease = keys, shake, fstop, focus, walk, ease
        self.seed = P.seed_of(sid) % 1000

    def _pt(self, p, n):
        if isinstance(p, str):
            p = (p,)
        if isinstance(p[0], str):
            return self.st.actors[p[0]].eye_s + (np.array(p[1], np.float64) if len(p) > 1 else 0)
        return np.repeat(np.array(p, np.float64)[None], n, 0)

    def solve(self, n):
        t = np.arange(n) / FPS
        ks = self.keys
        kt = np.array([k[0] for k in ks], np.float64)

        def track(vals):
            """Monotone cubic through the keys: the operator does not stop at every key."""
            K = np.stack(vals)                      # (k, n, d)
            m = len(kt)
            if m == 1:
                return K[0].copy()
            h = np.maximum(np.diff(kt), 1e-3)
            j = np.clip(np.searchsorted(kt, t, side="right") - 1, 0, m - 2)
            u = np.clip((t - kt[j]) / h[j], 0, 1)[:, None]
            i = np.arange(n)
            d = (K[1:] - K[:-1]) / h[:, None, None]
            s = np.zeros_like(K)
            for a in range(1, m - 1):
                x, y = d[a - 1], d[a]
                w = h[a] / (h[a - 1] + h[a])
                g = x * w + y * (1 - w)
                lim = 2.2 * np.minimum(np.abs(x), np.abs(y))
                s[a] = np.where(x * y > 0, np.clip(g, -lim, lim), 0)
            h_ = h[j][:, None]
            a, b, sa, sb = K[j, i], K[j + 1, i], s[j, i] * h_, s[j + 1, i] * h_
            u2, u3 = u * u, u * u * u
            return a * (2 * u3 - 3 * u2 + 1) + sa * (u3 - 2 * u2 + u) + b * (3 * u2 - 2 * u3) + sb * (u3 - u2)
        pos = track([self._pt(k[1], n) for k in ks])
        tgt = track([self._pt(k[2], n) for k in ks])
        lens = track([np.full((n, 1), float(k[3])) for k in ks])[:, 0]
        r = random.Random(self.seed)

        def nz(fs, amps):
            return sum(a * np.sin(2 * np.pi * f * r.uniform(0.85, 1.15) * t + r.uniform(0, 6.28)) for f, a in zip(fs, amps))
        s = self.shake
        F = (0.16, 0.37, 0.83, 1.9, 3.7)
        off = np.stack([nz(F, (0.013, 0.008, 0.0035, 0.0011, 0.0003)) for _ in range(3)], 1) * s
        v = np.linalg.norm(np.gradient(pos, axis=0), axis=1) * FPS
        step = np.clip(M.spring(v, 5.0) / 1.2, 0, 1.2) * self.walk
        ph = 2 * np.pi * np.cumsum(0.9 + 0.75 * np.clip(v / 1.3, 0, 1.2)) / FPS
        off[:, 2] += 0.013 * step * np.sin(ph)
        off[:, 0] += 0.008 * step * np.sin(ph / 2)
        yaw = nz(F, (0.50, 0.36, 0.18, 0.06, 0.018)) * s
        pit = nz(F, (0.36, 0.27, 0.15, 0.055, 0.016)) * s + 0.16 * step * np.sin(ph + 0.7)
        rol = nz(F[:3], (0.55, 0.32, 0.10)) * s
        pos = pos + off
        d = tgt - pos
        y = np.arctan2(d[:, 0], d[:, 1]) + np.radians(yaw)
        p = np.arctan2(d[:, 2], np.hypot(d[:, 0], d[:, 1])) + np.radians(pit)
        q = M.qmul(M.qmul(M.qaxis((0, 0, 1), -y), M.qaxis((1, 0, 0), np.pi / 2 + p)), M.qaxis((0, 0, 1), np.radians(rol)))
        fo = tgt
        if self.focus is not None:                 # focus: point / actor, or keys [(t, point / actor)]
            if isinstance(self.focus, list):
                fo = M.keypath([(a, self._pt(b, n)) for a, b in self.focus], t, n)
            else:
                fo = self._pt(self.focus, n)
        return pos, q, lens, np.maximum(0.25, np.linalg.norm(fo - pos, axis=1))


# ============================================================================ the stage of the film

class Film(A.Acting):
    def __init__(self, scene):
        super().__init__(PL.SCENES[scene]())
        self.scene = scene
        self.cu, self.ev = self.plan.cues, self.plan.ev
        self.cams, self.acts, self.light_keys, self.smokes = [], [], [], []
        self.gives = []
        self.r = random.Random(P.seed_of(scene))
        self.movers = []
        self.crowds = []
        self.solve_id = 0

    def _init(self, a, pos, yaw, main):
        a.main, a.at, a.yaw_at, a.busy, a.prio, a.move_from = main, np.array(pos[:2], np.float64), yaw, [], 0, 0.0
        return a

    def cast(self, name, pos, yaw=0.0, base=None, detail=True, **kw):
        return self._init(self.add(P.make(name, detail=detail), pos, yaw, base=base, **kw), pos, yaw, True)

    def extra(self, name, i, pos, yaw=0.0, base=None, detail=False, **over):
        a = self._init(self.add(P.make(name, P.EXTRAS[i % len(P.EXTRAS)], detail=detail, **over), pos, yaw, base=base), pos, yaw, False)
        if not detail:
            vary(a)
        return a

    def go(self, a, t0, *pts, v=1.2, t1=None, face=None, clip=None):
        """Walk along the points at a natural speed; returns the time of arrival."""
        P_ = [np.asarray(a.at, float)] + [np.asarray(p[:2], float) for p in pts]
        L = sum(np.linalg.norm(q - p) for p, q in zip(P_, P_[1:]))
        t1 = t1 or t0 + max(0.55, L / v + 0.25)
        a.walk(t0, t1, *pts, face=face, clip=clip)
        d = P_[-1] - P_[-2]
        a.at = P_[-1]
        if face is None:
            a.yaw_at = M.yaw_of(d) if np.linalg.norm(d) > 0.05 else a.yaw_at
        elif isinstance(face, (int, float)):
            a.yaw_at = float(face)
        else:
            q = self.actors[face].at if isinstance(face, str) else np.asarray(face[:2], float)
            a.yaw_at = M.yaw_of(q - a.at)
        return t1

    def face(self, a, t, to):
        a.turn(t, to)
        if isinstance(to, (int, float)):
            a.yaw_at = float(to)
        else:
            a.yaw_at = M.yaw_of((self.actors[to].at if isinstance(to, str) else np.asarray(to[:2], float)) - a.at)

    def glance(self, a, t, to, back, d=0.9):
        a.look(t, to)
        a.look(t + d, back)

    def look_at(self, names, target, t, spread=0.7):
        for n in names:
            a = self.actors[n]
            a.looks = [l for l in a.looks if l[0] < t]
            a.look(t + a.r.uniform(0, spread), target)

    # ---------------------------------------------------------------- cameras
    def cam(self, sid, t0, t1, keys, **kw):
        self.cams.append(Cam(self, sid, t0, t1, keys, **kw))

    def solve(self):
        for a in self.actors.values():
            a.eye_s = None
        super().solve()
        for a in self.actors.values():
            a.eye_s = M.spring(a.eye(), 5.0)
        for c in self.crowds:
            c.solve(self.n)

    def finish(self, f0, f1, cam=None):
        n = self.n
        co = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        bpy.context.scene.collection.objects.link(co)
        bpy.context.scene.camera = co
        co.data.sensor_width = 36
        co.data.clip_start, co.data.clip_end = 0.03, 400
        co.rotation_mode = "QUATERNION"
        co.data.dof.use_dof = True
        fr = np.arange(f0 - 2, f1 + 3)
        ix = np.clip(fr - 1, 0, n - 1)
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
        self.co = co
        self.bake(f0, f1)
        self.extras(f0, f1, fr)

    def bake(self, f0, f1):
        super().bake(f0, f1)
        fr = np.arange(max(1, f0 - 2), min(self.n, f1 + 2) + 1)
        for ld, path, v in self.light_keys:
            M.fc_write(ld, path, 0, fr, v[fr - 1])
        for c in self.crowds:
            c.bake(f0, f1)

    def extras(self, f0, f1, fr):
        """Breath, smoke, snow for the baked range."""
        if self.scene == "s1":
            self._breath(f0, f1)
            for ob, sp, wx, wy, ph, H in self.set.snowfall():
                t = (fr - 1) / FPS
                M.fc_write(ob, "location", 2, fr, -((t * sp + ph) % H))
                M.fc_write(ob, "location", 0, fr, 0.12 * np.sin(t * 0.7 + ph))
                M.fc_write(ob, "location", 1, fr, 0.10 * np.sin(t * 0.5 + ph * 2))
        if self.smokes:
            self._smoke(f0, f1)

    def shot_of(self, t):
        return next((c for c in self.cams if c.t0 <= t < c.t1), self.cams[-1])

    # ---------------------------------------------------------------- frost breath, cigarette smoke
    def _puffs(self, ev, f0, f1, mat, tag):
        """ev: (time, life, start point, velocity, spread, size0, size1, strength, random)"""
        k = 0
        for t, life, p0, vel, rise, s0, s1, amp, rnd in ev:
            fa, fb = t * FPS + 1, (t + life) * FPS + 1
            if fb < f0 - 1 or fa > f1 + 1:
                continue
            ob = mesh_quad(f"{tag}{k}", mat)
            k += 1
            fr = np.arange(max(f0 - 2, int(fa) - 1), min(f1 + 3, int(fb) + 2))
            u = np.clip(((fr - 1) / FPS - t) / life, 0, 1)
            p = p0 + np.outer(1 - (1 - u) ** 2.2, vel) + np.outer(u ** 1.5, rise)
            s = s0 + (s1 - s0) * u ** 0.7
            al = amp * np.minimum(1, u * 9) * (1 - u) ** 1.7 * ((u > 0) & (u < 1))
            for j in range(3):
                M.fc_write(ob, "location", j, fr, p[:, j])
                M.fc_write(ob, "scale", j, fr, s)
            M.fc_write(ob, "color", 3, fr, al)
            M.fc_write(ob, "color", 0, fr, np.full(len(fr), rnd))
            c = ob.constraints.new("COPY_ROTATION")
            c.target = self.co

    def _breath(self, f0, f1):
        ev = []
        for a in self.actors.values():
            r = random.Random(P.seed_of(a.name + "br"))
            if not a.main:
                continue
            when, busy = [], []
            for env, seq, t0 in a.lips:
                d = len(env) / FPS
                t = t0 + 0.12
                while t < t0 + d:
                    when.append((t, 0.55))
                    t += r.uniform(0.22, 0.38)
                busy.append((t0 - 0.6, t0 + d + 0.6))
            t = r.uniform(0, 3)
            while t < self.n / FPS:
                if not any(x < t < y for x, y in busy):
                    when += [(t + k * 0.16, 0.36) for k in range(3)]
                t += r.uniform(2.6, 3.8)
            for t, amp in when:
                rnd = r.random()
                i0 = min(self.n - 1, int(t * FPS))
                fw = M.qrot(a.W["Head"][i0:i0 + 1], a.rest["Head"].T @ np.array([0, -1.0, 0]))[0]
                p = a.eye()[i0] + fw * 0.075 + V(0, 0, -0.075)
                ev.append((t, 1.5, p, 0.42 * (fw + V(0, 0, 0.12)), 0.16 * V(0.45 * (rnd - 0.3), 0.2, 0.9), 0.055, 0.315, amp, rnd))
        self._puffs(ev, f0, f1, puff_mat(), "puff")

    def _smoke(self, f0, f1):
        ev = []
        for k, (kind, a, t, amp) in enumerate(self.smokes):
            r = random.Random(k * 7 + 3)
            i0 = min(self.n - 1, int(t * FPS))
            rnd = r.random()
            if kind == "mouth":
                fw = M.qrot(a.W["Head"][i0:i0 + 1], a.rest["Head"].T @ np.array([0, -1.0, -0.25]))[0]
                p = self.head_pt(a, self.mouth(a))[i0] + fw * 0.012
                ev.append((t, r.uniform(2.2, 3.0), p, 0.62 * fw * r.uniform(0.75, 1.1) + V(r.gauss(0, 0.05), r.gauss(0, 0.05), 0.02), V(r.gauss(0.05, 0.05), r.gauss(0.0, 0.05), 0.42),
                           0.035, r.uniform(0.42, 0.62), 0.62 * amp, rnd))
            else:
                p = self.cig_tip()[i0] if k == 0 or not hasattr(self, "_tip") else self._tip[i0]
                if not hasattr(self, "_tip"):
                    self._tip = self.cig_tip()
                    # the thread breaks as soon as the hand travels, otherwise it hangs in the air as separate dots
                    v = np.linalg.norm(np.gradient(self._tip, axis=0), axis=1) * FPS
                    self._still = np.clip(1.25 - np.convolve(np.pad(v, 4, mode="edge"), np.ones(9) / 9, "valid") / 0.28, 0, 1)
                    p = self._tip[i0]
                amp = amp * self._still[i0]
                if amp < 0.02:
                    continue
                ev.append((t, r.uniform(1.7, 2.3), p, V(0, 0, 0.10), V(0.05 * math.sin(t * 2.3) + r.gauss(0, 0.01), 0.04 * math.cos(t * 1.7), 0.46), 0.010, r.uniform(0.085, 0.13), amp, rnd))
        self._puffs(ev, f0, f1, puff_mat("smoke", (0.70, 0.73, 0.80), 0.62), "smoke")


def mesh_quad(name, mat):
    ob = P.mesh_obj(name, [(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)], [(0, 1, 2, 3)], [mat],
                    [(0, 0), (1, 0), (1, 1), (0, 1)], smooth=False)
    ob.visible_shadow = False
    ob.visible_diffuse = False
    ob.visible_glossy = False
    return ob


def puff_mat(name="puff", col=(0.86, 0.90, 1.0), power=0.85):
    m = bpy.data.materials.new("puff_" + name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    L = nt.links.new
    out, mix, tr, em = N("ShaderNodeOutputMaterial"), N("ShaderNodeMixShader"), N("ShaderNodeBsdfTransparent"), N("ShaderNodeEmission")
    em.inputs[0].default_value = tuple(col) + (1,)
    em.inputs[1].default_value = power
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


class Crowd:
    """Pupils far from the action: a dozen animated originals, shown many times (one costs almost nothing to render). They eat,
    look around, talk; clothes get another colour in every copy."""

    def __init__(self, st, seats, n=14, seed=1, up=None, off=None):
        """up: moment after which half of them stand up one after another; off: (moment, share) - so many have left by then."""
        self.st = A.Acting(st.plan)
        self.st.acts, self.st.gives, self.st.set = [], [], None
        self.st.tables = [(-1.2, 1.2, -0.955, -0.155, 0.735)]
        self.cols = []
        r = random.Random(seed)
        main = bpy.context.scene.collection
        for i in range(n):
            before = set(main.objects)
            a = self.st.add(P.make(f"crowd{seed}_{i}", P.EXTRAS[(i * 5 + seed) % len(P.EXTRAS)], detail=False), (0, 0, 0), 0.0, base=M.SITS[i % len(M.SITS)])
            a.main, a.busy = False, []
            sit_height(a)
            tu = up + 0.6 + 0.42 * i + r.uniform(0, 0.5) if up is not None and i % 5 not in (1, 3) else 1e6
            rest_hands(self.st, a, tu)
            vary(a)
            t = -0.5
            while t < st.n / FPS:
                a.look(t, r.choice([(0.0, -0.45, 0.78), (0.0, -0.45, 0.78), (r.uniform(-1.6, 1.6), -1.0, 1.15), (r.choice((-1.5, 1.5)), 0.1, 1.15), (r.uniform(-4, 4), -6, 1.3)]))
                t += r.uniform(1.5, 4.5)
            if tu < 1e5:
                a.at, a.yaw_at = np.zeros(2), 0.0
                t1, at = self.st.rise(a.name, tu, i)
                self.st.actors[a.name].root_ev.append(("walk", t1 + 0.3, t1 + 2.6, [at + np.array([0.0, 0.42]), at + np.array([(-1) ** i * 0.55, 0.52])], None, "walk_slow_01"))
            if i % 3:
                eat(self.st, a, 0, min(tu, st.n / FPS), fork=True)
            else:
                a.play(r.uniform(0, 4), min(tu, 1e6), r.choice(["gestic_talk_neutral_02", "gestic_talk_relaxed_01", "gestic_talk_excited_01"]), r.uniform(0, 9), mask=M.ARMS, w=0.55)
            col = bpy.data.collections.new(f"crowd{seed}_{i}")
            for ob in set(main.objects) - before:
                main.objects.unlink(ob)
                col.objects.link(ob)
            self.cols.append(col)
        order = list(range(n))
        for k, ((x, y), yaw) in enumerate(seats):
            if k % n == 0:
                r.shuffle(order)
            e = bpy.data.objects.new(f"copy{seed}_{k}", None)
            main.objects.link(e)
            e.instance_type = "COLLECTION"
            e.instance_collection = self.cols[order[k % n]]
            e.location = (x, y, 0)
            e.rotation_euler = (0, 0, math.radians(yaw + r.uniform(-4, 4)))
            if off is not None and r.random() < off[1]:
                f = int(off[0] * FPS) + 1
                e.keyframe_insert("location", index=2, frame=f - 1)
                e.location.z = -60
                e.keyframe_insert("location", index=2, frame=f)

    def solve(self, n):
        self.st.solve()

    def bake(self, f0, f1):
        self.st.bake(f0, f1)


def vary(a):
    """Clothes change their colour from copy to copy (hands and faces are other materials)."""
    for m in a.p.body.data.materials:
        if m and m.name.startswith(a.name + "_cloth") and m.node_tree:
            nt = m.node_tree
            b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
            if not b.inputs["Base Color"].is_linked:
                continue
            src = b.inputs["Base Color"].links[0].from_socket
            oi, hs, mr, mv = (nt.nodes.new(k) for k in ("ShaderNodeObjectInfo", "ShaderNodeHueSaturation", "ShaderNodeMapRange", "ShaderNodeMapRange"))
            nt.links.new(oi.outputs["Random"], mr.inputs[0])
            mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.12, 0.92
            nt.links.new(oi.outputs["Random"], mv.inputs[0])
            mv.inputs["To Min"].default_value, mv.inputs["To Max"].default_value = 1.15, 0.6
            nt.links.new(mr.outputs[0], hs.inputs["Hue"])
            nt.links.new(mv.outputs[0], hs.inputs["Value"])
            hs.inputs["Saturation"].default_value = 0.8
            nt.links.new(src, hs.inputs["Color"])
            # bare hands and legs are painted on the same texture: whatever has the colour of skin stays as it is
            sp = nt.nodes.new("ShaderNodeSeparateColor")
            sp.mode = "HSV"
            nt.links.new(src, sp.inputs[0])

            def near(sock, c, e):
                n = nt.nodes.new("ShaderNodeMath")
                n.operation = "COMPARE"
                n.inputs[1].default_value, n.inputs[2].default_value = c, e
                nt.links.new(sock, n.inputs[0])
                return n.outputs[0]

            def mul(p, q):
                n = nt.nodes.new("ShaderNodeMath")
                n.operation = "MULTIPLY"
                nt.links.new(p, n.inputs[0])
                nt.links.new(q, n.inputs[1])
                return n.outputs[0]
            skin = mul(mul(near(sp.outputs[0], 0.052, 0.045), near(sp.outputs[1], 0.62, 0.30)), near(sp.outputs[2], 0.60, 0.52))
            mk = nt.nodes.new("ShaderNodeMix")
            mk.data_type = "RGBA"
            nt.links.new(skin, mk.inputs[0])
            nt.links.new(hs.outputs[0], mk.inputs[6])
            nt.links.new(src, mk.inputs[7])
            nt.links.new(mk.outputs[2], b.inputs["Base Color"])


def phone(st, a, side="R"):
    mt = bpy.data.materials.get("phonem") or S.plain("phonem", (0.03, 0.03, 0.035), 0.15, spec=0.5)
    b = S.Batch(f"ph_{a.name}")
    b.box(-0.045, 0.085, -0.035, 0.035, -0.012, -0.003, mt)
    st.carry(b.done(bevel=0.003), [(-1, a, side)], 1e6)




# ============================================================================ scene 1: the yard

def s1(st):
    st.set = S.Yard()
    cu, ev, s = st.cu, st.ev, st.say
    w = PL.word
    bob = st.cast("bob", (-3.55, 9.45), 176, base="idle_neutral_03")
    john = st.cast("john", (-3.45, 10.60), -4, base="idle_waiting_01")
    karim = st.cast("karim", (-4.75, 8.45), 130, base="idle_neutral_07")
    artem = st.cast("artem", (-5.05, 9.40), 100, base="idle_waiting_02")
    maxim = st.cast("maxim", (-4.85, 12.70), 40, base="gestic_listen_neutral_03")
    f0 = st.cast("friend0", (-5.40, 12.15), 120, base="gestic_talk_relaxed_01")
    f1 = st.cast("friend1", (-5.45, 13.15), 20, base="idle_neutral_08")
    everybody = ["john", "maxim", "friend0", "friend1", "karim", "artem"]
    # ---- background: pull-ups on the near bar, company around, somebody walks along the fence
    g1 = st.extra("gym1", 6, (0.40, 19.30), 90, base="idle_neutral_04", hat=P.beanie((0.25, 0.12, 0.1)))
    st.pullups(g1, st.set.bar, -6.0, 26, face=90.0)
    g2 = st.extra("gym2", 1, (-0.95, 19.75), 95, base="gestic_talk_neutral_02")
    g3 = st.extra("gym3", 12, (-0.75, 18.75), 110, base="idle_waiting_01", hat=P.beanie((0.10, 0.11, 0.14)))
    w1 = st.extra("pass1", 10, (4.9, 27.0), 0)
    st.go(w1, 0.0, (4.6, -14.0), v=1.2)
    w3 = st.extra("pass3", 3, (3.6, 34.0), 0)
    st.go(w3, 24.0, (3.0, -4.0), v=1.15)
    g2.look(0, "gym1")
    g3.look(0, "gym1")
    for a, tg in ((f0, "friend1"), (f1, "friend0"), (maxim, "bob"), (karim, "bob"), (artem, "bob"), (john, "bob"), (bob, "john")):
        a.look(0, tg)
    st.hands(karim, -1, cu["s1_05"][0] - 0.5, "jacket", "jacket")
    st.hands(artem, -1, cu["s1_05"][0], "pocket", "pocket")
    st.hands(john, -1, cu["s1_04"][0] - 0.1, "jacket", "jacket")
    # ---- 1A: Bob gives the order, John does not like it
    s("s1_01", "john", ["maxim", "karim"], gesture=0.7, clip="gestic_talk_neutral_01", off=2.0)
    s("s1_02", "bob", ["bob", "maxim"])
    s("s1_03", "john", ["karim", "artem", "maxim"], gesture=0.8, clip="gestic_talk_relaxed_01", off=3.0)
    st.glance(bob, cu["s1_03"][0] + 0.5, "karim", "john", 1.0)
    john.look(ev["think"] - 0.6, "maxim")
    john.look(ev["think"] + 0.55, "bob")
    john.expr(ev["think"] - 0.5, cu["s1_05"][0] + 1.0, frown=0.5, press=0.35)
    s("s1_04", "bob", ["bob"])
    john.play(cu["s1_04"][0] - 0.1, cu["s1_04"][1] + 0.6, "gestic_shrug_02", 0.3, mask=M.UPPER - {"Head", "Neck"}, w=0.85)
    # ---- 1B: Bob takes him by the shoulders and walks him towards the yard, talking on the move
    t0, t1 = s("s1_05", "john", ["maxim", "friend0", "friend1"], look_t=0.7)
    ts = t0 - 1.05
    st.go(bob, ts, (-4.05, 10.30), t1=ts + 1.0, face=172.0)
    st.face(john, ts + 0.55, 172.0)
    st.shoulder("bob", "john", ts + 0.65, t1 + 0.35, "R", on="L", pats=[t0 + w("s1_05", "Познакомься") + 0.1])
    john.jolt(ts + 1.0, 2.5, 2, 0, 0.6)
    st.go(bob, t0 + 0.35, (-3.62, 12.05), v=0.36, t1=t1 - 0.4, face=165.0, clip="walk_slow_01")
    st.go(john, t0 + 0.40, (-3.00, 12.15), v=0.36, t1=t1 - 0.35, face=170.0, clip="walk_slow_02")
    st.hands(john, t0 - 0.4, cu["s1_07"][0] - 1.4, "jacket", "jacket")
    bob.look(t0 + 0.3, (0.0, 19.0, 1.6))
    bob.look(t0 + 1.6, "john")
    bob.look(t0 + w("s1_05", "местными") - 0.7, "maxim")
    bob.look(t0 + w("s1_05", "Если"), "john")
    john.look(t0 + 0.4, (0.0, 19.0, 1.6))
    john.look(t0 + 2.3, "bob")
    john.look(t0 + w("s1_05", "местными") - 0.2, "maxim")
    john.look(t0 + w("s1_05", "вопросы"), (0.5, 17.0, 1.2))
    st.reach_to("bob", "L", t0 + w("s1_05", "Познакомься") - 0.1, t0 + w("s1_05", "местными") + 0.9,
                lambda: st.sh(bob, "L") + M.norm(maxim.PG["Spine2"] - st.sh(bob, "L")) * 0.46 + V(0, 0, 0.02), palm=V(0.3, 0.3, 0.9), curl=0.12)
    st.go(artem, t0 + 0.2, (-4.35, 8.98), (-3.75, 9.35), v=0.75, face="bob")
    st.go(karim, t0 + 2.1, (-4.95, 9.2), (-4.62, 9.95), v=0.7, face="bob")
    artem.look(t0 + 3.0, "karim")
    karim.look(t0 + 3.4, "artem")
    # ---- 1C: Maxim is too cheerful, everything stops
    m0, m1 = s("s1_06", "bob", ["bob", "friend0", "friend1", "karim", "artem"], gesture=0.75, clip="gestic_talk_relaxed_02", off=2.0)
    st.go(maxim, m0 - 0.75, (-4.02, 13.05), t1=m0 + 0.35, face="bob")
    maxim.expr(m0 - 0.6, m1 + 1.0, smile=0.55)
    j0, j1 = s("s1_07", "maxim", ["friend0", "friend1", "karim", "artem"], look_t=2.05, nods=False)
    fz = ev["freeze"]
    john.look(fz + 0.15, "maxim")
    st.face(john, fz + 0.75, "maxim")
    st.go(john, fz + 1.15, (-3.42, 12.92), t1=j0 - 0.12, face="maxim")
    john.curl("L", fz + 0.8, j1 + 2.4, 0.75, 0.4)
    john.curl("R", fz + 0.8, j1 + 2.4, 0.75, 0.4)
    john.lean(j0 - 0.5, j1 + 2.2, 8)
    john.expr(fz + 0.2, j1 + 2.4, frown=0.95, squint=0.45, sneer=0.3)
    for a, d in ((maxim, 0.5), (f0, 0.35), (f1, 0.6), (karim, 0.3), (artem, 0.45), (bob, 0.2)):
        a.look(fz + d, "john")
    maxim.look(j0 - 0.3, "john")
    maxim.lean(fz + 1.4, j1 + 3.0, -5, 0, 0.6)
    maxim.expr(fz + 1.0, j1 + 6, worry=0.85, wide=0.35)
    st.go(maxim, j1 + 0.55, (-4.72, 13.22), t1=j1 + 1.35, face="john", clip="walk_slow_01")
    maxim.look(j1 + 0.95, (-4.2, 12.9, 0.3))
    maxim.look(j1 + 1.9, "john")
    st.go(john, j1 + 1.00, (-3.72, 12.98), t1=j1 + 1.75, face="maxim")
    for a in (f0, f1):
        a.expr(fz + 0.6, j1 + 6, worry=0.6)
    # Bob comes from the depth, lays his hand on John's shoulder and keeps it there
    b0, b1 = s("s1_08", "john", ["karim", "artem"], nods=False)
    bob.look(fz + 1.0, "maxim")
    bob.look(fz + 1.9, "john")
    st.go(bob, b0 - 1.05, (-4.02, 12.52), t1=b0 - 0.12, face="john")
    p1, p2 = b0 + w("s1_08", "спокойно"), b0 + w("s1_08", "спокойно", 1)
    st.shoulder("bob", "john", b0 - 0.55, b1 + 0.75, "R", on="L", pats=[p1 + 0.10, p2 + 0.10], press=0.004)
    john.look(b0 + 0.55, "bob")
    john.look(p2 + 0.35, "maxim")
    john.look(p2 + 1.2, "bob")
    st.face(john, p2 + 1.1, -62.0)
    john.lean(b1 - 0.5, b1 + 1.4, -2)
    maxim.look(b0 + 0.4, "bob")
    s("s1_09", "bob", ["bob", "maxim"], nods=False)
    john.look(b1 + 0.15, (-3.2, 13.4, 0.2))
    john.look(cu["s1_09"][0] - 0.2, "bob")
    john.expr(b1, cu["s1_09"][1] + 0.6, press=0.55)
    john.nod(cu["s1_09"][0] + 0.25, 7)
    st.hands(john, cu["s1_09"][0] + 0.4, 90, "jacket", "jacket")
    # ---- 1D: Bob and Maxim
    m0, m1 = s("s1_10", "maxim", ["maxim", "friend0"], gesture=0.75, clip="gestic_talk_neutral_02", off=6.0, look_t=0.5)
    st.face(bob, m0 - 0.55, "maxim")
    st.glance(bob, m0 + w("s1_10", "нему") - 0.1, "john", "maxim", 0.8)
    st.reach_to("bob", "R", m0 + w("s1_10", "обращайтесь") - 0.2, m0 + w("s1_10", "нему") + 1.0,
                lambda: st.sh(bob, "R") + M.norm(john.PG["Spine2"] - st.sh(bob, "R") + V(0, 0, -0.05)) * 0.44, palm=V(0, 0, 1), curl=0.15)
    john.look(m0 + 0.6, "maxim")
    s("s1_11", "bob", ["bob"], nods=False)
    maxim.nod(cu["s1_11"][0] - 0.15, 9, 2)
    # ---- 1E: the hat. Bob in front, John and the locals behind him
    d = ev["d_end"]
    th = ev["hat"]
    st.go(bob, d - 0.15, (-3.05, 10.4), (-3.12, 8.95), v=1.55, face=0.0, clip="walk_cool_01")
    bob.look(d, None)
    bob.look(th - 0.3, (-3.0, 3.0, 1.45))
    st.fix_hat("bob", th)
    st.go(artem, d + 0.3, (-2.15, 8.75), v=1.1, face=-40)
    st.go(karim, d + 1.6, (-4.05, 8.70), v=0.95, face="bob")
    karim.look(th + 0.4, "bob")
    artem.look(th + 0.6, "bob")
    st.hands(karim, d + 2.4, 90, "jacket", None)
    john.look(d + 1.0, "bob")
    john.look(d + 3.0, "maxim")
    maxim.look(d + 1.5, "john")
    maxim.look(d + 3.6, (-5.0, 12.4, 0.2))
    st.face(f0, d + 1.5, "friend1")
    f0.look(d + 1.6, "friend1")
    f1.look(d + 2.0, "friend0")
    s("s1_12", "bob", ["artem"], nods=False)
    st.reach_to("karim", "R", cu["s1_12"][0] - 0.3, cu["s1_12"][1] + 0.4, lambda: st.sh(karim, "R") + st.dirs(karim, (-0.35, 0.9, -0.35)) * 0.44, palm=V(0, 0, 1), curl=0.15)
    n0, n1 = s("s1_13", (-3.0, 3.0, 1.4), ["karim", "artem"], look_t=0.1)
    bob.look(n0 + 0.9, "karim")
    # ---- they leave, the camera backs away, then lets them pass and stays on John
    tl = ev["leave"]
    st.go(bob, tl, (-3.1, 3.0), (-3.0, -4.5), v=1.28, clip="walk_cool_01")
    st.go(karim, tl + 0.2, (-4.0, 3.2), (-3.85, -4.0), v=1.29)
    st.go(artem, tl + 0.15, (-2.25, 3.0), (-2.2, -4.4), v=1.28)
    st.hands(bob, tl + 0.8, 90, "pocket", "pocket")
    s("s1_14", "bob", ["karim"], nods=False, look_t=0.5)
    s("s1_15", (-3.0, -6.0, 1.45), ["artem"], nods=False)
    st.glance(bob, cu["s1_14"][0] + 0.9, "artem", None, 0.9)
    bob.expr(cu["s1_15"][0] - 0.3, 90, smirk=0.4)
    artem.look(cu["s1_15"][1] + 0.3, None)
    karim.look(cu["s1_14"][1] + 0.4, None)
    john.look(tl + 0.5, "bob")
    st.go(john, tl + 1.3, (-3.15, 11.0), v=0.75, face=2.0, clip="walk_slow_01")
    maxim.look(tl + 2.0, "john")
    st.face(maxim, tl + 2.4, "john")
    f0.look(tl + 3.0, "john")
    f1.look(tl + 3.6, "john")
    # ---- cameras
    c, L = cu, st.plan.length
    a1 = ev["a_end"]
    st.cam("1A", 0, a1, [(0, (1.30, 21.2, 1.50), (0.3, 19.2, 1.62), 25), (1.5, (1.22, 19.0, 1.52), (-2.6, 12.4, 1.45), 25), (c["s1_01"][1] + 0.6, (-0.9, 14.2, 1.58), (-3.5, 9.9, 1.50), 26),
                          (c["s1_03"][0] + 0.2, (-2.25, 12.25, 1.60), ("bob", (0.0, 0.2, -0.06)), 28), (c["s1_03"][1] - 0.6, (-1.95, 10.2, 1.60), (-3.45, 10.0, 1.52), 27),
                          (c["s1_04"][0] - 0.1, (-2.55, 8.75, 1.58), ("john", (0, 0, -0.05)), 29), (a1, (-2.72, 8.95, 1.58), ("john", (0, 0, -0.05)), 32)],
           walk=1.0, fstop=5.0, focus=[(0, "gym1"), (1.2, "gym1"), (2.6, "bob"), (c["s1_03"][1] - 0.6, "bob"), (c["s1_04"][0] - 0.2, "john")])
    b1_ = c["s1_06"][0] + 0.25
    st.cam("1B", a1, b1_, [(a1, (-2.35, 12.75, 1.56), (-3.85, 10.35, 1.50), 27), (t0 + 2.6, (-2.45, 13.55, 1.56), (-3.6, 11.0, 1.50), 28), (b1_, (-2.75, 14.55, 1.56), (-3.45, 12.1, 1.50), 29)],
           walk=0.8, fstop=6.3, focus="bob")
    c1 = ev["c_end"]
    d1 = ev["d_end"]
    st.cam("1C", b1_, d1, [(b1_, (-4.10, 14.55, 1.55), (-3.70, 12.70, 1.50), 27), (j0 - 1.1, (-4.02, 14.40, 1.55), (-3.66, 12.85, 1.53), 28), (j1 + 0.4, (-3.98, 14.10, 1.56), (-3.62, 12.90, 1.55), 30),
                           (b0 + 0.3, (-3.92, 14.00, 1.56), (-3.78, 12.70, 1.57), 28), (p2 + 1.4, (-3.86, 13.90, 1.57), (-3.82, 12.72, 1.58), 29), (c1, (-3.90, 13.95, 1.57), (-3.85, 12.75, 1.57), 30),
                           (m0 + 1.0, (-4.45, 14.55, 1.58), (-4.02, 12.80, 1.54), 27), (d1, (-4.50, 14.45, 1.58), (-4.05, 12.80, 1.54), 28)],
           shake=1.35, fstop=5.6, walk=0.7, focus=[(b1_, "bob"), (fz + 1.6, "john"), (b0 + 0.4, "john"), (b0 + 1.4, "bob"), (c1, "john"), (m0 + 0.3, "bob")])
    ls = c["s1_15"][1]
    st.cam("1E", d1, L, [(d1, (-3.15, 7.25, 1.46), (-3.25, 11.5, 1.42), 26), (th + 0.3, (-3.10, 7.30, 1.44), ("bob", (0.02, 0, -0.03)), 28), (n1 + 0.2, (-3.10, 6.95, 1.48), (-3.15, 9.2, 1.46), 27),
                         (tl + 1.2, (-3.05, 5.35, 1.52), (-3.15, 8.4, 1.46), 27), (ls, (-2.9, 0.75, 1.54), (-3.05, 4.0, 1.46), 27), (ls + 1.1, (-1.50, 0.40, 1.54), (-3.1, 4.5, 1.40), 28),
                         (ls + 2.4, (-1.38, 0.75, 1.54), (-3.55, 11.0, 1.25), 34), (L, (-1.45, 1.3, 1.54), (-3.75, 12.9, 1.20), 46)],
           walk=1.0, fstop=7.0, focus=[(d1, "bob"), (ls + 0.6, "bob"), (ls + 1.8, "john"), (L, "john")])


# ============================================================================ corridor crowd

def corridor_life(st, spec):
    """spec: list of (kind, args...)"""
    out = []
    for k, q in enumerate(spec):
        if q[0] == "walk":
            _, i, p0, p1, t0, sp = q
            a = st.extra(f"cw{k}", i, p0, M.yaw_of(np.array(p1) - np.array(p0)))
            st.go(a, t0, p1, v=sp)
            a.move_from = -1.0
            st.movers.append(a)
        else:
            _, i, p, yaw, clip = q
            a = st.extra(f"cs{k}", i, p, yaw, base=clip)
            if "phone" in clip:
                phone(st, a)
        out.append(a)
    return out


# ============================================================================ scene 2: the entrance

def s2(st):
    st.set = K = S.Corridor(focus=(1.0, 12.0), sun_e=3.0)
    cu, ev, s = st.cu, st.ev, st.say
    tp, ts, tg = ev["push"], ev["shut"], ev["go"]
    # Artem opens the door with his own hand, holds it for the others and pushes it shut behind them
    leaf = 0.87

    def ang(t):
        o = 84 * smooth((t - tp) / 1.55)
        c = smooth((t - ts) / 0.95)
        return o * (1 - c) + 2.2 * np.exp(-6 * np.clip(t - ts - 0.95, 0, 9)) * np.sin(20 * np.clip(t - ts - 0.95, 0, 9))
    K.swing_leaf(0, ang, st.plan.length)
    artem = st.cast("artem", (-0.30, -1.95), 180, base="idle_waiting_02")
    bob = st.cast("bob", (-0.25, -3.35), 180, base="idle_neutral_03")
    karim = st.cast("karim", (0.30, -4.05), 180, base="idle_neutral_07")
    st.go(artem, 0.0, (-0.36, -0.78), v=1.1, t1=tp + 0.15)
    st.go(artem, tp + 0.20, (-0.40, 0.45), (-0.80, 1.20), v=1.25, t1=tp + 1.95, face=22.0)

    def edge(u=0.80, z=1.14, out=0.03):
        """A point on the moving leaf: u = part of its width from the hinge, on the street side."""
        a = np.radians(ang(st.t))
        return np.stack([-0.88 + np.cos(a) * leaf * u + np.sin(a) * out, -0.2 + np.sin(a) * leaf * u - np.cos(a) * out, 0 * a + z], 1)

    def flat():
        a = np.radians(ang(st.t))
        return np.stack([-np.sin(a), np.cos(a), 0 * a], 1)
    st.reach_to("artem", "L", tp - 0.42, tp + 1.30, lambda: edge(0.76) - flat() * 0.055 - V(0, 0, 0.09), palm=lambda q: flat(), fingers=lambda q: M.norm(flat() * 0.35 + V(0, 0, 1)), curl=0.06,
                fade=(0.35, 0.35))
    # from inside he keeps the edge of the open leaf, then swings it back
    st.reach_to("artem", "R", tp + 1.75, ts + 0.42, lambda: edge(0.97, 1.16, 0.0) + V(0, 0.05, 0.0) - V(0.02, 0, 0.05), palm=lambda q: rows(V(-0.2, -1, 0), st.n), fingers=lambda q: rows(V(-0.55, -0.35, 0.75), st.n),
                curl=0.35, fade=(0.4, 0.25))
    artem.lean(ts - 0.15, ts + 0.6, 7)
    t_in = tp + 1.25
    st.go(bob, 0.35, (-0.40, -1.35), v=1.1, t1=tp + 1.35)
    st.go(karim, 0.6, (-0.20, -2.25), v=1.0, t1=tp + 1.25)
    stop = tg + 0.05
    st.go(bob, tp + 1.45, (-0.36, 0.2), (0.0, 1.5), (0.0, 4.4), v=1.05, t1=stop, clip="walk_cool_01")
    st.go(karim, tp + 1.80, (-0.36, 0.3), (0.40, 1.9), (0.66, 3.9), v=1.1, t1=stop + 0.1)
    st.go(artem, ts + 0.55, (-0.85, 2.4), (-0.75, 3.75), v=1.35, t1=stop + 0.55)
    L = st.plan.length
    te = stop + 0.05
    far = 4.4 + 1.30 * (L + 1.5 - te)
    st.go(bob, te, (-0.10, 0.5 * (far + 4.4)), (-0.15, far), v=1.30, t1=L + 1.5, clip="walk_cool_01")
    st.go(karim, te + 0.15, (0.52, 0.5 * (far + 3.9)), (0.55, far - 0.45), v=1.30, t1=L + 1.6)
    st.go(artem, te + 0.50, (-0.82, 0.5 * (far + 3.3)), (-0.85, far - 0.85), v=1.34, t1=L + 1.7)
    # pupils: two by the door who make way, the rest of the corridor parts as they come
    crowd = corridor_life(st, [
        ("stand", 3, (1.32, 2.5), -115, "cell_phone_textmessage"), ("stand", 8, (1.38, 3.35), -60, "gestic_talk_neutral_03"),
        ("stand", 5, (-1.35, 5.4), 150, "gestic_talk_excited_01"), ("stand", 7, (-1.2, 6.6), 20, "gestic_listen_excited_01"),
        ("stand", 14, (-0.42, 8.6), -80, "idle_waiting_01"), ("stand", 11, (-0.95, 9.0), 100, "gestic_talk_neutral_02"),
        ("stand", 0, (-0.45, 11.6), 60, "gestic_talk_relaxed_01"), ("stand", 12, (0.35, 11.9), -70, "idle_look_around_03"), ("stand", 15, (-0.2, 12.6), 5, "gestic_listen_neutral_02"),
        ("stand", 9, (1.15, 14.6), -90, "gestic_talk_neutral_03"), ("stand", 13, (0.45, 15.1), 110, "gestic_listen_neutral_01"),
        ("walk", 4, (-0.55, 36.0), (-0.45, 18.5), 0.0, 1.15), ("walk", 2, (0.9, 32.0), (1.25, 15.5), 0.5, 1.1), ("walk", 1, (-0.95, 9.0), (-0.7, 26.0), 1.0, 1.1),
        ("walk", 10, (0.2, 31.0), (0.5, 17.0), 0.0, 1.0), ("stand", 6, (-1.25, 16.5), 90, "gestic_talk_cool"), ("stand", 4, (-0.55, 16.9), -80, "gestic_listen_neutral_03")])
    nm = [a.name for a in crowd]
    for x, y in ((0, 1), (1, 0), (2, 3), (3, 2), (4, 5), (5, 4), (6, 7), (7, 8), (8, 6), (9, 10), (10, 9), (15, 16), (16, 15)):
        crowd[x].look(0, nm[y])
    # they notice who is coming and step aside, each in his own time
    side = {4: (-1.36, 8.2), 5: (-1.38, 9.4), 6: (-1.36, 11.3), 7: (-1.34, 12.0), 8: (-1.36, 12.9), 9: (1.40, 14.8), 10: (1.32, 15.7), 0: (1.42, 2.35)}
    for k, q in side.items():
        a = crowd[k]
        t = tg - 0.2 + (q[1] - 6.0) * 0.36 + a.r.uniform(-0.25, 0.25) if k else tp + 0.9
        a.look(t - 0.75, "bob")
        a.expr(t - 0.6, 90, worry=0.5)
        st.go(a, t, q, v=0.95, face=-90 if q[0] > 0 else 90)
    for k in (1, 2, 3, 15, 16):
        crowd[k].look((tp + 1.6 + 0.35 * k) if k < 4 else tg + 3.2, "bob")
    s("s2_01", (0.0, 12.0, 1.4), ["bob"], nods=False)
    st.reach_to("artem", "L", cu["s2_01"][0] + 0.1, cu["s2_01"][1] + 0.1, lambda: st.sh(artem, "L") + M.norm(V(0.4, 10, 1.2) - st.sh(artem, "L")) * 0.40, palm=V(0.4, 0, 0.9), curl=0.15)
    s("s2_02", "bob", ["bob"], nods=False)
    karim.look(cu["s2_02"][0] + 0.35, (0.1, 13.0, 1.3))
    b0, b1 = s("s2_03", "karim", ["karim"], nods=False)
    bob.look(b0 + 0.7, (0.0, 14.0, 1.35))
    st.hands(bob, tp + 2.6, 90, "pocket", "pocket")
    st.hands(karim, tp + 2.9, 90, "jacket", "jacket")
    artem.look(ts + 0.3, None)
    artem.look(b0 + 0.5, "bob")
    n0, n1 = s("s2_04", "artem", ["artem", "karim"], nods=False)
    bob.look(n0 + 0.75, "karim")
    bob.look(n1 + 0.2, None)
    s("s2_05", "bob", [], nods=False)
    artem.nod(cu["s2_05"][0], 9)
    artem.look(cu["s2_05"][1] + 0.3, None)
    karim.look(n1 + 0.4, (1.3, 8.6, 1.4))
    # one take: door, retreat in front of them, then they pass and the camera turns after them
    tz = cu["s2_05"][1]
    st.cam("2A", 0, L, [(0, (0.95, 4.6, 1.46), (-0.35, -0.6, 1.36), 27), (tp + 0.6, (0.85, 4.3, 1.46), (-0.45, 0.0, 1.38), 28), (tp + 2.2, (0.62, 4.8, 1.50), (-0.35, 0.9, 1.42), 28), (b0, (0.42, 6.3, 1.53), ("bob", (0.05, 0, -0.10)), 27),
                        (n0, (0.30, 9.1, 1.54), ("bob", (0.0, 0, -0.10)), 27), (tz - 0.1, (1.20, 10.7, 1.55), ("bob", (0.0, 0, -0.08)), 28), (tz + 1.1, (1.38, 11.2, 1.56), ("bob", (0.02, 0.35, -0.08)), 26),
                        (tz + 2.1, (1.15, 11.6, 1.56), (-0.05, 16.0, 1.45), 26), (L, (0.35, 12.9, 1.56), (-0.05, 18.5, 1.42), 27)],
           walk=1.0, fstop=5.6, focus=[(0, (-0.4, 0, 1.4)), (tp + 1.8, (-0.4, 0.8, 1.4)), (b0, "bob")], shake=1.15)


# ============================================================================ canteen helpers

def sit_height(a):
    """Small people sit a little higher in their clothes than the clip thinks: the hands must lie ON the table."""
    a.z0 = float(np.clip(0.735 + 0.028 - 0.765 * a.s, 0.0, 0.095))


def seat_kid(st, K, ti, k, i, name=None, base=None, detail=False, **over):
    (x, y), yaw = K.seat(ti, k)
    a = st.extra(name or f"t{ti}k{k}", i, (x, y), yaw, base=base or M.SITS[(ti * 4 + k * 5 + i) % len(M.SITS)], detail=detail, **over)
    a.seat = (ti, k)
    sit_height(a)
    return a


def eat(st, a, t0, t1, fork=False, item=None):
    """Fork from the plate to the mouth. item = the real fork of the tray: it is taken, used and put back."""
    r = random.Random(P.seed_of(a.name + "eat"))
    yaw = math.radians(a.yaw0)
    f, lat = V(math.sin(yaw), -math.cos(yaw), 0), V(math.cos(yaw), math.sin(yaw), 0)
    plate = V(a.pos0[0], a.pos0[1], 0.735 + 0.040) + f * 0.315 + lat * 0.070
    dp, dm = M.norm(lat * 0.42 + f * 0.55 - V(0, 0, 0.60)), M.norm(lat * 0.86 - f * 0.38 + V(0, 0, 0.20))
    T = np.arange(st.n) / FPS
    if not hasattr(a, "_mouth"):
        A.Acting.mouth(st, a)
    t, runs = t0 + r.uniform(0.1, 2.2), []
    free = lambda q: not any(x - 2.4 < q < y + 0.5 for x, y in a.busy)
    while t < t1 - 2.6:
        if not free(t):
            t += 0.5
            continue
        d = r.uniform(0.35, 0.75)
        lie = None
        if item is not None and (not runs or t - runs[-1][1] > 4.5):
            lie = np.array(item.location)
            runs.append([t, t])

        def keys(sv, t=t, d=d, lie=lie):
            m = A.Acting.head_pt(st, sv, sv._mouth)
            j = plate + lat * r.uniform(-0.02, 0.02)
            g = 0.265 * sv.s + 0.02                # wrist -> tip of the fork
            K = [(t + 0.45, plate - dp * g + V(0, 0, 0.05)), (t + 0.65, j - dp * g), (t + 0.65 + d, j - dp * (g - 0.005) + f * 0.012), (t + 1.25 + d, m - dm * (g + 0.004)),
                 (t + 1.45 + d, m - dm * (g - 0.004)), (t + 2.05 + d, plate - dp * g + V(0, 0, 0.06))]
            if lie is not None:
                K.insert(0, (t + 0.18, lie + V(0, 0, 0.045) - f * 0.06))
            return M.keypath(K, T, st.n)
        fing = M.keypath([(t + 0.65 + d, dp), (t + 1.2 + d, dm), (t + 1.45 + d, dm), (t + 2.0 + d, dp)], T, st.n)
        a.reach("R", t, t + 2.5 + d, keys, palm=tuple(M.norm(lat * 0.75 - f * 0.25 - V(0, 0, 0.35))), fingers=fing, curl=0.6, fade=(0.4, 0.45))
        a.pose("R", t + 0.05, t + 2.6 + d, "pinch")
        a.lean(t + 0.5 + d, t + 1.9 + d, 10, 0, 0.45)
        if r.random() < 0.7:
            a.look(t + 0.1, tuple(plate))
        a.expr(t + 1.6 + d, t + 3.2 + d, press=0.35)
        if runs:
            runs[-1][1] = t + 2.35 + d
        t += 2.5 + d + r.choice((r.uniform(0.1, 0.8), r.uniform(1.2, 4.0)))
    if item is None and not fork:
        return
    ob = item
    if ob is None:
        ob = food.put("fork", (0, 0, 0), 0, 0.95)
    l0, q0 = np.array(ob.location), np.array(ob.rotation_euler.to_quaternion())

    def fn(ix):
        l, q = A.Acting.in_hand(st, a, "R", "pinch")
        l = l + M.qrot(q, rows(V(0.045, 0, 0), st.n))          # the handle runs back between the fingers
        if item is None:
            return l[ix], q[ix].copy(), np.ones(len(ix), bool)
        w = np.zeros(st.n)
        for x, y in runs:
            w = np.maximum(w, smooth((T - x - 0.12) / 0.14) * smooth((y - T) / 0.25))
        return (l0 * (1 - w[:, None]) + l * w[:, None])[ix], M.nlerp(rows(q0, st.n), q, w)[ix].copy(), np.ones(len(ix), bool)
    st.props.append((ob, fn))


def rest_hands(st, a, t1=1e6):
    """Between other things the hands lie beside the tray or in the lap, never in the plate."""
    r = random.Random(P.seed_of(a.name + "rest"))
    T = np.arange(st.n) / FPS
    for sd in "LR":
        sg = 1 if sd == "L" else -1
        r.random()
        lap = False                                       # under the table the hand would be pushed up through the plate
        lx, ly, ph = r.uniform(0.315, 0.345), r.uniform(0.11, 0.18), r.uniform(0, 6)

        def keys(sv, sg=sg, lap=lap, lx=lx, ly=ly, ph=ph):
            L, F = A.Acting.axes(st, sv)
            p = sv.PG["Pelvis"] + (L * (0.12 * sg) + F * 0.22) * sv.s if lap else sv.PG["Pelvis"] + L * (lx * sg) + F * ly
            p = p + L * (0.008 * np.sin(T * 0.7 + ph))[:, None] + F * (0.010 * np.sin(T * 0.43 + ph * 2))[:, None]
            p[:, 2] = sv.PG["Pelvis"][:, 2] + 0.095 * sv.s if lap else 0.735 + 0.036
            return p
        a.reach(sd, -9.0, t1, keys, palm=V(0, 0, -1), fingers=lambda sv, sg=sg: A.Acting.dirs(st, sv, (-0.45 * sg if lap else -0.06 * sg, 1.0, 0.0)), curl=0.28 + 0.2 * r.random(), fade=(0.1, 0.5),
                elbow=(0.75, -0.55, -0.35), w=0.94)


def neighbours(st, names, t0=-0.5, t1=1e9, seed=""):
    """Pupils at a table look at each other and at their plates."""
    for n in names:
        a = st.actors[n]
        q = random.Random(P.seed_of(n + "lk" + seed))
        yaw = math.radians(a.yaw0)
        plate = tuple(V(a.pos0[0], a.pos0[1], 0.78) + V(math.sin(yaw), -math.cos(yaw), 0) * 0.33)
        t = t0
        while t < min(t1, st.n / FPS):
            a.look(t, q.choice([x for x in names if x != n] + [plate, plate]))
            t += q.uniform(1.6, 4.0)


def item(K, ti, k, what):
    return next((o for o in K.meals.get((ti, k), []) if o.name.startswith(what)), None)


def post(K, ti, side, near):
    """Where the one who collects stands: beside the pupil next to the aisle, or behind, between the two chairs."""
    x, y = K.TABLES[ti]
    e = -1 if x > 0 else 1
    return (x + e * 0.93, y + side * 0.72) if near else (x + e * 0.02, y + side * 1.10)


def kid_hand(K, ti, k):
    """The hand of the pupil that is closer to the aisle (that is where the collector comes from)."""
    x, _ = K.TABLES[ti]
    e = -1 if x > 0 else 1
    return "L" if e * (1 if K.SEATS[k][1] > 0 else -1) > 0 else "R"


def standing_life(st, K, busy_aisle=()):
    """Queue at the counter, groups by the windows and pillars, pupils with trays: people who are on their feet."""
    if LITE:
        return
    out = []
    L = K.L
    for k in range(10):                                   # queue along the rails
        a = st.extra(f"q{k}", (k * 3 + 5) % 16, (-6.2 + k * 0.74 + 0.06 * (k % 3), L - 1.62 - 0.07 * (k % 2)), 84 + 9 * (k % 3), base=("idle_waiting_01", "idle_neutral_06", "gestic_talk_neutral_02",
                     "idle_waiting_02", "idle_look_around_03")[k % 5])
        t = 3.0 + 0.32 * (9 - k)
        while t < st.n / FPS - 2:
            st.go(a, t, (a.at[0] + 0.50, a.at[1]), v=0.7, face=float(82 + 9 * (k % 3)))
            t += 7.6
            if a.at[0] > 6.2:
                break
        out.append(a)
    G = [((11.9, 7.0), 3), ((11.8, 13.6), 2), ((12.0, 21.4), 3), ((4.95, 16.2), 2), ((-4.95, 25.2), 2), ((-11.9, 10.6), 3), ((-12.0, 20.4), 2), ((1.60, 20.6), 3), ((-1.75, 28.9), 3)]
    j = 0
    for (x, y), m in G:
        names = []
        for i in range(m):
            an = i * 2 * math.pi / m + x
            p = (x + 0.46 * math.cos(an), y + 0.46 * math.sin(an))
            a = st.extra(f"g{j}", (j * 7 + 2) % 16, p, M.yaw_of(np.array((x, y)) - np.array(p)), base=("gestic_talk_neutral_01", "gestic_listen_neutral_02", "gestic_talk_excited_01", "gestic_listen_relaxed_01",
                         "idle_neutral_07", "gestic_talk_relaxed_02")[j % 6])
            names.append(a.name)
            j += 1
            out.append(a)
        for n in names:
            q = random.Random(P.seed_of(n))
            t = 0
            while t < st.n / FPS:
                st.actors[n].look(t, q.choice([z for z in names if z != n]))
                t += q.uniform(2, 5)
    return out


def tray_walker(st, name, i, pts, t0, v=1.05, seed=3, **kw):
    if LITE:
        return
    a = st.extra(name, i, pts[0], M.yaw_of(np.subtract(pts[1], pts[0])), **kw)
    st.go(a, t0, *pts[1:], v=v)
    f = M.fwd(np.array(a.yaw0))
    obs = food.meal(Matrix.Translation((pts[0][0] + f[0] * 0.33, pts[0][1] + f[1] * 0.33, 0.98)) @ Matrix.Rotation(math.radians(a.yaw0 + 180), 4, "Z"), seed)
    st.tray_walk(a, -2.0, None, obs, h=0.12, lift=0.05)
    return a


def seating(real, share=0.62, seed=3):
    """Who sits where: {(table, chair)}; real = {table: chairs} of the acting pupils."""
    r = random.Random(seed)
    T = S.Canteen.layout()
    far = {(ti, k) for ti in range(len(T)) if ti not in real for k in range(4) if r.random() < share}
    return {(ti, k) for ti, ks in real.items() for k in ks} | far, far


def fill(st, K, far, n=14, seed=3, **kw):
    """Everybody else in the canteen: a dozen animated pupils shown many times, far from the action."""
    if LITE:
        return
    st.crowds.append(Crowd(st, [K.seat(ti, k) for ti, k in sorted(far)], n=n, seed=seed, **kw))


# ============================================================================ scene 3: three tables

def s3(st):
    cu, ev, s = st.cu, st.ev, st.say
    w = PL.word
    real = {0: (0, 1, 2, 3), 1: (1, 2, 3), 2: (0, 1, 2, 3), 3: (0, 1, 2, 3), 4: (1, 2, 3), 5: (0, 1, 3)}
    taken, far = seating(real)
    st.set = K = S.Canteen(taken)
    st.tables = K.tables
    T = K.TABLES
    kid = lambda ti, k, i, n, d=True, **o: seat_kid(st, K, ti, k, i, n, detail=d, **o)
    kid1, kid2, a0, a1 = kid(0, 2, 0, "kid1"), kid(0, 0, 3, "kid2", head="m11"), kid(0, 3, 2, "t0a"), kid(0, 1, 14, "t0b", head="b6")
    kid3, b1, b2 = kid(1, 3, 4, "kid3"), kid(1, 1, 5, "t1a"), kid(1, 2, 6, "t1b", head="b6")
    kid4, kid5, c1, c2 = kid(2, 3, 8, "kid4", head="m01"), kid(2, 1, 11, "kid5"), kid(2, 2, 9, "t2a"), kid(2, 0, 10, "t2b")
    t0, t1, t2 = ["kid1", "kid2", "t0a", "t0b"], ["kid3", "t1a", "t1b"], ["kid4", "kid5", "t2a", "t2b"]
    front = [kid(3, k, i, f"t3{k}").name for k, i in ((0, 15), (1, 13), (2, 1), (3, 7))]
    side = [kid(4, k, i, f"t4{k}", False).name for k, i in ((1, 12), (2, 8), (3, 9))] + [kid(5, k, i, f"t5{k}", False).name for k, i in ((0, 2), (1, 4), (3, 14))]
    L = st.plan.length
    for g, e in ((t0, 4.5), (t1, 28), (t2, 45), (front, 1.6), (side[:3], 3.0), (side[3:], 60)):
        neighbours(st, g, t1=e)
    fill(st, K, far)
    standing_life(st, K)
    tray_walker(st, "tray1", 15, [(0.75, 27.5), (0.70, 19.5), (4.9, 18.2), (11.0, 18.1)], 1.0, seed=3)
    tray_walker(st, "tray2", 5, [(-7.9, 30.0), (-7.8, 12.0), (-7.85, 3.0)], 6.0, seed=6)
    tray_walker(st, "tray3", 12, [(7.95, 29.6), (7.95, 14.0), (8.0, 2.0)], 20.0, seed=9)
    tray_walker(st, "tray4", 0, [(-0.5, 30.3), (-0.55, 21.5), (-4.4, 20.9), (-7.9, 20.8), (-7.9, 9.0)], 45.0, seed=4)
    tray_walker(st, "tray5", 9, [(7.45, 31.2), (7.5, 9.0), (7.55, 4.6)], 58.0, seed=7)

    # ---- they come in
    bob = st.cast("bob", (-0.10, -1.7), 180, base="idle_neutral_03")
    artem = st.cast("artem", (0.62, -2.9), 180, base="idle_neutral_07")
    karim = st.cast("karim", (-0.62, -2.7), 180, base="idle_waiting_02")
    tw = ev["walk1"]
    x, y = T[0]
    tb = st.go(bob, tw - 0.9, (-0.05, 1.2), (0.75, 5.5), (x - 1.32, y), v=1.32, face=(x, y), clip="walk_cool_01")
    st.go(artem, tw - 0.45, (0.55, 1.2), (0.05, 5.3), (0.45, y + 0.45), post(K, 0, 1, True), v=1.36, face=(x - 0.4, y + 0.5))
    st.go(karim, tw - 0.40, (-0.50, 1.2), (0.60, 4.8), post(K, 0, -1, True), v=1.24, face=(x - 0.4, y - 0.5))
    st.hands(karim, -1, 5.6, "jacket", "jacket")
    st.look_at(front, "bob", 1.7, 0.9)
    st.look_at(side[:3], "bob", 2.0, 1.0)
    st.look_at(t0, "bob", 3.9, 0.9)
    neighbours(st, front, 7.6, seed="b")
    neighbours(st, side[:3], 8.4, seed="b")
    st.hands(bob, tb - 0.2, cu["s3_03"][0] - 0.4, "pocket", "pocket")
    s("s3_01", "kid1", t0, nods=False)
    bob.nod(cu["s3_01"][0] + 0.1, 7)
    s("s3_02", "bob", [], nods=False)
    kid1.expr(cu["s3_02"][0] - 0.8, cu["s3_05"][1] + 6, worry=0.7)
    kid1.look(cu["s3_02"][1] + 0.1, "kid2")
    s("s3_03", "kid1", t0, gesture=0.6, clip="gestic_talk_neutral_01", off=5.0, side="R")
    bob.look(cu["s3_03"][0] + 1.0, "kid2")
    st.hands(bob, cu["s3_03"][1] + 0.6, 200, "pocket", "pocket")
    kid2.look(cu["s3_03"][1] + 0.25, "kid1")
    kid1.look(cu["s3_03"][1] + 0.4, "kid2")
    s("s3_04", "bob", ["kid1"], nods=False)
    kid2.expr(cu["s3_04"][0] - 0.6, cu["s3_05"][1] + 6, worry=0.8)
    kid2.look(cu["s3_04"][1] + 0.2, (T[0][0] - 0.3, T[0][1] - 0.2, 0.76))
    s("s3_05", "kid2", t0, nods=False)
    bob.look(cu["s3_05"][0] + 0.9, "kid1")
    bob.lean(cu["s3_05"][0] - 0.3, cu["s3_05"][1] + 0.5, 6)
    # ---- table 1: four pupils, each pays for himself
    tp = ev["pay1"]
    H = lambda ti, k: kid_hand(K, ti, k)
    q1 = st.collect("kid1", "artem", tp, H(0, 2), "R", "notes", dig=1.05, count=0.8)
    q2 = st.collect("kid2", "karim", tp + 1.1, H(0, 0), "R", "coins", dig=1.15, count=0.95)
    st.go(artem, q1["G"] + 0.75, post(K, 0, 1, False), v=0.75, face="t0a")
    q3 = st.collect("t0a", "artem", tp + 3.45, H(0, 3), "R", "note", dig=0.95, count=0.75)
    st.go(karim, q2["G"] + 0.75, post(K, 0, -1, False), v=0.75, face="t0b")
    q4 = st.collect("t0b", "karim", tp + 4.75, H(0, 1), "R", "mix", dig=0.95, count=0.8)
    bob.look(tp + 0.8, ("kid1", f"{H(0, 2)} Hand"))
    bob.look(tp + 2.6, "kid2")
    bob.look(tp + 5.0, (6.0, 16.0, 1.2))
    bob.look(tp + 7.2, "t0a")
    bob.look(tp + 9.2, "t0b")
    for n, a, b in (("kid1", tp + 4.8, tp + 7), ("kid2", tp + 6.2, tp + 8), ("t0a", tp + 0.4, tp + 3.3), ("t0b", tp + 0.7, tp + 4.6)):
        st.actors[n].look(a, tuple(V(st.actors[n].pos0[0], T[0][1], 0.76)))
    s("s3_06", "bob", ["bob", "karim"], nods=False)
    h0, h1 = s("s3_07", "kid1", t0, nods=False)
    bob.nod(h0 + 0.1, 5)
    # ---- to table 2
    tw = ev["walk2"]
    x, y = T[1]
    st.go(bob, tw, (0.2, y - 1.6), (x + 1.32, y), v=1.18, face=(x, y), clip="walk_cool_01")
    st.go(artem, tw - 0.1, (1.05, 8.9), (-0.4, y + 0.6), post(K, 1, 1, True), v=1.35, face=(x + 0.4, y + 0.5))
    st.go(karim, tw + 0.1, (1.0, 6.4), (-0.6, y - 1.6), post(K, 1, -1, True), v=1.35, face=(x + 0.4, y - 0.5))
    for a in (bob, artem, karim):
        a.look(tw + 0.1, None)
    neighbours(st, t0, tw + 2.2, seed="b")
    st.look_at(t0, "bob", tw - 0.2, 0.3)
    neighbours(st, t0, tw + 2.0, seed="c")
    st.look_at(t1, "bob", tw + 1.0, 1.0)
    s("s3_08", "kid3", t1, nods=False)
    s("s3_09", "bob", [], nods=False)
    kid3.expr(cu["s3_08"][0], cu["s3_12"][0], worry=0.8)
    tp2 = ev["pay2"]
    st.collect("kid3", "artem", tp2, H(1, 3), "R", "note", dig=0.9, count=0.5)
    st.collect("t1a", "karim", tp2 + 0.9, H(1, 1), "R", "coins", dig=0.9, count=0.7)
    st.go(artem, tp2 + 4.0, post(K, 1, 1, False), v=0.75, face="t1b")
    st.collect("t1b", "artem", tp2 + 3.0, H(1, 2), "R", "mix", dig=0.95, count=0.7)
    s("s3_10", "t1b", ["t1b"], nods=False)
    karim.look(cu["s3_10"][1] + 0.2, "t1a")
    bob.look(tp2 + 0.3, "kid3")
    bob.look(tp2 + 2.4, "t1a")
    bob.look(tp2 + 4.4, (-9.0, 18.0, 1.2))
    bob.look(tp2 + 6.2, "t1b")
    s("s3_11", "bob", ["bob"], nods=False)
    s("s3_12", "karim", ["karim", "artem"], nods=False)
    # ---- to table 3; there one of them is hiding his money in the foreground
    tw = ev["walk3"]
    x, y = T[2]
    st.go(bob, tw, (0.0, y - 1.3), (x - 1.32, y), v=1.18, face=(x, y), clip="walk_cool_01")
    st.go(artem, tw + 0.15, (-1.6, 11.2), (0.0, y + 0.3), post(K, 2, 1, True), v=1.40, face=(x - 0.4, y + 0.5))
    st.go(karim, tw + 0.05, (-0.9, 9.0), (0.2, y - 1.6), post(K, 2, -1, True), v=1.36, face=(x - 0.4, y - 0.5))
    for a in (bob, artem, karim):
        a.look(tw + 0.1, None)
    neighbours(st, t1, tw + 2.0, seed="c")
    st.look_at(["kid5", "t2a", "t2b"], "bob", tw + 0.9, 0.9)
    th, tp3a, tp3 = ev["hide"], ev["pay3a"], ev["pay3"]
    # kid4: sees them, pulls the money off the table into his lap, under the table
    kid4.look(th - 0.9, "bob")
    kid4.look(th + 0.1, ("kid4", "R Hand"))
    lap = lambda sg, dz=0.0: (lambda: st.loc(kid4, (0.055 * sg, 0.17, 0.10 + dz)))
    kf = M.fwd(np.array(kid4.yaw0))
    for sg, sd in ((1, "L"), (-1, "R")):
        on = V(kid4.pos0[0], kid4.pos0[1], 0.80) + V(kf[0], kf[1], 0) * 0.27 + V(0.06 * sg, 0, 0)
        edge = V(kid4.pos0[0], kid4.pos0[1], 0.80) + V(kf[0], kf[1], 0) * 0.10 + V(0.10 * sg, 0, 0)
        kid4.reach(sd, th - 1.6, tp3 + 0.10, lambda q, sg=sg, on=on, edge=edge: st.path([(th - 1.0, on), (th + 0.15, on), (th + 0.45, edge), (th + 0.75, lap(sg)()), (th + 1.6, lap(sg, 0.02)()), (th + 2.2, lap(sg)())]),
                   palm=lambda q, sg=sg: st.path([(th + 0.3, V(0, 0, -1.0)), (th + 0.8, st.dirs(kid4, (-0.8 * sg, 0, 0.5)))]), fingers=lambda q, sg=sg: st.dirs(kid4, (-0.45 * sg, 0.9, -0.1)), curl=0.55, fade=(0.5, 0.4))
    hid = A.money("hid", 2, random.Random(8))
    st.hold_in(hid, [(th - 1.4, kid4, "R")], tp3 + 0.9, "fan")
    kid4.pose("R", th - 1.7, tp3 + 0.9, "fan")
    kid4.lean(th + 0.1, tp3 + 0.4, 13, 0)
    kid4.busy.append((th - 3.0, tp3 + 9))
    kid4.expr(th - 0.6, L, worry=0.95, wide=0.3)
    for j, d in enumerate((1.5, 2.6, 3.7)):
        kid4.look(th + d, "artem" if j % 2 else "bob")
        kid4.look(th + d + 0.45, ("kid4", "R Hand"))
    q5 = st.collect("t2a", "artem", tp3a, H(2, 2), "R", "note", dig=0.75, count=0.35, think=0.35)
    st.collect("t2b", "karim", tp3a + 0.5, H(2, 0), "R", "coins", dig=0.9, count=0.6)
    # Artem slowly turns his head to the one who hides
    e0, e1 = cu["s3_13"]
    artem.looks = [l for l in artem.looks if l[0] < e0 - 1.35]
    artem.look(e0 - 1.35, "kid4", 0.9)
    artem.expr(e0 - 1.2, cu["s3_16"][0], frown=0.75, squint=0.45)
    s("s3_13", "kid4", ["bob", "t2a", "t2b", "karim", "kid5"], nods=False, look_t=0.0)
    ta = st.go(artem, max(e1 + 0.15, q5["stash"] + 0.1), post(K, 2, 1, False), v=0.62, face="kid4")
    kid4.look(e0 + 0.5, "artem")
    s("s3_14", "artem", [], nods=False)
    artem.lean(ta - 0.4, tp3 + 1.8, 15)
    st.shoulder("artem", "kid4", ta + 0.1, tp3 + 0.9, "L", press=0.004)
    kid4.look(cu["s3_14"][1] + 0.4, ("kid4", "R Hand"))
    b0, b1 = s("s3_15", "kid4", ["kid5", "t2a", "t2b"], nods=False)
    bob.look(e0 + 0.6, "kid4")
    bob.lean(b0 - 0.2, b1 + 0.6, 8)
    kid4.look(b0 + 0.6, "bob")
    kid4.look(b1 + 0.3, ("kid4", "R Hand"))
    # he gives up: brings the hidden money out from under the table himself
    st.collect("kid4", "artem", tp3 + 0.05, "R", "R", "mix", dig=0.55, count=0.55, pocket=(0.06, 0.16, 0.10), twist=-26)
    st.collect("kid5", "karim", tp3 - 0.4, H(2, 1), "R", "note", dig=0.8, count=0.6)
    st.go(karim, tp3 - 0.5, post(K, 2, -1, False), v=0.75, face="kid5")
    s("s3_16", "kid4", t2, nods=False)
    # ---- they turn away; a whisper; Artem hears it, stops, takes his time
    tv = ev["away"]
    st.go(bob, tv + 0.1, (0.35, y + 0.9), (0.05, y + 2.4), v=1.05, clip="walk_cool_01")
    st.go(karim, tv + 0.35, (1.25, y - 1.4), (-0.45, y + 1.2), v=1.15)
    st.go(artem, tv + 0.20, (1.25, y + 1.05), (0.95, y + 0.2), (0.10, y - 0.32), v=1.12, t1=ev["heard"] + 0.05)
    for a in (bob, karim, artem):
        a.look(tv + 0.1, None)
    w0, w1 = s("s3_17", "t2b", [], nods=False)
    kid5.lean(w0 - 0.4, w1 + 0.5, 11, 13)
    c2.lean(w0 - 0.1, w1 + 0.5, 6, -10)
    c2.look(w0 + 0.2, "kid5")
    kid5.busy.append((w0 - 3, L))
    st.look_at(["kid4", "t2a"], "artem", tv + 0.8, 0.3)
    hh = ev["heard"]
    c2.look(hh + 0.55, "artem")
    c2.expr(hh + 0.6, L, worry=0.8, wide=0.4)
    kid5.look(hh + 0.9, (T[2][0] + 0.3, T[2][1] - 0.2, 0.76))
    artem.look(hh + 0.45, "kid5", 0.95)
    artem.expr(hh + 0.4, cu["s3_20"][1] + 0.5, frown=0.8, squint=0.5)
    m0, m1 = cu["s3_18"]
    st.face(artem, hh + 1.05, "kid5")
    bend = (x + 0.02, y - 1.04)
    t_a = st.go(artem, hh + 1.35, (0.95, y - 0.75), (1.55, y - 1.20), bend, v=1.0, face=150.0, clip="walk_slow_01")
    st.go(bob, hh + 0.9, (-0.05, y + 1.75), v=0.6, face="artem")
    st.go(karim, hh + 1.0, (-0.75, y + 0.95), v=0.6, face="artem")
    s("s3_18", "kid5", ["t2b", "kid4", "t2a", "bob", "karim"], nods=False)
    # he bends over the shoulder of the pupil, one hand on the table, the other on the back of the chair
    t_l = t_a - 0.35
    t_u = cu["s3_20"][0] + 0.75
    artem.mocap_at(t_l, t_u, "stare_a", 1.20, bend, 152.0, speed=2.3 / (t_u - t_l), fade=0.75, sc=0.9)
    st.reach_to("artem", "L", t_l + 0.25, t_u + 0.25, V(x - 0.04, y - 0.30, 0.735 + 0.045), palm=V(0, 0, -1), fingers=V(0.25, 1, -0.05), curl=0.1, fade=(0.5, 0.45), elbow=(0.7, -0.2, 0.2))
    st.reach_to("artem", "R", t_l + 0.35, t_u + 0.15, V(x + 0.34, y - 0.80, 0.985), palm=V(0, 0.4, -1), fingers=V(0.3, 1, -0.4), curl=0.5, fade=(0.5, 0.45))
    kid5.look(m0 + 0.35, "artem")
    kid5.look(m1 + 0.5, (x + 0.35, y - 0.15, 0.78))
    kid5.expr(hh + 0.6, L, worry=1.0, wide=0.45)
    kid5.lean(t_l + 0.3, cu["s3_20"][1] + 0.3, 7, -7, 0.6)
    s("s3_19", "artem", [], nods=False, look_t=0.1)
    kid5.look(cu["s3_19"][1] + 0.15, (x + 0.35, y - 0.15, 0.78))
    s("s3_20", "kid5", ["t2b", "kid4"], nods=False)
    artem.look(cu["s3_20"][0] + 0.5, "bob")
    artem.look(cu["s3_20"][1] + 0.1, "kid5")
    st.shoulder("artem", "kid5", cu["s3_20"][0] + 0.75, cu["s3_20"][1] + 1.0, "R", on="L", pats=[cu["s3_20"][0] + 1.35, cu["s3_20"][0] + 1.75])
    # ---- away between the tables
    tw = ev["walk4"]
    st.go(bob, tw + 0.55, (-0.05, y + 3.0), (0.0, 25.6), v=1.02, clip="walk_cool_01")
    st.go(karim, tw + 0.65, (-0.82, y + 2.4), (-0.85, 25.0), v=1.05)
    st.go(artem, cu["s3_20"][1] + 0.55, (1.55, y - 1.25), (0.85, y + 0.3), (0.72, y + 2.6), (0.72, 25.2), v=1.30)
    for a in (bob, karim, artem):
        a.look(tw - 0.2, None)
    s("s3_21", "bob", ["bob"], nods=False)
    karim.reach("R", cu["s3_21"][0] - 0.2, cu["s3_21"][1] + 0.4, lambda q: st.sh(karim, "R") + st.dirs(karim, (-0.25, 0.9, -0.45)) * 0.42, palm=V(0, 0, 1), curl=0.12)
    s("s3_22", "karim", ["bob"], nods=False)
    s("s3_23", (0.0, 40.0, 1.4), ["artem", "karim"], nods=False)
    st.glance(bob, cu["s3_23"][0] + 0.8, "artem", None, 0.9)
    st.look_at(t2, "bob", tw + 0.2)
    st.look_at(side[3:], "bob", tw + 1.0, 1.0)
    neighbours(st, t2, tw + 4.0, seed="d")
    for a in list(st.actors.values()):
        if hasattr(a, "seat"):
            rest_hands(st, a)
            eat(st, a, 0, st.n / FPS, item=item(K, *a.seat, "fork"))
    # ---- cameras
    c = cu
    x, y = T[0]
    st.cam("3A", 0, tp + 4.66, [(0, (4.35, 5.65, 1.05), (0.9, 1.7, 1.20), 25), (2.6, (4.45, 5.75, 1.12), (0.9, 3.0, 1.30), 25), (5.6, (4.40, 6.75, 1.40), (1.6, 6.7, 1.38), 26), (c["s3_02"][0], (4.25, 7.05, 1.46), (1.9, 7.10, 1.28), 27),
                                 (c["s3_04"][0], (4.15, 7.35, 1.46), (2.0, 6.95, 1.22), 29), (c["s3_05"][1], (4.05, 7.25, 1.47), (1.9, 7.15, 1.26), 29), (tp + 1.4, (3.95, 7.05, 1.50), (2.1, 7.45, 1.10), 29),
                                 (tp + 3.4, (3.90, 6.95, 1.50), (2.05, 7.40, 1.08), 31), (tp + 5.0, (3.88, 7.35, 1.50), (2.05, 6.75, 1.08), 31)],
           walk=0.7, fstop=7.0, focus=[(0, (2.6, 4.6, 1.1)), (2.4, "bob"), (tp + 1.0, "bob"), (tp + 2.4, "kid1"), (tp + 4.2, "kid2")])
    x, y = T[1]
    bw = ev["walk2"]
    st.cam("3B", tp + 4.66, tp2 - 0.1, [(tp + 5.0, (0.60, 8.25, 1.52), (2.75, 7.25, 1.12), 28), (tp + 9.55, (0.72, 8.40, 1.54), (2.70, 6.85, 1.10), 29), (tp + 11.4, (0.60, 8.65, 1.56), (2.1, 7.2, 1.40), 28), (h1, (0.45, 8.75, 1.57), (1.8, 7.2, 1.44), 28),
                                       (bw + 1.0, (-0.32, 7.72, 1.56), (0.9, 7.9, 1.42), 26), (bw + 2.3, (-0.42, 7.62, 1.55), (-0.9, 9.2, 1.40), 26), (tp2 - 0.1, (-0.35, 7.80, 1.52), (-2.35, 10.15, 1.20), 27)],
           walk=0.8, fstop=7.0, focus=[(tp + 5.0, "t0a"), (tp + 9.2, "t0b"), (tp + 11.0, "bob"), (tp2 - 1.0, "bob"), (tp2, "kid3")])
    st.cam("3C", tp2 - 0.1, ev["walk3"] + 0.75, [(tp2 - 0.1, (-3.95, 8.80, 1.48), (-2.35, 10.25, 1.10), 28), (tp2 + 4.2, (-3.85, 8.85, 1.48), (-2.45, 10.25, 1.10), 30), (c["s3_11"][0], (-3.75, 8.80, 1.50), (-2.2, 10.2, 1.30), 29), (ev["walk3"] + 0.75, (-3.65, 8.85, 1.52), (-1.4, 10.0, 1.42), 28)],
           shake=1.2, fstop=6.3, focus=[(tp2, "kid3"), (tp2 + 4.5, "t1b"), (c["s3_11"][0], "artem"), (c["s3_12"][0], "bob")])
    x, y = T[2]
    st.cam("3D", ev["walk3"] + 0.75, c["s3_20"][1] + 0.75, [(ev["walk3"] + 0.75, (4.12, 12.35, 1.08), (2.45, 13.20, 0.92), 27), (th + 1.7, (4.12, 12.30, 1.12), (2.1, 13.0, 1.10), 27), (e0 - 1.3, (4.05, 12.25, 1.55), (2.0, 13.15, 1.22), 28), (e1 + 0.6, (3.98, 12.30, 1.56), (2.35, 13.35, 1.26), 30),
                                                         (b0 - 0.4, (4.02, 12.35, 1.56), (2.2, 13.1, 1.26), 29), (b1, (4.05, 12.45, 1.55), (2.1, 12.95, 1.24), 28), (tp3 + 2.5, (3.98, 12.50, 1.55), (2.5, 13.05, 1.02), 30), (c["s3_16"][1] + 0.4, (4.20, 12.75, 1.46), (2.2, 12.55, 1.20), 27),
                                                         (w0, (4.30, 12.85, 1.36), (1.9, 12.25, 1.20), 28), (hh + 0.9, (4.28, 12.88, 1.36), (1.6, 12.30, 1.24), 29), (m0, (4.18, 12.80, 1.36), (2.5, 11.85, 1.22), 30), (m1 + 1.6, (3.95, 12.72, 1.30), (2.75, 11.85, 1.18), 34),
                                                         (c["s3_20"][1] + 0.75, (4.00, 12.75, 1.32), (2.5, 11.85, 1.26), 31)],
           walk=0.6, shake=1.15, fstop=6.3, focus=[(th - 1.0, "kid4"), (th + 1.4, "kid4"), (e0 - 1.4, "artem"), (e1 + 0.3, "artem"), (c["s3_14"][0], "kid4"), (b0, "bob"), (tp3 + 1.0, "kid4"), (w0 - 0.3, "kid5"), (w1 - 0.2, "kid5"), (hh + 0.5, "artem"), (m0, "artem"), (m1 + 0.8, "kid5")])
    st.cam("3E", c["s3_20"][1] + 0.75, L, [(c["s3_20"][1] + 0.75, (0.25, 18.3, 1.52), (0.1, 13.9, 1.38), 27), (c["s3_21"][0], (0.20, 18.6, 1.54), ("bob", (0.10, 0, -0.10)), 28), (L, (0.30, 27.6, 1.56), ("bob", (0.05, 0, -0.10)), 28)],
           walk=1.0, fstop=7.0, focus="bob", shake=1.1)


# ============================================================================ scene 4: the locker

def s4(st):
    st.set = K = S.Corridor()
    cu, ev, s = st.cu, st.ev, st.say
    w = PL.word
    LI = 7                                                # the locker of the story; its hinge is on the -y side
    lc = K.locker_center(LI)
    lx, ly = K.lx, lc.y
    hinge = V(lx, ly - K.LOCKW / 2 + 0.011)
    tk = ev["take"]
    hoodie = st.cast("hoodie", (-0.90, ly + 0.40), 88, base="idle_nervous_01", off=1.0)
    artem = st.cast("artem", (-0.12, ly + 0.95), -45, base="idle_neutral_07")
    karim = st.cast("karim", (-0.18, ly - 0.45), -125, base="idle_waiting_02")
    bob = st.cast("bob", (0.92, ly + 4.9), 0, base="idle_neutral_03")
    hoodie.prio = -1
    # the ones who watch and do nothing
    o1 = st.extra("wall1", 1, (-1.00, ly + 2.35), 25, base="gestic_listen_nervous_01", detail=True, head="b6")
    o2 = st.extra("wall2", 6, (-0.95, ly - 1.75), 150, base="idle_neutral_04", detail=True)
    o3 = st.extra("wall3", 9, (-0.72, ly - 2.35), 160, base="gestic_listen_neutral_01", detail=True)
    al = ["wall1", "wall2", "wall3"]
    crowd = corridor_life(st, [
        ("walk", 2, (0.9, 33.0), (0.95, 22.5), 0.0, 1.15), ("walk", 13, (1.25, 33.8), (1.30, 23.4), 0.1, 1.15),
        ("stand", 4, (0.75, 11.4), -20, "gestic_talk_neutral_02"), ("stand", 0, (1.15, 10.7), 200, "gestic_listen_relaxed_01"),
        ("stand", 3, (1.36, 23.9), -100, "cell_phone_textmessage"), ("stand", 7, (-1.2, 25.3), 60, "gestic_talk_excited_01"),
        ("stand", 8, (-0.45, 25.6), -90, "gestic_listen_excited_01"), ("stand", 11, (1.38, 8.4), -90, "idle_waiting_01"),
        ("stand", 14, (-1.2, 9.2), 60, "gestic_talk_neutral_03"), ("stand", 15, (-0.75, 9.9), -140, "gestic_listen_neutral_02"),
        ("stand", 5, (0.2, 6.9), 10, "gestic_talk_neutral_02"), ("stand", 12, (0.75, 6.2), 190, "idle_neutral_06")])
    # ---- 4A: he does not pay
    for a, q in ((hoodie, "artem"), (artem, "hoodie"), (karim, "hoodie"), (o1, "hoodie"), (o2, "hoodie"), (o3, "hoodie")):
        a.look(0, q)
    hoodie.expr(0, 200, worry=0.25)
    st.hands(hoodie, -1, cu["s4_02"][0] - 0.2, "pocket", "pocket")
    st.hands(karim, -1, cu["s4_03"][0] - 0.4, "jacket", "jacket")
    s("s4_01", "hoodie", ["karim"], gesture=0.7, clip="gestic_talk_excited_01", off=3.0, side="R", nods=False)
    s("s4_02", "artem", ["karim", "artem"], nods=False)
    hoodie.expr(cu["s4_02"][0] - 0.2, cu["s4_03"][0], frown=0.5, press=0.2)
    st.glance(artem, cu["s4_02"][1] + 0.15, "karim", "hoodie", 0.8)
    s("s4_03", (0.9, ly + 6.2, 1.6), ["artem"], nods=False, look_t=0.45)
    karim.twist(cu["s4_03"][0] - 0.5, cu["s4_03"][1] + 0.7, 40)
    tb = ev["bob_in"]
    st.look_at(al, "bob", tb + 0.3)
    hoodie.look(tb + 0.5, "bob")
    ts = st.go(bob, tb - 0.75, (0.70, ly + 2.6), (0.32, ly + 0.55), v=1.40, t1=cu["s4_04"][0] - 0.15, face="hoodie", clip="walk_cool_01")
    st.go(artem, tb + 1.0, (-0.52, ly + 1.35), v=0.7, face="hoodie")
    st.go(karim, tb + 1.2, (-0.10, ly - 0.62), v=0.6, face="hoodie")
    karim.look(tb + 1.8, "hoodie")
    st.hands(bob, ts - 0.4, cu["s4_11"][0] - 0.6, "pocket", "pocket")
    st.hands(artem, tb + 2.2, cu["s4_10"][0] - 0.5, "cross_top", "cross_bot")
    st.hands(karim, tb + 2.0, tk - 0.2, "jacket", "jacket")
    s("s4_04", "hoodie", ["karim"], nods=False)
    st.face(hoodie, tb + 1.6, "bob")
    s("s4_05", (0.2, ly + 1.8, 0.5), [], nods=False, look_t=0.5)
    hoodie.look(cu["s4_05"][1] + 0.4, "bob")
    s("s4_06", "hoodie", ["karim", "artem"], nods=False)
    st.glance(bob, cu["s4_06"][0] + 1.0, (0.2, ly - 5.0, 1.4), "hoodie", 0.9)
    bob.lean(cu["s4_06"][0] + 2.0, cu["s4_07"][1] + 0.4, 7)
    s("s4_07", "bob", [], nods=False)
    s("s4_08", "hoodie", [], nods=False)
    s("s4_09", "bob", [], nods=False)
    hoodie.expr(cu["s4_09"][0] - 0.3, cu["s4_13"][1], frown=0.6)
    # Artem loses patience, Bob stops him with one arm without looking
    t0, t1 = s("s4_10", "hoodie", ["hoodie"], nods=False)
    st.go(artem, t0 - 0.35, (-0.36, ly + 1.02), v=1.2, face="hoodie")
    artem.lean(t0 - 0.1, t1 + 0.4, 10)
    artem.expr(t0 - 0.2, t1 + 1.0, frown=0.95, sneer=0.45)
    st.reach_to("artem", "R", t0 - 0.05, t1 + 0.35, lambda: st.sh(artem, "R") + M.norm(hoodie.PG["Spine2"] - st.sh(artem, "R")) * 0.42 + UPZ_ * (0.04 * np.sin(12 * (st.t - t0)))[:, None], palm=V(0, 0, 1), curl=0.2)
    hoodie.lean(t0 + 0.1, t1 + 0.9, -7)
    s("s4_11", "hoodie", ["artem"], nods=False)
    q0, q1 = cu["s4_11"]
    st.shoulder("bob", "artem", q0 - 0.40, q1 + 1.0, "R")
    artem.jolt(q0 + 0.08, -4, 0, 0, 0.6)
    st.go(artem, q1 + 0.35, (-0.42, ly + 1.35), v=0.7, face="hoodie", clip="walk_slow_01")
    # the outburst: the corridor goes quiet
    r0, r1 = s("s4_12", "bob", ["karim", "artem"], gesture=0.9, clip="gestic_talk_excited_01", off=14.0, nods=False)
    st.go(hoodie, r0 - 0.15, (-0.66, ly + 0.42), v=0.8, face="bob")
    hoodie.lean(r0 + 0.1, r1 + 0.6, 9)
    hoodie.expr(r0 - 0.1, r1 + 1.0, frown=0.95, wide=0.45)
    for k, a in enumerate(crowd):
        a.look(r0 + 0.35 + a.r.uniform(0, 0.8), "hoodie")
        if k in (2, 3, 7, 8, 9, 10, 11):
            st.face(a, r0 + 0.6 + a.r.uniform(0, 0.9), "hoodie")
    hu = ev["hush"]
    hoodie.look(hu + 0.6, "karim")
    hoodie.look(hu + 1.3, "bob")
    hoodie.expr(hu + 0.7, 200, worry=0.8, wide=0.3)
    # Bob waits, looks him up and down, turns his back and only then speaks
    n0, n1 = cu["s4_13"]
    bob.look(hu + 0.4, ("hoodie", "Pelvis"))
    bob.look(hu + 1.0, "hoodie")
    s("s4_13", (0.6, ly + 9.0, 1.5), ["karim", "artem"], nods=False, look_t=0.75)
    front = (0.36, ly + 2.95)
    tf = st.go(bob, n0 - 0.65, (0.42, ly + 1.4), front, v=0.72, face=172.0, clip="walk_slow_01")
    bob.look(tf - 0.4, (1.7, ly + 5.4, 1.75))

    # ---- 4B: in front Bob lights a cigarette with his back to it, behind him they put the boy into the locker
    fl = st.smoke("bob", tk + 0.9, cu["s4_15"][0] - 0.3, "R", drags=[tk + 7.4, tk + 12.6], drop=1e6)
    bob.look(fl + 1.8, (1.75, ly + 6.0, 2.0))
    bob.look(tk + 6.4, (1.0, ly + 9.0, 1.5))
    bob.look(tk + 9.6, (1.75, ly + 5.6, 1.9))
    bob.look(tk + 13.8, (0.8, ly + 9.0, 1.4))
    bob.expr(tk + 6, tk + 17, squint=0.25)
    # 1. Karim takes him by the arm and drags him along the lockers; he pulls back (a real pair of people, CMU 18/19)
    d1 = 3.1
    th = 90.0 - 90.0
    off = 0.95
    ga = ("elbow_a2", "elbow_b2")
    cb = M.clip(ga[1])[1][int(off * 24), :2]
    ca = M.clip(ga[0])[1][int(off * 24), :2]
    H0 = np.array([-0.60, ly + 0.50])
    sc = 0.86
    tr = H0 - cb * sc
    st.go(karim, tk - 0.35, tuple(ca * sc + tr), v=1.0, t1=tk + 0.45, face="hoodie")
    hoodie.mocap(tk + 0.35, tk + 0.35 + 2.45, ga[1], off, 0.0, tr, 1.0, 0.45, sc)
    karim.mocap(tk + 0.35, tk + 0.35 + 2.45, ga[0], off, 0.0, tr, 1.0, 0.45, sc)
    e1 = tk + 2.80
    hoodie.at, karim.at = np.array(M.clip(ga[1])[1][int((off + 2.45) * 24), :2] * sc + tr), np.array(M.clip(ga[0])[1][int((off + 2.45) * 24), :2] * sc + tr)
    st.grab("karim", "R", "hoodie", tk + 0.25, tk + 2.3, "Forearm", "R", 0.15)
    st.grab("karim", "L", "hoodie", tk + 0.60, tk + 1.75, "Forearm", "R", 0.05)
    hoodie.look(tk + 0.1, "karim")
    hoodie.look(tk + 1.6, "artem")
    hoodie.look(tk + 2.4, "karim")
    hoodie.expr(tk, 200, worry=1.0, wide=0.6, frown=0.4)
    # 2. meanwhile Artem opens the locker behind him
    oa = lambda t: 104 * smooth((t - tk - 1.95) / 0.75) - 96 * smooth((t - tk - 9.95) / 0.42) + 26 * bump(t, tk + 10.32, tk + 11.0) - 8 * smooth((t - tk - 11.0) / 0.32) + \
        1.3 * sum(np.exp(-9 * np.clip(t - q, 0, 9)) * np.sin(38 * np.clip(t - q, 0, 9)) for q in st.knocks)
    st.knocks = [tk + 12.0, tk + 12.35, tk + 13.6, cu["s4_16"][1] + 0.5, ev["off"] + 2.6, ev["off"] + 2.95, ev["off"] + 4.4, ev["off"] + 4.75, ev["off"] + 5.05]
    K.swing_door(LI, oa, st.plan.length)
    W_ = K.LOCKW - 0.022

    def hdl(u=0.86, z=1.04, out=0.04):
        a = np.radians(oa(st.t))
        return np.stack([hinge[0] + np.sin(a) * W_ * u + np.cos(a) * out, hinge[1] + np.cos(a) * W_ * u - np.sin(a) * out, 0 * a + z], 1)
    st.go(artem, tk + 0.35, (-0.72, ly + 1.10), (-0.76, ly + 0.58), v=1.0, t1=tk + 1.65, face=-52.0)
    artem.look(tk + 0.5, (lx, ly, 1.1))
    artem.look(tk + 2.6, "hoodie")
    st.reach_to("artem", "R", tk + 1.35, tk + 2.52, lambda: hdl() + V(0.05, 0.05, 0), palm=V(-1, -0.2, 0), fingers=V(-0.6, -0.8, 0.1), curl=0.6, fade=(0.4, 0.22))
    # 3. both push him backwards into it, he holds on to the edges
    X = [(e1, -0.66), (tk + 3.7, -0.80), (tk + 4.15, -0.70), (tk + 4.7, -0.90), (tk + 5.15, -0.80), (tk + 5.75, -1.02), (tk + 6.1, -0.95), (tk + 6.75, -1.13), (tk + 7.6, -1.09), (tk + 8.3, -1.14), (tk + 9.2, -1.10), (tk + 9.75, -1.20), (tk + 10.25, lc.x + 0.05), (tk + 20, lc.x + 0.05)]
    st.track_root(hoodie, e1, [(t, (x_, ly + (0.10 if t < tk + 3.4 else 0.0))) for t, x_ in X], face=90.0)
    st.track_root(karim, e1 - 0.05, [(e1, tuple(karim.at)), (tk + 3.6, (-0.18, ly - 0.40)), (tk + 4.15, (-0.10, ly - 0.36)), (tk + 4.7, (-0.30, ly - 0.32)), (tk + 5.15, (-0.21, ly - 0.32)), (tk + 5.75, (-0.40, ly - 0.30)), (tk + 6.75, (-0.56, ly - 0.30)),
                                       (tk + 9.6, (-0.56, ly - 0.30))], face="hoodie")
    st.track_root(artem, tk + 2.9, [(tk + 2.9, (-0.86, ly + 0.66)), (tk + 3.6, (-0.36, ly + 0.52)), (tk + 4.15, (-0.30, ly + 0.50)), (tk + 4.7, (-0.44, ly + 0.46)), (tk + 5.75, (-0.52, ly + 0.42)), (tk + 6.75, (-0.60, ly + 0.40)), (tk + 9.3, (-0.60, ly + 0.40))], face="hoodie")
    for a, sg in ((karim, 1), (artem, -1)):
        a.lean(tk + 3.3, tk + 6.9, 17, 3 * sg, 0.45)
        for q in (3.55, 4.55, 5.6, 6.55):
            a.jolt(tk + q, 5, 0, 3 * sg, 0.5)
    for q, p_, tw_ in ((3.6, -7, 10), (4.15, 8, -12), (4.6, -8, 8), (5.15, 9, 10), (5.65, -8, -10), (6.15, 5, 8), (6.7, -6, -6)):
        hoodie.jolt(tk + q, p_, 3, tw_, 0.55)
    hoodie.play(tk + 2.9, tk + 6.6, "elbow_b1", 1.4, mask={"Spine", "Spine1", "Spine2", "Neck"}, w=0.55, speed=0.9)
    st.push("karim", "R", "hoodie", tk + 3.25, tk + 6.9, off=(-0.12, 0.13, 0.02))
    st.push("artem", "L", "hoodie", tk + 3.25, tk + 5.2, off=(0.13, 0.13, 0.03))
    st.grab("karim", "L", "hoodie", tk + 3.0, tk + 5.6, "UpperArm", "R", 0.75)
    # his hands on the edges of the locker; Artem tears one of them off
    y0, y1 = ly - K.LOCKW / 2, ly + K.LOCKW / 2
    for sd, yy, t_off in (("L", y1 + 0.03, 5.55), ("R", y0 - 0.02, 6.35)):
        st.reach_to("hoodie", sd, tk + 3.15, tk + t_off, V(lx + 0.10, yy + (0.05 if sd == "L" else -0.05), 1.30 if sd == "L" else 1.18), palm=V(-1, 0, 0.1), fingers=V(-0.55, 0.6 if sd == "R" else -0.6, 0.7), curl=0.5,
                    fade=(0.35, 0.18), elbow=(0.9, -0.1, -0.35))
    st.grab("artem", "R", "hoodie", tk + 4.95, tk + 9.4, "Forearm", "L", 0.55)
    hoodie.look(tk + 3.4, "artem")
    hoodie.look(tk + 4.6, "karim")
    hoodie.look(tk + 6.6, "karim")
    hoodie.look(tk + 7.5, ("artem", "L Hand"))
    for q in (4.0, 5.05, 6.0):                             # he kicks and braces: short steps in place
        hoodie.zoff.append((tk + q, tk + q + 0.35, 0.03, 0.12))
    # 4. inside: Karim pins him with the forearm, Artem goes through his pocket and takes the wallet
    st.reach_to("karim", "R", tk + 6.8, tk + 9.75, lambda: hoodie.PG["Spine2"] + V(0.17, 0.12, -0.02), palm=V(-1, 0.1, 0), fingers=V(-0.15, 1, 0.1), curl=0.6, fade=(0.3, 0.3), elbow=(0.6, 0.0, -0.8))
    st.reach_to("karim", "L", tk + 6.3, tk + 9.75, lambda: hdl(1.0, 1.18, 0.0), palm=V(0.2, 1, 0), fingers=V(-0.8, 0.1, 0.6), curl=0.55, fade=(0.35, 0.3), elbow=(0.6, -0.6, -0.5))
    karim.lean(tk + 6.7, tk + 9.6, 13, 0, 0.4)
    artem.lean(tk + 6.9, tk + 9.2, 15, 0, 0.4)
    pk = lambda dz=0.0, o=0.0: st.loc(hoodie, (0.07, 0.165 + o, 0.10 + dz))
    dig = lambda: pk() + UPZ_ * (0.018 * np.sin(2 * np.pi * 2.1 * st.t))[:, None]
    show = lambda: st.sh(artem, "L") + st.dirs(artem, (-0.30, 1, -0.50)) * 0.36
    st.reach_to("artem", "L", tk + 6.95, tk + 13.0, lambda: st.path([(tk + 7.3, pk(0.05, 0.07)), (tk + 7.6, dig()), (tk + 8.55, dig()), (tk + 8.85, pk(0.06, 0.12)), (tk + 9.35, show()),
                                                                    (tk + 10.1, show()), (tk + 10.6, st.loc(artem, (0.27, 0.06, 0.18))), (tk + 11.0, st.loc(artem, (0.185, 0.07, 0.05))), (tk + 11.3, st.loc(artem, (0.185, 0.07, 0.05)))]),
                palm=lambda q: st.path([(tk + 7.3, V(-1, 0.1, 0.3)), (tk + 8.8, V(-1, 0.1, 0.3)), (tk + 9.3, st.dirs(artem, (-0.8, -0.5, -0.3))), (tk + 10.2, st.dirs(artem, (-0.8, -0.5, -0.3))), (tk + 10.7, st.dirs(artem, (-1, 0, 0)))]),
                fingers=lambda q: st.path([(tk + 7.3, V(-0.35, 0.05, -1.0)), (tk + 8.7, V(-0.35, 0.05, -1.0)), (tk + 9.3, st.dirs(artem, (-0.5, 0.9, 0.25))), (tk + 10.2, st.dirs(artem, (-0.5, 0.9, 0.25))), (tk + 10.7, st.dirs(artem, (-0.1, 0.35, -1)))]), curl=0.45, fade=(0.35, 0.4))
    wal = A.wallet("wallet")
    st.hold_in(wal, [(tk + 8.60, artem, "L")], tk + 10.95, "wallet")
    artem.pose("L", tk + 8.35, tk + 11.2, "wallet")
    st.acts += [("dig", tk + 7.5, "hoodie", 1.0), ("wallet", tk + 8.7, "artem", 1)]
    st.reach_to("hoodie", "R", tk + 7.55, tk + 8.95, lambda: artem.P["L Hand"] + V(0.02, -0.07, 0.03), palm=V(0, 1, 0), fingers=V(0.6, 0.5, -0.3), curl=0.7, fade=(0.3, 0.3))
    for q, p_, tw_ in ((7.0, 5, 9), (7.65, -4, -10), (8.2, 6, 8), (8.75, -5, 6), (9.3, 5, -8)):
        hoodie.jolt(tk + q, p_, 2, tw_, 0.5)
        karim.jolt(tk + q + 0.05, -2, 0, tw_ * -0.3, 0.4)
    artem.look(tk + 7.1, ("artem", "L Hand"))
    artem.look(tk + 9.9, "karim")
    hoodie.look(tk + 9.0, "artem")
    # 5. Karim slams the door with his shoulder; it bounces off the boy once
    st.track_root(karim, tk + 9.6, [(tk + 9.6, (-0.56, ly - 0.30)), (tk + 9.95, (-0.36, ly - 0.52)), (tk + 10.40, (-0.72, ly - 0.02)), (tk + 10.68, (-0.60, ly - 0.03)), (tk + 11.02, (-0.86, ly + 0.0)), (tk + 11.75, (-0.84, ly - 0.02)), (tk + 12.7, (-0.80, ly - 0.36)), (tk + 14.6, (-0.80, ly - 0.36))], face=None, yaws=[(tk + 9.6, -88), (tk + 12.0, -88), (tk + 12.6, -68)])
    st.track_root(artem, tk + 9.3, [(tk + 9.3, (-0.60, ly + 0.40)), (tk + 10.0, (-0.62, ly + 0.95)), (tk + 11.2, (-0.68, ly + 1.02))], face=-75.0)
    for sd, u, z in (("R", 0.55, 1.22), ("L", 0.80, 1.05)):
        st.reach_to("karim", sd, tk + 9.75, tk + (14.7 if sd == "R" else 13.6), lambda u=u, z=z: hdl(u, z, 0.05), palm=V(-1, 0, 0), fingers=V(-0.25, 0.1, 1.0), curl=0.06, fade=(0.3, 0.35))
    karim.lean(tk + 10.05, tk + 14.4, 15, 0, 0.3)
    for q in (10.4, 11.05, 12.05, 12.4, 13.65):
        karim.jolt(tk + q, -3.5 if q > 11.5 else 5, 0, 0, 0.4)
    st.reach_to("hoodie", "R", tk + 10.05, tk + 11.05, lambda: hdl(1.02, 1.30, -0.02), palm=V(1, 0, 0), fingers=V(0.3, 0.9, 0.2), curl=0.1, fade=(0.2, 0.2))
    st.acts += [("slam1", tk + 10.36, "karim", 1), ("slam2", tk + 11.30, "karim", 1)] + [("knock", q, "hoodie", 1) for q in st.knocks]
    hoodie.gone = tk + 11.42
    # 6. Artem brings the plank that stood by the lockers and wedges the door
    PL0, PL1 = V(lx + 0.10, ly + 1.33, 0.02), V(lx + 0.03, ly + 1.38, 1.30)          # how it leans at first: foot, head
    WD0, WD1 = V(-0.42, ly + 0.20, 0.012), V(lx + 0.025, ly + 0.15, 1.0)              # wedged: foot on the floor, head under the handle
    st.track_root(artem, tk + 11.2, [(tk + 11.2, (-0.68, ly + 1.02)), (tk + 11.9, (-0.78, ly + 1.10)), (tk + 12.4, (-0.78, ly + 1.10)), (tk + 13.35, (-0.52, ly + 0.66)), (tk + 15.4, (-0.50, ly + 0.66))], face=None, yaws=[(tk + 11.2, -100), (tk + 12.4, -95), (tk + 13.4, -30), (tk + 15.4, -30)])
    T = st.t

    def plank():
        w1, w2 = smooth((T - tk - 12.25) / 0.45)[:, None], smooth((T - tk - 13.05) / 0.70)[:, None]
        mid0, mid1 = V(-0.80, ly + 0.72, 0.52), V(-0.92, ly + 0.55, 1.52)
        a = PL0 * (1 - w1) + mid0 * w1
        b = PL1 * (1 - w1) + mid1 * w1
        a, b = a * (1 - w2) + WD0 * w2, b * (1 - w2) + WD1 * w2
        kick = smooth((T - tk - 14.25) / 0.10)[:, None] - 1
        return a - V(0.07, 0, 0) * kick, b + V(0, 0, -0.03) * kick * -1

    def plankfn(ix):
        a, b = plank()
        d = M.norm(b - a)
        return a[ix], M.m2q(M.frame3(d, rows(V(0.05, 1, 0), st.n)))[ix].copy(), np.ones(len(ix), bool)
    pb = S.Batch("plank")
    pb.box(0.0, 1.29, -0.045, 0.045, -0.0125, 0.0125, S.surf("plankwood", "Wood026", (0.66, 0.50, 0.33), 1.6, rough=0.75, bump=0.6, dirt=0.35))
    st.props.append((pb.done(bevel=0.003), plankfn))
    for sd, u in (("R", 0.90), ("L", 0.66)):
        def hold(u=u):
            a, b = plank()
            return a * (1 - u) + b * u + M.norm(st.sh(artem, "R") - a * (1 - u) - b * u) * 0.075
        st.reach_to("artem", sd, tk + 11.75, tk + (14.65 if sd == "R" else 14.0), hold, palm=lambda q: M.norm(plank()[0] * 0.5 + plank()[1] * 0.5 - st.sh(artem, "R")), curl=0.72, fade=(0.4, 0.35))
    artem.look(tk + 11.3, (lx, ly + 1.35, 1.0))
    artem.look(tk + 12.8, (lx, ly, 1.0))
    artem.lean(tk + 12.9, tk + 14.6, 24, 0, 0.4)
    artem.zoff.append((tk + 12.9, tk + 14.6, -0.13, 0.4))
    artem.jolt(tk + 14.27, 5, 0, 4, 0.5)
    st.acts += [("plank", tk + 12.3, "artem", 1), ("wedge", tk + 13.72, "artem", 1), ("kick", tk + 14.27, "artem", 1)]
    st.go(karim, tk + 14.75, (-0.30, ly - 0.25), v=0.8, face=-80.0)
    karim.look(tk + 14.9, (lx, ly, 1.2))
    # the watchers
    for n in al:
        a = st.actors[n]
        a.looks = [l for l in a.looks if l[0] < r0]
        a.look(r0 + 0.3, "hoodie")
        a.expr(tk + 0.5, 200, worry=0.85, wide=0.35)
        a.look(tk + 6.5, "bob")
        a.look(tk + 8.2, "hoodie")
        a.look(tk + 12.0, (lx, ly, 1.2))
    st.go(o1, tk + 0.7, (-1.02, ly + 3.05), v=0.7, face=-10.0, clip="walk_slow_01")
    st.go(o2, tk + 0.9, (-0.98, ly - 2.25), v=0.6, face=170.0, clip="walk_slow_01")
    st.go(o3, tk + 1.0, (-0.55, ly - 2.75), v=0.6, face=172.0, clip="walk_slow_01")
    # ---- 4C: "Всё." Bob does not turn round
    g0 = cu["s4_14"][0]
    st.go(karim, tk + 15.6, (-0.20, ly + 1.0), (-0.28, ly + 2.35), v=1.05, face="bob")
    st.go(artem, tk + 15.7, (0.75, ly + 1.25), (1.02, ly + 2.45), v=1.05, face="bob")
    s("s4_14", "bob", [], nods=False)
    s("s4_15", (1.0, ly + 9.0, 1.5), ["karim", "artem"], nods=False)
    s("s4_16", "bob", ["artem"], nods=False)
    ew = ev["wallet"]
    # the wallet over the shoulder: Bob only holds out his hand
    wal2 = A.wallet("wallet2")
    st.hold_in(wal2, [(ew - 0.55, artem, "L"), (ew + 0.62, bob, "R", 0.070)], ew + 2.15, "wallet")
    artem.pose("L", ew - 0.8, ew + 0.80, "wallet")
    bob.pose("R", ew - 0.2, ew + 0.6, "open", 0.3)
    bob.pose("R", ew + 0.45, ew + 2.4, "wallet", 0.2)
    mt = lambda: st.sh(bob, "R") + st.dirs(bob, (-0.75, 0.35, -0.55)) * 0.44
    st.reach_to("artem", "L", ew - 1.0, ew + 1.1, lambda: st.path([(ew - 0.6, st.loc(artem, (0.185, 0.08, 0.06))), (ew - 0.25, st.loc(artem, (0.26, 0.15, 0.22))), (ew + 0.45, mt() + M.norm(st.sh(artem, "L") - mt()) * 0.13 + UPZ_ * 0.03), (ew + 0.75, mt() + M.norm(st.sh(artem, "L") - mt()) * 0.15 + UPZ_ * 0.05)]),
                palm=V(0, 0, -1), curl=0.45, fade=(0.35, 0.4))
    st.reach_to("bob", "R", ew - 0.45, ew + 2.4, lambda: st.path([(ew + 0.1, mt()), (ew + 0.8, mt()), (ew + 1.45, st.sh(bob, "R") + st.dirs(bob, (0.35, 1, -0.7)) * 0.36), (ew + 2.1, st.loc(bob, (-0.185, 0.07, 0.06)))]),
                palm=lambda q: st.path([(ew + 0.9, V(0, 0, 1.0)), (ew + 1.5, st.dirs(bob, (0.3, -0.4, 1))), (ew + 1.8, st.dirs(bob, (1, 0, 0)))]),
                fingers=lambda q: st.path([(ew + 0.9, st.dirs(bob, (-1, 0.3, -0.2))), (ew + 1.5, st.dirs(bob, (0.5, 1, 0))), (ew + 2.0, st.dirs(bob, (0, 0.35, -1)))]), curl=0.12, fade=(0.45, 0.4))
    bob.look(ew + 1.2, ("bob", "R Hand"))
    bob.look(ew + 1.9, "karim")
    s("s4_17", "bob", ["bob", "karim"], nods=False)
    artem.expr(cu["s4_17"][0] - 0.3, 200, smirk=0.6)
    # they leave past the camera; the plank stays, somebody knocks from inside
    of = ev["off"]
    st.go(bob, of, (0.30, ly + 5.0), (0.2, ly + 12.0), v=1.2, clip="walk_cool_01")
    st.go(karim, of + 0.2, (-0.12, ly + 5.0), (-0.45, ly + 11.8), v=1.22)
    st.go(artem, of + 0.15, (1.05, ly + 5.0), (0.95, ly + 11.8), v=1.2)
    for a in (bob, karim, artem):
        a.look(of + 0.2, None)
    st.go(o1, of + 4.3, (-0.80, ly + 5.0), (-0.60, ly + 9.0), v=1.0, clip="walk_slow_01")
    o1.look(of + 1.5, (0.3, ly + 9.0, 1.5))
    o1.look(of + 3.0, (lx, ly, 1.1))
    st.go(o2, of + 3.6, (-0.62, ly - 1.35), v=0.55, face=170.0, clip="walk_slow_01")
    # ---- cameras
    c, L = cu, st.plan.length
    a2 = tb + 2.05
    st.cam("4A", 0, a2, [(0, (-0.42, ly + 3.55, 1.50), (-0.58, ly + 0.40, 1.42), 28), (c["s4_02"][1], (-0.30, ly + 3.10, 1.52), (-0.62, ly + 0.35, 1.44), 31), (tb + 0.5, (-0.24, ly + 3.02, 1.54), (-0.42, ly + 0.4, 1.44), 30),
                         (a2, (0.02, ly + 2.75, 1.55), (-0.28, ly + 0.45, 1.46), 28)], walk=0.8, fstop=5.6, shake=1.1, focus=[(0, "hoodie"), (tb + 1.3, "bob")])
    st.cam("4A2", a2, c["s4_06"][1] + 0.3, [(a2, (1.24, ly - 0.42, 1.55), (-0.30, ly + 0.50, 1.46), 27), (c["s4_04"][0] + 0.4, (1.18, ly - 0.55, 1.55), (-0.35, ly + 0.45, 1.46), 28), (c["s4_05"][1] + 0.4, (0.98, ly - 0.75, 1.55), ("hoodie", (0.25, 0.05, -0.06)), 31),
                                         (c["s4_06"][1] + 0.3, (0.62, ly - 0.98, 1.55), (-0.18, ly + 0.55, 1.50), 30)], walk=0.8, fstop=5.6, shake=1.1,
           focus=[(a2, "bob"), (c["s4_05"][0], "hoodie"), (c["s4_06"][0], "bob")])
    st.cam("4B", c["s4_06"][1] + 0.3, n0 - 0.75, [(c["s4_06"][1] + 0.3, (-0.15, ly + 1.62, 1.52), ("hoodie", (0.15, 0, -0.05)), 31), (c["s4_08"][0], (-0.05, ly + 1.68, 1.53), (-0.30, ly + 0.35, 1.50), 28), (c["s4_09"][1], (0.75, ly + 1.95, 1.54), (-0.35, ly + 0.45, 1.48), 27), (r0, (1.05, ly + 1.55, 1.54), ("hoodie", (0.22, 0.05, -0.05)), 30),
                                                 (r1 + 0.5, (0.92, ly + 1.45, 1.54), ("hoodie", (0.15, 0.03, -0.04)), 33), (n0 - 0.75, (0.98, ly + 1.95, 1.55), (-0.1, ly + 0.5, 1.50), 28)], walk=0.7, fstop=5.6, shake=1.5, focus=[(c["s4_06"][1], "hoodie"), (n0 - 1.6, "hoodie"), (n0 - 0.9, "bob")])
    b = (0.36, ly + 2.95)
    x1, x2 = tk + 6.41, tk + 10.76                       # both inside a removed piece
    st.cam("4C", n0 - 0.75, x1, [(n0 - 0.75, (0.10, ly + 4.30, 1.52), (0.05, ly + 1.2, 1.46), 26), (tk + 0.4, (-0.16, ly + 4.72, 1.50), (-0.08, ly + 2.4, 1.44), 26), (fl + 1.2, (-0.14, ly + 4.55, 1.52), (0.0, ly + 2.4, 1.46), 27), (x1, (-0.26, ly + 4.25, 1.50), (-0.24, ly + 1.7, 1.40), 29)],
           walk=0.7, fstop=8.0, shake=1.2, focus=[(n0, "bob"), (tk + 4.4, "bob"), (tk + 5.4, "karim")])
    # between the two backs, face to face with him
    st.cam("4D", x1, x2, [(x1, (0.62, ly + 0.30, 1.50), (-1.12, ly + 0.02, 1.34), 27), (tk + 7.6, (0.52, ly + 0.16, 1.46), (-1.10, ly + 0.06, 1.24), 29), (tk + 8.7, (0.48, ly + 0.10, 1.45), (-1.00, ly + 0.10, 1.20), 30), (tk + 9.5, (0.55, ly + 0.14, 1.48), (-0.95, ly + 0.08, 1.32), 28),
                          (x2, (0.78, ly + 0.30, 1.50), (-0.95, ly + 0.0, 1.32), 27)], walk=0.5, fstop=5.6, shake=2.0, focus="hoodie")
    st.cam("4E", x2, L, [(x2, (-0.24, ly + 4.45, 1.48), (-0.32, ly + 1.9, 1.38), 28),
                                (tk + 12.4, (-0.20, ly + 4.40, 1.50), (-0.25, ly + 1.8, 1.42), 27), (tk + 16.5, (-0.12, ly + 4.75, 1.52), (0.10, ly + 2.5, 1.46), 26), (ew + 0.8, (-0.02, ly + 4.62, 1.52), (0.30, ly + 2.6, 1.42), 28), (of, (0.0, ly + 4.75, 1.52), (0.25, ly + 2.6, 1.46), 27),
                                (of + 1.6, (-0.95, ly + 4.95, 1.50), (0.1, ly + 1.5, 1.38), 27), (of + 3.0, (-0.42, ly + 3.85, 1.46), (-0.85, ly + 0.4, 1.10), 29), (L, (-0.12, ly + 2.05, 1.38), (-1.02, ly + 0.05, 0.92), 32)],
           walk=0.7, fstop=7.1, shake=1.2, focus=[(x2, "karim"), (tk + 13.9, "artem"), (tk + 15.2, "bob"), (of + 1.0, "bob"), (of + 2.4, (lx, ly, 1.1))])


UPZ_ = V(0, 0, 1.0)

# ============================================================================ scene 5: the end of the break

def s5(st):
    cu, ev, s = st.cu, st.ev, st.say
    c, L = cu, st.plan.length
    G_ = S.Canteen.layout()
    tA, tB, tC = (G_.index(q) for q in ((2.75, 15.4), (-2.75, 18.15), (2.75, 18.15)))
    real = {0: (0, 2), 1: (1, 2, 3), 2: (0, 1, 3), 3: (0, 1, 2), 5: (0, 1, 2, 3), tA: (0, 1, 3), tB: (1, 2, 3), tC: (0, 2)}
    taken, far = seating(real, seed=5)
    st.set = K = S.Canteen(taken)
    st.tables = K.tables
    T = K.TABLES
    kid = lambda ti, k, i, n=None, d=False, **o: seat_kid(st, K, ti, k, i, n, detail=d, **o)
    bell, tp, tpan = ev["bell"], ev["pay"], ev["pan"]
    c1, c2 = tpan + 1.97, tpan + 3.25                          # inside the removed pieces
    x1, x2 = ev["exit"] + 2.32, ev["exit"] + 4.30
    kid6, kid7 = kid(3, 2, 1, "kid6", True, head="b6"), kid(3, 0, 15, "kid7", True)
    kid(3, 1, 13, "t3x", True)
    P_ = [kid(5, k, i, f"p{k}", True, **o) for k, i, o in ((0, 2, {}), (1, 4, {}), (2, 9, {}), (3, 14, dict(head="m11")))]
    pn = [a.name for a in P_]
    for ti, ks in real.items():
        if ti in (3, 5):
            continue
        names = [kid(ti, k, (ti * 5 + k * 3 + 6) % 16, f"r{ti}_{k}", ti in (2, tA)).name for k in ks]
        neighbours(st, names, t1=bell + 0.6)
    neighbours(st, pn, t1=tpan + 1.2)
    fill(st, K, far, up=bell, off=(x1, 0.80))
    folk = standing_life(st, K) or []
    H = lambda ti, k: kid_hand(K, ti, k)

    # ---- 5A: two of them whisper; behind them in the door those three appear
    bob = st.cast("bob", (-0.15, -3.9), 180, base="idle_neutral_03")
    artem = st.cast("artem", (0.55, -4.9), 180, base="idle_neutral_07")
    karim = st.cast("karim", (-0.80, -4.6), 180, base="idle_waiting_02")
    trio = (bob, artem, karim)
    t0 = tpan - 8.0 / 1.05
    st.go(bob, t0, (-0.12, 1.0), (0.05, 7.2), v=1.05, clip="walk_cool_01")
    st.go(artem, t0 + 0.05, (0.50, 0.2), (0.75, 6.4), v=1.06)
    st.go(karim, t0 + 0.10, (-0.62, 0.4), (-0.72, 6.6), v=1.05)
    st.hands(karim, -1, tpan + 1.4, "jacket", "jacket")
    st.hands(bob, -1, tpan + 4.0, "pocket", "pocket")
    kid6.look(0.0, ("kid7", "Head"))
    kid6.look(0.5, "bob")
    kid7.look(0.0, tuple(V(kid7.pos0[0], kid7.pos0[1] + 0.33, 0.78)))
    s("s5_01", "kid6", ["kid7"], nods=False, look_t=9)
    kid6.looks = [l for l in kid6.looks if l[0] > -1]
    kid6.look(c["s5_01"][0] + 0.9, "kid7")
    kid6.lean(0.7, c["s5_03"][1] - 0.4, 15, 0, 0.6)
    kid7.lean(c["s5_01"][1] - 0.2, c["s5_03"][1] - 0.2, 12, 0, 0.6)
    kid7.twist(c["s5_01"][1] - 0.35, c["s5_02"][0] + 0.15, 30, 0.4)
    kid7.look(c["s5_01"][1] - 0.3, "bob")                    # one glance over the shoulder, and back at once
    s("s5_02", "kid6", ["kid6"], nods=False)
    s("s5_03", "kid7", ["kid7"], nods=False)
    kid6.look(c["s5_03"][0] + 1.7, "bob")
    kid6.look(c["s5_03"][0] + 2.3, "kid7")
    for a, d in ((kid6, 0.0), (kid7, 0.15)):
        a.expr(0.3, 45, worry=0.55)
        a.look(c["s5_03"][1] - 0.25 + d, tuple(V(a.pos0[0], T[3][1] + (0.25 if a is kid6 else -0.25), 0.77)))
        a.look(tpan + 1.5 + d, "bob")
        a.busy.append((0, tpan + 2))
    eat(st, st.actors["t3x"], 0, tpan + 3, item=item(K, 3, 1, "fork"))
    bob.look(tpan - 1.5, "kid7")
    bob.look(tpan - 0.2, None)
    # ---- the camera goes with them (jump cuts), to the table by the pillar
    for a, d, off in ((bob, (0.02, 0.0), 0.0), (artem, (0.72, -0.9), 0.03), (karim, (-0.74, -0.7), 0.05)):
        a.jump(c1, (d[0], 9.2 + d[1]), 180.0)
        a.at, a.yaw_at = np.array((d[0], 9.2 + d[1])), 180.0
        st.go(a, c1 + 0.02 + off, (d[0], 11.4 + d[1]), v=1.10, clip="walk_cool_01" if a is bob else None)
        a.jump(c2, (d[0] - 0.3, 12.9 + d[1]), 178.0)
        a.at, a.yaw_at = np.array((d[0] - 0.3, 12.9 + d[1])), 178.0
    x, y = T[5]
    tb = st.go(bob, c2 + 0.02, (-0.45, 14.2), (x + 1.32, y), v=1.10, face=(x, y), clip="walk_cool_01")
    st.go(artem, c2 + 0.05, (0.15, 14.3), (-0.6, y + 0.9), post(K, 5, 1, True), v=1.30, face=(x + 0.4, y + 0.5))
    st.go(karim, c2 + 0.08, (-0.95, 13.2), post(K, 5, -1, True), v=1.02, face=(x + 0.4, y - 0.5))
    for q in (1, 2, 0):
        neighbours(st, [f"r{q}_{k}" for k in real[q]], c1 - 1.0, c2, seed="z")
    st.look_at(pn, "bob", c2 + 0.5, 0.8)
    for a in P_:
        a.expr(c2, bell + 2, worry=0.5)
    s("s5_04", "p3", ["p1"], nods=False)
    # nobody answers; they already reach for their pockets
    for n, d in (("p1", 0.1), ("p0", 0.3), ("p2", 0.15), ("p3", 0.05)):
        st.actors[n].look(c["s5_04"][1] + d, tuple(V(st.actors[n].pos0[0], y, 0.76)))
    q1 = st.collect("p3", "artem", tp - 0.5, H(5, 3), "R", "notes", dig=0.95, count=0.55)
    q2 = st.collect("p1", "karim", tp + 0.15, H(5, 1), "R", "coins", dig=1.0, count=0.6)
    pa, pk = (x + 0.02, y + 0.99), (x + 0.02, y - 0.99)
    st.go(artem, q1["G"] + 0.75, pa, v=0.80, face=(x - 0.05, y))
    st.go(karim, q2["G"] + 0.75, pk, v=0.80, face=(x - 0.05, y))
    st.lay_money("p2", "artem", tp + 2.25, H(5, 2), "R", (x - 0.03, y + 0.27, 0.737), lean=31)
    st.lay_money("p0", "karim", tp + 3.05, H(5, 0), "R", (x - 0.03, y - 0.27, 0.737), lean=31)
    bob.look(tp + 0.3, "p3")
    bob.look(tp + 2.6, "p1")
    bob.look(tp + 4.4, (4.0, 20.0, 1.3))
    bob.look(tp + 5.9, "p0")
    bob.nod(tp + 6.2, 5)
    st.hands(bob, tb - 0.2, c["s5_07"][0] - 0.3, "pocket", "pocket")
    s("s5_05", "p0", [], nods=False)
    st.shoulder("karim", "p0", c["s5_05"][0] - 0.75, c["s5_05"][1] + 0.75, "L", pats=(c["s5_05"][0] + 0.12, c["s5_05"][0] + 0.50))
    st.go(artem, c["s5_06"][0] - 0.55, (x + 0.75, y + 1.15), v=0.95, face="bob")
    s("s5_06", "bob", ["bob", "karim"], gesture=0.75, clip="gestic_talk_neutral_01", off=5.0)
    bob.look(c["s5_06"][0] + 1.5, "p3")
    artem.expr(c["s5_06"][0], c["s5_06"][1] + 1, smirk=0.6)
    s("s5_07", (3.0, 19.0, 1.4), ["artem", "karim"], nods=False)
    st.go(bob, c["s5_07"][0] - 0.25, (-0.55, y - 0.05), v=0.70, face=0.0, clip="walk_slow_01")
    st.go(karim, c["s5_07"][0] + 0.6, (-0.9, y - 1.0), (0.30, y + 0.30), v=1.15, face=8.0)
    st.go(artem, c["s5_07"][0] + 0.9, (-1.30, y + 0.55), v=0.85, face=-14.0)
    for n in pn:
        st.actors[n].look(c["s5_07"][1], tuple(V(st.actors[n].pos0[0], y, 0.76)))

    # ---- the bell: everybody gets up in his own way, the stream goes round the three
    def leave(ti, k, t, var, south=True, tray=False, lane=1.35, v=1.15, name=None, back=0.24):
        a = st.actors[name or f"r{ti}_{k}"]
        a.looks = [l for l in a.looks if l[0] < t - 0.3]
        t1, at = st.rise(a.name, t, var, ti, k, back=back)
        X, Y = T[ti]
        sg, sd = (1 if X > 0 else -1), K.SEATS[k][1]
        row = Y + sd * 1.64
        out = 1 if K.SEATS[k][0] > 0 else -1               # round the free side of his own chair, never through it
        xs = X + K.SEATS[k][0] + out * 0.58
        if tray:
            st.tray_walk(a, t1 + 0.05, None, [o for o in K.meals[(ti, k)] if not o.name.startswith("napkin")], h=0.16)
            t1 += 0.75
        else:
            a.look(t - 0.1, tuple(V(a.pos0[0], Y, 0.8)))
        a.look(t1, None)
        end = [(sg * lane, row - 2.0), (sg * lane, 6.0), (sg * 0.45, 1.0), (sg * 0.4, -3.0)] if south else [(sg * lane, row + 2.0), (sg * (lane - 0.2), 30.8)]
        way = [(xs, at[1] + sd * 0.12), (sg * (lane + 0.10), at[1] + sd * 0.75)] if out == -sg else [(xs, at[1] + sd * 0.10), (xs - out * 0.05, row - sd * 0.10), (sg * (lane + 0.15), row)]
        te = st.go(a, t1 - 0.15, *way, *end, v=v)
        a.move_from = t1 - 0.1
        st.movers.append(a)
        if south:
            a.gone = te - 0.2
        return a, t1
    rest = lambda n, t: rest_hands(st, st.actors[n], t)
    for ti, ks in real.items():
        for k in ks:
            n = {3: {2: "kid6", 0: "kid7", 1: "t3x"}, 5: {j: f"p{j}" for j in range(4)}}.get(ti, {}).get(k, f"r{ti}_{k}")
            a = st.actors[n]
            rest(n, bell + 40)
            if ti not in (3, 5):
                eat(st, a, 0, bell - 0.5, fork=False, item=None if (ti, k) in ((tB, 3), (5, 2)) else item(K, ti, k, "fork"))
    st.wipe("p0", bell + 0.75, 1.5)
    leave(5, 0, bell + 2.75, 0, name="p0", lane=1.55)
    leave(5, 2, bell + 1.5, 2, south=False, tray=True, name="p2", v=1.05, back=0.12)
    leave(5, 3, bell + 4.3, 4, name="p3", lane=1.65)
    gl = item(K, 5, 1, "glass") or item(K, 5, 1, "compote") or item(K, 5, 1, "tea")
    if gl is not None:
        st.drink("p1", bell + 1.0, gl)
    P_[1].look(bell + 4.0, "bob")
    P_[1].look(bell + 5.0, tuple(V(x + 0.4, y, 0.76)))
    leave(2, 0, bell + 0.7, 1, lane=1.30, v=1.3)
    leave(2, 1, bell + 2.3, 5, lane=1.60)
    leave(tA, 0, bell + 0.95, 3, lane=1.45, v=1.25)
    leave(tA, 1, bell + 2.9, 2, lane=1.25)
    leave(tB, 2, bell + 3.2, 5, lane=1.75, v=1.25)
    leave(tB, 3, bell + 2.0, 1, south=False, tray=True, lane=1.5, v=1.0, back=0.12)
    st.wipe(f"r{tB}_2", bell + 1.2, 1.4)
    leave(tC, 0, bell + 1.7, 4, lane=1.5, v=1.2)
    leave(tC, 2, bell + 1.1, 2, lane=1.3)
    leave(1, 1, bell + 0.8, 5, lane=1.5)
    leave(1, 2, bell + 1.9, 2, lane=1.6)
    leave(0, 0, bell + 1.2, 4, lane=1.5)
    leave(0, 2, bell + 2.4, 5, lane=1.5)
    r = random.Random(4)
    for a in folk:                                            # those on their feet go as well
        if a.name[0] == "g" and abs(a.pos0[0]) < 6:
            t = bell + r.uniform(0.4, 2.6)
            sg = 1 if a.pos0[0] > 0 else -1
            te = st.go(a, t, (sg * r.uniform(1.2, 1.8), a.pos0[1] - 2.0), (sg * r.uniform(1.2, 1.8), 6.0), (sg * 0.5, 1.0), (sg * 0.45, -3.0), v=r.uniform(1.1, 1.4))
            a.look(t, None)
            a.move_from, a.gone = t, te - 0.2
            st.movers.append(a)
    # the three stand still in the middle of it
    bob.look(c["s5_07"][1] + 0.5, None)
    bob.look(bell + 0.5, f"r{tA}_0")
    bob.look(bell + 1.8, (1.2, 6.0, 1.7))
    st.fix_hat("bob", bell + 1.9)
    bob.look(bell + 4.9, "p0")
    karim.look(bell + 0.7, "r2_0")
    karim.look(bell + 3.0, f"r{tC}_0")
    artem.look(bell + 0.9, "p2")
    artem.look(bell + 4.0, f"r{tB}_2")
    st.hands(artem, bell - 0.6, c["s5_10"][1], "pocket", "pocket")
    st.hands(karim, bell - 0.4, 1e6, "jacket", "jacket")
    s("s5_08", "artem", ["artem", "karim"], nods=False, look_t=0.4)
    bob.look(c["s5_08"][0] + 1.3, "karim")
    s("s5_09", "bob", ["bob", "artem"], nods=False)
    s("s5_10", "karim", ["karim", "artem"], nods=False)
    bob.expr(c["s5_10"][0], L, smirk=0.55)
    karim.expr(c["s5_10"][1], L, smirk=0.4)
    st.hands(bob, bell + 5.6, 1e6, "pocket", "pocket")
    # ---- they go; the last picture is the first one: the same two at the same table
    te = ev["exit"]
    st.go(bob, te, (-0.35, 10.0), v=1.10, clip="walk_cool_01")
    st.go(karim, te + 0.12, (0.45, 10.6), v=1.10)
    st.go(artem, te + 0.18, (-1.15, 10.8), v=1.10)
    for a in trio:
        a.look(te + 0.05, None)
    for a, d in ((bob, (-0.05, 0.0)), (karim, (0.68, 0.75)), (artem, (-0.75, 0.95))):
        a.jump(x1, (d[0], 7.9 + d[1]), 0.0)
        a.at, a.yaw_at = np.array((d[0], 7.9 + d[1])), 0.0
        st.go(a, x1 + 0.01, (d[0], 4.5 + d[1]), v=1.10, clip="walk_cool_01" if a is bob else None)
        a.jump(x2, (d[0], 2.6 + d[1]), 0.0)
        a.at, a.yaw_at = np.array((d[0], 2.6 + d[1])), 0.0
        st.go(a, x2 + 0.01, (d[0] * 0.8, 0.2 + d[1]), (d[0] * 0.8, -3.5 + d[1] * 0.4), v=1.10, clip="walk_cool_01" if a is bob else None)
    for a, d in ((kid6, 0.0), (kid7, 0.1)):
        q = tuple(V(a.pos0[0], T[3][1] + (0.25 if a is kid6 else -0.25), 0.77))
        a.looks = [l for l in a.looks if l[0] < tpan + 4]
        a.look(tpan + 4, q)
        a.look(x2 + 0.35 + d, "bob" if a is kid6 else "kid6")
    kid6.look(x2 + 1.7, "kid7")
    kid7.lean(x2 + 1.2, L + 1, -7, 0, 0.7)
    # ---- cameras
    ring = [((4.25, 6.05, 1.22), (1.62, 3.55, 1.04), 30), ((4.02, 5.86, 1.24), (1.62, 3.55, 1.06), 32)]
    st.cam("5A", 0, c1, [(0, *ring[0]), (tpan - 1.6, *ring[1]), (tpan + 0.2, (3.98, 5.82, 1.28), (1.05, 4.10, 1.22), 31), (c1, (3.90, 5.75, 1.38), (0.15, 6.4, 1.36), 29)], walk=0.5, fstop=4.5, shake=1.1,
           focus=[(0, "kid6"), (c["s5_02"][0] - 0.2, "kid7"), (c["s5_03"][0], "kid6"), (c["s5_03"][1] - 0.4, "kid6"), (tpan + 0.2, "bob")])
    st.cam("5B", c1, c2, [(c1, (0.62, 6.1, 1.60), ("bob", (0.10, 0, -0.12)), 27), (c2, (0.66, 7.6, 1.60), ("bob", (0.05, 0, -0.12)), 27)], walk=1.1, fstop=6.3, focus="bob", shake=1.5)
    st.cam("5C", c2, bell - 0.05, [(c2, (0.75, 11.1, 1.58), ("bob", (0.05, 0, -0.10)), 27), (tb - 0.3, (0.45, 13.0, 1.56), (-1.9, 15.4, 1.22), 27), (tp + 1.4, (0.05, 13.55, 1.52), (-2.10, 15.30, 1.12), 29), (tp + 1.70, (-4.02, 14.10, 1.50), (-2.40, 15.60, 1.05), 28),
                                   (tp + 4.4, (-4.05, 14.25, 1.50), (-2.55, 15.55, 0.98), 29), (tp + 7.6, (-4.02, 14.45, 1.50), (-2.5, 15.25, 1.10), 29), (c["s5_06"][0] + 0.3, (-3.95, 14.55, 1.50), (-1.9, 15.75, 1.30), 28), (c["s5_07"][0] + 0.4, (-3.85, 14.50, 1.52), (-1.5, 15.45, 1.38), 28), (bell - 0.05, (-3.75, 14.45, 1.54), (-0.9, 15.35, 1.42), 28)],
           walk=0.7, fstop=6.3, shake=1.2, focus=[(c2, "bob"), (tp + 1.3, "p3"), (tp + 4.0, "p2"), (tp + 6.0, "p0"), (c["s5_05"][0], "karim"), (c["s5_06"][0], "artem"), (c["s5_07"][0] - 0.1, "bob")])
    st.cam("5D", bell - 0.05, x1, [(bell - 0.05, (0.35, 10.9, 1.50), (-0.35, 15.3, 1.32), 26), (bell + 5.6, (0.10, 11.9, 1.52), (-0.42, 15.3, 1.40), 27), (c["s5_08"][0] + 0.6, (0.02, 12.7, 1.54), (-0.45, 15.3, 1.46), 28), (c["s5_10"][1], (-0.10, 13.1, 1.55), (-0.46, 15.3, 1.48), 30),
                                  (te + 0.6, (0.0, 12.6, 1.54), ("bob", (0.05, 0, -0.10)), 28), (x1, (0.45, 9.6, 1.50), ("bob", (0.10, 0, -0.12)), 27)], walk=0.7, fstop=6.3, shake=1.1, focus="bob")
    st.cam("5E", x1, L, [(x1, *ring[1]), (x2, *ring[1]), (L, (3.82, 5.70, 1.24), (1.62, 3.55, 1.08), 34)], walk=0.4, fstop=4.0, shake=1.0,
           focus=[(x1, "bob"), (x2 + 0.1, "bob"), (x2 + 0.9, "kid7")])


BUILD = {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5}


def build(scene, f0, f1):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 24
    food.reset()
    st = Film(scene)
    BUILD[scene](st)
    st.cams.sort(key=lambda c: c.t0)
    st.solve()
    st.finish(f0, f1)
    return st
