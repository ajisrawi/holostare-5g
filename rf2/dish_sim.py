"""
HoloStare-D64 + 3 m prime-focus dish: the D64 panel sits at the focus, facing the dish, as a fully
digital focal-plane array.  Every element still has its own ADC/DAC, so staring works unchanged:
each phone's wavefront is measured through the dish and its conjugate is sent back.

    python rf2/dish_sim.py      -> rf2/results/dish_patterns.png, dish_summary.json

Model (physical optics, aperture integration):
  * paraboloid z = r^2 / (4 f), diameter 3.0 m, vertex at the origin, focus at (0, 0, f);
  * feed element n at (x_n, y_n, f + dz) facing the dish, pattern cos^q(theta) (dipole over its
    reflector, q = 1.2);
  * each ray: element -> dish point -> aperture plane; the exact path length gives the aperture
    phase, so defocus, coma and scan loss of off-axis elements are all included;
  * the panel's own shadow (0.34 x 0.37 m, plus 4 struts) is cut out of the aperture;
  * far field of element n, F_n(u, v), by a separable Fourier sum over the aperture.
Staring gain towards a phone at (u0, v0) with weights w = conj(F(u0, v0)) / |F| is sum_n |F_n|^2:
that gives the field of view directly.
"""
import json, os
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'results')
C0, F0 = 299792458.0, 3.55e9
LAM = C0 / F0
K0 = 2 * np.pi / LAM
D = 3.0
Q = 1.2
PANEL = (0.336, 0.368)
STRUT_W = 0.05
c_, r_ = np.meshgrid(np.arange(8), np.arange(8))
FEED = np.stack([(c_.ravel() - 3.5) * 0.042, (3.5 - r_.ravel()) * 0.046], 1)       # (64, 2), m

STEP = 0.025
ax_ = np.arange(-D / 2 + STEP / 2, D / 2, STEP)
X, Y = np.meshgrid(ax_, ax_, indexing='ij')
R2 = X ** 2 + Y ** 2
ON = (R2 <= (D / 2) ** 2)
SHADOW = (np.abs(X) < PANEL[0] / 2) & (np.abs(Y) < PANEL[1] / 2)
for a in (45, 135, 225, 315):                    # quadripod struts, shadow from rim to panel
    t = np.radians(a)
    along = X * np.cos(t) + Y * np.sin(t)
    across = -X * np.sin(t) + Y * np.cos(t)
    SHADOW |= (np.abs(across) < STRUT_W / 2) & (along > 0)
APER = ON & ~SHADOW


def element_aperture_fields(f, dz=0.0):
    """Aperture field of each feed element on the plane z = f.  Returns (64, Nx, Ny) complex and the
    fraction of each element's power that hits the dish (spillover efficiency)."""
    Z = R2 / (4 * f)
    out = np.zeros((64,) + X.shape, complex)
    spill = np.zeros(64)
    for n, (ex, ey) in enumerate(FEED):
        dx, dy, dzz = X - ex, Y - ey, Z - (f + dz)
        d = np.sqrt(dx ** 2 + dy ** 2 + dzz ** 2)
        cos_t = np.clip(-dzz / d, 0, 1)                 # angle from the element's boresight (-z)
        amp = cos_t ** Q / d
        # projected area of the dish cell seen from the element -> power intercepted
        dA = STEP * STEP * np.sqrt(1 + R2 / (4 * f * f))           # surface area element
        nz = 1 / np.sqrt(1 + R2 / (4 * f * f))
        nvec_dot = (-(X / (2 * f)) * dx - (Y / (2 * f)) * dy + dzz) * nz / d
        spill[n] = np.sum((cos_t ** (2 * Q) / d ** 2 * np.abs(nvec_dot) * dA)[ON]) / (2 * np.pi / (2 * Q + 1))
        L = d + (f - Z)                                 # element -> dish -> aperture plane
        # aperture power density ~ amp^2 * (solid angle per aperture area); keep amplitude ~ cos^q / d
        out[n] = np.where(APER, amp * np.exp(-1j * K0 * L), 0)
    return out, spill


