"""Plots the FDTD optimisation results: feed S11 / impedance and unit-cell ON/OFF reflection."""
import json, os
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, 'results')
plt.rcParams.update({'font.size': 10, 'axes.grid': True, 'grid.alpha': 0.3})
BAND = (3.3, 3.8)

# ---- feed antenna
runs = [json.loads(l) for l in open(os.path.join(R, 'patch_runs.jsonl')) if '"L"' in l]
best = json.load(open(os.path.join(R, 'best_patch.json')))
fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
for r in runs:
    if r is best or r['params'] == best['params']:
        continue
    ax[0].plot(np.array(r['freqs']) / 1e9, r['s11_db'], color='0.75', lw=0.8)
f = np.array(best['freqs']) / 1e9
ax[0].plot(f, best['s11_db'], color='#0b6e99', lw=2.2, label='optimised feed')
ax[0].axvspan(*BAND, color='#f0b44c', alpha=0.18, label='n78 3.3-3.8 GHz')
ax[0].axhline(-10, color='#c0392b', ls='--', lw=1, label='-10 dB')
ax[0].set(xlabel='Frequency (GHz)', ylabel='|S11| (dB)', ylim=(-30, 0),
          title=f"Feed patch S11 (FDTD). Worst in n78: {best['worst_in_band_db']:.1f} dB")
ax[0].plot([], [], color='0.75', label=f'{len(runs) - 1} other designs tried')
ax[0].legend(loc='lower left')
ax[1].plot(f, best['z_re'], color='#0b6e99', lw=2, label='R')
ax[1].plot(f, best['z_im'], color='#e86b2c', lw=2, label='X')
ax[1].axhline(50, color='0.4', ls=':', lw=1)
ax[1].axvspan(*BAND, color='#f0b44c', alpha=0.18)
ax[1].set(xlabel='Frequency (GHz)', ylabel='Ohm', title='Input impedance', ylim=(-80, 160))
ax[1].legend()
p = best['params']
fig.suptitle(f"Capacitively fed air patch: L={p['L']} W={p['W']} h={p['h']} mm, probe offset {p['feed']} mm, "
             f"top-hat {p['pad']}x{p['pad']} mm, gap {p['gap']} mm", fontsize=10)
fig.tight_layout()
fig.savefig(os.path.join(R, 'feed_s11.png'), dpi=150)

# ---- unit cell
bc = os.path.join(R, 'best_cell.json')
if os.path.exists(bc):
    c = json.load(open(bc))
    f = np.array(c['freqs']) / 1e9
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
    ax[0].plot(f, np.unwrap(np.radians(c['on_deg'])) * 180 / np.pi, lw=2, label='diode ON (2 ohm)')
    ax[0].plot(f, np.unwrap(np.radians(c['off_deg'])) * 180 / np.pi, lw=2, label='diode OFF (0.18 pF)')
    ax[0].plot(f, np.abs(c['dphi_deg']), lw=2.4, color='k', label='|phase difference|')
    ax[0].axhline(180, color='#c0392b', ls='--', lw=1)
    ax[0].axvspan(*BAND, color='#f0b44c', alpha=0.18)
    ax[0].set(xlabel='Frequency (GHz)', ylabel='deg', title='Unit-cell reflection phase (FDTD, infinite array)')
    ax[0].legend()
    ax[1].plot(f, c['on_db'], lw=2, label='ON')
    ax[1].plot(f, c['off_db'], lw=2, label='OFF')
    ax[1].axvspan(*BAND, color='#f0b44c', alpha=0.18)
    ax[1].set(xlabel='Frequency (GHz)', ylabel='|Gamma| (dB)', title='Reflection magnitude (substrate + diode loss)', ylim=(-12, 0.5))
    ax[1].legend()
    q = c['params']
    fig.suptitle(f"1-bit cell: patch {q['patch_L']} x {q['patch_W']} mm, grounded stub {q['stub_w']} mm, 1 mm gap, "
                 f"SMP1345 PIN diode, {q.get('sub_h', 1.27)} mm substrate (er {q.get('er', 4.4)}, tan d {q.get('tand', 0.02)}) to ground", fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(R, 'cell_reflection.png'), dpi=150)
print('plots written')
