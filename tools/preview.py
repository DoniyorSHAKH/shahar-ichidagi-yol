# Render a few preview frames of a scene blend on this laptop (Cycles CPU, small, few samples).
#   blender -b out/q994/q994.blend -P tools/preview.py -- --frames 1,200,400 --pct 40 --samples 16
import bpy, sys, os
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
arg = lambda n, d: argv[argv.index(n) + 1] if n in argv else d
frames = [int(f) for f in arg('--frames', '1').split(',')]
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
sc.cycles.device = 'CPU'
sc.cycles.samples = int(arg('--samples', 16))
sc.cycles.use_denoising = True
sc.render.resolution_percentage = int(arg('--pct', 40))
sc.render.use_motion_blur = False
sc.render.image_settings.file_format = 'JPEG'
out = os.path.join(os.path.dirname(bpy.data.filepath), 'preview')
os.makedirs(out, exist_ok=True)
for f in frames:
    sc.frame_set(f)
    sc.render.filepath = os.path.join(out, f'f{f:04d}.jpg')
    bpy.ops.render.render(write_still=True)
    print('PREVIEW', sc.render.filepath)
