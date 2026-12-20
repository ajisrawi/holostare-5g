# HoloStare-D64: 64-element n78 fully digital staring array

Every antenna element has its own radio: its own DAC to transmit and its own ADC to receive.
There are no phase shifters, no combiner and no beam steering. The array records the wavefront
of every phone in every uplink symbol and answers each phone with its own matched wavefront, all
at the same time. That is a **staring** array: it never points anywhere, it watches the whole view
continuously and fixes each phone in four dimensions (azimuth, elevation, range, time).

<p align="center">
  <img src="../../blender/renders/d64_01_assembled.png" width="49%" alt="HoloStare-D64 assembled">
  <img src="../../blender/renders/d64_05_backend.png" width="49%" alt="128 coax and the four RFSoC boards">
</p>

## Architecture

```
 dipole ─ balun card ─ HMC849A T/R ─┬─ RX: QPL9547 ─ QPL9547 ─ U.FL ─ coax ─ n78 BPF ─ RFSoC ADC (1966.08 MS/s)
            (x64)                    └─ TX: GVA-84 ─────────── U.FL ─ coax ─ n78 BPF ─ RFSoC DAC (4915.2 MS/s)

 8 front-end tiles (8 channels each)  ──128 coax──  4 RFSoC boards (16 ADC + 16 DAC each)  ── host
                                                     shared 122.88 MHz reference + SYSREF (multi-tile sync)
```

| | |
|---|---|
| Aperture | 8 × 8 printed dipoles, 42 × 46 mm lattice, 336 × 368 mm (same EMerge-optimised element as before) |
| Front end (per element) | HMC849A T/R switch; RX: 2 × QPL9547 (~36 dB); TX: GVA-84 (17 dBm at the dipole). TX_IN and RX_OUT on U.FL |
| Back end | 4 × AMD RFSoC (XCZU49DR class, e.g. ZCU216): 64 RF-ADC + 64 RF-DAC, direct RF sampling, no mixers |
| Sampling | ADC 1966.08 MS/s, n78 in the 4th Nyquist zone; DAC 4915.2 MS/s, 2nd zone; NCO 3.55 GHz; 122.88 MS/s per channel (`rfsoc/d64_rfsoc.py --plan`) |
| Receive noise figure | 3.3 dB (two LNA stages hide the ADC's ~25 dB noise figure; one stage alone would give ~10 dB) |
| Control | Global TXEN (TDD gate) and SW_EN from an RFSoC GPIO. No per-channel control lines at all |
| DSP | `control/stare_digital.py`: SRS channel extraction, 4D fix, regularised ZF precoder, MMSE combiner, scheduler, tracker |

## How the staring works (`control/stare_digital.py`)

1. **Sound everyone at once.** Every phone sends its 5G SRS on its own comb or cyclic shift in the same symbol. Each of the 64 ADCs sees all phones, and the SRS codes separate them. The result is a channel *h(element, subcarrier)* per phone.
2. **4D fix.** Angle comes from the phase across the aperture: a coarse grid, then refinement. Range comes from the phase slope across the 100 MHz band (time of flight), within the timing-advance window. The fixes go into an alpha-beta tracker, which adds time.
3. **Answer everyone at once.** A regularised zero-forcing precoder works per subband. It gives each phone its own wavefront and puts nulls on the others, scaled so that no element exceeds its PA power. Uplink uses MMSE combining.
4. **Schedule.** Phones whose wavefronts are too alike (correlation ≥ 0.6) are put in different groups. Groups take turns by slot.

## Simulated results (`rf2/digital_sim.py`)

| Phones | All at once | Groups of ≤ 8 | Analog M64 (one per slot) |
|---|---|---|---|
| 1 | 555 Mb/s | 555 Mb/s | 555 Mb/s |
| 2 | 1.01 Gb/s | 1.01 Gb/s | 0.55 Gb/s |
| 4 | 1.98 Gb/s | 1.98 Gb/s | 0.56 Gb/s |
| 8 | 3.39 Gb/s | 3.39 Gb/s | 0.54 Gb/s |
| 12 | 4.49 Gb/s (weakest 46 Mb/s) | 2.86 Gb/s (weakest 78) | 0.55 Gb/s |
| 16 | 5.04 Gb/s (weakest 10 Mb/s) | 3.41 Gb/s (weakest 44) | 0.54 Gb/s |

**4D accuracy.** 8 moving phones, 10 s, out to 2 km:

| Measure | Median | 95 % |
|---|---|---|
| Range error | 3 mm | 0.26 m |
| 3-D position error | 1.2 m | 2.7 m |

A few fixes (under 5 %) on one far line-of-sight phone picked a wrong angle side lobe. They raise the range rms to 4 m.

**Two phones in the same direction (1950 m and 2000 m), served at once vs taking turns:**

| Channel | Wavefront correlation | At once | Taking turns |
|---|---|---|---|
| Line of sight | 1.00 | 67 Mb/s | 555 Mb/s |
| Urban, line of sight | 0.99 | 317 Mb/s | 555 Mb/s |
| Urban, no line of sight | 0.69 | 295 Mb/s | 409 Mb/s |

The scheduler picks the better option.

## Front-end tile (`build_frontend.mjs`)

- **Board:** 168 × 92 mm, 4 layers (RO4350B over FR-4, In1 GND, In2 power/control, B.Cu = reflector). Eight identical tiles make the array.
- **Per channel:** 16 SMD parts plus 2 U.FL connectors, laid out where the phase shifter and the first switch used to sit.
- **Routing:** RF copper is drawn by the generator and locked; power and control are autorouted.
- **Status:** 100 % routed, 0 conflicts, 307 vias, DRC clean, 188 parts on 14 BOM lines.
- **Fab files:** `fab/` holds Gerbers, BOM, CPL and STEP. The radiator sheet (`build_radiator.mjs`) is unchanged from the analog design.

| J3 (2 × 5) | | J4 (1 × 4) |
|---|---|---|
| 1 +5 V | 2 GND | 1, 2 +5 V |
| 3 TXEN | 4 GND | 3, 4 GND |
| 5 SW_EN | 6 GND | |
| 7–10 GND | | |

## What the back end needs besides the four boards

- **Clock:** one 122.88 MHz reference and one 7.68 MHz SYSREF, fanned out to all four boards with matched cables (any LMK0482x-class clock distribution board). The residual board-to-board phase is removed by the calibration below.
- **Filters:** 128 n78 band-pass filters, one per coax. They must pass 3.3–3.8 GHz and reject below 2.95 GHz and above 3.93 GHz. On RX they stop aliasing; on TX they stop the DAC's image at 1.37 GHz.
- **Calibration:** each channel's TX and RX gain and phase. Measure them with a probe antenna on boresight, or between neighbouring elements through mutual coupling (no external equipment needed). The simulation assumes 0.3 dB / 3° residual.
- **FPGA data path:** OFDM FFT, SRS extraction and per-subcarrier precoding. This is a firmware project of its own and is not in this repository. `control/stare_digital.py` is its reference model.

## Limits

- **Simulated, not measured.** Same element caveats as before: infinite-array element model, and the balun card is not EM-modelled.
- **Power and cost.** The front ends take ~35 W in TX. The four RFSoC boards add roughly 40–60 W each (estimate). Board cost is in the tens of thousands of dollars.
- **The FPGA data path is not written.** The DSP runs in Python on the host as a reference.
- **One direction, one phone.** Two phones in exactly the same direction in line of sight cannot be served on the same subcarriers at once, with any number of ports. The scheduler puts them in different slots or on different subcarriers.
- **Regulatory.** Transmitting in n78 needs a licence or an experimental permit.
