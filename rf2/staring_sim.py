"""
HoloStare-M64 staring simulation: 30 m .. 5 km, line of sight and urban multipath.

What is modelled (everything per element, per subcarrier, per frame):
  * exact spherical-wave propagation from every element to the user and to every scatterer
    (no far-field approximation), element gain 4*pi*A/lambda^2*cos(theta)
  * scenarios: LoS; urban LoS (Rician K = 6 dB, 24 scatterers around the user);
    urban NLoS (no direct path, 20 dB excess loss, local cluster + 4 building reflections)
  * uplink pilot 23 dBm, 100 MHz; per-element LNA NF 3 dB; receiver NF 6 dB after a chain gain
    of 10 dB; 73 sounding frames of 71.4 us (2 OFDM symbols at 30 kHz SCS)
  * HMC648A errors (3 deg / 0.5 dB rms per state), random raw TX and RX chain phases, factory
    calibration to the 6-bit grid with 3 deg measurement error
  * user motion during the sounding (Doppler) and between soundings
  * downlink 17 dBm per channel, UE NF 7 dB over 100 MHz

The sounding/estimation/weight code is control/stare.py, the same file the controller runs.
Outputs: results/m64_staring_range.png, m64_staring_tracking.png, m64_staring_4d.png,
         results/m64_staring_summary.json
"""
import json
import os
import sys
import time

import numpy as np
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'control'))
import stare  # noqa: E402

OUT = os.path.join(HERE, 'results')
C0, F0, BW = 299792458.0, 3.55e9, 100e6
LAM0 = C0 / F0
N, DX, DY, NE = 8, 0.042, 0.046, 64
KB, T0 = 1.380649e-23, 290.0
dBm = lambda x: 10 ** (x / 10) * 1e-3
P_UE, P_CH = dBm(23), dBm(17)
NF_LNA, NF_RX, G_CHAIN, NF_UE = 3, 6, 10, 7
TF = 71.4e-6
PS_RMS, PS_AMP, CAL_ERR = 3.0, 0.5, 3.0

r_, c_ = np.divmod(np.arange(NE), N)
P = np.stack([(c_ - 3.5) * DX, (3.5 - r_) * DY, np.zeros(NE)], 1)


def freqs(K):
    return F0 + (np.arange(K) - K / 2 + 0.5) * BW / K


def elem_amp(u):
    return np.sqrt(4 * np.pi * DX * DY / LAM0 ** 2 * np.clip(u[..., 2], 0, None))


def direction(d, az, el):
    a, e = np.radians(az), np.radians(el)
    return d * np.array([np.sin(a) * np.cos(e), np.sin(e), np.cos(a) * np.cos(e)])


# ------------------------------------------------------------------------------------ scene
def make_scene(kind, d, rng, az=20.0, el=-3.0, extra=None):
    u = direction(d, az, el)
    sc = dict(user=u, los=kind != 'urban_nlos', los_amp=1.0, scat=np.zeros((0, 3)), alpha=np.zeros(0, complex))
    if kind == 'los':
        return sc
    S = 24
    ang = rng.uniform(0, 2 * np.pi, S)
    rad = rng.uniform(15, 80, S)
    loc = u + np.stack([rad * np.cos(ang), rng.uniform(-2, 18, S), rad * np.sin(ang)], 1)
    a = (rng.normal(size=S) + 1j * rng.normal(size=S)) / np.sqrt(2)
    a *= 1 / np.sqrt(np.sum(np.abs(a) ** 2))
    if kind == 'urban_los':
        a *= 10 ** (-6 / 20)                            # Rician K = 6 dB
        pos = loc
    else:
        far = np.array([direction(rng.uniform(150, 600), az + rng.uniform(-45, 45), rng.uniform(-5, 10))
                        for _ in range(4)])
        b = (rng.normal(size=4) + 1j * rng.normal(size=4)) / np.sqrt(2)
        b *= np.sqrt(0.3 / np.sum(np.abs(b) ** 2))
        pos, a = np.vstack([loc, far]), np.concatenate([a, b]) * 10 ** (-20 / 20)
    sc['scat'], sc['alpha'] = pos, a
    return sc


