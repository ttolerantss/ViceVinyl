"""Buttons."""
import math
import os
import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy_extras import view3d_utils
from mathutils import Matrix
from . import build, car, core, data, files, library, masktools, nodes, overlay

UNDO = {'REGISTER', 'UNDO'}


def lv(c):
    return c.scene.livery


class Active:
    """Needs a selected decal."""
    bl_options = UNDO

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and lv(c).active() is not None


class Sticker(Active):
    """Needs a decal that can be moved: a full wrap always covers the whole sheet."""
    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and lv(c).active() is not None and not lv(c).active().all_body


class Any_:
    bl_options = UNDO

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None


# ---- placing helpers (also used by the tests)
def home(k, uvset=3):
    """A sensible first spot: the front left door, else the biggest side panel."""
    for ids in ([24], None):
        idx = np.flatnonzero(k.allowed(ids, uvset) & ~k.glass & (np.abs(k.N[:, 0]) > .8))
        if len(idx):
            if ids:
                mid = np.average(k.C[idx], axis=0, weights=k.area[idx])
                t = idx[np.argmin(np.linalg.norm(k.C[idx] - mid, axis=1))]
            else:
                t = idx[np.argmax(k.area[idx])]
            return int(t), k.C[t]
    t = int(np.argmax(k.area * (k._uv_area(uvset) > 1e-10)))
    return t, k.C[t]


def set_metres(d, k, t, width):
    """Real-world width; the height follows the image's own proportions on the sheet, as the game does it."""
    w, h = d.image.size
    with data.hold():
        d.sx = d.sy = 1
    mw = car.metres(k, t, d.uvset, d.matrix())[0]
    with data.hold():
        d.sx, d.sy = mw / width, mw / width * w / h


def put(d, k, t, point, turn=0., mirrored=False, panels=True):
    """Middle of the decal at a point on the car, reading upright plus `turn`."""
    uv = k.spot(t, point, d.uvset)
    rot, f = car.upright(k, t, d.uvset, turn, mirrored)
    d.place(f * abs(d.sx), abs(d.sy), uv[0], uv[1], rot)
    if panels:
        choose_panels(d, k, t, point)


def slide(d, k, t, point, turn, mirrored):
    """Move the middle of the decal. Its angle on the sheet stays, so it does not wobble over curves; it is only
    set again where the sheet itself turns, like from a door to the roof."""
    uv = k.spot(t, point, d.uvset)
    with data.hold():
        d.tx, d.ty = .5 - uv[0], .5 - uv[1]
    now, mir = car.reading(k, t, d.uvset, d.matrix())
    rot, f = d.rot, None
    if mir != mirrored or abs((now - turn + 180) % 360 - 180) > 20:
        rot, f = car.upright(k, t, d.uvset, turn, mirrored)
    d.place(d.sx if f is None else f * abs(d.sx), d.sy if f is None else abs(d.sy), uv[0], uv[1], rot)


def panels_for(d, k, t, point):
    m = d.matrix()
    r = max(car.metres(k, t, d.uvset, m)) * .75 + .1
    ids = k.panels_under(m, d.uvset, bool(k.glass[t]), (np.asarray(point), r))
    p = int(k.panel[t])
    if p not in ids and p != 63:
        ids.append(p)
    return ids


def choose_panels(d, k, t, point):
    ids = panels_for(d, k, t, point)
    if ids != d.panel_list() or d.all_body:
        d.set_panels(ids)


def now_at(d, k):
    m = d.matrix()
    t = k.at(m, d.uvset, None if d.all_body else d.panel_list())
    return m, t


def view_ray(c, x, y, k, uvset):
    r, v = c.region, c.region_data
    if not r or not v:
        return None
    o = view3d_utils.region_2d_to_origin_3d(r, v, (x, y))
    return k.ray(o, view3d_utils.region_2d_to_vector_3d(r, v, (x, y)), uvset)


def view_middle(c, k, uvset=3):
    a = c.area
    if not a or a.type != 'VIEW_3D':
        return None
    r = next((q for q in a.regions if q.type == 'WINDOW'), None)
    v = a.spaces.active.region_3d
    if not r or not v:
        return None
    side = next((q.width for q in a.regions if q.type == 'UI'), 0) if c.preferences.system.use_region_overlap else 0
    p = ((r.width - max(side, 0)) / 2, r.height / 2)
    return k.ray(view3d_utils.region_2d_to_origin_3d(r, v, p), view3d_utils.region_2d_to_vector_3d(r, v, p), uvset)


def look_at(c):
    """Turn the view so the selected decal faces it."""
    a, b = c.area, overlay.box_of(c.scene)
    if b is None or not a or a.type != 'VIEW_3D':
        return False
    v = a.spaces.active.region_3d
    n = b.n
    up = np.array([0, 0, 1.]) if abs(n[2]) < .75 else b.k.axes(b.t)[1]
    if abs(n[2]) < .75:
        n = n * [1, 1, .4]
        n = n / np.linalg.norm(n)
    right = np.cross(up, n)
    right /= np.linalg.norm(right)
    if v.view_perspective == 'CAMERA':
        v.view_perspective = 'PERSP'
    v.view_rotation = Matrix(np.stack([right, np.cross(n, right), n], 1).tolist()).to_quaternion()
    v.view_location = b.c.tolist()
    v.view_distance = max(1.6, 5 * max(np.linalg.norm(b.x), np.linalg.norm(b.y)))
    v.update()
    a.tag_redraw()
    return True


