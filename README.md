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

# HoloStare-D64: a port at every element, staring at every phone at once

**New design.** HoloStare-D64 gives every one of the 64 elements its own transmit and receive port, wired straight to an ADC and a DAC on four AMD RFSoC boards. There are no phase shifters, no combiner and **no beam steering**.

In every uplink symbol the array records the wavefront of **every** phone. It then answers each phone with its own matched wavefront, all at the same time. That is a 4D holographic staring array: it fixes each phone in azimuth, elevation, range and time.

<p align="center">
  <img src="blender/renders/d64_01_assembled.png" alt="HoloStare-D64 assembled" width="49%">
  <img src="blender/renders/d64_05_backend.png" alt="128 coax cables and the four RFSoC boards" width="49%">
</p>

<p align="center">
  <img src="rf2/results/d64_multiuser.png" alt="Throughput vs number of phones" width="100%">
  <img src="rf2/results/d64_4d.png" alt="All phones located at once in angle and range; 10 s of tracking" width="100%">
</p>

Simulated results (`rf2/digital_sim.py`). The model: 100 MHz, urban channels, phones from 50 m to 2 km, 3.3 dB system noise figure, and 0.3 dB / 3° per-channel calibration residual.

| Phones served at once | D64: all at once | D64: groups of ≤ 8 taking turns | Analog M64: one per slot |
|---|---|---|---|
| 1 | 555 Mb/s | 555 Mb/s | 555 Mb/s |
| 4 | 1.98 Gb/s (weakest phone 344) | same | 0.56 Gb/s |
| 8 | 3.39 Gb/s (weakest phone 96) | same | 0.54 Gb/s |
| 16 | 5.04 Gb/s (weakest phone 10) | 3.41 Gb/s (weakest phone 44) | 0.54 Gb/s |

- **Range** is measured by time of flight. Median error is 3 mm; 95 % of fixes are within 0.26 m.
- **Position** in 3-D for 8 moving phones out to 2 km: median error 1.2 m, 95 % within 2.7 m.
- **One limit holds for any number of ports.** Two phones in exactly the same direction in line of sight have the same wavefront: correlation 1.00 in the simulation. The scheduler serves them in different slots or on different subcarriers.

**On a 3 m dish.** Put the D64 at the focus of a 3 m prime-focus dish (f/D 0.35) and the gain rises to 38.9 dBi, about 16 dB more each way. The spot at 2 km shrinks from about 450 m to about 67 m, still with only 64 channels; the field of view narrows to about ±7°. The panel itself is unchanged, so staring works as before. The design, the simulation and the installation steps are in [hardware/d64/README.md](hardware/d64/README.md#on-a-3-m-dish-narrower-spot-same-64-channels).

<p align="center">
  <img src="blender/renders/dish_01_overview_labelled.png" alt="D64 installed on a 3 m dish" width="85%">
</p>

Hardware, sampling plan, clocking and limits: **[hardware/d64/README.md](hardware/d64/README.md)**.

```bash
python rf2/digital_sim.py --fresh       # multi-phone + 4D simulation -> rf2/results/d64_*
python rfsoc/d64_rfsoc.py --plan        # RFSoC frequency plan and alias check
node hardware/d64/build_frontend.mjs    # 8-channel front-end tile (openpcb)
blender -b --python blender/build_d64.py
python rf2/dish_sim.py                  # 3 m dish: gain, beam width, field of view
blender -b --python blender/build_dish.py && python blender/annotate_dish.py
```

---

# HoloStare-M64 (earlier analog design)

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
├── hardware/d64/           D64: front-end tile (port at every element) + radiator, fab files, README
├── rfsoc/d64_rfsoc.py      D64: RFSoC sampling plan and converter setup (PYNQ, untested)
├── control/stare_digital.py D64 staring DSP: SRS extraction, 4D fix, RZF precoder, scheduler, tracker
├── rf2/digital_sim.py      D64 multi-phone and 4D simulation
├── blender/build_d64.py    D64 3-D model and renders
├── blender/build_dish.py   D64 on a 3 m dish: installation model, labelled renders (annotate_dish.py)
├── rf2/dish_sim.py         3 m dish + D64 focal-plane array: physical-optics patterns and field of view
├── rf2/aperture3m_sim.py   0.34 m vs 3 m aperture: transmit focus and phone separation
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
