"""Checks the game file code against a real game folder, read only.
blender -b --factory-startup --python-exit-code 3 -P tests/test_game.py -- <game folder> <livery_library> <work folder> [part]"""
import json, os, struct, sys, time, types
import numpy as np, bpy
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.dont_write_bytecode = True
from vice_vinyl import game as G
GAME, LIB, WORK = sys.argv[sys.argv.index('--') + 1:][:3]
part = (sys.argv[sys.argv.index('--') + 1:] + ['all'])[3] if len(sys.argv) - sys.argv.index('--') > 4 else 'all'
L = json.load(open(os.path.join(LIB, 'library.json'), encoding='utf-8'))
os.makedirs(WORK, exist_ok=True)
T = {}
for l in L['liveries']:
    for d in l['decals']:
        if d['sticker'] and d['sticker'].get('textureHash64'): T[int(d['sticker']['textureHash64'], 16)] = d['texture']

def png(path):
    im = bpy.data.images.load(path, check_existing=False); im.colorspace_settings.name = 'Non-Color'; im.alpha_mode = 'CHANNEL_PACKED'
    q = np.empty(im.size[0] * im.size[1] * 4, np.float32); im.pixels.foreach_get(q)
    q = np.rint(q.reshape(im.size[1], im.size[0], 4)[::-1] * 255).astype(np.uint8); bpy.data.images.remove(im); return q

def bc7_dds(blocks, w, h, name):
    """Blender's own decoder reads the blocks back, so this does not trust our encoder."""
    p = os.path.join(WORK, name + '.dds')
    head = struct.pack('<4s7I44x', b'DDS ', 124, 0x81007, h, w, len(blocks), 0, 0) + struct.pack('<II4s5I', 32, 4, b'DX10', 0, 0, 0, 0, 0) + struct.pack('<5I', 0x1000, 0, 0, 0, 0) + struct.pack('<5I', 98, 3, 0, 1, 0)
    open(p, 'wb').write(head + blocks); return png(p)

def stores():
    S = G.find_stores(GAME, set(T)); assert set(S) == set(T), 'missing %d' % len(set(T) - set(S)); return S

def t_places():
    t = time.time(); P = G.read_places(GAME); print('found the list in %.1f s, %d bytes, %d placements' % (time.time() - t, len(P.data), sum(map(len, P.records.values()))))
    assert P.edited({}) == bytes(P.data), 'an unedited copy must be identical'
    n = 0
    for l in L['liveries']:
        for d in l['decals']:
            if d['wrap']: continue
            at = P.records[int(d['feature']['preset'], 16), int(d['feature']['layout'], 16)]
            for a in at:
                r = P.get(a)
                for k, v in r.items():
                    w = d['layout'][k]; w = int(str(w).split('(')[0], 0) if isinstance(w, str) else w
                    assert v == w or isinstance(v, float) and abs(v - w) < 6e-3, (k, v, w)
                n += 1
    print('placements that match the library:', n)
    keys = list(P.records)[::97]; rng = np.random.default_rng(1); ch = {}
    for i, k in enumerate(keys):
        ch[k] = dict(UVSet=2 + i % 3, InternalLayer=i % 3, ScaleX=-float(np.float16(rng.uniform(1, 60))), ScaleY=4.5, TranslationX=-.25, TranslationY=.125, Rotation=float(i % 360), Indices=[int(x) for x in rng.integers(0, 109, i % 40)])
    new = P.edited(ch); Q = G.Places(new); same = 0
    assert Q.records.keys() == P.records.keys()
    for k in P.records:
        for a, b in zip(P.records[k], Q.records[k], strict=True):
            old = P.get(a); assert Q.get(b) == {**old, **ch.get(k, {})}, k; same += k not in ch
    print('changed', len(ch), 'left alone', same, 'file grew', len(new) - len(P.data))
    open(os.path.join(WORK, 'edited.bin'), 'wb').write(new); json.dump([[*k, v] for k, v in ch.items()], open(os.path.join(WORK, 'edited.json'), 'w'))
    try: G.Places(new[:5000] + b'\x01' + new[5001:]); raise SystemExit('damage was not noticed')
    except ValueError: pass
    print('PLACES OK')

