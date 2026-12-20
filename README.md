<p align="center">
  <img src="assets/banner.svg" alt="HoloStare-M64: 64-element 5G active phased array, a radio chain behind every element" width="100%">
</p>

<p align="center">
  <img alt="5G NR n78" src="https://img.shields.io/badge/5G%20NR-n78%20%C2%B7%203.5%20GHz-a78bfa?style=for-the-badge">
  <img alt="64 channels" src="https://img.shields.io/badge/64-radio%20chains-22d3ee?style=for-the-badge">
  <img alt="Status" src="https://img.shields.io/badge/status-simulated%2C%20not%20yet%20built-fbbf24?style=for-the-badge">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="EMerge" src="https://img.shields.io/badge/EM-EMerge%20FEM-0ea5e9">
  <img alt="Blender" src="https://img.shields.io/badge/Blender-5.2-F5792A?logo=blender&logoColor=white">
  <img alt="MicroPython" src="https://img.shields.io/badge/MicroPython-Pi%20Pico-2B2728?logo=micropython&logoColor=white">
  <img alt="PCB" src="https://img.shields.io/badge/PCB-openpcb%20%2B%20OpenRoute-0f172a">
</p>

# HoloStare-M64

A buildable **64-element (8 × 8) active phased array for 5G NR band n78 (3.3–3.8 GHz)** that **stares** at each user:
it measures the phone's own wavefront and sends back its phase conjugate, out to kilometres.

It is built the way a normal massive-MIMO panel is built: there is a **radio chain and a phase shifter behind every element**. Real panels have 64–256 of them.
That is the expensive, hot, power-hungry part of a base-station antenna, and this project builds it in full:

- an element optimised with a Python EM solver;
- PCBs routed with an open-source router;
- a 3-D model;
- firmware and beam-control software.

<p align="center">
  <img src="blender/renders/m64_01_assembled.png" alt="HoloStare-M64 assembled" width="85%">
</p>

<table>
  <tr>
    <td width="50%"><img src="blender/renders/m64_02_dipoles.png" alt="Printed dipoles on the radiator sheets"></td>
    <td width="50%"><img src="blender/renders/m64_04_radio_chains.png" alt="64 radio chains on the back of the tiles"></td>
  </tr>
  <tr>
    <td align="center"><b>Aperture.</b> 64 printed dipoles, 17 mm in front of the reflector</td>
    <td align="center"><b>Radio chains.</b> The back of the 8 tiles, heatsink removed</td>
  </tr>
</table>

## What is in each channel

```
common RF ─ 1:8 Wilkinson ─ HMC648A 6-bit φ ─ HMC849A ─┬─ TX: GVA-84 PA ──┬─ HMC849A ─ balun card ─ dipole
                                                         └─ RX: QPL9547 LNA ┘
                         74HCT595: 6 phase bits + mute  ·  global TXEN / TXEN_N
```

| | |
|---|---|
| Aperture | 8 × 8 printed dipoles on a 42 × 46 mm lattice, 336 × 368 mm |
| Element match | **−28.8 dB worst-case active S11 over all of n78** (EMerge FEM, infinite array, every neighbour driven) |
| Scan match @ 3.55 GHz | −27 dB at 15°, −15 dB at 30°, −7 / −10 dB at 45° (E / H plane) |
| Gain / EIRP (sim) | 23.4 dBi. EIRP 58.4 dBm broadside and 56 dBm at 45°, at 17 dBm per channel |
| Phase control | 6 bit (5.625° steps). A frame loads in 51 µs (Pico PIO, 10 MHz) |
| Staring (sim) | Within 0.5 dB of ideal from 30 m to 5 km in line of sight; 35 dB SNR at 2 km; follows a 108 km/h car at 2 km without line of sight |
| Hardware | 8 identical 4-layer tiles (168 × 92 mm, 8 channels each). Each tile is 100 % routed, DRC clean, and has Gerbers, BOM, CPL and STEP files |
| DC power (est.) | ≈ 35 W in TX, ≈ 22 W in RX. Needs the finned back plate |

<p align="center">
  <img src="rf2/results/m64_element_s11.png" alt="Active S11 of the element" width="85%">
  <img src="rf2/results/m64_patterns.png" alt="Beam steering patterns" width="100%">
</p>

## Staring: 4D, at any distance

A normal 5G panel picks a beam from a fixed grid and follows the user with it. HoloStare-M64 does not pick a beam: it **measures the user**.

1. **Measure.** While the phone sends its uplink pilot, the phase shifters play 64 Hadamard patterns (0° / 180°). From those 64 measurements, the controller recovers the phase of the signal at every one of the 64 elements, through the panel's single RF port.
2. **Conjugate.** It transmits the phase conjugate, so every element's signal arrives at the phone in step: the antenna "stares" at it.
3. **Range.** The delay across the 100 MHz band gives the phone's range to 3 m resolution.
4. **Time.** It repeats every 20 ms and follows the phone as it moves.

