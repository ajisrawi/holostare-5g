"""
HoloStare-FR1 3-D models: the 8x8 holographic surface PCB, the optimised n78 feed
antenna, and a printable enclosure (back shell, radome, feed arm, feed radome).

Run headless:
  "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" -b --python build_models.py

Writes HoloStare-FR1.blend, renders/*.png and stl/*.stl (millimetres).
Dimensions come from ../rf/results/best_patch.json and best_cell.json when present.
"""
import bpy, bmesh, json, math, os
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, '..', 'rf', 'results')
MM = 0.001


def load(name, default):
    p = os.path.join(RES, name)
    if os.path.exists(p):
        with open(p) as fh:
            d = json.load(fh)
        default.update(d.get('params', d))
    return default


FEED = load('best_patch.json', dict(L=33.0, W=44.0, h=8.0, feed=-10.0, pad=4.0, gap=1.0))
CELLG = load('best_cell.json', dict(stub_w=3.0, gap=1.0, patch_L=20.0, patch_W=26.0))

# board (matches hardware/build_board.mjs)
BW, BH, BT = 364.0, 336.0, 3.6          # hybrid: 3.0 mm F4B RF core + FR-4 control layers
X0, Y0, PITCH, N = 34.0, 8.0, 40.0, 8
HOLES = [(4.5, 4.5), (BW - 4.5, 4.5), (4.5, BH - 4.5), (BW - 4.5, BH - 4.5)]
# enclosure
WALL, DEPTH, GAP_FRONT, RADOME_T = 3.0, 28.0, 12.0, 2.0
EW, EH = BW + 2 * (WALL + 2), BH + 2 * (WALL + 2)
F_DIST = 280.0                    # feed phase centre distance in front of the surface (F/D ~ 0.8)
F_DROP = 150.0                    # feed offset below the array centre (offset-fed reflectarray)

# ---------------------------------------------------------------- scene
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0


def mat(name, rgb, metal=0.0, rough=0.5, alpha=1.0, transm=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*rgb, 1)
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rough
    if 'Transmission Weight' in b.inputs:
        b.inputs['Transmission Weight'].default_value = transm
    b.inputs['Alpha'].default_value = alpha
    return m


M = dict(
    fr4=mat('FR4', (0.05, 0.22, 0.10), rough=0.6),
    cu=mat('Copper', (0.95, 0.55, 0.32), metal=1.0, rough=0.25),
    gold=mat('ENIG', (0.95, 0.75, 0.35), metal=1.0, rough=0.2),
    ic=mat('IC', (0.02, 0.02, 0.02), rough=0.4),
    smd=mat('SMD', (0.25, 0.2, 0.15), rough=0.5),
    shell=mat('PETG_shell', (0.16, 0.17, 0.19), rough=0.45),
    radome=mat('Radome', (0.92, 0.93, 0.95), rough=0.3, alpha=0.35, transm=0.6),
    alu=mat('Aluminium', (0.8, 0.8, 0.82), metal=1.0, rough=0.35),
    nylon=mat('Nylon', (0.9, 0.9, 0.85), rough=0.6),
    brass=mat('Brass', (0.85, 0.7, 0.35), metal=1.0, rough=0.3),
)


def coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c


def box(name, c, cx, cy, cz, sx, sy, sz, m):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx * MM, sy * MM, sz * MM), verts=bm.verts)
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me)
    o.location = (cx * MM, cy * MM, cz * MM)
    o.data.materials.append(m)
    c.objects.link(o)
    return o


def cyl(name, c, cx, cy, cz, r, h, m, verts=32):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r * MM, radius2=r * MM, depth=h * MM)
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me)
    o.location = (cx * MM, cy * MM, cz * MM)
    o.data.materials.append(m)
    c.objects.link(o)
    return o


def join(objs, name):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    objs[0].name = name
    return objs[0]


def boolean(target, cutter, op='DIFFERENCE'):
    md = target.modifiers.new('b', 'BOOLEAN')
    md.object = cutter
    md.operation = op
    md.solver = 'EXACT'
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=md.name)
    bpy.data.objects.remove(cutter, do_unlink=True)


def bx(x):   # board mm -> local panel frame (centred, y up)
    return x - BW / 2


def by(y):
    return BH / 2 - y


# ---------------------------------------------------------------- surface PCB
root = bpy.data.objects.new('HoloStare_FR1', None)
scene.collection.objects.link(root)
root.rotation_euler = (math.radians(90), 0, 0)   # stand the panel up, front facing -Y
root.location = (0, 0, 0.30)

c_pcb = coll('Surface_PCB')
board = box('PCB_FR4_4L', c_pcb, 0, 0, -BT / 2, BW, BH, BT, M['fr4'])
for i, (hx, hy) in enumerate(HOLES):
    boolean(board, cyl('hole', c_pcb, bx(hx), by(hy), -BT / 2, 1.6, BT * 3, M['fr4']))

