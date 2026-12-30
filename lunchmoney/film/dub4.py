"""Dialogue of the film with Eleven v4. The timeline of the film stays as it is (data/lines.json, data/align.json); the new takes are laid
into the old places, and data/dub.json tells the lips and the mix what is really said and when.

    ELEVENLABS_API_KEY=... python dub4.py take <folder> [seed] [line ...]     new takes
    python dub4.py lay <pick.json>          {line: folder of the chosen take} -> audio/lines4/*.flac + data/dub.json
                                            (each folder also holds <line>.fa: [[character, from, to]] of the forced alignment)"""
import base64
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LINES = json.load(open(os.path.join(ROOT, "data", "lines.json")))
TEXT = json.load(open(os.path.join(ROOT, "data", "texts4.json")))      # '+' stands before the stressed vowel, only where it is needed
V = json.load(open(os.path.join(ROOT, "voices.json")))["voices"]
KIDS = {"kid1": "bg9LrEYQkRYwqkxA8VOy", "kid2": "Q7Mq2HFFRhXPBkrv9ddL", "kid3": "6A9D8WSMm4rFsg2DWFeE", "kid4": "bg9LrEYQkRYwqkxA8VOy",
        "kid5": "Q7Mq2HFFRhXPBkrv9ddL", "kid6": "JoMSKT9U9IuvcWwxNJUV", "kid7": "bg9LrEYQkRYwqkxA8VOy"}
MODEL = "eleven_v4"


def spoken(t):
    return re.sub(r"\+(.)", "\\1\u0301", t)


def take(lid, out, seed, speed=1.0):
    who = LINES[lid]["who"]
    vid = KIDS.get(who) or V[who]
    body = {"text": spoken(TEXT[lid]), "model_id": MODEL, "seed": seed, "language_code": "ru",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "speed": speed}}
    r = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}/with-timestamps?output_format=mp3_44100_128",
                               data=json.dumps(body).encode(), headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json"})
    for k in range(8):
        try:
            with urllib.request.urlopen(r, timeout=50) as q:
                d, cost = json.load(q), q.headers.get("character-cost")
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or k == 7:
                return lid, None, e.read().decode()[:300]
            time.sleep(1 + k)
    open(os.path.join(out, lid + ".mp3"), "wb").write(base64.b64decode(d["audio_base64"]))
    a = d["alignment"]
    al = [list(x) for x in zip(a["characters"], a["character_start_times_seconds"], a["character_end_times_seconds"])]
    json.dump({"text": TEXT[lid], "seed": seed, "speed": speed, "align": al}, open(os.path.join(out, lid + ".json"), "w"), ensure_ascii=False)
    L = [c for c in al if c[0].isalpha()]
    return lid, (al[-1][2], cost), ""


