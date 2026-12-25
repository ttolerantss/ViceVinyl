"""Buttons and mouse tools for masks."""
import math
import time
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty
from bpy_extras import view3d_utils
from . import car, core, data, masks, overlay

FLIP = np.array([-1., 1, 1])
RED = (1, .05, .1, .55)


def lv(c):
    return c.scene.livery


class Need:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and lv(c).active_mask() is not None


def new_mask(L):
    m = L.masks.add()
    m.uid = max([x.uid for x in L.masks] + [0]) + 1
    used = {x.name for x in L.masks}
    m.name = next(n for n in ('Mask %d' % i for i in range(1, 99)) if n not in used)
    L.mask_index = len(L.masks) - 1
    return m


# ---- areas of the car, as sheet pixels
def usable(k, tris):
    tris = np.asarray(tris, int)
    return tris[k.usable[tris]]


def fill(a, k, tris, value, test=None):
    """Set the sheet pixels of these triangles; test(points on the car) can leave some out."""
    for t, y, x, w in k.raster(usable(k, tris), 3, masks.SIZE):
        if test is not None:
            q = test((w[:, :, None] * k.P[t]).sum(1))
            y, x = y[q], x[q]
        a[y, x] = value


def twin_of(k, t, p):
    """The same spot on the other side of the car."""
    q, n, best = p * FLIP, k.N[t] * FLIP, None
    for loc, _n, j, _d in k.tree.find_nearest_range(q.tolist(), .02):
        if k.usable[j] and k.glass[j] == k.glass[t]:
            s = float(k.N[j] @ n)
            if best is None or s > best[0]:
                best = s, j, np.array(loc)
    return best[1:] if best and best[0] > .5 else None


def piece(k, t, everywhere):
    """The part a triangle belongs to, or everything made of the same material."""
    return np.flatnonzero(k.usable & ((k.mat == k.mat[t]) if everywhere else (k.pieces() == k.pieces()[t])))


def dab(a, k, p, n, r, value):
    """One round brush mark on the car."""
    i = np.flatnonzero(k.usable)
    i = i[np.linalg.norm(k.C[i] - p, axis=1) < r + k.reach[i]]
    i = i[k.N[i] @ n > .1]
    fill(a, k, i, value, lambda q: ((q - p) ** 2).sum(1) < r * r)


def inside(poly, q):
    """Which screen points lie in the shape."""
    out = np.zeros(len(q), bool)
    for (x0, y0), (x1, y1) in zip(poly, np.roll(poly, -1, 0)):
        k = (y0 > q[:, 1]) != (y1 > q[:, 1])
        out[k] ^= q[k, 0] < (x1 - x0) * (q[k, 1] - y0) / (y1 - y0) + x0
    return out


def project(M, w, h, p):
    q = np.concatenate([p, np.ones((len(p), 1))], 1) @ M.T
    z = np.where(q[:, 3] > 1e-6, q[:, 3], np.nan)
    return np.stack([(q[:, 0] / z + 1) * w / 2, (q[:, 1] / z + 1) * h / 2], 1)


def shape(a, k, poly, M, w, h, eye, ahead, flip, value):
    """Fill what can be seen inside a shape drawn on the screen. flip: the mirror image of it. -> triangles with their middle in it"""
    f = FLIP if flip else np.ones(3)
    i = np.flatnonzero(k.usable)
    to = (eye - k.C[i] * f) if eye is not None else np.repeat(-ahead[None], len(i), 0)
    i = i[((k.N[i] * f) * to).sum(1) > 0]
    q = project(M, w, h, (k.P[i] * f).reshape(-1, 3)).reshape(-1, 3, 2)
    poly = np.asarray(poly, float)
    with np.errstate(invalid='ignore'):
        i = i[((q.max(1) >= poly.min(0)) & (q.min(1) <= poly.max(0))).all(1)]
    seen = []
    for t in i:
        n = k.N[t] * f
        for p in (k.C[t], *(k.P[t] * .8 + k.C[t] * .2)):
            p = p * f
            d = (eye - p) if eye is not None else -ahead * 20
            l = np.linalg.norm(d)
            if k.tree.ray_cast((p + n * .004 + d / l * .004).tolist(), (d / l).tolist(), l)[2] is None:
                seen.append(t)
                break
    fill(a, k, seen, value, lambda p: inside(poly, project(M, w, h, p * f)))
    seen = np.array(seen, int)
    return seen[inside(poly, project(M, w, h, k.C[seen] * f))]