def t_read():
    S, worst, levels_seen = stores(), 0, []
    for k, n in T.items():
        t = S[k][0].texture(k); assert t.usable, n
        m = t.layout(); raw = t.read(); assert len(raw) == m.size, (n, len(raw), m.size)
        q = bc7_dds(m.level(raw, 0).tobytes(), t.width, t.height, 'stock'); r = png(os.path.join(LIB, 'textures', n))
        worst = max(worst, int(np.abs(q.astype(int) - r).max()))
        levels = [m.level(raw, i) for i in range(t.mips)]; back = np.frombuffer(m.tiled(levels), np.uint8); used = np.zeros(m.size // 16, bool)
        for w in m.where: assert not used[w].any(), 'levels overlap'; used[w] = True
        assert (back.reshape(-1, 16)[used] == np.frombuffer(raw, np.uint8).reshape(-1, 16)[used]).all()
        rest = np.frombuffer(raw, np.uint8).reshape(-1, 16)[~used]; assert rest.any(1).sum() <= 2, (n, 'unmapped data')      # some keep the unused 2 px and 1 px levels
        # every smaller level must be the same picture
        f = r.astype(float) / 255; f[..., :3] *= f[..., 3:]
        for i in range(1, t.mips):
            w, h = t.width >> i, t.height >> i
            if min(w, h) < 4: break
            f = f.reshape(h, 2, w, 2, 4).mean((1, 3)); a = bc7_dds(m.level(raw, i).tobytes(), w, h, 'small').astype(float) / 255; a[..., :3] *= a[..., 3:]
            e = float(np.abs(a - f).mean()) * 255; c = float(np.corrcoef(a.ravel(), f.ravel())[0, 1]); levels_seen.append((round(c, 3), n, w, h, round(e, 1))); assert c > .8, levels_seen[-1]
    print('smaller levels checked:', len(levels_seen), 'least alike', sorted(levels_seen)[:6])
    print('stock textures read:', len(T), 'largest difference from the library:', worst); assert worst <= 1; print('READ OK')

def t_encode():
    S, out, t0 = stores(), [], time.time()
    for k, n in T.items():
        t = S[k][0].texture(k); r = png(os.path.join(LIB, 'textures', n)); data = t.encode(r); m = t.layout(); assert len(data) == m.size
        q = bc7_dds(m.level(data, 0).tobytes(), t.width, t.height, 'ours').astype(float); a = r[..., 3:] / 255.
        e = np.concatenate([(q[..., :3] - r[..., :3]) * a, q[..., 3:] - r[..., 3:]], -1); out.append((round(float(np.sqrt((e ** 2).mean())), 2), round(float((np.abs(e).max(-1) > 24).mean() * 100), 2), n))
    out.sort(reverse=True); print('worst rms / %% of pixels off by more than 24:', out[:6], 'median', out[len(out) // 2][:2], '%.0f s' % (time.time() - t0)); assert out[0][0] < 9; print('ENCODE OK')

def t_store():
    S = stores(); k = min(T, key=lambda k: S[k][0].texture(k).layout().size); s = S[k][0]; t = s.texture(k); big = max((x for x in T if S[x][0] is s), key=lambda x: s.texture(x).layout().size)
    rng = np.random.default_rng(2); px = rng.integers(0, 256, (64, 64, 4), np.uint8); ed = {x: s.texture(x).encode(px) for x in (k, big)}
    p = os.path.join(WORK, 'rebuilt.ttpf'); t0 = time.time(); s.write(p, ed); print('rebuilt %s in %.0f s, %d -> %d bytes' % (os.path.basename(s.path), time.time() - t0, os.path.getsize(s.path), os.path.getsize(p)))
    r = G.Store(p); skip = {c for x in ed for c in s.texture(x).chunks()}; n = 0
    with open(s.path, 'rb') as a, open(p, 'rb') as b:
        for c in range(1, len(s.words) - 1):
            if c in skip: continue
            w, v = s.words[c], r.words[c]; assert w >> 24 == v >> 24; ln = G._off(s.words[c + 1]) - G._off(w); assert ln == G._off(r.words[c + 1]) - G._off(v)
            a.seek(G._off(w)); b.seek(G._off(v)); assert a.read(ln) == b.read(ln), c; n += 1
    os.remove(p); print('other pieces unchanged:', n); print('STORE OK')

for n in ('places', 'read', 'encode', 'store'):
    if part in ('all', n): globals()['t_' + n]()
