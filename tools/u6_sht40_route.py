#!/usr/bin/env python3
"""Re-route U6 after the AHT20 -> SHT40 footprint swap (tools/digikey_swaps.py + pcb_sync.py).

U6 turns to 270 deg so SCL/SDA face the vias above it (151.6 / 153.6, 129.6) and VDD/GND face
C50 and the GND loop below. Only the stubs that went to the old AHT20 pads are replaced; the
trunks, vias and C50 wiring stay. Check afterwards: DRC with --schematic-parity --refill-zones.
"""
import pcbnew
from pcbnew import FromMM as mm, ToMM as T, VECTOR2I

PCB = 'hw/neural-node/neural-node.kicad_pcb'
b = pcbnew.LoadBoard(PCB)
u = b.FindFootprintByReference('U6')
u.SetOrientationDegrees(270)
pads = {p.GetNumber(): (round(T(p.GetPosition().x), 3), round(T(p.GetPosition().y), 3)) for p in u.Pads()}
assert pads == {'1': (153.0, 134.3), '2': (152.2, 134.3), '3': (152.2, 135.7), '4': (153.0, 135.7)}, pads

# Stubs to the old AHT20 pads (start, end) in mm.
OLD = {((154.5, 135.0), (153.6, 135.0)), ((151.6, 135.0), (150.7, 135.0)),
       ((152.35, 136.0), (152.35, 130.35)), ((152.35, 130.35), (151.6, 129.6)), ((151.6, 136.0), (152.35, 136.0)),
       ((152.85, 136.0), (152.85, 130.35)), ((152.85, 130.35), (153.6, 129.6)), ((153.6, 136.0), (152.85, 136.0)),
       ((149.7, 136.875), (154.5, 136.875))}   # GND loop: split at x = 153 for the U6 GND drop
gone = 0
for t in list(b.GetTracks()):
    if t.Type() != pcbnew.PCB_TRACE_T:
        continue
    k = ((round(T(t.GetStart().x), 3), round(T(t.GetStart().y), 3)), (round(T(t.GetEnd().x), 3), round(T(t.GetEnd().y), 3)))
    if k in OLD or (k[1], k[0]) in OLD:
        b.Remove(t); gone += 1
assert gone == len(OLD), gone

nets = {n: b.FindNet(n) for n in ("I2C_SCL", "I2C_SDA", "+3V3", "GND")}


def seg(net, w, *pts):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(VECTOR2I(mm(x1), mm(y1))); t.SetEnd(VECTOR2I(mm(x2), mm(y2)))
        t.SetWidth(mm(w)); t.SetLayer(pcbnew.F_Cu); t.SetNet(nets[net])
        b.Add(t)


seg('I2C_SCL', 0.2, (152.2, 134.3), (152.2, 130.2), (151.6, 129.6))
seg('I2C_SDA', 0.2, (153.0, 134.3), (153.0, 130.2), (153.6, 129.6))
# The SHT4x footprint keeps tracks off the body: bottom pads are entered from below.
seg('+3V3', 0.25, (152.2, 135.7), (152.2, 136.3), (150.7, 136.3), (150.7, 135.0))
seg('GND', 0.25, (149.7, 136.875), (153.0, 136.875), (154.5, 136.875))
seg('GND', 0.25, (153.0, 135.7), (153.0, 136.875))
b.Save(PCB)
print('U6 re-routed, removed', gone, 'segments')
