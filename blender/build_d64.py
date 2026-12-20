"""
HoloStare-D64 3-D model: the 64-element n78 fully digital staring array.

  8 front-end tiles (hardware/d64/HoloStare-D64-frontend.openboard.json: parts + F.Cu copper are
  read from the real board), 64 balun cards, 8 radiator sheets with the EMerge-optimised dipoles
  (rf2/results/best_element.json), standoffs, a finned aluminium back plate, a chassis frame, a
  radome, 128 coax cables (one TX + one RX per element) and the back-end enclosure with four
  RFSoC boards (64 ADC + 64 DAC).

Run headless:
  "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" -b --python build_d64.py

Writes HoloStare-D64.blend, renders/d64_*.png and stl/d64_*.stl (millimetres).
Panel frame: x right, y up, z out of the radiating face, origin at the aperture centre,
z = 0 on the reflector (B.Cu of the tiles).
"""
import bpy, bmesh, json, math, os
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
MM = 0.001
TILE = json.load(open(os.path.join(ROOT, 'hardware', 'd64', 'HoloStare-D64-frontend.openboard.json')))
bf = os.path.join(ROOT, 'rf2', 'results', 'best_element.json')
EL = json.load(open(bf)) if os.path.exists(bf) else dict(Ld=32.1, wd=17.55, h=16.96, g=1.13)
TW, TH, TT = 168.0, 92.0, 1.6
AX, AY = 42.0, 46.0
PW, PH = 2 * TW, 4 * TH                      # 336 x 368 mm aperture
HZ = EL['h']                                 # dipole height above the reflector
SHEET_T = 0.508
RAD_GAP = 12.0                               # radiator sheet -> radome
HOLES = [(4, 4), (TW - 4, 4), (4, TH - 4), (TW - 4, TH - 4)]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'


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
    fr4=mat('Tile_laminate', (0.04, 0.20, 0.09), rough=0.6),
    ro=mat('RO4003C', (0.85, 0.80, 0.62), rough=0.55),
    cu=mat('Copper', (0.95, 0.55, 0.32), metal=1.0, rough=0.25),
    ic=mat('IC', (0.02, 0.02, 0.02), rough=0.4),
    smd=mat('SMD', (0.35, 0.28, 0.18), rough=0.5),
    gold=mat('Gold', (0.95, 0.75, 0.35), metal=1.0, rough=0.2),
    alu=mat('Aluminium', (0.78, 0.79, 0.81), metal=1.0, rough=0.35),
    frame=mat('Frame', (0.13, 0.14, 0.16), metal=0.6, rough=0.4),
    radome=mat('Radome', (0.85, 0.87, 0.9), rough=0.25, alpha=0.12, transm=0.0),
    nylon=mat('Nylon', (0.92, 0.92, 0.88), rough=0.6),
    hdr=mat('Header', (0.05, 0.05, 0.05), rough=0.5),
)


def coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c


def add_box(bm, cx, cy, cz, sx, sy, sz, rot=0.0):
    r = bmesh.ops.create_cube(bm, size=1.0)
    vs = r['verts']
    bmesh.ops.scale(bm, vec=(sx * MM, sy * MM, sz * MM), verts=vs)
    if rot:
        bmesh.ops.rotate(bm, verts=vs, cent=(0, 0, 0), matrix=Matrix.Rotation(rot, 3, 'Z'))
    bmesh.ops.translate(bm, vec=(cx * MM, cy * MM, cz * MM), verts=vs)


def add_cyl(bm, cx, cy, cz, r, h, seg=20, axis='Z'):
    res = bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r * MM, radius2=r * MM, depth=h * MM)
    if axis != 'Z':
        bmesh.ops.rotate(bm, verts=res['verts'], cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, axis))
    bmesh.ops.translate(bm, vec=(cx * MM, cy * MM, cz * MM), verts=res['verts'])


def obj_from(bm, name, m, c, parent=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me)
    o.data.materials.append(m)
    c.objects.link(o)
    if parent:
        o.parent = parent
    return o


root = bpy.data.objects.new('HoloStare_D64', None)
scene.collection.objects.link(root)
C_T = coll('Tiles'); C_R = coll('Radiators'); C_M = coll('Mechanics')

# ---------------------------------------------------------------- one tile (from the real board)
# tile-local frame: seen from the front, board x is mirrored (parts face the back)
def tx(x): return TW / 2 - x
def ty(y): return TH / 2 - y


