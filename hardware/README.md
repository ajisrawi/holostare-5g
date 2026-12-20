# HoloStare-FR1 — 5G n78 holographic surface (hardware)

A 1-bit reconfigurable reflectarray for 5G FR1 band n78 (3.3–3.8 GHz). A single feed antenna lights the
8×8 surface. Each cell flips its reflection phase by about 180° with a PIN diode. The host computes a
near-field hologram that focuses energy on a 3-D point (x, y, depth) and reloads it every frame, so the
focus follows the user in time. That is the "4-D staring" mode.

```
 host PC ──USB── Pi Pico (firmware/main.py) ──J1── 8× 74HC595 ── 64× SMP1345 PIN diodes ── 8×8 cells
                                                                  ▲
                       optimised n78 feed patch (SMA) ─── illuminates ─┘   (feed 280 mm out, 150 mm low)
```

## Files

| Path | What it is |
|---|---|
| `build_board.mjs` | Generates the whole board with **openpcb**: placement, nets, zones, layer classes, autoroute through OpenRoute, SES import |
| `HoloStare-FR1.openboard.json` | openpcb project (open it in openpcb) |
| `HoloStare-FR1.svg` | Board render |
| `fab/HoloStare-FR1-fab.zip` | Gerbers and drill files (JLCPCB-ready) |
| `fab/HoloStare-FR1-BOM.csv`, `-CPL.csv` | BOM and pick-and-place file for assembly |
| `fab/HoloStare-FR1.step` | 3-D STEP of the assembled board |
| `../rf/` | FDTD solver, feed and cell optimisation, plots (`rf/results/*.png`) |
| `../blender/` | Blender model of the cells, feed and enclosure; renders; printable STLs |
| `../firmware/main.py` | MicroPython for a Raspberry Pi Pico |
| `../control/holo_control.py` | Hologram computation and loading (single focus, multi-focus, tracking) |

Rebuild the board: `node build_board.mjs`. It needs an openpcb checkout (set `OPENPCB_HOME`, default `../../openpcb`) and KiCad 10 footprints (set `KICAD_FOOTPRINTS` if not in the default Windows location).

## Board

