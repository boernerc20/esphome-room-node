"""Stamp `MPN` and `DigiKey` fields on every populated symbol (all parts are ordered from DigiKey).

    python3 tools/digikey_fields.py            # dry run: list what would change
    python3 tools/digikey_fields.py --write

PARTS maps a reference to (MPN, DigiKey cut-tape part number). A missing field is added right after
the symbol's LCSC field, hidden, with the same formatting. An existing field is overwritten.
"""
import glob, re, sys
sys.path.insert(0, 'tools')
from sch_edit import _block

PARTS = {}


def group(refs, mpn, dk):
    for r in refs.split(','):
        PARTS[r.strip()] = (mpn, dk)


# DigiKey API, 2026-12-09 (cut tape unless noted). See docs/decisions/0005-digikey-sourcing.md.
# C1/C22, 0.1 uF, 1 uF, 22 uF and R12 changed 2026-12-28: the originals went to 0 stock.
LINES = [
    ('C1,C22', 'Murata GRM21BR61E106KA73L', '490-5523-1-ND'),
    ('C2,C5,C7,C9,C10,C21,C31,C40,C50,C12', 'Yageo CC0603KRX7R9BB104', '311-1344-1-ND'),
    ('C3,C8', 'Murata GRT188R61H105KE13D', '490-12330-1-ND'),
    ('C4,C6', 'Murata GRM219R61C226ME15L', '490-9952-1-ND'),
    ('C11', 'Samsung CL10C101JB8NNNC', '1276-1008-1-ND'),
    ('C20,C30,C32', 'Panasonic EEE-FT1A221AP', 'P15084CT-ND'),
    ('D1', 'Lite-On LTST-C171GKT', '160-1423-1-ND'),
    ('R1,R2', 'Yageo RC0603FR-075K1L', '311-5.10KHRCT-ND'),
    ('R3,R4,R31', 'Yageo RC0603FR-0710KL', '311-10.0KHRCT-ND'),
    ('R6,R7,R8,R20', 'Panasonic ERJ-3EKF1003V', 'P100KHCT-ND'),
    ('R9,R10,R11,R13', 'Panasonic ERJ-3EKF33R0V', 'P33.0HCT-ND'),
    ('R12', 'Panasonic ERJ-3EKF1001V', 'P1.00KHCT-ND'),
    ('R30', 'Yageo RC0603FR-07470RL', '311-470HRCT-ND'),
    ('R40,R41', 'Yageo RC0603FR-074K7L', '311-4.70KHRCT-ND'),
    ('J1', 'GCT USB4085-GF-A', '2073-USB4085-GF-ACT-ND'),
    ('J2', 'JST S2B-PH-SM4-TB(LF)(SN)', '455-S2B-PH-SM4-TBCT-ND'),
    ('J3', 'JST S8B-PH-SM4-TB(LF)(SN)', '455-S8B-PH-SM4-TBCT-ND'),
    ('J4', 'JST S3B-XH-A-1(LF)(SN)', '455-S3B-XH-A-1-ND'),            # bulk
    ('MK1,MK2', 'TDK InvenSense ICS-43434', '1428-1066-1-ND'),
    ('SW1,SW2', 'E-Switch TL3342F160QG', 'EG2531CT-ND'),
    ('U1', 'Espressif ESP32-S3-WROOM-1-N16R8', '5407-ESP32-S3-WROOM-1-N16R8CT-ND'),
    ('U2', 'TI TLV1117LV33DCYR', '296-28778-1-ND'),
    ('U3', 'Analog Devices MAX98357AETE+T', 'MAX98357AETE+TCT-ND'),
    ('U5', 'ST USBLC6-2SC6', '497-5235-1-ND'),
    ('U6', 'Sensirion SHT40-AD1B-R2', '1649-SHT40-AD1B-R2CT-ND'),
    ('U7', 'Nexperia 74AHCT1G125GW,125', '1727-4055-1-ND'),
]
for row in LINES:
    group(*row)


def set_field(blk, name, value):
    m = re.search(r'\(property "%s" "[^"]*"' % name, blk)
    if m:
        return blk[:m.start()] + f'(property "{name}" "{value}"' + blk[m.end():]
    lc = re.search(r'\n\t\t\(property "LCSC" ', blk)
    pb = _block(blk, lc.start() + 3)
    new = re.sub(r'^\(property "LCSC" "[^"]*"', f'(property "{name}" "{value}"', pb)
    at = lc.start() + 3 + len(pb)
    return blk[:at] + '\n\t\t' + new + blk[at:]


write = '--write' in sys.argv
seen = set()
for path in sorted(glob.glob('hw/neural-node/*.kicad_sch')):
    text = open(path).read()
    out, pos, changed = [], 0, 0
    for m in re.finditer(r'\n\t\(symbol\n\t\t\(lib_id "[^"]+"\)', text):
        i = m.start() + 2
        blk = _block(text, i)
        ref = re.search(r'\(property "Reference" "([^"]+)"', blk).group(1)
        if ref not in PARTS:
            continue
        mpn, dk = PARTS[ref]
        new = set_field(set_field(blk, 'MPN', mpn), 'DigiKey', dk)
        seen.add(ref)
        if new != blk:
            out.append(text[pos:i] + new); pos = i + len(blk); changed += 1
    if changed:
        print(f'{path}: {changed} symbols')
        if write:
            open(path, 'w').write(''.join(out) + text[pos:])
missing = sorted(set(PARTS) - seen)
if missing:
    sys.exit(f'refs in PARTS not found in any sheet: {missing}')
print('written' if write else 'dry run (add --write)')
