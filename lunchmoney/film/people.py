"""Characters: Microsoft Rocketbox bodies/heads (MIT) recombined and re-dressed, plus our own hats, fur and knitwear."""
import math
import os
import random
import zlib

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
TEX = os.path.join(ASSETS, "tex")


def seed_of(s):
    return zlib.crc32(str(s).encode())


def lin(rgb):
    return tuple(max(0.0, c) ** 2.2 for c in rgb)


# ============================================================================ materials

def img(name, cs="sRGB"):
    for ext in (".jpg", ".png"):
        p = os.path.join(TEX, name + ext)
        if os.path.exists(p):
            im = bpy.data.images.load(p, check_existing=True)
            im.colorspace_settings.name = cs
            return im
    return None


class Mat:
    """Tiny node-building helper around a Principled BSDF."""

    def __init__(self, name):
        self.m = bpy.data.materials.new(name)
        try:
            self.m.use_nodes = True
        except Exception:
            pass
        self.nt = self.m.node_tree
        self.nt.nodes.clear()
        self.out = self.nt.nodes.new("ShaderNodeOutputMaterial")
        self.b = self.nt.nodes.new("ShaderNodeBsdfPrincipled")
        self.nt.links.new(self.b.outputs[0], self.out.inputs[0])

    def set(self, **kw):
        names = dict(color="Base Color", rough="Roughness", spec="Specular IOR Level", sheen="Sheen Weight",
                     sheen_rough="Sheen Roughness", coat="Coat Weight", coat_rough="Coat Roughness", metal="Metallic",
                     sss="Subsurface Weight", sss_scale="Subsurface Scale", alpha="Alpha")
        for k, v in kw.items():
            if k == "color":
                v = tuple(v)[:3] + (1.0,)
            self.b.inputs[names[k]].default_value = v
        return self

    def node(self, typ, **props):
        n = self.nt.nodes.new(typ)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.nt.links.new(a, b)

    def tex(self, name, cs="sRGB"):
        im = img(name, cs)
        if im is None:
            return None
        t = self.node("ShaderNodeTexImage")
        t.image = im
        return t

    def math(self, op, a, b=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                self.link(v, n.inputs[i])
        return n.outputs[0]


def skin_mat(name, src, tone=(1, 1, 1), sss=True, redness=0.0):
    M = Mat(name)
    t = M.tex(f"{src}_head_color")
    col = t.outputs[0]
    mul = M.node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    mul.inputs[0].default_value = 1.0
    M.link(col, mul.inputs[6])
    mul.inputs[7].default_value = tuple(tone) + (1,)
    M.link(mul.outputs[2], M.b.inputs["Base Color"])
    s = M.tex(f"{src}_head_specular", "Non-Color")
    M.set(spec=0.42)
    if s:
        M.link(M.math("SUBTRACT", 0.66, M.math("MULTIPLY", s.outputs[0], 0.62)), M.b.inputs["Roughness"])
    else:
        M.set(rough=0.5)
    n = M.tex(f"{src}_head_normal", "Non-Color")
    nm = M.node("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 1.0
    M.link(n.outputs[0], nm.inputs["Color"])
    # pores
    nz = M.node("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 420.0
    nz.inputs["Detail"].default_value = 3.0
    uv = M.node("ShaderNodeTexCoord")
    M.link(uv.outputs["UV"], nz.inputs["Vector"])
    bp = M.node("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.10
    bp.inputs["Distance"].default_value = 0.0006
    M.link(nz.outputs[0], bp.inputs["Height"])
    M.link(nm.outputs[0], bp.inputs["Normal"])
    M.link(bp.outputs[0], M.b.inputs["Normal"])
    if sss:
        M.set(sss=0.12, sss_scale=0.006)
        M.b.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
    return M.m


def mouth_mat(name, src):
    """Teeth, gums, tongue: the texture is painted almost black, lift it so that an open mouth is not a hole."""
    M = Mat(name)
    t = M.tex(f"{src}_head_color")
    g = M.node("ShaderNodeGamma")
    g.inputs[1].default_value = 0.66
    M.link(t.outputs[0], g.inputs[0])
    mul = M.node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    mul.inputs[0].default_value = 1.0
    M.link(g.outputs[0], mul.inputs[6])
    mul.inputs[7].default_value = (1.35, 1.42, 1.45, 1)
    M.link(mul.outputs[2], M.b.inputs["Base Color"])
    M.set(rough=0.28, spec=0.5)
    M.b.inputs["Emission Strength"].default_value = 0.06      # stands for the light scattered through the cheeks
    M.link(mul.outputs[2], M.b.inputs["Emission Color"])
    return M.m


def eye_mat(name, src):
    M = Mat(name)
    t = M.tex(f"{src}_head_color")
    M.link(t.outputs[0], M.b.inputs["Base Color"])
    M.set(rough=0.12, spec=0.55, coat=1.0, coat_rough=0.03)
    return M.m


def hair_card_mat(name, src):
    M = Mat(name)
    t = M.tex(f"{src}_opacity_color")
    if t:
        M.link(t.outputs[0], M.b.inputs["Base Color"])
        # sharpen the alpha: fewer half-transparent layers
        a = M.math("MULTIPLY", M.math("SUBTRACT", t.outputs[1], 0.22), 1.8, clamp=True)
        M.link(a, M.b.inputs["Alpha"])
    M.set(rough=0.5, spec=0.3)
    # strands let most of the light through: a card must not throw a black patch on the hair under it
    out = next(n for n in M.m.node_tree.nodes if n.type == "OUTPUT_MATERIAL")
    lp, tr, mx = M.node("ShaderNodeLightPath"), M.node("ShaderNodeBsdfTransparent"), M.node("ShaderNodeMixShader")
    M.link(M.math("MULTIPLY", M.math("MAXIMUM", lp.outputs["Is Shadow Ray"], lp.outputs["Is Diffuse Ray"]), 0.85), mx.inputs[0])
    M.link(M.b.outputs[0], mx.inputs[1])
    M.link(tr.outputs[0], mx.inputs[2])
    M.link(mx.outputs[0], out.inputs[0])
    return M.m


def cloth_mat(name, tex, src, rough=0.85, spec=0.25, sheen=0.0, leather=False, dust=0.0, bump=1.0):
    M = Mat(name)
    t = M.tex(f"{tex}_body_color") or M.tex(f"{src}_body_color")
    M.link(t.outputs[0], M.b.inputs["Base Color"])
    n = M.tex(f"{src}_body_normal", "Non-Color")
    nm = M.node("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 1.25 * bump
    M.link(n.outputs[0], nm.inputs["Color"])
    uv = M.node("ShaderNodeTexCoord")
    nz = M.node("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 130.0 if leather else 380.0
    nz.inputs["Detail"].default_value = 6.0
    M.link(uv.outputs["UV"], nz.inputs["Vector"])
    bp = M.node("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.16 if leather else 0.18
    bp.inputs["Distance"].default_value = 0.0012
    M.link(nz.outputs[0], bp.inputs["Height"])
    M.link(nm.outputs[0], bp.inputs["Normal"])
    M.link(bp.outputs[0], M.b.inputs["Normal"])
    if leather:
        nz2 = M.node("ShaderNodeTexNoise")
        nz2.inputs["Scale"].default_value = 14.0
        nz2.inputs["Detail"].default_value = 5.0
        M.link(uv.outputs["UV"], nz2.inputs["Vector"])
        M.link(M.math("ADD", 0.24, M.math("MULTIPLY", nz2.outputs[0], 0.34)), M.b.inputs["Roughness"])
        M.set(spec=0.55, coat=0.12, coat_rough=0.25)
    else:
        M.set(rough=rough, spec=spec, sheen=sheen, sheen_rough=0.5)
    return M.m


def hand_mat(name, tex, src):
    M = Mat(name)
    t = M.tex(f"{tex}_body_color") or M.tex(f"{src}_body_color")
    M.link(t.outputs[0], M.b.inputs["Base Color"])
    n = M.tex(f"{src}_body_normal", "Non-Color")
    nm = M.node("ShaderNodeNormalMap")
    M.link(n.outputs[0], nm.inputs["Color"])
    M.link(nm.outputs[0], M.b.inputs["Normal"])
    M.set(rough=0.55, spec=0.35)
    return M.m


def wool_mat(name, rgb, scale=260.0, knit=0.0, sheen=0.3):
    M = Mat(name)
    c = lin(rgb)
    nz = M.node("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 6.0
    ob = M.node("ShaderNodeTexCoord")
    M.link(ob.outputs["Object"], nz.inputs["Vector"])
    ramp = M.node("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.3
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[0].color = tuple(x * 0.45 for x in c) + (1,)
    ramp.color_ramp.elements[1].color = tuple(min(1, x * 1.75) for x in c) + (1,)
    M.link(nz.outputs[0], ramp.inputs[0])
    M.link(ramp.outputs[0], M.b.inputs["Base Color"])
    M.set(rough=0.95, spec=0.15, sheen=sheen, sheen_rough=0.45)
    bp = M.node("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.5
    bp.inputs["Distance"].default_value = 0.0015
    h = nz.outputs[0]
    if knit:  # vertical ribs from the UV of the ring mesh
        sep = M.node("ShaderNodeSeparateXYZ")
        M.link(ob.outputs["UV"], sep.inputs[0])
        s = M.math("SINE", M.math("MULTIPLY", sep.outputs[0], 2 * math.pi * knit))
        w = M.math("SINE", M.math("MULTIPLY", sep.outputs[1], 2 * math.pi * 22))
        h = M.math("ADD", M.math("MULTIPLY", s, 0.9), M.math("ADD", M.math("MULTIPLY", w, 0.25), M.math("MULTIPLY", h, 0.6)))
        bp.inputs["Distance"].default_value = 0.0022
        bp.inputs["Strength"].default_value = 0.8
    M.link(h, bp.inputs["Height"])
    M.link(bp.outputs[0], M.b.inputs["Normal"])
    return M.m


def tweed_mat(name, rgb, rgb2, scale=1.0):
    """Herringbone-ish woven wool."""
    M = Mat(name)
    tc = M.node("ShaderNodeTexCoord")
    sep = M.node("ShaderNodeSeparateXYZ")
    M.link(tc.outputs["UV"], sep.inputs[0])
    u, v = sep.outputs[0], sep.outputs[1]
    # zigzag stripes
    zig = M.math("PINGPONG", M.math("MULTIPLY", u, 60.0 * scale), 1.0)
    st = M.math("SINE", M.math("MULTIPLY", M.math("ADD", M.math("MULTIPLY", v, 26.0 * scale), zig), 2 * math.pi))
    nz = M.node("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 500.0
    nz.inputs["Detail"].default_value = 4.0
    M.link(tc.outputs["Object"], nz.inputs["Vector"])
    f = M.math("ADD", M.math("MULTIPLY", st, 0.22), nz.outputs[0], clamp=True)
    ramp = M.node("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.3
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[0].color = lin(rgb) + (1,)
    ramp.color_ramp.elements[1].color = lin(rgb2) + (1,)
    M.link(f, ramp.inputs[0])
    M.link(ramp.outputs[0], M.b.inputs["Base Color"])
    M.set(rough=0.95, spec=0.15, sheen=0.25, sheen_rough=0.4)
    bp = M.node("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.45
    bp.inputs["Distance"].default_value = 0.0012
    M.link(f, bp.inputs["Height"])
    M.link(bp.outputs[0], M.b.inputs["Normal"])
    return M.m


def fur_mat(name, rgb):
    M = Mat(name)
    c = lin(rgb)
    info = M.node("ShaderNodeHairInfo")
    ramp = M.node("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = tuple(x * 0.45 for x in c) + (1,)
    ramp.color_ramp.elements[1].color = tuple(min(1, x * 1.9) for x in c) + (1,)
    M.link(info.outputs["Random"], ramp.inputs[0])
    M.link(ramp.outputs[0], M.b.inputs["Base Color"])
    M.set(rough=0.55, spec=0.35, sheen=0.0)
    return M.m


# ============================================================================ mesh helpers

def mesh_obj(name, verts, faces, mats, uvs=None, smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    if uvs is not None:
        lay = me.uv_layers.new(name="UV")
        flat = np.zeros(len(me.loops) * 2, np.float32)
        li = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", li)
        flat[:] = np.asarray(uvs, np.float32)[li].ravel()
        lay.data.foreach_set("uv", flat)
    for m in mats:
        me.materials.append(m)
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


BIG = False      # the wrong size the hats had in some of the first pieces (the hair counted as skull); only fix.py asks for it, to recognise them
BOTH = False


def rings_mesh(name, rings, mats, close_top=True, solid=0.0, subsurf=1):
    segs = len(rings[0])
    verts, uvs, faces = [], [], []
    for j, r in enumerate(rings):
        rr = list(r) + [r[0]]
        for i, p in enumerate(rr):
            verts.append(p)
            uvs.append((i / segs, j / max(1, len(rings) - 1)))
    s1 = segs + 1
    for j in range(len(rings) - 1):
        for i in range(segs):
            a = j * s1 + i
            faces.append((a, a + 1, a + 1 + s1, a + s1))
    if close_top:
        last = rings[-1]
        c = tuple(sum(v[k] for v in last) / segs for k in range(3))
        ci = len(verts)
        verts.append(c)
        uvs.append((0.5, 1.0))
        b = (len(rings) - 1) * s1
        for i in range(segs):
            faces.append((b + i, b + i + 1, ci))
    ob = mesh_obj(name, verts, faces, mats, uvs)
    # weld the seam
    w = ob.modifiers.new("weld", "WELD")
    w.merge_threshold = 1e-5
    if solid:
        m = ob.modifiers.new("solid", "SOLIDIFY")
        m.thickness = solid
        m.offset = -1
    if subsurf:
        m = ob.modifiers.new("sub", "SUBSURF")
        m.levels = m.render_levels = subsurf
    return ob


def strands(name, roots, normals, mat, length=0.02, jitter=0.35, down=0.25, curl=0.3, radius=0.00035, n=12000, pts=4,
            seed=1):
    """Fur as real hair curves. roots/normals: dense samples on the base surface."""
    r = np.random.default_rng(seed)
    idx = r.integers(0, len(roots), n)
    P = roots[idx] + r.normal(0, 0.0015, (n, 3))
    N = normals[idx] + r.normal(0, jitter, (n, 3)) + np.array([0, 0, -down])
    # clumps: neighbouring strands lean the same way
    cl = np.sin(P[:, 0] * 190 + P[:, 2] * 130)[:, None] * 0.22
    N += cl * np.stack([np.cos(P[:, 1] * 160), np.sin(P[:, 0] * 140), np.cos(P[:, 2] * 150)], 1)
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
    L = length * r.uniform(0.55, 1.15, (n, 1))
    bend = r.normal(0, curl, (n, 3)) + np.array([0, 0, -curl * 0.7])
    co = np.empty((n, pts, 3), np.float32)
    for k in range(pts):
        t = k / (pts - 1)
        co[:, k] = P + N * L * t + bend * L * t * t
    hc = bpy.data.hair_curves.new(name)
    hc.add_curves([pts] * n)
    hc.attributes["position"].data.foreach_set("vector", co.reshape(-1))
    rad = hc.attributes.get("radius") or hc.attributes.new("radius", "FLOAT", "POINT")
    rad.data.foreach_set("value", np.tile(np.linspace(radius, radius * 0.25, pts), n).astype(np.float32))
    hc.materials.append(mat)
    ob = bpy.data.objects.new(name, hc)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def surf_samples(rings, n, seed=1, outward_from=None):
    """Random points + normals on a ring surface."""
    R = np.array(rings, np.float64)  # (J, S, 3)
    J, S, _ = R.shape
    r = np.random.default_rng(seed)
    j = r.random(n) * (J - 1.001)
    i = r.random(n) * S
    j0, i0 = j.astype(int), i.astype(int) % S
    fj, fi = (j - j0)[:, None], (i - i.astype(int))[:, None]
    i1 = (i0 + 1) % S
    a, b, c, d = R[j0, i0], R[j0, i1], R[j0 + 1, i0], R[j0 + 1, i1]
    p = (a * (1 - fi) + b * fi) * (1 - fj) + (c * (1 - fi) + d * fi) * fj
    nrm = np.cross(b - a, c - a)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
    ctr = R.reshape(-1, 3).mean(0) if outward_from is None else outward_from
    flip = ((p - ctr) * nrm).sum(1) < 0
    nrm[flip] *= -1
    return p, nrm


# ============================================================================ person

class Person:
    def __init__(self, name, body, head=None, tex=None, scale=1.0, inflate=0.0, leather=False, tone=(1, 1, 1), hat=None,
                 extras=(), detail=True, cloth_rough=0.85, sheen=0.0, hands=None, headscale=1.0):
        self.name = name
        self.scale = scale
        head = head or body
        names = [f"{body}_rig", f"{body}_mesh"] + ([f"{head}_mesh"] if head != body else [])
        with bpy.data.libraries.load(os.path.join(ASSETS, "people.blend")) as (src, dst):
            dst.objects = names
        obs = dst.objects
        self.arm, bm = obs[0], obs[1]
        hm = obs[2] if head != body else None
        col = bpy.context.scene.collection
        for o in obs:
            col.objects.link(o)
        self.arm.name = f"{name}_rig"
        self.body = bm
        if hm:
            self._keep(bm, {"body"})
            self._keep(hm, {"head", "opacity"})
            hm.name = f"{name}_head"
            self.head = hm
        else:
            self.head = bm
        bm.name = f"{name}_body"
        for o in dict.fromkeys((bm, self.head)):              # a fixed order, a set of objects changes it in every run
            for m in o.modifiers:
                if m.type == "ARMATURE":
                    m.object = self.arm
            o.parent = self.arm
            self._materials(o, body, head, tex or body, leather, tone, detail, cloth_rough, sheen, hands)
        if body == "med":   # doctor's badge and pens
            self._drop_uv(bm, 0.40, 0.62, 0.0, 0.105)
        if inflate:
            self._inflate(bm, inflate)
        if headscale != 1.0:
            self._bighead(headscale)
        for pb in self.arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
        if not detail:
            self._strip_keys()
        self.arm.scale = (scale,) * 3
        self.parts = []
        if hat and BOTH:                          # for fix.py: the same hat once more in the wrong size, hidden
            global BIG
            BIG, press, self.press_hair = True, self.press_hair, lambda *a, **k: None
            hat(self)
            BIG, self.press_hair, self.big, big_hat = False, press, self.parts, getattr(self, "hat", None)
            self.parts = []
            for o in self.big:
                o.hide_render = True
            hat(self)
            self.small = list(self.parts)
            if big_hat:
                self.hat = list(self.hat) + list(big_hat)           # the animation of the hat moves both
        elif hat:
            hat(self)
        for e in extras:
            e(self)

    # ---------------------------------------------------------------- mesh surgery
    @staticmethod
    def _slots(ob):
        return [m.name.split(".")[0] if m else "" for m in ob.data.materials]

    def _keep(self, ob, kinds):
        import bmesh
        sl = self._slots(ob)
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if sl[f.material_index] not in kinds], context="FACES")
        bm.to_mesh(ob.data)
        bm.free()

    def _bighead(self, k):
        """Teenagers: the head is larger relative to the body."""
        c = np.array(self.arm.data.bones["Head"].head_local) + np.array([0, 0.0, -0.01])
        face = {b.name for b in self.arm.data.bones["Head"].children_recursive} | {"Head"}
        ob = self.head
        w = np.clip(self.groups_weight(ob, face), 0, 1)
        co = self._co(ob)
        self._move(ob, ((co - c) * ((k - 1) * w)[:, None]).astype(np.float32))
        # edit mode re-evaluates the whole scene, so it is done in an empty scene of its own
        sc = bpy.data.scenes.get("edit") or bpy.data.scenes.new("edit")
        sc.collection.objects.link(self.arm)
        sc.view_layers[0].objects.active = self.arm
        with bpy.context.temp_override(scene=sc, view_layer=sc.view_layers[0], active_object=self.arm, object=self.arm, selected_objects=[self.arm]):
            bpy.ops.object.mode_set(mode="EDIT")
            eb = self.arm.data.edit_bones
            for n in ("LEye", "REye"):
                d = (eb[n].head - Vector(c)) * (k - 1)
                t = eb[n].tail - eb[n].head
                eb[n].head = eb[n].head + d
                eb[n].tail = eb[n].head + t
            bpy.ops.object.mode_set(mode="OBJECT")
        sc.collection.objects.unlink(self.arm)

    def _mouth(self, ob, mi, vi, ls, head_slot, mat):
        """Own material for the inside of the mouth; the upper teeth come down so that they show under the lip."""
        me = ob.data
        uv = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers[0].data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2)
        fid = np.repeat(np.arange(len(ls)), np.diff(np.concatenate((ls, [len(vi)]))))
        inside = (uv[:, 0] < 0.225) & (uv[:, 1] < 0.41)
        f_in = np.ones(len(ls), bool)
        np.logical_and.at(f_in, fid, inside)
        f_in &= mi == head_slot
        me.materials.append(mat)
        mi[f_in] = len(me.materials) - 1
        v_in = np.zeros(len(me.vertices), bool)
        v_in[vi[f_in[fid]]] = True
        co = self._co(ob)
        d = np.empty(len(co) * 3, np.float32)
        me.shape_keys.key_blocks["AA_VI_10_aa"].data.foreach_get("co", d)
        dz = np.linalg.norm(d.reshape(-1, 3) - co, axis=1)
        low = v_in & (dz > 0.012)
        up = v_in & (dz < 0.0004)
        if not low.any() or not up.any():
            return
        seam = co[low, 2].max()
        w = np.where(up, np.clip(1.0 - (co[:, 2] - seam - 0.004) / 0.012, 0, 1), 0.0)
        self._move(ob, np.stack([np.zeros(len(co)), np.zeros(len(co)), -0.0040 * w], 1).astype(np.float32))

    def _drop_uv(self, ob, u0, u1, v0, v1):
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        uv = bm.loops.layers.uv[0]
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if all(u0 < l[uv].uv.x < u1 and v0 < l[uv].uv.y < v1 for l in f.loops)
                                   and f.calc_center_median().z > 1.15], context="FACES")
        bm.to_mesh(ob.data)
        bm.free()

    def _materials(self, ob, body, head, tex, leather, tone, detail, rough, sheen, hands):
        me = ob.data
        sl = self._slots(ob)
        n = self.name
        for i, k in enumerate(sl):
            if k == "body":
                me.materials[i] = cloth_mat(f"{n}_cloth", tex, body, rough=rough, leather=leather, sheen=sheen)
            elif k == "head":
                me.materials[i] = skin_mat(f"{n}_skin", head, tone, sss=detail)
            elif k == "opacity":
                me.materials[i] = hair_card_mat(f"{n}_hair", head)
        np_ = len(me.polygons)
        mi = np.empty(np_, np.int32)
        me.polygons.foreach_get("material_index", mi)
        ls = np.empty(np_, np.int32)
        me.polygons.foreach_get("loop_start", ls)
        vi = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", vi)
        gi = {g.name: g.index for g in ob.vertex_groups}
        # eyes: vertices fully weighted to the eye bones; hands: fingers / hand
        eye, hand = np.zeros(len(me.vertices), bool), np.zeros(len(me.vertices), bool)
        eg = {gi.get("LEye"), gi.get("REye")}
        hg = {v for k, v in gi.items() if "Hand" in k or "Finger" in k}
        for v in me.vertices:
            for g in v.groups:
                if g.group in eg and g.weight > 0.9:
                    eye[v.index] = True
                if g.group in hg and g.weight > 0.5:
                    hand[v.index] = True
        f_eye, f_hand = eye[vi[ls]], hand[vi[ls]]
        if "head" in sl and f_eye.any():
            me.materials.append(eye_mat(f"{n}_eye", head))
            mi[f_eye & (mi == sl.index("head"))] = len(me.materials) - 1
        if "head" in sl and me.shape_keys and detail:
            self._mouth(ob, mi, vi, ls, sl.index("head"), mouth_mat(f"{n}_mouth", head))
        if "body" in sl and f_hand.any():
            me.materials.append(hand_mat(f"{n}_hand", tex, body))
            # only the skin part of the texture (the bottom corners), cuffs stay cloth
            uv = np.empty(len(me.loops) * 2, np.float32)
            me.uv_layers[0].data.foreach_get("uv", uv)
            uv = uv.reshape(-1, 2)[ls]
            sk = f_hand & (uv[:, 1] < 0.166) & ((uv[:, 0] < 0.27) | (uv[:, 0] > 0.73))
            mi[sk & (mi == sl.index("body"))] = len(me.materials) - 1
        me.polygons.foreach_set("material_index", mi)

    def _strip_keys(self):
        for o in dict.fromkeys((self.body, self.head)):
            if o.data.shape_keys:
                for k in list(o.data.shape_keys.key_blocks)[1:]:
                    if "EyeBlink" not in k.name:
                        o.shape_key_remove(k)

    def groups_weight(self, ob, names):
        gi = {g.index for g in ob.vertex_groups if g.name in names}
        w = np.zeros(len(ob.data.vertices))
        for v in ob.data.vertices:
            for g in v.groups:
                if g.group in gi:
                    w[v.index] += g.weight
        return w

    def _co(self, ob):
        co = np.empty(len(ob.data.vertices) * 3, np.float32)
        ob.data.vertices.foreach_get("co", co)
        return co.reshape(-1, 3)

    def _move(self, ob, delta):
        """Add per-vertex offsets to the mesh and all of its shape keys."""
        me = ob.data
        co = self._co(ob) + delta
        me.vertices.foreach_set("co", co.astype(np.float32).ravel())
        if me.shape_keys:
            for k in me.shape_keys.key_blocks:
                c = np.empty(len(me.vertices) * 3, np.float32)
                k.points.foreach_get("co", c) if hasattr(k, "points") else k.data.foreach_get("co", c)
                c = (c.reshape(-1, 3) + delta).astype(np.float32).ravel()
                k.points.foreach_set("co", c) if hasattr(k, "points") else k.data.foreach_set("co", c)
        me.update()

    def _inflate(self, ob, amt):
        me = ob.data
        co = self._co(ob)
        nr = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("normal", nr)
        nr = nr.reshape(-1, 3)
        key = np.round(co, 4)
        _, inv = np.unique(key, axis=0, return_inverse=True)
        inv = inv.ravel()
        acc = np.zeros((inv.max() + 1, 3))
        np.add.at(acc, inv, nr)
        nn = acc[inv]
        nn /= np.linalg.norm(nn, axis=1, keepdims=True) + 1e-9
        w = self.groups_weight(ob, {"Spine", "Spine1", "Spine2", "Neck", "Pelvis", "L Clavicle", "R Clavicle", "L UpperArm",
                                    "R UpperArm", "L Forearm", "R Forearm"})
        self._move(ob, nn * (np.clip(w, 0, 1) * amt)[:, None])

    # ---------------------------------------------------------------- attachments (rest space -> bone)
    def attach(self, ob, bone):
        ob.parent = self.arm
        ob.parent_type = "BONE"
        ob.parent_bone = bone
        b = self.arm.data.bones[bone]
        ob.matrix_parent_inverse = (b.matrix_local @ Matrix.Translation((0, b.length, 0))).inverted()
        self.parts.append(ob)

    def head_frame(self):
        """Front/back/radii of the skull for hats (rest space)."""
        ob = self.head
        w = self.groups_weight(ob, {"Head"})
        co = self._co(ob)
        sl = np.array(["", *[""] * 8])
        mats = self._slots(ob)                                  # without ".001": otherwise the hair counts as skull and the hat grows
        hair = np.zeros(len(co), bool)
        for p in ob.data.polygons:
            if mats[p.material_index].endswith("_hair") and not BIG:
                hair[list(p.vertices)] = True
        P = co[(w > 0.5) & ~hair]
        ey = self.arm.data.bones["LEye"].head_local
        band = P[(P[:, 2] > ey.z + 0.045) & (P[:, 2] < ey.z + 0.065)]
        rx = (band[:, 0].max() - band[:, 0].min()) / 2
        y0, y1 = band[:, 1].min(), band[:, 1].max()
        return dict(ey=ey.z, rx=rx, ry=(y1 - y0) / 2, cy=(y0 + y1) / 2, top=P[:, 2].max(), y0=y0, y1=y1)

    def press_hair(self, zf, zb, y0, y1, depth=0.012, kill=True):
        """Hide the hair and skull under a hat: everything above the hat line is pulled inwards."""
        import bmesh
        ob = self.head
        me = ob.data
        co = self._co(ob)
        w = self.groups_weight(ob, {"Head"})
        t = np.clip((co[:, 1] - y0) / (y1 - y0), 0, 1)
        zc = zf + (zb - zf) * t
        above = np.clip((co[:, 2] - zc) / 0.012, 0, 1) * (w > 0.4)
        c = np.array([0, (y0 + y1) / 2, 0])
        d = co - c
        d[:, 2] = 0
        r = np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
        dl = -d / r * depth * above[:, None]
        dl[:, 2] = -np.clip(co[:, 2] - (zf + 0.055), 0, 1) * 0.6 * above
        self._move(ob, dl.astype(np.float32))
        # nothing of the skull or the hair exists well above the hat line, so nothing can poke through the hat
        cut = (co[:, 2] > zc + 0.022) & (w > 0.4)
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if all(cut[v.index] for v in f.verts)], context="FACES")
        bm.to_mesh(me)
        bm.free()
        above = None
        if kill:
            co2 = self._co(ob)
            above = np.clip((co2[:, 2] - (zf + (zb - zf) * np.clip((co2[:, 1] - y0) / (y1 - y0), 0, 1))) / 0.012, 0, 1)
            mats = self._slots(ob)
            hi = {i for i, n in enumerate(mats) if n.endswith("_hair")}
            if hi and not BIG:
                bm = bmesh.new()
                bm.from_mesh(me)
                bm.verts.ensure_lookup_table()
                f = [f for f in bm.faces if f.material_index in hi and all(above[v.index] > 0.9 for v in f.verts)]
                bmesh.ops.delete(bm, geom=f, context="FACES")
                bm.to_mesh(me)
                bm.free()


# ============================================================================ hats, collars

def _ring(h, z_f, z_b, ex, segs=72, k=1.0, dz=0.0, fwd=0.0):
    """Horizontal-ish ring around the skull; ex = gap to the head."""
    out = []
    for i in range(segs):
        a = 2 * math.pi * i / segs
        s, c = math.sin(a), math.cos(a)      # a=0 -> front (-Y)
        x = s * (h["rx"] + ex) * k
        y = h["cy"] - c * (h["ry"] + ex) * k - fwd * max(0, c)
        t = (1 - c) / 2
        out.append((x, y, z_f + (z_b - z_f) * t + dz))
    return out


def fur_hat(rgb=(0.23, 0.145, 0.085), n=52000):
    """Low round fur hat: short dense pile, sides a little narrower upwards, softly domed flat top."""
    def f(p):
        h = p.head_frame()
        zf, zb = h["ey"] + 0.047, h["ey"] + 0.004
        p.press_hair(zf, zb, h["y0"], h["y1"], 0.012)
        H = h["top"] - zf - 0.010
        rings = [_ring(h, zf, zb, 0.003, dz=0.004)]
        for t, ex, k in ((0.0, 0.009, 1.0), (0.22, 0.014, 1.0), (0.45, 0.015, 1.0), (0.66, 0.013, 0.995), (0.84, 0.009, 0.975), (0.95, 0.004, 0.93)):
            rings.append([(x, y, z + (zf + H - 0.004 * (y > h["cy"]) - z) * t) for x, y, z in _ring(h, zf, zb, ex, k=k)])
        for k, u in ((0.82, 1.03), (0.62, 1.075), (0.40, 1.10), (0.2, 1.11)):
            rings.append([(x, y, zf + H * u) for x, y, z in _ring(h, zf, zb, 0.004, k=k)])
        base = rings_mesh(p.name + "_hatbase", rings, [wool_mat(p.name + "_hatb", tuple(c * 0.5 for c in rgb))], subsurf=1)
        p.attach(base, "Head")
        P, N = surf_samples(rings[1:], 80000, seed=seed_of(p.name))
        fur = strands(p.name + "_hatfur", P, N, fur_mat(p.name + "_hatfurm", rgb), length=0.0125, n=n, down=0.45, jitter=0.3,
                      curl=0.30, radius=0.00042, seed=seed_of(p.name))
        p.attach(fur, "Head")
        p.hat_z = zf
        p.hat = [base, fur]
        p.hat_c = np.array([0, h["cy"], zf + 0.03])
        p.hat_r = (h["rx"] + 0.022, h["ry"] + 0.022)
    return f


def beanie(rgb=(0.075, 0.08, 0.09)):
    def f(p):
        h = p.head_frame()
        zf, zb = h["ey"] + 0.043, h["ey"] - 0.012
        p.press_hair(zf, zb, h["y0"], h["y1"], 0.013)
        H = h["top"] - zf + 0.012
        rings = [_ring(h, zf, zb, 0.001, dz=0.003), _ring(h, zf, zb, 0.010, dz=-0.002), _ring(h, zf, zb, 0.013, dz=0.012),
                 _ring(h, zf, zb, 0.013, dz=0.034), _ring(h, zf, zb, 0.010, dz=0.043), _ring(h, zf, zb, 0.005, dz=0.044)]
        rings.append(_ring(h, zf, zb, 0.007, dz=0.05))
        for t, k in ((0.62, 0.985), (0.76, 0.93), (0.88, 0.80), (0.96, 0.58), (1.02, 0.30)):
            rings.append([(x, y, z + (zf + H - z) * t) for x, y, z in _ring(h, zf, zb, 0.009, k=k)])
        ob = rings_mesh(p.name + "_beanie", rings, [wool_mat(p.name + "_knit", rgb, knit=88)], subsurf=1)
        p.attach(ob, "Head")
    return f


def cap8(rgb=(0.13, 0.115, 0.10), rgb2=(0.30, 0.27, 0.24), tilt=0.0):
    """'Khuliganka': low flat eight-panel cap, soft wide crown falling forward onto a short stiff visor."""
    def f(p):
        h = p.head_frame()
        zf, zb = h["ey"] + 0.052, h["ey"] + 0.004
        p.press_hair(zf, zb, h["y0"], h["y1"], 0.013)
        ztop = h["top"] - 0.020
        segs = 80
        rings = [_ring(h, zf, zb, 0.001, segs, dz=0.004), _ring(h, zf, zb, 0.006, segs), _ring(h, zf, zb, 0.008, segs, dz=0.017)]

        def crown(ex, kz, fwd, k=1.0):
            out = []
            for i in range(segs):
                a = 2 * math.pi * i / segs
                s, c = math.sin(a), math.cos(a)
                fr = max(0.0, c)
                bk = max(0.0, -c)
                seam = 1 - 0.012 * abs(math.cos(4 * a)) ** 14
                x = s * (h["rx"] + ex) * k * seam
                y = h["cy"] - c * (h["ry"] + ex + 0.004 * bk) * k * seam - fwd * fr * k
                t = (1 - c) / 2
                zr = zf + (zb - zf) * t + 0.017
                zt = ztop - 0.026 * fr * k - 0.012 * bk
                z = zr + (zt - zr) * kz - 0.004 * abs(math.cos(4 * a)) ** 14 * kz
                # soft folds of the cloth
                z += 0.0025 * math.sin(a * 5 + 1.3) * kz * k
                out.append((x, y, z))
            return out
        for ex, kz, fw, k in ((0.019, 0.05, 0.008, 1.0), (0.028, 0.20, 0.014, 1.0), (0.029, 0.42, 0.013, 1.0),
                              (0.024, 0.66, 0.009, 0.97), (0.02, 0.84, 0.006, 0.86), (0.02, 0.95, 0.004, 0.64),
                              (0.02, 0.99, 0.0, 0.36), (0.02, 1.0, 0.0, 0.1)):
            rings.append(crown(ex, kz, fw, k))
        mat = tweed_mat(p.name + "_tweed", rgb, rgb2)
        ob = rings_mesh(p.name + "_cap", rings, [mat], subsurf=1)
        p.attach(ob, "Head")
        # visor
        vv, ff, uv = [], [], []
        n, span = 28, math.radians(66)
        for i in range(n + 1):
            a = -span + 2 * span * i / n
            e = abs(a) / span
            L = 0.052 * math.sqrt(max(0.02, 1 - e ** 2.4))
            for k in range(4):
                d = L * k / 3
                t = (1 - math.cos(a)) / 2
                x = math.sin(a) * (h["rx"] + 0.006 + d * 0.75)
                y = h["cy"] - math.cos(a) * (h["ry"] + 0.006 + d)
                z = zf + (zb - zf) * t + 0.006 - 0.30 * d - 1.8 * d * d - 0.010 * e * (k / 3)
                vv.append((x, y, z))
                uv.append((i / n * 0.5, k / 3 * 0.2))
        for i in range(n):
            for k in range(3):
                a = i * 4 + k
                ff.append((a, a + 4, a + 5, a + 1))
        vis = mesh_obj(p.name + "_visor", vv, ff, [mat], uv)
        m = vis.modifiers.new("s", "SOLIDIFY")
        m.thickness = 0.0045
        m = vis.modifiers.new("ss", "SUBSURF")
        m.levels = m.render_levels = 1
        p.attach(vis, "Head")
        c = [sum(v[k] for v in rings[-1]) / segs for k in range(3)]
        btn = rings_mesh(p.name + "_btn", [[(c[0] + r * math.sin(a), c[1] - r * math.cos(a), c[2] + z) for a in
                                            [2 * math.pi * i / 16 for i in range(16)]] for r, z in
                                           ((0.008, -0.002), (0.0085, 0.002), (0.005, 0.0045))], [mat], subsurf=0)
        p.attach(btn, "Head")
    return f


def fur_collar(rgb=(0.36, 0.28, 0.20), n=22000, gap=0.55, r=(0.118, 0.100), z=0.0, minor=0.032):
    def f(p):
        b = p.arm.data.bones["Neck"]
        c = Vector((0, b.head_local.y - 0.005, b.head_local.z + 0.012 + z))
        J, S = 10, 64
        rings = []
        for j in range(J + 1):
            th = 2 * math.pi * j / J
            row = []
            for i in range(S):
                a = gap + (2 * math.pi - 2 * gap) * i / (S - 1)
                s, co_ = math.sin(a), math.cos(a)
                m = minor * (0.75 + 0.25 * min(1, 4 * min(i, S - 1 - i) / S))
                rr = m * math.cos(th)
                x = s * (r[0] + rr)
                y = c.y - co_ * (r[1] + rr)
                zz = c.z + m * 1.15 * math.sin(th) - 0.055 * max(0, co_) + 0.018 * max(0, -co_)
                row.append((x, y, zz))
            rings.append(row)
        # open tube: build with its own faces
        verts = [v for row in rings for v in row]
        faces = [(j * S + i, j * S + i + 1, (j + 1) * S + i + 1, (j + 1) * S + i) for j in range(J) for i in range(S - 1)]
        base = mesh_obj(p.name + "_collar", verts, faces, [wool_mat(p.name + "_collb", tuple(q * 0.55 for q in rgb))])
        p.attach(base, "Spine2")
        R = np.array(rings)
        rg = np.random.default_rng(seed_of(p.name + "c"))
        N_ = 40000
        j = rg.random(N_) * (J - 1e-3)
        i = rg.random(N_) * (S - 1 - 1e-3)
        j0, i0 = j.astype(int), i.astype(int)
        fj, fi = (j - j0)[:, None], (i - i0)[:, None]
        P = (R[j0, i0] * (1 - fi) + R[j0, i0 + 1] * fi) * (1 - fj) + (R[j0 + 1, i0] * (1 - fi) + R[j0 + 1, i0 + 1] * fi) * fj
        cen = R[:-1].mean(0)
        C = cen[i0] * (1 - fi) + cen[i0 + 1] * fi
        N = P - C
        N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
        fur = strands(p.name + "_collarfur", P, N, fur_mat(p.name + "_collf", rgb), length=0.032, n=n, down=0.1, jitter=0.4,
                      curl=0.5, radius=0.0004, seed=seed_of(p.name + "f"))
        p.attach(fur, "Spine2")
    return f


def turtleneck(rgb=(0.055, 0.055, 0.06), flare=0.0):
    def f(p):
        nb = p.arm.data.bones["Neck"].head_local
        hd = p.arm.data.bones["Head"].head_local
        w = p.groups_weight(p.head, {"Neck", "Head"})
        co = p._co(p.head)
        zs = [nb.z - 0.06, nb.z - 0.035, nb.z - 0.005, nb.z + 0.02, nb.z + 0.04, nb.z + 0.062, nb.z + 0.062, nb.z + 0.04]
        rings = []
        for k, z in enumerate(zs):
            band = co[(np.abs(co[:, 2] - z) < 0.012) & (w > (0.5 if z > nb.z else 0.05)) & (np.abs(co[:, 0]) < 0.09)]
            if len(band) < 6:
                rx, ry, cy = 0.066, 0.068, nb.y - 0.005
            else:
                rx = np.percentile(np.abs(band[:, 0]), 96)
                y0, y1 = np.percentile(band[:, 1], 3), np.percentile(band[:, 1], 97)
                ry, cy = (y1 - y0) / 2, (y0 + y1) / 2
            ex = (0.030, 0.022, 0.016, 0.012, 0.008, 0.007, 0.013, 0.016)[k]
            low = (0.060, 0.030, 0.008)[k] if k < 3 else 0.0      # the collar reaches down to the jumper at the back
            wide = (flare, flare * 0.6, flare * 0.15)[k] if k < 3 else 0.0     # and spreads sideways under the wide neck of the jumper: no gap
            rings.append([(math.sin(a) * (rx + ex + wide * math.sin(a) ** 2), cy - math.cos(a) * (ry + ex) + low * 0.35 * max(0, -math.cos(a)),
                           z + 0.010 * -math.cos(a) - low * max(0.0, 0.25 - math.cos(a)) / 1.25) for a in
                          [2 * math.pi * i / 56 for i in range(56)]])
        ob = rings_mesh(p.name + "_tneck", rings, [wool_mat(p.name + "_tn", rgb, knit=70)], close_top=False, solid=0.003)
        # the neck inside the collar gets thinner, so the skin never pokes through; the chin stays as it is
        q = np.array(rings[6])
        cx, cy = 0.0, (q[:, 1].min() + q[:, 1].max()) / 2
        ztop = q[:, 2]
        ang = np.arctan2(co[:, 0], -(co[:, 1] - cy))
        qa = np.arctan2(q[:, 0], -(q[:, 1] - cy))
        o = np.argsort(qa)
        zt = np.interp(ang, qa[o], ztop[o])
        k = np.clip((zt - 0.002 - co[:, 2]) / 0.016, 0, 1) * (w > 0.05) * (np.hypot(co[:, 0], co[:, 1] - cy) < 0.12)
        d = np.stack([co[:, 0] - cx, co[:, 1] - cy, np.zeros(len(co))], 1)
        p._move(p.head, (-d * (0.17 * k)[:, None]).astype(np.float32))
        # what is under the collar is knitted too: no skin in the gap between the collar and the jumper
        me = p.head.data
        me.materials.append(wool_mat(p.name + "_tn2", rgb, knit=70))
        rq = np.interp(ang, qa[o], np.hypot(q[:, 0], q[:, 1] - cy)[o])
        deep = (w > 0.05) & (co[:, 2] < zt - 0.010) & (np.hypot(co[:, 0], co[:, 1] - cy) < rq + 0.004)
        for q_ in me.polygons:
            if all(deep[v] for v in q_.vertices):
                q_.material_index = len(me.materials) - 1
        # nape and base of the throat under the collar are knitwear (never anything near the chin)
        me = p.head.data
        me.materials.append(wool_mat(p.name + "_tn2", rgb, knit=0))
        kk = len(me.materials) - 1
        ry6 = np.ptp(q[:, 1]) / 2
        for f_ in me.polygons:
            c_ = f_.center
            if me.materials[f_.material_index].name.startswith(p.name + "_skin") and (
                    c_.z < nb.z + 0.004 or (c_.y > cy + 0.25 * ry6 and c_.z < nb.z + 0.045) or (c_.y > cy - 0.45 * ry6 and c_.z < nb.z + 0.030)):
                f_.material_index = kk
        p.attach(ob, "Neck")
    return f


# ============================================================================ the cast

CAST = {
    "bob": dict(body="med", head="b3", tex="bob", scale=1.045, inflate=0.011, leather=True, hat=fur_hat(),
                extras=[turtleneck((0.40, 0.355, 0.285))]),
    "john": dict(body="m04", head="m08", tex="john", scale=1.0, inflate=0.013, hat=beanie(), extras=[fur_collar()],
                 cloth_rough=0.7),
    "karim": dict(body="m17", head="m11", tex="karim", scale=0.975, inflate=0.004, hat=cap8(), cloth_rough=0.75),
    "artem": dict(body="m02", head="m01", tex="artem", scale=0.965, hat=cap8((0.05, 0.05, 0.055), (0.16, 0.16, 0.17)),
                  extras=[turtleneck(flare=0.026)], sheen=0.15),
    "maxim": dict(body="m10", head="m16", tex="maxim", scale=0.95, inflate=0.006, headscale=1.04, cloth_rough=0.6),
    "hoodie": dict(body="m20", head="m06", tex="hoodie", scale=0.90, headscale=1.07),
    "friend0": dict(body="m12", head="med", tex="friend0", scale=0.94, inflate=0.006),
    "friend1": dict(body="m17", head="b1", tex="friend1", scale=0.96, inflate=0.006, cloth_rough=0.7, hat=beanie((0.2, 0.2, 0.22))),
}

EXTRAS = [
    dict(body="cm1", scale=1.06), dict(body="m20", head="m02", tex="navyhood", scale=0.88),
    dict(body="f01", scale=0.93), dict(body="m13", head="b2", tex="greyzip", scale=0.89),
    dict(body="m02", head="m16", tex="greenknit", scale=0.87), dict(body="f02", head="f03", scale=0.92),
    dict(body="m20", head="b1", tex="redhood", scale=0.89), dict(body="cf1", scale=1.07),
    dict(body="m06", head="med", tex="blueshirt", scale=0.90), dict(body="cf1", scale=1.13),
    dict(body="m10", head="m06", tex="blacktrack", scale=0.91), dict(body="m02", head="b6", tex="greyknit", scale=0.88),
    dict(body="m04", head="m01", tex="olivejacket", scale=0.90), dict(body="f04", scale=0.93),
    dict(body="m01", head="m08", scale=0.88), dict(body="m16", scale=0.90),
]


def make(name, spec=None, **over):
    s = dict(spec or CAST[name])
    if spec is not None and not s["body"].startswith("c"):
        s.setdefault("headscale", 1.09)
    s.update(over)
    return Person(name, **s)
