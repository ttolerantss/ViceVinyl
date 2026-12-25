"""The ViceVinyl tab (press N in the 3D view)."""
import os
import bpy
from . import car, core, library

TAB = 'ViceVinyl'


class LV_UL_decals(bpy.types.UIList):
    def draw_item(self, c, o, L, d, icon, active, prop, index=0, flt=0):
        r = o.row(align=True)
        r.prop(d, 'visible', text='', emboss=False, icon='HIDE_OFF' if d.visible else 'HIDE_ON')
        r.prop(d, 'name', text='', emboss=False)
        if not d.image:
            r.label(text='', icon='ERROR')


class Base:
    bl_space_type, bl_region_type, bl_category = 'VIEW_3D', 'UI', TAB


class Child(Base):
    bl_parent_id = 'LV_PT_main'

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None


class One(Child):
    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and c.scene.livery.active() is not None


class LV_MT_add(bpy.types.Menu):
    bl_idname = 'LV_MT_add'
    bl_label = 'Add decal'

    def draw(self, c):
        o = self.layout
        o.operator_context = 'INVOKE_DEFAULT'
        o.operator('lv.browse', text='Game decal...', icon='ASSET_MANAGER')
        o.operator('lv.add_png', text='My own image...', icon='IMAGE_DATA')
        o.operator('lv.add_wrap', text='Full wrap...', icon='MATCLOTH')


def draw_decals(o, c, columns, rows):
    """The game's decals as a page of pictures. Clicking a name adds it."""
    L, d = c.scene.livery, library.get()
    r = o.row(align=True)
    r.prop(L, 'lib_search', text='', icon='VIEWZOOM')
    if columns > 4:
        r.prop(L, 'lib_from', text='')
        o.row(align=True).prop(L, 'lib_kind', expand=True)
    else:
        r = o.row(align=True)
        r.prop(L, 'lib_kind', text='')
        r.prop(L, 'lib_from', text='')
    o.row(align=True).prop(L, 'lib_spot', expand=True)
    K = library.found(L)
    n = columns * rows
    last = max(0, (len(K) - 1) // n)
    page = min(L.lib_page, last)
    g = o.grid_flow(row_major=True, columns=columns, even_columns=True, even_rows=True, align=False)
    for k in K[page * n:page * n + n]:
        s = d['stickers'][k]
        q = g.box().column(align=True)
        q.template_icon(library.icon(s['preview']), scale=5)
        q.operator('lv.add_game', text=s['name']).sticker = k
    if not K:
        o.label(text='Nothing matches. Try fewer words', icon='INFO')
    r = o.row(align=True)
    q = r.row(align=True)
    q.enabled = page > 0
    q.operator('lv.page', text='', icon='TRIA_LEFT').to = page - 1
    q = r.row()
    q.alignment = 'CENTER'
    q.label(text='%d to %d of %d' % (page * n + 1, min(page * n + n, len(K)), len(K)) if K else '0')
    q = r.row(align=True)
    q.enabled = page < last
    q.operator('lv.page', text='', icon='TRIA_RIGHT').to = page + 1


class LV_PT_main(Base, bpy.types.Panel):
    bl_label = TAB

    def draw(self, c):
        o, L = self.layout, c.scene.livery
        if not car.host_group():
            o.label(text='Open a vehicle that is set up,', icon='INFO')
            o.label(text='or use "Prepare a vehicle" below')
            return
        o.prop(L, 'on', toggle=True, icon='HIDE_OFF' if L.on else 'HIDE_ON')
        r = o.row()
        r.template_list('LV_UL_decals', '', L, 'decals', L, 'index', rows=7)
        q = r.column(align=True)
        q.menu('LV_MT_add', text='', icon='ADD')
        q.operator('lv.delete', text='', icon='REMOVE')
        q.separator()
        q.operator('lv.move', text='', icon='TRIA_UP').d = -1
        q.operator('lv.move', text='', icon='TRIA_DOWN').d = 1
        q.separator()
        q.operator('lv.duplicate', text='', icon='DUPLICATE')
        r = o.row()
        r.scale_y = 1.4
        r.menu('LV_MT_add', text='Add decal', icon='ADD')


class LV_PT_start(Child, bpy.types.Panel):
    bl_label = 'Start from'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, c):
        o, L = self.layout, c.scene.livery
        if library.get():
            o.prop(L, 'start', text='')
            o.prop(L, 'fit')
            t = library.number_text(library.livery(int(L.start or 0)))
            if t:
                o.label(text=t, icon='INFO')
            o.operator('lv.start', icon='IMPORT')
        else:
            o.label(text='No game decals next to this file', icon='INFO')
        o.operator('lv.blank', icon='FILE_NEW')


