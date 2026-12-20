"""
HoloStare-D64 back end: four AMD RFSoC boards (ZCU216 class, XCZU49DR: 16 RF-ADC + 16 RF-DAC each)
= 64 receive and 64 transmit channels, one per antenna element.

    python rfsoc/d64_rfsoc.py --plan            frequency plan + alias check (runs anywhere)
    python rfsoc/d64_rfsoc.py --apply --board 0 configure board 0's converters (on the board, PYNQ)

Sampling plan (direct RF sampling, no mixers on the front end):
  ADC  fs = 1966.08 MS/s, 4th Nyquist zone 2949.12 .. 3932.16 MHz -> all of n78 (3300..3800) in one
       zone; NCO 3550 MHz, decimation 16 -> 122.88 MS/s complex (100 MHz NR carrier)
  DAC  fs = 4915.20 MS/s, 2nd Nyquist zone 2457.6 .. 4915.2 MHz (mixed-mode output); NCO 3550 MHz,
       interpolation 40 from 122.88 MS/s
  Both rates derive from one 122.88 MHz reference that all four boards share; SYSREF 7.68 MHz
  (122.88/16) is distributed to all boards for multi-tile sync (MTS), so the 64 channels sample on
  the same clock edge.  The residual board-to-board phase is removed by the per-channel calibration.

What is NOT here: the FPGA data path (OFDM FFT, SRS comb extraction, precoder) is a firmware
project of its own; control/stare_digital.py is its reference model and runs on the host.
"""
import argparse

REF = 122.88e6
ADC_FS, ADC_DEC = 16 * REF, 16
DAC_FS, DAC_INT = 40 * REF, 40
NCO = 3.55e9
BAND = (3.30e9, 3.80e9)
SYSREF = REF / 16
TILES = {'adc': 4, 'dac': 4}          # XCZU49DR: 4 ADC tiles x 4 blocks, 4 DAC tiles x 4 blocks


def zone(f, fs):
    return int(f // (fs / 2)) + 1


def alias(f, fs):
    f = f % fs
    return f if f <= fs / 2 else fs - f


def plan():
    print('HoloStare-D64 RFSoC frequency plan')
    for name, fs in (('ADC', ADC_FS), ('DAC', DAC_FS)):
        z = {zone(f, fs) for f in BAND}
        ok = len(z) == 1
        print(f'  {name}: fs {fs / 1e6:8.2f} MS/s  band {BAND[0] / 1e9:.2f}-{BAND[1] / 1e9:.2f} GHz in Nyquist zone '
              f'{sorted(z)}  -> {"OK, one zone" if ok else "SPLIT ACROSS ZONES"}')
        assert ok
    print(f'  ADC output {ADC_FS / ADC_DEC / 1e6:.2f} MS/s, DAC input {DAC_FS / DAC_INT / 1e6:.2f} MS/s (NR 100 MHz: 122.88)')
    lo, hi = (zone(BAND[0], ADC_FS) - 1) * ADC_FS / 2, zone(BAND[0], ADC_FS) * ADC_FS / 2
    print(f'  ADC anti-alias filter must pass 3.3-3.8 GHz and reject below {lo / 1e9:.3f} and above {hi / 1e9:.3f} GHz '
          f'(guard {(BAND[0] - lo) / 1e6:.0f} / {(hi - BAND[1]) / 1e6:.0f} MHz)')
    img = DAC_FS - NCO
    print(f'  DAC also emits the 1st-zone image at {img / 1e9:.3f} GHz ({(BAND[0] - img) / 1e6:.0f} MHz below the band)'
          f' -> TX band-pass filter before the PA')
    for name, (f1, f2) in (('whole n78 band', BAND), ('the 100 MHz carrier at 3.55 GHz', (3.50e9, 3.60e9))):
        sig = sorted(alias(f, ADC_FS) for f in (f1, f2))
        for h in (2, 3):
            hit = any(sig[0] <= alias(h * (f1 + (f2 - f1) * q / 400), ADC_FS) <= sig[1] for q in range(401))
            print(f'  ADC, {name}: harmonic {h} {"FOLDS ONTO" if hit else "folds clear of"} the signal '
                  f'({sig[0] / 1e6:.0f}-{sig[1] / 1e6:.0f} MHz after sampling)')
    print(f'  SYSREF {SYSREF / 1e6:.2f} MHz: divides REF {REF / SYSREF:.0f}x, ADC fs {ADC_FS / SYSREF:.0f}x, DAC fs {DAC_FS / SYSREF:.0f}x')
    print('  channel map: board b, tile t, block k -> element 16*b + 4*t + k (row-major, row 0 = top)')


def apply(board):
    """Configure one board with the PYNQ xrfdc driver (RFSoC-PYNQ image). Untested on hardware."""
    from pynq import Overlay                          # noqa: F401  (on the board)
    import xrfdc
    ol = Overlay('d64.bit')                           # bitstream with the RF data converter IP
    rf = ol.usp_rf_data_converter_0
    for t in range(TILES['adc']):
        for k in range(4):
            b = rf.adc_tiles[t].blocks[k]
            b.NyquistZone = zone(NCO, ADC_FS)
            b.MixerSettings = {'Freq': -alias(NCO, ADC_FS) / 1e6, 'PhaseOffset': 0.0,
                               'EventSource': xrfdc.EVNT_SRC_TILE, 'CoarseMixFreq': xrfdc.COARSE_MIX_BYPASS,
                               'MixerMode': xrfdc.MIXER_MODE_R2C, 'FineMixerScale': xrfdc.MIXER_SCALE_AUTO,
                               'MixerType': xrfdc.MIXER_TYPE_FINE}
            b.UpdateEvent(xrfdc.EVENT_MIXER)
    for t in range(TILES['dac']):
        for k in range(4):
            b = rf.dac_tiles[t].blocks[k]
            b.NyquistZone = zone(NCO, DAC_FS)
            b.MixerSettings = {'Freq': alias(NCO, DAC_FS) / 1e6, 'PhaseOffset': 0.0,
                               'EventSource': xrfdc.EVNT_SRC_TILE, 'CoarseMixFreq': xrfdc.COARSE_MIX_BYPASS,
                               'MixerMode': xrfdc.MIXER_MODE_C2R, 'FineMixerScale': xrfdc.MIXER_SCALE_AUTO,
                               'MixerType': xrfdc.MIXER_TYPE_FINE}
            b.UpdateEvent(xrfdc.EVENT_MIXER)
    print(f'board {board}: 16 ADC + 16 DAC configured (elements {16 * board}..{16 * board + 15}); run MTS next')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--plan', action='store_true')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--board', type=int, default=0)
    a = ap.parse_args()
    if a.apply:
        apply(a.board)
    else:
        plan()
