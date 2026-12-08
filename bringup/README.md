# Bring-up

One plan per rev: `bringup/<rev>.md`. Claude writes it before the boards arrive; Chris fills in
the Measured column at the bench. Scope captures go in `captures/<rev>-<step>-<what>.png`
(or `.csv`) and are linked from the row.

Rules
- Power up in stages. Nothing past a step that fails.
- Current-limited bench supply first (5.0 V, 100 mA limit, then raise), then USB.
- Scope is read-only for Claude: Chris arms single shot, presses STOP, Claude reads the waveform and measurements.
- Each finding gets a line under **Findings**, and that line becomes a requirement for the next rev.
