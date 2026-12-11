"""Download CC0 assets from Poly Haven into assets/polyhaven/<id>/ (skips files already there).
   python tools/fetch_polyhaven.py tex:clean_asphalt model:island_tree_01 hdri:kloofendal_48d_partly_cloudy_puresky"""
import json, os, sys, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'polyhaven')
UA = {'User-Agent': 'pk-blender-asset-fetch/1.0'}

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()

def save(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = get(url)
    with open(path + '.part', 'wb') as f:
        f.write(data)
    os.replace(path + '.part', path)
    print('  ', os.path.relpath(path, ROOT), len(data) // 1024, 'KB')

for spec in sys.argv[1:]:
    kind, aid = spec.split(':')
    files = json.loads(get(f'https://api.polyhaven.com/files/{aid}'))
    d = os.path.join(ROOT, aid)
    print(aid)
    if kind == 'hdri':
        res = '4k' if '4k' in files['hdri'] else '2k'
        save(files['hdri'][res]['hdr']['url'], os.path.join(d, f'{aid}_{res}.hdr'))
    elif kind == 'tex':
        for m in ('Diffuse', 'Rough', 'nor_gl', 'Displacement'):
            if m in files:
                ent = files[m]['2k'].get('jpg') or files[m]['2k'].get('png')
                save(ent['url'], os.path.join(d, os.path.basename(ent['url'])))
    elif kind == 'model':
        b = files['blend']['2k']['blend']
        save(b['url'], os.path.join(d, os.path.basename(b['url'])))
        for rel, ent in b.get('include', {}).items():
            save(ent['url'], os.path.join(d, rel))
