"""Posters, notice boards, menus, the panel-house facade and texture statistics (PIL / numpy)."""
import glob
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

A = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
G = os.path.join(A, "gfx")
os.makedirs(G, exist_ok=True)
B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
R_ = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
rng = np.random.default_rng(5)


def font(s, bold=True):
    return ImageFont.truetype(B if bold else R_, s)


def paper(w, h, c=(243, 240, 230)):
    a = np.ones((h, w, 3), np.float32) * np.array(c, np.float32)
    n = np.asarray(Image.fromarray((rng.random((h // 24 + 1, w // 24 + 1)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC))
    a *= (0.93 + 0.09 * n.astype(np.float32) / 255)[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def save(im, n, q=88):
    im.convert("RGB").save(f"{G}/{n}.jpg", quality=q)


def timetable():
    im = paper(900, 640)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 900, 74), fill=(38, 74, 122))
    d.text((450, 37), "РАСПИСАНИЕ УРОКОВ", font=font(38), fill="white", anchor="mm")
    subj = ["Алгебра", "Русский яз.", "Физика", "Литература", "История", "Геометрия", "Англ. яз.", "Биология", "Химия",
            "Физ-ра", "Информат.", "География", "ОБЖ", "Труд"]
    for c in range(6):
        x = 14 + c * 147
        d.rectangle((x, 88, x + 140, 114), fill=(214, 222, 232))
        d.text((x + 70, 101), f"{7 + c // 2}{'АБ'[c % 2]}", font=font(18), fill=(20, 20, 30), anchor="mm")
        for k in range(24):
            y = 122 + k * 21
            if k % 6 == 0:
                d.line((x, y - 2, x + 140, y - 2), fill=(40, 60, 90), width=2)
            d.text((x + 4, y), f"{k % 6 + 1}. {subj[int(rng.integers(len(subj)))]}", font=font(13, False), fill=(35, 35, 45))
    save(im, "timetable")


def menu():
    im = paper(600, 820, (250, 246, 232))
    d = ImageDraw.Draw(im)
    d.text((300, 60), "МЕНЮ", font=font(64), fill=(150, 30, 25), anchor="mm")
    d.line((60, 104, 540, 104), fill=(150, 30, 25), width=4)
    for i, (a, b) in enumerate((("Борщ со сметаной", "45"), ("Суп гороховый", "38"), ("Котлета с пюре", "85"), ("Макароны с сыром", "60"),
                                ("Гречка с подливой", "55"), ("Салат витаминный", "30"), ("Компот", "15"), ("Чай с лимоном", "12"),
                                ("Булочка с маком", "25"), ("Хлеб", "3"))):
        y = 140 + i * 62
        d.text((50, y), a, font=font(28, False), fill=(30, 30, 30))
        d.text((550, y), b + " р", font=font(28), fill=(30, 30, 30), anchor="ra")
    save(im, "menu")


def poster(n, title, sub, bg, fg):
    im = paper(560, 760, bg)
    d = ImageDraw.Draw(im)
    y = 90
    for line in title.split("\n"):
        d.text((280, y), line, font=font(56), fill=fg, anchor="mm")
        y += 72
    c = tuple(int(x * 0.8) for x in fg)
    d.ellipse((130, y + 10, 430, y + 310), outline=fg, width=14)
    if n == "p_phone":
        d.rounded_rectangle((225, y + 70, 335, y + 250), 14, outline=fg, width=10)
        d.line((175, y + 60, 385, y + 262), fill=(200, 30, 25), width=16)
    elif n == "p_hands":
        for k in range(5):
            d.line((200 + k * 38, y + 90, 200 + k * 38, y + 200), fill=fg, width=22)
        d.rounded_rectangle((180, y + 180, 380, y + 260), 30, fill=fg)
    else:
        d.polygon([(280, y + 50), (180, y + 230), (380, y + 230)], outline=fg, width=12)
        d.text((280, y + 175), "!", font=font(90), fill=fg, anchor="mm")
    for k, line in enumerate(sub.split("\n")):
        d.text((280, y + 350 + k * 40), line, font=font(28, False), fill=c, anchor="mm")
    save(im, n)


def board():
    """Cork notice board with papers and photos."""
    w, h = 1000, 620
    a = np.ones((h, w, 3), np.float32) * np.array([168, 122, 78], np.float32) * (0.75 + 0.5 * rng.random((h, w, 1)))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w, 70), fill=(120, 24, 24))
    d.text((w // 2, 35), "НАША ШКОЛА", font=font(40), fill=(250, 240, 220), anchor="mm")
    for i in range(12):
        x, y = 30 + (i % 6) * 160 + int(rng.integers(-8, 8)), 96 + (i // 6) * 255 + int(rng.integers(-8, 8))
        ww, hh = int(rng.integers(120, 145)), int(rng.integers(150, 225))
        c = [(246, 244, 236), (232, 240, 248), (250, 240, 200), (238, 228, 238)][int(rng.integers(4))]
        p = Image.new("RGB", (ww, hh), c)
        q = ImageDraw.Draw(p)
        if i % 3 == 0:
            for yy in range(12, hh - 50, 2):
                t = yy / hh
                q.rectangle((8, yy, ww - 8, yy + 2), fill=(int(90 + 80 * t), int(120 + 50 * t), int(150 - 30 * t)))
            for k in range(7):
                q.ellipse((12 + k * 15, hh - 95, 24 + k * 15, hh - 80), fill=(222, 184, 150))
                q.rectangle((10 + k * 15, hh - 80, 26 + k * 15, hh - 52), fill=tuple(int(v) for v in rng.integers(30, 170, 3)))
        else:
            q.rectangle((10, 10, ww - 10, 28), fill=tuple(int(v) for v in rng.integers(40, 170, 3)))
            for yy in range(40, hh - 14, 11):
                q.line((10, yy, int(ww * rng.uniform(0.6, 0.92)), yy), fill=(90, 90, 95), width=3)
        im.paste(p.rotate(float(rng.uniform(-2, 2)), expand=True, fillcolor=(160, 115, 74)), (x, y))
    save(im, "board")


def flats():
    """Nine-storey panel house: 8 bays x 9 floors, one tile."""
    W, H = 2048, 1536
    nx, ny = 10, 9
    cw, ch = W / nx, H / ny
    a = np.ones((H, W, 3), np.float32) * np.array([178, 172, 160], np.float32)
    n1 = np.asarray(Image.fromarray((rng.random((60, 80)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)).astype(np.float32) / 255
    n2 = np.asarray(Image.fromarray((rng.random((8, 700)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)).astype(np.float32) / 255
    a *= (0.80 + 0.22 * n1 + 0.14 * n2)[..., None]
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for j in range(ny):
        for i in range(nx):
            x, y = i * cw, j * ch
            tint = int(rng.integers(-10, 8))
            d.rectangle((x + 3, y + 3, x + cw - 3, y + ch - 3), outline=(118 + tint, 113 + tint, 105 + tint), width=4)
            bal = i % 5 in (1, 3)
            if bal:
                c = [(150, 160, 170), (176, 150, 120), (140, 160, 140), (190, 188, 180)][int(rng.integers(4))]
                d.rectangle((x + 14, y + 26, x + cw - 14, y + ch - 14), fill=(56, 62, 70))
                for k in range(4):
                    xx = x + 14 + k * (cw - 28) / 4
                    g = int(rng.integers(60, 130))
                    d.rectangle((xx + 4, y + 30, xx + (cw - 28) / 4 - 4, y + ch * 0.55), fill=(g, g + 8, g + 16))
                d.rectangle((x + 10, y + ch * 0.56, x + cw - 10, y + ch - 12), fill=c)
                for k in range(9):
                    xx = x + 10 + k * (cw - 20) / 9
                    d.line((xx, y + ch * 0.56, xx, y + ch - 12), fill=tuple(int(v * 0.86) for v in c), width=2)
            else:
                x0, y0, x1, y1 = x + cw * 0.2, y + ch * 0.22, x + cw * 0.8, y + ch * 0.72
                lit = rng.random() < 0.16
                g = (250, 214, 140) if lit else tuple(int(v) for v in (np.array([60, 70, 84]) + rng.integers(-14, 34)))
                d.rectangle((x0 - 6, y0 - 6, x1 + 6, y1 + 6), fill=(214, 212, 206))
                d.rectangle((x0, y0, x1, y1), fill=g)
                if rng.random() < 0.6:
                    cc = tuple(int(v) for v in rng.integers(120, 215, 3))
                    d.rectangle((x0, y0, x0 + (x1 - x0) * 0.2, y1), fill=cc)
                    d.rectangle((x1 - (x1 - x0) * 0.2, y0, x1, y1), fill=cc)
                d.line(((x0 + x1) / 2, y0, (x0 + x1) / 2, y1), fill=(222, 220, 214), width=6)
                d.line((x0 - 10, y1 + 10, x1 + 10, y1 + 10), fill=(236, 240, 246), width=7)
                if rng.random() < 0.2:
                    d.rectangle((x1 - 12, y1 + 18, x1 + 34, y1 + 50), fill=(206, 206, 204), outline=(120, 120, 120), width=2)
    save(im.filter(ImageFilter.GaussianBlur(0.8)), "flats", 85)


def means():
    m = {}
    for f in glob.glob(f"{A}/surf/*_Color.jpg"):
        a = np.asarray(Image.open(f).convert("RGB").resize((64, 64))).astype(np.float32) / 255
        lin = a ** 2.2
        m[os.path.basename(f)[:-10]] = float((lin @ np.array([0.2126, 0.7152, 0.0722])).mean())
    json.dump(m, open(f"{A}/surf/mean.json", "w"))
    print(m)


timetable()
menu()
poster("p_phone", "НА УРОКЕ\nБЕЗ ТЕЛЕФОНА", "Уважай учителя\nи одноклассников", (236, 226, 206), (150, 40, 30))
poster("p_hands", "МОЙТЕ РУКИ\nПЕРЕД ЕДОЙ", "Здоровье начинается\nс чистых рук", (214, 230, 238), (28, 84, 130))
poster("p_fire", "ПРИ ПОЖАРЕ\nЗВОНИТЬ 01", "Сохраняйте спокойствие\nи выходите организованно", (240, 214, 200), (170, 30, 20))
board()
flats()
means()
