# Enclosure notes (3D print)

v1 = wall slab, [decision 0008](../docs/decisions/0008-enclosure-wall-mount.md). Model:
`mech/freecad/enclosure-v1.FCStd` / `.step`, built by `freecadcmd tools/mech_enclosure.py` from
`mech/interface.yaml` (`enclosure:`). The script prints collisions with the stack, the
speaker, the antenna keepout, the mated J2 plug and the J2 speaker lead. **Today it reports none**,
in both layouts. Print files are in `mech/print/v1/`, already in print orientation.

**J2 (speaker), side entry** (S2B-PH-SM4-TB, JST PH datasheet). The plug goes in from the board's
bottom edge and reaches 1.4 mm past it, 3.4 mm with the wire bend (2.0 mm, assumed). From the
script, both layouts: 10.9 mm more to the next wall below, 7.0 mm to the LED channel floor, 1.9 mm
to the back plate. The board STEP and the renders have no J2 model.

**Orientation.** Seen from the **front**, the board is mirrored: USB-C, MK1 and the antenna side
of the WROOM are on the **right**, and J2, J3 and the speaker are on the **left**. The left/right
in `fixed_parts` and in the rev A notes below are seen from the parts side.

## Draft layout: speaker below (`enclosure.layout: below`)

`ENCL_LAYOUT=below freecadcmd tools/mech_enclosure.py` writes `enclosure-v1-below.*` and
`mech/print/v1-below/`. 122.0 × 103.1 × 24.1 mm. The description below is the default slab; this
draft differs as follows:

- Speaker chamber 44 × 38 mm inside, lower left seen from the front, under the bottom LED run.
- Mic ducts run down behind the display, pass under the LED channel floor and turn out to the
  **front** face. The boots are L-shaped; put a second foam ring between each boot and the front wall.
- J2 wire goes down through the chamber's top wall (14 mm from the plug).
- Back plate has 5 screws. Both keyholes are outside the speaker chamber (pitch 105.7 mm).
- SHT40 inlet slots in the bottom wall are about 60 mm below U6 (slab: about 19 mm).

| | slab (default) | below (draft) |
|---|---|---|
| Outer w × h | 161.6 × 63.5 mm | 122.0 × 103.1 mm |
| Depth | 24.1 + 0.8 mm cap | 24.1 + 0.8 mm cap |
| Chamber, net of the speaker model | 24.6 cc | 24.4 cc |
| Collisions | none | none |
| J2 lead, plug to chamber | 33 mm | 14 mm |
| Mic duct MK1 / MK2 | 21 / 22 mm | 35 / 35 mm |
| Speaker centre to mic outlet | 120 / 91 mm | 75 / 45 mm |
| Print time (slicer estimate) | 2 h 28 min | 2 h 41 min |
| Filament (slicer estimate) | 73 g | 83 g |

Print estimate: Bambu Studio 2.6 command line, X2D 0.4 nozzle, 0.20 mm Standard defaults, no
supports, PLA Basic (shell, back, one mic boot) and PETG Translucent (diffuser), Textured PEI,
each part sliced alone. Not print-tested.

Risk (estimate, both layouts): the mic duct is a resonator. As a plain closed tube, c / 4L gives
about 4 kHz for the slab and 2.5 kHz for `below`, both in the voice band. Record through the
printed boot before deciding.

## Measurements needed

| What | How | `mech/interface.yaml` |
|---|---|---|
| Active area position | Show a full-black screen. Calipers from the module PCB's left and right edges (not the FPC) to the black area: dx = (L − R) / 2. From bottom and top: dy = (B − T) / 2. Seen from the front | `enclosure.window.dx`, `dy` |
| Active area size | Same screen, width and height | `enclosure.window.w`, `h` |
| LED strip width | Calipers across the strip, with any coating. Must be ≤ 12 mm | `enclosure.led_channel.strip_w` |
| LED pitch | Centre of LED 1 to centre of LED 11, divided by 10 | `enclosure.led_channel.pitch` |
| LED strip height | Calipers, back of the tape to top of the LED | `enclosure.led_channel.strip_height` |
| J2 wire bend (10.9 mm spare, so only if the lead is stiff) | Plug in a crimped PHR-2 lead, bend it sideways, measure from the back of the plug to the outside of the bend. Also the insulation diameter | `fixed_parts` J2 `envelope.wire_bend`, `envelope.wire_d` |
| USB cable overmould | Calipers, width and height of the plug moulding on the cable you will use | `enclosure.usb_opening.w`, `h` |
| Wall screws | Head and shank diameter | `enclosure.keyhole.head`, `shank` |
| Foam on hand | Thickness, uncompressed | `enclosure.speaker.seal`, `enclosure.mic_boot.foam` |

## Parts

| File | Material | Print | Notes |
|---|---|---|---|
| `shell.stl` | PLA/PETG, opaque | front face down, no supports | 12.5 mm bridge over the LED channel floor. 45° chamfer round the window |
| `back.stl` | PLA/PETG | outer face down | Keyholes for 2 wall screws (Ø4 shank, head ≤ 7.5). One cup is inside the speaker chamber and is closed |
| `diffuser-petg.stl` | **translucent PETG** | cap face down | U-shape. Plug 0.1 mm clearance in the slot. Glue it in after the strip |
| `mic-boot-mk1.stl` | PLA/PETG | as is | Ø1.6 bore. Fit `mic-boot-mk2` only when MK2 is fitted |

## Assembly

1. Speaker: 1 mm foam gasket on the baffle, 4 × M2 × 6 self-tapping screws into the pad. Feed
   the J2 wire through the Ø3 hole in the partition (`below`: the chamber's top wall), then seal it
   with hot glue. Crimp the PHR-2 after feeding it through: the plug does not fit the hole. Two
   leads of up to 1.5 mm insulation fit.
2. LED strip: drop it into the channel through the front slot, with the DIN end at the **top of
   the right run**. Stick it to the floor and feed the wire down through the floor slot. Glue in
   the diffuser.
3. Stack: display + 4 × M2 × 8 F-F standoffs + board, as in `mech/parts/README.md`. Put a foam
   ring (ID 2, OD 5, 1.5 mm closed cell) round each mic port on the board side that faces the
   display, then fit the mic boot between the display and the board, with its arm running
   towards the bottom edge.
4. Lay the stack face-down in the shell. The LED channel's inner walls locate it.
   Connect J2 (the plug pushes in from the bottom edge; run the lead below the lower clamp post)
   and J4 (LED wire, routed under the right channel floor).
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
  edge, J4 side-entry facing the bottom edge, J3 display cable out the right edge, J2 side-entry at
  bottom-right, facing the bottom edge (v1; Rev A had it vertical). The antenna overhangs the top edge by 6.05 mm.