class LV_PT_library(Child, bpy.types.Panel):
    bl_label = 'Game decals'
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, c):
        return car.host_group() is not None and library.get() is not None

    def draw(self, c):
        self.layout.operator('lv.browse', text='Open the big view', icon='FULLSCREEN_ENTER')
        w = c.region.width / c.preferences.system.ui_scale
        draw_decals(self.layout, c, max(2, min(4, int(w / 115))), 4)


class LV_PT_place(One, bpy.types.Panel):
    bl_label = 'Position'

    def draw(self, c):
        o, L = self.layout, c.scene.livery
        d = L.active()
        if d.all_body:
            o.label(text='Full wrap: always covers the whole car', icon='INFO')
            o.prop(d, 'opacity', slider=True)
            return
        r = o.row(align=True)
        r.scale_y = 1.3
        r.operator('lv.look', icon='HIDE_OFF')
        r.operator('lv.here', icon='PIVOT_CURSOR')
        o.prop(L, 'show_box')
        r = o.row()
        q = r.column(align=True)
        for row in ((None, (0, 1, 'TRIA_UP'), None), ((-1, 0, 'TRIA_LEFT'), None, (1, 0, 'TRIA_RIGHT')), (None, (0, -1, 'TRIA_DOWN'), None)):
            g = q.row(align=True)
            for b in row:
                if b:
                    p = g.operator('lv.nudge', text='', icon=b[2])
                    p.x, p.y = b[0], b[1]
                else:
                    g.label(text='', icon='BLANK1')
        q = r.column(align=True)
        q.prop(L, 'step', text='cm')
        g = q.row(align=True)
        g.operator('lv.rotate', text='', icon='LOOP_BACK').by = -L.turn
        g.prop(L, 'turn', text='°')
        g.operator('lv.rotate', text='', icon='LOOP_FORWARDS').by = L.turn
        q.operator('lv.rotate', text='Set upright').upright = True
        r = o.row(align=True)
        q = r.column(align=True)
        q.prop(d, 'width')
        q.prop(d, 'height')
        r.prop(d, 'lock', text='', icon='LINKED' if d.lock else 'UNLINKED')
        r = o.row(align=True)
        r.prop(d, 'flip_x', toggle=True)
        r.prop(d, 'flip_y', toggle=True)
        o.prop(d, 'opacity', slider=True)
        b = o.box()
        b.label(text='Copy to other side', icon='MOD_MIRROR')
        r = b.row(align=True)
        r.operator('lv.copy_side', text='Keep readable').readable = True
        r.operator('lv.copy_side', text='Mirror').readable = False


