"""Prepare vehicle: turn a car somebody imported themselves into one the decal tools can use.

The game stores what is needed on the mesh itself:
  - several UV maps; the third is the decal map (the second and fourth are used now and then)
  - a panel number per vertex: alpha of the second vertex colour on paint, red of the first on glass
This copies both under fixed names and hooks the decal layers into the paint and glass materials.
Materials keep everything they had: decals are laid over them."""
import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, StringProperty
from . import car, core, nodes

GLASS_WORDS = ('glass', 'window', 'windscreen', 'windshield', '0xfa9cc069')
PAINT_WORDS = ('paint', 'body', 'carpaint', 'exterior', 'livery', 'decal', '0x4aa38282', '0x921b19e5')
SKIP_WORDS = ('interior', 'int_', 'tyre', 'tire', 'wheel', 'rim', 'light', 'lens', 'lamp', 'plate', 'brake', 'seat', 'dash')


class LV_Role(bpy.types.PropertyGroup):
    mat: StringProperty()
    role: EnumProperty(name='Use as', items=[('SKIP', 'Leave alone', 'No decals here'), ('PAINT', 'Paint', 'Bodywork that decals can cover'), ('GLASS', 'Glass', 'Windows that decals can cover')])


def meshes(c):
    return [o for o in c.selected_objects if o.type == 'MESH']


def guess(name):
    n = name.lower()
    if any(w in n for w in GLASS_WORDS):
        return 'GLASS'
    if any(w in n for w in SKIP_WORDS):
        return 'SKIP'
    return 'PAINT' if any(w in n for w in PAINT_WORDS) else 'SKIP'


def read_colour(me, index, channel):
    """One channel of the index-th colour layer as 0..255 per face corner, or None."""
    if index >= len(me.color_attributes):
        return None
    a = me.color_attributes[index]
    q = np.empty(len(a.data) * 4, np.float32)
    a.data.foreach_get('color_srgb' if a.data_type == 'BYTE_COLOR' else 'color', q)
    q = q.reshape(-1, 4)[:, channel] * 255
    if a.domain == 'POINT':
        vi = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get('vertex_index', vi)
        q = q[vi]
    return q


def write_panels(me, values):
    """values per face corner -> one panel number per face."""
    st = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get('loop_start', st)
    a = me.attributes.get('panel')
    if a and (a.domain != 'FACE' or a.data_type != 'FLOAT'):
        me.attributes.remove(a)
        a = None
    a = a or me.attributes.new('panel', 'FLOAT', 'FACE')
    a.data.foreach_set('value', np.rint(values[st]).astype(np.float32))


def host():
    """The hook every decal goes through. Vehicle files that already have baked liveries bring their own."""
    g = car.host_group()
    if g:
        return g
    g = bpy.data.node_groups.new(car.HOST, 'ShaderNodeTree')
    for n, k in (('Livery Color', 'Color'), ('Livery Alpha', 'Float'), ('Window Color', 'Color'), ('Window Alpha', 'Float')):
        g.interface.new_socket(n, in_out='OUTPUT', socket_type='NodeSocket' + k)
    g.nodes.new('NodeGroupOutput')
    for q in g.interface.items_tree:
        if q.socket_type == 'NodeSocketFloat':
            q.default_value = 0
    return g


