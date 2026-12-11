# Korean expressway: two carriageways split by a concrete median barrier, yellow line on the median
# side, white dashed lane lines, shoulders, guard rails, hills or mountains with woods, optional
# city skyline, overpasses, sound barriers, median lamps and sign gantries.
import bpy, math, os, random
import pk
from pk import box, boxes, quads, extrude_profile, heightfield, mat, pbr, smooth

class Layout:
    def __init__(self, lanes, lane_w, median, inner, shoulder):
        self.lanes, self.lane_w = lanes, lane_w
        self.m = median / 2                       # half median (barrier stands on x = 0)
        self.inner = inner                        # median-side shoulder
        self.edge_line = self.m + inner + lanes * lane_w
        self.edge = self.edge_line + shoulder     # paved edge
    def lane_x(self, i, dir=1):
        """centre of lane i (1 = next to the median) of the carriageway going +Y (dir 1) or -Y (dir -1)"""
        return dir * (self.m + self.inner + (i - 0.5) * self.lane_w)

def spaced(a, b, steps):
    """coordinates from a to b with spacing that grows away from 0: steps = [(limit, step), ...]"""
    out = set()
    for lo, hi in ((a, min(b, 0)), (max(a, 0), b)):
        if hi <= lo:
            continue
        x = lo
        while x <= hi + 1e-6:
            out.add(round(x, 2))
            st = next(s for lim, s in steps if abs(x) <= lim)
            x += st
        out.add(round(hi, 2))
    return sorted(out)