def far_fields(ap, uu, vv):
    Ex = np.exp(1j * K0 * np.outer(uu, ax_))            # (Nu, Nx)
    Ey = np.exp(1j * K0 * np.outer(ax_, vv))            # (Ny, Nv)
    return np.einsum('ux,nxy,yv->nuv', Ex, ap, Ey, optimize=True) * STEP * STEP


def design(f_over_d):
    f = f_over_d * D
    ap, spill = element_aperture_fields(f)
    uu = np.linspace(-0.25, 0.25, 121)
    F = far_fields(ap, uu, uu)                          # (64, Nu, Nv)
    G = np.sum(np.abs(F) ** 2, 0)                       # staring gain map (relative)
    # absolute scale: aperture efficiency of the central-element-group at boresight
    i0 = len(uu) // 2
    w = np.conj(F[:, i0, i0]); w /= np.linalg.norm(w)
    apc = np.tensordot(w, ap, 1)
    eta_taper = np.abs(apc[APER].sum()) ** 2 / (APER.sum() * np.sum(np.abs(apc[APER]) ** 2))
    eta_block = APER.sum() / ON.sum()
    eta_spill = float(np.clip(np.mean(spill), 0, 1))
    eta = eta_taper * eta_block * eta_spill * 0.9        # 0.9: surface, mismatch, mesh, misc
    g0 = 10 * np.log10(eta * (np.pi * D / LAM) ** 2)
    Gdb = g0 + 10 * np.log10(G / G[i0, i0])
    return dict(f=f, uu=uu, F=F, G=Gdb, g0=g0, eta=eta, eta_taper=eta_taper, eta_block=eta_block,
                eta_spill=eta_spill, edge_half_angle=np.degrees(2 * np.arctan(1 / (4 * f_over_d))))


def beam_cut(F, uu, iu, iv):
    w = np.conj(F[:, iu, iv]); w /= np.linalg.norm(w)
    P = np.abs(np.tensordot(w, F, 1)) ** 2
    return 10 * np.log10(P / P.max())


def hpbw_deg(cut, uu):
    i = int(np.argmax(cut)); lo = hi = i
    while lo > 0 and cut[lo - 1] >= -3: lo -= 1
    while hi < len(cut) - 1 and cut[hi + 1] >= -3: hi += 1
    return float(np.degrees(np.arcsin(uu[hi]) - np.arcsin(uu[lo])))


