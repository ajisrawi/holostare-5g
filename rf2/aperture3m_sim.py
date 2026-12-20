"""
HoloStare-D3M: what a 3 m staring panel can and cannot focus in 3-D, compared with the 0.34 m D64.

    python rf2/aperture3m_sim.py         -> rf2/results/d3m_focus.png, d3m_separation.png, d3m_summary.json

Exact spherical-wave line-of-sight model: every element-to-point distance is computed, so near field,
far field and everything between come out of the same sum (no Fresnel or Fraunhofer approximation).

Transmit: every element sends the phase conjugate of the phone's own measured channel on every
subcarrier (staring = time reversal).  Two pictures of the field around the phone:
  * CW (energy over the band): where the power goes.  This is what a narrowband beam/focus gives.
  * Space-time focus (field at the instant the pulse arrives at the phone): all subcarriers add in
    phase only at the phone's 3-D point at that instant.  Its depth is about c/B = 3 m.
Receive is the same function by reciprocity: back-projecting the phone's uplink with wideband
time of flight gives exactly the space-time map.
"""
import json, os
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'results')
C0, F0, BW, K = 299792458.0, 3.55e9, 100e6, 64
FR = F0 + (np.arange(K) - (K - 1) / 2) * BW / K
LAM = C0 / F0
DX, DY = 0.042, 0.046


def panel(nx, ny):
    c, r = np.meshgrid(np.arange(nx), np.arange(ny))
    return np.stack([(c.ravel() - (nx - 1) / 2) * DX, ((ny - 1) / 2 - r.ravel()) * DY, np.zeros(nx * ny)], 1)


PANELS = {'D64  0.34 m  (64 elements)': panel(8, 8),
          'D3M  3.0 m  (4,608 elements)': panel(72, 64)}


def phone_at(R, az_deg=15.0):
    a = np.radians(az_deg)
    return np.array([R * np.sin(a), 0.0, R * np.cos(a)]), np.array([np.sin(a), 0, np.cos(a)]), np.array([np.cos(a), 0, -np.sin(a)])


def fields(P, ph, pts):
    """Phase-conjugate transmit to the phone; returns CW energy and the space-time snapshot at pts."""
    r0 = np.linalg.norm(P - ph, axis=1)
    cw = np.zeros(len(pts)); st = np.zeros(len(pts), complex)
    for i0 in range(0, len(pts), 1500):
        q = pts[i0:i0 + 1500]
        r = np.linalg.norm(q[:, None, :] - P[None], axis=2).astype(np.float64)      # (Q, N)
        dr = (r - r0[None]).astype(np.float32)
        amp = (r0[None] / r).astype(np.float32)
        for f in FR:
            A = (amp * np.exp(-1j * np.float32(2 * np.pi * f / C0) * dr)).sum(1)
            cw[i0:i0 + 1500] += np.abs(A) ** 2
            st[i0:i0 + 1500] += A
    n = len(P)
    return cw / (K * n * n), np.abs(st) ** 2 / (K * n) ** 2


CASES = [(20.0, 8.0, 12.0), (200.0, 40.0, 40.0), (2000.0, 400.0, 60.0)]   # range, half cross-range, half depth


def study_focus(npts=81):
    res, maps = {}, {}
    for name, P in PANELS.items():
        for R, hx, hz in CASES:
            ph, ez, ex = phone_at(R)
            xs, zs = np.linspace(-hx, hx, npts), np.linspace(-hz, hz, npts)
            X, Z = np.meshgrid(xs, zs)
            pts = ph[None] + X.ravel()[:, None] * ex[None] + Z.ravel()[:, None] * ez[None]
            cw, st = fields(P, ph, pts)
            cw, st = cw.reshape(npts, npts), st.reshape(npts, npts)
            maps[(name, R)] = (xs, zs, cw, st)

            D = np.ptp(P[:, 0])
            lx = np.linspace(-1, 1, 1601) * max(4 * LAM * R / D, 2.0)
            lz = np.linspace(-1, 1, 1601) * 60.0
            cx, sx = fields(P, ph, ph[None] + lx[:, None] * ex[None])
            cz, sz = fields(P, ph, ph[None] + lz[:, None] * ez[None])

            def width(line, ax_):                     # -3 dB extent of the main lobe through the phone
                i = len(ax_) // 2; lo = hi = i
                while lo > 0 and line[lo - 1] >= 0.5 * line[i]: lo -= 1
                while hi < len(ax_) - 1 and line[hi + 1] >= 0.5 * line[i]: hi += 1
                return float(ax_[hi] - ax_[lo]) if 0 < lo and hi < len(ax_) - 1 else float('inf')
            res[f'{name.split()[0]} @ {R:.0f} m'] = dict(
                cw_width_m=width(cx, lx), cw_depth_m=width(cz, lz),
                spacetime_width_m=width(sx, lx), spacetime_depth_m=width(sz, lz))
            print(name.split()[0], R, res[f'{name.split()[0]} @ {R:.0f} m'], flush=True)
    return res, maps


