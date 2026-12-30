"""Repairs a finished piece without rendering it as a whole: new lips (only pieces from before the new dub) and hats of the right size.
In the first pieces a hat could be 3 % too large; which hats are is found by comparing the old frames with both sizes.

    python fix.py <pieces folder> <out folder> s4_00095_00125 <lips 0|1>"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import film as F  # noqa: E402
import patch as T  # noqa: E402
import people as P  # noqa: E402
import render as R  # noqa: E402

W, H = T.W, T.H


def main(src, dst, name, lips):
    t = time.time()
    os.makedirs(dst, exist_ok=True)
    sc_, a, b = name.split("_")
    a, b = int(a), int(b)
    load = lambda k: json.load(open(os.path.join(os.path.dirname(HERE), "data", f"{k}_{sc_}.json")))
    faces, hats = load("faces") if lips else {}, load("hats")
    out, tmp = os.path.join(dst, name + ".mp4"), os.path.join(dst, name + ".tmp.png")
    im = T.decode(os.path.join(src, name + ".mp4"))
    was = im.copy()
    assert len(im) == b - a + 1, (name, len(im))

    def build(big):
        P.BIG = big
        F.build(sc_, a, b)
        R.setup(sc_, (W, H), R.SPP)
        r = bpy.context.scene.render
        r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGB"
        r.use_border, r.use_crop_to_border = True, False

    def shot(f, q):
        sc = bpy.context.scene
        r = sc.render
        if sc.frame_current != f:
            sc.frame_set(f)
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = q[0] / W, q[2] / W, 1 - q[3] / H, 1 - q[1] / H
        r.filepath = tmp
        bpy.ops.render.render(write_still=True)
        return np.asarray(Image.open(tmp).convert("RGB"), np.float32)[q[1]:q[3], q[0]:q[2]]

    # the piece was rendered by two processes, each with its own luck: look at every hat twice in both halves
    n = b - a + 1
    half = [(a, a + round(n / 2) - 1), (a + round(n / 2), b)]
    probe = []
    for h, (x, y) in enumerate(half):
        for who in sorted({w for f in range(x, y + 1) for w in hats.get(str(f), {})}):
            fr = [f for f in range(x, y + 1) if who in hats.get(str(f), {})]
            for f in sorted({fr[len(fr) // 4], fr[(3 * len(fr)) // 4]}):
                q = T.boxes([hats[str(f)][who]])
                if q:
                    probe.append((h, who, f, q[0]))
    probe.sort(key=lambda p: p[2])
    res = {}
    if probe:
        build(True)
        big = [shot(f, q) for _, _, f, q in probe]
        build(False)
        for (h, who, f, q), g in zip(probe, big):
            s = shot(f, q)
            o = im[f - a, q[1]:q[3], q[0]:q[2]].astype(np.float32)
            m = np.abs(s - g).max(-1) > 14                             # only where the two sizes differ
            if m.sum() < 12:
                continue
            e = res.setdefault((h, who), [0.0, 0.0, 0])
            e[0] += float(np.abs(s - o).mean(-1)[m].sum())
            e[1] += float(np.abs(g - o).mean(-1)[m].sum())
            e[2] += int(m.sum())
    else:
        build(False)
    wrong = {k for k, (s, g, m) in res.items() if g < s}
    said = " ".join(f"{who}{h}:{s / m:.0f}/{g / m:.0f}" for (h, who), (s, g, m) in sorted(res.items()))
    todo, diff = {}, []
    for f in range(a, b + 1):
        h = 0 if f <= half[0][1] else 1
        q = T.boxes(list(faces.get(str(f), [])) + [v for w, v in hats.get(str(f), {}).items() if (h, w) in wrong])
        if q:
            todo[f] = q
    for f, qs in todo.items():
        for q in qs:
            s = shot(f, q)
            o = im[f - a, q[1]:q[3], q[0]:q[2]].astype(np.float32)
            w = T.feather(q)
            diff.append(float(np.abs(s - o)[np.broadcast_to((w < 0.5) & (w > 0), s.shape)].mean()))
            im[f - a, q[1]:q[3], q[0]:q[2]] = np.clip(o * (1 - w) + s * w + 0.5, 0, 255).astype(np.uint8)
    if os.path.exists(tmp):
        os.remove(tmp)
    if todo:
        T.encode(im, out + ".tmp.mp4")
        now, mask = T.decode(out + ".tmp.mp4"), np.ones((len(im), H, W), bool)
        for f, qs in todo.items():
            for q in qs:
                mask[f - a, q[1]:q[3], q[0]:q[2]] = False
        off = (now.astype(np.int16) - was)[mask]                       # outside nothing may have changed
        assert abs(off.mean()) < 0.25 and np.abs(off).mean() < 1.6, (name, off.mean(), np.abs(off).mean())
        os.replace(out + ".tmp.mp4", out)
    print("FIXED" if todo else "FINE", name, "frames", len(todo), "| small/large", said, "| edge %.1f max %.1f" % ((np.mean(diff), np.max(diff)) if diff else (0, 0)),
          "| %.0f s" % (time.time() - t), flush=True)


main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1")
