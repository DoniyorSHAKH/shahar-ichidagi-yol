# PravaKor city kit: Korean city streets for the B, C, D groups (Blender 5.3, Cycles).
# The main street runs along +Y; cross streets run along X at the given y. Korea drives on the right:
# our lanes are x > 0. Facades, sidewalk, bus lane and the ad come from the owner's GPT images.
import bpy, bmesh, math, os, random
import pk
from mathutils import Vector
from pk import box, boxes, quads, mat, new_mat, img_node, world_coords, link, collection, S, GPT
import highway as hw

CURB = 0.15


class Grid:
    """main street: `lanes` per direction of width lane_w, a double yellow centre (centre = total width),
    bus = 'curb' paints our curb lane red; crosses = [dict(y, lanes, lane_w)] perpendicular streets"""
    def __init__(self, lanes=2, lane_w=3.25, center=0.5, sidewalk=5.0, y_range=(-200.0, 800.0),
                 crosses=(), bus=None, depth=70.0, edge='yellow'):
        self.lanes, self.lane_w, self.center, self.sw = lanes, lane_w, center, sidewalk
        self.y0, self.y1 = y_range
        self.W = center / 2 + lanes * lane_w            # curb x of the main street
        self.crosses = [{**dict(lanes=2, lane_w=3.2, center=0.5), **c} for c in crosses]
        for c in self.crosses:
            c['W'] = c['center'] / 2 + c['lanes'] * c['lane_w']
        self.bus, self.depth, self.edge = bus, depth, edge
        self.X = self.W + sidewalk + depth                # far x of the first building row

    def lane_x(self, i, dir=1):
        """x of lane i (1 = next to the centre line) for traffic going +Y (dir 1) or -Y"""
        return dir * (self.center / 2 + (i - 0.5) * self.lane_w)

    def cross_lane_y(self, c, i, dir=1):
        """y of lane i of cross street c for traffic going +X (dir 1, south side) or -X"""
        c = self.crosses[c]
        return c['y'] - dir * (c['center'] / 2 + (i - 0.5) * c['lane_w'])

    def gaps(self):
        """y ranges taken by the cross streets (curb to curb)"""
        return [(c['y'] - c['W'], c['y'] + c['W']) for c in self.crosses]

    def in_junction(self, y, margin=0.0):
        return any(a - margin <= y <= b + margin for a, b in self.gaps())

    def ground_z(self, x, y, ramp=0.6):
        """walking height: CURB on the sidewalks, 0 on the road, a short ramp at the curb
        (Korean crosswalks have kerb ramps)"""
        d = abs(x) - self.W                                  # > 0 outside the main street
        for c in self.crosses:
            d = min(d, abs(y - c['y']) - c['W'])             # < 0 inside a cross street
        return CURB * min(max(d / ramp + 0.5, 0.0), 1.0)


