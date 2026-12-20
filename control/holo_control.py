"""
HoloStare-FR1 host controller: computes 1-bit near-field holograms and loads them.

The surface is an offset-fed reflectarray: the feed antenna sits F_DIST in front of
the panel and F_DROP below its centre (same geometry as the Blender model). To focus
on a 3-D point T, every cell should reflect with phase
    phi_n = phi0 + k(|r_n - feed| + |r_n - T|)      (mod 2 pi)
so all paths arrive at T in phase. With 1-bit cells each cell picks the state whose
measured reflection phase is closest. phi0 is free, so it is searched to maximise the
predicted field at the target(s).

Coordinates (metres, panel frame): x right, y up, z out of the panel front; origin at
the panel centre on the copper surface.

  python holo_control.py --target 0.3 0.1 1.5 --dry-run
  python holo_control.py --target 0.3 0.1 1.5 --port COM5
  python holo_control.py --target 0.3 0.1 1.5 --target -0.4 0 2.5 --port COM5   (two foci)
  python holo_control.py --track targets.csv --port COM5      (t,x,y,z rows: moving focus = 4D)
"""
import argparse, csv, json, os, sys, time
import numpy as np

C0 = 299792458.0
HERE = os.path.dirname(os.path.abspath(__file__))
PITCH, N, X0, Y0, BW, BH = 40e-3, 8, 34e-3, 8e-3, 364e-3, 336e-3
F_DIST, F_DROP = 0.280, 0.150


def cell_centres():
    pts = []
    for r in range(N):
        for c in range(N):
            x = X0 + c * PITCH + 20e-3 - BW / 2
            y = BH / 2 - (Y0 + r * PITCH + 20e-3)
            pts.append((x, y, 0.0))
    return np.array(pts)                                    # index b = r*8 + c


def cell_states(freq):
    """Complex reflection of ON and OFF cells at freq, from the FDTD tuning if present."""
    p = os.path.join(HERE, '..', 'rf', 'results', 'best_cell.json')
    if os.path.exists(p):
        d = json.load(open(p))
        f = np.array(d['freqs'])
        def c(db, deg):
            z = 10 ** (np.array(db) / 20) * np.exp(1j * np.radians(deg))
            return np.interp(freq, f, z.real) + 1j * np.interp(freq, f, z.imag)
        on, off = c(d['on_db'], d['on_deg']), c(d['off_db'], d['off_deg'])
        return on, off
    return 1.0 + 0j, -1.0 + 0j


def hologram(targets, freq=3.5e9, feed=(0.0, -F_DROP, F_DIST)):
    k = 2 * np.pi * freq / C0
    R = cell_centres()
    feed = np.asarray(feed)
    d_in = np.linalg.norm(R - feed, axis=1)
    on, off = cell_states(freq)
    best = None
    for phi0 in np.linspace(0, 2 * np.pi, 72, endpoint=False):
        want = np.zeros(N * N, complex)
        for T in targets:
            d_out = np.linalg.norm(R - np.asarray(T), axis=1)
            want += np.exp(1j * (phi0 + k * (d_in + d_out))) / len(targets)
        # pick the state whose reflection is closest in phase to the wanted one
        bits = (np.real(want * np.conj(on)) > np.real(want * np.conj(off))).astype(int)
        g = predicted(bits, targets, freq, feed)
        score = min(g)
        if best is None or score > best[0]:
            best = (score, bits, g)
    return best[1], best[2]


def predicted(bits, targets, freq, feed=(0.0, -F_DROP, F_DIST)):
    """Relative field magnitude at each target (incoherent cell sum would be ~sqrt(64))."""
    k = 2 * np.pi * freq / C0
    R = cell_centres()
    feed = np.asarray(feed)
    on, off = cell_states(freq)
    gam = np.where(bits == 1, on, off)
    d_in = np.linalg.norm(R - feed, axis=1)
    out = []
    for T in targets:
        d_out = np.linalg.norm(R - np.asarray(T), axis=1)
        E = np.sum(gam * np.exp(-1j * k * (d_in + d_out)) / (d_in * d_out))
        Eref = np.sum(np.abs(1 / (d_in * d_out)))          # perfect phase-only focus
        out.append(float(np.abs(E) / Eref))
    return out


def to_hex(bits):
    v = 0
    for b, s in enumerate(bits):
        v |= int(s) << b
    return f'{v:016X}'


def show(bits):
    for r in range(N):
        print('   ' + ' '.join('#' if bits[r * N + c] else '.' for c in range(N)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', nargs=3, type=float, action='append', metavar=('X', 'Y', 'Z'))
    ap.add_argument('--track', help='CSV with t,x,y,z rows (seconds, metres)')
    ap.add_argument('--freq', type=float, default=3.5e9)
    ap.add_argument('--port')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    ser = None
    if a.port and not a.dry_run:
        import serial                                       # pip install pyserial
        ser = serial.Serial(a.port, 115200, timeout=1)

    def send(bits):
        line = 'H ' + to_hex(bits)
        if ser:
            ser.write((line + '\n').encode()); print(ser.readline().decode().strip())
        return line

    if a.track:
        rows = [tuple(map(float, r)) for r in csv.reader(open(a.track)) if r and not r[0].startswith('#')]
        t0 = time.time()
        for t, x, y, z in rows:
            while time.time() - t0 < t:
                time.sleep(0.001)
            bits, g = hologram([(x, y, z)], a.freq)
            print(f't={t:6.2f}s focus=({x:+.2f},{y:+.2f},{z:+.2f}) m  efficiency={g[0]:.2f}  {send(bits)}')
        return
    targets = a.target or [(0.0, 0.0, 1.5)]
    bits, g = hologram(targets, a.freq)
    print(f'freq {a.freq/1e9:.3f} GHz, targets {targets}')
    show(bits)
    print('relative focus efficiency per target:', [round(x, 2) for x in g])
    print(send(bits))


if __name__ == '__main__':
    main()
