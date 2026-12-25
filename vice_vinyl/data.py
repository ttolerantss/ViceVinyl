"""What a decal is, and how the list is kept in the .blend file."""
import json
import os
import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty
from . import car, core, library, masks, nodes, overlay

_hold = [0]


class hold:
    """Change several values, then draw once."""
    def __enter__(self):
        _hold[0] += 1

    def __exit__(self, *a):
        _hold[0] -= 1


def stack(scene):
    """Drawing order: bottom layer first. (The list shows the top layer first, like an image editor.)"""
    return [d for d in reversed(scene.livery.decals) if d.image and d.image.size[0]]


def redraw(scene=None):
    if _hold[0]:
        return
    scene = scene or bpy.context.scene
    nodes.rebuild(stack(scene), masks.draw(scene))
    masks.show(scene)
    nodes.switch(scene.livery.on)
    overlay.redraw_views()


def _slot(d):
    s = d.id_data
    k = d.as_pointer()
    return next((r for r, x in enumerate(stack(s)) if x.as_pointer() == k), None)


def _numbers(self, c):
    if not _hold[0]:
        r = _slot(self)
        if r is not None:
            nodes.push(self, r)


def _gate(self, c):
    if not _hold[0] and bpy.data.images.get(nodes.GATE):
        nodes.draw_gate(stack(self.id_data))


def _all(self, c):
    if not _hold[0]:
        redraw(self.id_data)


def _masks(self, c):
    if not _hold[0]:
        redraw(self.id_data)


def _show(self, c):
    if not _hold[0]:
        masks.show(self.id_data)


def _get_w(self): return 100 / max(abs(self.sx), 1e-6)
def _get_h(self): return 100 / max(abs(self.sy), 1e-6)


def _set_size(self, k, v):
    old = abs(getattr(self, k))
    new = 100 / max(v, .05)
    f = new / old
    other = 'sy' if k == 'sx' else 'sx'
    with hold():
        setattr(self, k, getattr(self, k) * f)
        if self.lock:
            setattr(self, other, getattr(self, other) * f)
    _numbers(self, None)


def _set_w(self, v): _set_size(self, 'sx', v)
def _set_h(self, v): _set_size(self, 'sy', v)
def _get_fx(self): return self.sx < 0
def _get_fy(self): return self.sy < 0


def _set_fx(self, v):
    if v != (self.sx < 0):
        self.sx = -self.sx


def _set_fy(self, v):
    if v != (self.sy < 0):
        self.sy = -self.sy


F = FloatProperty
RGB = dict(subtype='COLOR_GAMMA', size=3, min=0, max=1)


class LV_Mask(bpy.types.PropertyGroup):
    uid: IntProperty()
    on: BoolProperty(name='Use', default=True, update=_masks)
    invert: BoolProperty(name='Swap', description='Decals show only inside the mask, not outside it', update=_masks)
    bits: StringProperty(update=_masks)
    own: BoolProperty(description='The area of single decals (their "area"), not a mask for all of them')