def channel(sc, upos, f):
    """upos (T,3) -> g (T, 64, K): complex amplitude, |g|^2 = element-to-user power gain (UE 0 dBi)."""
    upos = np.atleast_2d(upos)
    kf = 2 * np.pi * f / C0
    g = np.zeros((len(upos), NE, len(f)), complex)
    if sc['los']:
        v = upos[:, None, :] - P[None]
        r = np.linalg.norm(v, axis=-1)
        a = sc['los_amp'] * elem_amp(v / r[..., None]) * LAM0 / (4 * np.pi * r)
        g += a[..., None] * np.exp(-1j * r[..., None] * kf)
    for s, al in zip(sc['scat'], sc['alpha']):
        v1 = s - P
        d1 = np.linalg.norm(v1, axis=1)
        d2 = np.linalg.norm(upos - s, axis=1)
        L = d1[None, :] + d2[:, None]
        a = al * elem_amp(v1 / d1[:, None])[None, :] * LAM0 / (4 * np.pi * L)
        g += a[..., None] * np.exp(-1j * L[..., None] * kf)
    return g


# --------------------------------------------------------------------------------- hardware
class Hardware:
    def __init__(self, rng, calibrated=True):
        self.pe = np.radians(rng.normal(0, PS_RMS, (NE, 64)))
        self.ae = 10 ** (rng.normal(0, PS_AMP, (NE, 64)) / 20)
        self.r = 10 ** (rng.normal(0, 1, NE) / 20) * np.exp(1j * rng.uniform(0, 2 * np.pi, NE))
        self.t = 10 ** (rng.normal(0, 1, NE) / 20) * np.exp(1j * rng.uniform(0, 2 * np.pi, NE))
        if calibrated:   # factory calibration: measured chain phase, rounded to the 6-bit grid
            err = lambda: np.radians(rng.normal(0, CAL_ERR, NE))
            self.cal_rx = stare.to_codes(-np.angle(self.r) + err())
            self.cal_tx = stare.to_codes(-np.angle(self.t) + err())
        else:
            self.cal_rx = self.cal_tx = np.zeros(NE, int)

    def ps(self, codes):
        c = np.asarray(codes, int) % 64
        n = np.broadcast_to(np.arange(NE), c.shape)
        return self.ae[n, c] * np.exp(1j * (2 * np.pi * c / 64 + self.pe[n, c]))

    def rx(self, codes):
        return self.r * self.ps(np.asarray(codes) + self.cal_rx)

    def tx(self, codes):
        return self.t * self.ps(np.asarray(codes) + self.cal_tx)


def cn(rng, *shape):
    return (rng.normal(size=shape) + 1j * rng.normal(size=shape)) / np.sqrt(2)


def sound(sc, hw, rng, ref_codes, f, t0=0.0, vel=np.zeros(3), mode='hadamard'):
    """Run one uplink sounding.  Returns g_hat (64, K) [RX-calibrated per-element channel]."""
    y = measure(sc, hw, rng, ref_codes, f, t0, vel, mode)
    if mode == 'hadamard':
        gh, _ = stare.estimate_channel(y, *stare.sounding_plan(ref_codes)[1:])
        return gh * np.sqrt(NE) / np.sqrt(P_UE)
    return y * np.sqrt(NE) / np.sqrt(P_UE)


def measure(sc, hw, rng, ref_codes, f, t0=0.0, vel=np.zeros(3), mode='hadamard'):
    """What the receiver on the RF port sees: pilot amplitude per frame and subcarrier (frames, K)."""
    K = len(f)
    if mode == 'hadamard':
        codes, is_ref, row = stare.sounding_plan(ref_codes)
        on = np.ones(codes.shape)
    else:                                   # one element at a time, the rest muted
        codes = np.tile(np.asarray(ref_codes) % 64, (NE, 1)) * 0
        on = np.eye(NE)
    t = t0 + np.arange(len(codes)) * TF
    g = channel(sc, sc['user'] + (t - t0)[:, None] * vel, f)
    s = np.sqrt(P_UE) * g
    nl = KB * T0 * 10 ** (NF_LNA / 10) * K / TF               # per element, per subcarrier
    nout = KB * T0 * 10 ** (NF_RX / 10) * K / TF / 10 ** (G_CHAIN / 10)
    W = hw.rx(codes) * on
    y = np.einsum('fn,fnk->fk', W, s + cn(rng, *s.shape) * np.sqrt(nl)) / np.sqrt(NE)
    y += cn(rng, *y.shape) * np.sqrt(nout)
    return y


def dl_snr_db(sc, hw, codes, f, upos=None):
    g = channel(sc, sc['user'] if upos is None else upos, f)[0]
    r = hw.tx(codes) @ g
    pn = KB * T0 * 10 ** (NF_UE / 10) * BW
    return 10 * np.log10(P_CH * np.mean(np.abs(r) ** 2) / pn)


