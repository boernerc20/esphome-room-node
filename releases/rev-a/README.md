# Rev A — archived

SPH0645 mic + MAX98357A amp, 4 layers, 89.5 × 38 mm behind the 2.9" e-paper. It was placed,
routed and passed DRC. It is the base for v1 ([`docs/requirements.md`](../../docs/requirements.md)).

- KiCad source: `git checkout rev-a-sph0645 -- kicad/`
- `docs/`: schematic, pinout, layout and assembly notes as written for Rev A
- `tools/`: the Rev A generator and patch scripts. They expect the old `kicad/room-node/` paths, so run them from the tag.
- `bom/`, `fab/`, `pcb/`, `schematic/`: the outputs at the time

Enclosure notes in [`mech/enclosure-notes.md`](../../mech/enclosure-notes.md).
