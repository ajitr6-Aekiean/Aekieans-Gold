"""
Vande Bharat - Chenab Bridge Edition : 3D anamorphic LED setup (Blender 4.2 LTS or newer)

Builds the whole production file from the LED geometry in the storyboard:
  * outside 90 deg corner, LEFT face 7.0 m wide, RIGHT face 4.5 m wide, both 2.5 m high
  * one fixed viewer (sweet spot) in front of the corner

Scenes created
  CONTENT           the 3D world (tunnel, rails, train, title) + 2 off-axis LED cameras
                    CAM_LED_LEFT_7m   -> renders the exact pixels for the 7 m face
                    CAM_LED_RIGHT_4p5m-> renders the exact pixels for the 4.5 m face
                    CAM_VIEWER        -> plain view from the sweet spot (what the illusion should look like)
  AUDIENCE_PREVIEW  stall mock-up: the two LED faces play the rendered pixels,
                    seen from the sweet spot (CAM_AUDIENCE) and from an off-axis spot (CAM_OFFAXIS)

Run headless:   blender -b -P build_anamorphic.py -- <out_dir>
(or with the `bpy` python module:  python build_anamorphic.py <out_dir>)

Change the PARAMETERS block when the LED pixel map / real viewing spot are confirmed,
then re-run: every camera is recomputed from these numbers.
"""
import math, os, sys
import bpy, bmesh
from mathutils import Vector, Matrix

# ----------------------------------------------------------------------------- PARAMETERS
LEFT_W   = 7.0     # m, long face (audience left)
RIGHT_W  = 4.5     # m, short face (audience right)
LED_H    = 2.5     # m, both faces
LED_Z0   = 0.50    # m, height of LED bottom edge above stall floor  (ASSUMED - confirm on site)
PITCH_MM = 2.5     # mm pixel pitch (ASSUMED P2.5 -> 2800x1000 + 1800x1000) - confirm with LED vendor
VIEW_DIST  = 8.0   # m, viewer distance from the corner along the 45 deg bisector (ASSUMED)
VIEW_ANGLE = 45.0  # deg, 45 = on the bisector. <45 moves viewer toward the 4.5 m face side
EYE_H    = 1.65    # m, eye height of a standing adult
FPS      = 25
FRAME_SAMPLE = 112 # frame rendered for the sample (nose fully out of the corner)
SAMPLES_CONTENT = 64
SAMPLES_PREVIEW = 64

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
OUT = os.path.abspath(argv[0] if argv else os.path.join(os.path.dirname(__file__), "out"))
DO_RENDER = "--no-render" not in argv
TEST = "--test" in argv          # quick low-res check
if TEST: SAMPLES_CONTENT = SAMPLES_PREVIEW = 12
os.makedirs(OUT, exist_ok=True)

LED_Z1 = LED_Z0 + LED_H
PX_L = round(LEFT_W * 1000 / PITCH_MM)
PX_R = round(RIGHT_W * 1000 / PITCH_MM)
PX_H = round(LED_H * 1000 / PITCH_MM)

# World layout (metres, Z up). Corner edge on the Z axis at the origin.
#   LEFT face : plane y = 0, x in [-LEFT_W, 0], faces the audience (-Y)
#   RIGHT face: plane x = 0, y in [0, RIGHT_W], faces the audience (+X)
#   Audience in the quadrant x > 0, y < 0. Virtual world "behind" the LED: x < 0, y > 0.
a = math.radians(VIEW_ANGLE)
EYE = Vector((VIEW_DIST * math.sin(a), -VIEW_DIST * math.cos(a), EYE_H))

FACES = {
    #        origin (bottom-left as seen by audience), u (rightwards), normal (towards audience), width, px
    "LEFT_7m":   dict(o=Vector((-LEFT_W, 0, LED_Z0)), u=Vector((1, 0, 0)), n=Vector((0, -1, 0)), w=LEFT_W, px=PX_L),
    "RIGHT_4p5m": dict(o=Vector((0, 0, LED_Z0)),       u=Vector((0, 1, 0)), n=Vector((1, 0, 0)),  w=RIGHT_W, px=PX_R),
}

# ----------------------------------------------------------------------------- helpers
def new_scene(name):
    sc = bpy.data.scenes.new(name)
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.use_denoising = True
    sc.render.fps = FPS
    sc.unit_settings.system = "METRIC"
    return sc

def link(obj, sc, coll=None):
    (coll or sc.collection).objects.link(obj)
    return obj