def draw_area(o, c):
    """Faces for one decal, finer than whole panels."""
    L = c.scene.livery
    d = L.active()
    m = L.area_of(d)
    b = o.box().column()
    b.label(text='Only parts of a panel', icon='FACESEL')
    if c.mode == 'EDIT_MESH':
        b.label(text='For: ' + d.name)
        q = b.column(align=True)
        q.scale_y = 1.2
        q.operator('lv.area_faces', text='Show only on these').mode = 'ONLY'
        if m:
            q.operator('lv.area_faces', text='Add these').mode = 'ADD'
        q.operator('lv.area_faces', text='Cut these out').mode = 'CUT'
        b.operator('lv.area_done', icon='CHECKMARK')
        return
    q = b.column(align=True)
    q.scale_y = 1.2
    q.operator('lv.area_edit', icon='EDITMODE_HLT')
    for op, text, icon in (('lv.area_pick', 'Paint faces', 'BRUSH_DATA'), ('lv.area_shape', 'Draw a shape', 'MESH_DATA')):
        b.label(text=text, icon=icon)
        r = b.row(align=True)
        r.scale_y = 1.2
        r.operator(op, text='Show here').cut = False
        r.operator(op, text='Cut out').cut = True
    if m:
        b.prop(m, 'on', text='Use its own area')
        b.operator('lv.area_clear', icon='X')


class LV_PT_panels(One, bpy.types.Panel):
    bl_label = 'Where it may show'

    def draw(self, c):
        o, L = self.layout, c.scene.livery
        d = L.active()
        draw_area(o, c)
        if d.all_body:
            o.label(text='Full wrap: all paint, no glass', icon='INFO')
            return
        o.prop(L, 'auto_panels')
        r = o.row(align=True)
        r.operator('lv.panels', text='Auto').mode = 'AUTO'
        r.operator('lv.panels', text='All body').mode = 'ALL'
        r.operator('lv.panels', text='None').mode = 'NONE'
        now, there = set(d.panel_list()), car.ids_on_car()
        g = o.grid_flow(row_major=True, columns=2, align=True)
        for name, ids in car.GROUPS:
            real = [i for i in ids if there is None or i in there]
            if not real:
                continue
            on = d.all_body and not set(real) & set(core.GLASS) or bool(real) and all(i in now for i in real)
            part = not on and any(i in now for i in ids)
            p = g.operator('lv.panels', text=name + (' (part)' if part else ''), depress=on or part)
            p.mode, p.ids = 'TOGGLE', ','.join(map(str, ids))
        o.prop(L, 'show_numbers', icon='TRIA_DOWN' if L.show_numbers else 'TRIA_RIGHT', emboss=False)
        if L.show_numbers:
            q = o.column(align=True)
            for i in sorted((there or set(car.SINGLE)) | now):
                if i < 128 and i != 63:
                    p = q.operator('lv.panels', text='%d  %s' % (i, car.panel_name(i)), depress=i in now)
                    p.mode, p.ids = 'TOGGLE', str(i)


class LV_UL_masks(bpy.types.UIList):
    def draw_item(self, c, o, L, m, icon, active, prop, index=0, flt=0):
        r = o.row(align=True)
        r.prop(m, 'on', text='', emboss=False, icon='CHECKBOX_HLT' if m.on else 'CHECKBOX_DEHLT')
        r.prop(m, 'name', text='', emboss=False)
        if not m.bits:
            r.label(text='empty')


