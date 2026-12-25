"""Faces for one decal. args: output folder [--render]. Needs a prepared vehicle file."""
from os.path import dirname, join, abspath; import sys; sys.path.insert(0, dirname(abspath(__file__)))
from common import *; import numpy as np, json, shutil
s, L = start(); O = bpy.ops.lv; k = V.car.get(); M, T = V.masks, V.masktools; out = join(args[0], 'areas'); shutil.rmtree(out, ignore_errors=True); os.makedirs(out); bad = []; n = [0]
def ck(name, ok, info=''):
    n[0] += 1
    if not ok: bad.append(name); print('FAIL', name, info)
q = np.zeros((256, 256, 4), np.uint8); q[:] = (255, 0, 0, 255); R = join(out, 'red.png'); V.core.write_png(R, [q], 256, 256)
def select(tris):
    """Select these faces, the way a user would have them in Edit Mode."""
    bpy.ops.object.mode_set(mode='OBJECT')
    for i, nm in enumerate(k.names):
        me = bpy.data.objects[nm].data; a = np.zeros(len(me.polygons), bool); a[k.poly[tris[k.obj[tris] == i]]] = True; me.polygons.foreach_set('select', a)
    bpy.ops.object.mode_set(mode='EDIT')
def shows(d, tris):
    """Share of these faces' middles where the decal is not hidden."""
    h = M.hide(s, d); uv = k.uv[3][tris].mean(1); return 1. if h is None else float((V.core.look(h, uv[:, 0], uv[:, 1]) < .5).mean())