def show_it(c):
    """After adding: turn the view only if the new decal would be out of sight."""
    a, b = c.area, overlay.box_of(c.scene)
    if b is None or not a or a.type != 'VIEW_3D':
        return
    v, r = a.spaces.active.region_3d, next(q for q in a.regions if q.type == 'WINDOW')
    p = overlay.flat(r, v, b.c)
    if p is None or not overlay.faces(b, v) or not (0 < p[0] < r.width and 0 < p[1] < r.height):
        look_at(c)


def add_png(c, path, spot=None):
    k = car.get()
    im = data.load_image(path)
    L = lv(c)
    d = L.add()
    with data.hold():
        d.name, d.image = os.path.splitext(os.path.basename(path))[0], im
    if k:
        t, p = spot or view_middle(c, k) or home(k)
        with data.hold():
            set_metres(d, k, t, .5 if im.size[0] >= im.size[1] else .5 * im.size[0] / im.size[1])
            put(d, k, t, p)
    return d


def other_side(d, k, readable):
    """-> (sx, sy, cx, cy, rot, panels) at the mirrored spot, or None."""
    m = d.matrix()
    r = k.other_side(m, d.uvset, None if d.all_body else d.panel_list())
    if r is None or not r[2]:
        return None
    A, t, panels = r
    c = A @ np.array(m[4:6]) + t
    M = np.array([[m[0], m[1]], [m[2], m[3]]]) @ np.linalg.inv(A)
    if readable:
        M[0] *= -1
    sx, sy, rot = core.from_linear(M[0, 0], M[0, 1], M[1, 0], M[1, 1])
    if abs(abs(sx / d.sx) - 1) < .03 and abs(abs(sy / d.sy) - 1) < .03:       # same size on both sides
        sx, sy = math.copysign(abs(d.sx), sx), abs(d.sy)
    return sx, sy, c[0], c[1], rot, panels


# ---- start
class LV_OT_start(Any_, bpy.types.Operator):
    bl_idname = 'lv.start'
    bl_label = 'Load this livery'
    bl_description = "Replace the list with the game's own decals for this livery, ready to edit"
    n: IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, c):
        s, L = c.scene, lv(c)
        l = library.livery(self.n if self.n > 0 else int(L.start))
        if not l:
            self.report({'WARNING'}, 'No game decals next to this file')
            return {'CANCELLED'}
        if L.fit and hasattr(s, 'pv_livery'):
            q = next((i.identifier for i in s.bl_rna.properties['pv_livery'].enum_items if i.value == l['n']), None)
            if q:
                s.pv_livery = q
        with data.hold():
            L.decals.clear()
            L.drop_areas()
            L.index = 0
            for r in l['decals']:               # bottom first, so each new one goes on top
                files.add_game(s, r, at=0)
            L.index = 0
        L.on = True
        data.redraw(s)
        return {'FINISHED'}

    def invoke(self, c, e):
        return c.window_manager.invoke_confirm(self, e, title='Replace the decal list?', message='The decals in the list now will be removed.') if len(lv(c).decals) else self.execute(c)


class LV_OT_blank(Any_, bpy.types.Operator):
    bl_idname = 'lv.blank'
    bl_label = 'Start from blank paint'
    bl_description = 'Remove every decal from the list'

    def execute(self, c):
        with data.hold():
            lv(c).decals.clear()
            lv(c).drop_areas()
        lv(c).index = 0
        lv(c).on = True
        data.redraw(c.scene)
        return {'FINISHED'}

    def invoke(self, c, e):
        return c.window_manager.invoke_confirm(self, e, title='Start from blank paint?', message='The decals in the list now will be removed.') if len(lv(c).decals) else self.execute(c)


# ---- list
class LV_OT_add_png(Any_, bpy.types.Operator):
    bl_idname = 'lv.add_png'
    bl_label = 'Add my own image'
    bl_description = 'Add one or more PNG files as decals. You can also drop them on the car'
    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    directory: StringProperty(subtype='DIR_PATH', options={'SKIP_SAVE'})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement, options={'SKIP_SAVE', 'HIDDEN'})
    filter_glob: StringProperty(default='*.png;*.tga;*.tif;*.tiff;*.webp', options={'HIDDEN'})

    def execute(self, c):
        P = [os.path.join(self.directory, f.name) for f in self.files if f.name] or [self.filepath]
        spot = getattr(self, 'spot', None)
        for p in P:
            try:
                add_png(c, p, spot)
            except (OSError, ValueError, RuntimeError) as x:
                self.report({'ERROR'}, str(x))
                return {'CANCELLED'}
        lv(c).on = True
        data.redraw(c.scene)
        show_it(c)
        return {'FINISHED'}

    def invoke(self, c, e):
        if self.directory and self.files:           # dropped on the car
            k = car.get()
            self.spot = view_ray(c, e.mouse_region_x, e.mouse_region_y, k, 3) if k and c.region_data else None
            return self.execute(c)
        c.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


