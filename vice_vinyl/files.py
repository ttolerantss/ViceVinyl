"""Projects, the flat sheet, and the folder that gets a livery ready for the game."""
import json
import os
import re
import shutil
import bpy
import numpy as np
from . import car, core, data, library, masks, nodes

ASPECT = {1: 0, 2: 1, 4: 2, 8: 3}
LAYOUT = {'Location': '0xb10dceb2', 'UVSet': 3, 'AspectRatio': 0, 'SizeCategory': 1, 'InternalLayer': 0}
STICKER = {'__type': 'CVehicleStickerData', 'materialTextureHash64': '0xffad4fa9e155c431', 'normalTextureHash64': '0x00000000', 'minRandomScale': 1.0, 'randomRotation': 0.0, 'glassAlpha': 1.0, 'layer': 1, 'useBaseTexture': True, 'useMaterialTexture': True, 'useNormalTexture': False, 'emissiveRed': 0.0, 'emissiveGreen': 0.0, 'emissiveBlue': 0.0}
FIELDS = (('ScaleX', 'sx'), ('ScaleY', 'sy'), ('TranslationX', 'tx'), ('TranslationY', 'ty'), ('Rotation', 'rot'))
INKS = (('colorRed', 'col_r'), ('colorGreen', 'col_g'), ('colorBlue', 'col_b'))
RETRO = (('retroRed', 'retro_r'), ('retroGreen', 'retro_g'), ('retroBlue', 'retro_b'))


def num(x):
    """Decoded records write some numbers as '0x00000003(0)'."""
    return x if isinstance(x, (int, float)) else int(str(x).split('(')[0], 0)


def safe(s):
    return re.sub(r'[^A-Za-z0-9_-]+', '_', s).strip('_')[:60] or 'decal'


# ---- one decal <-> the game's fields
def values(d):
    """Layout and sticker records with the decal's current values. Untouched fields keep the game's own."""
    r = json.loads(d.record) if d.record else {}
    if r.get('wrap'):
        return dict(wrap=True, feature=r.get('feature'), wrap_record=r.get('wrap_record'), layout=None, sticker=None)
    la, st = dict(LAYOUT), dict(STICKER)
    la.update(r.get('layout') or {})
    st.update(r.get('sticker') or {})
    if not r.get('layout') and d.image:
        q = max(d.image.size[0] / max(d.image.size[1], 1), 1)
        la['AspectRatio'] = ASPECT[min(ASPECT, key=lambda k: abs(np.log(k / q)))]
    la['UVSet'] = d.uvset
    for k, a in FIELDS:
        la[k] = core.shown(getattr(d, a))
    la['Indices'] = d.panel_list()
    st['useTripleTint'] = d.tint
    for k, a in INKS:
        old = int(num(st.get(k, 0xff000000))) & 0xffffffff
        new = core.pack_colour(getattr(d, a), old >> 24)
        st[k] = new if new == old or k in (r.get('sticker') or {}) and (new ^ old) & 0xffffff == 0 else core.pack_colour(getattr(d, a))
    for k, a in RETRO:
        st[k] = round(getattr(d, a), 5)
    tex = d.image.get('lv_hash') if d.image else None
    st['textureHash64'] = tex or None
    return dict(wrap=False, feature=r.get('feature'), wrap_record=None, layout=la, sticker=st)


def apply_values(d, r):
    """Fill a decal from records (library, project or game export)."""
    with data.hold():
        d.record = json.dumps({k: r.get(k) for k in ('wrap', 'feature', 'wrap_record', 'layout', 'sticker')})
        if r.get('wrap'):
            d.sx = d.sy = 1
            d.tx = d.ty = d.rot = 0
            d.all_body, d.uvset, d.tint = True, 3, False
            return
        la, st = r['layout'], r['sticker']
        for k, a in FIELDS:
            setattr(d, a, la[k])
        d.uvset = la['UVSet']
        d.set_panels(la['Indices'])
        d.tint = bool(st['useTripleTint'])
        for k, a in INKS:
            setattr(d, a, core.unpack_colour(num(st.get(k, 0)))[:3])
        for k, a in RETRO:
            setattr(d, a, st.get(k, 0))


def game_image(r):
    """Library record -> image, tagged with the game's texture name."""
    im = data.load_image(library.texture_path(r['texture']), r['texture'])
    if r.get('sticker'):
        im['lv_hash'] = r['sticker']['textureHash64']
    return im


def add_game(scene, r, name=None, at=None):
    im = game_image(r)
    d = scene.livery.add(at)
    with data.hold():
        apply_values(d, r)
        d.image = im
        lib = library.get()
        d.name = name or lib['stickers'][r['sticker_id']]['name']
    return d