def mesh_obj(name, verts, faces, sc, coll=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    return link(bpy.data.objects.new(name, me), sc, coll)

def box(name, sc, size, loc, coll=None, rot=(0, 0, 0)):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    bm.to_mesh(me); bm.free()
    ob = link(bpy.data.objects.new(name, me), sc, coll)
    ob.location = loc; ob.rotation_euler = rot
    return ob

def mat(name, base=(0.8, 0.8, 0.8), rough=0.5, metal=0.0, emit=None, estr=0.0, coat=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*base, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = estr
    return m

def emit_mat(name, color, strength):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    e = nt.nodes.new("ShaderNodeEmission"); o = nt.nodes.new("ShaderNodeOutputMaterial")
    e.inputs[0].default_value = (*color, 1); e.inputs[1].default_value = strength
    nt.links.new(e.outputs[0], o.inputs[0])
    return m

def assign(ob, m):
    ob.data.materials.clear(); ob.data.materials.append(m)

def smooth(ob, subd=0):
    for p in ob.data.polygons: p.use_smooth = True
    if subd:
        md = ob.modifiers.new("Subd", "SUBSURF"); md.levels = subd; md.render_levels = subd

def look_at(ob, target):
    d = (Vector(target) - ob.location)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

def area_light(name, sc, loc, target, energy, size, color=(1, 1, 1), coll=None, shape="RECTANGLE", size_y=None):
    ld = bpy.data.lights.new(name, "AREA"); ld.energy = energy; ld.color = color
    ld.shape = shape; ld.size = size; ld.size_y = size_y or size
    ob = link(bpy.data.objects.new(name, ld), sc, coll); ob.location = loc; look_at(ob, target)
    return ob

def spot(name, sc, loc, target, energy, angle, color=(1, 1, 1), coll=None, blend=0.3, radius=0.05):
    ld = bpy.data.lights.new(name, "SPOT"); ld.energy = energy; ld.color = color
    ld.spot_size = math.radians(angle); ld.spot_blend = blend; ld.shadow_soft_size = radius
    ob = link(bpy.data.objects.new(name, ld), sc, coll); ob.location = loc; look_at(ob, target)
    return ob

# start clean
for sc in list(bpy.data.scenes):
    if sc.name != "Scene": bpy.data.scenes.remove(sc)
for ob in list(bpy.data.objects): bpy.data.objects.remove(ob)
for blk in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.curves, bpy.data.images):
    for d in list(blk): blk.remove(d)

# ============================================================================= CONTENT SCENE
S = bpy.data.scenes["Scene"]; S.name = "CONTENT"
S.render.engine = "CYCLES"; S.cycles.device = "CPU"; S.cycles.samples = SAMPLES_CONTENT
S.cycles.use_denoising = True; S.render.fps = FPS
S.frame_start, S.frame_end = 1, 5 * FPS          # shot 01 "The arrival", 0-5 s
S.frame_current = FRAME_SAMPLE
S.view_settings.view_transform = "AgX"; S.view_settings.look = "AgX - Medium High Contrast"
S.cycles.max_bounces = 6; S.cycles.caustics_reflective = False; S.cycles.caustics_refractive = False
S.render.film_transparent = False

def coll(name, parent=None):
    c = bpy.data.collections.new(name); (parent or S.collection).children.link(c); return c

C_LED = coll("00_LED_GUIDES (not rendered)")
C_FRAME = coll("10_FRAME_BOX")
C_ENV = coll("20_TUNNEL_ENV")
C_TRAIN = coll("30_TRAIN")
C_TXT = coll("40_TITLE")
C_LGT = coll("50_LIGHTS")
C_CAM = coll("90_CAMERAS")

W = S.world = bpy.data.worlds.new("World_Content"); W.use_nodes = True
W.node_tree.nodes["Background"].inputs[0].default_value = (0.0, 0.0, 0.0, 1)

# --- LED guide planes (wireframe in viewport, never rendered)
def led_plane(name, f, sc, coll_):
    o, u, w = f["o"], f["u"], f["w"]; z = Vector((0, 0, LED_H))
    ob = mesh_obj(name, [o, o + u * w, o + u * w + z, o + z], [(0, 1, 2, 3)], sc, coll_)
    me = ob.data; uv = me.uv_layers.new(name="UV")
    for li, c in zip(me.loops, [(0, 0), (1, 0), (1, 1), (0, 1)]): uv.data[li.index].uv = c
    return ob
for k, f in FACES.items():
    g = led_plane("LED_GUIDE_" + k, f, S, C_LED)
    g.display_type = "WIRE"; g.hide_render = True; g.show_in_front = True

# --- recessed frame box around the whole L-shaped canvas (sells the "window" depth)
M_T, M_S, M_B = 0.16, 0.16, 0.30   # frame band widths seen on the LED: top, sides, bottom lip
DEPTH = 0.70        # recess depth of the box ceiling / end walls behind the LED
LIP_D = 0.12        # depth of the bottom lip (the train nose overhangs it -> pop-out cue)
LIP = LED_Z0 + M_B  # top of the bottom lip
ZF = LED_Z0 + 0.02  # virtual floor (rails) height, below the lip
ZT = LED_Z1 - M_T   # virtual ceiling height of the box
M = M_S
EPS = 0.01
m_frame = mat("Frame_Gunmetal", (0.05, 0.055, 0.06), 0.32, 0.85)
m_frame_in = mat("Frame_Inner", (0.03, 0.03, 0.035), 0.35, 0.7)
m_strip = emit_mat("Frame_OrangeStrip", (1.0, 0.33, 0.04), 18.0)

xl = -LEFT_W; yr = RIGHT_W
fv, ff = [], []
def quad(p):
    i = len(fv); fv.extend(p); ff.append((i, i + 1, i + 2, i + 3))
# front bands lying just behind the LED planes
quad([Vector((xl, EPS, LED_Z0)), Vector((0, EPS, LED_Z0)), Vector((0, EPS, LIP)), Vector((xl, EPS, LIP))])
quad([Vector((xl, EPS, ZT)), Vector((0, EPS, ZT)), Vector((0, EPS, LED_Z1)), Vector((xl, EPS, LED_Z1))])
quad([Vector((xl, EPS, LIP)), Vector((xl + M_S, EPS, LIP)), Vector((xl + M_S, EPS, ZT)), Vector((xl, EPS, ZT))])
quad([Vector((-EPS, 0, LED_Z0)), Vector((-EPS, yr, LED_Z0)), Vector((-EPS, yr, LIP)), Vector((-EPS, 0, LIP))])
quad([Vector((-EPS, 0, ZT)), Vector((-EPS, yr, ZT)), Vector((-EPS, yr, LED_Z1)), Vector((-EPS, 0, LED_Z1))])
quad([Vector((-EPS, yr - M_S, LIP)), Vector((-EPS, yr, LIP)), Vector((-EPS, yr, ZT)), Vector((-EPS, yr - M_S, ZT))])
front = mesh_obj("FRAME_FrontBands", fv, ff, S, C_FRAME); assign(front, m_frame)
# recess: box ceiling L-strip, bottom lip (top + back face), left & right end walls
fv, ff = [], []
quad([Vector((xl + M_S, 0, ZT)), Vector((0, 0, ZT)), Vector((-DEPTH, DEPTH, ZT)), Vector((xl + M_S, DEPTH, ZT))])
quad([Vector((0, 0, ZT)), Vector((0, yr - M_S, ZT)), Vector((-DEPTH, yr - M_S, ZT)), Vector((-DEPTH, DEPTH, ZT))])
quad([Vector((xl + M_S, 0, LIP)), Vector((0, 0, LIP)), Vector((-LIP_D, LIP_D, LIP)), Vector((xl + M_S, LIP_D, LIP))])
quad([Vector((0, 0, LIP)), Vector((0, yr - M_S, LIP)), Vector((-LIP_D, yr - M_S, LIP)), Vector((-LIP_D, LIP_D, LIP))])
quad([Vector((xl + M_S, LIP_D, ZF)), Vector((-LIP_D, LIP_D, ZF)), Vector((-LIP_D, LIP_D, LIP)), Vector((xl + M_S, LIP_D, LIP))])
quad([Vector((-LIP_D, LIP_D, ZF)), Vector((-LIP_D, yr - M_S, ZF)), Vector((-LIP_D, yr - M_S, LIP)), Vector((-LIP_D, LIP_D, LIP))])
quad([Vector((xl + M_S, 0, ZF)), Vector((xl + M_S, DEPTH, ZF)), Vector((xl + M_S, DEPTH, ZT)), Vector((xl + M_S, 0, ZT))])
quad([Vector((0, yr - M_S, ZF)), Vector((-DEPTH, yr - M_S, ZF)), Vector((-DEPTH, yr - M_S, ZT)), Vector((0, yr - M_S, ZT))])
inner = mesh_obj("FRAME_RecessWalls", fv, ff, S, C_FRAME); assign(inner, m_frame_in)
# thin orange light strip along the back edge of the recess ceiling
fv, ff = [], []
s_w = 0.035
quad([Vector((xl + M, DEPTH - s_w, ZT - 0.005)), Vector((-DEPTH, DEPTH - s_w, ZT - 0.005)),
      Vector((-DEPTH, DEPTH, ZT - 0.005)), Vector((xl + M, DEPTH, ZT - 0.005))])
quad([Vector((-DEPTH + s_w, DEPTH, ZT - 0.005)), Vector((-DEPTH + s_w, yr - M, ZT - 0.005)),
      Vector((-DEPTH, yr - M, ZT - 0.005)), Vector((-DEPTH, DEPTH, ZT - 0.005))])
strip = mesh_obj("FRAME_LightStrip", fv, ff, S, C_FRAME); assign(strip, m_strip)

# --- track axis: train runs from deep behind the 7 m face out through the corner
D = Vector((1.0, -0.16, 0)).normalized()          # direction of travel (toward the audience)
N_ = Vector((-D.y, D.x, 0))                        # left of travel direction (horizontal)
def P(s, side=0.0, z=ZF):                          # point on the track frame
    return Vector((0, 0, z)) + D * s + N_ * side
S_PORTAL = -8.6     # tunnel portal distance behind the corner (chosen so it stays behind both faces)
S_END = -140.0

m_ground = mat("Ground_Ballast", (0.035, 0.033, 0.032), 0.85)
m_rock = mat("Portal_Concrete", (0.03, 0.03, 0.032), 0.8)
m_tunnel = mat("Tunnel_Lining", (0.045, 0.045, 0.047), 0.55, 0.1)
m_rail = mat("Rail_Steel", (0.7, 0.7, 0.72), 0.18, 1.0)
m_sleeper = mat("Sleeper_Concrete", (0.16, 0.155, 0.15), 0.75)
m_tlight = emit_mat("Tunnel_LightStrip", (1.0, 0.78, 0.55), 22.0)
m_orange_led = emit_mat("Portal_OrangeLED", (1.0, 0.36, 0.05), 25.0)
# noise bump on concrete / lining
for mm in (m_rock, m_tunnel, m_ground):
    nt = mm.node_tree; n = nt.nodes.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = 6.0
    n.inputs["Detail"].default_value = 8.0
    bu = nt.nodes.new("ShaderNodeBump"); bu.inputs["Strength"].default_value = 0.25
    nt.links.new(n.outputs["Fac"], bu.inputs["Height"])
    nt.links.new(bu.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])

