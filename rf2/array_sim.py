"""HoloStare-M64: 8 x 8 active phased array for 5G n78, from the optimised element.

1. EMerge FEM (periodic unit cell, Floquet port): active S11 of the element vs frequency at
   broadside and vs scan angle in the E- and H-planes.  This *is* the mutual coupling of the
   full array: in an infinite array the active reflection includes every neighbour.
2. Embedded-element gain  G_e = 4 pi A_cell / lambda^2 * cos(theta) * (1 - |Gamma_active|^2).
3. 64-element patterns with 6-bit (5.625 deg) phase quantisation, gain, EIRP, grating lobes.
4. Near-field focusing with the same phase shifters (spherical phase front) for comparison.

    python array_sim.py        -> results/m64_*.png, results/m64_summary.json
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import element as E
from opt_element import AX, AY, NAMES, with_series_L

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
C0 = 299792458.0
F0 = 3.55e9
NX = NY = 8
BITS = 6
P_CH_DBM = 17.0          # assumed RF power per channel at the antenna pin (PA backed off for OFDM)
THREADS = int(os.environ.get("THREADS", 8))


def best_element():
    path = os.path.join(RES, "best_element.json")
    if os.path.exists(path):
        return json.load(open(path))
    rows = [json.loads(l) for l in open(os.path.join(RES, "element_runs.jsonl"))]
    return min((r for r in rows if "Ld" in r), key=lambda r: r["worst_db"])


def em_runs(b):
    p = {k: b[k] for k in NAMES} | dict(ax=AX, ay=AY)
    Ls = b["Ls_nH"]
    out = {}
    f, s, _ = E.simulate_dipole(p, f1=3.0e9, f2=4.2e9, nf=25, threads=THREADS)
    out["broadside"] = dict(f=f.tolist(), s=with_series_L(f, s, Ls).tolist())
    thetas = [0, 15, 30, 45, 55]
    for plane, phi in (("E", 90.0), ("H", 0.0)):
        rows = []
        for th in thetas:
            f, s, _ = E.simulate_dipole(p, f1=3.3e9, f2=3.8e9, nf=3, scan=(th, phi), threads=THREADS)
            rows.append(with_series_L(f, s, Ls).tolist())
            print(f"scan {plane} {th:2d} deg: " + " ".join(f"{20*np.log10(abs(x)):6.1f}" for x in rows[-1]), flush=True)
        out[plane] = dict(theta=thetas, f=f.tolist(), s=rows)
    return out


def cplx(a):
    return np.array([complex(x) if not isinstance(x, (list, tuple)) else complex(*x) for x in a])


def main():
    b = best_element()
    cache = os.path.join(RES, "m64_em_scan.json")
    if os.path.exists(cache) and json.load(open(cache)).get("element") == {k: b[k] for k in NAMES}:
        em = json.load(open(cache))
    else:
        em = em_runs(b)
        em["element"] = {k: b[k] for k in NAMES}
        json.dump(em, open(cache, "w"), default=lambda z: [z.real, z.imag])
    fb = np.array(em["broadside"]["f"]); sb = cplx(em["broadside"]["s"])
    # |Gamma_active|^2 (theta) at the band centre, per plane; interpolate in phi between planes
    th_t = np.radians(em["E"]["theta"])
    gE = np.abs(cplx([r[1] for r in em["E"]["s"]])) ** 2
    gH = np.abs(cplx([r[1] for r in em["H"]["s"]])) ** 2

    def gamma2(th, ph):
        e = np.interp(th, th_t, gE)     # beyond 55 deg the last FEM value is held
        h = np.interp(th, th_t, gH)
        return np.cos(ph) ** 2 * h + np.sin(ph) ** 2 * e

    lam = C0 / F0
    k = 2 * np.pi / lam
    dx, dy = AX / 1000, AY / 1000
    xs = (np.arange(NX) - (NX - 1) / 2) * dx
    ys = (np.arange(NY) - (NY - 1) / 2) * dy
    Xe, Ye = np.meshgrid(xs, ys, indexing="ij")
    Ge0 = 4 * np.pi * dx * dy / lam ** 2

    def quant(ph):
        st = 2 * np.pi / 2 ** BITS
        return np.round(ph / st) * st

    def weights(th0, ph0):
        u0, v0 = np.sin(th0) * np.cos(ph0), np.sin(th0) * np.sin(ph0)
        return np.exp(1j * quant(np.mod(-k * (Xe * u0 + Ye * v0), 2 * np.pi)))

    def gain(w, th, ph):
        """realised gain (linear) of the array with excitation w towards (th, ph)"""
        u, v = np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph)
        af = np.tensordot(w, np.exp(1j * k * (Xe[..., None] * np.ravel(u) + Ye[..., None] * np.ravel(v))), axes=([0, 1], [0, 1]))
        ge = Ge0 * np.clip(np.cos(th), 0, None) * (1 - gamma2(th, ph))
        return (np.abs(af.reshape(np.shape(u))) ** 2 / np.sum(np.abs(w) ** 2)) * ge

    summary = dict(element={k_: round(b[k_], 2) for k_ in NAMES} | dict(Ls_nH=round(b["Ls_nH"], 2)),
                   lattice_mm=[AX, AY], elements=NX * NY, phase_bits=BITS)
    band = (fb >= 3.3e9) & (fb <= 3.8e9)
    summary["broadside_worst_S11_dB_n78"] = round(float(np.max(20 * np.log10(np.abs(sb[band])))), 2)
    summary["scan_S11_dB_3.55GHz"] = {pl: {str(t): round(float(20 * np.log10(np.abs(cplx([r[1]])[0]))), 1)
                                           for t, r in zip(em[pl]["theta"], em[pl]["s"])} for pl in ("E", "H")}

    # ---------- figure 1: element S11 ----------
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(fb / 1e9, 20 * np.log10(np.abs(sb)), lw=2, color="#2563eb", label="active S11, broadside (EMerge FEM)")
    for pl, c in (("E", "#dc2626"), ("H", "#16a34a")):
        for t, r, mk in zip(em[pl]["theta"][1:], em[pl]["s"][1:], "os^v"):
            ax.plot(np.array(em[pl]["f"]) / 1e9, 20 * np.log10(np.abs(cplx(r))), mk + "--", color=c, ms=4, lw=0.8,
                    label=f"{pl}-plane scan {t} deg")
    ax.axvspan(3.3, 3.8, color="#fde68a", alpha=0.4, label="n78")
    ax.axhline(-10, color="k", lw=0.6, ls=":")
    ax.set(xlabel="frequency (GHz)", ylabel="|S11| (dB)", ylim=(-45, 0), title="HoloStare-M64 element in the 8x8 array (infinite-array FEM)")
    ax.legend(fontsize=6.5, ncol=1, loc="center left", bbox_to_anchor=(1.01, 0.5)); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(os.path.join(RES, "m64_element_s11.png"), dpi=150); plt.close(fig)

    # ---------- figure 2: pattern cuts while scanning ----------
    th = np.radians(np.linspace(-90, 90, 721))
    fig, axs = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for ax, (pl, ph) in zip(axs, (("H-plane (xz)", 0.0), ("E-plane (yz)", np.pi / 2))):
        for t0, c in zip((0, 20, 40, 55), ("#111827", "#2563eb", "#16a34a", "#dc2626")):
            w = weights(np.radians(t0), ph)
            g = gain(w, np.abs(th), np.where(th < 0, ph + np.pi, ph))
            ax.plot(np.degrees(th), 10 * np.log10(g + 1e-12), color=c, lw=1.3, label=f"steer {t0} deg  peak {10*np.log10(g.max()):.1f} dBi")
        ax.set(title=pl, xlabel="angle (deg)", xlim=(-90, 90), ylim=(-10, 26)); ax.grid(alpha=0.3); ax.legend(fontsize=7, loc="lower center")
    axs[0].set_ylabel("realised gain (dBi), 6-bit phases")
    fig.suptitle("64-element beam steering at 3.55 GHz (one beam per common RF port)")
    fig.tight_layout(); fig.savefig(os.path.join(RES, "m64_patterns.png"), dpi=150); plt.close(fig)

    # ---------- figure 3: scan loss + EIRP ----------
    t0s = np.radians(np.arange(0, 56, 5))   # EMerge scan data reach 55 deg
    pk = {}
    for nm, ph in (("H", 0.0), ("E", np.pi / 2)):
        pk[nm] = [10 * np.log10(gain(weights(t, ph), np.array([t]), np.array([ph]))[0]) for t in t0s]
    p_tot = P_CH_DBM + 10 * np.log10(NX * NY)
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    for nm, c in (("H", "#16a34a"), ("E", "#dc2626")):
        ax.plot(np.degrees(t0s), np.array(pk[nm]) + p_tot, "o-", color=c, label=f"{nm}-plane scan")
    ax.set(xlabel="steering angle (deg)", ylabel="EIRP (dBm)", title=f"EIRP with {P_CH_DBM:.0f} dBm per channel x 64")
    ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(os.path.join(RES, "m64_eirp_scan.png"), dpi=150); plt.close(fig)
    summary["gain_dBi_broadside"] = round(pk["H"][0], 2)
    summary["eirp_dBm_broadside"] = round(pk["H"][0] + p_tot, 1)
    summary["eirp_dBm_scan45_E"] = round(pk["E"][9] + p_tot, 1)
    summary["eirp_dBm_scan45_H"] = round(pk["H"][9] + p_tot, 1)
    summary["assumed_P_per_channel_dBm"] = P_CH_DBM
    lam_hi = C0 / 3.8e9
    summary["grating_lobe_free_scan_deg_at_3.8GHz"] = {
        "H": round(float(np.degrees(np.arcsin(min(1, lam_hi / dx - 1)))), 1),
        "E": round(float(np.degrees(np.arcsin(min(1, lam_hi / dy - 1)))), 1)}

    # ---------- figure 4: near-field focus vs far-field beam, same hardware ----------
    zf, xf = 0.6, 0.15
    xg = np.linspace(-0.8, 0.8, 241); zg = np.linspace(0.15, 2.0, 241)
    XX, ZZ = np.meshgrid(xg, zg)

    def field(w):
        F = np.zeros_like(XX, dtype=complex)
        for i in range(NX):
            for j in range(NY):
                R = np.sqrt((XX - Xe[i, j]) ** 2 + Ye[i, j] ** 2 + ZZ ** 2)
                F += w[i, j] * np.exp(-1j * k * R) / R * (ZZ / R)
        return np.abs(F) ** 2

    Rf = np.sqrt((xf - Xe) ** 2 + Ye ** 2 + zf ** 2)
    w_focus = np.exp(1j * quant(np.mod(k * Rf, 2 * np.pi)))
    w_beam = weights(np.arctan2(xf, zf), 0.0)
    fig, axs = plt.subplots(1, 2, figsize=(10, 4.2), sharey=True)
    for ax, (w, ttl) in zip(axs, ((w_beam, "far-field beam to the same angle"), (w_focus, f"near-field focus at ({xf} m, {zf} m)"))):
        I = field(w); I = 10 * np.log10(I / I.max())
        m = ax.pcolormesh(xg, zg, I, vmin=-20, vmax=0, cmap="inferno", shading="auto")
        ax.plot([xf], [zf], "c+", ms=12); ax.set(title=ttl, xlabel="x (m)"); ax.set_aspect("equal")
    axs[0].set_ylabel("z, distance from the panel (m)")
    fig.colorbar(m, ax=axs, label="relative power (dB)")
    fig.suptitle("Same 64 phase shifters: steer a beam, or focus a spot inside the near field (Fraunhofer distance 2.6 m)", fontsize=10)
    fig.savefig(os.path.join(RES, "m64_focus.png"), dpi=140); plt.close(fig)

    # ---------- power + cost model (per channel, from datasheets) ----------
    chan = dict(PA_W=5 * 0.101, LNA_W=5 * 0.060, PS_W=5 * 0.003 + 5 * 0.003, SW_W=2 * 5 * 0.0005, SR_W=0.001)
    summary["dc_power_W"] = dict(per_channel_tx=round(chan["PA_W"] + chan["PS_W"] + chan["SW_W"] + chan["SR_W"], 3),
                                 per_channel_rx=round(chan["LNA_W"] + chan["PS_W"] + chan["SW_W"] + chan["SR_W"], 3))
    summary["dc_power_W"]["array_tx"] = round(64 * summary["dc_power_W"]["per_channel_tx"], 1)
    summary["dc_power_W"]["array_rx"] = round(64 * summary["dc_power_W"]["per_channel_rx"], 1)
    json.dump(summary, open(os.path.join(RES, "m64_summary.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
