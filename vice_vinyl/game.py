# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads and writes the game's own files: texture stores (.ttpf), texture replacements (.dgtex)
and the list of decal positions. Plain numpy, no Blender. Game files are only ever read.

Built on the work of others, see THIRD_PARTY_NOTICES.md:
  vicerpf by Ethan Aldrich (0x000NULL), MIT: rebuilding stores, the PSIN format and its checksum
  VISE by letilav0, MIT: the .dgtex format, mip layout and tiling, the BC7 mode 6 encoder this one grew from
  Mesa addrlib, MIT: the tile patterns
"""
import math
import os
import re
import struct
import zlib
import numpy as np

MASK = 0xffffffff


# ---- images ---------------------------------------------------------------------------------
def _weights(n, m):
    """m x n matrix that resizes n pixels to m (Lanczos)."""
    k = max(n / m, 1.)
    x = ((np.arange(m) + .5) * n / m - .5)[:, None] - np.arange(-math.ceil(3 * k), n + math.ceil(3 * k))[None]
    w = np.where(np.abs(x) < 3 * k, np.sinc(x / k) * np.sinc(x / k / 3), 0)
    pad = math.ceil(3 * k)
    out = w[:, pad:pad + n].copy()          # pixels past the edge count as the edge pixel
    out[:, 0] += w[:, :pad].sum(1)
    out[:, -1] += w[:, pad + n:].sum(1)
    return (out / out.sum(1, keepdims=True)).astype(np.float32)


def resize(p, w, h):
    """p: float premultiplied (h, w, 4)."""
    if p.shape[1] != w:
        p = np.einsum('ij,hjc->hic', _weights(p.shape[1], w), p, optimize=True)
    if p.shape[0] != h:
        p = np.einsum('ij,jwc->iwc', _weights(p.shape[0], h), p, optimize=True)
    return p.clip(0, 1)


def _half(p):
    h, w = p.shape[:2]
    if h > 1:
        p = (p[0::2] + p[1::2]) / 2
    if w > 1:
        p = (p[:, 0::2] + p[:, 1::2]) / 2
    return p


def straight(p):
    """Premultiplied -> straight 0..255, with the nearest colours carried into the empty parts."""
    chain = [p]
    while max(chain[-1].shape[:2]) > 1:
        chain.append(_half(chain[-1]))
    rgb = None
    for q in reversed(chain):
        a = q[..., 3:]
        own = q[..., :3] / np.maximum(a, 1e-6)
        if rgb is None:
            rgb = own
        else:
            up = rgb.repeat(q.shape[0] // rgb.shape[0], 0).repeat(q.shape[1] // rgb.shape[1], 1)
            rgb = np.where(a > 1 / 512, own, up)
    return np.concatenate([rgb, p[..., 3:]], -1).clip(0, 1) * 255


def mips(pixels, w, h, n):
    """uint8 straight pixels -> n float levels 0..255, largest first. w and h are powers of two."""
    p = pixels.astype(np.float32) / 255
    p[..., :3] *= p[..., 3:]
    p = resize(p, w, h)
    out = []
    for _ in range(n):
        out.append(straight(p))
        p = _half(p)
    return out


# ---- BC7 ------------------------------------------------------------------------------------
# Mode 6: one colour line per 4 x 4 block, 16 steps, with alpha. Blocks it cannot match well
# get two colour lines instead: mode 1 (solid, 8 steps) or mode 7 (with alpha, 4 steps).
STEPS = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64], np.float32) / 64


def _ends(e):
    """Nearest 7 bit + shared low bit end colours."""
    best = None
    for bit in (0, 1):
        c = np.clip(np.rint((e - bit) / 2), 0, 127)
        v = c * 2 + bit
        err = ((v - e) ** 2).sum(-1, keepdims=True)
        if best is None:
            best, low = v, err
        else:
            best = np.where(err < low, v, best)
    return best


def _fit(px, v0, v1):
    d = v1 - v0
    t = ((px - v0[:, None]) * d[:, None]).sum(-1) / np.maximum((d * d).sum(-1), 1e-6)[:, None]
    i = np.clip(np.searchsorted((STEPS[1:] + STEPS[:-1]) / 2, t), 0, 15)
    w = STEPS[i][..., None]
    return i, ((px - v0[:, None] * (1 - w) - v1[:, None] * w) ** 2).sum((1, 2))


SHAPES = np.array([int(x, 16) for x in """cccc 8888 eeee ecc8 c880 feec fec8 ec80 c800 ffec fe80 e800 ffe8 ff00 fff0 f000 f710 008e 7100 08ce 008c 7310
3100 8cce 088c 3110 6666 366c 17e8 0ff0 718e 399c aaaa f0f0 5a5a 33cc 3c3c 55aa 9696 a55a 73ce 13c8 324c 3bdc 6996 c33c 9966 0660 0272 04e4 4e40 2720
c936 936c 39c6 639c 9336 9cc6 817e e718 ccf0 0fcc 7744 ee22""".split()])
SHAPES = (SHAPES[:, None] >> np.arange(16) & 1).astype(bool)        # which of 16 pixels use the second line
ANCHOR = np.array([int(x) for x in """15 15 15 15 15 15 15 15 15 15 15 15 15 15 15 15 15 2 8 2 2 8 8 15 2 8 2 2 8 8 2 2 15 15 6 8 2 8 15 15
2 8 2 2 2 15 15 6 6 2 6 8 15 15 2 2 15 15 15 15 15 2 2 15""".split()])


def _line(px, w, bits, shared, steps):
    """Fit one colour line to the pixels with w = 1 -> end codes, low bits, steps, errors per pixel."""
    top = (1 << bits) - 1

    def ends(e0, e1):
        best, err = None, None
        for p0, p1 in ((0, 0), (1, 1)) if shared else ((0, 0), (0, 1), (1, 0), (1, 1)):
            c, v = [], []
            for e, p in ((e0, p0), (e1, p1)):
                n = bits + 1
                q = np.clip(np.rint((e * ((1 << n) - 1) / 255 - p) / 2), 0, top)
                x = q.astype(np.int64) * 2 + p << 8 - n
                c.append(q)
                v.append((x | x >> n).astype(np.float32))
            r = ((v[0] - e0) ** 2).sum(-1) + ((v[1] - e1) ** 2).sum(-1)
            new = [c[0], c[1], np.full(len(r), p0), np.full(len(r), p1), v[0], v[1]]
            if best is None:
                best, err = new, r
            else:
                k = r < err
                best = [np.where(k[:, None] if a.ndim == 2 else k, a, b) for a, b in zip(new, best)]
                err = np.minimum(r, err)
        return best

    def fit(v0, v1):
        col = v0[:, None] * (1 - steps[:, None]) + v1[:, None] * steps[:, None]      # n, steps, channels
        d = ((px[:, :, None] - col[:, None]) ** 2).sum(-1)
        i = d.argmin(-1)
        return i, np.take_along_axis(d, i[..., None], -1)[..., 0] * w

    n = np.maximum(w.sum(1), 1)[:, None]
    mean = (px * w[..., None]).sum(1) / n
    d = (px - mean[:, None]) * w[..., None]
    v = np.linalg.eigh(np.einsum('nki,nkj->nij', d, d))[1][..., -1]
    t = np.einsum('nki,ni->nk', d, v)
    best = ends((mean + v * t.min(1)[:, None]).clip(0, 255), (mean + v * t.max(1)[:, None]).clip(0, 255))
    i, e = fit(best[4], best[5])
    for _ in range(2):
        b = steps[i]
        a = 1 - b
        aa, bb, ab = (a * a * w).sum(1), (b * b * w).sum(1), (a * b * w).sum(1)
        det = aa * bb - ab * ab
        ok = det > 1e-3
        det = np.where(ok, det, 1)[:, None]
        pa, pb = ((a * w)[..., None] * px).sum(1), ((b * w)[..., None] * px).sum(1)
        new = ends(((bb[:, None] * pa - ab[:, None] * pb) / det).clip(0, 255), ((aa[:, None] * pb - ab[:, None] * pa) / det).clip(0, 255))
        j, f = fit(new[4], new[5])
        k = ok & (f.sum(1) < e.sum(1))
        best = [np.where(k[:, None] if a.ndim == 2 else k, a, b) for a, b in zip(new, best)]
        i, e = np.where(k[:, None], j, i), np.where(k[:, None], f, e)
    return best, i, e


def _two_lines(px, mode):
    """-> low word, high word, error for blocks written with two colour lines."""
    bits, ib, shared, ch = (6, 3, True, 3) if mode == 1 else (5, 2, False, 4)
    steps = np.array([0, 9, 18, 27, 37, 46, 55, 64] if ib == 3 else [0, 21, 43, 64], np.float32) / 64
    q = px[..., :ch]
    rough = np.empty((len(q), 64), np.float32)           # what is left after the best line, for every shape
    pair = np.einsum('nki,nkj->nkij', q, q)
    for k, m in enumerate(SHAPES):
        left = 0
        for m in (m, ~m):
            c = q[:, m].sum(1)
            cov = pair[:, m].sum(1) - np.einsum('ni,nj->nij', c, c) / m.sum()
            left = left + np.maximum(np.einsum('nii->n', cov) - np.linalg.eigvalsh(cov)[:, -1], 0)
        rough[:, k] = left
    lo, hi, err = np.zeros(len(q), np.uint64), np.zeros(len(q), np.uint64), np.full(len(q), np.inf, np.float32)
    for shape in np.argsort(rough, 1)[:, :3].T:
        words = [np.zeros(len(q), np.uint64), np.zeros(len(q), np.uint64)]

        def put(v, at, words=words):
            v = v.astype(np.uint64)
            if at < 64:
                words[0] |= v << np.uint64(at)
                if at > 48:
                    words[1] |= v >> np.uint64(64 - at)
            else:
                words[1] |= v << np.uint64(at - 64)
        m = SHAPES[shape]
        parts, idx, e = [], np.zeros(m.shape, np.int64), 0
        for s, w in enumerate((~m, m)):
            b, i, f = _line(q, w.astype(np.float32), bits, shared, steps)
            first = np.zeros(len(q), int) if s == 0 else ANCHOR[shape]
            flip = i[np.arange(len(q)), first] >= 1 << ib - 1
            parts.append([np.where(flip[:, None], b[1], b[0]), np.where(flip[:, None], b[0], b[1]), np.where(flip, b[3], b[2]), np.where(flip, b[2], b[3])])
            idx = np.where(w, np.where(flip[:, None], (1 << ib) - 1 - i, i), idx)
            e = e + f.sum(1)
        put(np.full(len(q), 1 << mode), 0)
        at = mode + 1
        put(shape, at)
        at += 6
        for c in range(ch):
            for p in parts:
                for k in (0, 1):
                    put(p[k][:, c], at)
                    at += bits
        for p in parts:
            for k in (0,) if shared else (0, 1):
                put(p[2 + k], at)
                at += 1
        pos = np.full(len(q), at)
        for k in range(16):                              # the first pixel of each line saves one bit
            v = idx[:, k].astype(np.uint64)
            low = pos < 64
            words[0] |= np.where(low, v << (pos % 64).astype(np.uint64), np.uint64(0))
            words[1] |= np.where(low, np.where(pos > 60, v >> (64 - np.minimum(pos, 64)).clip(0, 63).astype(np.uint64), np.uint64(0)), v << (pos % 64).astype(np.uint64))
            pos = pos + ib - ((k == 0) | (k == ANCHOR[shape]))
        if shared:
            e = e + ((px[..., 3] - 255) ** 2).sum(1)
        k = e < err
        lo, hi, err = np.where(k, words[0], lo), np.where(k, words[1], hi), np.where(k, e, err)
    return lo, hi, err


def bc7(level):
    """float (h, w, 4) 0..255 -> (rows, columns, 16) uint8 blocks."""
    h, w = level.shape[:2]
    p = np.pad(level, ((0, -h % 4), (0, -w % 4), (0, 0)), mode='edge')
    rows, cols = p.shape[0] // 4, p.shape[1] // 4
    allpx = p.reshape(rows, 4, cols, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4).astype(np.float32)
    out = np.empty((len(allpx), 2), np.uint64)
    for s in range(0, len(allpx), 16384):
        px = allpx[s:s + 16384]
        mean = px.mean(1)
        d = px - mean[:, None]
        cov = np.einsum('nki,nkj->nij', d, d)
        v = cov[np.arange(len(px)), np.argmax(np.einsum('nii->ni', cov), 1)] + 1e-6
        for _ in range(8):
            v = v / np.maximum(np.abs(v).max(-1, keepdims=True), 1e-9)
            v = np.einsum('nij,nj->ni', cov, v) + 1e-9
        v /= np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)
        t = np.einsum('nki,ni->nk', d, v)
        v0, v1 = _ends((mean + v * t.min(1)[:, None]).clip(0, 255)), _ends((mean + v * t.max(1)[:, None]).clip(0, 255))
        i, err = _fit(px, v0, v1)
        for _ in range(2):                   # move the end colours to where the chosen steps want them
            b = STEPS[i]
            a = 1 - b
            aa, bb, ab = (a * a).sum(1), (b * b).sum(1), (a * b).sum(1)
            det = aa * bb - ab * ab
            ok = det > 1e-3
            det = np.where(ok, det, 1)[:, None]
            pa, pb = (a[..., None] * px).sum(1), (b[..., None] * px).sum(1)
            n0 = _ends(((bb[:, None] * pa - ab[:, None] * pb) / det).clip(0, 255))
            n1 = _ends(((aa[:, None] * pb - ab[:, None] * pa) / det).clip(0, 255))
            j, e = _fit(px, n0, n1)
            k = ok & (e < err)
            v0, v1, i, err = np.where(k[:, None], n0, v0), np.where(k[:, None], n1, v1), np.where(k[:, None], j, i), np.where(k, e, err)
        f = i[:, 0] >= 8                     # the first step is stored in 3 bits, so it must be under 8
        v0, v1, i = np.where(f[:, None], v1, v0), np.where(f[:, None], v0, v1), np.where(f[:, None], 15 - i, i)
        a, b, i = v0.astype(np.uint64), v1.astype(np.uint64), i.astype(np.uint64)
        bad = np.flatnonzero(err > 16 * 12)
        lo = np.full(len(px), 64, np.uint64)
        for ch in range(4):
            lo |= (a[:, ch] >> np.uint64(1)) << np.uint64(7 + 14 * ch)
            lo |= (b[:, ch] >> np.uint64(1)) << np.uint64(14 + 14 * ch)
        lo |= (a[:, 0] & np.uint64(1)) << np.uint64(63)
        hi = (b[:, 0] & np.uint64(1)) | i[:, 0] << np.uint64(1)
        for k in range(1, 16):
            hi |= i[:, k] << np.uint64(4 * k)
        if len(bad):
            solid = px[bad, :, 3].min(1) >= 254.5
            for mode, k in ((1, bad[solid]), (7, bad[~solid])):
                if len(k):
                    l2, h2, e2 = _two_lines(px[k], mode)
                    better = e2 < err[k]
                    lo[k[better]], hi[k[better]] = l2[better], h2[better]
        out[s:s + len(px), 0], out[s:s + len(px), 1] = lo, hi
    return out.astype('<u8').view(np.uint8).reshape(rows, cols, 16)


# ---- where every 4 x 4 block sits in the graphics card's memory ---------------------------------
# The 64 KB order was worked out from the game's own textures (VISE's table differs in bits 4 to 7).
TILE4K = [0, 0, 0, 0, -1, -2, 1, 2, -3, 3, -4, 4]
TILE64K = [0, 0, 0, 0, 1, -1, 2, -2, -3, 3, -4, 4, -5, 5, -6, 6]


def _bits(v, pattern, x):
    out = np.zeros_like(v)
    for bit, s in enumerate(pattern):
        if (s > 0) == x and s:
            out |= ((v >> (abs(s) - 1)) & 1) << bit
    return out


class Mips:
    """Block positions of every level of one 2D texture with 16 byte blocks."""

    def __init__(self, width, height, count, tile):
        pattern, side, tails = (TILE4K, 16, 8) if tile == 4096 else (TILE64K, 64, 12)
        bw, bh = (width + 3) // 4, (height + 3) // 4
        sizes = [(max(1, (bw + (1 << i) - 1) >> i), max(1, (bh + (1 << i) - 1) >> i)) for i in range(count)]
        tail = next((i for i, (w, h) in enumerate(sizes) if count > 1 and w <= side // 2 and h <= side and count - i <= tails), count)
        at, starts = tile if tail < count else 0, {}
        for i in reversed(range(tail)):
            starts[i] = at
            w, h = sizes[i]
            at += -(-w // side) * -(-h // side) * tile
        self.size, self.tile, self.starts, self.tail, self.where = at, tile, starts, tail, []
        for i, (w, h) in enumerate(sizes):
            x, y = np.arange(w), np.arange(h)
            if i < tail:
                base = starts[i] + ((y // side)[:, None] * -(-w // side) + (x // side)[None]) * tile
                x, y = x % side, y % side
            else:                            # the small levels share the first tile
                k = tails - 1 - (i - tail)
                place = 16 << k if k > 6 else k << 8
                x = x + 4 * sum(((place >> (9 + 2 * b)) & 1) << b for b in range(6))
                y = y + 4 * sum(((place >> (8 + 2 * b)) & 1) << b for b in range(6))
                base = 0
            self.where.append((base + (_bits(y, pattern, False)[:, None] | _bits(x, pattern, True)[None])) // 16)

    def tiled(self, levels):
        out = np.zeros((self.size // 16, 16), np.uint8)
        for at, q in zip(self.where, levels, strict=True):
            out[at] = q
        return out.tobytes()

    def level(self, data, i):
        return np.frombuffer(data, np.uint8)[:self.size].reshape(-1, 16)[self.where[i]]

    def pieces(self):
        """Fallback split: the small levels, then the large ones in pieces of up to 1 MB."""
        out = [self.tile] if self.starts and self.tail < len(self.where) or not self.starts else []
        ends = sorted(self.starts.values()) + [self.size]
        for a, b in zip(ends, ends[1:]):
            out += [min(1 << 20, b - o) for o in range(a, b, 1 << 20)]
        return out


# ---- texture stores -------------------------------------------------------------------------
def _off(w):
    return (w & 0xffffff) << 8


def _virt(w):
    return (w >> 30 & 0x3fffff) << 12


class Texture:
    def __init__(self, store, i):
        a, b, c = struct.unpack_from('<III', store.index, 16 + 16 * i)
        self.store, self.i, self.record = store, i, bytes(store.index[16 + 16 * i:32 + 16 * i])
        self.width, self.height, self.mips = (a & 0x3fff) + 1, (a >> 14 & 0x3fff) + 1, (a >> 28) + (b & 7)
        self.format, self.depth, self.kind, self.mode = b >> 3 & 0x7f, (b >> 10 & 0x7ff) + 1, b >> 21 & 3, b >> 23
        self.base = (c & 0x1fffff) << 12
        self.tile = 65536 if self.mode >> 1 & 15 == 0 else 4096

    @property
    def usable(self):
        flat = self.format in (98, 99) and self.depth == 1 and self.mode in (0, 4, 6)
        return flat and not (self.width & (self.width - 1) or self.height & (self.height - 1))

    def layout(self):
        return Mips(self.width, self.height, self.mips, self.tile)

    def encode(self, pixels):
        if not self.usable:
            raise ValueError('This game texture has a form ViceVinyl cannot write')
        return self.layout().tiled([bc7(q) for q in mips(pixels, self.width, self.height, self.mips)])

    def chunks(self):
        """The store's chunks that hold exactly this texture, or None."""
        words, size = self.store.words, self.layout().size
        k = self.store.starts.get(self.base)
        if k is None:
            return None
        e = k
        while e < len(words) - 1 and _virt(words[e]) < self.base + size:
            e += 1
        return range(k, e) if _virt(words[e]) == self.base + size else None

    def read(self):
        """The tiled bytes as the game has them."""
        out = b''
        for k in self.chunks() or ():
            w = self.store.words[k]
            raw = self.store.raw(k)
            codec = w >> 26 & 15
            if codec not in (0, 8):
                raise ValueError('packed with BCPack, which ViceVinyl does not read')
            out += raw if codec == 0 else zlib.decompress(raw)
        return out


