"""Finds its way around the car: which triangle, panel and decal-map spot is where."""
import math
import numpy as np
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from . import core

UVMAP = {2: 'UV1', 3: 'Livery', 4: 'UV3'}
HOST = 'PV Livery Sheets'
_cache = {'key': None, 'car': None}


def host_group():
    return bpy.data.node_groups.get(HOST)


def paintable(mat):
    return bool(mat and mat.node_tree and any(n.type == 'GROUP' and n.node_tree and n.node_tree.name == HOST for n in mat.node_tree.nodes))


def objects():
    return [o for o in bpy.context.scene.objects if o.type == 'MESH' and not o.hide_viewport and 'panel' in o.data.attributes and any(paintable(m) for m in o.data.materials)]


class Car:
    def __init__(self, obs):
        P, pan, N, mat, uv, names = [], [], [], [], {k: [] for k in UVMAP}, {}
        self.names, obj, poly = [o.name for o in obs], [], []
        self._area, self._idx, self._piece, self._gap, self._near = {}, {}, None, None, {}
        for o in obs:
            me = o.data
            me.calc_loop_triangles()
            n = len(me.loop_triangles)
            vi, li, mi = np.empty(n * 3, np.int32), np.empty(n * 3, np.int32), np.empty(n, np.int32)
            me.loop_triangles.foreach_get('vertices', vi)
            me.loop_triangles.foreach_get('loops', li)
            me.loop_triangles.foreach_get('material_index', mi)
            ok = np.array([paintable(m) for m in me.materials] or [False])[mi]
            vi, li = vi.reshape(-1, 3)[ok], li.reshape(-1, 3)[ok]
            at = np.empty(n, np.int32)
            me.loop_triangles.foreach_get('polygon_index', at)
            poly.append(at[ok])
            obj.append(np.full(len(vi), len(obj)))
            mat.append(np.array([names.setdefault(m.name if m else '', len(names)) for m in me.materials] or [0])[mi[ok]])
            co = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get('co', co)
            M = np.array(o.matrix_world)
            co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
            at = me.attributes['panel']
            pa = np.empty(len(at.data), np.float32)
            at.data.foreach_get('value', pa)
            if at.domain == 'FACE':
                pi = np.empty(n, np.int32)
                me.loop_triangles.foreach_get('polygon_index', pi)
                pa = pa[pi[ok]]
            else:
                pa = pa[vi[:, 0]]
            cn = np.empty(len(me.loops) * 3, np.float32)
            me.corner_normals.foreach_get('vector', cn)
            P.append(co[vi])
            N.append(cn.reshape(-1, 3)[li].mean(1) @ M[:3, :3].T)
            pan.append(np.rint(pa).astype(int))
            for k, name in UVMAP.items():
                q = np.zeros((len(vi), 3, 2), np.float32)
                if name in me.uv_layers:
                    w = np.empty(len(me.loops) * 2, np.float32)
                    me.uv_layers[name].uv.foreach_get('vector', w)
                    q = w.reshape(-1, 2)[li]
                    q[..., 1] = 1 - q[..., 1]
                uv[k].append(q)
        self.P = np.concatenate(P).astype(np.float64)
        self.N = np.concatenate(N)
        self.N /= np.maximum(np.linalg.norm(self.N, axis=1, keepdims=True), 1e-9)
        self.mat, self.obj, self.poly = np.concatenate(mat), np.concatenate(obj), np.concatenate(poly)
        p = np.concatenate(pan)
        self.glass = (p >= 221) & (p <= 236)
        self.panel = np.where(self.glass, p - 128, p)
        self.uv = {k: np.concatenate(v).astype(np.float64) for k, v in uv.items()}
        self.C = self.P.mean(1)
        self.reach = np.linalg.norm(self.P - self.C[:, None], axis=2).max(1)
        self.area = np.linalg.norm(np.cross(self.P[:, 1] - self.P[:, 0], self.P[:, 2] - self.P[:, 0]), axis=1) / 2
        self.ymid = (self.P[..., 1].min() + self.P[..., 1].max()) / 2
        self.ids = frozenset(int(i) for i in np.unique(self.panel))
        mid = (self.P.min((0, 1)) + self.P.max((0, 1))) / 2
        self.out = ((self.C - mid) * self.N).sum(1) > 0         # faces outwards; the game has inner layers too
        self.usable = (self._uv_area(3) > 1e-10) & (self.panel != 63) & (self.panel < 128)       # where a decal can show at all
        self.tree = BVHTree.FromPolygons(self.P.reshape(-1, 3).tolist(), np.arange(len(self.P) * 3).reshape(-1, 3).tolist(), epsilon=0)

    # -- one spot
    def bary(self, t, p):
        a, b, c = self.P[t]
        v0, v1, v2 = b - a, c - a, np.asarray(p) - a
        d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
        q = d00 * d11 - d01 * d01
        if q < 1e-18:
            return np.array([1 / 3] * 3)
        y, z = (d11 * d20 - d01 * d21) / q, (d00 * d21 - d01 * d20) / q
        return np.array([1 - y - z, y, z])

    def spot(self, t, p, uvset):
        return self.bary(t, p) @ self.uv[uvset][t]

    def on_map(self, t, uvset):
        q = self.uv[uvset][t]
        e, f = q[1] - q[0], q[2] - q[0]
        return abs(e[0] * f[1] - e[1] * f[0]) > 1e-10 and q.min() > -.02 and q.max() < 1.02

    def ray(self, origin, direction, uvset=3):
        """First spot along the ray that can carry a decal (so it looks through handles and light bars) -> (triangle, point) or None."""
        o, d = Vector(origin), Vector(direction).normalized()
        for _ in range(24):
            hit, _n, t, _d = self.tree.ray_cast(o, d)
            if t is None:
                return None
            if self.N[t] @ np.array(d) < 0 and self.panel[t] != 63 and self.panel[t] < 128 and self.on_map(t, uvset):
                return t, np.array(hit)
            o = hit + d * 1e-4
        return None

    def patch(self, t, uvset):
        """The surface around a triangle: (average normal, map->metres 3x2). One triangle alone can lie in a groove."""
        key = t, uvset
        if key not in self._near:
            if len(self._near) > 5000:
                self._near.clear()
            i, _q = self._map(uvset)
            i = i[(np.abs(self.C[i] - self.C[t]) < .12).all(1)]
            i = i[(self.panel[i] == self.panel[t]) & (self.N[i] @ self.N[t] > .5)]
            n, E = self.N[t], None
            if len(i) > 5:
                w = np.sqrt(self.area[i])[:, None]
                uv = self.uv[uvset][i].mean(1)
                A = np.concatenate([uv - uv.mean(0), np.ones((len(i), 1))], 1)
                S, _r, rank, _s = np.linalg.lstsq(A * w, self.C[i] * w, rcond=None)
                if rank == 3 and np.linalg.norm(A @ S - self.C[i], axis=1).mean() < .02:
                    E = S[:2].T
                    n = (self.N[i] * self.area[i][:, None]).sum(0)
                    n = n / np.linalg.norm(n)
            if E is None:
                e = np.stack([self.P[t][1] - self.P[t][0], self.P[t][2] - self.P[t][0]], 1)
                q = self.uv[uvset][t]
                E = e @ np.linalg.pinv(np.stack([q[1] - q[0], q[2] - q[0]], 1))
            self._near[key] = n, E
        return self._near[key]

    def axes(self, t, uvset=3):
        """Upright directions on the car at a triangle, seen from outside: (right, up)."""
        n = self.patch(t, uvset)[0]
        if abs(n[2]) > .75:         # bonnet, roof, boot: read from the nearer end of the car
            up = np.array([0, -1., 0]) if self.C[t][1] > self.ymid else np.array([0, 1., 0])
        else:
            up = np.array([0, 0, 1.])
        up = up - n * (up @ n)
        up /= np.linalg.norm(up)
        return np.cross(up, n), up

    def frame(self, t, uvset):
        """The same two directions on the decal map: metres->map 2-vectors."""
        right, up = self.axes(t, uvset)
        pin = np.linalg.pinv(self.patch(t, uvset)[1])
        return pin @ right, pin @ up

    def at(self, decal_m, uvset, panels):
        """Triangle under the middle of a decal (or the closest one it may cover)."""
        idx, q = self._map(uvset)
        if panels is not None:
            k = np.isin(self.panel[idx], list(panels))
            idx, q = idx[k], q[k]
        if not len(idx):
            return None
        q = q[:, :3]
        c = np.array(decal_m[4:6])
        e, f, g = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0], c - q[:, 0]
        d = e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]
        d = np.where(np.abs(d) < 1e-14, 1e-14, d)
        y, z = (g[:, 0] * f[:, 1] - g[:, 1] * f[:, 0]) / d, (e[:, 0] * g[:, 1] - e[:, 1] * g[:, 0]) / d
        inside = (y >= -1e-6) & (z >= -1e-6) & (y + z <= 1 + 1e-6)
        if inside.any():
            i = np.flatnonzero(inside)
            return int(idx[i[np.argmax(self.area[idx[i]] + 10 * self.out[idx[i]])]])
        return int(idx[np.argmin(np.linalg.norm(q.mean(1) - c, axis=1) + 10 * ~self.out[idx])])

    def point(self, t, uvset, uv):
        q = self.uv[uvset][t]
        M = np.stack([q[1] - q[0], q[2] - q[0]], 1)
        y, z = np.linalg.solve(M, np.asarray(uv) - q[0])
        return self.P[t][0] + y * (self.P[t][1] - self.P[t][0]) + z * (self.P[t][2] - self.P[t][0])

    # -- groups of triangles
    def allowed(self, panels, uvset):
        k = self._uv_area(uvset) > 1e-10
        if panels is not None:
            k = k & np.isin(self.panel, list(panels))
        return k

    def _uv_area(self, uvset):
        if uvset not in self._area:
            self._area[uvset] = self._flat_area(uvset)
        return self._area[uvset]

    def _flat_area(self, uvset):
        q = self.uv[uvset]
        e, f = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
        a = np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0])
        a[(q.min((1, 2)) < -.02) | (q.max((1, 2)) > 1.02)] = 0
        return a

    def under(self, m, uvset, panels=None, glass=None, near=None):
        """Triangles whose middle or a corner lies under the decal."""
        i, q = self._map(uvset)
        a, b = core.to_image(m, q[..., 0], q[..., 1])
        k = ((a > 0) & (a < 1) & (b > 0) & (b < 1)).any(1)
        i = i[k]
        k = np.ones(len(i), bool)
        if panels is not None:
            k &= np.isin(self.panel[i], list(panels))
        if glass is not None:
            k &= self.glass[i] == glass
        if near is not None:
            k &= np.linalg.norm(self.C[i] - near[0], axis=1) < near[1]
        return i[k]

    def _map(self, uvset):
        """Triangles with a place on the map, and their corners and middle there."""
        if uvset not in self._idx:
            i = np.flatnonzero(self._uv_area(uvset) > 1e-10)
            q = self.uv[uvset][i]
            self._idx[uvset] = i, np.concatenate([q, q.mean(1, keepdims=True)], 1)
        return self._idx[uvset]

    # -- areas
    def raster(self, tris, uvset, n, most=3_000_000):
        """Pixels of an n x n sheet covered by these triangles -> chunks of (triangle, y, x, corner weights)."""
        tris = np.asarray(tris)
        if not len(tris):
            return
        q = self.uv[uvset][tris] * n - .5
        lo = np.maximum(np.ceil(q.min(1) - 1e-6).astype(np.int64), 0)
        hi = np.minimum(np.floor(q.max(1) + 1e-6).astype(np.int64), n - 1)
        size = np.maximum(hi - lo + 1, 0)
        num = size[:, 0] * size[:, 1]
        keep = num > 0
        tris, q, lo, size, num = tris[keep], q[keep], lo[keep], size[keep], num[keep]
        cut = np.cumsum(num) // most
        for c in np.unique(cut):
            s = np.flatnonzero(cut == c)
            r = np.repeat(s, num[s])
            at = np.arange(len(r)) - np.repeat(np.cumsum(num[s]) - num[s], num[s])
            x, y = lo[r, 0] + at % size[r, 0], lo[r, 1] + at // size[r, 0]
            e, f = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
            d = e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]
            d = np.where(np.abs(d) < 1e-12, 1e-12, d)
            gx, gy = x - q[r, 0, 0], y - q[r, 0, 1]
            w1, w2 = (gx * f[r, 1] - gy * f[r, 0]) / d[r], (e[r, 0] * gy - e[r, 1] * gx) / d[r]
            k = (w1 >= -1e-9) & (w2 >= -1e-9) & (w1 + w2 <= 1 + 1e-9)
            w1, w2 = w1[k], w2[k]
            yield tris[r[k]], y[k], x[k], np.stack([1 - w1 - w2, w1, w2], 1)

    def gaps(self, n):
        """Parts of the sheet no bodywork uses."""
        if self._gap is None or self._gap.shape[0] != n:
            g = np.ones((n, n), bool)
            for _t, y, x, _w in self.raster(np.flatnonzero(self.usable), 3, n):
                g[y, x] = False
            self._gap = g
        return self._gap

    def pieces(self):
        """A number per triangle: connected faces of one panel and one material are one piece."""
        if self._piece is None:
            q = np.round(self.P.reshape(-1, 3) / 2e-4).astype(np.int64)
            _, key = np.unique(np.stack([self.panel, self.mat, self.glass], 1), axis=0, return_inverse=True)
            _, v = np.unique(np.concatenate([q, np.repeat(key.ravel(), 3)[:, None]], 1), axis=0, return_inverse=True)
            v = v.reshape(-1, 3)
            lab = np.arange(v.max() + 1)
            while True:
                new = lab.copy()
                np.minimum.at(new, v.ravel(), np.repeat(lab[v].min(1), 3))
                new = new[new]
                if (new == lab).all():
                    break
                lab = new
            self._piece = lab[v[:, 0]]
        return self._piece

    def panels_under(self, m, uvset, glass, near=None):
        t = self.under(m, uvset, None, glass, near)
        if not len(t):
            return []
        ids = np.unique(self.panel[t])
        ar = {int(i): self.area[t[self.panel[t] == i]].sum() for i in ids if i != 63 and i < 128}
        top = max(ar.values(), default=0)
        return sorted(i for i, x in ar.items() if x > .004 * top)

    # -- the other side
    def twin(self, t):
        """Mirror each triangle middle across the car -> (triangle, point) on the other side."""
        q, n = Vector(self.C[t]), self.N[t].copy()
        q.x, n[0] = -q.x, -n[0]
        best = None
        for loc, _nn, j, _d in self.tree.find_nearest_range(q, .012):
            s = float(self.N[j] @ n) - (.5 if self.glass[j] != self.glass[t] else 0)
            if best is None or s > best[0]:
                best = (s, j, loc)
        if best is None or best[0] < .5:
            return None
        return best[1], np.array(best[2])

    def twin_panels(self, panels, uvset):
        out = []
        for p in panels:
            idx = np.flatnonzero(self.allowed([p], uvset))
            c = {}
            for t in idx[np.argsort(-self.area[idx])][:60]:
                w = self.twin(t)
                if w:
                    j = int(self.panel[w[0]])
                    c[j] = c.get(j, 0) + self.area[t]
            if c:
                j = max(c, key=c.get)
                if j not in out:
                    out.append(j)
        return out

    def other_side(self, m, uvset, panels):
        """Map-to-map transform to the mirrored spot: (A 2x2, t) with new = A @ old + t, plus panels. None if nothing is there."""
        idx = self.under(m, uvset, panels)
        if len(idx) < 3:
            t = self.at(m, uvset, panels)
            if t is None:
                return None
            c = np.array(m[4:6])
            k = np.flatnonzero(self.allowed(panels, uvset))
            idx = k[np.argsort(np.linalg.norm(self.uv[uvset][k].mean(1) - c, axis=1))[:40]]
        if len(idx) > 500:
            idx = idx[np.argsort(-self.area[idx])][:500]
        A, B, W = [], [], []
        for t in idx:
            w = self.twin(t)
            if w and self.on_map(w[0], uvset):
                A.append(self.uv[uvset][t].mean(0))
                B.append(self.spot(w[0], w[1], uvset))
                W.append(self.area[t])
        if len(A) < 3:
            return None
        A, B, W = np.array(A), np.array(B), np.sqrt(np.array(W))
        k = np.ones(len(A), bool)
        X = np.concatenate([A, np.ones((len(A), 1))], 1)
        for _ in range(12):             # keep the largest patch that moves as one piece
            S = np.linalg.lstsq(X[k] * W[k, None], B[k] * W[k, None], rcond=None)[0]
            r = np.linalg.norm(X @ S - B, axis=1)
            lim = max(.0015, 2 * np.median(r))
            n = r <= lim
            if n.sum() < 3 or (n == k).all():
                break
            k = n
        return S[:2].T, S[2], self.twin_panels(panels, uvset)