def corr(P, a, b, f=F0):
    ha = np.exp(-2j * np.pi * f / C0 * np.linalg.norm(P - a, axis=1))
    hb = np.exp(-2j * np.pi * f / C0 * np.linalg.norm(P - b, axis=1))
    return float(abs(np.vdot(ha, hb)) / len(P))


def study_separation():
    """Per-subcarrier wavefront correlation of two phones 5 m apart: behind each other / side by side.
    Below ~0.6 zero-forcing can serve both on the same subcarriers at once."""
    rows = {}
    for name, P in PANELS.items():
        key = name.split()[0]
        rows[key] = {}
        for R in (10.0, 20.0, 50.0, 200.0, 2000.0):
            ph, ez, ex = phone_at(R)
            rows[key][R] = dict(depth=corr(P, ph, ph + 5 * ez), side=corr(P, ph, ph + 5 * ex))
    return rows


def main():
    os.makedirs(OUT, exist_ok=True)
    res, maps = study_focus()
    sep = study_separation()
    for k, v in sep.items():
        for R, c in v.items():
            print(f'{k} R={R:6.0f} m  corr 5 m behind {c["depth"]:.3f}  5 m beside {c["side"]:.3f}')

    names = list(PANELS)
    fig, ax = plt.subplots(4, 3, figsize=(15, 17))
    for j, (R, hx, hz) in enumerate(CASES):
        for i, name in enumerate(names):
            xs, zs, cw, st = maps[(name, R)]
            for k, (m, lab) in enumerate(((cw, 'CW energy (narrowband beam/focus)'),
                                          (st, 'space-time focus = receive image'))):
                a = ax[2 * i + k, j]
                im = a.imshow(10 * np.log10(np.maximum(m, 1e-4)), origin='lower', aspect='auto',
                              extent=[xs[0], xs[-1], zs[0], zs[-1]], cmap='magma', vmin=-25, vmax=0)
                a.plot(0, 0, 'c+', ms=12, mew=2)
                a.set_title(f'{name.split("(")[0].strip()}, phone at {R:.0f} m\n{lab}', fontsize=10)
                a.set_xlabel('cross-range (m)'); a.set_ylabel('down-range from phone (m)')
    fig.colorbar(im, ax=ax, shrink=0.4, label='dB re. peak at the phone')
    fig.suptitle('Where the transmitted signal is concentrated around the phone (top-down slice, cyan + = phone)',
                 fontsize=13)
    fig.savefig(os.path.join(OUT, 'd3m_focus.png'), dpi=110, bbox_inches='tight')
    plt.close(fig)

    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
    for k, (mode, title) in enumerate((('depth', 'two phones 5 m apart, one behind the other'),
                                       ('side', 'two phones 5 m apart, side by side'))):
        for name, col in zip(sep, ('#a78bfa', '#0ea5e9')):
            Rs = list(sep[name]); ax[k].semilogx(Rs, [sep[name][R][mode] for R in Rs], 'o-', color=col, lw=2, label=name)
        ax[k].axhline(0.6, color='grey', ls='--', lw=1); ax[k].text(10.5, 0.56, 'separable below ~0.6', fontsize=8, color='grey')
        ax[k].set_ylim(0, 1.05); ax[k].set_xlabel('distance from panel (m)'); ax[k].set_ylabel('wavefront correlation')
        ax[k].set_title(title); ax[k].grid(alpha=0.3, which='both'); ax[k].legend()
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'd3m_separation.png'), dpi=120); plt.close(fig)

    gain_db = 10 * np.log10(len(PANELS[names[1]]) / len(PANELS[names[0]]))
    json.dump(dict(focus=res, separation={k: {str(R): v for R, v in d.items()} for k, d in sep.items()},
                   array_gain_vs_d64_db_each_way=float(gain_db),
                   fraunhofer_m={n.split()[0]: float(2 * np.ptp(P[:, 0]) ** 2 / LAM) for n, P in PANELS.items()}),
              open(os.path.join(OUT, 'd3m_summary.json'), 'w'), indent=1)
    print('array gain vs D64, each way: %.1f dB' % gain_db)


if __name__ == '__main__':
    main()
