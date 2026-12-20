"""
HoloStare-D64 on a 3 m prime-focus dish (f/D 0.35, f = 1.05 m): installation model and renders.

  * the real D64 panel (appended from HoloStare-D64.blend, its RFSoC back end removed) sits at the
    focus, dipoles facing the dish, heatsink facing out;
  * a square feed collar clamps the panel's chassis frame; four struts (quadripod) carry it from
    the dish rim (the same strut positions rf2/dish_sim.py cuts out of the aperture);
  * the 128 coax run in one conduit down the lower-left strut and round the rim to the hub box
    behind the dish, which holds the four RFSoC boards, the clock/SYSREF unit and the power supply;
  * az-el mount on a pole.

Run headless (build_d64.py first):
  "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" -b --python build_dish.py
Writes HoloStare-D64-dish.blend, renders/dish_0*.png and renders/dish_anchors.json (label points,
used by annotate_dish.py).
"""
import bpy, bmesh, json, math, os
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view

HERE = os.path.dirname(os.path.abspath(__file__))
D, FD = 3.0, 0.35
F = FD * D
R = D / 2
DEPTH = R * R / (4 * F)
HZ = 0.01696                                  # dipole height above the panel reflector (phase centre)
HUB = Vector((0, 0, 3.0))                     # dish vertex, world
ELEV = 5.0                                    # dish axis 5 deg above the horizon, looking to +Y

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'


def mat(name, rgb, metal=0.0, rough=0.5, alpha=1.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*rgb, 1)
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rough
    if alpha < 1:
        b.inputs['Alpha'].default_value = alpha
    return m


M = dict(dish=mat('Dish_alu_white', (0.86, 0.87, 0.88), 0.25, 0.45),
         steel=mat('Galv_steel', (0.55, 0.57, 0.6), 0.85, 0.35),
         conduit=mat('Conduit_black', (0.03, 0.03, 0.035), 0.0, 0.6),
         box=mat('Hub_box', (0.78, 0.8, 0.82), 0.3, 0.4),
         lid=mat('Hub_lid_glass', (0.7, 0.8, 0.9), 0.0, 0.1, alpha=0.25),
         pcb=mat('RFSoC_PCB', (0.05, 0.25, 0.12), 0.0, 0.5),
         ic=mat('RFSoC_IC', (0.08, 0.08, 0.09), 0.2, 0.4),
         conc=mat('Concrete', (0.5, 0.5, 0.48), 0.0, 0.9),
         clock=mat('Clock_unit', (0.12, 0.2, 0.45), 0.2, 0.4))


def coll(name):
    c = bpy.data.collections.new(name); scene.collection.children.link(c); return c


C_D, C_F, C_B, C_M = coll('Dish'), coll('Feed_D64'), coll('Backend_hub'), coll('Mount')


def obj_from(bm, name, m, c, parent=None):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); o.data.materials.append(m); c.objects.link(o)
    if parent:
        o.parent = parent
    return o


def box(bm, cx, cy, cz, sx, sy, sz):
    r = bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=r['verts'])
    bmesh.ops.translate(bm, vec=(cx, cy, cz), verts=r['verts'])


def cyl_between(bm, a, b, r, seg=16):
    a, b = Vector(a), Vector(b)
    v = b - a
    res = bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r, depth=v.length)
    rot = v.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation((a + b) / 2) @ rot, verts=res['verts'])


def curve_tube(name, pts, r, m, c, parent=None):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'
    cu.bevel_depth = r; cu.bevel_resolution = 4; cu.use_fill_caps = True
    sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
    for p, q in zip(sp.points, pts):
        p.co = (*q, 1)
    o = bpy.data.objects.new(name, cu); o.data.materials.append(m); c.objects.link(o)
    if parent:
        o.parent = parent
    return o


def para(x, y):
    return (x * x + y * y) / (4 * F)


