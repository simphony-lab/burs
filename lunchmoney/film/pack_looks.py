"""Repaints clothing textures for the cast (numpy only): colours, sweater knit, logos removed, matching hands.
All bodies share one UV layout: legs top-left/right, sleeves middle, hands bottom corners, torso centre."""
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

T = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "tex") + "/"


def load(n):
    return np.asarray(Image.open(T + n + ".jpg").convert("RGB")).astype(np.float32) / 255


def save(n, a, q=88):
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(T + n + ".jpg", quality=q)


def lum(a):
    return a @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def grid(a):
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    return x / w, y / h


def soft(m, r=2):
    im = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
    return (np.asarray(im).astype(np.float32) / 255)[..., None]


def regions(a):
    x, y = grid(a)
    side = (x < 0.28) | (x > 0.72)
    hands = (y > 0.832) & ((x < 0.262) | (x > 0.738))
    legs = (y < 0.435) & ((x < 0.3) | (x > 0.70))
    sleeves = (y >= 0.435) & (y <= 0.832) & ((x < 0.305) | (x > 0.695))
    return dict(x=x, y=y, hands=hands, legs=legs, sleeves=sleeves, side=side)


def recol(a, rgb, contrast=1.0, ref=None, floor=0.0):
    """Keep the folds (luminance relative to its median), replace the colour."""
    l = lum(a)
    ref = ref or max(1e-3, float(np.median(l[l > 0.02])))
    k = np.clip(l / ref, 0, 2.2) ** contrast
    return np.clip(np.array(rgb, np.float32)[None, None] * (floor + (1 - floor) * k[..., None]), 0, 1)


def mixm(a, b, m, r=2):
    s = soft(m.astype(np.float32), r)
    return a * (1 - s) + b * s


def swap_hands(a, src):
    r = regions(a)
    b = load(src)
    if b.shape != a.shape:
        b = np.asarray(Image.fromarray((b * 255).astype(np.uint8)).resize(a.shape[1::-1], Image.LANCZOS)).astype(np.float32) / 255
    return np.where(r["hands"][..., None], b, a)


def shoe_zone(r):
    x = np.minimum(r["x"], 1 - r["x"])
    return ((r["y"] > 0.70) & (x > 0.215) & (x < 0.322)) | ((r["y"] > 0.85) & (x > 0.215) & (x < 0.42))


def med_of(a, m):
    return float(np.median(lum(a)[m]))


def bob():
    a = load("med_body_color")
    r = regions(a)
    x, y = r["x"], r["y"]
    out = a.copy()
    coat = ~r["hands"] & ~r["legs"]
    leather = recol(a, (0.115, 0.082, 0.062), 2.2, ref=med_of(a, r["sleeves"]))
    n = np.asarray(Image.fromarray((np.random.default_rng(3).random((256, 256)) * 255).astype(np.uint8)).resize(
        a.shape[1::-1], Image.BICUBIC)).astype(np.float32) / 255
    leather *= (0.85 + 0.3 * n)[..., None]
    out = mixm(out, leather, coat, 1)
    # shirt under the coat -> knitted sweater
    from PIL import ImageDraw
    pm = Image.new("L", a.shape[1::-1], 0)
    pts = [(125, 60), (105, 110), (110, 170), (145, 330), (150, 575), (190, 615), (230, 575), (232, 330), (270, 170), (275, 110),
           (255, 60), (190, 45)]
    ImageDraw.Draw(pm).polygon([((0.38 + px / 380 * 0.24) * a.shape[1], (0.42 + py / 900 * 0.57) * a.shape[0]) for px, py in pts],
                               fill=255)
    shirt = np.asarray(pm) > 0
    h = a.shape[0]
    rib = 0.78 + 0.22 * np.sin(x * h / 5.0 * np.pi) + 0.05 * np.sin(y * h / 4.0 * np.pi)
    knit = np.array([0.46, 0.41, 0.33], np.float32)[None, None] * rib[..., None] * np.clip(lum(a) / 0.8, 0.4, 1.1)[..., None]
    out = mixm(out, knit, shirt, 2)
    legs = recol(a, (0.10, 0.10, 0.115), 1.8, ref=med_of(a, r["legs"]))
    out = mixm(out, legs, r["legs"], 1)
    shoes = (y > 0.68) & (((x > 0.215) & (x < 0.42)) | ((x > 0.58) & (x < 0.785))) & ~r["hands"] & \
        ((y > 0.86) | (x < 0.34) | (x > 0.66))
    out = mixm(out, recol(a, (0.075, 0.07, 0.068), 1.0, ref=0.7), shoes, 1)
    out = np.where(r["hands"][..., None], a, out)
    save("bob_body_color", out)