def ideal_snr_db(sc, f, upos=None):
    g = channel(sc, sc['user'] if upos is None else upos, f)[0]
    pn = KB * T0 * 10 ** (NF_UE / 10) * BW
    return 10 * np.log10(P_CH * np.mean(np.sum(np.abs(g), 0) ** 2) / pn)


UV = [(u, v) for u in np.linspace(-0.9375, 0.9375, 16) for v in np.linspace(-0.9375, 0.9375, 16) if u * u + v * v < 1]
CODEBOOK = np.array([stare.to_codes(-2 * np.pi / LAM0 * (P[:, 0] * u + P[:, 1] * v)) for u, v in UV])


def best_codebook(sc, hw, f, upos=None):
    """conventional 5G beam management: best of a 16 x 16 DFT beam grid (genie selection)."""
    g = channel(sc, sc['user'] if upos is None else upos, f)[0]
    W = np.array([hw.tx(c) for c in CODEBOOK])
    p = np.mean(np.abs(W @ g) ** 2, 1)
    return CODEBOOK[np.argmax(p)]


def nmse_db(gh, sc, hw, f):
    g = channel(sc, sc['user'], f)[0] * hw.r[:, None] * np.exp(1j * 2 * np.pi * hw.cal_rx / 64)[:, None]
    a = np.vdot(gh, g) / np.vdot(gh, gh)                   # ignore the common complex scale
    return 10 * np.log10(np.sum(np.abs(a * gh - g) ** 2) / np.sum(np.abs(g) ** 2))


def shannon_mbps(snr_db):
    se = np.minimum(np.log2(1 + 10 ** (np.asarray(snr_db) / 10)), 7.4)   # 256-QAM cap
    return 0.75 * BW * se / 1e6                                            # 75 % DL share/overheads


# --------------------------------------------------------------------------------- studies
def study_range(rng, trials=8):
    dist = [30, 100, 300, 1000, 2000, 3000, 5000]
    kinds = ['los', 'urban_los', 'urban_nlos']
    f = freqs(64)
    res = {k: {m: [] for m in ('ideal', 'stare', 'codebook', 'stare_nocal', 'nmse_had', 'nmse_seq')} for k in kinds}
    vel = np.array([1.5, 0, 0])
    for kind in kinds:
        for d in dist:
            acc = {m: [] for m in res[kind]}
            for _ in range(trials):
                sc, hw = make_scene(kind, d, rng), Hardware(rng)
                cb = best_codebook(sc, hw, f)                     # initial beam = reference frame
                gh = sound(sc, hw, rng, cb, f, vel=vel)
                acc['ideal'].append(ideal_snr_db(sc, f))
                acc['stare'].append(dl_snr_db(sc, hw, stare.stare_codes(gh), f))
                acc['codebook'].append(dl_snr_db(sc, hw, cb, f))
                acc['nmse_had'].append(nmse_db(gh, sc, hw, f))
                acc['nmse_seq'].append(nmse_db(sound(sc, hw, rng, cb, f, vel=vel, mode='seq'), sc, hw, f))
                hw0 = Hardware(rng, calibrated=False)
                acc['stare_nocal'].append(dl_snr_db(sc, hw0, stare.stare_codes(sound(sc, hw0, rng, cb, f, vel=vel)), f))
            for m in acc:
                res[kind][m].append(float(np.median(acc[m])))
            print(f'{kind:11s} {d:5d} m  ideal {res[kind]["ideal"][-1]:5.1f}  stare {res[kind]["stare"][-1]:5.1f}'
                  f'  codebook {res[kind]["codebook"][-1]:5.1f}  no-cal {res[kind]["stare_nocal"][-1]:5.1f} dB'
                  f'  NMSE had {res[kind]["nmse_had"][-1]:6.1f} seq {res[kind]["nmse_seq"][-1]:6.1f} dB', flush=True)
    return dist, res


