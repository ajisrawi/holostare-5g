"""
Compact 3-D FDTD (Yee) solver in numpy for the HoloStare-FR1 antenna work.

Two jobs:
  * patch_s11(...)  probe-fed air patch over an infinite ground, lumped 50-ohm port -> S11(f)
  * cell_reflection(...)  1-bit PIN-diode unit cell in an infinite periodic array,
                          normal-incidence plane wave -> complex reflection coefficient(f)

Grid: uniform per axis. x and y use np.roll, so they are periodic; open problems
put a graded-conductivity absorber (matched electric + magnetic loss) on x, y and
top. The bottom face (k = 0) is a PEC ground plane.
"""
import numpy as np

C0 = 299792458.0
MU0 = 4e-7 * np.pi
EPS0 = 1.0 / (MU0 * C0 ** 2)
ETA0 = MU0 * C0


class Sim:
    def __init__(self, nx, ny, nz, dx, dy, dz, courant=0.98):
        self.n = (nx, ny, nz)
        self.d = (dx, dy, dz)
        self.dt = courant / (C0 * np.sqrt(1 / dx**2 + 1 / dy**2 + 1 / dz**2))
        sh = (nx, ny, nz)
        f32 = np.float32
        self.E = [np.zeros(sh, f32) for _ in range(3)]
        self.H = [np.zeros(sh, f32) for _ in range(3)]
        self.eps = [np.full(sh, EPS0, np.float64) for _ in range(3)]
        self.sig = [np.zeros(sh, np.float64) for _ in range(3)]
        self.sigm = [np.zeros(sh, np.float64) for _ in range(3)]
        self.pec = [np.zeros(sh, bool) for _ in range(3)]
        self.lumped = []   # (comp, idx, R or None, C or None)

    # ---- materials ----
    def absorber(self, ncell, faces=('x', 'y', 'ztop'), m=3, R0=1e-5):
        nx, ny, nz = self.n
        dx, dy, dz = self.d
        out = []
        for ax, n, d in ((0, nx, dx), (1, ny, dy), (2, nz, dz)):
            prof = np.zeros(n)
            L = ncell * d
            smax = -(m + 1) * np.log(R0) / (2 * ETA0 * L)
            i = np.arange(n)
            if (ax == 0 and 'x' in faces) or (ax == 1 and 'y' in faces):
                dist = np.maximum(ncell - i, i - (n - 1 - ncell)).clip(0)
                prof = smax * (dist / ncell) ** m
            if ax == 2:
                if 'ztop' in faces:
                    dist = (i - (n - 1 - ncell)).clip(0)
                    prof = prof + smax * (dist / ncell) ** m
                if 'zbot' in faces:
                    dist = (ncell - i).clip(0)
                    prof = prof + smax * (dist / ncell) ** m
            out.append(prof)
        sx, sy, sz = np.meshgrid(*out, indexing='ij')
        tot = sx + sy + sz
        for c in range(3):
            self.sig[c] += tot
            self.sigm[c] += tot * MU0 / EPS0

    def dielectric(self, k0, k1, er, tand=0.0, f0=3.5e9):
        """Fill z cells k0..k1-1 (full xy) with er. E nodes on the k1 interface get the mean."""
        for c in range(3):
            if c == 2:
                self.eps[c][:, :, k0:k1] = EPS0 * er
                self.sig[c][:, :, k0:k1] += 2 * np.pi * f0 * EPS0 * er * tand
            else:
                self.eps[c][:, :, k0 + 1:k1] = EPS0 * er
                self.sig[c][:, :, k0 + 1:k1] += 2 * np.pi * f0 * EPS0 * er * tand
                self.eps[c][:, :, k1] = EPS0 * (er + 1) / 2
                self.sig[c][:, :, k1] += np.pi * f0 * EPS0 * er * tand

    def plate(self, i0, i1, j0, j1, k):
        """PEC sheet covering grid nodes i0..i1, j0..j1 at plane k (inclusive)."""
        self.pec[0][i0:i1, j0:j1 + 1, k] = True
        self.pec[1][i0:i1 + 1, j0:j1, k] = True

    def wire(self, i, j, k0, k1):
        self.pec[2][i, j, k0:k1] = True

    def lumped_rc(self, comp, idx, R=None, Cap=None):
        self.lumped.append((comp, idx, R, Cap))

    # ---- run ----
    def build(self):
        dt = self.dt
        dx, dy, dz = self.d
        area = {0: dy * dz, 1: dx * dz, 2: dx * dy}
        length = {0: dx, 1: dy, 2: dz}
        for comp, idx, R, Cap in self.lumped:
            if Cap is not None:
                self.eps[comp][idx] += Cap * length[comp] / area[comp]
            if R is not None:
                self.sig[comp][idx] += length[comp] / (R * area[comp])
        self.ca, self.cb, self.da, self.db = [], [], [], []
        for c in range(3):
            a = self.sig[c] * dt / (2 * self.eps[c])
            ca = ((1 - a) / (1 + a)).astype(np.float32)
            cb = ((dt / self.eps[c]) / (1 + a)).astype(np.float32)
            ca[self.pec[c]] = 0
            cb[self.pec[c]] = 0
            self.ca.append(ca)
            self.cb.append(cb)
            am = self.sigm[c] * dt / (2 * MU0)
            self.da.append(((1 - am) / (1 + am)).astype(np.float32))
            self.db.append(((dt / MU0) / (1 + am)).astype(np.float32))
        # ground plane: tangential E = 0 at k = 0
        for c in (0, 1):
            self.ca[c][:, :, 0] = 0
            self.cb[c][:, :, 0] = 0

    def step_h(self):
        Ex, Ey, Ez = self.E
        Hx, Hy, Hz = self.H
        dx, dy, dz = self.d

        def dzf(a):
            out = np.empty_like(a)
            out[:, :, :-1] = a[:, :, 1:] - a[:, :, :-1]
            out[:, :, -1] = -a[:, :, -1]
            return out / dz
        dEz_dy = (np.roll(Ez, -1, 1) - Ez) / dy
        dEz_dx = (np.roll(Ez, -1, 0) - Ez) / dx
        dEy_dx = (np.roll(Ey, -1, 0) - Ey) / dx
        dEx_dy = (np.roll(Ex, -1, 1) - Ex) / dy
        Hx *= self.da[0]; Hx -= self.db[0] * (dEz_dy - dzf(Ey))
        Hy *= self.da[1]; Hy -= self.db[1] * (dzf(Ex) - dEz_dx)
        Hz *= self.da[2]; Hz -= self.db[2] * (dEy_dx - dEx_dy)

    def step_e(self, src=None):
        Ex, Ey, Ez = self.E
        Hx, Hy, Hz = self.H
        dx, dy, dz = self.d

        def dzb(a):
            out = np.empty_like(a)
            out[:, :, 1:] = a[:, :, 1:] - a[:, :, :-1]
            out[:, :, 0] = a[:, :, 0]
            return out / dz
        cx = (Hz - np.roll(Hz, 1, 1)) / dy - dzb(Hy)
        cy = dzb(Hx) - (Hz - np.roll(Hz, 1, 0)) / dx
        cz = (Hy - np.roll(Hy, 1, 0)) / dx - (Hx - np.roll(Hx, 1, 1)) / dy
        if src is not None:
            comp, idx, J = src           # impressed current density (A/m^2)
            [cx, cy, cz][comp][idx] -= J
        Ex *= self.ca[0]; Ex += self.cb[0] * cx
        Ey *= self.ca[1]; Ey += self.cb[1] * cy
        Ez *= self.ca[2]; Ez += self.cb[2] * cz


