# Neural Node v1 fab package

Built by `tools/kicad_export.sh fab hw/neural-node v1` from `hw/neural-node` at commit 647d626.
ERC 0 errors, DRC 0 violations, 0 unconnected pads, schematic parity on.

**Status: draft.** Not tagged. Regenerate after the final review (SQU-11), then tag `neural-node-v1`.

## JLCPCB order

Upload `fab/neural-node-v1-gerbers.zip`.
4 layers, 1.6 mm, stack-up JLC04161H-7628, single PCB delivery (no panel, no V-cut),
no PCBA, no stencil, qty 5.

## Parts

`bom/neural-node-v1-bom.csv` is per board, DNP excluded (MK2, C11, C12, R13).
For the DigiKey order run `python3 tools/buy_list.py hw/neural-node/neural-node.kicad_sch 5`
(add `--with-dnp` for the MK2 mic and its parts) and upload `build/buy/digikey.csv` to BOM Manager.
