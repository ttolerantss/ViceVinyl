"""Loads the add-on from the source folder and the vehicle's own panel, in background Blender."""
import os, sys, bpy
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import vice_vinyl as V
def start():
    if not hasattr(bpy.types.Scene, 'livery'): V.register()
    if 'vehicle_panel.py' in bpy.data.texts and not hasattr(bpy.types.Scene, 'pv_livery'):
        exec(compile(bpy.data.texts['vehicle_panel.py'].as_string(), 'p', 'exec'), {'__name__': 'p'})
    V.loaded(); return bpy.context.scene, bpy.context.scene.livery
args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
