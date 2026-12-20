"""
HoloStare-M64 host controller: beam steering / focusing / beam sweeps for the 64-channel array.

Every element has its own phase shifter (HMC648A, 6 bit), so any phase front can be loaded:
  far-field beam      phi_n = -k (x_n u0 + y_n v0)
  near-field focus    phi_n = +k |r_n - T|              (spot at a 3-D point T)
  SSB-style sweep     a grid of beams loaded one after another (5G beam management)
The firmware (firmware/m64_main.py) adds the per-element calibration and the 180 deg flip
of the rotated half of every tile.

Coordinates (metres, panel frame): x right, y up, z out of the panel; origin at the centre.

  python m64_control.py --beam 30 0 --dry-run
  python m64_control.py --beam 20 90 --port COM5
  python m64_control.py --focus 0.3 0.1 1.5 --port COM5
  python m64_control.py --sweep --port COM5            (-60..60 deg x -30..30 deg grid)
  python m64_control.py --track targets.csv --port COM5  (t,x,y,z rows: moving focus)
  python m64_control.py --stare --port COM5 --sdr driver=uhd   (measure the user, beam its conjugate,
                                                               repeat every --period seconds)
  python m64_control.py --stare --simulate 2000                (same loop against the channel model)

STARING (control/stare.py): the user's uplink pilot is measured through 73 Hadamard sounding
frames (firmware command S), the per-element channel is recovered and the phase conjugate is
loaded for the downlink.  No position or codebook is needed, so it works at any distance.
The receiver is any SoapySDR device on the array's common RF port (J1), triggered by the
Pico's SYNC pulse (GP8); PilotReceiver below correlates each frame with the known pilot.
"""
import argparse
import csv
import time

import numpy as np

import stare

C0 = 299792458.0
N, DX, DY = 8, 0.042, 0.046
BITS = 6
MUTE = 0x40


def positions():
    r, c = np.divmod(np.arange(N * N), N)
    return np.stack([(c - (N - 1) / 2) * DX, ((N - 1) / 2 - r) * DY, np.zeros(N * N)], axis=1)


def to_codes(phase):
    return (np.round(np.mod(phase, 2 * np.pi) / (2 * np.pi) * 2 ** BITS).astype(int) % 2 ** BITS)


def beam_codes(theta_deg, phi_deg, f=3.55e9):
    k = 2 * np.pi * f / C0
    th, ph = np.radians(theta_deg), np.radians(phi_deg)
    p = positions()
    return to_codes(-k * (p[:, 0] * np.sin(th) * np.cos(ph) + p[:, 1] * np.sin(th) * np.sin(ph)))


def focus_codes(target, f=3.55e9):
    k = 2 * np.pi * f / C0
    return to_codes(k * np.linalg.norm(positions() - np.asarray(target), axis=1))


def predicted_gain_db(codes, theta_deg, phi_deg, f=3.55e9):
    """array factor (64 = 18.1 dB max) of a code set towards a direction - quick sanity check"""
    k = 2 * np.pi * f / C0
    th, ph = np.radians(theta_deg), np.radians(phi_deg)
    p = positions()
    w = np.exp(1j * codes * 2 * np.pi / 2 ** BITS)
    af = np.sum(w * np.exp(1j * k * (p[:, 0] * np.sin(th) * np.cos(ph) + p[:, 1] * np.sin(th) * np.sin(ph))))
    return 20 * np.log10(abs(af) / np.sqrt(N * N))


def show(codes):
    for r in range(N):
        print('  ' + ' '.join(f'{c * 360 / 2 ** BITS:5.0f}' for c in codes[r * N:(r + 1) * N]))


