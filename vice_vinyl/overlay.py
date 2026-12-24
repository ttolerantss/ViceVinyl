"""What is drawn over the 3D view: the box around the selected decal, and what the mask tools show."""
import math
import bpy
import blf
import gpu
import numpy as np
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector
from . import car

EDGE, DARK, DIM = (.29, .62, 1, 1), (0, 0, 0, .55), (.29, .62, 1, .35)
PARTS = ('MOVE', 'NE', 'NW', 'SW', 'SE', 'E', 'N', 'W', 'S', 'TURN')
CORNERS = {'NE': (1, 1), 'NW': (-1, 1), 'SW': (-1, -1), 'SE': (1, -1)}
SIDES = {'E': (1, 0), 'N': (0, 1), 'W': (-1, 0), 'S': (0, -1)}
SPOT = {'NW': 0, 'N': 8, 'NE': 16, 'E': 24, 'SE': 32, 'S': 40, 'SW': 48, 'W': 56}       # places in Box.edge
_box = {'key': None, 'box': None}
state = {'tool': None, 'hot': None, 'handle': None}         # tool: function(context, region, view) drawn on top


class Box:
    """Where a decal sits in space: its middle, half its width, half its height and the way it faces."""

    def __init__(self, k, d):
        m = d.matrix()
        ids = None if d.all_body else d.panel_list()
        t = k.at(m, d.uvset, ids or None)
        self.ok = t is not None
        if not self.ok:
            return
        self.t, self.c, n = t, k.point(t, d.uvset, m[4:6]), k.patch(t, d.uvset)[0]
        r3, u3 = k.axes(t, d.uvset)
        J = np.stack([r3, u3], 1) @ np.linalg.pinv(np.stack(k.frame(t, d.uvset), 1))
        det = m[0] * m[3] - m[1] * m[2]
        right, up = np.array([m[3], -m[2]]) / det / 2, np.array([m[1], -m[0]]) / det / 2
        near = max(np.linalg.norm(J @ right), np.linalg.norm(J @ up)) + .05
        i = k.under(m, d.uvset, ids or None, bool(k.glass[t]), (self.c, near))
        i = i[k.N[i] @ n > .5]
        if len(i) > 8:              # a curved panel: take the average of what lies under the decal
            uv = k.uv[d.uvset][i].mean(1) - np.array(m[4:6])
            w = np.sqrt(k.area[i])[:, None]
            S = np.linalg.lstsq(np.concatenate([uv, np.ones((len(i), 1))], 1) * w, (k.C[i] - self.c) * w, rcond=None)[0]
            K = S[:2].T
            if all(.7 < np.linalg.norm(K @ q) / np.linalg.norm(J @ q) < 1.4 and (K @ q) @ (J @ q) > 0 for q in (right, up)):
                J = K
        self.x, self.y = J @ right, J @ up
        z = np.cross(self.x, self.y)
        z /= max(np.linalg.norm(z), 1e-9)
        self.n = z if z @ n > 0 else -z
        self.mirrored = bool(z @ n < 0)
        self.high = .12 + .2 * max(np.linalg.norm(self.x), np.linalg.norm(self.y))
        self.k = k
        self.edge = self.drape([(q, 1) for q in np.linspace(-1, 1, 17)[:-1]] + [(1, -q) for q in np.linspace(-1, 1, 17)[:-1]] + [(-q, -1) for q in np.linspace(-1, 1, 17)[:-1]] + [(-1, q) for q in np.linspace(-1, 1, 17)[:-1]])

    def flat(self, a, b):
        return self.c + self.x * a + self.y * b

    def drape(self, pts):
        """Points of the box laid on the bodywork."""
        k, n, deep = self.k, self.n, []
        P = [self.flat(a, b) for a, b in pts]
        for p in P:
            o, left, z = Vector(p + n * self.high), self.high * 2, np.nan
            for _ in range(8):              # look through handles and light bars
                hit, _n, t, l = k.tree.ray_cast(o, Vector(-n), left)
                if t is None:
                    break
                if k.usable[t] and k.N[t] @ n > .2:
                    z = (np.array(hit) - p) @ n
                    break
                o, left = hit - Vector(n) * 1e-4, left - l - 1e-4
            deep.append(z)
        deep = np.array(deep)
        if len(P) > 8:                      # a door gap is not worth a kink in the line
            ok = np.flatnonzero(deep == deep)
            if len(ok):                     # over a lamp or past an edge: carry on from the nearest bodywork
                deep = np.interp(np.arange(len(P)), ok, deep[ok], period=len(P))
                deep = np.median([np.roll(deep, i) for i in range(-2, 3)], 0)
                deep = np.mean([np.roll(deep, i) for i in range(-1, 2)], 0)
        return [p + n * (z + .003 if z == z else 0) for p, z in zip(P, deep)]


