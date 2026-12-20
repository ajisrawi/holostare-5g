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
                    │                          └── 74HC595: φ bits 1..6 + channel mute       │
                    └─ … 7 more tiles                                                         │
```

| | |
|---|---|
| Aperture | 8 × 8 printed dipoles, 42 mm (H-plane) × 46 mm (E-plane) lattice, 336 × 368 mm |
| Element | Wide printed dipole: Ld 32.1 mm, width 17.6 mm, gap 1.1 mm, 17.0 mm above the reflector. Fed through a vertical hook-balun card with a 2.4 nH series chip inductor. Optimised in EMerge, see below |
| Channel | HMC648A 6-bit phase shifter (5.625° LSB) → HMC849A T/R switch → GVA-84 PA (TX) or QPL9547 LNA (RX) → HMC849A → antenna |
| Control | One 74HC595 per channel: QA..QF = phase bits, QG = channel mute. 64 registers daisy-chained, 512 bits per frame. Global TXEN / TXEN_N for T/R. A frame loads in ≈ 0.3 ms from a Pico; a radio FPGA would take ≈ 10 µs |
| Tile | 168 × 92 mm, 4 layers, 8 channels + 1:8 Wilkinson + −5 V charge pump. Eight identical tiles make the array |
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
3. On a VNA, measure SMA-to-antenna-pin for each channel, stepping the phase codes with `P …`.
   - Store the per-channel phase errors with `K <128 hex>`.
   - Check the polarity of `PH_INVERT`, the HMC849A EN (mute) and the VCTL/TX throw against the datasheets. They are marked "verify" in the firmware and the generator.
4. Mount the balun cards and the radiator sheet. Sweep a beam (`python control/m64_control.py --sweep`) in a shielded room or an anechoic chamber.

## Limits

- **Simulated, not measured.** The element is solved in an infinite array, so edge elements of the real 8 × 8 differ by a few dB.
- **The balun card is not EM-modelled yet.** The FEM feeds the dipole with an ideal 50 Ω gap port, and the card adds a little loss and a frequency shift.
  The next step is a full FEM of the dipole plus card.
- **PA headroom.** 17 dBm per channel is close to the GVA-84's P1dB for OFDM. With the back-off EVM requires, plan on EIRP of about 52–55 dBm.
  A 1 W-class n78 PA per channel is the upgrade path, but it is also where the power and heat go.
- **Pinouts.** HMC648A, HMC849A, QPL9547, GVA-84 and 74HC595 pin maps are taken from their datasheets.
  Logic polarities (phase bits, EN, VCTL throw) must be confirmed on the bench.
- **Regulatory.** n78 transmission needs a licence or an experimental permit.
