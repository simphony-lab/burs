"""Timing of the film (no Blender needed): when each line is said, when each action happens, and which moments are cut out
(jump cuts). Everything lives in scene time; `cuts` are pieces of scene time that never reach the screen or the sound."""
import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINES = json.load(open(os.path.join(HERE, "data", "lines.json")))
ALIGN = json.load(open(os.path.join(HERE, "data", "align.json")))
FPS = 24


def D(lid):
    return LINES[lid]["duration"]


def word(lid, text, n=0):
    """Start of the n-th occurrence of a word (part) in a line, seconds from the start of the line."""
    s = "".join(c[0] for c in ALIGN[lid]).lower()
    i = -1
    for _ in range(n + 1):
        i = s.index(text.lower(), i + 1)
    return ALIGN[lid][i][1]


def silences(lid, least=0.16):
    """Pauses inside a line: [(from, to)] seconds from its start."""
    L = [c for c in ALIGN[lid] if c[0].isalpha()]
    return [(a[2], b[1]) for a, b in zip(L, L[1:]) if b[1] - a[2] >= least]


class Plan:
    def __init__(self, name, start=0.8):
        self.name, self.t = name, start
        self.cues, self.ev, self.cuts = {}, {}, []

    def line(self, lid, gap=0.35):
        t0 = self.t + gap
        self.cues[lid] = (t0, t0 + D(lid))
        self.t = t0 + D(lid)
        return self.cues[lid]

    def at(self, lid, t0):
        """A line spoken over the action: does not move the clock."""
        self.cues[lid] = (t0, t0 + D(lid))
        return self.cues[lid]

    def wait(self, dt):
        self.t += dt
        return self.t

    def mark(self, name, dt=0.0):
        self.ev[name] = self.t + dt
        return self.ev[name]

    def cut(self, t, dt):
        """Jump cut: dt seconds from t disappear (whole frames)."""
        a = round(t * FPS)
        b = a + max(3, round(dt * FPS))
        self.cuts.append((a / FPS, b / FPS))

    def cut_in(self, lid, least=0.2, keep=0.10, n=9):
        """Jump cuts in the pauses inside a line."""
        t0 = self.cues[lid][0]
        for a, b in sorted(silences(lid, least), key=lambda q: q[0] - q[1])[:n]:
            if b - a - keep > 0.11:
                self.cut(t0 + a + keep * 0.6, b - a - keep)

    @property
    def frames(self):
        return int(round(self.length * FPS))

    # ------------------------------------------------ edited time
    def kept(self):
        """[(first frame, last frame)] 1-based, what is really shown."""
        out, f = [], 1
        for a, b in sorted(self.cuts):
            i, j = round(a * FPS) + 1, round(b * FPS)
            assert i > f, (self.name, "cuts overlap", a, b)
            out.append((f, i - 1))
            f = j + 1
        out.append((f, self.frames))
        return out

    def edit(self, t):
        """Scene time -> time on the screen; None inside a cut."""
        d = 0.0
        for a, b in sorted(self.cuts):
            if t >= b:
                d += b - a
            elif t > a:
                return None
        return t - d

    def check(self):
        for a, b in self.cuts:
            for lid, (t0, t1) in self.cues.items():
                for x, y in [(c[1], c[2]) for c in ALIGN[lid] if c[0].isalpha()]:
                    assert not (t0 + x < b - 0.005 and t0 + y > a + 0.005), f"{self.name}: cut {a:.2f}-{b:.2f} goes through {lid}"


# one pupil pays: seconds from the first movement to the moment the money changes hands / is in the pocket
def pay_len(dig=1.0, count=0.8):
    e = 0.60 + dig + 0.60 + count + 0.62
    return e, e + 0.34 + 0.80 + 0.55 + 0.65