def main():
    os.makedirs(OUT, exist_ok=True)
    designs = {fd: design(fd) for fd in (0.30, 0.35, 0.40, 0.50)}
    summary = {}
    for fd, d in designs.items():
        uu, G = d['uu'], d['G']
        i0 = len(uu) // 2
        fov = G >= d['g0'] - 3
        az = np.degrees(np.arcsin(uu))
        fov_az = az[fov[:, i0]]; fov_el = az[fov[i0, :]]
        summary[fd] = dict(focal_length_m=d['f'], dish_depth_m=(D / 2) ** 2 / (4 * d['f']),
                           edge_half_angle_deg=d['edge_half_angle'], boresight_gain_dbi=d['g0'],
                           aperture_efficiency=d['eta'], taper=d['eta_taper'], blockage=d['eta_block'],
                           spillover=d['eta_spill'],
                           fov_3db_az_deg=[float(fov_az.min()), float(fov_az.max())],
                           fov_3db_el_deg=[float(fov_el.min()), float(fov_el.max())],
                           fov_3db_solid_deg2=float(fov.sum() * np.degrees(uu[1] - uu[0]) ** 2))
        print(f'f/D {fd:.2f}: f {d["f"]:.2f} m, gain {d["g0"]:.1f} dBi (eff {d["eta"]:.2f}: taper {d["eta_taper"]:.2f}'
              f' block {d["eta_block"]:.2f} spill {d["eta_spill"]:.2f}), -3 dB FoV az {fov_az.min():.1f}..{fov_az.max():.1f}'
              f' el {fov_el.min():.1f}..{fov_el.max():.1f} deg', flush=True)
    # pick the design with the largest field of view whose boresight efficiency is still >= 0.6 (f/D 0.35 is also common on 3 m TVRO dishes)
    best = max((fd for fd in designs if summary[fd]['aperture_efficiency'] >= 0.6),
               key=lambda fd: summary[fd]['fov_3db_solid_deg2'])
    d = designs[best]; uu = d['uu']; i0 = len(uu) // 2; az = np.degrees(np.arcsin(uu))
    cuts = {}
    for ang in (0.0, 2.0, 4.0, 6.0):
        iu = int(np.argmin(np.abs(az - ang)))
        cut = beam_cut(d['F'], uu, iu, i0)[:, i0]
        cuts[ang] = (cut + d['G'][iu, i0] - d['g0'], hpbw_deg(cut, uu))
    summary['chosen_f_over_d'] = best
    summary['beamwidth_deg'] = {str(k): v[1] for k, v in cuts.items()}
    summary['spot_at_2km_m'] = {str(k): 2000 * np.radians(v[1]) for k, v in cuts.items()}
    summary['d64_alone_gain_dbi'] = float(10 * np.log10(64) + 5.0)
    json.dump(summary, open(os.path.join(OUT, 'dish_summary.json'), 'w'), indent=1, default=float)

    fig, ax = plt.subplots(1, 3, figsize=(17, 5))
    for fd, dd in designs.items():
        ax[0].plot(az, dd['G'][:, i0], lw=2, label=f'f/D {fd:.2f} (f = {dd["f"]:.2f} m)')
    ax[0].axhline(summary['d64_alone_gain_dbi'], color='grey', ls='--', lw=1)
    ax[0].text(-13.5, summary['d64_alone_gain_dbi'] + 0.5, 'D64 panel alone', fontsize=8, color='grey')
    ax[0].set_xlabel('phone azimuth (deg)'); ax[0].set_ylabel('staring gain (dBi)')
    ax[0].set_title('Gain towards the phone vs its direction'); ax[0].grid(alpha=0.3); ax[0].legend(fontsize=8)
    for ang, (cut, bw) in cuts.items():
        ax[1].plot(az, cut, lw=1.6, label=f'phone at {ang:.0f}°: beam {bw:.2f}° = {2000 * np.radians(bw):.0f} m at 2 km')
    ax[1].set_ylim(-35, 1); ax[1].set_xlim(-10, 12); ax[1].grid(alpha=0.3); ax[1].legend(fontsize=8)
    ax[1].set_xlabel('azimuth (deg)'); ax[1].set_ylabel('dB re. boresight peak')
    ax[1].set_title(f'Staring patterns, f/D {best:.2f}')
    im = ax[2].imshow(d['G'].T, origin='lower', extent=[az[0], az[-1], az[0], az[-1]], cmap='viridis',
                      vmin=d['g0'] - 12, vmax=d['g0'])
    ax[2].contour(az, az, d['G'].T, levels=[d['g0'] - 3], colors='w', linewidths=1.5)
    ax[2].set_xlabel('azimuth (deg)'); ax[2].set_ylabel('elevation (deg)')
    ax[2].set_title(f'Field of view (white: -3 dB), f/D {best:.2f}')
    fig.colorbar(im, ax=ax[2], label='dBi')
    fig.suptitle('3 m prime-focus dish with the D64 as a 64-channel digital focal-plane feed, 3.55 GHz')
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'dish_patterns.png'), dpi=120); plt.close(fig)
    print('chosen f/D', best, json.dumps({k: summary[k] for k in ('beamwidth_deg', 'spot_at_2km_m')}, default=float))


if __name__ == '__main__':
    main()