cu, diodes, backs = [], [], []
sw, gap, pL, pW = CELLG['stub_w'], CELLG['gap'], CELLG['patch_L'], CELLG['patch_W']
for r in range(N):
    for col in range(N):
        cx0, cy0 = X0 + col * PITCH, Y0 + r * PITCH
        sx1 = cx0 + 6
        px1 = sx1 + sw + gap
        ymid = cy0 + 20
        cu.append(box('stub', c_pcb, bx(sx1 + sw / 2), by(ymid), 0.0175, sw, pW, 0.035, M['gold']))
        cu.append(box('patch', c_pcb, bx(px1 + pL / 2), by(ymid), 0.0175, pL, pW, 0.035, M['gold']))
        diodes.append(box('D', c_pcb, bx(sx1 + sw + gap / 2), by(ymid), 0.35, 1.6, 0.8, 0.6, M['ic']))
        backs.append(box('R', c_pcb, bx(cx0 + 20), by(cy0 + 24.5), -BT - 0.2, 0.5, 1.0, 0.35, M['smd']))
join(cu, 'Cells_copper_F.Cu')
join(diodes, 'PIN_diodes_SMP1345')
join(backs, 'Bias_resistors_1k')
ics = []
for r in range(N):
    uy = Y0 + r * PITCH + (26 if r == 0 else 20)
    ics.append(box('U', c_pcb, bx(16), by(uy), -BT - 0.9, 3.9, 9.9, 1.6, M['ic']))
join(ics, 'Drivers_74HC595')
hdr = [box('J1', c_pcb, bx(12), by(16), -BT - 4.25, 5.08, 12.7, 8.5, M['ic'])]
for i in range(5):
    for j in range(2):
        hdr.append(box('pin', c_pcb, bx(10.73 + 2.54 * j), by(10.92 + 2.54 * i), -BT - 11, 0.64, 0.64, 6, M['gold']))
join(hdr, 'Header_J1')
for o in c_pcb.objects:
    o.parent = root

# ---------------------------------------------------------------- enclosure
c_enc = coll('Enclosure')
z_back = -BT - DEPTH
shell = box('Back_shell', c_enc, 0, 0, z_back / 2 - BT / 2 + 0.0, EW, EH, DEPTH + BT, M['shell'])
shell.location.z = ((-BT - DEPTH) + 0) / 2 * MM
inner = box('cut', c_enc, 0, 0, 0, EW - 2 * WALL, EH - 2 * WALL, DEPTH + BT, M['shell'])
inner.location.z = (WALL - (DEPTH + BT) / 2) * MM
boolean(shell, inner)
# PCB ledge + standoffs at the four mounting holes
for (hx, hy) in HOLES:
    s = cyl('boss', c_enc, bx(hx), by(hy), (-BT - (DEPTH - WALL) / 2), 3.5, DEPTH - WALL, M['shell'])
    boolean(s, cyl('screw', c_enc, bx(hx), by(hy), (-BT - (DEPTH - WALL) / 2), 1.25, DEPTH, M['shell']))
    s.parent = root
# cable slot (control cable to the Pico) and vents
boolean(shell, box('slot', c_enc, bx(12), EH / 2, -BT - 10, 18, 12, 8, M['shell']))
for k in range(6):
    boolean(shell, box('vent', c_enc, -60 + 24 * k, 0, z_back, 14, 120, 10, M['shell']))
shell.parent = root
# front bezel + radome
bezel = box('Front_bezel', c_enc, 0, 0, GAP_FRONT / 2, EW, EH, GAP_FRONT, M['shell'])
boolean(bezel, box('cut', c_enc, 0, 0, GAP_FRONT / 2, EW - 2 * WALL, EH - 2 * WALL, GAP_FRONT * 3, M['shell']))
bezel.parent = root
radome = box('Radome_2mm_PC', c_enc, 0, 0, GAP_FRONT + RADOME_T / 2, EW, EH, RADOME_T, M['radome'])
radome.parent = root

# ---------------------------------------------------------------- feed antenna (optimised)
c_feed = coll('Feed_antenna_n78')
L, W, h, fo = FEED['L'], FEED['W'], FEED['h'], FEED['feed']
G = max(L, W) + 2 * h + 30                     # ground plate size
feed_root = bpy.data.objects.new('Feed_n78', None)
scene.collection.objects.link(feed_root)
parts = [
    box('Feed_ground_1mm_Al', c_feed, 0, 0, -0.5, G, G, 1.0, M['alu']),
    box('Feed_patch_0.5mm_Cu', c_feed, 0, 0, h + 0.25, L, W, 0.5, M['cu']),
    cyl('Probe', c_feed, fo, 0, (h - FEED.get('gap', 0)) / 2, 0.65, h - FEED.get('gap', 0), M['brass']),
    box('Top_hat_pad', c_feed, fo, 0, h - FEED.get('gap', 0) - 0.25, FEED.get('pad', 1.3), FEED.get('pad', 1.3), 0.5, M['cu']),
    cyl('SMA_body', c_feed, fo, 0, -5, 3.2, 9, M['brass']),
    box('SMA_flange', c_feed, fo, 0, -1.6, 12.7, 12.7, 1.5, M['brass']),
]
for sx in (-1, 1):
    for sy in (-1, 1):
        parts.append(cyl('Standoff_nylon', c_feed, sx * (L / 2 - 3), sy * (W / 2 - 3), h / 2, 1.5, h, M['nylon']))