# ground (big floor behind the LED at the opening's floor height)
box("ENV_Ground", S, (80, 80, 0.1), (-40, 40, ZF - 0.05), C_ENV).data.materials.append(m_ground)

# tunnel tube: arched profile extruded along D
TW, TH_WALL, TR = 2.3, 1.15, 2.3   # half width, straight wall height, arch radius (= half width)
prof = [(-TW, 0.0), (-TW, TH_WALL)]
for i in range(1, 24):
    t = math.pi - math.pi * i / 24
    prof.append((TR * math.cos(t), TH_WALL + TR * math.sin(t) * 0.78))
prof += [(TW, TH_WALL), (TW, 0.0)]
verts, faces = [], []
for s in (S_PORTAL, S_END):
    for sx, sz in prof: verts.append(P(s, -sx, ZF + sz))
n = len(prof)
for i in range(n - 1): faces.append((i, i + 1, n + i + 1, n + i))
tube = mesh_obj("ENV_TunnelTube", verts, faces, S, C_ENV); assign(tube, m_tunnel)
for p in tube.data.polygons: p.use_smooth = True
# tunnel end cap (very far, black)
cap = mesh_obj("ENV_TunnelEnd", [P(S_END + 0.1, -sx, ZF + sz) for sx, sz in prof], [list(range(n))], S, C_ENV)
assign(cap, emit_mat("Black", (0, 0, 0), 0))

# portal wall: big plane with the arch cut out (perpendicular to D)
outer = 26.0; top = 16.0
pv = [P(S_PORTAL, -sx, ZF + sz) for sx, sz in prof]
pv += [P(S_PORTAL, -outer, ZF), P(S_PORTAL, -outer, ZF + top), P(S_PORTAL, outer, ZF + top), P(S_PORTAL, outer, ZF)]
iL, iTL, iTR, iR = n, n + 1, n + 2, n + 3
pf = []
# fan the arch to the top edge
for i in range(n - 1):
    pf.append((i, i + 1, iTL if i < (n - 1) / 2 else iTR))
pf.append((0, iTL, iL))            # left of arch
pf.append((n - 1, iR, iTR))        # right of arch
mid = (n - 1) // 2
portal = mesh_obj("ENV_PortalWall", pv, pf, S, C_ENV); assign(portal, m_rock)
# make sure top-centre gap is closed
bm = bmesh.new(); bm.from_mesh(portal.data)
bm.verts.ensure_lookup_table()
try: bm.faces.new((bm.verts[mid], bm.verts[iTR], bm.verts[iTL]))
except ValueError: pass
bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(portal.data); bm.free()

# lit portal rim (orange LED arch) + concrete arch ring
rim_v, rim_f = [], []
for k, (sx, sz) in enumerate(prof):
    r = Vector((sx, sz - TH_WALL * 0));
    rim_v.append(P(S_PORTAL + 0.06, -sx * 1.04, ZF + sz * 1.035))
    rim_v.append(P(S_PORTAL + 0.06, -sx * 1.075, ZF + sz * 1.07))
for k in range(n - 1):
    rim_f.append((2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1))
rim = mesh_obj("ENV_PortalOrangeRim", rim_v, rim_f, S, C_ENV); assign(rim, m_orange_led)

# vertical orange LED pilasters on the portal wall (depth cues on both LED faces)
for side in (-3.4, -5.2, -8.0, 3.6, 5.6, 8.5, 12.0):
    b = box("ENV_Pilaster", S, (0.12, 0.25, 4.5), P(S_PORTAL + 0.15, side, ZF + 2.25), C_ENV,
            rot=(0, 0, math.atan2(D.y, D.x)))
    assign(b, m_orange_led if abs(side) < 6 else m_tlight)

# rails + sleepers (from just in front of the corner to the tunnel end)
GAUGE = 0.36
S0 = -0.25
L = S0 - S_END
# rails + sleepers built as one mesh, then cut exactly at the back of the bottom lip so no track
# geometry sits in front of the LED planes (it would show up below the lip / outside the LED)
ROT = Matrix.Rotation(math.atan2(D.y, D.x), 4, "Z")
tbm = bmesh.new()
def tbox(size, center, mat_index):
    g = bmesh.ops.create_cube(tbm, size=1.0)
    vs = g["verts"]
    bmesh.ops.scale(tbm, vec=Vector(size), verts=vs)
    bmesh.ops.transform(tbm, matrix=ROT, verts=vs)
    bmesh.ops.translate(tbm, vec=center, verts=vs)
    for f_ in {f for v in vs for f in v.link_faces}: f_.material_index = mat_index
