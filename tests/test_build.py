"""Builds mod folders, then reads them back the way the game would and repaints the decal sheet from them.
args: output folder, game folder (read only), part. Needs a vehicle file with a livery_library beside it."""
from os.path import dirname, join, abspath; import sys; sys.path.insert(0, dirname(abspath(__file__)))
from common import *; import numpy as np, json, struct, shutil
s, L = start(); O = bpy.ops.lv; GAME, part = args[1], args[2]; out = join(args[0], 'build_' + part); os.makedirs(out, exist_ok=True); L.game = GAME; G, B, C = V.game, V.build, V.core; N = 2048
LIB = V.library.get(); maps = {u: V.files.panel_maps(u) for u in (2, 3, 4)}
def png_read(path):
    im = bpy.data.images.load(path, check_existing=False); im.colorspace_settings.name = 'Non-Color'; im.alpha_mode = 'CHANNEL_PACKED'
    q = np.empty(im.size[0] * im.size[1] * 4, np.float32); im.pixels.foreach_get(q); q = np.rint(q.reshape(im.size[1], im.size[0], 4)[::-1] * 255).astype(np.uint8); bpy.data.images.remove(im); return q
def decode(tex, raw):
    b = tex.layout().level(raw, 0).tobytes(); p = join(out, 'x.dds'); h = tex.height; w = tex.width
    open(p, 'wb').write(struct.pack('<4s7I44x', b'DDS ', 124, 0x81007, h, w, len(b), 0, 0) + struct.pack('<II4s5I', 32, 4, b'DX10', 0, 0, 0, 0, 0) + struct.pack('<10I', 0x1000, 0, 0, 0, 0, 98, 3, 0, 1, 0) + b); return png_read(p)
def files_in(f): return sorted(os.path.relpath(join(d, x), f).replace('\\', '/') for d, _, v in os.walk(f) for x in v)
def as_game(folder, n, u):
    """What livery n looks like with this mod folder: positions and images from the files, inks and layers from the game."""
    F = files_in(folder); P = G.Places(open(join(folder, next(x for x in F if x.endswith('.zmt'))), 'rb').read()); new = {}
    for x in F:
        if x.endswith('.dgtex'):
            r = open(join(folder, x), 'rb').read(); m, ver, act, al, key, rec, size, pc = struct.unpack_from('<4sIIIQ16sII', r); ps = struct.unpack_from('<%dI' % pc, r, 48); pl, = struct.unpack_from('<H', r, 176); rel = r[178:178 + pl].decode()
            assert (m, ver, act) == (b'DGTX', 2, 1) and sum(ps) == size == len(r) - 512 and all(q % 4096 == 0 for q in ps) and x.endswith('%016x.dgtex' % key)
            st = G.Store(join(GAME, *rel.split('\\'))); t = st.texture(key); assert al == t.tile and rec[:8] == t.record[:8] and rec[12:] == t.record[12:]; new[key] = decode(t, r[512:])
        if x.endswith('.ttpf'):
            st = G.Store(join(folder, x)); new.update({k: decode(st.texture(k), st.texture(k).read()) for k in st.keys if k in KEYS})
    rows = []
    for i, d in enumerate(V.library.livery(n)['decals']):
        if d['wrap']: continue
        r = P.get(P.records[int(d['feature']['preset'], 16), int(d['feature']['layout'], 16)][0]); st = d['sticker']; key = int(st['textureHash64'], 16)
        if r['UVSet'] != u: continue
        px = new.get(key); px = png_read(V.library.texture_path(d['texture'])) if px is None else px
        rows.append((r['InternalLayer'], V.files.num(st['layer']), i, dict(pixels=px, m=C.matrix(*(r[k] for k in G.HALF)), tint=st['useTripleTint'], colours=[C.unpack_colour(V.files.num(st[k]))[:3] for k, _ in V.files.INKS], opacity=1, panels=r['Indices'])))
    rows.sort(key=lambda x: x[:3]); return np.concatenate(list(C.paint([x[3] for x in rows], N, maps[u])))
def ours(u):
    j = []
    for d in V.data.stack(s):
        if d.visible and d.opacity > 0 and d.uvset == u:
            j.append(dict(pixels=V.nodes.pixels(d.image), m=d.matrix(), tint=d.tint, colours=[tuple(d.col_r), tuple(d.col_g), tuple(d.col_b)], opacity=d.opacity, panels=[p for p in maps[3] if p < 128 and p not in C.GLASS] if d.all_body else d.panel_list(), hide=V.masks.hide(s, d)))
    return np.concatenate(list(C.paint(j, N, maps[u])))