def near(p, r, x=0): return np.flatnonzero(k.usable & (k.panel == 24) & (np.linalg.norm((k.C - p)[:, 1:], axis=1) < r) & (k.area > 4e-5))
O.blank(); O.add_png(filepath=R); a = L.active(); a.name = 'A'; h = k.ray(np.array((-5, .2, .1)), np.array((1., 0, 0))); V.ops.put(a, k, h[0], h[1], 0.); O.add_png(filepath=R); L.active().name = 'B'; L.index = 1; a, b = L.decals[1], L.decals[0]
ck('selected A', L.active().name == 'A')
big, mid = near(h[1], .3), near(h[1], .1); ring = np.setdiff1d(big, mid); rest = np.setdiff1d(np.flatnonzero(k.usable & (k.panel == 24) & (k.area > 4e-5)), big); print('faces', len(big), len(mid), len(rest)); ck('enough faces', len(mid) > 0 and len(ring) > 5 and len(rest) > 5)
ck('button opens edit mode', O.area_edit() == {'FINISHED'} and bpy.context.mode == 'EDIT_MESH' and len(bpy.context.objects_in_mode) == 3, [o.name for o in bpy.context.objects_in_mode])
before = {nm: np.array([v.co[:] for v in bpy.data.objects[nm].data.vertices[:50]]) for nm in k.names[:3]}
try: r = O.area_faces(mode='ONLY')
except RuntimeError as e: r = str(e)
ck('nothing selected is refused', 'FINISHED' not in str(r) and not len(L.masks), r)
select(big); O.area_faces(mode='ONLY'); ck('only: shown there', shows(a, big) > .97, shows(a, big)); ck('only: nowhere else', shows(a, rest) < .03, shows(a, rest)); ck('other decal untouched', M.hide(s, b) is None); ck('panels follow', a.panel_list() == [24], a.panels); ck('stays in edit mode', bpy.context.mode == 'EDIT_MESH')
select(mid); O.area_faces(mode='CUT'); ck('centre cut out', shows(a, mid) < .03 and shows(a, ring) > .97, (shows(a, mid), shows(a, ring))); ck('still one area', len(L.masks) == 1)
select(mid); O.area_faces(mode='ADD'); ck('added back', shows(a, big) > .97); select(mid); O.area_faces(mode='CUT')
wing = np.flatnonzero(k.usable & (k.panel == 83) & (k.area > 1e-4))[:20]; select(wing); O.area_faces(mode='ADD'); ck('adding switches the panel on', 83 in a.panel_list() and shows(a, wing) > .9, (a.panels, shows(a, wing)))
O.area_done(); ck('done', bpy.context.mode == 'OBJECT'); ck('car not changed', all(np.array_equal(v, np.array([x.co[:] for x in bpy.data.objects[nm].data.vertices[:50]])) for nm, v in before.items()))
# cut without choosing faces first: everything else stays
L.index = 0; O.area_edit(); select(mid); O.area_faces(mode='CUT'); O.area_done(); ck('plain cut', shows(b, mid) < .03 and shows(b, ring) > .97 and shows(b, rest) > .97); ck('two areas', len(L.masks) == 2 and L.area_of(a).uid != L.area_of(b).uid)
# node graph: each decal listens to its own area only
g = bpy.data.node_groups['LV Layers']; st = V.data.stack(s); cut = lambda r: [round(x) for x in g.nodes['Cut %d 0' % r].inputs[1].default_value]; ck('nodes', [cut(r) for r in (0, 1)] == [[1, 0, 0], [0, 1, 0]] and [d.name for d in st] == ['A', 'B'], [cut(0), cut(1)])
# a normal mask still cuts both, and new decals are not caught by areas
O.mask_add(); ck('normal mask is for all', all(d.uses(L.active_mask().uid) for d in L.decals)); O.mask_delete(); O.add_png(filepath=R); ck('new decal is free', M.hide(s, L.active()) is None and L.active().masks_on() == []); O.delete(); ck('two areas left', len(L.masks) == 2)
# copies
L.index = 1; O.duplicate(); c = L.active(); ck('duplicate keeps the area', c.area == a.area or c.area == L.decals[2].area); O.area_edit(); select(big); O.area_faces(mode='CUT'); O.area_done(); c, a = L.active(), next(d for d in L.decals if d.name == 'A'); ck('changing the copy leaves the first', c.area != a.area and shows(a, ring) > .97 and shows(c, big) < .03, (c.name, c.area, a.area)); O.delete(); ck('its area goes with it', len(L.masks) == 2)
L.index = next(i for i, d in enumerate(L.decals) if d.name == 'A'); O.copy_side(readable=False); c, a = L.active(), next(d for d in L.decals if d.name == 'A'); tw = lambda T_: np.unique([w[0] for w in (T.twin_of(k, t, k.C[t]) for t in T_) if w]); m2, r2 = tw(mid), np.setdiff1d(tw(ring), tw(mid)); ck('other side has the same shape', len(m2) > 0 and shows(c, m2) < .15 and shows(c, r2) > .85, (len(m2), len(r2), shows(c, m2), shows(c, r2))); ck('first side unchanged', shows(a, ring) > .97 and shows(a, mid) < .03)
bk = M.baked(s, [c, a]); ck('one image for both sides', len(bk) == 2 and bk[0][0] == bk[1][0], {r: x[0] for r, x in bk.items()}); hole = bk[1][1]; print('cut away in the image %.0f%%' % (hole.mean() * 100)); ck('image has a hole and a shown part', .02 < hole.mean() < .98, hole.mean())
# clear, project, undo of files
keep = [(m.name, m.uid, m.bits, m.own, m.invert) for m in L.masks], [(d.name, d.area) for d in L.decals]; O.save(filepath=join(out, 'p.json')); O.blank(); ck('blank drops areas', not len(L.masks)); O.open(filepath=join(out, 'p.json')); ck('project keeps areas', ([(m.name, m.uid, m.bits, m.own, m.invert) for m in L.masks], [(d.name, d.area) for d in L.decals]) == keep)
if '--render' in args:
    [setattr(d, 'visible', d.name.startswith('A')) for d in L.decals]; s.render.engine = 'CYCLES'; s.cycles.device = 'CPU'; s.cycles.samples = 16; s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = 1200, 520, 100
    for v in ('left', 'right'): s.camera = bpy.data.objects['CAM Side ' + v]; s.render.filepath = join(out, v + '.png'); bpy.ops.render.render(write_still=True)
L.index = next(i for i, d in enumerate(L.decals) if d.name == 'B'); u = L.active().area; O.area_clear(); ck('whole panels again', L.active().area == 0 and M.hide(s, L.active()) is None and all(m.uid != u for m in L.masks))
L.mask_index = 0; O.mask_delete(); ck('deleting the area in the list frees its decals', all(d.area == 0 for d in L.decals) and all(M.hide(s, d) is None for d in L.decals))
while len(L.masks) < M.MOST: O.mask_add()
O.area_edit(); select(big)
try: r = O.area_faces(mode='ONLY')
except RuntimeError as e: r = str(e)
ck('full list is refused', 'FINISHED' not in str(r) and L.active().area == 0, r)
print('AREAS', n[0], 'checks', 'OK' if not bad else 'BAD %s' % bad)
