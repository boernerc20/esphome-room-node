# 0006 — Enclosure v1: flush wall slab, speaker beside the display, U-shaped LED strip (2026-12-09, SQU-8)

**Decision (Chris, D4).**
- **Mount: wall, flush.** The node hangs on two keyholes in the back plate. No stand.
- **Speaker: beside the display**, front-firing, on the J2 side. Seen from the front that is the
  **left** side, because the board is mirrored behind the display. It is about 115 mm from MK1.
- **LED: WS2812B strip in a channel round the display**, under a translucent PETG diffuser.

**What follows from it** (`tools/mech_enclosure.py`, numbers in `mech/interface.yaml` `enclosure:`).
- Outer size **161.6 × 63.5 × 24.1 mm** (+0.8 mm diffuser cap).
- The strip runs in a **U: left, bottom, right**. The top run is left out because the WROOM antenna
  is behind it. With 27 px at 144/m (6.94 mm) the strip is 187 mm long, and the channel holds 214 mm.
- Mic ports, the SHT40 vent and the USB cable are on the edges, not the front or back. MK1/MK2 ports
  and the U6 vent are in the **bottom** wall, and USB-C comes out of the **right** wall. The back
  is flat against the wall.
- Sealed speaker chamber of 38 × 44 mm: **24.6 cc** net of the solid speaker model (31.5 cc empty).
  The real speaker displaces less than the model, so the net figure is a lower bound.
- The stack is clamped between the front wall and four posts on the back plate. The posts press on
  the board-side screw heads through a 0.5 mm rubber pad. The hardware is unchanged: M2 × 8
  F-F standoffs and M2 × 4 screws.

**Alternatives.**
- Shelf wedge: easier, but Chris wants it on the wall.
- Speaker below the display (about 113 × 100 mm): squarer, but the speaker sits right next to the
  bottom-edge mic ports.
- Speaker behind the stack (about 38 mm deep): sound would fire into the wall.
- Full LED ring with a top run: puts strip copper 6 mm in front of the antenna.
- Heat-set inserts in front bosses for the display: M2 M-F standoffs (Würth 971080244) have a 6 mm
  male thread, which needs more plastic than the 2 mm front wall gives. DigiKey search found no
  plain M2 spacers in stock for a through-screw.

**Open (TBD, Chris measures).**
- Active-area offset from the glass centre (`window.dx/dy`, now 0/0).
- Strip width and pitch of the strip in hand (`led_channel.strip_w`, `pitch`). The 12.5 mm slot
  takes up to 12 mm strips. If the pitch is 60/m, 27 px no longer fit, so change `led_count`.
- USB-C plug overmould: the opening is 13 × 8 mm, and the plug has to reach 19 mm in from the
  outer wall to the receptacle. Bulky cables won't fit.