class LV_PT_masks(Child, bpy.types.Panel):
    bl_label = 'Masks'

    def draw(self, c):
        o, L = self.layout, c.scene.livery
        if not len(L.masks):
            o.label(text='Keep decals off trim, pillars or any area')
        else:
            r = o.row()
            r.template_list('LV_UL_masks', '', L, 'masks', L, 'mask_index', rows=3)
            q = r.column(align=True)
            q.operator('lv.mask_add', text='', icon='ADD')
            q.operator('lv.mask_delete', text='', icon='REMOVE')
        q = o.column(align=True)
        q.scale_y = 1.2
        q.operator('lv.mask_pick', icon='RESTRICT_SELECT_OFF')
        q.operator('lv.mask_brush', icon='BRUSH_DATA')
        q.operator('lv.mask_shape', icon='MESH_DATA')
        if c.mode == 'EDIT_MESH':
            q.operator('lv.mask_faces', icon='FACESEL')
        o.prop(L, 'mask_both')
        o.prop(L, 'mask_size')
        m = L.active_mask()
        if not m:
            return
        r = o.row(align=True)
        r.prop(L, 'show_mask', toggle=True)
        r.prop(m, 'invert', toggle=True, text='Show only inside')
        d = L.active()
        if m.own:
            o.label(text='Only for: ' + (', '.join(x.name for x in L.decals if x.area == m.uid) or 'no decal'), icon='FACESEL')
        elif d:
            b = o.box().column(align=True)
            b.label(text='Cuts these decals')
            on = d.uses(m.uid)
            b.operator('lv.mask_use', text='Selected: ' + d.name, icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT', depress=on).mode = 'TOGGLE'
            r = b.row(align=True)
            r.operator('lv.mask_use', text='Every decal').mode = 'ALL'
            r.operator('lv.mask_use', text='Only this one').mode = 'ONLY'
        o.operator('lv.mask_clear', icon='X')


class LV_PT_look(One, bpy.types.Panel):
    bl_label = 'Image and colours'

    def draw(self, c):
        o, L = self.layout, c.scene.livery
        d = L.active()
        if d.image:
            o.label(text='%s, %d x %d' % (d.image.name.removeprefix('LV '), *d.image.size))
        r = o.row(align=True)
        r.operator('lv.replace', icon='FILE_REFRESH')
        r.operator('lv.reload', text='', icon='RECOVER_LAST')
        o.prop(L, 'auto_reload')
        if d.all_body:
            return
        o.prop(d, 'tint')
        if d.tint:
            q = o.column(align=True)
            q.prop(d, 'col_r')
            q.prop(d, 'col_g')
            q.prop(d, 'col_b')
        o.label(text='Reflective at night (saved, not shown here)')
        r = o.row(align=True)
        r.prop(d, 'retro_r', slider=True)
        r.prop(d, 'retro_g', slider=True)
        r.prop(d, 'retro_b', slider=True)
        o.prop(L, 'show_values', icon='TRIA_DOWN' if L.show_values else 'TRIA_RIGHT', emboss=False)
        if L.show_values:
            q = o.column(align=True)
            for k in ('uvset', 'sx', 'sy', 'tx', 'ty', 'rot', 'panels'):
                q.prop(d, k)


class LV_PT_files(Child, bpy.types.Panel):
    bl_label = 'Save and export'

    def draw(self, c):
        o, L = self.layout, c.scene.livery
        r = o.row(align=True)
        r.operator('lv.open', text='Open', icon='FILE_FOLDER')
        r.operator('lv.save', text='Save', icon='FILE_TICK')
        r = o.row(align=True)
        r.prop(L, 'sheet', text='')
        r.operator('lv.sheet', text='Flat sheet', icon='IMAGE_DATA')
        o.operator('lv.template', icon='MESH_GRID')
        o.operator('lv.export', icon='EXPORT')
        r = o.row(align=True)
        r.label(text=os.path.basename(L.game.rstrip('/\\')) or 'No game folder yet', icon='CHECKMARK' if L.game else 'ERROR')
        r.operator('lv.game_folder', text='Game folder', icon='FILE_FOLDER')
        r = o.row()
        r.scale_y = 1.4
        r.operator('lv.build', icon='PACKAGE')
        r = o.row(align=True)
        r.label(text=os.path.basename(L.launcher.rstrip('/\\')) or 'No launcher folder yet', icon='CHECKMARK' if L.launcher else 'INFO')
        r.operator('lv.launcher_folder', text='Launcher folder', icon='FILE_FOLDER')
        o.operator('lv.stores', icon='COPYDOWN')


CLASSES = (LV_UL_decals, LV_UL_masks, LV_MT_add, LV_PT_main, LV_PT_start, LV_PT_library, LV_PT_place, LV_PT_panels, LV_PT_masks, LV_PT_look, LV_PT_files)
