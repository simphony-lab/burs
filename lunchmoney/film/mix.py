"""Sound of the film: cleaned dialogue takes + rooms + ambience + foley placed from the animation (data/events_*.json).

    python mix.py <out.wav>            whole film with cards;  python mix.py <out.wav> s4   one scene
    LM_VOICE=0 python mix.py <out.wav>   everything except the voices, for a new dub"""
import json
import math
import os
import subprocess
import sys
import wave
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plan as P  # noqa: E402

A = os.path.join(os.path.dirname(HERE), "audio")
DATA = os.path.join(os.path.dirname(HERE), "data")
SR, FPS = 48000, P.FPS
TITLE, ENDCARD = 3.0, 3.5
LEAD = 0.03
LINES = P.LINES
DUB = json.load(open(os.path.join(DATA, "dub.json")))
VOICE = os.environ.get("LM_VOICE", "1") != "0"
SCENE_AMB = {"s1": ("amb_yard", -15.0), "s2": ("amb_lobby", -15.5), "s3": ("amb_canteen", -14.5), "s4": ("amb_corridor", -17.0),
             "s5": ("amb_canteen", -14.0)}
ROOM = {"s1": None, "s2": (0.95, 0.20), "s3": (0.80, 0.17), "s4": (0.75, 0.17), "s5": (0.85, 0.18)}     # rt60, wet


def load(path, fx=None):
    cmd = ["ffmpeg", "-v", "error", "-i", path] + (["-af", fx] if fx else []) + ["-f", "f32le", "-ac", "1", "-ar", str(SR), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, "<f4").astype(np.float32)


def db(x):
    return 10 ** (x / 20)


def rms(x):
    return float(np.sqrt(np.mean(np.square(x)) + 1e-12))


def loud(x):
    """Level of the voiced parts only."""
    w = int(0.03 * SR)
    m = len(x) // w
    e = np.sqrt(np.mean(x[:m * w].reshape(m, w) ** 2, 1) + 1e-12)
    return float(np.sqrt(np.mean(np.sort(e)[int(m * 0.5):] ** 2)))


def band(x, lo=None, hi=None):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = np.ones(len(f))
    if lo:
        g *= 1 / np.sqrt(1 + (lo / np.maximum(f, 1)) ** 6)
    if hi:
        g *= 1 / np.sqrt(1 + (f / hi) ** 4)
    return np.fft.irfft(X * g, len(x)).astype(np.float32)


def room(rt, seed):
    """Stereo impulse response: a few early reflections and a tail that gets duller with time."""
    r = np.random.default_rng(seed)
    n = int(SR * rt * 1.1)
    t = np.arange(n) / SR
    out = []
    for ch in range(2):
        x = r.normal(0, 1, n)
        lo = band(x, 180, 1800) * np.exp(-6.9 * t / rt)
        hi = band(x, 1800, 6500) * np.exp(-6.9 * t / (rt * 0.55))
        ir = (lo + 0.75 * hi) * np.clip(t / 0.012, 0, 1)
        for d, g in ((0.0071, 0.7), (0.0113, 0.55), (0.0192, 0.45), (0.0277, 0.32), (0.0390, 0.25)):
            ir[int((d + ch * 0.0009) * SR)] += g * 4.5
        ir = np.concatenate([np.zeros(int(0.004 * SR)), ir])
        out.append(ir / np.sqrt(np.sum(ir ** 2)))
    return np.stack(out).astype(np.float32)


def conv(x, ir):
    n = len(x) + len(ir) - 1
    N = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, N) * np.fft.rfft(ir, N), N)[:n].astype(np.float32)


def pan2(p):
    a = (max(-1.0, min(1.0, p)) + 1) * math.pi / 4
    return math.cos(a) * 1.189, math.sin(a) * 1.189


def onsets(x, gap=0.26):
    """Cuts a recording of a walk into single steps."""
    w = int(0.008 * SR)
    m = len(x) // w
    e = np.sqrt(np.mean(x[:m * w].reshape(m, w) ** 2, 1))
    e = np.convolve(e, np.ones(5) / 5, "same")
    th = np.percentile(e, 60) * 1.25
    pk = [i for i in range(3, m - 3) if e[i] > th and e[i] == e[max(0, i - 14):i + 15].max()]
    keep = []
    for i in pk:
        if not keep or (i - keep[-1]) * w / SR > gap:
            keep.append(i)
    out = []
    for i in keep:
        a, b = max(0, i * w - int(0.055 * SR)), min(len(x), i * w + int(0.21 * SR))
        s = x[a:b].copy()
        f = int(0.012 * SR)
        s[:f] *= np.linspace(0, 1, f)
        g = int(0.09 * SR)
        s[-g:] *= np.linspace(1, 0, g) ** 1.5
        out.append(s / (np.abs(s).max() + 1e-6))
    return out