def hook(m, glass):
    """Lay the decals over whatever the material looks like now."""
    if car.paintable(m):
        return True
    if not m.node_tree:
        m.use_nodes = True
    t = m.node_tree
    p = next((n for n in t.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not p:
        return False
    g = t.nodes.new('ShaderNodeGroup')
    g.node_tree, g.label = host(), 'Decals'
    g.location = p.location.x - 500, p.location.y + 250
    al = g.outputs['Window Alpha' if glass else 'Livery Alpha']

    def lay(sock, over, kind, target=None):
        n = t.nodes.new('ShaderNodeMix')
        n.data_type = kind
        i, j, k = (6, 7, 2) if kind == 'RGBA' else (2, 3, 0)
        s = p.inputs[sock]
        t.links.new(al, n.inputs[0])
        if s.links:
            t.links.new(s.links[0].from_socket, n.inputs[i])
        else:
            n.inputs[i].default_value = s.default_value
        if over is not None:
            t.links.new(over, n.inputs[j])
        else:
            n.inputs[j].default_value = target
        t.links.new(n.outputs[k], s)
        n.location = p.location.x - 220, p.location.y + 250 - 180 * len([q for q in t.nodes if q.type == 'MIX'])
    lay('Base Color', g.outputs['Window Color' if glass else 'Livery Color'], 'RGBA')
    lay('Alpha', None, 'FLOAT', 1.) if glass else lay('Metallic', None, 'FLOAT', 0.)
    return True


def prepare(c, obs, roles, uv3, uv2, uv4, read_panels):
    """-> plain-language report lines."""
    say, found, warn = [], set(), []
    done = 0
    glass = {n for n, r in roles.items() if r == 'GLASS'}
    use = {n for n, r in roles.items() if r != 'SKIP'}
    if not use:
        return ['Mark at least one material as Paint'], False
    for o in obs:
        me = o.data
        if not any(m and m.name in use for m in me.materials):
            continue
        if uv3 >= len(me.uv_layers):
            warn.append('%s has only %d UV map(s), so it has no decal map' % (o.name, len(me.uv_layers)))
            continue
        if me.users > 1:
            o.data = me = me.copy()
        old = {}
        for name, k in (('Livery', uv3), ('UV1', uv2), ('UV3', uv4)):
            if 0 <= k < len(me.uv_layers):
                q = np.empty(len(me.loops) * 2, np.float32)
                me.uv_layers[k].uv.foreach_get('vector', q)
                old[name] = q
        for name, q in old.items():
            l = me.uv_layers.get(name) or me.uv_layers.new(name=name, do_init=False)
            if l is None:
                warn.append('%s has no room for another UV map (8 is the limit)' % o.name)
                break
            l.uv.foreach_set('vector', q)
        if 'Livery' not in me.uv_layers:
            continue
        mi = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get('material_index', mi)
        tot = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get('loop_total', tot)
        isg = np.array([bool(m and m.name in glass) for m in me.materials] or [False])[mi]
        isg = np.repeat(isg, tot)
        if read_panels:
            body, win = read_colour(me, 1, 3), read_colour(me, 0, 0)
            v = np.full(len(me.loops), 63.)
            if body is not None:
                v[~isg] = np.rint(body[~isg])
            else:
                warn.append('%s has no second vertex colour, so its panels are unknown' % o.name)
            if win is not None and isg.any():
                w = np.rint(win[isg])
                v[isg] = np.where((w >= 93) & (w <= 108), w + 128, w)
            write_panels(me, v)
        elif 'panel' not in me.attributes:
            write_panels(me, np.full(len(me.loops), 63.))
        for m in me.materials:
            if m and m.name in use and not hook(m, m.name in glass):
                warn.append('%s has no Principled BSDF, so decals cannot be laid on it' % m.name)
        done += 1
    car.forget()
    k = car.get(True)
    if not done or not k:
        return warn + ['Nothing was set up'], False
    ids = [i for i in sorted(k.ids) if i < 128 and i != 63]
    say.append('%d mesh(es) ready' % done)
    named = [g for g, p in car.GROUPS if set(p) & set(ids)]
    if len(named) >= 3:
        say.append('Panels found: ' + ', '.join(named))
    else:
        warn.append('Few or no panel numbers were found. Set them by hand with "Set panel"')
    lo, hi = k.P.min((0, 1)), k.P.max((0, 1))
    size = hi - lo
    if size[1] < size[0]:
        warn.append('The car should point along Y with its front towards +Y. Rotate it, then apply the rotation (Ctrl + A)')
    if not 1 < size.max() < 40:
        warn.append('The car is %.1f m long. Scale it to real size, or widths in cm will be wrong' % size.max())
    nodes.install()
    c.scene.livery.on = True
    return say + warn, not warn


# ---- buttons
class LV_OT_scan(bpy.types.Operator):
    bl_idname = 'lv.scan'
    bl_label = 'Look at the selected meshes'
    bl_description = 'List the materials of the selected car parts and guess which are paint and glass'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        return bool(meshes(c))

    def execute(self, c):
        S = c.scene.livery_setup
        keep = {r.mat: r.role for r in S.roles}
        S.roles.clear()
        for m in dict.fromkeys(m.name for o in meshes(c) for m in o.data.materials if m):
            r = S.roles.add()
            r.mat, r.role = m, keep.get(m) or guess(m)
        return {'FINISHED'}


class LV_OT_prepare(bpy.types.Operator):
    bl_idname = 'lv.prepare'
    bl_label = 'Prepare vehicle'
    bl_description = 'Set the selected meshes up for decals. Existing materials are kept'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        return bool(meshes(c)) and len(c.scene.livery_setup.roles) > 0

    def execute(self, c):
        S = c.scene.livery_setup
        say, ok = prepare(c, meshes(c), {r.mat: r.role for r in S.roles}, S.uv3 - 1, S.uv2 - 1, S.uv4 - 1, S.read_panels)
        S.report = '\n'.join(say)
        self.report({'INFO'} if ok else {'WARNING'}, say[0])
        return {'FINISHED'}


class LV_OT_set_panel(bpy.types.Operator):
    bl_idname = 'lv.set_panel'
    bl_label = 'Set panel'
    bl_description = 'Give the selected faces (Edit Mode) or whole selected objects this panel number'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, c):
        return bool(meshes(c)) or c.mode == 'EDIT_MESH'

    def execute(self, c):
        p, n = int(c.scene.livery_setup.panel), 0
        edit = c.mode == 'EDIT_MESH'
        obs = list(c.objects_in_mode) if edit else meshes(c)
        if edit:
            bpy.ops.object.mode_set(mode='OBJECT')
        for o in obs:
            me = o.data
            a = me.attributes.get('panel')
            if not a or a.domain != 'FACE':
                old = None
                if a and a.domain == 'POINT':
                    old = np.empty(len(me.vertices), np.float32)
                    a.data.foreach_get('value', old)
                    vi = np.empty(len(me.loops), np.int32)
                    me.loops.foreach_get('vertex_index', vi)
                    old = old[vi]
                write_panels(me, old if old is not None else np.full(len(me.loops), 63.))
                a = me.attributes['panel']
            v = np.empty(len(me.polygons), np.float32)
            a.data.foreach_get('value', v)
            s = np.ones(len(v), bool)
            if edit:
                me.polygons.foreach_get('select', s)
            v[s] = p + 128 if p in core.GLASS else p
            a.data.foreach_set('value', v)
            me.update()
            n += int(s.sum())
        if edit:
            bpy.ops.object.mode_set(mode='EDIT')
        car.forget()
        self.report({'INFO'}, '%d face(s) are now %s' % (n, car.panel_name(p)))
        return {'FINISHED'}


class LV_Setup(bpy.types.PropertyGroup):
    roles: CollectionProperty(type=LV_Role)
    uv3: IntProperty(name='Decal map', default=3, min=1, max=8, description='Which UV map of the mesh is the decal map, counted from the top of the list. In the game it is the third')
    uv2: IntProperty(name='Second map', default=2, min=0, max=8, description='Used by a few window decals. 0 = none')
    uv4: IntProperty(name='Fourth map', default=4, min=0, max=8, description='Used by a few vehicles. 0 = none')
    read_panels: BoolProperty(name='Read panel numbers from the mesh', default=True, description='From the vertex colours, where the game keeps them. Turn off if your import has none, then set panels by hand')
    panel: EnumProperty(name='Panel', items=[(str(i), n, 'Number %d' % i) for i, n in sorted(car.SINGLE.items())])
    report: StringProperty()


class LV_PT_setup(bpy.types.Panel):
    bl_label = 'Prepare a vehicle'
    bl_space_type, bl_region_type, bl_category = 'VIEW_3D', 'UI', 'ViceVinyl'
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 9

    def draw(self, c):
        o, S = self.layout, c.scene.livery_setup
        o.label(text='1. Select the car\'s meshes')
        o.operator('lv.scan', icon='VIEWZOOM')
        if len(S.roles):
            o.label(text='2. Say what each material is')
            q = o.column(align=True)
            for r in S.roles:
                g = q.row(align=True).split(factor=.55, align=True)
                g.label(text=r.mat)
                g.prop(r, 'role', text='')
            q = o.column(align=True)
            q.prop(S, 'uv3')
            q.prop(S, 'uv2')
            q.prop(S, 'uv4')
            o.prop(S, 'read_panels')
            o.label(text='3. Set it up')
            o.operator('lv.prepare', icon='CHECKMARK')
        for l in S.report.split('\n') if S.report else ():
            o.label(text=l)
        b = o.box()
        b.label(text='Panels by hand')
        b.prop(S, 'panel', text='')
        b.operator('lv.set_panel')


CLASSES = (LV_Role, LV_Setup, LV_OT_scan, LV_OT_prepare, LV_OT_set_panel, LV_PT_setup)