# ---------------------------------------------------------------- dish frame: z = dish axis
dish = bpy.data.objects.new('Dish_frame', None); scene.collection.objects.link(dish)
dish.location = HUB
dish.rotation_euler = (math.radians(-90 + ELEV), 0, 0)      # local +Z (axis) -> world +Y, tilted up

# reflector: 8 petals, 4 mm aluminium
bm = bmesh.new()
NR, NS = 40, 160
grid = [[bm.verts.new((R * i / NR * math.cos(2 * math.pi * j / NS), R * i / NR * math.sin(2 * math.pi * j / NS),
                       para(R * i / NR * math.cos(2 * math.pi * j / NS), R * i / NR * math.sin(2 * math.pi * j / NS))))
         for j in range(NS)] for i in range(1, NR + 1)]
centre = bm.verts.new((0, 0, 0))
for j in range(NS):
    bm.faces.new((centre, grid[0][j], grid[0][(j + 1) % NS]))
for i in range(NR - 1):
    for j in range(NS):
        bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][(j + 1) % NS], grid[i][(j + 1) % NS]))
refl = obj_from(bm, 'Reflector_3m_fD035', M['dish'], C_D, dish)
sol = refl.modifiers.new('thickness', 'SOLIDIFY'); sol.thickness = 0.004; sol.offset = -1
for p in refl.data.polygons:
    p.use_smooth = True

# rim ring, petal seams/ribs behind, hub plate
bm = bmesh.new()
bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=0.30, radius2=0.30, depth=0.02)
bmesh.ops.translate(bm, vec=(0, 0, -0.012), verts=bm.verts)
obj_from(bm, 'Hub_plate', M['steel'], C_D, dish)
rim = bpy.data.meshes.new('Rim'); bm = bmesh.new()
bmesh.ops.create_circle(bm, cap_ends=False, segments=96, radius=R)
bm.to_mesh(rim); bm.free()
ro = bpy.data.objects.new('Rim_ring', rim); C_D.objects.link(ro); ro.parent = dish
ro.location = (0, 0, DEPTH)
ro.data.materials.append(M['steel'])
sk = ro.modifiers.new('tube', 'SKIN')
for v in ro.data.skin_vertices[0].data:
    v.radius = (0.018, 0.018)
for k in range(8):                                            # ribs behind the petal seams
    a = 2 * math.pi * k / 8 + math.pi / 8
    pts = [(r * math.cos(a), r * math.sin(a), para(r * math.cos(a), r * math.sin(a)) - 0.03 - 0.06 * (1 - r / R))
           for r in [0.3 + (R - 0.3) * t / 12 for t in range(13)]]
    curve_tube(f'Rib_{k}', pts, 0.016, M['steel'], C_D, dish)

# ---------------------------------------------------------------- feed: the real D64 panel
src_path = os.path.join(HERE, 'HoloStare-D64.blend')
with bpy.data.libraries.load(src_path, link=False) as (src, dst):
    dst.objects = list(src.objects)
DROP = ('Coax', 'Backend', 'RFSoC', 'Floor', 'Mast', 'Camera', 'Key', 'Fill', 'Rim')
root = None
for o in dst.objects:
    if o is None:
        continue
    top = o
    while top.parent:
        top = top.parent
    if top.name.startswith('HoloStare_D64') and not o.name.startswith(DROP):
        C_F.objects.link(o)
        if o.parent is None:
            root = o
feed = bpy.data.objects.new('Feed_frame', None); C_F.objects.link(feed); feed.parent = dish
feed.location = (0, 0, F + HZ)                     # dipoles on the focal plane
feed.rotation_euler = (math.pi, 0, 0)              # radiating face (+z of the panel) towards the dish
root.parent = feed; root.location = (0, 0, 0); root.rotation_euler = (0, 0, 0)

