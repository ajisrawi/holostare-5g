"""HoloStare-M64 array element, solved with EMerge (3-D FEM, Python).

The element is a suspended patch, the type commercial n78 base-station panels use:

    z = h + t   patch (top copper of a thin FR-4 "radiator" sheet)
    z = h..h+t  FR-4 radiator sheet, t = 0.8 mm, continuous over the whole array
    z = h       feed pad (bottom copper of the radiator sheet) -> series capacitor
    0..h        air, crossed by the feed pin
    z = 0       ground plane = front copper of the beamformer board
    z < 0       50-ohm coax launch (the board's via/pin transition), excited as a TEM modal port

The cell is simulated with periodic boundaries, so the result is the *active*
reflection coefficient of an element inside an infinite 8x8-style array with
every element driven (Floquet analysis). Scan angle is a parameter.
"""
import time
import numpy as np
import emerge as em

mm = 1e-3
FR4 = dict(er=4.4, tand=0.02)

DEFAULT = dict(
    a=40.0,      # element pitch (mm), lambda/2 at 3.75 GHz
    L=33.0,      # patch length along the feed axis (y)
    W=33.0,      # patch width (x)
    h=7.0,       # air gap ground -> radiator sheet
    t=0.8,       # radiator sheet thickness
    feed=9.0,    # feed offset from patch centre along y
    pad=6.0,     # square feed-pad side (bottom copper)
    Lp=0.0,      # parasitic (director) patch side on a 2nd sheet; 0 = single patch
    hp=6.0,      # air gap between the two sheets
)


def simulate(p=None, f1=3.2e9, f2=3.9e9, nf=8, scan=(0.0, 0.0), res=0.15, threads=4, verbose=False):
    q = dict(DEFAULT)
    q.update(p or {})
    a, L, W, h, t, feed, pad = (q[k] * mm for k in ("a", "L", "W", "h", "t", "feed", "pad"))
    ay = q.get("ay", q["a"]) * mm  # E-plane (y, feed axis) pitch; a = H-plane (x) pitch
    Lp, hp = q["Lp"] * mm, q["hp"] * mm
    top = h + t + ((hp + t) if Lp > 0 else 0)
    H = top + 25 * mm  # Floquet port plane

    model = em.Simulation("m64_element", loglevel="ERROR") if not verbose else em.Simulation("m64_element")

    cell = em.RectCell(a, ay)
    model.set_periodic_cell(cell)
    air = cell.volume(0, H)
    if not q.get("nobg"):
        air = air.background()

    if q.get("nosheet"):
        sheet = None
    else:
        sheet = em.geo.Box(a, ay, t, position=(-a / 2, -ay / 2, h))
    if sheet is not None: sheet.set_material(em.Material(FR4["er"], tand=FR4["tand"], color="#2e7d32", opacity=0.6))

    direct = bool(q.get("direct"))
    zp = h if direct else h + t
    patch = em.geo.XYPlate(W, L, position=(-W / 2, -L / 2, zp)).set_material(em.lib.PEC)
    lprobe = q.get("Lh", 0) > 0
    hl = q.get("hl", 0) * mm
    if lprobe:
        Lh, wl = q["Lh"] * mm, q.get("wl", 2.0) * mm
        padp = em.geo.XYPlate(wl, Lh, position=(-wl / 2, -feed - wl / 2, hl)).set_material(em.lib.PEC)
    else:
        padp = None if direct else em.geo.XYPlate(pad, pad, position=(-pad / 2, -feed - pad / 2, h)).set_material(em.lib.PEC)

    if Lp > 0:
        z2 = h + t + hp
        sheet2 = em.geo.Box(a, ay, t, position=(-a / 2, -ay / 2, z2))
        sheet2.set_material(em.Material(FR4["er"], tand=FR4["tand"], color="#2e7d32", opacity=0.6))
        para = em.geo.XYPlate(Lp, Lp, position=(-Lp / 2, -Lp / 2, z2 + t)).set_material(em.lib.PEC)

    rin = 0.635 * mm
    rout = em.coax_rout(rin, Z0=50)
    lc = 5 * mm
    coax = em.geo.Cylinder(rout, lc, em.cs(origin=(0, -feed, -lc)), Nsections=12)
    pin_top = hl if lprobe else h
    pin = em.geo.Cylinder(rin, lc + pin_top, em.cs(origin=(0, -feed, -lc)), Nsections=8).set_material(em.lib.PEC)

    model.commit_geometry()
    model.mw.set_frequency_range(f1, f2, nf)
    model.mw.set_resolution(res)
    model.mesher.set_boundary_size(patch, 2.5 * mm)
    if padp is not None:
        model.mesher.set_boundary_size(padp, 1.0 * mm)
    if Lp > 0:
        model.mesher.set_boundary_size(para, 2.5 * mm)
    model.mesher.set_domain_size(coax, 0.8 * mm)
    model.generate_mesh()

    model.mw.bc.ModalPort(coax.face("-z"), 1, modetype="TEM")
    if q.get("abc"):
        model.mw.bc.AbsorbingBoundary(air.face("+z"))
    else:  # exact radiation condition for the periodic cell: a Floquet port on the top face
        model.mw.bc.floquet_port(air.face("+z"), 2, number_of_modes=None)
    cell.set_scanangle(*scan)

    t0 = time.time()
    data = model.mw.run_sweep(nthreads=threads)
    g = data.scalar.grid
    f = np.asarray(g.freq)
    s11 = np.asarray(g.S(1, 1)).ravel()
    dt = time.time() - t0
    try:
        model.reset(all=True)
    except Exception:
        pass
    return f, s11, dt