class LV_OT_add_wrap(Any_, bpy.types.Operator):
    bl_idname = 'lv.add_wrap'
    bl_label = 'Add a full wrap'
    bl_description = 'One image that covers the whole car, laid out like the paint template. It goes under the other decals'
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default='*.png;*.tga;*.tif;*.tiff;*.webp', options={'HIDDEN'})

    def execute(self, c):
        L = lv(c)
        try:
            im = data.load_image(self.filepath)
        except (OSError, ValueError, RuntimeError) as x:
            self.report({'ERROR'}, str(x))
            return {'CANCELLED'}
        d = L.add(len(L.decals))
        with data.hold():
            files.apply_values(d, {'wrap': True})
            d.name, d.image = os.path.splitext(os.path.basename(self.filepath))[0], im
        L.on = True
        data.redraw(c.scene)
        if im.size[0] != im.size[1]:
            self.report({'WARNING'}, 'A wrap should be square. This one is %d x %d and will look stretched' % tuple(im.size))
        return {'FINISHED'}

    def invoke(self, c, e):
        c.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


class LV_FH_drop(bpy.types.FileHandler):
    bl_idname = 'LV_FH_drop'
    bl_label = 'Place as a decal'
    bl_import_operator = 'lv.add_png'
    bl_file_extensions = '.png;.tga;.tif;.tiff;.webp'

    @classmethod
    def poll_drop(cls, c):
        return c.area and c.area.type == 'VIEW_3D' and car.host_group() is not None


class LV_OT_add_game(Any_, bpy.types.Operator):
    bl_idname = 'lv.add_game'
    bl_label = 'Add game decal'
    sticker: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    use: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})        # "livery.place", empty = decide from the setting

    @classmethod
    def description(cls, c, p):
        d = library.get()
        s = d and d['stickers'].get(p.sticker)
        if not s:
            return 'Add this game decal'
        t = list(dict.fromkeys(library.livery(n)['title'] for n, _ in s['uses']))
        return 'Add "%s". Used by %s' % (s['name'], ', '.join(t[:4]) + (' and %d more' % (len(t) - 4) if len(t) > 4 else ''))

    def execute(self, c):
        L, P = lv(c), library.places(self.sticker)
        if not P:
            return {'CANCELLED'}
        n, i = (int(x) for x in self.use.split('.')) if self.use else P[0][:2]
        r = library.livery(n)['decals'][i]
        wrap = not r['layout']
        d = files.add_game(c.scene, r, at=len(L.decals) if wrap else None)
        L.on = True
        if not wrap and not self.use and L.lib_spot == 'VIEW':
            k = car.get()
            h = view_middle(c, k, d.uvset)
            if h:
                put(d, k, h[0], h[1])
        data.redraw(c.scene)
        show_it(c)
        self.report({'INFO'}, 'Added ' + d.name)
        return {'FINISHED'}

    def invoke(self, c, e):
        P = library.places(self.sticker)
        if not self.use and lv(c).lib_spot == 'GAME' and len(P) > 1:
            key = self.sticker

            def draw(m, c):
                m.layout.operator_context = 'EXEC_DEFAULT'
                for n, i, where, title in P[:24]:
                    p = m.layout.operator('lv.add_game', text='%s   (%s)' % (where, title))
                    p.sticker, p.use = key, '%d.%d' % (n, i)
            c.window_manager.popup_menu(draw, title='The game uses it in %d spots' % len(P))
            return {'CANCELLED'}
        return self.execute(c)


class LV_OT_page(bpy.types.Operator):
    bl_idname = 'lv.page'
    bl_label = 'More decals'
    bl_options = {'INTERNAL'}
    to: IntProperty()

    def execute(self, c):
        lv(c).lib_page = max(0, self.to)
        return {'FINISHED'}


class LV_OT_browse(Any_, bpy.types.Operator):
    bl_idname = 'lv.browse'
    bl_label = 'Game decals'
    bl_description = 'See all of the game\'s decals as pictures. Click one to add it'
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, c):
        if car.host_group() is None:
            return False
        if library.get() is None:
            cls.poll_message_set('There is no livery_library folder next to this file')
            return False
        return True

    def execute(self, c):
        return {'FINISHED'}

    def invoke(self, c, e):
        lv(c).lib_page = 0
        s = c.preferences.system.ui_scale
        return c.window_manager.invoke_props_dialog(self, width=int(min(1000, c.window.width / s - 60)), confirm_text='Done')

    def draw(self, c):
        from . import ui
        ui.draw_decals(self.layout, c, 7, 4)


class LV_OT_move(Active, bpy.types.Operator):
    bl_idname = 'lv.move'
    bl_label = 'Move layer'
    bl_description = 'Higher in the list is drawn on top'
    d: IntProperty(default=-1)

    def execute(self, c):
        L = lv(c)
        j = L.index + self.d
        if not 0 <= j < len(L.decals):
            return {'CANCELLED'}
        L.decals.move(L.index, j)
        L.index = j
        data.redraw(c.scene)
        return {'FINISHED'}


