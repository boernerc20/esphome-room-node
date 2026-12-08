#!/usr/bin/env python3
"""v1 schematic changes on top of Rev A (tag rev-a-sph0645). Applied once, 2026-12-07.

    python3 tools/v1_schematic.py      # from the repo root; restores the Rev A sheets first

- Microphone: MK2 second SPH0645 (right channel, DNP) + C12 + R13; mic test pads TP9-TP12.
- LED ring: U7 74AHCT1G125 level shifter, C31 decoupling, R31 pull-down; R30 moves after U7.
- Low-profile bulk caps (thinner stack, docs/requirements.md D5): C30 1000 uF 10x16 THT -> 220 uF 6.3x5.4 SMD
  plus C32 in parallel; C20 470 uF 8x11.5 THT -> 220 uF 6.3x5.4 SMD.
- LCSC fields filled from releases/rev-a/bom/rev-a-bom-lcsc.csv (U1, U2, U3, U5, J1, SW1, SW2).
- All sheets: title block to "Neural Node v1".
Check: python3 tools/sch_nets.py hw/neural-node/neural-node.kicad_sch MIC LED MK2 U7
"""
import glob, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sch_edit import Sheet, _block, _u

HW = 'hw/neural-node'

# Start from the Rev A sheets at the tag, with the project renamed (symbol instances are keyed by it).
import subprocess
for path in subprocess.run(['git', 'ls-tree', '--name-only', 'rev-a-sph0645', 'kicad/room-node/'],
                           capture_output=True, text=True, check=True).stdout.split():
    if path.endswith('.kicad_sch'):
        text = subprocess.run(['git', 'show', f'rev-a-sph0645:{path}'], capture_output=True, text=True, check=True).stdout
        dst = os.path.basename(path).replace('room-node.kicad_sch', 'neural-node.kicad_sch')
        open(f'{HW}/{dst}', 'w').write(text.replace('(project "room-node"', '(project "neural-node"'))
R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'
TPFP = 'TestPoint:TestPoint_Pad_D1.5mm'
pwr = iter(range(67, 200))   # Rev A uses #PWR up to 066


def P():
    return f'#PWR{next(pwr):03d}'


def right(p, d=7.62):
    return (round(p[0] + d, 2), p[1])


def left(p, d=7.62):
    return (round(p[0] - d, 2), p[1])


# ---------------- Microphone ----------------
m = Sheet(f'{HW}/microphone.kicad_sch')
mk1 = m.pin_ends('MK1')
m.label('MIC_WS', mk1['1'])      # names the mic-side clock nets (were Net-(MK1-WS/BCLK))
m.label('MIC_BCLK', mk1['4'])

# Test pads: pad, short wire right, label.
for ref, y, net in (('TP9', 152.4, 'MIC_BCLK'), ('TP10', 160.02, 'MIC_WS'),
                    ('TP11', 167.64, 'I2S_MIC_DATA'), ('TP12', 175.26, 'GND')):
    tp = m.add_part('Connector:TestPoint', ref, net, (38.1, y), {'Footprint': TPFP, 'LCSC': '-'})
    end = right(tp['1'])
    m.wire(tp['1'], end)
    if net == 'GND':
        m.power('GND', end, P())
    else:
        m.label(net, end, glob=(net == 'I2S_MIC_DATA'))

c12 = m.add_part('Device:C', 'C12', '0.1µF', (88.9, 160.02), {'Footprint': C0603, 'LCSC': 'C14663'}, dnp=True)
m.power('+3V3', c12['1'], P()); m.power('GND', c12['2'], P())

mk2 = m.add_part('Sensor_Audio:SPH0645LM4H', 'MK2', 'SPH0645LM4H-B', (124.46, 157.48),
                 {'Footprint': 'Sensor_Audio:Knowles_SPH0645LM4H-6_3.5x2.65mm',
                  'MPN': 'Knowles/Syntiant SPH0645LM4H-B', 'LCSC': 'TBD'}, dnp=True)
m.power('+3V3', mk2['5'], P())
m.power('GND', mk2['3'], P())
sel = left(mk2['2'], 5.08)                      # SELECT high = right channel
m.wire(mk2['2'], sel); m.power('+3V3', sel, P())
for pin, net in (('1', 'MIC_WS'), ('4', 'MIC_BCLK'), ('6', 'MIC2_DATA')):
    end = right(mk2[pin])
    m.wire(mk2[pin], end); m.label(net, end)

r13 = m.add_part('Device:R', 'R13', '33Ω', (165.1, 152.4),
                 {'Footprint': R0603, 'MPN': 'Uniroyal 0603WAF330JT5E', 'LCSC': 'C23140'}, dnp=True)
m.label('MIC2_DATA', r13['1'], left=True)
m.label('I2S_MIC_DATA', r13['2'], glob=True)

