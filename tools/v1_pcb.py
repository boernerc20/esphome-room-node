#!/usr/bin/env python3
"""v1 board changes on top of the Rev A layout. Run after tools/pcb_sync.py has added the
new footprints (they wait off-board at x >= 200 mm).

    python3 tools/v1_pcb.py place    # rip up LED_DIN, clear dangling copper, place the new parts
    python3 tools/v1_pcb.py route    # Freerouting for the open connections only, refill zones
    python3 tools/v1_pcb.py fix      # drop dangling copper, refill
    kicad-cli pcb drc ... -o drc.rpt && python3 tools/pcb_silk.py drc.rpt   # move clashing refs

Placement searches for a free spot near a target (tools/pcb_space.py), part by part, so each
placed part blocks the next. Existing Rev A tracks are locked during routing so Freerouting only
adds copper. Review the result in KiCad: the spots are legal, not necessarily pretty.
"""
import gc, os, subprocess, sys, traceback
gc.disable()   # pcbnew SWIG proxies + GC = segfaults
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pcbnew
from pcbnew import FromMM as mm, ToMM as T, VECTOR2I
from pcb_space import Space, via_spot

PCB = 'hw/neural-node/neural-node.kicad_pcb'
SIZE = (89.5, 38.0)
FREEROUTING = os.path.expanduser('~/.local/share/freerouting/freerouting-2.6.0.jar')
BUILD = 'build/route'

# ref: (target x, y in our frame, rotations to try). Order matters: earlier parts block later ones.
PLAN = [
    ('C30', (18.0, 5.8), (90, 270, 0, 180)),   # LED bulk, next to J4 pin 1
    ('C32', (57.25, 16.0), (0, 180, 90, 270)),  # no room beside C30; any spot on +5V works for bulk
    ('C20', (65.0, 5.4), (270, 90, 0, 180)),   # amp bulk, where the THT can was
    ('U7', (38.0, 16.0), (0, 180, 90, 270)),   # level shifter between U1 pin 23 and R30
    ('C31', ('U7', 0.0, 2.5), (0, 180, 90, 270)),
    ('R31', ('U7', -3.0, 0.0), (90, 270, 0, 180)),
    ('MK2', (40.0, 2.8), (270, 0, 90, 180)),   # second mic: bottom edge, about 31.5 mm from MK1
    ('R13', ('MK2', 0.0, 4.5), (0, 180, 90, 270)),
    ('C12', ('MK2', -4.0, 2.5), (90, 270, 0, 180)),
    ('TP9', (45.5, 10.5), (0,)),               # mic probe row: continues the TP4-TP7 row (pitch 2.8)
    ('TP10', ('TP9', 2.8, 0.0), (0,)),
    ('TP11', ('TP10', 2.8, 0.0), (0,)),
    ('TP12', ('TP11', 2.8, 0.0), (0,)),
]


def ours(p):
    return T(p.x) - 100.0, 138.0 - T(p.y)


