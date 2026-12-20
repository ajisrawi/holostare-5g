<p align="center">
  <img src="assets/banner.svg" alt="HoloStare: a 5G antenna that focuses on a point in space, not a direction" width="100%">
</p>

<p align="center">
  <a href="https://ahmadjisrawi-holostare-5g.static.hf.space/index.html"><img alt="Live simulator" src="https://img.shields.io/badge/live%20simulator-open-22d3ee?style=for-the-badge"></a>
  <img alt="5G NR n78" src="https://img.shields.io/badge/5G%20NR-n78%20%C2%B7%203.5%20GHz-a78bfa?style=for-the-badge">
  <img alt="Status" src="https://img.shields.io/badge/status-simulated%2C%20not%20yet%20built-fbbf24?style=for-the-badge">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="Blender" src="https://img.shields.io/badge/Blender-5.2-F5792A?logo=blender&logoColor=white">
  <img alt="MicroPython" src="https://img.shields.io/badge/MicroPython-Pi%20Pico-2B2728?logo=micropython&logoColor=white">
  <img alt="PCB" src="https://img.shields.io/badge/PCB-openpcb%20%2B%20OpenRoute-0f172a">
</p>

# HoloStare-5G

A 5G antenna that **stares** instead of steering. Today's massive-MIMO arrays point **beams** at a direction. HoloStare
records the wavefront arriving from a user and plays back its phase-conjugate as a hologram. The energy converges on the
user's **3-D position** (x, y and depth). The hologram is refreshed every slot, so it follows the user in time: that's the 4th dimension.

This repo has two parts:

