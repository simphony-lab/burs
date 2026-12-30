"""What people do with their hands and with each other: money goes pocket -> fist -> open palm -> other palm -> other pocket,
hats are really taken by the brim, a cigarette is really lit, chairs move with those who stand up. Every contact follows the
thing it touches for as long as it lasts."""
import json
import math
import os
import random

import bpy
import numpy as np

import motion as M
import people as P
import plan as PL
import sets as S

FPS = 24.0
LINES = PL.LINES
ALIGN = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "align.json")))
DUB = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "dub.json")))      # what is really heard
smooth = M.smooth
UPZ = np.array([0, 0, 1.0])
# (clip, second when the body leaves the seat, second when it stands, forward, sideways (left +), turn)
RISE = [("stand4", 10.45, 11.9, 0.30, 0.18, -9), ("stand4", 24.0, 25.5, 0.26, 0.26, 46), ("stand6", 6.7, 8.35, 0.40, -0.45, 43),
        ("stand6", 14.6, 16.1, 0.40, 0.34, -46), ("stand7", 5.7, 7.0, 0.34, 0.20, 45), ("stand7", 16.2, 17.8, 0.32, -0.19, -33)]


def V(*a):
    return np.array(a, np.float64)


def rows(v, n):
    v = np.asarray(v, np.float64)
    return v if v.ndim == 2 else np.repeat(v[None], n, 0)


def bump(t, a, b):
    """0 -> 1 -> 0 between a and b."""
    u = np.clip((t - a) / (b - a), 0, 1)
    return np.sin(np.pi * u) ** 2


