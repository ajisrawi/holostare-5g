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
"""
import argparse
import csv
import time

import numpy as np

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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--beam', nargs=2, type=float, metavar=('THETA', 'PHI'))
    ap.add_argument('--focus', nargs=3, type=float, metavar=('X', 'Y', 'Z'))
    ap.add_argument('--sweep', action='store_true')
    ap.add_argument('--track')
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
    if a.track:
        rows = [tuple(map(float, r)) for r in csv.reader(open(a.track)) if r and not r[0].startswith('#')]
        t0 = time.time()
        for t, x, y, z in rows:
            while time.time() - t0 < t:
                time.sleep(0.001)
            print(f'{t:6.3f}s focus ({x:+.2f},{y:+.2f},{z:+.2f})', send(focus_codes((x, y, z), f=a.freq)))


if __name__ == '__main__':
    main()