def gauss_pulse(t, f0, bw):
    tau = 1.0 / (np.pi * bw)
    t0 = 4.5 * tau
    return np.exp(-((t - t0) / tau) ** 2) * np.sin(2 * np.pi * f0 * (t - t0))


def run_port(s, ip, jp, d, freqs, steps=None, z0=50.0, f0=3.55e9, bw=1.6e9, verbose=False):
    """Run a lumped-port problem (port = Ez cell at (ip,jp,0)); returns S11, Zin."""
    s.build()
    dt = s.dt
    if steps is None:
        steps = int(14e-9 / dt)
    freqs = np.asarray(freqs)
    V = np.zeros(len(freqs), complex)
    I = np.zeros(len(freqs), complex)
    ph = np.exp(-2j * np.pi * freqs * dt)
    rot = np.ones(len(freqs), complex)
    area = d * d
    Ez = s.E[2]
    Hx, Hy = s.H[0], s.H[1]
    for n in range(steps):
        t = n * dt
        Vs = gauss_pulse(t + dt / 2, f0, bw)
        # source: Norton equivalent current Vs/R spread over the port cell
        s.step_e(src=(2, (ip, jp, 0), -Vs / (z0 * area)))
        v = -Ez[ip, jp, 0] * d
        s.step_h()
        i = ((Hy[ip, jp, 0] - Hy[ip - 1, jp, 0]) * d - (Hx[ip, jp, 0] - Hx[ip, jp - 1, 0]) * d)
        # current into the antenna = total port-cell current minus the source branch
        i_ant = -(i) - 0.0
        V += v * rot
        I += i_ant * rot * np.exp(-1j * np.pi * freqs * dt)  # H lags E by dt/2
        rot *= ph
        if verbose and n % 1000 == 0:
            print(n, steps, float(v))
    # The port cell is in series with the probe, so the H circulation around it is the
    # antenna current and -Ez*dz is the terminal voltage (the 50-ohm source is internal).
    Zin = V / I
    if np.mean(Zin.real) < 0:
        Zin = -Zin
    S11 = (Zin - z0) / (Zin + z0)
    return S11, Zin


