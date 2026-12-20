# HoloStare-M64: 64-element n78 active phased array

This is the conventional massive-MIMO architecture. Every one of the 64 antenna elements has
its own radio chain and phase shifter: the expensive, hot, power-hungry part of a 5G panel.

<p align="center">
  <img src="../../blender/renders/m64_01_assembled.png" width="49%" alt="HoloStare-M64 assembled">
  <img src="../../blender/renders/m64_04_radio_chains.png" width="49%" alt="64 radio chains on the back of the tiles">
</p>

## Architecture

```
                         ┌──────────────── one channel (x64) ────────────────────────────┐
 TRX ─ 1:8 divider ─┬─ tile ─ 1:8 Wilkinson ─┬─ HMC648A ─ HMC849A ─TX─ 10p ─ GVA-84 ─ 10p ─┐   │
   (external)       │  (x8)  (printed, H-tree)│  6-bit φ    switch A  └RX─ 10p ─ QPL9547 ┐ │   │
                    │                          │                                ─ 10p ─┘ │   │
                    │                          │                         HMC849A switch B ─┴─ balun card ─ dipole
                    │                          └── 74HCT595: φ bits 1..6 + channel mute      │
                    └─ … 7 more tiles                                                         │
```

| | |
|---|---|
| Aperture | 8 × 8 printed dipoles, 42 mm (H-plane) × 46 mm (E-plane) lattice, 336 × 368 mm |
| Element | Wide printed dipole: Ld 32.1 mm, width 17.6 mm, gap 1.1 mm, 17.0 mm above the reflector. Fed through a vertical hook-balun card with a 2.4 nH series chip inductor. Optimised in EMerge, see below |
| Channel | HMC648A 6-bit phase shifter (5.625° LSB) → HMC849A T/R switch → GVA-84 PA (TX) or QPL9547 LNA (RX) → HMC849A → antenna |
| Control | One 74HCT595 per channel (TTL-level inputs, so a 3.3 V Pico drives it while it runs from 5 V): QA..QF = phase bits, QG = channel mute. 64 registers daisy-chained, 512 bits per frame, shifted by the Pico's PIO at 10 MHz in 51 µs while the previous frame stays latched. Global TXEN / TXEN_N for T/R |
| Tile | 168 × 92 mm, 4 layers, 8 channels + 1:8 Wilkinson + −5 V charge pump. Eight identical tiles make the array |
| Staring (sim) | Measures the user's wavefront through the single RF port (73-frame Hadamard sounding, 5.2 ms) and transmits its conjugate. Within 0.5 dB of ideal from 30 m to 5 km; follows a car at 2 km. See [Staring](#staring-at-any-distance) |
| Gain / EIRP (sim) | 23.4 dBi broadside. EIRP 58.4 dBm at 17 dBm per channel, 56 dBm at 45° scan |
| DC power (est.) | ≈ 0.54 W per channel in TX, ≈ 35 W for the array; ≈ 22 W in RX. Needs the finned back plate |

## Antenna element: EMerge FEM optimisation

The element is optimised inside the array, not on its own. `rf2/element.py` models one unit
cell with periodic boundaries and an exact Floquet radiation port (EMerge 3.0, a Python FEM
solver). Its S11 is therefore the **active** reflection coefficient with every neighbour
driven. That includes all of the mutual coupling, which is what limits a dense phased array.

- `rf2/opt_element.py` runs differential evolution: 158 FEM solves, 4 in parallel. A Nelder-Mead polish follows.
  It explores dipole length, width, height and gap. The series inductance of the balun card is solved exactly for each geometry.
- The design target is the worst |S11| over 3.3–3.8 GHz at broadside.
- **Result: −28.8 dB worst case over all of n78** in the 25-point verification sweep. The optimiser's 6-point objective reached −31 dB.
- `rf2/array_sim.py` re-solves the cell at 15–55° scan in both principal planes:

| scan | 0° | 15° | 30° | 45° | 55° |
|---|---|---|---|---|---|
| E-plane active S11 @ 3.55 GHz | −41 dB | −27 dB | −15 dB | −7 dB | −4 dB |
| H-plane active S11 @ 3.55 GHz | −41 dB | −27 dB | −16 dB | −10 dB | −7 dB |

The match is excellent out to ±30°. At wide scan it degrades, as in any dense array.

Grating lobes stay out of visible space for scans up to 45.6° in the E-plane and 61.4° in the H-plane at 3.8 GHz.
The 46 mm E-plane pitch is wider than λ/2 because the dipole needs the room. That pitch is what sets the E-plane scan limit.

Earlier attempts: suspended and stacked patches with a capacitive pad or an L-probe never matched better than −6 dB in the 42 mm lattice.
The gap to the neighbours (6–8 mm) is about the same as the patch height, so the array coupling swamps the patch resonance.
The printed dipole at about λ/5 over the ground is the element real n78 panels use, and it matched on the first try.

