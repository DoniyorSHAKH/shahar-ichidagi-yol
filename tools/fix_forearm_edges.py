"""Clean the stretched sleeve part of the forearm layers made by make_wheel_layers.py (run it after that):
below the cuff, keep only the widest opaque span of each row (drops the thin detached slivers) and turn
skin/orange edge pixels into the row's sleeve colour.
    python -I tools/fix_forearm_edges.py"""
import os
import numpy as np
from PIL import Image
D = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'gpt', 'derived')
for name in ('forearm_l.png', 'forearm_r.png'):
    p = os.path.join(D, name)
    a = np.asarray(Image.open(p).convert('RGBA')).copy()
    al = a[..., 3]
    ys = np.where(al.max(axis=1) > 128)[0]
    top, bot = ys[0], ys[-1]
    cuff = top + int(0.22 * (bot - top))
    fixed = 0
    for y in range(cuff, bot + 1):
        row = al[y] > 128
        if not row.any():
            continue
        xs = np.where(row)[0]
        spans = np.split(xs, np.where(np.diff(xs) > 1)[0] + 1)
        main = max(spans, key=len)
        x0, x1 = main[0], main[-1]
        al[y, :x0] = 0; al[y, x1 + 1:] = 0
        seg = a[y, x0:x1 + 1, :3].astype(int)
        r, g, b = seg[:, 0], seg[:, 1], seg[:, 2]
        warm = (r > g + 9) & (r > b + 14) & (r > 38)
        if warm.any() and (~warm).sum() > 5:
            col = np.median(seg[~warm], axis=0)
            seg[warm] = col
            a[y, x0:x1 + 1, :3] = seg
            fixed += int(warm.sum())
    a[..., 3] = al
    Image.fromarray(a).save(p)
    print(name, 'rows', cuff, bot, 'warm px fixed', fixed)
