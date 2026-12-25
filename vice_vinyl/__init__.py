# SPDX-License-Identifier: GPL-3.0-or-later
"""ViceVinyl: place decals on GTA VI vehicles in Blender and export the livery."""
import bpy
from bpy.app.handlers import persistent
import sys

# Updating the add-on while Blender is open: Blender runs this file again but keeps the old parts in memory.
for _name in [n for n in sys.modules if n.startswith(__name__ + '.')]:
    globals().pop(_name[len(__name__) + 1:].split('.')[0], None)
    del sys.modules[_name]

from . import build, car, core, data, files, game, library, masks, masktools, nodes, ops, overlay, setup, ui

CLASSES = (data.LV_Mask, data.LV_Decal, data.LV_Livery) + ops.CLASSES + masktools.CLASSES + overlay.CLASSES + ui.CLASSES + setup.CLASSES


def _refresh():
    for s in bpy.data.scenes:
        if len(s.livery.decals) or s.livery.on or len(s.livery.masks):
            data.redraw(s)


@persistent
def loaded(*_):
    car.forget()
    library.forget()
    masks.forget()
    overlay.forget()
    overlay.state['tool'] = None
    nodes._drawn.update(pages=None, masks=None)
    if car.host_group():
        _refresh()


@persistent
def undone(*_):
    overlay.forget()
    if car.host_group():
        nodes._drawn.update(pages=None, masks=None)
        _refresh()


@persistent
def saving(*_):
    nodes.pack_dirty()


def watch():
    try:
        s = bpy.context.scene
        if s and s.livery.on and s.livery.auto_reload and not bpy.app.is_job_running('RENDER'):
            data.reload_changed(s)
    except Exception as x:          # a timer that raises is dropped by Blender
        print('ViceVinyl:', x)
    return 2.0


HOOKS = (('load_post', loaded), ('undo_post', undone), ('redo_post', undone), ('save_pre', saving))


def register():
    for k in CLASSES:
        bpy.utils.register_class(k)
    bpy.types.Scene.livery = bpy.props.PointerProperty(type=data.LV_Livery)
    bpy.types.Scene.livery_setup = bpy.props.PointerProperty(type=setup.LV_Setup)
    for n, f in HOOKS:
        getattr(bpy.app.handlers, n).append(f)
    overlay.start()
    if not bpy.app.background:
        bpy.app.timers.register(watch, first_interval=2, persistent=True)


def unregister():
    overlay.stop()
    if bpy.app.timers.is_registered(watch):
        bpy.app.timers.unregister(watch)
    for n, f in HOOKS:
        h = getattr(bpy.app.handlers, n)
        if f in h:
            h.remove(f)
    library.forget()
    car.forget()
    del bpy.types.Scene.livery
    del bpy.types.Scene.livery_setup
    for k in reversed(CLASSES):
        bpy.utils.unregister_class(k)
