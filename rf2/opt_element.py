"""Optimise the HoloStare-M64 array element for the best worst-case *active* |S11| over 5G n78.

Element (see element.simulate_dipole): printed wide dipole, arms along y (E-plane), at height h over
the ground plane, fed by a 1:1 balun on a vertical feed card. The balun card also carries a short
high-impedance line that acts as a series inductance Ls; Ls is solved exactly for each geometry
(1-D search) because it is a post-processing step, so the FEM only explores the geometry.

Each evaluation is an EMerge FEM solve of the periodic unit cell (infinite 42 x 46 mm lattice,
broadside, exact Floquet radiation port). Global search: scipy differential evolution with
4 parallel solves.  Results: results/element_runs.jsonl, results/best_element.json
"""
import json
import os
import time
from multiprocessing import Pool

import numpy as np
from scipy.optimize import differential_evolution, minimize_scalar

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
os.makedirs(RES, exist_ok=True)
LOG = os.path.join(RES, "element_runs.jsonl")

AX, AY = 42.0, 46.0
NAMES = ["Ld", "wd", "h", "g"]
BOUNDS = [(26, 44), (3, 22), (10, 26), (0.6, 3.0)]
BAND = (3.3e9, 3.8e9)
WORKERS = int(os.environ.get("WORKERS", 4))
THREADS = int(os.environ.get("THREADS", 2))


def with_series_L(f, s, Ls_nH, Z0=50.0):
    z = Z0 * (1 + s) / (1 - s) + 1j * 2 * np.pi * f * Ls_nH * 1e-9
    return (z - Z0) / (z + Z0)


def best_Ls(f, s):
    worst = lambda L: float(np.max(20 * np.log10(np.abs(with_series_L(f, s, L)))))
    r = minimize_scalar(worst, bounds=(0.0, 8.0), method="bounded")
    return float(r.x), float(r.fun)


def cost(x):
    import element as E
    p = dict(zip(NAMES, map(float, x)), ax=AX, ay=AY)
    if p["Ld"] > AY - 1.5 or p["wd"] > AX - 4:
        return 5.0
    try:
        f, s, dt = E.simulate_dipole(p, f1=BAND[0], f2=BAND[1], nf=6, threads=THREADS)
    except Exception as e:
        print("fail", p, e, flush=True)
        return 5.0
    Ls, worst = best_Ls(f, s)
    row = json.dumps(dict(p, Ls_nH=Ls, worst_db=worst, f=f.tolist(),
                          s11_re=s.real.tolist(), s11_im=s.imag.tolist(), t=dt)) + "\n"
    for _ in range(50):                    # parallel workers: Windows may lock the file briefly
        try:
            with open(LOG, "a") as fh:
                fh.write(row)
            break
        except PermissionError:
            time.sleep(0.2)
    print(f"{worst:7.2f} dB worst  Ls={Ls:.2f}nH " + " ".join(f"{k}={p[k]:.2f}" for k in NAMES), flush=True)
    return worst


def best_so_far():
    rows = [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []
    rows = [r for r in rows if "Ld" in r]
    return min(rows, key=lambda r: r["worst_db"]) if rows else None


def polish():
    """local Nelder-Mead refinement from the best design found so far (one process)"""
    from scipy.optimize import minimize
    b = best_so_far()
    lo, hi = np.array(BOUNDS).T
    r = minimize(lambda x: cost(np.clip(x, lo, hi)), [b[k] for k in NAMES], method="Nelder-Mead",
                 options=dict(maxfev=int(os.environ.get("FEV", 30)), initial_simplex=None, xatol=0.05, fatol=0.05))
    return r


if __name__ == "__main__":
    import sys
    t0 = time.time()
    if "--polish" in sys.argv:
        polish()
        b = best_so_far()
        json.dump(b, open(os.path.join(RES, "best_element.json"), "w"), indent=1)
        print("BEST", round(b["worst_db"], 2), "Ls", round(b["Ls_nH"], 2), {k: round(b[k], 2) for k in NAMES}, flush=True)
        raise SystemExit
    with Pool(WORKERS) as pool:
        differential_evolution(cost, BOUNDS, popsize=int(os.environ.get("POP", 8)),
                               maxiter=int(os.environ.get("GENS", 6)), seed=3, polish=False,
                               updating="deferred", workers=pool.map, tol=1e-4)
    b = best_so_far()
    json.dump(b, open(os.path.join(RES, "best_element.json"), "w"), indent=1)
    print("BEST", round(b["worst_db"], 2), "Ls", round(b["Ls_nH"], 2), {k: round(b[k], 2) for k in NAMES},
          f"{(time.time() - t0) / 60:.1f} min", flush=True)