class Store:
    def __init__(self, path):
        self.path = path
        with open(path, 'rb') as f:
            self.head = f.read(16)
            size = f.seek(0, 2)
            n, = struct.unpack_from('<I', self.head.ljust(16, b'\0'), 4)
            if self.head[:4] != b'RDS5' or not 3 <= n < 1 << 24 or size >= 1 << 32:
                raise ValueError('%s is not a texture store of the Xbox version' % os.path.basename(path))
            f.seek(16)
            self.words = struct.unpack('<%dQ' % n, f.read(8 * n))
            at = (self.words[0] & MASK) << 8
            f.seek(at)
            q = f.read(16)
            self.count, = struct.unpack_from('<I', q, 8)
            if q[:4] != b'ETPF' or self.count > 0xffff:
                raise ValueError('%s has no list of textures' % os.path.basename(path))
            self.index = q + f.read(24 * self.count)
        v = [_virt(w) for w in self.words[1:]]
        o = [_off(w) for w in self.words[1:]]
        if o[-1] != size or any(a >= b for a, b in zip(v, v[1:])) or any(a >= b for a, b in zip(o, o[1:])):
            raise ValueError('%s looks damaged' % os.path.basename(path))
        self.starts = {x: k + 1 for k, x in enumerate(v[:-1])}
        self.keys = {k: i for i, k in enumerate(struct.unpack_from('<%dQ' % self.count, self.index, 16 + 16 * self.count))}

    def __contains__(self, key):
        return key in self.keys

    def texture(self, key):
        return Texture(self, self.keys[key])

    def raw(self, k):
        w = self.words[k]
        with open(self.path, 'rb') as f:
            f.seek(_off(w))
            return f.read(_off(self.words[k + 1]) - _off(w) - (w >> 52))

    def write(self, path, edits):
        """A copy of the store with new tiled bytes for some textures. edits = {key: bytes}."""
        new = {}
        for key, data in edits.items():
            ks = self.texture(key).chunks()
            if not ks:
                raise ValueError('This texture shares its space with another one')
            at = 0
            for k in ks:
                n = _virt(self.words[k + 1]) - _virt(self.words[k])
                new[k] = zlib.compress(data[at:at + n], 9)
                at += n
            if at != len(data):
                raise ValueError('The new texture has the wrong size')
        words, tmp = list(self.words), path + '.part'
        with open(self.path, 'rb') as f, open(tmp, 'wb') as o:
            pos = _off(words[1])
            o.write(f.read(pos))
            k = 1
            while k < len(words) - 1:
                w = self.words[k]
                if k in new:
                    o.write(new[k])
                    end = pos + len(new[k])
                    pad = -end & 255
                    o.write(bytes(pad))
                    words[k] = (w & 0x000fffffc0000000) | pad << 52 | 8 << 26 | pos >> 8
                    pos, k = end + pad, k + 1
                    continue
                e = k                        # copy a run of unchanged chunks in one go
                while e < len(words) - 1 and e not in new:
                    words[e] = (self.words[e] & ~0xffffff) | (pos + _off(self.words[e]) - _off(w)) >> 8
                    e += 1
                f.seek(_off(w))
                left = _off(self.words[e]) - _off(w)
                pos += left
                while left:
                    b = f.read(min(left, 16 << 20))
                    if not b:
                        raise OSError('The game file ended early')
                    o.write(b)
                    left -= len(b)
                k = e
            if pos >= 1 << 32:
                raise ValueError('The rebuilt store is too large')
            words[-1] = (self.words[-1] & ~0xffffff) | pos >> 8
            o.seek(16)
            o.write(struct.pack('<%dQ' % len(words), *words))
        check = Store(tmp)
        if check.index != self.index or any(check.texture(k).read() != d for k, d in edits.items()):
            raise OSError('The rebuilt store did not read back as written')
        os.replace(tmp, path)


