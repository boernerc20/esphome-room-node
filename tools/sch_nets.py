#!/usr/bin/env python3
"""Print the schematic's nets as `NET  REF.PIN REF.PIN ...`, straight from kicad-cli.

    python3 tools/sch_nets.py hw/neural-node/neural-node.kicad_sch [filter ...]

A filter matches a net name or a ref (case-insensitive substring), e.g. `MIC MK2 LED`.
Used to check schematic edits: diff the output before and after.
"""
import os, re, subprocess, sys, tempfile

sch = sys.argv[1]
want = [w.lower() for w in sys.argv[2:]]
with tempfile.TemporaryDirectory() as d:
    out = os.path.join(d, 'n.net')
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', os.path.abspath(sch), '-o', out],
                   check=True, capture_output=True)
    text = open(out).read()

nets = text[text.index('(nets'):]
for block in re.split(r'\n\t\t\(net\b', nets)[1:]:
    name = re.search(r'\(name "([^"]*)"\)', block).group(1)
    nodes = re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)', block)
    line = f'{name:24} ' + ' '.join(f'{r}.{p}' for r, p in sorted(nodes))
    if not want or any(w in line.lower() for w in want):
        print(line)
