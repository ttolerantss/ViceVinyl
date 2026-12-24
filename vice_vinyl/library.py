"""The game's own decals: a private folder called livery_library next to the vehicle file."""
import json
import os
import bpy
import bpy.utils.previews

NAME = 'livery_library'
_s = {'path': None, 'data': None, 'icons': None, 'keep': {}}


def folder():
    return os.path.join(os.path.dirname(bpy.data.filepath), NAME) if bpy.data.filepath else ''


def get():
    p = os.path.join(folder(), 'library.json')
    if _s['path'] != p:
        _s.update(path=p, data=None, keep={})
        if os.path.isfile(p):
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            if d.get('format') == 'decal-library':
                _s['data'] = d
        if _s['icons']:
            bpy.utils.previews.remove(_s['icons'])
            _s['icons'] = None
    return _s['data']


def forget():
    if _s['icons']:
        bpy.utils.previews.remove(_s['icons'])
    _s.update(path=None, data=None, icons=None, keep={})


def texture_path(name):
    return os.path.join(folder(), 'textures', name)


def livery(n):
    d = get()
    return next((l for l in d['liveries'] if l['n'] == n), None) if d else None


def _keep(key, items):           # Blender needs these strings to stay alive
    _s['keep'][key] = items
    return items


NONE = [('0', 'No game decals found', '')]


def livery_items(self, c):
    d = get()
    if not d:
        return NONE
    return _s['keep'].get('liv') or _keep('liv', [(str(l['n']), '%02d  %s' % (l['n'], l['title']), '%d decals' % len(l['decals'])) for l in d['liveries']])


def filter_items(self, c):
    d = get()
    if not d:
        return NONE
    return _s['keep'].get('flt') or _keep('flt', [('0', 'Every livery', '')] + [(i, n, t) for i, n, t in livery_items(self, c)])


def icon(name):
    if bpy.app.background:
        return 0
    if _s['icons'] is None:
        _s['icons'] = bpy.utils.previews.new()
    p = _s['icons']
    if name not in p:
        p.load(name, os.path.join(folder(), 'previews', name), 'IMAGE')
    return p[name].icon_id


def sticker_items(self, c):
    d = get()
    if not d:
        return NONE
    n, q = int(self.lib_from or 0), self.lib_search.lower().strip()
    key = 'stk%d|%s' % (n, q)
    if key in _s['keep']:
        return _s['keep'][key]
    out = []
    for i, (k, s) in enumerate(d['stickers'].items()):
        if (not n or any(u[0] == n for u in s['uses'])) and (not q or q in s['name'].lower()):
            out.append((k, s['name'], '', icon(s['preview']), i))
    return _keep(key, sorted(out, key=lambda x: x[1]) or [('0', 'Nothing found', '', 0, 9999)])


def refilter(self, c):
    it = sticker_items(self, c)
    if self.lib_pick not in [i[0] for i in it]:
        self.lib_pick = it[0][0]


def use_items(self, c):
    from .car import describe
    d = get()
    s = d and d['stickers'].get(self.lib_pick)
    if not s:
        return [('0', 'Nowhere', '')]
    key = 'use' + self.lib_pick
    if key in _s['keep']:
        return _s['keep'][key]
    out = []
    for n, k in s['uses']:
        l = livery(n)
        r = l['decals'][k]
        out.append(('%d.%d' % (n, k), '%s: %s' % (l['title'], describe(r['layout']['Indices']) if r['layout'] else 'whole body'), ''))
    return _keep(key, out)
