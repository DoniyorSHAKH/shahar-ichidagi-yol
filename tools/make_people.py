"""Build assets/humans/people.blend: MPFB (MakeHuman, CC0 assets) pedestrians with walk cycles retargeted
from the CMU motion capture database (free for commercial use). Run with the MPFB extension installed:

    blender -b -P tools/make_people.py -- [--test]

Each person is a collection person_<n>: the rig (object 'person_<n>', facing +Y, feet on the ground) with the
body and clothes parented to it. Each walk clip becomes an in-place cyclic action walk_<clip> carrying
action['speed'] (m/s at 30 fps) and action['cycle'] (frames). The scenes append from people.blend, so the
cloud renders need neither MPFB nor the BVH files.
"""
import bpy, os, sys, json, math, random
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOCAP = os.path.join(ROOT, 'assets', 'humans', 'mocap')
OUT = os.path.join(ROOT, 'assets', 'humans', 'people.blend')

from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.rigservice import RigService
import bl_ext.user_default.mpfb as mpfb_pkg
TPOSE = os.path.join(os.path.dirname(mpfb_pkg.__file__), 'data', 'poses', 'cmu_mb_fk', 't-pose.json')

FPS = 30


# ------------------------------------------------------------------ humans
def make_human(name, gender, age, skin, hair, clothes, weight=0.5, height=0.5, muscle=0.5, asian=1.0):
    info = HumanService._create_default_human_info_dict()
    info['phenotype'].update(gender=gender, age=age, muscle=muscle, weight=weight, height=height,
                             asian=asian, african=0.0, caucasian=1.0 - asian)
    info['skin_mhmat'] = f'{skin}/{skin}.mhmat'
    info['skin_material_type'] = 'ENHANCED_SSS'
    info['eyes'] = 'low-poly/low-poly.mhclo'
    info['eyebrows'] = 'eyebrow001/eyebrow001.mhclo'
    info['eyelashes'] = 'eyelashes01/eyelashes01.mhclo'
    info['hair'] = f'{hair}/{hair}.mhclo' if hair else ''
    info['clothes'] = [f'{c}/{c}.mhclo' for c in clothes]
    info['rig'] = 'cmu_mb'
    info['name'] = name
    st = HumanService.get_default_deserialization_settings()
    st.update(subdiv_levels=0)
    body = HumanService.deserialize_from_dict(info, st)
    rig = body.parent if body.parent and body.parent.type == 'ARMATURE' else next(o for o in bpy.data.objects if o.type == 'ARMATURE' and o.name.startswith(name))
    return rig, body


# ------------------------------------------------------------------ retargeting
def order(arm):
    out, todo = [], [b for b in arm.data.bones if b.parent is None]
    while todo:
        b = todo.pop(0); out.append(b.name); todo.extend(b.children)
    return out


def tpose_matrices(rig):
    """armature-space 3x3 of every bone with MPFB's CMU T-pose applied"""
    pose = json.load(open(TPOSE))
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
    for n, v in pose['bone_rotations'].items():
        if n in rig.pose.bones:
            pb = rig.pose.bones[n]
            if len(v) == 4:
                pb.rotation_quaternion = v
            else:
                pb.rotation_mode = 'XYZ'; pb.rotation_euler = v
    bpy.context.view_layer.update()
    T = {pb.name: pb.matrix.to_3x3().normalized() for pb in rig.pose.bones}
    hips = rig.pose.bones['Hips'].matrix.translation.copy()
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
    bpy.context.view_layer.update()
    return T, hips


def load_bvh(path):
    before = set(bpy.data.objects)
    bpy.ops.import_anim.bvh(filepath=path, rotate_mode='QUATERNION', update_scene_fps=False, update_scene_duration=False)
    src = next(o for o in bpy.data.objects if o not in before)
    act = src.animation_data.action
    f0, f1 = (int(v) for v in act.frame_range)
    return src, f0, f1


def sample_source(src, f0, f1):
    """per source frame: armature-space 3x3 per bone and the hips position"""
    sc = bpy.context.scene
    rest = {b.name: b.matrix_local.to_3x3().normalized() for b in src.data.bones}
    frames = []
    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        mw = src.matrix_world
        frames.append(({pb.name: pb.matrix.to_3x3().normalized() for pb in src.pose.bones},
                       mw @ src.pose.bones['Hips'].matrix.translation,
                       mw @ src.pose.bones['LeftUpLeg'].head - mw @ src.pose.bones['RightUpLeg'].head,
                       mw @ src.pose.bones['LeftFoot'].head - mw @ src.pose.bones['RightFoot'].head))
    mw = src.matrix_world
    leg = (mw @ src.data.bones['Hips'].head_local).z - (mw @ src.data.bones['LeftFoot'].head_local).z
    return rest, frames, leg


