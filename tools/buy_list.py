#!/usr/bin/env python3
"""Parts to buy for N hand-built boards, split by where they come from.

    python3 tools/buy_list.py hw/neural-node/neural-node.kicad_sch 5 [--with-dnp]

Writes build/buy/lcsc.csv (upload at lcsc.com -> BOM Tool) and prints the parts LCSC does not
have. Spares: +2 per line for ICs and connectors, +20 % (at least +10) for passives. Passives
are cheap and tiny, and you will drop some.
"""
import csv, io, math, os, subprocess, sys, tempfile

sch, n = sys.argv[1], int(sys.argv[2])
with_dnp = '--with-dnp' in sys.argv
with tempfile.TemporaryDirectory() as d:
    out = os.path.join(d, 'bom.csv')
    subprocess.run(['kicad-cli', 'sch', 'export', 'bom', os.path.abspath(sch), '-o', out,
                    '--fields', 'Reference,Value,Footprint,LCSC,MPN,${QUANTITY},${DNP}',
                    '--labels', 'Refs,Value,Footprint,LCSC,MPN,Qty,DNP',
                    '--group-by', 'Value,Footprint,LCSC,${DNP}', '--ref-range-delimiter', ''],
                   check=True, capture_output=True)
    rows = list(csv.DictReader(open(out)))

lcsc, other = [], []
for r in rows:
    if r['DNP'] and not with_dnp:
        continue
    if r['LCSC'] in ('-', ''):          # test pads, nothing to buy
        continue
    qty = int(r['Qty']) * n
    passive = r['Footprint'].startswith(('Resistor_SMD', 'Capacitor_SMD', 'LED_SMD'))
    buy = qty + (max(10, math.ceil(qty * 0.2)) if passive else 2)
    line = {'LCSC Part Number': r['LCSC'], 'Quantity': buy, 'Value': r['Value'],
            'MPN': r['MPN'], 'Refs': r['Refs']}
    (lcsc if r['LCSC'].startswith('C') and r['LCSC'][1:].isdigit() else other).append(line)

os.makedirs('build/buy', exist_ok=True)
with open('build/buy/lcsc.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['LCSC Part Number', 'Quantity', 'Value', 'MPN', 'Refs'])
    w.writeheader(); w.writerows(lcsc)
print(f'{len(lcsc)} LCSC lines for {n} boards -> build/buy/lcsc.csv')
for o in other:
    print(f'  elsewhere ({o["LCSC Part Number"]}): {o["Quantity"]} x {o["MPN"] or o["Value"]}  [{o["Refs"]}]')
