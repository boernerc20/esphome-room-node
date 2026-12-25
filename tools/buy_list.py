#!/usr/bin/env python3
"""Parts to buy for N hand-built boards. Everything comes from DigiKey.

    python3 tools/buy_list.py hw/neural-node/neural-node.kicad_sch 5 [--with-dnp]

Writes build/buy/digikey.csv (DigiKey -> BOM Manager -> upload) and prints any populated part
with no `DigiKey` field. Spares: +2 per line for ICs and connectors, +20 % (at least +10) for
passives. Passives are cheap and tiny, and you will drop some.
"""
import csv, math, os, subprocess, sys, tempfile

sch, n = sys.argv[1], int(sys.argv[2])
with_dnp = '--with-dnp' in sys.argv
with tempfile.TemporaryDirectory() as d:
    out = os.path.join(d, 'bom.csv')
    subprocess.run(['kicad-cli', 'sch', 'export', 'bom', os.path.abspath(sch), '-o', out,
                    '--fields', 'Reference,Value,Footprint,DigiKey,MPN,${QUANTITY},${DNP}',
                    '--labels', 'Refs,Value,Footprint,DigiKey,MPN,Qty,DNP',
                    '--group-by', 'DigiKey' if with_dnp else 'DigiKey,${DNP}', '--ref-range-delimiter', ''],
                   check=True, capture_output=True)
    rows = list(csv.DictReader(open(out)))

dk, missing = [], []
for r in rows:
    if r['DNP'] and not with_dnp:
        continue
    if r['Footprint'].startswith('TestPoint:'):   # test pads, nothing to buy
        continue
    qty = int(r['Qty']) * n
    passive = r['Footprint'].startswith(('Resistor_SMD', 'Capacitor_SMD', 'LED_SMD'))
    buy = qty + (max(10, math.ceil(qty * 0.2)) if passive else 2)
    line = {'Digi-Key Part Number': r['DigiKey'], 'Manufacturer Part Number': r['MPN'],
            'Quantity': buy, 'Customer Reference': r['Refs']}
    (dk if r['DigiKey'] else missing).append(line)

os.makedirs('build/buy', exist_ok=True)
with open('build/buy/digikey.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['Digi-Key Part Number', 'Manufacturer Part Number', 'Quantity',
                                      'Customer Reference'])
    w.writeheader(); w.writerows(dk)
print(f'{len(dk)} DigiKey lines for {n} boards -> build/buy/digikey.csv')
for o in missing:
    print(f'  NO DigiKey field: {o["Quantity"]} x {o["Manufacturer Part Number"]}  [{o["Customer Reference"]}]')