def find_cycle(frames, src_rate):
    """one gait cycle (two steps): period from the left-foot forward offset, window in the steady middle"""
    import numpy as np
    sig = []
    for M, hips, _, _ in frames:
        sig.append((M['LeftUpLeg'] @ Vector((0, 1, 0))).normalized().z)   # thigh pitch proxy
    s = np.array(sig) - np.mean(sig)
    n = len(s)
    ac = np.correlate(s, s, 'full')[n - 1:]
    lo, hi = int(0.7 * src_rate), int(1.6 * src_rate)          # a full stride lasts 0.7 to 1.6 s
    P = lo + int(np.argmax(ac[lo:hi]))
    mid = n // 2
    best, a = 1e9, mid - P // 2
    for st in range(max(0, mid - P), min(n - P - 1, mid)):
        d = abs(s[st] - s[st + P]) + abs(s[st + 1] - s[st + 1 + P])
        if d < best:
            best, a = d, st
    return a, P


def retarget(rig, T, t_hips, src_rest, frames, src_rest_hips, a, P, src_rate, name, still=False):
    """bake frames[a:a+P] onto rig as an in-place cyclic action facing -Y (MakeHuman's front)"""
    bpy.context.view_layer.update()
    R = {b.name: b.matrix_local.copy() for b in rig.data.bones}
    par = {b.name: (b.parent.name if b.parent else None) for b in rig.data.bones}
    names = [n for n in order(rig) if n in src_rest]
    # walking direction over the window -> -Y
    h0, h1 = frames[a][1], frames[a + P][1]
    walk = Vector((h1.x - h0.x, h1.y - h0.y, 0))
    if still:   # face where the hips face: the left hip points to the character's left
        lat = frames[a][2]
        walk = Vector((lat.y, -lat.x, 0))
    dist = walk.length
    yaw = math.atan2(walk.x, walk.y) - math.atan2(0, -1)
    G = Matrix.Rotation(-yaw, 3, 'Z')
    t_leg = t_hips.z - rig.data.bones['LeftFoot'].head_local.z
    k = t_leg / src_rest_hips          # src_rest_hips is the source's hip-to-ankle height
    n30 = 1 if still else max(8, round(P / src_rate * FPS))
    foot_z = 0.0
    act = bpy.data.actions.new(name)
    rig.animation_data_create(); rig.animation_data.action = act
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'
    for i in range(n30 + 1):
        u = (i % n30) / n30
        fi = a + u * P
        j = int(fi); w = fi - j
        Mj, hj = frames[j][:2]; Mk, hk = frames[min(j + 1, len(frames) - 1)][:2]
        hips = hj.lerp(hk, w)
        trend = h0.lerp(h1, u)
        off = G @ Vector((hips.x - trend.x, hips.y - trend.y, 0)) * k
        off.z = hips.z * k - t_hips.z + foot_z
        desired = {}
        for n in names:
            Sm = Mj[n].to_quaternion().slerp(Mk[n].to_quaternion(), w).to_matrix()
            delta = G @ Sm @ src_rest[n].transposed() @ G.transposed()
            desired[n] = delta @ T[n]
        for n in names:
            pb = rig.pose.bones[n]
            Rb = R[n].to_3x3().normalized()
            p = par[n]
            if p and p in desired:
                Rp = R[p].to_3x3().normalized()
                L = Rb.transposed() @ Rp @ desired[p].transposed() @ desired[n]
            else:
                L = Rb.transposed() @ desired[n]
            pb.rotation_quaternion = L.to_quaternion()
            pb.keyframe_insert('rotation_quaternion', frame=i + 1)
            if n == 'Hips':
                pos = t_hips + off
                Lm = R[n].inverted() @ Matrix.Translation(pos)
                pb.location = Lm.translation
                pb.keyframe_insert('location', frame=i + 1)
    # ground contact: the lowest foot point over the cycle goes to its rest height
    sc = bpy.context.scene
    low = 1e9
    for i in range(n30 + 1):
        sc.frame_set(i + 1)
        for b in ('LeftToeBase', 'RightToeBase', 'LeftFoot', 'RightFoot'):
            pb = rig.pose.bones[b]
            low = min(low, pb.head.z - rig.data.bones[b].head_local.z if b.endswith('Base') else 1e9)
    if low < 1e8:
        dz = R['Hips'].to_3x3().normalized().transposed() @ Vector((0, 0, -low))
        for fc in fcurves_of(act):
            if fc.data_path.endswith('location') and '"Hips"' in fc.data_path:
                for kp in fc.keyframe_points:
                    kp.co.y += dz[fc.array_index]; kp.handle_left.y += dz[fc.array_index]; kp.handle_right.y += dz[fc.array_index]
                fc.update()
    act['speed'] = dist * k / (n30 / FPS)
    act['cycle'] = n30
    for fc in fcurves_of(act):
        fc.modifiers.new('CYCLES')
    rig.animation_data.action = None
    return act