# ---- the area of one decal
def picked(c, k):
    """Triangles of the faces selected in Edit Mode. Leaves Edit Mode for a moment: only then the selection can be read."""
    obs = {o.name for o in c.objects_in_mode}
    bpy.ops.object.mode_set(mode='OBJECT')
    t = []
    for i, n in enumerate(k.names):
        if n in obs:
            me = bpy.data.objects[n].data
            s = np.empty(len(me.polygons), bool)
            me.polygons.foreach_get('select', s)
            j = np.flatnonzero(k.obj == i)
            t.append(j[s[k.poly[j]]])
    return usable(k, np.concatenate(t)) if t else np.empty(0, int)


def own_area(L, d, only):
    """The mask with this decal's own area, made if needed -> (mask, is it new) or None if there is no room.
    only: a new one starts with nothing allowed, else with everything. Shared with another decal: gets its own copy."""
    m = L.area_of(d)
    shared = m is not None and any(x.area == m.uid and x.as_pointer() != d.as_pointer() for x in L.decals)
    if m is not None and not shared:
        L.mask_index = next(i for i, x in enumerate(L.masks) if x.uid == m.uid)
        return m, False
    if len(L.masks) >= masks.MOST:
        return None
    old = (m.bits, m.invert, m.on) if m is not None else ('', only, True)
    with data.hold():
        m = new_mask(L)
        m.name, m.own = 'Area: ' + d.name, True
        m.bits, m.invert, m.on = old
        d.area = m.uid
    return m, True


def tidy(a, k):
    return masks.grow(a & ~k.gaps(masks.SIZE), k)


def allow(d, k, tris):
    """Switch on the panels these triangles are on."""
    now = d.panel_list()
    new = sorted(set(k.panel[tris].tolist()) - set(now))
    if new and not d.all_body:
        d.set_panels(now + new)


def mirror_area(L, d, k):
    """After a copy to the other side: the area it shares with the first decal gets the same shape there."""
    m = L.area_of(d)
    if m is None:
        return
    a, new = masks.area(m), masks.area(m).copy()
    h = a.astype(np.float32)
    tris = np.flatnonzero(k.usable & (np.isin(k.panel, d.panel_list()) if not d.all_body else True))
    twin = np.full(len(k.P), -1)
    for t in tris:
        w = twin_of(k, t, k.C[t])
        if w:
            twin[t] = w[0]
    tris = tris[twin[tris] >= 0]
    for t, y, x, w in k.raster(tris, 3, masks.SIZE):
        j = twin[t]
        p, A = (w[:, :, None] * k.P[t]).sum(1) * FLIP, k.P[j]
        e, f, g = A[:, 1] - A[:, 0], A[:, 2] - A[:, 0], p - A[:, 0]
        ee, ef, ff, ge, gf = ((q * r).sum(1) for q, r in ((e, e), (e, f), (f, f), (g, e), (g, f)))
        det = np.maximum(ee * ff - ef * ef, 1e-18)
        b, c = ((ff * ge - ef * gf) / det).clip(-1, 2), ((ee * gf - ef * ge) / det).clip(-1, 2)
        uv = (np.stack([1 - b - c, b, c], 1)[:, :, None] * k.uv[3][j]).sum(1)
        new[y, x] |= core.look(h, uv[:, 0], uv[:, 1]) > .5
    m.bits = masks.pack(tidy(new, k))


