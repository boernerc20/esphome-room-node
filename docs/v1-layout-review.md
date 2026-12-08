# v1 layout: what changed from Rev A, and what to check

Produced by scripts on 2026-12-07 (`tools/v1_schematic.py` → `tools/pcb_sync.py` → `tools/v1_pcb.py place/route/fix`
→ `tools/pcb_silk.py`). Rev A's routing is untouched except where noted. Freerouting only added copper; Rev A tracks
were locked.

| Change | Where (board frame, mm from bottom-left) |
|---|---|
| C30 1000 µF THT → 220 µF SMD, rot 90 | (17.0, 5.8), next to J4 |
| C32 220 µF SMD (new, second LED bulk) | (57.25, 16.0), on the +5V feed near U3; no room by J4 |
| C20 470 µF THT → 220 µF SMD | (65.0, 5.4), same spot |
| U7 74AHCT1G125 + C31 + R31 | U7 (40.75, 16.0) beside R30; LED_DIN re-routed U1.23 → U7 → R30 |
| MK2 (DNP) + R13 + C12 | MK2 (40.0, 2.8) rot 270, bottom edge, 31.5 mm from MK1; own sound hole and gasket-seat rule areas |
| TP9–TP12 mic probe row | y 10.5, x 45.5–53.9: continues the TP4–TP7 row at the same 2.8 mm pitch |
| GND stub + via | U7 pin 3, MK2 pin 3, C12 pin 2: the pour could not reach them |
| Removed | 9 old LED_DIN track/via items, 2 GND stitching vias inside MK2's gasket seat, dangling stubs |

## Check in KiCad before ordering

1. **Freerouting's new tracks**: the MIC_BCLK/WS/DATA run to MK2 on B.Cu along the bottom edge, and LED_DIN through U7. Tidy any ugly bends.
2. **C30 pad 1 via-in-pad** (Freerouting put the +5V via in the pad). It is fine for hand soldering but wicks solder. Move it off the pad if you like.
3. **Silkscreen**: 29 overlap/over-copper warnings, mostly references of the new 0603 parts in tight spots. Cosmetic.
4. **One T-junction warning** at (18.0, 8.7) on the +5V B.Cu spine: KiCad connects it, DRC only warns.
5. **3D view**: J2, J3 and U3 have no 3D model in this KiCad install, so the STEP fit check left them out.

## Ordering (same as Rev A, `releases/rev-a/docs/layout.md`)

`tools/kicad_export.sh fab hw/neural-node v1` → `releases/v1/fab/neural-node-v1-gerbers.zip`.
JLCPCB settings: 4 layers, 1.6 mm, stack-up JLC04161H-7628, single PCB delivery (no panel, no V-cut), no PCBA, no stencil.