class LV_OT_duplicate(Active, bpy.types.Operator):
    bl_idname = 'lv.duplicate'
    bl_label = 'Duplicate'
    bl_description = 'Copy this decal on the spot'

    def execute(self, c):
        L = lv(c)
        i = L.index
        L.add(i)
        data.copy(L.decals[i + 1], L.decals[i])
        L.decals[i].name += ' copy'
        data.redraw(c.scene)
        return {'FINISHED'}


class LV_OT_delete(Active, bpy.types.Operator):
    bl_idname = 'lv.delete'
    bl_label = 'Delete'

    def execute(self, c):
        L = lv(c)
        with data.hold():
            L.decals.remove(L.index)
            L.drop_areas()
        L.index = max(0, min(L.index, len(L.decals) - 1))
        data.redraw(c.scene)
        return {'FINISHED'}


class LV_OT_replace(Active, bpy.types.Operator):
    bl_idname = 'lv.replace'
    bl_label = 'Swap the image'
    bl_description = 'Use another PNG in the same place'
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default='*.png;*.tga;*.tif;*.tiff;*.webp', options={'HIDDEN'})
    everywhere: BoolProperty(name='In every decal that uses this image', default=True)
    colours: BoolProperty(name='It is a full-colour picture', default=True, description='Off: the new image is a red/green/blue mask, like the game\'s')
    shape: BoolProperty(name='Keep my image\'s proportions', default=True, description='Keep the width and correct the height if the new image has another shape')

    def execute(self, c):
        L = lv(c)
        old = L.active().image
        try:
            im = data.load_image(self.filepath)
        except (OSError, ValueError, RuntimeError) as x:
            self.report({'ERROR'}, str(x))
            return {'CANCELLED'}
        f = (im.size[0] / im.size[1]) / (old.size[0] / old.size[1]) if old else 1
        with data.hold():
            for i, d in enumerate(L.decals):
                if i == L.index or self.everywhere and d.image == old:
                    d.image = im
                    d.tint = d.tint and not self.colours
                    if self.shape and abs(f - 1) > .01:
                        d.sy *= f
        data.redraw(c.scene)
        return {'FINISHED'}

    def invoke(self, c, e):
        c.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


class LV_OT_reload(Any_, bpy.types.Operator):
    bl_idname = 'lv.reload'
    bl_label = 'Reload changed images'
    bl_description = 'Read images again that were saved since they were added'

    def execute(self, c):
        self.report({'INFO'}, '%d image(s) updated' % data.reload_changed(c.scene))
        return {'FINISHED'}


# ---- position
class LV_OT_nudge(Sticker, bpy.types.Operator):
    bl_idname = 'lv.nudge'
    bl_label = 'Move a step'
    bl_description = 'Move along the car, as seen from outside'
    x: IntProperty()
    y: IntProperty()

    def execute(self, c):
        k, d = car.get(), lv(c).active()
        m, t = now_at(d, k)
        if t is None:
            self.report({'WARNING'}, 'Choose a panel first')
            return {'CANCELLED'}
        r, u = k.frame(t, d.uvset)
        s = lv(c).step / 100
        q = (r * self.x + u * self.y) * s
        d.place(d.sx, d.sy, .5 - d.tx + q[0], .5 - d.ty + q[1], d.rot)
        return {'FINISHED'}


class LV_OT_rotate(Sticker, bpy.types.Operator):
    bl_idname = 'lv.rotate'
    bl_label = 'Turn'
    bl_description = 'Turn on the car, as seen from outside'
    by: FloatProperty(description='Degrees clockwise')
    upright: BoolProperty(description='Make it read upright')

    def execute(self, c):
        k, d = car.get(), lv(c).active()
        m, t = now_at(d, k)
        if t is None:
            self.report({'WARNING'}, 'Choose a panel first')
            return {'CANCELLED'}
        turn, mir = car.reading(k, t, d.uvset, m)
        rot, f = car.upright(k, t, d.uvset, 0 if self.upright else turn + self.by, False if self.upright else mir)
        d.place(f * abs(d.sx), abs(d.sy), .5 - d.tx, .5 - d.ty, rot)
        return {'FINISHED'}


class LV_OT_flip(Sticker, bpy.types.Operator):
    bl_idname = 'lv.flip'
    bl_label = 'Flip'
    axis: EnumProperty(items=[('X', 'Sideways', ''), ('Y', 'Upside down', '')])

    def execute(self, c):
        d = lv(c).active()
        k = 'sx' if self.axis == 'X' else 'sy'
        setattr(d, k, -getattr(d, k))
        return {'FINISHED'}


