"""Placement maths and the flat-sheet painter. Plain numpy, no Blender.

The game places a decal by looking up, for every point (u, v) of the car's decal map,
which point (a, b) of the decal image lands there:
    a = ((u-cx)*cos - (v-cy)*sin) * ScaleX + 0.5        cx = 0.5 - TranslationX
    b = ((u-cx)*sin + (v-cy)*cos) * ScaleY + 0.5        cy = 0.5 - TranslationY
v and b run downwards, as in an image. Scale is inverse (20 = one twentieth of the sheet);
a negative scale flips the image. The game keeps these numbers in half precision.
"""
import math
import struct
import zlib
import numpy as np

GLASS = range(93, 109)          # these panels are glass; the .blend stores them as number + 128
GLASS_IDS = frozenset(range(221, 237))


def game(x):
    """The value the game would really hold (half precision)."""
    return float(np.float16(x))


def shown(x):
    """Half-precision value written the way the decoded records write it."""
    return round(game(x), 5) + 0.0


def matrix(sx, sy, tx, ty, rot):
    """-> (m00, m01, m10, m11, cx, cy) in the game's precision."""
    sx, sy, tx, ty, rot = (game(x) for x in (sx, sy, tx, ty, rot))
    t = math.radians(rot)
    c, s = math.cos(t), math.sin(t)
    return c * sx, -s * sx, s * sy, c * sy, .5 - tx, .5 - ty


def to_image(m, u, v):
    x, y = u - m[4], v - m[5]
    return m[0] * x + m[1] * y + .5, m[2] * x + m[3] * y + .5


def to_sheet(m, a, b):
    d = m[0] * m[3] - m[1] * m[2]
    a, b = a - .5, b - .5
    return (m[3] * a - m[1] * b) / d + m[4], (-m[2] * a + m[0] * b) / d + m[5]


def wrap_angle(r):
    r = r % 360
    return r - 360 if r > 270 else r


def from_linear(m00, m01, m10, m11):
    """Closest ScaleX, ScaleY, Rotation for a 2x2 matrix. Mirrored ones get a negative ScaleX."""
    f = 1. if m00 * m11 - m01 * m10 > 0 else -1.
    lx, ly = math.hypot(m00, m01), math.hypot(m10, m11)
    c = f * m00 / lx + m11 / ly
    s = -f * m01 / lx + m10 / ly
    return f * lx, ly, wrap_angle(math.degrees(math.atan2(s, c)))


# ---- colours -------------------------------------------------------------------------------
def unpack_colour(n):
    """Game colour number (ABGR) -> r, g, b, a as 0..1."""
    n = int(n) & 0xffffffff
    return tuple(((n >> k) & 255) / 255 for k in (0, 8, 16, 24))


def pack_colour(rgb, alpha=255):
    r, g, b = (min(255, max(0, round(x * 255))) for x in rgb)
    return alpha << 24 | b << 16 | g << 8 | r


def to_linear(c):
    return np.where(c <= .04045, c / 12.92, ((np.maximum(c, 0) + .055) / 1.055) ** 2.4)


def to_display(c):
    return np.where(c <= .0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - .055)


# ---- PNG writer (exact bytes, no colour management) -------------------------------------------
def write_png(path, rows, width, height, level=4):
    """rows: iterable of uint8 (n, width, 4) blocks, top to bottom."""
    z = zlib.compressobj(level)
    last = np.zeros((1, width * 4), np.uint8)
    with open(path, 'wb') as f:
        def chunk(kind, data):
            f.write(struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data)))
        f.write(b'\x89PNG\r\n\x1a\n')
        chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0))
        chunk(b'sRGB', b'\0')
        for block in rows:
            q = block.reshape(len(block), width * 4)
            d = np.empty((len(q), width * 4 + 1), np.uint8)
            d[:, 0] = 2
            d[:, 1:] = q - np.concatenate([last, q[:-1]])
            last = q[-1:].copy()
            data = z.compress(d.tobytes())
            if data:
                chunk(b'IDAT', data)
        chunk(b'IDAT', z.flush())
        chunk(b'IEND', b'')


