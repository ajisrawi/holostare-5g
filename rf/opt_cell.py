"""
1-bit unit cell tuning for the HoloStare-FR1 surface (FR-4, 1.27 mm to the In2 ground).

Full-wave FDTD of one cell in an infinite periodic array at normal incidence (E along
the patch length). The diode (Skyworks SMP1345-079LF) is a lumped 2 ohm when ON and
0.18 pF when OFF. Reflection is referenced to a bare ground plane.

Goal: ON/OFF reflection phase difference close to 180 deg across n78 (3.3-3.8 GHz),
with as little loss as possible.
Usage:  python opt_cell.py '[{"patch_L":20,"patch_W":26,"stub_w":3}, ...]'
"""
import json, os, sys, time
import numpy as np
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, 'results')
OUT = os.path.join(RES, 'cell_runs.jsonl')
SUFFIX = '' if os.environ.get('SUB_H', '1.27') == '1.27' else f"_h{os.environ['SUB_H']}"
REF = os.path.join(RES, f'cell_refs{SUFFIX}.npz')
FREQS = np.linspace(3.0e9, 4.1e9, 111)
BAND = (3.3e9, 3.8e9)


def geom(p):
    mm = 1e-3
    sw, L, W, gap = p['stub_w'], p['patch_L'], p['patch_W'], p.get('gap', 1.0)
    return dict(pitch=40 * mm, stub_x=(6 * mm, (6 + sw) * mm), patch_x=((6 + sw + gap) * mm, (6 + sw + gap + L) * mm),
                y=((20 - W / 2) * mm, (20 + W / 2) * mm), diode_y=20 * mm,
                gnd_vias=[(7.5 * mm, (20 - W / 2 + 3) * mm), (7.5 * mm, 20 * mm), (7.5 * mm, (20 + W / 2 - 3) * mm)])


def job(arg):
    from fdtd import cell_reflection
    p, state = arg
    t = time.time()
    stack = dict(sub_h=float(os.environ.get('SUB_H', 1.27)) * 1e-3, nsub=int(os.environ.get('NSUB', 3)))
    kw = dict(er=p.get('er', 4.4), tand=p.get('tand', 0.02)) if p else {}
    F = cell_reflection(FREQS, state, geom(p) if p else geom(dict(stub_w=3, patch_L=20, patch_W=26)), **kw, **stack)
    return p, state, F, time.time() - t


def analyse(p, Fon, Foff, Ffree, Fpec):
    rp = Fpec - Ffree
    G_on = -(Fon - Ffree) / rp
    G_off = -(Foff - Ffree) / rp
    dphi = np.degrees(np.angle(G_on / G_off))          # wrapped to (-180, 180]
    err = 180 - np.abs(dphi)                            # 0 = perfect 1-bit contrast
    m = (FREQS >= BAND[0]) & (FREQS <= BAND[1])
    i35 = np.argmin(np.abs(FREQS - 3.5e9))
    p = dict(p, sub_h=float(os.environ.get('SUB_H', 1.27)))
    return dict(params=p, freqs=FREQS.tolist(),
                on_db=(20 * np.log10(np.abs(G_on))).tolist(), off_db=(20 * np.log10(np.abs(G_off))).tolist(),
                on_deg=np.degrees(np.angle(G_on)).tolist(), off_deg=np.degrees(np.angle(G_off)).tolist(),
                dphi_deg=dphi.tolist(),
                worst_phase_err_in_band=float(err[m].max()), mean_phase_err_in_band=float(err[m].mean()),
                dphi_3p5=float(dphi[i35]),
                worst_loss_db_in_band=float(min((20 * np.log10(np.abs(G_on)))[m].min(), (20 * np.log10(np.abs(G_off)))[m].min())),
                band_within_40deg=float(np.mean(err[m] <= 40)))


if __name__ == '__main__':
    os.makedirs(RES, exist_ok=True)
    designs = json.loads(sys.argv[1])
    jobs = []
    have_ref = os.path.exists(REF)
    if not have_ref:
        jobs += [(None, 'free'), (None, 'pec')]
    for p in designs:
        jobs += [(p, 'on'), (p, 'off')]
    got = {}
    with Pool(min(len(jobs), int(os.environ.get('WORKERS', 4)))) as pool:
        for p, state, F, sec in pool.imap_unordered(job, jobs):
            got[(json.dumps(p, sort_keys=True), state)] = F
            print('done', p, state, f'{sec:.0f}s', flush=True)
    if not have_ref:
        np.savez(REF, free=got[('null', 'free')], pec=got[('null', 'pec')])
    ref = np.load(REF)
    for p in designs:
        k = json.dumps(p, sort_keys=True)
        r = analyse(p, got[(k, 'on')], got[(k, 'off')], ref['free'], ref['pec'])
        with open(OUT, 'a') as fh:
            fh.write(json.dumps(r) + '\n')
        print(json.dumps({x: r[x] for x in ('params', 'dphi_3p5', 'worst_phase_err_in_band',
                                             'mean_phase_err_in_band', 'worst_loss_db_in_band', 'band_within_40deg')}), flush=True)