def get(fresh=False):
    obs = objects()
    if not obs:
        return None
    key = tuple((o.name, o.data.name, len(o.data.vertices)) for o in obs)
    if fresh or _cache['key'] != key:
        _cache['key'], _cache['car'] = key, Car(obs)
    return _cache['car']


def forget():
    _cache['key'] = _cache['car'] = None


# ---- placing ---------------------------------------------------------------------------------
def upright(car, t, uvset, turn=0., mirrored=False):
    """Rotation and flip sign that make an image read upright at triangle t, turned by `turn` degrees clockwise on the car."""
    r, u = car.frame(t, uvset)
    a = math.radians(turn)
    right, up = r * math.cos(a) - u * math.sin(a), u * math.cos(a) + r * math.sin(a)
    up = up / np.linalg.norm(up)
    rot = math.degrees(math.atan2(-up[0], -up[1]))
    g = np.array([math.cos(math.radians(rot)), -math.sin(math.radians(rot))])
    f = 1. if g @ right > 0 else -1.
    return core.wrap_angle(rot), -f if mirrored else f


def reading(car, t, uvset, m):
    """The reverse: how an existing decal sits on the car -> (turn, mirrored)."""
    r, u = car.frame(t, uvset)
    d = m[0] * m[3] - m[1] * m[2]
    au, bu = np.array([m[3], -m[2]]) / d, np.array([-m[1], m[0]]) / d      # map direction of image-right, image-down
    F = np.linalg.pinv(np.stack([r, u], 1))
    right, up = F @ au, F @ -bu
    return math.degrees(math.atan2(up[0], up[1])), float(np.linalg.det(np.stack([right, up], 1))) < 0


