"""Masks: areas of the car where decals must not show.

A mask is a black and white picture of the main decal sheet, kept as text inside the .blend so undo and
saving just work. The game knows nothing finer than whole panels, so for the game a mask is cut out of
the decal's own image."""
import base64
import math
import zlib
import bpy
import numpy as np
from . import car, core, nodes

SIZE = 2048             # about 3 mm of car per pixel
MOST = 12
SAME = .015             # two decals with one image keep sharing it if their cut-outs differ less than this
_open = {}
live = {'uid': None, 'bits': None, 'n': 0}      # the mask a tool is working on right now


def pack(a):
    return base64.b64encode(zlib.compress(np.packbits(a, axis=-1).tobytes(), 6)).decode() if a.any() else ''


def unpack(s):
    if not s:
        return np.zeros((SIZE, SIZE), bool)
    if s not in _open:
        while len(_open) > MOST:
            _open.pop(next(iter(_open)))
        _open[s] = np.unpackbits(np.frombuffer(zlib.decompress(base64.b64decode(s)), np.uint8).reshape(SIZE, -1), axis=-1).astype(bool)
    return _open[s]


def area(m):
    """What the mask covers, before "swap"."""
    return live['bits'] if live['uid'] == m.uid else unpack(m.bits)


def grow(a, k):
    """Run two pixels over the edge of the bodywork, where the sheet is empty, so no thin line is left."""
    for _ in range(2):
        e = np.pad(a, 1)
        a = a | (k.gaps(SIZE) & (e[:-2, 1:-1] | e[2:, 1:-1] | e[1:-1, :-2] | e[1:-1, 2:]))
    return a


# ---- on the car
def draw(scene):
    """Bring the mask pictures and the red view up to date -> number of masks."""
    L = scene.livery
    M = list(L.masks)[:MOST]
    if M:
        sig = '|'.join('%s%d%d' % (hash(m.bits) if live['uid'] != m.uid else 'live%d' % live['n'], m.uid, m.invert) for m in M)
        if nodes._drawn['masks'] != sig or not bpy.data.images.get(nodes.MASK % 0):
            nodes.draw_masks([area(m) ^ m.invert for m in M], sig)
    return len(M)


def show(scene):
    L = scene.livery
    nodes.choose('Show', [L.mask_index] if L.show_mask and L.active_mask() else [])


# ---- in pictures
def hide(scene, d):
    """The masks of one decal on its own decal map, 0..1, or None."""
    M = [scene.livery.masks[i] for i in d.masks_on()]
    if not M:
        return None
    a = np.zeros((SIZE, SIZE), bool)
    for m in M:
        a |= area(m) ^ m.invert
    if not a.any():
        return None
    a = a.astype(np.float32)
    k = car.get()
    if d.uvset == 3 or not k:
        return a
    out = np.zeros_like(a)          # other decal maps: go by way of the car's surface
    t = np.flatnonzero(k.allowed(None if d.all_body else d.panel_list(), d.uvset) & (k._uv_area(3) > 1e-10))
    for t, y, x, w in k.raster(t, d.uvset, SIZE):
        uv = (w[:, :, None] * k.uv[3][t]).sum(1)
        out[y, x] = np.maximum(out[y, x], core.look(a, uv[:, 0], uv[:, 1]))
    return out


def _cut(d, h, alpha):
    """The mask as seen on the decal's image, fine enough to keep its edge sharp. None if it does not touch."""
    H, W = alpha.shape
    size = []
    for n, s in ((W, d.sx), (H, d.sy)):
        want = min(SIZE / max(abs(s), 1), SIZE)
        while n < want * .75 and n * 2 <= SIZE:
            n *= 2
        size.append(n)
    a, b = np.meshgrid((np.arange(size[0]) + .5) / size[0], (np.arange(size[1]) + .5) / size[1])
    c = core.look(h, *core.to_sheet(d.matrix(), a, b))
    al = alpha[np.ix_(np.arange(size[1]) * H // size[1], np.arange(size[0]) * W // size[0])] / 255.
    return (c, al) if (c * al).max() > .02 else None


def baked(scene, decals):
    """-> {place in the list: (number, cut-out)} for decals whose image needs a cut-out.
    Decals with one image and nearly the same cut-out (left and right side) get the same number."""
    out, groups, alphas = {}, {}, {}
    for r, d in enumerate(decals):
        h = hide(scene, d)
        if h is None:
            continue
        n = d.image.name
        if n not in alphas:
            alphas[n] = nodes.pixels(d.image)[..., 3]
        c = _cut(d, h, alphas[n])
        if c is None:
            continue
        c, al = c
        for g in groups.setdefault(n, []):
            if g[0].shape == c.shape and (np.abs(g[0] - c) * al).sum() < SAME * al.sum():
                g[0] = np.maximum(g[0], c)
                g[1].append(r)
                break
        else:
            groups[n].append([c, [r]])
    for q in groups.values():
        for i, (c, rs) in enumerate(q):
            for r in rs:
                out[r] = i + 1, c
    return out


def cut_pixels(q, c):
    """Cut the mask out of an image. A small image is made larger first if the edge needs it."""
    H, W = c.shape
    if q.shape[:2] != (H, W):
        p = q.astype(np.float32) / 255
        p[..., :3] *= p[..., 3:]
        a, b = np.meshgrid((np.arange(W) + .5) / W, (np.arange(H) + .5) / H)
        p = core.sample(p, a.ravel(), b.ravel()).reshape(H, W, 4)
        p[..., :3] /= np.maximum(p[..., 3:], 1e-5)
        q = np.rint(p.clip(0, 1) * 255).astype(np.uint8)
    else:
        q = q.copy()
    q[..., 3] = np.rint(q[..., 3] * (1 - c)).astype(np.uint8)
    return q


def forget():
    _open.clear()
    live.update(uid=None, bits=None)