def lay(pick):
    """Speech without the silence around it; pauses inside a line get shorter only where the next line would be run over."""
    sys.path.insert(0, HERE)
    import plan as P
    SR, FPS, PAD = 48000, P.FPS, 0.03
    os.makedirs(os.path.join(ROOT, "audio", "lines4"), exist_ok=True)
    dub = {}
    for s in P.ORDER:
        p = P.SCENES[s]()
        shown = np.array([f for a, b in p.kept() for f in range(a, b + 1)])          # scene frame of every film frame

        def ed(t):
            while p.edit(t) is None:
                t += 0.005
            return p.edit(t)

        def scene(e):                                                                 # film time -> scene time
            k = int(np.clip(np.floor(e * FPS), 0, len(shown) - 1))
            return (shown[k] - 1) / FPS + (e - k / FPS)

        ids = [k for k, _ in sorted(p.cues.items(), key=lambda q: q[1])]
        raw = {}
        for k in ids:
            f = os.path.join(pick[k], k)
            x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", f + ".mp3", "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                                             capture_output=True, check=True).stdout, "<f4").copy()
            w = SR // 100
            m = len(x) // w
            e = np.sqrt(np.mean(x[:m * w].reshape(m, w) ** 2, 1) + 1e-12)
            on = e > np.sort(e)[int(m * 0.8)] * 0.045
            i0, i1 = np.argmax(on), m - np.argmax(on[::-1])
            pz, q = [], None
            for i in range(i0, i1):
                if not on[i] and q is None:
                    q = i
                elif on[i] and q is not None:
                    if i - q >= 16:
                        pz.append([q / 100, i / 100])
                    q = None
            raw[k] = dict(x=x, a=i0 / 100, b=i1 / 100, pz=pz, fa=json.load(open(f + ".fa")))
        # where every line starts: as near as possible to its old place, with a breath before the next one
        E0 = np.array([ed(p.cues[k][0]) for k in ids])
        old = np.array([ed(p.cues[k][1]) for k in ids])
        end = len(shown) / FPS
        gap = [min(0.22, max(0.0, n - o)) for o, n in zip(old, E0[1:])]
        gap = [-0.22 if ids[i] == "s4_10" else g for i, g in enumerate(gap)]          # Bob cuts him off
        cutp = {k: 0.0 for k in ids}
        for it in range(60):
            d = np.array([raw[k]["b"] - raw[k]["a"] - cutp[k] for k in ids])
            st = E0.copy()
            for _ in range(400):
                for i in range(len(ids) - 1):
                    o = st[i] + d[i] + gap[i] - st[i + 1]
                    if o > 0:
                        st[i] -= o / 2
                        st[i + 1] += o / 2
                st = np.clip(st, E0 - 0.30, E0 + 0.42)
            over = [st[i] + d[i] + gap[i] - st[i + 1] for i in range(len(ids) - 1)] + [st[-1] + d[-1] + 0.1 - end]
            strain = [max(0, o) + max(0, abs(st[i] - E0[i]) - 0.20) + (max(0, abs(st[i + 1] - E0[i + 1]) - 0.28) if i + 1 < len(ids) else 0) for i, o in enumerate(over)]
            todo = [i for i, o in enumerate(strain) if o > 0.01 and sum(max(0, b - a - 0.17) for a, b in raw[ids[i]]["pz"]) - cutp[ids[i]] > 0.02]
            if not todo:
                break
            for i in todo:
                cutp[ids[i]] += 0.02
        for i, k in enumerate(ids):
            r = raw[k]
            can = [max(0, b - a - 0.17) for a, b in r["pz"]]
            sh = min(1.0, cutp[k] / sum(can)) if sum(can) else 0.0
            gone = [((a + b) / 2 - c * sh / 2, (a + b) / 2 + c * sh / 2) for (a, b), c in zip(r["pz"], can) if c * sh > 0.012]
            f = lambda t: t - r["a"] - sum(min(max(t - a, 0), b - a) for a, b in gone)
            x, parts, at = r["x"], [], max(0.0, r["a"] - PAD)
            lead = r["a"] - at
            for a, b in gone + [(min(len(x) / SR, r["b"] + 0.12), None)]:
                y = x[int(at * SR):int(a * SR)].copy()
                n = min(len(y) // 2, SR // 100)
                y[:n] *= np.linspace(0, 1, n)
                y[-n:] *= np.linspace(1, 0, n)
                parts.append(y)
                at = b
            y = np.concatenate([np.zeros(int((PAD - lead) * SR), np.float32)] + parts)
            y = y / (np.abs(y).max() + 1e-9) * 0.8
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "1", "-ar", str(SR), "-i", "-", "-sample_fmt", "s16",
                            os.path.join(ROOT, "audio", "lines4", k + ".flac")], input=y.astype("<f4").tobytes(), check=True)
            dur = f(r["b"])
            t0 = scene(st[i])
            z = y[int(PAD * SR):]
            n = int(np.ceil((scene(st[i] + dur) - t0) * FPS)) + 1
            env = []
            for j in range(n):                                                         # loudness for every frame of the scene, also across a jump cut
                q = p.edit(t0 + (j + 0.5) / FPS)
                if q is None:
                    env.append(env[-1] if env else 0.0)
                    continue
                c = int((q - st[i]) * SR)
                q = z[max(0, c - SR // 48):max(0, c + SR // 48)]
                env.append(float(np.sqrt(np.mean(q ** 2))) if len(q) else 0.0)
            top = max(env) + 1e-9
            al = [[c, round(scene(st[i] + max(0, f(a))) - t0, 3), round(scene(st[i] + max(0, f(b))) - t0, 3)] for c, a, b in r["fa"]]
            dub[k] = dict(who=LINES[k]["who"], start=round(t0, 3), film=round(st[i], 3), duration=round(dur, 3), env=[round(v / top, 3) for v in env], align=al)
            nx = st[i + 1] - st[i] - dur if i + 1 < len(ids) else end - st[i] - dur
            print(f"{k} old {old[i] - E0[i]:.2f} new {dur:.2f} moved {st[i] - E0[i]:+.2f} pauses -{sum(b - a for a, b in gone):.2f} then {nx:.2f}")
    json.dump(dub, open(os.path.join(ROOT, "data", "dub.json"), "w"), ensure_ascii=False)


if __name__ == "__main__" and sys.argv[1] == "take":
    out, rest = sys.argv[2], sys.argv[3:]
    seed = int(rest.pop(0)) if rest and rest[0].isdigit() else 7
    os.makedirs(out, exist_ok=True)
    todo = [x for x in (rest or TEXT) if not os.path.exists(os.path.join(out, x + ".mp3"))]
    with cf.ThreadPoolExecutor(3) as ex:
        for lid, ok, err in ex.map(lambda x: take(x, out, seed, float(os.environ.get("SPEED", "1"))), todo):
            print(lid, LINES[lid]["who"], "old %.2f" % LINES[lid]["duration"], ("new %.2f cost %s" % ok) if ok else "ERROR " + err, flush=True)

if __name__ == "__main__" and sys.argv[1] == "lay":
    lay(json.load(open(sys.argv[2])))