def box_of(scene):
    d, k = scene.livery.active(), car.get()
    if d is None or k is None or not d.image or d.all_body:
        return None
    key = d.matrix(), d.panels, d.uvset, id(k)
    if _box['key'] != key:
        _box['box'] = Box(k, d)
        _box['key'] = key
    return _box['box'] if _box['box'].ok else None


def faces(b, view):
    """Is this side of the car turned to the viewer?"""
    if view.is_perspective:
        eye = np.array(view.view_matrix.inverted().translation)
        return b.n @ (eye - b.c) > .08 * np.linalg.norm(eye - b.c)
    return b.n @ np.array(view.view_rotation @ Vector((0, 0, 1))) > .08


def flat(region, view, p):
    q = view3d_utils.location_3d_to_region_2d(region, view, Vector(p))
    return None if q is None else np.array(q)


def handles(b, region, view):
    """Screen positions of everything that can be grabbed."""
    s = bpy.context.preferences.system.ui_scale
    mid = flat(region, view, b.c)
    if mid is None:
        return None
    out = {}
    for name in SPOT:
        q = flat(region, view, b.edge[SPOT[name]])
        if q is None:
            return None
        e = q - mid
        l = np.linalg.norm(e)
        out[name] = q + (e / l * 7 * s if l > 1e-3 else 0)
    e = out['N'] - mid
    l = np.linalg.norm(e)
    e = e / l if l > 1e-3 else np.array([0., 1])
    out['TURN'] = out['N'] + e * 30 * s
    out['MOVE'] = mid
    return out


def grab(b, region, view, x, y):
    """Which part of the box is under the mouse."""
    H = handles(b, region, view)
    if not H:
        return None
    s, p = bpy.context.preferences.system.ui_scale, np.array([x, y], float)
    for names, r in ((('TURN',), 14), (CORNERS, 13), (SIDES, 11)):
        n = min(names, key=lambda q: np.linalg.norm(H[q] - p))
        if np.linalg.norm(H[n] - p) < r * s:
            return n
    q = np.array([H[n] for n in ('NE', 'NW', 'SW', 'SE')])
    e, g = np.roll(q, -1, 0) - q, p - q
    c = e[:, 0] * g[:, 1] - e[:, 1] * g[:, 0]
    return 'MOVE' if (c > 0).all() or (c < 0).all() else None


# ---- drawing
def lines(region, view, pts, colour, width, closed=False, flat_=False):
    P = [np.array(p, float) if flat_ else flat(region, view, p) for p in pts]
    if closed and P:
        P.append(P[0])
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    run = []
    gpu.state.blend_set('ALPHA')
    for p in P + [None]:
        if p is None:
            if len(run) > 1:
                sh.bind()
                sh.uniform_float('viewportSize', (region.width, region.height))
                sh.uniform_float('lineWidth', width * bpy.context.preferences.system.ui_scale)
                sh.uniform_float('color', colour)
                batch_for_shader(sh, 'LINE_STRIP', {'pos': [(q[0], q[1], 0) for q in run]}).draw(sh)
            run = []
        else:
            run.append(p)
    gpu.state.blend_set('NONE')


def blob(p, r, colour, corners=4):
    r *= bpy.context.preferences.system.ui_scale
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    a = [math.tau * (q + .5) / corners for q in range(corners)]
    ring = [(p[0] + r * math.cos(x), p[1] + r * math.sin(x)) for x in a]
    gpu.state.blend_set('ALPHA')
    sh.bind()
    sh.uniform_float('color', colour)
    batch_for_shader(sh, 'TRI_FAN', {'pos': ring}).draw(sh)
    gpu.state.blend_set('NONE')


