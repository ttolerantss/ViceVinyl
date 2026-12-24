# SPDX-License-Identifier: GPL-3.0-or-later
"""Turns the decal list into a mod folder that replaces one of the game's own liveries.

A game livery has a fixed number of slots. Each slot has an image and a position. The image's size and
the slot's three ink colours cannot change, but what is on the image and where it sits can. So every
decal is given the slot that suits it best, and slots left over are moved off the car."""
import itertools
import math
import os
import shutil
import struct
import numpy as np
from . import core, data, files, game, library, masks, nodes

OFF = dict(ScaleX=20., ScaleY=20., TranslationX=8., TranslationY=8.)        # nowhere on the sheet
LAYERS = 3                    # the game's own positions use layers 0, 1 and 2
GOOD, LIMIT = 8, 25           # mean colour error (0..255) that is fine / that is refused
VISE, VICERPF = 'VISE', 'VICERPF'
ROUTES = [(VISE, 'VISE plugins (small files)', "For vise-vfs and vise-textures. A few MB, nothing of the game is copied"),
          (VICERPF, 'vicerpf mod loader (full stores)', 'For vicerpf_mods.dll. Copies one or two texture stores of about 850 MB each')]
GRID = np.array([(i, j, 16 - i - j) for i in range(17) for j in range(17 - i)], np.float32) / 16