# --------------------------------------------------------------------------------------
def patch_s11(L, W, h, feed, freqs, pad=0.0, cap_gap=0.0, d=1e-3, air=22e-3, pml=14, steps=None,
              z0=50.0, f0=3.55e9, bw=1.6e9, verbose=False):
    """Probe-fed rectangular patch (air dielectric) at height h above an infinite ground.
    L = resonant length (x), W = width (y), feed = probe offset from patch centre along x.
    Dimensions are snapped to the grid step d. Returns S11 (complex) and Zin."""
    nL, nW, nh = round(L / d), round(W / d), round(h / d)
    nf = round(feed / d)
    marg = round(air / d) + pml
    nx, ny = nL + 2 * marg, nW + 2 * marg
    nz = nh + round(air / d) + pml
    s = Sim(nx, ny, nz, d, d, d)
    s.absorber(pml, faces=('x', 'y', 'ztop'))
    i0, j0 = marg, marg
    s.plate(i0, i0 + nL, j0, j0 + nW, nh)
    ip, jp = i0 + nL // 2 + nf, j0 + nW // 2
    ng = round(cap_gap / d)
    if ng > 0:
        # capacitive feed: probe stops on a square top-hat pad 'cap_gap' below the patch
        npd = max(1, round(pad / d))
        s.wire(ip, jp, 1, nh - ng)
        s.plate(ip - npd // 2, ip - npd // 2 + npd, jp - npd // 2, jp - npd // 2 + npd, nh - ng)
    else:
        s.wire(ip, jp, 1, nh)                   # direct probe from port cell to patch
    s.lumped_rc(2, (ip, jp, 0), R=z0)           # 50-ohm source resistance in the port cell
    return run_port(s, ip, jp, d, freqs, steps, z0, f0, bw, verbose)


def monopole_s11(length, freqs, d=1e-3, air=30e-3, pml=14, steps=None, z0=50.0):
    """Thin monopole of the given length on an infinite ground (solver validation)."""
    n = round(length / d)
    marg = round(air / d) + pml
    s = Sim(2 * marg + 1, 2 * marg + 1, n + round(air / d) + pml, d, d, d)
    s.absorber(pml, faces=('x', 'y', 'ztop'))
    ip = jp = marg
    s.wire(ip, jp, 1, n)
    s.lumped_rc(2, (ip, jp, 0), R=z0)
    return run_port(s, ip, jp, d, freqs, steps, z0)


# --------------------------------------------------------------------------------------
def cell_reflection(freqs, state, geom, dx=0.5e-3, dy=1.0e-3, sub_h=1.27e-3, nsub=3, er=4.4,
                    tand=0.02, air=36e-3, pml=24, R_on=2.0, C_off=0.18e-12, L_d=0.0,
                    f0=3.5e9, bw=1.6e9, steps=None, verbose=False):
    """Unit cell of the 1-bit surface in an infinite array (periodic x/y), normal incidence,
    E along x. state in {'on','off','pec','free'}. Returns the x-averaged reflected Ex
    spectrum at an observation plane (complex), to be normalised by the caller."""
    P = geom['pitch']
    nx, ny = round(P / dx), round(P / dy)
    dz = sub_h / nsub
    nza = round(air / dz)
    nz = nsub + nza + pml
    s = Sim(nx, ny, nz, dx, dy, dz)
    s.absorber(pml, faces=('ztop',) + (('zbot',) if state == 'free' else ()))
    if state not in ('free',):
        s.dielectric(0, nsub, er if state != 'pec' else 1.0, tand if state != 'pec' else 0.0, f0)
    if state in ('on', 'off'):
        gi = lambda x: round(x / dx)
        gj = lambda y: round(y / dy)
        sx1, sx2 = gi(geom['stub_x'][0]), gi(geom['stub_x'][1])
        px1, px2 = gi(geom['patch_x'][0]), gi(geom['patch_x'][1])
        y1, y2 = gj(geom['y'][0]), gj(geom['y'][1])
        s.plate(sx1, sx2, y1, y2, nsub)
        s.plate(px1, px2, y1, y2, nsub)
        for (vx, vy) in geom['gnd_vias']:
            s.wire(gi(vx), gj(vy), 0, nsub)
        jd = gj(geom['diode_y'])
        # the diode spans the gap: Ex edges from sx2 to px1 at the copper plane
        for i in range(sx2, px1):
            if state == 'on':
                s.lumped_rc(0, (i, jd, nsub), R=R_on / (px1 - sx2))
            else:
                s.lumped_rc(0, (i, jd, nsub), Cap=C_off * (px1 - sx2))
    s.build()
    dt = s.dt
    if steps is None:
        steps = int(10e-9 / dt)
    ks = nsub + round(14e-3 / dz)      # source plane
    ko = nsub + round(24e-3 / dz)      # observation plane (above the source)
    freqs = np.asarray(freqs)
    F = np.zeros(len(freqs), complex)
    ph = np.exp(-2j * np.pi * freqs * dt)
    rot = np.ones(len(freqs), complex)
    for n in range(steps):
        J = gauss_pulse(n * dt, f0, bw)
        s.step_e(src=(0, (slice(None), slice(None), ks), J))
        s.step_h()
        F += float(s.E[0][:, :, ko].mean()) * rot
        rot *= ph
        if verbose and n % 2000 == 0:
            print(state, n, steps)
    return F