if __name__ == "__main__":
    import sys, json
    p = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    f, s, dt = simulate(p, verbose=True)
    for fi, si in zip(f, s):
        print(f"{fi/1e9:.3f} GHz  |S11| {20*np.log10(abs(si)):6.2f} dB")
    print(f"solve {dt:.1f}s")


def simulate_isolated(p=None, f1=3.0e9, f2=4.2e9, nf=7, threads=8, G=160.0):
    """Single element on a finite G x G mm ground plane in an absorbing air box (direct probe feed)."""
    q = dict(DEFAULT); q.update(p or {})
    L, W, h, feed = (q[k] * mm for k in ("L", "W", "h", "feed"))
    G = G * mm
    model = em.Simulation("m64_iso", loglevel="ERROR")
    # bottom face of the air box (default PEC) is the ground plane; the other 5 faces absorb
    air = em.geo.Box(G, G, h + 70 * mm, position=(-G / 2, -G / 2, 0)).background()
    patch = em.geo.XYPlate(W, L, position=(-W / 2, -L / 2, h)).set_material(em.lib.PEC)
    rin = 0.635 * mm; rout = em.coax_rout(rin, Z0=50); lc = 5 * mm
    coax = em.geo.Cylinder(rout, lc, em.cs(origin=(0, -feed, -lc)), Nsections=12)
    pin_top = hl if lprobe else h
    pin = em.geo.Cylinder(rin, lc + pin_top, em.cs(origin=(0, -feed, -lc)), Nsections=8).set_material(em.lib.PEC)
    model.commit_geometry()
    model.mw.set_frequency_range(f1, f2, nf)
    model.mw.set_resolution(0.15)
    model.mesher.set_boundary_size(patch, 2.5 * mm)
    model.mesher.set_domain_size(coax, 0.8 * mm)
    model.generate_mesh()
    model.mw.bc.ModalPort(coax.face("-z"), 1, modetype="TEM")
    for fc in ("+z", "+x", "-x", "+y", "-y"):
        model.mw.bc.AbsorbingBoundary(air.face(fc))
    data = model.mw.run_sweep(nthreads=threads)
    g = data.scalar.grid
    return np.asarray(g.freq), np.asarray(g.S(1, 1)).ravel()


DIPOLE_DEFAULT = dict(ax=42.0, ay=46.0, Ld=36.0, wd=10.0, h=20.0, g=1.0, Lp=0.0, wp=8.0, hp=10.0, Z0=50.0)


def simulate_dipole(p=None, f1=3.3e9, f2=3.8e9, nf=6, scan=(0.0, 0.0), res=0.15, threads=4):
    """Printed dipole (arms along y = E-plane) at height h over the ground, in the periodic cell.

    The dipole is excited by a lumped port across its centre gap; in hardware this is the output of
    the 1:1 balun printed on the vertical feed card. Optional parasitic director strip (Lp x wp)
    at hp above the dipole widens the band.  Returns f, active S11, solve time.
    """
    q = dict(DIPOLE_DEFAULT); q.update(p or {})
    ax, ay, Ld, wd, h, g = (q[k] * mm for k in ("ax", "ay", "Ld", "wd", "h", "g"))
    Lp, wp, hp = q["Lp"] * mm, q["wp"] * mm, q["hp"] * mm
    top = h + (hp if Lp > 0 else 0)
    model = em.Simulation("m64_dipole", loglevel="ERROR")
    cell = em.RectCell(ax, ay)
    model.set_periodic_cell(cell)
    air = cell.volume(0, top + 25 * mm).background()
    arm1 = em.geo.XYPlate(wd, (Ld - g) / 2, position=(-wd / 2, g / 2, h)).set_material(em.lib.PEC)
    arm2 = em.geo.XYPlate(wd, (Ld - g) / 2, position=(-wd / 2, -Ld / 2, h)).set_material(em.lib.PEC)
    port = em.geo.Plate(np.array([-wd / 2, -g / 2, h]), np.array([wd, 0, 0]), np.array([0, g, 0]))
    if Lp > 0:
        dirp = em.geo.XYPlate(wp, Lp, position=(-wp / 2, -Lp / 2, h + hp)).set_material(em.lib.PEC)
    model.commit_geometry()
    model.mw.set_frequency_range(f1, f2, nf)
    model.mw.set_resolution(res)
    model.mesher.set_boundary_size(arm1, 2.0 * mm)
    model.mesher.set_boundary_size(arm2, 2.0 * mm)
    model.mesher.set_face_size(port, 0.5 * mm)
    model.generate_mesh()
    model.mw.bc.LumpedPort(port, 1, width=wd, height=g, direction=em.YAX, Z0=q["Z0"])
    model.mw.bc.floquet_port(air.face("+z"), 2, number_of_modes=None)
    cell.set_scanangle(*scan)
    t0 = time.time()
    data = model.mw.run_sweep(nthreads=threads)
    g_ = data.scalar.grid
    return np.asarray(g_.freq), np.asarray(g_.S(1, 1)).ravel(), time.time() - t0
