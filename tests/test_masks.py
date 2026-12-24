"""Masks, the box on the car and sliding. args: output folder. Needs a vehicle file with a livery_library beside it."""
from os.path import dirname, join, abspath; import sys; sys.path.insert(0, dirname(abspath(__file__)))
from common import *; import numpy as np, json, math, shutil, time
s, L = start(); O = bpy.ops.lv; k = V.car.get(); M, T, B = V.masks, V.masktools, V.overlay; out = join(args[0], 'masks'); shutil.rmtree(out, ignore_errors=True); os.makedirs(out); bad = []; n = [0]
def ck(name, ok, info=''):
    n[0] += 1
    if not ok: bad.append(name); print('FAIL', name, info)
def timed(name, f):
    t = time.time(); r = f(); print('  %s %.0f ms' % (name, (time.time() - t) * 1000)); return r
def square(p, w, h, c=(255, 0, 0, 255)): q = np.zeros((h, w, 4), np.uint8); q[:] = c; V.core.write_png(p, [q], w, h); return p
R = square(join(out, 'red.png'), 256, 256); g = lambda: bpy.data.node_groups['LV Layers']
O.blank()
# the box: its corners must be where the decal's corners are on the car
for name, o, dr in (('door', (-5, .2, .1), (1, 0, 0)), ('other door', (5, -.9, .1), (-1, 0, 0)), ('bonnet', (-.4, 1.7, 5), (0, 0, -1)), ('roof', (.3, -.6, 5), (0, 0, -1)), ('tailgate', (.4, -8, .25), (0, 1, 0)), ('wing', (-5, 1.6, .15), (1, 0, 0))):
    O.add_png(filepath=R); d = L.active(); hit = k.ray(np.array(o, float), np.array(dr, float)); V.ops.put(d, k, hit[0], hit[1], 20.); b = timed('box ' + name, lambda: B.Box(k, d))
    ck('box middle ' + name, np.linalg.norm(b.c - hit[1]) < .002, b.c - hit[1]); m = d.matrix(); far = []
    for a, c in ((.8, .8), (-.8, .8), (.5, -.5), (-.6, 0)):
        uv = V.core.to_sheet(m, .5 + a / 2, .5 - c / 2); t = k.at((0, 0, 0, 0) + tuple(uv), 3, [int(k.panel[hit[0]])]); q = k.point(t, 3, uv)
        q3 = k.uv[3][t]; w3 = np.linalg.solve(np.stack([q3[1] - q3[0], q3[2] - q3[0]], 1), uv - q3[0])
        if w3.min() > -.01 and w3.sum() < 1.01: far.append(np.linalg.norm(b.drape([(a, c)])[0] - q))
    ck('box corners ' + name, far and max(far) < .05, far); mw = V.car.metres(k, b.t, 3, m); ck('box size ' + name, abs(2 * np.linalg.norm(b.x) / mw[0] - 1) < .12 and not b.mirrored, (2 * np.linalg.norm(b.x), mw)); ck('box square ' + name, abs(b.x @ b.y) / np.linalg.norm(b.x) / np.linalg.norm(b.y) < .1)
# sliding along the side does not wobble, and it turns with the sheet on the roof
d = L.decals[-1]; h = k.ray(np.array((-5, .5, .1)), np.array((1., 0, 0))); V.ops.put(d, k, h[0], h[1], 0.); r0 = d.rot; rots = []
for y in np.linspace(.5, -1.4, 40):
    h = k.ray(np.array((-5, y, .1)), np.array((1., 0, 0))); h and V.ops.slide(d, k, h[0], h[1], 0., False); rots.append(d.rot)
