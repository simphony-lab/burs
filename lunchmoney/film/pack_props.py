"""Packs CC0 Poly Haven props (downloaded .blend files) into assets/props.blend: one joined mesh per prop, small textures."""
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

SRC, OUT = sys.argv[1], os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "props.blend")
SIZE = {"street_lamp_01": 1024, "covered_car": 1024, "SchoolChair_01": 1024}
bpy.ops.wm.read_factory_settings(use_empty=True)
keep = set()
for pid in sorted(os.listdir(SRC)):
    p = f"{SRC}/{pid}/{pid}.blend"
    if not os.path.exists(p):
        continue
    with bpy.data.libraries.load(p) as (s, d):
        d.objects = list(s.objects)
    obs = [o for o in d.objects if o]
    for o in obs:
        bpy.context.scene.collection.objects.link(o)
    me = [o for o in obs if o.type == "MESH" and not o.hide_render and "LOD1" not in o.name and "LOD2" not in o.name]
    bpy.context.view_layer.update()
    print(pid, [(o.name, len(o.data.polygons), tuple(round(x, 2) for x in o.dimensions), tuple(round(x, 2) for x in o.matrix_world.translation))
                for o in me][:9])
    if pid in ("modular_chainlink_fence", "tree_small_02"):
        me = me[:1] if pid == "tree_small_02" else me
        continue
    if pid == "potted_plant_02" or len(me) > 1:
        pass
    bpy.ops.object.select_all(action="DESELECT")
    for o in me:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
        o.select_set(True)
    bpy.context.view_layer.objects.active = me[0]
    for o in me:
        bpy.context.view_layer.objects.active = o
        for m in list(o.modifiers):
            try:
                bpy.ops.object.modifier_apply(modifier=m.name)
            except Exception:
                o.modifiers.remove(m)
    bpy.context.view_layer.objects.active = me[0]
    if len(me) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    ob.name = ob.data.name = pid
    # origin: bottom centre
    co = np.array([v.co[:] for v in ob.data.vertices])
    c = Vector(((co[:, 0].min() + co[:, 0].max()) / 2, (co[:, 1].min() + co[:, 1].max()) / 2, co[:, 2].min()))
    for v in ob.data.vertices:
        v.co -= c
    if len(ob.data.polygons) > 14000:
        m = ob.modifiers.new("d", "DECIMATE")
        m.ratio = 14000 / len(ob.data.polygons)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.modifier_apply(modifier="d")
    print("  ->", pid, len(ob.data.polygons), [round(x, 2) for x in (co.max(0) - co.min(0))])
    s = SIZE.get(pid, 512)
    for mt in ob.data.materials:
        if not mt or not mt.node_tree:
            continue
        for n in mt.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image and n.image.size[0]:
                im = n.image
                if im.size[0] > s:
                    im.scale(s, s)
                if im.packed_file is None or im.is_dirty:
                    f = f"{SRC}/{pid}/_{im.name.split('.')[0]}.jpg"
                    im.file_format = "JPEG"
                    sc = bpy.context.scene
                    im.save(filepath=f, quality=85)
                    cs = im.colorspace_settings.name
                    im2 = bpy.data.images.load(f)
                    im2.colorspace_settings.name = cs
                    im2.pack()
                    n.image = im2
    keep.add(ob)
bpy.data.libraries.write(OUT, keep, compress=True)
print("MB", os.path.getsize(OUT) / 1e6)
