# Enclosure notes (3D print)

v1 = wall slab, [decision 0006](../docs/decisions/0006-enclosure-wall-mount.md). Model:
`mech/freecad/enclosure-v1.FCStd` / `.step`, built by `freecadcmd tools/mech_enclosure.py` from
`mech/interface.yaml` (`enclosure:`). The script fails loudly on collisions with the stack, the
speaker or the antenna keepout. Print files are in `mech/print/v1/`, already in print orientation.

**Orientation.** Seen from the **front**, the board is mirrored: USB-C, MK1 and the antenna side
of the WROOM are on the **right**, and J2, J3 and the speaker are on the **left**. The left/right
in `fixed_parts` and in the rev A notes below are seen from the parts side.

## Parts

| File | Material | Print | Notes |
|---|---|---|---|
| `shell.stl` | PLA/PETG, opaque | front face down, no supports | 12.5 mm bridge over the LED channel floor. 45° chamfer round the window |
| `back.stl` | PLA/PETG | outer face down | Keyholes for 2 wall screws (Ø4 shank, head ≤ 7.5). One cup is inside the speaker chamber and is closed |
| `diffuser-petg.stl` | **translucent PETG** | cap face down | U-shape. Plug 0.1 mm clearance in the slot. Glue it in after the strip |
| `mic-boot-mk1.stl` | PLA/PETG | as is | Ø1.6 bore. Fit `mic-boot-mk2` only when MK2 is fitted |

## Assembly

1. Speaker: 1 mm foam gasket on the baffle, 4 × M2 × 6 self-tapping screws into the pad. Feed
   the J2 wire through the Ø3 hole in the partition, then seal it with hot glue.
2. LED strip: drop it into the channel through the front slot, with the DIN end at the **top of
   the right run**. Stick it to the floor and feed the wire down through the floor slot. Glue in
   the diffuser.
3. Stack: display + 4 × M2 × 8 F-F standoffs + board, as in `mech/parts/README.md`. Put a foam
   ring (ID 2, OD 5, 1.5 mm closed cell) round each mic port on the board side that faces the
   display, then fit the mic boot between the display and the board, with its arm running
   towards the bottom edge.
4. Lay the stack face-down in the shell. The LED channel's inner walls locate it.
   Connect J2 and J4 (LED wire, routed under the right channel floor).
5. Fit the 1.5 mm closed-cell foam strip on the speaker chamber walls (seals against the back
   plate) and a foam pad at each mic port in the bottom wall. Then 4 × M2 × 8 self-tapping screws
   go through the countersunk back plate into the corner bosses. The posts on the back plate
   clamp the stack. Put 0.5 mm rubber on each post.

## Requirements (SQU-8)

- **Display window:** 66.9 × 29.1 mm active area, with a 1 mm chamfer. The offset from the glass
  centre is **TBD** (`window.dx/dy`).
- **Speaker:** Ø31.5 cutout in a 2 mm pad behind the front wall (4 mm of plastic for the screws),
  M2 pattern 24.75 mm square, Ø1.5 grille holes over the Ø27 cone. Sealed chamber of 24.6 cc
  (lower bound). The partition and the foam sit between it and the mics.
- **Mic ports:** bottom wall at x = 36.25 (MK1) and 5.46 (MK2), z = −5.0. The boot gives a sealed
  path from the port hole, through the gap behind the display and under the LED channel floor.
- **SHT40 vent:** 5 slots in the bottom wall under U6, behind the board. The top wall has 5
  more slots above the LDO, so warm air leaves at the top and does not pass U6.
- **Openings:** USB-C in the right wall (13 × 8 for the plug overmould). The LED cable stays
  inside the case: the old external J4 slot is gone. The e-paper cable loops round the left board
  edge, below the channel floor.
- **Antenna:** only the 2 mm front and back skins are within the keepout. No metal and no
  internal walls (checked by the script). The top LED run is left out.
- **LED diffuser:** PETG, a 2 mm plug in the slot plus a 0.8 mm cap.

## Rev A notes (still valid for the board)

- **Mic (PCB):** bottom port. The hole is under the mic, on the side that faces the display.
- **Isolation:** there is no echo cancellation, so speaker sound in the mic can trigger the wake word.
- **Cable exits on the board** (seen from the parts side, USB-C on the left): J1 USB-C at the left
  edge, J4 side-entry facing the bottom edge, J3 display cable out the right edge, J2 vertical at
  bottom-right. The antenna overhangs the top edge by 6.05 mm.