# feed collar (clamps the chassis frame) and quadripod struts
PW, PH = 0.336 + 0.016, 0.368 + 0.016
COL_Z = F + HZ + 0.010                             # collar sits at the frame's mid depth
bm = bmesh.new()
for cx, cy, sx, sy in ((0, PH / 2 + 0.02, PW + 0.08, 0.04), (0, -PH / 2 - 0.02, PW + 0.08, 0.04),
                       (PW / 2 + 0.02, 0, 0.04, PH), (-PW / 2 - 0.02, 0, 0.04, PH)):
    box(bm, cx, cy, COL_Z, sx, sy, 0.06)
collar = obj_from(bm, 'Feed_collar', M['steel'], C_F, dish)
bm = bmesh.new()
strut_ends = {}
for a in (45, 135, 225, 315):
    t = math.radians(a)
    rim_pt = (0.985 * R * math.cos(t), 0.985 * R * math.sin(t), para(0.985 * R * math.cos(t), 0.985 * R * math.sin(t)))
    col_pt = (math.copysign(PW / 2 + 0.04, math.cos(t)), math.copysign(PH / 2 + 0.04, math.sin(t)), COL_Z)
    cyl_between(bm, rim_pt, col_pt, 0.025)
    for p in (rim_pt, col_pt):                     # clamp blocks
        box(bm, *p, 0.07, 0.07, 0.07)
    strut_ends[a] = (rim_pt, col_pt)
struts = obj_from(bm, 'Quadripod_struts', M['steel'], C_D, dish)

# ---------------------------------------------------------------- 128 coax: conduit to the hub box
rim_pt, col_pt = strut_ends[135]                   # lower-left strut (local +y is down)
off = Vector((-0.045, 0.0, 0.0))
p_col, p_rim = Vector(col_pt) + off + Vector((0, 0, 0.05)), Vector(rim_pt) + off
behind = [Vector((r * math.cos(math.radians(135)), r * math.sin(math.radians(135)),
                  para(r * math.cos(math.radians(135)), r * math.sin(math.radians(135))) - 0.10))
          for r in (R + 0.03, R - 0.3, 1.0, 0.7, 0.45)]
conduit = curve_tube('Coax_conduit_128', [tuple(p_col)] + [tuple(p_col.lerp(p_rim, t)) for t in (0.5,)] +
                     [tuple(p_rim + Vector((0, 0, 0.04)))] + [tuple(b) for b in behind] +
                     [(-0.22, 0.16, -0.20)], 0.03, M['conduit'], C_B, dish)
# short drop from the panel's cable glands to the conduit head
curve_tube('Coax_drop', [(-0.10, PH / 2, F + HZ + 0.04), (-0.18, PH / 2 + 0.06, F + HZ + 0.06), tuple(p_col)],
           0.022, M['conduit'], C_B, dish)

# ---------------------------------------------------------------- hub box: RFSoC back end
BX, BY, BZ = 0.56, 0.50, 0.40
HZ0 = -0.03 - BZ / 2
bm = bmesh.new()
for cx, cy, cz, sx, sy, sz in ((0, 0, HZ0 + BZ / 2 - 0.01, BX, BY, 0.02),        # floor (against the dish hub)
                               (0, BY / 2 - 0.01, HZ0, BX, 0.02, BZ), (0, -BY / 2 + 0.01, HZ0, BX, 0.02, BZ),
                               (BX / 2 - 0.01, 0, HZ0, 0.02, BY, BZ), (-BX / 2 + 0.01, 0, HZ0, 0.02, BY, BZ)):
    box(bm, cx, cy, cz, sx, sy, sz)
