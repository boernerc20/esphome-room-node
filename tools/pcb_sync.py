#!/usr/bin/env python3
"""Headless "Update PCB from Schematic" (KiCad 10 has no CLI for it).

    python3 tools/pcb_sync.py hw/neural-node            # dry run: report only
    python3 tools/pcb_sync.py hw/neural-node --write    # apply and save

- Footprints missing from the board are added off-board at x >= 200 mm (place them afterwards),
  linked to their symbols (path, sheet), with value, LCSC/MPN fields and DNP set.
- A footprint whose library footprint changed is swapped in place (same position, side, rotation).
- Pad nets are set from the schematic netlist. A board net whose pads all moved into one schematic
  net is renamed (its tracks follow). Nets that were split are reported with their track count:
  those tracks now short two nets and must be ripped up and re-routed.
- Footprints with no symbol (mounting holes) are left alone. Footprints whose symbol is gone are
  reported, not deleted.
Check afterwards: kicad-cli pcb drc --schematic-parity.
"""
import gc, os, re, subprocess, sys, tempfile, traceback
import pcbnew

gc.disable()   # GC passes over half-owned SWIG proxies segfault; the process is short-lived

STOCK = '/usr/share/kicad/footprints'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def netlist(sch):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, 'n.net')
        subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', os.path.abspath(sch), '-o', out],
                       check=True, capture_output=True)
        t = open(out).read()
    comps = {}
    comp_txt = t[t.index('(components'):t.index('(libparts')]
    for blk in re.split(r'\n\t\t\(comp\b', comp_txt)[1:]:
        g = lambda pat: (re.search(pat, blk) or [None, ''])[1]
        ref = g(r'\(ref "([^"]+)"\)')
        props = dict(re.findall(r'\(property\s*\(name "([^"]+)"\)\s*\(value "([^"]*)"\)', blk))
        comps[ref] = {
            'value': g(r'\(value "([^"]*)"\)'),
            'footprint': g(r'\(footprint "([^"]*)"\)'),
            'sheetname': g(r'\(names "([^"]*)"\)'),
            'sheetfile': props.get('Sheetfile', ''),
            'sheet_tstamps': g(r'\(sheetpath\s*\(names "[^"]*"\)\s*\(tstamps "([^"]*)"\)'),
            'uuid': re.findall(r'\(tstamps "([0-9a-f-]{36})"\)', blk)[-1],
            'fields': {k: v for k, v in re.findall(r'\(field\s*\(name "([^"]+)"\) "([^"]*)"\)', blk)
                       if k not in ('Footprint', 'Datasheet', 'Description')},
            'description': g(r'\(libsource\s*\(lib "[^"]*"\)\s*\(part "[^"]*"\)\s*\(description "([^"]*)"\)'),
            'dnp': '(name "dnp")' in blk,
        }
    nets = {}
    for blk in re.split(r'\n\t\t\(net\b', t[t.index('(nets'):])[1:]:
        name = re.search(r'\(name "([^"]*)"\)', blk).group(1)
        nets[name] = re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)', blk)
    return comps, nets


def load_fp(fpid, proj_dir):
    lib, name = fpid.split(':')
    for cand in (f'{STOCK}/{lib}.pretty', os.path.join(proj_dir, '..', 'lib', f'{lib}.pretty')):
        if os.path.isdir(cand):
            try:
                fp = pcbnew.FootprintLoad(cand, name)
            except Exception:
                fp = None
            if fp:
                fp.SetFPIDAsString(fpid)
                return fp
    raise FileNotFoundError(fpid)


def link(f, c):
    """Symbol link, value, fields, DNP. Call before the board is mutated (SWIG down-casting)."""
    f.SetPath(pcbnew.KIID_PATH(c['sheet_tstamps'] + c['uuid']))
    f.SetSheetname(c['sheetname'])
    if c['sheetfile']:
        f.SetSheetfile(c['sheetfile'])
    f.SetValue(c['value'])
    fields = dict(c['fields'])
    if c['description']:
        fields['Description'] = c['description']
    for k, v in fields.items():
        new = not f.HasField(k)
        f.SetField(k, v)
        if new:   # a new field defaults to visible silkscreen text: hide it, as KiCad's own update does
            fld = f.GetField(k)
            fld.SetVisible(False)
            fld.SetLayer(pcbnew.F_Fab if not f.IsFlipped() else pcbnew.B_Fab)
    f.SetDNP(c['dnp'])   # BOM/position-file exclusion stays as the symbol's in_bom says