<p align="center">
  <img src="../../rf2/results/m64_element_s11.png" width="80%" alt="active S11">
  <img src="../../rf2/results/m64_patterns.png" width="100%" alt="patterns">
</p>

## Staring at any distance

**Staring** means the array measures the user's own wavefront and sends back its phase conjugate.
That needs no position, no codebook and no near-field or far-field model. The same code
works at 30 m and at 5 km, and in multipath it uses the reflections too.

### Why it isn't limited to the near field

The earlier version tried to put a *focus spot* on the user. A focus can only be shaped in depth
inside the aperture's near field, 2D²/λ ≈ 3 m for this 0.34 m panel. A radar does not find range
that way: it measures range from the signal's **time of flight**, which works at any distance.
Staring now does both:

| Dimension | How it is measured | Works out to |
|---|---|---|
| Azimuth, elevation | per-element phase of the user's uplink pilot (Hadamard sounding) | any distance with link margin: 5 km simulated |
| Range | delay across the 100 MHz band, resolution c/B = 3 m (round-trip timing removes the phone's clock offset) | any distance |
| Time | re-sounding every 20 ms, with a covariance tracker | continuous |

### Measuring 64 elements through one port

All 64 chains meet in the Wilkinson tree, so the array cannot read one element directly. While the phone sends its uplink pilot, firmware command `S` plays 73 frames:

- **Hadamard frames (64).** In frame *k*, every element is set to 0° or 180°, following row *k* of a 64 × 64 Hadamard matrix.
- **Reference frames (9).** The current beam is played before every 8th Hadamard frame and once at the end. It tracks the common phase drift (Doppler, oscillator offset), which is removed before the inversion.
- **Inversion.** Because HᵀH = 64·I, the per-element channel is g = Hᵀy / 64.

All LNAs stay on in every frame, so the measurement noise is the LNAs' own. Muting all but one element instead loses the combiner and receiver noise figure: 4–7 dB worse at 2 km in the simulation, and more further out.

The weights for the whole 100 MHz band are the principal eigenvector of the measured wideband covariance.

### Simulated results (`rf2/staring_sim.py`)

The simulation runs the same `control/stare.py` the controller uses. Its model:

- exact spherical waves per element and subcarrier;
- an urban scatterer model;
- HMC648A phase/amplitude errors and calibration error;
- receiver noise, and motion during the sounding.

| Downlink SNR, 100 MHz | 30 m | 300 m | 1 km | **2 km** | 5 km |
|---|---|---|---|---|---|
| Line of sight: staring / ideal | 72.1 / 72.1 | 52.2 / 52.1 | 41.7 / 41.7 | **35.5 / 35.7** | 27.7 / 27.7 |
| Urban, no line of sight (−20 dB): staring / ideal | 36.2 / 40.5 | 29.6 / 31.2 | 21.5 / 22.1 | **15.7 / 16.3** | 7.5 / 8.0 |

- **Distance.** At 2 km, line of sight gives 35 dB SNR, enough for 256-QAM. The urban case without line of sight still gives 16 dB.
- **Tracking.** A car 2 km away with no line of sight, crossing at 108 km/h for 20 s, stays on average 1.1 dB below ideal. Weights frozen at the start fall by up to 17 dB as the car leaves the beam.
- **4D.** Two phones in the same direction at 1950 m and 2000 m have the same spatial channel (correlation 0.998), but range separates them cleanly. A car driving in is tracked in range with 9 cm rms error.

<p align="center">
  <img src="../../rf2/results/m64_staring_range.png" width="100%" alt="Staring SNR vs distance">
  <img src="../../rf2/results/m64_staring_4d.png" width="100%" alt="Angle-range image and range track">
  <img src="../../rf2/results/m64_staring_tracking.png" width="100%" alt="Tracking a car at 2 km">
</p>

**Honest limits of staring**
- **One user per slot.** With one RF port the array forms one beam at a time. Two phones in the same direction at 2 km are served in different time slots or subcarriers, chosen by range, not in the same resource. Serving both at once needs at least two RF ports.
- **No beam gain over a codebook in line of sight.** At 2 km in line of sight, a well-chosen 5G grid beam is already near ideal; staring matches it, without needing a codebook or a sweep. Staring's gain shows up in multipath and up close, where a plain beam is not ideal.
- **The phone must send a pilot.** Staring follows phones that transmit (5G SRS). It does not see passive objects; that would be radar mode, which needs a transmitter and receiver at the same time.
- **Calibration is essential.** Without the TX/RX calibration tables, staring loses about 20 dB.

## Boards

Fab outputs are in `fab/`:

- Gerbers and drill: `HoloStare-M64-tile-fab.zip` and `HoloStare-M64-radiator-fab.zip`.
- `HoloStare-M64-tile-BOM.csv` and `-CPL.csv` for JLCPCB-style assembly.
- `HoloStare-M64-tile.step` for the mechanical design.

Rebuild everything with `OPENPCB_HOME=<openpcb checkout> node build_tile.mjs`.

| Board | Generator | Notes |
|---|---|---|
| `HoloStare-M64-tile` | `build_tile.mjs` | See the table below |
| `HoloStare-M64-radiator` | `build_radiator.mjs` | 2-layer 0.508 mm RO4003C, 168 × 92 mm. 8 dipoles plus 16 plated tab holes for the balun cards. DRC clean |

Tile board (`HoloStare-M64-tile`):

| | |
|---|---|
| Size | 4 layers, 168 × 92 mm |
| Stackup | F.Cu – 0.254 mm RO4350B – In1 (GND) – FR-4 – In2 – B.Cu |
| F.Cu | All parts and the RF |
| In2 | Control and power |
| B.Cu | Solid GND: the antenna reflector |
| RF lines | 50 Ω = 0.47 mm. Wilkinson arms 70.7 Ω = 0.26 mm, 12.8 mm long (λg/4) |

The RF copper is drawn exactly by the generator:

- The 1:8 Wilkinson H-tree, with ring dividers and 100 Ω 0402 isolation resistors.
- All 8 paths are mirror-symmetric, so they are equal in length and phase.
- Each chain is necked down to 0.3 mm at the 0.65 mm-pitch IC pads.

The control and power nets are autorouted. Route status: **100 % routed, 0 conflicts, 802 vias** (OpenRoute, 27 s).
DRC is clean apart from the edge SMA's silkscreen overhanging the board edge.
The tile has 200 parts on 18 BOM lines.

The bottom row of channels on each tile is the top-row layout turned 180°, so every channel's RF input faces the tree.
This makes those dipoles' feeds anti-phase. The firmware adds the 180° (32 codes) automatically.

### Tile connectors

| J2 (2 × 5) | | J3 (1 × 4) |
|---|---|---|
| 1 +5 V sense | 2 GND | 1, 2 +5 V (4 A per tile) |
| 3 SER_IN | 4 GND | 3, 4 GND |
| 5 SRCLK | 6 RCLK | |
| 7 TXEN | 8 TXEN_N | |
| 9 SER_OUT → next tile J2-3 | 10 GND | |

J1 (SMA, edge) is the tile's common RF port. An external 1:8 n78 divider feeds the eight tiles with equal-length cables, and the TRX drives that divider.

### Power budget per channel (TX)

```
TRX +26 dBm ─ 1:8 div (−9.5) ─ tile 1:8 Wilkinson (−10) ─ HMC648A (−4) ─ switch (−0.6) ─ GVA-84 (+16) ─ switch (−0.6) ─ +17 dBm at the dipole
```

## Bring-up

1. Power one tile from 5 V with a current limit. Check that −5 V (TPS60403 output) is present before applying RF: the HMC648A needs Vss.
2. Run `firmware/m64_main.py` on a Pico and wire it to J2 of the first tile. Send `M` (mute), then `X 0` (RX).
3. On a VNA, measure SMA-to-antenna-pin for each channel in RX (`X 0`) and in TX (`X 1`), stepping the phase codes with `P …`.
   - Store the per-channel phase errors with `K R <128 hex>` and `K T <128 hex>`. Staring needs both: the simulation shows it loses ~20 dB without this calibration.
   - With the panel assembled, the same tables can be measured over the air: a probe antenna on boresight, Hadamard sounding in RX (`S`) and the reverse in TX.
   - Check the polarity of `PH_INVERT`, the HMC849A EN (mute) and the VCTL/TX throw against the datasheets. They are marked "verify" in the firmware and the generator.
4. Mount the balun cards and the radiator sheet. Sweep a beam (`python control/m64_control.py --sweep`) in a shielded room or an anechoic chamber.
5. Staring: connect an SDR to the common RF port and the Pico's GP8 (SYNC) to its trigger, have a test phone or a second SDR send the pilot, then run `python control/m64_control.py --stare --port COMx --sdr driver=…`. Check `firmware` reports `late 0` for the sounding; if the shared SRCLK bus rings at 10 MHz, add the 33 Ω series resistors or halve the PIO clock and raise `FRAME_US`.

## Limits

- **Simulated, not measured.** The element is solved in an infinite array, so edge elements of the real 8 × 8 differ by a few dB.
- **The balun card is not EM-modelled yet.** The FEM feeds the dipole with an ideal 50 Ω gap port, and the card adds a little loss and a frequency shift.
  The next step is a full FEM of the dipole plus card.
- **PA headroom.** 17 dBm per channel is close to the GVA-84's P1dB for OFDM. With the back-off EVM requires, plan on EIRP of about 52–55 dBm.
  A 1 W-class n78 PA per channel is the upgrade path, but it is also where the power and heat go.
- **Pinouts.** HMC648A, HMC849A, QPL9547, GVA-84 and 74HCT595 pin maps are taken from their datasheets.
  Logic polarities (phase bits, EN, VCTL throw) must be confirmed on the bench.
- **Regulatory.** n78 transmission needs a licence or an experimental permit.