1. **[A 28 GHz browser simulator](https://ahmadjisrawi-holostare-5g.static.hf.space/index.html)** (`index.html`). It compares holographic focusing with conventional beam steering.
2. **HoloStare-FR1**, a buildable 3.5 GHz (5G n78) holographic surface:
   - PCB
   - optimised antennas
   - 3-D enclosure
   - firmware
   - control software

<p align="center">
  <img src="assets/concept.svg" alt="Conventional beam versus holographic focus with two users on the same ray" width="100%">
</p>

> **Two users on one ray.** A beam can only choose an angle. Users at the same angle but different distances share
> the beam and interfere: about 0 dB SINR and ~400 Mb/s each in the simulator. Holographic focusing separates them by
> depth, and both get full rate.

---

## HoloStare-FR1: the hardware

<p align="center">
  <img src="blender/renders/01_assembled.png" alt="Assembled HoloStare-FR1: surface, radome and feed antenna" width="85%">
</p>

An **8 × 8 reconfigurable reflectarray**:

- Each cell is a patch with a PIN diode that switches its reflection phase by ~180° (1 bit).
- A patch feed antenna, offset below the panel, illuminates the surface.
- A Raspberry Pi Pico loads a 64-bit hologram through a 74HC595 shift-register chain.
- A host program computes the hologram for any focal point, several points at once, or a path over time.

<table>
  <tr>
    <td width="50%"><img src="blender/renders/02_surface_cells.png" alt="Close-up of the surface cells"></td>
    <td width="50%"><img src="blender/renders/03_feed_antenna.png" alt="Capacitively fed patch antenna"></td>
  </tr>
  <tr>
    <td align="center"><b>Surface cells.</b> 24 × 36 mm patches on 3 mm F4B, one PIN diode each</td>
    <td align="center"><b>Feed antenna.</b> 33 × 44 mm air patch with a capacitive top-hat probe</td>
  </tr>
</table>

### Antenna design and optimisation

Both antennas were designed with a numpy FDTD solver included in `rf/`. Before use, the solver was checked against a quarter-wave monopole.

<table>
  <tr>
    <td width="50%"><img src="rf/results/feed_s11.png" alt="Feed antenna S11 across n78"></td>
    <td width="50%"><img src="rf/results/cell_reflection.png" alt="Unit cell ON/OFF reflection magnitude and phase"></td>
  </tr>
</table>

| | Result | How we got there |
|---|---|---|
| **Feed antenna** | \|S11\| ≤ **−12 dB** over all of 3.3–3.8 GHz, −25 dB at 3.59 GHz | 19 designs. A direct probe feed never beat −4 dB, so the probe got a 4 × 4 mm capacitive pad 1 mm under the patch |
| **Unit cell** | **168°** ON/OFF phase contrast at 3.5 GHz, loss ≤ 2.3 dB | 10 designs. On 1.27 mm FR-4 it was under-coupled (~90°, very lossy). Moving to a 3 mm F4B core fixed it |
| **1-bit band** | 3.45–3.59 GHz within 40° of the ideal 180° | One-diode cells are narrow-band. A two-diode cell is the next step |
| **Focusing (sim)** | 61 % focus efficiency at 3.5 GHz, 60 % at 3.7 GHz | `control/holo_control.py --dry-run` |

### PCB

<p align="center">
  <img src="hardware/HoloStare-FR1.svg" alt="HoloStare-FR1 PCB layout" width="70%">
</p>

| | |
|---|---|
| Board | 4 layers, 364 × 336 mm (8 × 8 cells on a 0.32 m aperture) |
| Stackup | Hybrid: 3.0 mm F4B-2.65 RF core plus ~0.5 mm FR-4, about 3.6 mm in total. Needs a fab that offers hybrid stackups |
| Routing | 100 % (OpenRoute), 0 conflicts, 149 vias |
| Parts | 148 parts on 7 BOM lines |
| Fab outputs | Gerbers and drill, BOM, CPL, STEP, all in `hardware/fab/` |

Full build notes, the J1 pinout and bring-up steps are in **[hardware/README.md](hardware/README.md)**.

---

## Repository layout

```
├── index.html               28 GHz holographic-vs-beam simulator (open in any browser, offline)
├── assets/                  logo, banner, concept graphics + make_graphics.py
├── hardware/                openpcb board generator, board project, fab outputs, build notes
│   ├── build_board.mjs
│   └── fab/                 Gerbers, BOM, CPL, STEP
├── rf/                      FDTD solver, feed and cell optimisers, results and plots
├── blender/                 build_models.py, .blend scene, renders, printable STLs
├── firmware/main.py         MicroPython for the Raspberry Pi Pico (74HC595 chain)
└── control/holo_control.py  hologram computation and serial upload
```

## Quick start

```bash
# simulator
open index.html                       # or double-click it

# re-run the antenna optimisation (numpy only; ~minutes per design, 4 workers)
python rf/opt_patch.py
python rf/opt_cell.py
python rf/plot_results.py

# rebuild the 3-D model, renders and STLs
blender -b --python blender/build_models.py

# compute a hologram focused 1.5 m in front of the panel and send it to the Pico
python control/holo_control.py --target 0 0 1.5 --port COM5

# rebuild the PCB (needs openpcb; see hardware/README.md)
node hardware/build_board.mjs
```

---

## How the 28 GHz simulator works

| | Conventional massive MIMO | HoloStare |
|---|---|---|
| What the antenna forms | Beams: a **direction** (azimuth, elevation) | Focal spots: a **point** (x, y, depth) |
| How it follows a user | Beam sweeps or beam reports, then steers the beam | No search. Each slot, the user's uplink pilot wavefront is recorded and conjugated into a new hologram |
| Users at the same angle, different distance | Share one beam and interfere | Separated by depth focusing (range-division multiplexing) |
| "4D" | — | 3D focal point + time (the hologram is refreshed every slot, ~2000×/s in 5G NR) |

**Why it works.** A large aperture at mmWave has a big near field. The Rayleigh distance is 2D²/λ: about **61 m** for a
0.51 × 0.26 m surface at 28 GHz. Inside it, a user's waves reach the surface as *spherical* fronts. The phase
across the surface then encodes distance as well as angle. Transmit the phase-conjugate of that front and the energy
converges on the user's 3-D position instead of spreading along a ray.

**What it models:**
- 28 GHz with 400 MHz bandwidth.
- A 96 × 48 array at λ/2 spacing (4608 elements).
- An exact spherical-wave line-of-sight channel.

**The three modes:**
- **Holographic zero-forcing.** Focusing with nulls placed on the other users' 3-D positions.
- **Phase conjugation.** Pure time reversal.
- **Conventional beam steering.** Angle-only, as in today's MIMO.

**The display** shows SINR and throughput per user, a live field map, and the hologram itself.

**Simplifications:**
- Channel knowledge is ideal.
- There is no multipath.
- Each element has full amplitude and phase control. Real 1–2-bit surfaces lose several dB.

## Honest limits

- **Simulated, not measured.** The FDTD is a simplified home-grown solver. Verify the designs in CST, HFSS or openEMS,
  or on a VNA, before ordering boards.
- **Narrow 1-bit band.** The cell covers about 140 MHz of n78, not all 500 MHz.
- **Near field at 3.5 GHz is short.** The 0.32 m aperture focuses out to about 2.4 m. Tile boards for more range.
- **Regulatory.** Transmitting in 5G bands needs a licence or an experimental permit. Use a shielded room or low power on the bench.

## License

No license is granted. All rights reserved. You may view the code and designs here, but you may not copy, modify or
redistribute them without permission.

<p align="center"><img src="assets/logo.svg" width="96" alt="HoloStare logo"></p>
