# Neural Node v1 fab package

Built by `tools/kicad_export.sh fab hw/neural-node v1` from `hw/neural-node` at board commit 3b526a7 (PR #51), KiCad 10.0.9.
ERC 0 errors (1 warning), DRC 0 errors (11 warnings), 0 unconnected pads, 0 schematic parity issues.

**Status: draft, board review (SQU-11) still open.** Do not order until it is approved. If `hw/` changes after 3b526a7, rebuild.
Then tag `neural-node-v1`.

## JLCPCB order

Upload `fab/neural-node-v1-gerbers.zip`.
4 layers, 1.6 mm, stack-up JLC04161H-7628, single PCB delivery (no panel, no V-cut),
no PCBA, qty 5.

## Parts

`bom/neural-node-v1-bom.csv` is per board, DNP excluded (MK2, C11, C12, R13).
For the DigiKey order run `python3 tools/buy_list.py hw/neural-node/neural-node.kicad_sch 5`
(add `--with-dnp` for the MK2 mic and its parts) and upload `build/buy/digikey.csv` to BOM Manager.
Check stock right before ordering. Five parts were swapped on 2026-12-28 because they had none (decision 0005).

The STEP has no bodies for J2 and J3: the KiCad library here has no 3D model for the SMD PH headers.