# ------------------------------------------------------------------ materials
def img_mat(name, image, su, sv, axes='XY', rough=0.8, emit=0.0, v0=0.0, z0=0.0, tint=None):
    """an owner GPT image tiled in world space (su x sv metres)"""
    m, nt, b = new_mat(name)
    uv, _ = world_coords(nt, su, sv, axes)
    if v0 or z0:
        mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Location'].default_value = (0, v0 - z0 / sv, 0)
        nt.links.new(uv, mp.inputs['Vector']); uv = mp.outputs[0]
    t = img_node(nt, os.path.join(GPT, image)); nt.links.new(uv, t.inputs[0])
    col = t.outputs['Color']
    if tint:
        mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs[0].default_value = 1
        nt.links.new(col, mx.inputs[6]); mx.inputs[7].default_value = (*tint, 1); col = mx.outputs[2]
    nt.links.new(col, b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = rough
    if emit:
        nt.links.new(col, b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = emit
    return m


def materials(night=False):
    if _MATS and 'asphalt_city' in bpy.data.materials and _MATS.get('_scene') == id(bpy.data.materials['asphalt_city']):
        return _MATS
    M = dict(
        asphalt=pk.pbr('asphalt_city', 'clean_asphalt', 4.0, tint=(0.5, 0.5, 0.52) if WEATHER['wet'] else (0.62, 0.62, 0.64), wet=WEATHER['wet']),
        sidewalk=(mat('snow_pavement', (0.86, 0.88, 0.92), 0.75) if WEATHER['snow'] else
                  img_mat('sidewalk', 'derived/sidewalk_plain.png', 2.44, 2.8, rough=0.85)),   # GPT tile without its tactile strip
        tactile=img_mat('tactile', 'derived/tactile_strip.png', 0.35, 2.8, rough=0.7),
        bus=img_mat('bus_lane', 'bus_lane_red.png', 3.2, 3.2, rough=0.75),
        curb=mat('curb', (0.55, 0.55, 0.53), 0.7),
        white=bpy.data.materials.get('paint_white') or mat('paint_white', (0.78, 0.78, 0.76), 0.5),
        yellow=mat('mark_yellow', (0.85, 0.6, 0.06), 0.45),
        roof=mat('roof', (0.88, 0.9, 0.93) if WEATHER['snow'] else (0.42, 0.42, 0.41), 0.85),
        steel=mat('city_steel', (0.42, 0.44, 0.46), 0.4, metal=0.8),
        dark=mat('signal_box', (0.03, 0.03, 0.035), 0.45),
        soil=mat('tree_pit', (0.09, 0.07, 0.05), 0.95),
        podium_day=img_mat('podium', 'facade_shops_night.png' if night else 'facade_shops_day.png', 18.0, 6.2,
                           'UZ', 0.6, emit=1.2 if night else 0.0, v0=0.13, z0=CURB),
    )
    M['facades'] = [
        img_mat('facade_apartment', 'facade_apartment_night.png' if night else 'facade_apartment.png', 15.0, 20.0, 'UZ', 0.7, emit=0.9 if night else 0),
        img_mat('facade_brick', 'facade_brick.png', 14.0, 18.0, 'UZ', 0.8),
        img_mat('facade_glass', 'facade_glass.png', 10.5, 14.0, 'UZ', 0.12),
        pk.window_mat('facade_office', (0.68, 0.66, 0.62), (0.07, 0.09, 0.12), 3.6, 2.2, lit=0.4 if night else 0.0),
    ]
    if night:
        M['facades'][2].node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 0.0
    _MATS.clear(); _MATS.update(M); _MATS['_scene'] = id(M['asphalt'])
    return _MATS

_MATS = {}
WEATHER = {'wet': 0.0, 'snow': False}

def weather(wet=0.0, snow=False):
    """call before build(): wet (0..1) makes the asphalt glossy, snow whitens pavements and roofs"""
    WEATHER.update(wet=wet, snow=snow)
    _MATS.clear()



def hills(n=14, dist=(700.0, 1300.0), height=(70.0, 190.0), seed=None, color=(0.05, 0.09, 0.045), arc=(-1.2, 1.2), centre=(0.0, 0.0)):
    """low forested hills on the horizon (flattened spheres), spread over the bearing range `arc`
    (radians from +Y, clockwise)"""
    rnd = random.Random(seed)
    m = bpy.data.materials.get('hill_forest_tex')
    if m is None:          # mottled forest canopy: noise colour between dark and lighter green, bumpy
        m = mat('hill_forest_tex', color, 0.95)
        nt = m.node_tree; bs = next(nd for nd in nt.nodes if nd.type == 'BSDF_PRINCIPLED')
        tc = nt.nodes.new('ShaderNodeTexCoord')
        nz = nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 0.05; nz.inputs['Detail'].default_value = 8.0
        nt.links.new(tc.outputs['Generated'], nz.inputs['Vector'])
        nz.inputs['Scale'].default_value = 60.0
        cr = nt.nodes.new('ShaderNodeValToRGB')
        cr.color_ramp.elements[0].color = (color[0] * 0.5, color[1] * 0.5, color[2] * 0.5, 1)
        cr.color_ramp.elements[1].color = (color[0] * 1.7, color[1] * 1.5, color[2] * 1.2, 1)
        cr.color_ramp.elements[0].position = 0.35; cr.color_ramp.elements[1].position = 0.65
        nt.links.new(nz.outputs['Fac'], cr.inputs['Fac']); nt.links.new(cr.outputs['Color'], bs.inputs['Base Color'])
        bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 0.6
        nt.links.new(nz.outputs['Fac'], bump.inputs['Height']); nt.links.new(bump.outputs['Normal'], bs.inputs['Normal'])
    for k in range(n):
        a = arc[0] + (arc[1] - arc[0]) * (k + rnd.random()) / n
        d = rnd.uniform(*dist)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=1.0,
                                             location=(centre[0] + d * math.sin(a), centre[1] + d * math.cos(a), -0.4 * rnd.uniform(60, 120)))
        o = bpy.context.object; o.name = 'hill'
        r = rnd.uniform(180, 380)
        o.scale = (r, r * rnd.uniform(0.6, 1.0), rnd.uniform(*height))
        o.rotation_euler.z = rnd.uniform(0, 3.14)
        o.data.materials.append(m)
        dm = o.modifiers.new('ridges', 'DISPLACE')
        tx = bpy.data.textures.new('hill_noise', 'CLOUDS'); tx.noise_scale = 0.35; tx.noise_depth = 3
        dm.texture = tx; dm.strength = 0.18; dm.texture_coords = 'LOCAL'
        o.modifiers.new('sub', 'SUBSURF').levels = 1
        bpy.ops.object.shade_smooth()


def cycle_path(G, side=1, y0=None, y1=None, width=1.8, railing=True, color=(0.62, 0.3, 0.14)):
    """orange-paved cycle path along the curb on the sidewalk, a pipe railing on its outer edge;
    broken at the cross streets"""
    y0 = G.y0 if y0 is None else y0; y1 = G.y1 if y1 is None else y1
    m = mat('cycle_path', color, 0.8)
    steel = mat('rail_white', (0.8, 0.8, 0.78), 0.4, metal=0.5)
    x0 = side * (G.W + 0.3); x1 = side * (G.W + 0.3 + width)
    segs, y = [], y0
    for a, b in sorted(G.gaps()):
        if a - 6 > y:
            segs.append((y, a - 6))
        y = max(y, b + 6)
    if y < y1:
        segs.append((y, y1))
    quads('cycle_path', [(min(x0, x1), a, max(x0, x1), b) for a, b in segs], CURB + 0.006, m)
    if railing:
        xr = side * (G.W + 0.4 + width + 0.15)
        posts, rails = [], []
        for a, b in segs:
            y = a
            while y < b:
                posts.append(((0.06, 0.06, 1.1), (xr, y, CURB + 0.55))); y += 2.5
            for z in (0.55, 1.08):
                rails.append(((0.05, b - a, 0.05), (xr, (a + b) / 2, CURB + z)))
        boxes('cycle_posts', posts, steel); boxes('cycle_rails', rails, steel)


def median(G, y0=None, y1=None, hedge=True, fence=True):
    """raised centre median (needs G.center >= 1.2) with a clipped hedge and a yellow/black post fence,
    stopping 8 m short of each junction"""
    y0 = G.y0 if y0 is None else y0; y1 = G.y1 if y1 is None else y1
    M = materials()
    hw_ = G.center / 2 - 0.2
    segs, y = [], y0
    for a, b in sorted(G.gaps()):
        if a - 14 > y:
            segs.append((y, a - 14))
        y = max(y, b + 14)
    if y < y1:
        segs.append((y, y1))
    green = mat('hedge', (0.05, 0.16, 0.035), 0.9)
    ylw = mat('median_post', (0.9, 0.68, 0.05), 0.5)
    for a, b in segs:
        slab('median', -hw_, a, hw_, b, M['curb'], z=0.2)
        if hedge:
            box('hedge', (2 * hw_ - 0.35, b - a - 1.0, 0.75), (0, (a + b) / 2, 0.2 + 0.37), green, bevel=0.12)
        if fence:
            posts = []
            y = a + 0.5
            while y < b:
                for sx in (-1, 1):
                    posts.append(((0.08, 0.08, 1.0), (sx * (hw_ - 0.1), y, 0.7)))
                y += 2.0
            boxes('median_posts', posts, ylw)
            for sx in (-1, 1):
                box('median_rail', (0.05, b - a, 0.06), (sx * (hw_ - 0.1), (a + b) / 2, 1.15), ylw)


def roundabout(G, c_idx=0, r_island=6.0, fountain=True, night=False):
    """turn junction c_idx of G into a roundabout: a raised round island (grass, a low hedge ring and a
    lit fountain), give-way lines at the entries. Use build(..., signals=False)."""
    M = materials()
    yc = G.crosses[c_idx]['y']
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=r_island, depth=0.3, location=(0, yc, 0.15))
    o = bpy.context.object; o.name = 'rb_island'; o.data.materials.append(M['curb'])
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=r_island - 0.4, depth=0.1, location=(0, yc, 0.33))
    g = bpy.context.object; g.name = 'rb_grass'; g.data.materials.append(mat('rb_grass', (0.05, 0.13, 0.03), 0.9))
    hedge = mat('hedge', (0.05, 0.16, 0.035), 0.9)
    bpy.ops.mesh.primitive_torus_add(major_radius=r_island - 0.9, minor_radius=0.4, major_segments=64, minor_segments=8, location=(0, yc, 0.5))
    h = bpy.context.object; h.name = 'rb_hedge'; h.scale = (1, 1, 1.2); h.data.materials.append(hedge)
    if fountain:
        stone = mat('fountain_stone', (0.42, 0.41, 0.38), 0.6)
        water = mat('fountain_water', (0.5, 0.8, 0.95), 0.05, emit=(0.55, 0.9, 1.0), strength=2.5 if night else 0.3)
        for r, z0, z1, m in [(3.0, 0.3, 0.9, stone), (2.7, 0.85, 0.95, water), (0.5, 0.9, 2.4, stone), (1.4, 2.4, 2.6, stone),
                             (1.2, 2.55, 2.65, water), (0.25, 2.6, 3.6, stone), (0.6, 3.6, 3.7, stone), (0.35, 3.7, 4.6, water)]:
            bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=r, depth=z1 - z0, location=(0, yc, (z0 + z1) / 2))
            f = bpy.context.object; f.name = 'fountain'; f.data.materials.append(m)
        if night:
            for k in range(6):
                a = k / 6 * 6.283
                ld = bpy.data.lights.new('fountain_up', 'SPOT'); ld.energy = 50; ld.spot_size = math.radians(40); ld.color = (0.7, 0.95, 1.0)
                lo = bpy.data.objects.new('fountain_up', ld); link(lo)
                lo.location = (3.4 * math.cos(a), yc + 3.4 * math.sin(a), 0.4)
                lo.rotation_euler = (math.radians(20) * math.sin(a) * 0 + 0.0, 0, 0)
                lo.rotation_euler = Vector((-math.cos(a), -math.sin(a), 4.0)).to_track_quat('-Z', 'Y').to_euler()
    # give-way (dashed) lines across each entry, white ring edge dashes
    white = []
    W, Wc = G.W, G.crosses[c_idx]['W']
    for s in (-1, 1):
        y = yc + s * (Wc + 0.5)
        xa, xb = (0.3, W - 0.3) if s < 0 else (-W + 0.3, -0.3)
        x = xa
        while x < xb:
            white.append((x, min(y, y + s * 0.4), x + 0.5, max(y, y + s * 0.4))); x += 1.0
        x = s * (W + 0.5)
        ya, yb = (yc + 0.3, yc + Wc - 0.3) if s > 0 else (yc - Wc + 0.3, yc - 0.3)
        yy = ya
        while yy < yb:
            white.append((min(x, x + s * 0.4), yy, max(x, x + s * 0.4), yy + 0.5)); yy += 1.0
    quads('rb_giveway', white, 0.013, M['white'])