class Area:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and lv(c).active() is not None


class LV_OT_area_edit(Area, bpy.types.Operator):
    bl_idname = 'lv.area_edit'
    bl_label = 'Select faces'
    bl_description = "Open the bodywork in Blender's Edit Mode, to select faces with its own tools (box, circle, linked...)"

    @classmethod
    def poll(cls, c):
        return super().poll(c) and c.mode == 'OBJECT'

    def execute(self, c):
        k = car.get()
        obs = [bpy.data.objects[n] for i, n in enumerate(k.names) if (k.usable & (k.obj == i)).any()]
        obs = [o for o in obs if o.visible_get() and not o.hide_select and o.library is None]
        if not obs:
            self.report({'WARNING'}, 'The bodywork is hidden or cannot be selected')
            return {'CANCELLED'}
        bpy.ops.object.select_all(action='DESELECT')
        for o in obs:
            o.select_set(True)
        c.view_layer.objects.active = obs[0]
        bpy.ops.object.mode_set(mode='EDIT')
        c.tool_settings.mesh_select_mode = (False, False, True)
        bpy.ops.mesh.select_all(action='DESELECT')
        lv(c).on = True
        return {'FINISHED'}


class LV_OT_area_done(bpy.types.Operator):
    bl_idname = 'lv.area_done'
    bl_label = 'Done'
    bl_description = 'Leave Edit Mode'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        return c.mode == 'EDIT_MESH'

    def execute(self, c):
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.select_all(action='DESELECT')
        return {'FINISHED'}


class LV_OT_area_faces(Area, bpy.types.Operator):
    bl_idname = 'lv.area_faces'
    bl_label = 'Use selected faces'
    mode: EnumProperty(items=[('ONLY', 'Show only on these', ''), ('ADD', 'Add these', ''), ('CUT', 'Cut these out', '')])

    @classmethod
    def poll(cls, c):
        if c.mode != 'EDIT_MESH':
            cls.poll_message_set('Press "Select faces" first')
            return False
        return super().poll(c)

    @classmethod
    def description(cls, c, p):
        return {'ONLY': 'The selected decal shows on these faces and nowhere else', 'ADD': 'The selected decal may also show on these faces', 'CUT': 'The selected decal does not show on these faces'}[p.mode]

    def execute(self, c):
        L, k = lv(c), car.get()
        d, t, why, n = L.active(), picked(c, k), '', 0
        if not len(t):
            why = 'Select some faces that can carry a decal first'
        elif self.mode != 'ADD' or L.area_of(d) is not None:
            r = own_area(L, d, self.mode == 'ONLY')
            if r is None:
                why = 'There is room for %d masks and areas. Delete one first' % masks.MOST
            else:
                m = r[0]
                a = np.zeros((masks.SIZE,) * 2, bool) if self.mode == 'ONLY' else masks.area(m).copy()
                with data.hold():
                    if self.mode == 'ONLY':
                        m.invert = True
                    fill(a, k, t, (self.mode != 'CUT') == m.invert)
                    m.on, m.bits = True, masks.pack(tidy(a, k))
        if not why:
            n = len(t)
            if self.mode == 'ONLY' and not d.all_body:
                d.set_panels(sorted(set(k.panel[t].tolist())))
            elif self.mode == 'ADD':
                allow(d, k, t)
        bpy.ops.object.mode_set(mode='EDIT')
        if n:
            bpy.ops.mesh.select_all(action='DESELECT')
        data.redraw(c.scene)
        if why:
            self.report({'WARNING'}, why)
            return {'CANCELLED'}
        self.report({'INFO'}, '%s: %d faces' % (d.name, n))
        return {'FINISHED'}