That gives four dimensions: azimuth, elevation, range and time. Range comes from time of flight, as in a radar, not from a near-field focus. So it works at 2 km, not just within the ~3 m near field of a 0.34 m panel.

<p align="center">
  <img src="rf2/results/m64_staring_range.png" alt="Staring SNR vs distance" width="100%">
  <img src="rf2/results/m64_staring_4d.png" alt="Two phones at the same angle separated by range; range track" width="100%">
  <img src="rf2/results/m64_staring_tracking.png" alt="Tracking a car at 2 km" width="100%">
</p>

Simulated with exact spherical waves, urban multipath, hardware errors and noise (`rf2/staring_sim.py`, running the same `control/stare.py` the controller runs):

- **2 km, line of sight:** downlink SNR 35.5 dB (ideal 35.7).
- **2 km, no line of sight:** 15.7 dB (ideal 16.3).
- **Moving car:** a car crossing at 108 km/h stays within about 1 dB of ideal.
- **Same direction, different range:** two phones 50 m apart in range are cleanly separated, although their spatial channels are identical (correlation 0.998).

What it cannot do:

- **One beam at a time.** With a single RF port, those two phones are served in turn rather than at once.
- **Calibration is required.** Staring needs the TX/RX calibration tables; without them it loses about 20 dB.

Details are in [hardware/m64/README.md](hardware/m64/README.md#staring-at-any-distance).

Full design notes, the board stackup, connector pinouts, the power budget and bring-up steps are in
**[hardware/m64/README.md](hardware/m64/README.md)**.

---

## Repository layout

```
├── assets/                 logo, banner + make_graphics.py
├── rf2/                    EMerge FEM model of the element (element.py), optimiser (opt_element.py),
│                           array simulation (array_sim.py), results and plots
├── hardware/m64/           openpcb generators for the 8-channel tile and the radiator sheet,
│   └── fab/                board projects, route log, Gerbers, BOM, CPL, STEP
├── blender/build_m64.py    3-D model from the real board data, renders, printable STLs
├── firmware/m64_main.py    MicroPython controller for the Raspberry Pi Pico: PIO frame loading, Hadamard sounding
├── control/stare.py        staring: sounding plan, channel recovery, conjugate weights, tracker
├── control/m64_control.py  staring loop (SDR on the RF port), beams, focus, sweeps
└── tests/test_firmware.py  bit-level test of the register chain and the sounding plan
```

## Quick start

```bash
pip install emerge scipy matplotlib pyserial

# element optimisation inside the array (EMerge FEM, Floquet port) and array simulation
python rf2/opt_element.py              # differential evolution, 4 parallel solves
python rf2/opt_element.py --polish     # local refinement -> rf2/results/best_element.json
python rf2/array_sim.py                # scan S11, patterns, EIRP, focus -> rf2/results/m64_*
python rf2/staring_sim.py              # staring 30 m..5 km, tracking, angle-range image
python tests/test_firmware.py          # firmware frame packing + sounding plan

# boards (needs openpcb; set OPENPCB_HOME to its checkout)
node hardware/m64/build_tile.mjs
node hardware/m64/build_radiator.mjs

# 3-D model, renders and STLs
blender -b --python blender/build_m64.py

# stare at a simulated phone 2 km away, or at a real one (SDR on the array's RF port)
python control/m64_control.py --stare --simulate 2000
python control/m64_control.py --stare --port COM5 --sdr driver=uhd

# steer a beam 30 deg off broadside, or focus on a point 0.6 m away
python control/m64_control.py --beam 30 0 --port COM5
python control/m64_control.py --focus 0.15 0 0.6 --port COM5
```

## Honest limits

- **Simulated, not measured.** The element is solved in an infinite array, so edge elements of the real 8 × 8 will differ by a few dB.
  Verify on a VNA and in a chamber before trusting the numbers.
- **The balun card is not EM-modelled yet.** The FEM feeds the dipole with an ideal 50 Ω gap port. The next step is a full FEM of the dipole together with its feed card.
- **PA headroom.** 17 dBm per channel is close to the GVA-84's limit for OFDM. Plan on EIRP of about 52–55 dBm after back-off.
- **Logic polarities** must be confirmed on the bench: phase bits, switch EN, and which VCTL state selects the TX throw.
- **Regulatory.** Transmitting in n78 needs a licence or an experimental permit.

## License

No license is granted. All rights reserved. You may view the code and designs here, but you may not copy, modify or
redistribute them without permission.

<p align="center"><img src="assets/logo.svg" width="96" alt="HoloStare logo"></p>