def fcurves_of(act):
    try:
        return list(act.fcurves)
    except AttributeError:
        return [fc for layer in act.layers for strip in layer.strips for cb in strip.channelbags for fc in cb.fcurves]


def build_walk(rig, T, t_hips, clip):
    src, f0, f1 = load_bvh(os.path.join(MOCAP, clip + '.bvh'))
    rate = 120.0
    rest, frames, rest_hips = sample_source(src, f0, f1)
    a, P = find_cycle(frames, rate)
    act = retarget(rig, T, t_hips, rest, frames, rest_hips, a, P, rate, 'walk_' + clip)
    bpy.data.objects.remove(src, do_unlink=True)
    print('WALK', clip, 'cycle', act['cycle'], 'speed', round(act['speed'], 2))
    return act


def build_pose(rig, T, t_hips, clip, frame, name):
    """a still pose: the walk's passing frame (feet side by side, arms down), facing -Y"""
    src, f0, f1 = load_bvh(os.path.join(MOCAP, clip + '.bvh'))
    rest, frames, leg = sample_source(src, f0, f1)
    a, P = find_cycle(frames, 120.0)
    best, j = 1e9, a
    for t in range(a, a + P):
        fd = frames[t][3]
        d = math.hypot(fd.x, fd.y) + 3 * abs(fd.z)      # feet side by side, both down
        if d < best:
            best, j = d, t
    print('STAND frame', j, 'feet apart', round(best, 3))
    frames = [frames[j]] * 3
    act = retarget(rig, T, t_hips, rest, frames, leg, 0, 1, 120.0, name, still=True)
    bpy.data.objects.remove(src, do_unlink=True)
    return act


def stand_pose(rig, name):
    """relaxed standing: MakeHuman's rest pose with the arms hanging close to the body, elbows a little bent"""
    bpy.context.view_layer.update()
    act = bpy.data.actions.new(name)
    rig.animation_data_create(); rig.animation_data.action = act
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
    for side, sgn in (('Left', 1), ('Right', -1)):
        b = rig.data.bones[side + 'Arm']
        R3 = b.matrix_local.to_3x3().normalized()
        d = R3 @ Vector((0, 1, 0))
        ang = math.atan2(abs(d.x), -d.z) - math.radians(9)      # from hanging straight down
        rot = Matrix.Rotation(sgn * ang, 3, 'Y')
        rig.pose.bones[side + 'Arm'].rotation_quaternion = (R3.transposed() @ rot @ R3).to_quaternion()
        fb = rig.data.bones[side + 'ForeArm']
        F3 = fb.matrix_local.to_3x3().normalized()
        bend = Matrix.Rotation(math.radians(-14), 3, 'X')         # forearm forward (towards -Y)
        rig.pose.bones[side + 'ForeArm'].rotation_quaternion = (F3.transposed() @ bend @ F3).to_quaternion()
    for side, sgn in (('Left', 1), ('Right', -1)):     # feet a little closer together
        L3 = rig.data.bones[side + 'UpLeg'].matrix_local.to_3x3().normalized()
        rig.pose.bones[side + 'UpLeg'].rotation_quaternion = (L3.transposed() @ Matrix.Rotation(sgn * math.radians(3.5), 3, 'Y') @ L3).to_quaternion()
    for pb in rig.pose.bones:
        pb.keyframe_insert('rotation_quaternion', frame=1)
    rig.animation_data.action = None
    return act


def aim(rig, bone, d):
    """turn a posed bone (about its head) so it points along d (armature space)"""
    bpy.context.view_layer.update()
    pb = rig.pose.bones[bone]
    M = pb.matrix.copy()
    cur = (M.to_3x3() @ Vector((0, 1, 0))).normalized()
    R = cur.rotation_difference(Vector(d).normalized()).to_matrix().to_4x4()
    h = M.translation.copy()
    pb.matrix = Matrix.Translation(h) @ R @ Matrix.Translation(-h) @ M