def scene1():
    p = Plan("s1", 1.5)
    p.line("s1_01", 0.0)
    p.line("s1_02", 0.55)
    p.line("s1_03", 0.45)
    p.mark("think", 0.1)
    p.line("s1_04", 1.0)
    p.mark("a_end", 0.35)
    p.line("s1_05", 0.95)
    p.cut_in("s1_05", 0.22, 0.10)
    p.line("s1_06", 0.45)
    p.mark("freeze", 0.05)
    p.line("s1_07", 2.25)
    p.mark("silence")
    p.line("s1_08", 2.0)
    p.line("s1_09", 1.0)
    p.mark("c_end", 0.35)
    p.line("s1_10", 0.8)
    p.line("s1_11", 0.45)
    p.mark("d_end", 0.25)
    p.mark("hat", 2.0)
    p.wait(2.0 + 2.05)
    p.cut(p.ev["d_end"] + 1.10, 0.42)
    p.line("s1_12", 0.0)
    p.line("s1_13", 1.0)
    p.mark("leave", 0.05)
    p.line("s1_14", 1.35)
    p.line("s1_15", 1.1)
    p.cut(p.cues["s1_13"][1] + 0.75, 0.40)
    p.cut(p.cues["s1_14"][1] + 0.40, 0.42)
    p.length = p.t + 4.4
    p.cut(p.t + 0.35, 0.5)
    return p


def scene2():
    p = Plan("s2", 0.0)
    p.mark("push", 1.25)
    p.t = 2.55
    p.line("s2_01", 0.0)
    p.line("s2_02", 0.45)
    p.mark("shut", -0.9)
    p.line("s2_03", 0.55)
    p.mark("go", -0.2)
    p.line("s2_04", 1.55)
    p.line("s2_05", 0.55)
    p.cut(p.cues["s2_03"][1] + 0.30, 0.45)
    p.cut(p.cues["s2_03"][1] + 1.05, 0.33)
    p.cut(p.cues["s2_04"][1] + 0.12, 0.29)
    p.length = p.t + 3.6
    p.cut(p.t + 0.9, 0.42)
    return p


def scene3():
    p = Plan("s3", 0.0)
    p.mark("walk1", 1.0)
    p.t = 7.2
    p.cut(3.9, 0.55)
    p.line("s3_01", 0.0)
    p.line("s3_02", 0.75)
    p.line("s3_03", 0.6)
    p.line("s3_04", 1.0)
    p.line("s3_05", 0.9)
    p.mark("pay1", 0.25)
    p.wait(0.25 + 11.4)
    p.cut(p.ev["pay1"] + 1.35, 0.38)
    p.cut(p.ev["pay1"] + 4.45, 0.42)
    p.cut(p.ev["pay1"] + 6.75, 0.46)
    p.cut(p.ev["pay1"] + 9.60, 0.38)
    p.line("s3_06", 0.0)
    p.line("s3_07", 0.7)
    p.mark("walk2", 0.35)
    p.cut(p.ev["walk2"] + 1.25, 0.5)
    p.wait(4.0)
    p.line("s3_08", 0.0)
    p.line("s3_09", 0.6)
    p.mark("pay2", -0.2)
    p.at("s3_10", p.ev["pay2"] + 1.75)
    p.wait(8.0)
    p.cut(p.ev["pay2"] + 0.95, 0.42)
    p.cut(p.ev["pay2"] + 3.60, 0.46)
    p.cut(p.ev["pay2"] + 5.05, 0.42)
    p.cut(p.ev["pay2"] + 6.60, 0.42)
    p.line("s3_11", 0.0)
    p.line("s3_12", 0.45)
    p.mark("walk3", 0.05)
    p.mark("hide", 1.25)
    p.wait(3.4)
    p.mark("pay3a", -0.2)
    p.wait(3.3)
    p.line("s3_13", 0.0)
    p.line("s3_14", 1.5)
    p.line("s3_15", 1.7)
    p.cut_in("s3_15", 0.25)
    p.mark("pay3", 0.5)
    p.wait(6.0)
    p.cut(p.ev["pay3"] + 1.25, 0.46)
    p.line("s3_16", 0.0)
    p.mark("away", 0.1)
    p.line("s3_17", 1.75)
    p.mark("heard", -0.35)
    p.line("s3_18", 2.1)
    p.mark("press")
    p.line("s3_19", 2.4)
    p.line("s3_20", 1.9)
    p.mark("walk4", 0.7)
    p.line("s3_21", 2.1)
    p.line("s3_22", 0.45)
    p.line("s3_23", 0.7)
    p.cut(p.ev["walk4"] + 1.0, 0.46)
    p.cut(p.cues["s3_22"][1] + 0.12, 0.42)
    p.length = p.t + 1.9
    return p