class LV_OT_drag(Sticker, bpy.types.Operator):
    bl_idname = 'lv.drag'
    bl_label = 'Drag the decal box'
    bl_description = 'Inside the box: move. Corners: size. Sides: stretch. Round handle: turn'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING', 'INTERNAL'}
    part: EnumProperty(items=[(p, p, '') for p in overlay.PARTS], options={'SKIP_SAVE'})

    def invoke(self, c, e):
        if not c.area or c.area.type != 'VIEW_3D':
            return {'CANCELLED'}
        self.region = next(r for r in c.area.regions if r.type == 'WINDOW')
        self.view = c.area.spaces.active.region_3d
        d, self.car = lv(c).active(), car.get()
        b = overlay.box_of(c.scene)
        if b is None:
            return {'CANCELLED'}
        self.box, self.moved = b, False
        self.keep = (d.sx, d.sy, .5 - d.tx, .5 - d.ty, d.rot, d.panels)
        self.turn, self.mir = car.reading(self.car, b.t, d.uvset, d.matrix())
        self.old = self.xy = np.array([e.mouse_x - self.region.x, e.mouse_y - self.region.y], float)
        self.off = overlay.flat(self.region, self.view, b.c) - self.xy
        self.first = self.on_plane(self.xy)
        # panels picked by hand stay as they are; panels picked by the add-on follow the decal
        self.auto = lv(c).auto_panels and (not d.panels or set(panels_for(d, self.car, b.t, b.c)) == set(d.panel_list()))
        c.window_manager.modal_handler_add(self)
        self.say(c)
        return {'RUNNING_MODAL'}

    def on_plane(self, xy):
        """Mouse position measured in the box: (1, 1) is its top right corner."""
        b = self.box
        o = np.array(view3d_utils.region_2d_to_origin_3d(self.region, self.view, xy))
        v = np.array(view3d_utils.region_2d_to_vector_3d(self.region, self.view, xy))
        s = v @ b.n
        if abs(s) < 1e-4:
            return None
        p = o + v * ((b.c - o) @ b.n / s) - b.c
        return np.linalg.lstsq(np.stack([b.x, b.y], 1), p, rcond=None)[0]

    def say(self, c):
        d, b = lv(c).active(), overlay.box_of(c.scene)
        if b:
            turn = car.reading(self.car, b.t, d.uvset, d.matrix())[0]
            c.area.header_text_set('%s   |   %.1f x %.1f cm   |   %.1f\N{DEGREE SIGN}   |   Shift: slower%s   Esc: cancel' % (car.panel_name(int(self.car.panel[b.t])), 200 * np.linalg.norm(b.x), 200 * np.linalg.norm(b.y), (turn + 180) % 360 - 180, '   Ctrl: steps of 15\N{DEGREE SIGN}' if self.part == 'TURN' else ''))

    def step(self, c, e):
        d, k, b = lv(c).active(), self.car, self.box
        now = np.array([e.mouse_x - self.region.x, e.mouse_y - self.region.y], float)
        self.xy, self.old = self.xy + (now - self.old) * (.2 if e.shift else 1), now
        if self.part == 'MOVE':
            at = self.xy + self.off
            hit = k.ray(view3d_utils.region_2d_to_origin_3d(self.region, self.view, at), view3d_utils.region_2d_to_vector_3d(self.region, self.view, at), d.uvset)
            if hit:
                slide(d, k, hit[0], hit[1], self.turn, self.mir)
        else:
            p, q = self.on_plane(self.xy), self.first
            if p is None or q is None:
                return
            if self.part == 'TURN':
                lx, ly = np.linalg.norm(b.x), np.linalg.norm(b.y)
                a = math.degrees(math.atan2(q[1] * ly, q[0] * lx) - math.atan2(p[1] * ly, p[0] * lx)) * (-1 if b.mirrored else 1)
                t = self.turn + a
                if e.ctrl:
                    t = round(t / 15) * 15
                rot, f = car.upright(k, b.t, d.uvset, t, self.mir)
                d.place(f * abs(d.sx), abs(d.sy), *self.keep[2:4], rot)
            else:
                fx = fy = 1.
                if self.part in overlay.CORNERS:
                    s = np.array(overlay.CORNERS[self.part]) * [np.linalg.norm(b.x), np.linalg.norm(b.y)] ** np.array(2)
                    fx = fy = (p @ s) / (q @ s)             # along the diagonal of the box
                elif self.part in 'EW':
                    fx = p[0] / q[0]
                else:
                    fy = p[1] / q[1]
                fx, fy = max(fx, .02), max(fy, .02)
                d.place(self.keep[0] / fx, self.keep[1] / fy, *self.keep[2:5])
        ids = d.panel_list()
        t = k.at(d.matrix(), d.uvset, None)
        if self.auto or lv(c).auto_panels and self.part == 'MOVE' and int(k.panel[t]) not in ids:
            choose_panels(d, k, t, k.point(t, d.uvset, d.matrix()[4:6]))
        self.moved = True

    def modal(self, c, e):
        d = lv(c).active()
        if d is None:
            return self.done(c, {'CANCELLED'})
        if e.type in {'ESC', 'RIGHTMOUSE'} and e.value == 'PRESS':
            d.panels = self.keep[5]
            d.place(*self.keep[:5])
            return self.done(c, {'CANCELLED'})
        if e.type == 'LEFTMOUSE' and e.value == 'RELEASE' or e.type == 'RET':
            return self.done(c, {'FINISHED'} if self.moved else {'CANCELLED'})
        if e.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'} and e.type == 'MOUSEMOVE':
            self.step(c, e)
            self.say(c)
            c.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def done(self, c, r):
        c.area.header_text_set(None)
        c.area.tag_redraw()
        return r