m.text_note('v1 (2026-12-07). MK2 = optional second mic, DNP by default: fit MK2, C12 and R13 together.\n'
            'SELECT high = right channel on the same I2S bus; MK1 stays left. Firmware: stereo capture.\n'
            'Layout: MK2 at the bottom edge ~31.5 mm from MK1, own sound hole + gasket seat, R13 at MK2.\n'
            'TP9-TP12: mic probe row, continues the TP4-TP7 test-pad row (BCLK, WS, DATA + GND pad for the scope spring).',
            (25.4, 182.88))
m.save()

# ---------------- LED ring ----------------
l = Sheet(f'{HW}/led_ring.kicad_sch')
# R30 pin 1 was on the global LED_DIN label. It now hangs off the shifter output.
i = l.text.index('\t(global_label "LED_DIN"')
old = _block(l.text, i)
x, y = re.search(r'\(at ([-\d.]+) ([-\d.]+) ', old).groups()
l.text = l.text[:i] + (f'(label "LED_DIN_5V"\n\t\t(at {x} {y} 180)\n\t\t(fields_autoplaced yes)\n'
                       '\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify right bottom)\n\t\t)\n'
                       f'\t\t(uuid "{_u()}")\n\t)') + l.text[i + len(old):]
l.text = l.text.replace('No level shifter (works on the breadboard);\\nif the strip flickers on rev A, rev B adds a 74AHCT125.',
                        'v1: level shifter U7 added (below).')
l.text = l.text.replace('R30 near U1. C30 across J4', 'R30 near J4 (v1: after U7). C30 across J4')

u7 = l.add_part('74xGxx:74AHCT1G125', 'U7', '74AHCT1G125GW', (101.6, 157.48),
                {'Footprint': 'Package_TO_SOT_SMD:SOT-353_SC-70-5', 'MPN': 'Nexperia 74AHCT1G125GW,125',
                 'LCSC': 'C12495'})
l.power('+5V', u7['5'], P())
l.power('GND', u7['3'], P())
oe = (round(u7['1'][0] + 7.62, 2), round(u7['1'][1] - 5.08, 2))  # OE# low = always driving
l.wire(u7['1'], (u7['1'][0], oe[1]), oe); l.power('GND', oe, P())
a_end = left(u7['2'], 15.24)
tee = left(u7['2'], 7.62)
l.wire(u7['2'], tee, a_end); l.junction(tee)
l.label('LED_DIN', a_end, glob=True, left=True)
r31 = l.add_part('Device:R', 'R31', '10k', (tee[0], round(tee[1] + 6.35, 2)), {'Footprint': R0603, 'LCSC': 'C25804'})
l.wire(tee, r31['1']); l.power('GND', r31['2'], P())
y_end = right(u7['4'])
l.wire(u7['4'], y_end); l.label('LED_DIN_5V', y_end)
c31 = l.add_part('Device:C', 'C31', '0.1µF', (134.62, 157.48), {'Footprint': C0603, 'LCSC': 'C14663'})
l.power('+5V', c31['1'], P()); l.power('GND', c31['2'], P())
l.text_note('v1 (2026-12-07). U7 shifts LED_DIN 3.3 V -> 5 V: WS2812B at 5 V needs >= 3.5 V high, the\n'
            'ESP32 gives 3.29 V (docs/decisions/0002). R31 holds DIN low while GPIO21 floats at boot.\n'
            'R30 now sits after U7. Layout: U7, C31 and R30 near J4; C31 at U7 pin 5.',
            (25.4, 182.88))
BULK = {'Value': '220µF 10V', 'Footprint': 'Capacitor_SMD:CP_Elec_6.3x5.4',
        'MPN': 'KNSCHA RVT220UF10V67RV0037', 'LCSC': 'C2833309'}
l.set_props('C30', **BULK)
c32 = l.add_part('Device:C_Polarized', 'C32', BULK['Value'], (203.2, 102.87),
                 {k: v for k, v in BULK.items() if k != 'Value'})
l.power('+5V', c32['1'], P()); l.power('GND', c32['2'], P())
l.save()

a = Sheet(f'{HW}/audio_out.kicad_sch')
a.set_props('C20', **BULK)
a.save()

# ---------------- LCSC numbers that were only in the Rev A BOM csv ----------------
LCSC = {'mcu': {'U1': 'C2913202', 'U2': 'C3743528', 'U5': 'C7519', 'J1': 'C7095263',
                'SW1': 'C2886898', 'SW2': 'C2886898'},
        'audio_out': {'U3': 'C910544'},
        'microphone': {'MK1': 'DigiKey', 'MK2': 'DigiKey'}}   # SPH0645LM4H-B is not on LCSC
for sheet, parts in LCSC.items():
    sh = Sheet(f'{HW}/{sheet}.kicad_sch')
    for ref, num in parts.items():
        sh.set_props(ref, LCSC=num)
    sh.save()

# ---------------- Title blocks ----------------
for f in glob.glob(f'{HW}/*.kicad_sch'):
    t = open(f).read()
    t = t.replace('(title "Room node rev A', '(title "Neural Node v1').replace('(rev "A")', '(rev "v1")')
    open(f, 'w').write(t)
print('v1 schematic changes applied')
