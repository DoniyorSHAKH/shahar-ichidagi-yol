# PravaKor Blender kit: shared pieces for the driving videos (Blender 5.3, Cycles).
# Scenes import this module:  blender -b -P scenes/q994.py
# Units: metres, seconds. The road runs along +Y; our carriageway is on the right (x > 0), Korea
# drives on the right and the driver sits on the left. Vehicles face +Y in their own frame.
import bpy, bmesh, math, os, random, json, re
from mathutils import Vector, Matrix

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
PH_DIRS = [os.path.join(ROOT, 'assets', 'polyhaven'),
           os.path.abspath(os.path.join(ROOT, '..', 'pravakor-blender-tunnel', 'polyhaven'))]
GPT = os.path.join(ROOT, 'assets', 'gpt')
OUT = os.path.join(ROOT, 'out')

def ph(aid):
    for base in PH_DIRS:
        p = os.path.join(base, aid)
        if os.path.isdir(p):
            return p
    raise FileNotFoundError(f'Poly Haven asset missing: {aid} (run tools/fetch_polyhaven.py)')

S = {}  # scene-wide state: sc, fps, frames, exposure

def smooth(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)

# ------------------------------------------------------------------ scene
def setup(seconds, fps=30, res=(1920, 1080), exposure=-0.5, seed=1):
    random.seed(seed)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    sc = bpy.context.scene
    sc.render.fps = fps
    sc.frame_start, sc.frame_end = 1, int(round(fps * seconds))
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 64
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.render.use_motion_blur = True
    sc.render.motion_blur_shutter = 0.5
    sc.view_settings.view_transform = 'AgX'
    try:
        sc.view_settings.look = 'AgX - Medium High Contrast'
    except TypeError:
        pass
    sc.view_settings.exposure = exposure
    S.update(sc=sc, fps=fps, frames=sc.frame_end, exposure=exposure)
    return sc

def link(o, coll=None):
    (coll or S['sc'].collection).objects.link(o)
    return o

def collection(name, hidden=False):
    c = bpy.data.collections.new(name)
    S['sc'].collection.children.link(c)
    if hidden:
        c.hide_render = c.hide_viewport = True
    return c

# ------------------------------------------------------------------ materials
def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    return m, m.node_tree, m.node_tree.nodes['Principled BSDF']

def mat(name, color=(0.5, 0.5, 0.5), rough=0.6, metal=0.0, emit=None, strength=0.0, coat=0.0, alpha=1.0):
    m, nt, b = new_mat(name)
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    if coat:
        b.inputs['Coat Weight'].default_value = coat
    if emit:
        b.inputs['Emission Color'].default_value = (*emit, 1)
        b.inputs['Emission Strength'].default_value = strength
    if alpha < 1:
        b.inputs['Alpha'].default_value = alpha
    return m

def img_node(nt, path, colorspace='sRGB'):
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = bpy.data.images.load(path, check_existing=True)
    t.image.colorspace_settings.name = colorspace
    return t

def world_coords(nt, scale_u, scale_v, axes='XY'):
    """texture coordinates from world position (metres / scale); axes 'XY', 'XZ', 'YZ' or 'UZ' (x+y, z)"""
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geo.outputs['Position'], sep.inputs[0])
    comb = nt.nodes.new('ShaderNodeCombineXYZ')
    idx = {'X': 0, 'Y': 1, 'Z': 2}
    if axes == 'UZ':
        add = nt.nodes.new('ShaderNodeMath'); add.operation = 'ADD'
        nt.links.new(sep.outputs[0], add.inputs[0]); nt.links.new(sep.outputs[1], add.inputs[1])
        srcs = [(add.outputs[0], scale_u), (sep.outputs[2], scale_v)]
    else:
        srcs = [(sep.outputs[idx[axes[0]]], scale_u), (sep.outputs[idx[axes[1]]], scale_v)]
    for k, (src, s) in enumerate(srcs):
        mul = nt.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = 1 / s
        nt.links.new(src, mul.inputs[0]); nt.links.new(mul.outputs[0], comb.inputs[k])
    return comb.outputs[0], sep

def pbr_set(nt, bsdf, folder, uv, tint=None, wet=0.0, normal=0.8):
    """wire a Poly Haven texture set (diff, rough, nor_gl) into a Principled BSDF"""
    d = ph(folder)
    files = os.listdir(d)
    pick = lambda key: next((os.path.join(d, f) for f in files if key in f.lower()), None)
    t = img_node(nt, pick('diff')); nt.links.new(uv, t.inputs[0])
    col = t.outputs['Color']
    if tint is not None:
        mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs[0].default_value = 1
        nt.links.new(col, mx.inputs[6]); mx.inputs[7].default_value = (*tint, 1); col = mx.outputs[2]
    nt.links.new(col, bsdf.inputs['Base Color'])
    rp = pick('rough')
    if rp:
        r = img_node(nt, rp, 'Non-Color'); nt.links.new(uv, r.inputs[0])
        out = r.outputs['Color']
        if wet:
            mr = nt.nodes.new('ShaderNodeMath'); mr.operation = 'MULTIPLY'; mr.inputs[1].default_value = 1 - wet
            nt.links.new(out, mr.inputs[0]); out = mr.outputs[0]
        nt.links.new(out, bsdf.inputs['Roughness'])
    npth = pick('nor_gl')
    if npth:
        n = img_node(nt, npth, 'Non-Color'); nt.links.new(uv, n.inputs[0])
        nm = nt.nodes.new('ShaderNodeNormalMap'); nm.inputs['Strength'].default_value = normal
        nt.links.new(n.outputs['Color'], nm.inputs['Color']); nt.links.new(nm.outputs[0], bsdf.inputs['Normal'])
    return col

def pbr(name, folder, scale, axes='XY', tint=None, wet=0.0, normal=0.8):
    m, nt, b = new_mat(name)
    uv, _ = world_coords(nt, scale, scale, axes)
    pbr_set(nt, b, folder, uv, tint, wet, normal)
    return m