class Art:
    """One image as it will look on the car: opacity applied, with or without ink colours."""

    def __init__(self, d, hole=None):
        q = nodes.pixels(d.image).copy()
        if hole is not None:
            q = masks.cut_pixels(q, hole)
        q[..., 3] = np.rint(q[..., 3] * d.opacity).astype(np.uint8)
        self.pixels, self.size, self.names = q, (q.shape[1], q.shape[0]), []
        self.inks = tuple(tuple(round(x * 255) for x in getattr(d, c)) for c in ('col_r', 'col_g', 'col_b')) if d.tint else None
        self.small, self.known = self._plain(q[::max(1, q.shape[0] // 256), ::max(1, q.shape[1] // 256)]), {}

    @staticmethod
    def key(d, cut=0):
        return d.image.name, cut, round(d.opacity, 4), tuple(round(x * 255) for c in ('col_r', 'col_g', 'col_b') for x in getattr(d, c)) if d.tint else None

    def _plain(self, q):
        """Full colour pixels, inks applied."""
        if not self.inks:
            return q
        t = q[..., :3].astype(np.float32) * (q[..., 3:] / 255)
        w = t.sum(-1, keepdims=True)
        a = np.minimum(q[..., 3:], w)
        return np.rint(np.concatenate([t @ np.array(self.inks, np.float32) / np.maximum(w, 1e-4), a], -1)).clip(0, 255).astype(np.uint8)

    @staticmethod
    def _match(q, inks):
        """Mix of the slot's three inks nearest to every pixel -> pixels, mean error."""
        few, back = np.unique((q[..., :3] >> 2).reshape(-1, 3), axis=0, return_inverse=True)
        few = few.astype(np.float32) * 255 / 63
        mix, best, err = GRID @ np.array(inks, np.float32), np.empty(len(few), int), np.empty(len(few), np.float32)
        for s in range(0, len(few), 8192):
            d = ((few[s:s + 8192, None] - mix[None]) ** 2).sum(-1)
            best[s:s + 8192], err[s:s + 8192] = d.argmin(1), np.sqrt(d.min(1))
        a, back = q[..., 3].ravel().astype(np.float32), back.ravel()
        rgb = np.rint(GRID[best] * 255).astype(np.uint8)[back].reshape(q.shape[:2] + (3,))
        return np.concatenate([rgb, q[..., 3:]], -1), float((err[back] * a).sum() / max(a.sum(), 1))

    def error(self, inks):
        """How far off the colours would be in a slot with these inks (None = a full colour slot)."""
        if inks is None or inks == self.inks:
            return 0.
        if inks not in self.known:
            self.known[inks] = self._match(self.small, inks)[1]
        return self.known[inks]

    def pixels_for(self, inks):
        if inks == self.inks:
            return self.pixels
        q = self._plain(self.pixels)
        return q if inks is None else self._match(q, inks)[0]


class Slot:
    def __init__(self, d, shared):
        f, s = d['feature'], d['sticker']
        self.place = int(f['preset'], 16), int(f['layout'], 16)
        self.texture = int(s['textureHash64'], 16)
        inks = [tuple(round(x * 255) for x in core.unpack_colour(files.num(s.get(k, 0)))[:3]) for k, _ in files.INKS]
        self.inks = tuple(inks) if s['useTripleTint'] else None
        self.name = library.get()['stickers'][d['sticker_id']]['name']
        with open(library.texture_path(d['texture']), 'rb') as p:
            self.size = struct.unpack('>II', p.read(24)[16:])
        self.texture_in = shared.get('textures', {}).get(s['textureHash64'], [])
        self.place_in = shared.get('places', {}).get('%s %s' % (f['preset'], f['layout']), [])


def slots(n):
    L = library.get()
    return [Slot(d, L.get('shared', {})) for d in library.livery(n)['decals'] if not d['wrap'] and d['sticker'].get('textureHash64')]


# ---- the decals ---------------------------------------------------------------------------
class Item:
    def __init__(self, d, cut=0):
        self.name, self.key, self.body = d.name, Art.key(d, cut), d.all_body
        if d.all_body:
            maps = files.panel_maps(3) or {}
            ids = [int(p) for p in sorted(maps) if p < 128 and p not in core.GLASS]
            self.place = dict(UVSet=3, ScaleX=1., ScaleY=1., TranslationX=0., TranslationY=0., Rotation=0., Indices=ids)
        else:
            self.place = dict(UVSet=d.uvset, ScaleX=d.sx, ScaleY=d.sy, TranslationX=d.tx, TranslationY=d.ty, Rotation=d.rot, Indices=d.panel_list())
        self.level = 0

    def box(self):
        p = self.place
        u, v = core.to_sheet(core.matrix(*(p[k] for k in game.HALF)), np.array([0, 1, 0, 1.]), np.array([0, 0, 1, 1.]))
        return u.min(), u.max(), v.min(), v.max()

    def touches(self, o):
        a, b = self.box(), o.box()
        return self.place['UVSet'] == o.place['UVSet'] and bool(set(self.place['Indices']) & set(o.place['Indices'])) and a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3]


def collect(scene):
    """-> items bottom to top, {key: Art}, things to tell."""
    items, art, tell = [], {}, []
    S = data.stack(scene)
    cuts = masks.baked(scene, S)
    for at, d in enumerate(S):
        if not d.visible or d.opacity <= 0:
            tell.append('"%s" is hidden and is left out' % d.name)
            continue
        cut, hole = cuts.get(at, (0, None))
        i = Item(d, cut)
        if not i.place['Indices']:
            tell.append('"%s" has no panels and is left out' % d.name)
            continue
        if len(i.place['Indices']) > 255:
            raise ValueError('"%s" covers too many panels' % d.name)
        if i.key not in art:
            art[i.key] = Art(d, hole)
        art[i.key].names.append(d.name)
        items.append(i)
    for n, i in enumerate(items):
        i.level = max((j.level + 1 for j in items[:n] if j.touches(i)), default=0)
    if any(i.level >= LAYERS for i in items):
        tell.append('More than %d decals lie on top of each other somewhere. The game may draw those in another order' % LAYERS)
    return items, art, tell


# ---- which decal goes into which slot -------------------------------------------------------
class Plan:
    """The best way to fit the decals into livery n, or the reason it does not work."""

    def __init__(self, n, items, art):
        self.n, self.title, self.tell, self.pairs, self.unused, self.why, self.cost = n, library.livery(n)['title'], [], [], [], None, 1e9
        S = slots(n)
        self.total = len(S)
        if not S:
            self.why = 'This livery has no decals to replace'
            return
        if len(items) > len(S):
            self.why = '%d decals, but this livery has room for %d' % (len(items), len(S))
            return
        bins = {}
        for s in S:
            bins.setdefault((s.texture, s.inks), []).append(s)
        need = {k: [i for i in items if i.key == k] for k in art}
        cost = {}
        for k, b in itertools.product(need, bins):
            e = art[k].error(b[1])
            if e <= LIMIT:
                s = bins[b][0]
                blur = sum(max(0, math.log2(x / y)) for x, y in zip(art[k].size, s.size))
                away = len([x for x in s.texture_in if x != n])
                cost[k, b] = e / 4 + blur * (3 if any(i.body for i in need[k]) else 1) + min(away, 8) / 4
        order = sorted(need, key=lambda k: (sum(len(bins[b]) for b in bins if (k, b) in cost), -len(need[k])))
        for k in order:
            if sum(len(bins[b]) for b in bins if (k, b) in cost) < len(need[k]):
                self.why = 'The colours of "%s" do not work here' % art[k].names[0]
                return
        found = self._search(order, need, bins, cost)
        if found is None:
            self.why = 'Too many different images: this livery has %d' % len({b[0] for b in bins}) if len(need) > len({b[0] for b in bins}) else 'The images do not fit the slots of this livery'
            return
        self.cost, chosen = found
        self.images = {b[0]: (k, b[1]) for k, bs in chosen.items() for b in bs}
        used = set()
        for k, bs in chosen.items():
            free = [s for b in bs for s in bins[b]]
            for i, s in zip(need[k], free):
                self.pairs.append((i, s))
                used.add(s.place)
            worst = max(art[k].error(b[1]) for b in bs)
            if worst > GOOD:
                self.tell.append('The colours of "%s" will be a little off' % art[k].names[0])
            w, h = min((bins[b][0].size for b in bs), key=lambda x: x[0] * x[1])
            if art[k].size[0] > 2 * w or art[k].size[1] > 2 * h:
                self.tell.append('"%s" becomes %d x %d, so it will look softer' % (art[k].names[0], w, h))
        self.unused = [s for s in S if s.place not in used]
        texs = {s.texture: s.texture_in for _, s in self.pairs}
        away = sorted({str(x) for v in texs.values() for x in v if x != n} | {str(x) for s in S for x in s.place_in if x != n}, key=lambda x: (not x.isdigit(), x))
        self.away = [('livery %s' % x) if x.isdigit() else x for x in away]
        if self.away:
            self.tell.append('This also changes %s%s' % (', '.join(self.away[:4]), ' and %d more' % (len(self.away) - 4) if len(self.away) > 4 else ''))

    @staticmethod
    def _search(order, need, bins, cost):
        best, steps = [None], [0]
        cheap = {k: min(c for (a, _), c in cost.items() if a == k) for k in order}

        def go(n, left, taken, chosen, total, after):
            steps[0] += 1
            if steps[0] > 60000 or best[0] and total + sum(cheap[k] for k in order[n + (left < len(need[order[n]]) if n < len(order) else 0):]) >= best[0][0]:
                return
            if n == len(order):
                best[0] = (total, {k: list(v) for k, v in chosen.items()})
                return
            k = order[n]
            ways = sorted((b for b in bins if (k, b) in cost and b[0] not in taken), key=lambda b: (cost[k, b] + abs(len(bins[b]) - left) / 10, b[0], str(b[1])))
            for at, b in enumerate(ways):
                if after is not None and (cost[k, b], b[0]) < after and len(bins[b]) < left:
                    continue
                rest = left - len(bins[b])
                chosen.setdefault(k, []).append(b)
                taken.add(b[0])
                if rest <= 0:
                    go(n + 1, len(need[order[n + 1]]) if n + 1 < len(order) else 0, taken, chosen, total + cost[k, b], None)
                else:
                    go(n, rest, taken, chosen, total + cost[k, b], (cost[k, b], b[0]))
                taken.discard(b[0])
                chosen[k].pop()
        go(0, len(need[order[0]]), set(), {}, 0, None)
        return best[0]


def plans(scene):
    items, art, tell = collect(scene)
    if not items:
        raise ValueError('There are no decals to build')
    return {l['n']: Plan(l['n'], items, art) for l in library.get()['liveries']}, art, tell


def suggest(P):
    ok = [p for p in P.values() if not p.why]
    return min(ok, key=lambda p: (len(p.away) + p.cost, p.n)).n if ok else None


# ---- the mod folder ------------------------------------------------------------------------
def is_game(path):
    return bool(path) and os.path.isfile(os.path.join(path, 'data.rpf')) and os.path.isdir(os.path.join(path, 'data', 'ttdb', 'vehicles'))


def inside(path, folder):
    a, b = (os.path.normcase(os.path.realpath(x)) for x in (path, folder))
    return a == b or a.startswith(b + os.sep)


# ---- texture files the VISE route needs beside the launcher ------------------------------------
def is_launcher(path):
    return bool(path) and os.path.isfile(os.path.join(path, 'plugins', 'vise-textures.asi'))


def vise_root(launcher):
    """The folder vise-textures reads the game's texture files from. It looks in two places, and only for
    a data/ttdb folder: in the launcher folder, then in a folder "game" next to the launcher folder."""
    launcher = os.path.abspath(launcher)
    for p in (launcher, os.path.join(os.path.dirname(launcher), 'game')):
        if os.path.isdir(os.path.join(p, 'data', 'ttdb')):
            return p
    return launcher


def installed_stores(launcher):
    """Texture files named by the .dgtex files that are already in the launcher's mods folder."""
    out = set()
    for d, _, fs in os.walk(os.path.join(launcher, 'mods', 'textures')):
        for n in fs:
            if n.lower().endswith('.dgtex'):
                rel = game.dgtex_pool(os.path.join(d, n))
                if rel:
                    out.add(rel)
    return out


def _same(a, b):
    """Same size, and the same first and last megabyte."""
    n = os.path.getsize(a)
    if n != os.path.getsize(b):
        return False
    with open(a, 'rb') as f, open(b, 'rb') as g:
        for at in (0, max(0, n - (1 << 20))):
            f.seek(at)
            g.seek(at)
            if f.read(1 << 20) != g.read(1 << 20):
                return False
    return True


def missing_stores(launcher, game_dir, rels):
    """-> folder to copy to, [(path below it, bytes, there is an old one)]"""
    root, out = vise_root(launcher), []
    for rel in sorted(rels):
        parts = rel.split('/')
        if parts[:2] != ['data', 'ttdb'] or '..' in parts or not rel.lower().endswith('.ttpf'):
            raise ValueError('Not a texture file of the game: ' + rel)
        a, b = os.path.join(game_dir, *parts), os.path.join(root, *parts)
        if not os.path.isfile(a):
            raise ValueError('The game folder has no ' + rel)
        old = os.path.isfile(b)
        if not old or not _same(a, b):
            out.append((rel, os.path.getsize(a), old))
    return root, out


def copy_stores(launcher, game_dir, rels):
    """Copies what is missing. Never writes over a file. -> list of files written"""
    if not is_launcher(launcher):
        raise ValueError('Choose the launcher folder: the one with plugins/vise-textures.asi in it')
    if not is_game(game_dir):
        raise ValueError('Choose the game folder first: the one with data.rpf in it')
    root, need = missing_stores(launcher, game_dir, rels)
    if need and inside(root, game_dir):
        raise ValueError('That would write into the game folder')
    old = [r for r, _, o in need if o]
    if old:
        raise ValueError('%s in %s is not the same as the game\'s. Delete it there, then try again' % (os.path.basename(old[0]), root))
    size = sum(n for _, n, _ in need)
    if need and shutil.disk_usage(launcher).free < size + (1 << 30):
        raise ValueError('Not enough free space: %d MB needed' % (size >> 20))
    done = []
    for rel, _, _ in need:
        p = os.path.join(root, *rel.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        try:
            shutil.copyfile(os.path.join(game_dir, *rel.split('/')), p + '.part')
            os.rename(p + '.part', p)
        finally:
            if os.path.isfile(p + '.part'):
                os.remove(p + '.part')
        done.append(p)
    return done


def write(plan, art, game_dir, out, title, route, base=''):
    """-> list of files written, texture files of the game that it changes. The game folder is only read."""
    if plan.why:
        raise ValueError(plan.why)
    if not is_game(game_dir):
        raise ValueError('Choose the game folder first: the one with data.rpf in it')
    if inside(out, game_dir):
        raise ValueError('Choose a folder outside the game folder')
    if base:
        with open(base, 'rb') as f:
            places = game.Places(f.read())
    else:
        places = game.read_places(game_dir)
    changes = {s.place: dict(i.place, InternalLayer=min(i.level, LAYERS - 1)) for i, s in plan.pairs}
    changes.update({s.place: dict(OFF) for s in plan.unused})
    if any(k not in places.records for k in changes):
        raise ValueError('This game version has no such positions. The library was made from another version')
    found = game.find_stores(game_dir, set(plan.images))
    if len(found) < len(plan.images):
        raise ValueError('Some of this livery\'s images were not found in the game folder')
    new, files_out, name = {}, [], files.safe(title)
    for key, (k, inks) in plan.images.items():
        new[key] = found[key][0].texture(key).encode(art[k].pixels_for(inks))

    def path(*p):
        p = os.path.join(out, 'mods', *p)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        files_out.append(p)
        return p
    if route == VISE:
        for key, raw in new.items():
            s, rel = found[key]
            game.write_dgtex(path('textures', 'ViceVinyl', name, '%016x.dgtex' % key), s.texture(key), key, raw, rel)
        where = ('platform', 'data')
    else:
        for rel in sorted({found[k][1] for k in new}):
            s = next(found[k][0] for k in new if found[k][1] == rel)
            s.write(path('rpf', *rel.split('/')), {k: v for k, v in new.items() if found[k][1] == rel})
        where = ('loose', 'ViceVinyl', 'platform', 'data')
    raw = places.edited(changes)
    with open(path(*where, game.PLACES + '.zmt'), 'wb') as f:       # the name the game asks for
        f.write(raw)
    stores = sorted({found[k][1] for k in new})
    p = os.path.join(out, 'READ ME.txt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(_readme(plan, art, title, route, base, stores))
    return files_out + [p], stores


def _readme(plan, art, title, route, base, stores):
    t = ['%s - made with ViceVinyl' % title, '', 'Replaces livery %d, %s, on this vehicle. Story mode only.' % (plan.n, plan.title), '', 'INSTALL']
    if route == VISE:
        t += ['1. Close the game.', '2. You need vise-vfs.asi and vise-textures.asi in the plugins folder of your launcher (VODKA, larp...).',
              '3. Copy the "mods" folder from here next to that plugins folder. Say yes to merging.', '4. Give vise-textures its own copy of the game texture files named below. In Blender: "Copy texture files for VISE".',
              '   By hand: copy them from the game folder to the same path in the launcher folder, next to "plugins".']
        t += ['      ' + r.replace('/', '\\') for r in stores]
        t += ['   You can skip this if your launcher folder is the game folder, or if the game sits in a folder called "game" next to it.',
              '5. Start the game and look at the car with that livery.', '',
              'CHECK', 'Open vise.log. vise-textures should say "game folder:" and "%d replaced" in total, and vise-vfs should name %s.' % (len(plan.images), game.PLACES),
              'If it says "game folder was not found", step 4 is missing and you will see the positions change but not the images.']
    else:
        t += ['1. Close the game.', '2. You need vicerpf_mods.dll (vicerpf mod loader) in the mods folder of your launcher.',
              '3. Copy the "mods" folder from here over that one. Say yes to merging.', '4. Start the game and look at the car with that livery.', '',
              'CHECK', "The loader's log, vicerpf_mods.log, should name the .ttpf store(s) and %s." % game.PLACES,
              'Do not use this together with vise-vfs or vise-textures: they take over the same parts of the game.']
    t += ['', 'UNDO', 'Close the game and delete the files you copied, also the texture files from step 4 if no other mod needs them. No game file is changed.' if route == VISE else 'Close the game and delete the files you copied. No game file is changed.', '',
          'ONE POSITIONS FILE', 'All liveries share the one file %s. To use two liveries, choose the first one\'s file under "Add to" when you build the second.' % game.PLACES]
    if base:
        t.append('This build already contains the positions from an earlier build.')
    t += ['', 'WHAT WENT WHERE']
    t += ['  %s -> slot "%s", %d x %d' % (i.name, s.name, *s.size) for i, s in plan.pairs]
    t += ['  (not used) slot "%s", moved off the car' % s.name for s in plan.unused]
    if plan.tell:
        t += ['', 'GOOD TO KNOW'] + ['  ' + x for x in plan.tell]
    return '\n'.join(t) + '\n'