fr = box('Feed_radome', c_feed, 0, 0, (h + 10) / 2, G + 6, G + 6, h + 10, M['radome'])
boolean(fr, box('cut', c_feed, 0, 0, (h + 10) / 2 - 1, G + 2, G + 2, h + 10, M['radome']))
parts.append(fr)
for o in parts:
    o.parent = feed_root

# place the feed in front of / below the array, pointing at the array centre
panel_c = Vector((0, 0, 0.30))
feed_pos = Vector((0, -F_DIST * MM, 0.30 - F_DROP * MM))
feed_root.location = feed_pos
feed_root.rotation_mode = 'QUATERNION'
feed_root.rotation_quaternion = (panel_c - feed_pos).to_track_quat('Z', 'Y')

# feed arm: an L-bracket from the stand post, running under the feed (out of the beam)
# and rising to the back of the feed ground plate
c_arm = coll('Feed_arm')
toward = (panel_c - feed_pos).normalized()
back = feed_pos - toward * 0.030                 # behind the ground plate
z_low = 0.06
pts = [Vector((0, 0.025, z_low)), Vector((0, back.y, z_low)), back]


def tube(name, p0, p1):
    o = cyl(name, c_arm, 0, 0, 0, 10, (p1 - p0).length / MM + 10, M['shell'])
    o.location = (p0 + p1) / 2
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = (p1 - p0).to_track_quat('Z', 'Y')
    return o


arm = join([tube('h', pts[0], pts[1]), tube('v', pts[1], pts[2]),
            cyl('mount', c_arm, back.x, back.y, back.z, 14, 6, M['shell'])], 'Feed_arm_20mm_tube')

# ---------------------------------------------------------------- stand + lights + camera
box('Desk', coll('Stage'), 0, 0, -0.5, 2000, 2000, 1, mat('Desk', (0.18, 0.17, 0.16), rough=0.8)).location.z = -0.0005
base = box('Stand_base', bpy.data.collections['Stage'], 0, 30, 5, 220, 140, 10, M['shell'])
post = box('Stand_post', bpy.data.collections['Stage'], 0, 30, 60, 40, 30, 120, M['shell'])
base.location = (0, 0.03, 0.005)
post.location = (0, 0.04, 0.06)

world = bpy.data.worlds.new('World'); scene.world = world
world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.02, 0.025, 0.03, 1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.4
for name, loc, energy, size in (('Key', (-0.9, -1.2, 1.4), 110, 1.2), ('Fill', (1.2, -0.8, 0.8), 40, 1.5),
                                 ('Rim', (0.3, 1.2, 1.2), 60, 1.0)):
    ld = bpy.data.lights.new(name, 'AREA'); ld.energy = energy; ld.size = size
    lo = bpy.data.objects.new(name, ld); lo.location = loc
    lo.rotation_euler = (Vector((0, 0, 0.3)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(lo)
cam = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
cam.data.lens = 40
scene.collection.objects.link(cam)
scene.camera = cam


def look(frm, to):
    cam.location = frm
    cam.rotation_euler = (Vector(to) - Vector(frm)).to_track_quat('-Z', 'Y').to_euler()


scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 48
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
os.makedirs(os.path.join(HERE, 'renders'), exist_ok=True)


def render(name):
    if os.environ.get('NO_RENDER'):
        return
    scene.render.filepath = os.path.join(HERE, 'renders', name)
    bpy.ops.render.render(write_still=True)


# 1) assembled, 3/4 front view
look((0.75, -1.05, 0.62), (0, -0.08, 0.25))
render('01_assembled.png')
# 2) radome + bezel off: the copper cells and diodes
radome.hide_render = True; bezel.hide_render = True
look((0.35, -0.55, 0.42), (0.02, 0, 0.32))
render('02_surface_cells.png')
radome.hide_render = False; bezel.hide_render = False
# 3) feed antenna close-up, radome hidden
fr.hide_render = True
fp = feed_root.matrix_world.translation
toward = (panel_c - fp).normalized()
look(tuple(fp + toward * 0.16 + Vector((0.09, 0, 0.03))), tuple(fp))
render('03_feed_antenna.png')
fr.hide_render = False

# ---------------------------------------------------------------- exports
os.makedirs(os.path.join(HERE, 'stl'), exist_ok=True)


def export(obj, fname):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.wm.stl_export(filepath=os.path.join(HERE, 'stl', fname), export_selected_objects=True,
                          global_scale=1000.0, apply_modifiers=True)


export(shell, 'back_shell.stl')
export(bezel, 'front_bezel.stl')
export(radome, 'radome_2mm.stl')
export(fr, 'feed_radome.stl')
export(arm, 'feed_arm.stl')
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, 'HoloStare-FR1.blend'))
print('DONE', FEED, CELLG)