def scene4():
    p = Plan("s4", 1.0)
    p.line("s4_01", 0.0)
    p.line("s4_02", 0.9)
    p.line("s4_03", 0.8)
    p.mark("bob_in", -0.6)
    p.wait(2.2)
    p.line("s4_04", 0.0)
    p.line("s4_05", 1.1)
    p.line("s4_06", 1.2)
    p.line("s4_07", 0.9)
    p.line("s4_08", 0.9)
    p.line("s4_09", 1.0)
    p.mark("flare", 0.25)
    p.line("s4_10", 0.35)
    p.line("s4_11", 0.05)
    p.line("s4_12", 0.7)
    p.mark("hush")
    p.line("s4_13", 2.4)
    p.mark("take", 0.35)
    tk = p.ev["take"]
    p.wait(0.35 + 17.6)
    p.cut(tk + 2.35, 0.42)
    p.cut(tk + 6.20, 0.42)
    p.cut(tk + 10.55, 0.42)
    p.cut(tk + 14.35, 0.38)
    p.line("s4_14", 0.0)
    p.line("s4_15", 0.9)
    p.line("s4_16", 0.5)
    p.mark("wallet", 0.1)
    p.line("s4_17", 1.6)
    p.mark("off", 0.2)
    p.length = p.t + 6.8
    p.cut(p.t + 1.3, 0.46)
    return p


def scene5():
    p = Plan("s5", 1.4)
    p.mark("walk", -1.2)
    p.line("s5_01", 0.0)
    p.line("s5_02", 0.7)
    p.line("s5_03", 0.65)
    p.mark("pan", 0.2)
    p.wait(4.7)
    p.cut(p.ev["pan"] + 1.7, 0.55)
    p.cut(p.ev["pan"] + 3.0, 0.5)
    p.mark("arrive", -0.3)
    p.line("s5_04", 0.3)
    p.mark("pay", 0.25)
    p.wait(8.2)
    p.cut(p.ev["pay"] + 1.35, 0.42)
    p.cut(p.ev["pay"] + 4.25, 0.46)
    p.cut(p.ev["pay"] + 6.40, 0.42)
    p.line("s5_05", 0.0)
    p.line("s5_06", 0.75)
    p.line("s5_07", 0.9)
    p.mark("bell", 0.75)
    p.wait(6.4)
    p.line("s5_08", 0.0)
    p.line("s5_09", 0.9)
    p.line("s5_10", 1.1)
    p.mark("exit", 0.35)
    p.length = p.t + 7.6
    p.cut(p.t + 2.4, 0.55)
    p.cut(p.t + 4.4, 0.5)
    return p


SCENES = {"s1": scene1, "s2": scene2, "s3": scene3, "s4": scene4, "s5": scene5}
ORDER = ["s1", "s2", "s3", "s4", "s5"]


def all_plans():
    return {k: SCENES[k]() for k in ORDER}


if __name__ == "__main__":
    tot = say = 0
    for k, p in all_plans().items():
        p.check()
        L = sum(b - a + 1 for a, b in p.kept()) / FPS
        s = sum(D(l) for l in p.cues)
        tot, say = tot + L, say + s
        print(k, f"scene {p.length:5.1f}s  shown {L:5.1f}s  speech {s / L:4.0%}  jump cuts {len(p.cuts)}")
    print(f"total {tot:.1f}s = {tot / 60:.1f} min, {int(tot * FPS)} frames, speech {say / tot:.0%}")
