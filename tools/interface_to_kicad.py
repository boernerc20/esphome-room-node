#!/usr/bin/env python3
"""Keep the KiCad board in line with mech/interface.yaml.

    python3 tools/interface_to_kicad.py apply [interface.yaml] [board.kicad_pcb]
    python3 tools/interface_to_kicad.py check [interface.yaml] [board.kicad_pcb]

apply: redraws Edge.Cuts, replaces the mounting holes, places and locks fixed_parts whose
       footprint is on the board and whose x/y are numbers. Everything else is left alone.
check: reports outline, hole and fixed-part differences and copper inside keepouts.
       Exit code 1 if anything is off. Run it before every hardware PR.

Defaults: mech/interface.yaml and hw/<board.name>/<board.name>.kicad_pcb.
The yaml frame is board bottom-left, +y up. The board sits on the sheet at (100, 100).
Note: pcbnew SWIG proxies misbehave if reads and adds interleave, so work in phases.
"""
import os, sys
import yaml
import pcbnew
from pcbnew import FromMM as mm, ToMM as T, VECTOR2I

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OX, OY = 100.0, 100.0
TOL = 0.01
HOLE_FP = {2.2: 'MountingHole_2.2mm_M2', 2.7: 'MountingHole_2.7mm_M2.5',
           3.2: 'MountingHole_3.2mm_M3'}   # + '_Pad' when the hole is plated
FP_LIB = '/usr/share/kicad/footprints/MountingHole.pretty'


def num(v):
    return isinstance(v, (int, float))


def load():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode not in ('apply', 'check'):
        sys.exit(__doc__)
    spec_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'mech/interface.yaml')
    spec = yaml.safe_load(open(spec_path))
    name = spec['board']['name']
    pcb_path = sys.argv[3] if len(sys.argv) > 3 else os.path.join(ROOT, f'hw/{name}/{name}.kicad_pcb')
    return mode, spec, pcb_path, pcbnew.LoadBoard(pcb_path)


def to_k(spec, x, y):
    """yaml (x, y) -> KiCad sheet mm."""
    return OX + x, OY + spec['board']['height'] - y


def pt(spec, x, y):
    kx, ky = to_k(spec, x, y)
    return VECTOR2I(mm(kx), mm(ky))


def outline_shapes(board, spec):
    b = spec['board']
    w, h, r = b['width'], b['height'], b.get('corner_radius', 0)
    shapes = []

    def seg(a, z):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(spec, *a)); s.SetEnd(pt(spec, *z))
        shapes.append(s)

    def arc(cx, cy, a0):
        import math
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        p = lambda a: pt(spec, cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
        s.SetArcGeometry(p(a0), p(a0 + 45), p(a0 + 90))
        shapes.append(s)

    seg((r, 0), (w - r, 0)); seg((w, r), (w, h - r))
    seg((w - r, h), (r, h)); seg((0, h - r), (0, r))
    if r:
        arc(w - r, r, -90); arc(w - r, h - r, 0); arc(r, h - r, 90); arc(r, r, 180)
    for s in shapes:
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.05))
    return shapes