def metres(car, t, uvset, m):
    """Size of a decal on the car, in metres."""
    r, u = car.frame(t, uvset)
    F = np.linalg.pinv(np.stack([r, u], 1))
    d = m[0] * m[3] - m[1] * m[2]
    return float(np.linalg.norm(F @ (np.array([m[3], -m[2]]) / d))), float(np.linalg.norm(F @ (np.array([-m[1], m[0]]) / d)))


# ---- names for the game's panel numbers ---------------------------------------------------------
GROUPS = [('Bonnet', [0, 1]), ('Boot / tailgate', [6, 7, 8, 9, 10, 11]), ('Left doors', [24, 25, 28, 29]), ('Right doors', [32, 33, 36, 37]), ('Left front wing', [83, 68]), ('Right front wing', [87, 70]), ('Left rear wing', [71]), ('Right rear wing', [77]), ('Left sill', [58]), ('Right sill', [60]), ('Front bumper', [12, 13, 14, 15]), ('Rear bumper', [18, 19, 20, 21, 22, 23]), ('Roof and pillars', [50, 51, 52, 53, 54, 55, 56, 57]), ('Roof edges', [67, 69]), ('Grille', [44, 45]), ('Mirrors', [91, 92]), ('Windscreen', [93, 94]), ('Rear window', [97, 98]), ('Left side windows', [101, 103, 104]), ('Right side windows', [105, 107, 108])]
SINGLE = {0: 'Bonnet, left', 1: 'Bonnet, right', 6: 'Tailgate upper, left', 7: 'Tailgate upper, right', 8: 'Tailgate lower, left', 9: 'Tailgate lower, right', 10: 'Extra boot panel', 11: 'Extra boot panel', 24: 'Front left door', 25: 'Front left door, lower', 28: 'Rear left door', 29: 'Rear left door, lower', 32: 'Front right door', 33: 'Front right door, lower', 36: 'Rear right door', 37: 'Rear right door, lower', 44: 'Grille, left', 45: 'Grille, right', 58: 'Left sill', 68: 'Behind left front wheel', 70: 'Behind right front wheel', 60: 'Right sill', 67: 'Roof edge, left', 69: 'Roof edge, right', 71: 'Left rear wing', 77: 'Right rear wing', 83: 'Left front wing', 87: 'Right front wing', 91: 'Left mirror', 92: 'Right mirror', 93: 'Windscreen, left half', 94: 'Windscreen, right half', 97: 'Rear window, left half', 98: 'Rear window, right half', 101: 'Front left window', 103: 'Rear left window', 104: 'Rear left quarter window', 105: 'Front right window', 107: 'Rear right window', 108: 'Rear right quarter window'}


def panel_name(p):
    if p in SINGLE:
        return SINGLE[p]
    return next((g for g, ids in GROUPS if p in ids), 'Other part')


def describe(ids):
    left, out = list(ids), []
    for g, k in GROUPS:
        if any(i in left for i in k):
            out.append(g)
            left = [i for i in left if i not in k]
    return ', '.join(out + ['part %d' % i for i in left]) or 'nothing'


def ids_on_car():
    c = _cache['car']
    return None if c is None else c.ids


def panel_maps(c, uvset, n=2048):
    """Fallback when no library is present: draw the panels of the visible car into bit maps."""
    out = {}
    ok = np.flatnonzero(c.allowed(None, uvset))
    for t, y, x, _w in c.raster(ok, uvset, n):
        p = c.panel[t]
        for i in np.unique(p):
            k = p == i
            out.setdefault(int(i), np.zeros((n, n), bool))[y[k], x[k]] = True
    return {k: np.packbits(v, axis=-1) for k, v in out.items()}
