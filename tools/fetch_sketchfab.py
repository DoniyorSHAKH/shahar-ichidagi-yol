"""Download the vehicle models listed in assets/vehicles/models.json from Sketchfab (CC0 / CC-BY only)
and write assets/vehicles/CREDITS.md for the video descriptions.

The owner's Sketchfab API token is read from %USERPROFILE%/.pk_sketchfab_token (outside the project, so
it never ends up in the cloud bundle) or from the SKETCHFAB_TOKEN environment variable. It is never printed.

    python -I tools/fetch_sketchfab.py [key ...]
"""
import json, os, sys, time, urllib.request, urllib.error, zipfile, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VEH = os.path.join(ROOT, 'assets', 'vehicles')
UA = {'User-Agent': 'pk-asset-fetch/1.0'}
ALLOWED = ('CC Attribution', 'CC0 Public Domain')


def token():
    t = os.environ.get('SKETCHFAB_TOKEN')
    p = os.path.join(os.path.expanduser('~'), '.pk_sketchfab_token')
    if not t and os.path.exists(p):
        t = open(p, encoding='utf-8-sig').read().strip()
    if not t:
        sys.exit(f'no token: put your Sketchfab API token into {p}')
    return t


def get(url, tok=None):
    h = dict(UA)
    if tok:
        h['Authorization'] = 'Token ' + tok
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60)


def fetch_to(url, dst, tries=4):
    """download to dst.part, then rename: an interrupted download never looks finished; retry on timeouts"""
    for i in range(tries):
        try:
            with get(url) as r, open(dst + '.part', 'wb') as f:
                shutil.copyfileobj(r, f, 1 << 20)
            os.replace(dst + '.part', dst)
            return
        except (TimeoutError, OSError, urllib.error.URLError) as e:
            print('  retry', i + 1, type(e).__name__, flush=True)
            time.sleep(5 * (i + 1))
    raise RuntimeError('download failed: ' + os.path.basename(dst))


def safe_extract(zpath, dest):
    with zipfile.ZipFile(zpath) as z:
        for m in z.infolist():
            target = os.path.realpath(os.path.join(dest, m.filename))
            if not target.startswith(os.path.realpath(dest) + os.sep):
                raise RuntimeError('unsafe path in zip: ' + m.filename)
        z.extractall(dest)


def write_meta(models):
    json.dump(models, open(os.path.join(VEH, 'models.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(os.path.join(VEH, 'CREDITS.md'), 'w', encoding='utf-8') as f:
        f.write('# 3D models used (Sketchfab)\n\n')
        for k, m in models.items():
            if os.path.isdir(os.path.join(VEH, k)) and m.get('author_url'):
                f.write(f"- \"{m['name']}\" by {m['author']} ({m['author_url']}), {m['license']}, {m['url']}\n")


def main():
    models = json.load(open(os.path.join(VEH, 'models.json'), encoding='utf-8'))
    keys = sys.argv[1:] or list(models)
    tok = token()
    for k in keys:
        m = models[k]
        out = os.path.join(VEH, k)
        have = os.path.isdir(out) and any(f.endswith(('.glb', '.gltf')) for f in os.listdir(out))
        if have and m.get('author_url'):
            print('have', k); continue
        info = json.load(get('https://api.sketchfab.com/v3/models/' + m['uid']))
        lic = info['license']['label']
        if lic not in ALLOWED:
            print('SKIP licence', k, lic); continue
        m.update(license=lic, author=info['user']['displayName'], author_url=info['user']['profileUrl'],
                 url=info['viewerUrl'], name=info['name'])
        if have:    # downloaded earlier, only the credits were missing
            print('meta', k, flush=True); write_meta(models); continue
        try:
            d = json.load(get(f"https://api.sketchfab.com/v3/models/{m['uid']}/download", tok))
        except urllib.error.HTTPError as e:
            print('FAIL', k, e.code, '(401 = bad token, 403/404 = not downloadable)'); continue
        os.makedirs(out, exist_ok=True)
        try:
            if 'glb' in d:
                fetch_to(d['glb']['url'], os.path.join(out, k + '.glb'))
            else:
                zp = os.path.join(out, '_gltf.zip')
                fetch_to(d['gltf']['url'], zp)
                safe_extract(zp, out); os.remove(zp)
        except RuntimeError as e:
            print('FAIL', k, e, flush=True); continue
        print('ok', k, round(sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs) / 1e6, 1), 'MB', flush=True)
        write_meta(models)


if __name__ == '__main__':
    main()