ck('no wobble', max(rots) - min(rots) < .01, (min(rots), max(rots))); h = k.ray(np.array((5, -.9, .1)), np.array((-1., 0, 0))); V.ops.slide(d, k, h[0], h[1], 0., False); V.ops.choose_panels(d, k, h[0], h[1]); m, t = V.ops.now_at(d, k); r = V.car.reading(k, t, 3, m); ck('upright on the other side', abs(r[0]) < 20 and not r[1], r)
timed('panels', lambda: V.ops.choose_panels(d, k, h[0], h[1]))
# masks: picking a piece
O.blank(); O.mask_add(); mk = L.active_mask(); pc = timed('pieces', k.pieces); timed('gaps', lambda: k.gaps(2048))
door = np.flatnonzero((k.panel == 24) & k.usable); mats = np.unique(k.mat[door]); small = min(mats, key=lambda x: k.area[door][k.mat[door] == x].sum()); trim = door[k.mat[door] == small]; t = trim[np.argmax(k.area[trim])]
a = np.zeros((2048, 2048), bool); P = T.piece(k, t, False); T.fill(a, k, P, True); w = T.twin_of(k, t, k.C[t]); ck('twin', w and k.panel[w[0]] == 32 and np.linalg.norm(w[1] * [-1, 1, 1] - k.C[t]) < .01); T.fill(a, k, T.piece(k, w[0], False), True); ck('piece is one part', set(k.panel[P]) == {24} and k.area[P].sum() < .1, k.area[P].sum()); ck('material everywhere', set(k.panel[T.piece(k, t, True)]) >= {24, 28, 32, 36, 71, 77})
def at(tri): uv = k.uv[3][tri].mean(0); return min(2047, int(uv[1] * 2048)), min(2047, int(uv[0] * 2048))
paint = door[k.mat[door] != small]; mid = np.average(k.C[paint], axis=0, weights=k.area[paint]); big = paint[np.argmin(np.linalg.norm(k.C[paint] - mid, axis=1) - k.area[paint])]; ck('trim masked', a[at(t)] and a[at(w[0])] and not a[at(big)])
timed('store', lambda: setattr(mk, 'bits', M.pack(M.grow(a, k)))); ck('text round trip', (M.unpack(mk.bits) >= a).all() and M.unpack(mk.bits).sum() < a.sum() * 1.3, (a.sum(), M.unpack(mk.bits).sum(), len(mk.bits)))
# on the car: nodes and per-decal choice
O.add_png(filepath=R); d = L.active(); d.name = 'side'; V.ops.put(d, k, big, k.C[big]); d.width = 34; O.panels(mode='AUTO'); cut = lambda d: tuple(g().nodes['Cut %d 0' % V.data._slot(d)].inputs[1].default_value); ck('decal is cut', cut(d) == (1, 0, 0)); O.mask_use(mode='TOGGLE'); ck('decal ignores it', cut(d) == (0, 0, 0) and d.masks_on() == []); O.mask_use(mode='ALL'); ck('every decal', cut(d) == (1, 0, 0)); O.duplicate(); O.mask_use(mode='ONLY'); ck('only this one', cut(L.decals[0]) == (1, 0, 0) and cut(L.decals[1]) == (0, 0, 0)); O.mask_use(mode='ALL'); O.delete()
im = bpy.data.images['LV Mask 0']; q = np.empty(2048 * 2048 * 4, np.float32); im.pixels.foreach_get(q); q = q.reshape(2048, 2048, 4)[::-1]; ck('mask picture', q[at(t)][0] == 1 and q[at(big)][0] == 0 and q[..., 1].max() == 0); mk.on = False; ck('mask off', cut(d) == (0, 0, 0)); mk.on = True; mk.invert = True; im.pixels.foreach_get(z := np.empty(2048 * 2048 * 4, np.float32)); ck('only inside', z.reshape(2048, 2048, 4)[::-1][at(big)][0] == 1); mk.invert = False
L.show_mask = True; ck('red view', tuple(g().nodes['Show 0'].inputs[1].default_value) == (1, 0, 0)); L.show_mask = False; ck('red view off', tuple(g().nodes['Show 0'].inputs[1].default_value) == (0, 0, 0))
# brush and shape
px = np.sqrt(2 * k.area[paint].sum() / k._uv_area(3)[paint].sum()) / 2048; a2 = np.zeros((2048, 2048), bool); timed('brush dab', lambda: T.dab(a2, k, k.C[big], k.N[big], .1, True)); mm = math.sqrt(a2.sum()) * px; ck('brush size', abs(mm / (math.sqrt(math.pi) * .1) - 1) < .15, mm)
from mathutils import Matrix, Vector
c0 = k.C[big]; eye = c0 + np.array([-4., 0, 0]); VM = Matrix(((0, -1, 0, 0), (0, 0, 1, 0), (-1, 0, 0, 0), (0, 0, 0, 1))) @ Matrix.Translation(Vector((-eye).tolist())); PM = Matrix(((2, 0, 0, 0), (0, 2, 0, 0), (0, 0, -1.002, -.02), (0, 0, -1, 0))) @ VM; a3 = np.zeros((2048, 2048), bool); poly = [(450, 450), (550, 450), (550, 550), (450, 550)]
for f in (False, True): timed('shape', lambda: T.shape(a3, k, poly, np.array(PM), 1000, 1000, eye, None, f, True))
w = T.twin_of(k, big, k.C[big]); ck('shape', a3[at(big)] and a3[at(w[0])] and abs(math.sqrt(a3.sum() / 2) * px - .4) < .06, (a3.sum(), math.sqrt(a3.sum() / 2) * px)); ck('shape only outside', not a3[at(t)] or np.linalg.norm(k.C[t] - c0) < .3)
O.mask_add(); L.active_mask().bits = M.pack(a3); ck('second mask', cut(d) == (1, 1, 0))
for i in range(3): O.mask_add()
ck('five masks, two pictures', 'Mask 1' in g().nodes and len(L.masks) == 5); [O.mask_delete() for _ in range(3)]; ck('back to one picture', 'Mask 1' not in g().nodes)
# the cut-out in the image must give the same sheet as the live mask
def sheet(job): return np.concatenate(list(V.core.paint(job, 2048, V.files.panel_maps(3)))).astype(float)
O.copy_side(readable=False); S = V.data.stack(s); bk = timed('bake', lambda: M.baked(s, S)); ck('left and right share one image', len(bk) == 2 and bk[0][0] == bk[1][0], {a: b[0] for a, b in bk.items()})
base = lambda d, p, h: dict(pixels=p, m=d.matrix(), tint=False, colours=None, opacity=1, panels=d.panel_list(), hide=h); live = sheet([base(d, V.nodes.pixels(d.image), M.hide(s, d)) for d in S]); cutp = sheet([base(d, M.cut_pixels(V.nodes.pixels(d.image), bk[i][1]), None) for i, d in enumerate(S)]); plain = sheet([base(d, V.nodes.pixels(d.image), None) for d in S]); e = np.abs(live[..., 3] - cutp[..., 3]) > 100; ck('mask hides something', (plain[..., 3] - live[..., 3] > 200).sum() > 20000, (plain[..., 3] - live[..., 3] > 200).sum()); ck('cut-out equals the mask', e.mean() < .001 and e.sum() < .03 * (plain[..., 3] > 0).sum(), (e.sum(), (plain[..., 3] > 0).sum())); print('  image grows to', bk[0][1].shape)
L.decals[0].free = str(L.masks[0].uid); bk = M.baked(s, S); ck('different cut-outs, two images', bk[0][0] != bk[1][0]); L.decals[0].free = ''
P, art, tell = V.build.plans(s); ck('build sees one image', len(art) == 1 and next(iter(art.values())).pixels[..., 3].min() == 0, list(art))
O.export(title='m', directory=out + os.sep); J = json.load(open(join(out, 'm_game', 'game_values.json'))); ck('export cuts the image', all(r['new_image'] and r['image_size'] == list(reversed(bk[0][1].shape)) for r in J['decals']), J['decals'][0]['image_size'])
# project, save, undo
keep = [(m.name, m.uid, m.bits) for m in L.masks]; L.decals[0].free = '1'; O.save(filepath=join(out, 'p.json')); L.masks.clear(); O.blank(); O.open(filepath=join(out, 'p.json')); ck('project keeps masks', [(m.name, m.uid, m.bits) for m in L.masks] == keep and L.decals[0].free == '1' and L.decals[1].free == '')
# faces picked in Edit Mode
ob = bpy.data.objects[k.names[k.obj[big]]]; bpy.context.view_layer.objects.active = ob; bpy.ops.object.select_all(action='DESELECT'); ob.select_set(True); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='DESELECT'); bpy.ops.object.mode_set(mode='OBJECT'); ob.data.polygons[int(k.poly[big])].select = True; bpy.ops.object.mode_set(mode='EDIT'); O.mask_add(); O.mask_faces(); bpy.ops.object.mode_set(mode='OBJECT'); a4 = M.unpack(L.active_mask().bits); ck('edit mode faces', a4[at(big)] and 0 < a4.sum() < 60000, a4.sum())
if '--render' in args or len(args) > 1:
    L.mask_index = 0; s.render.engine = 'CYCLES'; s.cycles.device = 'CPU'; s.cycles.samples = 24; s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = 1500, 640, 100; s.camera = bpy.data.objects['CAM Side left']; L.masks[1].on = L.masks[2].on = False
    for nm, f in (('cut', lambda: 0), ('red', lambda: setattr(L, 'show_mask', True))): f(); s.render.filepath = join(out, nm + '.png'); bpy.ops.render.render(write_still=True)
    L.show_mask = False; L.masks[1].on = L.masks[2].on = True
f = join(dirname(bpy.data.filepath), 'saved_test.blend'); want = [(m.name, m.bits) for m in L.masks]; bpy.ops.wm.save_as_mainfile(filepath=f, compress=True); bpy.ops.wm.open_mainfile(filepath=f); L = bpy.context.scene.livery; ck('masks after reopening', [(m.name, m.bits) for m in L.masks] == want)
print('MASKS', n[0], 'checks', 'OK' if not bad else 'BAD %s' % bad)