def loop(a, n, fade=2.0):
    out, f, pos = np.zeros(n, np.float32), int(min(fade * SR, len(a) // 3)), 0
    while pos < n:
        s = a.copy()
        if pos:
            s[:f] *= np.sqrt(np.linspace(0, 1, f))
        s[-f:] *= np.sqrt(np.linspace(1, 0, f))
        m = min(len(s), n - pos)
        out[pos:pos + m] += s[:m]
        pos += len(s) - f
    return out


SFX = {}


def sfx(name):
    if name not in SFX:
        x = band(load(os.path.join(A, "sfx", name + ".mp3")), 45, 12000)
        SFX[name] = x
    return SFX[name]


def hit(name, peak=1.0, t0=0.0, dur=None):
    x = sfx(name)[int(t0 * SR):]
    if dur:
        x = x[:int(dur * SR)].copy()
        f = min(len(x), int(0.08 * SR))
        x[-f:] *= np.linspace(1, 0, f)
    return x / (np.abs(x).max() + 1e-6) * peak


def cut(x, i, dur):
    i = max(0, int(i))
    x = x[i:i + int(dur * SR)].copy()
    f = min(len(x), int(0.06 * SR))
    x[-f:] *= np.linspace(1, 0, f)
    return x


def splice(x, keep, xf=0.012):
    """Only the frames that are shown, one after another; short crossfades instead of clicks."""
    out, k = [], int(xf * SR)
    for j, (a, b) in enumerate(keep):
        i0, i1 = (a - 1) * SR // FPS, b * SR // FPS
        y = x[:, i0:i1].copy()
        if j and k:
            p0 = keep[j - 1][1] * SR // FPS
            w = np.linspace(0, 1, k)
            y[:, :k] = y[:, :k] * np.sqrt(w) + x[:, p0:p0 + k] * np.sqrt(1 - w)
        out.append(y)
    out.append(np.zeros((x.shape[0], 3 * SR), np.float32))
    e = keep[-1][1] * SR // FPS                          # what still sounds after the last frame
    t = x[:, e:e + 3 * SR]
    out[-1][:, :t.shape[1]] = t
    return np.concatenate(out, 1).astype(np.float32)


def attack(x, k=0.35):
    """Index where the sound really starts."""
    e = np.abs(x)
    return int(np.argmax(e > e.max() * k))


def scene_mix(name):
    p = P.SCENES[name]()
    n = int(round(p.frames / FPS * SR))
    buf = np.zeros((2, n + 3 * SR), np.float32)      # dialogue + foley, dry
    send = np.zeros((2, n + 3 * SR), np.float32)     # to the room
    ev = json.load(open(os.path.join(DATA, f"events_{name}.json")))
    where = {(w, round(t, 2)): (d, r, f) for w, v in ev["lines"].items() for t, d, r, f in v}
    r = np.random.default_rng(zlib.crc32(name.encode()))

    def put(x, t, pan=0.0, g=1.0, wet=1.0, buf=buf, send=send):
        i = int(t * SR)
        if i < 0:
            x, i = x[-i:], 0
        x = x[:max(0, buf.shape[1] - i)] * g
        l, q = pan2(pan)
        buf[0, i:i + len(x)] += x * l
        buf[1, i:i + len(x)] += x * q
        send[0, i:i + len(x)] += x * l * wet
        send[1, i:i + len(x)] += x * q * wet

    ref = 0.085                                       # level of a voice at 2 m
    keep = p.kept()                                   # voices are laid on the finished cut: a jump cut never goes through a word
    n1 = sum(b - a + 1 for a, b in keep) * SR // FPS
    vbuf, vsend, duck = np.zeros((2, n1 + 3 * SR), np.float32), np.zeros((2, n1 + 3 * SR), np.float32), np.zeros(n1 + 3 * SR, np.float32)
    for lid, (t0, t1) in p.cues.items() if VOICE else ():
        x = load(os.path.join(A, "lines4", lid + ".flac"),
                 "highpass=f=75,equalizer=f=260:t=q:w=1.1:g=-1.5,equalizer=f=3200:t=q:w=1.2:g=1.2,"
                 "acompressor=threshold=-22dB:ratio=2.2:attack=8:release=140:makeup=1")
        x = x * (ref / loud(x))
        who = LINES[lid]["who"]
        d, side, front = where.get((who, round(t0, 2)), (2.3, 0.0, 1.0))
        g = float(np.clip((2.2 / d) ** 0.42, 0.72, 1.18))
        if front < 0.2:                               # the speaker is behind the camera
            x, g = band(x, None, 7000), g * 0.92
        q = DUB[lid]["film"]
        put(x, q - LEAD, side * 0.45, g, 0.8 + 0.14 * min(d, 6), vbuf, vsend)
        a, b = int(max(0, q - 0.12) * SR), int((q + DUB[lid]["duration"] + 0.1) * SR)
        duck[a:b] = 1
    # ---- footsteps from the animation
    outdoor = name == "s1"
    st = onsets(sfx("snow_steps" if outdoor else "floor_steps"))
    voice = {}
    for t, who, s, d, side, front, main in sorted(ev["steps"]):
        if d > 9:
            continue
        g = 0.115 * (1.15 if main else 0.75) * min(1.4, (2.4 / max(d, 0.8)) ** 1.1) * (1.0 if front > 0 else 0.75) * (0.8 if outdoor else 0.62)
        k = voice.setdefault(who, int(r.integers(len(st))))
        x = st[(k + int(r.integers(4)) * 3 + (s == "L")) % len(st)]
        sp = 1 + r.uniform(-0.06, 0.06)
        x = np.interp(np.arange(0, len(x) - 1, sp), np.arange(len(x)), x).astype(np.float32)
        put(x, t - 0.055 + r.uniform(-0.01, 0.01), side * 0.7, g * r.uniform(0.75, 1.15), 0.7)
    # ---- actions, all of them taken from the animation
    acts = ev["acts"]
    pays = {w: x for k, t, w, x, *_ in acts if k == "money"}
    first = lambda x, dur, pre=0.012: cut(x, attack(x) - int(pre * SR), dur)
    e = p.ev
    mi = 0
    for kind, t, who, extra, d, side, front in acts:
        if d > 11:
            continue
        g = min(1.25, (2.2 / max(d, 0.9)) ** 0.8) * (1.0 if front > -0.2 else 0.8)
        sd = side * 0.6
        if kind == "dig":
            coin = pays.get(who) in ("coins", "mix")
            put(hit("coins_dig" if coin else "pocket1", t0=float(r.uniform(0, 0.25)), dur=float(extra) + 0.25), t - 0.05, sd, (0.085 if coin else 0.075) * g, 0.6)
        elif kind == "money":
            mi += 1
            if extra == "coins":
                x = hit("coins_drop")
                put(x, t + 0.09 - attack(x) / SR, sd, 0.13 * g, 0.7)
            else:
                x = hit(("money1", "money2")[mi % 2])
                put(x, t + 0.12 - attack(x) / SR, sd, 0.13 * g, 0.7)
        elif kind == "sweep":
            x = hit("money2")
            put(x, t + 0.05 - attack(x) / SR, sd, 0.12 * g, 0.7)
        elif kind == "stash":
            put(hit("pocket2"), t - 0.15, sd, 0.065 * g, 0.6)
            if extra == "coins":
                put(hit("coins_dig", dur=0.6), t, sd, 0.045 * g, 0.6)
        elif kind == "pat1":
            put(first(hit("cloth_pat"), 0.24), t, sd, 0.13 * g, 0.7)
        elif kind == "lighter":
            x = hit("lighter")
            k = int(np.argmax(np.abs(x[int(0.15 * SR):int(1.4 * SR)]))) + int(0.15 * SR)
            put(x, t + 0.05 - k / SR, sd, 0.15 * g, 0.8)
        elif kind == "inhale":
            put(hit("smoke_in"), t, sd, 0.055 * g * float(extra), 0.7)
        elif kind == "chair":
            x = hit(("chair1", "chair2", "chair3")[int(extra) % 3])
            put(x, t + 0.03 - attack(x, 0.2) / SR, sd, 0.12 * g, 1.2)
        elif kind == "wipe":
            put(hit("napkin", dur=float(extra)), t, sd, 0.045 * g)
        elif kind == "tray":
            put(hit("tray"), t - 0.05, sd, 0.10 * g, 1.1)
        elif kind == "wallet":
            put(hit("wallet"), t - 0.1, sd, 0.13 * g)
        elif kind in ("slam1", "slam2"):
            x = hit("locker_bounce" if kind == "slam1" else "locker_slam")
            put(x, t - attack(x, 0.6) / SR, sd, (0.27 if kind == "slam1" else 0.42) * g, 1.3)
        elif kind == "knock":
            put(first(hit("knock_in"), 0.42), t, sd, 0.22 * g * float(r.uniform(0.8, 1.1)), 1.0)
        elif kind == "plank":
            put(hit("plank_take"), t - 0.1, sd, 0.15 * g)
        elif kind == "wedge":
            x = hit("plank_wedge")
            put(x, t - attack(x, 0.5) / SR, sd, 0.25 * g, 1.1)
        elif kind == "kick":
            x = hit("plank_kick")
            put(x, t - attack(x, 0.6) / SR, sd, 0.32 * g, 1.2)
        # the hat gets no sound on purpose
    if name == "s1":
        for t in (43.0, 47.4, 51.2):
            put(hit("bar"), t, 0.4, 0.016)
    if name == "s2":
        put(hit("bell"), 0.0, 0.35, 0.10, 1.6)
        put(hit("door"), e["push"] - 0.12, 0.15, 0.17, 1.2)
        x = hit("locker_hit")
        put(band(x, None, 900), e["shut"] + 0.93 - attack(x) / SR, 0.0, 0.17, 1.4)
    if name == "s3":
        for t, sd in ((6.0, -0.7), (18.5, 0.75), (39.0, -0.6), (64.0, 0.6), (90.0, -0.4)):
            put(hit("chairs"), t, sd, 0.035, 1.5)
    if name == "s4":
        tk = e["take"]
        x = hit("locker_open")
        put(x, tk + 1.95 - attack(x, 0.3) / SR, -0.3, 0.13, 1.1)
        for t, n, t0, g in ((0.30, "scuffle", 0.0, 0.17), (1.10, "struggle", 1.35, 0.13), (2.55, "scuffle", 0.4, 0.15), (3.30, "cloth", 0.0, 0.12), (3.75, "struggle", 1.35, 0.14), (4.60, "scuffle", 0.0, 0.17),
                            (5.70, "cloth", 0.2, 0.13), (6.90, "cloth", 0.0, 0.09), (7.70, "scuffle", 0.6, 0.10), (9.55, "cloth", 0.1, 0.12), (10.70, "struggle", 1.4, 0.12)):
            put(hit(n, t0=t0), tk + t, -0.2, g, 1.0)
        for t in (0.45, 3.60, 4.60, 5.65, 6.60, 7.05, 8.25):
            put(first(hit("cloth_pat"), 0.25), tk + t, -0.2, 0.15, 0.9)
        for t, g in ((4.75, 0.17), (5.80, 0.15), (6.75, 0.22)):
            x = hit("locker_hit")
            put(x, tk + t - attack(x) / SR, -0.2, g, 1.1)
        put(hit("wallet"), e["wallet"] + 0.45, 0.2, 0.11)
    if name == "s5":
        put(hit("bell"), e["bell"], 0.2, 0.13, 1.7)
        x = hit("leaving").copy()
        x *= np.interp(np.arange(len(x)) / SR, [0, 1.2, 7.0, len(x) / SR], [0, 1, 0.8, 0])
        put(x, e["bell"] + 0.6, -0.25, 0.15, 1.2)
        put(np.roll(x, 3 * SR), e["bell"] + 0.9, 0.45, 0.11, 1.2)
        put(hit("leaving", t0=5.0, dur=5.5), e["exit"] + 1.6, 0.3, 0.06, 1.3)
    # ---- the jump cuts: the same pieces go away as in the picture
    n = n1
    buf, send = splice(buf, keep), splice(send, keep)
    k = min(buf.shape[1], vbuf.shape[1])
    buf[:, :k] += vbuf[:, :k]
    send[:, :k] += vsend[:, :k]
    duck = np.pad(duck, (0, max(0, buf.shape[1] - len(duck))))[:buf.shape[1]]
    # ---- room
    out = buf.copy()
    if ROOM[name]:
        rt, wet = ROOM[name]
        ir = room(rt, 3)
        for c in range(2):
            m = 0.7 * send[c] + 0.3 * send[1 - c]
            w = conv(m, ir[c])[:out.shape[1]]
            out[c] += w * wet
    else:                                             # yard: only the slap from the school wall
        for dly, g, c in ((0.0135, 0.10, 0), (0.031, 0.07, 0), (0.058, 0.04, 1)):
            k = int(dly * SR)
            out[c, k:] += band(send.mean(0), 200, 5000)[:-k] * g
    # ---- ambience, two different places of the recording left and right, a little lower under speech
    amb, lev = SCENE_AMB[name]
    a = band(sfx(amb), 60 if not outdoor else 110, 9000)
    b1, b2 = loop(a, out.shape[1]), loop(np.roll(a, len(a) // 2 + 7777), out.shape[1])
    k = int(0.35 * SR)
    dk = np.convolve(np.pad(duck, (k // 2, k - k // 2 - 1), "edge")[::1], np.ones(k) / k, "valid")[:len(duck)] if False else smooth(duck, k)
    g = ref * db(lev) / rms(b1) * (1 - 0.28 * dk) * 1.4
    if name == "s4":                                  # he shouts and the corridor goes silent; nobody talks while it happens
        t = np.arange(len(g)) / SR
        on = lambda v: p.edit(v) if p.edit(v) is not None else on(v + 0.05)
        q = [on(v) for v in (e["hush"] - 0.5, e["hush"] + 0.5, e["take"] + 13.0, e["off"], e["off"] + 5.0)]
        g = g * np.interp(t, q, [1, 0.26, 0.34, 0.45, 0.7])
    out[0] += (b1 * 0.85 + b2 * 0.4) * g
    out[1] += (b2 * 0.85 + b1 * 0.4) * g
    return out, n


def smooth(x, k):
    c = np.cumsum(np.concatenate([np.zeros(1), np.pad(x, (k // 2, k - k // 2), "edge").astype(np.float64)]))
    return ((c[k:] - c[:-k]) / k)[:len(x)].astype(np.float32)


def limiter(x, ceil=0.89):
    pk = np.abs(x).max(0)
    w = int(0.004 * SR)
    m = int(np.ceil(len(pk) / w))
    b = np.pad(pk, (0, m * w - len(pk))).reshape(m, w).max(1)
    b = np.maximum(np.maximum(b, np.roll(b, 1)), np.roll(b, -1))
    g = np.minimum(1, ceil / np.maximum(b, 1e-6))
    for i in range(1, m):
        g[i] = min(g[i], g[i - 1] + 0.02)
    for i in range(m - 2, -1, -1):
        g[i] = min(g[i], g[i + 1] + 0.2)
    return x * np.interp(np.arange(len(pk)), (np.arange(m) + 0.5) * w, g).astype(np.float32)


def film(scenes):
    parts = []
    for s in scenes:
        parts.append((s, *scene_mix(s)))
        print("mixed", s, flush=True)
    T = int(TITLE * SR) if len(scenes) > 1 else 0
    E = int(ENDCARD * SR) if len(scenes) > 1 else 0
    tot = T + sum(n for _, _, n in parts) + E
    out = np.zeros((2, tot + 4 * SR), np.float32)
    pos = T
    pre = int(0.28 * SR)
    for k, (s, x, n) in enumerate(parts):             # sound of a scene fades over the cut, a short J/L cut
        tail = int(0.45 * SR)
        y = x[:, :n + tail].copy()
        f = int(0.10 * SR)
        y[:, :f] *= np.linspace(0, 1, f)
        y[:, n:] *= np.linspace(1, 0, tail) ** 1.4
        out[:, pos:pos + y.shape[1]] += y
        pos += n
    if T:                                             # the yard is heard already under the title, the canteen under the end card
        a = band(sfx("amb_yard"), 110, 9000)
        u = loop(a, T + pre) * np.concatenate([np.linspace(0, 1, T) ** 1.5, np.linspace(1, 0, pre)])
        g = 0.085 * db(SCENE_AMB["s1"][1]) / rms(a) * 1.7
        out[0, :T + pre] += u * g
        out[1, :T + pre] += np.roll(u, 911) * g
        a = loop(band(sfx("amb_canteen"), 60, 5000), E) * np.linspace(1, 0, E) ** 1.7
        g = 0.085 * db(SCENE_AMB["s5"][1]) / rms(sfx("amb_canteen")) * 1.5
        out[:, pos:pos + E] += a * g
    out = out[:, :tot]
    return out


if __name__ == "__main__":
    sc = sys.argv[2:] or P.ORDER
    x = film(sc)
    x = limiter(x * 2.2)
    with wave.open(sys.argv[1], "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x.T, -1, 1) * 32767).astype("<i2").tobytes())
    print("length", x.shape[1] / SR)