def apply(board, spec):
    if not (num(spec['board'].get('width')) and num(spec['board'].get('height'))):
        sys.exit('board width/height are TBD in the interface, nothing to apply')
    holes = {hh['id']: hh for hh in spec.get('holes', []) if num(hh.get('x')) and num(hh.get('y'))}
    fixed = {p['ref']: p for p in spec.get('fixed_parts', []) if num(p.get('x')) and num(p.get('y'))}

    # read
    old_edges = [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    old_holes = [fps[r] for r in holes if r in fps]
    movers = [(fps[r], p) for r, p in fixed.items() if r in fps]
    skipped = sorted(r for r in fixed if r not in fps)

    # mutate
    for d in old_edges:
        board.Remove(d)
    for f in old_holes:
        board.Remove(f)
    for f, p in movers:
        if (p.get('side', 'top') == 'bottom') != f.IsFlipped():
            f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        f.SetPosition(pt(spec, p['x'], p['y']))
        f.SetOrientationDegrees(p.get('rot', 0))
        f.SetLocked(True)

    # add
    for s in outline_shapes(board, spec):
        board.Add(s)
        s.thisown = False   # the board owns it now
    for hid, hh in holes.items():
        fp_name = HOLE_FP.get(hh['drill'])
        if not fp_name:
            sys.exit(f'{hid}: no mounting-hole footprint mapped for drill {hh["drill"]} mm')
        fp_name += '_Pad' if hh.get('plated') else ''
        f = pcbnew.FootprintLoad(FP_LIB, fp_name)
        f.SetReference(hid)
        f.SetPosition(pt(spec, hh['x'], hh['y']))
        f.SetLocked(True)
        board.Add(f)

    pcbnew.SaveBoard(board.GetFileName(), board)
    print(f'outline {spec["board"]["width"]} x {spec["board"]["height"]} mm, '
          f'{len(holes)} holes, {len(movers)} fixed parts placed')
    if skipped:
        print('not on the board yet (update PCB from schematic, then apply again):', ' '.join(skipped))


def check(board, spec):
    errs, b = [], spec['board']
    if not (num(b.get('width')) and num(b.get('height'))):
        sys.exit('board width/height are TBD in the interface, nothing to check')
    # Extent of the Edge.Cuts geometry itself (the bounding box would add the line width).
    pts = []
    for d in board.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts:
            pts += [d.GetStart(), d.GetEnd()] + ([d.GetArcMid()] if d.GetShape() == pcbnew.SHAPE_T_ARC else [])
    xs, ys = [T(p.x) for p in pts] or [0], [T(p.y) for p in pts] or [0]
    got = (max(xs) - min(xs), max(ys) - min(ys))
    if abs(got[0] - b['width']) > 0.1 or abs(got[1] - b['height']) > 0.1:
        errs.append(f'outline {got[0]:.2f} x {got[1]:.2f}, interface says {b["width"]} x {b["height"]}')

    fps = {f.GetReference(): f for f in board.GetFootprints()}

    def where(ref, x, y, what):
        f = fps.get(ref)
        if f is None:
            errs.append(f'{ref} ({what}) missing from the board'); return
        kx, ky = to_k(spec, x, y)
        p = f.GetPosition()
        dx, dy = T(p.x) - kx, T(p.y) - ky
        if abs(dx) > TOL or abs(dy) > TOL:
            errs.append(f'{ref} ({what}) off by ({dx:+.3f}, {-dy:+.3f}) mm')

    for hh in spec.get('holes', []):
        if num(hh.get('x')) and num(hh.get('y')):
            where(hh['id'], hh['x'], hh['y'], 'hole')
        else:
            print(f'note: hole {hh["id"]} is TBD')
    for p in spec.get('fixed_parts', []):
        if num(p.get('x')) and num(p.get('y')):
            where(p['ref'], p['x'], p['y'], p.get('what', 'fixed part'))
        else:
            print(f'note: {p["ref"]} position is TBD in the interface')

    for k in spec.get('keepouts', []):
        if not all(num(k.get(a)) for a in ('x', 'y', 'w', 'h')):
            print(f'note: keepout {k["name"]} is TBD'); continue
        x0, y1 = to_k(spec, k['x'], k['y'])
        x1, y0 = to_k(spec, k['x'] + k['w'], k['y'] + k['h'])
        # Inset 0.05 mm so copper that only touches the edge (fills stop exactly at a rule
        # area) does not count. Real overlap must exceed 0.01 mm^2.
        e = 0.05
        clip = pcbnew.SHAPE_POLY_SET()
        clip.NewOutline()
        for cx, cy in ((x0 + e, y0 + e), (x1 - e, y0 + e), (x1 - e, y1 - e), (x0 + e, y1 - e)):
            clip.Append(mm(cx), mm(cy))

        def overlaps(poly):
            poly.BooleanIntersection(clip)
            return poly.Area() > mm(0.1) * mm(0.1)

        hits = set()
        for t in board.GetTracks():
            for layer in t.GetLayerSet().CuStack():
                poly = pcbnew.SHAPE_POLY_SET()
                t.TransformShapeToPolygon(poly, layer, 0, mm(0.005), pcbnew.ERROR_INSIDE)
                if overlaps(poly):
                    hits.add(t.GetNetname() or 'track')
        for z in board.Zones():
            for layer in z.GetLayerSet().CuStack():
                if overlaps(z.GetFilledPolysList(layer).CloneDropTriangulation()):
                    hits.add(f'zone {z.GetNetname()} on {board.GetLayerName(layer)}')
        if hits:
            errs.append(f'keepout {k["name"]}: copper inside ({", ".join(sorted(hits))})')

    for e in errs:
        print('FAIL', e)
    print('interface check:', 'FAIL' if errs else 'ok')
    return 1 if errs else 0


if __name__ == '__main__':
    mode, spec, path, board = load()
    if mode == 'apply':
        apply(board, spec)
    else:
        sys.exit(check(board, spec))