def write_dgtex(path, texture, key, data, pool):
    """A small file that replaces one texture while the game runs (VISE's vise-textures)."""
    ks, w = texture.chunks(), texture.store.words
    pieces = [_virt(w[k + 1]) - _virt(w[k]) for k in ks] if ks and len(ks) <= 32 else texture.layout().pieces()
    rel = pool.replace('/', '\\').encode('ascii')
    if sum(pieces) != len(data) or len(pieces) > 32 or len(rel) > 300:
        raise ValueError('This texture cannot be written as .dgtex')
    rec = bytearray(texture.record)
    struct.pack_into('<I', rec, 8, struct.unpack_from('<I', rec, 8)[0] & ~0x1fffff)
    h = bytearray(512)
    struct.pack_into('<4sIIIQ16sII%dI' % len(pieces), h, 0, b'DGTX', 2, 1, texture.tile, key, bytes(rec), len(data), len(pieces), *pieces)
    struct.pack_into('<H%ds' % len(rel), h, 176, len(rel), rel)
    with open(path, 'wb') as f:
        f.write(bytes(h) + data)


def dgtex_pool(path):
    """The game texture file a .dgtex belongs to, like data/ttdb/vehicles/x.ttpf, or '' if it cannot be read."""
    with open(path, 'rb') as f:
        h = f.read(512)
    if len(h) < 512 or h[:4] != b'DGTX':
        return ''
    n, = struct.unpack_from('<H', h, 176)
    return h[178:178 + n].decode('ascii', 'replace').replace('\\', '/') if n <= 300 else ''