for side in (-GAUGE, GAUGE):
    tbox((L, 0.035, 0.06), P((S0 + S_END) / 2, side, ZF + 0.07), 0)
s_ = S0
while s_ > S_END:
    tbox((0.12, 1.05, 0.05), P(s_, 0, ZF + 0.025), 1); s_ -= 0.32
bmesh.ops.bisect_plane(tbm, geom=tbm.verts[:] + tbm.edges[:] + tbm.faces[:],
                       plane_co=(0, LIP_D + 0.005, 0), plane_no=(0, 1, 0), clear_inner=True)
tme = bpy.data.meshes.new("ENV_Track"); tbm.to_mesh(tme); tbm.free()
track = link(bpy.data.objects.new("ENV_Track", tme), S, C_ENV)
track.data.materials.append(m_rail); track.data.materials.append(m_sleeper)

# tunnel light strips (converging lines = depth) on both upper walls + crown
for side, zz in ((TW - 0.02, TH_WALL + 0.25), (-(TW - 0.02), TH_WALL + 0.25)):
    lt = box("ENV_TunnelLight", S, (1.2, 0.04, 0.07), P(S_PORTAL - 1.0, -side, ZF + zz), C_ENV,
             rot=(0, 0, math.atan2(D.y, D.x)))
    assign(lt, m_tlight)
    ar = lt.modifiers.new("Array", "ARRAY"); ar.count = 40; ar.relative_offset_displace = (-3.2 / 1.2, 0, 0)
cr = box("ENV_TunnelCrownLight", S, (0.6, 0.18, 0.03), P(S_PORTAL - 2.0, 0, ZF + TH_WALL + TR * 0.78 - 0.03), C_ENV,
         rot=(0, 0, math.atan2(D.y, D.x)))
assign(cr, emit_mat("Tunnel_CrownLight", (0.55, 0.75, 1.0), 14.0))
ar = cr.modifiers.new("Array", "ARRAY"); ar.count = 30; ar.relative_offset_displace = (-4.5 / 0.6, 0, 0)

# ------------------------------------------------------------------ TRAIN (procedural semi-high-speed EMU)
TL_W, TL_H, NOSE = 1.45, 1.72, 2.9   # body width, height, nose length (scaled to the 2.5 m LED)
COACH = 9.0
GAP = 0.18
CLEAR = LIP - 0.05                   # body bottom height (just under the lip top)

def superellipse(hw, hh, cz, nseg=36, ex=4.0):
    pts = []
    for i in range(nseg):
        t = 2 * math.pi * i / nseg
        c, s = math.cos(t), math.sin(t)
        y = hw * math.copysign(abs(c) ** (2 / ex), c)
        z = cz + hh * math.copysign(abs(s) ** (2 / ex), s)
        pts.append((y, z))
    return pts

def loft_coach(name, nose_front, nose_rear):
    xs = []
    def ring_at(x, t):     # t: 0 = full section, 1 = nose tip
        top = TL_H * (1 - 0.60 * t ** 1.7)
        bot = TL_H * (0.20 * t ** 2.6)
        wf = max(0.24, math.sqrt(max(0.0, 1 - t ** 2.3)))
        hw = TL_W / 2 * wf; hh = (top - bot) / 2; cz = (top + bot) / 2
        return [(x, y, z) for y, z in superellipse(hw, hh, cz)]
    rear_x = -COACH
    if nose_rear:
        for i in range(18, 0, -1):
            t = i / 18; xs.append((rear_x + NOSE * (1 - t), t))
    else:
        xs += [(rear_x, 0.06), (rear_x + 0.05, 0.0)]
    for x in (-COACH * 0.75, -COACH * 0.5, -COACH * 0.25):
        if (not nose_front or x < -NOSE) and (not nose_rear or x > rear_x + NOSE): xs.append((x, 0.0))
    if nose_front:
        for i in range(0, 25):
            t = i / 24; xs.append((-NOSE * (1 - t), t))
    else:
        xs += [(-0.05, 0.0), (0.0, 0.06)]
    xs.sort(key=lambda a: a[0])
    verts, faces = [], []
    for x, t in xs: verts += ring_at(x, t)
    nseg = 36
    for r in range(len(xs) - 1):
        for i in range(nseg):
            a0 = r * nseg + i; a1 = r * nseg + (i + 1) % nseg
            faces.append((a0, a1, a1 + nseg, a0 + nseg))
    faces.append(tuple(range(nseg))[::-1])
    last = (len(xs) - 1) * nseg
    faces.append(tuple(range(last, last + nseg)))
    ob = mesh_obj(name, verts, faces, S, C_TRAIN)
    smooth(ob, 2)
    return ob

# livery shader driven by object-space coordinates
def livery():
    m = bpy.data.materials.new("Train_Livery"); m.use_nodes = True
    nt = m.node_tree; nd = nt.nodes; lk = nt.links
    bsdf = nd["Principled BSDF"]; out = nd["Material Output"]
    tc = nd.new("ShaderNodeTexCoord"); sep = nd.new("ShaderNodeSeparateXYZ")
    lk.new(tc.outputs["Object"], sep.inputs[0])
    def cmp(op, inp, val):
        n_ = nd.new("ShaderNodeMath"); n_.operation = op; lk.new(inp, n_.inputs[0]); n_.inputs[1].default_value = val; return n_.outputs[0]
    def mul(a_, b_):
        n_ = nd.new("ShaderNodeMath"); n_.operation = "MULTIPLY"; lk.new(a_, n_.inputs[0]); lk.new(b_, n_.inputs[1]); return n_.outputs[0]
    def mix(fac, c1, c2):    # c1 where fac = 0, c2 where fac = 1  (colour)
        n_ = nd.new("ShaderNodeMix"); n_.data_type = "RGBA"; lk.new(fac, n_.inputs["Factor"])
        if isinstance(c1, tuple): n_.inputs[6].default_value = (*c1, 1)
        else: lk.new(c1, n_.inputs[6])
        n_.inputs[7].default_value = (*c2, 1)
        return n_.outputs[2]
    def mixf(fac, v1, v2):
        n_ = nd.new("ShaderNodeMix"); n_.data_type = "FLOAT"; lk.new(fac, n_.inputs["Factor"])
        if isinstance(v1, float): n_.inputs[2].default_value = v1
        else: lk.new(v1, n_.inputs[2])
        n_.inputs[3].default_value = v2; return n_.outputs[0]
    X, Z = sep.outputs[0], sep.outputs[2]
    zl = cmp("LESS_THAN", Z, TL_H * 0.30)                      # lower skirt
    win = mul(cmp("GREATER_THAN", Z, TL_H * 0.56), cmp("LESS_THAN", Z, TL_H * 0.80))
    win = mul(win, cmp("LESS_THAN", X, -NOSE - 0.15))           # body window band
    ws = mul(cmp("GREATER_THAN", Z, TL_H * 0.47), cmp("GREATER_THAN", X, -NOSE * 0.92))
    ws = mul(ws, cmp("LESS_THAN", X, -NOSE * 0.30))             # wrap-around windshield on the nose
    stripe = mul(cmp("GREATER_THAN", Z, TL_H * 0.30), cmp("LESS_THAN", Z, TL_H * 0.335))
    col = mix(zl, (0.85, 0.21, 0.015), (0.06, 0.065, 0.07))   # orange over dark grey
    col = mix(stripe, col, (0.75, 0.75, 0.78))                 # silver pin stripe
    glass = nd.new("ShaderNodeMath"); glass.operation = "MAXIMUM"; lk.new(win, glass.inputs[0]); lk.new(ws, glass.inputs[1])
    col = mix(glass.outputs[0], col, (0.004, 0.005, 0.006))
    lk.new(col, bsdf.inputs["Base Color"])
    lk.new(mixf(glass.outputs[0], 0.28, 0.04), bsdf.inputs["Roughness"])
    bsdf.inputs["Coat Weight"].default_value = 0.6; bsdf.inputs["Coat Roughness"].default_value = 0.05
    # warm interior glow through the side windows
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.72, 0.42, 1)
    fr = nd.new("ShaderNodeMath"); fr.operation = "FRACT"
    dv = nd.new("ShaderNodeMath"); dv.operation = "DIVIDE"; lk.new(X, dv.inputs[0]); dv.inputs[1].default_value = 0.95
    lk.new(dv.outputs[0], fr.inputs[0])
    pane = cmp("LESS_THAN", fr.outputs[0], 0.80)
    lk.new(mixf(mul(win, pane), 0.0, 0.35), bsdf.inputs["Emission Strength"])
    return m