class PilotReceiver:
    """SoapySDR capture on the array's RF port, triggered by the Pico SYNC pulse.  The user
    sends a known OFDM pilot (one symbol per FRAME, 30 kHz SCS, 100 MHz); each frame's pilot is
    correlated per subcarrier -> y (73, K).  Hardware-dependent; not yet tested on a bench."""
    FS, FRAME = 122.88e6, 71.4e-6

    def __init__(self, args, f=3.55e9, pilot='pilot.npy'):
        import SoapySDR                                               # pip install soapysdr
        from SoapySDR import SOAPY_SDR_RX, SOAPY_SDR_CF32
        self.sd, self.RX = SoapySDR, SOAPY_SDR_RX
        self.dev = SoapySDR.Device(args)
        self.dev.setSampleRate(SOAPY_SDR_RX, 0, self.FS)
        self.dev.setFrequency(SOAPY_SDR_RX, 0, f)
        self.st = self.dev.setupStream(SOAPY_SDR_RX, SOAPY_SDR_CF32)
        self.pilot = np.load(pilot)                                   # frequency-domain pilot (K,)
        self.n = int(self.FS * self.FRAME)

    def arm(self):
        self.dev.activateStream(self.st, self.sd.SOAPY_SDR_WAIT_TRIGGER, 0, 73 * self.n)

    def frames(self):
        buf = np.empty(73 * self.n, np.complex64)
        got = 0
        while got < len(buf):
            r = self.dev.readStream(self.st, [buf[got:]], len(buf) - got, timeoutUs=200000)
            if r.ret <= 0:
                raise RuntimeError(f'SDR read failed: {r.ret}')
            got += r.ret
        self.dev.deactivateStream(self.st)
        K = len(self.pilot)
        seg = buf.reshape(73, self.n)[:, -int(self.FS / 30e3):]       # last OFDM symbol of each frame
        spec = np.fft.fftshift(np.fft.fft(seg, axis=1), axes=1)
        mid = spec.shape[1] // 2
        return spec[:, mid - K // 2: mid + K // 2] * np.conj(self.pilot)


class SimulatedUser:
    """--simulate: the rf2/staring_sim.py channel and hardware model behind the same loop."""

    def __init__(self, dist, f=3.55e9):
        import os, sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rf2'))
        import staring_sim as S
        self.S, self.rng = S, np.random.default_rng(1)
        self.sc, self.hw, self.f = S.make_scene('urban_los', dist, self.rng), S.Hardware(self.rng), S.freqs(32)

    def frames(self, ref):
        return self.S.measure(self.sc, self.hw, self.rng, ref, self.f)

    def report(self, codes):
        return (f'SNR at user {self.S.dl_snr_db(self.sc, self.hw, codes, self.f):.1f} dB'
                f' (ideal {self.S.ideal_snr_db(self.sc, self.f):.1f} dB)')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--beam', nargs=2, type=float, metavar=('THETA', 'PHI'))
    ap.add_argument('--focus', nargs=3, type=float, metavar=('X', 'Y', 'Z'))
    ap.add_argument('--sweep', action='store_true')
    ap.add_argument('--track')
    ap.add_argument('--stare', action='store_true')
    ap.add_argument('--sdr', default='', help='SoapySDR device args for the receiver on J1')
    ap.add_argument('--simulate', type=float, metavar='DIST', help='stare at a simulated user DIST metres away')
    ap.add_argument('--period', type=float, default=0.02)
    ap.add_argument('--count', type=int, default=5)
    ap.add_argument('--tx', choices=['0', '1'])
    ap.add_argument('--freq', type=float, default=3.55e9)
    ap.add_argument('--port')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    ser = None
    if a.port and not a.dry_run:
        import serial                                        # pip install pyserial
        ser = serial.Serial(a.port, 115200, timeout=1)

    def send(codes):
        line = 'P ' + bytes(int(c) for c in codes).hex()
        if ser:
            ser.write((line + '\n').encode()); return ser.readline().decode().strip()
        return 'dry-run'

    if a.tx is not None and ser:
        ser.write(f'X {a.tx}\n'.encode()); print(ser.readline().decode().strip())
    if a.beam:
        c = beam_codes(*a.beam, f=a.freq)
        show(c); print(f'array factor towards target: {predicted_gain_db(c, *a.beam, f=a.freq):.2f} dB (max 18.06)', send(c))
    if a.focus:
        c = focus_codes(a.focus, f=a.freq); show(c); print(send(c))
    if a.sweep:
        for el in (-30, 0, 30):
            for az in range(-60, 61, 15):
                th = np.degrees(np.arccos(np.cos(np.radians(el)) * np.cos(np.radians(az))))
                ph = np.degrees(np.arctan2(np.sin(np.radians(el)), np.cos(np.radians(el)) * np.sin(np.radians(az))))
                print(f'az {az:4d} el {el:4d}', send(beam_codes(th, ph, f=a.freq)))
                time.sleep(0.02)
    if a.stare:
        rx = None
        if a.simulate:
            rx = SimulatedUser(a.simulate, f=a.freq)
        elif ser:
            rx = PilotReceiver(a.sdr, f=a.freq)
        if rx is None:
            raise SystemExit('--stare needs --port and --sdr, or --simulate DIST')
        ref = beam_codes(0, 0, f=a.freq)
        trk = stare.Tracker(0.8)
        for it in range(a.count):
            if ser:
                ser.write(b'X 0\n'); ser.readline()
                rx.arm()
                ser.write(('S ' + bytes(int(c) for c in ref).hex() + '\n').encode())
                print(ser.readline().decode().strip())
                y = rx.frames()
            else:
                y = rx.frames(ref)
            codes, is_ref, row = stare.sounding_plan(ref)
            g, phi = stare.estimate_channel(y, is_ref, row)
            ref = trk.update(g)
            if ser:
                ser.write(b'X 1\n'); ser.readline()
            print(f'sounding {it}: common phase drift {np.degrees(phi[-1] - phi[0]):+.0f} deg,'
                  f' loaded staring weights', send(ref) if ser else rx.report(ref))
            time.sleep(a.period)
    if a.track:
        rows = [tuple(map(float, r)) for r in csv.reader(open(a.track)) if r and not r[0].startswith('#')]
        t0 = time.time()
        for t, x, y, z in rows:
            while time.time() - t0 < t:
                time.sleep(0.001)
            print(f'{t:6.3f}s focus ({x:+.2f},{y:+.2f},{z:+.2f})', send(focus_codes((x, y, z), f=a.freq)))


if __name__ == '__main__':
    main()