class LV_OT_look(Sticker, bpy.types.Operator):
    bl_idname = 'lv.look'
    bl_label = 'Look at it'
    bl_description = 'Turn the view to the selected decal'
    bl_options = {'REGISTER'}

    def execute(self, c):
        return {'FINISHED'} if look_at(c) else {'CANCELLED'}


class LV_OT_here(Sticker, bpy.types.Operator):
    bl_idname = 'lv.here'
    bl_label = 'Bring it here'
    bl_description = 'Move the selected decal to the middle of what you are looking at, reading upright'

    def execute(self, c):
        k, d = car.get(), lv(c).active()
        h = view_middle(c, k, d.uvset)
        if h is None:
            self.report({'WARNING'}, 'Point the view at the car first')
            return {'CANCELLED'}
        t = now_at(d, k)[1]
        put(d, k, h[0], h[1], 0., car.reading(k, t, d.uvset, d.matrix())[1] if t is not None else False)
        return {'FINISHED'}


class LV_OT_copy_side(Sticker, bpy.types.Operator):
    bl_idname = 'lv.copy_side'
    bl_label = 'Copy to other side'
    bl_description = 'Put a copy at the same spot on the other side of the car, on the matching panels'
    readable: BoolProperty(name='Keep readable', default=True, description='On: text still reads the right way. Off: the picture is mirrored')

    def execute(self, c):
        L, k = lv(c), car.get()
        i = L.index
        r = other_side(L.decals[i], k, self.readable)
        if r is None:
            self.report({'WARNING'}, 'Nothing was found on the other side of the car for this decal')
            return {'CANCELLED'}
        L.add(i)
        a, d = L.decals[i + 1], L.decals[i]
        data.copy(a, d)
        with data.hold():
            d.place(*r[:5])
            if not a.all_body:
                d.set_panels(r[5])
            d.name = a.name + ' (other side)'
            masktools.mirror_area(L, d, k)
        data.redraw(c.scene)
        if sorted(r[5]) == sorted(a.panel_list()) and abs(d.tx - a.tx) + abs(d.ty - a.ty) < .004:
            self.report({'INFO'}, 'This decal sits in the middle of the car, so the copy lies on top of it')
        return {'FINISHED'}


# ---- panels
class LV_OT_panels(Sticker, bpy.types.Operator):
    bl_idname = 'lv.panels'
    bl_label = 'Panels'
    bl_description = 'Let the decal cover this part, or not'
    ids: StringProperty()
    mode: EnumProperty(items=[(x, x, '') for x in ('TOGGLE', 'AUTO', 'NONE', 'ALL')], default='TOGGLE')

    @classmethod
    def description(cls, c, p):
        return {'AUTO': 'Pick the panels that lie under the decal now', 'NONE': 'Clear the list', 'ALL': 'Every body panel, no glass'}.get(p.mode, cls.bl_description + (' (%s)' % p.ids if p.ids else ''))

    def execute(self, c):
        d = lv(c).active()
        k = car.get()
        now = d.panel_list()
        if self.mode == 'TOGGLE':
            ids = [int(x) for x in self.ids.split(',')]
            real = [i for i in ids if i in k.ids] or ids
            d.set_panels([i for i in now if i not in ids] if all(i in now for i in real) else now + [i for i in real if i not in now])
        elif self.mode == 'NONE':
            d.set_panels([])
        elif self.mode == 'ALL':
            d.set_panels(sorted(i for i in k.ids if i not in core.GLASS and i != 63 and i < 128))
        else:
            m = d.matrix()
            t = k.at(m, d.uvset, now or None)
            if t is None:
                t = k.at(m, d.uvset, None)
            choose_panels(d, k, t, k.C[t])
        return {'FINISHED'}


# ---- files
class File:
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default='*.json', options={'HIDDEN'})

    def invoke(self, c, e):
        here = os.path.dirname(bpy.data.filepath)
        self.filepath = self.suggest(c, here)
        c.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


class LV_OT_save(File, bpy.types.Operator):
    bl_idname = 'lv.save'
    bl_label = 'Save project'
    bl_description = 'Save the decal list as a small file, with the images in a folder beside it'
    check_existing: BoolProperty(default=True, options={'HIDDEN'})

    def suggest(self, c, here):
        return lv(c).project or os.path.join(here, 'my_liveries', 'my_livery.json')

    def execute(self, c):
        p = self.filepath if self.filepath.lower().endswith('.json') else self.filepath + '.json'
        os.makedirs(os.path.dirname(p), exist_ok=True)
        n = files.save_project(c.scene, p)
        self.report({'INFO'}, 'Saved %d decal(s)' % n)
        return {'FINISHED'}


class LV_OT_open(File, bpy.types.Operator):
    bl_idname = 'lv.open'
    bl_label = 'Open project'
    bl_description = 'Open a saved project, or the game_values.json from an export'
    bl_options = UNDO

    def suggest(self, c, here):
        return lv(c).project or os.path.join(here, '')

    def execute(self, c):
        try:
            lost = files.open_project(c.scene, self.filepath)
        except (OSError, ValueError, KeyError) as x:
            self.report({'ERROR'}, 'Could not open it: %s' % x)
            return {'CANCELLED'}
        if lost:
            self.report({'WARNING'}, 'Image missing for: ' + ', '.join(lost[:5]))
        return {'FINISHED'}


