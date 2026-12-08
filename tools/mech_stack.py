"""Build mech/freecad/stack-v1.FCStd and mech/freecad/stack-v1.step: e-paper module, v1 board on
M2 standoffs, and the CE32A-8 speaker (parked beside the stack until the enclosure places it).

    kicad-cli pcb export step hw/neural-node/neural-node.kicad_pcb --subst-models --force -o build/board-v1.step
    freecadcmd tools/mech_stack.py

The speaker is a simple model made from Dayton's spec-sheet drawing (mech/parts/README.md), so
mech/parts/dayton-ce32a-8.step is written too. Numbers come from mech/interface.yaml (standoff).
"""
import math, os
import FreeCAD as App, Part
from FreeCAD import Vector, Matrix

ROOT = os.getcwd()   # run from the repo root (freecadcmd does not set __file__)
L = 8.0   # standoff length, mech/interface.yaml stack.standoff

disp = Part.Shape(); disp.read(f'{ROOT}/mech/parts/waveshare-2.9in-epaper-v2.step')
# the vendor model carries its own 6 mm standoffs and screws: drop them, ours replace them
dsol = [s for s in disp.Solids if not (s.Volume < 50 and abs(abs(s.BoundBox.Center.x) - 42.25) < 2)]

board = Part.Shape(); board.read(f'{ROOT}/build/board-v1.step')
m = Matrix(); m.move(Vector(-100, 138, 0))   # KiCad sheet -> board frame
r = Matrix(); r.rotateY(math.pi)              # parts face away from the display
t = Matrix(); t.move(Vector(44.75, -19.0, -L))
board.transformShape(t.multiply(r.multiply(m)))

# Dayton CE32A-8, from the spec sheet: 32 x 32 frame, 4 x d2.0 holes on a d35.0 circle,
# 15.5 deep overall, d19 magnet. Front face at z = 0, body toward -z.
frame = Part.makeBox(32, 32, 3.0, Vector(-16, -16, -3.0))
for a in (45, 135, 225, 315):
    x, y = 17.5 * math.cos(math.radians(a)), 17.5 * math.sin(math.radians(a))
    frame = frame.cut(Part.makeCylinder(1.0, 3.0, Vector(x, y, -3.0)))
cone = Part.makeCylinder(13.5, 1.0, Vector(0, 0, -1.0))
basket = Part.makeCone(13.5, 10.0, 6.5, Vector(0, 0, -9.0))
magnet = Part.makeCylinder(9.5, 6.5, Vector(0, 0, -15.5))
speaker = frame.fuse([basket, magnet]).cut(cone).removeSplitter()
speaker.exportStep(f'{ROOT}/mech/parts/dayton-ce32a-8.step')
spk = speaker.copy(); spk.translate(Vector(80, 0, 0))   # parked: enclosure layout decides

doc = App.newDocument('stack')
parts = [('epaper_module', Part.makeCompound(dsol)), ('neural_node_v1', board), ('speaker_CE32A_parked', spk)]
for i, (x, y) in enumerate(((42.25, 16.5), (-42.25, 16.5), (42.25, -16.5), (-42.25, -16.5))):
    parts.append((f'standoff_M2x{L:g}_{i + 1}', Part.makeCylinder(1.75, L, Vector(x, y, -L))))
for name, shp in parts:
    o = doc.addObject('Part::Feature', name); o.Shape = shp
doc.saveAs(f'{ROOT}/mech/freecad/stack-v1.FCStd')
Part.makeCompound([s for _, s in parts]).exportStep(f'{ROOT}/mech/freecad/stack-v1.step')
print('wrote stack-v1.FCStd, stack-v1.step, dayton-ce32a-8.step')