def words(x, y, text, colour=(1, 1, 1, 1)):
    s = bpy.context.preferences.system.ui_scale
    blf.size(0, 12 * s)
    w, h = blf.dimensions(0, text)
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    sh.bind()
    sh.uniform_float('color', (0, 0, 0, .65))
    batch_for_shader(sh, 'TRI_FAN', {'pos': [(x - 5 * s, y - 5 * s), (x + w + 5 * s, y - 5 * s), (x + w + 5 * s, y + h + 5 * s), (x - 5 * s, y + h + 5 * s)]}).draw(sh)
    blf.color(0, *colour)
    blf.position(0, x, y, 0)
    blf.draw(0, text)


def triangles(view, k, tris, colour):
    """Fill part of the car with a colour."""
    p = (k.P[tris] + k.N[tris][:, None] * .003).reshape(-1, 3).astype(np.float32)
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    b = batch_for_shader(sh, 'TRIS', {'pos': p})

    def draw():
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('LESS_EQUAL')
        sh.bind()
        sh.uniform_float('color', colour)
        b.draw(sh)
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')
    return draw


def wanted(c):
    L = getattr(c.scene, 'livery', None)
    return bool(L and L.on and L.show_box and c.mode == 'OBJECT' and state['tool'] is None and car.host_group())


def draw_box(c, region, view):
    b = box_of(c.scene)
    if not b:
        return
    d = c.scene.livery.active()
    front = faces(b, view)
    lines(region, view, b.edge, DARK, 4.5, True)
    lines(region, view, b.edge, EDGE if front else DIM, 2, True)
    H = handles(b, region, view)
    if not H:
        return
    s = c.preferences.system.ui_scale
    if front:
        hot = state['hot']
        lines(region, view, [H['N'], H['TURN']], DARK, 4, flat_=True)
        lines(region, view, [H['N'], H['TURN']], EDGE, 1.5, flat_=True)
        for n in ('NE', 'NW', 'SW', 'SE', 'E', 'N', 'W', 'S', 'TURN'):
            r, k = (7, 16) if n == 'TURN' else (7, 4) if n in CORNERS else (5, 4)
            blob(H[n], r + 2, DARK, k)
            blob(H[n], r, (1, .75, .2, 1) if n == hot else (1, 1, 1, 1), k)
    low = min(H.values(), key=lambda p: p[1])
    words(H['MOVE'][0] - 40 * s, low[1] - 24 * s, d.name if front else d.name + ' (other side: press "Look at it")')


def on_view(*_):
    c = bpy.context
    if state['tool'] and state['tool'].get('solid'):
        state['tool']['solid']()


def on_pixel(*_):
    c = bpy.context
    region, view = c.region, c.region_data
    if not region or not view:
        return
    try:
        if state['tool']:
            state['tool']['flat'](c, region, view)
        elif wanted(c):
            draw_box(c, region, view)
    except Exception as x:              # a drawing error would repeat with every frame
        if state.get('said') != str(x):
            state['said'] = str(x)
            print('ViceVinyl, drawing:', x)


def redraw_views():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


# ---- grabbing the box with the mouse
class LV_GT_box(bpy.types.Gizmo):
    bl_idname = 'LV_GT_box'

    def draw(self, c):
        pass                    # drawn by draw_box, so it also shows while dragging

    def test_select(self, c, at):
        b = box_of(c.scene)
        view = c.region_data
        hit = grab(b, c.region, view, *at) if b and view and faces(b, view) else None
        if hit != state['hot']:
            state['hot'] = hit
            c.region.tag_redraw()
        return PARTS.index(hit) if hit else -1


class LV_GGT_box(bpy.types.GizmoGroup):
    bl_idname = 'LV_GGT_box'
    bl_label = 'Decal box'
    bl_space_type, bl_region_type = 'VIEW_3D', 'WINDOW'
    bl_options = {'PERSISTENT'}

    @classmethod
    def poll(cls, c):
        return wanted(c) and c.scene.livery.active() is not None

    def setup(self, c):
        g = self.gizmos.new('LV_GT_box')
        for i, n in enumerate(PARTS):
            g.target_set_operator('lv.drag', index=i).part = n
        g.use_draw_modal = False


def start():
    if bpy.app.background or state['handle']:
        return
    S = bpy.types.SpaceView3D
    state['handle'] = S.draw_handler_add(on_view, (), 'WINDOW', 'POST_VIEW'), S.draw_handler_add(on_pixel, (), 'WINDOW', 'POST_PIXEL')


def stop():
    for h in state['handle'] or ():
        bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
    state.update(handle=None, tool=None)


def forget():
    _box.update(key=None, box=None)


CLASSES = (LV_GT_box, LV_GGT_box)
