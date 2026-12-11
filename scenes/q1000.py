# Q1000: city. We turn right from a side street onto a 2+2 avenue (pedestrians on the crosswalk), follow a
# yellow taxi, a black SUV runs ahead on the left, we ease off to ~30 km/h through the next junction and
# go on at 45. 25 s.
import sys, os, math, random
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit"))
import pk, city

pk.setup(25, exposure=-0.25, seed=1000)
pk.sky(sun_azimuth=210)
G = city.Grid(lanes=2, crosses=[dict(y=0.0), dict(y=205.0), dict(y=470.0, lanes=1)], y_range=(-160.0, 760.0))
city.build(G, seed=1000, hmin=14, hmax=55)
city.bus_stop(G, 120, 1)
x1, x2 = G.lane_x(1), G.lane_x(2)

# ego: westbound on the side street, right turn (R 8 m) into the outer lane, then north
yw = G.cross_lane_y(0, 1, -1)
R = 8.0
cx, cy = x2 + R, yw + R
arc = [(cx + R * math.cos(a), cy + R * math.sin(a)) for a in [math.radians(-90 - 90 * k / 10) for k in range(11)]]
path = [(58.0, yw)] + arc + [(x2, 900.0)]
ego = pk.PathTrack(path, [(0, 27), (3.5, 31), (7, 42), (11, 52), (15.5, 50), (18.5, 31), (20.5, 30), (23, 42), (25, 45)])
pk.driver(ego)

# the taxi drives our profile 1.1 s ahead, as if it had turned in just before us
s_end = ego.cum[-2]                       # path length up to the start of the long straight
y_av = lambda f: x2 * 0 + (ego.s[min(max(f - 1, 0), ego.n)] - s_end) + path[-2][1]
taxi = pk.vehicle('taxi_sonata', (0.95, 0.68, 0.05), 'taxi', metallic=False)
pk.animate(taxi, pk.LeadTrack(ego, 0.85, x2, dy=2.0, y_of=y_av))   # ~10 m ahead of our bumper on the avenue
pk.brake(taxi, [(15.4, 18.0)])
suv = pk.vehicle('suv', (0.03, 0.03, 0.035), 'black_suv')
pk.animate(suv, pk.LeadTrack(ego, 1.8, x1, dy=6.0, y_of=lambda f: y_av(f) * 1.04))
pk.animate(pk.vehicle('truck', (0.85, 0.85, 0.85)), pk.Track(x1, 150, [(0, 40), (25, 46)]))
pk.traffic([G.lane_x(i, -1) for i in (1, 2)], 12, -1, (-60, 700), (42, 55), min_gap=22)
# cross traffic held at the red light at the second junction
for k, (i, d) in enumerate([(1, 1), (2, 1), (1, -1)]):
    yl = G.cross_lane_y(1, i, d)
    xs = -d * (G.W + 8.5 + 6.0 * (k == 1))
    v = pk.vehicle(random.choice(['sedan', 'suv']), random.choice(pk.PALETTE))
    v.location = (xs, yl, 0); v.rotation_euler.z = -math.pi / 2 if d > 0 else math.pi / 2
city.signal_program('NS', [(0, 'G')])
city.signal_program('EW', [(0, 'R')])
city.signal_program('PNS', [(0, 'R')])

# people on the crosswalk across our side street at the junction mouth, walking south across our view
# (right to left) as we roll up; the woman clears our lane just before we reach it (~4.5 s)
xcw = G.W + 3.4
for k, (y0, v, i) in enumerate([(6.8, 4.6, 7), (-1.5, 4.2, 3), (-4.5, 4.0, 6), (9.5, 4.4, 1)]):
    p = pk.person(i)
    pk.walk(p, pk.PathTrack([(xcw + 0.5 * (k % 2), y0), (xcw + 0.5 * (k % 2), -9.5), (xcw - 6, -10.2)], [(0, v)], z=G.ground_z))
for k in range(4):
    p = pk.person((k * 5 + 1) % 12)
    p.location = (G.W + 1.2 + 0.6 * k, 205 - G.crosses[1]['W'] - 2.5 - 0.7 * (k % 2), city.CURB)
    p.rotation_euler.z = math.pi / 2; pk.stand(p)
for k in range(6):
    side = 1 if k % 2 else -1
    y0 = 40 + 55 * k
    p = pk.person((k * 7 + 2) % 12)
    xs = side * (G.W + 3.2 + 0.8 * (k % 3))
    pk.walk(p, pk.PathTrack([(xs, y0), (xs, y0 + (60 if k % 3 else -60))], [(0, 4.5)], z=G.ground_z))
pk.haze(amount=0.3)
pk.save('q1000')