class LV_OT_area_clear(Area, bpy.types.Operator):
    bl_idname = 'lv.area_clear'
    bl_label = 'Whole panels again'
    bl_description = "Forget this decal's own area"

    def execute(self, c):
        L = lv(c)
        with data.hold():
            L.active().area = 0
            L.drop_areas()
        data.redraw(c.scene)
        return {'FINISHED'}


# ---- list
class LV_OT_mask_add(bpy.types.Operator):
    bl_idname = 'lv.mask_add'
    bl_label = 'New mask'
    bl_description = 'An empty mask. Then pick parts, paint, or draw a shape'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and len(lv(c).masks) < masks.MOST

    def execute(self, c):
        new_mask(lv(c))
        data.redraw(c.scene)
        return {'FINISHED'}


class LV_OT_mask_delete(Need, bpy.types.Operator):
    bl_idname = 'lv.mask_delete'
    bl_label = 'Delete mask'

    def execute(self, c):
        L = lv(c)
        u = L.active_mask().uid
        with data.hold():
            for d in L.decals:
                if d.area == u:
                    d.area = 0
                d.free = ','.join(x for x in d.free.split(',') if x and x != str(u))        # the number may be used again
            L.masks.remove(L.mask_index)
            L.mask_index = max(0, min(L.mask_index, len(L.masks) - 1))
        data.redraw(c.scene)
        return {'FINISHED'}


class LV_OT_mask_clear(Need, bpy.types.Operator):
    bl_idname = 'lv.mask_clear'
    bl_label = 'Empty this mask'

    def execute(self, c):
        lv(c).active_mask().bits = ''
        return {'FINISHED'}


class LV_OT_mask_use(Need, bpy.types.Operator):
    bl_idname = 'lv.mask_use'
    bl_label = 'Use mask'
    bl_description = 'Which decals this mask cuts'
    mode: EnumProperty(items=[('TOGGLE', 'Selected decal', ''), ('ALL', 'Every decal', ''), ('ONLY', 'Only the selected decal', '')])

    def execute(self, c):
        L = lv(c)
        m, a = L.active_mask(), L.index
        for i, d in enumerate(L.decals):
            if self.mode == 'ALL':
                d.use_mask(m.uid, True)
            elif self.mode == 'ONLY':
                d.use_mask(m.uid, i == a)
            elif i == a:
                d.use_mask(m.uid, not d.uses(m.uid))
        return {'FINISHED'}


class LV_OT_mask_faces(bpy.types.Operator):
    bl_idname = 'lv.mask_faces'
    bl_label = 'Selected faces'
    bl_description = 'Add the faces you selected in Edit Mode to the mask'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        if c.mode != 'EDIT_MESH':
            cls.poll_message_set('Select faces in Edit Mode first')
            return False
        return car.host_group() is not None

    def execute(self, c):
        L, k = lv(c), car.get()
        t = picked(c, k)
        if len(t):
            m = L.active_mask() or new_mask(L)
            a = masks.area(m).copy()
            fill(a, k, t, True)
            if L.mask_both:
                w = [twin_of(k, q, k.C[q]) for q in t]
                fill(a, k, [q[0] for q in w if q], True)
            m.bits = masks.pack(masks.grow(a, k))
        bpy.ops.object.mode_set(mode='EDIT')
        data.redraw(c.scene)
        if not len(t):
            self.report({'WARNING'}, 'None of the selected faces can carry a decal')
            return {'CANCELLED'}
        self.report({'INFO'}, '%d faces masked' % len(t))
        return {'FINISHED'}


