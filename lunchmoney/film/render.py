"""Renders frames of the film.

    python render.py <scene> <f0> <f1> <out_dir>          final quality, frames f0..f1 (1-based, all inside one shot)
    python render.py <scene> preview <out.jpg> [per_shot] contact sheet: a few low-res frames of every shot
"""
import math
import os
import sys
import time

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import film as F  # noqa: E402

RES = tuple(int(x) for x in os.environ.get("RES", "1280x720").split("x"))
SPP = int(os.environ.get("SPP", "9"))


def setup(scene, res, spp, final=True):
    sc = bpy.context.scene
    r, c = sc.render, sc.cycles
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y = res
    r.resolution_percentage = 100
    r.use_persistent_data = True
    c.device = "CPU"
    c.samples = spp
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.10 if final else 0.08
    c.adaptive_min_samples = 5 if final else 0
    c.use_light_tree = False
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    c.denoising_prefilter = "FAST"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 3, 2, 2, 3
    c.transparent_max_bounces = 64 if scene == "s4" else 14         # the smoke is many thin layers
    c.sample_clamp_indirect, c.sample_clamp_direct = 3.0, 12.0
    c.caustics_reflective = c.caustics_refractive = False
    c.blur_glossy = 1.0
    c.seed = 7
    c.use_animated_seed = False
    r.hair_type = "STRAND" if hasattr(r, "hair_type") else r.hair_type
    if os.environ.get("LM_THREADS"):
        r.threads_mode = "FIXED"
        r.threads = int(os.environ["LM_THREADS"])
    if final:
        r.use_motion_blur = True
        r.motion_blur_shutter = 0.42
    v = sc.view_settings
    v.view_transform = "AgX"
    v.look = "AgX - Medium High Contrast"
    v.exposure = {"s1": 0.10, "s2": 0.35, "s4": 0.35, "s3": 0.45, "s5": 0.45}[scene]
    if os.environ.get("HAZE", "1") == "1":
        haze(scene)


def haze(scene):
    """Aerial perspective without a volume: every surface fades to the air colour with distance (camera rays only)."""
    dens, amax, col = {"s1": (0.0105, 0.80, (0.62, 0.66, 0.74)), "s2": (0.016, 0.50, (0.52, 0.55, 0.54)),
                       "s4": (0.014, 0.36, (0.46, 0.50, 0.52))}.get(scene, (0.016, 0.35, (0.58, 0.54, 0.45)))
    for m in bpy.data.materials:
        if m.name.startswith("puff") or not m.node_tree:
            continue
        nt = m.node_tree
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.inputs[0].is_linked), None)
        if out is None:
            continue
        src = out.inputs[0].links[0].from_socket
        N, L = nt.nodes.new, nt.links.new
        cd, lp, em, mx = N("ShaderNodeCameraData"), N("ShaderNodeLightPath"), N("ShaderNodeEmission"), N("ShaderNodeMixShader")

        def math_(op, x, y=None):
            n = N("ShaderNodeMath")
            n.operation = op
            for i, v in enumerate((x, y)):
                if v is None:
                    continue
                if isinstance(v, (int, float)):
                    n.inputs[i].default_value = v
                else:
                    L(v, n.inputs[i])
            return n.outputs[0]
        e = math_("EXPONENT", math_("MULTIPLY", math_("MAXIMUM", math_("SUBTRACT", cd.outputs["View Distance"], 2.5), 0.0), -dens))
        f = math_("MULTIPLY", math_("MULTIPLY", math_("SUBTRACT", 1.0, e), amax), lp.outputs["Is Camera Ray"])
        em.inputs[0].default_value = tuple(col) + (1,)
        L(f, mx.inputs[0])
        L(src, mx.inputs[1])
        L(em.outputs[0], mx.inputs[2])
        L(mx.outputs[0], out.inputs[0])


