# Purchased-part models

Vendor STEP files for parts the board or enclosure is designed around: modules, displays,
speakers, connectors with cables. They are the reference for `mech/interface.yaml`, and FreeCAD
imports them for fit checks. Footprint 3D models for KiCad go in `hw/lib/3d/`.

| File | Part | Source | Checked |
|---|---|---|---|
| `waveshare-2.9in-epaper-v2.step` | Waveshare 2.9" e-Paper Module (B/W) V2 | Waveshare, file dated 2023-01-16 | 2026-12-07, see below |
| `dayton-ce32a-8.step` | Dayton CE32A-8 speaker | **Simple model drawn by Claude** from Dayton's spec sheet (rev 5/4/2023, `docs/datasheets/dayton-ce32a-8-spec-sheet.pdf`) | 2026-12-07, see below |

## Waveshare 2.9" e-paper module (measured from the STEP)

Origin at the module centre; +z = display face.

- Module PCB 89.5 × 38.5 × 1.6 mm, corner radius 1.5. Our board is 89.5 × 38.0, centred, so it sits 0.25 mm inside the long edges.
- Mounting holes Ø2.0 at (±42.25, ±16.5): an 84.5 × 33.0 pattern, 2.5 mm from the short edges and 2.75 mm from the long edges. **This matches our H1–H4** (2.2 mm drill, same pattern).
- Front: glass panel 79 × 37 × 1.5 mm. FPC wraps the right edge (seen from the front) and sticks out 1.1 mm past the PCB.
- **Back, tallest parts:**
  - 8-pin PH side-entry connector: **5.8 mm**, at the left end seen from the front (x −44.25…−36.55). Seen from our board's parts side it is at the right end, next to our J3, so the cable is short.
  - Driver/FPC area: 3.0 mm.
  - FPC connector: 2.0 mm.

## Dayton CE32A-8 speaker (from the spec-sheet drawing)

- Frame: 32.00 × 32.00 mm ±0.3, square.
- Mounting: 4 × Ø2.0 mm holes on a Ø35.0 ±0.2 mm circle, so a **24.75 mm square pattern**, at the frame corners. **M2 screws** fit, into M2 heat-set inserts or 1.6 mm pilot holes in a printed boss.
- Depth: **15.5 ±0.5 mm** from the front face to the back of the magnet. Magnet Ø19.0.
- Baffle cutout: Ø31.5 (Dayton product page). The radiating cone is about Ø27.
- Sealed back chamber of 20–30 cc, foam between it and the mics (`mech/enclosure-notes.md`).
- 15.5 mm is less than the 18.8 mm stack depth, so the speaker can sit beside the board without making the case deeper. Where it goes is an enclosure decision; the assembly parks it beside the stack.

## Stack fit (`mech/freecad/stack-v1.FCStd`, and `stack-v1.step` for any viewer)

Our board sits behind the display with **the bare bottom side facing the display and the parts facing the back of the case** (the Rev A layout rule). It hangs on 4 × M2 hex standoffs. Minimum clearance from the STEP check:

| Standoff | Closest gap | Verdict |
|---|---|---|
| 6 mm | 0.2 mm, display connector to our board | no |
| **8 mm** | **2.2 mm**, display connector to our board; everything else > 3 mm | **use this**. Confirm with the mating plug fitted |
| 10 mm | > 3 mm everywhere | spare room, a 2 mm deeper case |

Stack depth, display face to the tallest part on our board, with 8 mm standoffs: **about 18.8 mm**
(3.1 display + 8 standoff + 1.6 board + about 6.1 for J4). Rev A's 16 mm C30 would have made it about 28.7 mm.
It was swapped for 5.4 mm SMD caps (requirements D5).

## Hardware per node

| Qty | Part | Note |
|---|---|---|
| 4 | M2 × 8 mm hex standoff, female-female (brass or nylon) | Between the display and our board. Not M2.5: the display holes are Ø2.0 |
| 8 | M2 × 4 mm screw | 4 through the display, 4 through our board |
| 4 | M2 × 6 mm self-tapping screw | Speaker to the case (pilot holes in the baffle pad) |
| 4 | M2 × 8 mm self-tapping screw, countersunk | Back plate to the shell corner bosses |
| — | Closed-cell foam 1.5 mm, rubber 0.5 mm | Chamber seal, mic port rings, clamp-post pads (`mech/enclosure-notes.md`) |

DigiKey: Würth 970080244 (M2 × 8 F-F brass hex, 732-12836-ND, $0.62 each at 1). The enclosure
clamps the stack from behind, so no inserts are needed (decision 0006).
