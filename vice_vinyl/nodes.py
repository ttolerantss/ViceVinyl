"""Live drawing: every decal is sampled from its own pixels through the car's decal map.

All images sit side by side on a few big "pages" so the number of decals is not limited by the
graphics card's texture slots. No image is resized. A small "gate" image says which panels each decal may cover."""
import numpy as np
import bpy
from . import core, car

LAYERS, PLACE, INK, GATE, MASK = 'LV Layers', 'LV Place', 'LV Ink', 'LV Gate', 'LV Mask %d'
PAD, WIDE, TALL = 32, 8256, 4160
MAX = 256
_drawn = {'pages': None, 'masks': None}


# ---- node helpers
def _m(t, op, a, b=None, c=None):
    n = t.nodes.new('ShaderNodeMath')
    n.operation = op
    for k, x in enumerate((a, b, c)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[k].default_value = x
        else:
            t.links.new(x, n.inputs[k])
    return n.outputs[0]


def _v(t, op, a, b=None, c=None, scale=None):
    n = t.nodes.new('ShaderNodeVectorMath')
    n.operation = op
    for k, x in enumerate((a, b, c)):
        if x is None:
            continue
        if isinstance(x, tuple):
            n.inputs[k].default_value = x
        else:
            t.links.new(x, n.inputs[k])
    if scale is not None:
        if isinstance(scale, (int, float)):
            n.inputs['Scale'].default_value = scale
        else:
            t.links.new(scale, n.inputs['Scale'])
    return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH') else n.outputs[0]


def _xyz(t, *a):
    n = t.nodes.new('ShaderNodeCombineXYZ')
    for k, x in enumerate(a):
        if isinstance(x, (int, float)):
            n.inputs[k].default_value = x
        else:
            t.links.new(x, n.inputs[k])
    return n.outputs[0]


def _split(t, x):
    n = t.nodes.new('ShaderNodeSeparateXYZ')
    t.links.new(x, n.inputs[0])
    return n.outputs


def _mixv(t, f, a, b):
    n = t.nodes.new('ShaderNodeMix')
    n.data_type = 'VECTOR'
    for k, x in ((0, f), (4, a), (5, b)):
        t.links.new(x, n.inputs[k])
    return n.outputs[1]


def _group(name, ins, outs):
    g = bpy.data.node_groups.get(name)
    if g:
        return g, None, None
    g = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    for n, k in ins:
        g.interface.new_socket(n, in_out='INPUT', socket_type='NodeSocket' + k)
    for n, k in outs:
        g.interface.new_socket(n, in_out='OUTPUT', socket_type='NodeSocket' + k)
    return g, g.nodes.new('NodeGroupInput').outputs, g.nodes.new('NodeGroupOutput').inputs


def _tidy(g):
    """Lay nodes out left to right, so the graph can be read."""
    depth = {}
    for _ in range(60):
        moved = False
        for l in g.links:
            d = depth.get(l.from_node.name, 0) + 1
            if depth.get(l.to_node.name, 0) < d and d < 400:
                depth[l.to_node.name] = d
                moved = True
        if not moved:
            break
    rows = {}
    for n in g.nodes:
        d = depth.get(n.name, 0)
        n.location = d * 190, -rows.get(d, 0) * 210
        rows[d] = rows.get(d, 0) + 1


def place_group():
    g, i, o = _group(PLACE, [(n, 'Vector' if n == 'Map' else 'Float') for n in ('Map', 'CX', 'CY', 'M00', 'M01', 'M10', 'M11', 'Left', 'Top', 'Width', 'Height')], [('Page spot', 'Vector'), ('Inside', 'Float')])
    if i is None:
        return g
    s = _split(g, i['Map'])
    x, y = _m(g, 'SUBTRACT', s[0], i['CX']), _m(g, 'SUBTRACT', _m(g, 'SUBTRACT', 1., s[1]), i['CY'])
    a = _m(g, 'ADD', _m(g, 'ADD', _m(g, 'MULTIPLY', x, i['M00']), _m(g, 'MULTIPLY', y, i['M01'])), .5)
    b = _m(g, 'ADD', _m(g, 'ADD', _m(g, 'MULTIPLY', x, i['M10']), _m(g, 'MULTIPLY', y, i['M11'])), .5)
    near = _m(g, 'MINIMUM', _m(g, 'MINIMUM', a, _m(g, 'SUBTRACT', 1., a)), _m(g, 'MINIMUM', b, _m(g, 'SUBTRACT', 1., b)))
    ca, cb = _m(g, 'MINIMUM', _m(g, 'MAXIMUM', a, 0.), 1.), _m(g, 'MINIMUM', _m(g, 'MAXIMUM', b, 0.), 1.)
    g.links.new(_xyz(g, _m(g, 'ADD', i['Left'], _m(g, 'MULTIPLY', ca, i['Width'])), _m(g, 'SUBTRACT', i['Top'], _m(g, 'MULTIPLY', cb, i['Height'])), 0.), o[0])
    g.links.new(_m(g, 'GREATER_THAN', near, 0.), o[1])
    _tidy(g)
    return g


def ink_group():
    g, i, o = _group(INK, [('Pixel', 'Color'), ('Pixel alpha', 'Float'), ('Inside', 'Float'), ('Gate', 'Float'), ('Opacity', 'Float'), ('Three colours', 'Float'), ('Red area', 'Vector'), ('Green area', 'Vector'), ('Blue area', 'Vector'), ('Under', 'Vector'), ('Under alpha', 'Float')], [('Colour', 'Vector'), ('Alpha', 'Float')])
    if i is None:
        return g
    s = g.nodes.new('ShaderNodeSeparateColor')
    g.links.new(i['Pixel'], s.inputs[0])
    w = _m(g, 'ADD', _m(g, 'ADD', s.outputs[0], s.outputs[1]), s.outputs[2])
    mix = _v(g, 'ADD', _v(g, 'ADD', _v(g, 'SCALE', i['Red area'], scale=s.outputs[0]), _v(g, 'SCALE', i['Green area'], scale=s.outputs[1])), _v(g, 'SCALE', i['Blue area'], scale=s.outputs[2]))
    tint = _v(g, 'SCALE', mix, scale=_m(g, 'DIVIDE', 1., _m(g, 'MAXIMUM', w, 1e-5)))
    px = _xyz(g, *s.outputs[:3])
    plain = _v(g, 'SCALE', px, scale=_m(g, 'DIVIDE', 1., _m(g, 'MAXIMUM', i['Pixel alpha'], 1e-5)))
    c = _split(g, _mixv(g, i['Three colours'], plain, tint))
    lin = []
    for k in range(3):          # screen colour -> light, the exact sRGB curve
        hi = _m(g, 'POWER', _m(g, 'MULTIPLY', _m(g, 'ADD', c[k], .055), 1 / 1.055), 2.4)
        lo = _m(g, 'MULTIPLY', c[k], 1 / 12.92)
        f = _m(g, 'GREATER_THAN', c[k], .04045)
        lin.append(_m(g, 'ADD', _m(g, 'MULTIPLY', hi, f), _m(g, 'MULTIPLY', lo, _m(g, 'SUBTRACT', 1., f))))
    a = _m(g, 'ADD', _m(g, 'MULTIPLY', _m(g, 'MINIMUM', i['Pixel alpha'], w), i['Three colours']), _m(g, 'MULTIPLY', i['Pixel alpha'], _m(g, 'SUBTRACT', 1., i['Three colours'])))
    a = _m(g, 'MULTIPLY', _m(g, 'MULTIPLY', a, i['Inside']), _m(g, 'MULTIPLY', i['Gate'], i['Opacity']))
    k = _m(g, 'SUBTRACT', 1., a)
    g.links.new(_v(g, 'ADD', _v(g, 'SCALE', _xyz(g, *lin), scale=a), _v(g, 'SCALE', i['Under'], scale=k)), o[0])
    g.links.new(_m(g, 'ADD', a, _m(g, 'MULTIPLY', i['Under alpha'], k)), o[1])
    _tidy(g)
    return g


# ---- images
def pixels(im):
    """uint8 rows, top row first, straight alpha, exactly as stored in the file."""
    w, h = im.size
    if not w or not h:
        return None
    a = np.empty(w * h * im.channels, np.float32)
    im.pixels.foreach_get(a)
    a = a.reshape(h, w, im.channels)[::-1]
    if im.channels == 1:
        a = np.repeat(a, 3, 2)
    if a.shape[2] == 3:
        a = np.concatenate([a, np.ones((h, w, 1), np.float32)], 2)
    return (a.clip(0, 1) * 255 + .5).astype(np.uint8)


def new_image(name, w, h):
    im = bpy.data.images.get(name)
    if im and tuple(im.size) != (w, h):
        bpy.data.images.remove(im)
        im = None
    if not im:
        im = bpy.data.images.new(name, w, h, alpha=True, is_data=True)
        im.colorspace_settings.name = 'Non-Color'
        im.alpha_mode = 'CHANNEL_PACKED'
        im.use_fake_user = True
    return im


def layout_pages(sizes):
    """Shelf packing. sizes {name: (w, h)} -> ({name: (page, x, y)}, [(W, H)...])."""
    spots, pages, x, y, row, wide = {}, [], 0, 0, 0, 0
    for n, (w, h) in sorted(sizes.items(), key=lambda q: (-q[1][1], -q[1][0], q[0])):
        w, h = w + 2 * PAD, h + 2 * PAD
        W = max(WIDE, w)
        if not pages or pages[-1][0] < w or (x + w > pages[-1][0] and y + row + h > TALL) or (y + h > TALL and x == 0 and y):
            pages.append([W, 0, 0])
            x = y = row = 0
        elif x + w > pages[-1][0]:
            y, x, row = y + row, 0, 0
        spots[n] = (len(pages) - 1, x + PAD, y + PAD)
        x, row = x + w, max(row, h)
        pages[-1][1] = max(pages[-1][1], y + h)
        pages[-1][2] = max(pages[-1][2], x)
    return spots, [(-(-p[2] // 4) * 4, -(-p[1] // 4) * 4) for p in pages]


def stamp(im):
    return '%s|%dx%d|%s' % (im.name, im.size[0], im.size[1], im.get('lv_stamp', 0))


def build_pages(images):
    sizes = {im.name: tuple(im.size) for im in images}
    spots, pages = layout_pages(sizes)
    sig = '\n'.join(sorted(stamp(im) for im in images))
    names = ['LV Page %d' % (k + 1) for k in range(len(pages))]
    have = [bpy.data.images.get(n) for n in names]
    fresh = all(h and tuple(h.size) == p and h.get('lv_sig') == sig for h, p in zip(have, pages)) and (_drawn['pages'] == sig or all(h.packed_file for h in have))
    if not fresh:
        for k, (W, H) in enumerate(pages):
            A = np.zeros((H, W, 4), np.uint8)
            for im in images:
                pg, x, y = spots[im.name]
                if pg != k:
                    continue
                q = pixels(im)
                a = q[..., 3:].astype(np.uint16)
                q = np.concatenate([((q[..., :3] * a + 127) // 255).astype(np.uint8), q[..., 3:]], -1)
                h, w = q.shape[:2]
                A[y - PAD:y + h + PAD, x - PAD:x + w + PAD] = np.pad(q, ((PAD, PAD), (PAD, PAD), (0, 0)), mode='edge')
            im = new_image(names[k], W, H)
            im.pixels.foreach_set((A[::-1].astype(np.float32) / 255).ravel())
            im.update()
            im['lv_sig'], im['lv_dirty'] = sig, True
    for im in list(bpy.data.images):
        if im.name.startswith('LV Page ') and im.name not in names:
            bpy.data.images.remove(im)
    _drawn['pages'] = sig
    return {n: (names[p], x / pages[p][0], 1 - y / pages[p][1], sizes[n][0] / pages[p][0], sizes[n][1] / pages[p][1]) for n, (p, x, y) in spots.items()}


def draw_gate(decals):
    im = new_image(GATE, 256, MAX)
    A = np.zeros((MAX, 256, 4), np.float32)
    A[..., 3] = 1
    for r, d in enumerate(decals):
        if d.all_body:
            A[r, :, :3] = 1
            A[r, 221:237, :3] = 0
        else:
            for p in d.panel_list():
                A[r, p, :3] = 1
                if p in core.GLASS:
                    A[r, p + 128, :3] = 1
    im.pixels.foreach_set(A.ravel())
    im.update()
    im['lv_dirty'] = True


def draw_masks(rows, sig):
    """rows: square bool arrays, one per mask, top row first. Three go into each image."""
    if _drawn['masks'] == sig and all(bpy.data.images.get(MASK % k) for k in range(-(-len(rows) // 3))):
        return
    for k in range(-(-len(rows) // 3)):
        n = rows[0].shape[0]
        A = np.zeros((n, n, 4), np.float32)
        A[..., 3] = 1
        for c, r in enumerate(rows[k * 3:k * 3 + 3]):
            A[..., c] = r[::-1]
        im = new_image(MASK % k, n, n)
        im.pixels.foreach_set(A.ravel())
        im.update()
        im['lv_dirty'] = True
    _drawn['masks'] = sig


def pack_dirty():
    for im in bpy.data.images:
        if im.get('lv_dirty') and im.name.startswith('LV '):
            im.pack()
            im['lv_dirty'] = False


# ---- the stack
def install():
    """Hook the decal stack into the vehicle file, next to the baked sheets. Safe to call again."""
    host = car.host_group()
    if not host:
        return None
    g = bpy.data.node_groups.get(LAYERS)
    if not g:
        g = bpy.data.node_groups.new(LAYERS, 'ShaderNodeTree')
        g.interface.new_socket('Colour', in_out='OUTPUT', socket_type='NodeSocketColor')
        g.interface.new_socket('Alpha', in_out='OUTPUT', socket_type='NodeSocketFloat')
    if 'LV Switch' not in host.nodes:
        out = next(n for n in host.nodes if n.type == 'GROUP_OUTPUT')
        s = host.nodes.new('ShaderNodeValue')
        s.name = s.label = 'LV Switch'
        s.outputs[0].default_value = 0
        x = host.nodes.new('ShaderNodeGroup')
        x.node_tree, x.name, x.label = g, LAYERS, 'My decals'
        s.location, x.location = (out.location.x - 500, out.location.y - 500), (out.location.x - 500, out.location.y - 650)
        for name, src in (('Livery Color', 0), ('Livery Alpha', 1), ('Window Color', 0), ('Window Alpha', 1)):
            sock = out.inputs[name]
            old = sock.links[0].from_socket if sock.links else None
            n = host.nodes.new('ShaderNodeMix')
            n.name = 'LV Mix ' + name
            n.data_type = 'FLOAT' if src else 'RGBA'
            i, j, k = (2, 3, 0) if src else (6, 7, 2)
            host.links.new(s.outputs[0], n.inputs[0])
            if old:
                host.links.new(old, n.inputs[i])
            host.links.new(x.outputs[src], n.inputs[j])
            host.links.new(n.outputs[k], sock)
            n.location = out.location.x - 220, out.location.y - 180 * len([q for q in host.nodes if q.name.startswith('LV Mix')])
    return g


def switch(on):
    if on:
        install()
    host = car.host_group()
    if host and 'LV Switch' in host.nodes:
        host.nodes['LV Switch'].outputs[0].default_value = 1. if on else 0.


def shape(decals):
    """Which decal map each slot uses. Slots come in fours, so adding a decal seldom means new materials to compile."""
    u = [d.uvset for d in decals]
    return u + [3] * (-len(u) % 4) if u else []


def rebuild(decals, masks=0):
    """Decals bottom to top, and how many masks there are. Remakes the graph; call after adding, removing, reordering or swapping images."""
    g = install()
    if not g:
        return
    decals = [d for d in decals if d.image and d.image.size[0]][:MAX]
    where = build_pages(list({d.image.name: d.image for d in decals}.values()))
    draw_gate(decals)
    want, sets = shape(decals), -(-masks // 3)
    if list(g.get('lv_slots', [])) != want or g.get('lv_masks', 0) != sets or not g.nodes:
        g.nodes.clear()
        out = g.nodes.new('NodeGroupOutput')
        at = g.nodes.new('ShaderNodeAttribute')
        at.attribute_name = 'panel'
        pu = _m(g, 'DIVIDE', _m(g, 'ADD', at.outputs['Fac'], .5), 256.)
        maps, col, al, cut = {}, None, None, []
        for k in range(sets):
            q = g.nodes.new('ShaderNodeUVMap')
            q.uv_map = car.UVMAP[3]
            t = g.nodes.new('ShaderNodeTexImage')
            t.name, t.extension, t.interpolation, t.image = 'Mask %d' % k, 'EXTEND', 'Linear', bpy.data.images[MASK % k]
            g.links.new(q.outputs[0], t.inputs[0])
            s = g.nodes.new('ShaderNodeSeparateColor')
            g.links.new(t.outputs[0], s.inputs[0])
            cut.append(_xyz(g, *s.outputs[:3]))

        def masked(name):
            """0..1: how much the chosen masks cover this spot."""
            tot = None
            for k, x in enumerate(cut):
                q = _v(g, 'DOT_PRODUCT', x, (0., 0., 0.))
                q.node.name = '%s %d' % (name, k)
                tot = q if tot is None else _m(g, 'ADD', tot, q)
            return _m(g, 'MINIMUM', tot, 1.)
        for r, uvset in enumerate(want):
            if uvset not in maps:
                q = g.nodes.new('ShaderNodeUVMap')
                q.uv_map = car.UVMAP.get(uvset, 'Livery')
                maps[uvset] = q.outputs[0]
            p = g.nodes.new('ShaderNodeGroup')
            p.node_tree, p.name = place_group(), 'Place %d' % r
            g.links.new(maps[uvset], p.inputs['Map'])
            t = g.nodes.new('ShaderNodeTexImage')
            t.name, t.extension, t.interpolation = 'Page %d' % r, 'EXTEND', 'Linear'
            g.links.new(p.outputs[0], t.inputs[0])
            q = g.nodes.new('ShaderNodeTexImage')
            q.name, q.extension, q.interpolation = 'Gate %d' % r, 'EXTEND', 'Closest'
            q.image = bpy.data.images[GATE]
            g.links.new(_xyz(g, pu, (r + .5) / MAX, 0.), q.inputs[0])
            s = g.nodes.new('ShaderNodeSeparateColor')
            g.links.new(q.outputs[0], s.inputs[0])
            k = g.nodes.new('ShaderNodeGroup')
            k.node_tree, k.name = ink_group(), 'Ink %d' % r
            g.links.new(t.outputs[0], k.inputs['Pixel'])
            g.links.new(t.outputs[1], k.inputs['Pixel alpha'])
            g.links.new(p.outputs[1], k.inputs['Inside'])
            g.links.new(_m(g, 'MULTIPLY', s.outputs[0], _m(g, 'SUBTRACT', 1., masked('Cut %d' % r))) if cut else s.outputs[0], k.inputs['Gate'])
            if col:
                g.links.new(col, k.inputs['Under'])
                g.links.new(al, k.inputs['Under alpha'])
            col, al = k.outputs
        if cut:                 # the red view of a mask, on top of everything
            s = _m(g, 'MULTIPLY', masked('Show'), .7)
            red, k = _xyz(g, 1., .03, .08), _m(g, 'SUBTRACT', 1., s)
            col = _v(g, 'ADD', _v(g, 'SCALE', red, scale=s), _v(g, 'SCALE', col, scale=k)) if col else _v(g, 'SCALE', red, scale=s)
            al = _m(g, 'ADD', s, _m(g, 'MULTIPLY', al, k)) if al else s
        if col:
            g.links.new(_v(g, 'SCALE', col, scale=_m(g, 'DIVIDE', 1., _m(g, 'MAXIMUM', al, 1e-5))), out.inputs[0])
            g.links.new(al, out.inputs[1])
        _tidy(g)
        g['lv_slots'], g['lv_masks'] = want, sets
    for k in range(sets):
        g.nodes['Mask %d' % k].image = bpy.data.images[MASK % k]
    for r in range(len(decals), len(want)):          # spare slots draw nothing
        g.nodes['Ink %d' % r].inputs['Opacity'].default_value = 0.
        g.nodes['Page %d' % r].image = bpy.data.images['LV Page 1']
    for r, d in enumerate(decals):
        page, x, y, w, h = where[d.image.name]
        t = g.nodes['Page %d' % r]
        if t.image != bpy.data.images[page]:
            t.image = bpy.data.images[page]
        i = g.nodes['Place %d' % r].inputs
        i['Left'].default_value, i['Top'].default_value, i['Width'].default_value, i['Height'].default_value = x, y, w, h
        push(d, r)


def push(d, r):
    """Send one decal's numbers to its nodes. Cheap: no rebuild."""
    g = bpy.data.node_groups.get(LAYERS)
    if not g or 'Place %d' % r not in g.nodes:
        return
    i = g.nodes['Place %d' % r].inputs
    m = d.matrix()
    for n, x in zip(('M00', 'M01', 'M10', 'M11', 'CX', 'CY'), m):
        i[n].default_value = x
    k = g.nodes['Ink %d' % r].inputs
    k['Opacity'].default_value = d.opacity if d.visible else 0.
    k['Three colours'].default_value = 1. if d.tint else 0.
    for n, c in (('Red area', d.col_r), ('Green area', d.col_g), ('Blue area', d.col_b)):
        k[n].default_value = tuple(c)
    choose('Cut %d' % r, d.masks_on())


def choose(name, numbers):
    """Which masks (by position in the list) a decal, or the red view, uses."""
    g = bpy.data.node_groups.get(LAYERS)
    k = 0
    while g and '%s %d' % (name, k) in g.nodes:
        g.nodes['%s %d' % (name, k)].inputs[1].default_value = tuple(1. if k * 3 + c in numbers else 0. for c in range(3))
        k += 1
