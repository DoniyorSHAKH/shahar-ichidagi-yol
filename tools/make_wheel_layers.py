"""Cut the steering wheel, gloves and forearms out of the GPT cockpit images so they can move.

    python -I tools/make_wheel_layers.py [--debug]

Inputs (assets/gpt, all the owner's GPT images, same size and framing):
  cockpit-greenscreen.png   the cockpit with wheel and hands (forearms are cut from it if needed)
  cockpit_no_wheel.png      the same cockpit without wheel, hands and arms (the plate)
  cockpit_wheel_only.png    wheel + gloves on flat green
  cockpit_arms.png          (optional) wheel + gloves + forearms on flat green: forearms come from here
Outputs (assets/gpt/derived), RGBA on a canvas taller than the image so parts below the frame exist
when they turn into view:
  wheel_layer.png      wheel + gloves (rim completed all the way round, hub mirrored below the frame)
  forearm_l.png, forearm_r.png   wrist and sleeve, carried on below the frame
  wheel_layers.json    rotation centre, elbow pivots, wrist points, canvas size
"""
import os, sys, json, math
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GPT = os.path.join(ROOT, 'assets', 'gpt')
OUT = os.path.join(GPT, 'derived')
EXT = 420
DEBUG = '--debug' in sys.argv


def load(name):
    return np.asarray(Image.open(os.path.join(GPT, name)).convert('RGB')).astype(np.float32)


O = load('cockpit-greenscreen.png')
ARMS = os.path.exists(os.path.join(GPT, 'cockpit_arms.png'))
Wo = load('cockpit_arms.png' if ARMS else 'cockpit_wheel_only.png')   # one image for all layers when it has the arms
H, W = O.shape[:2]
assert Wo.shape == O.shape
yy, xx = np.mgrid[0:H, 0:W]


def smooth(v, a, b):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def key(img):
    """alpha from a flat-green background, with the green spill taken out of the colours"""
    g = img[:, :, 1] - np.maximum(img[:, :, 0], img[:, :, 2])
    alpha = 1 - smooth(g, 25.0, 110.0)
    rgb = img.copy()
    rgb[:, :, 1] = np.minimum(rgb[:, :, 1], np.maximum(rgb[:, :, 0], rgb[:, :, 2]) + 6)
    return rgb, alpha


def poly_mask(poly, feather=1.5):
    im = Image.new('L', (W, H), 0)
    ImageDraw.Draw(im).polygon(poly, fill=255)
    return np.asarray(im.filter(ImageFilter.GaussianBlur(feather))).astype(np.float32) / 255


rgb, alpha = key(Wo)

# ---- rim circle from its top edge against the green
pts = []
for x in range(640, 1050, 6):
    idx = np.where(alpha[440:620, x] > 0.5)[0]
    if len(idx):
        pts.append((x, 440 + idx[0]))
P = np.array(pts, float)
A = np.c_[2 * P[:, 0], 2 * P[:, 1], np.ones(len(P))]
cx, cy, c0 = np.linalg.lstsq(A, (P ** 2).sum(1), rcond=None)[0]
R = math.sqrt(c0 + cx ** 2 + cy ** 2)
rms = np.sqrt(np.mean((np.hypot(P[:, 0] - cx, P[:, 1] - cy) - R) ** 2))
# rim thickness: along the vertical through the centre, the run of foreground from the top edge
col = alpha[:, int(round(cx))]
top = int(np.argmax(col > 0.5))
run = int(np.argmax(col[top:] < 0.5))
R_in = R - run
print(f'rim centre ({cx:.1f}, {cy:.1f}) r {R:.1f} inner {R_in:.1f} rms {rms:.2f}px')

# ---- tall canvas: wheel + gloves, rim completed round, hub mirrored below the frame
He = H + EXT
YY, XX = np.mgrid[0:He, 0:W]
rE = np.hypot(XX - cx, YY - cy)
aE = np.degrees(np.arctan2(cy - YY, XX - cx))
# the clean arc of the rim: its top section between the grip joints (gloves count as foreground, so
# this is fixed by eye: the joints sit at about 10:30 and 1:30)
lo, hi = 60.0, 120.0
print(f'clean rim arc {lo:.0f}..{hi:.0f} deg')
span = hi - lo


def src_angle(a):
    t = np.mod(a - lo, 2 * span)
    return lo + np.where(t > span, 2 * span - t, t)


def sample(img, sx, sy):
    x0, y0 = np.floor(sx).astype(int), np.floor(sy).astype(int)
    fx, fy = (sx - x0)[..., None], (sy - y0)[..., None]
    x0 = np.clip(x0, 0, W - 1); y0 = np.clip(y0, 0, H - 1)
    x1, y1 = np.minimum(x0 + 1, W - 1), np.minimum(y0 + 1, H - 1)
    return (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x1] * fx * (1 - fy) + img[y1, x0] * (1 - fx) * fy + img[y1, x1] * fx * fy)


sa = np.radians(src_angle(aE))
ring_rgb = sample(rgb, cx + rE * np.cos(sa), cy - rE * np.sin(sa))
ring_a = smooth(rE, R_in - 1.0, R_in + 1.5) * (1 - smooth(rE, R - 1.5, R + 1.0))