KEYS = {int(x['sticker']['textureHash64'], 16) for l in LIB['liveries'] for x in l['decals'] if x['sticker'] and x['sticker'].get('textureHash64')}
def same(name, folder, n, most):
    for u in (3, 2, 4):
        a, b = ours(u).astype(float), as_game(folder, n, u).astype(float); on = (a[..., 3] > 0) | (b[..., 3] > 0)
        a[..., :3] *= a[..., 3:] / 255; b[..., :3] *= b[..., 3:] / 255; e = np.abs(a - b).max(-1)
        if on.any(): print(name, 'map %d' % u, 'covered %d' % on.sum(), 'mean difference %.2f' % e[on].mean(), 'off by more than 40: %.2f%%' % ((e[on] > 40).mean() * 100)); assert (e[on] > 40).mean() < most, name
        if u == 3 and part != 'store':
            c = np.concatenate([a, b], 1)[::2, ::2]; c[..., 3] = 255; C.write_png(join(out, name + '.png'), [c.astype(np.uint8)], c.shape[1], c.shape[0])
def build(title, n=None, **k):
    f = join(out, title + '_mod'); shutil.rmtree(f, ignore_errors=True); P, art, tell = B.plans(s); n = n or B.suggest(P); print(title, '-> livery', n, P[n].title, P[n].why or 'fits', '|', tell + P[n].tell); type_ = k.pop('route', 'VISE')
    assert O.build(title=title, directory=out, livery=str(n), route=type_, **k) == {'FINISHED'}; print('  ', len(files_in(f)), 'files', sum(os.path.getsize(join(f, x)) for x in files_in(f)) // 1024, 'KB'); return f, n
def own(w, h, fn, name):
    y, x = np.mgrid[0:h, 0:w]; q = np.zeros((h, w, 4), np.uint8); fn(q, x, y); p = join(out, name + '.png'); C.write_png(p, [q], w, h); return p
def ring(q, x, y): r = np.hypot(x - 256, y - 256); q[r < 250] = (20, 60, 160, 255); q[r < 215] = (240, 200, 60, 255); q[(r < 180) & (np.abs(x - 256) < 60)] = (200, 30, 30, 255)
if part == 'game':                    # the game's own decals, moved to another livery
    O.start(n=16); f, n = build('city'); same('city', f, n, .02)
    O.start(n=2); f, n = build('ltf', 2); same('ltf', f, 2, .005)
if part == 'own':
    O.blank(); A = own(512, 512, ring, 'ring'); W = own(1024, 128, lambda q, x, y: q.__setitem__(slice(None), np.stack([x // 4, y, 0 * x + 90, 0 * x + 255], -1)), 'fade')
    O.add_png(filepath=A); O.copy_side(); O.add_png(filepath=W); d = L.active(); d.ty += .05; d.rot += 10; d.opacity = .6; O.copy_side(); O.add_png(filepath=A); L.active().width = .3
    f, n = build('mine'); same('mine', f, n, .03); one = join(f, 'mods', 'platform', 'data', 'sticker_layout_presets.zmt')
    O.blank(); O.add_png(filepath=W); f2, m = build('second', next(p.n for p in B.plans(s)[0].values() if not p.why and p.n != n and not p.away), base=one); same('second', f2, m, .03); a, b = G.Places(open(one, 'rb').read()), G.Places(open(join(f2, 'mods', 'platform', 'data', 'sticker_layout_presets.zmt'), 'rb').read())
    for q in B.slots(n): assert a.get(a.records[q.place][0]) == b.get(b.records[q.place][0]), 'the first livery was lost'
    O.blank(); [O.add_png(filepath=A) for _ in range(20)]; P, _, _ = B.plans(s); assert all(p.why for p in P.values()) and B.suggest(P) is None; print('20 decals:', P[2].why)
    try: B.write(P[2], {}, GAME, out, 'x', 'VISE'); raise SystemExit('should refuse')
    except ValueError: pass
    O.blank(); O.add_png(filepath=A); P, art, _ = B.plans(s)
    try: B.write(P[2], art, GAME, join(GAME, 'x'), 'x', 'VISE'); raise SystemExit('should refuse the game folder')
    except ValueError as x: print('refused:', x)
if part == 'mask':                    # a mask over the plastic trim and one over a round spot, on both sides
    k = V.car.get(); T, M = V.masktools, V.masks; a = np.zeros((M.SIZE,) * 2, bool); g = np.flatnonzero(np.isin(k.panel, (24, 32)) & k.usable); m = min(np.unique(k.mat[g]), key=lambda x: k.area[g][k.mat[g] == x].sum()); T.fill(a, k, np.flatnonzero(k.usable & (k.mat == m)), True)
    O.blank(); O.add_png(filepath=own(512, 512, lambda q, x, y: q.__setitem__(slice(None), np.stack([x // 2, y // 2, 0 * x + 90, 0 * x + 255], -1)), 'plate')); d = L.active(); d.width *= 2.2; O.panels(mode='AUTO'); q, t = V.ops.now_at(d, k); p = k.point(t, 3, q[4:6]); [T.dab(a, k, p * f, k.N[t] * f, .15, True) for f in (np.ones(3), T.FLIP)]; O.mask_add(); L.active_mask().bits = M.pack(M.grow(a, k)); O.copy_side(readable=False)
    x = ours(3); f, n = build('mask'); same('mask', f, n, .03); assert len([y for y in files_in(f) if y.endswith('.dgtex')]) == 1, 'both sides should share one image'; L.active_mask().on = False; y = ours(3); print('masked away: %d of %d pixels' % ((y[..., 3] > x[..., 3]).sum(), (y[..., 3] > 0).sum())); assert (y[..., 3] > x[..., 3]).sum() > 20000
if part == 'wrap':
    O.blank(); W = own(2048, 2048, lambda q, x, y: q.__setitem__(slice(None), np.stack([x // 8, y // 8, ((x // 128 + y // 128) % 2) * 200, 0 * x + 255], -1)), 'body'); O.add_wrap(filepath=W); A = own(512, 512, ring, 'ring'); O.add_png(filepath=A); f, n = build('wrap'); same('wrap', f, n, .08)      # a wrap gets few pixels, so its edges are soft
if part == 'store':
    O.blank(); O.add_png(filepath=own(512, 512, ring, 'ring')); f, n = build('store', 2, route='VICERPF'); same('store', f, n, .03); [print('  ', x) for x in files_in(f)]
    for x in files_in(f):
        if x.endswith('.ttpf'): os.remove(join(f, x))
if part == 'copy':                    # the texture files for VISE, with small stand-ins for the game and the launcher
    def put(p, b): os.makedirs(dirname(p), exist_ok=True); open(p, 'wb').write(b)
    def refuse(text, *a):
        try: B.copy_stores(*a)
        except ValueError as x: assert text in str(x), x; print('refused:', x); return
        raise SystemExit('should refuse: ' + text)
    t = join(out, 'copy'); shutil.rmtree(t, ignore_errors=True); g, l = join(t, 'thegame'), join(t, 'launchers', 'VODKA'); r1, r2 = 'data/ttdb/vehicles/a.ttpf', 'data/ttdb/vehicles/b.ttpf'
    put(join(g, 'data.rpf'), b'x'); put(join(g, r1), b'one' * 999999); put(join(g, r2), b'two' * 9); refuse('launcher folder', l, g, {r1}); put(join(l, 'plugins', 'vise-textures.asi'), b'x')
    assert B.missing_stores(l, g, {r1})[1] == [(r1, 2999997, False)]; done = B.copy_stores(l, g, {r1}); assert len(done) == 1 and open(join(l, r1), 'rb').read() == b'one' * 999999 and B.copy_stores(l, g, {r1}) == []
    put(join(l, r2), b'old' * 9); refuse('not the same', l, g, {r1, r2}); assert open(join(l, r2), 'rb').read() == b'old' * 9; refuse('Not a texture file', l, g, {'data/ttdb/../../x.ttpf'}); refuse('has no', l, g, {'data/ttdb/no.ttpf'})
    l2 = join(t, 'side', 'VODKA'); put(join(l2, 'plugins', 'vise-textures.asi'), b'x'); put(join(t, 'side', 'game', r1), b'one' * 999999); assert B.vise_root(l2).endswith('game') and B.copy_stores(l2, g, {r1}) == []
    put(join(g, 'plugins', 'vise-textures.asi'), b'x'); assert B.copy_stores(g, g, {r1}) == []           # launcher inside the game folder: nothing to do
    O.start(n=15); f, n = build('coast', 15); assert not [x for x in files_in(f) if x.endswith('.ymt')]; need = set(L.stores.split()); print(need); shutil.copytree(join(f, 'mods'), join(l, 'mods')); assert need and B.installed_stores(l) == need
    txt = open(join(f, 'READ ME.txt'), encoding='utf-8').read(); assert all(x.replace('/', chr(92)) in txt for x in need); print(txt[:1900])
    try: O.launcher_folder(directory=t); raise SystemExit('should refuse')
    except RuntimeError as x: print('refused:', str(x).strip())
    assert O.launcher_folder(directory=l) == {'FINISHED'} and L.launcher == os.path.normpath(l); shutil.rmtree(t)
print('BUILD OK', part)
