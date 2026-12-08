# 0002 — LED ring on raw VBUS + level shifter (measured 2026-11)

**Setup.** Breadboard: ESP32-S3 DevKitC, 27× WS2812B ring, DIN on GPIO21 through 470 Ω, ring
5 V taken from the dev board's 5 V pin. Rigol scope.

| Condition | 5 V pin | Ring VDD |
|---|---|---|
| Idle | 4.62 V | — |
| 100 % white, laptop USB | 3.61 V | 3.26 V (below the 3.5 V minimum) |
| `color_correct: 50 %`, wall charger | 4.2 V | 4.0 V (in spec) |

DIN high = 3.29 V (ESP32), DOUT ≈ 3.5 V. Ground drop only about 40 mV.
The sag comes from the dev board's input diode plus source and cable drop.

**Decision.**
- Feed the ring from VBUS directly, with no series diode.
- Add a 74AHCT1G125 level shifter on DIN. At 5 V VDD the WS2812B needs ≥ 3.5 V high, and the ESP32 gives 3.29 V.
- Put 220 µF bulk at the ring connector.
- Keep the 50 % firmware cap (`color_correct`, already in `fw/neural-node.yaml`).

This supersedes the Rev A schematic note "no level shifter".
