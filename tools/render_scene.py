# Final render of one built scene (Cycles). Resumable: frames already in out/<q>/frames are skipped.
#   blender -b out/q973/q973.blend -P tools/render_scene.py -- [--device GPU|CPU] [--samples 128] [--frames 1-540]
import bpy, sys, os
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
arg = lambda n, d: argv[argv.index(n) + 1] if n in argv else d
sc = bpy.context.scene
device = arg('--device', 'GPU')
sc.render.engine = 'CYCLES'
if device == 'GPU':
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for backend in ('OPTIX', 'CUDA', 'HIP', 'ONEAPI'):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            gpus = [d for d in prefs.devices if d.type == backend]
        except TypeError:
            gpus = []
        if gpus:
            for d in prefs.devices:
                d.use = d.type == backend
            print('devices:', backend, [d.name for d in gpus])
            break
    else:
        sys.exit('no GPU found (use --device CPU)')
    sc.cycles.device = 'GPU'
    try:
        sc.cycles.denoiser = 'OPTIX' if backend == 'OPTIX' else 'OPENIMAGEDENOISE'
    except TypeError:
        pass
else:
    sc.cycles.device = 'CPU'
sc.cycles.samples = int(arg('--samples', 128 if device == 'GPU' else 64))
sc.cycles.use_adaptive_sampling = True
sc.cycles.adaptive_threshold = 0.015
sc.cycles.use_denoising = True
sc.render.use_persistent_data = True
sc.render.use_motion_blur = True
sc.render.resolution_percentage = int(arg('--pct', 100))
a, b = (int(v) for v in arg('--frames', f'{sc.frame_start}-{sc.frame_end}').split('-'))
sc.frame_start, sc.frame_end = a, b
sc.render.image_settings.file_format = 'PNG'
sc.render.image_settings.color_depth = '8'
sc.render.use_overwrite = False
sc.render.use_placeholder = False
sc.render.filepath = os.path.join(os.path.dirname(bpy.data.filepath), 'frames', '')
bpy.ops.render.render(animation=True)
print('DONE', a, b)