m_liv = livery()
m_bogie = mat("Bogie", (0.02, 0.02, 0.02), 0.6, 0.5)
m_head = emit_mat("Headlight", (1.0, 0.97, 0.9), 60.0)
m_drl = emit_mat("DRL_Strip", (1.0, 1.0, 1.0), 30.0)
m_gap = mat("Gangway", (0.01, 0.01, 0.01), 0.9)

RIG = bpy.data.objects.new("TRAIN_RIG", None); link(RIG, S, C_TRAIN); RIG.empty_display_size = 1.0
RIG.rotation_euler = (0, 0, math.atan2(D.y, D.x))
coaches = []
x0 = 0.0
for i in range(5):
    c = loft_coach(f"TRAIN_Coach_{i+1}", nose_front=(i == 0), nose_rear=False)
    assign(c, m_liv); c.parent = RIG; c.location = (x0, 0, CLEAR - ZF)
    # bogies
    for bx in (-1.6, -COACH + 1.6) if i else (-2.3, -COACH + 1.6):
        bh = CLEAR - ZF - 0.12
        b = box("TRAIN_Bogie", S, (1.4, TL_W * 0.75, bh), (x0 + bx, 0, 0.11 + bh / 2), C_TRAIN); assign(b, m_bogie); b.parent = RIG
    if i:
        g = box("TRAIN_Gangway", S, (GAP + 0.1, TL_W * 0.8, TL_H * 0.85), (x0 + 0.04, 0, CLEAR - ZF + TL_H * 0.45), C_TRAIN)
        assign(g, m_gap); g.parent = RIG
    coaches.append(c)
    x0 -= COACH + GAP
# headlights + DRL placed on the nose surface (local train coords; nose tip at x = 0)
def nose_pt(t, frac_w, frac_h):
    top = TL_H * (1 - 0.60 * t ** 1.7); bot = TL_H * (0.20 * t ** 2.6)
    hw = TL_W / 2 * max(0.24, math.sqrt(max(0.0, 1 - t ** 2.3)))
    return -NOSE * (1 - t), hw * frac_w, CLEAR - ZF + bot + (top - bot) * frac_h
for sy in (-1, 1):
    x_, y_, z_ = nose_pt(0.90, 0.80, 0.42)
    h = box("TRAIN_Headlight", S, (0.10, 0.20, 0.07), (x_ + 0.02, sy * y_, z_), C_TRAIN)
    h.rotation_euler = (0, 0, -sy * 0.75); assign(h, m_head); h.parent = RIG
    x_, y_, z_ = nose_pt(0.72, 0.97, 0.55)
    d_ = box("TRAIN_DRL", S, (0.42, 0.025, 0.022), (x_, sy * (y_ + 0.005), z_), C_TRAIN)
    d_.rotation_euler = (0, 0, -sy * 0.40); assign(d_, m_drl); d_.parent = RIG
RIG.location = P(0)

# headlight beams (parented, move with the train)
for sy in (-1, 1):
    sp = spot("LGT_HeadBeam", S, (0, 0, 0), (1, 0, 0), 900, 32, (1, 0.95, 0.85), C_LGT, blend=0.6, radius=0.04)
    x_, y_, z_ = nose_pt(0.90, 0.80, 0.42)
    sp.parent = RIG; sp.location = (x_ + 0.15, sy * y_, z_)
    sp.rotation_euler = (0, math.radians(-84), 0)   # -Z -> forward, slightly down

# train move: nose comes out of the tunnel to just past the corner (ease out)
def train_key(frame, s):
    RIG.location = P(s); RIG.keyframe_insert("location", frame=frame)
train_key(1, -26.0)
train_key(int(4.4 * FPS), 1.30)
train_key(5 * FPS, 1.38)
for fc in RIG.animation_data.action.fcurves:
    for kp in fc.keyframe_points: kp.interpolation = "SINE"; kp.easing = "EASE_OUT"

# ------------------------------------------------------------------ TITLE
m_title = mat("Title_White", (0.95, 0.95, 0.95), 0.25, 0.0, (1, 1, 1), 2.2)
m_title_side = mat("Title_Orange", (1.0, 0.35, 0.05), 0.3, 0.0, (1.0, 0.33, 0.04), 6.0)
cu = bpy.data.curves.new("TITLE_SemiHighSpeed", "FONT")
cu.body = "SEMI-HIGH-SPEED"; cu.size = 0.23; cu.extrude = 0.035; cu.bevel_depth = 0.006
cu.shear = 0.22; cu.align_x = "CENTER"; cu.align_y = "CENTER"; cu.space_character = 1.05
tx = link(bpy.data.objects.new("TITLE_SemiHighSpeed", cu), S, C_TXT)
tx.data.materials.append(m_title); tx.data.materials.append(m_title_side)
TXT_POS = Vector((-3.80, -0.30, 2.56))
tx.location = TXT_POS
to_eye = (EYE - TXT_POS); to_eye.z = 0
tx.rotation_euler = (math.radians(90), 0, math.atan2(to_eye.y, to_eye.x) + math.radians(90))
# underline bar
ub = box("TITLE_Underline", S, (2.05, 0.02, 0.025), TXT_POS + Vector((0, 0, -0.19)), C_TXT,
         rot=(0, 0, tx.rotation_euler.z)); assign(ub, m_strip)