def terrain_mat(name='terrain', grass='leafy_grass', rock='rock_face', near=12.0, far=32.0, forest=(0.03, 0.075, 0.022)):
    """grass near the road, rock on steep slopes, forest canopy colour far away (reads as woods under haze)"""
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree
    out = nt.nodes['Material Output']
    nt.nodes.remove(nt.nodes['Principled BSDF'])
    uv, sep = world_coords(nt, 5.0, 5.0, 'XY')
    g = nt.nodes.new('ShaderNodeBsdfPrincipled'); pbr_set(nt, g, grass, uv, tint=(0.42, 0.62, 0.26))
    uvr, _ = world_coords(nt, 9.0, 9.0, 'UZ')
    r = nt.nodes.new('ShaderNodeBsdfPrincipled'); pbr_set(nt, r, rock, uvr, tint=(0.8, 0.78, 0.72), normal=1.0)
    f = nt.nodes.new('ShaderNodeBsdfPrincipled')
    noise = nt.nodes.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 0.35; noise.inputs['Detail'].default_value = 10; noise.inputs['Roughness'].default_value = 0.65
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    nt.links.new(geo.outputs['Position'], noise.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (forest[0] * 0.55, forest[1] * 0.6, forest[2] * 0.5, 1)
    ramp.color_ramp.elements[1].color = (forest[0] * 1.6, forest[1] * 1.45, forest[2] * 1.3, 1)
    nt.links.new(noise.outputs['Fac'], ramp.inputs['Fac']); nt.links.new(ramp.outputs['Color'], f.inputs['Base Color'])
    f.inputs['Roughness'].default_value = 0.9
    bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 0.9; bump.inputs['Distance'].default_value = 3.0
    n2 = nt.nodes.new('ShaderNodeTexVoronoi'); n2.inputs['Scale'].default_value = 0.45
    nt.links.new(geo.outputs['Position'], n2.inputs['Vector']); nt.links.new(n2.outputs['Distance'], bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'], f.inputs['Normal'])
    # far factor from |x| (distance from the road axis)
    ab = nt.nodes.new('ShaderNodeMath'); ab.operation = 'ABSOLUTE'; nt.links.new(sep.outputs[0], ab.inputs[0])
    farf = nt.nodes.new('ShaderNodeMapRange'); farf.inputs['From Min'].default_value = near; farf.inputs['From Max'].default_value = far
    nt.links.new(ab.outputs[0], farf.inputs['Value'])
    steep = nt.nodes.new('ShaderNodeMapRange'); steep.inputs['From Min'].default_value = 0.82; steep.inputs['From Max'].default_value = 0.66
    sepn = nt.nodes.new('ShaderNodeSeparateXYZ'); nt.links.new(geo.outputs['Normal'], sepn.inputs[0])
    nt.links.new(sepn.outputs[2], steep.inputs['Value'])
    m1 = nt.nodes.new('ShaderNodeMixShader'); nt.links.new(steep.outputs[0], m1.inputs[0]); nt.links.new(g.outputs[0], m1.inputs[1]); nt.links.new(r.outputs[0], m1.inputs[2])
    m2 = nt.nodes.new('ShaderNodeMixShader'); nt.links.new(farf.outputs[0], m2.inputs[0]); nt.links.new(m1.outputs[0], m2.inputs[1]); nt.links.new(f.outputs[0], m2.inputs[2])
    nt.links.new(m2.outputs[0], out.inputs['Surface'])
    return m

def window_mat(name, wall=(0.55, 0.53, 0.5), glass=(0.06, 0.08, 0.1), floor_h=3.2, win_w=2.6, lit=0.0):
    """facade of a distant tower: brick pattern = windows and floors, in world space"""
    m, nt, b = new_mat(name)
    uv, _ = world_coords(nt, 1.0, 1.0, 'UZ')
    br = nt.nodes.new('ShaderNodeTexBrick')
    br.offset = 0.0
    br.inputs['Scale'].default_value = 1.0
    br.inputs['Brick Width'].default_value = win_w
    br.inputs['Row Height'].default_value = floor_h
    br.inputs['Mortar Size'].default_value = 0.55
    br.inputs['Color1'].default_value = (*glass, 1)
    br.inputs['Color2'].default_value = (glass[0] * 1.8, glass[1] * 1.8, glass[2] * 1.9, 1)
    br.inputs['Mortar'].default_value = (*wall, 1)
    nt.links.new(uv, br.inputs['Vector'])
    nt.links.new(br.outputs['Color'], b.inputs['Base Color'])
    inv = nt.nodes.new('ShaderNodeMapRange'); inv.inputs['From Min'].default_value = 0; inv.inputs['From Max'].default_value = 1
    inv.inputs['To Min'].default_value = 0.15; inv.inputs['To Max'].default_value = 0.85
    nt.links.new(br.outputs['Fac'], inv.inputs['Value']); nt.links.new(inv.outputs[0], b.inputs['Roughness'])
    if lit:
        nt.links.new(br.outputs['Color'], b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = lit
    return m

# ------------------------------------------------------------------ geometry helpers
def mesh_obj(bm, name, m=None, coll=None, smooth_shade=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    if smooth_shade:
        for p in me.polygons:
            p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    link(o, coll)
    if m:
        me.materials.append(m)
    return o

def box(name, size, loc, m=None, rot_z=0.0, parent=None, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    o = mesh_obj(bm, name, m)
    o.location = loc
    o.rotation_euler.z = rot_z
    if bevel:
        bv = o.modifiers.new('bevel', 'BEVEL'); bv.width = bevel; bv.segments = 3; bv.limit_method = 'ANGLE'
    if parent:
        o.parent = parent
    return o

def quads(name, rects, z, m, coll=None):
    """many flat rectangles (x0, y0, x1, y1) in one mesh: road markings"""
    bm = bmesh.new()
    for x0, y0, x1, y1 in rects:
        vs = [bm.verts.new((x0, y0, z)), bm.verts.new((x1, y0, z)), bm.verts.new((x1, y1, z)), bm.verts.new((x0, y1, z))]
        bm.faces.new(vs)
    return mesh_obj(bm, name, m, coll)

_CUBE_V = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
_CUBE_F = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (3, 0, 4, 7), (1, 2, 6, 5)]   # outward normals

def boxes(name, items, m, coll=None):
    """many boxes (size, loc) in one mesh: posts, poles, fence bars. Verts and faces are added directly:
    bmesh.ops per box slow down as the mesh grows (an alley's ~8000 fence bars took minutes)"""
    bm = bmesh.new()
    for size, loc in items:
        hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
        lx, ly, lz = loc[0], loc[1], loc[2]
        v = [bm.verts.new((lx + a * hx, ly + b * hy, lz + c * hz)) for a, b, c in _CUBE_V]
        for f in _CUBE_F:
            bm.faces.new([v[i] for i in f])
    return mesh_obj(bm, name, m, coll)

def extrude_profile(name, prof, y0, y1, m, x_off=0.0, mirror=False, coll=None):
    """closed profile [(x, z), ...] swept straight along y from y0 to y1"""
    bm = bmesh.new()
    sgn = -1 if mirror else 1
    f = bm.faces.new([bm.verts.new((x_off + sgn * x, y0, z)) for x, z in prof])
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(0, y1 - y0, 0), verts=[v for v in r['geom'] if isinstance(v, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(bm, name, m, coll)

def heightfield(name, xs, ys, fn, m, coll=None):
    """terrain surface z = fn(x, y) on a grid; fn returns None for holes"""
    bm = bmesh.new()
    grid = {}
    for j, y in enumerate(ys):
        for i, x in enumerate(xs):
            z = fn(x, y)
            grid[i, j] = bm.verts.new((x, y, z if z is not None else 0.0)) if z is not None else None
    for j in range(len(ys) - 1):
        for i in range(len(xs) - 1):
            q = [grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]]
            if all(q):
                bm.faces.new(q)
    for v in [v for v in bm.verts if not v.link_faces]:
        bm.verts.remove(v)
    return mesh_obj(bm, name, m, coll, smooth_shade=True)

# ------------------------------------------------------------------ world
def sky(hdri='kloofendal_48d_partly_cloudy_puresky', strength=1.0, sun_azimuth=None, mist=(80.0, 1400.0)):
    """HDRI world; sun_azimuth (deg, 0 = ahead +Y, 90 = right +X) turns the HDRI so its sun sits there"""
    w = bpy.data.worlds.new('sky')
    S['sc'].world = w
    w.use_nodes = True
    nt = w.node_tree
    d = ph(hdri)
    path = os.path.join(d, next(f for f in os.listdir(d) if f.endswith(('.hdr', '.exr'))))
    env = nt.nodes.new('ShaderNodeTexEnvironment')
    env.image = bpy.data.images.load(path)
    nt.links.new(env.outputs['Color'], nt.nodes['Background'].inputs['Color'])
    nt.nodes['Background'].inputs['Strength'].default_value = strength
    if sun_azimuth is not None:
        az = hdri_sun_azimuth(env.image)
        if az is not None:
            tc = nt.nodes.new('ShaderNodeTexCoord'); mp = nt.nodes.new('ShaderNodeMapping')
            # world direction -> HDRI direction: rotate by (hdri_az - wanted) about Z
            mp.inputs['Rotation'].default_value[2] = math.radians(sun_azimuth - az) * -1
            nt.links.new(tc.outputs['Generated'], mp.inputs['Vector']); nt.links.new(mp.outputs['Vector'], env.inputs['Vector'])
    if mist:
        w.mist_settings.start, w.mist_settings.depth = mist
        w.mist_settings.falloff = 'LINEAR'
    return w

def hdri_sun_azimuth(image):
    """azimuth (deg, 0 = +Y, 90 = +X) of the brightest pixel of an equirectangular HDRI"""
    try:
        import numpy as np
        wdt, hgt = image.size
        px = np.empty(wdt * hgt * 4, dtype=np.float32)
        image.pixels.foreach_get(px)
        lum = px.reshape(hgt, wdt, 4)[:, :, :3].sum(axis=2)
        j, i = np.unravel_index(int(lum.argmax()), lum.shape)
        u = (i + 0.5) / wdt
        phi = (u - 0.5) * 2 * math.pi           # Blender: dir = (-cos phi, sin phi, .) at u
        dx, dy = -math.cos(phi), math.sin(phi)
        return math.degrees(math.atan2(dx, dy))
    except Exception as ex:
        print('sun azimuth: skipped', ex)
        return None

def haze(color=(0.72, 0.78, 0.86), amount=0.55):
    """aerial perspective in the compositor: mist pass mixed toward a haze colour, sky kept from the
    environment pass (film transparent), so the clouds stay crisp"""
    sc = S['sc']
    try:
        vl = sc.view_layers[0]
        vl.use_pass_mist = True
        vl.use_pass_environment = True
        sc.render.film_transparent = True
        ng = bpy.data.node_groups.new('pk_comp', 'CompositorNodeTree')
        ng.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
        rl = ng.nodes.new('CompositorNodeRLayers')
        out = ng.nodes.new('NodeGroupOutput')
        mul = ng.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = amount
        ng.links.new(rl.outputs['Mist'], mul.inputs[0])
        mix = ng.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'
        ng.links.new(mul.outputs[0], mix.inputs[0]); ng.links.new(rl.outputs['Image'], mix.inputs[6]); mix.inputs[7].default_value = (*color, 1)
        # keep the hazed image's alpha, then lay it over the sky
        setalpha = ng.nodes.new('CompositorNodeSetAlpha')
        ng.links.new(mix.outputs[2], setalpha.inputs['Image']); ng.links.new(rl.outputs['Alpha'], setalpha.inputs['Alpha'])
        over = ng.nodes.new('CompositorNodeAlphaOver')
        ng.links.new(rl.outputs['Environment'], over.inputs['Background']); ng.links.new(setalpha.outputs[0], over.inputs['Foreground'])
        ng.links.new(over.outputs[0], out.inputs[0])
        sc.compositing_node_group = ng
        print('haze: on')
    except Exception as ex:
        sc.render.film_transparent = False
        print('haze: skipped', type(ex).__name__, ex)

# ------------------------------------------------------------------ vegetation (Poly Haven, CC0)
_tree_cache = {}
def tree_sources(specs):
    """specs: [(asset_id, object_name_or_None)]; returns meshes (LOD1, light enough for this laptop)"""
    out = []
    hidden = _tree_cache.get('_coll') or collection('veg_sources', hidden=True)
    _tree_cache['_coll'] = hidden
    for aid, want in specs:
        key = (aid, tuple(want) if isinstance(want, (list, tuple)) else want)
        if key in _tree_cache:
            out.extend(_tree_cache[key]); continue
        d = ph(aid)
        blend = os.path.join(d, next(f for f in os.listdir(d) if f.endswith('.blend')))
        with bpy.data.libraries.load(blend, link=False) as (src, dst):
            names = list(src.objects)
            if want:
                pick = [n for n in names if n in (want if isinstance(want, (list, tuple)) else [want])]
            else:
                pick = [n for n in names if n.endswith('LOD1')]
            dst.objects = pick
        got = [o for o in dst.objects if o and o.type == 'MESH']
        for o in got:
            hidden.objects.link(o)
            o.location = (0, 0, 0)
        _tree_cache[key] = got
        out.extend(got)
    return out

def scatter(sources, n, region, ground, coll, scale=(0.8, 1.2), avoid=None, tries=20):
    """place n instances of the source meshes; region() -> (x, y); ground(x, y) -> z or None"""
    placed = 0
    for _ in range(n * tries):
        if placed >= n:
            break
        x, y = region()
        if avoid and avoid(x, y):
            continue
        z = ground(x, y)
        if z is None:
            continue
        src = random.choice(sources)
        o = bpy.data.objects.new(f'{src.name}_i', src.data)
        coll.objects.link(o)
        s = random.uniform(*scale)
        o.location = (x, y, z - 0.1)
        o.scale = (s, s, s * random.uniform(0.9, 1.12))
        o.rotation_euler.z = random.uniform(0, 2 * math.pi)
        placed += 1
    return placed

# ------------------------------------------------------------------ motion
class Track:
    """a vehicle's path: speed keys [(t, km/h)], lane changes [(t0, duration, x_to)], along +Y (dir 1)
    or -Y (dir -1). Sampled per frame; x, y, heading at any frame."""
    def __init__(self, x0, y0, speeds, lanes=(), dir=1, z=0.0):
        fps, n = S['fps'], S['frames']
        self.speeds = sorted(speeds)
        self.lanes = sorted(lanes)
        self.dir, self.z = dir, z
        self.xs, self.ys, self.v = [], [], []
        y = y0
        for f in range(1, n + 2):
            t = (f - 1) / fps
            v = self.kmh(t) / 3.6
            self.xs.append(self.x_at(t, x0)); self.ys.append(y); self.v.append(v * 3.6)
            y += dir * v / fps
        self.n = n

    def kmh(self, t):
        k = self.speeds
        if t <= k[0][0]:
            return k[0][1]
        for (t0, v0), (t1, v1) in zip(k, k[1:]):
            if t <= t1:
                return v0 + (v1 - v0) * smooth((t - t0) / (t1 - t0))
        return k[-1][1]

    def x_at(self, t, x0):
        x = x0
        for t0, dur, xt in self.lanes:
            if t >= t0:
                x = x + (xt - x) * smooth((t - t0) / dur)
        return x

    def at(self, f):
        i = min(max(f - 1, 0), self.n)
        j = min(i + 1, self.n)
        dx, dy = self.xs[j] - self.xs[i], self.ys[j] - self.ys[i]
        heading = math.atan2(dx, dy) if abs(dx) + abs(dy) > 1e-6 else (0.0 if self.dir > 0 else math.pi)
        return self.xs[i], self.ys[i], heading

    def speed(self, f):
        return self.v[min(max(f - 1, 0), self.n)]

def body_length(obj):
    """length (m) of a vehicle root along its local Y: a downloaded model's measured size, else its mesh
    children through the parent chain (matrix_world is stale while a scene is being built)"""
    src = _vsrc.get(obj.get('model', ''))
    if src:
        return src['size'][1]
    def rel(o):
        if o.parent is None or o.parent == obj:
            return o.matrix_parent_inverse @ o.matrix_basis
        return rel(o.parent) @ o.matrix_parent_inverse @ o.matrix_basis
    lo, hi = 1e9, -1e9
    for c in obj.children_recursive:
        if c.type == 'MESH':
            m = rel(c)
            for v in c.bound_box:
                y = (m @ Vector(v)).y
                lo, hi = min(lo, y), max(hi, y)
    L = hi - lo if hi > lo else 0.0
    return L if L < 25 else 0.0      # never trust a wild value: keep the default wheelbase

def animate(obj, track, step=1):
    frames = list(range(1, S['frames'] + 1, step)) + [S['frames']]
    if isinstance(track, PathTrack) and 'wb' not in track.__dict__:
        L = body_length(obj)
        if L > 0:
            track.wb = 0.6 * L      # ~2.8 m for a car, ~6.6 m for a bus
    for f in frames:
        x, y, h = track.at(f)
        obj.location = (x, y, track.z(x, y) if callable(track.z) else track.z)
        obj.rotation_euler = (0, 0, -h)
        obj.keyframe_insert('location', frame=f)
        obj.keyframe_insert('rotation_euler', frame=f)
    spinners = [c for c in obj.children if 'spin' in c]
    if spinners:  # roll the wheels by the distance travelled
        dist, prev, d_at = 0.0, None, {}
        for f in range(1, S['frames'] + 1):
            x, y, _ = track.at(f)
            if prev:
                dist += math.hypot(x - prev[0], y - prev[1])
            prev = (x, y); d_at[f] = dist
        steer = isinstance(track, PathTrack)
        for w in spinners:
            front = steer and w.location.y > 0.25
            for f in frames:
                w.rotation_euler.x = -d_at[f] / w['spin']
                w.keyframe_insert('rotation_euler', index=0, frame=f)
                if front:   # XYZ euler: roll about the axle first, then steer about the vertical
                    w.rotation_euler.z = -track.steer(f)
                    w.keyframe_insert('rotation_euler', index=2, frame=f)

def fcurves(obj):
    ad = obj.animation_data
    try:
        return list(ad.action.fcurves)
    except AttributeError:
        return [fc for layer in ad.action.layers for strip in layer.strips for cb in strip.channelbags for fc in cb.fcurves]

# ------------------------------------------------------------------ vehicles
_vmats = {}
def vmats():
    if 'glass' not in _vmats:
        _vmats.update(
            glass=mat('v_glass', (0.01, 0.012, 0.015), 0.05, coat=0.0),
            rubber=mat('v_rubber', (0.02, 0.02, 0.02), 0.85),
            alloy=mat('v_alloy', (0.6, 0.62, 0.65), 0.3, metal=1),
            trim=mat('v_trim', (0.015, 0.015, 0.015), 0.5),
            chrome=mat('v_chrome', (0.8, 0.8, 0.8), 0.15, metal=1),
            plate=mat('v_plate', (0.85, 0.85, 0.85), 0.4),
            head=mat('v_head', (0.9, 0.9, 0.9), 0.1, emit=(1, 0.95, 0.85), strength=2.0),
            amber=mat('v_amber', (0.9, 0.45, 0.05), 0.2, emit=(1, 0.45, 0.05), strength=0.5),
            chassis=mat('v_chassis', (0.03, 0.03, 0.03), 0.7),
        )
    return _vmats

def paint_mat(color, metallic=True):
    key = ('paint', tuple(round(c, 3) for c in color), metallic)
    if key not in _vmats:
        _vmats[key] = mat('paint', color, 0.32 if metallic else 0.45, metal=0.55 if metallic else 0.0, coat=1.0)
    return _vmats[key]

def tail_mat(name='v_tail', strength=3.0):
    """each vehicle gets its own so brake lights can be animated"""
    return mat(name, (0.45, 0.0, 0.0), 0.2, emit=(1, 0.03, 0.02), strength=strength)

def loft(prof, half, name, m, parent, bevel=0.1, x0=0.0):
    """side profile [(y, z)] swept across the width (x from x0-half to x0+half)"""
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new((x0 - half, y, z)) for y, z in prof])
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(2 * half, 0, 0), verts=[v for v in r['geom'] if isinstance(v, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = mesh_obj(bm, name, m, smooth_shade=True)
    if bevel:
        bv = o.modifiers.new('bevel', 'BEVEL'); bv.width = bevel; bv.segments = 4; bv.limit_method = 'ANGLE'; bv.angle_limit = math.radians(25)
    o.parent = parent
    return o

def wheels(root, axles, track_half, radius, width=0.24):
    M = vmats()
    for y in axles:
        for s in (-1, 1):
            bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=radius, depth=width, location=(s * track_half, y, radius), rotation=(0, math.radians(90), 0))
            t = bpy.context.object; t.data.materials.append(M['rubber']); t.parent = root
            bpy.ops.object.shade_smooth()
            bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=radius * 0.62, depth=0.02, location=(s * (track_half + width / 2 + 0.005), y, radius), rotation=(0, math.radians(90), 0))
            a = bpy.context.object; a.data.materials.append(M['alloy']); a.parent = root

def proc_vehicle(kind, color=(0.6, 0.6, 0.62), name=None, metallic=True):
    """procedural vehicle facing +Y, origin on the ground at its centre. kinds: sedan, suv, hatch,
    pickup, bus, truck, motorcycle. Returns the root empty; root['tail'] is its tail-light material."""
    M = vmats()
    root = bpy.data.objects.new(name or kind, None)
    link(root)
    paint = paint_mat(color, metallic)
    tail = tail_mat(f'tail_{root.name}')
    root['tail'] = tail.name
    if kind in ('sedan', 'suv', 'hatch', 'pickup'):
        if kind == 'sedan':
            L2, W2, body, cabin, roof = 2.38, 0.92, \
                [(-2.35, 0.3), (-2.40, 0.58), (-2.33, 0.86), (-2.0, 0.97), (-1.35, 1.0), (1.15, 1.02), (1.95, 0.88), (2.36, 0.66), (2.38, 0.3)], \
                [(-1.35, 1.0), (-0.65, 1.40), (0.35, 1.45), (1.15, 1.02)], [(-0.55, 1.41), (0.3, 1.46), (0.42, 1.44), (-0.6, 1.39)]
            axles, rad = (-1.42, 1.42), 0.33
        elif kind == 'suv':
            L2, W2, body, cabin, roof = 2.36, 0.95, \
                [(-2.32, 0.38), (-2.36, 0.75), (-2.3, 1.08), (-2.15, 1.12), (1.25, 1.12), (2.0, 1.0), (2.34, 0.82), (2.36, 0.38)], \
                [(-2.15, 1.12), (-2.08, 1.72), (0.55, 1.76), (1.25, 1.12)], [(-2.02, 1.72), (0.5, 1.77), (0.55, 1.75), (-2.05, 1.70)]
            axles, rad = (-1.45, 1.45), 0.37
        elif kind == 'hatch':
            L2, W2, body, cabin, roof = 2.05, 0.88, \
                [(-2.0, 0.32), (-2.05, 0.65), (-2.0, 0.95), (-1.85, 1.0), (1.0, 1.0), (1.7, 0.88), (2.03, 0.68), (2.05, 0.32)], \
                [(-1.85, 1.0), (-1.75, 1.48), (0.3, 1.52), (1.0, 1.0)], [(-1.7, 1.48), (0.25, 1.53), (0.3, 1.51), (-1.72, 1.46)]
            axles, rad = (-1.25, 1.3), 0.31
        else:  # pickup
            L2, W2, body, cabin, roof = 2.65, 0.95, \
                [(-2.6, 0.45), (-2.65, 0.75), (-2.6, 1.1), (1.45, 1.12), (2.25, 1.02), (2.62, 0.85), (2.65, 0.45)], \
                [(-0.85, 1.12), (-0.75, 1.82), (0.75, 1.85), (1.45, 1.12)], [(-0.72, 1.82), (0.7, 1.86), (0.75, 1.84), (-0.74, 1.80)]
            axles, rad = (-1.7, 1.6), 0.4
        loft(body, W2, 'body', paint, root, 0.12)
        loft(cabin, W2 - 0.16, 'cabin', M['glass'], root, 0.06)
        loft(roof, W2 - 0.18, 'roof', paint, root, 0.03)
        if kind == 'pickup':  # open bed: hollow it with a dark floor and inner walls
            box('bed', (2 * W2 - 0.3, 1.55, 0.05), (0, -1.75, 1.0), M['chassis'], parent=root)
        wheels(root, axles, W2 - 0.12, rad)
        rear_y, front_y, lamp_z = body[0][0] - 0.03, body[-1][0] + 0.01, (0.9 if kind != 'suv' else 1.0)
        for s in (-1, 1):
            box('tail', (0.36, 0.05, 0.13), (s * (W2 - 0.22), rear_y, lamp_z - 0.04), tail, parent=root)
            box('head', (0.36, 0.04, 0.1), (s * (W2 - 0.24), front_y, lamp_z - 0.18), M['head'], parent=root)
        box('plate', (0.52, 0.03, 0.12), (0, rear_y - 0.02, 0.52), M['plate'], parent=root)
        box('bumper', (2 * W2 - 0.1, 0.12, 0.18), (0, rear_y + 0.02, 0.4), M['trim'], parent=root, bevel=0.03)
    elif kind == 'bus':
        L, W, H = 11.8, 2.5, 3.35
        box('body', (W, L, H - 0.35), (0, 0, 0.35 + (H - 0.35) / 2), paint, parent=root, bevel=0.14)
        box('windows', (W + 0.02, L - 2.6, 1.15), (0, -0.4, 2.25), M['glass'], parent=root)
        box('windscreen', (W - 0.25, 0.04, 1.6), (0, L / 2 + 0.005, 2.05), M['glass'], parent=root)
        box('rear_window', (W - 0.5, 0.04, 0.8), (0, -L / 2 - 0.005, 2.55), M['glass'], parent=root)
        box('stripe', (W + 0.025, L - 0.4, 0.14), (0, 0, 1.45), M['trim'], parent=root)
        wheels(root, (-3.2, 3.9), W / 2 - 0.2, 0.5, 0.3)
        for s in (-1, 1):
            box('tail', (0.25, 0.05, 0.55), (s * (W / 2 - 0.2), -L / 2 - 0.01, 1.05), tail, parent=root)
            box('head', (0.35, 0.04, 0.18), (s * (W / 2 - 0.35), L / 2 + 0.01, 0.75), M['head'], parent=root)
        box('plate', (0.52, 0.03, 0.12), (0, -L / 2 - 0.02, 0.62), M['plate'], parent=root)
        box('bumper', (W, 0.15, 0.35), (0, -L / 2 + 0.02, 0.45), M['trim'], parent=root, bevel=0.04)
    elif kind == 'truck':  # cab-over box truck
        W = 2.4
        box('cab', (W - 0.1, 2.0, 2.4), (0, 3.1, 1.55), paint, parent=root, bevel=0.12)
        box('cab_glass', (W - 0.3, 0.04, 0.95), (0, 4.105, 2.1), M['glass'], parent=root)
        cargo = mat(f'cargo_{root.name}', (0.82, 0.83, 0.84), 0.45, metal=0.3)
        box('cargo', (W + 0.05, 6.2, 2.9), (0, -1.15, 2.05), cargo, parent=root, bevel=0.04)
        box('chassis', (W - 0.4, 8.0, 0.4), (0, 0, 0.62), M['chassis'], parent=root)
        wheels(root, (-2.9, -1.7, 3.1), W / 2 - 0.25, 0.48, 0.3)
        for s in (-1, 1):
            box('tail', (0.22, 0.05, 0.3), (s * (W / 2 - 0.2), -4.26, 0.85), tail, parent=root)
            box('head', (0.3, 0.04, 0.16), (s * (W / 2 - 0.3), 4.11, 0.95), M['head'], parent=root)
        box('plate', (0.52, 0.03, 0.12), (0, -4.27, 0.6), M['plate'], parent=root)
        box('underrun', (W - 0.2, 0.1, 0.14), (0, -4.2, 0.5), M['trim'], parent=root)
    elif kind == 'motorcycle':
        body = loft([(-0.9, 0.55), (-0.75, 0.8), (-0.2, 0.85), (0.3, 0.95), (0.65, 0.9), (0.85, 0.6), (0.4, 0.4), (-0.5, 0.45)], 0.18, 'body', paint, root, 0.05)
        wheels(root, (-0.72, 0.75), 0.0, 0.31, 0.14)
        box('tail', (0.16, 0.05, 0.06), (0, -0.93, 0.8), tail, parent=root)
        rider = mat(f'rider_{root.name}', (0.05, 0.05, 0.06), 0.6)
        jacket = mat(f'jacket_{root.name}', (0.5, 0.05, 0.04) if random.random() < 0.5 else (0.08, 0.1, 0.2), 0.55)
        box('torso', (0.42, 0.32, 0.62), (0, -0.15, 1.3), jacket, parent=root, bevel=0.1).rotation_euler.x = math.radians(-22)
        box('legs', (0.38, 0.6, 0.22), (0, -0.05, 0.95), rider, parent=root, bevel=0.06)
        for s in (-1, 1):
            arm = box('arm', (0.1, 0.55, 0.1), (s * 0.2, 0.25, 1.35), jacket, parent=root, bevel=0.04)
            arm.rotation_euler.x = math.radians(-25)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.15, location=(0, -0.02, 1.72), segments=24, ring_count=12)
        hm = bpy.context.object; hm.data.materials.append(paint_mat((0.9, 0.9, 0.9))); hm.parent = root; bpy.ops.object.shade_smooth()
    return root

def brake(root, keys, on=None, off=None):
    """brake lights: keys [(t0, t1)] seconds when the brakes are on"""
    on = on if on is not None else root.get('tail_on', 40.0)
    off = off if off is not None else root.get('tail_off', 3.0)
    fps = S['fps']
    for name in [n for n in root.get('tail', '').split('|') if n]:
        m = bpy.data.materials[name]
        bsdf = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        sock = bsdf.inputs['Emission Strength']
        sock.default_value = off
        sock.keyframe_insert('default_value', frame=1)
        for t0, t1 in keys:
            for f, v in ((t0 * fps, off), (t0 * fps + 2, on), (t1 * fps, on), (t1 * fps + 3, off)):
                sock.default_value = v
                sock.keyframe_insert('default_value', frame=max(1, int(f)))

# ------------------------------------------------------------------ downloaded vehicle models
# assets/vehicles/<key>/*.glb, listed in assets/vehicles/models.json (tools/fetch_sketchfab.py). Each
# model is imported once into a hidden collection, turned to face +Y, scaled to its real length and set
# on the ground; every vehicle in a scene is a copy sharing the mesh data.
VEH_DIR = os.path.join(ROOT, 'assets', 'vehicles')
USE_EXT = True
KIND_FALLBACK = {'hatch': ('suv', 'sedan'), 'pickup': ('pickup', 'suv')}
WHEEL_RE = re.compile(r'(wheel|tire|tyre|rim|whl|rueda|roda|pneu|reifen)', re.I)
TAIL_RE = re.compile(r'(tail|brake.?l|stop.?l|rear.?l(ight|amp)|back.?light|rearlamp|stoplicht|lanterna|traseir)', re.I)
PAINT_RE = re.compile(r'(paint|body|carpaint|car_paint|exterior|kuzov|carroceria|lackierung|livery|mau_xe)', re.I)
_vspec, _vsrc = None, {}

def vspecs():
    global _vspec
    if _vspec is None:
        p = os.path.join(VEH_DIR, 'models.json')
        _vspec = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    return _vspec

def vfile(key):
    """the model file; a spec with "src" reuses another key's download (one car out of a pack, picked by "only")"""
    d = os.path.join(VEH_DIR, vspecs().get(key, {}).get('src', key))
    for dp, _, fs in (os.walk(d) if os.path.isdir(d) else ()):
        for f in sorted(fs):
            if f.endswith(('.glb', '.gltf')):
                return os.path.join(dp, f)
    return None

def ext_keys(kind):
    return [k for k, sp in vspecs().items() if sp.get('kind') == kind and sp.get('use', True) and vfile(k)]

def _mesh_bounds(objs):
    import numpy as np
    pts = []
    for o in objs:
        n = len(o.data.vertices)
        if n:
            a = np.empty(n * 3); o.data.vertices.foreach_get('co', a); pts.append(a.reshape(-1, 3))
    p = np.concatenate(pts)
    return p.min(0), p.max(0)

HEAD_RE = re.compile(r'(head.?l|headlamp|front.?l(ight|amp)|scheinwerfer|farol|steer|lenkrad|volante|dashboard|painel)', re.I)

def _mat_y(objs, rx):
    """mean y of the faces whose material name matches rx (nan when none; 0 counts as neutral)"""
    tot, n = 0.0, 0
    for o in objs:
        idx = {i for i, m in enumerate(o.data.materials) if m and rx.search(m.get('orig', m.name))}
        if not idx:
            continue
        for poly in o.data.polygons:
            if poly.material_index in idx:
                tot += poly.center.y; n += 1
    return tot / n if n else 0.0

def _is_red(m):
    b = m and m.node_tree and next((x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED'), None)
    if not b or b.inputs['Base Color'].is_linked:
        return False
    r, g, bl = b.inputs['Base Color'].default_value[:3]
    return r > 0.2 and g < 0.45 * r and bl < 0.45 * r

def _mat_stats(objs):
    """{material name: [area, area-weighted y]}"""
    acc = {}
    for o in objs:
        ms = o.data.materials
        for p in o.data.polygons:
            m = ms[p.material_index] if p.material_index < len(ms) else None
            if m:
                a = acc.setdefault(m.name, [0.0, 0.0]); a[0] += p.area; a[1] += p.center.y * p.area
    return acc

def _red_y(objs, small=0.04):
    """mean y of the small red (lamp) materials: they sit mostly at the back"""
    acc = _mat_stats(objs); tot = sum(a[0] for a in acc.values()) or 1
    red = [(a[0], a[1]) for n, a in acc.items() if a[0] < small * tot and _is_red(bpy.data.materials.get(n))]
    A = sum(a for a, _ in red)
    return sum(w for _, w in red) / A if A else 0.0

def _import_src(key, path=None):
    sp = vspecs().get(key, {})
    src = bpy.data.collections.get('veh_src') or collection('veh_src', hidden=True)
    before = set(bpy.data.objects)
    # import with the file's own material names (models often share names like 'Material.006'): park the
    # existing materials under a temporary name, then prefix the new ones with the key
    old_m = list(bpy.data.materials)
    for m in old_m:
        m.name = '' + m.name
    bpy.ops.import_scene.gltf(filepath=path or vfile(key))
    for m in [m for m in bpy.data.materials if m not in old_m]:   # snapshot: renaming reorders the list
        m['orig'] = m.name
        m.name = f'{key}/{m.name}'
    for m in old_m:
        m.name = m.name[1:]
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    keep = [o for o in new if o.type == 'MESH' and o.name not in sp.get('drop', ())
            and (not sp.get('only') or re.search(sp['only'], o.name))]
    mw = {o: o.matrix_world.copy() for o in keep}
    for o in keep:
        if o.data.users > 1:
            o.data = o.data.copy()
        o.data.transform(mw[o])
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        for c in list(o.users_collection):
            c.objects.unlink(o)
        src.objects.link(o)
    for o in new:
        if o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    lo, hi = _mesh_bounds(keep)
    if sp.get('keep_x'):   # files with two cars side by side: keep one ('neg' or 'pos' half across them)
        ax = 0 if hi[0] - lo[0] < hi[1] - lo[1] else 1
        mid = (lo[ax] + hi[ax]) / 2
        for o in list(keep):
            a, b = _mesh_bounds([o])
            if ((a[ax] + b[ax]) / 2 < mid) != (sp['keep_x'] == 'neg'):
                keep.remove(o); bpy.data.objects.remove(o, do_unlink=True)
        lo, hi = _mesh_bounds(keep)
    # ground planes / backdrops that came with the model: flat and as big as everything
    span = max(hi[0] - lo[0], hi[1] - lo[1])
    for o in list(keep):
        a, b = _mesh_bounds([o])
        if b[2] - a[2] < 0.01 * span and max(b[0] - a[0], b[1] - a[1]) > 0.8 * span and len(keep) > 1:
            keep.remove(o); bpy.data.objects.remove(o, do_unlink=True)
    lo, hi = _mesh_bounds(keep)
    yaw = sp.get('yaw', 0) + (90 if hi[0] - lo[0] > hi[1] - lo[1] else 0)
    R = Matrix.Rotation(math.radians(yaw), 4, 'Z')
    for o in keep:
        o.data.transform(R)
    if 'yaw' not in sp or sp.get('auto_front', False):   # tail lamps at the back (-Y), head lamps at the front
        ty = _mat_y(keep, TAIL_RE) - _mat_y(keep, HEAD_RE)
        if ty == 0:
            ty = _red_y(keep)
        if ty == ty and ty > 0:
            for o in keep:
                o.data.transform(Matrix.Rotation(math.pi, 4, 'Z'))
    lo, hi = _mesh_bounds(keep)
    k = (sp['length'] / (hi[1] - lo[1])) if sp.get('length') else 1.0
    T = Matrix.Scale(k, 4) @ Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
    for o in keep:
        o.data.transform(T)
    lo, hi = _mesh_bounds(keep)
    # separate wheel meshes: centre their origin so they can roll
    for o in keep:
        a, b = _mesh_bounds([o]); d = b - a; c = (a + b) / 2
        if (WHEEL_RE.search(o.name) or WHEEL_RE.search(o.data.name)) and d[2] > 0.1 and abs(d[1] - d[2]) < 0.15 * d[2] \
                and d[0] < 0.8 * d[2] and c[2] < 0.75 * d[2]:
            o.data.transform(Matrix.Translation((-c[0], -c[1], -c[2])))
            o.location = c
            o['spin'] = d[2] / 2
    mats = {m for o in keep for m in o.data.materials if m}
    on = lambda m: m.get('orig', m.name)
    paint = [m.name for m in mats if on(m) in sp.get('paint', ())] or ([m.name for m in mats if PAINT_RE.search(on(m))] if 'paint' not in sp else [])
    tail = [m.name for m in mats if on(m) in sp.get('tail', ())] or ([m.name for m in mats if TAIL_RE.search(on(m))] if 'tail' not in sp else [])
    if not tail and 'tail' not in sp:   # small red materials in the back fifth
        acc = _mat_stats(keep); tot = sum(a[0] for a in acc.values()) or 1; half = (hi[1] - lo[1]) / 2
        tail = [n for n, a in acc.items() if a[0] < 0.04 * tot and _is_red(bpy.data.materials.get(n)) and a[1] / a[0] < -0.6 * half]
    _vsrc[key] = dict(objs=keep, paint=paint, tail=tail, size=tuple(hi - lo))
    return _vsrc[key]

def _recolor(m, color, mode):
    bsdf = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not bsdf:
        return
    base = bsdf.inputs['Base Color']
    if not base.is_linked or mode == 'replace':
        for l in list(base.links):
            m.node_tree.links.remove(l)
        base.default_value = (*color, 1)
        return
    nt = m.node_tree
    src = base.links[0].from_socket
    if mode == 'hue':   # keep the texture's light and shade, take the new colour's hue
        sep = nt.nodes.new('ShaderNodeRGBToBW'); nt.links.new(src, sep.inputs['Color'])
        mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        nt.links.new(sep.outputs['Val'], mix.inputs[6]); mix.inputs[7].default_value = (*[c * 1.6 for c in color], 1)
        nt.links.new(mix.outputs[2], base)
    else:               # multiply
        mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        nt.links.new(src, mix.inputs[6]); mix.inputs[7].default_value = (*color, 1)
        nt.links.new(mix.outputs[2], base)

def ext_vehicle(key, color=None, name=None):
    sp = vspecs().get(key, {})
    src = _vsrc.get(key) or _import_src(key)
    root = bpy.data.objects.new(name or key, None)
    link(root)
    root['model'] = key
    swap = {}
    if color is not None and sp.get('recolor', True):
        for n in src['paint']:
            swap[n] = bpy.data.materials[n].copy(); _recolor(swap[n], color, sp.get('recolor_mode', 'multiply'))
    for n in src['tail']:
        m = bpy.data.materials[n].copy()
        bsdf = next((x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:   # brake lights glow red whatever the model's own emission colour (some ship white)
            for l in list(bsdf.inputs['Emission Color'].links):
                m.node_tree.links.remove(l)
            bsdf.inputs['Emission Color'].default_value = (1.0, 0.03, 0.02, 1)
        swap[n] = m
    root['tail'] = '|'.join(swap[n].name for n in src['tail'])
    root['tail_on'], root['tail_off'] = sp.get('tail_on', 12.0), sp.get('tail_off', 0.6)
    if sp.get('wheels'):   # models that ship without their wheels
        w = sp['wheels']
        wheels(root, w['axles'], w['track'], w['r'], w.get('width', 0.24))
    for t in src['objs']:
        o = t.copy()
        link(o)
        o.parent = root
        for slot in o.material_slots:
            n = slot.material.name if slot.material else None
            if n in swap:
                slot.link = 'OBJECT'; slot.material = swap[n]
    return root

def vehicle(kind, color=(0.6, 0.6, 0.62), name=None, metallic=True, lights=None):
    """a vehicle facing +Y with its origin on the ground at its centre. kind is a model key from
    models.json or a class (sedan, suv, hatch, pickup, bus, truck, motorcycle): a downloaded model
    of that class when there is one, else the procedural stand-in. At night (pk.night()) it gets
    head and tail lights unless lights=False (parked cars)."""
    root = _vehicle(kind, color, name, metallic)
    if lights if lights is not None else bool(S.get('night')):
        car_lights(root)
    return root

def car_lights(root, energy=320.0):
    """headlamps (emissive lenses + two spot lights) and tail lights at running level"""
    objs = [o for o in root.children_recursive if o.type == 'MESH']
    if not objs:
        return
    def rel(o):   # o's transform relative to the root, from the parent chain (matrix_world may be stale)
        if o.parent is None or o.parent == root:
            return o.matrix_parent_inverse @ o.matrix_basis
        return rel(o.parent) @ o.matrix_parent_inverse @ o.matrix_basis
    lo = [1e9] * 3; hi = [-1e9] * 3
    src = _vsrc.get(root.get('model', ''))
    if src:   # downloaded model: its measured size, centred on the origin, standing on the ground
        sx, sy, sz = src['size']
        lo, hi = [-sx / 2, -sy / 2, 0.0], [sx / 2, sy / 2, sz]
    else:
        for o in objs:
            R_ = rel(o)
            for c in o.bound_box:
                v = R_ @ Vector(c)
                for i in range(3):
                    lo[i] = min(lo[i], v[i]); hi[i] = max(hi[i], v[i])
    W, Hh = hi[0] - lo[0], hi[2] - lo[2]
    z = lo[2] + min(max(0.32 * Hh, 0.55), 1.0)
    hm = bpy.data.materials.get('v_headlamp') or mat('v_headlamp', (0.9, 0.9, 0.85), 0.2, emit=(1.0, 0.93, 0.8), strength=30.0)
    xs = (0.0,) if W < 1.2 else (-(W / 2 - 0.3), W / 2 - 0.3)
    for x in xs:
        box('headlamp', (0.24, 0.04, 0.1), (x, hi[1] - 0.03, z), hm, parent=root)
        ld = bpy.data.lights.new('headlight', 'SPOT')
        ld.energy = energy / len(xs) * 2 if len(xs) == 1 else energy
        ld.spot_size = math.radians(70); ld.spot_blend = 0.55; ld.color = (1.0, 0.93, 0.82); ld.shadow_soft_size = 0.05
        lo_ = bpy.data.objects.new('headlight', ld); link(lo_)
        lo_.parent = root; lo_.location = (x, hi[1] + 0.12, z); lo_.rotation_euler = (math.radians(86), 0, 0)
    root['tail_off'] = max(root.get('tail_off', 0.6), 6.0)
    root['tail_on'] = max(root.get('tail_on', 12.0), 30.0)
    for n in [n for n in root.get('tail', '').split('|') if n]:
        bsdf = next((x for x in bpy.data.materials[n].node_tree.nodes if x.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs['Emission Strength'].default_value = root['tail_off']

def night(cockpit_dim=0.2):
    """call after setup(): vehicles get lights, driver() fits headlights and dims the cockpit plate"""
    S['night'] = cockpit_dim

def _vehicle(kind, color=(0.6, 0.6, 0.62), name=None, metallic=True):
    if USE_EXT:
        sp = vspecs().get(kind)
        if sp and not sp.get('use', True):        # a model we dropped: its stand-ins, else its class
            alt = [k for k in sp.get('instead', ()) if vfile(k)]
            if alt:
                return ext_vehicle(random.choice(alt), color, name)
            kind = sp.get('kind', kind)
        elif sp and vfile(kind):
            return ext_vehicle(kind, color, name)
        for k in KIND_FALLBACK.get(kind, (kind,)):
            keys = ext_keys(k)
            if keys:
                return ext_vehicle(random.choice(keys), color, name)
    color = color if color is not None else (0.9, 0.9, 0.9)
    return proc_vehicle(kind if kind in ('sedan', 'suv', 'hatch', 'pickup', 'bus', 'truck', 'motorcycle')
                        else vspecs().get(kind, {}).get('kind', 'sedan'), color, name, metallic)

# ------------------------------------------------------------------ people (tools/make_people.py)
PEOPLE_BLEND = os.path.join(ROOT, 'assets', 'humans', 'people.blend')
_people = {}

def _person_src(i):
    name = f'person_{i}'
    if name not in _people:
        with bpy.data.libraries.load(PEOPLE_BLEND, link=False) as (src, dst):
            dst.collections = [name]
            dst.actions = [a for a in src.actions if a.startswith(name + '_')]
        coll = bpy.data.collections[name]
        hidden = bpy.data.collections.get('people_src') or collection('people_src', hidden=True)
        hidden.children.link(coll)
        rig = next(o for o in coll.all_objects if o.type == 'ARMATURE')
        _people[name] = (rig, [o for o in coll.all_objects if o is not rig])
    return _people[name]

def person(i, name=None):
    """person i of people.blend: a root empty facing +Y (feet on the ground) and the rig under it.
    Copies share the meshes, each copy has its own pose. Returns root; root['rig'] is the rig's name."""
    rig0, parts = _person_src(i)
    root = bpy.data.objects.new(name or f'ped{i}', None); link(root)
    rig = rig0.copy(); link(rig)
    rig.animation_data_clear()
    for pb in rig.pose.bones:   # the saved rig may still hold its last pose
        pb.location = (0, 0, 0); pb.rotation_mode = 'QUATERNION'; pb.rotation_quaternion = (1, 0, 0, 0)
    rig.parent = root; rig.location = (0, 0, 0); rig.rotation_euler = (0, 0, math.pi)
    for p0 in parts:
        o = p0.copy(); link(o)
        o.parent = rig
        o.matrix_parent_inverse = p0.matrix_parent_inverse.copy()
        for m in o.modifiers:
            if m.type == 'ARMATURE':
                m.object = rig
    root['rig'] = rig.name
    root['walks'] = rig0.get('walks', ''); root['stand'] = rig0.get('stand', '')
    root['ride'] = rig0.get('ride', ''); root['ride_hips'] = list(rig0.get('ride_hips', (0, 0, 0.95)))
    return root

def mount(root, vehicle, seat=None, helmet=(0.92, 0.92, 0.9)):
    """seat a person on a motorcycle or scooter: seat = (x, y, z) of the saddle in the vehicle's frame
    (default: the model's "seat" in models.json)"""
    if seat is None:
        seat = vspecs().get(vehicle.get('model', ''), {}).get('seat', (0.0, -0.15, 0.78))
    rig = bpy.data.objects[root['rig']]
    set_action(rig, bpy.data.actions[root['ride']])
    hx, hy, hz = root['ride_hips']
    root.parent = vehicle
    root.location = (seat[0] + hx, seat[1] + hy, seat[2] + 0.06 - hz)
    root.rotation_euler = (0, 0, 0)
    if helmet:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.15, segments=32, ring_count=16)
        h = bpy.context.object; h.name = 'helmet'; bpy.ops.object.shade_smooth()
        h.scale = (0.92, 1.08, 0.95)
        h.data.materials.append(paint_mat(helmet, metallic=False))
        h.parent = rig; h.parent_type = 'BONE'; h.parent_bone = 'Head'
        b = rig.data.bones['Head']
        h.location = (0, b.length * 0.55, 0.01)   # bone space: Y runs up the head
        vis = box('visor', (0.2, 0.05, 0.08), (0, 0, 0), vmats()['glass'])
        vis.parent = h; vis.location = (0, -0.13, -0.01)
    return root


def set_action(obj, act):
    ad = obj.animation_data_create()
    ad.action = act
    if getattr(ad, 'action_slot', 0) is None and len(getattr(act, 'slots', ())):
        ad.action_slot = act.slots[0]

def stand(root, phase=None):
    set_action(bpy.data.objects[root['rig']], bpy.data.actions[root['stand']])

def outfit(root, top, bottom=None, split=1.02, key='suit'):
    """recolour a person's clothes on this copy only: `top` above object-space height `split` (m),
    `bottom` below it (None keeps the texture). Keeps the cloth texture's light and shade."""
    rig = bpy.data.objects[root['rig']]
    for o in rig.children:
        for slot in o.material_slots:
            m0 = slot.material
            if not m0 or key not in m0.name:
                continue
            m = m0.copy(); nt = m.node_tree
            bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            base = bsdf.inputs['Base Color']
            src = base.links[0].from_socket if base.is_linked else None
            bw = nt.nodes.new('ShaderNodeRGBToBW')
            if src:
                nt.links.new(src, bw.inputs['Color'])
            else:
                bw.inputs['Color'].default_value = base.default_value
            shade = nt.nodes.new('ShaderNodeMath'); shade.operation = 'MULTIPLY_ADD'
            nt.links.new(bw.outputs['Val'], shade.inputs[0]); shade.inputs[1].default_value = 0.9; shade.inputs[2].default_value = 0.45
            tc = nt.nodes.new('ShaderNodeTexCoord'); sep = nt.nodes.new('ShaderNodeSeparateXYZ')
            nt.links.new(tc.outputs['Object'], sep.inputs[0])
            up = nt.nodes.new('ShaderNodeMath'); up.operation = 'GREATER_THAN'; up.inputs[1].default_value = split
            nt.links.new(sep.outputs['Z'], up.inputs[0])
            mt = nt.nodes.new('ShaderNodeMix'); mt.data_type = 'RGBA'; mt.blend_type = 'MULTIPLY'; mt.inputs['Factor'].default_value = 1.0
            nt.links.new(shade.outputs[0], mt.inputs[6]); mt.inputs[7].default_value = (*top, 1)
            if bottom is None and src:
                lo = src
            else:
                mb = nt.nodes.new('ShaderNodeMix'); mb.data_type = 'RGBA'; mb.blend_type = 'MULTIPLY'; mb.inputs['Factor'].default_value = 1.0
                nt.links.new(shade.outputs[0], mb.inputs[6]); mb.inputs[7].default_value = (*(bottom or top), 1)
                lo = mb.outputs[2]
            mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'
            nt.links.new(up.outputs[0], mx.inputs['Factor']); nt.links.new(lo, mx.inputs[6]); nt.links.new(mt.outputs[2], mx.inputs[7])
            nt.links.new(mx.outputs[2], base)
            slot.link = 'OBJECT'; slot.material = m
    return root

def beacons(parent, locs, colors=((0.08, 0.25, 1.0), (1.0, 0.05, 0.04)), hz=2.5, strength=60.0, size=(0.09, 0.07, 0.06)):
    """flashing emergency lamps (small emissive boxes) parented to a vehicle; lamp i is lit in the
    i-th part of every flash cycle"""
    n = len(locs)
    per = S['fps'] / hz
    for i, loc in enumerate(locs):
        col = colors[i % len(colors)]
        m = mat(f'beacon_{parent.name}_{i}', col, 0.3, emit=col, strength=strength)
        box(f'beacon{i}', size, loc, m, parent=parent)
        es = next(x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED').inputs['Emission Strength']
        f = 1
        while f <= S['frames']:
            on = int(((f - 1) % per) // (per / n)) == i
            es.default_value = strength if on else 0.3
            es.keyframe_insert('default_value', frame=f)
            f += max(1, int(per / n / 2))
        for fc in fcurves(m.node_tree):
            for k in fc.keyframe_points:
                k.interpolation = 'CONSTANT'

class FnTrack:
    """a track from a function t (s) -> (x, y); heading from the direction of travel"""
    def __init__(self, fn, z=0.0):
        self.fn, self.z = fn, z
        self.n = S['frames']

    def at(self, f):
        t0, t1 = (f - 1) / S['fps'], f / S['fps']
        (x0, y0), (x1, y1) = self.fn(t0), self.fn(t1)
        return x0, y0, math.atan2(x1 - x0, y1 - y0)

    def speed(self, f):
        (x0, y0), (x1, y1) = self.fn((f - 1) / S['fps']), self.fn(f / S['fps'])
        return math.hypot(x1 - x0, y1 - y0) * S['fps'] * 3.6

def lean(obj, track, k=1.0, max_deg=28.0):
    """bank a two-wheeler into its turns: roll from speed x yaw rate"""
    fps = S['fps']
    prev = None
    for f in range(1, S['frames'] + 1):
        h = track.at(f)[2]
        h2 = track.at(min(f + 2, S['frames']))[2]
        v = track.speed(f) / 3.6
        roll = math.atan(v * (h2 - h) * fps / 2 / 9.81) * k
        roll = max(-math.radians(max_deg), min(math.radians(max_deg), roll))
        obj.rotation_euler = (0, roll, -h)
        obj.keyframe_insert('rotation_euler', frame=f)

def umbrella(root, color=(0.95, 0.7, 0.08), side=0.18):
    """an open umbrella held over a person's head (parented to the person's root)"""
    cm = mat(f'umbrella_{color}', color, 0.45, coat=0.3)
    bpy.ops.mesh.primitive_cone_add(vertices=16, radius1=0.55, radius2=0.03, depth=0.28)
    c = bpy.context.object; c.name = 'umbrella'; c.data.materials.append(cm); bpy.ops.object.shade_smooth()
    c.parent = root; c.location = (side, 0.05, 2.02)
    stick = box('umbrella_stick', (0.018, 0.018, 0.75), (0, 0, 0), mat('umbrella_stick', (0.1, 0.1, 0.1), 0.4))
    stick.parent = root; stick.location = (side, 0.05, 1.62)
    return c

def walk(root, track, clip=None, step=1):
    """move root along track and play the walk cycle in step with the distance covered (no foot slide;
    the stride freezes when the track stops)"""
    rig = bpy.data.objects[root['rig']]
    walks = [w for w in root['walks'].split('|') if w]
    act = bpy.data.actions[next((w for w in walks if clip and w.endswith(clip)), random.choice(walks))]
    if isinstance(track, PathTrack) and 'wb' not in track.__dict__:
        track.wb = 0.4
    animate(root, track, step)
    ad = rig.animation_data_create()
    tr = ad.nla_tracks.new()
    st = tr.strips.new(act.name, 1, act)
    st.use_animated_time = True
    st.use_animated_time_cyclic = True
    # the strip is only evaluated between its start and end frame: stretch it over the whole shot, or the
    # stride stopped after one cycle (~1.5 s) and people slid along frozen for the rest of the video
    a0, a1 = act.frame_range
    st.repeat = math.ceil((S['frames'] + 2) / max(a1 - a0, 1.0)) + 1
    cycle, v0 = act['cycle'], act['speed']
    stride = v0 * cycle / S['fps'] * root.scale.x   # metres per cycle (a scaled-down child takes shorter steps)
    phase = random.random() * cycle
    dist, prev = 0.0, None
    for f in range(1, S['frames'] + 1):
        x, y, _ = track.at(f)
        if prev:
            dist += math.hypot(x - prev[0], y - prev[1])
        prev = (x, y)
        st.strip_time = 1 + phase + dist / stride * cycle   # the cyclic flag wraps it
        st.keyframe_insert('strip_time', frame=f)
    return act

# ------------------------------------------------------------------ driver's view
COCKPIT_MIRROR = (0.749, 0.992, 0.145, 0.268)   # rear-view mirror glass in the cockpit image (x0, x1, y0, y1)

PITCH0 = 2.0   # the mirrors, flank and headlights below were tuned for a camera 2 deg down

def driver(track, lens=22.0, ego_color=(0.62, 0.63, 0.65), height=1.2, seat_offset=0.0, cockpit=None, shake=0.003, steering=True, pitch=5.0):
    """camera at the driver's eyes riding on the track, the GPT cockpit keyed over it, a real
    mirror behind the rear-view-mirror glass, the speed shown on the cluster"""
    sc = S['sc']
    cd = bpy.data.cameras.new('driver')
    cd.lens = lens
    cd.clip_start = 0.05
    cam = bpy.data.objects.new('driver_camera', cd)
    link(cam)
    sc.camera = cam
    for f in list(range(1, S['frames'] + 1)) + [S['frames']]:
        x, y, h = track.at(f)
        cam.location = (x + seat_offset * math.cos(h), y - seat_offset * math.sin(h), height)
        cam.rotation_euler = (math.radians(90.0 - pitch), 0, -h)
        cam.keyframe_insert('location', frame=f)
        cam.keyframe_insert('rotation_euler', frame=f)
    for fc in fcurves(cam):
        if fc.data_path == 'rotation_euler' and fc.array_index in (0, 1):
            nm = fc.modifiers.new('NOISE'); nm.scale = 5; nm.strength = shake
    # cockpit overlay plane, filling the view at distance d. With the cut-out steering layers the plate
    # is the GPT cockpit without wheel and hands, and the wheel turns on top of it
    steering = steering and os.path.exists(os.path.join(WHEEL_DIR, 'wheel_layers.json')) \
        and os.path.exists(os.path.join(GPT, 'cockpit_no_wheel.png'))
    cockpit = cockpit or ('cockpit_no_wheel.png' if steering else 'cockpit-greenscreen.png')
    d = 0.3
    wpl = 36 / lens * d
    hpl = wpl * 9 / 16
    bpy.ops.mesh.primitive_plane_add(size=1)
    ov = bpy.context.object
    ov.name = 'cockpit'
    ov.parent = cam
    ov.location = (0, 0, -d)
    ov.scale = (wpl, hpl, 1)
    cm = bpy.data.materials.new('cockpit'); cm.use_nodes = True
    nt = cm.node_tree
    for n in list(nt.nodes):
        if n.type != 'OUTPUT_MATERIAL':
            nt.nodes.remove(n)
    tex = img_node(nt, os.path.join(GPT, cockpit))
    sep = nt.nodes.new('ShaderNodeSeparateColor'); nt.links.new(tex.outputs['Color'], sep.inputs['Color'])
    mx = nt.nodes.new('ShaderNodeMath'); mx.operation = 'MAXIMUM'
    nt.links.new(sep.outputs[0], mx.inputs[0]); nt.links.new(sep.outputs[2], mx.inputs[1])
    sub = nt.nodes.new('ShaderNodeMath'); sub.operation = 'SUBTRACT'
    nt.links.new(sep.outputs[1], sub.inputs[0]); nt.links.new(mx.outputs[0], sub.inputs[1])
    key = nt.nodes.new('ShaderNodeMapRange'); key.inputs['From Min'].default_value = 0.12; key.inputs['From Max'].default_value = 0.4
    nt.links.new(sub.outputs[0], key.inputs['Value'])
    gmin = nt.nodes.new('ShaderNodeMath'); gmin.operation = 'MINIMUM'
    nt.links.new(sep.outputs[1], gmin.inputs[0]); nt.links.new(mx.outputs[0], gmin.inputs[1])
    comb = nt.nodes.new('ShaderNodeCombineColor')
    nt.links.new(sep.outputs[0], comb.inputs[0]); nt.links.new(gmin.outputs[0], comb.inputs[1]); nt.links.new(sep.outputs[2], comb.inputs[2])
    emis = nt.nodes.new('ShaderNodeEmission'); nt.links.new(comb.outputs[0], emis.inputs['Color'])
    emis.inputs['Strength'].default_value = 2 ** -(S['exposure'] + 0.3) * (S['night'] if S.get('night') else 1.0)
    tr = nt.nodes.new('ShaderNodeBsdfTransparent')
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(key.outputs[0], mix.inputs[0]); nt.links.new(emis.outputs[0], mix.inputs[1]); nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes['Material Output'].inputs['Surface'])
    ov.data.materials.append(cm)
    for attr in ('visible_shadow', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter'):
        setattr(ov, attr, False)
    S['cockpit_strength'] = emis.inputs['Strength']
    # rear-view mirror: a real mirror just behind the keyed glass, turned to look back along the car
    x0, x1, y0, y1 = COCKPIT_MIRROR
    d2 = 0.34
    k = d2 / d
    cx, cy = ((x0 + x1) / 2 - 0.5) * wpl * k, (0.5 - (y0 + y1) / 2) * hpl * k
    inc = Vector((cx, cy, -d2)).normalized()
    tilt = Matrix.Rotation(math.radians(pitch - PITCH0), 3, 'X')   # keeps world-level things level
    S['tilt'] = tilt
    refl = (tilt @ Vector((0.0, -0.02, 1.0))).normalized()
    nrm = (refl - inc).normalized()
    bpy.ops.mesh.primitive_plane_add(size=1)
    mr = bpy.context.object
    mr.name = 'rear_mirror'
    mr.parent = cam
    mr.location = (cx, cy, -d2)
    mr.rotation_mode = 'QUATERNION'
    mr.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(nrm)
    mscale = 1.3   # oversized: the turned plane must cover the whole glass on screen; the mask trims it
    mr.scale = ((x1 - x0) * wpl * k * mscale, (y1 - y0) * hpl * k * mscale, 1)
    mm = bpy.data.materials.new('mirror'); mm.use_nodes = True
    mn = mm.node_tree
    mn.nodes.remove(mn.nodes['Principled BSDF'])
    gl = mn.nodes.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.0
    gl.inputs['Color'].default_value = (0.75, 0.75, 0.75, 1)
    # glass only inside the mirror's black frame: a mask of the cockpit image read in window (screen) space,
    # so it lines up with the keyed cockpit whatever the plane's angle (the green windshield around the
    # frame is not glass: keying the image itself let the reflection spill past the frame)
    uvn = mn.nodes.new('ShaderNodeTexCoord')
    mt = img_node(mn, os.path.join(WHEEL_DIR, 'rear_mirror_mask.png'), 'Non-Color'); mt.extension = 'CLIP'
    mn.links.new(uvn.outputs['Window'], mt.inputs['Vector'])
    ms = mn.nodes.new('ShaderNodeSeparateColor'); mn.links.new(mt.outputs['Color'], ms.inputs['Color'])
    mtr = mn.nodes.new('ShaderNodeBsdfTransparent'); mmix = mn.nodes.new('ShaderNodeMixShader')
    mn.links.new(ms.outputs[0], mmix.inputs[0]); mn.links.new(mtr.outputs[0], mmix.inputs[1]); mn.links.new(gl.outputs[0], mmix.inputs[2])
    mn.links.new(mmix.outputs[0], mn.nodes['Material Output'].inputs['Surface'])
    mr.data.materials.append(mm)
    for attr in ('visible_shadow', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter'):
        setattr(mr, attr, False)
    side_mirror(cam)
    ego_flank(cam, ego_color)
    S['cam'], S['wpl'], S['d'] = cam, wpl, d
    if S.get('night'):   # our own low beams
        for x in (-0.72, 0.72):
            ld = bpy.data.lights.new('ego_headlight', 'SPOT')
            ld.energy = 900.0; ld.spot_size = math.radians(72); ld.spot_blend = 0.45; ld.color = (1.0, 0.95, 0.86)
            ld.shadow_soft_size = 0.05
            o = bpy.data.objects.new('ego_headlight', ld); link(o)
            o.parent = cam; o.location = tilt @ Vector((x, -0.62, -1.9)); o.rotation_euler = (math.radians(-2.5 + pitch - PITCH0), 0, 0)
    if steering:
        steering_layers(track, cam, d, wpl, emis.inputs['Strength'].default_value)
    speedo(track)
    return cam

CAMERA_ONLY = ('visible_shadow', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter')

# ------------------------------------------------------------------ moving steering wheel and hands
WHEEL_DIR = os.path.join(GPT, 'derived')
STEER_RATIO, WHEELBASE, STEER_MAX = 11.0, 2.75, math.radians(40)

def steer_angles(track, smooth_s=0.35, seed=0):
    """steering-wheel angle per frame (radians, + = clockwise = right) from the path's curvature,
    softly limited to STEER_MAX, plus small hand corrections"""
    n, fps = S['frames'], S['fps']
    hs = [track.at(f)[2] for f in range(1, n + 2)]
    out = []
    for i in range(n):
        dh = (hs[min(i + 1, n)] - hs[max(i - 1, 0)])
        dh = (dh + math.pi) % (2 * math.pi) - math.pi
        v = max(track.speed(i + 1) / 3.6, 0.0)
        ds = max(v * 2 / fps, 1e-4)
        k = dh / ds if v > 0.4 else 0.0
        out.append(math.atan(WHEELBASE * k) * STEER_RATIO)
    w = max(1, int(smooth_s * fps))
    sm = [sum(out[max(0, i - w):i + w + 1]) / len(out[max(0, i - w):i + w + 1]) for i in range(n)]
    rnd = random.Random(seed)
    ph = [rnd.random() * 6.28 for _ in range(3)]
    res = []
    for i, a in enumerate(sm):
        t = i / fps
        a = STEER_MAX * math.tanh(a / STEER_MAX)
        a += math.radians(1.2) * math.sin(0.9 * t + ph[0]) + math.radians(0.6) * math.sin(2.3 * t + ph[1])
        res.append(a)
    return res

def _layer_mat(name, image, meta, pivot, emit_strength):
    """emission + alpha from a tall RGBA canvas; the lookup is turned about pivot (image pixels, y down)
    by the material's 'angle' value node (radians, + = clockwise on screen)"""
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        if nd.type != 'OUTPUT_MATERIAL':
            nt.nodes.remove(nd)
    Wp, Hp, EXT = meta['W'], meta['H'], meta['EXT']
    He = Hp + EXT
    uv = nt.nodes.new('ShaderNodeTexCoord')
    to_px = nt.nodes.new('ShaderNodeVectorMath'); to_px.operation = 'MULTIPLY'
    to_px.inputs[1].default_value = (Wp, Hp, 0)
    nt.links.new(uv.outputs['UV'], to_px.inputs[0])
    shift = nt.nodes.new('ShaderNodeVectorMath'); shift.operation = 'SUBTRACT'; shift.name = 'shift'
    shift.inputs[1].default_value = (0, 0, 0)               # layer moved by this (pixels, y up)
    nt.links.new(to_px.outputs[0], shift.inputs[0])
    rot = nt.nodes.new('ShaderNodeVectorRotate'); rot.rotation_type = 'Z_AXIS'
    rot.inputs['Center'].default_value = (pivot[0], Hp - pivot[1], 0)
    nt.links.new(shift.outputs[0], rot.inputs['Vector'])
    ang = nt.nodes.new('ShaderNodeValue'); ang.name = 'angle'; ang.outputs[0].default_value = 0.0
    nt.links.new(ang.outputs[0], rot.inputs['Angle'])
    off = nt.nodes.new('ShaderNodeVectorMath'); off.operation = 'ADD'
    off.inputs[1].default_value = (0, EXT, 0)
    nt.links.new(rot.outputs[0], off.inputs[0])
    to_uv = nt.nodes.new('ShaderNodeVectorMath'); to_uv.operation = 'DIVIDE'
    to_uv.inputs[1].default_value = (Wp, He, 1)
    nt.links.new(off.outputs[0], to_uv.inputs[0])
    tex = img_node(nt, os.path.join(WHEEL_DIR, image)); tex.extension = 'CLIP'
    nt.links.new(to_uv.outputs[0], tex.inputs['Vector'])
    emis = nt.nodes.new('ShaderNodeEmission'); emis.inputs['Strength'].default_value = emit_strength
    nt.links.new(tex.outputs['Color'], emis.inputs['Color'])
    tr = nt.nodes.new('ShaderNodeBsdfTransparent'); mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(tex.outputs['Alpha'], mix.inputs[0]); nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(emis.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes['Material Output'].inputs['Surface'])
    return m, (ang.outputs[0], shift.inputs[1])

def steering_layers(track, cam, d, wpl, emit_strength):
    """wheel + gloves turning about the column, forearms swinging from the elbows to follow the wrists"""
    meta = json.load(open(os.path.join(WHEEL_DIR, 'wheel_layers.json')))
    c = meta['centre']
    angles = steer_angles(track)
    layers = [('steer_wheel', 'wheel_layer.png', c, 0.0025),   # wheel + gloves at the back
              ('forearm_l', 'forearm_l.png', meta['elbow']['l'], 0.0045), ('forearm_r', 'forearm_r.png', meta['elbow']['r'], 0.0045)]
    # the forearms (cut off below the glove cuffs) pass in front of the spokes and hub
    socks = {}
    for name, img, piv, dz in layers:
        dd = d - dz
        bpy.ops.mesh.primitive_plane_add(size=1)
        o = bpy.context.object; o.name = name; o.parent = cam
        o.location = (0, 0, -dd); o.scale = (wpl * dd / d, wpl * 9 / 16 * dd / d, 1)
        m, sock = _layer_mat(name, img, meta, piv, emit_strength)
        o.data.materials.append(m)
        for attr in CAMERA_ONLY:
            setattr(o, attr, False)
        socks[name] = sock

    def forearm(side, th):
        """turn about the elbow to point at the moved wrist and slide along the arm to reach it"""
        wx, wy = meta['wrist'][side]; ex, ey = meta['elbow'][side]
        dx, dy = wx - c[0], wy - c[1]
        nx, ny = c[0] + dx * math.cos(th) - dy * math.sin(th), c[1] + dx * math.sin(th) + dy * math.cos(th)
        phi = math.atan2(ny - ey, nx - ex) - math.atan2(wy - ey, wx - ex)
        L0, L1 = math.hypot(wx - ex, wy - ey), math.hypot(nx - ex, ny - ey)
        ux, uy = (nx - ex) / L1, (ny - ey) / L1
        tx, ty = (L1 - L0) * ux, (L1 - L0) * uy
        return phi, (tx, -ty, 0.0)                            # shift in y-up pixels

    for f, th in enumerate(angles, start=1):
        for name, (ang_s, shift_s) in socks.items():
            if name == 'steer_wheel':
                a, t = th, (0.0, 0.0, 0.0)
            else:
                a, t = forearm(name[-1], th)
            ang_s.default_value = a
            ang_s.keyframe_insert('default_value', frame=f)
            shift_s.default_value = t
            shift_s.keyframe_insert('default_value', frame=f)
    S['steer'] = angles

def rain(n=7000, radius=30.0, height=9.0, speed=8.5, strength=0.5, seed=7):
    """falling rain streaks in a column that follows the camera (motion blur draws them out)"""
    cam = S['cam']
    rnd = random.Random(seed)
    bm = bmesh.new()
    for _ in range(n):
        r = math.sqrt(rnd.uniform((1.5 / radius) ** 2, 1.0)) * radius
        a = rnd.uniform(0, 6.283)
        x, y, z = r * math.cos(a), r * math.sin(a), rnd.uniform(-1.0, 2 * height)
        L, w = rnd.uniform(0.35, 0.6), 0.005
        for ang in (0.0, math.pi / 2):
            dx, dy = w * math.cos(ang), w * math.sin(ang)
            vs = [bm.verts.new((x - dx, y - dy, z)), bm.verts.new((x + dx, y + dy, z)),
                  bm.verts.new((x + dx, y + dy, z + L)), bm.verts.new((x - dx, y - dy, z + L))]
            bm.faces.new(vs)
    m = bpy.data.materials.new('rain'); m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        if nd.type != 'OUTPUT_MATERIAL':
            nt.nodes.remove(nd)
    em = nt.nodes.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (0.78, 0.82, 0.88, 1)
    em.inputs['Strength'].default_value = strength * 2 ** -(S['exposure'])
    tr = nt.nodes.new('ShaderNodeBsdfTransparent'); mx = nt.nodes.new('ShaderNodeMixShader'); mx.inputs[0].default_value = 0.28
    nt.links.new(tr.outputs[0], mx.inputs[1]); nt.links.new(em.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], nt.nodes['Material Output'].inputs['Surface'])
    o = mesh_obj(bm, 'rain', m)
    for attr in CAMERA_ONLY:
        setattr(o, attr, False)
    cl = o.constraints.new('COPY_LOCATION'); cl.target = cam; cl.use_z = False
    o.delta_location = (0, 0, 0); o.keyframe_insert('delta_location', index=2, frame=1)
    f2 = 1 + height / speed * S['fps']
    o.delta_location = (0, 0, -height); o.keyframe_insert('delta_location', index=2, frame=int(round(f2)))
    for fc in fcurves(o):
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'
        fc.modifiers.new('CYCLES')
    return o

def windshield_drops(density=55.0, size=0.11, seed=3):
    """water drops on the windscreen: a refracting sheet just beyond the cockpit plate, seen through
    its glass; the pattern slowly changes"""
    cam, wpl, d = S['cam'], S['wpl'], S['d']
    dd = d + 0.03
    bpy.ops.mesh.primitive_plane_add(size=1)
    o = bpy.context.object; o.name = 'windshield_drops'; o.parent = cam
    o.location = (0, 0, -dd); o.scale = (wpl * dd / d, wpl * 9 / 16 * dd / d, 1)
    m = bpy.data.materials.new('drops'); m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        if nd.type != 'OUTPUT_MATERIAL':
            nt.nodes.remove(nd)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (16 / 9, 1, 1)
    nt.links.new(tc.outputs['UV'], mp.inputs['Vector'])
    vor = nt.nodes.new('ShaderNodeTexVoronoi'); vor.voronoi_dimensions = '4D'; vor.inputs['Scale'].default_value = density
    vor.inputs['Randomness'].default_value = 1.0
    nt.links.new(mp.outputs[0], vor.inputs['Vector'])
    vor.inputs['W'].default_value = seed; vor.inputs['W'].keyframe_insert('default_value', frame=1)
    vor.inputs['W'].default_value = seed + S['frames'] / S['fps'] * 0.08; vor.inputs['W'].keyframe_insert('default_value', frame=S['frames'])
    # drop where distance < size * random radius
    rad = nt.nodes.new('ShaderNodeMath'); rad.operation = 'MULTIPLY'; rad.inputs[1].default_value = size * 3.0
    nt.links.new(vor.outputs['Color'], rad.inputs[0])
    lt = nt.nodes.new('ShaderNodeMath'); lt.operation = 'LESS_THAN'
    nt.links.new(vor.outputs['Distance'], lt.inputs[0]); nt.links.new(rad.outputs[0], lt.inputs[1])
    bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 1.0; bump.inputs['Distance'].default_value = 0.02
    inv = nt.nodes.new('ShaderNodeMath'); inv.operation = 'SUBTRACT'; inv.inputs[0].default_value = 1.0
    nt.links.new(vor.outputs['Distance'], inv.inputs[1]); nt.links.new(inv.outputs[0], bump.inputs['Height'])
    # a drop: mostly see-through, a faint bright body and a glossy highlight (a glass sheet renders dark here)
    gl = nt.nodes.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.08
    nt.links.new(bump.outputs[0], gl.inputs['Normal'])
    em = nt.nodes.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (0.8, 0.84, 0.9, 1)
    em.inputs['Strength'].default_value = 0.35 * 2 ** -(S['exposure'])
    body = nt.nodes.new('ShaderNodeAddShader'); nt.links.new(gl.outputs[0], body.inputs[0]); nt.links.new(em.outputs[0], body.inputs[1])
    tr2 = nt.nodes.new('ShaderNodeBsdfTransparent'); mx2 = nt.nodes.new('ShaderNodeMixShader'); mx2.inputs[0].default_value = 0.35
    nt.links.new(tr2.outputs[0], mx2.inputs[1]); nt.links.new(body.outputs[0], mx2.inputs[2])
    tr = nt.nodes.new('ShaderNodeBsdfTransparent'); mx = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lt.outputs[0], mx.inputs[0]); nt.links.new(tr.outputs[0], mx.inputs[1]); nt.links.new(mx2.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], nt.nodes['Material Output'].inputs['Surface'])
    o.data.materials.append(m)
    for attr in CAMERA_ONLY:
        setattr(o, attr, False)
    return o

def _mirror_outline(w, h, r, flare=0.0, n=6):
    """a door-mirror outline in the XY plane, centred: a rounded rectangle whose outer (-x) end is
    `flare` taller, like real mirror glass"""
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r + flare / 2, 90),
                       (-w / 2 + r, -h / 2 + r - flare / 2, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts

def _slab(name, pts, depth, m, parent):
    """a flat outline extruded `depth` back along -z (its face at z=0 looks along +z)"""
    bm = bmesh.new()
    front = [bm.verts.new((x, y, 0.0)) for x, y in pts]
    back = [bm.verts.new((x, y, -depth)) for x, y in pts]
    bm.faces.new(front); bm.faces.new(back[::-1])
    k = len(pts)
    for i in range(k):
        bm.faces.new((front[i], back[i], back[(i + 1) % k], front[(i + 1) % k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:      # flat front and back (a smooth glass face would bend the reflection), round sides
        f.smooth = len(f.verts) == 4
    o = mesh_obj(bm, name, m)
    o.parent = parent
    return o

def side_mirror(cam, loc=(-0.66, -0.09, -0.95), look=(-0.03, -0.03, 1.0), size=(0.135, 0.078)):
    """the driver's door mirror, seen through the lower front corner of the left side window: a rounded
    housing with a real mirror glass turned to look back along the car, our own flank just showing at its
    inner edge (camera space: x right, y up, -z ahead). Sized and placed to sit wholly inside the window"""
    p = Vector(loc)
    look = S.get('tilt', Matrix.Identity(3)) @ Vector(look)
    nrm = (look.normalized() - p.normalized()).normalized()
    # turn the face toward nrm with its x axis kept level (no roll), so the mirror does not look tilted
    zx = nrm
    xx = Vector((0, 1, 0)).cross(zx).normalized()
    yx = zx.cross(xx).normalized()
    q = Matrix((xx, yx, zx)).transposed().to_quaternion()
    w, hh = size
    house = mat('mirror_housing', (0.025, 0.025, 0.028), 0.35)
    rim = 0.011
    h = _slab('side_mirror_housing', _mirror_outline(w + 2 * rim, hh + 2 * rim, 0.03, flare=0.016), 0.06, house, cam)
    h.rotation_mode = 'QUATERNION'; h.rotation_quaternion = q
    h.location = p - nrm * 0.004
    bv = h.modifiers.new('round', 'BEVEL'); bv.width = 0.008; bv.segments = 3; bv.limit_method = 'ANGLE'
    # the stalk runs from the housing's inner end in toward the door, behind the A-pillar on screen
    arm = _slab('side_mirror_arm', _mirror_outline(0.12, 0.035, 0.012), 0.03, house, cam)
    arm.rotation_mode = 'QUATERNION'; arm.rotation_quaternion = q
    arm.location = p + q @ Vector((w / 2 + 0.05, -hh * 0.2, -0.03))
    g = _slab('side_mirror_glass', _mirror_outline(w, hh, 0.022, flare=0.014), 0.002, None, cam)
    g.rotation_mode = 'QUATERNION'; g.rotation_quaternion = q
    g.location = p + nrm * 0.002
    gm = bpy.data.materials.new('side_mirror_glass'); gm.use_nodes = True
    gn = gm.node_tree
    gn.nodes.remove(gn.nodes['Principled BSDF'])
    gl = gn.nodes.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.0
    gl.inputs['Color'].default_value = (0.7, 0.72, 0.75, 1)
    gn.links.new(gl.outputs[0], gn.nodes['Material Output'].inputs['Surface'])
    g.data.materials.append(gm)
    for o in (h, arm, g):
        for attr in CAMERA_ONLY:
            setattr(o, attr, False)

def ego_flank(cam, color):
    """our own car's body below the window line, seen only in the mirrors (not by the camera)"""
    tilt = S.get('tilt', Matrix.Identity(3))
    b = box('ego_body', (1.84, 0.8, 4.7), tuple(tilt @ Vector((0.37, -0.68, 0.45))), paint_mat(color), parent=cam, bevel=0.12)
    b.rotation_euler.x = tilt.to_euler().x
    for attr in ('visible_camera', 'visible_shadow', 'visible_diffuse', 'visible_transmission', 'visible_volume_scatter'):
        setattr(b, attr, False)
    return b

def hud_text(text, x, y, size, m):
    cam, wpl, d = S['cam'], S['wpl'], S['d']
    bpy.ops.object.text_add()
    t = bpy.context.object
    t.data.body = text
    t.data.align_x = 'CENTER'
    t.data.align_y = 'CENTER'
    t.parent = cam
    t.location = ((x - 0.5) * wpl, (0.5 - y) * wpl * 9 / 16, -d + 0.001)
    t.scale = (size, size, size)
    t.data.materials.append(m)
    for attr in ('visible_shadow', 'visible_diffuse', 'visible_glossy', 'visible_transmission'):
        setattr(t, attr, False)
    return t

def speedo(track):
    """the cluster shows the speed: one text object per value, shown only while it is current"""
    m = mat('hud', (0.6, 0.9, 1), 0.5, emit=(0.6, 0.9, 1.0), strength=3.0 * 2 ** -(S['exposure'] + 0.3))
    hud_text('km/h', 0.405, 0.745, 0.006, m)
    hud_text('D', 0.452, 0.735, 0.008, m)
    shown = {}
    n = S['frames']
    vals = [int(round(track.speed(f))) for f in range(1, n + 1)]
    for v in sorted(set(vals)):
        shown[v] = hud_text(str(v), 0.405, 0.705, 0.016, m)
    prev = None
    for f, v in enumerate(vals, start=1):
        if v != prev:
            for val, o in shown.items():
                vis = val == v
                if f == 1 or vis or val == prev:
                    o.hide_render = not vis
                    o.hide_viewport = not vis
                    o.keyframe_insert('hide_render', frame=f)
                    o.keyframe_insert('hide_viewport', frame=f)
            prev = v

# ------------------------------------------------------------------ output
def static_cam(loc, target, lens=24.0, sway=0.004, seed=0):
    """a fixed camera (no cockpit) looking at target, with a faint hand-held sway"""
    sc = S['sc']
    cd = bpy.data.cameras.new('static'); cd.lens = lens; cd.clip_start = 0.05
    cam = bpy.data.objects.new('static_camera', cd); link(cam); sc.camera = cam
    cam.location = loc
    base = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    rnd = random.Random(seed)
    ph = [rnd.random() * 6.28 for _ in range(4)]
    for f in range(1, S['frames'] + 1, 6):
        t = f / S['fps']
        cam.rotation_euler = (base.x + sway * math.sin(0.7 * t + ph[0]) + 0.4 * sway * math.sin(2.3 * t + ph[1]),
                              base.y, base.z + sway * math.sin(0.5 * t + ph[2]) + 0.4 * sway * math.sin(1.9 * t + ph[3]))
        cam.keyframe_insert('rotation_euler', frame=f)
    return cam

def save(name):
    os.makedirs(os.path.join(OUT, name), exist_ok=True)
    p = os.path.join(OUT, name, f'{name}.blend')
    bpy.ops.wm.save_as_mainfile(filepath=p)
    print('SAVED', p, 'frames', S['frames'])
    return p

# ------------------------------------------------------------------ paths and traffic
class PathTrack:
    """a vehicle following a polyline [(x, y), ...] (corners rounded) with speed keys [(t, km/h)];
    s0 = distance already travelled along the path at t = 0. Speed 0 holds the vehicle still."""
    def __init__(self, points, speeds, s0=0.0, z=0.0, stop_at=None):
        dedup = [points[0]]
        for q in points[1:]:
            if math.hypot(q[0] - dedup[-1][0], q[1] - dedup[-1][1]) > 1e-6:
                dedup.append(q)
        pts = _round_corners(dedup)
        self.cum = [0.0]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(bx - ax, by - ay))
        self.pts, self.z = pts, z
        helper = Track(0, 0, speeds)
        self.n = helper.n
        self.v = helper.v
        self.s = [min(s0 + d, stop_at if stop_at is not None else 1e9) for d in helper.ys]
        self.dir = 1

    def _pos(self, s):
        cum, pts = self.cum, self.pts
        s = min(max(s, 0.0), cum[-1] + 500)
        i = 0
        while i < len(cum) - 2 and cum[i + 1] < s:
            i += 1
        (ax, ay), (bx, by) = pts[i], pts[i + 1]
        seg = max(cum[i + 1] - cum[i], 1e-6)
        u = (s - cum[i]) / seg
        return ax + (bx - ax) * u, ay + (by - ay) * u, math.atan2(bx - ax, by - ay)

    wb = 2.7   # wheelbase: front and rear axle both ride on the path (animate sets it per vehicle)

    def at(self, f):
        """position and heading of the body: the midpoint and direction of the chord between the axles.
        The heading then turns smoothly through a bend and the tail no longer swings out (a heading taken
        from the polyline segment jumped at every vertex and pivoted the car about its centre)"""
        i = min(max(f - 1, 0), self.n)
        s = self.s[i]
        if self.wb <= 0:
            return self._pos(s)
        fx, fy, h0 = self._pos(s + self.wb / 2)
        rx, ry, _ = self._pos(s - self.wb / 2)
        if math.hypot(fx - rx, fy - ry) < 0.2 * self.wb:     # clamped at the path's start
            return self._pos(s)
        return (fx + rx) / 2, (fy + ry) / 2, math.atan2(fx - rx, fy - ry)

    def steer(self, f):
        """front-wheel angle (radians, + = right): path direction at the front axle minus the body heading"""
        i = min(max(f - 1, 0), self.n)
        sf = self.s[i] + self.wb / 2
        ax, ay, _ = self._pos(sf - 0.6); bx, by, _ = self._pos(sf + 0.6)
        d = math.atan2(bx - ax, by - ay) - self.at(f)[2]
        d = (d + math.pi) % (2 * math.pi) - math.pi
        return max(-0.6, min(0.6, d))

    def speed(self, f):
        i = min(max(f - 1, 0), self.n)
        j = min(i + 1, self.n)
        return (self.s[j] - self.s[i]) * S['fps'] * 3.6

class LeadTrack:
    """a lane-keeping vehicle that does what `track` does `lead` seconds earlier, shifted to lane x and
    offset dy along the road: a car ahead of us (or behind with a negative lead) that keeps its gap"""
    def __init__(self, track, lead, x, dy=0.0, y_of=None, z=0.0):
        fps = S['fps']
        self.n, self.z, self.dir = track.n, z, 1
        y_of = y_of or (lambda f: track.s[min(max(f - 1, 0), track.n)] if hasattr(track, 's') else track.at(f)[1])
        self.pts = []
        for f in range(1, self.n + 2):
            g = f + lead * fps
            if g <= self.n + 1:
                y = y_of(int(g)) + (g - int(g)) * (y_of(int(g) + 1) - y_of(int(g)))
            else:   # past the end: keep the last speed
                v = (y_of(self.n + 1) - y_of(self.n)) 
                y = y_of(self.n + 1) + v * (g - self.n - 1)
            self.pts.append((x, y + dy))

    def at(self, f):
        i = min(max(f - 1, 0), self.n)
        return self.pts[i][0], self.pts[i][1], 0.0

    def speed(self, f):
        i = min(max(f - 1, 0), self.n - 1)
        return (self.pts[i + 1][1] - self.pts[i][1]) * S['fps'] * 3.6

def arrive(points, speeds, **kw):
    """a PathTrack that comes to rest exactly at the last point (speeds must end at 0); the path must be
    longer than the distance driven"""
    L = PathTrack(points, speeds, **kw).cum[-1]
    return PathTrack(points, speeds, s0=L - Track(0, 0, speeds).ys[-1], **kw)

def timed(points, speeds, at, t, **kw):
    """a PathTrack that passes the path point nearest `at` (x, y) at time t (s)"""
    tmp = PathTrack(points, speeds, **kw)
    best, sb, s = 1e18, 0.0, 0.0
    while s <= tmp.cum[-1]:
        x, y, _ = tmp._pos(s)
        d = (x - at[0]) ** 2 + (y - at[1]) ** 2
        if d < best:
            best, sb = d, s
        s += 0.05
    f = min(int(round(t * S['fps'])), S['frames'])
    return PathTrack(points, speeds, s0=sb - Track(0, 0, speeds).ys[f], **kw)

def path_s(track, at):
    """distance along a PathTrack's path of the point nearest `at` (x, y)"""
    best, sb, s = 1e18, 0.0, 0.0
    while s <= track.cum[-1]:
        x, y, _ = track._pos(s)
        d = (x - at[0]) ** 2 + (y - at[1]) ** 2
        if d < best:
            best, sb = d, s
        s += 0.05
    return sb

def keyed(points, keys, z=0.0):
    """a PathTrack driven by keys [(t, where, km/h)]: where = distance along the path or an (x, y) point
    near it; smooth (cubic Hermite) between keys, constant speed before the first and after the last"""
    tr = PathTrack(points, [(0, 0)], z=z)
    ks = [(t, path_s(tr, w) if isinstance(w, (tuple, list)) else float(w), v / 3.6) for t, w, v in keys]
    fps = S['fps']
    out = []
    for i in range(tr.n + 1):
        t = i / fps
        if t <= ks[0][0]:
            out.append(ks[0][1] + ks[0][2] * (t - ks[0][0])); continue
        if t >= ks[-1][0]:
            out.append(ks[-1][1] + ks[-1][2] * (t - ks[-1][0])); continue
        for (t0, s0, v0), (t1, s1, v1) in zip(ks, ks[1:]):
            if t0 <= t <= t1:
                h = t1 - t0; u = (t - t0) / h
                out.append((2 * u ** 3 - 3 * u ** 2 + 1) * s0 + (u ** 3 - 2 * u ** 2 + u) * h * v0
                           + (-2 * u ** 3 + 3 * u ** 2) * s1 + (u ** 3 - u ** 2) * h * v1)
                break
    tr.s = out
    return tr

def lane_change(x0, x1, y0, length, n=10):
    """smooth lane-change polyline from (x0, y0) to (x1, y0 + length)"""
    return [(x0 + (x1 - x0) * smooth(k / n), y0 + length * k / n) for k in range(n + 1)]

def turn(x0, y0, h0, side, R, steps=12):
    """quarter-circle arc points starting at (x0, y0) heading h0 ('N' +Y, 'S' -Y, 'E' +X, 'W' -X),
    turning side 'L' or 'R'"""
    hv = {'N': (0, 1), 'S': (0, -1), 'E': (1, 0), 'W': (-1, 0)}[h0]
    sg = 1 if side == 'R' else -1
    rv = (sg * hv[1], -sg * hv[0])                       # unit vector to the turn centre
    cx, cy = x0 + rv[0] * R, y0 + rv[1] * R
    out = []
    for k in range(steps + 1):
        a = math.pi / 2 * k / steps
        out.append((cx - rv[0] * R * math.cos(a) + hv[0] * R * math.sin(a), cy - rv[1] * R * math.cos(a) + hv[1] * R * math.sin(a)))
    return out

def _round_corners(points, r=0.35, steps=8):
    """Chaikin-like rounding: replace each inner corner by a short arc"""
    if len(points) < 3:
        return list(points)
    out = [points[0]]
    for a, b, c in zip(points, points[1:], points[2:]):
        la = math.hypot(b[0] - a[0], b[1] - a[1]); lc = math.hypot(c[0] - b[0], c[1] - b[1])
        d = min(la, lc) * r
        p = (b[0] + (a[0] - b[0]) * d / la, b[1] + (a[1] - b[1]) * d / la)
        q = (b[0] + (c[0] - b[0]) * d / lc, b[1] + (c[1] - b[1]) * d / lc)
        for k in range(steps + 1):
            u = k / steps
            out.append(((1 - u) ** 2 * p[0] + 2 * u * (1 - u) * b[0] + u * u * q[0],
                        (1 - u) ** 2 * p[1] + 2 * u * (1 - u) * b[1] + u * u * q[1]))
    out.append(points[-1])
    return out

PALETTE = [(0.85, 0.86, 0.87), (0.05, 0.05, 0.06), (0.45, 0.46, 0.48), (0.7, 0.71, 0.72), (0.55, 0.05, 0.04),
           (0.05, 0.12, 0.35), (0.9, 0.9, 0.88), (0.2, 0.21, 0.22), (0.6, 0.55, 0.45)]

def traffic(lane_xs, n, dir, y_range, speed_range, kinds=('sedan', 'sedan', 'suv', 'hatch', 'truck', 'sedan', 'suv'), min_gap=25.0):
    """n vehicles spread over the lanes (x positions), constant speed, no overlaps in a lane"""
    placed = {x: [] for x in lane_xs}
    lane_v = {x: random.uniform(*speed_range) for x in lane_xs}
    made = 0
    for _ in range(n * 30):
        if made >= n:
            break
        x = random.choice(lane_xs)
        y = random.uniform(*y_range)
        if any(abs(y - q) < min_gap for q in placed[x]):
            continue
        placed[x].append(y)
        kind = random.choice(kinds)
        col = random.choice(PALETTE) if kind != 'truck' else random.choice([(0.85, 0.85, 0.85), (0.1, 0.25, 0.55), (0.6, 0.05, 0.03)])
        v = vehicle(kind, col, metallic=random.random() < 0.6)
        animate(v, Track(x, y, [(0, lane_v[x])], dir=dir), step=3)
        made += 1
    return made