# ---- decal positions ------------------------------------------------------------------------
PLACES = 'sticker_layout_presets'       # platform:/data/..., inside the game's data.rpf
GROUPS, LAYOUTS, NUMBERS = 0xb0dd20cb, 0xe2d9c73a, 0x11
SMALL = (('UVSet', 8), ('AspectRatio', 9), ('SizeCategory', 10), ('InternalLayer', 11))
HALF = ('ScaleX', 'ScaleY', 'TranslationX', 'TranslationY', 'Rotation')


def checksum(data):
    """Jenkins one-at-a-time over signed bytes. data: the whole file with both CHKS numbers zeroed."""
    h = 0x3fac7125
    for x in data:
        h = h + (x - 256 if x > 127 else x) & MASK
        h = h + (h << 10) & MASK
        h ^= h >> 6
    h = h + (h << 3) & MASK
    h ^= h >> 11
    return h + (h << 15) & MASK


class Places:
    """The game's list of decal positions: groups (presets) of layouts."""

    def __init__(self, data):
        self.data = d = bytearray(data)
        try:
            self._parse(d)
        except (struct.error, IndexError, KeyError):
            raise ValueError('This is not a list of decal positions') from None

    def _parse(self, d):
        at, self.sections = 0, {}
        while at + 8 <= len(d):
            n, = struct.unpack_from('>I', d, at + 4)
            if n < 8:
                raise ValueError('The list of decal positions is damaged')
            self.sections[bytes(d[at:at + 4])] = (at, n)
            at += n
        c, n = self.sections[b'CHKS']
        size, want = struct.unpack_from('>II', d, c + 8)
        blank = bytes(d[:c + 8]) + bytes(8) + bytes(d[c + 16:])
        if d[:4] != b'PSIN' or at != len(d) or size != len(d) or checksum(blank) != want:
            raise ValueError('The list of decal positions is damaged')
        table, at = [], 8
        while d[at + 8:at + 16] == b'\xaa' * 8:
            table.append(struct.unpack_from('<II', d, at))
            at += 16
        at, self.blocks = at + 15 & ~15, {}
        for i, (kind, n) in enumerate(table):
            self.blocks[kind] = (i, at, n)
            at = at + n + 15 & ~15
        self.records = {}
        i, g, n = self.blocks[GROUPS]
        li, l, ln = self.blocks[LAYOUTS]
        if self.blocks[NUMBERS][0] + 1 != li or i + 1 != self.blocks[NUMBERS][0]:
            raise ValueError('The list of decal positions has a new form')
        for p in range(g, g + n, 24):
            name, _, c, _, ref = struct.unpack_from('<IIIIQ', d, p)
            o = ref >> 20 & 0xfffffffff
            if c and ((ref & 0xfffff) != li + 1 or o + 40 * c > ln):
                raise ValueError('The list of decal positions has a new form')
            for q in range(l + o, l + o + 40 * c, 40):
                self.records.setdefault((name, struct.unpack_from('<I', d, q)[0]), []).append(q)

    def get(self, at):
        d = self.data
        c, _, ref = struct.unpack_from('<IIQ', d, at + 24)
        o = self.blocks[NUMBERS][1] + (ref >> 20 & 0xfffffffff)
        r = {k: d[at + o1] for k, o1 in SMALL}
        r.update(zip(HALF, struct.unpack_from('<5e', d, at + 12)))
        r['Indices'] = list(d[o:o + c])
        return r

    def edited(self, changes):
        """-> the new file. changes = {(preset, layout): values}; only the values given are changed."""
        d, extra = bytearray(self.data), b''
        i, num, n = self.blocks[NUMBERS]
        for key, v in changes.items():
            for at in self.records[key]:
                for k, o in SMALL:
                    if k in v:
                        d[at + o] = v[k]
                now = struct.unpack_from('<5e', d, at + 12)
                struct.pack_into('<5e', d, at + 12, *(v.get(k, x) for k, x in zip(HALF, now)))
                if 'Indices' in v and v['Indices'] != self.get(at)['Indices']:
                    struct.pack_into('<IIQ', d, at + 24, len(v['Indices']), len(v['Indices']), (n + len(extra)) << 20 | i + 1)
                    extra += bytes(v['Indices'])
        if extra:                            # new panel lists go behind the old ones; the rest moves down
            grown = (num + n + len(extra) + 15 & ~15) - (num + n + 15 & ~15)
            tail = num + n + 15 & ~15
            d[num + n:tail] = (extra + bytes(-(n + len(extra)) & 15))
            struct.pack_into('<I', d, 8 + 16 * i + 4, n + len(extra))
            struct.pack_into('>I', d, 4, self.sections[b'PSIN'][1] + grown)
        c = len(d) - self.sections[b'CHKS'][1] + 8
        struct.pack_into('>II', d, c, 0, 0)
        struct.pack_into('>II', d, c, len(d), checksum(d))
        return bytes(d)