def study_tracking(rng, d=2000.0, speed=30.0, T=20.0, period=0.020):
    """car crossing the beam at 2 km, no line of sight.  Sounded every 20 ms; the downlink is
    scored 10 ms after each sounding (half-way to the next), so stale weights count."""
    f = freqs(32)
    sc, hw = make_scene('urban_nlos', d, rng, az=0), Hardware(rng)
    sc['scat'][:24] -= sc['user']                     # local cluster travels with the car's street
    vel = np.array([1.0, 0, 0]) * speed
    ts = np.arange(0, T, period)
    out = {k: [] for k in ('ideal', 'stare', 'stare_inst', 'frozen', 'codebook')}
    trk, w = stare.Tracker(0.8), None
    for t in ts:
        up = sc['user'] + vel * t
        s2 = dict(sc, user=up, scat=np.vstack([sc['scat'][:24] + up, sc['scat'][24:]]))
        gh = sound(s2, hw, rng, best_codebook(s2, hw, f) if w is None else w, f, t0=t, vel=vel)
        w, wi = trk.update(gh), stare.stare_codes(gh)
        frozen = w if t == 0 else frozen
        cb = best_codebook(s2, hw, f)
        ue = up + vel * period / 2
        out['ideal'].append(ideal_snr_db(s2, f, ue))
        out['stare'].append(dl_snr_db(s2, hw, w, f, ue))
        out['stare_inst'].append(dl_snr_db(s2, hw, wi, f, ue))
        out['frozen'].append(dl_snr_db(s2, hw, frozen, f, ue))
        out['codebook'].append(dl_snr_db(s2, hw, cb, f, ue))
    return ts + period / 2, {k: np.array(v) for k, v in out.items()}


def backproject(gh, f, az, rng_axis, el=-3.0):
    """|sum_n sum_f g_n(f) conj(a_n(az, r, f))|^2, a = exp(-j 2 pi f (r - p_n . u)/c)."""
    img = np.zeros((len(az), len(rng_axis)))
    E = np.exp(2j * np.pi * np.outer(rng_axis, f) / C0)                       # (R, K)
    for i, a in enumerate(az):
        uvec = direction(1.0, a, el)
        bf = np.sum(gh * np.exp(-2j * np.pi * np.outer(P @ uvec, f) / C0), 0)   # (K,)
        img[i] = np.abs(E @ bf) ** 2
    return img


def study_4d(rng):
    f = freqs(128)
    hw = Hardware(rng)
    city = make_scene('urban_los', 1975.0, rng)                              # shared scatterers
    A = dict(city, user=direction(1950.0, 20, -3))
    B = dict(city, user=direction(2000.0, 20, -3))
    gA = sound(A, hw, rng, best_codebook(A, hw, f), f)
    gB = sound(B, hw, rng, best_codebook(B, hw, f), f)
    az = np.arange(-20, 60.01, 0.5)
    ra = np.arange(1900, 2050.01, 0.5)
    img = backproject(gA, f, az, ra) + backproject(gB, f, az, ra)
    hA, hB = channel(A, A['user'], f[64:65])[0, :, 0], channel(B, B['user'], f[64:65])[0, :, 0]
    corr = abs(np.vdot(hA, hB)) / np.linalg.norm(hA) / np.linalg.norm(hB)
    # range track of a user driving towards the panel at 25 m/s, sounded every 100 ms
    C = dict(city, user=direction(2040.0, 20, -3))
    vC = -25 * C['user'] / np.linalg.norm(C['user'])
    tt = np.arange(0, 3.0, 0.1)
    w = best_codebook(C, hw, f)
    track = []
    for t in tt:
        s2 = dict(C, user=C['user'] + vC * t)
        gh = sound(s2, hw, rng, w, f, t0=t, vel=vC)
        w = stare.stare_codes(gh)
        track.append(backproject(gh, f, [20.0], ra)[0])
    return az, ra, img, float(corr), tt, np.array(track)