def snow_banks(G=None, edges=None, y0=-200.0, y1=600.0, seed=5, big=1.0):
    """lumpy ploughed snow along the kerbs (edges = x positions; default both kerbs of G), broken at
    the cross streets; big scales the mounds (1.8 = deep ploughed piles)"""
    rnd = random.Random(seed)
    edges = edges if edges is not None else [(-G.W, -1), (G.W, 1)]
    m = mat('snow_bank', (0.9, 0.92, 0.96), 0.7)
    bm = bmesh.new()
    for x, s in edges:
        y = y0
        while y < y1:
            if G is not None and G.in_junction(y, 7.0):
                y += 2.0; continue
            L = rnd.uniform(1.5, 4.0) * (1 + 0.3 * (big - 1)); h = rnd.uniform(0.25, 0.7) * big; w = rnd.uniform(0.6, 1.3) * big
            ret = bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=6, radius=1.0)
            for v in ret['verts']:
                v.co.x = x - s * w * 0.35 + v.co.x * w * 0.6
                v.co.y = y + L / 2 + v.co.y * L / 2
                v.co.z = max(v.co.z, -0.05) * h
            y += L * rnd.uniform(0.6, 1.3)
    o = pk.mesh_obj(bm, 'snow_banks', m, smooth_shade=True)
    return o


