"""
n78 feed antenna optimisation: probe-fed air-dielectric patch over a ground plane.

Each design is one full-wave FDTD run (fdtd.patch_s11). Designs are evaluated in
parallel (one process per design) and appended to results/patch_runs.jsonl.

Goal: S11 <= -10 dB over 5G NR band n78 (3.3-3.8 GHz).
Usage:  python opt_patch.py '[{"L":33,"W":44,"h":8,"feed":-8}, ...]'   (mm)
        python opt_patch.py --monopole 20
"""
import json, sys, os, time
import numpy as np
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'results', 'patch_runs.jsonl')
FREQS = np.linspace(2.8e9, 4.4e9, 161)
BAND = (3.3e9, 3.8e9)


def score(s11db):
    m = (FREQS >= BAND[0]) & (FREQS <= BAND[1])
    return float(np.max(s11db[m]))          # worst in-band S11 (dB): lower is better


def evaluate(p):
    from fdtd import patch_s11, monopole_s11
    t = time.time()
    if p.get('monopole'):
        S, Z = monopole_s11(p['monopole'] * 1e-3, FREQS)
    else:
        S, Z = patch_s11(p['L'] * 1e-3, p['W'] * 1e-3, p['h'] * 1e-3, p['feed'] * 1e-3, FREQS,
                         pad=p.get('pad', 0) * 1e-3, cap_gap=p.get('gap', 0) * 1e-3, steps=int(8e-9 / 1.886e-12))
    db = 20 * np.log10(np.abs(S) + 1e-12)
    r = dict(params=p, freqs=FREQS.tolist(), s11_db=db.tolist(), z_re=Z.real.tolist(),
             z_im=Z.imag.tolist(), worst_in_band_db=score(db),
             f_min_db=float(FREQS[np.argmin(db)]), min_db=float(db.min()), seconds=time.time() - t)
    with open(OUT, 'a') as fh:
        fh.write(json.dumps(r) + '\n')
    return r


if __name__ == '__main__':
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    if sys.argv[1] == '--monopole':
        jobs = [dict(monopole=float(sys.argv[2]))]
    else:
        jobs = json.loads(sys.argv[1])
    with Pool(min(len(jobs), int(os.environ.get('WORKERS', 4)))) as pool:
        for r in pool.imap_unordered(evaluate, jobs):
            print(json.dumps({k: r[k] for k in ('params', 'worst_in_band_db', 'f_min_db', 'min_db', 'seconds')}), flush=True)