def main():
    proj = sys.argv[1].rstrip('/')
    write = '--write' in sys.argv
    name = os.path.basename(proj)
    board = pcbnew.LoadBoard(os.path.join(proj, f'{name}.kicad_pcb'))
    comps, nets = netlist(os.path.join(proj, f'{name}.kicad_sch'))

    pin_net = {(r, p): n for n, nodes in nets.items() for r, p in nodes}
    fps = {f.GetReference(): f for f in board.GetFootprints()}

    # Old board nets -> pads, for the rename/split analysis (before anything changes).
    old = {}
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetNetCode() > 0:
                old.setdefault(p.GetNetname(), set()).add((f.GetReference(), p.GetNumber()))
    tracks_by_net = {}
    for t in board.GetTracks():
        tracks_by_net[t.GetNetname()] = tracks_by_net.get(t.GetNetname(), 0) + 1

    # Phase 1, read only: load every footprint we will need. pcbnew's SWIG proxies stop
    # down-casting once the board has been mutated, so no library loads after this point.
    todo = [(ref, c) for ref, c in sorted(comps.items())
            if c['footprint'] and (ref not in fps or fps[ref].GetFPIDAsString() != c['footprint'])]
    loaded = {ref: load_fp(c['footprint'], proj) for ref, c in todo}

    for ref, c in comps.items():
        if ref in loaded:
            loaded[ref].SetReference(ref)
            link(loaded[ref], c)
        elif ref in fps:
            link(fps[ref], c)

    # Phase 2: add and swap footprints.
    added, swapped, x_stage = [], [], 200.0
    for ref, c in todo:
        f = fps.get(ref)
        new = loaded[ref]
        new.SetReference(ref)
        if f is not None:   # swap in place
            new.SetPosition(f.GetPosition())
            if f.IsFlipped():
                new.Flip(new.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
            new.SetOrientation(f.GetOrientation())
            swapped.append(f'{ref}: {f.GetFPIDAsString()} -> {c["footprint"]}')
            board.Remove(f)
        else:
            new.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_stage), pcbnew.FromMM(100)))
            x_stage += 8
            added.append(f'{ref} ({c["footprint"]})')
        board.Add(new)
        new.thisown = False
        fps[ref] = new

    # Nets.
    nettable = board.GetNetInfo()
    def net_item(n):
        item = nettable.GetNetItem(n)
        if item is None:
            item = pcbnew.NETINFO_ITEM(board, n)
            board.Add(item)
            item.thisown = False
        return item

    renames, splits = {}, []
    for oname, pads in old.items():
        targets = {pin_net.get(p) for p in pads}
        if len(targets) == 1 and None not in targets:
            (t,) = targets
            if t != oname:
                renames[oname] = t
        elif tracks_by_net.get(oname):
            splits.append(f'{oname}: pads now on {sorted(x or "(none)" for x in targets)}, '
                          f'{tracks_by_net[oname]} tracks/vias to rip up')

    for f in board.GetFootprints():
        for p in f.Pads():
            n = pin_net.get((f.GetReference(), p.GetNumber()))
            if n is not None:
                p.SetNet(net_item(n))
            elif f.GetReference() in comps:
                p.SetNetCode(0)
    for t in board.GetTracks():
        if t.GetNetname() in renames:
            t.SetNet(net_item(renames[t.GetNetname()]))
    for z in board.Zones():
        if z.GetNetname() in renames:
            z.SetNet(net_item(renames[z.GetNetname()]))

    orphans = sorted(r for r, f in fps.items() if r not in comps and not f.GetPath().empty())
    print('added:   ', *added or ['-'], sep='\n  ')
    print('swapped: ', *swapped or ['-'], sep='\n  ')
    print('renamed nets:', *[f'{a} -> {b}' for a, b in renames.items()] or ['-'], sep='\n  ')
    print('split nets (rip up these tracks):', *splits or ['-'], sep='\n  ')
    if orphans:
        print('footprints whose symbol is gone (not deleted):', ' '.join(orphans))
    if write:
        board.BuildConnectivity()
        pcbnew.SaveBoard(board.GetFileName(), board)
        print('saved', board.GetFileName())
    else:
        print('dry run, nothing saved (add --write)')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.stdout.flush(); sys.stderr.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)   # skip interpreter teardown (same SWIG ownership problem)