# ------------------------------------------------------------------------------------ plots
def main():
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(7)
    t0 = time.time()
    cache = os.path.join(OUT, 'm64_staring_range.json')
    if os.path.exists(cache) and '--fresh' not in sys.argv:
        dist, res = json.load(open(cache))
    else:
        dist, res = study_range(rng)
        json.dump([dist, res], open(cache, 'w'))
    ts, tr = study_tracking(rng)
    az, ra, img, corr, tt, track = study_4d(rng)

    plt.rcParams.update({'font.size': 10})
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    col = {'los': '#0ea5e9', 'urban_los': '#a855f7', 'urban_nlos': '#f59e0b'}
    lab = {'los': 'line of sight', 'urban_los': 'urban, LoS + scatter', 'urban_nlos': 'urban, no LoS (−20 dB)'}
    for k in res:
        ax[0].plot(dist, res[k]['ideal'], ':', color=col[k], lw=1.2)
        ax[0].plot(dist, res[k]['stare'], 'o-', color=col[k], label=f'staring, {lab[k]}')
        ax[0].plot(dist, res[k]['codebook'], 's--', color=col[k], ms=4, alpha=0.6)
    ax[0].axvline(2000, color='k', lw=0.8, alpha=0.4)
    ax[0].set(xscale='log', xlabel='distance to user (m)', ylabel='downlink SNR at the phone (dB, 100 MHz)',
              title='Staring works at any distance  (dotted: ideal, dashed: best 5G beam)')
    ax[0].grid(alpha=0.3, which='both'); ax[0].legend(fontsize=8)
    for k in res:
        ax[1].plot(dist, res[k]['nmse_had'], 'o-', color=col[k], label=f'Hadamard, {lab[k]}')
        ax[1].plot(dist, res[k]['nmse_seq'], 'x--', color=col[k], alpha=0.6, label=f'one element at a time, {lab[k]}')
    ax[1].set(xscale='log', xlabel='distance to user (m)', ylabel='per-element channel error, NMSE (dB)',
              title='Measuring the wavefront through one RF port')
    ax[1].grid(alpha=0.3, which='both'); ax[1].legend(fontsize=7)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'm64_staring_range.png'), dpi=130); plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 4))
    ax.plot(ts, tr['ideal'], color='#94a3b8', lw=1, label='ideal (perfect channel, every instant)')
    ax.plot(ts, tr['stare'], color='#0ea5e9', lw=1.4, label='staring, re-measured every 20 ms (averaged covariance)')
    ax.plot(ts, tr['stare_inst'], color='#22c55e', lw=0.8, alpha=0.7, label='staring, instantaneous conjugate only')
    ax.plot(ts, tr['codebook'], color='#a855f7', lw=1, alpha=0.8, label='best 5G grid beam, re-selected every 20 ms')
    ax.plot(ts, tr['frozen'], color='#ef4444', lw=1, alpha=0.8, label='staring weights frozen at t = 0')
    ax.set(xlabel='time (s)', ylabel='downlink SNR (dB)',
           title='4th dimension: a car 2 km away, no line of sight, driving across at 30 m/s (108 km/h) for 20 s')
    ax.grid(alpha=0.3); ax.legend(fontsize=8, loc='lower left')
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'm64_staring_tracking.png'), dpi=130); plt.close(fig)

    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8), gridspec_kw={'width_ratios': [1.25, 1]})
    db = 10 * np.log10(img / img.max())
    im = ax[0].pcolormesh(ra, az, db, vmin=-30, vmax=0, cmap='magma', shading='auto')
    ax[0].set(xlabel='range (m)', ylabel='azimuth (deg)',
              title=f'Two phones at the same angle, 1950 m and 2000 m\n(channel correlation {corr:.2f}: '
                    f'one direction, separated by range)')
    fig.colorbar(im, ax=ax[0], label='dB')
    tdb = 10 * np.log10(track / track.max(1, keepdims=True))
    im = ax[1].pcolormesh(ra, tt, tdb, vmin=-30, vmax=0, cmap='magma', shading='auto')
    ax[1].set(xlabel='range (m)', ylabel='time (s)', title='Range vs time: a car driving in at 25 m/s')
    fig.colorbar(im, ax=ax[1], label='dB')
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'm64_staring_4d.png'), dpi=130); plt.close(fig)

    pk = [ra[np.argmax(row)] for row in track]
    summ = dict(distances_m=dist, results_db=res, throughput_mbps={k: [round(float(x)) for x in shannon_mbps(res[k]['stare'])] for k in res},
                tracking=dict(stare_mean_db=float(tr['stare'].mean()), stare_inst_mean_db=float(tr['stare_inst'].mean()), ideal_mean_db=float(tr['ideal'].mean()),
                              codebook_mean_db=float(tr['codebook'].mean()), frozen_mean_db=float(tr['frozen'].mean()),
                              stare_loss_p10_db=float(np.percentile(tr['ideal'] - tr['stare'], 90))),
                four_d=dict(channel_correlation_same_angle=corr, range_resolution_m=C0 / BW,
                            track_range_error_rms_m=float(np.sqrt(np.mean((np.array(pk) - (2040 - 25 * tt)) ** 2)))),
                sounding=dict(frames=73, frame_us=TF * 1e6, total_ms=73 * TF * 1e3),
                runtime_s=round(time.time() - t0, 1))
    json.dump(summ, open(os.path.join(OUT, 'm64_staring_summary.json'), 'w'), indent=1)
    print(json.dumps({k: summ[k] for k in ('tracking', 'four_d', 'throughput_mbps', 'runtime_s')}, indent=1))


if __name__ == '__main__':
    main()