# reveal: scale X from 0 between 2.4 s and 3.2 s
for ob in (tx, ub):
    ob.scale = (0.001, 1, 1); ob.keyframe_insert("scale", frame=int(2.4 * FPS))
    ob.scale = (1, 1, 1); ob.keyframe_insert("scale", frame=int(3.2 * FPS))

# ------------------------------------------------------------------ LIGHTS
area_light("LGT_Key_Front", S, (3.0, -4.0, 4.6), (-1.5, 1.0, 1.5), 260, 3.0, (1.0, 0.93, 0.85), C_LGT)
area_light("LGT_Rim_Left", S, (-7.5, 2.2, 3.6), (-1.0, 0.5, 1.4), 220, 2.0, (0.55, 0.7, 1.0), C_LGT)
area_light("LGT_Portal_Wash", S, tuple(P(S_PORTAL + 4, 0, ZF + 5)), tuple(P(S_PORTAL, 0, ZF + 1)), 220, 4.0,
           (1.0, 0.6, 0.3), C_LGT)
for k in range(6):   # pools of light inside the tunnel
    p_ = P(S_PORTAL - 4 - k * 9, 0, ZF + 3.2)
    l_ = bpy.data.lights.new("LGT_TunnelPool", "POINT"); l_.energy = 260; l_.color = (1, 0.8, 0.6); l_.shadow_soft_size = 0.5
    o_ = link(bpy.data.objects.new("LGT_TunnelPool", l_), S, C_LGT); o_.location = p_

# ------------------------------------------------------------------ CAMERAS
def offaxis_camera(name, f, px_w, px_h):
    """Perspective camera at the eye whose image plane is parallel to the LED face and whose
    frustum hits exactly the four corners of the face -> pixel-exact anamorphic projection."""
    u, n = f["u"], f["n"]; v = Vector((0, 0, 1))
    cam = bpy.data.cameras.new(name)
    ob = link(bpy.data.objects.new(name, cam), S, C_CAM)
    ob.location = EYE
    ob.matrix_world = Matrix((
        (u.x, v.x, n.x, EYE.x),
        (u.y, v.y, n.y, EYE.y),
        (u.z, v.z, n.z, EYE.z),
        (0, 0, 0, 1)))
    rel = f["o"] - EYE
    d = -rel.dot(n)                              # eye distance to the LED plane
    l = rel.dot(u); r = l + f["w"]; b = rel.dot(v); t = b + LED_H
    W_, H_ = r - l, t - b
    cam.sensor_fit = "HORIZONTAL"; cam.sensor_width = 36.0
    cam.lens = d * cam.sensor_width / W_
    cam.shift_x = ((l + r) / 2) / W_
    cam.shift_y = ((b + t) / 2) / W_             # Blender shift is in units of the larger frame side
    cam.clip_start = 0.05; cam.clip_end = 500
    ob["led_px"] = f"{px_w}x{px_h}"
    return ob

cam_L = offaxis_camera(f"CAM_LED_LEFT_7m_{PX_L}x{PX_H}", FACES["LEFT_7m"], PX_L, PX_H)
cam_R = offaxis_camera(f"CAM_LED_RIGHT_4p5m_{PX_R}x{PX_H}", FACES["RIGHT_4p5m"], PX_R, PX_H)

def viewer_camera(sc, name, coll_, eye, hfov_pad=16.0, res=(1920, 1080), aim_z=None):
    cam = bpy.data.cameras.new(name); ob = link(bpy.data.objects.new(name, cam), sc, coll_)
    ob.location = eye
    ends = [Vector((-LEFT_W, 0, 0)), Vector((0, RIGHT_W, 0))]
    angs = [math.atan2(e.y - eye.y, e.x - eye.x) for e in ends]
    mid = sum(angs) / 2; span = abs(angs[0] - angs[1])
    dist = (eye.xy - Vector((-LEFT_W / 4, RIGHT_W / 4))).length
    aim = Vector((eye.x + dist * math.cos(mid), eye.y + dist * math.sin(mid), aim_z if aim_z is not None else eye.z))
    look_at(ob, aim)
    cam.sensor_fit = "HORIZONTAL"; cam.sensor_width = 36
    hfov = span + math.radians(hfov_pad)
    cam.lens = 18 / math.tan(hfov / 2); cam.clip_start = 0.05; cam.clip_end = 500
    return ob

cam_V = viewer_camera(S, "CAM_VIEWER", C_CAM, EYE, 22.0)
# visual marker of the sweet spot
mk = bpy.data.objects.new("SWEET_SPOT_eye", None); link(mk, S, C_CAM); mk.location = EYE
mk.empty_display_type = "SPHERE"; mk.empty_display_size = 0.15

# compositor glow for headlights / LEDs
def glow(sc, size=7, thr=1.0, mix_=-0.75):
    sc.use_nodes = True; nt = sc.node_tree; nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers"); rl.scene = sc; g = nt.nodes.new("CompositorNodeGlare")
    g.glare_type = "FOG_GLOW"; g.quality = "HIGH"; g.size = size; g.threshold = thr; g.mix = mix_
    o = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Image"], g.inputs["Image"]); nt.links.new(g.outputs["Image"], o.inputs["Image"])
glow(S)

# ============================================================================= RENDER LED PIXELS
def render_cam(sc, cam, w, h, path):
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = 30 if TEST else 100
    sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_depth = "8"
    sc.render.filepath = path
    if bpy.context.window: bpy.context.window.scene = sc
    with bpy.context.temp_override(scene=sc):
        bpy.ops.render.render(write_still=True)
    print("rendered", path, flush=True)

S.frame_set(FRAME_SAMPLE)
pL = os.path.join(OUT, f"LED_LEFT_7m_{PX_L}x{PX_H}_f{FRAME_SAMPLE:04d}.png")
pR = os.path.join(OUT, f"LED_RIGHT_4p5m_{PX_R}x{PX_H}_f{FRAME_SAMPLE:04d}.png")
if DO_RENDER:
    render_cam(S, cam_L, PX_L, PX_H, pL)
    render_cam(S, cam_R, PX_R, PX_H, pR)
    if TEST: render_cam(S, cam_V, 1920, 1080, os.path.join(OUT, 'REF_content_viewer.png'))
S.camera = cam_L
S.render.resolution_x, S.render.resolution_y = PX_L, PX_H
S.render.filepath = "//renders/LED_LEFT_7m_####"