def read_places(game):
    """Find the list in the user's own data.rpf. It is stored unencrypted, in zlib pieces of 64 KB."""
    path = os.path.join(game, 'data.rpf')
    with open(path, 'rb') as f:
        at, step = 0, 32 << 20
        while True:
            f.seek(at)
            b = f.read(step + 4096)
            if not b:
                break
            q = np.frombuffer(b, '>u2', count=len(b) // 2)[::8]
            for k in np.flatnonzero((q >> 8 == 0x78) & (q % 31 == 0)) * 16:
                if k >= step:
                    break
                try:
                    h = zlib.decompressobj().decompress(b[k:k + 4096], 12)
                except zlib.error:
                    continue
                if h[:4] == b'PSIN' and h[8:12] == struct.pack('<I', GROUPS):
                    f.seek(at + int(k))
                    return Places(_pieces(f.read(16 << 20)))
            at += step
    raise ValueError('The list of decal positions was not found in data.rpf')


def _pieces(b):
    out, at = bytearray(), 0
    while at < len(b) and len(out) < 64 << 20:
        z = zlib.decompressobj()
        try:
            p = z.decompress(b[at:at + 70000])
            at = len(b[:at + 70000]) - len(z.unused_data) if z.eof else at
        except zlib.error:
            p = b''
        if not z.eof:                        # a piece that did not get smaller is stored as it is
            p, at = b[at:at + 65536], at + 65536
        out += p
        at = at + 15 & ~15
        p = 0                                # does the file end inside what we have?
        while p + 8 <= len(out):
            tag, n = struct.unpack_from('>4sI', out, p)
            if n < 8 or not re.fullmatch(rb'[A-Z]{4}', tag):
                break
            if tag == b'CHKS' and p + n <= len(out):
                return bytes(out[:p + n])
            p += n
    raise ValueError('The list of decal positions could not be read')


def find_stores(game, keys):
    """-> {key: (store, path below the game folder)} for the textures found."""
    out, rel = {}, 'data/ttdb/vehicles'
    folder = os.path.join(game, *rel.split('/'))
    for n in sorted(os.listdir(folder)):
        if n.lower().endswith('.ttpf') and len(out) < len(keys):
            try:
                s = Store(os.path.join(folder, n))
            except ValueError:
                continue
            out.update({k: (s, rel + '/' + n) for k in keys if k in s})
    return out
