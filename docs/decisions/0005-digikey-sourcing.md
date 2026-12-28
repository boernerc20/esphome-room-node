# 0005 — All parts from DigiKey (2026-12-09)

**Decision (Chris).** v1 parts are ordered in one DigiKey order. The DigiKey MCP makes lookups
and the BOM upload easy, and one order means one shipment.

Every populated symbol now carries `MPN` and `DigiKey` (cut-tape part number) fields, written by
`tools/digikey_fields.py`. `tools/buy_list.py` writes `build/buy/digikey.csv` for DigiKey's BOM
Manager. The fab BOM (`tools/kicad_export.sh fab`) lists MPN and DigiKey. The old `LCSC` fields
stay as a second source and are blank where they would point to a different part.

**Parts changed** (stock and prices from the DigiKey API, 2026-12-09):

| Ref | Was | Now | Why | Board change |
|---|---|---|---|---|
| U6 | Aosong AHT20 | **Sensirion SHT40-AD1B-R2**, 1649-SHT40-AD1B-R2CT-ND, $1.64 @10, 41.7k | DigiKey has no bare AHT20 (breakouts only). The SHT40 is ±1.8 % RH, and ESPHome supports it as `sht4x` | New symbol and footprint (DFN-4, 1.5 × 1.5 mm, 0.8 mm pitch, centre pad not soldered). U6 rotated to 270°, four stubs re-routed (`tools/u6_sht40_route.py`). I2C address 0x38 → 0x44 |
| U2 | Diodes AP7361C-33ER-13 | **TI TLV1117LV33DCYR**, 296-28778-1-ND, $0.26 @10, 167k | 0 stock on every package type | None. Same 1117 pinout (1 GND, 2/tab OUT, 3 IN) on the same footprint. Vin max is 5.5 V, which covers USB 5 V |
| C20, C30, C32 | KNSCHA RVT220UF10V67RV0037 | **Panasonic EEE-FT1A221AP**, P15084CT-ND, $0.50 @10, 1.9k | LCSC-only part | Same CP_Elec_6.3x5.4 land pattern. The can is **6.1 mm tall** (was 5.4), within the 7.0 mm top limit. Ripple is 195 mA at 120 Hz vs 70 mA, which clears most of the D5 risk |
| J4 | JST S3B-XH-A(LF)(SN) | **JST S3B-XH-A-1(LF)(SN)**, 455-S3B-XH-A-1-ND, $0.15 @10, 4.8k | 0 stock, 16-week lead time | None. Same XH header (6.1 mm insulation, 3.4 mm post) |
| C1, C22 | Samsung CL21A106KOQNNNE | CL21A106KOQNNNG, 1276-CL21A106KOQNNNGCT-ND | Old suffix discontinued | None |
| R6–R8, R20 | 100k (Uniroyal/Yageo) | Panasonic ERJ-3EKF1003V, P100KHCT-ND | Yageo 100k at 0 stock | None |
| R9–R11, R13 | 33 Ω Uniroyal | Panasonic ERJ-3EKF33R0V, P33.0HCT-ND | Uniroyal isn't sold at DigiKey | None |
| D1 | KT-0805G (LCSC brand) | Lite-On LTST-C171GKT, 160-1423-1-ND | LCSC-only | None (0805) |
| others | Uniroyal passives | Yageo RC0603FR-07 / Samsung CL10 of the same value | Uniroyal isn't sold at DigiKey | None |

The rest are the same MPNs as before (ESP32-S3-WROOM-1-N16R8, MAX98357AETE+T, USBLC6-2SC6,
74AHCT1G125GW, USB4085-GF-A, JST PH connectors, TL3342F160QG, ICS-43434 from
[0004](0004-ics43434.md)). All were Active and in stock on 2026-12-09.

**Update 2026-12-28 (Chris approved the swap).** Five lines went to 0 stock, same values and footprints:

| Ref | Was | Now |
|---|---|---|
| C1, C22 (10 µF 0805) | Samsung CL21A106KOQNNNG | Murata GRM21BR61E106KA73L, 25 V X5R, 490-5523-1-ND |
| C2, C5, C7, C9, C10, C12, C21, C31, C40, C50 (0.1 µF 0603) | Samsung CL10B104KB8NNNC | Yageo CC0603KRX7R9BB104, 50 V X7R, 311-1344-1-ND |
| C3, C8 (1 µF 0603) | Samsung CL10A105KB8NNNC | Murata GRT188R61H105KE13D, 50 V X5R, 490-12330-1-ND |
| C4, C6 (22 µF 0805) | Samsung CL21A226MPQNNNE | Murata GRM219R61C226ME15L, 16 V X5R, 490-9952-1-ND |
| R12 (1 kΩ 0603) | Yageo RC0603FR-071KL | Panasonic ERJ-3EKF1001V, P1.00KHCT-ND |

**Cost.** For 5 boards the DigiKey order is 25 lines. The ICs and connectors cost about the same
as at LCSC. Passives cost a few cents more per line, plus the minimums. The SHT40 is about $1
more than the AHT20.

**Firmware.** `fw/neural-node.yaml` uses `platform: sht4x`, keeping the entity names and ids
(`room_temperature`, `room_humidity`). The breadboard still has an AHT20 breakout, so firmware
built from main no longer reads its sensor. That's accepted: per Chris, the firmware is first
checked on the v1 boards. Bring-up step 4 checks the SHT40 at 0x44.

**Review (Chris, final review ticket).** U6 re-route and rotation; the C20/C30/C32 height in the
enclosure fit; the MK2 BCLK nudge from [0004](0004-ics43434.md).
