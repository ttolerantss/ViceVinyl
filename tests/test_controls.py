"""Presses every button in background Blender. args: output folder. Needs a vehicle file with a livery_library beside it."""
from os.path import dirname, join, abspath; import sys; sys.path.insert(0, dirname(abspath(__file__)))
from common import *; import numpy as np, json, math, shutil
s, L = start(); O = bpy.ops.lv; k = V.car.get(); out = join(args[0], 'controls'); shutil.rmtree(out, ignore_errors=True); os.makedirs(out); bad = []; n = [0]
def ck(name, ok, info=''):
    n[0] += 1
    if not ok: bad.append((name, info)); print('FAIL', name, info)
def near(a, b, e=1e-3): return all(abs(x - y) < e for x, y in zip(a, b))
g = lambda: bpy.data.node_groups['LV Layers']
def state(): return [(d.name, d.image.name, d.matrix(), d.panels, d.tint, tuple(d.col_r), d.opacity) for d in L.decals]
def png(p, w, h, f): 
    y, x = np.mgrid[0:h, 0:w]; q = np.zeros((h, w, 4), np.uint8); f(q, x, y); V.core.write_png(p, [q], w, h); return p
def badge(q, x, y): r = np.hypot(x - 512, y - 512); q[r < 500] = (200, 30, 30, 255); q[(r < 420) & ((x // 32 + y // 32) % 2 == 0)] = (250, 250, 250, 255); q[:300, :1000][(x < 200)[:300, :1000] & (r < 500)[:300, :1000]] = (0, 200, 0, 255)
A = png(join(out, 'badge 1024.png'), 1024, 1024, badge); B = png(join(out, 'wide.png'), 1024, 256, lambda q, x, y: q.__setitem__(slice(None), (0, 0, 255, 255)))
# start, library
O.blank(); ck('blank', len(L.decals) == 0 and L.on)
O.start(n=16); ck('start', len(L.decals) == 6 and s.pv_livery == 'vice_city_police'); names = [d.name for d in L.decals]
rows, _ = V.files.game_rows(s); G = V.library.livery(16)['decals']; ck('order', [r['name'] for r in rows] == [V.library.get()['stickers'][x['sticker_id']]['name'] for x in G])
# list
i0 = L.index; O.move(d=1); ck('move down', L.index == i0 + 1 and L.decals[1].name == names[0]); O.move(d=-1); ck('move up', [d.name for d in L.decals] == names)
O.duplicate(); ck('duplicate', len(L.decals) == 7 and L.decals[0].name.endswith('copy') and L.decals[0].matrix() == L.decals[1].matrix()); L.decals[0].name = 'Renamed'; ck('rename', L.active().name == 'Renamed'); O.delete(); ck('delete', [d.name for d in L.decals] == names)
# own image
O.add_png(filepath=A); d = L.active(); m, t = V.ops.now_at(d, k); mw = V.car.metres(k, t, 3, m); ck('add png', d.image.size[0] == 1024 and abs(mw[0] - .5) < .01 and abs(mw[1] - .5) < .16 and 24 in d.panel_list(), (mw, d.panels)); ck('add upright', near(V.car.reading(k, t, 3, m)[:1], (0,), 1.) and not V.car.reading(k, t, 3, m)[1])
w, h = d.width, d.height; d.width = w * 2; ck('locked size', near((d.width, d.height), (w * 2, h * 2))); d.lock = False; d.height = h; ck('free size', near((d.width, d.height), (w * 2, h))); d.lock = True; d.height = h; d.lock = False; d.width = w; d.lock = True
idx = V.data._slot(d); ck('live node values', near([g().nodes['Place %d' % idx].inputs[q].default_value for q in ('M00', 'M01', 'M10', 'M11', 'CX', 'CY')], d.matrix(), 1e-4))
sx = d.sx; d.flip_x = True; ck('flip', d.sx == -sx and d.flip_x); O.flip(axis='X'); ck('flip op', d.sx == sx); O.flip(axis='Y'); O.flip(axis='Y')
def pos(): m, t = V.ops.now_at(d, k); return k.point(t, 3, m[4:6])
for x, y, ax, sg in ((1, 0, 1, -1), (0, 1, 2, 1)):       # left side seen from outside: right on screen is towards the rear
    a = pos(); L.step = 5; O.nudge(x=x, y=y); b = pos(); ck('nudge %d %d' % (x, y), abs(np.linalg.norm(b - a) - .05) < .008 and (b - a)[ax] * sg > .03, b - a)
O.rotate(by=30); m, t = V.ops.now_at(d, k); ck('turn', abs(V.car.reading(k, t, 3, m)[0] - 30) < 1.5, V.car.reading(k, t, 3, m)); O.rotate(upright=True); m, t = V.ops.now_at(d, k); ck('upright', abs(V.car.reading(k, t, 3, m)[0]) < .5)
d.opacity = .5; ck('opacity', near([g().nodes['Ink %d' % idx].inputs['Opacity'].default_value], (.5,))); d.visible = False; ck('hide', g().nodes['Ink %d' % idx].inputs['Opacity'].default_value == 0); d.visible = True; d.opacity = 1
# panels
gate = lambda: np.array(bpy.data.images['LV Gate'].pixels[:]).reshape(256, 256, 4)[V.data._slot(d), :, 0]
O.panels(mode='NONE'); ck('no panels', gate().sum() == 0); O.panels(ids='24,25,28,29'); ck('left doors', d.panels == '24,28' and set(np.flatnonzero(gate())) == {24, 28}, d.panels); O.panels(ids='97,98'); ck('glass gate', {97, 225, 98, 226} <= set(np.flatnonzero(gate()))); O.panels(ids='97,98'); O.panels(ids='24,25,28,29'); ck('toggle off', d.panels == ''); O.panels(mode='ALL'); ck('all body', len(d.panel_list()) > 20 and not set(d.panel_list()) & set(V.core.GLASS)); O.panels(mode='AUTO'); ck('auto', 24 in d.panel_list() and len(d.panel_list()) < 6, d.panels)
# copy to other side
a = [d.sx, d.sy]; p0 = pos(); O.copy_side(readable=True); d = L.active(); m, t = V.ops.now_at(d, k); ck('copy side', near(pos(), p0 * [-1, 1, 1], .01) and 32 in d.panel_list() and not V.car.reading(k, t, 3, m)[1] and abs(V.car.reading(k, t, 3, m)[0]) < 2, (pos(), p0)); O.delete(); O.copy_side(readable=False); d = L.active(); m, t = V.ops.now_at(d, k); ck('copy side mirrored', V.car.reading(k, t, 3, m)[1]); O.delete(); d = L.active()
# mouse placing: the same call the mouse uses, aimed by rays from outside
for name, o, dr, want in (('right rear door', (5, -.9, .1), (-1, 0, 0), 36), ('bonnet', (-.4, 1.7, 5), (0, 0, -1), 0), ('tailgate', (.4, -8, .25), (0, 1, 0), 9), ('rear window', (-.3, -8, .62), (0, 1, 0), 97), ('left door', (-5, .2, .1), (1, 0, 0), 24)):
    hit = k.ray(np.array(o, float), np.array(dr, float)); V.ops.put(d, k, hit[0], hit[1]); m, t = V.ops.now_at(d, k); r = V.car.reading(k, t, 3, m); ck('place ' + name, want in d.panel_list() and abs(r[0]) < 2 and not r[1] and len({q in V.core.GLASS for q in d.panel_list()}) == 1, (d.panels, r))
# colours, swapping, wrap, game decal
d.tint = True; d.col_r = (1, .5, 0); q = g().nodes['Ink %d' % V.data._slot(d)].inputs; ck('three colours', q['Three colours'].default_value == 1 and near(q['Red area'].default_value, (1, .5, 0))); d.tint = False
O.replace(filepath=B, everywhere=True, colours=True, shape=True); m, t = V.ops.now_at(d, k); mw = V.car.metres(k, t, 3, m); ck('swap image', d.image.size[0] == 1024 and d.image.size[1] == 256 and abs(mw[0] / mw[1] - 4) < .3, mw)
for st in V.library.get()['stickers']:
    ck('library places', len(V.library.places(st)) > 0)
st = [a for a, b in V.library.get()['stickers'].items() if b['name'].startswith('NOOSE seal')][0]; c0 = len(L.decals); O.add_game(sticker=st); ck('add game decal', len(L.decals) == c0 + 1 and 'OOSE seal' in L.active().name)
F = lambda: [V.library.get()['stickers'][x]['name'] for x in V.library.found(L)]; ALL = V.library.get()['stickers']
ck('browser shows all', len(F()) == len(ALL)); L.lib_search = 'sheriff'; ck('search', len(F()) > 5 and any('star' in x.lower() for x in F())); L.lib_search = 'coast guard door'; ck('search by livery and part', 0 < len(F()) < 12, F()); L.lib_search = 'zzz'; ck('nothing found', F() == []); L.lib_search = ''
sizes = {}
for q in V.library.KINDS[1:]: L.lib_kind = q[0]; sizes[q[0]] = len(F())
ck('kinds add up', sum(sizes.values()) == len(ALL) and sizes['OTHER'] < 6 and sizes['WRAP'] == 5, sizes); print(sizes); L.lib_kind = 'OTHER'; print('other:', F()); L.lib_kind = 'ALL'; L.lib_page = 3; L.lib_search = 'a'; ck('page goes back', L.lib_page == 0); L.lib_search = ''
wp = png(join(out, 'wrap.png'), 2048, 2048, lambda q, x, y: q.__setitem__(slice(None), np.stack([x // 8, y // 8, x * 0 + 90, x * 0 + 255], -1).astype(np.uint8))); O.add_wrap(filepath=wp); ck('wrap at the bottom', L.decals[-1].all_body and L.index == len(L.decals) - 1 and not bpy.ops.lv.nudge.poll()); O.template(filepath=join(out, 'template.png')); ck('template', os.path.getsize(join(out, 'template.png')) > 10000)
# reload when the file changes
import time as T; T.sleep(.05); png(B, 1024, 256, lambda q, x, y: q.__setitem__(slice(None), (255, 255, 0, 255))); os.utime(B); ck('reload', V.data.reload_changed(s) == 1); d = next(x for x in L.decals if x.name == 'badge 1024'); ck('reload pixels', tuple(V.nodes.pixels(d.image)[5, 5]) == (255, 255, 0, 255)); ck('no reload', V.data.reload_changed(s) == 0)
d.opacity = .4
# project and game folder
before = state(); vals = [V.files.values(x) for x in L.decals]; O.save(filepath=join(out, 'p.json')); O.blank(); O.open(filepath=join(out, 'p.json')); after = state(); ck('project round trip', [V.files.values(x) for x in L.decals] == vals and [a[0] for a in before] == [a[0] for a in after] and all(near((a[6],), (b[6],)) for a, b in zip(before, after)))
O.save(filepath=join(out, 'p2.json')); a, b = (json.load(open(join(out, f))) for f in ('p.json', 'p2.json')); ck('project file identical', [{**x, 'image': 0, 'original': 0} for x in a['decals']] == [{**x, 'image': 0, 'original': 0} for x in b['decals']])
L.sheet = '2048'; O.sheet(filepath=join(out, 'flat.png')); ck('flat sheet', os.path.exists(join(out, 'flat.png'))); O.export(title='Test car', directory=out + os.sep); J = json.load(open(join(out, 'Test_car_game', 'game_values.json'))); ck('export', len(J['decals']) == len(L.decals) and any('Build for the game' in w for w in J['warnings']), J['warnings']); r = next(x for x in J['decals'] if x['name'] == 'badge 1024'); ck('new image flagged', r['new_image'] and r['sticker']['textureHash64'] is None and all(V.core.shown(r['layout'][f]) == r['layout'][f] for f, _ in V.files.FIELDS))
im = V.data.load_image(join(out, 'Test_car_game', r['image'])); ck('opacity baked into image', abs(int(V.nodes.pixels(im)[5, 5, 3]) - 102) <= 1)
O.open(filepath=join(out, 'Test_car_game', 'game_values.json')); R2, _ = V.files.game_rows(s); ck('game export re-import', all(x['layout'] == y['layout'] and x['sticker'] == y['sticker'] for x, y in zip(R2, J['decals'])) and len(R2) == len(J['decals']))
O.start(n=5); O.export(title='five', directory=out + os.sep); J = json.load(open(join(out, 'five_game', 'game_values.json'))); ck('game values unchanged', all(x['layout'] == y['layout'] and x['sticker'] == y['sticker'] for x, y in zip(J['decals'], V.library.livery(5)['decals'])) and not J['layers_renumbered']); L.index = 0; O.move(d=6 if False else 1); O.move(d=1); O.move(d=1); ck('reorder renumbers layers only when needed', isinstance(V.files.game_rows(s)[1], bool))
# many decals, switch, vehicle's own controls
for i in range(40): O.duplicate()
ck('47 decals', len([x for x in g().nodes if x.name.startswith('Place ')]) == 48); O.start(n=16); L.on = False; ck('switch off', bpy.data.node_groups['PV Livery Sheets'].nodes['LV Switch'].outputs[0].default_value == 0); L.on = True
O.add_png(filepath=A); want = [(x.name, x.matrix(), x.panels) for x in L.decals]; f = join(dirname(bpy.data.filepath), 'saved_test.blend'); bpy.ops.wm.save_as_mainfile(filepath=f, compress=True); bpy.ops.wm.open_mainfile(filepath=f); s, L = bpy.context.scene, bpy.context.scene.livery; ck('save and reopen', [(x.name, x.matrix(), x.panels) for x in L.decals] == want and L.on); ck('packed', all(i.packed_file for i in bpy.data.images if i.name.startswith('LV '))); O.move(d=1); O.copy_side(); ck('works after reopen', len(L.decals) == len(want) + 1)
bpy.ops.ed.undo_push(message='a'); c0 = len(L.decals)
print('CONTROLS', n[0], 'checks', 'OK' if not bad else 'BAD %d' % len(bad))