# ---- mouse tools
class Tool:
    """Shared part of the mouse tools: a live copy of the mask that is stored at the end."""
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}
    hint = ''

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and c.mode == 'OBJECT' and (lv(c).active_mask() is not None or len(lv(c).masks) < masks.MOST)

    def invoke(self, c, e):
        if not c.area or c.area.type != 'VIEW_3D':
            return {'CANCELLED'}
        L = lv(c)
        self.area = c.area
        self.region = next(r for r in c.area.regions if r.type == 'WINDOW')
        self.view = c.area.spaces.active.region_3d
        self.k, self.m_new = car.get(), L.active_mask() is None
        m = new_mask(L) if self.m_new else L.active_mask()
        self.bits = masks.area(m).copy()
        masks.live.update(uid=m.uid, bits=self.bits, n=0)
        self.shown, L.show_mask, L.on = L.show_mask, True, True
        self.last, self.late, self.value, self.xy = 0., False, True, None
        self.back = []
        overlay.state['tool'] = {'flat': self.on_top}
        self.begin(c)
        data.redraw(c.scene)
        c.workspace.status_text_set(self.hint + '   |   Ctrl + Z: step back   |   Enter or right click: done   Esc: cancel')
        c.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def begin(self, c):
        pass

    def fresh(self, c, now=False):
        """Show the change on the car, not more often than the graphics card likes."""
        t = time.time()
        if not now and t - self.last < .07:
            self.late = True
            return
        masks.live['n'] += 1
        masks.draw(c.scene)
        self.last, self.late = time.time(), False
        self.area.tag_redraw()

    def keep(self):
        self.back = self.back[-15:] + [np.packbits(self.bits, axis=-1)]

    def undo(self, c):
        if self.back:
            self.bits[:] = np.unpackbits(self.back.pop(), axis=-1).astype(bool)
            self.fresh(c, True)

    def end(self, c, keep):
        L = lv(c)
        m = next((x for x in L.masks if x.uid == masks.live['uid']), None)
        bits = masks.pack(masks.grow(self.bits, self.k)) if keep else None
        masks.live.update(uid=None, bits=None)
        if m is not None and keep:
            m.bits = bits
        elif m is not None and self.m_new:
            L.masks.remove(list(x.uid for x in L.masks).index(m.uid))
            L.mask_index = max(0, len(L.masks) - 1)
        overlay.state['tool'] = None
        L.show_mask = self.shown
        c.workspace.status_text_set(None)
        c.window.cursor_modal_restore()
        data.redraw(c.scene)
        self.area.tag_redraw()
        return {'FINISHED'} if keep else {'CANCELLED'}

    def outside(self, e):
        """The mouse is over the side panel or another part of the window."""
        x, y = e.mouse_x, e.mouse_y
        for r in self.area.regions:
            if r.type != 'WINDOW' and r.width > 1 and r.height > 1 and r.x <= x < r.x + r.width and r.y <= y < r.y + r.height:
                return True
        r = self.region
        return not (r.x <= x < r.x + r.width and r.y <= y < r.y + r.height)

    def hit(self, x, y):
        p = x, y
        h = self.k.ray(view3d_utils.region_2d_to_origin_3d(self.region, self.view, p), view3d_utils.region_2d_to_vector_3d(self.region, self.view, p))
        return h

    def modal(self, c, e):
        self.area.tag_redraw()
        self.xy = e.mouse_x - self.region.x, e.mouse_y - self.region.y
        if e.type == 'ESC' and e.value == 'PRESS':
            return self.end(c, False)
        if e.type in {'RET', 'NUMPAD_ENTER'} and e.value == 'PRESS' or e.type == 'RIGHTMOUSE' and e.value == 'PRESS':
            r = self.finish(c)
            return r or self.end(c, True)
        if e.type == 'Z' and e.ctrl:
            if e.value == 'PRESS':
                self.undo(c)
            return {'RUNNING_MODAL'}
        if e.type == 'LEFTMOUSE' and e.value == 'PRESS' and self.outside(e):
            self.end(c, True)
            return {'FINISHED', 'PASS_THROUGH'}
        r = self.event(c, e)
        if self.late and e.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'LEFTMOUSE'}:
            self.fresh(c)
        return r or {'PASS_THROUGH' if e.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM', 'NUMPAD_1', 'NUMPAD_3', 'NUMPAD_7', 'NUMPAD_9', 'NUMPAD_5'} else 'RUNNING_MODAL'}

    def finish(self, c):
        return None

    def cancel(self, c):
        self.end(c, False)


class LV_OT_mask_pick(Tool, bpy.types.Operator):
    bl_idname = 'lv.mask_pick'
    bl_label = 'Pick parts'
    bl_description = 'Click a part of the car, like one piece of plastic trim, to mask it'
    hint = 'Click: mask this part   Shift + click: everything of this material   Ctrl: take away'

    def begin(self, c):
        self.part, self.t = None, None

    def event(self, c, e):
        if e.type in {'MOUSEMOVE', 'LEFT_SHIFT', 'RIGHT_SHIFT'} or e.type == 'LEFTMOUSE' and e.value == 'PRESS':
            h = None if self.outside(e) else self.hit(*self.xy)
            t = h[0] if h and self.k.usable[h[0]] else None
            self.point = h
            new = None if t is None else (bool(e.shift), int(self.k.mat[t] if e.shift else self.k.pieces()[t]))
            if new != self.part:
                self.part = new
                self.tris = None if t is None else piece(self.k, t, e.shift)
                overlay.state['tool'] = {'flat': self.on_top, 'solid': None if t is None else overlay.triangles(self.view, self.k, self.tris, (1, .75, .2, .45))}
            if e.type == 'LEFTMOUSE':
                if self.part is None:
                    self.report({'INFO'}, 'Decals never show on that part, so it needs no mask')
                    return {'RUNNING_MODAL'}
                self.keep()
                fill(self.bits, self.k, self.tris, not e.ctrl)
                if lv(c).mask_both and not e.shift:
                    w = twin_of(self.k, t, h[1])
                    if w:
                        fill(self.bits, self.k, piece(self.k, w[0], False), not e.ctrl)
                self.fresh(c, True)
            return {'RUNNING_MODAL'}

    def on_top(self, c, region, view):
        if self.xy and self.part:
            overlay.words(self.xy[0] + 16, self.xy[1] + 12, car.panel_name(int(self.k.panel[self.tris[0]])) if not self.part[0] else 'Everything of this material')


class AreaTool(Tool):
    """A mouse tool that works on the area of the selected decal instead of a mask."""

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and c.mode == 'OBJECT' and lv(c).active() is not None

    def invoke(self, c, e):
        L = lv(c)
        if not c.area or c.area.type != 'VIEW_3D':
            return {'CANCELLED'}
        self.d, self.was = L.index, L.active().area
        r = own_area(L, L.active(), not self.cut)
        if r is None:
            self.report({'WARNING'}, 'There is room for %d masks and areas. Delete one first' % masks.MOST)
            return {'CANCELLED'}
        self.made, self.invert, self.added = r[1], r[0].invert, set()
        return super().invoke(c, e)

    def end(self, c, keep):
        L = lv(c)
        d = L.decals[self.d]
        self.bits[:] = self.bits & ~self.k.gaps(masks.SIZE)
        r = super().end(c, keep)
        if keep:
            if self.added:
                allow(d, self.k, list(self.added))
        elif self.made:
            with data.hold():
                d.area = self.was
                L.drop_areas()
        data.redraw(c.scene)
        return r


class LV_OT_area_pick(AreaTool, bpy.types.Operator):
    bl_idname = 'lv.area_pick'
    bl_label = 'Paint faces'
    hint = 'Drag over faces. Red: the decal does not show there   Ctrl + drag: the opposite'
    cut: BoolProperty(options={'SKIP_SAVE'})

    @classmethod
    def description(cls, c, p):
        return 'Drag over faces of the car to cut them out of the selected decal' if p.cut else 'Drag over the faces of the car where the selected decal may show'

    def begin(self, c):
        self.down, self.t, self.from_ = False, None, None

    def mark(self, a, b):
        n = min(80, max(1, int(math.dist(a, b) / 3)))
        t = {h[0] for h in (self.hit(a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n) for j in range(1, n + 1)) if h and self.k.usable[h[0]]}
        if t:
            fill(self.bits, self.k, list(t), self.value == self.invert)
            if self.value:
                self.added |= t

    def event(self, c, e):
        if e.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'LEFTMOUSE'}:
            h = None if self.outside(e) else self.hit(*self.xy)
            t = h[0] if h and self.k.usable[h[0]] else None
            if t != self.t:
                self.t = t
                overlay.state['tool'] = {'flat': self.on_top, 'solid': None if t is None else overlay.triangles(self.view, self.k, np.array([t]), (1, .75, .2, .6))}
            if e.type == 'LEFTMOUSE':
                self.down = e.value == 'PRESS'
                if self.down:
                    self.keep()
                    self.value, self.from_ = self.cut == e.ctrl, self.xy
                else:
                    self.fresh(c, True)
            if self.down:
                self.mark(self.from_, self.xy)
                self.from_ = self.xy
                self.fresh(c)
            return {'RUNNING_MODAL'}

    def on_top(self, c, region, view):
        if self.xy and self.t is not None:
            overlay.words(self.xy[0] + 16, self.xy[1] + 12, car.panel_name(int(self.k.panel[self.t])))


