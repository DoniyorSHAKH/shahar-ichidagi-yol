"""assets/gpt/derived/rear_mirror_mask.png: white where the rear-view mirror's glass is in the cockpit image
(the green inside the black frame only, not the green windshield around it), grown 3 px under the frame.
The mirror material reads it in window space, so the reflection can never spill past the frame."""
import os, sys
from PIL import Image, ImageDraw, ImageFilter, ImageChops
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
src = os.path.join(ROOT, 'assets', 'gpt', sys.argv[1] if len(sys.argv) > 1 else 'cockpit_no_wheel.png')
im = Image.open(src).convert('RGB'); W, H = im.size
r, g, b = im.split()
green = ImageChops.subtract(g, ImageChops.lighter(r, b)).point(lambda v: 255 if v > 40 else 0)
x0, x1, y0, y1 = 0.749, 0.992, 0.145, 0.268          # pk.COCKPIT_MIRROR
seed = (int((x0 + x1) / 2 * W), int((y0 + y1) / 2 * H))
assert green.getpixel(seed) == 255, 'mirror centre is not green'
ImageDraw.floodfill(green, seed, 128)
m = green.point(lambda v: 255 if v == 128 else 0)
bb = m.getbbox(); print('glass bbox', bb, 'of', W, H)
assert bb[0] > x0 * W - 20 and bb[2] < x1 * W + 20 and bb[3] < y1 * H + 20, 'flood fill leaked past the frame'
m = m.filter(ImageFilter.MaxFilter(7))
out = os.path.join(ROOT, 'assets', 'gpt', 'derived', 'rear_mirror_mask.png')
m.save(out); print('wrote', out)