def dangling(board, gone):
    """Track segments left with a free end once `gone` (uuids) is removed. Pure read: pads, vias
    and zone fills anchor an end; then free ends are pruned repeatedly in Python."""
    segs = {}
    for t in board.GetTracks():
        u = t.m_Uuid.AsString()
        if u in gone or t.GetClass() == 'PCB_VIA':
            continue
        segs[u] = (t.GetNetCode(), t.GetLayer(), (t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y), t)
    pads = [p for f in board.GetFootprints() for p in f.Pads()]
    vias = [t for t in board.GetTracks() if t.GetClass() == 'PCB_VIA' and t.m_Uuid.AsString() not in gone]
    zones = [z for z in board.Zones() if not z.GetIsRuleArea()]
    anchored = set()
    for u, (net, layer, a, b, t) in segs.items():
        for e in (a, b):
            v = VECTOR2I(*e)
            if (any(p.GetNetCode() == net and p.IsOnLayer(layer) and p.HitTest(v) for p in pads)
                    or any(x.GetNetCode() == net and x.HitTest(v) for x in vias)
                    or any(z.GetNetCode() == net and z.IsOnLayer(layer) and z.HitTestFilledArea(layer, v) for z in zones)):
                anchored.add((e, layer))
    # An end landing on the middle of another same-net segment (T-junction) is anchored too.
    for u, (net, layer, a, b, t) in segs.items():
        for e in (a, b):
            v = VECTOR2I(*e)
            if any(w != u and n2 == net and l2 == layer and t2.HitTest(v, 0)
                   for w, (n2, l2, a2, b2, t2) in segs.items()):
                anchored.add((e, layer))
    dead = set()
    while True:
        count = {}
        for u, (net, layer, a, b, t) in segs.items():
            if u not in dead:
                for e in (a, b):
                    count[(e, layer)] = count.get((e, layer), 0) + 1
        new = {u for u, (net, layer, a, b, t) in segs.items() if u not in dead and
               any(count[(e, layer)] == 1 and (e, layer) not in anchored for e in (a, b))}
        if not new:
            return dead
        dead |= new


def place():
    board = pcbnew.LoadBoard(PCB)
    fps = {f.GetReference(): f for f in board.GetFootprints()}

    # pcbnew proxies break after a Remove/Add, so: read everything, move parts in place,
    # and only remove/add items at the very end.
    # 1. LED_DIN was split by U7: its old tracks now short LED_DIN to LED_DIN_5V at R30.
    rip = {t.m_Uuid.AsString() for t in board.GetTracks() if t.GetNetname() == 'LED_DIN'}
    # 2. Tracks left hanging where the THT cans' pads were.
    loose = dangling(board, rip)
    gone = rip | loose
    print(f'rip up {len(rip)} LED_DIN items, {len(loose)} dangling segments')

    # 3. Park the parts we are about to place so they do not block each other.
    todo = {r for r, *_ in PLAN}
    for r in todo:
        fps[r].SetPosition(VECTOR2I(mm(250), mm(80)))
    placed = {}
    for ref, target, rots in PLAN:
        if isinstance(target[0], str):
            bx, by = placed[target[0]]
            target = (bx + target[1], by + target[2])
        todo.discard(ref)
        sp = Space(board, SIZE, ignore_refs=todo, ignore_tracks=gone)
        spots = sp.find(fps[ref], target, radius=10, rots=rots, limit=1)
        if not spots:
            sys.exit(f'{ref}: no free spot within 10 mm of {target}')
        x, y, rot = spots[0]
        kx, ky = sp.to_k(x, y)
        fps[ref].SetOrientationDegrees(rot)
        fps[ref].SetPosition(VECTOR2I(mm(kx), mm(ky)))
        placed[ref] = (x, y)
        print(f'{ref:5} at ({x:6.2f}, {y:6.2f}) rot {rot:3}   target ({target[0]:.2f}, {target[1]:.2f})')

    def hole(f):
        return next(p.GetPosition() for p in f.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH)
    h2 = hole(fps['MK2'])
    d = h2 - hole(fps['MK1'])

    # Rev A GND stitching vias that now sit in MK2's gasket seat (no vias within 2.5 mm).
    seat = [t for t in board.GetTracks() if t.GetClass() == 'PCB_VIA'
            and (t.GetPosition() - h2).EuclideanNorm() < mm(2.5) + t.GetWidth(pcbnew.F_Cu) // 2]
    gone |= {t.m_Uuid.AsString() for t in seat}
    print(f'{len(seat)} stitching vias removed from the MK2 gasket seat')

    # GND stubs the pour cannot reach: U7 pin 3, MK2 pin 3 (its ring sits inside the gasket seat).
    def pad(ref, num):
        return next(p for p in fps[ref].Pads() if p.GetNumber() == num)
    stubs = []
    for ref, num in (('U7', '3'), ('MK2', '3'), ('C12', '2')):
        p = pad(ref, num)
        seat2 = [(T(h2.x), T(h2.y), 2.5)]   # MK2's gasket seat is added below, after the reads
        spot = via_spot(board, p, avoid=seat2)
        if spot is None:
            sys.exit(f'{ref}.{num}: no room for a GND via')
        stubs.append((p.GetPosition(), VECTOR2I(mm(spot[0]), mm(spot[1]))))
    gnd = board.FindNet('GND')

    # 4. Now the removals and additions.
    doomed = [t for t in board.GetTracks() if t.m_Uuid.AsString() in gone]
    mk_rules = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetZoneName().startswith('MK1 ')]
    for t in doomed:
        board.Remove(t)
    for a, b in stubs:
        tr = pcbnew.PCB_TRACK(board)
        tr.SetStart(a); tr.SetEnd(b); tr.SetWidth(mm(0.3)); tr.SetLayer(pcbnew.F_Cu); tr.SetNet(gnd)
        board.Add(tr); tr.thisown = False
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(b); v.SetWidth(mm(0.6)); v.SetDrill(mm(0.3)); v.SetNet(gnd)
        board.Add(v); v.thisown = False
    print(f'{len(stubs)} GND stubs + vias added (U7.3, MK2.3, C12.2)')

    # MK2 gets MK1's sound-hole and gasket-seat rule areas, centred on its own sound hole.
    for z in mk_rules:
        z2 = z.Duplicate(False)
        z2 = pcbnew.Cast_to_ZONE(z2) if hasattr(pcbnew, 'Cast_to_ZONE') else z2
        z2.Move(d)
        z2.SetZoneName(z.GetZoneName().replace('MK1', 'MK2'))
        board.Add(z2)
        z2.thisown = False

    pcbnew.SaveBoard(PCB, board)
    print('saved', PCB)