def ride_pose(rig, name):
    """sitting on a motorcycle or scooter: thighs forward, shins down, leaning in, hands on the bars
    (the character faces -Y, its left is +X). rig['ride_hips'] = hips joint in rig space."""
    act = bpy.data.actions.new(name)
    rig.animation_data_create(); rig.animation_data.action = act
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
    aim(rig, 'LowerBack', (0, -0.3, 1))
    aim(rig, 'Neck', (0, -0.05, 1))
    for side, s in (('Left', 1), ('Right', -1)):
        aim(rig, side + 'UpLeg', (s * 0.16, -1, -0.2))
        aim(rig, side + 'Leg', (s * 0.05, 0.3, -1))
        aim(rig, side + 'Foot', (s * 0.05, -1, -0.25))
        aim(rig, side + 'Arm', (s * 0.3, -0.75, -0.42))
        aim(rig, side + 'ForeArm', (s * 0.08, -0.9, -0.22))
    bpy.context.view_layer.update()
    for pb in rig.pose.bones:
        pb.keyframe_insert('rotation_quaternion', frame=1)
    rig['ride_hips'] = tuple(rig.pose.bones['Hips'].head)
    rig.animation_data.action = None
    return act


PEOPLE = [  # gender, age (0.5 = 25 y, 1 = 90 y), skin, hair, clothes, walk clips
    (1.0, 0.50, 'young_asian_male', 'short02', ['male_casualsuit03', 'shoes02'], ['07_01', '07_04']),
    (0.0, 0.50, 'young_asian_female', 'ponytail01', ['female_casualsuit01', 'shoes03'], ['08_01', '07_04']),
    (1.0, 0.70, 'middleage_asian_male', 'short01', ['male_worksuit01', 'shoes01'], ['16_15', '07_04']),
    (0.0, 0.68, 'middleage_asian_female', 'bob01', ['female_elegantsuit01', 'shoes05'], ['35_01', '07_04']),
    (1.0, 0.45, 'young_asian_male', 'short04', ['male_casualsuit05', 'shoes04'], ['02_01', '07_12']),
    (0.0, 0.47, 'young_asian_female', 'long01', ['female_sportsuit01', 'shoes06'], ['07_12', '08_01']),
    (1.0, 0.92, 'old_asian_male', 'short03', ['male_casualsuit02', 'shoes01'], ['07_04', '07_04']),
    (0.0, 0.90, 'old_asian_female', 'bob02', ['female_casualsuit02', 'shoes03'], ['07_04', '07_04']),
    (1.0, 0.62, 'middleage_asian_male', 'short02', ['male_elegantsuit01', 'shoes02'], ['07_01', '16_15']),
    (0.0, 0.52, 'young_asian_female', 'braid01', ['female_casualsuit02', 'shoes05'], ['35_01', '07_01']),
    (1.0, 0.50, 'young_asian_male', 'short01', ['male_casualsuit06', 'shoes04'], ['08_01', '02_01']),
    (1.0, 0.66, 'middleage_asian_male', 'short03', ['male_casualsuit04', 'shoes06'], ['16_15', '07_01']),
]


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = FPS
    people = PEOPLE[:1] if '--test' in args else PEOPLE
    for i, (g, age, skin, hair, clothes, clips) in enumerate(people):
        name = f'person_{i}'
        coll = bpy.data.collections.new(name); sc.collection.children.link(coll)
        before = set(bpy.data.objects)
        rig, body = make_human(name, g, age, skin, hair, clothes)
        for o in set(bpy.data.objects) - before:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            coll.objects.link(o)
        rig.name = name
        T, t_hips = tpose_matrices(rig)
        acts = []
        for clip in dict.fromkeys(clips):
            a = build_walk(rig, T, t_hips, clip); a.name = f'{name}_walk_{clip}'; acts.append(a.name)
        st = stand_pose(rig, f'{name}_stand')
        rd = ride_pose(rig, f'{name}_ride')
        rig['ride'] = rd.name
        for a in bpy.data.actions:
            a.use_fake_user = True
        rig['walks'] = '|'.join(acts)
        rig['stand'] = st.name
        rig['gender'] = g
        print('PERSON', name, skin, clothes, acts)
    bpy.ops.file.pack_all()
    out = os.path.join(ROOT, 'out', 'human_test', 'people_test.blend') if '--test' in args else OUT
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    print('SAVED', out, round(os.path.getsize(out) / 1e6, 1), 'MB')