# ---- painter -------------------------------------------------------------------------------
def shrink(p, k):
    h, w = p.shape[:2]
    kx, ky = min(k[0], w), min(k[1], h)
    if kx == ky == 1:
        return p
    p = np.pad(p, ((0, -h % ky), (0, -w % kx), (0, 0)), mode='edge')
    return p.reshape(p.shape[0] // ky, ky, p.shape[1] // kx, kx, 4).mean((1, 3))


def sample(p, a, b):
    h, w = p.shape[:2]
    x, y = np.clip(a * w - .5, 0, w - 1), np.clip(b * h - .5, 0, h - 1)
    x0, y0 = x.astype(np.int32), y.astype(np.int32)
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    fx, fy = (x - x0)[:, None].astype(np.float32), (y - y0)[:, None].astype(np.float32)
    return (p[y0, x0] * (1 - fx) + p[y0, x1] * fx) * (1 - fy) + (p[y1, x0] * (1 - fx) + p[y1, x1] * fx) * fy


def ink(q, tint, colours, opacity=1.):
    """Premultiplied display-space samples -> linear colour, alpha. Same steps as the live shader."""
    t, a = q[:, :3], q[:, 3:4]
    if tint:
        w = t.sum(1, keepdims=True)
        rgb = t @ np.asarray(colours, np.float32) / np.maximum(w, 1e-5)
        a = np.minimum(a, w)
    else:
        rgb = t / np.maximum(a, 1e-5)
    return to_linear(rgb), a * opacity


def panel_mask(maps, ids, n):
    """Where on an n x n sheet the listed panels are. maps = {panel: packed bits}; a small bleed is added."""
    q = None
    for i in ids:
        if i in maps:
            q = maps[i] if q is None else q | maps[i]
    if q is None:
        return None
    m = np.unpackbits(q, axis=-1).astype(bool)
    for ax in (0, 1):
        o = m.copy()
        for k in (1, 2, 3):
            s0, s1 = [slice(None)] * 2, [slice(None)] * 2
            s0[ax], s1[ax] = slice(k, None), slice(None, -k)
            o[tuple(s0)] |= m[tuple(s1)]
            o[tuple(s1)] |= m[tuple(s0)]
        m = o
    return m


def look(h, u, v):
    """Smooth lookup in a mask (square, 0..1) at sheet positions. Nothing outside the sheet."""
    n = h.shape[0]
    x, y = np.clip(u * n - .5, 0, n - 1), np.clip(v * n - .5, 0, n - 1)
    x0, y0 = x.astype(np.int32), y.astype(np.int32)
    x1, y1 = np.minimum(x0 + 1, n - 1), np.minimum(y0 + 1, n - 1)
    fx, fy = x - x0, y - y0
    q = (h[y0, x0] * (1 - fx) + h[y0, x1] * fx) * (1 - fy) + (h[y1, x0] * (1 - fx) + h[y1, x1] * fx) * fy
    return np.where((u < 0) | (u > 1) | (v < 0) | (v > 1), 0, q).astype(np.float32)


def paint(decals, n, maps, band=512):
    """Yield uint8 rows of the flat sheet. decals bottom to top: dicts with
    pixels (uint8 h,w,4 straight, top row first), m (matrix), tint, colours, opacity, panels (set or None = all), hide (mask or None)."""
    jobs = []
    for d in decals:
        p = d['pixels'].astype(np.float32) / 255
        p[..., :3] *= p[..., 3:]
        h, w = p.shape[:2]
        m = d['m']
        p = shrink(p, (max(1, int(w * math.hypot(m[0], m[1]) / n)), max(1, int(h * math.hypot(m[2], m[3]) / n))))
        u, v = to_sheet(m, np.array([0, 1, 0, 1.]), np.array([0, 0, 1, 1.]))
        box = [max(0, int(np.floor(u.min() * n)) - 1), min(n, int(np.ceil(u.max() * n)) + 1), max(0, int(np.floor(v.min() * n)) - 1), min(n, int(np.ceil(v.max() * n)) + 1)]
        mask = None
        if d['panels'] is not None and maps is not None:
            mask = panel_mask(maps, d['panels'], n)
            if mask is None:
                continue
        jobs.append((d, p.astype(np.float32), m, box, mask))
    for y0 in range(0, n, band):
        y1 = min(n, y0 + band)
        out = np.zeros((y1 - y0, n, 4), np.float32)
        for d, p, m, (x0, x1, t0, t1), mask in jobs:
            t0, t1 = max(t0, y0), min(t1, y1)
            if t0 >= t1 or x0 >= x1:
                continue
            ys, xs = np.arange(t0, t1), np.arange(x0, x1)
            u, v = np.meshgrid((xs + .5) / n, (ys + .5) / n)
            a, b = to_image(m, u, v)
            k = (a >= 0) & (a <= 1) & (b >= 0) & (b <= 1)
            if mask is not None:
                s = mask.shape[0]
                k &= mask[np.ix_(ys * s // n, xs * s // n)]
            if not k.any():
                continue
            rgb, al = ink(sample(p, a[k], b[k]), d['tint'], d['colours'], d['opacity'])
            if d.get('hide') is not None:
                al = al * (1 - look(d['hide'], u[k], v[k])[:, None])
            o = out[t0 - y0:t1 - y0, x0:x1]
            o[k] = np.concatenate([rgb * al, al], 1) + o[k] * (1 - al)
        a = out[..., 3:]
        rgb = to_display(np.where(a > 1 / 512, out[..., :3] / np.maximum(a, 1e-4), 0))
        yield (np.concatenate([rgb, a], -1).clip(0, 1) * 255 + .5).astype(np.uint8)