def build(lanes=3, lane_w=3.6, median=1.4, inner=0.9, shoulder=3.0, road=(-400.0, 2600.0),
          relief='hills', amp=35.0, view=(-150.0, 900.0), trees=1600, skyline=False,
          guardrail=True, seed=3, forest=(0.035, 0.07, 0.025), barrier=True, delineators=False,
          side_roads=(), aux=(), flat=()):
    """side_roads: [(y, angle_deg, width, side)] roads joining from the side; angle 0 = square to us,
    positive = slanting forward. aux: [(y0, y1)] an extra lane on our right (on/off-ramp lanes).
    flat: [(x0, x1, y0, y1)] ground kept level (plazas)"""
    random.seed(seed)
    L = Layout(lanes, lane_w, median, inner, shoulder)
    y0, y1 = road
    asphalt = pbr('asphalt', 'clean_asphalt', 7.0, 'XY', tint=(0.62, 0.62, 0.64))
    white = mat('paint_white', (0.78, 0.78, 0.76), 0.5)
    yellow = mat('paint_yellow', (0.78, 0.55, 0.05), 0.5)
    concrete = pbr('concrete', 'concrete_wall_003', 3.0, 'YZ', tint=(0.85, 0.85, 0.83))
    gravel = pbr('gravel', 'gravel_ground_01', 3.0, 'XY', tint=(0.8, 0.8, 0.78))
    steel = mat('rail_steel', (0.62, 0.64, 0.66), 0.35, metal=0.85)

    # road surface (both carriageways) and gravel verges
    box('road', (2 * L.edge, y1 - y0, 0.1), (0, (y0 + y1) / 2, -0.03), asphalt)
    for s in (-1, 1):
        box('verge', (2.0, y1 - y0, 0.1), (s * (L.edge + 1.0), (y0 + y1) / 2, -0.06), gravel)
    # markings
    lw = 0.18
    solid_y, dashes_w, dashes_y = [], [], []
    for s in (-1, 1):
        xl = s * (L.m + L.inner - 0.12) if barrier else s * 0.17
        solid_y.append((xl - lw / 2, y0, xl + lw / 2, y1))
        xe = s * (L.edge_line + 0.12)
        cuts = sorted(aux) if s > 0 else []
        ya = y0
        for a0, a1 in cuts:
            dashes_w.append((xe - lw / 2, ya, xe + lw / 2, a0)); ya = a1
        dashes_w.append((xe - lw / 2, ya, xe + lw / 2, y1))
        for k in range(1, lanes):
            xk = s * (L.m + L.inner + k * lane_w)
            y = y0 + random.uniform(0, 20)
            while y < y1:
                dashes_y.append((xk - lw / 2, y, xk + lw / 2, y + 8.0))
                y += 20.0
    for a0, a1 in aux:
        box('aux_lane', (lane_w, a1 - a0, 0.1), (L.edge + lane_w / 2, (a0 + a1) / 2, -0.03), asphalt)
        xe = L.edge_line + 0.12
        y = a0
        while y < a1 - 3:
            dashes_y.append((xe - 0.15, y, xe + 0.15, y + 3.0)); y += 6.0
        xo = L.edge_line + lane_w + 0.12
        dashes_w.append((xo - lw / 2, a0, xo + lw / 2, a1))
    quads('line_yellow', solid_y, 0.025, yellow)
    quads('line_edge', dashes_w, 0.025, white)
    quads('line_lanes', dashes_y, 0.025, white)
    # median barrier (jersey profile)
    prof = [(-0.3, 0.0), (0.3, 0.0), (0.3, 0.08), (0.12, 0.3), (0.1, 1.0), (-0.1, 1.0), (-0.12, 0.3), (-0.3, 0.08)]
    if barrier:
        extrude_profile('median_barrier', prof, y0, y1, concrete)
    if delineators:  # yellow and black striped posts along the edges
        dm = stripe_mat()
        boxes('delineators', [((0.12, 0.12, 1.0), (s * (L.edge + 0.4), y, 0.5)) for s in (-1, 1) for y in frange(y0, y1, 12.0)], dm)
    # guard rails on the outer edges
    if guardrail:
        rprof = [(-0.02, 0.5), (0.02, 0.5), (0.04, 0.62), (0.02, 0.74), (0.04, 0.84), (-0.02, 0.84)]
        gaps = [(a0, a1, lane_w) for a0, a1 in aux] + [(sy - 30, sy + 30 + 60 * max(0, math.sin(math.radians(ang))), None) for sy, ang, wd, sd in side_roads if sd > 0]
        for s in (-1, 1):
            spans, ya = [], y0
            for g0, g1, shift in (sorted(gaps) if s > 0 else []):
                spans.append((ya, g0, 0.0))
                if shift:
                    spans.append((g0, g1, shift))
                ya = g1
            spans.append((ya, y1, 0.0))
            for a, b, shift in spans:
                if b - a < 2:
                    continue
                xr = s * (L.edge + 0.55 + shift)
                extrude_profile('guardrail', rprof, a, b, steel, x_off=xr, mirror=s < 0)
                boxes('rail_posts', [((0.1, 0.1, 0.9), (xr + s * 0.12, y, 0.4)) for y in frange(a, b, 4.0)], steel)

    # terrain
    vy0, vy1 = view
    def noise(x, y):
        return (0.5 * math.sin(x / 53 + 1.7) * math.cos(y / 71) + 0.3 * math.sin(y / 37 + x / 29 + 0.4)
                + 0.2 * math.cos(x / 17 - y / 23) + 0.25 * math.sin(x / 140 - y / 190 + 2.0))
    start = L.edge + 3.0
    corridors = []
    for (ys_, ang, wd, sd) in side_roads:
        a = math.radians(ang)
        corridors.append((sd * L.edge, ys_, sd * math.cos(a), math.sin(a), wd))
    def in_corridor(x, y):
        for cx, cy, dx, dy, wd in corridors:
            px, py = x - cx, y - cy
            along = px * dx + py * dy
            across = abs(-px * dy + py * dx)
            if along > -2 and across < wd / 2 + 2.5 + max(0.0, along) * 0.12:
                return True
        return False
    def open_factor(x, y):
        """terrain kept low around a junction so the side road can be seen"""
        f = 1.0
        for cx, cy, dx, dy, wd in corridors:
            dist = math.hypot(x - cx, y - cy)
            f = min(f, smooth((dist - 25) / 70))
        return f
    def ground(x, y):
        z = ground0(x, y)
        return z if z is None or z <= -0.08 else -0.08 + (z + 0.08) * open_factor(x, y)
    flats = list(flat) + [(start - 3.5, L.edge + lane_w + 5.0, a0 - 5, a1 + 40) for a0, a1 in aux]
    def in_flat(x, y):
        return any(fx0 <= x <= fx1 and fy0 <= y <= fy1 for fx0, fx1, fy0, fy1 in flats)
    def ground0(x, y):
        e = abs(x) - start
        if e < 0 or in_corridor(x, y) or in_flat(x, y):
            return -0.08
        n = 0.5 + 0.5 * noise(x, y)
        if relief == 'flat':
            return -0.08 + 0.02 * e
        if relief == 'mountains':
            near = amp * smooth(e / 45) * (0.35 + 0.9 * n)
            far = 3.2 * amp * smooth((e - 120) / 600) * (0.5 + 0.8 * (0.5 + 0.5 * math.sin(y / 260 + x / 310)))
            return -0.08 + near + far
        near = amp * smooth(e / 70) * (0.3 + 0.9 * n)
        far = 1.8 * amp * smooth((e - 200) / 700) * (0.5 + 0.5 * math.sin(y / 300 + x / 410 + 1))
        return -0.08 + near + far
    xs = [x for x in spaced(-1800, 1800, [(40, 2.0), (120, 4.0), (400, 12.0), (1e9, 40.0)]) if abs(x) >= start - 0.01]
    xs = sorted(set(xs + [-start, start]))
    def fill_hole(x, y):
        return ground(x, y)
    ys = sorted(set([round(y, 1) for y in frange(y0 - 300, vy0 - 50, 25)] + [round(y, 1) for y in frange(vy0 - 50, vy1 + 200, 4)]
                    + [round(y, 1) for y in frange(vy1 + 200, y1 + 1500, 30)]))
    terr = pk.terrain_mat(forest=forest)
    for s in (-1, 1):
        heightfield('terrain', [x for x in xs if s * x >= start - 0.01], ys, fill_hole, terr)
    # trees: dense near the road inside the filmed stretch, sparser further out
    srcs = pk.tree_sources([('island_tree_01', 'island_tree_01_LOD1'), ('island_tree_02', 'island_tree_02_LOD1'),
                            ('tree_small_02', 'tree_small_02_LOD1'),
                            ('fir_tree_01', ['fir_tree_01_a_LOD1', 'fir_tree_01_b_LOD1', 'fir_tree_01_c_LOD1'])])
    pines = [o for o in srcs if 'pine' in o.name or 'fir' in o.name]
    broad = [o for o in srcs if not ('pine' in o.name or 'fir' in o.name)]
    if not pines:
        pines = broad
    vc = pk.collection('trees')
    near_band = lambda: (random.choice((-1, 1)) * random.uniform(start + 2, start + 45), random.uniform(vy0, vy1 + 150))
    far_band = lambda: (random.choice((-1, 1)) * random.uniform(start + 70, start + 220), random.uniform(vy0, vy1 + 500))
    av = lambda x, y: in_corridor(x, y) or in_flat(x, y) or any(abs(y - c[1]) < 12 and abs(x - c[0]) < 14 for c in corridors)
    n1 = pk.scatter(broad, int(trees * 0.3), near_band, ground, vc, scale=(1.2, 2.0), avoid=av)
    n2 = pk.scatter(pines, int(trees * 0.4), near_band, ground, vc, scale=(0.7, 1.15), avoid=av)
    n3 = pk.scatter(broad + pines, int(trees * 0.3), far_band, ground, vc, scale=(1.3, 2.2), avoid=av)
    for cx, cy, dx, dy, wd in corridors:
        ln = 400.0
        ang = math.atan2(dy, dx)
        o = box('side_road', (ln, wd, 0.1), (cx + dx * (ln / 2 - 1), cy + dy * (ln / 2 - 1), -0.035), asphalt)
        o.rotation_euler.z = ang
        cl = box('side_road_line', (ln - 4, 0.15, 0.01), (cx + dx * (ln / 2 + 1), cy + dy * (ln / 2 + 1), 0.022), yellow)
        cl.rotation_euler.z = ang
        stop = box('stop_line', (0.4, wd / 2 - 0.3, 0.01), (cx + dx * 4.0 + dy * wd / 4, cy + dy * 4.0 - dx * wd / 4, 0.024), white)
        stop.rotation_euler.z = ang
    print('trees', n1, n2, n3)
    if skyline:
        city(L, vy0, vy1)
    L.ground = ground
    L.road = road
    return L