class LV_OT_mask_brush(Tool, bpy.types.Operator):
    bl_idname = 'lv.mask_brush'
    bl_label = 'Brush'
    bl_description = 'Paint the mask on the car'
    hint = 'Drag: mask   Ctrl + drag: take away   [ and ] or Ctrl + wheel: brush size'

    def begin(self, c):
        self.down, self.at = False, None

    def stroke(self, c, e):
        r = lv(c).mask_size / 200
        a, b = self.from_ if self.from_ else self.xy, self.xy
        px = 1.
        if self.at:
            q, w = (overlay.flat(self.region, self.view, self.at[1] + o) for o in (np.zeros(3), np.array(self.view.view_rotation @ overlay.Vector((r, 0, 0)))))
            px = max(1., np.linalg.norm(q - w)) if q is not None and w is not None else 1.
        n = min(60, max(1, int(math.dist(a, b) / max(px * .35, 1))))
        for j in range(1, n + 1):
            h = self.hit(a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n)
            if h:
                self.mark(c, h, r)
        self.from_ = b

    def mark(self, c, h, r):
        dab(self.bits, self.k, h[1], self.k.N[h[0]], r, self.value)
        if lv(c).mask_both:
            dab(self.bits, self.k, h[1] * FLIP, self.k.N[h[0]] * FLIP, r, self.value)

    def event(self, c, e):
        L = lv(c)
        up = e.type in {'RIGHT_BRACKET'} and e.value == 'PRESS' or e.type == 'WHEELUPMOUSE' and e.ctrl
        if up or e.type == 'LEFT_BRACKET' and e.value == 'PRESS' or e.type == 'WHEELDOWNMOUSE' and e.ctrl:
            L.mask_size *= 1.15 if up else 1 / 1.15
            return {'RUNNING_MODAL'}
        if e.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'LEFTMOUSE'}:
            self.at = self.hit(*self.xy)
            if e.type == 'LEFTMOUSE':
                self.down = e.value == 'PRESS'
                if self.down:
                    self.keep()
                    self.value, self.from_ = not e.ctrl, None
                else:
                    self.fresh(c, True)
            if self.down:
                self.stroke(c, e)
                self.fresh(c)
            return {'RUNNING_MODAL'}

    def on_top(self, c, region, view):
        if self.at:
            t, p = self.at
            r, (a, b) = lv(c).mask_size / 200, self.k.axes(t)
            ring = [p + (a * math.cos(q) + b * math.sin(q)) * r for q in np.linspace(0, math.tau, 40, endpoint=False)]
            overlay.lines(region, view, ring, overlay.DARK, 4, True)
            overlay.lines(region, view, ring, (1, 1, 1, 1), 1.8, True)