def preview(scene, out, per=2):
    """Contact sheet. ONLY=1A,1C shots; TIMES=3.2,4.5 exact scene seconds; WIN=t0,t1,n evenly spaced frames; GRID columns COLS."""
    from PIL import Image, ImageDraw
    t = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 24
    F.food.reset()
    st = F.Film(scene)
    F.BUILD[scene](st)
    st.cams.sort(key=lambda c: c.t0)
    print("built", round(time.time() - t, 1), "actors", len(st.actors), flush=True)
    st.solve()
    n = st.n
    print("solved", round(time.time() - t, 1), flush=True)
    for k_, v_ in getattr(st, "sides_", {}).items():
        print("SIDE", k_, *v_, flush=True)
    for a in st.actors.values():
        for m_ in a.miss:
            print("MISS", a.name, *m_, flush=True)
    only, times, win = os.environ.get("ONLY"), os.environ.get("TIMES"), os.environ.get("WIN")
    ts = []
    if times:
        ts = [float(x) for x in times.split(",")]
    elif os.environ.get("GIVES"):             # every handover close up from the side, six moments each
        gives = st.gives if os.environ["GIVES"] == "all" else [g for g in st.gives if g[0] in os.environ["GIVES"].split(",")]
        ts = [t_ for g in gives for t_ in g[4]]
        os.environ["COLS"] = "6"
    elif win:
        a, b, k = win.split(",")
        ts = [float(x) for x in np.linspace(float(a), float(b), int(k))]
    else:
        for c in st.cams:
            if only and c.sid not in only.split(","):
                continue
            e = min(c.t1, (n - 1) / 24)
            ts += [c.t0 + (e - c.t0) * (k + 0.5) / per for k in range(per)]
    part = os.environ.get("PART")
    if part:
        i, m = part.split("/")
        ts = ts[int(i)::int(m)]
    W, H = [int(x) for x in os.environ.get("PRES", "480x270").split("x")]
    f0, f1 = int(min(ts) * 24), int(max(ts) * 24) + 2
    st.bake(max(1, f0), min(n, f1))
    setup(scene, (W, H), int(os.environ.get("PSPP", "5")), final=False)
    print("baked", round(time.time() - t, 1), flush=True)
    sc = bpy.context.scene
    ims, tmp = [], []
    for tt in ts:
        for ob in tmp:
            bpy.data.objects.remove(ob, do_unlink=True)
        i = min(n - 1, int(round(tt * 24)))
        before = set(bpy.data.objects)
        co = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        sc.collection.objects.link(co)
        sc.camera = st.co = co
        c = st.shot_of(tt)
        pos, q, lens, dist = c.solve(n)
        co.rotation_mode = "QUATERNION"
        co.data.sensor_width, co.data.clip_start, co.data.clip_end = 36, 0.03, 400
        co.data.dof.use_dof = True
        co.location, co.rotation_quaternion = pos[i], q[i]
        co.data.lens, co.data.dof.focus_distance, co.data.dof.aperture_fstop = lens[i], dist[i], c.fstop
        if os.environ.get("CAMX"):              # a free camera for checking contact: x,y,z,tx,ty,tz,lens
            from mathutils import Vector
            v = [float(x) for x in os.environ["CAMX"].split(",")]
            co.location = v[:3]
            co.rotation_quaternion = (Vector(v[3:6]) - Vector(v[:3])).to_track_quat("-Z", "Y")
            co.data.lens, co.data.dof.use_dof = v[6], False
        st.extras(i + 1, i + 1, np.arange(i - 1, i + 4))
        sc.frame_set(i + 1)
        if os.environ.get("GIVES"):
            from mathutils import Vector
            kid, ks, coll, cs, tg = gives[len(ims) // 6]
            k_, c_ = st.actors[kid], st.actors[coll]
            i2 = int(round(tg[1] * 24))
            a_, b_ = Vector(k_.P[f"{ks} Hand"][i2]), Vector(c_.P[f"{cs} Hand"][i2])
            ax = (Vector(c_.P[f"{cs} UpperArm"][i2]) - Vector(k_.P[f"{ks} UpperArm"][i2])) * Vector((1, 1, 0))
            nn = Vector((-ax.y, ax.x, 0)).normalized()
            who = k_ if len(ims) % 6 in (0, 1, 2) else c_
            tgt = (a_ + b_) / 2 if len(ims) % 6 in (1, 2) else Vector(who.P[f"{ks if who is k_ else cs} Finger1"][i])
            if len(ims) % 6 == 3:
                tgt = Vector(c_.P[f"{cs} Finger1"][i])
            best = None
            dg = bpy.context.evaluated_depsgraph_get()
            for sg_ in (1, -1):
                for up in (0.35, 0.8, 1.4):
                    d = (nn * sg_ + Vector((0, 0, up))).normalized()
                    hit, loc, *_ = sc.ray_cast(dg, tgt + d * 0.95, -d)
                    vis_ = (0.95 - (loc - (tgt + d * 0.95)).length) if hit else 0.0
                    if best is None or vis_ < best[0] - 0.02:
                        best = (vis_, d)
            co.location = tgt + best[1] * 0.80
            co.rotation_quaternion = (tgt - co.location).to_track_quat("-Z", "Y")
            co.data.lens, co.data.dof.use_dof = 46, False
        p = f"{os.path.abspath(out)}.{os.getpid()}.png"
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        im = Image.open(p).convert("RGB")
        ImageDraw.Draw(im).text((5, 4), f"{c.sid} t={tt:.2f}", fill=(255, 230, 60))
        ims.append(im)
        os.remove(p)
        tmp = [o for o in bpy.data.objects if o not in before]
        print(c.sid, round(tt, 2), round(time.time() - t, 1), flush=True)
    cols = int(os.environ.get("COLS", "4"))
    sh = Image.new("RGB", (W * cols, H * ((len(ims) + cols - 1) // cols)))
    for i, im in enumerate(ims):
        sh.paste(im, ((i % cols) * W, (i // cols) * H))
    sh.save(out, quality=90)


def final(scene, f0, f1, out):
    t = time.time()
    os.makedirs(out, exist_ok=True)
    st = F.build(scene, f0, f1)
    setup(scene, RES, SPP)
    print("build", round(time.time() - t, 1), st.live.sid, flush=True)
    sc = bpy.context.scene
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.compression = 20
    # frames left from an earlier run count only if they are newer than the last change of the film's code
    code = max(os.path.getmtime(os.path.join(HERE, x)) for x in os.listdir(HERE) if x.endswith(".py"))
    for f in range(f0, f1 + 1):
        p = os.path.join(out, f"{scene}_{f:05d}.png")
        if os.path.exists(p) and os.path.getsize(p) > 1000 and os.path.getmtime(p) > code:
            continue
        t = time.time()
        sc.frame_set(f)
        sc.render.filepath = p + ".tmp.png"
        bpy.ops.render.render(write_still=True)
        os.replace(p + ".tmp.png", p)
        print("frame", scene, f, round(time.time() - t, 1), flush=True)


if __name__ == "__main__":
    if sys.argv[2] == "preview":
        preview(sys.argv[1], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 2)
    elif sys.argv[2] == "shots":                    # python render.py all shots: what has to be rendered, without the jump cuts
        import json
        res = {}
        for s in F.BUILD:
            os.environ["LITE"] = "1"
            F.LITE = True
            bpy.ops.wm.read_factory_settings(use_empty=True)
            F.food.reset()
            st = F.Film(s)
            F.BUILD[s](st)
            st.cams.sort(key=lambda c: c.t0)
            sh = [[c.sid, c.t0, c.t1] for c in st.cams]
            for a, b in zip(sh, sh[1:]):
                assert abs(a[2] - b[1]) < 1e-6, (a, b)
            fr = [[x, int(round(a * 24)) + 1, int(round(b * 24))] for x, a, b in sh]
            fr[-1][2] = st.plan.frames
            res[s] = [[x, max(a, p), min(b, q)] for x, a, b in fr for p, q in st.plan.kept() if max(a, p) <= min(b, q)]
            res[s].sort(key=lambda v: v[1])
            print(s, res[s], sum(b - a + 1 for _, a, b in res[s]))
        json.dump(res, open(os.path.join(HERE, "shots.json"), "w"), indent=0)
    else:
        final(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
