"""Final cut: rendered pieces -> colour grade, bloom, lens, grain, title and end cards, sound.

    python compose.py <sound.wav> <out.mp4> [--scenes s1,s4] [--allow-missing]"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get("LM_CHUNKS", os.path.join(HERE, "out3"))
W, H, FPS = 1280, 720, 24
TITLE, ENDCARD = 3.0, 3.5
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

LOOK = {   # shadows tint, highlights tint, saturation, contrast, lift, gain, black
    "s1": dict(sh=(-0.012, 0.000, 0.020), hi=(-0.014, 0.000, 0.016), sat=0.86, con=0.30, gain=0.99),
    "s2": dict(sh=(-0.014, 0.012, -0.002), hi=(0.004, 0.010, -0.014), sat=0.88, con=0.34, gain=1.02),
    "s3": dict(sh=(-0.012, 0.012, 0.002), hi=(0.010, 0.008, -0.020), sat=0.88, con=0.34, gain=1.10),
    "s4": dict(sh=(-0.014, 0.012, 0.000), hi=(0.004, 0.010, -0.014), sat=0.88, con=0.36, gain=1.00),
    "s5": dict(sh=(-0.012, 0.012, 0.002), hi=(0.010, 0.008, -0.020), sat=0.88, con=0.34, gain=1.06),
}


def cube(scene, path, n=33):
    L = LOOK[scene]
    g = np.linspace(0, 1, n)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")
    a = np.stack([r, gg, b], -1).reshape(-1, 3)
    a = np.clip(a * L["gain"], 0, 1.2)
    y = a @ np.array([0.2126, 0.7152, 0.0722])
    # skin keeps its colour: warm hue, medium saturation
    mx, mn = a.max(1), a.min(1)
    s = (mx - mn) / (mx + 1e-6)
    warm = np.clip((a[:, 0] - a[:, 1]) / (mx - mn + 1e-6) * 1.6, 0, 1) * np.clip((a[:, 1] - a[:, 2]) / (mx - mn + 1e-6) * 3, 0, 1)
    skin = (warm * np.clip(1 - np.abs(s - 0.42) / 0.34, 0, 1))[:, None]
    pink = np.clip((np.minimum(a[:, 0], a[:, 2]) - a[:, 1]) * 4, 0, 1)[:, None]      # acid pink sweaters calm down
    c = y[:, None] + (a - y[:, None]) * (L["sat"] + (1.02 - L["sat"]) * skin) * (1 - 0.45 * pink)
    sh = np.clip(1 - y * 2.0, 0, 1)[:, None] * np.clip(y * 9, 0, 1)[:, None]
    hi = np.clip((y - 0.45) * 1.8, 0, 1)[:, None]
    c = c + (sh * np.array(L["sh"]) + hi * np.array(L["hi"])) * (1 - 0.75 * skin)
    c = np.clip(c, 0, 1)
    k = L["con"]
    c = c * (1 - k) + (c * c * (3 - 2 * c)) * k
    c = 0.012 + 0.975 * c                                     # film black is never zero
    with open(path, "w") as f:
        f.write(f"LUT_3D_SIZE {n}\n")
        f.writelines("%.5f %.5f %.5f\n" % tuple(v) for v in np.clip(c, 0, 1))


def vf(scene, lut):
    bloom = {"s1": 0.16}.get(scene, 0.20)
    return (f"[0:v]setsar=1,format=gbrp,lenscorrection=k1=-0.012:k2=-0.004:i=bilinear,crop=1264:711,scale={W}:{H}:flags=lanczos,"
            f"unsharp=5:5:0.45:5:5:0,format=gbrp,split[a][b];"
            f"[b]curves=all='0/0 0.62/0 0.85/0.45 1/1',scale=320:180:flags=area,gblur=sigma=7,scale={W}:{H}:flags=bilinear,format=gbrp[g];"
            f"[a][g]blend=all_mode=screen:all_opacity={bloom},lut3d={lut}:interp=tetrahedral,"
            f"vignette=angle=0.33:mode=forward,noise=alls=4:allf=t+u,format=yuv420p[v]")


def pieces(scene):
    """Rendered files in the order of the film; between the ranges of shots.json there are jump cuts."""
    want = json.load(open(os.path.join(HERE, "shots.json")))[scene]
    have = {}
    for f in os.listdir(OUT):
        if f.startswith(scene + "_") and f.endswith(".mp4"):
            a, b = (int(x) for x in f[:-4].split("_")[1:])
            have.setdefault(a, []).append(b)
    out, miss = [], []
    for sid, k, end in want:
        while k <= end:
            fit = [b for b in have.get(k, []) if b <= end]
            if fit:
                out.append((k, max(fit)))
                k = max(fit) + 1
            else:
                j = min([a for a in have if k < a <= end] + [end + 1])
                miss.append((k, j - 1))
                k = j
    return out, miss, want[-1][2]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "13", "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "12288"]


def do_part(args):
    scene, k, files, tmp, n = args
    lst = f"{tmp}/{scene}_{k}.txt"
    open(lst, "w").write("".join(f"file '{f}'\n" for f in files))
    out = f"{tmp}/{scene}_{k:03d}.mp4"
    keep = os.environ.get("LM_PARTS")                   # graded parts are kept there and used again while nothing in them has changed
    if keep:
        os.makedirs(keep, exist_ok=True)
        h = hashlib.sha1()
        for f in files:
            h.update(open(f, "rb").read())
        h.update(open(f"{tmp}/{scene}.cube", "rb").read() + vf(scene, "").encode())
        kept = os.path.join(keep, h.hexdigest()[:16] + ".mp4")
        if os.path.exists(kept):
            return kept
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-filter_complex", vf(scene, f"{tmp}/{scene}.cube"), "-map", "[v]",
         "-threads", "2", *ENC, out])
    c = int(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries", "stream=nb_read_packets", "-of",
                            "csv=p=0", out], capture_output=True, text=True).stdout.strip().strip(","))
    assert c == n, (out, c, n)
    if keep:
        os.replace(out, kept)
        return kept
    return out


def spaced(d, xy, s, font, fill, sp):
    w = sum(d.textlength(c, font=font) + sp for c in s) - sp
    x = xy[0] - w / 2
    for c in s:
        d.text((x, xy[1]), c, font=font, fill=fill, anchor="ls")
        x += d.textlength(c, font=font) + sp


def card(path, lines):
    im = Image.new("RGB", (W * 2, H * 2), (7, 8, 9))
    d = ImageDraw.Draw(im)
    for s, y, size, col, sp in lines:
        spaced(d, (W, y * 2), s, ImageFont.truetype(FONT, size * 2), col, sp * 2)
    im.resize((W, H), Image.LANCZOS).save(path)


def card_clip(png, out, sec, fi, fo):
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-t", str(sec), "-i", png, "-vf",
         f"fade=in:0:{int(fi * FPS)},fade=out:st={sec - fo}:d={fo},noise=alls=5:allf=t+u,format=yuv420p", *ENC, out])


def main():
    snd, out = sys.argv[1], sys.argv[2]
    d = json.load(open(os.path.join(HERE, "shots.json")))
    sc = sys.argv[sys.argv.index("--scenes") + 1].split(",") if "--scenes" in sys.argv else list(d)
    tmp = tempfile.mkdtemp(prefix="lmc_", dir=os.environ.get("LM_TMP"))
    jobs = []
    for s in sc:
        cube(s, f"{tmp}/{s}.cube")
        p, miss, end = pieces(s)
        if miss:
            print("MISSING", s, miss)
            if "--allow-missing" not in sys.argv:
                sys.exit(1)
        step = 14
        for i in range(0, len(p), step):
            q = p[i:i + step]
            jobs.append((s, i, [os.path.join(OUT, f"{s}_{a:05d}_{b:05d}.mp4") for a, b in q], tmp, sum(b - a + 1 for a, b in q)))
    with ThreadPoolExecutor(2) as ex:
        parts = list(ex.map(do_part, jobs))
    if "--scenes" not in sys.argv:
        card(f"{tmp}/t.png", [("LUNCH MONEY", 366, 74, (232, 230, 224), 12), ("ПЕРВАЯ СМЕНА", 420, 22, (150, 160, 150), 9)])
        card(f"{tmp}/e.png", [("LUNCH MONEY", 352, 46, (232, 230, 224), 9), ("ПРОДОЛЖЕНИЕ СЛЕДУЕТ", 396, 18, (150, 160, 150), 7)])
        card_clip(f"{tmp}/t.png", f"{tmp}/t.mp4", TITLE, 0.7, 0.5)
        card_clip(f"{tmp}/e.png", f"{tmp}/e.mp4", ENDCARD, 0.5, 1.2)
        parts = [f"{tmp}/t.mp4"] + parts + [f"{tmp}/e.mp4"]
    open(f"{tmp}/all.txt", "w").write("".join(f"file '{p}'\n" for p in parts))
    snd_in = ["-i", snd] if snd != "-" else []
    src = ["-f", "concat", "-safe", "0", "-i", f"{tmp}/all.txt"]
    sec = sum(j[4] for j in jobs) / FPS + (TITLE + ENDCARD if "--scenes" not in sys.argv else 0)
    rate = int(min(12000, (float(os.environ.get("LM_MB", "93")) * 8192 - 200 * sec) / sec))      # the file must stay under 100 MB
    v = ["-c:v", "libx264", "-preset", "slow", "-tune", "film", "-b:v", f"{rate}k", "-maxrate", f"{rate * 3}k", "-bufsize", f"{rate * 4}k", "-pix_fmt",
         "yuv420p", "-passlogfile", f"{tmp}/pass"]
    run(["ffmpeg", "-v", "error", "-y", *src, "-an", *v, "-pass", "1", "-f", "null", "-"])
    run(["ffmpeg", "-v", "error", "-y", *src, *snd_in, *v, "-pass", "2", *(["-c:a", "aac", "-b:a", "192k"] if snd_in else []),
         "-movflags", "+faststart", out])
    print("DONE", out, os.path.getsize(out) // 1024, "KB")


if __name__ == "__main__":
    main()
