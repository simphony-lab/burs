"""School canteen food, modelled in detail once and shared by every tray: borscht with sour cream, mash with a cutlet and
gravy, buckwheat with sausages, pasta, bread, compote. Shapes are dense meshes with real relief, not painted cylinders."""
import math
import random

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise

from people import Mat, lin, mesh_obj

_c = {}


def mat(name, rgb, rough=0.5, spec=0.4, var=0.0, scale=60.0, bump=0.0, bscale=200.0, coat=0.0, sss=0.0, trans=0.0, rgb2=None, metal=0.0):
    if name in _c:
        return _c[name]
    M = Mat(name)
    M.set(color=lin(rgb), rough=rough, spec=spec, coat=coat, metal=metal)
    tc = M.node("ShaderNodeTexCoord")
    if var or rgb2:
        nz = M.node("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = scale
        nz.inputs["Detail"].default_value = 7.0
        nz.inputs["Roughness"].default_value = 0.62
        M.link(tc.outputs["Object"], nz.inputs["Vector"])
        rp = M.node("ShaderNodeValToRGB")
        rp.color_ramp.elements[0].position, rp.color_ramp.elements[1].position = 0.36, 0.66
        a, b = lin(rgb), lin(rgb2 or rgb)
        rp.color_ramp.elements[0].color = tuple(c * (1 - var) for c in a) + (1,)
        rp.color_ramp.elements[1].color = tuple(min(1, c * (1 + var)) for c in b) + (1,)
        M.link(nz.outputs[0], rp.inputs[0])
        M.link(rp.outputs[0], M.b.inputs["Base Color"])
    if bump:
        n2 = M.node("ShaderNodeTexNoise")
        n2.inputs["Scale"].default_value = bscale
        n2.inputs["Detail"].default_value = 5.0
        M.link(tc.outputs["Object"], n2.inputs["Vector"])
        bp = M.node("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        bp.inputs["Distance"].default_value = 0.0012
        M.link(n2.outputs[0], bp.inputs["Height"])
        M.link(bp.outputs[0], M.b.inputs["Normal"])
    if sss:
        M.set(sss=sss, sss_scale=0.004)
    if trans:
        M.b.inputs["Transmission Weight"].default_value = trans
        M.b.inputs["IOR"].default_value = 1.35
    _c[name] = M.m
    return M.m


class G:
    """One mesh made of many parts."""

    def __init__(self):
        self.v, self.f, self.mi, self.mats, self.n = [], [], [], [], 0

    def add(self, v, f, m):
        if m not in self.mats:
            self.mats.append(m)
        k = self.mats.index(m)
        v = np.asarray(v, float)
        self.v.append(v)
        self.f += [tuple(i + self.n for i in q) for q in f]
        self.mi += [k] * len(f)
        self.n += len(v)

    def lathe(self, prof, m, n=48, c=(0, 0, 0), wob=0.0, seed=0):
        r = random.Random(seed)
        ph = [r.uniform(0, 6.28) for _ in range(3)]
        V, F = [], []
        for rr, z in prof:
            for i in range(n):
                t = 2 * math.pi * i / n
                k = 1 + wob * (math.sin(2 * t + ph[0]) + 0.6 * math.sin(3 * t + ph[1]) + 0.4 * math.sin(5 * t + ph[2]))
                V.append((c[0] + math.cos(t) * rr * k, c[1] + math.sin(t) * rr * k, c[2] + z))
        for j in range(len(prof) - 1):
            for i in range(n):
                a, b = j * n + i, j * n + (i + 1) % n
                F.append((a, b, b + n, a + n))
        self.add(V, F, m)

    def blob(self, c, r, m, nu=22, nv=14, amp=0.12, freq=3.0, seed=0, flat=None, M=None, fn=None):
        """Lumpy ellipsoid; flat = lower cut plane (stands on the plate)."""
        V, F = [], []
        off = Vector((seed * 3.7, seed * 1.3, seed * 7.1))
        for j in range(nv + 1):
            ph = math.pi * j / nv
            for i in range(nu):
                th = 2 * math.pi * i / nu
                d = Vector((math.sin(ph) * math.cos(th), math.sin(ph) * math.sin(th), math.cos(ph)))
                k = 1 + amp * noise.noise(d * freq + off) + amp * 0.5 * noise.noise(d * freq * 2.7 + off)
                p = Vector((d.x * r[0] * k, d.y * r[1] * k, d.z * r[2] * k))
                if fn:
                    p = fn(p, d)
                if flat is not None:
                    p.z = max(p.z, flat)
                if M is not None:
                    p = M @ p
                V.append((p.x + c[0], p.y + c[1], p.z + c[2]))
        for j in range(nv):
            for i in range(nu):
                a, b = j * nu + i, j * nu + (i + 1) % nu
                F.append((a, a + nu, b + nu, b))
        self.add(V, F, m)

    def tube(self, pts, r, m, n=8, cap=True):
        P = [Vector(p) for p in pts]
        V, F = [], []
        up = Vector((0, 0, 1))
        for k, p in enumerate(P):
            d = (P[min(k + 1, len(P) - 1)] - P[max(k - 1, 0)]).normalized()
            a = d.cross(up)
            a = a.normalized() if a.length > 1e-4 else Vector((1, 0, 0))
            b = a.cross(d)
            rr = r(k / (len(P) - 1)) if callable(r) else r
            for i in range(n):
                t = 2 * math.pi * i / n
                q = p + (a * math.cos(t) + b * math.sin(t)) * rr
                V.append(tuple(q))
        for k in range(len(P) - 1):
            for i in range(n):
                a, b = k * n + i, k * n + (i + 1) % n
                F.append((a, b, b + n, a + n))
        if cap:
            F.append(tuple(range(n))[::-1])
            F.append(tuple((len(P) - 1) * n + i for i in range(n)))
        self.add(V, F, m)

    def disk(self, R, z, m, n=64, rings=14, h=None, c=(0, 0)):
        V, F = [(c[0], c[1], z + (h(0, 0) if h else 0))], []
        for j in range(1, rings + 1):
            for i in range(n):
                t = 2 * math.pi * i / n
                x, y = math.cos(t) * R * j / rings, math.sin(t) * R * j / rings
                V.append((c[0] + x, c[1] + y, z + (h(x, y) if h else 0)))
        for i in range(n):
            F.append((0, 1 + i, 1 + (i + 1) % n))
        for j in range(rings - 1):
            for i in range(n):
                a, b = 1 + j * n + i, 1 + j * n + (i + 1) % n
                F.append((a, a + n, b + n, b))
        self.add(V, F, m)

    def mesh(self, name):
        ob = mesh_obj(name, np.concatenate(self.v), self.f, self.mats)
        ob.data.polygons.foreach_set("material_index", self.mi)
        me = ob.data
        bpy.data.objects.remove(ob)
        return me


def thin_glass():
    """Clear glass that costs almost nothing: see-through with a reflection growing towards the edges."""
    if "thinglass" in _c:
        return _c["thinglass"]
    m = bpy.data.materials.new("thinglass")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    o, mx, tr, gl, lw = N("ShaderNodeOutputMaterial"), N("ShaderNodeMixShader"), N("ShaderNodeBsdfTransparent"), N("ShaderNodeBsdfGlossy"), N("ShaderNodeLayerWeight")
    tr.inputs[0].default_value = (0.90, 0.94, 0.94, 1)
    gl.inputs["Roughness"].default_value = 0.03
    lw.inputs[0].default_value = 0.28
    L(lw.outputs["Fresnel"], mx.inputs[0])
    L(tr.outputs[0], mx.inputs[1])
    L(gl.outputs[0], mx.inputs[2])
    L(mx.outputs[0], o.inputs[0])
    _c["thinglass"] = m
    return m


def crockery():
    return mat("plate", (0.90, 0.89, 0.85), 0.10, 0.55, coat=0.6)


def rim(g, R, z):
    """Two thin blue lines on the rim, like on every canteen plate."""
    blue = mat("rimblue", (0.16, 0.25, 0.48), 0.2, 0.5)
    for k in (0.0, 0.006):
        g.lathe([(R - 0.007 - k, z), (R - 0.0045 - k, z + 0.0006)], blue, 64)


def soup(seed=1):
    r = random.Random(seed)
    g = G()
    pl = crockery()
    g.lathe([(0.0, 0.004), (0.05, 0.004), (0.052, 0.0), (0.058, 0.0), (0.062, 0.006), (0.094, 0.030), (0.110, 0.037), (0.113, 0.0385), (0.112, 0.0405),
             (0.108, 0.0400), (0.092, 0.0345), (0.060, 0.0115), (0.0, 0.0095)], pl, 72)
    rim(g, 0.108, 0.0402)
    broth = mat("borscht", (0.42, 0.055, 0.035), 0.06, 0.5, var=0.25, scale=35, coat=0.8, rgb2=(0.56, 0.13, 0.05))
    zs = 0.0290
    g.disk(0.0855, zs, broth, 64, 18, lambda x, y: 0.0007 * noise.noise(Vector((x * 60, y * 60, seed))))
    beet, cab, car, pot = (mat("beet", (0.36, 0.03, 0.07), 0.25, 0.5, var=0.3), mat("cabbage", (0.76, 0.52, 0.30), 0.3, 0.5, var=0.2),
                           mat("carrot", (0.80, 0.33, 0.07), 0.3, 0.5, var=0.2), mat("potato", (0.83, 0.62, 0.33), 0.4, 0.4, var=0.15))
    for k in range(34):
        a, q = r.uniform(0, 6.28), 0.075 * math.sqrt(r.random())
        c = Vector((math.cos(a) * q, math.sin(a) * q, zs + r.uniform(-0.0015, 0.0012)))
        d = r.uniform(0, 6.28)
        L = r.uniform(0.008, 0.017)
        m = (beet, beet, cab, cab, car)[k % 5]
        pts = [c + Vector((math.cos(d + 0.5 * u) * L * u, math.sin(d + 0.5 * u) * L * u, 0.0012 * math.sin(3 * u))) for u in np.linspace(-1, 1, 5)]
        g.tube(pts, 0.0013 if m is not cab else 0.0019, m, 6)
    for k in range(5):
        a, q = r.uniform(0, 6.28), r.uniform(0.02, 0.066)
        g.blob((math.cos(a) * q, math.sin(a) * q, zs), (0.0085, 0.0075, 0.005), pot, 10, 7, 0.25, 2, k)
    cream = mat("smetana", (0.95, 0.93, 0.88), 0.25, 0.5, sss=0.3)

    def swirl(p, d):
        t = math.atan2(d.y, d.x)
        p.z += 0.0018 * math.sin(t * 2 + 7 * (1 - d.z)) * max(0, d.z)
        return p
    g.blob((0.012, -0.008, zs + 0.0008), (0.024, 0.021, 0.0062), cream, 32, 16, 0.10, 2.2, seed + 4, fn=swirl)
    herbs(g, r, lambda: (r.gauss(0, 0.034), r.gauss(0, 0.034)), zs + 0.0014, 90, 0.080)
    oil = mat("oil", (0.86, 0.42, 0.10), 0.03, 0.6, coat=1.0)
    for k in range(26):
        a, q = r.uniform(0, 6.28), 0.082 * math.sqrt(r.random())
        rr = r.uniform(0.0010, 0.0032)
        g.lathe([(rr, 0.0004), (rr * 0.7, 0.0010), (0.0, 0.0011)], oil, 10, (math.cos(a) * q, math.sin(a) * q, zs + 0.0002))
    return g.mesh(f"soup{seed}")


def herbs(g, r, pos, z, n, R):
    gr = mat("dill", (0.13, 0.30, 0.06), 0.6, 0.3, var=0.4, scale=400)
    V, F = [], []
    for _ in range(n):
        x, y = pos()
        if math.hypot(x, y) > R:
            continue
        zz = z(x, y) if callable(z) else z
        a, L, w = r.uniform(0, 3.14), r.uniform(0.0015, 0.0042), r.uniform(0.0004, 0.0009)
        dx, dy = math.cos(a), math.sin(a)
        b = len(V)
        V += [(x - dx * L - dy * w, y - dy * L + dx * w, zz + 0.0006), (x + dx * L - dy * w, y + dy * L + dx * w, zz + 0.0010 + r.uniform(0, 0.001)),
              (x + dx * L + dy * w, y + dy * L - dx * w, zz + 0.0008), (x - dx * L + dy * w, y - dy * L - dx * w, zz + 0.0004)]
        F.append((b, b + 1, b + 2, b + 3))
    if V:
        g.add(V, F, gr)


def plate(g):
    g.lathe([(0.0, 0.004), (0.060, 0.004), (0.062, 0.0), (0.068, 0.0), (0.074, 0.006), (0.100, 0.0145), (0.118, 0.0205), (0.121, 0.022), (0.120, 0.024),
             (0.116, 0.0235), (0.098, 0.0180), (0.074, 0.0105), (0.066, 0.0085), (0.0, 0.0085)], crockery(), 72)
    rim(g, 0.116, 0.0237)


def cutlet(g, c, rz, seed):
    crust = mat("crust", (0.36, 0.165, 0.055), 0.45, 0.5, var=0.45, scale=150, bump=1.0, bscale=420, rgb2=(0.62, 0.34, 0.12), coat=0.25)
    M = Matrix.Rotation(rz, 3, "Z")

    def fn(p, d):
        q = p * 1.0
        n = noise.noise(Vector((d.x * 9 + seed, d.y * 9, d.z * 9))) * 0.0022 + noise.noise(Vector((d.x * 24, d.y * 24 + seed, d.z * 24))) * 0.0013
        return q + d * n
    g.blob(c, (0.050, 0.031, 0.0135), crust, 56, 30, 0.10, 1.6, seed, flat=-0.010, M=M, fn=fn)


def mash(seed=2):
    r = random.Random(seed)
    g = G()
    plate(g)
    mm = mat("mash", (0.88, 0.78, 0.47), 0.42, 0.45, var=0.06, scale=90, bump=0.35, bscale=300, sss=0.25)

    def fn(p, d):
        t = math.atan2(d.y, d.x)
        rr = math.hypot(p.x, p.y)
        p.z += 0.0032 * math.sin(rr * 420 - t * 2.0) * max(0, d.z) ** 0.5      # ridges left by the spoon
        p.z -= 0.010 * math.exp(-(rr / 0.014) ** 2) * (d.z > 0)
        return p
    c = (-0.034, 0.014, 0.0085)
    g.blob(c, (0.056, 0.050, 0.030), mm, 72, 34, 0.12, 2.0, seed, flat=0.0, fn=fn)
    but = mat("butter", (0.95, 0.78, 0.25), 0.08, 0.6, coat=1.0, sss=0.2)
    g.blob((c[0] + 0.001, c[1], c[2] + 0.0225), (0.0125, 0.0115, 0.0042), but, 20, 10, 0.2, 2, 3)
    gravy = mat("gravy", (0.30, 0.13, 0.045), 0.10, 0.55, coat=0.9, var=0.2)
    g.blob((0.046, -0.018, 0.0088), (0.062, 0.046, 0.0035), gravy, 40, 10, 0.25, 1.4, seed + 9)
    cutlet(g, (0.048, -0.018, 0.020), 0.5, seed)
    g.blob((0.050, -0.022, 0.0325), (0.026, 0.015, 0.0022), gravy, 26, 8, 0.35, 1.6, seed + 5)
    herbs(g, r, lambda: (c[0] + r.gauss(0, 0.026), c[1] + r.gauss(0, 0.024)), lambda x, y: c[2] + 0.030 * math.sqrt(max(0.05, 1 - ((x - c[0]) / 0.056) ** 2 -
                                                                                                          ((y - c[1]) / 0.05) ** 2)), 60, 0.1)
    # two slices of pickle
    pk, pk2 = mat("pickle", (0.24, 0.34, 0.08), 0.2, 0.5, var=0.3), mat("pickle2", (0.62, 0.66, 0.30), 0.2, 0.5, var=0.15)
    for k in range(3):
        a = 2.0 + k * 0.33
        x, y = math.cos(a) * 0.080, -math.sin(a) * 0.078
        g.lathe([(0.0, 0.0), (0.0135, 0.0), (0.0140, 0.0015), (0.0135, 0.003)], pk, 24, (x, y, 0.0115 + 0.0012 * k))
        g.lathe([(0.0132, 0.003), (0.0, 0.0031)], pk2, 24, (x, y, 0.0115 + 0.0012 * k))
    return g.mesh(f"mash{seed}")


def grechka(seed=3):
    r = random.Random(seed)
    g = G()
    plate(g)
    gm = mat("buckwheat", (0.30, 0.155, 0.075), 0.5, 0.35, var=0.35, scale=300, rgb2=(0.50, 0.30, 0.16))
    # a mound of separate grains over a solid core
    g.blob((-0.030, 0.012, 0.0085), (0.052, 0.046, 0.022), gm, 40, 16, 0.15, 2, seed, flat=0)
    V, F = [], []
    tet = [(0.0021, 0, -0.0011), (-0.0011, 0.0019, -0.0011), (-0.0011, -0.0019, -0.0011), (0, 0, 0.0025), (0, 0, -0.0021)]
    fc = [(0, 1, 3), (1, 2, 3), (2, 0, 3), (1, 0, 4), (2, 1, 4), (0, 2, 4)]
    for k in range(1500):
        a, q = r.uniform(0, 6.28), math.sqrt(r.random())
        x, y = math.cos(a) * q * 0.060, math.sin(a) * q * 0.054
        z = 0.0225 * math.sqrt(max(0.0, 1 - (x / 0.054) ** 2 - (y / 0.048) ** 2)) + r.uniform(0.0003, 0.0022)
        Q = Vector((r.gauss(0, 1), r.gauss(0, 1), r.gauss(0, 1))).to_track_quat("Z", "Y").to_matrix()
        b = len(V)
        s = r.uniform(0.75, 1.1)
        for t in tet:
            p = Q @ Vector(t) * s
            V.append((p.x + x - 0.030, p.y + y + 0.012, p.z + z + 0.0085))
        F += [tuple(b + i for i in q_) for q_ in fc]
    g.add(V, F, gm)
    sa = mat("sosiska", (0.60, 0.24, 0.155), 0.22, 0.55, var=0.12, scale=80, coat=0.7, bump=0.2, bscale=250)
    for k, (y0, b) in enumerate(((-0.040, 0.10), (-0.064, -0.05))):
        pts = [(x, y0 + 0.012 * math.sin((x + 0.05) * 22 + b), 0.0215 + 0.001 * math.cos(x * 40)) for x in np.linspace(-0.045, 0.080, 22)]
        g.tube(pts, lambda u: 0.0112 * min(1, (1 - (2 * u - 1) ** 14)) ** 0.5 + 0.0004, sa, 20)
    ket = mat("ketchup", (0.50, 0.035, 0.02), 0.12, 0.55, coat=0.8)
    g.blob((0.074, 0.026, 0.0120), (0.018, 0.015, 0.0060), ket, 26, 12, 0.25, 2, seed + 8, flat=-0.002)
    return g.mesh(f"grechka{seed}")


def pasta(seed=4):
    r = random.Random(seed)
    g = G()
    plate(g)
    pm = mat("pasta", (0.90, 0.72, 0.36), 0.28, 0.5, var=0.08, coat=0.3, sss=0.15)
    dk = mat("pastain", (0.45, 0.30, 0.10), 0.6, 0.2)
    g.blob((-0.026, 0.012, 0.0085), (0.050, 0.046, 0.013), pm, 30, 10, 0.2, 2, seed, flat=0)
    for k in range(95):
        a, q = r.uniform(0, 6.28), math.sqrt(r.random())
        x, y = math.cos(a) * q * 0.052 - 0.026, math.sin(a) * q * 0.048 + 0.012
        z = 0.0085 + 0.020 * math.sqrt(max(0.05, 1 - q * q)) + r.uniform(-0.002, 0.004)
        d, tl = r.uniform(0, 6.28), r.gauss(0, 0.25)
        L = 0.0145
        pts = [(x + math.cos(d + u * 0.35) * L * u, y + math.sin(d + u * 0.35) * L * u, z + math.sin(tl) * L * u) for u in np.linspace(-1, 1, 5)]
        g.tube(pts, 0.0036, pm, 10, cap=False)
        g.tube([pts[0], pts[-1]], 0.0022, dk, 6)
    cutlet(g, (0.052, -0.022, 0.0195), -0.5, seed)
    herbs(g, r, lambda: (-0.026 + r.gauss(0, 0.026), 0.012 + r.gauss(0, 0.024)), 0.030, 45, 0.1)
    return g.mesh(f"pasta{seed}")


def bread(kind=0):
    """A slice standing out by its crust, pores and soft edges; kind 0 = rye, 1 = white."""
    g = G()
    crumb = mat(f"crumb{kind}", ((0.40, 0.25, 0.14), (0.86, 0.76, 0.56))[kind], 0.95, 0.1, var=0.25, scale=140, bump=1.0, bscale=520,
                rgb2=((0.52, 0.35, 0.21), (0.92, 0.85, 0.68))[kind])
    cr = mat(f"crustb{kind}", ((0.17, 0.085, 0.04), (0.55, 0.30, 0.11))[kind], 0.5, 0.35, var=0.3, scale=120, bump=0.5, bscale=300)
    n = 72
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        c, s = math.cos(t), math.sin(t)
        x = 0.045 * abs(c) ** 0.42 * (1 if c > 0 else -1) * (1 + 0.07 * (s > 0) * s)
        y = 0.041 * abs(s) ** (0.42 if s < 0 else 0.80) * (1 if s > 0 else -1)
        out.append((x, y))
    H = 0.0125
    V, F = [], []
    rows = [(0.955, 0.0), (0.99, 0.0012), (1.0, 0.004), (1.0, H - 0.004), (0.99, H - 0.0012), (0.955, H)]
    for k, z in rows:
        V += [(x * k, y * k, z) for x, y in out]
    for j in range(len(rows) - 1):
        for i in range(n):
            a, b = j * n + i, j * n + (i + 1) % n
            F.append((a, b, b + n, a + n))
    g.add(V, F, cr)
    for z, sg in ((H, 1), (0.0, -1)):
        V, F = [], []
        R = 16
        for j in range(R + 1):
            k = 0.956 * (1 - j / R)
            for x, y in out:
                p = noise.noise(Vector((x * k * 210 + 5, y * k * 210, 3.0 + kind)))
                q = noise.noise(Vector((x * k * 480, y * k * 480, 7.0 + kind)))
                V.append((x * k, y * k, z - sg * (max(0, p - 0.12) * 0.0045 + max(0, q) * 0.0012) * (j > 0)))
        for j in range(R):
            for i in range(n):
                a, b = j * n + i, j * n + (i + 1) % n
                F.append((a, b, b + n, a + n) if sg > 0 else (a, a + n, b + n, b))
        g.add(V, F, crumb)
    return g.mesh(f"bread{kind}")


def glass(kind=0):
    """Faceted canteen glass: 0 = dried-fruit compote, 1 = tea."""
    g = G()
    gl = thin_glass()
    n = 60

    def ring(r0, z, fac):
        o = []
        for i in range(n):
            t = 2 * math.pi * i / n
            k = 1 - fac * 0.045 * abs(math.sin(t * 5)) ** 1.5
            o.append((math.cos(t) * r0 * k, math.sin(t) * r0 * k, z))
        return o
    prof = [(0.024, 0.0, 0), (0.0275, 0.003, 1), (0.0325, 0.070, 1), (0.0338, 0.076, 0), (0.0350, 0.094, 0), (0.0335, 0.0945, 0), (0.0318, 0.076, 0), (0.0305, 0.070, 0),
            (0.0255, 0.010, 0), (0.0, 0.0085, 0)]
    V = [p for q in prof for p in ring(*q)]
    F = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(len(prof) - 1) for i in range(n)]
    g.add(V, F, gl)
    liq = mat("compote", (0.80, 0.40, 0.15), 0.04, 0.5, coat=0.6, var=0.1) if kind == 0 else mat("tea", (0.78, 0.40, 0.11), 0.04, 0.5, coat=0.6)
    g.lathe([(0.0, 0.0100), (0.0250, 0.0105), (0.0300, 0.068), (0.0297, 0.0690), (0.0, 0.0685)], liq, 40)
    if kind == 0:
        fr = mat("driedfruit", (0.22, 0.09, 0.03), 0.3, 0.5, var=0.4, coat=0.4)
        for k in range(4):
            a = k * 1.7
            g.blob((math.cos(a) * 0.014, math.sin(a) * 0.014, 0.0685), (0.0085, 0.006, 0.004), fr, 14, 8, 0.4, 2.5, k)
    return g.mesh(f"glass{kind}")


def tray():
    g = G()
    m = mat("tray", (0.44, 0.20, 0.11), 0.30, 0.45, var=0.12, scale=25, bump=0.25, bscale=600)
    n = 96

    def outline(hx, hy, z, e=0.16):
        o = []
        for i in range(n):
            t = 2 * math.pi * i / n
            c, s = math.cos(t), math.sin(t)
            o.append((hx * abs(c) ** e * (1 if c > 0 else -1), hy * abs(s) ** e * (1 if s > 0 else -1), z))
        return o
    rows = [outline(0.185, 0.128, 0.0), outline(0.196, 0.139, 0.012), outline(0.205, 0.148, 0.0195), outline(0.2065, 0.1495, 0.0185), outline(0.2035, 0.1465, 0.0215),
            outline(0.193, 0.136, 0.0135), outline(0.183, 0.126, 0.0035), outline(0.1, 0.07, 0.0030), outline(0.01, 0.007, 0.0030)]
    V = [p for q in rows for p in q]
    F = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(len(rows) - 1) for i in range(n)]
    g.add(V, F, m)
    return g.mesh("traym")


