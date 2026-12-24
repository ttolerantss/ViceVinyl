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


def number_text(l):
    """Some liveries bring a unit number that the game itself writes on the car."""
    return 'Has a unit number on the %s' % l['unit_number'] if l and l.get('unit_number') else ''


NONE = [('0', 'No game decals found', '')]


def livery_items(self, c):
    d = get()
    if not d:
        return NONE
    return _s['keep'].get('liv') or _keep('liv', [(str(l['n']), '%02d  %s' % (l['n'], l['title']), '%d decals%s' % (len(l['decals']), '. ' + number_text(l) if number_text(l) else '')) for l in d['liveries']])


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


KINDS = [('ALL', 'Everything', ''), ('BADGE', 'Badges', 'Seals, stars and shields'), ('TEXT', 'Lettering', 'Words and numbers'), ('STRIPE', 'Stripes', 'Side graphics, bars and chevrons'), ('FLAG', 'Flags', ''), ('WRAP', 'Full wraps', 'One image over the whole car'), ('OTHER', 'Other', '')]
WORDS = (('WRAP', ('wrap',)), ('FLAG', ('flag',)), ('BADGE', ('seal', 'badge', 'star', 'shield', 'crest', 'emblem', 'logo', 'accreditation')),
         ('STRIPE', ('bar', 'chevron', 'stripe', 'side', 'slash', 'wave', 'line', 'lines', 'reflector', 'strip', 'colour', 'curve', 'swoosh', 'band')),
         ('TEXT', ('text', 'police', 'sheriff', 'number', 'aligned', 'stacked', 'trooper', 'serve', 'team', 'county', 'response', 'guard', 'lettering', 'name', 'italic', 'department', 'justice', 'large', 'small', 'fire', 'rescue', 'ambulance')))


def kind(name):
    w = set(name.lower().replace(',', ' ').replace('(', ' ').replace(')', ' ').split())
    return next((k for k, q in WORDS if w & set(q)), 'OTHER')


def _places(s):
    """Different spots of one decal: [(livery, place in it, words)]. Liveries often repeat the same spot."""
    from .car import describe
    seen, out = set(), []
    for n, k in s['uses']:
        l = livery(n)
        la = l['decals'][k]['layout']
        key = json.dumps([la.get(x) for x in ('UVSet', 'ScaleX', 'ScaleY', 'TranslationX', 'TranslationY', 'Rotation', 'Indices')]) if la else 'wrap'
        if key not in seen:
            seen.add(key)
            out.append((n, k, describe(la['Indices']) if la else 'Whole car', l['title']))
    return out


def places(key):
    d = get()
    if not d or key not in d['stickers']:
        return []
    return _s['keep'].get('at' + key) or _keep('at' + key, _places(d['stickers'][key]))


def _words(key, s):
    q = _s['keep'].get('w' + key)
    if not q:
        q = ' '.join([s['name'], dict((k[0], k[1]) for k in KINDS)[kind(s['name'])]] + [livery(n)['title'] for n, _ in s['uses']] + [p[2] for p in places(key)]).lower()
        _keep('w' + key, q)
    return q


def found(L):
    """Keys of the game decals that match the filters. Every word may match the name, the livery or the part of the car."""
    d = get()
    if not d:
        return []
    n, q = int(L.lib_from or 0), L.lib_search.lower().split()
    key = 'f%d|%s|%s' % (n, L.lib_kind, ' '.join(q))
    if key in _s['keep']:
        return _s['keep'][key]
    out = []
    for k, s in d['stickers'].items():
        if (not n or any(u[0] == n for u in s['uses'])) and L.lib_kind in ('ALL', kind(s['name'])) and all(w in _words(k, s) for w in q):
            out.append(k)
    order = {k[0]: i for i, k in enumerate(KINDS)}
    return _keep(key, sorted(out, key=lambda k: (order[kind(d['stickers'][k]['name'])], d['stickers'][k]['name'])))


def refilter(self, c):
    self.lib_page = 0
