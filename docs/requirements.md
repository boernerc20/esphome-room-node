# Neural Node v1 — requirements

**Status 2026-12-07: schematic and board updated.** `tools/v1_schematic.py`, then `tools/pcb_sync.py` and `tools/v1_pcb.py place/route/fix`. DRC: 0 errors, schematic parity clean; 32 silkscreen/library warnings left for Chris's review. Next: Chris reviews in KiCad, then fab. Items marked **DECIDE** are Chris's call. Items marked **TBD**
wait on a measurement or a part in hand.

## Goal

A low-cost room node for Home Assistant: wake word, voice, temperature and humidity, e-paper
status and an LED ring. Speech-to-text, the LLM and text-to-speech run on the separate Neural
Core, not on the node. The BOM has to support selling it at a profit, so no $50+ modules
([0003](decisions/0003-keep-sph0645.md)).

v1 is **hand-soldered, single boards**. Its job is to find problems.

## Base: Rev A, plus changes

Rev A ([`releases/rev-a/`](../releases/rev-a/), tag `rev-a-sph0645`) is fully drawn, placed,
routed and DRC-clean. v1 = Rev A + the changes below. That is days of work, not weeks.

| Block | Part | Change from Rev A |
|---|---|---|
| MCU | ESP32-S3-WROOM-1-N16R8 | — |
| Power in | USB-C 5 V, CC sense on GPIO1, USBLC6 ESD | — |
| 3V3 | TI TLV1117LV33DCYR LDO | **AP7361C-33ER-13 → TLV1117LV33** (DigiKey 0 stock), same 1117 pinout ([0005](decisions/0005-digikey-sourcing.md)) |
| Mic | TDK ICS-43434 (MK1, left channel) | **SPH0645LM4H-B obsolete → ICS-43434**, same footprint and pinout ([0004](decisions/0004-ics43434.md)) |
| Mic 2 | ICS-43434 footprint (MK2, right channel, same I2S bus), own port hole + gasket seat | **New, fitting optional** ([0003](decisions/0003-keep-sph0645.md)). Spacing from MK1 TBD (layout) |
| Speaker | MAX98357A + Dayton CE32A-8 | — |
| Room sensor | Sensirion SHT40-AD1B-R2 (I2C 0x44) | **AHT20 → SHT40** (DigiKey has no bare AHT20); U6 re-routed ([0005](decisions/0005-digikey-sourcing.md)) |
| Display | Waveshare 2.9" e-paper (SPI) | — |
| Status ring | 27× WS2812B on VBUS | **New: 74AHCT1G125 level shifter** on DIN ([0002](decisions/0002-led-ring-power.md)). Bulk 1000 µF THT → 2 × 220 µF SMD Panasonic EEE-FT1A221AP, 6.1 mm tall (D5, 0005) |
| Speaker bulk | C20 | 470 µF THT → 220 µF SMD Panasonic EEE-FT1A221AP, 6.1 mm tall (D5, 0005) |
| Debug | TP1–TP8 (EN, IO0, UART, rails, GND, CC) | **New: mic test-pad group** I2S_MIC_BCLK / WS / DATA + GND near MK1 |

## Decisions (Chris)

- ~~D1~~ **Settled 2026-12-07:** the Rev A project is the single working copy in `hw/neural-node/`. Chris's Nov 4 practice redraw is kept outside the repo in `~/projects/kicad-practice/`.
- ~~D2~~ **Settled 2026-12-07:** add the MK2 footprint.
- ~~D3~~ **Settled 2026-12-07:** keep the Waveshare 2.9" e-paper V2. The board is designed around its STEP (`mech/parts/`). Hole pattern confirmed, 8 mm M2 standoffs.
- ~~D4~~ **Settled 2026-12-09:** enclosure is a **flush wall slab**, speaker front-firing beside the display (J2 side), WS2812B strip in a U-channel round the display, with no top run because of the antenna ([0008](decisions/0008-enclosure-wall-mount.md), SQU-8). 161.6 × 63.5 × 24.1 mm. A speaker-below draft (122 × 103 mm) is kept as `enclosure.layout: below`. TBD: window offset, strip width and pitch. J2 is side entry, so the plug fits the case (0008).
- ~~D7~~ **Settled 2026-12-09:** all parts from DigiKey ([0005](decisions/0005-digikey-sourcing.md)). Every populated symbol has `MPN` and `DigiKey` fields; `tools/buy_list.py` writes `build/buy/digikey.csv`. Firmware is not checked on a breadboard first; the ICS-43434 and SHT40 are first tested at bring-up.
- ~~D6~~ **Settled 2026-12-09:** mic = TDK ICS-43434 for MK1/MK2 ([0004](decisions/0004-ics43434.md), SQU-6). PCB needs *Update from Schematic* (footprint swap, pads identical).
- ~~D5~~ **Settled 2026-12-07: low-profile bulk caps** for a thinner node. C30 (1000 µF, 10 × 16 THT) becomes C30 + C32, 2 × 220 µF 10 V SMD 6.3 × 5.4 mm (KNSCHA RVT220UF10V67RV0037, LCSC C2833309). C20 (470 µF, 8 × 11.5 THT) becomes 1 × the same part.
  **2026-12-09:** the KNSCHA part is LCSC-only, now Panasonic EEE-FT1A221AP (DigiKey P15084CT-ND): 6.3 × 5.8 case D, 6.1 mm seated, 195 mA ripple at 120 Hz (vs 70 mA), on the same land pattern ([0005](decisions/0005-digikey-sourcing.md)).
  Risk: the ripple rating is only 70 mA at 120 Hz per cap. Bring-up steps 10 and 12 check +5 V ripple and can temperature. If either fails, the fallback is a 6.3 × 7.7 mm can (2.3 mm taller).
- ~~D8~~ **Settled 2026-12-25 (SQU-11 review), v1 board unchanged:**
  - C12 stays about 7 mm from MK2's VDD pin, because MK2 is not fitted. Look at it again if MK2 gets used.
  - The confirm button for the voice tools (SQU-17) is a case button wired from TP2 (IO0) to a GND test pad. Don't hold it during power-up or reset: IO0 low then starts the bootloader.
  - About 660 µF directly on VBUS is accepted for the 5 test boards only.

## Before selling / next rev

- Limit USB inrush: USB allows 10 µF on VBUS without it, v1 has about 660 µF.
- Put the confirm button on the board, reachable through the case.

## Software track (now, no hardware needed)

- Log every Assist run with `tools/neural_runlog.py` and get a baseline mishear and false-wake rate.
- Tune against that baseline: wake-word cutoff, mic gain, STT model on the Neural Core.
- Neural Core agent (SQU-16, homelab): HA local intents first, everything else falls through to headless Claude Code on jarvis-node ([`core/bridge/`](../core/bridge/)).
  **Product note:** the jarvis-node bridge uses Chris's own claude.ai subscription. A sold node uses the Neural Core HA add-on with the customer's own API key (SQU-20, [0006](decisions/0006-neural-core-ha-addon.md)); HA's local intents work with no account.
- Measure the speaker-to-mic leak while audio is playing. That sets how hard the enclosure isolation and the mic-2 option need to work.

## Constraints

- Hand assembly: 0603 minimum, no BGA or fine-pitch QFN, no stencil.
- 4-layer JLCPCB, solid GND on In1.
- No metal or copper in front of the WROOM antenna.
- The mic port needs a sealed path to the enclosure face, away from the speaker, with foam between them.
- Mechanical numbers live only in [`mech/interface.yaml`](../mech/interface.yaml).