- **Size and layers:** 364 × 336 mm, 4 layers, about 3.6 mm thick. It is a hybrid stackup, so order it from a fab
  that builds hybrid F4B/Rogers + FR-4 boards (PCBWay, Wellcam and others; JLC standard stackups won't work):
  - F.Cu to In2: 3.0 mm low-loss core (F4B-2.65, εr 2.65, tan δ 0.002; RO4003C-class works after re-tuning).
  - In2 to B.Cu: about 0.5 mm FR-4.
  - F.Cu: the RF cells.
  - In1: control routing, kept out from under the array.
  - In2: the solid ground, which is the reflectarray ground plane.
  - B.Cu: drivers and bias.
- **Cell, 40 mm pitch (≈ 0.47 λ at 3.5 GHz):**
  - A 24 × 36 mm patch sits next to a grounded 3 × 36 mm stub with a 1 mm gap.
  - An SMP1345-079LF PIN diode bridges the gap.
  - Bias reaches the patch centre (the RF null) through a 1 kΩ resistor from a 74HC595 output.
  - Diode ON: 74HC595 output high → about 2.3 mA through the 1 kΩ resistor.
  - Diode OFF: output low → 0 V across the diode.
- **Routing status:** 100 % routed, 0 conflicts. DRC: 0 clearance errors, 9 keepout-edge touches (In1 wires that end on vias exactly at the x = 35 mm keepout edge, 5 mm from any RF copper). Pour check: 0 opens.

### Power and connector J1 (2×5, 2.54 mm)

| Pin | Signal | Pin | Signal |
|---|---|---|---|
| 1 | +5 V (from Pico VBUS) | 2 | GND |
| 3 | SER ← GP2 | 4 | GND |
| 5 | SRCLK ← GP3 | 6 | GND |
| 7 | RCLK ← GP4 | 8 | GND |
| 9 | OE_N ← GP5 | 10 | GND |

The on-board MCP1700 regulator gives 3.3 V. The whole board draws under 200 mA with every diode ON.

## Feed antenna (FDTD-optimised for n78)

Capacitively fed air patch:

- **Patch:** 33 × 44 mm, 0.5 mm copper or brass, 8 mm above a 1 mm aluminium ground.
- **Probe:** SMA centre pin, 10 mm off-centre along the 33 mm length. It ends in a 4 × 4 mm top-hat pad 1 mm below the patch.
- **Result:** |S11| ≤ −12.0 dB across all of 3.3–3.8 GHz, best −25 dB at 3.59 GHz. See `rf/results/feed_s11.png`.
- **Search:** 18 full-wave designs. A direct probe could not reach −4 dB. The top-hat capacitive feed cancels the probe inductance.
- **Placement:** on the feed arm, 280 mm in front of the panel and 150 mm below its centre, aimed at the panel centre. The patch E-field (along the 33 mm side) is parallel to the cell length (x).

## Unit cell

The cell was tuned with infinite-array FDTD (`rf/opt_cell.py`, 13 designs, 3 stackups). Plot: `rf/results/cell_reflection.png`.

| Stackup | Result |
|---|---|
| 1.27 mm FR-4 (the first board) | Fails. The resonance is under-coupled, so the phase swings only about 90° and loss reaches −26 dB. |
| 1.27 mm low-loss | Loss drops to −4 dB, but the 1-bit band is only about 100 MHz wide. |
| **3.0 mm F4B (chosen)** | **168° ON/OFF difference at 3.5 GHz.** Within ±40° of 180° from 3.45 to 3.59 GHz. Reflection ≥ −2.3 dB everywhere in n78. |

`control/holo_control.py` reads the simulated complex ON/OFF states from `best_cell.json`, so holograms stay
correct across the band. Outside 3.45–3.59 GHz focusing still works, but the gain is lower.

## Enclosure (`blender/stl`)

All printed parts are PETG or ASA. The radome is 2 mm polycarbonate or PETG, 12 mm in front of the copper.

| Part | Notes |
|---|---|
| Back shell | M3 bosses at the 4 board holes; vents; cable slot for J1 |
| Front bezel | — |
| Radome | — |
| Feed arm | 20 mm tube |
| Feed radome | — |

Keep metal out of the space in front of the panel. A plastic radome 2 mm thick adds only about 0.3 dB of loss at 3.5 GHz.

## Bring-up

1. Flash MicroPython on the Pico and copy `firmware/main.py` to it. Wire it per the J1 table.
2. Send `T`: each cell turns on in turn. Check each with a multimeter (the anode sits near 0.75 V when ON).
3. Mount the feed. Drive it from a signal generator at ≤ 0 dBm, or from an n78 small cell or SDR at its normal power.
4. Run `python control/holo_control.py --target 0 0 1.5 --port COMx` and sweep a probe antenna or phone across the focus.
   - `--target` can be repeated for several foci.
   - `--track file.csv` makes the focus follow a path over time.

## Honest limits

- **Narrow 1-bit band.** A single-diode 1-bit cell covers about 140 MHz of n78 with a good contrast. Covering all 500 MHz needs a two-resonance (two-diode) cell or a thicker air-backed cell; `rf/opt_cell.py` is set up for that next iteration.
- **Small aperture.** It is 0.32 m, so the near-field focusing region (2D²/λ) reaches about 2.4 m at 3.5 GHz. Tile 2×2 or 3×3 boards for a deeper focus. The control scheme scales: the shift-register chain simply gets longer.
- **1-bit quantisation** costs about 3.9 dB compared with an ideal phase-only focus. It also creates a quantisation lobe.
- **Results are simulated, not measured.** They come from my own numpy FDTD (validated on a quarter-wave monopole). Confirm on a VNA before relying on them.
- **Regulatory.** Transmitting in n78 needs a licence or a test licence in most countries. A passive reflecting surface fed by a lab generator into a shielded room or at very low power is the safe way to test.