H_BY_FP = {'QFN': 0.9, 'LFCSP': 0.9, 'DFN': 0.75, 'SOT-89': 1.5, 'SOIC': 1.6, 'SOT-23': 1.1, '0402': 0.5,
           '1206': 1.2, 'Header': 8.5, 'SMA': 5.0, 'U.FL': 1.25, 'Pin_': 0.0, 'Hole': 0.0}


def tile_template():
    bm = bmesh.new(); add_box(bm, 0, 0, -TT / 2, TW, TH, TT)
    for hx, hy in HOLES:
        pass
    board = obj_from(bm, 'tile_laminate', M['fr4'], C_T)
    bm = bmesh.new(); add_box(bm, 0, 0, 0.0175, TW, TH, 0.035)          # B.Cu reflector, front face
    refl = obj_from(bm, 'tile_reflector_BCu', M['cu'], C_T)
    # F.Cu copper (RF microstrip, Wilkinson tree, routed control) on the back face
    bm = bmesh.new()
    for t in TILE['traces']:
        if t['layer'] != 'F.Cu':
            continue
        pts = t['points']
        for a, b in zip(pts, pts[1:]):
            ax_, ay_, bx_, by_ = tx(a['x']), ty(a['y']), tx(b['x']), ty(b['y'])
            L = math.hypot(bx_ - ax_, by_ - ay_)
            if L < 1e-4:
                continue
            add_box(bm, (ax_ + bx_) / 2, (ay_ + by_) / 2, -TT - 0.0175, L + t['width'], t['width'], 0.035,
                    math.atan2(by_ - ay_, bx_ - ax_))
    cu = obj_from(bm, 'tile_FCu_traces', M['cu'], C_T)
    groups = {}
    for c in TILE['components']:
        fp = TILE['footprints'].get(c['footprint'], {})
        body = fp.get('body') or {'w': 2, 'h': 2}
        key = next((k for k in H_BY_FP if k in c['footprint']), None)
        if key is None:
            key = '0402' if c['footprint'].startswith(('C_', 'R_', 'L_')) else 'SOIC'
        h = H_BY_FP[key]
        if h == 0:
            continue
        m = 'ic' if key in ('QFN', 'LFCSP', 'DFN', 'SOT-89', 'SOIC', 'SOT-23') else 'hdr' if key == 'Header' else \
            'gold' if key in ('SMA', 'U.FL') else 'smd'
        bm = groups.setdefault(m, bmesh.new())
        w, hh = body['w'], body['h']
        if key == 'Header':
            w, hh = (12.7, 5.08) if '2x5' in c['footprint'] else (10.16, 2.54)
            w, hh = (w, hh) if (c.get('rot', 0) % 180) else (hh, w)
            add_box(bm, tx(c['x']), ty(c['y']), -TT - h / 2, w, hh, h)
            continue
        add_box(bm, tx(c['x']), ty(c['y']), -TT - h / 2, w * 0.85, hh * 0.85, h, -math.radians(c.get('rot', 0)))
    parts = [obj_from(b, f'tile_parts_{k}', M[k], C_T) for k, b in groups.items()]
    return [board, refl, cu] + parts


tile_objs = tile_template()
tiles = []
for t in range(8):
    col, row = t % 2, t // 2
    ox, oy = -PW / 2 + TW / 2 + col * TW, PH / 2 - TH / 2 - row * TH
    e = bpy.data.objects.new(f'Tile_{t}', None); e.parent = root
    e.location = (ox * MM, oy * MM, 0); C_T.objects.link(e)
    for o in tile_objs:
        inst = o if t == 0 else o.copy()
        if t:
            C_T.objects.link(inst)
        inst.parent = e
    tiles.append(e)