# ============================================================================= AUDIENCE PREVIEW SCENE
A = new_scene("AUDIENCE_PREVIEW"); A.cycles.samples = SAMPLES_PREVIEW
A.view_settings.view_transform = "Standard"        # LED pixels shown 1:1
A.frame_start, A.frame_end = S.frame_start, S.frame_end; A.frame_current = FRAME_SAMPLE
WA = A.world = bpy.data.worlds.new("World_Hall"); WA.use_nodes = True
WA.node_tree.nodes["Background"].inputs[0].default_value = (0.03, 0.032, 0.036, 1)
CA = bpy.data.collections.new("STALL"); A.collection.children.link(CA)

def led_material(name, path):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    tex = nt.nodes.new("ShaderNodeTexImage")
    if os.path.exists(path):
        tex.image = bpy.data.images.load(path); tex.image.pack()
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs[1].default_value = 1.35
    gl = nt.nodes.new("ShaderNodeBsdfGlossy"); gl.inputs["Roughness"].default_value = 0.25
    gl.inputs["Color"].default_value = (0.03, 0.03, 0.03, 1)
    ad = nt.nodes.new("ShaderNodeAddShader"); o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tex.outputs["Color"], em.inputs[0]); nt.links.new(em.outputs[0], ad.inputs[0])
    nt.links.new(gl.outputs[0], ad.inputs[1]); nt.links.new(ad.outputs[0], o.inputs[0])
    return m

ledL = led_plane("LED_SCREEN_LEFT_7m", FACES["LEFT_7m"], A, CA); assign(ledL, led_material("LED_Left_Pixels", pL))
ledR = led_plane("LED_SCREEN_RIGHT_4p5m", FACES["RIGHT_4p5m"], A, CA); assign(ledR, led_material("LED_Right_Pixels", pR))

m_white = mat("Stall_White", (0.82, 0.82, 0.8), 0.45)
m_black = mat("LED_Cabinet", (0.01, 0.01, 0.01), 0.5)
m_floor = mat("Hall_Floor", (0.32, 0.32, 0.33), 0.12, 0.0, coat=0.4)
m_orange = emit_mat("Stall_OrangeStrip", (1.0, 0.35, 0.05), 6.0)
m_carpet = mat("Aisle_Carpet", (0.05, 0.055, 0.07), 0.95)

box("HALL_Floor", A, (60, 60, 0.1), (0, 0, -0.05), CA).data.materials.append(m_floor)
box("AISLE_Carpet", A, (40, 4.0, 0.012), (4, -5.5, 0.006), CA, rot=(0, 0, math.radians(-12))).data.materials.append(m_carpet)
# LED cabinets (behind the screen faces)
box("LED_Cabinet_L", A, (LEFT_W, 0.12, LED_H + 0.04), (-LEFT_W / 2, 0.065, LED_Z0 + LED_H / 2), CA).data.materials.append(m_black)
box("LED_Cabinet_R", A, (0.12, RIGHT_W, LED_H + 0.04), (-0.065, RIGHT_W / 2, LED_Z0 + LED_H / 2), CA).data.materials.append(m_black)
# white plinth under the LED, fascia above
PL_H = LED_Z0
box("STALL_Plinth_L", A, (LEFT_W + 0.3, 0.6, PL_H), (-LEFT_W / 2 - 0.15, 0.25, PL_H / 2), CA).data.materials.append(m_white)
box("STALL_Plinth_R", A, (0.6, RIGHT_W, PL_H), (-0.25, RIGHT_W / 2, PL_H / 2), CA).data.materials.append(m_white)
FAS_H = 0.75
box("STALL_Fascia_L", A, (LEFT_W + 0.4, 0.5, FAS_H), (-LEFT_W / 2 - 0.2, 0.2, LED_Z1 + 0.05 + FAS_H / 2), CA).data.materials.append(m_white)
box("STALL_Fascia_R", A, (0.5, RIGHT_W + 0.0, FAS_H), (-0.2, RIGHT_W / 2, LED_Z1 + 0.05 + FAS_H / 2), CA).data.materials.append(m_white)
box("STALL_FasciaStrip_L", A, (LEFT_W + 0.4, 0.02, 0.05), (-LEFT_W / 2 - 0.2, -0.055, LED_Z1 + 0.12), CA).data.materials.append(m_orange)
box("STALL_FasciaStrip_R", A, (0.02, RIGHT_W, 0.05), (0.055, RIGHT_W / 2, LED_Z1 + 0.12), CA).data.materials.append(m_orange)
# white pillar where both anamorphic faces end (per storyboard)
box("STALL_WhitePillar", A, (0.45, 0.45, LED_Z1 + 0.8), (-0.2, RIGHT_W + 0.25, (LED_Z1 + 0.8) / 2), CA).data.materials.append(m_white)
box("STALL_LeftReturnWall", A, (0.4, 3.0, LED_Z1 + 0.8), (-LEFT_W - 0.35, 1.4, (LED_Z1 + 0.8) / 2), CA).data.materials.append(m_white)
# adjacent branding LED (independent content) - neutral placeholder
box("STALL_BrandingLED_placeholder", A, (0.08, 2.2, 1.6), (0.0, RIGHT_W + 1.65, 1.9), CA).data.materials.append(
    emit_mat("Branding_Placeholder", (0.12, 0.12, 0.14), 1.0))
# simple hall ceiling grid lights
for i in range(-2, 4):
    for j in range(-2, 3):
        area_light("HALL_Ceiling", A, (i * 4.0, j * 4.0 - 2, 7.5), (i * 4.0, j * 4.0 - 2, 0), 220, 1.2, (1, 0.97, 0.92), CA)
spot("STALL_FasciaSpot", A, (3.0, -3.0, 5.5), (-2.0, 0.0, 3.4), 600, 35, (1, 0.97, 0.9), CA)

cam_A = viewer_camera(A, "CAM_AUDIENCE", CA, EYE, 30.0, aim_z=EYE_H + 0.25)
off_eye = Vector((EYE.x + 4.5, EYE.y + 3.2, EYE_H))
cam_O = viewer_camera(A, "CAM_OFFAXIS", CA, off_eye, 30.0, aim_z=EYE_H + 0.25)
mk2 = bpy.data.objects.new("SWEET_SPOT_eye", None); link(mk2, A, CA); mk2.location = EYE
mk2.empty_display_type = "SPHERE"; mk2.empty_display_size = 0.15
glow(A, size=6, thr=0.9, mix_=-0.85)
A.camera = cam_A
A.render.resolution_x, A.render.resolution_y = 1920, 1080

