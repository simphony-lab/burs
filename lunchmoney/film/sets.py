"""Locations of the film: the winter yard, the school corridor (with the entrance) and the canteen."""
import json
import math
import os
import random

import bpy
import numpy as np
from mathutils import Matrix, Vector

import food
from people import ASSETS, Mat, lin, mesh_obj

SURF = os.path.join(ASSETS, "surf")
GFX = os.path.join(ASSETS, "gfx")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MEAN = json.load(open(os.path.join(SURF, "mean.json")))


# ============================================================================ materials

def surf(name, tid, tint=None, scale=1.0, rough=None, rough_mul=1.0, bump=0.6, dirt=0.0, grime=None, metal=0.0, spec=0.4,
         contrast=1.0, rot=0.0, coat=0.0, snow=False):
    """Box-projected photo texture, recoloured to `tint` (sRGB), with large-scale dirt and grime near the floor."""
    M = Mat(name)
    tc = M.node("ShaderNodeTexCoord")
    mp = M.node("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale,) * 3
    mp.inputs["Rotation"].default_value = (0, 0, rot)
    M.link(tc.outputs["Object"], mp.inputs["Vector"])

    def tex(k, cs):
        p = os.path.join(SURF, f"{tid}_{k}.jpg")
        if not os.path.exists(p):
            return None
        t = M.node("ShaderNodeTexImage", projection="BOX", projection_blend=0.15)
        t.image = bpy.data.images.load(p, check_existing=True)
        t.image.colorspace_settings.name = cs
        M.link(mp.outputs[0], t.inputs["Vector"])
        return t.outputs[0]
    col = tex("Color", "sRGB")
    if tint is not None:
        bw = M.node("ShaderNodeRGBToBW")
        M.link(col, bw.inputs[0])
        k = M.math("DIVIDE", bw.outputs[0], MEAN[tid])
        if contrast != 1.0:
            k = M.math("POWER", k, contrast)
        vm = M.node("ShaderNodeVectorMath", operation="SCALE")
        vm.inputs[0].default_value = lin(tint)
        M.link(k, vm.inputs["Scale"])
        col = vm.outputs[0]
    dirt_out = None
    if dirt or grime:
        nz = M.node("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 0.9
        nz.inputs["Detail"].default_value = 9.0
        nz.inputs["Roughness"].default_value = 0.62
        M.link(tc.outputs["Object"], nz.inputs["Vector"])
        d = M.math("MULTIPLY", M.math("SUBTRACT", nz.outputs[0], 0.42), 3.2 * dirt, clamp=True) if dirt else None
        if grime:
            z0, h, amt = grime
            sep = M.node("ShaderNodeSeparateXYZ")
            M.link(tc.outputs["Object"], sep.inputs[0])
            g = M.math("SUBTRACT", 1.0, M.math("DIVIDE", M.math("SUBTRACT", sep.outputs[2], z0), h), clamp=True)
            g = M.math("MULTIPLY", M.math("MULTIPLY", M.math("POWER", g, 2.0), amt), M.math("ADD", nz.outputs[0], 0.35), clamp=True)
            d = M.math("ADD", d, g, clamp=True) if d is not None else g
        dirt_out = d
        mx = M.node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
        M.link(d, mx.inputs[0])
        M.link(col, mx.inputs[6])
        mx.inputs[7].default_value = (0.30, 0.25, 0.19, 1)
        col = mx.outputs[2]
    M.link(col, M.b.inputs["Base Color"])
    r = tex("Roughness", "Non-Color") if rough is None else None
    if r is not None:
        r = M.math("MULTIPLY", r, rough_mul, clamp=True)
    if dirt_out is not None:
        r = M.math("ADD", r if r is not None else rough, M.math("MULTIPLY", dirt_out, 0.25), clamp=True)
    if r is not None:
        M.link(r, M.b.inputs["Roughness"])
    else:
        M.set(rough=rough)
    n = tex("NormalGL", "Non-Color")
    if n is not None and bump:
        nm = M.node("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = bump
        M.link(n, nm.inputs["Color"])
        M.link(nm.outputs[0], M.b.inputs["Normal"])
    M.set(metal=metal, spec=spec, coat=coat, coat_rough=0.15)
    return M.m


def plain(name, rgb, rough=0.6, spec=0.4, metal=0.0, coat=0.0, bump=0.0, scale=60.0, var=0.0, trans=0.0):
    M = Mat(name)
    M.set(color=lin(rgb), rough=rough, spec=spec, metal=metal, coat=coat)
    if bump or var:
        nz = M.node("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = scale
        nz.inputs["Detail"].default_value = 6.0
        tc = M.node("ShaderNodeTexCoord")
        M.link(tc.outputs["Object"], nz.inputs["Vector"])
        if var:
            mx = M.node("ShaderNodeMix", data_type="RGBA")
            M.link(nz.outputs[0], mx.inputs[0])
            mx.inputs[6].default_value = tuple(c * (1 - var) for c in lin(rgb)) + (1,)
            mx.inputs[7].default_value = tuple(min(1, c * (1 + var)) for c in lin(rgb)) + (1,)
            M.link(mx.outputs[2], M.b.inputs["Base Color"])
        if bump:
            bp = M.node("ShaderNodeBump")
            bp.inputs["Strength"].default_value = bump
            bp.inputs["Distance"].default_value = 0.002
            M.link(nz.outputs[0], bp.inputs["Height"])
            M.link(bp.outputs[0], M.b.inputs["Normal"])
    if trans:
        M.b.inputs["Transmission Weight"].default_value = trans
        M.b.inputs["IOR"].default_value = 1.33
    return M.m


def emit(name, rgb, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = tuple(rgb) + (1,)
    e.inputs[1].default_value = strength
    nt.links.new(e.outputs[0], o.inputs[0])
    m.cycles.emission_sampling = "NONE"      # area lights do the lighting, this is only the visible glow
    return m


def picture(name, file, rough=0.5, emission=0.0, coat=0.0):
    M = Mat(name)
    t = M.node("ShaderNodeTexImage")
    t.image = bpy.data.images.load(os.path.join(GFX, file + ".jpg"), check_existing=True)
    M.link(t.outputs[0], M.b.inputs["Base Color"])
    M.set(rough=rough, coat=coat)
    if emission:
        M.link(t.outputs[0], M.b.inputs["Emission Color"])
        M.b.inputs["Emission Strength"].default_value = emission
    return M.m


def pane(name="pane", rough=0.02):
    """Window glass: mostly transparent, reflects at grazing angles, does not block light."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    mx = nt.nodes.new("ShaderNodeMixShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    gl = nt.nodes.new("ShaderNodeBsdfGlossy")
    gl.inputs["Roughness"].default_value = rough
    tr.inputs[0].default_value = (0.93, 0.96, 0.95, 1)
    fr = nt.nodes.new("ShaderNodeFresnel")
    ge = nt.nodes.new("ShaderNodeNewGeometry")            # seen from either side it is the same thin glass, never a mirror
    io = nt.nodes.new("ShaderNodeMapRange")
    io.inputs["To Min"].default_value, io.inputs["To Max"].default_value = 1.45, 1 / 1.45
    nt.links.new(ge.outputs["Backfacing"], io.inputs[0])
    nt.links.new(io.outputs[0], fr.inputs[0])
    lp = nt.nodes.new("ShaderNodeLightPath")
    ml = nt.nodes.new("ShaderNodeMath")
    ml.operation = "MULTIPLY"
    nt.links.new(fr.outputs[0], ml.inputs[0])
    nt.links.new(lp.outputs["Is Camera Ray"], ml.inputs[1])
    nt.links.new(ml.outputs[0], mx.inputs[0])
    nt.links.new(tr.outputs[0], mx.inputs[1])
    nt.links.new(gl.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], o.inputs[0])
    return m


# ============================================================================ geometry

class Batch:
    """Collects boxes per material and emits one mesh each (fast to build and to trace)."""

    def __init__(self, name):
        self.name = name
        self.v, self.f, self.mi, self.mats = [], [], [], []

    def _mat(self, m):
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def box(self, x0, x1, y0, y1, z0, z1, mat, M=None):
        b = len(self.v)
        c = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        if M is not None:
            c = [tuple(M @ Vector(p)) for p in c]
        self.v += c
        k = self._mat(mat)
        for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.f.append(tuple(b + i for i in q))
            self.mi.append(k)

    def cyl(self, p0, p1, r, mat, n=10, r1=None):
        p0, p1 = Vector(p0), Vector(p1)
        d = (p1 - p0).normalized()
        a = d.orthogonal().normalized()
        c = d.cross(a)
        b = len(self.v)
        r1 = r if r1 is None else r1
        for p, rr in ((p0, r), (p1, r1)):
            for i in range(n):
                t = 2 * math.pi * i / n
                self.v.append(tuple(p + (a * math.cos(t) + c * math.sin(t)) * rr))
        k = self._mat(mat)
        for i in range(n):
            j = (i + 1) % n
            self.f.append((b + i, b + j, b + n + j, b + n + i))
            self.mi.append(k)
        self.f.append(tuple(b + n + i for i in range(n)))
        self.mi.append(k)
        self.f.append(tuple(b + i for i in reversed(range(n))))
        self.mi.append(k)

    def lathe(self, c, prof, mat, n=20):
        b = len(self.v)
        for r, z in prof:
            for i in range(n):
                t = 2 * math.pi * i / n
                self.v.append((c[0] + math.cos(t) * r, c[1] + math.sin(t) * r, c[2] + z))
        k = self._mat(mat)
        for j in range(len(prof) - 1):
            for i in range(n):
                i2 = (i + 1) % n
                self.f.append((b + j * n + i, b + j * n + i2, b + (j + 1) * n + i2, b + (j + 1) * n + i))
                self.mi.append(k)

    def done(self, bevel=0.0, smooth=False):
        if not self.f:
            return None
        ob = mesh_obj(self.name, self.v, self.f, self.mats, smooth=smooth)
        ob.data.polygons.foreach_set("material_index", self.mi)
        if smooth:
            ob.data.shade_smooth_by_angle(angle=math.radians(40)) if hasattr(ob.data, "shade_smooth_by_angle") else None
            try:
                bpy.context.view_layer.objects.active = ob
                ob.select_set(True)
                bpy.ops.object.shade_auto_smooth(angle=math.radians(40))
                ob.select_set(False)
            except Exception:
                pass
        if bevel:
            m = ob.modifiers.new("bev", "BEVEL")
            m.width = bevel
            m.segments = 2
            m.limit_method = "ANGLE"
        return ob


def quad(name, c, u, v, mat):
    """Textured rectangle: centre, half-extent vectors."""
    c, u, v = Vector(c), Vector(u), Vector(v)
    return mesh_obj(name, [c - u - v, c + u - v, c + u + v, c - u + v], [(0, 1, 2, 3)], [mat], [(0, 0), (1, 0), (1, 1), (0, 1)],
                    smooth=False)


def text(body, loc, rot, size, mat):
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body = body
    cu.font = bpy.data.fonts.load(FONT, check_existing=True)
    cu.size = size
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = 0.0015
    ob = bpy.data.objects.new("txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    ob.location, ob.rotation_euler = loc, rot
    ob.data.materials.append(mat)
    return ob


_props = {}


def prop(pid, loc, rz=0.0, s=1.0, rot=None):
    if pid not in _props or _props[pid] is None:
        with bpy.data.libraries.load(os.path.join(ASSETS, "props.blend")) as (a, d):
            d.meshes = [pid]
        _props[pid] = d.meshes[0]
    ob = bpy.data.objects.new(pid, _props[pid])
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot or (0, 0, rz)
    ob.scale = (s,) * 3
    return ob


def area(name, loc, size, energy, color=(1, 1, 1), look=None, rot=None, spread=None):
    ld = bpy.data.lights.new(name, "AREA")
    ld.shape = "RECTANGLE"
    ld.size, ld.size_y = size
    ld.energy = energy
    ld.color = color
    if spread:
        ld.spread = math.radians(spread)
    ob = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    if look is not None:
        ob.rotation_euler = Vector(look).to_track_quat("-Z", "Y").to_euler()
    if rot is not None:
        ob.rotation_euler = rot
    ob.visible_camera = False
    ob.visible_glossy = True
    return ob


def sun(elev, azim, energy, color=(1, 0.92, 0.8), angle=0.6):
    """azim: compass-like, 0 = +Y, 90 = +X: where the sun stands."""
    ld = bpy.data.lights.new("sun", "SUN")
    ld.energy, ld.color, ld.angle = energy, color, math.radians(angle)
    ob = bpy.data.objects.new("sun", ld)
    bpy.context.scene.collection.objects.link(ob)
    e, a = math.radians(elev), math.radians(azim)
    d = Vector((math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), math.sin(e)))
    ob.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return ob, d


def world(zenith, horizon, strength, sund=None, glow=0.0):
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    out, bg, tc, sep, mr, mx = (N("ShaderNodeOutputWorld"), N("ShaderNodeBackground"), N("ShaderNodeTexCoord"),
                                N("ShaderNodeSeparateXYZ"), N("ShaderNodeMapRange"), N("ShaderNodeMix"))
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    mr.inputs["From Min"].default_value = -0.02
    mr.inputs["From Max"].default_value = 0.55
    mr.interpolation_type = "SMOOTHSTEP"
    nt.links.new(sep.outputs[2], mr.inputs[0])
    mx.data_type = "RGBA"
    nt.links.new(mr.outputs[0], mx.inputs[0])
    mx.inputs[6].default_value = tuple(horizon) + (1,)
    mx.inputs[7].default_value = tuple(zenith) + (1,)
    c = mx.outputs[2]
    if sund is not None and glow:
        dt, pw, ml, ad = N("ShaderNodeVectorMath"), N("ShaderNodeMath"), N("ShaderNodeVectorMath"), N("ShaderNodeVectorMath")
        dt.operation = "DOT_PRODUCT"
        nt.links.new(tc.outputs["Generated"], dt.inputs[0])
        dt.inputs[1].default_value = tuple(sund)
        pw.operation = "POWER"
        cl = N("ShaderNodeClamp")
        nt.links.new(dt.outputs["Value"], cl.inputs[0])
        nt.links.new(cl.outputs[0], pw.inputs[0])
        pw.inputs[1].default_value = 14.0
        ml.operation = "SCALE"
        ml.inputs[0].default_value = (1.0 * glow, 0.82 * glow, 0.60 * glow)
        nt.links.new(pw.outputs[0], ml.inputs["Scale"])
        ad.operation = "ADD"
        nt.links.new(c, ad.inputs[0])
        nt.links.new(ml.outputs[0], ad.inputs[1])
        c = ad.outputs[0]
    # clouds: soft streaks
    nz = N("ShaderNodeTexNoise")
    mp = N("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.2, 1.2, 5.0)
    nt.links.new(tc.outputs["Generated"], mp.inputs[0])
    nt.links.new(mp.outputs[0], nz.inputs["Vector"])
    nz.inputs["Scale"].default_value = 1.6
    nz.inputs["Detail"].default_value = 6
    m2 = N("ShaderNodeMix")
    m2.data_type = "RGBA"
    r2 = N("ShaderNodeMapRange")
    r2.inputs["From Min"].default_value, r2.inputs["From Max"].default_value = 0.42, 0.75
    r2.inputs["To Max"].default_value = 0.55
    nt.links.new(nz.outputs[0], r2.inputs[0])
    nt.links.new(r2.outputs[0], m2.inputs[0])
    nt.links.new(c, m2.inputs[6])
    m2.inputs[7].default_value = tuple(min(1.5, h * 1.08) for h in horizon) + (1,)
    nt.links.new(m2.outputs[2], bg.inputs[0])
    bg.inputs[1].default_value = strength
    nt.links.new(bg.outputs[0], out.inputs[0])


# ============================================================================ shared school parts

class School:
    def __init__(self, seed=4):
        _props.clear()
        self.r = random.Random(seed)
        self.m = dict(
            green=surf("wall_paint", "PaintedPlaster017", (0.50, 0.58, 0.47), 0.45, rough_mul=0.55, bump=0.5, dirt=0.22, grime=(0, 0.7, 0.8), spec=0.5),
            white=surf("wall_white", "Plaster001", (0.83, 0.81, 0.75), 0.4, bump=0.7, dirt=0.16),
            ceil=surf("ceiling", "Plaster001", (0.86, 0.85, 0.81), 0.35, bump=0.4, dirt=0.10),
            stripe=plain("stripe", (0.23, 0.30, 0.24), 0.4),
            skirting=plain("skirting", (0.30, 0.19, 0.13), 0.45, var=0.2),
            frame=plain("frame", (0.86, 0.85, 0.81), 0.35, bump=0.15, scale=30, var=0.06),
            sill=plain("sill", (0.82, 0.81, 0.77), 0.3, var=0.08),
            door=surf("doorwood", "Wood026", (0.46, 0.30, 0.18), 0.9, rough=0.35, bump=0.3, dirt=0.15, spec=0.45),
            metal=plain("steel", (0.62, 0.62, 0.63), 0.28, metal=1.0),
            dark=plain("darkgap", (0.03, 0.03, 0.03), 0.8),
            rad=plain("radiator", (0.80, 0.78, 0.71), 0.38, bump=0.2, scale=25, var=0.08),
            lamp=emit("tube", (0.96, 1.0, 0.94), 7.0),
            lampbox=plain("lampbox", (0.85, 0.85, 0.83), 0.4),
            pane=pane(),
            black=plain("blk", (0.05, 0.05, 0.055), 0.4),
            red=plain("redp", (0.62, 0.08, 0.06), 0.35),
        )

    def wall(self, b, axis, c0, c1, a0, a1, H, holes, panel=1.5, lo=None, hi=None, inner=None):
        """Wall slab between planes c0..c1 (thickness) along `axis` ('y' = runs along y) with rectangular holes."""
        lo, hi = lo or self.m["green"], hi or self.m["white"]

        def bx(u0, u1, z0, z1):
            if u1 - u0 < 1e-4 or z1 - z0 < 1e-4:
                return
            for za, zb, mt in ((z0, min(z1, panel), lo), (max(z0, panel), z1, hi)):
                if zb - za > 1e-4:
                    if axis == "y":
                        b.box(c0, c1, u0, u1, za, zb, mt)
                    else:
                        b.box(u0, u1, c0, c1, za, zb, mt)
        u = a0
        for h0, h1, z0, z1 in sorted(holes):
            bx(u, h0, 0, H)
            bx(h0, h1, 0, z0)
            bx(h0, h1, z1, H)
            u = h1
        bx(u, a1, 0, H)
        # painted border + skirting on the inner side
        if inner:
            s = 0.004
            cs = (inner, inner + s) if inner > (c0 + c1) / 2 else (inner - s, inner)
            ck = (inner, inner + 0.018) if inner > (c0 + c1) / 2 else (inner - 0.018, inner)
            u = a0
            for h0, h1, z0, z1 in sorted(holes) + [(a1, a1, 0, 0)]:
                for (p0, p1, zz0, zz1, cc, mt) in ((u, h0, panel - 0.012, panel + 0.018, cs, self.m["stripe"]),
                                                   (u, h0, 0, 0.09, ck, self.m["skirting"])):
                    if p1 - p0 > 1e-3:
                        b.box(cc[0], cc[1], p0, p1, zz0, zz1, mt) if axis == "y" else b.box(p0, p1, cc[0], cc[1], zz0, zz1, mt)
                if z0 > panel or z0 > 0.2:
                    b.box(ck[0], ck[1], h0, h1, 0, 0.09, self.m["skirting"]) if axis == "y" else \
                        b.box(h0, h1, ck[0], ck[1], 0, 0.09, self.m["skirting"])
                u = h1

    def window(self, b, x_in, x_out, y0, y1, z0, z1, radiator=True, plant=None):
        """Three-part window in a wall that runs along y; x_in = inner face of the wall."""
        m = self.m
        d = 1 if x_out > x_in else -1
        xf = x_in + d * 0.16
        a, c = sorted((xf, xf + d * 0.06))
        w = y1 - y0
        for u in (y0, y0 + w * 0.36, y1 - 0.06):
            b.box(a, c, u, u + 0.06, z0, z1, m["frame"])
        for z in (z0, z1 - 0.06):
            b.box(a + 0.003, c - 0.003, y0, y1, z, z + 0.06, m["frame"])
        b.box(a, c, y0, y0 + w * 0.36, z1 - 0.52, z1 - 0.47, m["frame"])
        b.box(a - 0.01, c + 0.01, y0 + w * 0.36 - 0.05, y0 + w * 0.36 - 0.03, z0 + 0.75, z0 + 0.87, m["metal"])
        q = sorted((x_in - d * 0.16, x_in + d * 0.16))
        b.box(q[0], q[1], y0 - 0.06, y1 + 0.06, z0 - 0.035, z0 + 0.004, m["sill"])
        g = xf + d * 0.03
        quad("glass", (g, (y0 + y1) / 2, (z0 + z1) / 2), (0, w / 2, 0), (0, 0, (z1 - z0) / 2), m["pane"])
        if radiator:
            n = 11
            yy = (y0 + y1) / 2 - n * 0.045
            xr = x_in - d * 0.10
            for k in range(n):
                for dx in (-0.032, 0.032):
                    b.cyl((xr + dx, yy + k * 0.09, 0.16), (xr + dx, yy + k * 0.09, 0.74), 0.025, m["rad"], 8)
            for z in (0.18, 0.72):
                b.cyl((xr, yy - 0.05, z), (xr, yy + n * 0.09 - 0.04, z), 0.03, m["rad"], 8)
            yr = y1 + 0.16                                   # the riser stands between the windows
            for z in (0.18, 0.72):
                b.cyl((xr, yy + n * 0.09 - 0.05, z), (xr, yr, z), 0.014, m["rad"], 8)
            b.cyl((xr, yr, 0.0), (xr, yr, self.H), 0.016, m["rad"], 8)
        if plant:
            prop(plant, (x_in - d * 0.02 + d * 0.06, y0 + self.r.uniform(0.3, w - 0.3), z0), self.r.uniform(0, 6), 1.0 if plant.endswith("4") else 0.5)

    def tube_lamp(self, b, x, y, z, along="y", on=True, L=1.24):
        m = self.m
        hx, hy = (0.075, L / 2) if along == "y" else (L / 2, 0.075)
        b.box(x - hx, x + hx, y - hy, y + hy, z - 0.05, z, m["lampbox"])
        for o in (-0.036, 0.036):
            if along == "y":
                b.cyl((x + o, y - L / 2 + 0.03, z - 0.075), (x + o, y + L / 2 - 0.03, z - 0.075), 0.014, m["lamp"] if on else m["lampbox"], 8)
            else:
                b.cyl((x - L / 2 + 0.03, y + o, z - 0.075), (x + L / 2 - 0.03, y + o, z - 0.075), 0.014, m["lamp"] if on else m["lampbox"], 8)

    def door(self, b, x, y, d, label=None, w=0.92, H=2.08):
        """Classroom door on a wall along y; d = direction into the corridor (+1/-1)."""
        m = self.m
        s = lambda a, c: sorted((x + d * a, x + d * c))
        for u0, u1, z0, z1 in ((y - w / 2 - 0.09, y - w / 2, 0, H + 0.09), (y + w / 2, y + w / 2 + 0.09, 0, H + 0.09),
                               (y - w / 2, y + w / 2, H, H + 0.09)):
            b.box(*s(-0.01, 0.035), u0, u1, z0, z1, m["frame"])
        b.box(*s(-0.02, 0.012), y - w / 2, y + w / 2, 0.01, H, m["door"])
        for z0, z1 in ((0.18, 0.92), (1.08, 1.92)):
            b.box(*s(0.012, 0.02), y - w / 2 + 0.13, y + w / 2 - 0.13, z0, z1, m["door"])
        b.cyl((x + d * 0.012, y + w / 2 - 0.09, 1.02), (x + d * 0.07, y + w / 2 - 0.09, 1.02), 0.011, m["metal"], 8)
        b.cyl((x + d * 0.065, y + w / 2 - 0.08, 1.02), (x + d * 0.065, y + w / 2 - 0.21, 1.02), 0.01, m["metal"], 8)
        if label:
            b.box(*s(0.012, 0.017), y - 0.09, y + 0.09, 1.60, 1.70, m["frame"])
            text(label, (x + d * 0.019, y, 1.65), (math.pi / 2, 0, math.pi / 2 * d), 0.075, m["black"])


def poster(img, x, y, z, w, h, d, axis="y"):
    mt = bpy.data.materials.get("pic_" + img) or picture("pic_" + img, img, 0.55)
    mt.name = "pic_" + img
    if axis == "y":
        return quad("poster", (x + d * 0.006, y, z), (0, w / 2 * d, 0), (0, 0, h / 2), mt)
    return quad("poster", (x, y + d * 0.006, z), (-w / 2 * d, 0, 0), (0, 0, h / 2), mt)


def backpack(loc, rz, rgb, s=1.0, lay=False):
    """Simple school backpack: superellipsoid body, front pocket, straps."""
    mt = plain(f"bp{rgb}", rgb, 0.8, bump=0.5, scale=300, var=0.15)
    dk = bpy.data.materials.get("bpd") or plain("bpd", (0.06, 0.06, 0.065), 0.7, bump=0.4, scale=300)

    def se(cx, cy, cz, rx, ry, rz_, n=16, m=10, e=0.45):
        v, f = [], []
        sp = lambda a, p: math.copysign(abs(a) ** p, a)
        for j in range(m + 1):
            ph = -math.pi / 2 + math.pi * j / m
            for i in range(n):
                th = 2 * math.pi * i / n
                v.append((cx + rx * sp(math.cos(ph), e) * sp(math.cos(th), e), cy + ry * sp(math.cos(ph), e) * sp(math.sin(th), e),
                          cz + rz_ * sp(math.sin(ph), e)))
        for j in range(m):
            for i in range(n):
                f.append((j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i))
        return v, f
    e = bpy.data.objects.new("bp", None)
    bpy.context.scene.collection.objects.link(e)
    for (a, mm) in ((se(0, 0, 0.21, 0.15, 0.085, 0.21), mt), (se(0, -0.085, 0.14, 0.115, 0.05, 0.11), mt), (se(0, 0.09, 0.22, 0.10, 0.02, 0.17), dk),
                    (se(0.07, 0.10, 0.22, 0.02, 0.035, 0.16), dk), (se(-0.07, 0.10, 0.22, 0.02, 0.035, 0.16), dk)):
        o = mesh_obj("bpm", a[0], a[1], [mm])
        o.parent = e
    e.location = loc
    e.rotation_euler = (math.radians(-80) if lay else math.radians(-8), 0, rz)
    e.scale = (s,) * 3
    return e


# ============================================================================ corridor (scenes 2 and 4)

class Corridor(School):
    """x: -1.75 (classrooms, lockers) .. 1.75 (windows); y: 0 (street entrance) .. 46. Height 3.25."""
    X, L, H = 1.75, 46.0, 3.25
    LOCK0, LOCKW, LOCKN = 13.2, 0.46, 15

    def __init__(self, sunny=True, focus=(10.0, 21.0), sun_e=6.5):
        self.sun_e = sun_e
        self.focus = focus
        super().__init__()
        X, L, H, m = self.X, self.L, self.H, self.m
        m["floor"] = surf("lino", "WoodFloor051", (0.36, 0.245, 0.165), 0.55, rough=0.24, bump=0.12, dirt=0.35, spec=0.5, rot=math.pi / 2)
        m["lock"] = surf("lockers", "Metal032", (0.30, 0.37, 0.42), 1.2, rough=0.42, bump=0.3, dirt=0.35, grime=(0, 0.5, 0.7), spec=0.5)
        b = Batch("corr")
        b.box(-X, X, 0, L, -0.05, 0, m["floor"])
        b.box(-X - 0.2, X + 0.4, -0.2, L, H, H + 0.1, m["ceil"])
        wins = [(y, y + 2.1, 0.92, 2.78) for y in np.arange(3.2, L - 3, 3.5)]
        self.wins = wins
        self.wall(b, "y", X, X + 0.38, -0.2, L, H, wins, inner=X)
        self.wall(b, "y", -X - 0.15, -X, -0.2, L, H, [], inner=-X)
        self.wall(b, "x", L, L + 0.15, -X, X, H, [], inner=L)
        # street entrance
        self.wall(b, "x", -0.38, 0.0, -X, X, H, [(-0.95, 0.95, 0.0, 2.45)], inner=None)
        for i, w in enumerate(wins):
            self.window(b, X, X + 0.38, *w, radiator=True, plant=("potted_plant_04" if i % 3 == 0 else "potted_plant_02" if i % 4 == 1 else None))
        for y, lab in ((4.4, "11"), (8.4, "12"), (11.6, "13"), (22.6, "14"), (27.0, "15"), (31.5, "16"), (36.0, "17"), (40.5, "18")):
            self.door(b, -X, y, 1, lab)
        for y in np.arange(2.2, L, 3.5):
            self.tube_lamp(b, 0.0, y, H, "y", on=True)
        # beams
        for y in np.arange(5.6, L, 7.0):
            b.box(-X, X, y - 0.12, y + 0.12, H - 0.16, H, m["ceil"])
        self._lockers()
        self._entrance(b)
        b.done()
        poster("timetable", -X, 6.4, 1.62, 1.25, 0.9, 1)
        poster("board", -X, 10.0, 1.65, 1.3, 0.82, 1)
        poster("p_phone", -X, 24.6, 1.65, 0.5, 0.68, 1)
        poster("p_fire", -X, 25.3, 1.65, 0.5, 0.68, 1)
        poster("board", -X, 29.3, 1.65, 1.3, 0.82, 1)
        poster("p_fire", -X, 2.6, 1.7, 0.45, 0.6, 1)
        prop("fire_alarm", (-X + 0.02, 12.45, 1.45), rot=(0, 0, math.pi / 2))
        prop("korean_fire_extinguisher_01", (-X + 0.2, 21.4, 0.0), 1.2)
        prop("wall_clock", (-X + 0.03, 21.3, 2.35), rot=(0, 0, math.pi / 2))
        prop("security_camera_01", (-X + 0.25, 12.2, 2.75), rot=(0, 0, math.pi / 2), s=0.6)
        for y, c in ((7.35, (0.16, 0.2, 0.36)), (14.4, (0.38, 0.1, 0.1)), (18.0, (0.12, 0.12, 0.13)), (24.9, (0.2, 0.3, 0.2)), (25.3, (0.15, 0.16, 0.3))):
            backpack((X - 0.36, y, 0), self.r.uniform(1.2, 1.9), c)
        self._light(sunny)

    def _lockers(self):
        m, X, W = self.m, self.X, self.LOCKW
        x0, D, Z0, Z1 = -X, 0.50, 0.08, 1.96
        self.lx = x0 + D
        b = Batch("lockers")
        n = self.LOCKN
        ya = self.LOCK0
        b.box(x0, x0 + D - 0.03, ya, ya + n * W, 0, Z0, m["dark"])
        b.box(x0, x0 + D, ya, ya + n * W, Z1, Z1 + 0.03, m["lock"])
        b.box(x0, x0 + D, ya, ya + n * W, Z0 - 0.02, Z0, m["lock"])
        b.box(x0, x0 + 0.01, ya, ya + n * W, Z0, Z1, m["lock"])
        for i in range(n + 1):
            y = ya + i * W
            b.box(x0, x0 + D, y - 0.008, y + 0.008, Z0, Z1, m["lock"])
        b.done()
        self.doors = []
        dm = [m["lock"]]
        for i in range(n):
            y = ya + i * W
            d = Batch(f"ldoor{i}")
            w = W - 0.022
            d.box(-0.016, 0.0, 0, w, 0, Z1 - Z0 - 0.02, m["lock"])
            for k in range(5):
                for zz in (Z1 - Z0 - 0.20, 0.22):
                    d.box(0.0, 0.006, w * 0.25, w * 0.75, zz + k * 0.024, zz + k * 0.024 + 0.008, m["dark"])
            d.box(0.0, 0.022, w - 0.075, w - 0.055, 0.88, 1.0, m["metal"])
            d.box(0.0, 0.004, w * 0.36, w * 0.64, 1.40, 1.46, m["frame"])
            ob = d.done(bevel=0.003)
            ob.location = (self.lx, y + 0.011, Z0 + 0.01)
            self.doors.append(ob)
            t = text(str(101 + i), (0.0055, w / 2, 1.43), (math.pi / 2, 0, math.pi / 2), 0.05, m["black"])
            t.parent = ob

    def locker_center(self, i):
        return Vector((-self.X + 0.25, self.LOCK0 + (i + 0.5) * self.LOCKW, 0))

    def swing(self, i, keys):
        """keys: [(time s, angle deg)] door i opens outwards."""
        ob = self.doors[i]
        for t, a in keys:
            ob.rotation_euler = (0, 0, math.radians(-a))
            ob.keyframe_insert("rotation_euler", frame=t * 24 + 1)

    def swing_door(self, i, ang, length):
        """Locker door i follows ang(t seconds), frame by frame."""
        ob = self.doors[i]
        for f in range(int(length * 24) + 2):
            ob.rotation_euler = (0, 0, math.radians(-max(0.0, float(ang(np.float64(f / 24))))))
            ob.keyframe_insert("rotation_euler", index=2, frame=f + 1)

    def _entrance(self, b):
        m = self.m
        # frame, two glazed leaves on hinges
        for x0, x1, z0, z1 in ((-0.95, -0.88, 0, 2.45), (0.88, 0.95, 0, 2.45), (-0.88, 0.88, 2.10, 2.17), (-0.88, 0.88, 2.38, 2.45)):
            b.box(x0, x1, -0.26, -0.14, z0, z1, m["door"])
        quad("transom", (0, -0.2, 2.275), (0.88, 0, 0), (0, 0, 0.105), m["pane"])
        b.box(-1.2, 1.2, 0.02, 1.1, 0.0, 0.012, plain("mat", (0.10, 0.10, 0.11), 0.95, bump=0.8, scale=200))
        self.leaves = []
        for s in (-1, 1):
            d = Batch("leaf")
            w = 0.87
            xa = lambda a, c: sorted((-s * a, -s * c))
            for a0, a1, z0, z1 in ((0, 0.13, 0.01, 2.09), (w - 0.13, w, 0.01, 2.09), (0.13, w - 0.13, 0.01, 0.75), (0.13, w - 0.13, 1.95, 2.09)):
                d.box(*xa(a0, a1), -0.022, 0.022, z0, z1, m["door"])
            d.cyl((-s * (w - 0.07), 0.06, 0.95), (-s * (w - 0.07), 0.06, 1.35), 0.014, m["metal"], 8)
            for z in (0.97, 1.33):
                d.cyl((-s * (w - 0.07), 0.0, z), (-s * (w - 0.07), 0.06, z), 0.009, m["metal"], 6)
            ob = d.done()
            g = quad("leafglass", (-s * w / 2, 0, 1.35), ((w - 0.26) / 2, 0, 0), (0, 0, 0.6), m["pane"])
            g.parent = ob
            ob.location = (s * 0.88, -0.2, 0)
            self.leaves.append((ob, s))
        # outside: snow, bright facade far away
        sn = surf("snow_o", "Snow014", (0.88, 0.90, 0.95), 0.4, rough=0.7, bump=0.5)
        b.box(-14, 14, -30, -0.38, -0.12, -0.02, sn)
        quad("flats_o", (0, -30, 8), (-16, 0, 0), (0, 0, 9), picture("flats_o", "flats", 0.9))

    def open_doors(self, keys):
        for ob, s in self.leaves:
            for t, a in keys:
                ob.rotation_euler = (0, 0, math.radians(-s * a))
                ob.keyframe_insert("rotation_euler", frame=t * 24 + 1)

    def swing_leaf(self, i, ang, length):
        """Leaf i follows ang(t seconds) degrees exactly, frame by frame (somebody's hand is on it)."""
        ob, s = self.leaves[i]
        for f in range(int(length * 24) + 2):
            ob.rotation_euler = (0, 0, math.radians(-s * float(ang(np.float64(f / 24)))))
            ob.keyframe_insert("rotation_euler", index=2, frame=f + 1)
        for o in [ob]:
            for fc in o.animation_data.action.fcurves if hasattr(o.animation_data.action, "fcurves") else []:
                for k in fc.keyframe_points:
                    k.interpolation = "LINEAR"

    def _light(self, sunny):
        X = self.X
        _, d = sun(17 if sunny else 14, 74, self.sun_e, (1.0, 0.86, 0.68), 0.7)
        world((0.35, 0.5, 0.8), (0.80, 0.86, 0.95), 1.5)
        # windows and lamps near the action are separate lights, the rest of the corridor is lit by long merged ones
        fa, fb = self.focus
        near = [w for w in self.wins if w[1] > fa and w[0] < fb]
        for part in ([w for w in self.wins if w[1] <= fa], [w for w in self.wins if w[0] >= fb]) + tuple([w] for w in near):
            if part:
                y0, y1 = part[0][0], part[-1][1]
                n = len(part)
                area("win", (X + 0.10 if n == 1 else X - 0.02, (y0 + y1) / 2, 1.85), (1.8, y1 - y0 - 0.1), 34 * n, (0.80, 0.90, 1.0), look=(-1, 0, -0.18), spread=150)
        ys = np.arange(3.95, self.L, 7.0)
        for part in ([y for y in ys if y < fa - 2], [y for y in ys if y > fb + 2]) + tuple([y] for y in ys if fa - 2 <= y <= fb + 2):
            if len(part):
                area("tube", (0, (part[0] + part[-1]) / 2, self.H - 0.18), (0.3, 4.2 + part[-1] - part[0]), 26 * len(part), (0.90, 1.0, 0.86), look=(0, 0, -1))
        area("street", (0, -0.5, 1.4), (1.7, 2.1), 90, (0.86, 0.93, 1.0), look=(0, 1, -0.1), spread=130)


# ============================================================================ canteen (scenes 3 and 5)

class Canteen(School):
    """Big school canteen, 26 x 33.5 m: six rows of tables, square pillars, windows along +X, serving line at the far end (+Y),
    door from the corridor at y = 0. Tables 0..5 are the ones the story happens at."""
    X, L, H = 13.0, 33.5, 4.3
    COLS, Y0, DY, ROWS = (-9.6, -6.05, -2.75, 2.75, 6.05, 9.6), 4.4, 2.75, 9
    HERO = [(2.75, 7.15), (-2.75, 9.90), (2.75, 12.65), (2.75, 4.40), (-2.75, 4.40), (-2.75, 15.40)]
    TW, TD, TZ = 1.5, 0.80, 0.735
    SEATS = ((-0.37, -1), (0.37, -1), (-0.37, 1), (0.37, 1))

    @classmethod
    def layout(cls):
        t = list(cls.HERO)
        for j in range(cls.ROWS):
            for x in cls.COLS:
                c = (x, round(cls.Y0 + j * cls.DY, 3))
                if c not in t:
                    t.append(c)
        return t

    def __init__(self, taken=None):
        """taken: set of occupied seats (table, chair); food stands only where somebody eats (or has just left)."""
        super().__init__(9)
        self.taken = set() if taken is None else taken
        X, L, H, m = self.X, self.L, self.H, self.m
        m["floor"] = surf("checker", "Tiles074", None, 0.42, rough=0.22, bump=0.25, dirt=0.4, spec=0.5)
        m["tile"] = surf("walltile", "Tiles133A", (0.62, 0.72, 0.70), 0.8, rough_mul=0.8, bump=0.5, dirt=0.15, spec=0.5)
        m["cream"] = surf("cream", "Plaster001", (0.82, 0.76, 0.62), 0.4, bump=0.6, dirt=0.18)
        m["ttop"] = surf("tabletop", "Wood026", (0.70, 0.55, 0.36), 1.1, rough=0.3, bump=0.15, dirt=0.2, spec=0.5)
        m["leg"] = plain("tleg", (0.20, 0.21, 0.22), 0.4, metal=0.6)
        self.TABLES = self.layout()
        self.tables = [(x - self.TW / 2, x + self.TW / 2, y - self.TD / 2, y + self.TD / 2, self.TZ) for x, y in self.TABLES]
        b = Batch("cant")
        b.box(-X, X, 0, L, -0.05, 0, m["floor"])
        b.box(-X - 0.2, X + 0.4, -0.2, L + 0.2, H, H + 0.1, m["ceil"])
        wins = [(y, y + 2.5, 0.90, 3.35) for y in np.arange(1.2, L - 2.6, 3.62)]
        self.wins = wins
        kw = dict(panel=1.55, lo=m["tile"], hi=m["cream"])
        self.wall(b, "y", X, X + 0.38, -0.2, L, H, wins, inner=X, **kw)
        self.wall(b, "y", -X - 0.15, -X, -0.2, L, H, [], inner=-X, **kw)
        self.wall(b, "x", -0.15, 0.0, -X, X, H, [(-0.95, 0.95, 0, 2.2)], **kw)
        self.wall(b, "x", L, L + 0.15, -X, X, H, [(-7.0, 7.0, 0.95, 2.35)], **kw)
        for x0, x1 in ((-1.04, -0.95), (0.95, 1.04)):
            b.box(x0, x1, -0.17, 0.03, 0, 2.28, m["frame"])
        b.box(-1.04, 1.04, -0.167, 0.027, 2.2, 2.28, m["frame"])
        for sx in (-1, 1):                                   # both leaves stand open, hooked to the wall
            b.box(*sorted((sx * 0.97, sx * 1.86)), 0.05, 0.09, 0.01, 2.18, m["door"])
            b.box(*sorted((sx * 1.70, sx * 1.74)), 0.09, 0.13, 0.95, 1.12, m["metal"])
        for i, w in enumerate(wins):
            self.window(b, X, X + 0.38, *w, plant="potted_plant_04" if i % 2 else "potted_plant_02")
        # pillars and beams make the depth readable
        self.pillars = []
        for x in (-4.4, 4.4):
            for y in (8.525, 16.775, 25.025):
                b.box(x - 0.22, x + 0.22, y - 0.22, y + 0.22, 0, 1.55, m["tile"])
                b.box(x - 0.215, x + 0.215, y - 0.215, y + 0.215, 1.55, H, m["cream"])
                b.box(x - 0.224, x + 0.224, y - 0.224, y + 0.224, 1.535, 1.565, m["stripe"])
                self.pillars.append((x, y))
            b.box(x - 0.18, x + 0.18, 0, L, H - 0.32, H, m["ceil"])
        for y in np.arange(2.6, L, 4.1):
            for x in (-10.4, -6.9, -1.75, 1.75, 6.9, 10.4):
                self.tube_lamp(b, x, y, H, "x")
        # corridor glimpse behind the door
        b.box(-3, 3, -3.6, -0.15, -0.05, 0, m["floor"])
        b.box(-3, 3, -3.75, -3.6, 0, 1.45, m["green"])
        b.box(-3, 3, -3.75, -3.6, 1.45, 3.3, m["white"])
        b.box(-3, 3, -3.75, -0.15, 3.3, 3.4, m["ceil"])
        for x0, x1 in ((-3.1, -3.0), (3.0, 3.1)):
            b.box(x0, x1, -3.75, -0.15, 0, 3.4, m["white"])
        self.tube_lamp(b, 0.0, -1.9, 3.3, "x")
        # serving line
        st = plain("steelc", (0.58, 0.58, 0.60), 0.3, metal=1.0, var=0.1)
        W = 7.2
        b.box(-W, W, L - 0.95, L - 0.02, 0, 0.86, st)
        b.box(-W - 0.05, W + 0.05, L - 1.0, L - 0.02, 0.86, 0.90, m["frame"])
        for k in range(3):
            b.cyl((-W, L - 1.10 - k * 0.09, 0.82), (W, L - 1.10 - k * 0.09, 0.82), 0.013, m["metal"], 8)
        for x in np.linspace(-W + 0.1, W - 0.1, 6):
            b.cyl((x, L - 0.2, 0.9), (x, L - 0.2, 1.42), 0.018, m["metal"], 8)
        b.box(-W, W, L - 0.62, L - 0.15, 1.42, 1.45, m["frame"])
        # kitchen behind the hatch
        b.box(-7.6, 7.6, L + 2.4, L + 2.5, 0, 3.3, m["tile"])
        b.box(-7.6, 7.6, L + 0.15, L + 2.5, -0.05, 0, m["floor"])
        b.box(-7.6, 7.6, L + 0.15, L + 2.5, 3.2, 3.3, m["ceil"])
        b.box(-5.0, 4.4, L + 1.7, L + 2.35, 0, 0.88, st)
        for x in (-4.3, -3.4, -1.5, -0.8, 0.2, 0.9, 2.4, 3.3):
            b.lathe((x, L + 2.0, 0.88), [(0.0, 0), (0.2, 0), (0.2, 0.28), (0.21, 0.29), (0.0, 0.30)], st, 24)
        text("С Т О Л О В А Я", (0, L - 0.02, 3.05), (math.pi / 2, 0, 0), 0.52, m["red"])
        poster("menu", 8.1, L, 1.80, 0.9, 1.2, -1, "x")
        poster("p_hands", -8.2, L, 1.85, 0.8, 1.05, -1, "x")
        for y in (5.6, 19.0):
            poster("board", -X, y, 2.15, 2.2, 1.35, 1)
        for y in (9.4, 12.5, 24.0):
            poster("p_hands", -X, y, 2.1, 0.7, 0.95, 1)
            poster("p_fire", -X, y + 1.1, 2.1, 0.7, 0.95, 1)
        poster("timetable", 3.2, 0.0, 1.9, 1.6, 1.15, 1, "x")
        prop("wall_clock", (0.0, 0.03, 3.0), rot=(0, 0, math.pi), s=1.6)
        prop("korean_fire_extinguisher_01", (-2.3, 0.35, 0), 0.6)
        prop("metal_trash_can", (-10.5, 0.45, 0), math.pi, 0.9)
        for x, y, r_, s_ in ((12.4, 32.6, 0.4, 1.5), (-12.4, 32.7, 1.4, 1.4), (12.4, 0.6, 2.0, 1.4), (-12.4, 0.6, 0.7, 1.5)):
            prop("potted_plant_02", (x, y, 0), r_, s_)
        for i, (x, y) in enumerate(self.TABLES):
            self._table_top(b, x, y)
        b.done(smooth=True)
        food.reset()
        self.chairs, self.meals = {}, {}
        for i, (x, y) in enumerate(self.TABLES):
            self._table_things(x, y, i)
        for k in range(13):
            food.put(("mash", "soup0", "grechka", "soup1", "pasta")[k % 5], (-6.4 + k * 1.06, L - 0.62, 0.90), k * 1.1)
            food.put(("compote", "tea")[k % 2], (-6.0 + k * 1.06, L - 0.45, 0.90), k)
        cols = [(0.16, 0.2, 0.38), (0.42, 0.1, 0.1), (0.10, 0.10, 0.11), (0.18, 0.32, 0.22), (0.45, 0.35, 0.1), (0.34, 0.14, 0.3)]
        for i, (x, y) in enumerate(self.TABLES):
            if i < 6 or i % 2 == 0:
                backpack((x + (0.99 if x > 0 else -0.99), y + self.r.choice((-0.22, 0.22)), 0), self.r.uniform(0, 6), cols[(i * 2) % 6])
        self._light()

    def _table_top(self, b, x, y):
        m, TW, TD, TZ = self.m, self.TW, self.TD, self.TZ
        b.box(x - TW / 2, x + TW / 2, y - TD / 2, y + TD / 2, TZ - 0.022, TZ, m["ttop"])
        b.box(x - TW / 2 - 0.004, x + TW / 2 + 0.004, y - TD / 2 - 0.004, y + TD / 2 + 0.004, TZ - 0.020, TZ - 0.004, m["leg"])
        for sx in (-1, 1):
            for sy in (-1, 1):
                b.box(x + sx * (TW / 2 - 0.06) - 0.014, x + sx * (TW / 2 - 0.06) + 0.014, y + sy * (TD / 2 - 0.05) - 0.014,
                      y + sy * (TD / 2 - 0.05) + 0.014, 0, TZ - 0.022, m["leg"])
            b.box(x + sx * (TW / 2 - 0.06) - 0.012, x + sx * (TW / 2 - 0.06) + 0.012, y - TD / 2 + 0.05, y + TD / 2 - 0.05, 0.12, 0.145, m["leg"])

    def _table_things(self, x, y, i):
        TZ = self.TZ
        for k, (dx, side) in enumerate(self.SEATS):
            # the back of a chair is behind the one who sits on it, away from the table
            ch = prop("SchoolChair_01", (x + dx, y + side * (self.TD / 2 + 0.115), 0), 0.0 if side > 0 else math.pi, 0.93)
            ch.rotation_euler.z += self.r.uniform(-0.06, 0.06)
            self.chairs[(i, k)] = ch
            sd = (i * 7 + k * 3) % 23 if (i, k) in self.taken or self.r.random() < 0.10 else None
            tx, ty = x + dx * 0.98 + self.r.uniform(-0.01, 0.01), y + side * 0.225
            M = Matrix.Translation((tx, ty, TZ)) @ Matrix.Rotation((math.pi if side > 0 else 0.0) + self.r.uniform(-0.05, 0.05), 4, "Z")
            if sd is not None:
                self.meals[(i, k)] = food.meal(M, sd)
        food.put("salt", (x + self.r.uniform(-0.03, 0.03), y + 0.02, TZ), 0)
        food.put("napkins", (x + self.r.choice((-1, 1)) * 0.70, y + self.r.uniform(-0.03, 0.03), TZ), self.r.uniform(0, 3))

    def seat(self, ti, k):
        """World seat position + heading for chair k (0,1 south side; 2,3 north side) of table ti."""
        x, y = self.TABLES[ti]
        dx, side = self.SEATS[k]
        return (x + dx, y + side * (self.TD / 2 + 0.150)), (180.0 if side < 0 else 0.0)

    def _light(self):
        X, L = self.X, self.L
        sun(20, 62, 6.0, (1.0, 0.87, 0.70), 0.7)
        world((0.35, 0.5, 0.8), (0.80, 0.86, 0.95), 1.6)
        for y in (6.0, 16.7, 27.5):
            area(f"win{y}", (X + 0.02, y, 2.15), (2.4, 9.6), 560, (0.80, 0.90, 1.0), look=(-1, 0, -0.12), spread=155)
        for x in (-6.6, 3.6):
            for y in (7.5, 21.5):
                area(f"tube{x}{y}", (x, y, self.H - 0.35), (8.0, 11.0), 420, (0.93, 1.0, 0.89), look=(0, 0, -1))
        area("hallway", (0, -1.9, 3.15), (2.0, 1.0), 45, (0.92, 1.0, 0.88), look=(0, 0, -1))
        area("kitchen", (0, L + 1.2, 3.0), (9, 1.2), 230, (1.0, 0.93, 0.78), look=(0, 0, -1))


# ============================================================================ yard (scene 1)

class Yard:
    """School on the left (x < -6), fence on the right (x = 7), outdoor gym straight ahead (y ~ 19), panel houses behind."""
    SX, FX = -6.0, 7.0

    def __init__(self, seed=3):
        _props.clear()
        self.r = random.Random(seed)
        m = self.m = dict(
            facade=surf("facade", "Plaster007", (0.74, 0.65, 0.45), 0.22, bump=0.7, dirt=0.45, grime=(0.6, 2.2, 0.6), contrast=0.45),
            plinth=surf("plinth", "Concrete034", (0.42, 0.40, 0.38), 0.4, bump=0.8, dirt=0.4, grime=(0, 0.6, 0.8)),
            frame=plain("wframe", (0.84, 0.84, 0.81), 0.45, bump=0.3, scale=20, var=0.1),
            door=surf("ydoor", "PaintedMetal004", (0.28, 0.17, 0.11), 0.9, rough=0.5, dirt=0.3, contrast=0.35),
            fence=surf("fence", "PaintedMetal004", (0.10, 0.26, 0.17), 1.5, rough=0.5, contrast=0.5),
            gym=surf("gymblue", "PaintedMetal004", (0.13, 0.27, 0.50), 1.5, rough=0.45, contrast=0.5),
            rust=surf("gymred", "PaintedMetal004", (0.55, 0.16, 0.10), 1.5, rough=0.45, contrast=0.5),
            steel=plain("ysteel", (0.5, 0.5, 0.5), 0.35, metal=1.0, var=0.3, scale=20),
            roof=plain("roofs", (0.90, 0.92, 0.96), 0.7),
            snow=plain("snowcap", (0.90, 0.92, 0.96), 0.65, bump=0.6, scale=30),
            concrete=surf("yconc", "Concrete034", (0.55, 0.54, 0.52), 0.5, dirt=0.3),
            pipe=plain("pipe", (0.55, 0.53, 0.48), 0.5, var=0.2, scale=8),
            sign=plain("sign", (0.88, 0.88, 0.84), 0.4),
            black=plain("yblk", (0.05, 0.05, 0.06), 0.5),
            pane=self._glass(),
            curtain=plain("curtain", (0.78, 0.76, 0.70), 0.9, var=0.2, scale=6),
            room=plain("room", (0.20, 0.19, 0.17), 0.9),
            lampin=emit("lampin", (1.0, 0.95, 0.8), 3.0),
        )
        m["ground"] = self._ground_mat()
        self._ground()
        self._school()
        self._fence()
        self._gym(0.4, 18.6)
        self._far()
        self._trees()
        lp = Batch("lamps")
        for x, y in ((2.6, 14.5), (2.6, -8.0), (6.0, 36.0)):
            lp.cyl((x, y, -0.1), (x, y, 7.2), 0.11, m["concrete"], 10, 0.075)
            lp.cyl((x, y, 7.15), (x - 1.3, y, 7.55), 0.03, m["steel"], 8)
            lp.box(x - 1.85, x - 1.25, y - 0.12, y + 0.12, 7.5, 7.62, m["plinth"])
            lp.box(x - 1.85, x - 1.25, y - 0.12, y + 0.12, 7.62, 7.68, m["snow"])
        lp.done()
        prop("painted_wooden_bench", (-5.45, 14.4, 0.05), math.pi / 2, 1.05)
        prop("utility_box_02", (-5.72, 17.2, 0.0), math.pi / 2, 1.0)
        for i, (x, y, r) in enumerate(((3.6, 27.5, 1.5), (0.4, 28.2, 1.62), (12.5, 9.0, 0.08), (12.8, 15.0, 0.0), (12.6, -5.0, 0.05))):
            c = prop("covered_car", (x, y, 0.02), r)
        if _props.get("covered_car"):
            for k in range(len(_props["covered_car"].materials)):
                _props["covered_car"].materials[k] = m["snow"]
        self._light()

    # ground height: trodden path next to the school, snow everywhere else, banks along the wall and the fence
    def height(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        n = 0.05 * np.sin(x * 0.9 + 1.7 * np.sin(y * 0.31)) * np.cos(y * 0.7 + x * 0.2) + 0.02 * np.sin(x * 3.1 + y * 2.3) + \
            0.012 * np.sin(x * 7.3 - y * 5.1) * np.cos(y * 6.1)
        path = self.path(x, y)
        bank = 0.42 * np.exp(-((x - 0.2) / 0.75) ** 2) * (0.65 + 0.35 * np.sin(y * 0.8 + 1) * np.sin(y * 0.37)) * (np.abs(y - 6.0) > 3.4) * \
            np.clip((np.abs(y - 6.0) - 3.4) / 1.5, 0, 1) * (y < 15) + 0.30 * np.exp(-((x + 5.75) / 0.35) ** 2) * (np.abs(y - 8.0) > 3.2) + \
            0.45 * np.exp(-((x - 6.6) / 0.6) ** 2)
        return (n + 0.10) * (1 - path) + bank * (1 - 0.0 * path) + 0.004 * np.sin(x * 13 + y * 9) * path

    def path(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        e = 0.35 * np.sin(y * 0.55) + 0.2 * np.sin(y * 1.7 + 0.6)
        p = 1 / (1 + np.exp(-(np.minimum(x + 5.6, -0.8 + e - x)) * 5))
        ap = np.exp(-(((x + 1.4) / 3.4) ** 2 + ((y - 7.0) / 3.6) ** 2) ** 2)
        gym = np.exp(-(((x - 1.5) / 4.0) ** 2 + ((y - 19.5) / 2.8) ** 2) ** 2)
        tr = 1 / (1 + np.exp(-(0.75 - np.abs(x - (-1.2 + 0.32 * (y - 9.0)))) * 5)) * (y > 9) * (y < 18.5)
        return np.clip(np.maximum.reduce([p, ap, gym, tr]), 0, 1)

    def _ground(self):
        xs = np.concatenate([np.linspace(-6.2, 8, 190), np.linspace(8.3, 60, 30)])
        ys = np.concatenate([np.linspace(-40, -9, 40), np.linspace(-8.8, 24, 420), np.linspace(24.5, 90, 40)])
        X, Y = np.meshgrid(xs, ys)
        Z = self.height(X, Y)
        nx, ny = len(xs), len(ys)
        v = np.stack([X, Y, Z], -1).reshape(-1, 3)
        i = np.arange(nx * ny).reshape(ny, nx)
        f = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
        me = bpy.data.meshes.new("ground")
        me.from_pydata(v.tolist(), [], f.tolist())
        at = me.attributes.new("path", "FLOAT", "POINT")
        at.data.foreach_set("value", self.path(X, Y).astype(np.float32).ravel())
        me.materials.append(self.m["ground"])
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        ob = bpy.data.objects.new("ground", me)
        bpy.context.scene.collection.objects.link(ob)

    def _ground_mat(self):
        M = Mat("yard_ground")
        tc = M.node("ShaderNodeTexCoord")

        def tex(tid, k, sc, cs="Non-Color", rot=0.0):
            mp = M.node("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = (sc,) * 3
            mp.inputs["Rotation"].default_value = (0, 0, rot)
            M.link(tc.outputs["Object"], mp.inputs[0])
            t = M.node("ShaderNodeTexImage")
            t.image = bpy.data.images.load(os.path.join(SURF, f"{tid}_{k}.jpg"), check_existing=True)
            t.image.colorspace_settings.name = cs
            M.link(mp.outputs[0], t.inputs[0])
            return t.outputs[0]
        at = M.node("ShaderNodeAttribute")
        at.attribute_name = "path"
        nz = M.node("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 1.3
        nz.inputs["Detail"].default_value = 10.0
        nz.inputs["Roughness"].default_value = 0.65
        M.link(tc.outputs["Object"], nz.inputs["Vector"])
        # how trodden / dirty
        k = M.math("ADD", at.outputs["Fac"], M.math("MULTIPLY", M.math("SUBTRACT", nz.outputs[0], 0.5), 1.4), clamp=True)
        k = M.math("MULTIPLY", k, at.outputs["Fac"])
        bw = M.node("ShaderNodeRGBToBW")
        M.link(tex("Snow014", "Color", 0.35, "sRGB"), bw.inputs[0])
        s = M.math("DIVIDE", bw.outputs[0], MEAN["Snow014"])
        clean = M.node("ShaderNodeVectorMath", operation="SCALE")
        clean.inputs[0].default_value = (0.78, 0.82, 0.90)
        M.link(M.math("POWER", s, 0.5), clean.inputs["Scale"])
        bw2 = M.node("ShaderNodeRGBToBW")
        M.link(tex("Ground103", "Color", 0.45, "sRGB"), bw2.inputs[0])
        s2 = M.math("DIVIDE", bw2.outputs[0], MEAN["Ground103"])
        dirty = M.node("ShaderNodeVectorMath", operation="SCALE")
        dirty.inputs[0].default_value = (0.30, 0.275, 0.25)
        M.link(M.math("POWER", s2, 0.6), dirty.inputs["Scale"])
        mx = M.node("ShaderNodeMix", data_type="RGBA")
        M.link(M.math("MULTIPLY", k, 0.80), mx.inputs[0])
        M.link(clean.outputs[0], mx.inputs[6])
        M.link(dirty.outputs[0], mx.inputs[7])
        M.link(mx.outputs[2], M.b.inputs["Base Color"])
        M.link(M.math("SUBTRACT", 0.72, M.math("MULTIPLY", k, 0.36)), M.b.inputs["Roughness"])
        M.set(spec=0.4)
        # relief: trodden snow, footprints
        h1 = M.node("ShaderNodeRGBToBW")
        M.link(tex("Footsteps005", "Color", 0.42, rot=0.25), h1.inputs[0])
        h2 = M.node("ShaderNodeRGBToBW")
        M.link(tex("Footsteps003", "Color", 0.37, rot=1.35), h2.inputs[0])
        nz2 = M.node("ShaderNodeTexNoise")
        nz2.inputs["Scale"].default_value = 7.0
        nz2.inputs["Detail"].default_value = 8.0
        M.link(tc.outputs["Object"], nz2.inputs["Vector"])
        h = M.math("ADD", M.math("MULTIPLY", h1.outputs[0], 1.6), M.math("ADD", M.math("MULTIPLY", h2.outputs[0], 1.4), M.math("MULTIPLY", nz2.outputs[0], 1.6)))
        bp = M.node("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.85
        bp.inputs["Distance"].default_value = 0.035
        M.link(h, bp.inputs["Height"])
        M.link(bp.outputs[0], M.b.inputs["Normal"])
        return M.m

    def _glass(self):
        M = Mat("yglass")
        M.set(color=(0.03, 0.04, 0.05), rough=0.04, spec=0.9)
        nz = M.node("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 0.8
        bp = M.node("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.05
        M.link(nz.outputs[0], bp.inputs["Height"])
        M.link(bp.outputs[0], M.b.inputs["Normal"])
        M.b.inputs["Alpha"].default_value = 0.62
        return M.m

    def _school(self):
        m, X = self.m, self.SX
        b = Batch("school")
        b.box(X - 12, X - 0.9, -40, 45, 0, 10.4, m["room"])
        holes = []
        wins = []
        for y in np.arange(-38, 43, 3.1):
            for fl, z0 in enumerate((1.35, 4.65, 7.95)):
                if fl == 0 and 4.3 < y + 1.0 < 8.2:
                    continue
                wins.append((y, y + 1.95, z0, z0 + 1.75, fl))
        # wall as horizontal bands between window rows + piers
        t = 0.32
        for z0, z1 in ((0.0, 1.35), (3.10, 4.65), (6.40, 7.95), (9.70, 10.4)):
            b.box(X - t, X, -40, 45, z0, z1, m["facade"])
        ys = sorted({(w[0], w[1]) for w in wins} | {(y, y + 1.95) for y in np.arange(-38, 43, 3.1)})
        for z0, z1 in ((1.35, 3.10), (4.65, 6.40), (7.95, 9.70)):
            u = -40
            for a, c in ys:
                b.box(X - t, X, u, a, z0, z1, m["facade"])
                u = c
            b.box(X - t, X, u, 45, z0, z1, m["facade"])
        dy = 6.0
        for a, c in ys:
            if 4.3 < a + 1.0 < 8.2:
                b.box(X - t, X, a, c, 1.35, 3.10, m["facade"])
        for (a, c, z0, z1, fl) in wins:
            if not -14 < a < 32:
                b.box(X - 0.2, X - 0.16, a, c, z0, z1, m["pane"])
                continue
            xf = X - 0.20
            for u in (a, (a + c) / 2 - 0.03, c - 0.06):
                b.box(xf, xf + 0.06, u, u + 0.06, z0, z1, m["frame"])
            for z in (z0, z1 - 0.06, z1 - 0.52):
                b.box(xf + 0.003, xf + 0.057, a, c, z, z + 0.05, m["frame"])
            quad("yg", (xf + 0.02, (a + c) / 2, (z0 + z1) / 2), (0, (c - a) / 2, 0), (0, 0, (z1 - z0) / 2), m["pane"])
            b.box(X - 0.16, X + 0.07, a - 0.05, c + 0.05, z0 - 0.05, z0 - 0.015, m["pipe"])
            b.box(X - 0.12, X + 0.06, a - 0.04, c + 0.04, z0 - 0.015, z0 + 0.03, m["snow"])
            if self.r.random() < 0.7:
                w = self.r.uniform(0.25, 0.5)
                b.box(X - 0.42, X - 0.40, a, a + w, z0, z1, m["curtain"])
                b.box(X - 0.42, X - 0.40, c - w, c, z0, z1, m["curtain"])
            if self.r.random() < 0.35:
                b.box(X - 0.88, X - 0.86, a + 0.5, a + 1.5, z1 - 0.16, z1 - 0.08, m["lampin"])
        b.box(X - 0.02, X + 0.07, -40, 45, 0, 0.75, m["plinth"])
        b.box(X - 0.02, X + 0.10, -40, 45, 0.75, 0.80, m["plinth"])
        b.box(X - 0.4, X + 0.35, -40, 45, 10.35, 10.5, m["plinth"])
        b.box(X - 0.4, X + 0.40, -40, 45, 10.5, 10.62, m["snow"])
        for y in (-10.6, 1.8, 14.2, 26.6):
            b.cyl((X + 0.10, y, 0.35), (X + 0.10, y, 10.3), 0.065, m["pipe"], 12)
            for z in (0.9, 3.8, 6.9):
                b.cyl((X + 0.10, y, z), (X + 0.10, y, z + 0.06), 0.078, m["pipe"], 12)
            b.cyl((X + 0.10, y, 0.36), (X + 0.32, y, 0.22), 0.065, m["pipe"], 12)
        # gym door
        b.box(X, X + 0.115, dy - 0.97, dy - 0.87, 0.12, 2.25, m["frame"])
        b.box(X, X + 0.115, dy + 0.87, dy + 0.97, 0.12, 2.25, m["frame"])
        b.box(X, X + 0.112, dy - 0.97, dy + 0.97, 2.25, 2.37, m["frame"])
        for s in (-1, 1):
            u = sorted((dy + s * 0.01, dy + s * 0.86))
            b.box(X + 0.03, X + 0.125, u[0], u[1], 0.14, 2.24, m["door"])
            b.box(X + 0.12, X + 0.135, u[0] + 0.10, u[1] - 0.10, 0.30, 1.05, m["door"])
            b.box(X + 0.12, X + 0.135, u[0] + 0.10, u[1] - 0.10, 1.20, 2.08, m["door"])
            b.cyl((X + 0.18, dy + s * 0.10, 1.0), (X + 0.18, dy + s * 0.10, 1.32), 0.012, m["steel"], 8)
        b.box(X, X + 1.5, dy - 1.5, dy + 1.5, 0, 0.13, m["concrete"])
        b.box(X, X + 1.45, dy - 1.45, dy + 1.45, 2.72, 2.84, m["concrete"])
        b.box(X - 0.02, X + 1.48, dy - 1.48, dy + 1.48, 2.84, 3.0, m["snow"])
        for s in (-1, 1):
            b.cyl((X + 1.3, dy + s * 1.3, 0.1), (X + 1.3, dy + s * 1.3, 2.72), 0.035, m["gym"], 10)
        b.box(X + 0.005, X + 0.03, dy - 0.78, dy + 0.78, 2.42, 2.68, m["sign"])
        b.done(smooth=False)
        text("СПОРТЗАЛ", (X + 0.034, dy, 2.55), (math.pi / 2, 0, math.pi / 2), 0.17, m["black"])
        prop("industrial_wall_lamp", (X + 0.02, dy - 1.2, 2.2), rot=(0, 0, math.pi / 2))
        prop("security_camera_01", (X + 0.3, 1.2, 3.6), rot=(0, 0, math.pi / 2), s=0.8)
        prop("exterior_aircon_unit", (X + 0.25, 12.6, 4.0), rot=(0, 0, math.pi / 2), s=0.8)

    def _fence(self):
        m, X = self.m, self.FX
        b = Batch("fence")
        for y in np.arange(-40, 46, 2.5):
            b.box(X - 0.04, X + 0.04, y - 0.04, y + 0.04, 0, 2.05, m["fence"])
            b.box(X - 0.05, X + 0.05, y - 0.05, y + 0.05, 2.05, 2.10, m["snow"])
        for z in (0.25, 1.80):
            b.box(X - 0.018, X + 0.018, -40, 45, z, z + 0.045, m["fence"])
        for y in np.arange(-40, 45, 0.155):
            if abs((y + 40) % 2.5) < 0.05:
                continue
            b.box(X - 0.009, X + 0.009, y - 0.009, y + 0.009, 0.12, 1.95, m["fence"])
        b.done()

    def _gym(self, x, y):
        m = self.m
        b = Batch("gym")
        for i, (h, dx) in enumerate(((2.05, 0.0), (2.35, 1.5), (2.6, 3.0))):
            p = x + dx
            for yy in (y, y + 1.4):
                b.cyl((p, yy, 0), (p, yy, h + 0.06), 0.045, m["gym"], 12)
            b.cyl((p, y, h), (p, y + 1.4, h), 0.017, m["steel"], 10)
        bx, by = x - 2.4, y + 2.0
        for k in (0, 0.55):
            for yy in (by, by + 2.0):
                b.cyl((bx + k, yy, 0), (bx + k, yy, 1.35), 0.04, m["rust"], 12)
            b.cyl((bx + k, by - 0.2, 1.35), (bx + k, by + 2.2, 1.35), 0.025, m["steel"], 10)
        wx, wy = x + 4.6, y + 0.4
        for yy in (wy, wy + 0.95):
            b.cyl((wx, yy, 0), (wx, yy, 2.7), 0.04, m["gym"], 12)
        for k in range(10):
            b.cyl((wx, wy, 0.32 + k * 0.25), (wx, wy + 0.95, 0.32 + k * 0.25), 0.016, m["rust"], 8)
        b.box(x - 1.0, x + 0.6, y + 4.0, y + 4.4, 0.42, 0.47, m["rust"])
        for xx in (x - 0.9, x + 0.5):
            b.box(xx - 0.03, xx + 0.03, y + 4.05, y + 4.35, 0, 0.42, m["gym"])
        b.done(smooth=True)
        self.bar = Vector((x, y + 0.7, 2.05))

    def _far(self):
        fl = picture("flats", "flats", 0.85)
        W, Hh = 48.0, 27.0

        def block(x0, y0, ang, sc=1.0):
            u = Vector((math.cos(ang), math.sin(ang), 0))
            n = Vector((math.sin(ang), -math.cos(ang), 0))
            c = Vector((x0, y0, 0))
            w, h = W * sc, Hh * sc
            quad("flat", c + Vector((0, 0, h / 2)), u * (w / 2), Vector((0, 0, h / 2)), fl)
            d = 12 * sc
            mat = self.m["concrete"]
            for s in (-1, 1):
                p = c + u * (s * w / 2) - n * (d / 2)
                quad("flats_side", p + Vector((0, 0, h / 2)), n * (d / 2) * -s, Vector((0, 0, h / 2)), mat)
            quad("flats_roof", c - n * (d / 2) + Vector((0, 0, h)), u * (w / 2), n * (-d / 2), self.m["roof"])
        block(-10, 92, 0.0, 0.8)
        block(34, 104, 0.0, 0.8)
        block(74, 84, math.radians(-35), 0.8)
        block(78, 20, math.radians(-90), 0.7)

    def _trees(self):
        bark = Mat("birch")
        nz = bark.node("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 7.0
        nz.inputs["Detail"].default_value = 5.0
        mp = bark.node("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1.0, 1.0, 5.0)
        tc = bark.node("ShaderNodeTexCoord")
        bark.link(tc.outputs["Object"], mp.inputs[0])
        bark.link(mp.outputs[0], nz.inputs["Vector"])
        rp = bark.node("ShaderNodeValToRGB")
        rp.color_ramp.elements[0].position, rp.color_ramp.elements[1].position = 0.57, 0.63
        rp.color_ramp.elements[0].color, rp.color_ramp.elements[1].color = (0.70, 0.68, 0.62, 1), (0.05, 0.045, 0.04, 1)
        bark.link(nz.outputs[0], rp.inputs[0])
        bark.link(rp.outputs[0], bark.b.inputs["Base Color"])
        bark.set(rough=0.8)
        twig = plain("twig", (0.25, 0.19, 0.16), 0.9)
        for k, (x, y, h) in enumerate(((9.2, -3, 9.5), (10.4, 5, 11), (9.0, 11.5, 9), (11.2, 18, 12), (9.4, 24, 10), (-3.6, 25.5, 10), (6.0, 30, 12),
                                       (-1.0, 33, 11), (13.5, 31, 13), (8.8, -11, 10), (15.5, 1, 12), (16, 13, 11), (4.2, 24.6, 8.5))):
            self._tree(x, y, h, bark.m, twig, k)

    def _tree(self, x, y, h, bark, twig, seed):
        r = random.Random(100 + seed)
        b = Batch("tree")

        def grow(p, d, L, rad, lvl):
            segs = 3 if lvl else 7
            q = Vector(p)
            dd = Vector(d).normalized()
            pts = [q.copy()]
            for i in range(segs):
                dd = (dd + Vector((r.gauss(0, 0.09), r.gauss(0, 0.09), (0.02 if lvl < 2 else -0.10)))).normalized()
                q = q + dd * (L / segs)
                pts.append(q.copy())
            for i in range(segs):
                a, c = rad * (1 - 0.75 * i / segs), rad * (1 - 0.75 * (i + 1) / segs)
                b.cyl(pts[i], pts[i + 1], a, bark if rad > 0.03 else twig, 8 if lvl == 0 else 5 if lvl == 1 else 3, c)
            if lvl >= 3:
                return
            for _ in range((15, 6, 5)[lvl]):
                t = r.uniform(0.3 if lvl == 0 else 0.2, 1.0)
                i = min(segs - 1, int(t * segs))
                bp = pts[i].lerp(pts[i + 1], t * segs - i)
                a = r.uniform(0, 2 * math.pi)
                nd = (dd * r.uniform(0.5, 1.0) + Vector((math.cos(a), math.sin(a), r.uniform(-0.1, 0.5))) * (0.75 if lvl == 0 else 0.7)).normalized()
                grow(bp, nd, L * r.uniform(0.28, 0.42) * (1.25 - 0.6 * t if lvl == 0 else 1.0), rad * (0.38 if lvl == 0 else 0.45) * (1.2 - 0.6 * t), lvl + 1)
        grow((x, y, -0.1), (r.gauss(0, 0.04), r.gauss(0, 0.04), 1), h, 0.13 * h / 10, 0)
        b.done(smooth=True)

    def _light(self):
        # low winter sun ahead and to the right: long shadows towards the camera, rim light on people
        _, d = sun(18, 47, 6.5, (1.0, 0.82, 0.62), 0.9)
        world((0.24, 0.38, 0.66), (0.74, 0.80, 0.90), 1.35, d, 1.5)

    def snowfall(self, n=2600, area_=((-7, 8), (-9, 26)), H=6.0, seed=8):
        """A few slow flakes; eight groups drift down and wrap around (same for every process)."""
        rg = np.random.default_rng(seed)
        mt = plain("flake", (0.95, 0.96, 1.0), 0.6)
        out = []
        for g in range(8):
            k = n // 8
            P = np.stack([rg.uniform(*area_[0], k), rg.uniform(*area_[1], k), rg.uniform(0, H, k)], 1)
            R = rg.uniform(0.0022, 0.0055, k)
            v, f = [], []
            for p, r in zip(P, R):
                for zz in (0, H):
                    b = len(v)
                    v += [(p[0] + r, p[1], p[2] + zz), (p[0] - r, p[1], p[2] + zz), (p[0], p[1] + r, p[2] + zz), (p[0], p[1] - r, p[2] + zz),
                          (p[0], p[1], p[2] + zz + r), (p[0], p[1], p[2] + zz - r)]
                    f += [tuple(b + i for i in q) for q in ((0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5))]
            ob = mesh_obj("flakes", v, f, [mt])
            sp = float(rg.uniform(0.45, 0.75))
            wx, wy, ph = rg.uniform(-0.12, 0.05), rg.uniform(-0.1, 0.1), rg.uniform(0, 6)
            out.append((ob, sp, wx, wy, ph, H))
        return out
