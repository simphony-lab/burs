"""Finger poses computed from the bones, not guessed: the pad of the thumb really meets the pad of the index finger and the
banknote lies exactly between them. Everything is in the rest pose of the skeleton; the result is constant for the hand bone."""
import math

import numpy as np

import motion as M

LEN = (0.027, 0.022, 0.023, 0.021, 0.018)          # last phalanx, joint to tip
RAD = (0.0095, 0.0068, 0.0078, 0.0070, 0.0058)     # flesh from the bone to the pad


def rv(v):
    a = float(np.linalg.norm(v))
    if a < 1e-9:
        return np.eye(3)
    k = v / a
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K


class Hand:
    def __init__(self, act, s):
        b = act.p.arm.data.bones
        H = lambda k: np.array(b[f"{s} {k}"].head_local, np.float64)
        self.act, self.s = act, s
        self.h = H("Hand")
        self.J = [[H(f"Finger{f}"), H(f"Finger{f}1"), H(f"Finger{f}2")] for f in range(5)]
        self.fd = M.norm(H("Finger2") - self.h)
        side = M.norm(H("Finger1") - H("Finger4"))
        pn = np.cross(side, self.fd)
        self.pn = M.norm(pn if pn[2] < 0 else -pn)
        self.sd = M.norm(side - (side @ self.fd) * self.fd)      # towards the thumb
        self.flex = M.norm(np.cross(self.fd, self.pn))            # bends the fingers into the palm
        # last phalanges point along the previous bone, a little more bent
        self.tipd = [M.norm(j[2] - j[1]) for j in self.J]
        self.poses = {}

    def chain(self, f, rots):
        """Joints after extra world rotations of the three phalanges (each carries the next): heads, rotations, tip direction."""
        J, R, P = self.J[f], np.eye(3), [self.J[f][0]]
        Rs = []
        for k in range(3):
            R = R @ rots[k]                  # rots[k] is given in the unrotated frame of the previous phalanx
            Rs.append(R)
            nxt = J[k + 1] if k < 2 else J[2] + self.tipd[f] * LEN[f]
            P.append(P[-1] + R @ (nxt - J[k]))
        return P, Rs

    def bend(self, f, a, b, c, spread=0.0):
        ax = self.flex
        r = [rv(ax * math.radians(a)) @ rv(self.pn * math.radians(spread)), rv(ax * math.radians(b)), rv(ax * math.radians(c))]
        return self.chain(f, r)

    def pad(self, f, P, Rs, u=0.55):
        n = Rs[2] @ self.padn[f]
        return P[2] + (P[3] - P[2]) * u + n * RAD[f], n

    @property
    def padn(self):
        if not hasattr(self, "_pn"):
            self._pn = []
            for f in range(5):
                d = self.tipd[f]
                if f:
                    n = self.pn - (self.pn @ d) * d
                else:                          # the pad of the thumb looks at the fingers
                    v = (self.J[1][1] + self.J[1][2]) / 2 - self.J[0][2]
                    n = v - (v @ d) * d
                self._pn.append(M.norm(n))
        return self._pn

    def thumb_to(self, target, normal, k_n=0.010, tw=0.0):
        """Finds how the thumb must turn so that its pad lies on target and looks against `normal`."""
        ax2 = M.norm(np.cross(self.tipd[0], self.padn[0]))
        x = np.zeros(5)
        lim = np.array([1.1, 1.1, 1.1, 0.9, 1.1])

        def f(x):
            P, R = self.chain(0, [rv(x[:3]), rv(ax2 * x[3]), rv(ax2 * x[4])])
            p, n = self.pad(0, P, R)
            return np.concatenate([(p - target) * 60, (n + normal) * k_n * 60, x[:3] * 0.05, np.minimum(0, x[3:]) * 1.0, x[3:] * 0.04])
        for _ in range(60):
            r = f(x)
            Jm = np.stack([(f(x + np.eye(5)[i] * 1e-4) - r) / 1e-4 for i in range(5)], 1)
            x = np.clip(x - np.linalg.solve(Jm.T @ Jm + 2e-3 * np.eye(5), Jm.T @ r), -lim, lim)
        P, R = self.chain(0, [rv(x[:3]), rv(ax2 * x[3]), rv(ax2 * x[4])])
        p, n = self.pad(0, P, R)
        return P, R, p, n

    def solve(self, name):
        if name in self.poses:
            return self.poses[name]
        fing = {}
        spot = None
        if name in ("pinch", "wallet", "fan", "glass"):
            gap = {"pinch": 0.0012, "fan": 0.0014, "wallet": 0.018, "glass": 0.060}[name]
            B = {"pinch": ((30, 38, 16), (36, 44, 20), (52, 60, 28), (60, 66, 32)), "fan": ((22, 30, 12), (24, 32, 14), (30, 36, 18), (38, 42, 20)),
                 "wallet": ((26, 34, 14), (26, 34, 14), (28, 36, 16), (32, 40, 18)), "glass": ((14, 26, 14), (16, 28, 16), (20, 32, 18), (26, 34, 20))}[name]
            best = None
            for k in np.arange(1.0, 2.25, 0.05):          # bend the fingers until the thumb really meets them
                for f in range(1, 5):
                    fing[f] = self.bend(f, *[q * (k if f < 3 else min(k, 1.35)) for q in B[f - 1]])
                pi, ni = self.pad(1, *fing[1], 0.50)
                pm, nm = self.pad(2, *fing[2], 0.50)
                c, n = (pi * 0.6 + pm * 0.4), M.norm(ni * 0.6 + nm * 0.4)
                P, R, p, tn = self.thumb_to(c + n * gap, n)
                e = float(np.linalg.norm(p - c - n * gap))
                if best is None or e < best[0] - 0.0004:
                    best = (e, k, dict(fing), c, n, P, R, p, pi, ni)
                if e < 0.0012:
                    break
            e, k, fing, c, n, P, R, p, pi, ni = best
            fing[0] = (P, R)
            ax = M.norm(fing[1][0][3] - fing[1][0][2] + fing[2][0][3] - fing[2][0][2])
            ax = M.norm(ax - (ax @ n) * n)
            spot = (c + n * gap / 2, ax, n, float(np.linalg.norm(p - c - n * gap)))
        elif name in ("key", "keyfan"):         # the way people hand a note over: a loose fist, the thumb on top, the note goes forward
            gap = 0.0014 if name == "key" else 0.0022
            best = None
            for k in np.arange(0.80, 1.16, 0.04):
                for f, b in zip(range(1, 5), ((60, 74, 36), (66, 80, 40), (70, 84, 42), (72, 86, 44))):
                    fing[f] = self.bend(f, *[q * k for q in b])
                for u in (0.15, 0.40, 0.65):
                    J = fing[1][0]
                    c = J[1] + (J[2] - J[1]) * u + self.sd * 0.0095
                    P, R, p, tn = self.thumb_to(c + self.sd * gap, self.sd)
                    e = float(np.linalg.norm(p - c - self.sd * gap)) + 0.003 * (1 + float(tn @ self.sd))
                    if best is None or e < best[0]:
                        best = (e, k, u, dict(fing), c, P, R, p)
            e, k, u, fing, c, P, R, p = best
            fing[0] = (P, R)
            spot = (c + self.sd * gap / 2, self.fd, self.sd, float(np.linalg.norm(p - c - self.sd * gap)))
        elif name == "open":                    # palm up, waiting
            for f, b in zip(range(1, 5), ((-8, -4, -2), (-7, -4, -2), (-5, -2, 0), (-2, 0, 0))):
                fing[f] = self.bend(f, *b, spread=(4, 1, -2, -6)[f - 1] * (1 if (np.cross(self.fd, self.sd) @ self.pn) > 0 else -1))
            fing[0] = self.chain(0, [rv(self.fd * 0.0 + np.cross(M.norm(self.J[0][1] - self.J[0][0]), self.sd) * 0.30), np.eye(3), np.eye(3)])
        elif name == "cup":                     # coins lie in it
            for f, b in zip(range(1, 5), ((22, 26, 10), (24, 28, 12), (28, 32, 14), (34, 36, 16))):
                fing[f] = self.bend(f, *b)
            fing[0] = self.chain(0, [rv(self.pn * 0.0), np.eye(3), np.eye(3)])
        elif name == "fist":
            for f, b in zip(range(1, 5), ((58, 78, 42), (62, 82, 44), (66, 84, 46), (70, 84, 46))):
                fing[f] = self.bend(f, *b)
            P1 = fing[1][0]
            P2 = fing[2][0]
            n = M.norm(fing[1][1][1] @ (-self.pn))
            P, R, p, tn = self.thumb_to((P1[1] + P1[2]) / 2 * 0.5 + (P2[1] + P2[2]) / 2 * 0.5 + n * 0.010, n)
            fing[0] = (P, R)
        elif name == "cig":                     # cigarette between the straight index and middle finger
            for f, b in zip(range(1, 5), ((14, 12, 6), (18, 14, 8), (52, 58, 26), (60, 64, 30))):
                fing[f] = self.bend(f, *b, spread=(0, 0, 0, 0)[f - 1])
            fing[0] = self.chain(0, [rv(np.cross(M.norm(self.J[0][1] - self.J[0][0]), -self.sd) * 0.10), np.eye(3), np.eye(3)])
            a, b = fing[1][0], fing[2][0]
            c = (a[2] + b[2]) / 2
            out = M.norm(np.cross(M.norm(a[3] - a[1]), M.norm(a[2] - b[2])))
            out = out if out @ self.pn < 0 else -out       # the burning end looks away from the palm
            spot = (c, out, M.norm(a[2] - b[2]), 0.0)
        R = self.act.rest
        L = {}
        for f, (P, Rs) in fing.items():
            pr = f"{self.s} Hand"
            Wp = R[pr]
            for k, bn in enumerate((f"{self.s} Finger{f}", f"{self.s} Finger{f}1", f"{self.s} Finger{f}2")):
                Wb = Rs[k] @ R[bn]
                L[bn] = M.m2q((Wp.T @ Wb)[None])
                Wp = Wb
        # the place of the thing, in the frame of the hand bone
        T = None
        if spot is not None:
            c, ax, n, err = spot
            T = (R[f"{self.s} Hand"].T @ (c - self.h), M.m2q((R[f"{self.s} Hand"].T @ np.stack([ax, np.cross(n, ax), n], 1))[None]), err)
        self.poses[name] = (L, T)
        return self.poses[name]

    def wrist(self, how, spot, fing, palm):
        """Where the wrist must be so that the held thing (or the middle of the palm / of the fist) is at `spot`, the fingers
        look along `fing` and the palm along `palm`. All (n, 3)."""
        R = self.act.rest[f"{self.s} Hand"]
        if how == "palm":
            c = self.palm()[0]
        elif how == "fist":
            c = R.T @ (self.fd * 0.075 + self.pn * 0.030)
        else:
            c = self.solve(how)[1][0]
        v = R @ c * self.act.s
        f = M.norm(fing)
        p = M.norm(palm - (palm * f).sum(1, keepdims=True) * f)
        h = 1.0 if np.cross(self.fd, self.pn) @ self.sd > 0 else -1.0
        return spot - f * (v @ self.fd) - p * (v @ self.pn) - np.cross(f, p) * (h * (v @ self.sd))

    def palm(self, fw=0.055, up=0.0, side=0.0):
        """A place lying on the palm: (point, orientation) in the frame of the hand bone; z looks out of the palm."""
        R = self.act.rest[f"{self.s} Hand"]
        c = self.fd * fw + self.pn * (0.0225 + up) + self.sd * side
        return R.T @ c, M.m2q((R.T @ np.stack([self.fd, np.cross(self.pn, self.fd), self.pn], 1))[None])