# ---- project files
def save_project(scene, path):
    base, folder = os.path.splitext(path)[0], os.path.splitext(os.path.basename(path))[0] + '_images'
    root = os.path.join(os.path.dirname(path), folder)
    os.makedirs(root, exist_ok=True)
    names, used, out = {}, set(), []
    cuts = []
    for m in scene.livery.masks:
        n = 'mask_%d.png' % m.uid
        used.add(n[:-4])
        q = np.repeat(masks.area(m)[..., None], 4, 2).astype(np.uint8) * 255
        q[..., 3] = 255
        core.write_png(os.path.join(root, n), [q], masks.SIZE, masks.SIZE)
        cuts.append(dict(name=m.name, number=m.uid, image=folder + '/' + n, on=m.on, invert=m.invert, own=m.own))
    for d in scene.livery.decals:
        if not d.image:
            continue
        if d.image.name not in names:
            n = safe(re.sub(r'\.\w{3,4}(\.\d+)?$', '', d.image.name.removeprefix('LV ')))
            k = n
            i = 2
            while k.lower() in used:
                k, i = '%s_%d' % (n, i), i + 1
            used.add(k.lower())
            q = nodes.pixels(d.image)
            core.write_png(os.path.join(root, k + '.png'), [q], q.shape[1], q.shape[0])
            names[d.image.name] = folder + '/' + k + '.png'
        out.append(dict(name=d.name, image=names[d.image.name], original=d.image.get('lv_path'), library=d.image.get('lv_texture'), texture=d.image.get('lv_hash'), visible=d.visible, opacity=round(d.opacity, 4), lock=d.lock, area=d.area, ignores_masks=[int(x) for x in d.free.split(',') if x], **values(d)))
    lib = library.get()
    s = dict(format='vicevinyl-project', version=1, vehicle=(lib or {}).get('vehicle') or bpy.path.display_name_from_filepath(bpy.data.filepath), note='Decals are listed top layer first.', base_livery=getattr(scene, 'pv_livery', None), paint=getattr(scene, 'pv_paint', None), paint_colour=list(getattr(scene, 'pv_paint_color', ())), masks=cuts, decals=out)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(s, f, indent=1)
    scene.livery.project = path
    return len(out)