class Acting(M.Stage):
    # ================================================================ geometry that moves with a person (used while solving)
    @property
    def t(self):
        return np.arange(self.n) / FPS

    def axes(self, a):
        F = np.concatenate([M.fwd(a.yaw), np.zeros((self.n, 1))], 1)
        return np.cross(UPZ, F), F

    def loc(self, a, v, bone="Pelvis"):
        """Point given as (to the left, forward, up) from a bone, turned with the body."""
        L, F = self.axes(a)
        return a.PG[bone] + (L * v[0] + F * v[1] + UPZ * v[2]) * a.s

    def dirs(self, a, v):
        L, F = self.axes(a)
        return M.norm(L * v[0] + F * v[1] + UPZ * v[2])

    def path(self, keys):
        """keys: (time, point or track) -> (n, 3) track."""
        return M.keypath(sorted(keys, key=lambda k: k[0]), self.t, self.n)

    def sh(self, a, sd):
        return a.PG[f"{sd} UpperArm"]

    def head_pt(self, a, p):
        """A point given in the rest pose of the head -> world track."""
        hb = np.array(a.p.arm.data.bones["Head"].head_local)
        return a.PG["Head"] + M.qrot(a.WG, a.rest["Head"].T @ (np.asarray(p) - hb)) * a.s

    def mouth(self, a):
        if not hasattr(a, "_mouth"):
            ob = a.p.head
            co = a.p._co(ob)
            ez = a.p.arm.data.bones["LEye"].head_local
            m = (np.abs(co[:, 0]) < 0.012) & (np.abs(co[:, 2] - (ez.z - 0.064)) < 0.007) & (co[:, 1] < ez.y)
            a._mouth = V(0, co[m, 1].min() if m.any() else ez.y - 0.03, ez.z - 0.064)
        return a._mouth

    # ================================================================ talk
    def say(self, lid, to=None, listen=(), gesture=0.0, clip=None, off=None, look_t=0.25, side=None, nods=True, react=(0.12, 0.45)):
        t0, t1 = self.cu[lid]
        a = self.actors[LINES[lid]["who"]]
        a.lips.append((DUB[lid]["env"], DUB[lid]["align"], DUB[lid]["start"]))
        a.talk.append((LINES[lid]["env"], ALIGN[lid], t0))              # the timing the film was staged with
        if to is not None:
            a.look(t0 - look_t, to)
        if gesture:
            c = clip or a.r.choice(M.TALKS)
            mask = M.UPPER - {"Head", "Neck"} if side is None else {b for b in M.ARMS if b.startswith(side)}
            a.play(t0 - 0.30, t1 + 0.40, c, off=a.r.uniform(1.0, 8.0) if off is None else off, mask=mask, w=gesture, fade=0.45)
        if nods:
            a.nod(t0 + 0.12 * (t1 - t0) + 0.1, 3.0)
            if t1 - t0 > 1.6:
                a.nod(t0 + (t1 - t0) * 0.72, 4.0)
        a.expr(t0 - 0.2, t1 + 0.3, frown=0.12 + 0.1 * a.r.random())
        for n in listen:
            b = self.actors[n]
            if b is not a:
                b.look(t0 + b.r.uniform(*react), a.name)
        return t0, t1

    def hands(self, a, t0, t1, left=None, right=None):
        if left:
            a.hold("L", t0, t1, left)
        if right:
            a.hold("R", t0, t1, right)

    # ================================================================ things in hands
    def grip(self, a, sd, fw=0.052, pn_=0.026, sd_=0.012):
        """World place of a thing lying in the hand: (n,3), (n,4)."""
        W = a.W[f"{sd} Hand"]
        R = a.rest[f"{sd} Hand"]
        fd = M.norm(R @ a.off[f"{sd} Finger2"])
        side = M.norm(R @ (a.off[f"{sd} Finger1"] - a.off[f"{sd} Finger4"]))
        pn = np.cross(side, fd)
        pn = pn if pn[2] < 0 else -pn
        g = (a.P[f"{sd} Finger1"] + a.P[f"{sd} Finger2"]) / 2
        L = lambda v: M.qrot(W, R.T @ np.asarray(v))
        F3 = np.stack([L(fd), L(side), np.cross(L(fd), L(side))], -1)
        return g + L(fd) * fw + L(pn) * pn_ + L(side) * sd_, M.m2q(F3)

    def carry(self, ob, owners, t_end, blend=0.14, grip=(0.052, 0.026, 0.012), hide=(), rest=None):
        """owners: [(time, actor, side)]; rest: (loc, quat) where the thing lies after t_end instead of vanishing."""
        def fn(ix):
            tt = self.t
            loc = q = None
            for t0, a, s in owners:
                l, r = self.grip(a, s, *grip)
                if loc is None:
                    loc, q = l, r
                else:
                    w = smooth((tt - t0 + blend / 2) / blend)
                    loc = loc * (1 - w[:, None]) + l * w[:, None]
                    q = M.nlerp(q, r, w)
            if rest is not None:
                w = smooth((tt - t_end) / 0.22)
                loc = loc * (1 - w[:, None]) + np.asarray(rest[0]) * w[:, None]
                q = M.nlerp(q, rows(rest[1], self.n), w)
            vis = (tt >= owners[0][0]) & ((tt <= t_end) | (rest is not None))
            for h0, h1 in hide:
                vis &= ~((tt >= h0) & (tt < h1))
            return loc[ix], q[ix].copy(), vis[ix]
        self.props.append((ob, fn))

    def in_hand(self, a, sd, how, flip=False):
        """World place of a thing held by a computed pose ('pinch', 'fan', 'wallet', 'cig') or lying on the palm ('palm').
        x = away from the hand, z = from the fingers to the thumb. flip: held by its other end."""
        if how == "palm":
            c, q = a.hand(sd).palm()
        else:
            c, q, _ = a.hand(sd).solve(how)[1]
        W = a.W[f"{sd} Hand"]
        loc, rot = a.P[f"{sd} Hand"] + M.qrot(W, rows(c * a.s, self.n)), M.qmul(W, rows(q[0], self.n))
        if flip:
            loc = loc + M.qrot(rot, rows(V(flip * a.s, 0, 0), self.n))
            rot = M.qmul(rot, rows(M.qaxis((0, 0, 1), np.array(math.pi)), self.n))
        return loc, rot

    def hold_in(self, ob, owners, t_end, how, blend=0.12, rest=None):
        """owners: [(time, actor, side[, flip])]; the thing goes from hand to hand."""
        def fn(ix):
            tt = self.t
            loc = q = None
            for o in owners:
                l, r = self.in_hand(o[1], o[2], how, o[3] if len(o) > 3 else False)
                if loc is None:
                    loc, q = l, r
                else:
                    w = smooth((tt - o[0] + blend / 2) / blend)
                    loc = loc * (1 - w[:, None]) + l * w[:, None]
                    q = M.nlerp(q, r, w)
            vis = (tt >= owners[0][0]) & (tt <= t_end)
            return loc[ix], q[ix].copy(), vis[ix]
        self.props.append((ob, fn))

    def follow(self, obs, t0, t1, frame, back=None, fade=0.35):
        """Things that lie still are lifted at t0 and move with frame(): (n,3), yaw degrees; e.g. a tray with everything on it."""
        base = np.array(obs[0].location)

        def make(o):
            l0 = np.array(o.location)
            q0 = np.array(o.rotation_euler.to_quaternion())

            def fn(ix):
                p, yw = frame()
                w = smooth((self.t - t0) / fade)
                if t1 is not None:
                    w = w * (1 - smooth((self.t - t1) / fade))
                c = base * (1 - w[:, None]) + p * w[:, None]
                qz = M.qaxis((0, 0, 1), np.radians(yw) * w)
                return (c + M.qrot(qz, l0 - base))[ix], M.qmul(qz, rows(q0, self.n))[ix].copy(), np.ones(len(ix), bool)
            return fn
        for o in obs:
            self.props.append((o, make(o)))

    # ================================================================ money
    def collect(self, kid, coll, t, ks, cs, what="mix", dig=1.0, count=0.8, z=None, pocket=(0.185, 0.075, 0.03), think=0.55, twist=None,
                offer=None, wait=0.45):
        """One pupil pays one collector. Returns the moments of the action (seconds)."""
        k, c = self.actors[kid], self.actors[coll]
        A = t + 0.60
        B = A + dig
        C = B + 0.60
        D = C + count
        E = D + 0.62
        G = E + 0.34
        H = G + 0.65
        c3 = G + 0.80 + think
        c4 = c3 + 0.65
        c5 = c4 + 0.55
        sg, cg = (1 if ks == "L" else -1), (1 if cs == "L" else -1)
        seated = k.sitting
        TZ = 0.735
        self.acts.append(("dig", A, kid, dig))
        self.acts.append(("money", E + 0.05, kid, what))
        self.gives.append((kid, ks, coll, cs, (C + 0.15, E - 0.12, E + 0.12, G + 0.05, G + 0.55, c3 + 0.05)))
        self.acts.append(("stash", c4 - 0.15, coll, what))
        coin = what == "coins"
        hold = "key" if what in ("note", "coins") else "keyfan"
        span = (NOTE - 2 * HELD)
        cache = {}

        def meet():
            """The far end of the note (or the palm under the coins): where both arms are comfortably bent, in front of both.
            Returns the point and the two directions, shoulder -> point."""
            if self.solve_id not in cache:
                a, b = self.sh(k, ks), self.sh(c, cs)
                h = z if z is not None else np.minimum(a[:, 2] + (0.04 if seated else -0.22), 1.13)
                ra, rb = ((0.44 if coin else 0.455 + span) * k.s, 0.43 * c.s)
                ab = (b - a)[:, :2]
                d = np.linalg.norm(ab, axis=1)
                e = ab / d[:, None]
                far = d >= ra + rb
                x = np.where(far, d * ra / (ra + rb), (d ** 2 + ra ** 2 - rb ** 2) / (2 * np.maximum(d, 1e-6)))
                y = np.where(far, 0.0, np.sqrt(np.maximum(ra ** 2 - x ** 2, 0)))
                nrm = np.stack([-e[:, 1], e[:, 0]], 1)
                w = slice(int((E - 0.5) * FPS), int((G + 0.1) * FPS))
                score = [np.mean([((M.fwd(q.yaw) * (e * x[:, None] + nrm * (y * sg_)[:, None] + a[:, :2] - o[:, :2])).sum(1))[w].mean() for q, o in ((k, a), (c, b))]) for sg_ in (1, -1)]
                # somebody sitting between them: pass it where his body is not
                for i, sg_ in enumerate((1, -1)):
                    q2 = np.concatenate([a[:, :2] + e * x[:, None] + nrm * (y * sg_)[:, None], np.broadcast_to(np.asarray(h, np.float64).reshape(-1, 1), (self.n, 1))], 1)[w]
                    for o in self.actors.values():
                        if o is k or o is c or np.hypot(*(np.asarray(o.pos0) - np.asarray(k.pos0))) > 1.6:
                            continue
                        for bn, rr in (("Head", 0.24), ("Spine2", 0.30), ("Spine", 0.28)):
                            c0 = o.PG[bn][w]
                            for s0, s1 in ((a[w], q2), (b[w], q2)):
                                u = np.clip(((c0 - s0) * (s1 - s0)).sum(1) / ((s1 - s0) ** 2).sum(1), 0, 1)[:, None]
                                score[i] -= 6 * float(np.maximum(0, rr - np.linalg.norm(s0 + (s1 - s0) * u - c0, axis=1)).mean())
                sg_ = 1 if score[0] >= score[1] else -1
                if self.solve_id >= 0:
                    self.sides_ = getattr(self, "sides_", {})
                    self.sides_[kid] = (coll, [round(float(q), 2) for q in score])
                p = a[:, :2] + e * x[:, None] + nrm * (y * sg_)[:, None]
                S = np.concatenate([p, np.broadcast_to(np.asarray(h, np.float64).reshape(-1, 1), (self.n, 1))], 1)
                fk, fc = M.norm((S - a) * V(1, 1, 0)), M.norm((S - b) * V(1, 1, 0))
                cache[self.solve_id] = (S, fk, fc)
            return cache[self.solve_id]
        up = rows(V(0, 0, 1.0), self.n)
        # directions of both hands at the moment the money changes hands: thumbs on top, or a fist over an open palm
        medial = lambda q, sd: np.cross(up, q) * (1.0 if sd == "R" else -1.0)
        kf = lambda: meet()[1]
        kp = lambda: medial(meet()[1], ks) if not coin else -up
        cf = lambda: meet()[2]
        cp = lambda: medial(meet()[2], cs) if not coin else up

        def kpath(_):
            pk = self.loc(k, (pocket[0] * sg, pocket[1], pocket[2]))
            env = smooth((self.t - A) / 0.2) * smooth((B - self.t) / 0.2)
            pk = pk + (UPZ[None] * (0.013 * np.sin(2 * np.pi * 1.9 * (self.t - A)) * env)[:, None] +
                       self.dirs(k, (0, 1, 0)) * (0.010 * np.sin(2 * np.pi * 1.3 * (self.t - A) + 1) * env)[:, None])
            way = self.loc(k, (0.27 * sg, 0.03, 0.20))
            if seated:
                way[:, 2] = np.maximum(way[:, 2], TZ + 0.12)
            ch = self.sh(k, ks) + self.dirs(k, (-0.35 * sg, 1.0, -0.62)) * 0.36
            if seated:
                ch[:, 2] = np.maximum(ch[:, 2], TZ + 0.16)
            if coin:
                m = k.hand(ks).wrist("fist", meet()[0] + UPZ * 0.070, kf(), kp())
            else:
                m = k.hand(ks).wrist(hold, meet()[0] - kf() * span, kf(), kp())
            off_ = m - kf() * 0.06 + UPZ * 0.02
            return self.path([(t, way if not seated else ch), (t + 0.30, way), (A, pk), (B, pk), (B + 0.28, way), (C, ch), (D, ch + UPZ * 0.01), (E, m), (G, m), (G + 0.22, off_),
                              (G + 0.45, m * 0.5 + ch * 0.5), (H, ch - UPZ * 0.04)])

        def kfing(_):
            dn, inn = self.dirs(k, (-0.10 * sg, 0.35, -1.0)), self.dirs(k, (-0.55 * sg, 0.85, 0.05))
            return self.path([(t + 0.1, dn), (B + 0.05, dn), (C - 0.05, inn), (D, inn), (E - 0.12, kf()), (G + 0.15, kf()), (H, inn)])

        def kpalm(_):
            side, u2 = self.dirs(k, (-1.0 * sg, 0.1, 0.0)), self.dirs(k, (-0.35 * sg, -0.35, 1.0) if coin else (-0.80 * sg, -0.55, -0.35))
            return self.path([(t, side), (B + 0.1, side), (C, u2), (D, u2), (E - 0.14, kp()), (G + 0.15, kp()), (H, side)])

        def cpath(_):
            m = c.hand(cs).wrist("palm" if coin else hold, meet()[0], cf(), cp())
            pre = m - cf() * 0.07 - UPZ * 0.03
            ch = self.sh(c, cs) + self.dirs(c, (-0.42 * cg, 1.0, -0.62)) * 0.37
            pk = self.loc(c, (0.185 * cg, 0.06, 0.05))
            way = self.loc(c, (0.27 * cg, 0.08, 0.16))
            th = 0.008 * np.sin(2 * np.pi * 3.1 * self.t) * smooth((self.t - G - 0.7) / 0.2) * smooth((c3 - self.t) / 0.2)
            return self.path([(D - wait, pre), (E - 0.05, m), (G, m), (G + 0.75, ch), (c3, ch), (c3 + 0.35, way), (c4, pk), (c4 + 0.35, pk), (c5, way)]) + UPZ * th[:, None]

        def cfing(_):
            inn, dn = self.dirs(c, (-0.55 * cg, 0.85, 0.05)), self.dirs(c, (-0.10 * cg, 0.35, -1.0))
            return self.path([(D - wait, cf()), (G + 0.10, cf()), (G + 0.75, inn), (c3, inn), (c3 + 0.4, dn), (c5, dn)])

        def cpalm(_):
            u2, side = self.dirs(c, (-0.30 * cg, -0.35, 1.0) if coin else (-0.80 * cg, -0.55, -0.35)), self.dirs(c, (-1.0 * cg, 0.1, 0.0))
            return self.path([(D - wait, cp()), (G + 0.05, cp()), (G + 0.75, u2), (c3, u2), (c3 + 0.4, side), (c5, side)])
        k.reach(ks, t, H + 0.45, kpath, palm=kpalm, fingers=kfing, curl=0.35, fade=(0.45, 0.5), elbow=(0.55, -0.55, -0.6))
        c.reach(cs, D - wait - 0.45, c5 + 0.35, cpath, palm=cpalm, fingers=cfing, curl=0.10, fade=(0.5, 0.45), elbow=(0.5, -0.5, -0.7))
        r = random.Random(P.seed_of(kid + coll))
        k.shape(ks, A - 0.3, B + 0.1, (0.3, 0.45, 0.5, 0.55, 0.6))
        TK = E + 0.17                                    # both hold it for a moment, then the giver lets go
        if coin:
            k.pose(ks, B - 0.25, C - 0.05, "fist")
            k.pose(ks, C - 0.25, D + 0.18, "cup")
            k.pose(ks, D + 0.02, E + 0.16, "fist", 0.18)
            k.pose(ks, E + 0.02, H, "open", 0.14)
            c.pose(cs, D - wait - 0.3, G + 0.5, "cup", 0.25)
            c.pose(cs, G + 0.25, G + 1.0, "fist", 0.25)
            c.pose(cs, G + 0.65, c3 + 0.4, "cup", 0.3)
            c.pose(cs, c3 + 0.05, c5, "fist", 0.25)
            ob = coins(f"c_{kid}", 6, r)
            fall = E + 0.10

            def fn(ix):
                tt = self.t
                l1, q1 = self.in_hand(k, ks, "palm")
                l2, q2 = self.in_hand(c, cs, "palm")
                w = np.clip((tt - fall) / 0.13, 0, 1) ** 2
                return (l1 * (1 - w[:, None]) + l2 * w[:, None])[ix], M.nlerp(q1, q2, smooth((tt - fall) / 0.13))[ix].copy(), ((tt >= B - 0.04) & (tt < c4 - 0.05))[ix]
            self.props.append((ob, fn))
        else:
            k.pose(ks, B - 0.30, TK + 0.22, hold)
            k.pose(ks, TK, H + 0.1, "open", 0.20)
            c.pose(cs, D - wait - 0.35, E + 0.05, "open", 0.25)
            c.pose(cs, E - 0.12, c5 - 0.1, hold, 0.22)
            ob = money(f"m_{kid}", 1 if hold == "key" else (3 if what == "notes" else 2), r)


            def fn(ix):
                """In the giver's fingers, then in the taker's: he keeps it at the very angle at which he took it."""
                tt = self.t
                l1, q1 = self.in_hand(k, ks, hold)
                l2, q2 = self.in_hand(c, cs, hold)
                i = min(self.n - 1, int(round(TK * FPS)))
                x = M.qrot(M.qinv(q2[i:i + 1]), M.qrot(q1[i:i + 1], np.array([[1.0, 0, 0]])))[0]
                ang = math.atan2(x[1], x[0])
                q2 = M.qmul(q2, rows(M.qaxis((0, 0, 1), np.array(ang)), self.n))
                l2 = l2 - M.qrot(q2, rows(V(span, 0, 0), self.n))
                w = smooth((tt - TK + 0.06) / 0.12)
                return (l1 * (1 - w[:, None]) + l2 * w[:, None])[ix], M.nlerp(q1, q2, w)[ix].copy(), ((tt >= B - 0.04) & (tt < c4 - 0.05))[ix]
            self.props.append((ob, fn))
        # both look at what happens, not through it
        k.look(t + 0.05, (kid, f"{ks} Hand"))
        k.look(D - 0.10, coll)
        k.look(E - 0.25, (kid, f"{ks} Hand"))
        k.look(G + 0.35, coll)
        c.look(t + 0.1, kid)
        c.look(B + 0.15, (kid, f"{ks} Hand"))
        c.look(G + 0.35, (coll, f"{cs} Hand"))
        c.nod(G + 0.75, 5)
        if twist is None:
            d = np.asarray(c.at) - np.asarray(k.at)
            rel = (M.yaw_of(d) - k.yaw_at + 180) % 360 - 180
            twist = float(np.clip(rel * 0.42, -36, 36))
        k.twist(D - 0.35, H + 0.2, twist, 0.55)
        k.lean(A - 0.3, B + 0.2, 3, -5 * sg, 0.4)
        k.busy.append((t - 0.3, H + 0.6))
        return dict(A=A, B=B, C=C, D=D, E=E, G=G, H=H, stash=c4, end=c5)

    def lay_money(self, kid, coll, t, ks, cs, spot, what="mix", dig=0.8, sweep=1.1, lean=17):
        """The pupil puts the money on the table and pushes it over; the collector sweeps it up into his pocket."""
        k, c = self.actors[kid], self.actors[coll]
        sg, cg = (1 if ks == "L" else -1), (1 if cs == "L" else -1)
        A, B = t + 0.6, t + 0.6 + dig
        E = B + 0.85
        G = E + 0.55
        c1 = G + sweep
        c4 = c1 + 0.95
        spot = V(*spot)
        far = spot + M.norm((V(*c.at, 0) - V(*k.at, 0))) * 0.13
        far[2] = spot[2]
        self.acts += [("dig", A, kid, dig), ("money", E, kid, what), ("sweep", c1 - 0.1, coll, what), ("stash", c4 - 0.15, coll, what)]

        def kpath(_):
            pk = self.loc(k, (0.185 * sg, 0.075, 0.03))
            env = smooth((self.t - A) / 0.2) * smooth((B - self.t) / 0.2)
            pk = pk + UPZ * (0.012 * np.sin(2 * np.pi * 2.0 * (self.t - A)) * env)[:, None]
            way = self.loc(k, (0.27 * sg, 0.03, 0.20))
            way[:, 2] = np.maximum(way[:, 2], 0.86)
            f = self.dirs(k, (0, 1, 0))
            put = k.hand(ks).wrist("fan", rows(spot + V(0, 0, 0.026), self.n), self.dirs(k, (0, 1, -0.05)), rows(V(0, 0, -1.0), self.n))
            return self.path([(t, way), (A, pk), (B, pk), (B + 0.3, way), (E, put), (E + 0.12, spot - f * 0.11 + UPZ * 0.045),
                              (G, far - f * 0.11 + UPZ * 0.045), (G + 0.7, self.loc(k, (0.27 * sg, 0.16, 0.24)))])

        def cpath(_):
            d = M.norm((self.sh(c, cs) - far) * V(1, 1, 0))
            on = far + d * 0.10 + UPZ * 0.045
            pk, way = self.loc(c, (0.185 * cg, 0.06, 0.05)), self.loc(c, (0.27 * cg, 0.10, 0.18))
            return self.path([(G - 0.1, on + d * 0.18 + UPZ * 0.12), (c1 - 0.35, on), (c1, on + d * 0.06), (c1 + 0.2, on + d * 0.12 + UPZ * 0.10), (c4 - 0.3, way), (c4, pk),
                              (c4 + 0.3, pk), (c4 + 0.8, way)])
        dn = V(0, 0, -1.0)
        k.reach(ks, t, G + 0.95, kpath, palm=lambda s: self.path([(B, self.dirs(k, (-sg, 0, 0))), (E - 0.1, dn), (G + 0.7, dn)]), curl=0.2, fade=(0.45, 0.5),
                fingers=lambda s: self.path([(B, self.dirs(k, (0, 0.35, -1))), (E - 0.1, self.dirs(k, (0, 1, -0.05))), (G + 0.7, self.dirs(k, (-0.3 * sg, 1, 0)))]))
        c.reach(cs, G - 0.5, c4 + 0.9, cpath, curl=0.2, fade=(0.5, 0.45),
                palm=lambda s: self.path([(c1 + 0.1, dn), (c1 + 0.4, self.dirs(c, (-cg, 0, 0))), (c4, self.dirs(c, (-cg, 0, 0)))]),
                fingers=lambda s: self.path([(c1, M.norm((far - self.sh(c, cs)) * V(1, 1, 0.12))), (c4 - 0.35, self.dirs(c, (0, 0.35, -1))), (c4, self.dirs(c, (0, 0.35, -1)))]))
        k.pose(ks, B - 0.25, E + 0.22, "fan")
        k.pose(ks, E + 0.05, G + 0.9, "open", 0.2)
        c.pose(cs, G - 0.4, c1 + 0.02, "open", 0.25)
        c.pose(cs, c1 - 0.18, c4 + 0.2, "fan", 0.2)
        c.lean(G - 0.4, c1 + 0.4, lean, 0, 0.45)
        if lean > 20:
            c.zoff.append((G - 0.4, c1 + 0.4, -0.07, 0.45))
        k.look(t, (kid, f"{ks} Hand"))
        k.look(G + 0.2, coll)
        c.look(E - 0.2, tuple(spot))
        c.look(c1 + 0.3, kid)
        k.busy.append((t - 0.3, G + 1.0))
        r = random.Random(P.seed_of(kid + "lay"))
        ob = money(f"m_{kid}", 2, r)

        def fn(ix):
            tt = self.t
            l1, q1 = self.in_hand(k, ks, "fan")
            l2, q2 = self.in_hand(c, cs, "fan", NOTE - 2 * HELD)
            w0 = smooth((tt - E - 0.12) / (G - E - 0.1))[:, None]
            f = M.norm((far - spot) * V(1, 1, 0))
            p = (spot * (1 - w0) + far * w0) - f * 0.05 + V(0, 0, 0.020)      # flat on the table, the free end hangs down to it
            qf = rows(M.m2q(M.frame3(f[None] + V(0, 0, 0.10), UPZ[None]))[0], self.n)
            a, b = smooth((tt - E + 0.06) / 0.16), smooth((tt - c1 + 0.04) / 0.14)
            l = (l1 * (1 - a[:, None]) + p * a[:, None]) * (1 - b[:, None]) + l2 * b[:, None]
            return l[ix], M.nlerp(M.nlerp(q1, qf, a), q2, b)[ix].copy(), ((tt >= B - 0.04) & (tt < c4 - 0.05))[ix]
        self.props.append((ob, fn))
        return dict(E=E, G=G, sweep=c1, stash=c4, end=c4 + 0.9)

    # ================================================================ touching each other
    def shoulder(self, who, whom, t0, t1, side, pats=(), on=None, fade=(0.45, 0.45), press=0.0):
        """Hand on the other one's shoulder; it stays there however he moves. pats: moments of the pats."""
        a, b = self.actors[who], self.actors[whom]
        for q in pats:
            b.jolt(q + 0.02, 1.3, 1.0 if side == "R" else -1.0, 0, 0.45)
            self.acts.append(("pat1", q, whom, 1))
        ref = {}

        def pick():
            if on:
                return on
            i = int((t0 + t1) / 2 * FPS)
            me = self.sh(a, side)[i]
            return min("LR", key=lambda s: np.linalg.norm(self.sh(b, s)[i] - me))

        def keys(_):
            o = pick()
            s = self.sh(b, o)
            d = M.norm((self.sh(a, side) - s) * V(1, 1, 0))
            tg = s + UPZ * (0.088 * b.s) + d * 0.088 + M.norm((s - b.PG["Neck"]) * V(1, 1, 0)) * -0.012
            for q in pats:
                tg = tg + UPZ * (0.055 * bump(self.t, q - 0.26, q + 0.0))[:, None]
            tg = tg - UPZ * press
            rest = self.sh(a, side) + self.dirs(a, (0.1 if side == "L" else -0.1, 0.5, -0.8)) * 0.42
            return self.path([(t0, rest * 0.6 + (tg + UPZ * 0.10) * 0.4), (t0 + 0.42, tg), (t1 - 0.42, tg), (t1, rest * 0.6 + (tg + UPZ * 0.08) * 0.4)])

        def fing(_):
            s = self.sh(b, pick())
            return M.norm(M.norm((s - self.sh(a, side)) * V(1, 1, 0)) + V(0, 0, -0.22))
        a.reach(side, t0, t1, keys, palm=V(0, 0, -1), fingers=fing, curl=0.22, fade=fade, elbow=(0.6, -0.4, -0.6))

    def grab(self, who, side, whom, t0, t1, bone="Forearm", hand="R", frac=0.45, off=(0, 0, 0.02), curl=0.75, fade=(0.3, 0.3), elbow=(0.6, -0.4, -0.6)):
        """Closed hand around the other one's arm (between two joints)."""
        a, b = self.actors[who], self.actors[whom]
        nxt = {"UpperArm": "Forearm", "Forearm": "Hand"}[bone]

        def keys(_):
            p = b.P[f"{hand} {bone}"] * (1 - frac) + b.P[f"{hand} {nxt}"] * frac
            return p + M.norm(self.sh(a, side) - p) * 0.095 + V(*off)

        def fing(_):
            p = b.P[f"{hand} {bone}"] * (1 - frac) + b.P[f"{hand} {nxt}"] * frac
            return M.norm(p - self.sh(a, side))
        a.reach(side, t0, t1, keys, palm=lambda s: np.cross(fing(s), M.norm(b.P[f"{hand} {nxt}"] - b.P[f"{hand} {bone}"])) * (1 if side == "R" else -1),
                fingers=fing, curl=curl, fade=fade, elbow=elbow)

    def push(self, who, side, whom, t0, t1, off=(0.0, 0.13, 0.0), bone="Spine2", fade=(0.25, 0.3), pre=0.0):
        """Open palm on the chest (or back) of the other one."""
        a, b = self.actors[who], self.actors[whom]

        def keys(_):
            return self.loc(b, off, bone) + M.norm((self.sh(a, side) - b.PG[bone]) * V(1, 1, 0)) * 0.03
        a.reach(side, t0, t1, keys, palm=lambda s: M.norm((b.PG[bone] - self.sh(a, side)) * V(1, 1, 0)),
                fingers=lambda s: M.norm(M.norm((b.PG[bone] - self.sh(a, side)) * V(1, 1, 0)) * 0.55 + UPZ * 0.9), curl=0.06, fade=fade, elbow=(0.7, -0.5, -0.3))

    def reach_to(self, who, side, t0, t1, fn, palm=None, fingers=None, curl=0.2, fade=(0.35, 0.35), elbow=(0.5, -0.45, -0.7), shape=None):
        a = self.actors[who]
        a.reach(side, t0, t1, (lambda s: rows(fn() if callable(fn) else fn, self.n)), palm=palm, fingers=fingers, curl=curl, fade=fade, elbow=elbow)
        if shape is not None:
            a.shape(side, t0, t1, shape)

    # ================================================================ the fur hat
    def fix_hat(self, who, t):
        """Takes the hat by both sides, lifts it off the forehead, turns it straight, pulls it down, strokes the fur."""
        a = self.actors[who]
        p = a.p
        c = p.hat_c
        T = self.t
        lift = 0.016 * smooth((T - t - 0.62) / 0.28) * smooth((t + 1.38 - T) / 0.22) + 0.004 * bump(T, t + 1.45, t + 1.75)
        yaw = 9 * bump(T, t + 0.80, t + 1.30) * np.sign(t + 1.05 - T + 1e-9) * -1
        yaw = np.convolve(np.pad(yaw, 3, mode="edge"), np.ones(7) / 7, "valid") + 4.0 * smooth((T - t - 0.8) / 0.4) * smooth((t + 1.6 - T) / 0.3)
        pit = -9 * smooth((T - t - 0.62) / 0.28) * smooth((t + 1.42 - T) / 0.24)
        self.acts.append(("hat", t, who, 1.9))
        qh = M.qmul(M.qaxis((0, 0, 1), np.radians(yaw)), M.qaxis((1, 0, 0), np.radians(pit)))
        d = np.stack([0 * T, 0 * T, lift], 1)

        def hatpt(v):
            return c + d + M.qrot(qh, rows(np.asarray(v) - c, self.n))
        for ob in p.hat:
            self.props.append((ob, lambda ix: ((c + d - M.qrot(qh, rows(c, self.n)))[ix], qh[ix].copy(), np.ones(len(ix), bool))))
        rx, ry = p.hat_r

        def world(v):
            hb = np.array(p.arm.data.bones["Head"].head_local)
            return a.PG["Head"] + M.qrot(a.WG, (hatpt(v) - hb) @ a.rest["Head"]) * a.s
        for s in "LR":
            sg = 1 if s == "L" else -1
            t1 = t + (2.05 if s == "L" else 2.75)

            def keys(_, sg=sg, s=s, t1=t1):
                ch = self.sh(a, s) + self.dirs(a, (0.05 * sg, 0.55, -0.55)) * 0.40
                g = world((sg * (rx + 0.052), c[1] - 0.020, c[2] - 0.115))
                k = [(t, ch), (t + 0.50, g + self.dirs(a, (sg, 0, 0)) * 0.035), (t + 0.62, g), (t + 1.62, g)]
                if s == "R":      # one more stroke over the fur with the right hand
                    k += [(t + 1.85, world((-0.075, c[1] - ry * 0.95, c[2] + 0.030))), (t + 2.25, world((-0.095, c[1] + ry * 0.4, c[2] + 0.035)))]
                return self.path(k + [(t1, ch)])

            def palm(_, sg=sg, s=s):
                inn = self.dirs(a, (-sg, 0.05, 0.05))
                return inn if s == "L" else self.path([(t + 1.7, inn), (t + 1.95, self.dirs(a, (0.5, -0.1, -0.8))), (t + 2.3, self.dirs(a, (0.5, -0.1, -0.8)))])

            def fing(_, sg=sg, s=s):
                up = self.dirs(a, (-0.12 * sg, 0.10, 1.0))
                return up if s == "L" else self.path([(t + 1.7, up), (t + 1.95, self.dirs(a, (0.45, -0.75, 0.55))), (t + 2.3, self.dirs(a, (0.45, -0.75, 0.45)))])
            a.reach(s, t, t1, keys, palm=palm, fingers=fing, curl=0.3, elbow=(1.0, 0.25, -0.5), fade=(0.40, 0.45))
            a.shape(s, t + 0.45, t + 1.7, (0.35, 0.42, 0.45, 0.5, 0.55), 0.15)
        a.nod(t + 0.50, 8)
        a.jolt(t + 1.30, 2.2, 0, 0, 0.5)

    # ================================================================ smoking
    def smoke(self, who, t, until, sd="R", drags=(), hand_after="jacket", flick=None, drop=None):
        """Cigarette from the inner pocket, lit in cupped hands, then smoked. t = hand goes for the pack.
        Returns the moment of the flame."""
        a = self.actors[who]
        sg = 1 if sd == "L" else -1
        od = "L" if sd == "R" else "R"
        mo = self.mouth(a)
        t_in, t_lip = t + 0.55, t + 1.55
        t_fl = t + 2.55
        t_take = t_fl + 1.25
        self.acts += [("lighter", t_fl - 0.05, who, 1), ("inhale", t_fl + 0.15, who, 1)]
        mt = [S.plain("cigpaper", (0.93, 0.92, 0.89), 0.8), S.plain("cigfilter", (0.72, 0.42, 0.18), 0.8), S.emit("ember", (1.0, 0.22, 0.04), 3.2), S.plain("cigash", (0.35, 0.34, 0.33), 0.95)]
        b = S.Batch("cig")
        b.cyl((0, 0, 0), (0.024, 0, 0), 0.0039, mt[1], 14)
        b.cyl((0.024, 0, 0), (0.074, 0, 0), 0.0037, mt[0], 14)
        b.cyl((0.074, 0, 0), (0.0765, 0, 0), 0.0036, mt[2], 12, 0.0034)
        b.cyl((0.0765, 0, 0), (0.0795, 0, 0), 0.0033, mt[3], 10, 0.0026)
        cig = b.done(smooth=True)
        lm = S.plain("zippo", (0.60, 0.60, 0.62), 0.22, metal=1.0)
        lb = S.Batch("lighter")
        lb.box(-0.018, 0.018, -0.006, 0.006, -0.028, 0.012, lm)
        lb.box(-0.011, 0.011, -0.0045, 0.0045, 0.012, 0.022, lm)
        lighter = lb.done(bevel=0.002)
        fl = S.Batch("flame")
        fl.lathe((0, 0, 0.022), [(0.0, 0.0), (0.0042, 0.004), (0.0050, 0.010), (0.0030, 0.020), (0.0008, 0.030), (0.0, 0.032)], S.emit("flamem", (1.0, 0.52, 0.13), 9.0), 14)
        flame = fl.done(smooth=True)
        ld = bpy.data.lights.new("flamelight", "POINT")
        ld.color, ld.shadow_soft_size = (1.0, 0.50, 0.18), 0.012
        lo = bpy.data.objects.new("flamelight", ld)
        bpy.context.scene.collection.objects.link(lo)
        T = self.t
        on = (T >= t_fl) & (T < t_fl + 0.95)
        rnd = np.random.default_rng(5).normal(0, 1, self.n)
        flick_ = np.clip(1 + 0.18 * np.convolve(rnd, np.ones(3) / 3, "same"), 0.6, 1.5)
        self.light_keys.append((ld, "energy", np.where(on, 1.6 * flick_, 0.0)))
        # where the cigarette is held: in the lips or between two fingers
        inhand = [(t_in, t_lip)]
        d_out = [(t_take, None)]
        times = [t_take] + [x + 0.95 for x in drags]
        ins = [x for x in drags]
        ev = [(t_in, "hand"), (t_lip, "lips"), (t_take, "hand")]
        for x in drags:
            ev += [(x + 0.02, "both"), (x + 0.95, "hand")]
            self.acts.append(("inhale", x + 0.1, who, 0.7))
        end = min(drop or until, self.n / FPS)

        def lipq():
            f = M.qrot(a.WG, rows(a.rest["Head"].T @ V(0.10, -1.0, -0.16), self.n))
            u = M.qrot(a.WG, rows(a.rest["Head"].T @ V(0, 0, 1.0), self.n))
            return M.m2q(M.frame3(f, u))

        def finger_pose():
            l, q = self.in_hand(a, sd, "cig")
            return l - M.qrot(q, rows(V(0.027, 0, 0), self.n)), q

        def cigfn(ix):
            pl, ql = self.head_pt(a, mo) - M.qrot(lipq(), rows(V(0.008, 0, 0), self.n)), lipq()
            ph, qh = finger_pose()
            w = np.zeros(self.n)           # 1 = in the hand
            w = np.where((T >= t_in) & (T < t_lip), 1.0, w)
            w = np.where(T >= t_take, 1.0, w)
            for x in drags:
                w = np.where((T >= x) & (T < x + 0.90), 0.0, w)
            w = np.convolve(np.pad(w, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
            loc = pl * (1 - w[:, None]) + ph * w[:, None]
            return loc[ix], M.nlerp(ql, qh, w)[ix], ((T >= t_in + 0.1) & (T < end))[ix]
        self.props.append((cig, cigfn))
        self.cig = (cig, cigfn)

        def tip(k=0.078):
            l, q, _ = cigfn(np.arange(self.n))
            return l + M.qrot(q, rows(V(k, 0, 0), self.n))
        self.cig_tip = tip

        def lightfn(k):
            def fn(ix):
                l, _q = self.in_hand(a, od, "wallet")
                f = self.dirs(a, (0, 1, 0))
                qz = M.m2q(M.frame3(np.cross(f, UPZ), f))
                q2 = M.m2q(np.stack([np.cross(f, rows(UPZ, self.n)), f, rows(UPZ, self.n)], -1))
                vis = ((T >= t_lip + 0.45) & (T < t_fl + 1.45)) if k == 0 else on
                return (l + UPZ * 0.010)[ix], q2[ix].copy(), vis[ix]
            return fn
        self.props += [(lighter, lightfn(0)), (flame, lightfn(1)), (lo, lambda ix: ((self.in_hand(a, od, "wallet")[0] + UPZ * 0.05)[ix], rows(V(1, 0, 0, 0), self.n)[ix].copy(),
                                                                                    np.ones(len(ix), bool)))]

        # smoking hand
        def lips_w(up=0.0, out=0.0):
            m = self.head_pt(a, mo)
            return m + self.dirs(a, (0.02 * sg, 1.0, 0)) * (0.075 + out) + self.dirs(a, (sg, 0, 0)) * 0.040 - UPZ * (0.085 - up)

        def keys(_):
            ins_ = self.loc(a, (-0.02 * sg, 0.16, 0.30))       # inner pocket on the other side of the chest
            low = self.sh(a, sd) + self.dirs(a, (0.04 * sg, 0.62, -0.72)) * 0.40
            K = [(t, low), (t_in - 0.05, ins_), (t_in + 0.25, ins_ + UPZ * 0.02), (t_lip - 0.1, lips_w()), (t_lip + 0.15, lips_w(0, 0.01)), (t_lip + 0.6, lips_w(-0.03, 0.05)),
                 (t_fl - 0.15, lips_w(0.0, 0.055)), (t_fl + 0.95, lips_w(0.0, 0.055)), (t_take - 0.1, lips_w()), (t_take + 0.12, lips_w()), (t_take + 0.75, low)]
            for x in drags:
                K += [(x - 0.55, low), (x, lips_w()), (x + 0.90, lips_w()), (x + 1.55, low)]
            if flick:
                K += [(flick - 0.3, low), (flick, low + self.dirs(a, (0.3 * sg, 0.3, 0)) * 0.05), (flick + 0.3, low)]
            return self.path(K)

        def fing(_):
            up = self.dirs(a, (-0.35 * sg, 0.05, 0.9))
            lowd = self.dirs(a, (-0.35 * sg, 0.95, 0.25))
            K = [(t, lowd), (t_in, self.dirs(a, (-1.0 * sg, -0.15, 0.2))), (t_in + 0.3, self.dirs(a, (-1.0 * sg, -0.15, 0.2))), (t_lip - 0.15, up), (t_take + 0.12, up), (t_take + 0.75, lowd)]
            for x in drags:
                K += [(x - 0.55, lowd), (x - 0.05, up), (x + 0.92, up), (x + 1.55, lowd)]
            return self.path(K)

        def palm(_):
            fc = self.dirs(a, (-0.35 * sg, -1.0, 0.0))
            lo_ = self.dirs(a, (-0.9 * sg, -0.1, 0.35))
            K = [(t, lo_), (t_in, fc), (t_take + 0.12, fc), (t_take + 0.75, lo_)]
            for x in drags:
                K += [(x - 0.55, lo_), (x - 0.05, fc), (x + 0.92, fc), (x + 1.55, lo_)]
            return self.path(K)
        a.reach(sd, t, until, keys, palm=palm, fingers=fing, curl=0.4, elbow=(0.55, 0.05, -0.9), fade=(0.45, 0.6))
        a.pose(sd, t_in - 0.1, until + 0.3, "cig", 0.3)
        # lighter hand + cupping

        def okeys(_):
            pk = self.loc(a, (-0.185 * sg, 0.07, 0.05))
            f = self.head_pt(a, mo) + self.dirs(a, (0, 1, 0)) * 0.105
            w = f - UPZ * 0.110 + self.dirs(a, (-sg, 0, 0)) * 0.055
            way = self.loc(a, (-0.27 * sg, 0.10, 0.20))
            return self.path([(t_lip - 0.35, way), (t_lip + 0.10, pk), (t_lip + 0.35, pk), (t_lip + 0.6, way), (t_fl - 0.12, w), (t_fl + 1.0, w), (t_fl + 1.5, way), (t_fl + 1.85, pk)])
        a.reach(od, t_lip - 0.45, t_fl + 2.0, okeys, fade=(0.4, 0.4), curl=0.6, elbow=(0.55, 0.05, -0.9),
                palm=lambda s: self.path([(t_lip + 0.5, self.dirs(a, (sg, 0, 0))), (t_fl - 0.15, self.dirs(a, (0.75 * sg, -0.55, 0.1))), (t_fl + 1.0, self.dirs(a, (0.75 * sg, -0.55, 0.1)))]),
                fingers=lambda s: self.path([(t_lip + 0.5, self.dirs(a, (0.1 * sg, 0.3, -1))), (t_fl - 0.15, self.dirs(a, (0.35 * sg, 0.15, 0.95))), (t_fl + 1.0, self.dirs(a, (0.35 * sg, 0.15, 0.95))),
                                             (t_fl + 1.6, self.dirs(a, (0.1 * sg, 0.3, -1)))]))
        a.pose(od, t_lip + 0.25, t_fl + 1.75, "wallet", 0.2)
        a.nod(t_fl - 0.35, 9, 2)
        a.expr(t_fl - 0.2, t_fl + 1.0, squint=0.6, frown=0.3)
        # smoke: first cloud, clouds after every drag, thin thread from the tip
        for x, amp in [(t_take + 0.35, 1.0)] + [(d_ + 1.55, 0.9) for d_ in drags]:
            for k in range(9):
                self.smokes.append(("mouth", a, x + k * 0.075, amp * (1 - k * 0.07)))
            a.expr(x - 0.1, x + 0.9, kiss=0.35)
        tt = t_fl + 0.4
        while tt < end:
            self.smokes.append(("tip", a, tt, 0.42))
            tt += 0.16
        return t_fl

    # ================================================================ getting up
    def rise(self, kid, t, var, ti=None, k=None, out=None, back=0.24):
        """Pushes the chair back and stands up with one of six real takes. Returns (time standing, place)."""
        a = self.actors[kid]
        name, o0, o1, df, ds, dy = RISE[var % len(RISE)]
        p0 = np.array(a.at)
        f = M.fwd(np.array(a.yaw_at))
        back = max(back, df * a.s + 0.02)                # the take itself steps forward: never into the table
        p1 = p0 - f * back
        a.slide(t, t + 0.55, p1)
        a.lean(t - 0.1, t + 0.75, 13, 0, 0.35)
        ch = self.set.chairs.get((ti, k)) if ti is not None else None
        if ch is not None:
            l0, q0 = np.array(ch.location), np.array(ch.rotation_euler.to_quaternion())
            far = l0 - np.append(f * (back + 0.10), 0)

            def fn(ix):
                w = smooth((self.t - t) / 0.55)[:, None]
                return (l0 * (1 - w) + far * w)[ix], M.qmul(M.qaxis((0, 0, 1), np.radians(9 * (1 if var % 2 else -1)) * w[:, 0]), rows(q0, self.n))[ix].copy(), np.ones(len(ix), bool)
            self.props.append((ch, fn))
        self.acts.append(("chair", t, kid, var))
        ts = t + 0.42
        dur = o1 - o0
        a.mocap_at(ts, ts + dur, name, o0, p1, a.yaw_at, fade=0.42, sc=a.s * 0.92)
        a.zoff.append((ts - 0.1, 1e6, -a.z0, 0.8))
        a.base(ts + dur - 0.35, a.r.choice(["idle_neutral_03", "idle_neutral_05", "idle_neutral_08"]), fade=0.6)
        L = np.array([-f[1], f[0]])
        a.at = p1 + (f * df + L * ds) * a.s
        a.yaw_at = a.yaw_at + dy
        a.sitting = False
        return ts + dur, a.at

    def wipe(self, kid, t, dur=1.7, napkin=True):
        """Rubs the hands with a paper napkin and drops it on the tray."""
        a = self.actors[kid]
        T = self.t

        def pt(sg):
            c = a.PG["Neck"] + self.dirs(a, (0, 1, 0)) * 0.255 * a.s - UPZ * 0.235 * a.s
            c[:, 2] = np.maximum(c[:, 2], 0.735 + 0.17)
            w = np.sin(2 * np.pi * 1.7 * (T - t)) * smooth((T - t) / 0.3) * smooth((t + dur - T) / 0.3)
            return c + self.dirs(a, (sg, 0, 0)) * (0.045 + 0.0 * w)[:, None] + self.dirs(a, (0, 1, 0)) * (0.026 * sg * w)[:, None] + UPZ * (0.018 * sg)
        for s in "LR":
            sg = 1 if s == "L" else -1
            a.reach(s, t - 0.35, t + dur + 0.3, lambda _, sg=sg: pt(sg), palm=lambda _, sg=sg: self.dirs(a, (-0.55 * sg, 0.0, -0.85 * sg)),
                    fingers=lambda _, sg=sg: self.dirs(a, (-0.62 * sg, 0.78, 0.05)), curl=0.3, fade=(0.4, 0.4), elbow=(0.7, -0.3, -0.6))
        if napkin:
            ob = paper(f"nap_{kid}")
            self.carry(ob, [(t - 0.05, a, "R")], t + dur + 0.05, grip=(0.03, 0.02, 0.0))
        a.look(t - 0.2, (kid, "R Hand"))
        self.acts.append(("wipe", t, kid, dur))

    def drink(self, kid, t, ob=None, hold=0.8):
        """Finishes the glass."""
        a = self.actors[kid]
        l0 = np.array(ob.location)
        q0 = np.array(ob.rotation_euler.to_quaternion())
        sd = "R"
        t1, t2, t3 = t + 0.55, t + 1.25, t + 1.25 + hold
        t4 = t3 + 0.7
        mo = self.mouth(a)
        T = self.t

        def glass():
            m = self.head_pt(a, mo) + self.dirs(a, (0, 1, 0)) * 0.040 - UPZ * 0.075
            p = self.path([(t1, l0), (t1 + 0.15, l0 + V(0, 0, 0.05)), (t2, m), (t3, m), (t4 - 0.12, l0 + V(0, 0, 0.03)), (t4, l0)])
            tilt = 38 * smooth((T - t2 + 0.2) / 0.4) * smooth((t3 + 0.2 - T) / 0.4)
            L, F = self.axes(a)
            return p, M.qaxis(L[0], np.radians(-tilt) * -1)

        def keys(_):
            p, _q = glass()
            return a.hand(sd).wrist("glass", p + UPZ * 0.048, self.dirs(a, (0.62, 0.85, 0.05)), self.dirs(a, (0.85, 0.35, 0)))
        a.reach(sd, t, t4 + 0.45, keys, palm=lambda s: self.dirs(a, (0.85, 0.35, 0)), fingers=lambda s: self.dirs(a, (0.62, 0.85, 0.05)), curl=0.45, fade=(0.45, 0.45))
        a.pose(sd, t1 - 0.12, t4 + 0.08, "glass", 0.18)
        self.props.append((ob, lambda ix: (glass()[0][ix], M.qmul(glass()[1], rows(q0, self.n))[ix].copy(), np.ones(len(ix), bool))))
        a.nod(t2 + 0.1, -7)
        a.busy.append((t - 0.2, t4 + 0.4))
        return t4

    def tray_walk(self, a, t0, t1, objs, h=0.20, lift=0.5):
        """Carries a tray with both hands from t0 on."""
        def place():
            return self.loc(a, (0, 0.335, h)), a.yaw - a.yaw[min(self.n - 1, max(0, int(t0 * FPS)))]
        base = np.array(objs[0].location)
        if t0 > 0:
            a.lean(t0 - 0.55, t0 + 0.45, 19, 0, 0.4)
            self.acts.append(("tray", t0, a.name, 1))
        self.follow(objs, t0, t1, place, fade=lift)
        for s in "LR":
            sg = 1 if s == "L" else -1

            def keys(_, sg=sg):
                w = smooth((self.t - t0) / lift)[:, None]
                p = self.loc(a, (0.205 * sg / a.s * 1.0, 0.26, h - 0.03))
                q = base + self.dirs(a, (sg, -0.35, 0)) * 0.20 + V(0, 0, 0.0)
                return q * (1 - w) + p * w
            a.reach(s, t0 - 0.45, (t1 or 1e6), keys, palm=lambda _, sg=sg: self.dirs(a, (-0.75 * sg, 0.0, 0.65)), fingers=lambda _, sg=sg: self.dirs(a, (-0.18 * sg, 0.95, 0.0)),
                    curl=0.42, fade=(0.45, 0.4), elbow=(0.5, -0.8, -0.4))

    def track_root(self, a, t0, keys, face=None, yaws=None):
        """Feet follow a given path that need not be a walk (pushing, being pushed): small steps come by themselves."""
        a.root_ev.append(("track", t0, keys[-1][0], [(t, np.asarray(p[:2], np.float64)) for t, p in keys], face, yaws))
        a.at = np.asarray(keys[-1][1][:2], np.float64)
        if isinstance(face, (int, float)):
            a.yaw_at = float(face)

    # ================================================================ other
    def pullups(self, a, bar, t0, reps, face=90.0, hang=0.6, stop=None):
        """Hangs on the bar with both hands; the body goes up to the chin and slowly down."""
        T = self.t
        u = np.zeros(self.n)
        t = t0 + 0.8
        r = random.Random(P.seed_of(a.name + "pu"))
        for i in range(reps):
            up, dn = 0.85 + 0.05 * i + r.uniform(-0.05, 0.05), 0.95 + r.uniform(-0.1, 0.1)
            u += smooth((T - t) / up) * (1 - smooth((T - t - up - 0.12) / dn))
            t += up + dn + 0.25 + 0.06 * i
        a.root_ev.append(("turn", -5, face))
        a.legs_off.append((-9, 1e6))
        W = 0.225
        z0 = bar.z - 0.012

        def pel(ac):
            sh = (ac.P["L UpperArm"] + ac.P["R UpperArm"]) / 2 - ac.pel
            l = (np.linalg.norm(ac.off["L Forearm"]) + np.linalg.norm(ac.off["L Hand"])) * ac.s
            low = z0 - math.sqrt(max(0.01, (l * 0.975) ** 2 - 0.05 ** 2)) - 0.035
            high = z0 - 0.19
            zs = low * (1 - u) + high * u
            sw = 0.022 * np.sin(2 * np.pi * 0.42 * T + 0.6)
            f = M.fwd(np.array(face))
            c = np.stack([bar.x - f[0] * (0.05 + 0.03 * u) + f[0] * sw, bar.y - f[1] * (0.05 + 0.03 * u) + f[1] * sw, zs], 1)
            return c - sh * V(1, 1, 1) + V(0, 0, 0)
        a.pel_fn = pel
        f = M.fwd(np.array(face))
        lat = V(-f[1], f[0], 0)
        for s in "LR":
            sg = 1 if s == "L" else -1
            p = V(bar.x, bar.y, z0) + lat * W * sg - V(f[0], f[1], 0) * 0.015 - UPZ * 0.075
            a.reach(s, -9, 1e6, [(0, p)], palm=V(f[0], f[1], 0.12), fingers=V(f[0] * 0.25, f[1] * 0.25, 1.0), curl=0.92, elbow=(0.85, -0.25, -0.55), fade=(0.1, 0.1))
            a.shape(s, -9, 1e6, (0.75, 0.9, 0.9, 0.9, 0.9), 0.1)
        return t

    def crowd_avoid(self, movers, R=0.60, it=7):
        """People walking in a crowd give way to each other and to the furniture."""
        names = [a.name for a in movers]
        A = list(self.actors.values())
        root = {a.name: a.root + a.fix for a in A}
        T0 = {a.name: a.move_from for a in movers}
        D = {n: np.zeros((self.n, 2)) for n in names}
        k = np.exp(-0.5 * (np.arange(-18, 19) / 7.0) ** 2)
        k /= k.sum()
        rect = [(x0 - 0.27, x1 + 0.27, y0 - 0.27, y1 + 0.27) for x0, x1, y0, y1, _ in getattr(self, "tables", [])]
        rect += [(x - 0.45, x + 0.45, y - 0.45, y + 0.45) for x, y in getattr(self.set, "pillars", [])]
        T = self.t
        for _ in range(it):
            for a in movers:
                p = root[a.name] + D[a.name]
                push = np.zeros((self.n, 2))
                on = T >= T0[a.name]
                for b in A:
                    if b is a:
                        continue
                    q = root[b.name] + D.get(b.name, 0)
                    d = p - q
                    r = np.linalg.norm(d, axis=1)
                    near = (r < R) & on
                    if not near.any():
                        continue
                    side = d / (r[:, None] + 1e-3)
                    push += np.where(near[:, None], side * (R - r)[:, None] * (0.55 if b.name in D else 1.0), 0)
                for x0, x1, y0, y1 in rect:
                    ins = (p[:, 0] > x0) & (p[:, 0] < x1) & (p[:, 1] > y0) & (p[:, 1] < y1) & (T >= T0[a.name] + 0.9)
                    if ins.any():
                        e = np.stack([p[:, 0] - x0, x1 - p[:, 0], p[:, 1] - y0, y1 - p[:, 1]], 1)
                        j = e.argmin(1)
                        v = np.array([[-1, 0], [1, 0], [0, -1], [0, 1.0]])[j] * e.min(1)[:, None]
                        push += np.where(ins[:, None], v, 0)
                s = np.stack([np.convolve(np.pad(push[:, c], 18, mode="edge"), k, "valid") for c in (0, 1)], 1)
                D[a.name] = D[a.name] + s * 1.25 * smooth((T - T0[a.name]) / 0.5)[:, None]
        for a in movers:
            a.root = a.root + D[a.name]
            if hasattr(self.set, "lx"):                      # a corridor: not into the lockers or the radiators
                a.root[:, 0] = np.clip(a.root[:, 0], self.set.lx + 0.34, 1.40)


# ==================================================================== small things

def note_img(k):
    """A made-up banknote: fine guilloche lines, frame, ornament, big number. No issuer, no real currency."""
    im = bpy.data.images.get(f"noteimg{k}")
    if im:
        return im
    W, H = 512, 230
    col = np.array(((0.36, 0.42, 0.56), (0.35, 0.47, 0.36), (0.56, 0.40, 0.30))[k % 3])
    x, y = np.meshgrid(np.arange(W) / W, np.arange(H) / H)
    paper = np.array((0.90, 0.88, 0.80)) * 0.86 + col * 0.14
    g = 0.5 + 0.5 * np.sin(210 * (y + 0.035 * np.sin(9 * x + k) + 0.02 * np.sin(23 * x)))
    g2 = 0.5 + 0.5 * np.sin(190 * (x * 1.6 + 0.05 * np.sin(12 * y + 2 * k)))
    ink = 0.18 * g + 0.10 * g2
    cx, cy = 0.62, 0.5
    r = np.hypot((x - cx) * W / H, y - cy)
    a = np.arctan2(y - cy, (x - cx) * W / H)
    ros = 0.33 + 0.035 * np.cos(12 * a)
    ink = np.where(r < ros, 0.30 + 0.34 * (0.5 + 0.5 * np.sin(70 * r + 5 * np.cos(6 * a))), ink)
    e = np.minimum(np.minimum(x * W, (1 - x) * W), np.minimum(y * H, (1 - y) * H))
    ink = np.where((e > 9) & (e < 13), 0.85, np.where((e > 13) & (e < 24), 0.35 + 0.4 * (np.sin(x * 260) * np.sin(y * 120) > 0), ink))
    ink = np.where(e < 9, 0.0, ink)
    # digits, five by three
    F = {"1": "010110010010111", "5": "111100111001111", "0": "111101101101111", "2": "111001111100111"}
    txt = ("50", "100", "200")[k % 3]
    for sc, ox, oy in ((22, 40, 62), (6, 420, 34), (6, 420, 170)):
        for n, ch in enumerate(txt):
            for q, bit in enumerate(F[ch]):
                if bit == "1":
                    px, py = ox + (n * 4 + q % 3) * sc, oy + (q // 5 if False else q // 3) * sc
                    if px + sc < W and py + sc < H:
                        ink[py:py + sc, px:px + sc] = 0.92
    rgb = paper * (1 - ink[..., None]) + col * 0.55 * ink[..., None]
    out = np.ones((H, W, 4), np.float32)
    out[..., :3] = rgb[::-1]
    im = bpy.data.images.new(f"noteimg{k}", W, H)
    im.pixels.foreach_set(out.ravel())
    im.update()
    im.pack()
    return im


def note_mat(k=0):
    m = bpy.data.materials.get(f"note{k}")
    if m:
        return m
    M_ = P.Mat(f"note{k}")
    t = M_.node("ShaderNodeTexImage")
    t.image = note_img(k)
    M_.link(t.outputs[0], M_.b.inputs["Base Color"])
    M_.set(rough=0.8, spec=0.12)
    return M_.m


NOTE = 0.138         # length of a note
HELD = 0.017         # how far the fingers reach over its edge


def money(name, n=2, r=None):
    """Slightly crumpled banknotes. Origin = where the fingers pinch them; x runs along the note, away from the hand."""
    r = r or random.Random(P.seed_of(name))
    v, f, uv, mats = [], [], [], [note_mat(0), note_mat(1), note_mat(2)]
    N = 18
    for k in range(n):
        a = math.radians((k - (n - 1) / 2) * 15 + (r.uniform(-4, 4) if n > 1 else 0))
        c, s = math.cos(a), math.sin(a)
        b = len(v)
        ph = r.uniform(0, 6)
        for i in range(N + 1):
            for j in range(6):
                x, y = i / N * NOTE - HELD, (j / 5 - 0.5) * 0.062
                far = max(0.0, x / NOTE)                      # flat between the fingers, free beyond them
                z = 0.0005 * (k - (n - 1) / 2) + far * (0.012 * math.sin(far * 5.0 + ph) * 0.6 + 0.010 * math.sin(j * 1.3 + ph)) - 0.030 * far ** 2 * (1 if n < 3 else 0.6)
                v.append((x * c - y * s, x * s + y * c, z))
                uv.append((i / N, j / 5))
        for i in range(N):
            for j in range(5):
                q = b + i * 6 + j
                f.append((q, q + 6, q + 7, q + 1))
    ob = P.mesh_obj(name, v, f, mats, uv)
    k0 = r.randrange(3)
    ob.data.polygons.foreach_set("material_index", [(k0 + i // (N * 5)) % 3 for i in range(len(f))])
    return ob


def coins(name, n=5, r=None):
    r = r or random.Random(P.seed_of(name))
    m1 = bpy.data.materials.get("coin1") or S.plain("coin1", (0.72, 0.72, 0.70), 0.3, metal=1.0, bump=0.6, scale=900)
    m2 = bpy.data.materials.get("coin2") or S.plain("coin2", (0.72, 0.52, 0.24), 0.32, metal=1.0, bump=0.6, scale=900)
    b = S.Batch(name)
    for k in range(n):
        R = r.uniform(0.0095, 0.0128)
        x, y, z = r.uniform(-0.017, 0.017), r.uniform(-0.016, 0.016), 0.0018 * (k // 2) + r.uniform(0, 0.001)
        b.lathe((x, y, z), [(0.0, 0.0), (R, 0.0), (R, 0.0017), (R * 0.93, 0.0019), (R * 0.90, 0.0014), (0.0, 0.0014)], m1 if k % 3 else m2, 26)
    return b.done(smooth=True)


def paper(name):
    r = random.Random(P.seed_of(name))
    m = bpy.data.materials.get("napk") or S.plain("napk", (0.93, 0.92, 0.89), 0.95, bump=0.5, scale=400)
    v, f = [], []
    for i in range(9):
        for j in range(9):
            x, y = (i / 8 - 0.5) * 0.12, (j / 8 - 0.5) * 0.11
            v.append((x + r.gauss(0, 0.003), y + r.gauss(0, 0.003), 0.016 * math.sin(i * 1.1 + j * 0.7) + 0.010 * math.sin(j * 1.9) + r.gauss(0, 0.003)))
    for i in range(8):
        for j in range(8):
            a = i * 9 + j
            f.append((a, a + 9, a + 10, a + 1))
    return P.mesh_obj(name, v, f, [m])


def wallet(name):
    mt = bpy.data.materials.get("walletm") or S.plain("walletm", (0.24, 0.12, 0.07), 0.42, bump=0.5, scale=260)
    st = bpy.data.materials.get("walletst") or S.plain("walletst", (0.55, 0.42, 0.28), 0.7)
    b = S.Batch(name)
    b.box(-0.018, 0.088, -0.046, 0.046, -0.009, -0.0005, mt)
    b.box(-0.018, 0.088, -0.046, 0.046, 0.0005, 0.009, mt)
    b.box(-0.020, -0.016, -0.046, 0.046, -0.009, 0.009, mt)
    for y in (-0.0425, 0.0425):
        b.box(-0.014, 0.084, y - 0.0005, y + 0.0005, 0.009, 0.0094, st)
    b.box(-0.012, 0.085, -0.038, 0.040, -0.001, 0.001, note_mat(1))
    return b.done(bevel=0.003)
