# ESP32 Minimal Board

A two-layer, 35.6 × 48.3 mm ESP32-WROOM-32E board with only the support circuitry Espressif's documentation asks for:

- **Power:** USB-C (5.1 kΩ CC pull-downs, sink) → AMS1117-3.3 LDO, 10 µF in / 22 µF out, power LED
- **Module:** 22 µF + 100 nF at the 3V3 pin, antenna overhanging the top edge with no copper under it
- **Reset / boot:** 10 kΩ + 1 µF RC on EN with an EN button; 10 kΩ pull-up and BOOT button on IO0
- **Programming:** CH340C USB-UART at 3.3 V with the two-transistor DTR/RTS auto-program circuit (esptool compatible)
- **Strapping:** IO12 left floating (internal pull-down → 3.3 V flash), IO2/IO5/IO15 at defaults, IO12/IO15 not brought out
- **I/O:** two 1×14 2.54 mm headers (5V, 3V3, GND, EN, 23 GPIOs incl. TX/RX)

**Project page: <https://corellialab.github.io/esp32_test/>** (built from `site/index.html` plus `outputs/` by `.github/workflows/pages.yml` on every push to main).

## Repo map

| Path | What |
| --- | --- |
| `tools/design.py` | Single source of truth: parts, values, MPNs, footprints, nets, schematic and PCB placement |
| `tools/gen_sch.py` | Writes the KiCad 9 schematic, project-local symbols and project settings |
| `tools/gen_pcb.py` | Builds the PCB from the netlist (`place`), adds GND vias/pours (`finish`), fab dimensions (`annotate`) |
| `tools/router.py` | Small two-layer A* grid router used for the tracks (power first, signals, then ground) |
| `tools/build.sh` | Schematic → ERC → placement → routing (best of several passes) → pours → DRC |
| `tools/gen_outputs.sh`, `tools/fabdocs.py` | Images, 3D renders, gerbers, drill, BOM, CPL, IPC-D-356, STEP and the fab PDFs |
| `hardware/` | KiCad 9 project (`esp32_min.kicad_pro/.kicad_sch/.kicad_pcb`), ERC/DRC reports |
| `outputs/images/` | Schematic, layout and 3D render PNGs |
| `outputs/fab/` | Fab package: fabrication drawing, assembly drawing, stackup, BOM, gerber summary, schematic PDFs, gerber zip, CSVs |
| `site/index.html` | Project page source (live at <https://corellialab.github.io/esp32_test/>) |

## Rebuild

The scripts run KiCad 9 from the `kicad/kicad:9.0` Docker image (see `/home/user/kd`-style wrapper in `tools/build.sh`), with the official KiCad 3D models in `KICAD9_3DMODEL_DIR`.

```bash
tools/build.sh         # ERC must report 0; DRC must report 0 violations / 0 unconnected
tools/gen_outputs.sh   # regenerates outputs/
```

## Status

Checked in KiCad 9.0 (ERC, DRC with schematic parity). Not yet fabricated: treat it as a checked starting point.

## Credits

Von Simmons (direction, scope) · Claude Opus 5.5, Anthropic (AI collaborator: implementation of schematic, layout, router, fab outputs and page).
Code MIT; drawings, renders and page CC BY 4.0. 3D models from the KiCad library.