def cutlery(kind):
    g = G()
    st = mat("cutl", (0.72, 0.72, 0.73), 0.18, 0.5, metal=1.0)
    prof = {"fork": lambda u: 0.0035 + 0.0085 * max(0, 1 - abs(u - 0.80) / 0.13) if u < 0.9 else 0.011,
            "spoon": lambda u: 0.0035 + (0.0165 * math.sqrt(max(0, 1 - ((u - 0.84) / 0.16) ** 2)) if u > 0.68 else 0)}[kind]
    V, F = [], []
    N = 40
    for i in range(N + 1):
        u = i / N
        w = prof(u)
        x = -0.095 + 0.19 * u
        z = 0.004 + 0.005 * math.sin(math.pi * u) * (u < 0.75) + 0.006 * max(0, u - 0.8)
        dip = -0.0045 * math.sqrt(max(0, 1 - ((u - 0.84) / 0.16) ** 2)) if (kind == "spoon" and u > 0.68) else 0
        for k, a in enumerate((-1, -0.5, 0, 0.5, 1)):
            V.append((x, w * a, z + dip * (1 - a * a)))
    for i in range(N):
        for k in range(4):
            a = i * 5 + k
            F.append((a, a + 5, a + 6, a + 1))
    if kind == "fork":
        F = [f for f in F if f[0] // 5 < 35]
        for k in range(4):
            y = -0.0095 + k * 0.0063
            g.tube([(0.070, y, 0.0062), (0.085, y, 0.0072), (0.100, y * 0.96, 0.0095)], lambda u: 0.0013 - 0.0006 * u, st, 6)
    g.add(V, F, st)
    me = g.mesh(kind)
    return me


def salt():
    g = G()
    w = mat("saltpot", (0.88, 0.87, 0.83), 0.15, 0.5, coat=0.5)
    g.lathe([(0.0, 0.0), (0.019, 0.0), (0.021, 0.004), (0.0195, 0.030), (0.0165, 0.040), (0.0, 0.040)], w, 28)
    g.lathe([(0.0168, 0.040), (0.0172, 0.048), (0.012, 0.054), (0.0, 0.055)], mat("saltcap", (0.6, 0.6, 0.62), 0.25, 0.5, metal=1.0), 28)
    return g.mesh("saltpot")


def napkins():
    g = G()
    g.lathe([(0.0, 0.0), (0.026, 0.0), (0.030, 0.045), (0.028, 0.045), (0.024, 0.003), (0.0, 0.003)], mat("napglass", (0.45, 0.22, 0.12), 0.25, 0.5, coat=0.4), 32)
    pa = mat("napkin", (0.93, 0.92, 0.89), 0.9, 0.1, bump=0.4, bscale=300)
    r = random.Random(4)
    for k in range(9):
        a = math.pi * k / 9 + r.uniform(-0.1, 0.1)
        c, s = math.cos(a), math.sin(a)
        V = []
        for u in (-1, -0.33, 0.33, 1):
            for z in (0.006, 0.05, 0.078 + r.uniform(-0.006, 0.006) - 0.014 * abs(u)):
                w = 0.022 * u * (1 + 7 * max(0, z - 0.04))
                b = 0.0045 * math.sin(u * 4 + k) * (z > 0.04)
                V.append((c * w - s * b, s * w + c * b, z))
        g.add(V, [(i * 3 + j, i * 3 + j + 1, i * 3 + j + 4, i * 3 + j + 3) for i in range(3) for j in range(2)], pa)
    return g.mesh("napkins")


_m = {}


def get(k):
    if k not in _m:
        _m[k] = {"soup0": lambda: soup(1), "soup1": lambda: soup(5), "mash": mash, "grechka": grechka, "pasta": pasta, "rye": lambda: bread(0),
                 "white": lambda: bread(1), "compote": lambda: glass(0), "tea": lambda: glass(1), "tray": tray, "fork": lambda: cutlery("fork"),
                 "spoon": lambda: cutlery("spoon"), "salt": salt, "napkins": napkins}[k]()
    return _m[k]


def reset():
    _m.clear()
    _c.clear()


def put(k, loc, rz=0.0, s=1.0, col=None, parent=None):
    ob = bpy.data.objects.new(k, get(k))
    (col or bpy.context.scene.collection).objects.link(ob)
    ob.location, ob.rotation_euler, ob.scale = loc, (0, 0, rz), (s,) * 3
    if parent:
        ob.parent = parent
    return ob


def meal(M, seed, col=None):
    """A whole tray; M = matrix of the tray centre (x along the table, eater at -y). Returns the objects."""
    r = random.Random(seed)
    main = ("mash", "grechka", "pasta", "mash")[seed % 4]
    q = lambda x, y, z=0.0: (M @ Vector((x, y, z)))
    rz = M.to_euler().z
    out = [put("tray", q(0, 0), rz, 1.0, col)]
    z = 0.0032
    two = r.random() < 0.55
    out.append(put(main, q(-0.075, -0.015, z), rz + r.uniform(0, 6.28), 0.93, col))
    if two:
        out.append(put("soup%d" % (seed % 2), q(0.085, 0.030, z), rz + r.uniform(0, 6.28), 0.80, col))
        out.append(put("compote" if seed % 3 else "tea", q(0.155, -0.090, z), rz, 0.95, col))
        out.append(put("rye", q(0.075, -0.095, z), rz + r.uniform(-0.5, 0.5), 0.8, col))
    else:
        out.append(put("compote" if seed % 3 else "tea", q(0.120, 0.070, z), rz, 1.0, col))
        out.append(put("rye", q(0.095, -0.040, z), rz + r.uniform(-0.4, 0.4), 0.95, col))
        out.append(put("white", q(0.112, -0.028, z + 0.0125), rz + 0.5 + r.uniform(-0.4, 0.4), 0.95, col))
    f = put("fork", q(-0.182 if r.random() < 0.5 else 0.030, -0.030, z), rz + math.pi / 2 + r.uniform(-0.12, 0.12), 0.95, col)
    out.append(f)
    if two:
        out.append(put("spoon", q(0.160, 0.030, z), rz + math.pi / 2 + r.uniform(-0.1, 0.1), 0.95, col))
    return out
