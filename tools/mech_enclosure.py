"""Build enclosure v1 (SQU-8): wall-mount shell, back plate, PETG LED diffuser and mic boots around
mech/freecad/stack-v1.FCStd, then check for collisions and print the speaker chamber volume.

    freecadcmd tools/mech_enclosure.py        (run from the repo root, after tools/mech_stack.py)
    ENCL_LAYOUT=below freecadcmd tools/mech_enclosure.py      (draft layout: speaker under the display)

Writes mech/freecad/enclosure-v1.FCStd, enclosure-v1.step and mech/print/v1/*.stl (print
orientation). A layout other than `beside` writes to the same names with a -<layout> suffix. Every number comes from mech/interface.yaml (enclosure, stack, height_limits,
fixed_parts); the frame is the stack frame: display centre, +x right seen from the front, +z out
of the display face.
"""
import math, os, yaml
import FreeCAD as App, Part, MeshPart, Mesh
from FreeCAD import Vector as V

ROOT = os.getcwd()
spec = yaml.safe_load(open(f'{ROOT}/mech/interface.yaml'))
E, B = spec['enclosure'], spec['board']
LAYOUT = os.environ.get('ENCL_LAYOUT') or E['layout']


def overlay(base, over):
    return {**base, **{k: overlay(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
                       for k, v in over.items()}}


E = overlay(E, E['layouts'][LAYOUT])
BELOW = LAYOUT == 'below'
SUFFIX = '' if LAYOUT == 'beside' else f'-{LAYOUT}'
L, T = spec['stack']['standoff'], B['thickness']
C, S = E['led_channel'], E['speaker']
wall, R = E['wall'], E['corner_radius']
fixed = {p['ref']: p for p in spec['fixed_parts']}


def st(bx, by):
    """Board frame -> stack frame (the board is mirrored seen from the front)."""
    return B['width'] / 2 - bx, by - B['height'] / 2


def box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def rbox(x0, x1, y0, y1, z0, z1, r):
    b = box(x0, x1, y0, y1, z0, z1)
    return b.makeFillet(r, [e for e in b.Edges if abs(e.Vertexes[0].Point.z - e.Vertexes[-1].Point.z) > 1e-6])


def cyl(r, z0, z1, x, y):
    return Part.makeCylinder(r, z1 - z0, V(x, y, z0))


def ycyl(r, y0, y1, x, z):
    return Part.makeCylinder(r, y1 - y0, V(x, y0, z), V(0, 1, 0))


def fuse(shapes):
    return shapes[0].fuse(shapes[1:]).removeSplitter() if len(shapes) > 1 else shapes[0]


# ---- stack (built by tools/mech_stack.py) ----
sdoc = App.openDocument(f'{ROOT}/mech/freecad/stack-v1.FCStd')
disp = sdoc.getObject('epaper_module').Shape
board = sdoc.getObject('neural_node_v1').Shape
standoffs = [o.Shape for o in sdoc.Objects if o.Name.startswith('standoff')]
db, bb = disp.BoundBox, board.BoundBox

ZG = db.ZMax                                    # glass front = front wall inner face
zfo = ZG + E['front_wall']
zbi = -(L + T + spec['height_limits']['top'] + E['back_air'])   # back plate inner face
zbo = zbi - E['back_wall']

# ---- LED channel (U: left, bottom, right) and case inner outline ----
g, iw, cw = E['stack_gap'], C['inner_wall'], C['strip_w'] + C['slot_clear']
mx0, mx1, my0 = db.XMin - g, db.XMax + g, db.YMin - g
x_in_r = mx1 + iw + cw
x_part = mx0 - iw - cw                          # channel's left edge = partition's right face
y_led = my0 - iw - cw                           # outer edge of the bottom LED run
y_in_t = bb.YMax + E['top_air']                 # antenna tip + air
zfl1 = ZG - C['plug'] - C['mix_gap'] - C['strip_height']
zfl0 = zfl1 - C['floor']

ch_w, ch_h = S['chamber']['w'], S['chamber']['h']
if BELOW:                                       # chamber under the bottom LED run, lower left
    x_in_l = x_part
    x_ch_r = x_in_l + ch_w
    cy1 = y_led - wall
    cy0 = cy1 - ch_h
    y_in_b = cy0
else:                                           # chamber left of the left LED run
    x_ch_r = x_part - wall                      # chamber inner, right
    x_in_l = x_ch_r - ch_w
    y_in_b = y_led
x_l, x_r, y_b, y_t = x_in_l - wall, x_in_r + wall, y_in_b - wall, y_in_t + wall
if not BELOW:
    cy0, cy1 = (y_in_b + y_in_t) / 2 - ch_h / 2, (y_in_b + y_in_t) / 2 + ch_h / 2
sx, sy = (x_in_l + x_ch_r) / 2, (cy0 + cy1) / 2

runs = [(x_in_r - cw, x_in_r, y_led, y_in_t),           # right
        (x_part, x_in_r, y_led, y_led + cw),            # bottom
        (x_part, x_part + cw, y_led, y_in_t)]           # left


def shrink(r, d):
    return r[0] + d, r[1] - d, r[2] + d, r[3] - d


def grow(r, d):
    return r[0] - d, r[1] + d, r[2] - d, r[3] + d


# ---- shell ----
add = [
    box(mx1, mx1 + iw, my0 - iw, y_in_t, zfl0, ZG),               # channel inner walls
    box(mx0 - iw, mx1 + iw, my0 - iw, my0, zfl0, ZG),
    box(mx0 - iw, mx0, my0 - iw, y_in_t, zfl0, ZG),
    fuse([box(*r, zfl0, zfl1) for r in runs]),                    # channel floor
]
if BELOW:
    add += [box(x_part, x_in_r, y_led - wall, y_led, zfl0, ZG),   # outer wall of the bottom LED run
            box(x_in_l, x_ch_r + wall, cy1, y_led, zbi + S['seal'], ZG),       # chamber top wall
            box(x_ch_r, x_ch_r + wall, cy0, cy1, zbi + S['seal'], ZG)]         # chamber right wall
else:
    add += [box(x_ch_r, x_part, y_in_b, y_in_t, zbi + S['seal'], ZG),     # partition = chamber right wall
            box(x_in_l, x_ch_r, cy1, cy1 + wall, zbi + S['seal'], ZG),    # chamber top / bottom walls
            box(x_in_l, x_ch_r, cy0 - wall, cy0, zbi + S['seal'], ZG)]
add.append(box(x_in_l, x_ch_r, cy0, cy1, ZG - S['baffle'], ZG))   # baffle pad
bo = E['boss']
corners = [(x_in_l + bo['d'] / 2, y_in_b + bo['d'] / 2, ZG), (x_in_l + bo['d'] / 2, y_in_t - bo['d'] / 2, ZG),
           (x_in_r - bo['d'] / 2, y_in_b + bo['d'] / 2, zfl0), (x_in_r - bo['d'] / 2, y_in_t - bo['d'] / 2, zfl0)]
if BELOW:                                       # only the lower two are clear of the LED runs; 5th screw by the chamber
    corners = [(x_in_l + bo['d'] / 2, y_in_b + bo['d'] / 2, ZG), (x_in_l + bo['d'] / 2, y_in_t - bo['d'] / 2, zfl0),
               (x_in_r - bo['d'] / 2, y_in_b + bo['d'] / 2, ZG), (x_in_r - bo['d'] / 2, y_in_t - bo['d'] / 2, zfl0),
               (x_ch_r + wall + bo['d'] / 2 - 0.01, cy1 - bo['d'] / 2, ZG)]
add += [cyl(bo['d'] / 2, zbi, ztop, x, y) for x, y, ztop in corners]
dpos = [(sx_ * 42.25, sy_ * 16.5) for sx_ in (1, -1) for sy_ in (1, -1)]   # display M2 pattern (mech/parts/README.md)

shell = rbox(x_l, x_r, y_b, y_t, zbi, zfo, R).cut(rbox(x_l + wall, x_r - wall, y_b + wall, y_t - wall, zbi - 1, ZG, R - wall))
shell = shell.fuse(add)

w = E['window']
ww, wh, wc = w['w'], w['h'], w['chamfer']


def rect_wire(cx, cy, a, b, z):
    p = [V(cx - a / 2, cy - b / 2, z), V(cx + a / 2, cy - b / 2, z), V(cx + a / 2, cy + b / 2, z), V(cx - a / 2, cy + b / 2, z)]
    return Part.makePolygon(p + [p[0]])


cut = [box(w['dx'] - ww / 2, w['dx'] + ww / 2, w['dy'] - wh / 2, w['dy'] + wh / 2, ZG - 1, zfo + 1),
       Part.makeLoft([rect_wire(w['dx'], w['dy'], ww, wh, zfo - wc), rect_wire(w['dx'], w['dy'], ww + 2 * wc, wh + 2 * wc, zfo + 0.001)], True)]
cut += [box(*r, ZG - 0.01, zfo + 1) for r in runs]                            # LED slot = channel
cut.append(cyl(S['cutout'] / 2, ZG - S['baffle'] - 1, ZG, sx, sy))           # speaker cutout in the pad
gr, gp = S['grille_hole'] / 2, S['grille_pitch']
for j in range(-12, 13):
    for i in range(-12, 13):
        x, y = (i + (j % 2) * 0.5) * gp, j * gp * math.sqrt(3) / 2
        if math.hypot(x, y) <= S['grille_dia'] / 2 - gr:
            cut.append(cyl(gr, ZG - 0.5, zfo + 1, sx + x, sy + y))
k = 24.75 / 2
cut += [cyl(0.8, ZG - S['baffle'] - 1, zfo - 0.6, sx + a * k, sy + b * k) for a in (1, -1) for b in (1, -1)]  # M2 pilots, 0.6 skin
cut += [cyl(bo['pilot'] / 2, zbi - 1, zbi + 10, x, y) for x, y, _ in corners]
# USB-C: the plug overmould, centred on the receptacle (GCT USB4085, 3.16 tall) on the right wall
ux, uy = st(fixed['J1']['x'], fixed['J1']['y'])
uz = -(L + T + 3.16 / 2)
uo = E['usb_opening']
cut.append(box(x_in_r - 1, x_r + 1, uy - uo['w'] / 2, uy + uo['w'] / 2, uz - uo['h'] / 2, uz + uo['h'] / 2))
# vents: bottom wall under U6, top wall above the LDO (U2, board 70, 33.4); behind the board, below the floor
ve = E['vent']
vz0, vz1 = -(L + T) - ve['len'] - 0.2, -(L + T) - 0.2
u6x, _ = st(fixed['U6']['x'], fixed['U6']['y'])
u2x, _ = st(70.0, 33.4)
vx = u6x                                        # below: shifted right so the slots clear the chamber wall
if BELOW:
    vx = max(u6x, x_ch_r + wall + (ve['n'] - 1) / 2 * ve['pitch'] + ve['slot'] / 2 + 0.2)
for i in range(ve['n']):
    dx = (i - (ve['n'] - 1) / 2) * ve['pitch']
    cut.append(box(vx + dx - ve['slot'] / 2, vx + dx + ve['slot'] / 2, y_b - 1, y_in_b + 0.01, vz0, vz1))
    cut.append(box(u2x + dx - ve['slot'] / 2, u2x + dx + ve['slot'] / 2, y_in_t - 0.01, y_t + 1, vz0, vz1))
# LED cable from J4 up through the floor at the top end of the right run (strip DIN end)
rc = (runs[0][0] + runs[0][1]) / 2
cut.append(box(rc - 4, rc + 4, y_in_t - 9, y_in_t - 3, zfl0 - 1, zfl1 + 0.01))
# speaker wire through the partition (seal with hot glue)
j2x, j2y = st(fixed['J2']['x'], fixed['J2']['y'])
if BELOW:
    cut.append(ycyl(1.5, cy1 - 1, y_led + 1, j2x, -14.0))
else:
    cut.append(Part.makeCylinder(1.5, wall + 2, V(x_ch_r - 1, j2y, -14.0), V(1, 0, 0)))

# ---- mic boots: clamped between display PCB back (z 0) and the board, foam ring on the board ----
mb = E['mic_boot']
z_arm1 = zfl0 - 0.4
z_boot0 = -L + mb['foam']
z_bore = (z_boot0 + z_arm1) / 2
boots, ports, paths = [], [], []
for ref in ('MK1', 'MK2'):
    px, py = st(fixed[ref]['port']['x'], fixed[ref]['port']['y'])
    hw, r = mb['w'] / 2, mb['bore'] / 2
    # below: the bottom wall is too far, so the duct turns forward and leaves by the front face
    y_out = y_led - wall - hw - 0.2 if BELOW else y_in_b
    body = box(px - hw, px + hw, -B['height'] / 2, py + 3.0, z_boot0, 0.0)
    body = body.fuse(box(px - hw, px + hw, y_out - hw if BELOW else y_in_b + mb['foam'], -B['height'] / 2 + 0.01, z_boot0, z_arm1))
    if BELOW:
        body = body.fuse(box(px - hw, px + hw, y_out - hw, y_out + hw, z_boot0, ZG - mb['foam']))
    body = body.cut(cyl(r, z_boot0 - 1, z_bore, px, py)).cut(ycyl(r, y_out, py, px, z_bore))
    body = body.cut(Part.makeSphere(r, V(px, py, z_bore)))
    if BELOW:
        body = body.cut(cyl(r, z_bore, ZG, px, y_out)).cut(Part.makeSphere(r, V(px, y_out, z_bore)))
        cut.append(cyl(r, ZG - 1, zfo + 1, px, y_out))
    else:
        cut.append(ycyl(r, y_b - 1, y_in_b + 0.01, px, z_bore))
    boots.append((f'mic_boot_{ref}', body.removeSplitter()))
    ports.append((px, z_bore))
    # the air path from the board's port hole to outside, to check that nothing blocks it
    end = [V(px, y_out, z_bore), V(px, y_out, zfo)] if BELOW else [V(px, y_b, z_bore)]
    paths.append((ref, [V(px, py, -L), V(px, py, z_bore)] + end))

shell = shell.cut(cut).removeSplitter()

# ---- back plate: keyholes in closed cups (one inside the sealed chamber, one behind the right run) ----
kh = E['keyhole']
back = rbox(x_l, x_r, y_b, y_t, zbo, zbi, R)
back_cut = []
for x, y, _ in corners:
    back_cut.append(cyl(1.2, zbo - 1, zbi + 1, x, y))
    back_cut.append(Part.makeCone(2.2, 1.2, 1.0, V(x, y, zbo)))            # countersink, wall side
ky = kh['y']
cup_x = [x_in_l + 0.3 + kh['head'] / 2 + 1.2, (bb.XMax + x_in_r) / 2]
cup_d = kh['head'] + 2.4
for kx in cup_x:
    y0, y1 = ky - kh['head'] / 2 - 1.2, ky + kh['len'] + kh['shank'] / 2 + 1.2
    back = back.fuse(box(kx - cup_d / 2, kx + cup_d / 2, y0, y1, zbi, zbi + kh['cup']))
    head_slot = box(kx - kh['head'] / 2, kx + kh['head'] / 2, ky, ky + kh['len'], zbi, zbi + kh['cup'] - 1.2)
    back_cut += [cyl(kh['head'] / 2, zbi, zbi + kh['cup'] - 1.2, kx, ky), head_slot,
                 cyl(kh['head'] / 2, zbi, zbi + kh['cup'] - 1.2, kx, ky + kh['len']),
                 cyl(kh['head'] / 2, zbo - 1, zbi + 0.01, kx, ky),
                 box(kx - kh['shank'] / 2, kx + kh['shank'] / 2, ky, ky + kh['len'], zbo - 1, zbi + 0.01),
                 cyl(kh['shank'] / 2, zbo - 1, zbi + 0.01, kx, ky + kh['len'])]
cp = E['clamp_post']
z_post = -(L + T) - cp['head_h'] - cp['pad']
back = back.fuse([cyl(cp['d'] / 2, zbi - 0.01, z_post, x, y) for x, y in dpos])
back = back.cut(back_cut).removeSplitter()

# ---- PETG diffuser: plug in the slot + cap proud of the front face (fitted from the front) ----
cap = C['cap']
plug = fuse([box(*shrink(r, 0.1), ZG - C['plug'], zfo) for r in runs])
plug = plug.common(rbox(x_l + wall + 0.1, x_r - wall - 0.1, y_b + wall + 0.1, y_t - wall - 0.1, ZG - 2, zfo, R - wall))
cap_ = fuse([box(*grow(r, cap['overlap']), zfo, zfo + cap['t']) for r in runs])
cap_ = cap_.common(rbox(x_l + 0.5, x_r - 0.5, y_b + 0.5, y_t - 0.5, zfo, zfo + cap['t'], R - 0.5))
diff = plug.fuse(cap_).removeSplitter()

# ---- speaker in place ----
spk = Part.Shape(); spk.read(f'{ROOT}/mech/parts/dayton-ce32a-8.step')
spk.translate(V(sx, sy, ZG - S['baffle']))

# ---- checks ----
stack = [('display', disp), ('board', board), ('speaker', spk)] + [(f'standoff{i + 1}', s) for i, s in enumerate(standoffs)]
case = [('shell', shell), ('back', back), ('diffuser', diff)] + boots
hits = []
for an, a in case:
    for bn, b_ in stack + [c for c in case if c[0] > an]:
        v = a.common(b_).Volume
        if v > 0.01:
            hits.append(f'{an} x {bn}: {v:.2f} mm3')
notes = []
# J2: side-entry header, plug fitted and pointing at the board's bottom edge; the board STEP has no model for it
env = fixed['J2']['envelope']
assert fixed['J2']['rot'] == 0, 'the J2 envelope assumes the plug faces the bottom edge'
body, plug, bend, wd = env['body'], env['plug'], env['wire_bend'], env['wire_d']
face = fixed['J2']['y'] + env['offset']['y'] - body['d'] / 2       # mating face, board frame
end = face - plug['past_face']                                    # outer end of the plug, board frame
jx, jface = st(fixed['J2']['x'] + env['offset']['x'], face)
jend = st(0, end)[1]
zp = -(L + T)                                                     # parts face of the board
zw = zp - plug['h'] / 2                                           # the leads leave at mid height
jshp = fuse([box(jx - body['w'] / 2, jx + body['w'] / 2, jface, jface + body['d'], zp - body['h'], zp),
             box(jx - plug['w'] / 2, jx + plug['w'] / 2, jend, jface, zp - plug['h'], zp),
             box(jx - 1.0 - wd / 2, jx + 1.0 + wd / 2, jend - bend, jend, zw - wd / 2, zw + wd / 2)])   # 2 mm pitch
for an, a in case:
    v = a.common(jshp).Volume
    if v > 0.01:
        hits.append(f'{an} x J2 mated: {v:.2f} mm3')
# the speaker lead from the plug to the hole into the chamber
yw = jend - bend + wd / 2
if BELOW:
    wire = [V(jx, yw, zw), V(jx, y_led, -14.0), V(jx, cy1 - 1, -14.0)]
else:                                                             # round the outside of the lower left clamp post
    wire = [V(jx, yw, zw), V(min(x for x, _ in dpos) - E['clamp_post']['d'] / 2 - 2, yw, zw),
            V(x_part + 2, j2y, -14.0), V(x_ch_r - 1, j2y, -14.0)]
wire_hits = []
for a, b_ in zip(wire, wire[1:]):
    seg = Part.makeCylinder(wd / 2, (b_ - a).Length, a, b_ - a)
    for an, s in case + stack:
        v = seg.common(s).Volume
        if v > 0.001:
            wire_hits.append(f'{an}: {v:.3f} mm3')
hits += [f'J2 wire x {h}' for h in wire_hits]
floor = fuse([box(*r, zfl0, zfl1) for r in runs])
notes.append(f"J2: plug {max(0, -end):.1f} mm past the board edge, {max(0, -end) + bend:.1f} with the wire bend; "
             f"{jend - bend - (y_led if BELOW else y_in_b):.1f} mm from there to the {'chamber top wall' if BELOW else 'bottom wall'}; "
             f"{jshp.distToShape(floor)[0]:.1f} mm to the LED channel floor; {zp - body['h'] - zbi:.1f} mm to the back plate; "
             f"{jshp.distToShape(shell)[0]:.1f} / {jshp.distToShape(back)[0]:.1f} mm nearest shell / back plate")
notes.append(f"J2 wire to the chamber: {sum((b_ - a).Length for a, b_ in zip(wire, wire[1:])):.0f} mm, "
             f"blocked: {wire_hits or 'no'}")
for k in spec['keepouts']:                      # antenna: nothing between the front and back skins
    kx0, ky0 = st(k['x'] + k['w'], k['y'])
    v = sum(c.common(box(kx0, kx0 + k["w"], ky0, ky0 + k["h"], zbi, ZG)).Volume for _, c in case)   # the 2 mm front and back skins are allowed
    if v > 0.01:
        hits.append(f"keepout {k['name']}: {v:.2f} mm3")
blocked, duct = [], []
for ref, pts in paths:
    duct.append(f"{ref} {sum((b_ - a).Length for a, b_ in zip(pts, pts[1:])):.0f} mm")
    for a, b_ in zip(pts, pts[1:]):
        probe = Part.makeCylinder(mb['bore'] / 4, (b_ - a).Length, a, b_ - a)
        v = sum(probe.common(c).Volume for _, c in case + [('board', board), ('display', disp)])
        if v > 0.001:
            blocked.append(f'{ref}: {v:.3f} mm3')
air = box(x_in_l, x_ch_r, cy0, cy1, zbi, ZG).cut(shell).cut(back).cut(spk)
spk_disp = box(x_in_l, x_ch_r, cy0, cy1, zbi, ZG).common(spk).Volume

doc = App.newDocument('enclosure')
for name, shp in [('epaper_module', disp), ('neural_node_v1', board), ('speaker_CE32A', spk)] + \
        [(f'standoff_{i + 1}', s) for i, s in enumerate(standoffs)] + case:
    doc.addObject('Part::Feature', name).Shape = shp
doc.saveAs(f'{ROOT}/mech/freecad/enclosure-v1{SUFFIX}.FCStd')
Part.makeCompound([s for _, s in stack + case]).exportStep(f'{ROOT}/mech/freecad/enclosure-v1{SUFFIX}.step')

out = f'{ROOT}/mech/print/v1{SUFFIX}'
os.makedirs(out, exist_ok=True)
flip = App.Placement(V(0, 0, 0), App.Rotation(V(1, 0, 0), 180))
for name, shp, fl in [('shell', shell, True), ('back', back, False), ('diffuser-petg', diff, True)] + \
        [(n.replace('_', '-').lower(), s, False) for n, s in boots]:
    p = shp.copy()
    if fl:
        p.Placement = flip.multiply(p.Placement)
    p.translate(V(0, 0, -p.BoundBox.ZMin))
    Mesh.Mesh(MeshPart.meshFromShape(Shape=p, LinearDeflection=0.02, AngularDeflection=0.15)).write(f'{out}/{name}.stl')

print(f'layout {LAYOUT}')
print(f'outer {x_r - x_l:.1f} x {y_t - y_b:.1f} x {zfo - zbo:.1f} mm (w x h x d), +{cap['t']} diffuser cap')
print(f'speaker centre ({sx:.2f}, {sy:.2f}); chamber {air.Volume / 1000:.1f} cc net of the solid speaker model '
      f'({(air.Volume + spk_disp) / 1000:.1f} cc without it)')
print(f'mic ports (x, z): {[(round(x, 2), round(z, 2)) for x, z in ports]}; USB opening centre y {uy:.2f} z {uz:.2f}')
print(f'keyholes x {[round(x, 2) for x in cup_x]} y {ky}, pitch {cup_x[1] - cup_x[0]:.2f}')
strip = 2 * (y_in_t - (y_led + cw / 2)) + (x_in_r - cw / 2) - (x_part + cw / 2)
print(f'LED channel centreline {strip:.0f} mm; 27 px at {C["pitch"]} = {27 * C["pitch"]:.0f} mm')
spk_to_mic = [math.dist((sx, sy), (p[2].x, p[2].y if BELOW else y_b)) for _, p in paths]
print(f'mic duct length {duct}; blocked: {blocked or "no"}; speaker centre to mic outlet MK1/MK2 '
      f'{spk_to_mic[0]:.0f}/{spk_to_mic[1]:.0f} mm')
print('\n'.join(notes))
print('collisions:', 'none' if not hits else '\n  ' + '\n  '.join(hits))