class LV_OT_sheet(File, bpy.types.Operator):
    bl_idname = 'lv.sheet'
    bl_label = 'Export flat sheet'
    bl_description = 'Paint all decals into one PNG laid out like the files in the liveries folder'
    filter_glob: StringProperty(default='*.png', options={'HIDDEN'})
    check_existing: BoolProperty(default=True, options={'HIDDEN'})

    def suggest(self, c, here):
        return os.path.join(here, 'my_liveries', 'my_livery_sheet.png')

    def execute(self, c):
        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        out = files.write_sheets(c.scene, os.path.splitext(self.filepath)[0], int(lv(c).sheet))
        self.report({'INFO'}, 'Saved ' + ', '.join(os.path.basename(p) for p in out))
        return {'FINISHED'}


class LV_OT_template(File, bpy.types.Operator):
    bl_idname = 'lv.template'
    bl_label = 'Save paint template'
    bl_description = 'A picture of the decal sheet with every panel outlined and numbered, to paint a full wrap on. Numbers read upright on the car'
    filter_glob: StringProperty(default='*.png', options={'HIDDEN'})
    check_existing: BoolProperty(default=True, options={'HIDDEN'})

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None

    def suggest(self, c, here):
        return os.path.join(here, 'my_liveries', 'paint_template.png')

    def execute(self, c):
        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        files.write_template(self.filepath, int(lv(c).sheet))
        self.report({'INFO'}, 'Saved ' + os.path.basename(self.filepath))
        return {'FINISHED'}


class LV_OT_export(bpy.types.Operator):
    bl_idname = 'lv.export'
    bl_label = 'Export images and values'
    bl_description = "Write a folder with every image, every position in the game's own values, and a flat sheet"
    title: StringProperty(name='Livery name', default='My livery')
    directory: StringProperty(name='Folder', subtype='DIR_PATH', default='//my_liveries/')

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and len(lv(c).decals) > 0

    def execute(self, c):
        f = os.path.join(bpy.path.abspath(self.directory), files.safe(self.title) + '_game')
        n, warn = files.export_game(c.scene, f, self.title, int(lv(c).sheet))
        for w in warn:
            self.report({'WARNING'}, w)
        self.report({'INFO'}, 'Saved %d decal(s) to %s' % (n, f))
        return {'FINISHED'}

    def invoke(self, c, e):
        self.warn = files.problems(c.scene)
        ready_folder(self.directory)
        return c.window_manager.invoke_props_dialog(self, width=480)

    def draw(self, c):
        o = self.layout
        o.prop(self, 'title')
        o.prop(self, 'directory')
        o.prop(lv(c), 'sheet', text='Flat sheet size')
        for w in self.warn[:8]:
            o.label(text=w, icon='ERROR')


def ready_folder(path):
    """Blender paints a folder that does not exist yet red, which looks like a mistake."""
    if path == '//my_liveries/' and bpy.data.filepath:
        os.makedirs(bpy.path.abspath(path), exist_ok=True)


class LV_OT_game_folder(bpy.types.Operator):
    bl_idname = 'lv.game_folder'
    bl_label = 'Choose the game folder'
    bl_description = 'The folder with data.rpf in it. It is only read, never changed'
    directory: StringProperty(subtype='DIR_PATH')
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})

    def execute(self, c):
        p = os.path.normpath(bpy.path.abspath(self.directory))
        if not build.is_game(p):
            self.report({'ERROR'}, 'That folder has no data.rpf and data/ttdb/vehicles in it')
            return {'CANCELLED'}
        lv(c).game = p
        return {'FINISHED'}

    def invoke(self, c, e):
        self.directory = lv(c).game or ''
        c.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