class LV_Decal(bpy.types.PropertyGroup):
    image: PointerProperty(type=bpy.types.Image)
    visible: BoolProperty(name='Show', default=True, update=_numbers)
    lock: BoolProperty(name='Keep proportions', default=True, description='Change width and height together')
    sx: F(name='ScaleX', default=10, precision=5, description="The game's value. Inverse: 20 means one twentieth of the sheet. Negative flips the image", update=_numbers)
    sy: F(name='ScaleY', default=10, precision=5, description="The game's value. Inverse: 20 means one twentieth of the sheet. Negative flips the image", update=_numbers)
    tx: F(name='TranslationX', precision=5, step=.1, description="The game's value. The middle of the decal is at 0.5 minus this", update=_numbers)
    ty: F(name='TranslationY', precision=5, step=.1, description="The game's value. The middle of the decal is at 0.5 minus this", update=_numbers)
    rot: F(name='Rotation', precision=3, step=100, description="The game's value, in degrees on the sheet", update=_numbers)
    width: F(name='Width', min=.05, soft_max=100, precision=2, step=10, subtype='PERCENTAGE', description='Share of the decal sheet', get=_get_w, set=_set_w)
    height: F(name='Height', min=.05, soft_max=100, precision=2, step=10, subtype='PERCENTAGE', description='Share of the decal sheet', get=_get_h, set=_set_h)
    flip_x: BoolProperty(name='Flip sideways', get=_get_fx, set=_set_fx)
    flip_y: BoolProperty(name='Flip upside down', get=_get_fy, set=_set_fy)
    opacity: F(name='Opacity', default=1, min=0, max=1, subtype='FACTOR', description='The game has no such setting: on export this is put into the image', update=_numbers)
    panels: StringProperty(name='Panels', description='Panel numbers this decal may cover', update=_gate)
    all_body: BoolProperty(name='Whole body', update=_gate)
    uvset: IntProperty(name='UVSet', default=3, min=2, max=4, description='Which of the car\'s decal maps is used. 3 is the main one', update=_all)
    tint: BoolProperty(name='Three-colour mask', description='Red, green and blue areas of the image are filled with the three colours below (the game\'s useTripleTint)', update=_numbers)
    col_r: FloatVectorProperty(name='Red areas', default=(1, 1, 1), update=_numbers, **RGB)
    col_g: FloatVectorProperty(name='Green areas', default=(.1, .2, .5), update=_numbers, **RGB)
    col_b: FloatVectorProperty(name='Blue areas', default=(.05, .05, .05), update=_numbers, **RGB)
    retro_r: F(name='Red', min=0, max=1, description='How reflective the red areas (or red in the image) are')
    retro_g: F(name='Green', min=0, max=1, description='How reflective the green areas (or green in the image) are')
    retro_b: F(name='Blue', min=0, max=1, description='How reflective the blue areas (or blue in the image) are')
    free: StringProperty(description='Numbers of the masks this decal ignores', update=_numbers)
    area: IntProperty(description='Number of the mask that is this decal\'s own area, 0 = none', update=_numbers)
    record: StringProperty(description='The game record this came from, as JSON')

    def panel_list(self):
        return [int(x) for x in self.panels.replace(' ', '').split(',') if x.isdigit() and int(x) < 256]

    def set_panels(self, ids):
        self.all_body = False
        self.panels = ','.join(str(i) for i in dict.fromkeys(ids))

    def uses(self, uid):
        if any(m.uid == uid and m.own for m in self.id_data.livery.masks):
            return self.area == uid
        return str(uid) not in self.free.split(',')

    def use_mask(self, uid, on):
        if any(m.uid == uid and m.own for m in self.id_data.livery.masks):
            return
        if on != self.uses(uid):
            self.free = ','.join([x for x in self.free.split(',') if x and x != str(uid)] + ([] if on else [str(uid)]))

    def masks_on(self):
        """Places in the mask list of the masks that cut this decal."""
        return [i for i, m in enumerate(self.id_data.livery.masks[:masks.MOST]) if m.on and self.uses(m.uid)]

    def matrix(self):
        return core.matrix(self.sx or 1e-3, self.sy or 1e-3, self.tx, self.ty, self.rot)

    def place(self, sx, sy, cx, cy, rot):
        with hold():
            self.sx, self.sy, self.tx, self.ty, self.rot = sx, sy, .5 - cx, .5 - cy, rot
        _numbers(self, None)


COPY = ('name', 'image', 'visible', 'lock', 'sx', 'sy', 'tx', 'ty', 'rot', 'opacity', 'panels', 'all_body', 'uvset', 'tint', 'col_r', 'col_g', 'col_b', 'retro_r', 'retro_g', 'retro_b', 'free', 'area', 'record')


def copy(a, b):
    with hold():
        for k in COPY:
            setattr(b, k, getattr(a, k))


def _on(self, c):
    nodes.switch(self.on)
    if self.on:
        redraw(self.id_data)


