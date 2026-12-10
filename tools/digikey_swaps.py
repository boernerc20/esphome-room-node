"""DigiKey sourcing (2026-12-09): replace parts DigiKey can't supply. One-shot, run from the repo root.

- U6 AHT20 (DigiKey has no bare chip) -> Sensirion SHT40-AD1B-R2. Stock SHT4x symbol and footprint;
  U6 moves 2.54 mm so its pins land on the existing wires. SCL is above SDA on SHT4x, so the two
  I2C labels next to it swap names.
- U2 AP7361C-33ER-13 (0 stock) -> TI TLV1117LV33DCYR. Same 1117 pinout (1 GND, 2/tab OUT, 3 IN), the
  AP1117-33 symbol stays.
- C20/C30/C32 KNSCHA RVT220UF10V67RV0037 (LCSC only) -> Panasonic EEE-FT1A221AP, case D 6.3 x 5.8
  (6.1 mm seated) on the existing CP_Elec_6.3x5.4 land pattern.
- J4 S3B-XH-A (0 stock) -> S3B-XH-A-1, same XH header and footprint.
Check with tools/sch_nets.py (diff before/after) and ERC.
"""
import glob, re, sys
sys.path.insert(0, 'tools')
from sch_edit import Sheet, _block


def swap(sh, old, new):
    assert sh.text.count(old) == 1, old
    sh.text = sh.text.replace(old, new)


def all_sheets_props(ref, **props):
    for p in glob.glob('hw/neural-node/*.kicad_sch'):
        sh = Sheet(p)
        if f'"Reference" "{ref}"' in sh.text:
            sh.set_props(ref, **props)
            sh.save()
            return
    raise KeyError(ref)


# --- U6: AHT20 -> SHT40 -------------------------------------------------------------------------
sh = Sheet('hw/neural-node/sensors.kicad_sch')
sh._lib('Sensor_Humidity:SHT4x')
i = sh.text.index('\t\t(symbol "room-node-lib:AHT20"')
blk = _block(sh.text, i + 2)
sh.text = sh.text[:i - 1] + sh.text[i + 2 + len(blk):]

m = re.search(r'\n\t\(symbol\n\t\t\(lib_id "room-node-lib:AHT20"\)\n\t\t\(at 177.8 101.6 0\)', sh.text)
i = m.start() + 1
blk = _block(sh.text, i)
new = blk.replace('(lib_id "room-node-lib:AHT20")\n\t\t(at 177.8 101.6 0)',
                  '(lib_id "Sensor_Humidity:SHT4x")\n\t\t(at 175.26 104.14 0)')
new = re.sub(r'\n\t\t\(pin "[56]"\n\t\t\t\(uuid "[^"]+"\)\n\t\t\)', '', new)   # SHT4x has 4 pins
sh.text = sh.text[:i] + new + sh.text[i + len(blk):]
sh.set_props('U6', Value='SHT40-AD1B-R2',
             Footprint='Sensor_Humidity:Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad',
             Datasheet='https://sensirion.com/media/documents/33FD6951/661CD142/HT_DS_Datasheet_SHT4x.pdf',
             Description='Digital Humidity and Temperature Sensor, ±1.8%RH, ±0.2°C, I2C 0x44, DFN-4 1.5x1.5',
             MPN='Sensirion SHT40-AD1B-R2', LCSC='')

# New pin ends: SCL (167.64, 101.6), SDA (167.64, 106.68), VDD (177.8, 96.52), VSS (177.8, 111.76).
swap(sh, '(xy 177.8 91.44)\n\t\t\t(xy 177.8 88.9)', '(xy 177.8 96.52)\n\t\t\t(xy 177.8 88.9)')
swap(sh, '(xy 167.64 104.14)\n\t\t\t(xy 162.56 104.14)', '(xy 167.64 106.68)\n\t\t\t(xy 162.56 106.68)')
lab = re.search(r'\t\(global_label "I2C_SDA"\n\t\t\(shape [a-z_]+\)\n\t\t\(at 162.56 101.6 180\)', sh.text)
scl = re.search(r'\t\(global_label "I2C_SCL"\n\t\t\(shape [a-z_]+\)\n\t\t\(at 162.56 104.14 180\)', sh.text)
assert lab and scl
sda_blk, scl_blk = _block(sh.text, lab.start() + 1), _block(sh.text, scl.start() + 1)
sh.text = (sh.text.replace(sda_blk, sda_blk.replace('"I2C_SDA"', '"I2C_SCL"'))
                  .replace(scl_blk, scl_blk.replace('"I2C_SCL"', '"I2C_SDA"').replace(' 104.14 ', ' 106.68 ')))

swap(sh, 'Temperature / humidity (AHT20, I2C 0x38)', 'Temperature / humidity (SHT40, I2C 0x44)')
swap(sh, 'Pin 1 and 6 are NC on the AHT20 (no-connect pin type).\\nProject-library part re-made from LCSC C2757850 (6 pads, 1.0 mm pitch);\\npinout per Aosong AHT20 datasheet v1.1 section 3.',
     'SHT40-AD1B-R2 (was AHT20: DigiKey has no bare AHT20, decision 0005).\\nStock Sensirion symbol/footprint, 4 pads, 0.8 mm pitch; the centre pad is\\nnot soldered (NoCentralPad footprint).')
sh.save()

# --- U2, C20/C30/C32, J4 ------------------------------------------------------------------------
all_sheets_props('U2', Value='TLV1117LV33DCYR', MPN='TI TLV1117LV33DCYR',
                 Datasheet='https://www.ti.com/lit/ds/symlink/tlv1117lv.pdf',
                 Description='1A LDO, 3.3V fixed, 1117 pinout (1 GND, 2/tab OUT, 3 IN), SOT-223')
for ref in ('C20', 'C30', 'C32'):
    # Land pattern stays CP_Elec_6.3x5.4 (0.1 mm narrower pad pitch than 6.3x5.8, fine for case D);
    # the real 6.1 mm height is in mech/interface.yaml.
    all_sheets_props(ref, MPN='Panasonic EEE-FT1A221AP')
all_sheets_props('J4', MPN='JST S3B-XH-A-1(LF)(SN)')

top = Sheet('hw/neural-node/neural-node.kicad_sch')
swap(top, '-> AP7361C LDO -> +3V3 (module, mic, AHT20, e-paper)', '-> TLV1117LV33 LDO -> +3V3 (module, mic, SHT40, e-paper)')
top.save()
