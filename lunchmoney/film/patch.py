"""New lips in pieces that are rendered already: only the faces of the people who talk (data/faces_*.json, see faces.py) are rendered
again and laid over the old frames.

    python patch.py <pieces folder> <out folder> s4_00095_00125"""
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
import render as R  # noqa: E402

W, H = 1280, 720
FL = "flags=bicubic+accurate_rnd+full_chroma_int"        # exact there and back again, the picture must not change its colour


def boxes(v):
    """Pixels, overlapping faces become one."""
    b = [[int(x0 * W), int(y0 * H), int(np.ceil(x1 * W)), int(np.ceil(y1 * H))] for x0, y0, x1, y1 in v]
    k = 0
    while k < len(b):
        for j in range(k + 1, len(b)):
            p, q = b[k], b[j]
            if p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]:
                b[k] = [min(p[0], q[0]), min(p[1], q[1]), max(p[2], q[2]), max(p[3], q[3])]
                del b[j]
                k = -1
                break
        k += 1
    return [q for q in b if q[2] - q[0] > 3 and q[3] - q[1] > 3]


def feather(b):
    x0, y0, x1, y1 = b
    m = max(3, int(0.12 * max(x1 - x0, y1 - y0)))
    x, y = np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5
    e = lambda v, lo, hi, full: np.minimum(1.0 if lo <= 0 else np.clip((v - lo - 1) / m, 0, 1), 1.0 if hi >= full else np.clip((hi - 1 - v) / m, 0, 1))
    w = np.minimum(e(x, x0, x1, W)[None], e(y, y0, y1, H)[:, None])
    return (w * w * (3 - 2 * w))[..., None]


def decode(p):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-vf", "scale=in_color_matrix=bt601:in_range=tv:" + FL, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3).copy()


def encode(im, p):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "24", "-i", "-", "-vf", "scale=out_color_matrix=bt601:out_range=tv:" + FL + ",setparams=range=tv:color_primaries=bt709:color_trc=iec61966-2-1", "-c:v", "libx264", "-preset", "slow",
                    "-crf", "12", "-pix_fmt", "yuv420p", "-g", "24", p], input=im.tobytes(), check=True)


def piece(name, src, dst):
    t = time.time()
    sc_, a, b = name.split("_")
    a, b = int(a), int(b)
    D = json.load(open(os.path.join(os.path.dirname(HERE), "data", f"faces_{sc_}.json")))
    todo = [f for f in range(a, b + 1) if str(f) in D and boxes(D[str(f)])]
    if not todo:
        print("NOFACE", name, flush=True)
        return
    im = decode(os.path.join(src, name + ".mp4"))
    was = im.copy()
    assert len(im) == b - a + 1, (name, len(im))
    F.build(sc_, a, b)                                  # the same range as in the first render: the same camera, the same baked keys
    R.setup(sc_, (W, H), R.SPP)
    sc = bpy.context.scene
    r = sc.render
    r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGB"
    r.use_border, r.use_crop_to_border = True, False
    tmp = os.path.join(dst, name + ".tmp.png")
    diff = []
    for f in todo:
        sc.frame_set(f)
        for q in boxes(D[str(f)]):
            r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = q[0] / W, q[2] / W, 1 - q[3] / H, 1 - q[1] / H
            r.filepath = tmp
            bpy.ops.render.render(write_still=True)
            n = np.asarray(Image.open(tmp).convert("RGB"), np.float32)[q[1]:q[3], q[0]:q[2]]
            o = im[f - a, q[1]:q[3], q[0]:q[2]].astype(np.float32)
            w = feather(q)
            edge = (w < 0.5) & (w > 0)
            diff.append(float(np.abs(n - o)[np.broadcast_to(edge, n.shape)].mean()))
            im[f - a, q[1]:q[3], q[0]:q[2]] = np.clip(o * (1 - w) + n * w + 0.5, 0, 255).astype(np.uint8)
    os.remove(tmp)
    out = os.path.join(dst, name + ".mp4")
    encode(im, out + ".tmp.mp4")
    now, mask = decode(out + ".tmp.mp4"), np.ones((len(im), H, W), bool)          # outside the faces nothing may have changed
    for f in todo:
        for q in boxes(D[str(f)]):
            mask[f - a, q[1]:q[3], q[0]:q[2]] = False
    off = (now.astype(np.int16) - was)[mask]
    assert abs(off.mean()) < 0.25 and np.abs(off).mean() < 1.6, (name, off.mean(), np.abs(off).mean())
    os.replace(out + ".tmp.mp4", out)
    print("PATCHED", name, "frames", len(todo), "edge %.1f max %.1f" % (np.mean(diff), np.max(diff)), "outside %.2f/%.2f" % (off.mean(), np.abs(off).mean()), "%.0f s" % (time.time() - t), flush=True)


if __name__ == "__main__":
    os.makedirs(sys.argv[2], exist_ok=True)
    assert len(sys.argv) == 4, "one piece per process: a second build in the same process changes the hats"
    for x in sys.argv[3:]:
        if not os.path.exists(os.path.join(sys.argv[2], x + ".mp4")):
            piece(x, sys.argv[1], sys.argv[2])