def snow_road(G, y0=-200.0, y1=600.0, width=1.8, centre=0.0):
    """patchy packed snow and slush on the carriageway: strips along both kerbs (width m) fading into the
    road, and, with centre > 0, a broken band of that width along the middle between the wheel tracks"""
    m, nt, bsdf = pk.new_mat('snow_road')
    bsdf.inputs['Base Color'].default_value = (0.86, 0.88, 0.92, 1); bsdf.inputs['Roughness'].default_value = 0.55
    tc = nt.nodes.new('ShaderNodeTexCoord')
    nz = nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 0.9; nz.inputs['Detail'].default_value = 6.0
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
    uv = nt.nodes.new('ShaderNodeSeparateXYZ'); nt.links.new(tc.outputs['UV'], uv.inputs[0])
    # fade across the strip: solid at the kerb side (u = 1), gone at the road side (u = 0)
    edge = nt.nodes.new('ShaderNodeMath'); edge.operation = 'POWER'; edge.inputs[1].default_value = 0.7
    nt.links.new(uv.outputs['X'], edge.inputs[0])
    mul = nt.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'
    nt.links.new(edge.outputs[0], mul.inputs[0]); nt.links.new(nz.outputs['Fac'], mul.inputs[1])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.22; ramp.color_ramp.elements[1].position = 0.36
    nt.links.new(mul.outputs[0], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Alpha'])
    bm = bmesh.new(); uvl = bm.loops.layers.uv.new()
    strips = [(G.W - width, G.W - 0.05, 1), (-G.W + 0.05, -G.W + width, -1)]
    if centre > 0:
        strips.append((-centre / 2, centre / 2, 0))
    for xa, xb, side in strips:
        y = y0
        while y < y1:
            yb = min(y + 20.0, y1)
            if not G.in_junction((y + yb) / 2, 4.0):
                vs = [bm.verts.new((xa, y, 0.009)), bm.verts.new((xb, y, 0.009)), bm.verts.new((xb, yb, 0.009)), bm.verts.new((xa, yb, 0.009))]
                f = bm.faces.new(vs)
                us = {1: (0, 1, 1, 0), -1: (1, 0, 0, 1), 0: (0.55, 0.55, 0.55, 0.55)}[side]
                for lp, u in zip(f.loops, us):
                    lp[uvl].uv = (u, 0)
            y = yb
    return pk.mesh_obj(bm, 'snow_road', m)


def lane_street(y0=-80.0, y1=320.0, road_w=8.0, seed=None, hmin=9, hmax=20, bumps=()):
    """a residential lane: grey asphalt with white edge lines, no sidewalks, low blocks straight off the
    road on both sides behind a narrow gutter strip; bumps = y of yellow/black speed humps.
    Returns the half width of the carriageway."""
    if seed is not None:
        random.seed(seed)
    M = materials()
    h = road_w / 2
    quads('ground', [(-600, y0 - 400, 600, y1 + 600)], 0.0, M['asphalt'])
    quads('lane_edges', [(-h + 0.25, y0 - 300, -h + 0.4, y1 + 500), (h - 0.4, y0 - 300, h - 0.25, y1 + 500)], 0.012, M['white'])
    for s in (-1, 1):
        x0, x1 = (h, h + 1.0) if s > 0 else (-h - 1.0, -h)
        slab(f'lane_gutter_{s}', x0, y0 - 300, x1, y1 + 500, M['sidewalk'], z=0.08)
    lots = []
    for s in (-1, 1):
        lots += lots_along(h + 1.0, h + 16, y0 - 120, y1 + 300, s, hmin, hmax, 9, 20, gap=(0.0, 1.2), facades=(0, 1, 2, 3))
        lots += lots_along(h + 30, h + 70, y0 - 120, y1 + 400, s, hmin * 1.4, hmax * 2.2, 18, 36)
    buildings(lots, M)
    yel = mat('bump_yellow', (0.85, 0.62, 0.04), 0.6)
    blk = mat('bump_black', (0.03, 0.03, 0.03), 0.7)
    for yb in bumps:
        for k in range(int(road_w / 0.5)):
            x = -h + 0.25 + 0.5 * k
            box('bump', (0.5, 1.6, 0.07), (x, yb, 0.035), yel if k % 2 == 0 else blk, bevel=0.03)
    return h


# ------------------------------------------------------------------ geometry
def slab(name, x0, y0, x1, y1, m, z=CURB, round_xy=(), r=6.0, steps=6):
    """a sidewalk block: rectangle raised by the curb height; round_xy = corners to fillet [(x, y), ...]"""
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts = []
    for k, (cx, cy) in enumerate(corners):
        if (cx, cy) in round_xy:
            px, py = corners[k - 1]; nx, ny = corners[(k + 1) % 4]
            dx0, dy0 = math.copysign(1, px - cx) if px != cx else 0, math.copysign(1, py - cy) if py != cy else 0
            dx1, dy1 = math.copysign(1, nx - cx) if nx != cx else 0, math.copysign(1, ny - cy) if ny != cy else 0
            ox, oy = cx + (dx0 + dx1) * r, cy + (dy0 + dy1) * r          # fillet centre
            a0 = math.atan2(cy + dy0 * r - oy, cx + dx0 * r - ox)
            a1 = math.atan2(cy + dy1 * r - oy, cx + dx1 * r - ox)
            da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
            for i in range(steps + 1):
                a = a0 + da * i / steps
                pts.append((ox + r * math.cos(a), oy + r * math.sin(a)))
        else:
            pts.append((cx, cy))
    bm = bmesh.new()
    top = bm.faces.new([bm.verts.new((x, y, z)) for x, y in pts])
    if top.normal.z < 0:
        top.normal_flip()
    r_ = bmesh.ops.extrude_face_region(bm, geom=[top])
    bmesh.ops.translate(bm, vec=(0, 0, -z - 0.05), verts=[v for v in r_['geom'] if isinstance(v, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = pk.mesh_obj(bm, name, m)
    return o


def _box_faces(bm, x0, y0, x1, y1, z0, z1, top=1, side=0):
    r = bmesh.ops.create_cube(bm, size=1)
    vs = r['verts']
    bmesh.ops.scale(bm, vec=(x1 - x0, y1 - y0, z1 - z0), verts=vs)
    bmesh.ops.translate(bm, vec=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), verts=vs)
    for f in {f for v in vs for f in v.link_faces}:
        f.material_index = top if f.normal.z > 0.5 else side


def buildings(lots, M, name='bld'):
    """lots: [(x0, y0, x1, y1, height, facade_index)] -> one mesh per facade type, shops on the ground floor"""
    by = {}
    for lot in lots:
        by.setdefault(lot[5], []).append(lot)
    pod_h = 5.4
    bm_p = bmesh.new()
    for fi, group in by.items():
        bm = bmesh.new()
        for x0, y0, x1, y1, h, _ in group:
            _box_faces(bm, x0, y0, x1, y1, CURB + pod_h, CURB + h)
            _box_faces(bm_p, x0, y0, x1, y1, CURB - 0.05, CURB + pod_h, top=1)
        o = pk.mesh_obj(bm, f'{name}_{fi}')
        o.data.materials.append(M['facades'][fi]); o.data.materials.append(M['roof'])
    o = pk.mesh_obj(bm_p, f'{name}_podium')
    o.data.materials.append(M['podium_day']); o.data.materials.append(M['roof'])


def lots_along(x_near, x_far, y0, y1, side, hmin, hmax, wmin=14.0, wmax=32.0, gap=(0.0, 4.0), facades=(0, 1, 2, 3)):
    """building lots filling the strip between x_near and x_far (side: +1 right of the street, -1 left)"""
    out, y = [], y0
    while y < y1 - wmin * 0.6:
        w = min(random.uniform(wmin, wmax), y1 - y)
        d = random.uniform(0.55, 1.0) * (x_far - x_near)
        h = random.uniform(hmin, hmax)
        xa, xb = (x_near, x_near + d) if side > 0 else (-x_near - d, -x_near)
        out.append((xa, y, xb, y + w, h, random.choice(facades)))
        y += w + random.uniform(*gap)
    return out


# ------------------------------------------------------------------ markings
def arrow(kind, x, y, dir=1, s=1.0):
    """painted lane arrow at (x, y) for traffic going dir*Y: kind 'S' straight, 'L' left, 'R' right,
    'SL', 'SR'. Returns convex polygons [(x, y), ...]"""
    polys = []
    def P(pts):
        polys.append([(x + dir * px * s, y + dir * py * s) for px, py in pts])
    P([(-0.15, -2.5), (0.15, -2.5), (0.15, 1.2), (-0.15, 1.2)])
    if 'S' in kind:
        P([(0.15, 1.2), (0.15, 2.0), (-0.15, 2.0), (-0.15, 1.2)])
        P([(-0.5, 2.0), (0.5, 2.0), (0.0, 3.2)])
    for t, sg in (('L', -1), ('R', 1)):
        if t in kind:
            P([(0.15, 0.6), (0.9, 0.6), (0.9, 0.9), (0.15, 0.9)] if sg > 0 else [(-0.9, 0.6), (-0.15, 0.6), (-0.15, 0.9), (-0.9, 0.9)])
            P([(sg * 0.9, 0.3), (sg * 1.7, 0.75), (sg * 0.9, 1.2)] if sg > 0 else [(sg * 0.9, 1.2), (sg * 1.7, 0.75), (sg * 0.9, 0.3)])
    return polys


def polys_mesh(name, polys, z, m):
    bm = bmesh.new()
    for p in polys:
        f = bm.faces.new([bm.verts.new((px, py, z)) for px, py in p])
        if f.normal.z < 0:
            f.normal_flip()
    return pk.mesh_obj(bm, name, m)


def markings(G, M):
    z = 0.012
    W, lw, cen = G.W, G.lane_w, G.center
    white, yellow = [], []
    segs, y = [], G.y0
    for a, b in sorted(G.gaps()):
        segs.append((y, a - 7.5)); y = b + 7.5
    segs.append((y, G.y1))
    for ya, yb in segs:
        # double yellow centre line
        yellow += [(-cen / 2, ya, -cen / 2 + 0.15, yb), (cen / 2 - 0.15, ya, cen / 2, yb)]
        # lane lines: solid for the 30 m before a junction, dashed (3 m on, 5 m off) elsewhere
        for i in range(1, G.lanes):
            for s in (-1, 1):
                x = s * (cen / 2 + i * lw)
                yy = ya
                while yy < yb:
                    near = any(abs(yy - (g[0] - 7.5)) < 30 or abs(yy - (g[1] + 7.5)) < 30 for g in G.gaps())
                    if near:
                        white.append((x - 0.075, yy, x + 0.075, min(yy + 1.0, yb))); yy += 1.0
                    else:
                        white.append((x - 0.075, yy, x + 0.075, min(yy + 3.0, yb))); yy += 8.0
        # curb lines
        for s in (-1, 1):
            x = s * (W - 0.35)
            (yellow if G.edge == 'yellow' else white).append((x - 0.075, ya, x + 0.075, yb))
    # junctions: crosswalks on all legs, stop lines, arrows
    arrows = []
    for c in G.crosses:
        yc, Wc = c['y'], c['W']
        for s in (-1, 1):                          # crosswalks across the main street (bars along Y)
            ya = yc + s * (Wc + 1.5); yb = ya + s * 4.0
            lo, hi = min(ya, yb), max(ya, yb)
            x = -W + 0.5
            while x < W - 0.5:
                white.append((x, lo, x + 0.5, hi)); x += 1.0
            stop = yc + s * (Wc + 1.5 + 4.0 + 2.0)  # stop line 2 m before the crosswalk, approach lanes only
            xs = (0.0, W) if s < 0 else (-W, 0.0)
            white.append((xs[0] + (0.25 if s < 0 else 0), min(stop, stop + s * 0.45), xs[1] - (0 if s < 0 else 0.25), max(stop, stop + s * 0.45)))
            for i in range(1, G.lanes + 1):        # arrows 12 m and 40 m before the stop line
                kind = 'SL' if i == 1 else ('SR' if i == G.lanes else 'S')
                for back in (12, 42):
                    arrows += arrow(kind, G.lane_x(i, -s), stop + s * back, -s)
        for s in (-1, 1):                          # crosswalks across the cross street (bars along X)
            xa = s * (W + 1.5); xb = xa + s * 4.0
            lo, hi = min(xa, xb), max(xa, xb)
            yy = yc - Wc + 0.5
            while yy < yc + Wc - 0.5:
                white.append((lo, yy, hi, yy + 0.5)); yy += 1.0
        # cross street lines
        for s in (-1, 1):
            xa, xb = (W + 7.5, G.X + 400) if s > 0 else (-G.X - 400, -W - 7.5)
            cc = c['center']
            yellow += [(xa, yc - cc / 2, xb, yc - cc / 2 + 0.15), (xa, yc + cc / 2 - 0.15, xb, yc + cc / 2)]
            for i in range(1, c['lanes']):
                for sy in (-1, 1):
                    yl = yc + sy * (c['center'] / 2 + i * c['lane_w'])
                    xx = xa
                    while xx < xb:
                        white.append((xx, yl - 0.075, min(xx + 3, xb), yl + 0.075)); xx += 8
            stopx = s * (W + 1.5 + 4.0 + 2.0)
            ys = (yc, yc + Wc) if s > 0 else (yc - Wc, yc)
            white.append((min(stopx, stopx + s * 0.45), ys[0], max(stopx, stopx + s * 0.45), ys[1]))
    quads('mark_white', white, z, M['white'])
    quads('mark_yellow', yellow, z, M['yellow'])
    if arrows:
        polys_mesh('mark_arrows', arrows, z, M['white'])


# ------------------------------------------------------------------ signals
SIG_STATES = {'G': ('green',), 'Y': ('amber',), 'R': ('red',), 'L': ('red', 'left'), 'GL': ('green', 'left'), 'OFF': ()}
SIG_COLORS = {'red': (1.0, 0.06, 0.03), 'amber': (1.0, 0.55, 0.05), 'left': (0.1, 1.0, 0.45), 'green': (0.1, 1.0, 0.45)}


def signal_mats(group):
    out = {}
    for k, c in SIG_COLORS.items():
        n = f'sig_{group}_{k}'
        out[k] = bpy.data.materials.get(n) or mat(n, (c[0] * 0.08, c[1] * 0.08, c[2] * 0.08), 0.15, emit=c, strength=0.0)
    return out


def signal_program(group, phases):
    """phases [(t, state)] with states G Y R L GL OFF; lamps switch within two frames"""
    ms = signal_mats(group)
    fps = S['fps']
    for k, m in ms.items():
        sock = m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength']
        prev = None
        for t, st in phases:
            v = 18.0 if k in SIG_STATES[st] else 0.0
            f = max(1, int(t * fps))
            if prev is not None and prev != v:
                sock.default_value = prev; sock.keyframe_insert('default_value', frame=max(1, f - 1))
            sock.default_value = v; sock.keyframe_insert('default_value', frame=f)
            prev = v


def signal_head(group, loc, rot_z, M):
    """Korean horizontal 4-lamp head (red, amber, left arrow, green) facing -Y before rot_z"""
    ms = signal_mats(group)
    root = bpy.data.objects.new('signal', None); link(root)
    root.location = loc; root.rotation_euler.z = rot_z
    box('sig_box', (1.45, 0.28, 0.42), (0, 0, 0), M['dark'], parent=root, bevel=0.03)
    for k, x in zip(('red', 'amber', 'left', 'green'), (-0.51, -0.17, 0.17, 0.51)):
        bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.13, depth=0.03, location=(x, -0.15, 0), rotation=(math.pi / 2, 0, 0))
        l = bpy.context.object; l.name = 'lamp_' + k; l.data.materials.append(ms[k]); l.parent = root
        box('visor', (0.3, 0.16, 0.03), (x, -0.22, 0.15), M['dark'], parent=root)
    return root


def signal_mast(group, base, arm_dir, arm_len, facing, M, heads=1):
    """pole at base (x, y) with an arm along arm_dir (unit (dx, dy)) carrying heads facing `facing` (rot_z)"""
    bx, by = base
    boxes('sig_pole', [((0.24, 0.24, 7.0), (bx, by, 3.5))], M['steel'])
    dx, dy = arm_dir
    boxes('sig_arm', [((abs(dx) * arm_len + 0.14, abs(dy) * arm_len + 0.14, 0.16), (bx + dx * arm_len / 2, by + dy * arm_len / 2, 6.6))], M['steel'])
    for k in range(heads):
        u = arm_len * (0.55 + 0.4 * k / max(1, heads - 1)) if heads > 1 else arm_len * 0.75
        signal_head(group, (bx + dx * u, by + dy * u, 6.25), facing, M)


def ped_signal(group, loc, rot_z, M):
    """pedestrian signal box: red standing / green walking panels"""
    ms = signal_mats(group)
    x, y = loc
    boxes('ped_pole', [((0.12, 0.12, 3.2), (x, y, 1.6))], M['steel'])
    root = bpy.data.objects.new('ped_signal', None); link(root)
    root.location = (x, y, 2.6); root.rotation_euler.z = rot_z
    box('ped_box', (0.36, 0.22, 0.8), (0, 0, 0), M['dark'], parent=root)
    box('ped_red', (0.26, 0.02, 0.3), (0, -0.12, 0.18), ms['red'], parent=root)
    box('ped_green', (0.26, 0.02, 0.3), (0, -0.12, -0.18), ms['green'], parent=root)


def junction_furniture(G, M):
    """signals for each approach, pedestrian signals, bollards at the crosswalk corners"""
    W = G.W
    bollard = mat('bollard', (0.06, 0.06, 0.07), 0.5)
    posts = []
    for c in G.crosses:
        yc, Wc = c['y'], c['W']
        # main street: our approach (+Y) has its pole on the far right corner, the arm reaching over our lanes
        signal_mast('NS', (W + 1.0, yc + Wc + 1.0), (-1, 0), W - 0.6, 0.0, M, heads=2)
        signal_mast('NS', (-W - 1.0, yc - Wc - 1.0), (1, 0), W - 0.6, math.pi, M, heads=2)
        signal_mast('EW', (-W - 1.0, yc + Wc + 1.0), (0, -1), Wc - 0.6, math.pi / 2, M, heads=1)   # for -X traffic
        signal_mast('EW', (W + 1.0, yc - Wc - 1.0), (0, 1), Wc - 0.6, -math.pi / 2, M, heads=1)   # for +X traffic
        for sx in (-1, 1):
            for sy in (-1, 1):
                # pedestrian signals across the main street (they follow the cross street's phase)
                ped_signal('PNS', (sx * (W + 0.8), yc + sy * (Wc + 3.5)), (-math.pi / 2 if sx > 0 else math.pi / 2), M)
                for k in range(4):
                    posts.append(((0.16, 0.16, 0.9), (sx * (W + 0.45), yc + sy * (Wc + 1.5 + 1.0 * k + 0.5), CURB + 0.45)))
    if posts:
        boxes('bollards', posts, bollard)
    # yellow tactile paving where each crosswalk meets the curb
    tiles = []
    for c in G.crosses:
        yc, Wc = c['y'], c['W']
        for sx in (-1, 1):
            for sy in (-1, 1):
                y0 = yc + sy * (Wc + 1.5); y1 = y0 + sy * 4.0
                x0 = sx * (W + 0.25); x1 = sx * (W + 0.85)
                tiles.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
                xa = sx * (W + 1.5); xb = xa + sx * 4.0
                ya = yc + sy * (Wc + 0.25); yb = yc + sy * (Wc + 0.85)
                tiles.append((min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
    quads('tactile', tiles, CURB + 0.004, M['tactile'])


# ------------------------------------------------------------------ trees, lights
def street_trees(G, spacing=9.0, side_x=None):
    src = pk.tree_sources([('island_tree_01', 'island_tree_01_LOD1'), ('island_tree_02', 'island_tree_02_LOD1'), ('island_tree_02', 'island_tree_02_LOD1')])
    coll = collection('street_trees')
    pits = []
    x0 = side_x or (G.W + 1.3)
    for s in (-1, 1):
        y = G.y0 + random.uniform(0, spacing)
        while y < G.y1:
            if not G.in_junction(y, 14.0):
                t = random.choice(src)
                o = bpy.data.objects.new(t.name + '_st', t.data); coll.objects.link(o)
                h = max(t.dimensions.z, 0.1)
                k = random.uniform(5.8, 7.2) / h
                o.scale = (k, k, k); o.location = (s * x0, y, CURB - 0.05); o.rotation_euler.z = random.uniform(0, 6.28)
                pits.append((s * x0 - 0.6, y - 0.6, s * x0 + 0.6, y + 0.6))
            y += spacing * random.uniform(0.85, 1.15)
    quads('tree_pits', pits, CURB + 0.005, materials()['soil'])


def street_lights(G, spacing=32.0, M=None, night=False):
    M = M or materials()
    head = mat('streetlamp', (0.9, 0.9, 0.85), 0.3, emit=(1.0, 0.82, 0.6), strength=25.0 if night else 0.0)
    poles, arms, heads = [], [], []
    for s in (-1, 1):
        y = G.y0 + (0 if s > 0 else spacing / 2)
        while y < G.y1:
            if not G.in_junction(y, 6.0):
                x = s * (G.W + 0.6)
                poles.append(((0.2, 0.2, 9.0), (x, y, 4.5)))
                arms.append(((2.2, 0.12, 0.12), (x - s * 1.1, y, 8.9)))
                heads.append(((0.7, 0.3, 0.12), (x - s * 2.1, y, 8.8)))
            y += spacing
    boxes('lamp_poles', poles, M['steel']); boxes('lamp_arms', arms, M['steel']); boxes('lamp_heads', heads, head)
    if night:
        for _, (x, y, z) in heads:
            ld = bpy.data.lights.new('streetlamp', 'SPOT')
            ld.energy = 1800.0; ld.spot_size = math.radians(120); ld.spot_blend = 0.7; ld.color = (1.0, 0.8, 0.55)
            ld.shadow_soft_size = 0.3
            o = bpy.data.objects.new('streetlamp', ld); link(o); o.location = (x, y, z - 0.15)


def skyline(G, count=70):
    mats = [pk.window_mat('tower_a', (0.62, 0.6, 0.56)), pk.window_mat('tower_b', (0.78, 0.76, 0.72), (0.08, 0.1, 0.13)),
            pk.window_mat('tower_c', (0.5, 0.52, 0.55), (0.1, 0.13, 0.16), 3.4, 1.8)]
    groups = [[] for _ in mats]
    for _ in range(count):
        side = random.choice((-1, 1))
        x = side * random.uniform(G.X + 30, G.X + 400)
        y = random.uniform(G.y0, G.y1 + 600)
        w, d, h = random.uniform(20, 45), random.uniform(18, 35), random.uniform(30, 120)
        groups[random.randrange(len(mats))].append(((w, d, h), (x, y, h / 2)))
    for _ in range(18):                            # towers closing the far end of the street
        x = random.uniform(-160, 160); y = G.y1 + random.uniform(150, 600)
        w, d, h = random.uniform(25, 50), random.uniform(20, 40), random.uniform(40, 140)
        if abs(x) > G.W + 20 or y > G.y1 + 350:
            groups[random.randrange(len(mats))].append(((w, d, h), (x, y, h / 2)))
    for g, m in zip(groups, mats):
        if g:
            boxes('skyline', g, m)


def bus_stop(G, y, side=1, M=None):
    M = M or materials()
    x = side * (G.W + 2.6)
    glass = bpy.data.materials.get('v_glass') or mat('shelter_glass', (0.6, 0.7, 0.75), 0.05, alpha=0.3)
    box('shelter_roof', (2.2, 8.0, 0.15), (x, y, CURB + 2.7), M['steel'])
    box('shelter_back', (0.05, 8.0, 2.2), (x + side * 1.0, y, CURB + 1.4), glass)
    for dy in (-3.9, 3.9):
        box('shelter_post', (0.1, 0.1, 2.7), (x + side * 1.0, y + dy, CURB + 1.35), M['steel'])
    ad = img_mat('bus_ad', 'ad_bus_shelter.png', 1.2, 1.8, 'YZ', 0.3, emit=0.3, v0=0.0, z0=CURB + 0.5)
    m, nt, b = ad, ad.node_tree, ad.node_tree.nodes['Principled BSDF']
    box('shelter_ad', (0.08, 1.2, 1.8), (x + side * 1.0, y + 4.7, CURB + 1.4), ad)
    box('shelter_bench', (0.45, 3.0, 0.08), (x + side * 0.7, y, CURB + 0.45), M['steel'])


def footbridge(G, y, M=None, color=(0.08, 0.22, 0.62), clear=5.2, width=3.0):
    """a steel pedestrian overbridge across the main street at y: blue girder deck on four columns,
    glass-panel parapets, a straight stair down along each sidewalk (going +y)"""
    M = M or materials()
    blue = mat('footbridge_blue', color, 0.35, metal=0.6)
    glass = bpy.data.materials.get('shelter_glass') or mat('shelter_glass', (0.6, 0.7, 0.75), 0.05, alpha=0.3)
    span = G.W + 3.6
    deck_z = clear + 0.6
    box('fb_girder', (2 * span, width, 1.2), (0, y, clear + 0.6), blue)
    box('fb_walk', (2 * span, width - 0.3, 0.05), (0, y, clear + 1.22), M['curb'])
    for sy in (-1, 1):
        box('fb_parapet', (2 * span, 0.04, 1.15), (0, y + sy * (width / 2 - 0.05), deck_z + 1.2), glass)
        box('fb_rail', (2 * span, 0.08, 0.08), (0, y + sy * (width / 2 - 0.05), deck_z + 1.8), blue)
    cols, steps = [], []
    for sx in (-1, 1):
        xc = sx * (G.W + 2.6)
        for dy in (-1.0, 1.0):
            cols.append(((0.45, 0.45, clear), (xc, y + dy, CURB + clear / 2)))
        # stair: from the deck end down along the sidewalk, 0.18 m risers, 0.3 m treads
        n = int((deck_z + 0.6 - CURB) / 0.18)
        for k in range(n):
            z = deck_z + 0.6 - (k + 1) * 0.18
            steps.append(((1.8, 0.3, 0.18), (xc, y + width / 2 + 0.15 + k * 0.3, z + 0.09)))
        L = n * 0.3
        box('fb_stair_stringer', (0.08, math.hypot(L, deck_z - CURB), 0.5), (xc - 0.92, y + width / 2 + L / 2, (deck_z + CURB) / 2 + 0.2), blue).rotation_euler.x = -math.atan2(deck_z - CURB, L)
        box('fb_stair_stringer', (0.08, math.hypot(L, deck_z - CURB), 0.5), (xc + 0.92, y + width / 2 + L / 2, (deck_z + CURB) / 2 + 0.2), blue).rotation_euler.x = -math.atan2(deck_z - CURB, L)
    boxes('fb_columns', cols, blue)
    boxes('fb_steps', steps, M['curb'])


def alley(y0=-80.0, y1=320.0, road_w=7.0, seed=None, hmin=9, hmax=22):
    """a narrow back street with no markings and a red (coloured) surface: buildings straight off the
    road on the left (-x), on the right a low wall with stone posts and iron railings, trees behind it.
    Returns the half width of the carriageway."""
    if seed is not None:
        random.seed(seed)
    M = materials()
    h = road_w / 2
    quads('ground', [(-600, y0 - 400, 600, y1 + 600)], -0.01, M['asphalt'])
    quads('alley_red', [(-h, y0 - 300, h, y1 + 500)], 0.004, M['bus'])
    slab('alley_gutter_l', -h - 1.1, y0 - 300, -h, y1 + 500, M['sidewalk'], z=0.06)
    lots = lots_along(h + 1.1, h + 22, y0 - 120, y1 + 300, -1, hmin, hmax, 12, 26, gap=(0.0, 0.6), facades=(0, 1, 2))
    # right: kerb wall, posts and railings, a planted strip, then buildings set back
    xr = h + 0.35
    box('alley_wall', (0.5, y1 - y0 + 800, 0.42), (xr, (y0 + y1) / 2 + 100, 0.21), M['curb'])
    posts, bars, rails = [], [], []
    y = y0 - 300
    while y < y1 + 500:
        posts.append(((0.42, 0.42, 1.35), (xr, y, 0.42 + 0.67)))
        posts.append(((0.5, 0.5, 0.08), (xr, y, 0.42 + 1.38)))
        for k in range(1, 23):
            bars.append(((0.025, 0.025, 1.0), (xr, y + 0.21 + k * 0.122, 0.42 + 0.55)))
        for z in (0.5, 1.45):
            rails.append(((0.05, 2.6, 0.05), (xr, y + 1.5, z)))
        y += 3.0
    boxes('alley_posts', posts, mat('stone_post', (0.62, 0.6, 0.56), 0.75))
    iron = mat('railing_iron', (0.06, 0.07, 0.08), 0.45, metal=0.7)
    boxes('alley_bars', bars, iron)
    boxes('alley_rails', rails, iron)
    slab('alley_planting', h + 0.6, y0 - 300, h + 7.0, y1 + 500, M['soil'], z=0.4)
    src = pk.tree_sources([('island_tree_01', 'island_tree_01_LOD1'), ('island_tree_02', 'island_tree_02_LOD1')])
    coll = collection('alley_trees')
    y = y0 - 100 + random.uniform(0, 4)
    while y < y1 + 300:
        t = random.choice(src)
        o = bpy.data.objects.new(t.name + '_al', t.data); coll.objects.link(o)
        k = random.uniform(7.0, 9.0) / max(t.dimensions.z, 0.1)
        o.scale = (k, k, k); o.location = (h + random.uniform(2.6, 4.2), y, 0.38); o.rotation_euler.z = random.uniform(0, 6.28)
        y += random.uniform(6.5, 8.5)
    lots += lots_along(h + 9.0, h + 40, y0 - 120, y1 + 300, 1, hmin, hmax * 1.3, 16, 34, gap=(2.0, 8.0), facades=(0, 1, 3))
    lots += lots_along(h + 60, h + 110, y0 - 120, y1 + 400, -1, hmin * 1.5, hmax * 2, 25, 45)
    buildings(lots, M)
    return h


# ------------------------------------------------------------------ the whole street
def build(G, night=False, trees=True, lights=True, signals=True, sky=True, hmin=12, hmax=60, seed=None, blocks=True):
    if seed is not None:
        random.seed(seed)
    M = materials(night)
    W, sw, X = G.W, G.sw, G.X
    far = X + 500
    quads('asphalt', [(-far, G.y0 - 400, far, G.y1 + 700)], 0.0, M['asphalt'])
    if G.bus == 'curb':
        quads('bus_lane', [(W - G.lane_w, G.y0, W - 0.3, G.y1), (-W + 0.3, G.y0, -W + G.lane_w, G.y1)], 0.006, M['bus'])
    # sidewalk blocks between the streets, rounded at the junction corners
    edges = [G.y0 - 400] + [v for g in sorted(G.gaps()) for v in g] + [G.y1 + 700]
    lots = []
    for k in range(0, len(edges), 2):
        ya, yb = edges[k], edges[k + 1]
        for s in (-1, 1):
            x0, x1 = (W, far) if s > 0 else (-far, -W)
            rnd = []
            if k > 0:
                rnd.append((W if s > 0 else -W, ya))
            if k + 2 < len(edges):
                rnd.append((W if s > 0 else -W, yb))
            slab('block', x0, ya, x1, yb, M['sidewalk'], round_xy=rnd)
            la = max(ya + (sw if k > 0 else 0), G.y0 - 100); lb = min(yb - (sw if k + 2 < len(edges) else 0), G.y1 + 500)
            if lb - la > 12 and blocks:
                lots += lots_along(W + sw, X, la, lb, s, hmin, hmax)
                lots += lots_along(X + 8, X + 50, la, lb, s, hmin * 1.4, hmax * 1.6, 25, 45)
            # buildings along the cross streets' frontage beyond the first row
    for c in (G.crosses if blocks else ()):
        for s in (-1, 1):
            for sy in (-1, 1):
                ya = c['y'] + sy * (c['W'] + sw)
                yb = ya + sy * 40
                lo, hi = min(ya, yb), max(ya, yb)
                x0 = X + 55
                lots += [(x if s > 0 else -x - 25, lo, (x + 25) if s > 0 else -x, hi, random.uniform(hmin, hmax), random.randrange(4))
                         for x in (x0, x0 + 30, x0 + 60)]
    buildings(lots, M)
    markings(G, M)
    if signals and G.crosses:
        junction_furniture(G, M)
    if trees:
        street_trees(G)
    if lights:
        street_lights(G, M=M, night=night)
    if sky:
        skyline(G)
    return M