# ---------------------------------------------------------------- dipoles, balun cards, standoffs
CARD_W, CARD_T = 13.0, 0.508
bm_card, bm_trace, bm_sheet, bm_dip, bm_std = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
for t in range(8):
    col, row = t % 2, t // 2
    ox, oy = -PW / 2 + col * TW, PH / 2 - row * TH          # tile top-left (front view)
    add_box(bm_sheet, ox + TW / 2, oy - TH / 2, HZ + SHEET_T / 2, TW - 0.4, TH - 0.4, SHEET_T)
    for hx, hy in HOLES:
        add_cyl(bm_std, ox + hx, oy - hy, HZ / 2, 2.5, HZ, seg=6)
    for k in range(8):
        cx, cy = ox + (k % 4) * AX + AX / 2, oy - (k // 4) * AY - AY / 2
        armL = (EL['Ld'] - EL['g']) / 2
        for s in (1, -1):        # arms along y (E-plane)
            add_box(bm_dip, cx, cy + s * (EL['g'] / 2 + armL / 2), HZ + SHEET_T + 0.0175, EL['wd'], armL, 0.035)
        add_box(bm_card, cx, cy, HZ / 2, CARD_T, CARD_W, HZ)       # vertical balun card in the E-plane
        for s in (1, -1):                                           # the two stalk strips
            add_box(bm_trace, cx + CARD_T / 2 + 0.02, cy + s * 2.6, HZ / 2, 0.035, 4.2, HZ)
obj_from(bm_sheet, 'Radiator_sheets_RO4003C', M['ro'], C_R, root)
obj_from(bm_dip, 'Dipoles_Cu', M['cu'], C_R, root)
obj_from(bm_card, 'Balun_cards', M['ro'], C_R, root)
obj_from(bm_trace, 'Balun_stalks_Cu', M['cu'], C_R, root)
std = obj_from(bm_std, 'Standoffs_nylon', M['nylon'], C_M, root)

# ---------------------------------------------------------------- back plate + frame + radome
BACK_Z = -TT - 9.0                       # thermal gap pads fill the 9 mm to the tallest parts
bm = bmesh.new(); add_box(bm, 0, 0, BACK_Z - 3, PW + 16, PH + 16, 6)
for i in range(-17, 18):                  # vertical fins, 10 mm pitch
    add_box(bm, i * 10.0, 0, BACK_Z - 6 - 15, 2.0, PH + 10, 30)
back = obj_from(bm, 'Backplate_heatsink_6061', M['alu'], C_M, root)
FRONT_Z = HZ + SHEET_T + RAD_GAP
bm = bmesh.new()
ow, oh, wall = PW + 16, PH + 16, 6.0
z0, z1 = BACK_Z, FRONT_Z
for cx_, cy_, sx, sy in ((0, oh / 2 - wall / 2, ow, wall), (0, -oh / 2 + wall / 2, ow, wall),
                         (ow / 2 - wall / 2, 0, wall, oh), (-ow / 2 + wall / 2, 0, wall, oh)):
    add_box(bm, cx_, cy_, (z0 + z1) / 2, sx, sy, z1 - z0)
frame = obj_from(bm, 'Chassis_frame', M['frame'], C_M, root)
bm = bmesh.new(); add_box(bm, 0, 0, FRONT_Z + 1.0, ow, oh, 2.0)
radome = obj_from(bm, 'Radome_2mm', M['radome'], C_M, root)
# N-type RF + power/control glands on the bottom wall
bm = bmesh.new()
for x_ in (-60, 0, 60):
    add_cyl(bm, x_, -oh / 2 - 6, (z0 + z1) / 2, 8, 12, axis='X')
obj_from(bm, 'Cable_glands', M['gold'], C_M, root)

# ---------------------------------------------------------------- coax + RFSoC back end
BE_Z0, BE_D = BACK_Z - 36 - 30, 110.0           # back-end enclosure behind the fins
bm_coax = bmesh.new()
ufl = [c for c in TILE['components'] if c['footprint'].startswith('U.FL')]
for t in range(8):
    col, row = t % 2, t // 2
    ox, oy = -PW / 2 + TW / 2 + col * TW, PH / 2 - TH / 2 - row * TH
    for c in ufl:
        x_, y_ = ox + tx(c['x']), oy + ty(c['y'])
        z_top = -TT - 1.25
        add_cyl(bm_coax, x_, y_, (z_top + BE_Z0) / 2, 0.6, z_top - BE_Z0, seg=6)
obj_from(bm_coax, 'Coax_128x_TX_RX', mat('Coax', (0.05, 0.05, 0.06), rough=0.6), C_M, root)
bm = bmesh.new()
w_, h_ = PW + 16, PH + 16
for cx_, cy_, sx, sy in ((0, h_ / 2 - 2, w_, 4), (0, -h_ / 2 + 2, w_, 4), (w_ / 2 - 2, 0, 4, h_), (-w_ / 2 + 2, 0, 4, h_)):
    add_box(bm, cx_, cy_, BE_Z0 - BE_D / 2, sx, sy, BE_D)
add_box(bm, 0, 0, BE_Z0 - BE_D - 2, w_, h_, 4)
backend = obj_from(bm, 'Backend_enclosure', M['frame'], C_M, root)
bm_pcb, bm_chip, bm_fan = bmesh.new(), bmesh.new(), bmesh.new()
for i in range(4):                                  # four RFSoC boards, standing, 25 mm apart
    x_ = -45 + i * 30
    add_box(bm_pcb, x_, 0, BE_Z0 - BE_D / 2, 1.6, PH - 20, BE_D - 14)
    add_box(bm_chip, x_ + 2.5, 30, BE_Z0 - BE_D / 2, 3.5, 45, 45)        # RFSoC + heat spreader
    for k in range(4):                                                   # RF data-converter tiles' connectors
        add_box(bm_chip, x_ + 1.6, -60 - k * 22, BE_Z0 - 18, 2.5, 18, 8)
obj_from(bm_pcb, 'RFSoC_boards_x4', mat('PCB_green', (0.05, 0.25, 0.12), rough=0.5), C_M, root)
obj_from(bm_chip, 'RFSoC_devices', M['ic'], C_M, root)

root.rotation_euler = (math.radians(90), 0, 0)     # stand the panel up, radiating towards -Y
root.location = (0, 0, 0.30)

# ---------------------------------------------------------------- stage, light, camera
bm = bmesh.new(); add_box(bm, 0, 0, -0.5, 3000, 3000, 1)
obj_from(bm, 'Floor', mat('Floor', (0.17, 0.17, 0.18), rough=0.8), coll('Stage'))
bm = bmesh.new(); add_box(bm, 0, 40, 60, 60, 40, 120); add_box(bm, 0, 40, 5, 260, 160, 10)
obj_from(bm, 'Mast_stub', M['frame'], bpy.data.collections['Stage'])
world = bpy.data.worlds.new('World'); scene.world = world
world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.02, 0.025, 0.03, 1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.45
for name, loc, energy, size in (('Key', (-0.9, -1.2, 1.4), 120, 1.2), ('Fill', (1.2, -0.8, 0.8), 45, 1.5),
                                 ('Rim', (0.3, 1.3, 1.2), 80, 1.0)):
    ld = bpy.data.lights.new(name, 'AREA'); ld.energy = energy; ld.size = size
    lo = bpy.data.objects.new(name, ld); lo.location = loc
    lo.rotation_euler = (Vector((0, 0, 0.3)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(lo)
cam = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
cam.data.lens = 40
scene.collection.objects.link(cam); scene.camera = cam


def look(frm, to):
    cam.location = frm
    cam.rotation_euler = (Vector(to) - Vector(frm)).to_track_quat('-Z', 'Y').to_euler()


scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = int(os.environ.get('SAMPLES', 48))
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
os.makedirs(os.path.join(HERE, 'renders'), exist_ok=True)


def render(name):
    if os.environ.get('NO_RENDER'):
        return
    scene.render.filepath = os.path.join(HERE, 'renders', name)
    bpy.ops.render.render(write_still=True)


look((0.72, -1.05, 0.62), (0, -0.02, 0.30))
render('d64_01_assembled.png')
radome.hide_render = True
look((0.30, -0.42, 0.46), (0.02, 0, 0.36))
render('d64_02_dipoles.png')
# radiators off: balun cards standing on the reflector
for o in bpy.data.collections['Radiators'].objects:
    if o.name.startswith(('Radiator', 'Dipoles')):
        o.hide_render = True
std.hide_render = True
look((0.22, -0.30, 0.40), (0.04, 0, 0.34))
render('d64_03_balun_cards.png')
for o in bpy.data.collections['Radiators'].objects:
    o.hide_render = False
std.hide_render = False
# back side with the heatsink removed: 64 radio chains
back.hide_render = True; frame.hide_render = True; backend.hide_render = True
for o in bpy.data.collections['Mechanics'].objects:
    if o.name.startswith(('Coax', 'RFSoC')):
        o.hide_render = True
look((-0.25, 0.42, 0.42), (0.0, 0, 0.32))
render('d64_04_front_ends.png')
for o in bpy.data.collections['Mechanics'].objects:
    o.hide_render = False
back.hide_render = True; backend.hide_render = True
look((-0.55, 0.75, 0.55), (0.0, 0.05, 0.30))
render('d64_05_backend.png')
back.hide_render = False; frame.hide_render = False; radome.hide_render = False; backend.hide_render = False

# ---------------------------------------------------------------- exports
os.makedirs(os.path.join(HERE, 'stl'), exist_ok=True)


def export(obj, fname):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.wm.stl_export(filepath=os.path.join(HERE, 'stl', fname), export_selected_objects=True,
                          global_scale=1000.0, apply_modifiers=True)


export(radome, 'd64_radome_2mm.stl')
export(frame, 'd64_chassis_frame.stl')
export(back, 'd64_backplate_heatsink.stl')
export(backend, 'd64_backend_enclosure.stl')
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, 'HoloStare-D64.blend'))
print('DONE', EL.get('Ld'), EL.get('wd'), EL.get('h'))