def route():
    os.makedirs(BUILD, exist_ok=True)
    board = pcbnew.LoadBoard(PCB)
    was_locked = {t.m_Uuid.AsString() for t in board.GetTracks() if t.IsLocked()}
    for t in board.GetTracks():
        t.SetLocked(True)              # exported as fixed wires: Freerouting adds, never moves
    dsn, ses = f'{BUILD}/v1.dsn', f'{BUILD}/v1.ses'
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        sys.exit('DSN export failed')
    r = subprocess.run(['java', '-jar', FREEROUTING, '-de', dsn, '-do', ses, '-mp', '30', '-mt', '8',
                        '--gui.enabled=false', '--usage_and_diagnostic_data.disable_analytics=true'],
                       capture_output=True, text=True, timeout=1800)
    open(f'{BUILD}/freerouting.log', 'w').write(r.stdout + r.stderr)
    if not os.path.exists(ses):
        sys.exit(f'Freerouting wrote no session, see {BUILD}/freerouting.log')
    if not pcbnew.ImportSpecctraSES(board, ses):
        sys.exit('SES import failed')
    for t in board.GetTracks():
        t.SetLocked(t.m_Uuid.AsString() in was_locked)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    print('routed and refilled, saved', PCB)


def fix():
    """After routing: drop dangling copper, refill. Separate process (fresh SWIG proxies).
    Freerouting's T-junctions are left as they are: KiCad connects them, DRC only warns."""
    board = pcbnew.LoadBoard(PCB)
    loose = dangling(board, set())
    doomed = [t for t in board.GetTracks() if t.m_Uuid.AsString() in loose]
    for t in doomed:
        board.Remove(t)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    print(f'removed {len(doomed)} dangling segments, refilled, saved')


if __name__ == '__main__':
    try:
        {'place': place, 'route': route, 'fix': fix}[sys.argv[1]]()
    except SystemExit as e:
        print(e); sys.stdout.flush(); os._exit(1)
    except Exception:
        traceback.print_exc(); sys.stderr.flush(); os._exit(1)
    sys.stdout.flush()
    os._exit(0)