lay = np.zeros((He, W, 4), np.float32)
lay[:, :, :3] = ring_rgb
lay[:, :, 3] = ring_a
# hub and spokes mirrored about the bottom edge (only below the frame)
k = np.arange(EXT)
src = np.clip(H - 1 - k, 0, H - 1)
hub_zone = (np.hypot(xx - cx, yy - cy) < R_in - 2).astype(np.float32)
m_rgb, m_a = rgb[src], (alpha * hub_zone)[src]
lo_part = lay[H:]
lo_part[:, :, :3] = m_rgb * m_a[..., None] + lo_part[:, :, :3] * (1 - m_a[..., None])
lo_part[:, :, 3] = np.maximum(lo_part[:, :, 3], m_a)
os.makedirs(OUT, exist_ok=True)


def save(arr, name):
    a = arr.copy(); a[:, :, 3] *= 255
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'RGBA').save(os.path.join(OUT, name))



# ---- forearms
if ARMS:   # split the arms off below the top of the wrist skin (the glove cuffs stay on the wheel layer)
    skin = (rgb[:, :, 0] > 80) & (rgb[:, :, 0] > rgb[:, :, 1] + 12) & (rgb[:, :, 1] > rgb[:, :, 2] - 4) & (yy > 780) & (alpha > 0.5)
    fore = {}
    for side, (xa, xb) in (('l', (150, 600)), ('r', (1080, 1560))):
        cols = [(x, np.where(skin[:, x])[0].min()) for x in range(xa, xb) if skin[:, x].sum() > 3]
        c = np.array(cols, float)
        k_, q_ = np.polyfit(c[:, 0], c[:, 1], 1)
        print(f'wrist cut {side}: y = {k_:.3f} x + {q_:.1f} over x {c[:, 0].min():.0f}..{c[:, 0].max():.0f}')
        below = yy > k_ * xx + q_ - 2
        # columns left/right of the skin: the sleeve meets the frame edge; take everything below the line there
        roi = (xx >= xa) & (xx < xb)
        fore[side] = alpha * below * roi * (np.hypot(xx - cx, yy - cy) > R_in + 5)
    hand_cut = np.maximum(fore['l'], fore['r'])
    srcimg = rgb
    print('forearms from cockpit_arms.png')
else:   # traced on the original image; the glove cuffs overlap their tops
    fore = {'l': poly_mask([(190, 941), (222, 912), (262, 882), (300, 864), (316, 846), (330, 826), (380, 828),
                            (430, 846), (450, 872), (442, 905), (428, 941)]),
            'r': poly_mask([(1246, 941), (1232, 905), (1222, 878), (1230, 852), (1290, 840), (1350, 846),
                            (1376, 870), (1404, 905), (1438, 941)])}
    hand_cut = None
    srcimg = O
    print('forearms traced on the original')
wrist = {'l': [380.0, 850.0], 'r': [1300.0, 870.0]}
elbow = {'l': [105.0, 1207.0], 'r': [1520.0, 1262.0]}
# the image itself on top of the completed rim: wheel and gloves as GPT drew them (minus the forearms)
wa = alpha if hand_cut is None else np.clip(alpha - hand_cut, 0, 1)
top_part = lay[:H]
top_part[:, :, :3] = rgb * wa[..., None] + top_part[:, :, :3] * (1 - wa[..., None])
top_part[:, :, 3] = np.maximum(top_part[:, :, 3] * (1 - (hand_cut if hand_cut is not None else 0)), wa)
save(lay, 'wheel_layer.png')
for side, m in fore.items():
    f = np.zeros((He, W, 4), np.float32)
    f[:H, :, :3] = srcimg; f[:H, :, 3] = m
    # below the frame the sleeve carries on along the forearm (wrist -> elbow), sampled from the last row
    ux, uy = elbow[side][0] - wrist[side][0], elbow[side][1] - wrist[side][1]
    n_ = math.hypot(ux, uy); ux, uy = ux / n_, uy / n_
    last = f[H - 1].copy()
    a0 = last[:, 3].copy()
    for k in range(-4, 5):                                    # trim the keyed edges so they don't streak
        last[:, 3] = np.minimum(last[:, 3], np.roll(a0, k))
    for y in range(H, He):
        t = (y - (H - 1)) / uy
        sx = np.arange(W) - ux * t
        x0 = np.clip(np.floor(sx).astype(int), 0, W - 1); x1 = np.clip(x0 + 1, 0, W - 1)
        fx = (sx - np.floor(sx))[:, None]
        row = last[x0] * (1 - fx) + last[x1] * fx
        row[(sx < 0) | (sx > W - 1)] = 0
        f[y] = row
    save(f, f'forearm_{side}.png')

meta = dict(W=W, H=H, EXT=EXT, centre=[float(cx), float(cy)], R=float(R), R_in=float(R_in), wrist=wrist, elbow=elbow)
json.dump(meta, open(os.path.join(OUT, 'wheel_layers.json'), 'w'), indent=1)
print(json.dumps(meta))

if DEBUG:
    plate = load('cockpit_no_wheel.png')
    img = plate.copy()
    for name in ('forearm_l.png', 'forearm_r.png', 'wheel_layer.png'):
        L = np.asarray(Image.open(os.path.join(OUT, name))).astype(np.float32)[:H]
        a = L[:, :, 3:4] / 255
        img = L[:, :, :3] * a + img * (1 - a)
    Image.fromarray(img.astype(np.uint8)).save(os.path.join(OUT, '_wheel_check.jpg'), quality=90)