hubbox = obj_from(bm, 'Hub_box_IP65', M['box'], C_B, dish)
bm = bmesh.new(); box(bm, 0, 0, HZ0 - BZ / 2 + 0.01, BX, BY, 0.02)
lid = obj_from(bm, 'Hub_box_lid', M['box'], C_B, dish)
bm_p, bm_i = bmesh.new(), bmesh.new()
for i in range(4):                                  # 4 RFSoC boards standing in the box
    x = -0.22 + i * 0.10
    box(bm_p, x, 0.03, HZ0, 0.0016, 0.42, BZ - 0.06)
    box(bm_i, x + 0.012, 0.08, HZ0 + 0.02, 0.022, 0.07, 0.07)
    for k in range(4):
        box(bm_i, x + 0.006, -0.14 + 0.03 * k, HZ0 + BZ / 2 - 0.07, 0.01, 0.02, 0.03)
boards = obj_from(bm_p, 'RFSoC_boards_x4', M['pcb'], C_B, dish)
obj_from(bm_i, 'RFSoC_devices', M['ic'], C_B, dish)
bm = bmesh.new(); box(bm, 0.18, -0.12, HZ0, 0.12, 0.18, BZ - 0.08)
clk = obj_from(bm, 'Clock_SYSREF_and_PSU', M['clock'], C_B, dish)

bpy.context.view_layer.update()


def L(p):
    return dish.matrix_world @ Vector(p)


# ---------------------------------------------------------------- az-el mount, pole, base (world)
bm = bmesh.new()
MY = -0.78
mount_top = HUB + Vector((0, MY, -0.42))
cyl_between(bm, (0, MY, 0.0), tuple(mount_top), 0.11, seg=24)                 # pole, 219 mm
cyl_between(bm, tuple(mount_top), tuple(mount_top + Vector((0, 0, 0.18))), 0.20, seg=32)   # azimuth head
AX = Vector((0, MY + 0.06, HUB.z - 0.12))
for s in (-1, 1):                                                                 # elevation yoke plates
    box(bm, s * 0.37, MY, HUB.z - 0.18, 0.03, 0.30, 0.36)
    hub_pt = L((s * 0.33, 0.0, -0.02))                                            # dish arms: hub plate -> axle
    cyl_between(bm, tuple(hub_pt), tuple(AX + Vector((s * 0.33, 0, 0))), 0.035)
    box(bm, *(hub_pt + Vector((0, 0.0, 0))), 0.08, 0.05, 0.08)
cyl_between(bm, tuple(AX + Vector((-0.40, 0, 0))), tuple(AX + Vector((0.40, 0, 0))), 0.04)   # elevation axle
cyl_between(bm, (0, MY - 0.10, HUB.z - 0.40), tuple(L((0, 0.24, -0.43))), 0.03)  # elevation jack -> box underside bracket
obj_from(bm, 'AzEl_mount_and_pole', M['steel'], C_M)
bm = bmesh.new(); box(bm, 0, MY, -0.25, 1.2, 1.2, 0.5)
obj_from(bm, 'Concrete_base', M['conc'], C_M)
bm = bmesh.new(); box(bm, 0, 0, -0.51, 60, 60, 0.02)
fl = obj_from(bm, 'Ground', mat('Ground', (0.32, 0.36, 0.3), rough=0.95), C_M)

# ---------------------------------------------------------------- world, lights, camera
world = bpy.data.worlds.new('World'); scene.world = world; world.use_nodes = True
bg = world.node_tree.nodes['Background']
bg.inputs['Color'].default_value = (0.55, 0.68, 0.85, 1); bg.inputs['Strength'].default_value = 0.8
sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN'))
sun.data.energy = 4.0; sun.rotation_euler = Vector((0.35, -1.0, -0.9)).to_track_quat('-Z', 'Y').to_euler()
scene.collection.objects.link(sun)
cam = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera')); cam.data.lens = 35
scene.collection.objects.link(cam); scene.camera = cam
scene.render.engine = 'CYCLES'; scene.cycles.device = 'CPU'
scene.cycles.samples = int(os.environ.get('SAMPLES', 48)); scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
bpy.context.view_layer.update()