class LV_OT_mask_shape(Tool, bpy.types.Operator):
    bl_idname = 'lv.mask_shape'
    bl_label = 'Draw a shape'
    bl_description = 'Click points around an area, like a rear pillar. What you can see inside the shape is masked'
    hint = 'Click points around the area, click the first one to close it   Ctrl while closing: take away   Backspace: remove the last point'

    def begin(self, c):
        self.pts = []

    def fill(self, c, value):
        L, r, v = lv(c), self.region, self.view
        self.keep()
        eye = np.array(v.view_matrix.inverted().translation) if v.is_perspective else None
        ahead = np.array(v.view_rotation @ overlay.Vector((0, 0, -1)))
        for flip in (False, True) if self.both(c) else (False,):
            t = shape(self.bits, self.k, self.pts, np.array(v.perspective_matrix), r.width, r.height, eye, ahead, flip, value)
            self.filled(t, value)
        self.pts = []
        self.fresh(c, True)

    def both(self, c):
        return lv(c).mask_both

    def filled(self, tris, value):
        pass

    def near_first(self):
        return len(self.pts) > 2 and math.dist(self.pts[0], self.xy) < 12 * bpy.context.preferences.system.ui_scale

    def finish(self, c):
        if len(self.pts) > 2:
            self.fill(c, True)
            return {'RUNNING_MODAL'}

    def undo(self, c):
        if self.pts:
            self.pts.pop()
        else:
            super().undo(c)

    def event(self, c, e):
        if e.type == 'LEFTMOUSE' and e.value == 'PRESS':
            if self.near_first():
                self.fill(c, not e.ctrl)
            else:
                self.pts.append(self.xy)
            return {'RUNNING_MODAL'}
        if e.type == 'BACK_SPACE' and e.value == 'PRESS' and self.pts:
            self.pts.pop()
        if self.pts and e.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM', 'NUMPAD_1', 'NUMPAD_3', 'NUMPAD_7', 'NUMPAD_9', 'NUMPAD_5'}:
            return {'RUNNING_MODAL'}            # turning the view would move the car away under the shape

    def on_top(self, c, region, view):
        if self.pts:
            p = self.pts + ([self.xy] if self.xy else [])
            overlay.lines(region, view, p, overlay.DARK, 4.5, flat_=True)
            overlay.lines(region, view, p, (1, .75, .2, 1), 2, flat_=True)
            for i, q in enumerate(self.pts):
                big = i == 0 and self.near_first()
                overlay.blob(q, 9 if big else 5, (1, .75, .2, 1) if big else (1, 1, 1, 1), 16)


class LV_OT_area_shape(AreaTool, LV_OT_mask_shape):
    bl_idname = 'lv.area_shape'
    bl_label = 'Draw a shape'
    hint = 'Click points around the area, click the first one to close it   Ctrl while closing: the opposite   Backspace: remove the last point'
    cut: BoolProperty(options={'SKIP_SAVE'})

    @classmethod
    def description(cls, c, p):
        return 'Click points around a part of the car. The selected decal %s inside the shape' % ('is cut out' if p.cut else 'may show')

    def both(self, c):
        return False

    def fill(self, c, value):
        """value: False when Ctrl is held."""
        self.show = value != self.cut
        super().fill(c, self.show == self.invert)

    def filled(self, tris, value):
        if self.show:
            self.added |= set(tris.tolist())


CLASSES = (LV_OT_mask_add, LV_OT_mask_delete, LV_OT_mask_clear, LV_OT_mask_use, LV_OT_mask_faces, LV_OT_mask_pick, LV_OT_mask_brush, LV_OT_mask_shape,
           LV_OT_area_edit, LV_OT_area_done, LV_OT_area_faces, LV_OT_area_clear, LV_OT_area_pick, LV_OT_area_shape)
