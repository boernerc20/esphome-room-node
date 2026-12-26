# Neural Node

A low-cost ESP32-S3 voice and room-sensor node for [Home Assistant](https://www.home-assistant.io/),
built on [ESPHome](https://esphome.io/). Wake word on the device; speech and LLM on a separate
Neural Core. Temperature and humidity, e-ink display, LED status ring.

**Status:** breadboard works end to end. v1 board = Rev A (routed, archived in
[`releases/rev-a/`](releases/rev-a/)) plus the changes in [`docs/requirements.md`](docs/requirements.md).

## Repo

| Path | What |
|---|---|
| [`docs/requirements.md`](docs/requirements.md) | What v1 must do, open decisions |
| [`docs/decisions/`](docs/decisions/) | Why things are the way they are |
| [`mech/interface.yaml`](mech/interface.yaml) | Board outline, holes, edge parts: shared by KiCad and FreeCAD |
| `hw/neural-node/` | KiCad project (`hw/lib/` = project libraries) |
| [`fw/neural-node.yaml`](fw/neural-node.yaml) | ESPHome firmware |
| [`bringup/`](bringup/) | Bring-up plans and scope captures |
| `releases/` | Fab packages, one folder per rev |
| `tools/` | Export, interface check, run logger |

Workflow and gates: [`CLAUDE.md`](CLAUDE.md).

## Flash

1. Copy `fw/secrets.yaml.example` to `fw/secrets.yaml` and fill it in. Git ignores it.
2. `esphome run fw/neural-node.yaml`: USB the first time, then OTA (192.168.1.50). That builds the prototype (AHT20); for a v1 board add `-s th_sensor sht40`.
3. Home Assistant finds the node. Assign an Assist pipeline under **Settings → Voice assistants**.

## Check the hardware

```sh
tools/kicad_export.sh check hw/neural-node v1     # ERC, DRC, schematic PDF -> build/v1/
python3 tools/interface_to_kicad.py check         # board vs mech/interface.yaml
```

Built by [Chris Boerner](https://boernerc20.me).