def stripe_mat():
    m, nt, b = pk.new_mat('delineator')
    geo = nt.nodes.new('ShaderNodeNewGeometry'); sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geo.outputs['Position'], sep.inputs[0])
    wave = nt.nodes.new('ShaderNodeMath'); wave.operation = 'PINGPONG'; wave.inputs[1].default_value = 0.2
    nt.links.new(sep.outputs[2], wave.inputs[0])
    gt = nt.nodes.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = 0.1
    nt.links.new(wave.outputs[0], gt.inputs[0])
    mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'
    nt.links.new(gt.outputs[0], mx.inputs[0]); mx.inputs[6].default_value = (0.02, 0.02, 0.02, 1); mx.inputs[7].default_value = (0.85, 0.6, 0.02, 1)
    nt.links.new(mx.outputs[2], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = 0.4
    return m

def frange(a, b, step):
    out, x = [], a
    while x <= b:
        out.append(x); x += step
    return out

def city(L, vy0, vy1, count=110):
    """distant high-rise blocks (Seoul's edge) beyond the hills"""
    mats = [pk.window_mat('tower_a', (0.62, 0.6, 0.56)), pk.window_mat('tower_b', (0.78, 0.76, 0.72), (0.08, 0.1, 0.13)),
            pk.window_mat('tower_c', (0.5, 0.52, 0.55), (0.1, 0.13, 0.16), 3.4, 1.8), pk.window_mat('tower_d', (0.85, 0.83, 0.78))]
    groups = [[] for _ in mats]
    for _ in range(count):
        side = random.choice((-1, 1))
        x = side * random.uniform(180, 700)
        y = random.uniform(vy0 + 250, vy1 + 1600)
        w, d = random.uniform(18, 40), random.uniform(14, 30)
        h = random.uniform(35, 130)
        groups[random.randrange(len(mats))].append(((w, d, h), (x, y, h / 2 - 2)))
    for g, m in zip(groups, mats):
        if g:
            boxes('towers', g, m)

def overpass(L, y, width=14.0, z=6.8, reach=70.0):
    concrete = bpy.data.materials.get('concrete') or mat('concrete', (0.6, 0.6, 0.58), 0.8)
    x = L.edge + reach
    box('overpass_deck', (2 * x, width, 1.4), (0, y, z + 0.7), concrete)
    for s in (-1, 1):
        box('overpass_parapet', (2 * x, 0.35, 1.1), (0, y + s * (width / 2 - 0.18), z + 1.95), concrete)
    for px in (0.0, -(L.edge + 1.6), L.edge + 1.6):
        box('overpass_pier', (1.4, width * 0.7, z), (px, y, z / 2), concrete)
    box('overpass_cap', (2 * L.edge + 6, width * 0.75, 0.8), (0, y, z - 0.2), concrete)

def sound_barrier(L, y0, y1, side=1, height=4.5, color=(0.12, 0.3, 0.22)):
    panel = mat('barrier_panel', color, 0.5, metal=0.3)
    concrete = bpy.data.materials.get('concrete') or mat('concrete', (0.6, 0.6, 0.58), 0.8)
    steel = mat('barrier_post', (0.35, 0.37, 0.38), 0.4, metal=0.8)
    x = side * (L.edge + 1.3)
    box('sb_base', (0.35, y1 - y0, 1.0), (x, (y0 + y1) / 2, 0.4), concrete)
    box('sb_panels', (0.12, y1 - y0, height - 0.9), (x, (y0 + y1) / 2, 0.9 + (height - 0.9) / 2), panel)
    boxes('sb_posts', [((0.22, 0.2, height + 0.2), (x - side * 0.12, y, (height + 0.2) / 2)) for y in frange(y0, y1, 2.0)], steel)
    boxes('sb_rails', [((0.05, y1 - y0, 0.06), (x - side * 0.07, (y0 + y1) / 2, z)) for z in frange(1.4, height - 0.2, 0.75)], steel)

def median_lamps(L, y0, y1, spacing=45.0, height=10.0):
    steel = mat('lamp_steel', (0.55, 0.57, 0.6), 0.35, metal=0.8)
    head = mat('lamp_head', (0.25, 0.26, 0.28), 0.4, metal=0.5)
    poles, arms, heads = [], [], []
    for y in frange(y0, y1, spacing):
        poles.append(((0.22, 0.22, height), (0, y, height / 2 + 1.0)))
        for s in (-1, 1):
            arms.append(((2.6, 0.12, 0.12), (s * 1.3, y, height + 0.9)))
            heads.append(((0.9, 0.35, 0.16), (s * 2.6, y, height + 0.8)))
    boxes('lamp_poles', poles + arms, steel)
    boxes('lamp_heads', heads, head)

def gantry(L, y, boards, image_mat=None):
    """sign gantry across our carriageway; boards = [(x_centre, width, height, material or None)]"""
    steel = mat('gantry_steel', (0.6, 0.62, 0.64), 0.35, metal=0.85)
    green = mat('sign_green', (0.02, 0.22, 0.1), 0.45)
    top = 8.2
    for x in (0.9, L.edge + 1.2):
        box('gantry_post', (0.5, 0.5, top), (x, y, top / 2), steel)
    xm = (0.9 + L.edge + 1.2) / 2
    box('gantry_truss', (L.edge + 0.6, 0.6, 0.9), (xm, y, top - 0.3), steel)
    for x, w, h, m in boards:
        box('sign_board', (w, 0.12, h), (x, y - 0.4, top - 0.2 - h / 2 + 0.6), m or green)

# ------------------------------------------------------------------ signs, exits, toll plaza
FONT = os.path.join(pk.ROOT, 'assets', 'fonts', 'NotoSansKR-Bold.otf')  # SIL OFL

def sign_text(text, loc, size, rot_z=0.0, color=(0.95, 0.95, 0.95), parent=None, align='CENTER'):
    bpy.ops.object.text_add()
    t = bpy.context.object
    t.data.body = text
    t.data.align_x = align
    t.data.align_y = 'CENTER'
    try:
        t.data.font = bpy.data.fonts.load(FONT, check_existing=True)
    except Exception:
        pass
    t.location = loc
    t.rotation_euler = (math.radians(90), 0, rot_z)
    t.scale = (size, size, size)
    m = bpy.data.materials.get('sign_white') or mat('sign_white', color, 0.4, emit=color, strength=0.25)
    t.data.materials.append(m)
    if parent:
        t.parent = parent
    return t

def arrow_down(x, y, z, s, m):
    """a downward lane arrow made of two boxes (facing -Y)"""
    box('arrow_stem', (0.18 * s, 0.03, 0.7 * s), (x, y, z + 0.25 * s), m)
    for d in (-1, 1):
        b = box('arrow_head', (0.5 * s, 0.03, 0.16 * s), (x + d * 0.16 * s, y, z - 0.12 * s), m)
        b.rotation_euler.y = math.radians(d * 40)

def direction_gantry(L, y, panels):
    """green expressway signs over our lanes; panels = [(x_centre, width, [lines], arrow_lanes_x)]"""
    green = mat('sign_green', (0.0, 0.2, 0.08), 0.4)
    whitem = mat('sign_white', (0.95, 0.95, 0.95), 0.4, emit=(0.95, 0.95, 0.95), strength=0.25)
    steel = mat('gantry_steel', (0.6, 0.62, 0.64), 0.35, metal=0.85)
    top = 8.0
    for x in (0.9, L.edge + 1.3):
        box('gantry_post', (0.45, 0.45, top + 0.6), (x, y, (top + 0.6) / 2), steel)
    box('gantry_truss', (L.edge + 0.9, 0.7, 0.8), ((0.9 + L.edge + 1.3) / 2, y, top + 0.3), steel)
    for x, w, lines, arrows in panels:
        h = 2.6
        box('sign_board', (w, 0.12, h), (x, y - 0.45, top - h / 2 + 0.2), green, bevel=0.05)
        box('sign_border', (w - 0.15, 0.02, h - 0.15), (x, y - 0.52, top - h / 2 + 0.2), whitem)
        box('sign_inner', (w - 0.3, 0.02, h - 0.3), (x, y - 0.535, top - h / 2 + 0.2), green)
        for k, line in enumerate(lines):
            sign_text(line, (x, y - 0.56, top - 0.35 - k * 0.75), 0.55 if k == 0 else 0.38)
        for ax in arrows:
            arrow_down(ax, y - 0.56, top - h + 0.75, 0.9, whitem)

def exit_gore(L, yg, ang=12.0, n=10):
    """chevron stripes in the widening nose between our lanes and an exit ramp leaving at yg
    (ramp axis from (L.edge, yg) at ang degrees off ours), orange posts at its tip"""
    whitem = bpy.data.materials.get('paint_white') or mat('paint_white', (0.78, 0.78, 0.76), 0.5)
    orange = mat('gore_post', (0.9, 0.3, 0.02), 0.4, emit=(1, 0.3, 0.02), strength=0.3)
    t = math.tan(math.radians(ang))
    x0 = L.edge_line + 0.3
    for k in range(n):
        yy = yg + 6 + k * 6
        x1 = L.edge + (yy - yg) * t - 2.2          # ramp's left edge
        w = x1 - x0
        if w < 0.4:
            continue
        b = box('chevron', (w, 0.45, 0.01), (x0 + w / 2, yy, 0.026), whitem)
        b.rotation_euler.z = math.radians(-30)
    yt = yg + 70
    boxes('gore_posts', [((0.14, 0.14, 0.9), (x0 + 0.5 + k * 0.5, yt + k * 1.5, 0.45)) for k in range(6)], orange)

def toll_plaza(L, y, booths=10, hipass=(0, 1, 2)):
    """widened plaza with booths on islands under a canopy, hi-pass lanes in blue (our carriageway)"""
    asphalt = bpy.data.materials['asphalt']
    concrete = bpy.data.materials.get('concrete') or mat('concrete', (0.6, 0.6, 0.58), 0.8)
    whitem = bpy.data.materials.get('paint_white')
    blue = mat('paint_blue', (0.02, 0.15, 0.7), 0.5)
    pitch = 3.6
    x_left = 0.9
    W = x_left + booths * pitch + 3.0
    import bmesh
    bm = bmesh.new()
    pts = [(L.edge - 0.5, y - 260), (W, y - 110), (W, y + 70), (L.edge - 0.5, y + 220)]
    f = bm.faces.new([bm.verts.new((px, py, -0.01)) for px, py in pts])
    pk.mesh_obj(bm, 'plaza_apron', asphalt)
    # islands, booths, canopy columns
    isl_m = mat('island_paint', (0.85, 0.75, 0.1), 0.5)
    booth_m = mat('booth', (0.85, 0.86, 0.88), 0.4)
    glass = mat('booth_glass', (0.05, 0.07, 0.08), 0.05)
    lane_xs = [x_left + (i + 0.5) * pitch for i in range(booths)]
    for i in range(booths + 1):
        xi = x_left + i * pitch
        box('island', (1.0, 24, 0.25), (xi, y, 0.12), concrete)
        box('island_nose', (1.02, 1.5, 0.27), (xi, y - 12.5, 0.13), isl_m)
        if 0 < i < booths:
            box('booth', (0.9, 2.6, 2.5), (xi, y + 2, 1.5), booth_m, bevel=0.05)
            box('booth_glass', (0.92, 1.8, 1.0), (xi, y + 2, 1.9), glass)
        box('canopy_col', (0.5, 0.5, 6.2), (xi, y + 8, 3.1), concrete)
    box('canopy', (W - x_left + 2, 14, 1.0), ((x_left + W) / 2 - 1, y + 4, 6.7), concrete)
    fascia = mat('canopy_fascia', (0.02, 0.18, 0.55), 0.4)
    box('canopy_fascia', (W - x_left + 2, 0.2, 1.4), ((x_left + W) / 2 - 1, y - 3.1, 6.6), fascia)
    green_l = mat('lane_go', (0.1, 1, 0.3), 0.3, emit=(0.1, 1, 0.3), strength=6)
    for i, x in enumerate(lane_xs):
        box('lane_signal', (0.6, 0.05, 0.6), (x, y - 3.25, 6.6), green_l)
        sign_text('하이패스' if i in hipass else str(i + 1), (x, y - 3.3, 7.55), 0.32)
    # lane lines in the approach: blue for hi-pass lanes
    for i in range(booths + 1):
        xi = x_left + i * pitch
        m = blue if (i in hipass or (i - 1) in hipass) and i <= max(hipass) + 1 else whitem
        box('plaza_line', (0.2, 70, 0.01), (xi, y - 47, 0.02), m)
    for x in lane_xs[:len(hipass)]:
        box('hipass_fill', (0.25, 60, 0.01), (x - 1.2, y - 47, 0.021), blue)
    return lane_xs

def roadside_sign(y, x, image, size=1.0, height=2.3, rot_z=0.0):
    """a GPT sign image (alpha) on a post, facing oncoming traffic (-Y)"""
    steel = bpy.data.materials.get('lamp_steel') or mat('lamp_steel', (0.55, 0.57, 0.6), 0.35, metal=0.8)
    box('sign_post', (0.09, 0.09, height + size / 2), (x, y + 0.05, (height + size / 2) / 2), steel)
    key = 'sign_' + image
    m = bpy.data.materials.get(key)
    if not m:
        m, nt, b = pk.new_mat(key)
        t = pk.img_node(nt, os.path.join(pk.GPT, image))
        nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
        nt.links.new(t.outputs['Alpha'], b.inputs['Alpha'])
        b.inputs['Roughness'].default_value = 0.35
        nt.links.new(t.outputs['Color'], b.inputs['Emission Color'])
        b.inputs['Emission Strength'].default_value = 0.15
    bpy.ops.mesh.primitive_plane_add(size=1, location=(x, y, height + size / 2), rotation=(math.radians(90), 0, rot_z))
    p = bpy.context.object
    p.name = 'sign'
    p.scale = (size, size, 1)
    p.data.materials.append(m)
    return p