def _read_mask(p):
    im = bpy.data.images.load(p, check_existing=False)
    im.colorspace_settings.name = 'Non-Color'
    q = nodes.pixels(im)
    bpy.data.images.remove(im)
    if q is None:
        return ''
    i = np.arange(masks.SIZE)
    return masks.pack(q[i * q.shape[0] // masks.SIZE][:, i * q.shape[1] // masks.SIZE, 0] > 127)


def _fill(scene, path, rows, cuts=None):
    """Replace the list. rows top layer first; image paths relative to the file."""
    L, here, lost = scene.livery, os.path.dirname(path), []
    ims = []
    for r in rows:
        p = os.path.normpath(os.path.join(here, r['image'] or ''))
        if not p.startswith(os.path.normpath(here)) or not os.path.isfile(p):
            lost.append(r['name'])
            ims.append(None)
            continue
        im = data.load_image(p, r.get('library'))
        if r.get('texture'):
            im['lv_hash'] = r['texture']
        ims.append(im)
    bits = []
    for r in cuts or ():
        p = os.path.normpath(os.path.join(here, r['image']))
        good = p.startswith(os.path.normpath(here)) and os.path.isfile(p)
        bits.append(_read_mask(p) if good else '')
        if not good:
            lost.append(r['name'])
    with data.hold():
        if cuts is not None:
            L.masks.clear()
            L.mask_index = 0
            for r, b in zip(cuts, bits):
                m = L.masks.add()
                m.name, m.uid, m.on, m.invert, m.own, m.bits = r['name'], r['number'], r['on'], r['invert'], r.get('own', False), b
        L.decals.clear()
        L.index = 0
        for r, im in zip(rows, ims):
            if im is None:
                continue
            d = L.add(len(L.decals))
            apply_values(d, r)
            d.name, d.image, d.visible, d.opacity, d.lock = r['name'], im, r.get('visible', True), r.get('opacity', 1), r.get('lock', True)
            d.free, d.area = ','.join(str(int(x)) for x in r.get('ignores_masks', ())), int(r.get('area', 0)) if cuts is not None else 0
        L.drop_areas()
        L.index = 0
    L.on = True
    data.redraw(scene)
    return lost


def open_project(scene, path):
    with open(path, encoding='utf-8') as f:
        s = json.load(f)
    if s.get('format') == 'vicevinyl-game-values':
        return _fill(scene, path, list(reversed(s['decals'])))
    if s.get('format') != 'vicevinyl-project':
        raise ValueError('This is not a ViceVinyl project')
    for k, a in (('base_livery', 'pv_livery'), ('paint_colour', 'pv_paint_color'), ('paint', 'pv_paint')):
        if s.get(k) and hasattr(scene, a):
            try:
                setattr(scene, a, s[k])
            except TypeError:
                pass
    lost = _fill(scene, path, s['decals'], s.get('masks', []))
    scene.livery.project = path
    return lost


# ---- flat sheet
def panel_maps(uvset):
    p = os.path.join(library.folder(), 'panels_uv%d.npz' % uvset)
    if os.path.isfile(p):
        z = np.load(p, allow_pickle=False)
        return dict(zip(z['ids'].tolist(), z['m']))
    c = car.get()
    return car.panel_maps(c, uvset) if c else None


def write_sheets(scene, base, n):
    """One PNG per decal map in use -> list of files."""
    out, cache = [], {}
    S = [d for d in data.stack(scene) if d.visible and d.opacity > 0]
    for u in sorted({d.uvset for d in S} | {3}, reverse=True):
        jobs = []
        for d in S:
            if d.uvset != u:
                continue
            if d.image.name not in cache:
                cache[d.image.name] = nodes.pixels(d.image)
            maps_ids = set(d.panel_list()) if not d.all_body else set(range(256)) - core.GLASS_IDS - set(core.GLASS)
            jobs.append(dict(pixels=cache[d.image.name], m=d.matrix(), tint=d.tint, colours=[tuple(d.col_r), tuple(d.col_g), tuple(d.col_b)], opacity=d.opacity, panels=maps_ids, hide=masks.hide(scene, d)))
        p = base + ('.png' if u == 3 else '__extra_uv%d.png' % u)
        core.write_png(p, core.paint(jobs, n, panel_maps(u)), n, n)
        out.append(p)
    return out


INKED = {'back': (0x1a, 0x1a, 0x1a), 'panel': (0x2a, 0x2a, 0x2a), 'line': (0x4a, 0x9e, 0xff), 'text': (0x88, 0x88, 0x88)}
DIGITS = ('01110100011001110101110011000101110', '00100011000010000100001000010001110', '01110100010000100010001000100011111', '11111000100010000010000011000101110', '00010001100101010010111110001000010', '11111100001111000001000011000101110', '00110010001000011110100011000101110', '11111000010001000100010000100001000', '01110100011000101110100011000101110', '01110100011000101111000010001001100')


def write_template(path, n):
    maps = panel_maps(3)
    k, jobs = car.get(), []
    if k:
        for p in sorted(k.ids):             # a number in the middle of every panel, upright on the car
            t = np.flatnonzero(k.allowed([p], 3) & k.out)
            if p == 63 or p > 127 or p in core.GLASS or not len(t):
                continue
            mid = np.average(k.C[t], axis=0, weights=k.area[t])
            t = int(t[np.argmin(np.linalg.norm(k.C[t] - mid, axis=1))])
            a = np.concatenate([np.pad(np.array(list(DIGITS[int(ch)]), int).reshape(7, 5), 1) for ch in str(p)], 1).repeat(12, 0).repeat(12, 1)
            q = np.zeros(a.shape + (4,), np.uint8)
            q[a > 0] = (*INKED['text'], 255)
            rot, f = car.upright(k, t, 3)
            uv = k.uv[3][t].mean(0)
            h = .028
            jobs.append(dict(pixels=q, m=core.matrix(f * a.shape[0] / a.shape[1] / h, 1 / h, .5 - uv[0], .5 - uv[1], rot), tint=False, colours=None, opacity=1, panels=[p]))
    s = next(iter(maps.values())).shape[0]
    base = np.full((s, s, 4), (*INKED['back'], 255), np.uint8)
    for p in sorted((p for p in maps if p not in core.GLASS and p < 128), key=lambda p: p != 63):
        m = np.unpackbits(maps[p], axis=-1).astype(bool)
        e = np.pad(m, 1)
        inner = e[:-2, 1:-1] & e[2:, 1:-1] & e[1:-1, :-2] & e[1:-1, 2:]
        base[m] = (*INKED['panel'], 255)
        base[m & ~inner] = (*INKED['line'], 255)
    jobs.insert(0, dict(pixels=base, m=core.matrix(1, 1, 0, 0, 0), tint=False, colours=None, opacity=1, panels=None))
    core.write_png(path, core.paint(jobs, n, maps), n, n)


# ---- the game folder
def layer_keys(rows):
    """The game draws by InternalLayer, then sticker layer. Keep its numbers if they already give this order."""
    last, ok = {}, True
    for r in rows:
        if r['wrap']:
            continue
        u, k = r['layout']['UVSet'], (num(r['layout']['InternalLayer']), num(r['sticker']['layer']))
        if not r['known']:
            k = last.get(u, k)
            r['layout']['InternalLayer'], r['sticker']['layer'] = k
        ok &= k >= last.get(u, k)
        last[u] = k
    if not ok:
        c = {}
        for r in rows:
            if not r['wrap']:
                u = r['layout']['UVSet']
                c[u] = c.get(u, 0) + 1
                r['layout']['InternalLayer'], r['sticker']['layer'] = 0, c[u]
    return not ok


def game_rows(scene):
    rows = []
    for d in data.stack(scene):
        if not d.visible or d.opacity <= 0:
            continue
        r = values(d)
        r.update(name=d.name, known=bool(d.record and json.loads(d.record).get('layout')), _d=d)
        rows.append(r)
    return rows, layer_keys(rows)


def problems(scene):
    """Things worth knowing before export, in plain words."""
    out = []
    for d in data.stack(scene):
        if not d.visible:
            out.append('"%s" is hidden and will be left out' % d.name)
            continue
        ids = d.panel_list()
        if not d.all_body and not ids:
            out.append('"%s" has no panels, so it shows nowhere' % d.name)
        if any(i in core.GLASS for i in ids) and any(i not in core.GLASS for i in ids):
            out.append('"%s" covers both glass and body. The game always uses two decals for that' % d.name)
        w, h = d.image.size
        if w & (w - 1) or h & (h - 1):
            out.append('"%s" is %d x %d. Game images are powers of two (256, 512, 1024...)' % (d.name, w, h))
        if d.all_body and not d.image.get('lv_texture', '').startswith('wrap_'):
            out.append('"%s" is a full wrap. "Build for the game" can put it in a normal decal slot, at most 1024 pixels wide' % d.name)
    return out


def export_game(scene, folder, title, n):
    os.makedirs(os.path.join(folder, 'textures'), exist_ok=True)
    rows, renumbered = game_rows(scene)
    files, used, out = {}, set(), []
    cuts = masks.baked(scene, [r['_d'] for r in rows])
    for at, r in enumerate(rows):
        d = r.pop('_d')
        known = r.pop('known')
        cut, hole = cuts.get(at, (0, None))
        key = (d.image.name, round(d.opacity, 4), cut)
        if key not in files:
            s = safe(re.sub(r'\.\w{3,4}(\.\d+)?$', '', d.image.name.removeprefix('LV ')))
            k, i = s, 2
            while k.lower() in used:
                k, i = '%s_%d' % (s, i), i + 1
            used.add(k.lower())
            q = nodes.pixels(d.image).copy()
            if cut:
                q = masks.cut_pixels(q, hole)
            if d.opacity < 1:
                q[..., 3] = (q[..., 3] * d.opacity + .5).astype(np.uint8)
            core.write_png(os.path.join(folder, 'textures', k + '.png'), [q], q.shape[1], q.shape[0])
            files[key] = 'textures/' + k + '.png', [q.shape[1], q.shape[0]]
        if (d.opacity < 1 or cut) and r['sticker']:
            r['sticker']['textureHash64'] = None
        r['image'], r['image_size'] = files[key]
        r['texture'] = r['sticker']['textureHash64'] if r['sticker'] else None
        r['library'] = d.image.get('lv_texture') if d.opacity >= 1 and not cut else None
        r['new_image'] = r['texture'] is None and not (r['wrap'] and r['library'])
        r['panels_in_words'] = 'whole body' if r['wrap'] else car.describe(r['layout']['Indices'])
        r['from_game_layout'] = known
        out.append(r)
    lib = library.get()
    warn = problems(scene)
    s = dict(format='vicevinyl-game-values', version=1, title=title, vehicle=(lib or {}).get('vehicle'), note='Decals are listed bottom layer first, the order the game draws them. Colours are ABGR numbers. textureHash64 null = a new image that needs its own texture record.', layers_renumbered=renumbered, warnings=warn, decals=out)
    with open(os.path.join(folder, 'game_values.json'), 'w', encoding='utf-8') as f:
        json.dump(s, f, indent=1)
    write_sheets(scene, os.path.join(folder, 'flat_sheet'), n)
    return len(out), warn