class LV_OT_build(bpy.types.Operator):
    bl_idname = 'lv.build'
    bl_label = 'Build for the game'
    bl_description = "Write a mod folder that puts your decals in place of one of the game's own liveries."
    title: StringProperty(name='Livery name', default='My livery')
    directory: StringProperty(name='Folder', subtype='DIR_PATH', default='//my_liveries/')
    livery: EnumProperty(name='Replace', items=library.livery_items, description='Your decals take the place of this livery')
    route: EnumProperty(name='Made for', items=build.ROUTES)
    base: StringProperty(name='Add to', subtype='FILE_PATH', description='Optional: the sticker_layout_presets file of an earlier build, to keep that livery too')
    _plans = None

    @classmethod
    def poll(cls, c):
        if not car.host_group() or not len(lv(c).decals):
            return False
        if not library.get():
            cls.poll_message_set("This needs the vehicle's livery_library folder")
            return False
        if not lv(c).game:
            cls.poll_message_set('Choose the game folder first')
            return False
        return True

    def plans(self, c):
        if self._plans is None:
            type(self)._plans = build.plans(c.scene)
        return self._plans

    def execute(self, c):
        out = os.path.join(bpy.path.abspath(self.directory), files.safe(self.title) + '_mod')
        try:
            P, art, tell = self.plans(c)
            plan = P[int(self.livery)]
            done, stores = build.write(plan, art, lv(c).game, out, self.title, self.route, bpy.path.abspath(self.base) if self.base else '')
        except (ValueError, OSError) as x:
            self.report({'ERROR'}, str(x))
            return {'CANCELLED'}
        finally:
            type(self)._plans = None
        if self.route == build.VISE:
            lv(c).stores = '\n'.join(sorted(set(lv(c).stores.split()) | set(stores)))
        for t in tell + plan.tell:
            self.report({'WARNING'}, t)
        self.report({'INFO'}, 'Built %d files in %s. Read READ ME.txt there' % (len(done), out))
        return {'FINISHED'}

    def invoke(self, c, e):
        type(self)._plans = None
        try:
            n = build.suggest(self.plans(c)[0])
        except ValueError as x:
            self.report({'ERROR'}, str(x))
            return {'CANCELLED'}
        if n is not None:
            self.livery = str(n)
        ready_folder(self.directory)
        return c.window_manager.invoke_props_dialog(self, width=520, confirm_text='Build')

    def cancel(self, c):
        type(self)._plans = None

    def draw(self, c):
        o = self.layout
        P, art, tell = self.plans(c)
        p = P[int(self.livery)]
        o.prop(self, 'title')
        o.prop(self, 'livery')
        q = o.box().column()
        if p.why:
            q.label(text=p.why, icon='CANCEL')
        else:
            q.label(text='Fits: %d of %d slots used' % (len(p.pairs), p.total), icon='CHECKMARK')
        w = library.number_text(library.livery(int(self.livery)))
        if w:
            q.label(text=w + '. It stays: the game writes it, it is not a decal', icon='INFO')
        for t in (tell + p.tell)[:8]:
            q.label(text=t, icon='ERROR')
        o.prop(self, 'route')
        o.prop(self, 'directory')
        o.prop(self, 'base')


class LV_OT_launcher_folder(bpy.types.Operator):
    bl_idname = 'lv.launcher_folder'
    bl_label = 'Choose the launcher folder'
    bl_description = 'The folder of VODKA or larp: the one with plugins/vise-textures.asi in it'
    directory: StringProperty(subtype='DIR_PATH')
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})

    def execute(self, c):
        p = os.path.normpath(bpy.path.abspath(self.directory))
        if not build.is_launcher(p):
            self.report({'ERROR'}, 'That folder has no plugins/vise-textures.asi in it')
            return {'CANCELLED'}
        lv(c).launcher = p
        return {'FINISHED'}

    def invoke(self, c, e):
        self.directory = lv(c).launcher or ''
        c.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


class LV_OT_stores(bpy.types.Operator):
    bl_idname = 'lv.stores'
    bl_label = 'Copy texture files for VISE'
    bl_description = "VISE's image loader needs its own copy of the game texture files your livery changes. Shows what is missing first"

    @classmethod
    def poll(cls, c):
        if not lv(c).game or not lv(c).launcher:
            cls.poll_message_set('Choose the game folder and the launcher folder first')
            return False
        return True

    @staticmethod
    def rels(c):
        return set(lv(c).stores.split()) | build.installed_stores(lv(c).launcher)

    def execute(self, c):
        try:
            done = build.copy_stores(lv(c).launcher, lv(c).game, self.rels(c))
        except (ValueError, OSError) as x:
            self.report({'ERROR'}, str(x))
            return {'CANCELLED'}
        self.report({'INFO'}, 'Copied %d texture files' % len(done) if done else 'Nothing to copy')
        return {'FINISHED'}

    def invoke(self, c, e):
        rels = self.rels(c)
        if not rels:
            self.report({'ERROR'}, 'Build a livery first, then this knows which files it needs')
            return {'CANCELLED'}
        try:
            type(self)._need = build.missing_stores(lv(c).launcher, lv(c).game, rels)
        except (ValueError, OSError) as x:
            self.report({'ERROR'}, str(x))
            return {'CANCELLED'}
        if not self._need[1]:
            self.report({'INFO'}, 'All texture files are in place')
            return {'FINISHED'}
        return c.window_manager.invoke_props_dialog(self, width=520, confirm_text='Copy')

    def draw(self, c):
        o, (root, need) = self.layout.column(), self._need
        o.label(text='Copy from the game folder to %s:' % root)
        for rel, size, old in need:
            o.label(text='%s  (%d MB)' % (rel, size >> 20), icon='ERROR' if old else 'FILE')
        o.label(text='The game folder is only read. Blender stops responding until the copy is done.')


CLASSES = (LV_OT_launcher_folder, LV_OT_stores, LV_OT_game_folder, LV_OT_build, LV_OT_start, LV_OT_blank, LV_OT_add_png, LV_OT_add_wrap, LV_FH_drop, LV_OT_add_game, LV_OT_move, LV_OT_duplicate, LV_OT_delete, LV_OT_replace, LV_OT_reload, LV_OT_nudge, LV_OT_rotate, LV_OT_flip, LV_OT_drag, LV_OT_look, LV_OT_here, LV_OT_browse, LV_OT_page, LV_OT_copy_side, LV_OT_panels, LV_OT_save, LV_OT_open, LV_OT_sheet, LV_OT_template, LV_OT_export)