class LV_Livery(bpy.types.PropertyGroup):
    decals: CollectionProperty(type=LV_Decal)
    index: IntProperty()
    on: BoolProperty(name='Show my decals', description='On: the car wears the decals listed here. Off: the baked livery sheets', update=_on)
    fit: BoolProperty(name='Also fit its paint and parts', default=True)
    show_box: BoolProperty(name='Box on the car', default=True, description='Draw a box around the selected decal that you can drag, turn and resize', update=lambda s, c: overlay.redraw_views())
    auto_panels: BoolProperty(name='Choose panels while moving', default=True, description='Let the decal cover whatever panels are under it when you drag it. Panels you picked by hand are kept')
    masks: CollectionProperty(type=LV_Mask)
    mask_index: IntProperty(update=_show)
    show_mask: BoolProperty(name='Show in red', description='Show the selected mask on the car. Turn it off before you render', update=_show)
    mask_both: BoolProperty(name='Both sides of the car', default=True, description='Do the same on the other side of the car')
    mask_size: F(name='Brush, cm', default=6, min=.3, max=100, precision=1, description='Width of the brush on the car')
    auto_reload: BoolProperty(name='Watch the image files', default=True, description='When you save an image in Photoshop or Illustrator, update it here')
    step: F(name='Step', default=1, min=.05, soft_max=20, description='Centimetres per click')
    turn: F(name='Turn', default=1, min=.1, soft_max=90, description='Degrees per click')
    start: EnumProperty(name='Game livery', items=library.livery_items)
    lib_from: EnumProperty(name='Show', items=library.filter_items, update=library.refilter)
    lib_search: StringProperty(name='Search', options={'TEXTEDIT_UPDATE'}, update=library.refilter)
    lib_kind: EnumProperty(name='Kind', items=library.KINDS, update=library.refilter)
    lib_page: IntProperty()
    lib_spot: EnumProperty(name='Put it', items=[('VIEW', "Where I'm looking", 'In the middle of the view'), ('GAME', "The game's spot", 'Where the game itself puts it')])
    sheet: EnumProperty(name='Size', items=[('2048', '2048', ''), ('4096', '4096', ''), ('8192', '8192', '')], default='4096')
    project: StringProperty(subtype='FILE_PATH')
    game: StringProperty(name='Game folder', subtype='DIR_PATH', description='The folder with data.rpf in it. It is only read, never changed')
    launcher: StringProperty(name='Launcher folder', subtype='DIR_PATH', description='The folder of VODKA or larp, with "plugins" in it')
    stores: StringProperty(description='Texture files of the game that the last VISE build changes, one per line')
    show_numbers: BoolProperty(name='Single panels')
    show_values: BoolProperty(name="The game's values")

    def active(self):
        return self.decals[self.index] if 0 <= self.index < len(self.decals) else None

    def active_mask(self):
        return self.masks[self.mask_index] if 0 <= self.mask_index < len(self.masks) else None

    def area_of(self, d):
        """The mask that holds a decal's own area, or None."""
        return next((m for m in self.masks if m.own and m.uid == d.area), None) if d and d.area else None

    def drop_areas(self):
        """Remove areas no decal uses any more."""
        used, now = {d.area for d in self.decals}, self.active_mask()
        now = now.uid if now else None
        for i in reversed(range(len(self.masks))):
            if self.masks[i].own and self.masks[i].uid not in used:
                self.masks.remove(i)
        self.mask_index = next((i for i, m in enumerate(self.masks) if m.uid == now), max(0, len(self.masks) - 1))

    def add(self, at=None):
        """New entry above the selected one (or at list position `at`)."""
        with hold():
            self.decals.add()
            n = len(self.decals) - 1
            at = min(self.index if at is None else at, n) if n else 0
            at = max(at, 0)
            self.decals.move(n, at)
            self.index = at
        return self.decals[at]


# ---- images
def load_image(path, texture=None):
    """Bring a file in as an own copy, kept inside the .blend. Values are read exactly as stored."""
    path = os.path.normpath(bpy.path.abspath(path))
    st = '%d' % os.stat(path).st_mtime_ns
    for im in bpy.data.images:
        if im.get('lv_path') == path and im.get('lv_stamp') == st and im.size[0]:
            return im
    im = bpy.data.images.load(path, check_existing=False)
    im.name = 'LV ' + os.path.basename(path)
    im.colorspace_settings.name = 'Non-Color'
    im.alpha_mode = 'CHANNEL_PACKED'
    if not im.size[0]:
        bpy.data.images.remove(im)
        raise ValueError('Cannot read %s' % os.path.basename(path))
    im.pack()
    im.use_fake_user = False
    im['lv_path'], im['lv_stamp'] = path, st
    if texture:
        im['lv_texture'] = texture
    return im


def reload_changed(scene):
    """Swap in images whose file changed on disk -> number replaced."""
    old = {}
    for d in scene.livery.decals:
        im = d.image
        if im and im.get('lv_path') and im.name not in old:
            try:
                if '%d' % os.stat(im['lv_path']).st_mtime_ns != im.get('lv_stamp'):
                    old[im.name] = load_image(im['lv_path'], im.get('lv_texture'))
            except (OSError, ValueError, RuntimeError):
                pass
    if old:
        with hold():
            for d in scene.livery.decals:
                if d.image and d.image.name in old:
                    d.image = old[d.image.name]
        redraw(scene)
    return len(old)
