# Project library

- `symbols/room-node-lib.kicad_sym` (nickname `room-node-lib`): symbols not in the KiCad stock libraries
- `room-node.pretty/` (nickname `room-node`): footprints, one `.kicad_mod` per part
- `3d/`: STEP models, referenced as `${KIPRJMOD}/../lib/3d/<file>.step`

Source order: manufacturer drawing → `easyeda2kicad --full --lcsc_id=Cxxxx` (writes all three) →
SnapEDA/Ultra Librarian → calipers. Note the source in the footprint's description field.
Check every footprint against the datasheet land pattern before it goes on a board.