def john():
    a = swap_hands(load("m04_body_color"), "m20_body_color")
    r = regions(a)
    hsv = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).convert("HSV")).astype(np.float32) / 255
    out = a.copy()
    jacket = ~r["hands"] & ~r["legs"] & (hsv[..., 1] < 0.45) & (lum(a) < 0.30)
    out = mixm(out, recol(a, (0.085, 0.105, 0.15), 1.25, ref=med_of(a, r["sleeves"] & (lum(a) > 0.05))), jacket, 1)
    tee = (hsv[..., 1] > 0.28) & ((hsv[..., 0] > 0.42)) & ~r["hands"] & ~r["legs"]
    out = mixm(out, recol(a, (0.26, 0.24, 0.22), 0.25, ref=0.3, floor=0.4), tee, 3)
    out = mixm(out, recol(a, (0.16, 0.16, 0.17), 1.2, ref=med_of(a, r["legs"] & (lum(a) > 0.05))), r["legs"], 1)
    shoes = (r["y"] > 0.68) & ~r["hands"] & (((r["x"] > 0.215) & (r["x"] < 0.33)) | ((r["x"] > 0.67) & (r["x"] < 0.785)))
    out = mixm(out, recol(a, (0.2, 0.19, 0.18), 1.0, ref=0.6), shoes, 1)
    save("john_body_color", out)


def windbreaker(dst, main, panel):
    a = swap_hands(load("m17_body_color"), "m20_body_color")
    r = regions(a)
    x, y = r["x"], r["y"]
    hsv = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).convert("HSV")).astype(np.float32) / 255
    # logo on the chest
    logo = (np.abs(x - 0.545) < 0.035) & (np.abs(y - 0.503) < 0.022)
    a = np.where(logo[..., None], np.array([0.09, 0.09, 0.09], np.float32), a)
    out = a.copy()
    top = ~r["hands"] & ~r["legs"]
    blue = top & (hsv[..., 1] > 0.5) & (hsv[..., 0] > 0.5) & (hsv[..., 0] < 0.75)
    out = mixm(out, recol(a, main, 0.8, ref=float(np.median(lum(a)[blue]))), blue, 1)
    white = top & (lum(a) > 0.45) & ((np.abs(x - 0.5) < 0.18) | ((y > 0.44) & (y < 0.6))) & (y < 0.79)
    out = mixm(out, recol(a, panel, 1.3, ref=0.75), white, 1)
    save(dst + "_body_color", out)


def artem():
    a = load("m02_body_color")
    r = regions(a)
    out = a.copy()
    top = ~r["hands"] & ~r["legs"] & ~shoe_zone(r)
    out = mixm(out, recol(a, (0.052, 0.052, 0.058), 1.6, ref=med_of(a, r["sleeves"])), top, 1)
    out = mixm(out, recol(a, (0.062, 0.062, 0.07), 1.2, ref=med_of(a, r["legs"] & (lum(a) > 0.03))), r["legs"], 1)
    shoes = ~top & ~r["hands"] & ~r["legs"]
    out = mixm(out, recol(a, (0.09, 0.085, 0.08), 1.0, ref=0.3), shoes, 1)
    save("artem_body_color", out)


def simple(src, dst, top=None, legs=None, contrast=1.0, hands="m20_body_color", ref=None):
    a = load(src + "_body_color")
    a0 = a
    if hands:
        a = swap_hands(a, hands)
    r = regions(a)
    out = a.copy()
    if top:
        m = ~r["hands"] & ~r["legs"] & ~shoe_zone(r)
        out = mixm(out, recol(a, top, contrast, ref=ref or med_of(a, r["sleeves"] & (lum(a) > 0.03))), m, 1)
    if legs:
        out = mixm(out, recol(a, legs, 1.1, ref=med_of(a, r["legs"] & (lum(a) > 0.03))), r["legs"], 1)
    if src in ("m20", "m06"):  # rolled-up sleeves: the skin starts higher in the texture
        hsv = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).convert("HSV")).astype(np.float32) / 255
        skin = (r["y"] > 0.69) & ((r["x"] < 0.262) | (r["x"] > 0.738)) & (lum(a) > 0.32) & (hsv[..., 0] < 0.09)
        out = mixm(out, a, skin, 1)
    save(dst + "_body_color", out)


if __name__ == "__main__":
    bob()
    john()
    windbreaker("karim", (0.125, 0.155, 0.115), (0.27, 0.26, 0.225))
    windbreaker("friend1", (0.30, 0.06, 0.05), (0.13, 0.13, 0.14))
    artem()
    simple("m20", "hoodie", top=(0.42, 0.42, 0.43), contrast=0.9, hands=None)
    simple("m10", "maxim", legs=(0.16, 0.18, 0.24))
    simple("m12", "friend0")
    simple("m13", "greyzip")
    simple("m02", "greenknit", top=(0.16, 0.28, 0.2), hands=None)
    simple("m20", "navyhood", top=(0.1, 0.14, 0.27), hands=None)
    simple("m20", "redhood", top=(0.42, 0.1, 0.09), hands=None)
    simple("m02", "greyknit", top=(0.36, 0.36, 0.38), legs=(0.16, 0.2, 0.3), hands=None)
    simple("m10", "blacktrack", top=(0.1, 0.1, 0.12), contrast=0.9)
    simple("m04", "olivejacket", top=(0.13, 0.14, 0.09), contrast=0.9)
    simple("m06", "blueshirt", top=(0.14, 0.24, 0.42), hands=None)