ANCH = {
    'D64 panel at the focus (dipoles face the dish)': L((0, 0, F + HZ + 0.05)),
    'Feed collar clamps the D64 frame': L((PW / 2 + 0.02, -PH / 2 - 0.02, COL_Z)),
    'Quadripod strut (x4)': L(tuple(Vector(strut_ends[45][0]).lerp(Vector(strut_ends[45][1]), 0.45))),
    '3 m reflector, f/D 0.35 (f = 1.05 m)': L((0.75, -0.85, para(0.75, -0.85))),
    '128 coax in one conduit': L(tuple(p_col.lerp(p_rim, 0.55) + Vector((0, 0, 0.0)))),
    'Hub box: 4 RFSoC + clock/SYSREF + PSU': L((BX / 2, 0, HZ0)),
    'Az-el mount': mount_top + Vector((0.2, 0, 0.1)),
    'Pole + concrete base': Vector((0.11, MY, 1.2)),
    'RFSoC boards (x4)': L((-0.12, 0.1, HZ0 - 0.1)),
    'Clock / SYSREF / PSU': L((0.18, -0.12, HZ0 - 0.1)),
    'Conduit enters hub box': L((-0.22, 0.16, -0.20)),
    'Dipoles (8 x 8) at the focal plane': L((0.06, 0.05, F + HZ)),
    'Radome removed in this view': L((-0.12, -0.12, F + HZ - 0.03)),
}
anchors = {}
os.makedirs(os.path.join(HERE, 'renders'), exist_ok=True)


def look(frm, to):
    cam.location = Vector(frm)
    cam.rotation_euler = (Vector(to) - Vector(frm)).to_track_quat('-Z', 'Y').to_euler()


def render(name, labels):
    bpy.context.view_layer.update()
    scene.render.filepath = os.path.join(HERE, 'renders', name)
    bpy.ops.render.render(write_still=True)
    W, H = scene.render.resolution_x, scene.render.resolution_y
    anchors[name] = {}
    for k in labels:
        c = world_to_camera_view(scene, cam, ANCH[k])
        anchors[name][k] = [c.x * W, (1 - c.y) * H]


# 1: overview from the front-left
look((-3.9, 5.4, 3.6), (0, 0.4, 2.75))
render('dish_01_overview.png', ['D64 panel at the focus (dipoles face the dish)', 'Quadripod strut (x4)',
                                '3 m reflector, f/D 0.35 (f = 1.05 m)', '128 coax in one conduit',
                                'Az-el mount', 'Pole + concrete base'])
# 2: the feed seen from the dish, radome removed
radome = bpy.data.objects.get('Radome_2mm')
if radome:
    radome.hide_render = True
fw = L((0, 0, F + HZ))
look(tuple(L((0.30, 0.22, 0.30))), tuple(fw))
cam.data.lens = 30
render('dish_02_feed_from_dish.png', ['Dipoles (8 x 8) at the focal plane', 'Feed collar clamps the D64 frame',
                                      'Radome removed in this view'])
if radome:
    radome.hide_render = False
cam.data.lens = 35
# 3: back: hub box open
lid.hide_render = True
look((3.1, -3.6, 4.6), tuple(L((0, 0, -0.2))))
render('dish_03_back_hub.png', ['RFSoC boards (x4)', 'Clock / SYSREF / PSU', 'Conduit enters hub box',
                                'Az-el mount', 'Pole + concrete base'])
lid.hide_render = False
# 4: side view: focal length
look((7.5, 1.4, 3.2), (0, 0.8, 3.0))
render('dish_04_side.png', ['D64 panel at the focus (dipoles face the dish)', '3 m reflector, f/D 0.35 (f = 1.05 m)',
                            'Hub box: 4 RFSoC + clock/SYSREF + PSU', '128 coax in one conduit', 'Az-el mount'])
json.dump(anchors, open(os.path.join(HERE, 'renders', 'dish_anchors.json'), 'w'), indent=1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, 'HoloStare-D64-dish.blend'))
