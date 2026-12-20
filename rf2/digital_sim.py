"""
HoloStare-D64 simulation: a radio at every element, staring at many phones at once.

Same propagation model as rf2/staring_sim.py (exact spherical waves per element and subband,
urban scatterers), plus:
  * receive noise figure 3.3 dB: two QPL9547 stages (~36 dB) ahead of an RFSoC ADC with a ~25 dB
    noise figure (one stage would give ~10 dB)
  * SRS: 23 dBm per phone, 4 symbols, each phone on its own comb (orthogonal, all at once)
  * per-channel TX and RX gain/phase spread, calibrated to 0.3 dB / 3 deg residual
  * timing advance gives coarse range (+-39 m); the band gives the fine range
  * downlink 17 dBm per element, regularised ZF per subband; phone NF 7 dB
The DSP is control/stare_digital.py, the code the back end runs.

Outputs results/d64_multiuser.png, d64_4d.png, d64_summary.json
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
sys.path.insert(0, HERE)
import stare_digital as D  # noqa: E402
import staring_sim as S    # noqa: E402

OUT = S.OUT
KB, T0, BW = S.KB, S.T0, S.BW
NF_SYS = 10 * np.log10(10 ** 0.3 + (10 ** 0.06 - 1) / 10 ** 1.6 + (10 ** 2.5 - 1) / 10 ** 3.4)
T_SRS = 4 * 33.3e-6
N_UE = KB * T0 * 10 ** (S.NF_UE / 10) * BW
P_TOT = 64 * S.P_CH


def cn(rng, *shape):
    return (rng.normal(size=shape) + 1j * rng.normal(size=shape)) / np.sqrt(2)


class Radios:
    """per-channel TX/RX complex gain after calibration (the raw spread is calibrated out)."""

    def __init__(self, rng, residual_db=0.3, residual_deg=3.0):
        e = lambda: 10 ** (rng.normal(0, residual_db, 64) / 20) * np.exp(1j * np.radians(rng.normal(0, residual_deg, 64)))
        self.rx, self.tx = e(), e()


def sound(g, radios, rng, K):
    """measured uplink channel of one phone: g (64, K) true -> h_hat (64, K)."""
    sig2 = KB * T0 * 10 ** (NF_SYS / 10) * K / T_SRS / S.P_UE        # per element, per subband
    return radios.rx[:, None] * g + cn(rng, *g.shape) * np.sqrt(sig2)


def rate(sinr_db):
    return 0.75 * BW * np.minimum(np.log2(1 + 10 ** (np.asarray(sinr_db) / 10)), 7.4) / 1e6


def downlink(G, Hh, radios):
    """G: list of true (64, K), Hh: list of estimates. Simultaneous RZF to all phones.
    Returns per-phone SINR (dB, band average of linear SINR -> dB per subband averaged rate)."""
    U, K = len(G), G[0].shape[1]
    alpha = U * N_UE / P_TOT
    rates = np.zeros(U)
    sinr_all = np.zeros((U, K))
    for f in range(K):
        Hest = np.array([h[:, f] for h in Hh])                       # (U, 64)
        W = D.rzf(Hest, alpha)
        Htrue = np.array([g[:, f] * radios.tx for g in G])           # what the phones really see
        Rx = Htrue @ W                                               # (U, U)
        sig = S.P_CH * np.abs(np.diag(Rx)) ** 2
        intf = S.P_CH * (np.sum(np.abs(Rx) ** 2, 1) - np.abs(np.diag(Rx)) ** 2)
        sinr_all[:, f] = 10 * np.log10(sig / (intf + N_UE))
    for u in range(U):
        rates[u] = np.mean(rate(sinr_all[u]))
    return sinr_all.mean(1), rates


def single_snr(g, h, radios):
    """one phone alone, per-subband conjugate on every element (the D64 single-user case)."""
    r = np.sum(D.mrt(h) * radios.tx[:, None] * g, 0)
    return 10 * np.log10(S.P_CH * np.mean(np.abs(r) ** 2) / N_UE)


def drop_users(rng, U, f, dmin=50, dmax=2000):
    scenes, G = [], []
    for u in range(U):
        d = np.exp(rng.uniform(np.log(dmin), np.log(dmax)))
        kind = ['urban_los', 'urban_nlos'][u % 2]
        sc = S.make_scene(kind, d, rng, az=rng.uniform(-60, 60), el=rng.uniform(-10, 0))
        scenes.append(sc)
        G.append(S.channel(sc, sc['user'], f)[0])
    return scenes, G


# ---------------------------------------------------------------------------------- studies
def study_multiuser(rng, trials=6):
    """sum throughput vs number of phones: D64 (all at once) vs M64 (analog, one at a time)."""
    f = S.freqs(32)
    Us = [1, 2, 4, 8, 12, 16]
    out = {k: [] for k in ('d64_sum', 'm64_sum', 'd64_min_user', 'd64_median_sinr', 'd64_fair_sum', 'd64_fair_min_user', 'groups')}
    for U in Us:
        acc = {k: [] for k in out}
        for _ in range(trials):
            scenes, G = drop_users(rng, U, f)
            radios = Radios(rng)
            Hh = [sound(g, radios, rng, len(f)) for g in G]
            sinr, rates = downlink(G, Hh, radios)
            groups = D.schedule(Hh, 8, 0.6)
            fair = np.zeros(U)
            for g in groups:
                fair[g] = downlink([G[i] for i in g], [Hh[i] for i in g], radios)[1] / len(groups)
            acc['d64_fair_sum'].append(fair.sum())
            acc['d64_fair_min_user'].append(fair.min())
            acc['groups'].append(len(groups))
            hw = S.Hardware(rng)
            m64 = []
            for sc in scenes:                                        # analog staring, TDM
                gh = S.sound(sc, hw, rng, S.best_codebook(sc, hw, f), f)
                m64.append(float(np.mean(rate(S.dl_snr_db(sc, hw, S.stare.stare_codes(gh), f)))))
            acc['d64_sum'].append(rates.sum())
            acc['m64_sum'].append(np.mean(m64))                     # each phone gets 1/U of the time
            acc['d64_min_user'].append(rates.min())
            acc['d64_median_sinr'].append(np.median(sinr))
        for k in out:
            out[k].append(float(np.median(acc[k])))
        print(f'{U:2d} phones: D64 all-at-once {out["d64_sum"][-1]:6.0f} Mb/s (worst {out["d64_min_user"][-1]:4.0f}),'
              f' D64 groups of 8 {out["d64_fair_sum"][-1]:6.0f} (worst {out["d64_fair_min_user"][-1]:4.0f}),'
              f' M64 sum {out["m64_sum"][-1]:5.0f} Mb/s', flush=True)
    return Us, out


def study_same_direction(rng):
    """two phones, same azimuth/elevation, 1950 m and 2000 m."""
    f = S.freqs(32)
    res = {}
    for kind in ('los', 'urban_los', 'urban_nlos'):
        r = {'together': [], 'alone': [], 'corr': []}
        for _ in range(6):
            city = S.make_scene(kind, 1975.0, rng)
            A = dict(city, user=S.direction(1950.0, 20, -3))
            B = dict(city, user=S.direction(2000.0, 20, -3))
            G = [S.channel(s, s['user'], f)[0] for s in (A, B)]
            radios = Radios(rng)
            Hh = [sound(g, radios, rng, len(f)) for g in G]
            _, rates = downlink(G, Hh, radios)
            alone = [np.mean(rate(single_snr(g, h, radios))) for g, h in zip(G, Hh)]
            r['together'].append(rates.sum())
            r['alone'].append(np.mean(alone))                        # time/frequency sharing
            r['corr'].append(np.mean([abs(np.vdot(G[0][:, k], G[1][:, k])) / np.linalg.norm(G[0][:, k]) /
                                      np.linalg.norm(G[1][:, k]) for k in range(len(f))]))
        res[kind] = {k: float(np.median(v)) for k, v in r.items()}
        print(f'same direction, {kind:10s}: corr {res[kind]["corr"]:.3f}  both at once {res[kind]["together"]:5.0f} Mb/s'
              f'  shared {res[kind]["alone"]:5.0f} Mb/s', flush=True)
    return res


def study_4d(rng, U=8, T=10.0, dt=0.1):
    """all phones located and tracked from every sounding, at the same time."""
    f = S.freqs(64)
    radios = Radios(rng)
    users = []
    for u in range(U):
        d = rng.uniform(150, 2000)
        az = rng.uniform(-55, 55)
        sc = S.make_scene(['urban_los', 'los'][u % 2], d, rng, az=az, el=rng.uniform(-6, -1))
        sc['scat'] = sc['scat'] - sc['user']                         # local scatterers move with the phone
        heading = rng.uniform(0, 2 * np.pi)
        speed = [1.5, 14.0, 25.0][u % 3]
        users.append(dict(sc=sc, p0=sc['user'].copy(), vel=speed * np.array([np.cos(heading), 0, np.sin(heading)])))
    ts = np.arange(0, T, dt)
    truth = np.zeros((U, len(ts), 3))
    est = np.zeros_like(truth)
    raw_err = np.zeros((U, len(ts), 3))
    tracks = [None] * U
    for i, t in enumerate(ts):
        for u, us in enumerate(users):
            p = us['p0'] + us['vel'] * t
            sc = dict(us['sc'], user=p, scat=us['sc']['scat'] + p)
            g = S.channel(sc, p, f)[0]
            h = sound(g, radios, rng, len(f))
            ta = np.linalg.norm(p) + rng.uniform(-39, 39)            # NR timing advance granularity ~78 m
            fix = D.locate(h, f, ta)
            raw_err[u, i] = fix['pos'] - p
            if tracks[u] is None:
                tracks[u] = D.Track(fix['pos'], t)
                est[u, i] = fix['pos']
            else:
                est[u, i] = tracks[u].update(fix['pos'], t)
            truth[u, i] = p
    rng_true = np.linalg.norm(truth, axis=2)
    snap = []                    # one snapshot for the image: 1024 tones (unambiguous range ~3 km)
    fi = S.freqs(1024)
    for us in users:
        sc = dict(us['sc'], user=us['p0'], scat=us['sc']['scat'] + us['p0'])
        snap.append(sound(S.channel(sc, us['p0'], fi)[0], radios, rng, len(fi)))
    return ts, truth, est, raw_err, snap, fi, rng_true


def angle_range_image(snap, f, az, ra):
    img = np.zeros((len(az), len(ra)))
    E = np.exp(2j * np.pi * np.outer(ra, f) / S.C0)
    for h in snap:
        for i, a in enumerate(az):
            uvec = S.direction(1.0, a, -3.5)
            bf = np.sum(h * np.exp(-2j * np.pi * np.outer(S.P @ uvec, f) / S.C0), 0)
            img[i] += np.abs(E @ bf) ** 2 / np.sum(np.abs(h) ** 2)
    return img


def main():
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(11)
    t0 = time.time()
    print(f'system noise figure {NF_SYS:.2f} dB')
    cache = os.path.join(OUT, 'd64_summary.json')
    if os.path.exists(cache) and '--fresh' not in sys.argv:
        old = json.load(open(cache))
        Us, mu, same = old['phones'], old['multiuser'], old['same_direction']
        rng = np.random.default_rng(12)
    else:
        Us, mu = study_multiuser(rng)
        same = study_same_direction(rng)
    ts, truth, est, raw_err, snap, f, rng_true = study_4d(rng)

    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    ax[0].plot(Us, np.array(mu['d64_sum']) / 1000, 'o-', color='#0ea5e9', lw=2, label='HoloStare-D64: all phones at once')
    ax[0].plot(Us, np.array(mu['d64_fair_sum']) / 1000, 'D-', color='#22c55e', lw=1.5, label='HoloStare-D64: groups of ≤ 8 taking turns (fairer)')
    ax[0].plot(Us, np.array(mu['m64_sum']) / 1000, 's--', color='#a855f7', label='HoloStare-M64 (analog): one phone per slot')
    ax[0].set(xlabel='phones served', ylabel='total downlink throughput (Gb/s, 100 MHz)',
              title='Staring at every phone simultaneously (50 m – 2 km, urban)')
    ax[0].grid(alpha=0.3); ax[0].legend(loc='upper left', fontsize=9)
    for i, U in enumerate(Us):
        ax[0].annotate(f'{mu["d64_min_user"][i]:.0f}', (U, mu['d64_sum'][i] / 1000), textcoords='offset points',
                       xytext=(0, 8), ha='center', fontsize=8, color='#0369a1')
        ax[0].annotate(f'{mu["d64_fair_min_user"][i]:.0f}', (U, mu['d64_fair_sum'][i] / 1000), textcoords='offset points',
                       xytext=(0, -13), ha='center', fontsize=8, color='#15803d')
    ax[0].text(0.98, 0.03, 'numbers: weakest phone, Mb/s', transform=ax[0].transAxes, ha='right', fontsize=8, color='#334155')
    kinds = list(same)
    x = np.arange(len(kinds))
    ax[1].bar(x - 0.2, [same[k]['together'] for k in kinds], 0.4, color='#0ea5e9', label='both at once (same slot, same subcarriers)')
    ax[1].bar(x + 0.2, [same[k]['alone'] for k in kinds], 0.4, color='#94a3b8', label='sharing slots / subcarriers')
    ax[1].set_xticks(x, [f'{k.replace("_", " ")}\ncorr {same[k]["corr"]:.2f}' for k in kinds])
    ax[1].set(ylabel='total throughput, two phones (Mb/s)', title='Two phones in the same direction, 1950 m and 2000 m')
    ax[1].grid(alpha=0.3, axis='y'); ax[1].legend(fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'd64_multiuser.png'), dpi=130); plt.close(fig)

    fig, ax = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={'width_ratios': [1.15, 1]})
    az = np.arange(-70, 70.01, 0.5)
    ra = np.arange(0, 2200, 2.0)
    img = angle_range_image(snap, f, az, ra)
    im = ax[0].pcolormesh(ra, az, 10 * np.log10(img / img.max()), vmin=-25, vmax=0, cmap='magma', shading='auto')
    ax[0].plot(rng_true[:, 0], np.degrees(np.arctan2(truth[:, 0, 0], truth[:, 0, 2])), 'o', mfc='none', mec='#22d3ee', ms=12)
    ax[0].set(xlabel='range (m)', ylabel='azimuth (deg)', title=f'One sounding: all {len(snap)} phones at once (cyan: truth)')
    fig.colorbar(im, ax=ax[0], label='dB')
    for u in range(len(truth)):
        ax[1].plot(truth[u, :, 0], truth[u, :, 2], '-', color='#94a3b8', lw=3, alpha=0.6)
        ax[1].plot(est[u, :, 0], est[u, :, 2], '-', lw=1.2)
        ax[1].plot(*truth[u, -1, [0, 2]], 'k.', ms=6)
    ax[1].plot(0, 0, 's', color='k'); ax[1].annotate('panel', (0, 0), xytext=(8, -4), textcoords='offset points')
    ax[1].set(xlabel='x (m)', ylabel='distance in front of the panel, z (m)', aspect='equal',
              title='10 s of tracking: grey = truth, colour = estimate')
    ax[1].grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'd64_4d.png'), dpi=130); plt.close(fig)

    err_t = np.linalg.norm(est[:, 5:] - truth[:, 5:], axis=2)
    rel_err = np.linalg.norm(raw_err, axis=2).ravel()
    rng_err = np.abs(np.linalg.norm(truth + raw_err, axis=2) - rng_true).ravel()
    summ = dict(system_nf_db=float(NF_SYS), phones=Us, multiuser=mu, same_direction=same,
                four_d=dict(range_error_rms_m=float(np.sqrt(np.mean(rng_err ** 2))),
                            range_error_median_m=float(np.median(rng_err)), range_error_p95_m=float(np.percentile(rng_err, 95)),
                            position_error_p95_m=float(np.percentile(rel_err, 95)),
                            position_error_median_m=float(np.median(rel_err)),
                            tracked_error_median_m=float(np.median(err_t)),
                            angle_note='cross-range error grows with distance: ~ range x angle error'),
                runtime_s=round(time.time() - t0, 1))
    json.dump(summ, open(os.path.join(OUT, 'd64_summary.json'), 'w'), indent=1)
    print(json.dumps(summ['four_d'], indent=1), summ['runtime_s'])


if __name__ == '__main__':
    main()
