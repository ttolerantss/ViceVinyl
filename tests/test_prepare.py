"""Strips a finished vehicle back to a plain import (plain materials, unnamed UV maps, raw vertex colours) and prepares it again."""
from os.path import dirname, abspath; import sys; sys.path.insert(0, dirname(abspath(__file__)))
from common import *; import numpy as np
s, L = start(); k0 = V.car.get(); obs = [o for o in V.car.objects()]; ref = (k0.panel.copy(), k0.glass.copy(), k0.uv[3].copy(), k0.P.copy())
bpy.ops.object.select_all(action='DESELECT') if bpy.context.object else None
plain = {}
def mat(m):
    kind = 'imported_glass' if 'Glass' in m.name else 'vehicle_paint' if V.car.paintable(m) else 'interior_' + m.name
    if kind not in plain: plain[kind] = bpy.data.materials.new(kind); plain[kind].use_nodes = True
    return plain[kind]
new = []
for o in obs:
    me = o.data.copy(); p = np.empty(len(me.vertices), np.float32); me.attributes['panel'].data.foreach_get('value', p); g = (p >= 221) & (p <= 236); real = np.where(g, p - 128, p)
    for a in ('panel', 'matid', 'lens', 'emit'): me.attributes.remove(me.attributes[a])
    for i, l in enumerate(me.uv_layers): l.name = 'uv_%d' % i
    for nm, ch in (('Color', 0), ('Color2', 3)):
        a = me.color_attributes.new(nm, 'BYTE_COLOR', 'POINT'); q = np.ones((len(p), 4), np.float32); q[:, ch] = real / 255; a.data.foreach_set('color_srgb', q.ravel())
    M = [mat(m) for m in me.materials]
    for i, m in enumerate(M): me.materials[i] = m
    n = bpy.data.objects.new('import ' + o.name, me); s.collection.objects.link(n); n.matrix_world = o.matrix_world; new.append(n)
for o in list(bpy.data.objects):
    if o not in new and o.type == 'MESH': bpy.data.objects.remove(o)
for m in list(bpy.data.materials):
    if m not in plain.values(): bpy.data.materials.remove(m)
for g in list(bpy.data.node_groups): bpy.data.node_groups.remove(g)
V.car.forget(); assert not V.car.host_group()
for o in new: o.select_set(True)
bpy.context.view_layer.objects.active = new[0]
bpy.ops.lv.scan(); S = s.livery_setup; print({r.mat: r.role for r in S.roles if r.role != 'SKIP'}); bpy.ops.lv.prepare(); print(S.report); k = V.car.get()
ok = len(k.P) == len(ref[3]) and (k.panel == ref[0]).all() and (k.glass == ref[1]).all() and np.abs(k.uv[3] - ref[2]).max() < 1e-6
bpy.ops.lv.start(n=16); ok2 = len(L.decals) == 6
bpy.ops.object.select_all(action='DESELECT'); new[0].select_set(True); S.panel = '24'; bpy.ops.lv.set_panel(); ok3 = 24 in V.car.get().ids
print('PREPARE', 'OK' if ok and ok2 and ok3 else 'BAD', len(k.P), len(ref[3]), ok, ok2, ok3)