if DO_RENDER:
    render_cam(A, cam_A, 1920, 1080, os.path.join(OUT, f"AUDIENCE_VIEW_sweetspot_f{FRAME_SAMPLE:04d}.png"))
    if "--offaxis" in argv:
        A.cycles.samples = 32
        render_cam(A, cam_O, 1280, 720, os.path.join(OUT, f"AUDIENCE_VIEW_offaxis_f{FRAME_SAMPLE:04d}.png"))
        A.cycles.samples = SAMPLES_PREVIEW
    A.camera = cam_A
    A.render.resolution_x, A.render.resolution_y = 1920, 1080

# ------------------------------------------------------------------ both LED cameras in one scene
# Blender keeps ONE resolution per scene, so the resolution must change with the camera:
#   left camera -> PX_L x PX_H, right camera -> PX_R x PX_H.
# The camera names carry their resolution, and the helper scripts below (Text Editor > Run Script)
# switch camera + resolution together and render both faces.
from bpy_extras.object_utils import world_to_camera_view
for cam_, f_, w_ in ((cam_L, FACES["LEFT_7m"], PX_L), (cam_R, FACES["RIGHT_4p5m"], PX_R)):
    S.camera = cam_
    S.render.resolution_x, S.render.resolution_y, S.render.resolution_percentage = w_, PX_H, 100
    bpy.context.view_layer.update() if bpy.context.view_layer else None
    o_, u_ = f_["o"], f_["u"]; up_ = Vector((0, 0, LED_H))
    for p_, want in ((o_, (0, 0)), (o_ + u_ * f_["w"], (1, 0)), (o_ + u_ * f_["w"] + up_, (1, 1)), (o_ + up_, (0, 1))):
        # use the camera's own transform (matrix_basis) so the check never reads a stale matrix
        mw = cam_.matrix_world.copy(); cam_.matrix_world = cam_.matrix_basis
        got = world_to_camera_view(S, cam_, p_); cam_.matrix_world = mw
        assert abs(got.x - want[0]) < 1e-4 and abs(got.y - want[1]) < 1e-4, (cam_.name, want, tuple(got))
    print("fit OK", cam_.name, f"{S.render.resolution_x}x{S.render.resolution_y}")
S.camera = cam_L
S.render.resolution_x, S.render.resolution_y, S.render.resolution_percentage = PX_L, PX_H, 100
S.render.filepath = "//renders/left/LED_LEFT_7m_####"

def helper(name, body):
    t = bpy.data.texts.new(name); t.write(body); return t
SET_TPL = """import bpy
# Run Script (Alt+P) in the Text Editor: makes {cam} the active camera AND sets {w}x{h}.
sc = bpy.context.scene
sc.camera = bpy.data.objects["{cam}"]
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = {w}, {h}, 100
sc.render.filepath = "{path}"
print("active camera:", sc.camera.name, sc.render.resolution_x, "x", sc.render.resolution_y)
"""
helper("1_SET_LEFT_CAMERA.py", SET_TPL.format(cam=cam_L.name, w=PX_L, h=PX_H, path="//renders/left/LED_LEFT_7m_####"))
helper("2_SET_RIGHT_CAMERA.py", SET_TPL.format(cam=cam_R.name, w=PX_R, h=PX_H, path="//renders/right/LED_RIGHT_4p5m_####"))
helper("3_RENDER_BOTH_FACES.py", f"""import bpy
# Run Script (Alt+P): renders the whole frame range for BOTH LED faces, each at its own
# resolution, into renders/left/ and renders/right/ next to this .blend. Blender is busy
# until it finishes (watch the console). Then join each frame pair: LEFT | RIGHT = {PX_L + PX_R}x{PX_H}.
sc = bpy.context.scene
keep = (sc.camera, sc.render.resolution_x, sc.render.resolution_y, sc.render.filepath)
JOBS = [("{cam_L.name}", {PX_L}, {PX_H}, "//renders/left/LED_LEFT_7m_####"),
        ("{cam_R.name}", {PX_R}, {PX_H}, "//renders/right/LED_RIGHT_4p5m_####")]
for cam, w, h, path in JOBS:
    sc.camera = bpy.data.objects[cam]
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.render.filepath = path
    sc.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(animation=True)
sc.camera, sc.render.resolution_x, sc.render.resolution_y, sc.render.filepath = keep
print("done: both LED faces rendered")
""")

# ------------------------------------------------------------------ notes inside the .blend
txt = bpy.data.texts.new("README_ANAMORPHIC")
txt.write(f"""VANDE BHARAT - CHENAB BRIDGE EDITION  |  3D anamorphic LED file

LED (from storyboard): outside 90 deg corner
  LEFT face  {LEFT_W} m x {LED_H} m  -> {PX_L} x {PX_H} px
  RIGHT face {RIGHT_W} m x {LED_H} m -> {PX_R} x {PX_H} px
  Combined canvas {PX_L + PX_R} x {PX_H} px  (LEFT | RIGHT, seam at x = {PX_L})
ASSUMED - confirm before final render:
  pixel pitch P{PITCH_MM} mm, LED bottom {LED_Z0} m above floor,
  viewer {VIEW_DIST} m from the corner at {VIEW_ANGLE} deg, eye height {EYE_H} m
  sweet spot (world): x={EYE.x:.3f} y={EYE.y:.3f} z={EYE.z:.3f}

Scene CONTENT  (both LED cameras)
  {cam_L.name}  -> resolution {PX_L}x{PX_H}  -> renders/left/
  {cam_R.name}  -> resolution {PX_R}x{PX_H}  -> renders/right/
  Blender has ONE resolution per scene: whenever you switch camera, set the matching
  resolution (Output Properties > Resolution) or the frame will not fit the LED face.
  Easiest: Text Editor > open 1_SET_LEFT_CAMERA.py or 2_SET_RIGHT_CAMERA.py > Run Script.
  3_RENDER_BOTH_FACES.py renders the full animation of both faces with the right sizes.
  Both cameras are off-axis cameras at the sweet spot - do NOT move/rotate them; change the
  numbers in build_anamorphic.py and rebuild instead.
  Place all animation inside the virtual world behind the LED (x<0, y>0); objects may
  break out in front of the screens as long as they stay inside the two frustums.
  CAM_VIEWER = normal view from the sweet spot, for blocking the animation.
  Keep text away from the corner seam.
Scene AUDIENCE_PREVIEW
  Screens play the packed LED renders. CAM_AUDIENCE = sweet spot, CAM_OFFAXIS = wrong spot.
  To preview a new frame: render both LED cameras, then reload the two images.
""")

if bpy.context.window: bpy.context.window.scene = S
blend = os.path.join(OUT, "VandeBharat_Anamorphic_LED_L7m_R4p5m.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
print("saved", blend)
print("EYE", tuple(round(c, 3) for c in EYE), "px", PX_L, PX_R, PX_H)
for c in (cam_L, cam_R):
    print(c.name, "lens", round(c.data.lens, 3), "shift", round(c.data.shift_x, 4), round(c.data.shift_y, 4))
