# Neural Node

Low-cost ESP32-S3 voice and room-sensor node for Home Assistant (ESPHome). SPH0645 I2S mic,
MAX98357A speaker amp, AHT20, 2.9" e-paper, WS2812B ring. The node captures and plays audio. STT, LLM and TTS run on the separate Neural Core.

## Layout

| Path | What |
|---|---|
| `docs/requirements.md` | What the current rev must do, open decisions. Start here. |
| `docs/decisions/` | One file per settled decision (why, alternatives, date). |
| `docs/datasheets/` | PDFs, git-ignored. `README.md` lists where each one came from. |
| `mech/interface.yaml` | **Single source** for outline, holes, edge parts, keepouts, heights. |
| `mech/parts/` | Vendor STEP files for parts we design around (display, speaker). `README.md` has their measured numbers. |
| `mech/freecad/` | Enclosure and stack assemblies (FreeCAD via MCP). `stack-v1.FCStd` = display + board + standoffs. |
| `hw/<board>/` | KiCad project. `hw/lib/` = project symbols, footprints, 3D models. |
| `fw/` | ESPHome config, `secrets.yaml` (ignored), wake-word models. |
| `core/bridge/` | Neural Core prototype on jarvis-node: HA conversation agent → headless Claude Code (SQU-16). Homelab only. |
| `bringup/` | Per-rev bring-up plan, results, scope captures. |
| `releases/<rev>/` | What went to the fab: gerbers zip, BOM, CPL, STEP, PDF, reports. Frozen. |
| `tools/` | `kicad_export.sh` (ERC/DRC/fab), `interface_to_kicad.py` (board vs mech), `sch_nets.py` (net dump, diff before/after edits), `sch_edit.py` (scripted schematic edits), `pcb_silk.py`, `neural_runlog.py`, `voice_score.py` (SQU-12 scoring), `stt_ab.py` (SQU-14 STT/end-of-speech replay on jarvis-node), `stt_pi.py` + `tts_pi.py` (SQU-19 STT/TTS on the HA box), `stt_hot.py` (SQU-18 name boosting / beam search test), `stt_qwen.py` (SQU-21 Qwen3-ASR bench on jarvis-node), `stt_pi_app/` (SQU-21 temporary HA app that times STT models on the Pi), `voice_replay.py` (saved phrases through live Jarvis; switches real devices). One-shot change scripts: `v1_schematic.py`. |

## Gates (one Linear issue + one PR each)

Linear: team **SQU** (Squarewave), project **Neural Node v1** (P-SQU-1). Update the issue when a gate opens or closes. **Session start:** `git pull` on main, then list open SQU issues labelled `claude`; that label is Chris assigning work to Claude (Claude acts through Chris's account, so it can't be a member). Comment on the issue when the session ends. The new workspace numbers issues from SQU-1 again, so SQU-17…47 in the git history belong to the old one.

1. **Requirements**: `docs/requirements.md` with no open DECIDE items for this rev.
2. **Schematic**: Claude draws it. `tools/kicad_export.sh check hw/neural-node <rev>` gives 0 ERC errors. Every IC checked against its datasheet. Chris reviews the PDF.
3. **Placement + fit**: `python3 tools/interface_to_kicad.py apply`, place the parts, `check` passes. STEP into FreeCAD, no collisions with the enclosure.
4. **Route**: Freerouting first pass, Chris hand-routes USB, I2S, RF-adjacent and power. 0 DRC errors, schematic parity.
5. **Fab package**: `tools/kicad_export.sh fab hw/neural-node <rev>`, commit `releases/<rev>/`, tag `<board>-<rev>`.
6. **Bring-up**: follow `bringup/<rev>.md` step by step and record measured against expected values.
7. **Lessons**: every bring-up finding becomes a line in the next rev's requirements.

## Who does what

- **Chris:** decisions, measurements of parts with no drawing, layout review, sensitive routing, ordering, soldering, probing, pressing STOP on the scope.
- **Claude:** parts, datasheets, schematic, footprints, placement scripts, checks, fab package, firmware, bring-up plans, scope readout.

## Rules

- Mechanical numbers change in `mech/interface.yaml` first, never only in KiCad or FreeCAD.
- Hand-assembly revs: 0603 minimum, no BGA or fine-pitch QFN.
- Every symbol that gets populated carries `MPN` and `DigiKey` fields (cut-tape part number). All parts are ordered from DigiKey; `tools/buy_list.py` and the fab BOM read these. The old `LCSC` fields are kept as a second source only.
- Scope (Rigol): read-only, single/wave/measure only. Chris presses STOP. Never re-arm.
- Do not rename `name: room-node` in `fw/neural-node.yaml`: it would change the HA entity IDs.
- Rev A (routed) is at tag `rev-a-sph0645`. Its docs and outputs are in `releases/rev-a/`. v1 = Rev A + the changes in `docs/requirements.md`.
- Cost matters: this is meant to be sold. Price every part change, and do not add $50+ modules.
